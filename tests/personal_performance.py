"""Personal metrics: authenticated identity, visibility, calendar, missing data."""
import os,sys,tempfile,io,json,time
from pathlib import Path
from datetime import datetime
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
def main():
    with tempfile.TemporaryDirectory() as tmp:
        for key in ("DATABASE_URL","RAILWAY_ENVIRONMENT_ID","ASIT_SUPERUSER_RFC"):os.environ.pop(key,None)
        os.environ.update(SQLITE_PATH=tmp+"/performance.sqlite",ADMIN_RFC="DEMO000101AAA",ADMIN_INITIAL_PASSWORD="SoloPrueba12345")
        import desk,bi,personal_performance as mp
        desk.initialize();db=desk.DB()
        uid=db.one("SELECT id FROM users WHERE rfc='DEMO000101AAA'")["id"]
        db.run("UPDATE users SET first_login=0 WHERE id=?",uid)
        dep=desk.sla_catalog.department(db,"Sistemas")
        other=db.one("INSERT INTO users(rfc,name,department,department_id,role,password,first_login) VALUES(?,?,?,?,?,'test',0) RETURNING id","TEST000101AAA","Agente QA","Sistemas",dep,"Agente")["id"]
        project=db.one("INSERT INTO projects(name,description,owner) VALUES(?,?,?) RETURNING id","Prueba personal","",uid)["id"]
        db.run("INSERT INTO members VALUES(?,?)",project,uid)
        db.run("INSERT INTO members VALUES(?,?)",project,other)
        now=int(datetime(2026,12,9,12,0,tzinfo=bi.TZ).timestamp())
        def issue(owner,state,created,resolver=None,resolved=None,tone="green"):
            iid=db.one("INSERT INTO issues(project,title,impact,priority,state,reporter,assignee,updated) VALUES(?,?,?,?,?,?,?,?) RETURNING id",project,"Prueba","", "Media",state,other,owner,resolved or created)["id"]
            db.run("INSERT INTO issue_class(issue,kind,area) VALUES(?,?,?)",iid,"","Sistemas")
            if created is not None:db.run("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?)",iid,other,"Incidencia registrada.",created)
            if resolver is not None:db.run("INSERT INTO resolutions VALUES(?,?)",iid,resolver)
            if tone!="neutral":
                end=resolved if state in bi.TERMINAL else None
                due=(resolved+60 if tone=="green" else resolved-60) if resolved else now+3600
                db.run("INSERT INTO issue_sla(issue,area,kind,area_assigned_at,sla_due_at,sla_completed_at,resolved_at) VALUES(?,?,?,?,?,?,?)",iid,"Sistemas","",created,due,end,resolved)
            return iid
        a=issue(uid,"Resuelta",now-7200,uid,now-3600)
        b=issue(uid,"Cerrada",now-4*86400,uid,now-3*86400,"red")
        c=issue(uid,"Nueva",now-20*86400,tone="neutral")
        d=issue(other,"Resuelta",now-3000,other,now-2000)
        for stamp in (now-3500,now-3400):db.run("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?)",a,uid,"Seguimiento técnico",stamp)
        db.run("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?)",c,uid,"Seguimiento pendiente",now-1000)
        db.run("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?)",d,other,"Seguimiento ajeno",now-1000)
        today=mp.snapshot(db,uid,True,"today",now,True)
        assert (today["attended"],today["pending"],today["resolved"])==(2,1,1),today
        assert today["sla"]["percent"]==100 and today["mttr"]["seconds"]==3600
        assert sum(today["trend"]["attended"])==2 and len(today["trend"]["labels"])==24
        week=mp.snapshot(db,uid,True,"7d",now,True)
        assert (week["attended"],week["pending"],week["resolved"])==(3,1,2),week
        assert week["sla"]["percent"]==50 and week["mttr"]["seconds"]==45000
        assert week["from_date"]=="2026-12-03"
        month=mp.snapshot(db,uid,True,"month",now,True)
        assert month["from_date"]=="2026-12-01" and month["risk"]["neutral"]==1
        empty=mp.aggregate([],[],uid,"today",now,True)
        assert empty["sla"]["percent"] is None and empty["mttr"]["seconds"] is None
        token="qa-performance"
        actual=int(time.time())
        db.run("INSERT INTO sessions VALUES(?,?,?,?)",desk.digest(token),uid,"csrf",actual+7200);desk.security.record_session(db,desk.digest(token),actual,True)
        db.conn.commit()
        def call(query="",cookie=token,status=200):
            env=dict(PATH_INFO="/api/reportes/mi-desempeno",REQUEST_METHOD="GET",QUERY_STRING=query,CONTENT_LENGTH="0",HTTP_COOKIE="desk="+cookie)
            env["wsgi.input"]=io.BytesIO(b"");result=[]
            with patch.object(desk.time,"time",return_value=now):
                raw=b"".join(desk.application(env,lambda s,h:result.append(int(s.split()[0]))))
            assert result[0]==status,(result,raw[:500])
            return json.loads(raw)
        # An arbitrary uid query cannot change the authenticated subject.
        assert call("period=today&uid="+str(other))["resolved"]==1
        call("period=invalid",status=400);call("period=today",cookie="missing",status=401)
        db.conn.close()
        print("PERSONAL_PERFORMANCE_OK: attribution, periods, SLA, MTTR, pending, identity, missing data")
if __name__=="__main__":main()
