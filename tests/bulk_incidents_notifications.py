"""End-to-end administrative batch and registered-email delivery checks."""
import io
import os
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlencode
from unittest.mock import Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

def main():
    with tempfile.TemporaryDirectory() as tmp:
        for key in ("DATABASE_URL","RAILWAY_ENVIRONMENT_ID","OPENAI_API_KEY"):
            os.environ.pop(key,None)
        os.environ.update(SQLITE_PATH=tmp+"/qa.sqlite",ADMIN_RFC="DEMO000101AAA",ADMIN_INITIAL_PASSWORD="SoloPrueba12345")
        import desk
        import notifications
        desk.initialize()
        db=desk.DB()
        uid=db.one("SELECT id FROM users WHERE role='Administrador'")["id"]
        db.run("UPDATE users SET first_login=0 WHERE id=?",uid)
        dept=db.one("SELECT id,name FROM iam_departments WHERE normalized=?","redes farmacia")
        def agent(rfc,email):
            return db.one("""INSERT INTO users(rfc,name,department,department_id,role,password,first_login,email)
                VALUES(?,?,?,?,'Agente','test-hash',0,?) RETURNING id""",rfc,rfc,dept["name"],dept["id"],email)["id"]
        good=agent("TEST000101ABC","qa-agent@example.test")
        other=agent("TEST000102ABC","qa-other@example.test")
        pid=db.one("INSERT INTO projects(name,description,owner) VALUES('QA PEMEX','',?) RETURNING id",uid)["id"]
        db.run("INSERT INTO project_clients(project,client) VALUES(?,?)",pid,"pemex")
        db.run("INSERT INTO members VALUES(?,?)",pid,good)
        now=int(time.time())
        for cookie,actor in (("admin",uid),("agent",good)):
            db.run("INSERT INTO sessions VALUES(?,?,?,?)",desk.digest(cookie),actor,"csrf",now+7200)
            desk.security.record_session(db,desk.digest(cookie),now,True)
        def ticket(area,kind,assignee=None,state="Nueva"):
            iid=desk.issue_lifecycle.create(db,pid,"QA sintética","Caso ficticio","Media",state,uid,assignee,now)
            desk.assign_folio(db,iid,"pemex")
            db.run("INSERT INTO issue_clients VALUES(?,?)",iid,"pemex")
            if area:
                db.run("INSERT INTO issue_class(issue,kind,area) VALUES(?,?,?)",iid,kind,area)
            return iid
        first=ticket(dept["name"],"official-sla-8")
        unclassified=ticket("","")
        already=ticket(dept["name"],"official-sla-8",good,"Resuelta")
        no_owner=ticket(dept["name"],"official-sla-8")
        no_kind=ticket(dept["name"],"",good)
        no_response=ticket(dept["name"],"official-sla-8",good)
        db.run("UPDATE users SET email=? WHERE id=?","qa-requester@example.test",uid)
        db.conn.commit()
        def call(method="GET",data=None,cookie="admin",expected=200):
            raw=urlencode(data or {}).encode()
            env=dict(PATH_INFO="/incidencias/gestion-masiva",QUERY_STRING="",REQUEST_METHOD=method,
                CONTENT_LENGTH=str(len(raw)),CONTENT_TYPE="application/x-www-form-urlencoded",HTTP_COOKIE="desk="+cookie)
            env["wsgi.input"]=io.BytesIO(raw)
            result=[]
            response=b"".join(desk.application(env,lambda s,h:result.append(int(s.split()[0]))))
            assert result==[expected],(result,response[:300])
            return response
        assert b"masiva" in call()
        call(cookie="agent",expected=403)
        call("POST",dict(csrf="wrong",selection=str(first),operation="assign",confirm="yes"),expected=403)
        call("POST",dict(csrf="csrf",selection=f"{first},{unclassified},{already}",operation="assign",confirm="yes"))
        assert db.one("SELECT assignee,state FROM issues WHERE id=?",first)["assignee"]==good
        assert db.one("SELECT state FROM issues WHERE id=?",first)["state"]=="En atención"
        assert db.one("SELECT assignee FROM issues WHERE id=?",unclassified)["assignee"] is None
        assert db.one("SELECT state FROM issues WHERE id=?",already)["state"]=="Resuelta"
        call("POST",dict(csrf="csrf",selection=str(first),operation="resolve",body="Prueba ficticia"),expected=400)
        call("POST",dict(csrf="csrf",selection=str(first),operation="resolve",confirm="yes",verified="yes",body="Simulación atendida.",closure_solution="solution-type-interna"))
        assert db.one("SELECT state FROM issues WHERE id=?",first)["state"]=="Resuelta"
        assert db.one("SELECT resolver FROM issue_closure WHERE issue=?",first)["resolver"]==good
        call("POST",dict(csrf="csrf",selection=str(unclassified),operation="resolve",confirm="yes",verified="yes",body="Simulación atendida."),cookie="agent",expected=403)
        result=call("POST",dict(csrf="csrf",selection=f"{unclassified},{no_owner},{no_kind},{already}",operation="resolve",confirm="yes"))
        assert "documentación pendiente" in result.decode()
        call("POST",dict(csrf="csrf",selection=str(no_response),operation="resolve",confirm="yes",closure_solution="solution-type-interna"))
        for iid in (unclassified,no_owner,no_kind,no_response):
            assert db.one("SELECT state FROM issues WHERE id=?",iid)["state"]=="Resuelta"
            assert db.one("SELECT 1 FROM issue_closure WHERE issue=?",iid) is None
            assert db.one("SELECT 1 FROM resolutions WHERE issue=?",iid) is None
            assert db.one("SELECT 1 FROM events WHERE issue=? AND body LIKE ?",iid,"Resolución masiva administrativa%")
            assert db.one("SELECT 1 FROM mail_out WHERE issue=? AND body LIKE ?",iid,"%Nuevo estado: Resuelta%")
            assert db.one("SELECT sla_completed_at FROM issue_sla WHERE issue=?",iid)["sla_completed_at"]
            assert db.one("SELECT 1 FROM issue_chat WHERE issue=?",iid) is None
            assert db.one("SELECT 1 FROM events WHERE issue=? AND body LIKE ?",iid,"%respuesta de atención%")
        assert db.one("SELECT assignee FROM issues WHERE id=?",unclassified)["assignee"] is None
        assert db.one("SELECT assignee FROM issues WHERE id=?",no_owner)["assignee"] is None
        assert db.one("SELECT assignee FROM issues WHERE id=?",no_kind)["assignee"]==good
        assert db.one("SELECT 1 FROM events WHERE issue=? AND body LIKE ?",already,"Resolución masiva administrativa%") is None
        db.run("UPDATE users SET email='' WHERE id=?",uid)
        db.conn.commit()
        print("PASS cierre masivo con datos incompletos, auditoría, SLA y correo al solicitante.")
        # Notifications from the feed are queued without opening the recipient's session.
        db.run("INSERT INTO staff_messages(sender,recipient,body,stamp) VALUES(?,?,?,?)",uid,good,"Contenido privado QA",now)
        notifications.collect_email(db,now+1)
        db.conn.commit()
        before=db.one("SELECT COUNT(*) AS n FROM notification_email_delivery WHERE uid=?",good)["n"]
        assert before>=1
        assert db.one("SELECT COUNT(*) AS n FROM notification_email_delivery WHERE uid=?",other)["n"]==0
        notifications.collect_email(db,now+2)
        assert db.one("SELECT COUNT(*) AS n FROM notification_email_delivery WHERE uid=?",good)["n"]==before
        db.conn.commit()
        graph=Mock()
        notifications.deliver_email(db,"test-token",graph,"https://graph.microsoft.com/v1.0/me",now+2)
        assert graph.call_count==before
        for call_args in graph.call_args_list:
            payload=call_args.args[2]["message"]
            assert payload["toRecipients"]==[{"emailAddress":{"address":"qa-agent@example.test"}}]
            assert "Contenido privado" not in payload["body"]["content"]
        notifications.deliver_email(db,"test-token",graph,"https://graph.microsoft.com/v1.0/me",now+3)
        assert graph.call_count==before
        assert db.one("SELECT COUNT(*) AS n FROM notification_email_delivery WHERE status='enviada' AND uid=?",good)["n"]==before
        db.conn.close()
        print("PASS gestión masiva: permisos, CSRF, asignación autorizada, cierre documentado; correo registrado, deduplicación y privacidad.")
if __name__=="__main__":
    main()
