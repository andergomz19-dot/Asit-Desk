"""CC account exclusion, exact match and HTTP permission boundary."""
import io,json,os,sys,tempfile,time
from pathlib import Path
from urllib.parse import urlencode
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
def main():
    with tempfile.TemporaryDirectory() as tmp:
        for key in ("DATABASE_URL","RAILWAY_ENVIRONMENT_ID","ASIT_SUPERUSER_RFC"):os.environ.pop(key,None)
        os.environ.update(SQLITE_PATH=tmp+"/cc.sqlite",ADMIN_RFC="DEMO000101AAA",ASIT_SUPERUSER_RFC="DEMO000101AAA",ADMIN_INITIAL_PASSWORD="SoloPrueba12345")
        import desk,maildesk
        desk.initialize();db=desk.DB();now=int(time.time());root=desk.superuser.owner_id(db)
        db.run("UPDATE users SET first_login=0 WHERE id=?",root)
        agent=db.one("INSERT INTO users(rfc,name,department,role,password,first_login,email) VALUES(?,?,?,?,?,0,?) RETURNING id","TEST000101AAA","Agente QA","Sistemas","Agente","test","Interno@EXAMPLE.test")["id"]
        disabled=db.one("INSERT INTO users(rfc,name,department,role,password,first_login,email,active) VALUES(?,?,?,?,?,0,?,0) RETURNING id","TEST000102AAA","Cuenta suspendida","Sistemas","Agente","test","suspendido@example.test")["id"]
        outsider=db.one("INSERT INTO users(rfc,name,department,role,password,first_login) VALUES(?,?,?,?,?,0) RETURNING id","TEST000103AAA","Solicitante QA","Sistemas","Usuario","test")["id"]
        project=db.one("INSERT INTO projects(name,description,owner) VALUES(?,?,?) RETURNING id","CC QA","",root)["id"]
        iid=desk.issue_lifecycle.create(db,project,"CC sintético","Descripción","Media","En atención",root,None,now)
        db.run("INSERT INTO mail_threads VALUES(?,?,?)",iid,"external@example.test","cc-qa")
        for key,uid in (("root",root),("outsider",outsider)):
            db.run("INSERT INTO sessions VALUES(?,?,?,?)",desk.digest(key),uid,"csrf",now+7200)
            desk.security.record_session(db,desk.digest(key),now,True)
        db.conn.commit()
        assert maildesk.copy_addresses(db,"valid@example.test,valid@example.test","external@example.test")==["valid@example.test"]
        for value,name in (("INTERNO@example.test","Agente QA"),("valid@example.test, suspendido@example.test","Cuenta suspendida")):
            try:maildesk.copy_addresses(db,value,"external@example.test")
            except ValueError as e:assert name in str(e) and "reasigna" in str(e)
            else:raise AssertionError("Registered recipient was accepted")
        assert not maildesk.cc_registered_users(db,"interno")
        assert not maildesk.cc_registered_users(db,"interno@example.testing")
        try:maildesk.add_followers(db,iid,["interno@example.test"],root)
        except ValueError:pass
        else:raise AssertionError("Registered follower was accepted")
        def call(query,key="root",status=200):
            env=dict(PATH_INFO=f"/incidencias/{iid}/cc-sugerencias",REQUEST_METHOD="GET",QUERY_STRING=urlencode(query),CONTENT_LENGTH="0",HTTP_COOKIE="desk="+key)
            env["wsgi.input"]=io.BytesIO(b"");result=[]
            raw=b"".join(desk.application(env,lambda s,h:result.append(int(s.split()[0]))))
            assert result==[status],(result,raw[:400])
            return json.loads(raw) if status==200 else raw
        result=call(dict(validate=1,q="valid@example.test,INTERNO@example.test"))
        assert result["blocked"] and "Agente QA" in result["message"]
        assert not call(dict(validate=1,q="valid@example.test"))["blocked"]
        call(dict(validate=1,q="interno@example.test"),key="outsider",status=404)
        assert not db.one("SELECT 1 FROM mail_followers WHERE issue=?",iid)
        db.conn.close()
        print("CC_REGISTERED_OK: exact matching, mixed list, inactive, follower block and authorized lookup")
if __name__=="__main__":main()
