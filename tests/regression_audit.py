"""Diagnostic regression tests against the unchanged production application.
Uses an isolated throwaway SQLite database and no real mail/network calls.
A failing policy check is reported individually; all checks still execute.
"""
import io, os, sys, tempfile, time
from pathlib import Path
from urllib.parse import urlencode
from cryptography.fernet import Fernet
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

def main():
    failures=[]
    checks=[]
    def check(name, condition, evidence=""):
        checks.append(name)
        print(("PASS" if condition else "FAIL")+" | "+name+" | "+str(evidence),flush=True)
        if not condition:
            failures.append(name)
    with tempfile.TemporaryDirectory() as tmp:
        os.environ.pop("DATABASE_URL",None)
        os.environ.pop("RAILWAY_ENVIRONMENT_ID",None)
        os.environ.update(SQLITE_PATH=tmp+"/audit.sqlite",ADMIN_RFC="DEMO000101AAA",ADMIN_INITIAL_PASSWORD="SoloPrueba12345",ASIT_SECURITY_KEY=Fernet.generate_key().decode())
        postgres=os.getenv("ASIT_AUDIT_POSTGRES")=="1"
        if postgres:
            import psycopg2
            dsn="postgresql://asit_test:asit_test@127.0.0.1:5432/asit_test"
            with psycopg2.connect(dsn) as connection:
                with connection.cursor() as cur:
                    cur.execute("CREATE SCHEMA audit_regression")
            connection.close()
            os.environ["DATABASE_URL"]=dsn+"?options=-csearch_path%3Daudit_regression"
        import desk
        desk.initialize()
        db=desk.DB()
        now=int(time.time())
        pm="Redes Personas Morales"
        farm="Redes Farmacia"
        db.run("UPDATE users SET first_login=0 WHERE id=1")
        def user(rfc,name,area,role):
            dep=db.one("SELECT id FROM iam_departments WHERE name=?",area)["id"]
            return db.one("INSERT INTO users(rfc,name,department,department_id,role,password,first_login) VALUES(?,?,?,?,?,'test',0) RETURNING id",rfc,name,area,dep,role)["id"]
        tech=user("TEST000101ABC","Agente PM",pm,"Agente")
        other=user("TEST000102ABC","Agente Farmacia",farm,"Agente")
        requester=user("TEST000103ABC","Solicitante",pm,"Usuario")
        denied=user("TEST000104ABC","Agente sin gestionar",pm,"Agente")
        db.run("INSERT INTO user_permissions(uid,permission,enabled) VALUES(?,'manage',0)",denied)
        pid=db.one("INSERT INTO projects(name,description,owner) VALUES('Proyecto auditoría','',1) RETURNING id")["id"]
        for uid in (tech,other,requester,denied):
            db.run("INSERT INTO members VALUES(?,?)",pid,uid)
        for cookie,uid in (("admin",1),("pm",tech),("farm",other),("requester",requester)):
            db.run("INSERT INTO sessions VALUES(?,?,?,?)",desk.digest(cookie),uid,"csrf",now+7200)
            desk.security.record_session(db,desk.digest(cookie),now,True)
        db.conn.commit()
        def request(path, data=None, cookie="admin"):
            payload=urlencode(dict(csrf="csrf",**data)).encode() if data is not None else b""
            env=dict(PATH_INFO=path,QUERY_STRING="",REQUEST_METHOD="POST" if data is not None else "GET",CONTENT_LENGTH=str(len(payload)),HTTP_COOKIE="desk="+cookie,CONTENT_TYPE="application/x-www-form-urlencoded")
            env["wsgi.input"]=io.BytesIO(payload)
            result=[]
            raw=b"".join(desk.application(env,lambda s,h:result.append((int(s.split()[0]),dict(h)))))
            return result[0][0],raw
        def new_ticket(title,mail=False):
            if mail:
                message=dict(id="audit-original",conversationId="audit-thread",subject=title,body=dict(content="Prueba aislada"),**{"from":{"emailAddress":{"address":"audit@example.test"}}})
                desk.maildesk.receive(db,message)
                iid=db.one("SELECT id FROM issues WHERE title=?",title)["id"]
                db.run("UPDATE issues SET project=?,assignee=?,state='En atención' WHERE id=?",pid,tech,iid)
            else:
                iid=desk.issue_lifecycle.create(db,pid,title,"Prueba","Media","En atención",requester,tech,now)
                desk.assign_folio(db,iid,"pemex")
            db.run("INSERT INTO issue_clients(issue,client) VALUES(?,?) ON CONFLICT(issue) DO UPDATE SET client=excluded.client",iid,"pemex")
            db.run("INSERT INTO issue_class(issue,kind,area) VALUES(?,?,?) ON CONFLICT(issue) DO UPDATE SET kind=excluded.kind,area=excluded.area",iid,"official-sla-16",pm)
            desk.sla_catalog.update(db,dict(id=iid,project=pid,priority="Media",area="",kind="",state="Nueva"),pm,"official-sla-16","En atención",1,now,desk.Notice)
            db.conn.commit()
            return iid
        def resolve(iid,cookie):
            version=db.one("SELECT updated FROM issues WHERE id=?",iid)["updated"]
            return request("/incidencias/"+str(iid),dict(version=version,state="Resuelta",body="Evidencia sintética de auditoría",closure_solution="solution-type-cliente"),cookie)[0]
        iid=new_ticket("Prueba control de actor")
        status=resolve(iid,"farm")
        state=db.one("SELECT state FROM issues WHERE id=?",iid)["state"]
        check("ACL_ACTOR_AREA",status in (403,404) and state=="En atención",f"HTTP={status}; estado={state}")
        scope=dict(id=iid,project=pid,client_key="pemex",project_name="Proyecto auditoría",area=pm,kind="official-sla-16",assignee=tech)
        closure=desk.closure_catalog.directory(db,1,scope)
        valid={u["id"] for u in closure["people"]}
        check("CATALOGO_RESOLUTOR",valid=={tech},f"candidatos={len(valid)}")
        candidates={int(u["id"]) for u in desk.triage.directory(db,1,True,now)["users"].get(pm,[]) if u["project"]==str(pid)}
        check("ASIGNACION_SOLICITANTE",requester not in candidates,f"solicitante_incluido={requester in candidates}")
        check("ASIGNACION_PERMISO_DENEGADO",denied not in candidates,f"sin_gestion_incluido={denied in candidates}")
        iid=new_ticket("Prueba resolución y reapertura",mail=True)
        status=resolve(iid,"pm")
        clock=desk.sla_catalog.snapshot(db,iid)
        check("RESOLUCION_AUTORIZADA",status==303 and db.one("SELECT state FROM issues WHERE id=?",iid)["state"]=="Resuelta" and bool(clock.get("sla_completed_at")),f"HTTP={status}; SLA_finalizado={bool(clock.get('sla_completed_at'))}")
        # Simulate a reply received later, with no Graph API or real outbound send.
        desk.maildesk.receive(db,dict(id="audit-reply",conversationId="audit-thread",subject="Respuesta",body=dict(content="Persiste la incidencia"),**{"from":{"emailAddress":{"address":"audit@example.test"}}}))
        db.conn.commit()
        reopened=db.one("SELECT state FROM issues WHERE id=?",iid)["state"]

        # Correlate multiple participants without changing requester or outbound anchor.
        def inbound(mid,conv,subject,body,address,cc=(),refs=(),mailbox=None):
            message=dict(id=mid,conversationId=conv,internetMessageId="<"+mid+"@example.test>",subject=subject,body=dict(content=body),
                toRecipients=[{"emailAddress":{"address":desk.maildesk.MAILBOX}}],ccRecipients=[{"emailAddress":{"address":v}} for v in cc],
                internetMessageHeaders=[{"name":"References","value":" ".join("<"+v+"@example.test>" for v in refs)}],
                **{"from":{"emailAddress":{"address":address}}})
            desk.maildesk.receive(db,message,mailbox=mailbox or desk.maildesk.MAILBOX)
        subj="Error de acceso NUR 1234567890"
        inbound("corr-original","corr-thread",subj,"No puedo acceder al portal. NUR 1234567890","original@example.test",["peer@example.test"])
        original=db.one("SELECT id FROM issues WHERE title=?",subj)["id"]
        count=lambda:db.one("SELECT COUNT(*) AS n FROM issues")["n"]
        n=count()
        inbound("corr-peer","corr-thread","RE: "+subj,"Confirmo que persiste el problema.","peer@example.test",refs=["corr-original"])
        check("CORRELACION_PARTICIPANTE",count()==n and bool(db.one("SELECT 1 FROM events WHERE issue=? AND body LIKE ?",original,"%Confirmo que persiste%")))
        check("CORRELACION_ORIGINAL_INTACTO",db.one("SELECT address FROM mail_threads WHERE issue=?",original)["address"]=="original@example.test" and db.one("SELECT message FROM outlook_threads WHERE issue=?",original)["message"]=="corr-original")
        inbound("corr-different-conv","corr-other","RE: "+subj,"Adjunto evidencia.","peer@example.test",refs=["corr-peer"])
        check("CORRELACION_REFERENCIA",count()==n)
        inbound("corr-independent","independent",subj,"No puedo acceder al portal. NUR 1234567890","original@example.test")
        check("CORRELACION_ASUNTO_NO_BASTA",count()==n+1)
        inbound("corr-outsider","corr-thread","RE: "+subj,"Seguimiento","outsider@example.test",refs=["corr-original"])
        check("CORRELACION_REMITENTE_NO_AUTORIZADO",count()==n+2)
        inbound("corr-fresh","corr-thread","RE: "+subj,"Nueva solicitud: falla independiente en otro sistema.","peer@example.test",refs=["corr-original"])
        check("CORRELACION_NUEVA_SOLICITUD",count()==n+3)
        inbound("corr-nur","corr-thread","RE: "+subj,"Seguimiento NUR 9876543210","peer@example.test",refs=["corr-original"])
        # A different NUR in the new body must not be masked by the quoted subject.
        check("CORRELACION_REFERENCIA_DISTINTA",count()==n+4)
        inbound("corr-repeat","corr-thread","RE: "+subj,"Confirmo que sigue.","peer@example.test",refs=["corr-original"])
        check("CORRELACION_REFERENCIA_DESAMBIGUA",count()==n+4)
        import mail_correlation
        legacy_subj="Incidencia histórica de prueba"
        inbound("corr-legacy","legacy-thread",legacy_subj,"Falla histórica en la consulta.","legacy@example.test")
        legacy=db.one("SELECT id FROM issues WHERE title=?",legacy_subj)["id"]
        for table in ("mail_correlation_messages","mail_correlation_participants","mail_correlation_origins"):
            db.run("DELETE FROM "+table+" WHERE issue=?",legacy)
        prior=dict(id="corr-legacy",conversationId="legacy-thread",internetMessageId="<corr-legacy@example.test>",ccRecipients=[{"emailAddress":{"address":"legacy-peer@example.test"}}],**{"from":{"emailAddress":{"address":"legacy@example.test"}}})
        reply=dict(conversationId="legacy-thread",**{"from":{"emailAddress":{"address":"legacy-peer@example.test"}}})
        mail_correlation.hydrate_legacy(db,reply,desk.maildesk.MAILBOX,lambda mid:prior)
        n=count()
        inbound("corr-legacy-reply","legacy-thread","RE: "+legacy_subj,"Confirmo que persiste.","legacy-peer@example.test",refs=["corr-legacy"])
        check("CORRELACION_HISTORICA",count()==n and bool(db.one("SELECT 1 FROM events WHERE issue=? AND body LIKE ?",legacy,"%Confirmo que persiste%")))
        db.conn.commit()
        clock=desk.sla_catalog.snapshot(db,iid)
        check("REAPERTURA_ESTADO",reopened=="En atención",reopened)
        check("REAPERTURA_SLA",reopened=="En atención" and clock.get("sla_completed_at") is None and clock.get("resolved_at") is None and clock.get("classification_close") is None,f"finalizado={bool(clock.get('sla_completed_at'))}; resuelto={bool(clock.get('resolved_at'))}; cierre={bool(clock.get('classification_close'))}")
        public=desk.issue_lifecycle.create(db,pid,"Chat público de prueba","Prueba","Media","Nueva",requester,None,now)
        db.run("INSERT INTO waiting_public_chats(issue) VALUES(?)",public)
        db.run("INSERT INTO support_presence(uid,stamp) VALUES(?,?)",1,now)
        desk.portal_chat.dispatch(db,now,issue=public,agent=1)
        db.conn.commit()
        assignee=db.one("SELECT assignee FROM issues WHERE id=?",public)["assignee"]
        check("CHAT_EXCLUYE_ADMIN",assignee!=1,f"asignado_admin={assignee==1}")
        db.run("INSERT INTO issue_class(issue,kind,area) VALUES(?,?,?)",public,"official-sla-16",pm)
        for person in (tech,other,requester,denied):
            db.run("INSERT INTO support_presence(uid,stamp) VALUES(?,?)",person,now)
        db.conn.commit()
        for actor in (other,requester,denied):
            desk.portal_chat.dispatch(db,now,issue=public,agent=actor)
            db.conn.commit()
        check("CHAT_BLOQUEA_NO_ELEGIBLES",db.one("SELECT assignee FROM issues WHERE id=?",public)["assignee"] is None)
        desk.portal_chat.dispatch(db,now,issue=public,agent=tech)
        db.conn.commit()
        ticket=db.one("SELECT assignee,state FROM issues WHERE id=?",public)
        check("CHAT_ASIGNA_TECNICO_VALIDO",ticket["assignee"]==tech and ticket["state"]=="En atención")
        # Verify actual server-side priority updates, not just the rendered options.
        import json
        iid=new_ticket("Prueba cambio de prioridad")
        version=db.one("SELECT updated FROM issues WHERE id=?",iid)["updated"]
        def quick(cookie):
            payload=json.dumps(dict(campo="prioridad",valor="Alta",version=version)).encode()
            env=dict(PATH_INFO="/incidencias/"+str(iid)+"/quick-update",QUERY_STRING="",REQUEST_METHOD="POST",CONTENT_TYPE="application/json",CONTENT_LENGTH=str(len(payload)),HTTP_COOKIE="desk="+cookie,HTTP_X_CSRFTOKEN="csrf")
            env["wsgi.input"]=io.BytesIO(payload)
            out=[]
            b"".join(desk.application(env,lambda s,h:out.append(int(s.split()[0]))))
            return out[0]
        check("PRIORIDAD_AREA_AJENA",quick("farm")==404 and db.one("SELECT priority FROM issues WHERE id=?",iid)["priority"]=="Media")
        check("PRIORIDAD_AREA_AUTORIZADA",quick("pm")==200 and db.one("SELECT priority FROM issues WHERE id=?",iid)["priority"]=="Alta")
        if postgres:
            check("INTEGRIDAD_FK",not db.one("""SELECT 1 FROM pg_constraint WHERE connamespace=current_schema()::regnamespace AND contype=\x27f\x27 AND NOT convalidated LIMIT 1"""))
        else:
            check("INTEGRIDAD_FK",not db.rows("PRAGMA foreign_key_check"))
        db.conn.close()
    print("AUDIT_TOTAL | "+str(len(failures))+" fallos de "+str(len(checks))+" comprobaciones",flush=True)
    if failures:
        raise SystemExit(1)

if __name__=="__main__":
    main()
