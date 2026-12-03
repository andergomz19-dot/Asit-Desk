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
        # The assignment was resolved before dispatch: its dedicated notice
        # is intentionally omitted; existing request/chat notices still send.
        obsolete=db.one("SELECT status FROM notification_email_delivery WHERE uid=? AND kind='assignment' AND ref=?",good,first)
        assert obsolete and obsolete["status"]=="omitida"
        expected=before-1
        assert expected>=1 and graph.call_count==expected
        for call_args in graph.call_args_list:
            payload=call_args.args[2]["message"]
            assert payload["toRecipients"]==[{"emailAddress":{"address":"qa-agent@example.test"}}]
            assert "Contenido privado" not in payload["body"]["content"]
        notifications.deliver_email(db,"test-token",graph,"https://graph.microsoft.com/v1.0/me",now+3)
        assert graph.call_count==expected
        assert db.one("SELECT COUNT(*) AS n FROM notification_email_delivery WHERE status='enviada' AND uid=?",good)["n"]==expected
        import json
        def delete_call(selection,confirmation=None,cookie="admin",csrf="csrf",expected=200):
            payload=dict(selection=selection,reason="Depuración QA",confirmation=confirmation or "ELIMINAR "+str(len(selection)))
            raw=json.dumps(payload).encode()
            env=dict(PATH_INFO="/api/admin/incidencias/eliminar-seleccion",QUERY_STRING="",REQUEST_METHOD="POST",
                CONTENT_LENGTH=str(len(raw)),CONTENT_TYPE="application/json",HTTP_COOKIE="desk="+cookie,HTTP_X_CSRFTOKEN=csrf)
            env["wsgi.input"]=io.BytesIO(raw)
            codes=[]
            response=b"".join(desk.application(env,lambda s,h:codes.append(int(s.split()[0]))))
            assert codes==[expected],(codes,response[:300])
            return json.loads(response)
        def entry(iid):
            r=db.one("SELECT i.id,i.updated,i.state,f.folio FROM issues i JOIN issue_folios f ON f.issue=i.id WHERE i.id=?",iid)
            return dict(id=r["id"],version=r["updated"],state=r["state"],folio=r["folio"])
        final=ticket(dept["name"],"official-sla-8",good,"Cerrada")
        untouched=ticket(dept["name"],"official-sla-8")
        db.conn.commit()
        selection=[entry(already),entry(final)]
        config_tables=("users","projects","members","iam_departments","iam_roles","classification_catalog")
        counts={t:db.one("SELECT COUNT(*) AS n FROM "+t)["n"] for t in config_tables}
        delete_call(selection,cookie="agent",expected=403)
        delete_call(selection,csrf="incorrecto",expected=403)
        delete_call(selection,confirmation="ELIMINAR 1",expected=400)
        delete_call([selection[0],selection[0]],expected=400)
        delete_call([selection[0],dict(selection[1],version=selection[1]["version"]+1)],expected=409)
        assert db.one("SELECT id FROM issues WHERE id=?",already)
        assert db.one("SELECT id FROM issues WHERE id=?",final)
        result=delete_call(selection)
        assert result["deleted"]==2
        for iid in (already,final):
            assert db.one("SELECT id FROM issues WHERE id=?",iid) is None
            assert db.one("SELECT actor FROM deleted_issues WHERE issue=?",iid)["actor"]==uid
        assert db.one("SELECT state FROM issues WHERE id=?",untouched)["state"]=="Nueva"
        assert db.one("SELECT id FROM issues WHERE id=?",first)
        assert counts=={t:db.one("SELECT COUNT(*) AS n FROM "+t)["n"] for t in config_tables}
        print("PASS eliminación masiva: rol, CSRF, confirmación, versión, auditoría y configuración intacta.")
        db.conn.close()
        print("PASS gestión masiva: permisos, CSRF, asignación autorizada, cierre documentado; correo registrado, deduplicación y privacidad.")
if __name__=="__main__":
    main()
