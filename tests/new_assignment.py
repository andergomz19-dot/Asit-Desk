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
        now=int(time.time())
        for name,uid in (("admin",1),("tech",tech),("requester",requester)):
            db.run("INSERT INTO sessions VALUES(?,?,?,?)",desk.digest(name),uid,"csrf",now+7200);desk.security.record_session(db,desk.digest(name),int(time.time()),True)
        pid=db.one("INSERT INTO projects(name,description,owner) VALUES('Proyecto A','',1) RETURNING id")["id"]
        second=db.one("INSERT INTO projects(name,description,owner) VALUES('Proyecto B','',1) RETURNING id")["id"]
        for uid in (tech,inactive,wrong,requester):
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
        assert b'new-assignee' in call(path+"?cliente=general",cookie="tech")[0]
        assert b'new-assignee' not in call(path+"?cliente=general",cookie="requester")[0]
        data=dict(cliente="general",project=pid,title="Alta canalizada",impact="Prueba",priority="Alta",area="Redes Personas Morales",assignee=tech,kind="official-sla-16")
        _,h=call(data=data,cookie="tech",status=303)
        iid=int(h["Location"].split("/")[-1])
        issue=db.one("SELECT * FROM issues WHERE id=?",iid)
        assert issue["assignee"]==tech and issue["state"]=="Nueva"
        assert db.one("SELECT folio FROM issue_folios WHERE issue=?",iid)["folio"]==f"{iid:05d}"
        assert f"{iid:05d}".encode() in call(h["Location"],cookie="tech")[0]
        assert db.one("SELECT area,kind FROM issue_class WHERE issue=?",iid)["kind"]=="official-sla-16"
        clock=db.one("SELECT * FROM issue_sla WHERE issue=?",iid)
        assert clock["sla_due_at"]-clock["area_assigned_at"]==3*86400
        assert db.one("SELECT e.id FROM events e JOIN internal_events n ON n.event=e.id WHERE e.issue=?",iid)
        _,h=call(data=dict(data,assignee=1,title="Admin global"),cookie="tech",status=303)
        global_id=int(h["Location"].split("/")[-1])
        assert db.one("SELECT assignee FROM issues WHERE id=?",global_id)["assignee"]==1
        assert db.one("SELECT folio FROM issue_folios WHERE issue=?",global_id)["folio"]==f"{global_id:05d}"
        assert b'Admin global' in call(h["Location"],cookie="tech")[0]
        directory=desk.triage.directory(db,tech,False,now)
        for area in directory["areas"]:
            assert any(u["id"]=="1" and u["project"]==str(pid) and u["global_access"] for u in directory["users"][area])
        call(data=dict(data,area="Sistemas",kind="",assignee=1,title="Canalización fuera del departamento"),cookie="tech",status=400)
        _,h=call(data=dict(data,area="Sistemas",kind="",assignee=1,title="Comodín en otra área"),cookie="admin",status=303)
        assert db.one("SELECT assignee FROM issues WHERE id=?",int(h["Location"].split("/")[-1]))["assignee"]==1
        count=db.one("SELECT COUNT(*) AS n FROM issues")["n"]
        for change in (dict(assignee=other),dict(assignee=inactive),dict(assignee=wrong),dict(area=""),dict(kind="official-sla-1")):
            call(data=dict(data,**change),cookie="tech",status=400)
        call(data=dict(data,project=second),cookie="tech",status=403)
        call(data=data,cookie="requester",status=403)
        assert db.one("SELECT COUNT(*) AS n FROM issues")["n"]==count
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
        db.conn.close()
        print("Alta de incidencias: asignación inicial, acceso global, ACL, rollback, SLA y series de folios aprobados.")
if __name__=="__main__":
    main()
