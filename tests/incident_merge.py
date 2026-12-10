"""Synthetic, HTTP-level tests for merger, retention, permissions and mail routing."""
import io
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlencode
from cryptography.fernet import Fernet
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

def main():
    with tempfile.TemporaryDirectory() as tmp:
        os.environ.pop("DATABASE_URL",None)
        os.environ.pop("RAILWAY_ENVIRONMENT_ID",None)
        os.environ.update(SQLITE_PATH=tmp+"/merge.sqlite",ADMIN_RFC="DEMO000101AAA",
                          ASIT_SUPERUSER_RFC="DEMO000101AAA",ADMIN_INITIAL_PASSWORD="SoloPrueba12345")
        if os.getenv("ASIT_AUDIT_POSTGRES")=="1":
            os.environ["ASIT_SECURITY_KEY"]=Fernet.generate_key().decode()
            import psycopg2
            dsn="postgresql://asit_test:asit_test@127.0.0.1:5432/asit_test"
            with psycopg2.connect(dsn) as conn:
                with conn.cursor() as cur:
                    cur.execute("CREATE SCHEMA merge_test")
            os.environ["DATABASE_URL"]=dsn+"?options=-csearch_path%3Dmerge_test"
        import desk, bi
        desk.initialize()
        db=desk.DB()
        now=int(time.time())
        root=desk.superuser.owner_id(db)
        db.run("UPDATE users SET first_login=0 WHERE id=?",root)
        def new_user(rfc,role):
            return db.one("""INSERT INTO users(rfc,name,department,role,password,first_login)
                VALUES(?,?,'Redes Farmacia',?,'test',0) RETURNING id""",rfc,rfc,role)["id"]
        admin=new_user("TEST000101ABC","Administrador")
        supervisor=new_user("TEST000102ABC","Supervisor")
        agent=new_user("TEST000103ABC","Agente")
        other=new_user("TEST000104ABC","Usuario")
        pid=db.one("INSERT INTO projects(name,description,owner) VALUES('QA merge','',?) RETURNING id",root)["id"]
        for uid in (root,admin,supervisor,agent):
            db.run("INSERT INTO members VALUES(?,?)",pid,uid)
        for key,actor in (("root",root),("admin",admin),("supervisor",supervisor),("agent",agent),("other",other)):
            db.run("INSERT INTO sessions VALUES(?,?,?,?)",desk.digest(key),actor,"csrf",now+7200)
            desk.security.record_session(db,desk.digest(key),now,True)

        def ticket(title,client="pemex",state="En atención",start=now):
            iid=desk.issue_lifecycle.create(db,pid,title,"Descripción ficticia","Media",state,root,None,start)
            desk.assign_folio(db,iid,client)
            db.run("INSERT INTO issue_clients VALUES(?,?)",iid,client)
            db.run("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?)",iid,root,"Alta original",start)
            return iid

        keep=ticket("Folio que se conserva",start=now-1400)
        duplicate=ticket("Folio duplicado sintético",start=now-3000)
        incompatible=ticket("Cliente diferente","cnbv")
        terminal=ticket("Folio cerrado",state="Cerrada")
        extra=ticket("Otra posible duplicada")
        db.run("INSERT INTO issue_class(issue,kind,area) VALUES(?,?,?)",keep,"official-sla-8","Redes Farmacia")
        desk.sla_catalog.update(db,dict(db.one("SELECT * FROM issues WHERE id=?",keep),area="",kind=""),
                                "Redes Farmacia","official-sla-8","En atención",root,now-1300,desk.Notice)
        prior=dict(db.one("SELECT * FROM issues WHERE id=?",keep))
        sla=dict(db.one("SELECT * FROM issue_sla WHERE issue=?",keep))
        event=db.one("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?) RETURNING id",
                     duplicate,root,"Nota interna preservada",now-100)["id"]
        db.run("INSERT INTO internal_events VALUES(?)",event)
        fid=db.one("INSERT INTO issue_files(issue,filename,content) VALUES(?,?,?) RETURNING id",
                   duplicate,"prueba.txt",b"archive file")["id"]
        db.conn.commit()

        def call(path, payload=None, key="root", token="csrf", status=200, as_json=True):
            path,_,query=path.partition("?")
            raw=(json.dumps(payload) if as_json else urlencode(dict(csrf=token,**payload))).encode() if payload is not None else b""
            result=[]
            environ=dict(PATH_INFO=path,QUERY_STRING=query,REQUEST_METHOD="POST" if payload is not None else "GET",
                         CONTENT_LENGTH=str(len(raw)),HTTP_COOKIE="desk="+key,HTTP_X_CSRFTOKEN=token,
                         CONTENT_TYPE="application/json" if as_json else "application/x-www-form-urlencoded")
            environ["wsgi.input"]=io.BytesIO(raw)
            page=b"".join(desk.application(environ,lambda s,h:result.append(int(s.split()[0]))))
            assert result==[status],(path,key,result,page[:400])
            return page
        api="/api/admin/incidencias/unir-seleccion"
        def payload(main,*ids):
            return dict(principal=main,confirmed=True,selection=[dict(id=i,version=db.one("SELECT updated FROM issues WHERE id=?",i)["updated"]) for i in (main,*ids)])
        data=payload(keep,duplicate)
        assert b"merge-incident-selection" in call("/incidencias")
        for role in ("admin","supervisor","agent","other"):
            assert b'merge-incident-selection' not in call("/incidencias",key=role)
            call(api,data,key=role,status=403)
        call(api,data,token="incorrecto",status=403)
        stale=payload(keep,duplicate)
        stale["selection"][1]["version"]-=1
        call(api,stale,status=409)
        call(api,payload(keep,duplicate,incompatible),status=400)
        call(api,payload(terminal,duplicate),status=400)
        assert not db.one("SELECT 1 FROM issue_merges")
        original_counts={table:db.one("SELECT COUNT(*) AS n FROM "+table)["n"] for table in ("events","issues","mail_out")}
        assert json.loads(call(api,data))["merged"]==1
        assert dict(db.one("SELECT * FROM issues WHERE id=?",keep))==prior
        assert dict(db.one("SELECT * FROM issue_sla WHERE issue=?",keep))==sla
        assert all(db.one("SELECT COUNT(*) AS n FROM "+table)["n"]==count for table,count in original_counts.items())
        assert db.one("SELECT actor FROM issue_merges WHERE duplicate=?",duplicate)["actor"]==root
        assert b"Folio duplicado sint" not in call("/incidencias?estado=__all_states__")
        assert b"Folio duplicado sint" not in call("/incidencias/gestion-masiva")
        assert duplicate not in {r["id"] for r in bi.records(db,root,True,now)}
        assert b"Folios unidos" in call(f"/incidencias/{keep}?resultado=unida")
        assert b"Nota interna preservada" in call(f"/incidencias/{duplicate}")
        assert call(f"/incidencias/{duplicate}/archivos/{fid}")==b"archive file"
        call(f"/incidencias/{duplicate}",key="other",status=404)
        call(f"/incidencias/{duplicate}/archivos/{fid}",key="other",status=404)
        call(f"/incidencias/{duplicate}",{"body":"No se debe guardar"},status=409,as_json=False)
        call(api,data,status=409)
        call(api,payload(extra,keep),status=409)
        assert not db.one("SELECT 1 FROM mail_out")
        print("PASS permisos, archivo y archivos, BI, atomicidad, sin correos y SLA intacto.")

        mailmain=ticket("Principal de correo")
        maildup=ticket("Duplicada de correo")
        maildifferent=ticket("Otro solicitante")
        for iid,email,thread in ((mailmain,"qa@example.test","principal"),(maildup,"qa@example.test","dup"),(maildifferent,"other@example.test","other")):
            db.run("INSERT INTO mail_threads VALUES(?,?,?)",iid,email,"tag-"+thread)
            db.run("INSERT INTO outlook_threads VALUES(?,?,?)",iid,desk.maildesk.MAILBOX+":"+thread,thread)
        db.conn.commit()
        call(api,payload(mailmain,maildup,maildifferent),status=400)
        assert json.loads(call(api,payload(mailmain,maildup)))["merged"]==1
        message=dict(id="msg-new-dup",conversationId="dup",subject="RE: Duplicada",body={"content":"Respuesta ficticia"},
                     **{"from":{"emailAddress":{"address":"qa@example.test"}}})
        desk.maildesk.receive(db,message)
        assert db.one("SELECT issue FROM issue_chat WHERE message=?","Respuesta ficticia")["issue"]==mailmain
        assert db.one("SELECT message FROM outlook_threads WHERE issue=?",mailmain)["message"]=="principal"
        assert db.one("SELECT message FROM outlook_threads WHERE issue=?",maildup)["message"]=="msg-new-dup"
        print("PASS respuestas entrantes de hilos unidos y separación entre solicitantes.")
        # Regression: a November NAFIN original and a December RE: duplicate
        # from different projects and different requesters, both terminal.
        pid2=db.one("INSERT INTO projects(name,description,owner) VALUES('QA intake','',?) RETURNING id",root)["id"]
        title="NAFIN // Validación de LP// 25112026"
        original=ticket(title,"nafin","Resuelta",now-14*86400)
        repeated=ticket("RE: "+title,"nafin","Cerrada",now-86400)
        wrong=ticket("RE: "+title,"cnbv","Cerrada")
        unrelated=ticket("RE: NAFIN // Otra validación 25112026","nafin","Cerrada")
        active=ticket("RE: "+title,"nafin","En atención")
        unknown=ticket("RE: "+title,"nafin","Cerrada")
        for iid in (repeated,wrong,unrelated,active,unknown):
            db.run("UPDATE issues SET project=? WHERE id=?",pid2,iid)
        db.run("DELETE FROM issue_clients WHERE issue=?",unknown)
        for iid in (original,repeated,wrong,unrelated,active,unknown):
            db.run("INSERT INTO issue_class(issue,kind,area) VALUES(?,?,?)",iid,"","Redes Lista de Precios")
        for iid,email,thread in ((original,"nafin-one@example.test","nafin-one"),(repeated,"nafin-two@example.test","nafin-two")):
            db.run("INSERT INTO mail_threads VALUES(?,?,?)",iid,email,"tag-"+thread)
            db.run("INSERT INTO outlook_threads VALUES(?,?,?)",iid,desk.maildesk.MAILBOX+":"+thread,thread)
        db.conn.commit()
        for iid in (wrong,unrelated,active,unknown):
            call(api,payload(original,repeated,iid),status=400)
            assert not db.one("SELECT 1 FROM issue_merges WHERE duplicate=?",repeated)
        exact_original=dict(db.one("SELECT * FROM issues WHERE id=?",original))
        assert json.loads(call(api,payload(original,repeated)))["merged"]==1
        assert dict(db.one("SELECT * FROM issues WHERE id=?",original))==exact_original
        desk.maildesk.receive(db,dict(id="nafin-two-followup",conversationId="nafin-two",subject="RE: "+title,
            body={"content":"Respuesta privada de segundo remitente"},
            **{"from":{"emailAddress":{"address":"nafin-two@example.test"}}}))
        assert db.one("SELECT issue FROM issue_chat WHERE message=?","Respuesta privada de segundo remitente")["issue"]==repeated
        assert not db.one("SELECT 1 FROM issue_chat WHERE issue=? AND message=?",original,"Respuesta privada de segundo remitente")
        assert dict(db.one("SELECT * FROM issues WHERE id=?",original))==exact_original
        assert not db.one("SELECT 1 FROM mail_out WHERE issue=?",original)
        db.conn.commit()
        local=ticket("RE: "+title,"nafin","Cerrada")
        db.run("INSERT INTO issue_class(issue,kind,area) VALUES(?,?,?)",local,"","Redes Lista de Precios")
        db.run("INSERT INTO mail_threads VALUES(?,?,?)",local,"nafin-three@example.test","tag-nafin-three")
        db.run("INSERT INTO outlook_threads VALUES(?,?,?)",local,desk.maildesk.MAILBOX+":nafin-three","nafin-three")
        db.conn.commit()
        assert json.loads(call(api,payload(original,local)))["merged"]==1
        desk.maildesk.receive(db,dict(id="nafin-three-followup",conversationId="nafin-three",subject="RE: "+title,
            body={"content":"Respuesta de tercer remitente"},
            **{"from":{"emailAddress":{"address":"nafin-three@example.test"}}}))
        assert db.one("SELECT issue FROM issue_chat WHERE message=?","Respuesta de tercer remitente")["issue"]==local
        assert dict(db.one("SELECT * FROM issues WHERE id=?",original))==exact_original
        db.conn.commit()
        print("PASS NAFIN: proyectos y remitentes distintos, mismo cliente/área/asunto, historial aislado y principal intacto.")

        # Three distinct codes as in the reported case: keep their permissions,
        # chats and attachment scopes separate after an operational merge.
        tracked=[ticket(title) for title in ("Principal con código","RE: Duplicado privado 1","RE: Duplicado privado 2")]
        original_messages=["Solo para titular QA principal","Solo para titular QA uno","Solo para titular QA dos"]
        for idx,iid in enumerate(tracked):
            db.run("INSERT INTO public_reports VALUES(?,?,?)",iid,desk.digest("privado-qa-"+str(idx)),"Solicitante sintético")
            db.run("INSERT INTO issue_chat(issue,speaker,message,stamp) VALUES(?,?,?,?)",iid,"Solicitante",original_messages[idx],now)
            db.run("INSERT INTO sessions VALUES(?,?,?,?)",desk.digest("visit-"+str(idx)),None,"csrf",now+7200)
        archive_file=db.one("INSERT INTO issue_files(issue,filename,content) VALUES(?,?,?) RETURNING id",
                            tracked[1],"privado-uno.txt",b"private only")["id"]
        first_chat=db.one("SELECT id FROM issue_chat WHERE issue=?",tracked[1])["id"]
        db.run("INSERT INTO chat_files VALUES(?,?)",first_chat,archive_file)
        db.run("INSERT INTO waiting_public_chats VALUES(?)",tracked[1])
        for idx,iid in enumerate(tracked):
            db.run("INSERT INTO mail_threads VALUES(?,?,?)",iid,f"qa-privado-{idx}@example.test",f"tag-private-{idx}")
            db.run("INSERT INTO outlook_threads VALUES(?,?,?)",iid,desk.maildesk.MAILBOX+":private-"+str(idx),f"private-{idx}")
        db.conn.commit()
        previous_count=db.one("SELECT COUNT(*) AS n FROM mail_out")["n"]
        exact_main=dict(db.one("SELECT * FROM issues WHERE id=?",tracked[0]))
        assert json.loads(call(api,payload(tracked[0],*tracked[1:])))["merged"]==2
        assert dict(db.one("SELECT * FROM issues WHERE id=?",tracked[0]))==exact_main
        assert db.one("SELECT COUNT(*) AS n FROM mail_out")["n"]==previous_count
        assert b"Abrir seguimiento privado de este folio" in call(f"/incidencias/{tracked[1]}")
        assert original_messages[1].encode() in call(f"/incidencias/{tracked[1]}/chat")
        call(f"/incidencias/{tracked[1]}/chat",key="other",status=404)
        for idx in range(3):
            key="visit-"+str(idx)
            call("/consultar",dict(code="privado-qa-"+str(idx)),key=key,status=303,as_json=False)
            page=call("/seguimiento",key=key)
            assert all((msg.encode() in page)==(n==idx) for n,msg in enumerate(original_messages))
            if idx:
                assert b"Principal con c" not in page and b"Tu chat est" not in page
        assert call(f"/seguimiento/archivo/{archive_file}",key="visit-1")==b"private only"
        call(f"/seguimiento/archivo/{archive_file}",key="visit-0",status=404)
        call(f"/seguimiento/archivo/{archive_file}",key="visit-2",status=404)
        public_reply="Nueva respuesta exclusiva del seguimiento uno"
        call("/seguimiento",dict(message=public_reply),key="visit-1",status=303,as_json=False)
        assert public_reply.encode() in call("/seguimiento",key="visit-1")
        assert public_reply.encode() not in call("/seguimiento",key="visit-0")
        assert db.one("SELECT issue FROM issue_chat WHERE message=?",public_reply)["issue"]==tracked[1]
        alerts=lambda: db.one("""SELECT COUNT(*) AS n FROM events e JOIN internal_events x ON x.event=e.id
            WHERE e.issue=? AND e.body LIKE ?""",tracked[0],"Nuevo mensaje en el seguimiento privado%")["n"]
        assert alerts()==1
        call(f"/incidencias/{tracked[1]}/chat",dict(message="Respuesta privada del equipo"),status=303,as_json=False)
        assert b"Respuesta privada del equipo" in call("/seguimiento",key="visit-1")
        assert b"Respuesta privada del equipo" not in call("/seguimiento",key="visit-0")
        desk.maildesk.receive(db,dict(id="mail-private-reply",conversationId="private-1",subject="RE: Privado",
            body={"content":"Correo exclusivo del seguimiento uno"},
            **{"from":{"emailAddress":{"address":"qa-privado-1@example.test"}}}))
        assert db.one("SELECT issue FROM issue_chat WHERE message=?","Correo exclusivo del seguimiento uno")["issue"]==tracked[1]
        assert alerts()==2
        assert db.one("SELECT COUNT(*) AS n FROM mail_out")["n"]==previous_count
        assert dict(db.one("SELECT * FROM issues WHERE id=?",tracked[0]))==exact_main
        db.conn.commit()
        print("PASS 3 códigos aislados, continuidad del chat y correo, y avisos privados al principal.")
        if os.getenv("ASIT_MERGE_BROWSER"):
            import threading
            from wsgiref.simple_server import make_server
            from playwright.sync_api import sync_playwright
            ui_main=ticket("Principal del navegador")
            ui_dup=ticket("Duplicada del navegador")
            for iid in (ui_main,ui_dup):
                db.run("INSERT INTO public_reports VALUES(?,?,?)",iid,desk.digest("browser-"+str(iid)),"Prueba")
            db.conn.commit()
            def local_app(environ, start):
                environ["wsgi.url_scheme"]="https" if desk.PG else "http"
                return desk.application(environ,start)
            with make_server("127.0.0.1",0,local_app) as server, sync_playwright() as pw:
                worker=threading.Thread(target=server.serve_forever,daemon=True)
                worker.start()
                url=f"http://127.0.0.1:{server.server_port}"
                browser=pw.chromium.launch(executable_path=os.getenv("ASIT_CHROMIUM_PATH") or None,args=["--no-sandbox"])
                try:
                    page=browser.new_page(viewport={"width":1280,"height":900})
                    page.context.add_cookies([dict(name="desk",value="root",url=url)])
                    page.goto(url+"/incidencias")
                    welcome=page.locator("#tour-welcome")
                    welcome.wait_for(state="visible")
                    page.locator("#tour-later").click()
                    welcome.wait_for(state="hidden")
                    for iid in (ui_main,ui_dup):
                        page.locator(f'tr[data-id="{iid}"] .incident-row-check').check()
                    page.get_by_role("button",name="Unir incidencias",exact=True).click()
                    page.get_by_label("Folio principal",exact=True).select_option(str(ui_main))
                    page.get_by_label("Confirmo que los demás folios son duplicados.").check()
                    page.get_by_role("button",name="Confirmar unión",exact=True).click()
                    page.wait_for_url("**/incidencias/"+str(ui_main)+"?resultado=unida")
                    assert page.get_by_text("Incidencias unidas correctamente.",exact=False).is_visible()
                    page.get_by_role("link",name="Duplicada del navegador",exact=False).click()
                    assert page.get_by_text("Historial · Solo lectura").is_visible()
                    page.get_by_role("link",name="Abrir seguimiento privado de este folio").click()
                    assert page.get_by_text("Tu código sigue abriendo",exact=False).is_visible()
                    page.goto(url+"/incidencias?estado=__all_states__")
                    assert page.locator(f'tr[data-id="{ui_dup}"]').count()==0
                    print("PASS recorrido real en Chromium: marcar, confirmar, abrir historial y ocultar duplicado.")
                finally:
                    browser.close()
                    server.shutdown()
                    worker.join()
        db.conn.close()

if __name__=="__main__":
    main()
