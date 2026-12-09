"""Provider parsing/cache, mailbox heartbeat and root-only HTTP endpoints."""
import os,sys,tempfile,io,json,time
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
def main():
    with tempfile.TemporaryDirectory() as tmp:
        for k in ("DATABASE_URL","RAILWAY_ENVIRONMENT_ID","UPTIMEROBOT_API_KEY"):os.environ.pop(k,None)
        os.environ.update(SQLITE_PATH=tmp+"/health.sqlite",ADMIN_RFC="DEMO000101AAA",ASIT_SUPERUSER_RFC="DEMO000101AAA",ADMIN_INITIAL_PASSWORD="SoloPrueba12345")
        import desk,health_center as h
        desk.initialize();db=desk.DB();now=int(time.time());root=desk.superuser.owner_id(db)
        db.run("UPDATE users SET first_login=0 WHERE id=?",root)
        regular=db.one("INSERT INTO users(rfc,name,department,role,password,first_login) VALUES(?,?,?,?,?,0) RETURNING id","TEST000101ABC","Admin QA","Sistemas","Administrador","test")["id"]
        for key,uid in (("root",root),("regular",regular)):
            db.run("INSERT INTO sessions VALUES(?,?,?,?)",desk.digest(key),uid,"csrf",now+7200)
            desk.security.record_session(db,desk.digest(key),now,True)
        db.conn.commit()
        def call(path,key="",status=200):
            env=dict(PATH_INFO=path,REQUEST_METHOD="GET",QUERY_STRING="",CONTENT_LENGTH="0",HTTP_COOKIE="desk="+key)
            env["wsgi.input"]=io.BytesIO(b"");result=[]
            body=b"".join(desk.application(env,lambda s,h:result.append(int(s.split()[0]))))
            assert result==[status],(path,key,result,body[:400])
            return body
        assert call("/health")==b"ok"
        call("/api/health-center",status=401);call("/api/health-center","regular",403);call("/health-center","regular",403)
        assert b"ASIT Health Center" in call("/health-center","root")
        data=json.loads(call("/api/health-center","root"))
        assert data["database"]["status"]=="Operativo" and data["uptime"]["status"]=="Sin configurar"
        assert "api_key" not in json.dumps(data)
        payload=dict(stat="ok",monitors=[dict(url="https://"+h.HOST+"/health",status=2,custom_uptime_ratios="99.9-100",response_times=[dict(datetime=now,value=42)],logs=[dict(type=1,datetime=now-60,duration=40)]),dict(url="https://unrelated.example.test",status=9)])
        monitors=h.parse_monitors(payload);assert len(monitors)==1 and monitors[0]["uptime24"]==99.9
        assert monitors[0]["points"][0]["ms"]==42
        with patch.dict(os.environ,{"UPTIMEROBOT_API_KEY":"synthetic-secret"}),patch.object(h,"urlopen") as fetch:
            fetch.return_value.__enter__.return_value.read.return_value=json.dumps(payload).encode()
            assert h.provider(now)["status"]=="Conectado"
            assert h.provider(now+1)["monitors"]==monitors and fetch.call_count==1
            req=fetch.call_args.args[0];assert "synthetic-secret" not in req.full_url
            fetch.side_effect=OSError("synthetic-secret")
            stale=h.provider(now+301);assert stale["status"]=="Consulta no disponible" and stale["monitors"]==monitors
            assert "synthetic-secret" not in json.dumps(stale)
        h.mail_result(db,"synthetic@example.test",True,now)
        h.mail_result(db,"synthetic@example.test",False,now+10)
        row=db.one("SELECT * FROM health_mail WHERE mailbox=?","synthetic@example.test")
        assert row["successful"]==now and row["failed"]==1
        db.conn.close()
        print("HEALTH_CENTER_OK: root ACL, public health, cache, provider failures, no secret exposure, heartbeat")
if __name__=="__main__":main()
