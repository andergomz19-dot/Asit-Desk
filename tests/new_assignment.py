"""Alta con canalización inicial: WSGI, ACL y SLA sobre SQLite aislado."""
import io
import os
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlencode
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

def main():
    with tempfile.TemporaryDirectory() as tmp:
        os.environ.pop("DATABASE_URL",None)
        os.environ.pop("RAILWAY_ENVIRONMENT_ID",None)
        os.environ.update(SQLITE_PATH=tmp+"/desk.sqlite",ADMIN_RFC="DEMO000101AAA",ADMIN_INITIAL_PASSWORD="SoloPrueba12345")
        import desk
        desk.initialize()
        db=desk.DB()
        db.run("UPDATE users SET first_login=0,department='',department_id=NULL WHERE id=1")
        def user(rfc,name,area,role,active=1):
            return db.one("INSERT INTO users(rfc,name,department,role,password,first_login,active) VALUES(?,?,?,?, 'test',0,?) RETURNING id",rfc,name,area,role,active)["id"]
        tech=user("TEST000101ABC","Técnico válido","Redes Personas Morales","Agente")
        other=user("TEST000102ABC","Sin acceso","Redes Personas Morales","Agente")
        inactive=user("TEST000103ABC","Suspendido","Redes Personas Morales","Agente",0)
        wrong=user("TEST000104ABC","Otra área","Sistemas","Agente")
        requester=user("TEST000105ABC","Solicitante","Redes Personas Morales","Usuario")
        supervisor=user("TEST000107ABC","Supervisor de prueba","Redes Personas Morales","Supervisor")
        now=int(time.time())
        for name,uid in (("admin",1),("tech",tech),("requester",requester),("supervisor",supervisor)):
            db.run("INSERT INTO sessions VALUES(?,?,?,?)",desk.digest(name),uid,"csrf",now+7200);desk.security.record_session(db,desk.digest(name),int(time.time()),True)
        pid=db.one("INSERT INTO projects(name,description,owner) VALUES('Proyecto A','',1) RETURNING id")["id"]
        second=db.one("INSERT INTO projects(name,description,owner) VALUES('Proyecto B','',1) RETURNING id")["id"]
        for uid in (tech,inactive,wrong,requester,supervisor):
            db.run("INSERT INTO members VALUES(?,?)",pid,uid)
        db.run("INSERT INTO members VALUES(?,?)",second,other)
        db.conn.commit()
        path="/incidencias/nueva"
        def call(query=path,data=None,cookie="admin",status=200):
            route,_,qs=query.partition("?")
            body=urlencode(dict(csrf="csrf",**data)).encode() if data is not None else b""
            env=dict(PATH_INFO=route,QUERY_STRING=qs,REQUEST_METHOD="POST" if data is not None else "GET",CONTENT_LENGTH=str(len(body)),HTTP_COOKIE="desk="+cookie,CONTENT_TYPE="application/x-www-form-urlencoded")
            env["wsgi.input"]=io.BytesIO(body)
            result=[]
            raw=b"".join(desk.application(env,lambda s,h:result.append((int(s.split()[0]),dict(h)))))
            assert result[0][0]==status,(query,result,raw[:500])
            return raw,result[0][1]
        assert b'new-assignee' in call(path+"?cliente=general",cookie="supervisor")[0]
        assert b'new-assignee' not in call(path+"?cliente=general",cookie="tech")[0]
        assert b'new-assignee' not in call(path+"?cliente=general",cookie="requester")[0]
        data=dict(cliente="general",project=pid,title="Alta canalizada",impact="Prueba",priority="Alta",area="Redes Personas Morales",assignee=tech,kind="official-sla-16")
        call(data=data,cookie="tech",status=403)
        _,h=call(data=data,cookie="supervisor",status=303)
        iid=int(h["Location"].split("/")[-1])
        issue=db.one("SELECT * FROM issues WHERE id=?",iid)
        assert issue["assignee"]==tech and issue["state"]=="En atención"
        assert db.one("SELECT folio FROM issue_folios WHERE issue=?",iid)["folio"]==f"{iid:05d}"
        assert f"{iid:05d}".encode() in call(h["Location"],cookie="tech")[0]
        assert db.one("SELECT area,kind FROM issue_class WHERE issue=?",iid)["kind"]=="official-sla-16"
        clock=db.one("SELECT * FROM issue_sla WHERE issue=?",iid)
        assert clock["sla_due_at"]-clock["area_assigned_at"]==3*86400
        assert db.one("SELECT e.id FROM events e JOIN internal_events n ON n.event=e.id WHERE e.issue=?",iid)
        # El administrador gestiona todas las áreas, pero no recibe incidencias.
        same_admin=user("TEST000106ABC","Administrador del área","Redes Personas Morales","Administrador")
        db.run("INSERT INTO members VALUES(?,?)",pid,same_admin)
        db.conn.commit()
        for actor in ("supervisor","admin"):
            for candidate in (1,same_admin,wrong):
                call(data=dict(data,assignee=candidate,title="Asignación rechazada"),cookie=actor,status=400)
        directory=desk.triage.directory(db,tech,False,now)
        assert directory["areas"]==["Redes Personas Morales"]
        global_directory=desk.triage.directory(db,1,True,now)
        assert len(global_directory["areas"])>1
        for area,people in global_directory["users"].items():
            assert all(u["id"] not in (str(1),str(same_admin)) for u in people)
        assert {u["id"] for u in global_directory["users"]["Sistemas"] if u["project"]==str(pid)}=={str(wrong)}
        _,h=call(data=dict(data,area="Sistemas",kind="",assignee=wrong,title="Canalización fuera del departamento"),cookie="supervisor",status=303)
        assert db.one("SELECT assignee FROM issues WHERE id=?",int(h["Location"].split("/")[-1]))["assignee"]==wrong
        _,h=call(data=dict(data,area="Sistemas",kind="",assignee=wrong,title="Asignación administrativa"),cookie="admin",status=303)
        assert db.one("SELECT assignee FROM issues WHERE id=?",int(h["Location"].split("/")[-1]))["assignee"]==wrong
        route="/incidencias/"+str(iid)
        version=db.one("SELECT updated FROM issues WHERE id=?",iid)["updated"]
        for candidate in (1,same_admin,wrong):
            call(route,data=dict(action="assign",assignee=candidate,version=version),status=400)
        call(route,data=dict(action="assign",assignee=tech,version=version),status=303)
        call("/chat-interno/"+str(same_admin),data=dict(assignment=iid),status=404)
        call("/chat-interno/"+str(wrong),data=dict(assignment=iid),status=404)
        # The technician has a session but no recorded active presence.
        assert desk.triage.presence(db,now).get(tech,"offline")=="offline"
        raw,_=call("/chat-interno/"+str(tech),cookie="admin")
        assert b'data-chat-tip="Asignar incidencia"' in raw
        call("/chat-interno/"+str(tech),data=dict(assignment=iid),cookie="admin",status=303)
        assert db.one("SELECT assignee FROM issues WHERE id=?",iid)["assignee"]==tech
        assert db.one("SELECT m.id FROM staff_messages m JOIN staff_chat_assignments a ON a.message=m.id WHERE a.issue=? AND m.recipient=?",iid,tech)

        count=db.one("SELECT COUNT(*) AS n FROM issues")["n"]
        for change in (dict(assignee=other),dict(assignee=inactive),dict(assignee=wrong),dict(area=""),dict(kind="official-sla-1")):
            call(data=dict(data,**change),cookie="supervisor",status=400)
        call(data=dict(data,project=second),cookie="supervisor",status=400)
        assert call("/proyectos/"+str(second),cookie="supervisor")[0]
        call(data=data,cookie="requester",status=403)
        assert db.one("SELECT COUNT(*) AS n FROM issues")["n"]==count
        db.run("DELETE FROM members WHERE project=? AND uid=?",pid,supervisor)
        db.conn.commit()
        _,h=call(data=dict(data,area="",kind="",assignee="",title="Alta sin canalización"),cookie="requester",status=303)
        pending=int(h["Location"].split("/")[-1])
        assert db.one("SELECT assignee FROM issues WHERE id=?",pending)["assignee"] is None
        assert not db.one("SELECT issue FROM issue_sla WHERE issue=?",pending)
        assert db.one("SELECT folio FROM issue_folios WHERE issue=?",pending)["folio"]==f"{pending:05d}"
        # Un cliente conocido conserva su serie y no consume consecutivos de soporte.
        _,h=call(data=dict(data,cliente="pemex",area="",kind="",assignee="",title="Solicitud PEMEX"),cookie="admin",status=303)
        client_issue=int(h["Location"].split("/")[-1])
        assert db.one("SELECT folio FROM issue_folios WHERE issue=?",client_issue)["folio"]==f"{client_issue:05d}"
        # Simular folio antiguo y comprobar que no se renumera al inicializar.
        db.run("UPDATE issue_folios SET folio='#GENINS-00099' WHERE issue=?",iid)
        db.conn.commit()
        db.conn.close()
        desk.initialize()
        db=desk.DB()
        assert db.one("SELECT folio FROM issue_folios WHERE issue=?",iid)["folio"]==f"{iid:05d}"
        assert db.one("SELECT folio FROM issue_folio_history WHERE issue=? AND folio=?",iid,"#GENINS-00099")
        _,h=call(data=dict(data,area="",kind="",assignee="",title="Soporte posterior"),cookie="admin",status=303)
        assert db.one("SELECT folio FROM issue_folios WHERE issue=?",int(h["Location"].split("/")[-1]))["folio"]==f"{int(h['Location'].split('/')[-1]):05d}"
        # Deletion is admin-only, requires exact folio, reason and current version.
        delete_path="/incidencias/"+str(iid)+"/eliminar"
        v=db.one("SELECT updated FROM issues WHERE id=?",iid)["updated"]
        payload=dict(version=v,confirmacion=f"{iid:05d}",motivo="Duplicado de prueba")
        # Individual deletion moved to detail; the table exposes bulk actions.
        detail_path="/incidencias/"+str(iid)
        assert delete_path.encode() in call(detail_path,cookie="admin")[0]
        assert delete_path.encode() not in call(detail_path,cookie="tech")[0]
        assert b'id="delete-incident-selection"' in call("/incidencias",cookie="admin")[0]
        assert b'id="delete-incident-selection"' not in call("/incidencias",cookie="tech")[0]
        confirm_page=call(delete_path)[0]
        assert b'Eliminar incidencia #' in confirm_page
        assert b'name="confirmacion"' in confirm_page and b'name="version"' in confirm_page
        assert b'name="motivo"' in confirm_page and b'type="submit"' in confirm_page
        call(delete_path,cookie="tech",status=403)
        call(delete_path,data=payload,cookie="tech",status=403)
        call(delete_path,data=payload,cookie="requester",status=403)
        call(delete_path,data=dict(payload,confirmacion="incorrecto"),status=400)
        call(delete_path,data=dict(payload,version=v-1),status=409)
        assert db.one("SELECT id FROM issues WHERE id=?",iid)
        file_id=db.one("INSERT INTO issue_files(issue,filename,content) VALUES(?,?,?) RETURNING id",iid,"prueba.txt",b"Prueba")["id"]
        db.run("INSERT INTO internal_files VALUES(?)",file_id)
        db.conn.commit()
        call(delete_path,data=payload,status=303)
        assert not db.one("SELECT id FROM issues WHERE id=?",iid)
        assert not db.one("SELECT issue FROM issue_sla WHERE issue=?",iid)
        assert not db.one("SELECT issue FROM issue_files WHERE issue=?",iid)
        assert not db.one("SELECT issue FROM staff_chat_assignments WHERE issue=?",iid)
        assert not db.one("SELECT issue FROM issue_folio_history WHERE issue=?",iid)
        assert db.one("SELECT reason FROM deleted_issues WHERE issue=?",iid)["reason"]=="Duplicado de prueba"
        assert db.one("SELECT id FROM activity WHERE action=?",f"Eliminación de incidencia {iid:05d}")
        call("/incidencias/"+str(iid),status=404)
        # Eliminate a mail ticket and its queued reply; leave Graph deduplication intact.
        desk.maildesk.receive(db,dict(id="delete-mail",conversationId="delete-thread",subject="Solicitud para eliminar",body=dict(content="Texto de prueba"),**{"from":{"emailAddress":{"address":"prueba@example.test"}}}))
        mail=db.one("SELECT id,updated FROM issues WHERE title=?","Solicitud para eliminar")
        mid=mail["id"]
        db.conn.commit()
        call("/incidencias/"+str(mid)+"/eliminar",data=dict(version=mail["updated"],confirmacion=f"{mid:05d}",motivo="Prueba correo"),status=303)
        assert not db.one("SELECT issue FROM mail_out WHERE issue=?",mid)
        assert not db.one("SELECT issue FROM public_reports WHERE issue=?",mid)
        assert db.one("SELECT message FROM mail_seen WHERE message=?","delete-mail")
        _,h=call(data=dict(data,area="",kind="",assignee="",title="Folio no reutilizado"),cookie="admin",status=303)
        assert int(h["Location"].split("/")[-1])>mid
        # A correctly routed mail ticket needs only the solution in the closure form.
        desk.maildesk.receive(db,dict(id="resolution-mail",conversationId="resolution-thread",subject="Respuesta de prueba",body=dict(content="Solicitud de prueba"),**{"from":{"emailAddress":{"address":"prueba@example.test","name":"María Pérez"}}}))
        ticket=db.one("SELECT id,updated FROM issues WHERE title=?","Respuesta de prueba")
        rid=ticket["id"]
        db.run("UPDATE issues SET project=?,assignee=?,state='En atención' WHERE id=?",pid,tech,rid)
        db.run("INSERT INTO issue_clients(issue,client) VALUES(?,?) ON CONFLICT(issue) DO UPDATE SET client=excluded.client",rid,"pemex")
        db.run("INSERT INTO issue_class(issue,kind,area) VALUES(?,?,?) ON CONFLICT(issue) DO UPDATE SET kind=excluded.kind,area=excluded.area",rid,"official-sla-16","Redes Personas Morales")
        db.conn.commit()
        # Empty or whitespace-only responses must never close a ticket or enqueue mail.
        before=db.one("SELECT COUNT(*) AS n FROM mail_out WHERE issue=?",rid)["n"]
        for target in ("Resuelta","Cerrada"):
            for empty in ("","   "):
                call("/incidencias/"+str(rid),data=dict(version=ticket["updated"],state=target,body=empty,closure_solution="solution-type-cliente"),cookie="tech",status=400)
        assert db.one("SELECT state FROM issues WHERE id=?",rid)["state"]=="En atención"
        assert db.one("SELECT COUNT(*) AS n FROM mail_out WHERE issue=?",rid)["n"]==before
        assert not db.one("SELECT issue FROM issue_closure WHERE issue=?",rid)
        response="Se corrigió la solicitud y se adjunta evidencia."
        boundary="ASIT-test-boundary"
        parts=[]
        for key,value in dict(csrf="csrf",version=ticket["updated"],state="Resuelta",body=response,closure_solution="solution-type-cliente").items():
            parts.append(("--"+boundary+"\r\nContent-Disposition: form-data; name=\""+key+"\"\r\n\r\n"+str(value)+"\r\n").encode())
        parts.append(("--"+boundary+"\r\nContent-Disposition: form-data; name=\"files\"; filename=\"evidencia.txt\"\r\nContent-Type: text/plain\r\n\r\n").encode()+b"evidencia\r\n")
        raw=b"".join(parts)+("--"+boundary+"--\r\n").encode()
        def submit_resolution(expected):
            env=dict(PATH_INFO="/incidencias/"+str(rid),QUERY_STRING="",REQUEST_METHOD="POST",CONTENT_LENGTH=str(len(raw)),HTTP_COOKIE="desk=admin",CONTENT_TYPE="multipart/form-data; boundary="+boundary)
            env["wsgi.input"]=io.BytesIO(raw)
            got=[]
            result=b"".join(desk.application(env,lambda s,h:got.append(int(s.split()[0]))))
            assert got==[expected],(got,result[:500])
        submit_resolution(303)
        assert db.one("SELECT state FROM issues WHERE id=?",rid)["state"]=="Resuelta"
        closed=db.one("SELECT * FROM issue_closure WHERE issue=?",rid)
        assert closed["client"]=="pemex" and closed["resolver"]==tech and closed["description"]==response
        assert closed["solution_name"]=="Cliente" and closed["request_type"]=="CLIENTE"
        outgoing=db.one("SELECT id,body FROM mail_out WHERE issue=? AND body LIKE ?",rid,"%"+response+"%")
        assert "Nuevo estado: Resuelta" in outgoing["body"]
        assert outgoing and db.one("SELECT f.filename,f.content FROM outbox_files x JOIN issue_files f ON f.id=x.file WHERE x.outgoing=?",outgoing["id"])["filename"]=="evidencia.txt"
        assert db.one("SELECT message FROM issue_chat WHERE issue=? AND message=?",rid,response)
        linked=db.one("""SELECT e.id,f.id AS file,f.filename FROM events e JOIN event_files x ON x.event=e.id
            JOIN issue_files f ON f.id=x.file WHERE e.issue=? AND e.body LIKE ?""",rid,"%"+response+"%")
        assert linked["filename"]=="evidencia.txt"
        html=call("/incidencias/"+str(rid))[0]
        assert "María Pérez".encode() in html and b"prueba@example.test" in html
        assert ("/incidencias/"+str(rid)+"/archivos/"+str(linked["file"])+"?ver=1").encode() in html
        assert "resuelta correctamente".encode() in call("/incidencias?resultado=resuelta&folio="+str(rid))[0]
        submit_resolution(409)
        assert db.one("SELECT COUNT(*) AS n FROM mail_out WHERE issue=? AND body LIKE ?",rid,"%"+response+"%")["n"]==1
        # Reopening by an email reply generates exactly one status notification.
        incoming=dict(id="resolution-reopen",conversationId="resolution-thread",subject="Respuesta de prueba",body=dict(content="Necesito apoyo adicional"),**{"from":{"emailAddress":{"address":"prueba@example.test"}}})
        desk.maildesk.receive(db,incoming)
        desk.maildesk.receive(db,incoming)
        db.conn.commit()
        assert db.one("SELECT state FROM issues WHERE id=?",rid)["state"]=="En atención"
        def status_count(issue,state):
            return db.one("SELECT COUNT(*) AS n FROM mail_out WHERE issue=? AND body LIKE ?",issue,"%Nuevo estado: "+state+"%")["n"]
        assert status_count(rid,"En atención")==1
        # Internal comments are never exposed in the status notice.
        v=db.one("SELECT updated FROM issues WHERE id=?",rid)["updated"]
        call("/incidencias/"+str(rid),data=dict(version=v,state="En espera",body="Nota privada de prueba",mode="internal"),status=303)
        assert status_count(rid,"En espera")==1
        assert not db.one("SELECT id FROM mail_out WHERE issue=? AND body LIKE ?",rid,"%Nota privada de prueba%")
        v=db.one("SELECT updated FROM issues WHERE id=?",rid)["updated"]
        call("/incidencias/"+str(rid),data=dict(version=v,state="En espera",body="Sin cambio",mode="internal"),status=303)
        assert status_count(rid,"En espera")==1
        # Registered requesters with email receive notices without an Outlook thread.
        db.run("UPDATE users SET email=? WHERE id=?","solicitante@example.test",requester)
        db.conn.commit()
        v=db.one("SELECT updated FROM issues WHERE id=?",pending)["updated"]
        call("/incidencias/"+str(pending),data=dict(version=v,state="Escalada",body="Nota privada",mode="internal"),status=303)
        assert status_count(pending,"Escalada")==1
        assert db.one("SELECT address FROM mail_threads WHERE issue=?",pending)["address"]=="solicitante@example.test"
        assert not db.one("SELECT issue FROM outlook_threads WHERE issue=?",pending)
        # All effective updates notify once; private drafts and no-op updates do not.
        def mail_count(issue):
            return db.one("SELECT COUNT(*) AS n FROM mail_out WHERE issue=?",issue)["n"]
        def quick_update(field,val,expected=200):
            import json
            current=db.one("SELECT updated FROM issues WHERE id=?",rid)["updated"]
            raw=json.dumps(dict(campo=field,valor=val,version=current)).encode()
            env=dict(PATH_INFO="/incidencias/"+str(rid)+"/quick-update",QUERY_STRING="",REQUEST_METHOD="POST",
                     CONTENT_LENGTH=str(len(raw)),CONTENT_TYPE="application/json",HTTP_X_CSRFTOKEN="csrf",HTTP_COOKIE="desk=admin")
            env["wsgi.input"]=io.BytesIO(raw)
            got=[]
            data=b"".join(desk.application(env,lambda s,h:got.append(int(s.split()[0]))))
            assert got==[expected],(got,data)
        n=mail_count(rid)
        p=db.one("SELECT priority FROM issues WHERE id=?",rid)["priority"]
        next_priority="Crítica" if p!="Crítica" else "Baja"
        quick_update("prioridad",next_priority)
        assert mail_count(rid)==n+1
        assert db.one("SELECT id FROM mail_out WHERE issue=? AND body LIKE ?",rid,"%Prioridad:%")
        quick_update("prioridad",next_priority)
        assert mail_count(rid)==n+1
        quick_update("responsable","")
        assert mail_count(rid)==n+2
        quick_update("responsable",str(tech))
        assert mail_count(rid)==n+3
        quick_update("kind","")
        assert mail_count(rid)==n+4
        quick_update("kind","official-sla-16")
        assert mail_count(rid)==n+5
        quick_update("area","Sistemas")
        assert mail_count(rid)==n+6
        quick_update("area","Sistemas")
        assert mail_count(rid)==n+6
        v=db.one("SELECT updated FROM issues WHERE id=?",rid)["updated"]
        detail="/incidencias/"+str(rid)
        assert b"Destino de la respuesta" not in call(detail)[0]
        call(detail,data=dict(version=v,state="En espera",body="Borrador no enviado",action="draft"),status=303)
        assert mail_count(rid)==n+6
        call(detail,data=dict(version=v,state="En espera",body="Seguimiento visible sin cambio de estado"),status=303)
        assert mail_count(rid)==n+7
        assert db.one("SELECT id FROM mail_out WHERE issue=? AND body LIKE ?",rid,"%Seguimiento visible sin cambio de estado%")
        call(detail+"/chat",data=dict(message="Mensaje adicional de soporte"),status=303)
        assert mail_count(rid)==n+8
        assert db.one("SELECT id FROM mail_out WHERE issue=? AND body LIKE ?",rid,"%Mensaje adicional de soporte%")
        v=db.one("SELECT updated FROM issues WHERE id=?",rid)["updated"]
        call(detail,data=dict(version=v,state="En espera",body="Seguimiento privado anterior",mode="internal"),status=303)
        assert mail_count(rid)==n+8
        # Initial receipt for an authenticated requester with a registered email.
        _,new_headers=call(data=dict(data,area="",kind="",assignee="",title="Alta con confirmación"),cookie="requester",status=303)
        created_id=int(new_headers["Location"].split("/")[-1])
        assert mail_count(created_id)==1
        detail_html=call("/incidencias/"+str(created_id),cookie="requester")[0]
        assert b"Solicitante" in detail_html and b"solicitante@example.test" in detail_html
        assert db.one("SELECT body FROM mail_out WHERE issue=?",created_id)["body"].startswith("ASIT DESK · Registro")
        # BI forwards route to the active prices area even with unrelated words.
        desk.sla_catalog.department(db,"Redes Lista de Precios")
        forwarded=dict(id="bi-forward",conversationId="bi-thread",subject="Consulta sin palabras de precios",
            body=dict(content="El sistema no responde"),internetMessageHeaders=[dict(name="X-MS-Exchange-Inbox-Rules-Loop",value="incidencias.bi@amhi.mx")],
            **{"from":{"emailAddress":{"address":"cliente@example.test","name":"Cliente Prueba"}}})
        forwarded["internetMessageId"]="<bi-message@example.test>"
        forwarded["internetMessageHeaders"]=[dict(name="X-MS-Exchange-ForwardingLoop",value="incidencias.bi@amhi.mx;53bb1ab7-edea-4e35-8c3f-e395807764bf")]
        desk.maildesk.receive(db,forwarded)
        desk.maildesk.receive(db,forwarded)
        desk.maildesk.receive(db,dict(forwarded,id="bi-direct-copy",conversationId="other-mailbox-thread"),mailbox="incidencias.bi@amhi.mx",forced_area="Redes Lista de Precios")
        bi_issue=db.one("SELECT i.id,c.area FROM issues i JOIN issue_class c ON c.issue=i.id WHERE i.title=?",forwarded["subject"])
        assert bi_issue["area"]=="Redes Lista de Precios"
        assert db.one("SELECT COUNT(*) AS n FROM issues WHERE title=?",forwarded["subject"])["n"]==1
        assert db.one("SELECT address FROM mail_threads WHERE issue=?",bi_issue["id"])["address"]=="cliente@example.test"
        original=dict(forwarded,id="dual-general",conversationId="dual-general-thread",subject="Dual copy",internetMessageId="<dual-copy@example.test>",internetMessageHeaders=[],body=dict(content="Consulta"))
        desk.maildesk.receive(db,original)
        original_id=db.one("SELECT id FROM issues WHERE title=?","Dual copy")["id"]
        desk.maildesk.receive(db,dict(original,id="dual-bi",conversationId="dual-bi-thread"),mailbox="incidencias.bi@amhi.mx",forced_area="Redes Lista de Precios")
        assert db.one("SELECT COUNT(*) AS n FROM issues WHERE title=?","Dual copy")["n"]==1
        assert db.one("SELECT area FROM issue_class WHERE issue=?",original_id)["area"]=="Redes Lista de Precios"
        desk.maildesk.receive(db,dict(original,id="dual-distinct",conversationId="dual-distinct-thread",internetMessageId="<different@example.test>"))
        assert db.one("SELECT COUNT(*) AS n FROM issues WHERE title=?","Dual copy")["n"]==2
        assert desk.notifications.latest_new_issue(db,1,True,True)>=original_id
        assert desk.notifications.latest_new_issue(db,requester,False,False)==0
        assert any(a["kind"]=="new_issue" and a["ref"]==original_id for a in desk.notifications.browser_feed(db,1,True,True,True,int(time.time())))
        assert not any(a["kind"]=="new_issue" for a in desk.notifications.browser_feed(db,requester,False,False,False,int(time.time())))
        wrapper=dict(id="bi-wrapper",conversationId="bi-wrapper-thread",subject="Consulta reenviada sin prefijo",body=dict(content="Consulta"),**{"from":{"emailAddress":{"address":"incidencias.bi@amhi.mx"}}})
        desk.maildesk.receive(db,wrapper)
        wrapper_id=db.one("SELECT id FROM issues WHERE title=?",wrapper["subject"])["id"]
        assert db.one("SELECT area FROM issue_class WHERE issue=?",wrapper_id)["area"]=="Redes Lista de Precios"
        assert not db.one("SELECT id FROM mail_out WHERE issue=?",wrapper_id)
        desk.maildesk.receive(db,dict(wrapper,id="bi-loop",subject="RV: ASIT DESK · Solicitud 123"))
        assert not db.one("SELECT id FROM issues WHERE title=?","RV: ASIT DESK · Solicitud 123")
        db.conn.commit()
        # Historical import keeps original IDs and requester, prevents repeats, and sends no alerts.
        import csv,zoho_import
        sample=io.StringIO(newline="")
        fields=["Request ID","Duplicate IDs","Subject","Requester Name","Created Date","Description","Technician","Status","Last Updated Time","Priority","CLIENTE PERSONALIZADO","GRUPO"]
        writer=csv.DictWriter(sample,fieldnames=fields);writer.writeheader()
        writer.writerow(dict(zip(fields,["903","904","Historial Zoho prueba","Solicitante Prueba","2026-11-19 10:00:00","Descripción histórica","-","Detenido","2026-11-20 10:00:00","-","CNBV","Monto 0"])))
        prepared=zoho_import.parse(sample.getvalue().encode(),desk.Notice)
        plan=zoho_import.plan(db,prepared,desk.Notice)
        assert plan[0]["decision"]=="Importar"
        count,_=zoho_import.apply(db,plan,1,int(time.time()),desk.Notice)
        assert count==1
        zi=db.one("SELECT issue FROM zoho_imports WHERE source_id=?","903")["issue"]
        assert db.one("SELECT issue FROM zoho_imports WHERE source_id=?","904")["issue"]==zi
        assert db.one("SELECT state FROM issues WHERE id=?",zi)["state"]=="En espera"
        assert db.one("SELECT name FROM mail_requester_names WHERE issue=?",zi)["name"]=="Solicitante Prueba"
        assert not db.one("SELECT issue FROM issue_new_notices WHERE issue=?",zi)
        assert not db.one("SELECT issue FROM mail_out WHERE issue=?",zi)
        assert zoho_import.apply(db,plan,1,int(time.time()),desk.Notice)[0]==0
        db.conn.commit()
        assert b"Referencia de origen" in call("/incidencias/"+str(zi))[0]
        assert b"Importar historial" in call("/incidencias/importar-zoho")[0]
        call("/incidencias/importar-zoho",cookie="requester",status=403)
        historical=io.StringIO(newline="")
        historical_fields=fields+["Resolved Time","Completed Date","Resolution","Resolution submitted by"]
        writer=csv.DictWriter(historical,fieldnames=historical_fields);writer.writeheader()
        for sid,status in (("950","Resuelto"),("951","Cerrado")):
            writer.writerow(dict(zip(historical_fields,[sid,"","Historico prueba "+sid,"Solicitante Prueba","2026-11-19 10:00:00","Descripción histórica","-",status,"2026-11-20 10:00:00","-","CNBV","Monto 0","2026-11-20 09:00:00" if status=="Resuelto" else "-","2026-11-20 10:00:00","Respuesta original de prueba","Tecnico externo"])))
        terminal_plan=zoho_import.plan(db,zoho_import.parse(historical.getvalue().encode(),desk.Notice),desk.Notice)
        assert zoho_import.apply(db,terminal_plan,1,int(time.time()),desk.Notice)[0]==2
        for sid,state in (("950","Resuelta"),("951","Cerrada")):
            iid=db.one("SELECT issue FROM zoho_imports WHERE source_id=?",sid)["issue"]
            assert db.one("SELECT state FROM issues WHERE id=?",iid)["state"]==state
            clock=db.one("SELECT * FROM issue_sla WHERE issue=?",iid)
            assert clock["resolved_at"]==next(p["finished"] for p in terminal_plan if p["source"]==sid)
            assert clock["sla_due_at"] is None and clock["area_assigned_at"] is None
            assert not db.one("SELECT issue FROM issue_new_notices WHERE issue=?",iid)
            assert not db.one("SELECT issue FROM mail_out WHERE issue=?",iid)
            assert not db.one("SELECT issue FROM resolutions WHERE issue=?",iid)
        assert zoho_import.apply(db,terminal_plan,1,int(time.time()),desk.Notice)[0]==0
        db.conn.commit()
        # Incoming files must remain downloadable and not duplicate on repeated delivery.
        incoming_file=dict(id="attachment-test",conversationId="attachment-thread",subject="Prueba adjunto entrante",
                           body=dict(content="Archivo de prueba"),**{"from":{"emailAddress":{"address":"prueba@example.test"}}})
        evidence=b"contenido de prueba"
        desk.maildesk.receive(db,incoming_file,[("CambioEAN.xlsx",evidence)])
        desk.maildesk.receive(db,incoming_file,[("CambioEAN.xlsx",evidence)])
        aid=db.one("SELECT id FROM issues WHERE title=?",incoming_file["subject"])["id"]
        db.conn.commit()
        assert db.one("SELECT COUNT(*) AS n FROM issue_files WHERE issue=?",aid)["n"]==1
        saved=db.one("SELECT id,filename,content FROM issue_files WHERE issue=?",aid)
        assert saved["filename"]=="CambioEAN.xlsx" and bytes(saved["content"])==evidence
        assert db.one("SELECT file FROM chat_files WHERE file=?",saved["id"])
        assert db.one("SELECT file FROM event_files WHERE file=?",saved["id"])
        assert b"CambioEAN.xlsx" in call("/incidencias/"+str(aid))[0]
        desk.maildesk.receive(db,dict(incoming_file,id="attachment-reply"),[("Seguimiento.xlsx",evidence)])
        db.conn.commit()
        assert db.one("SELECT COUNT(*) AS n FROM issue_files WHERE issue=?",aid)["n"]==2
        # Historical recovery uses the original message and preserves the existing folio.
        import base64
        legacy_message=dict(incoming_file,id="attachment-legacy",conversationId="legacy-thread",subject="Adjunto histórico")
        desk.maildesk.receive(db,legacy_message)
        legacy=db.one("SELECT id FROM issues WHERE title=?",legacy_message["subject"])["id"]
        db.run("DELETE FROM mail_attachment_scans WHERE message=?",legacy_message["id"])
        db.run("DELETE FROM mail_attachment_scans_v2 WHERE message=?",legacy_message["id"])
        db.conn.commit()
        original_graph=desk.maildesk.graph
        def attachment_graph(url,token):
            if url.endswith("?$select=id,conversationId,from,hasAttachments"):
                return dict(legacy_message,hasAttachments=True)
            if "/attachments?" in url:
                return {"value":[{"id":"file-test","name":"Original.xlsx","size":len(evidence),"isInline":False,"@odata.type":"#microsoft.graph.fileAttachment"}]}
            if url.endswith("/attachments/file-test"):
                return {"contentBytes":base64.b64encode(evidence).decode()}
            raise AssertionError(url)
        desk.maildesk.graph=attachment_graph
        try:
            desk.maildesk.recover_attachments(db,"test")
            desk.maildesk.recover_attachments(db,"test")
        finally:
            desk.maildesk.graph=original_graph
        assert db.one("SELECT COUNT(*) AS n FROM issue_files WHERE issue=?",legacy)["n"]==1
        assert bytes(db.one("SELECT content FROM issue_files WHERE issue=?",legacy)["content"])==evidence
        lv=db.one("SELECT updated FROM issues WHERE id=?",legacy)["updated"]
        call("/incidencias/"+str(legacy)+"/eliminar",data=dict(version=lv,confirmacion=f"{legacy:05d}",motivo="Prueba recuperación"),status=303)
        assert not db.one("SELECT issue FROM mail_attachment_scans WHERE issue=?",legacy)
        # Inline-only Outlook messages have hasAttachments=false; store a
        # byte-verified image, and backfill a previously scanned message.
        from unittest.mock import patch
        png=base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jSxkAAAAASUVORK5CYII=")
        inline_message=dict(incoming_file,id="inline-only",conversationId="inline-thread",subject="Imagen pegada",hasAttachments=False)
        def inline_graph(url,token):
            if "/attachments?" in url:return {"value":[{"id":"inline-png","name":"captura.png","size":len(png),"isInline":True,"@odata.type":"#microsoft.graph.fileAttachment"}]}
            if url.endswith("/attachments/inline-png"):return {"contentBytes":base64.b64encode(png).decode(),"isInline":True,"contentId":"captura"}
            return inline_message
        with patch.object(desk.maildesk,"graph",side_effect=inline_graph):
            files,skipped=desk.maildesk.fetch_attachments(inline_message["id"],"fake")
            assert files==[("captura.png",png,True)] and not skipped
            desk.maildesk.receive(db,inline_message,files,skipped)
            inline_id=db.one("SELECT id FROM issues WHERE title=?","Imagen pegada")["id"]
            db.conn.commit()
            fid=db.one("SELECT f.id FROM issue_files f JOIN mail_inline_images m ON m.file=f.id WHERE f.issue=?",inline_id)["id"]
            assert b"Im" in call("/incidencias/"+str(inline_id))[0]
            assert ('src="/incidencias/'+str(inline_id)+'/archivos/'+str(fid)+'?ver=1"').encode() in call("/incidencias/"+str(inline_id))[0]
            assert call("/incidencias/"+str(inline_id)+"/archivos/"+str(fid)+"?ver=1")[0]==png
            # Historical repair must not create duplicate files.
            db.run("DELETE FROM mail_attachment_scans_v2 WHERE message=?",inline_message["id"])
            db.conn.commit()
            desk.maildesk.recover_inline_history(db,"fake")
            desk.maildesk.recover_inline_history(db,"fake")
            assert db.one("SELECT COUNT(*) AS n FROM issue_files WHERE issue=?",inline_id)["n"]==1
        # The closure catalogue must be derived from the ticket and live IAM.
        db.run("INSERT INTO projects(name,description,owner) VALUES('PEMEX','',1),('Nacional Financiera','',1)")
        db.run("INSERT INTO closure_options(code,category,name,normalized,active) VALUES('obsolete-area','area','Área obsoleta','área obsoleta',1)")
        db.run("UPDATE issues SET assignee=NULL WHERE id=?",rid)
        db.run("UPDATE issue_class SET area=?,kind=? WHERE issue=?","Redes Personas Morales","official-sla-16",rid)
        db.conn.commit()
        desk.closure_catalog.install(db)
        db.conn.commit()
        assert db.one("SELECT active FROM closure_options WHERE code='obsolete-area'")["active"]==0
        assert set(desk.closure_catalog.client_options(db))==set(desk.CLIENTS)|{"general"}
        scope=dict(id=rid,project=pid,client_key="pemex",project_name="PEMEX",area="Redes Personas Morales",kind="official-sla-16",assignee=None)
        catalog=desk.closure_catalog.directory(db,1,scope)
        assert catalog["clients"]=={"pemex":"PEMEX"}
        assert [a["name"] for a in catalog["areas"]]==["Redes Personas Morales"]
        assert {u["id"] for u in catalog["people"]}=={tech}
        assert desk.closure_catalog.directory(db,1,dict(scope,area="Área obsoleta"))["people"]==[]
        db.run("INSERT INTO user_permissions(uid,permission,enabled) VALUES(?,'manage',0)",tech)
        assert desk.closure_catalog.directory(db,1,scope)["people"]==[]
        db.run("DELETE FROM user_permissions WHERE uid=? AND permission='manage'",tech)
        db.conn.commit()
        v=db.one("SELECT updated FROM issues WHERE id=?",rid)["updated"]
        closure=dict(version=v,state="Resuelta",body="Solución validada",closure_solution="solution-type-cliente",closure_resolver=str(tech))
        call("/incidencias/"+str(rid),data=dict(closure,closure_client="nafin"),status=400)
        for invalid in (1,other,inactive,wrong,requester):
            call("/incidencias/"+str(rid),data=dict(closure,closure_resolver=str(invalid)),status=400)
        call("/incidencias/"+str(rid),data=closure,status=303)
        assert db.one("SELECT resolver FROM issue_closure WHERE issue=?",rid)["resolver"]==tech
        # A ticket without a registered email must still be operable.
        no_address=int(h["Location"].split("/")[-1])
        assert desk.maildesk.queue_status(db,no_address,"Nueva","En atención") is None
        # A CC shares only the new response, without granting access to the ticket.
        import json
        from unittest.mock import patch
        for fixture in (tech,other,inactive,wrong):
            db.run("UPDATE users SET email=? WHERE id=?",f"cc-test-{fixture}@example.test",fixture)
        db.conn.commit()
        detail="/incidencias/"+str(rid)
        lookup=detail+"/cc-sugerencias?q="
        raw,headers=call(lookup+"cc-test")
        assert json.loads(raw)=={"suggestions":[{"name":"Técnico válido","email":f"cc-test-{tech}@example.test"}],"corporate":False,"directory_status":"unconnected"}
        assert "no-store" in headers["Cache-Control"]
        assert json.loads(call(lookup+"c")[0])=={"suggestions":[],"corporate":False,"directory_status":"query"}
        assert json.loads(call(lookup+"%25%25")[0])=={"suggestions":[],"corporate":False,"directory_status":"query"}
        call(lookup+"cc-test",cookie="requester",status=403)
        version=db.one("SELECT updated FROM issues WHERE id=?",rid)["updated"]
        reply=dict(version=version,state="Resuelta",body="Respuesta CC sin historial",action="send")
        for invalid in ("PruEBa@example.test","dos@example.test,correo-invalido","incidencias.bi@amhi.mx","x@no_domain"):
            call(detail,data=dict(reply,cc_email=invalid),status=400)
        for mode in (dict(action="draft"),dict(action="assign"),dict(mode="internal"),dict(body=""),dict(body="https://portal.asitdesk.com.mx/consultar#privado")):
            call(detail,data=reply|mode|{"cc_email":"copia@example.test"},status=400)
        assert not db.one("SELECT address FROM mail_out_copies")
        call(detail,data=dict(reply,cc_email="copia@example.test"),status=303)
        record=db.one("""SELECT o.id,o.body,c.address FROM mail_out_copies c JOIN mail_out o ON o.id=c.outgoing
             WHERE o.issue=?""",rid)
        assert record["address"]=="copia@example.test" and reply["body"] in record["body"]
        assert "Solicitud de prueba" not in record["body"] and "https:" not in record["body"]
        assert not db.one("SELECT 1 FROM users WHERE email=?","copia@example.test")
        # Deliver a normal same-thread Outlook reply and a separate current-response-only copy.
        db.run("INSERT INTO outlook_auth VALUES(?,?)",desk.maildesk.MAILBOX,"fake-refresh")
        db.conn.commit()
        calls=[]
        def graph(url,token,payload=None):
            if payload is None:
                return {"value":[],"@odata.deltaLink":url}
            calls.append((url,payload["message"]))
            return {}
        with patch.object(desk.maildesk,"delegated_token",return_value={"access_token":"fake"}), patch.object(desk.maildesk,"graph",side_effect=graph):
            desk.maildesk.sync(db)
        copy=[(url,m) for url,m in calls if m["toRecipients"]==[{"emailAddress":{"address":"copia@example.test"}}]]
        assert len(copy)==1 and copy[0][0].endswith("/sendMail")
        from rich_reply import mail_html
        copied=copy[0][1]
        assert copied["body"]["contentType"]=="HTML" and "ccRecipients" not in copied
        signed=copied["body"]["content"]
        assert signed.startswith("<div>"+mail_html(record["body"])+"</div>")
        assert 'href="mailto:mesadeayuda@amhi.mx"' in signed
        assert 'href="https://asit-desk-production.up.railway.app/reportar"' in signed
        assert "Solicitud de prueba" not in signed and "/consultar#" not in signed
        main=[(url,m) for url,m in calls if m["toRecipients"]==[{"emailAddress":{"address":"prueba@example.test"}}] and reply["body"] in m["body"]["content"]]
        assert len(main)==1 and main[0][0].endswith("/reply") and "copia@example.test" not in str(main[0][1])
        assert not db.one("SELECT address FROM mail_out_copies")
        # Multi-recipient follow-up and isolated reply token.
        version=db.one("SELECT updated FROM issues WHERE id=?",rid)["updated"]
        call(detail,data=dict(reply,version=version,cc_email="uno@example.test,dos@example.test,UNO@example.test",cc_follow="1"),status=303)
        follow=desk.maildesk.followers(db,rid)
        assert {x["address"] for x in follow}=={"uno@example.test","dos@example.test"}
        assert len(db.rows("SELECT * FROM mail_follow_delivery"))==2
        desk.maildesk.queue_update(db,rid,"En atención","Resuelta",body="Actualización pública")
        assert len(db.rows("SELECT * FROM mail_follow_delivery"))==4
        f=follow[0]
        before=db.one("SELECT COUNT(*) AS n FROM issues")["n"]
        message=dict(id="cc-follow-reply",conversationId="other-thread",subject="RE: Copia [ASITCC:"+f["tag"]+"]",body={"content":"Comentario seguidor"},**{"from":{"emailAddress":{"address":f["address"]}}})
        spoof=dict(message,id="cc-spoofed",**{"from":{"emailAddress":{"address":"ajeno@example.test"}}})
        desk.maildesk.receive(db,spoof)
        assert not db.one("SELECT id FROM issue_chat WHERE issue=? AND message=?",rid,"Comentario seguidor")
        desk.maildesk.receive(db,message)
        assert db.one("SELECT COUNT(*) AS n FROM issues")["n"]==before
        assert db.one("SELECT id FROM issue_chat WHERE issue=? AND message=?",rid,"Comentario seguidor")
        db.conn.commit()
        version=db.one("SELECT updated FROM issues WHERE id=?",rid)["updated"]
        call(detail,data={"action":"remove_cc","remove_address":f["address"],"version":version},status=303)
        assert len(desk.maildesk.followers(db,rid))==1
        message["id"]="cc-after-removal"
        desk.maildesk.receive(db,message)
        assert db.one("SELECT COUNT(*) AS n FROM issues")["n"]==before
        # The fixture owns this transaction, not the WSGI connection used below.
        db.conn.commit()
        with patch.object(desk.maildesk,"delegated_token",return_value={"access_token":"fake"}),patch.object(desk.maildesk,"graph",return_value={"value":[{"displayName":"Contacto corporativo","mail":"corp@example.test"}]}):
            suggestions,corp,directory_status=desk.maildesk.directory_suggestions(db,pid,"Redes Personas Morales","Contacto","prueba@example.test",1)
            assert corp and directory_status=="available" and suggestions[0]["email"]=="corp@example.test"
        from urllib.error import HTTPError
        with patch.object(desk.maildesk,"delegated_token",return_value={"access_token":"fake"}),patch.object(desk.maildesk,"graph",side_effect=HTTPError("https://graph.microsoft.com/v1.0/users",403,"Forbidden",{},None)):
            suggestions,corp,directory_status=desk.maildesk.directory_suggestions(db,pid,"Redes Personas Morales","Contacto","prueba@example.test",1)
            assert not corp and directory_status=="consent_required"
        # Rich table replies are sanitized, retained in history and sent as HTML.
        import rich_reply
        raw='<table style="background-color:#dbeafe"><tr><th colspan="2">Encabezado</th></tr><tr><td><b>Dato</b></td><td>Importe</td></tr></table><script>alert(1)</script><img src="https://example.test/pixel" onerror="alert(1)">'
        sanitized,plain=rich_reply.sanitize(raw)
        assert '<table' in sanitized and 'colspan="2"' in sanitized and '<b>Dato</b>' in sanitized
        assert 'script' not in sanitized and 'https:' not in sanitized and 'alert' not in plain
        version=db.one("SELECT updated FROM issues WHERE id=?",rid)["updated"]
        call(detail,data=dict(version=version,state="Resuelta",body="texto alterno",body_html=raw,action="draft"),status=303)
        assert desk.workflow.draft_data(db,rid,1)["body_html"]==sanitized
        assert b'body_html' in call(detail+"?borrador=1")[0]
        call(detail,data=dict(version=version,state="Resuelta",body="texto alterno",body_html=raw,action="send",cc_email="rich@example.test"),status=303)
        event=db.one("SELECT r.html,r.event FROM event_rich_replies r JOIN events e ON e.id=r.event WHERE e.issue=?",rid)
        assert event["html"]==sanitized
        page=call(detail)[0]
        assert b'<table class="rr-bg-blue">' in page and b'<b>Dato</b>' in page
        rich_messages=db.rows("SELECT r.html,c.address FROM mail_out_rich r JOIN mail_out o ON o.id=r.outgoing LEFT JOIN mail_out_copies c ON c.outgoing=o.id WHERE o.issue=? AND o.body LIKE ?",rid,"%Encabezado%")
        assert {row["address"] for row in rich_messages}>={None,"rich@example.test"}
        for row in rich_messages:
            assert '<table style=' in row["html"] and 'border-collapse:collapse' in row["html"] and 'alert(1)' not in row["html"]
        assert db.one("SELECT r.outgoing FROM mail_out_rich r JOIN mail_out_copies c ON c.outgoing=r.outgoing WHERE c.address=?","rich@example.test")
        # Exercise the actual Graph payload; the transport is entirely mocked.
        calls.clear()
        with patch.object(desk.maildesk,"delegated_token",return_value={"access_token":"fake"}),patch.object(desk.maildesk,"graph",side_effect=graph):
            desk.maildesk.sync(db)
        sent=[m for _,m in calls if m["body"]["contentType"]=="HTML"]
        assert any(m["toRecipients"]==[{"emailAddress":{"address":"rich@example.test"}}] and "<table style=" in m["body"]["content"] for m in sent)
        assert any(m["toRecipients"]==[{"emailAddress":{"address":"prueba@example.test"}}] and "<table style=" in m["body"]["content"] for m in sent)
        assert all("alert(1)" not in m["body"]["content"] for m in sent)
        assert not db.rows("PRAGMA foreign_key_check")
        db.conn.close()
        print("Alta de incidencias: asignación inicial, acceso global, ACL, rollback, SLA y series de folios aprobados.")
if __name__=="__main__":
    main()
