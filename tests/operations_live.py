"""Synthetic WSGI smoke test for availability, visibility and minimized telemetry."""
import io, os, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

def main():
    with tempfile.TemporaryDirectory() as tmp:
        for k in ("DATABASE_URL","RAILWAY_ENVIRONMENT_ID","ASIT_SECOND_SUPERUSER_NAME"):
            os.environ.pop(k,None)
        os.environ.update(SQLITE_PATH=tmp+"/ops.sqlite",ADMIN_RFC="DEMO000101AAA",
                          ASIT_SUPERUSER_RFC="DEMO000101AAA",ADMIN_INITIAL_PASSWORD="SoloPrueba12345678")
        import desk, operations_live as ops
        desk.initialize()
        db=desk.DB();now=int(time.time())
        root=desk.superuser.owner_id(db)
        db.run("UPDATE users SET first_login=0 WHERE id=?",root)
        department=db.one("SELECT id FROM iam_departments WHERE name=?","Sistemas")["id"]
        def user(n, role, rfc, active=1, initial=0):
            return db.one("""INSERT INTO users(rfc,name,department,department_id,role,password,first_login,active)
                          VALUES(?,?,?,?,?,?,?,?) RETURNING id""",rfc,n,"Sistemas",department,role,"test",initial,active)["id"]
        active=user("Persona visible","Agente","TEST000101ABC")
        idle=user("Persona ausente","Agente","TEST000101DEF")
        administrator=user("Administrador QA","Administrador","TEST000101GHI")
        user("Persona dada de baja","Agente","TEST000101JKL",0)
        initial=user("Persona temporal","Agente","TEST000101MNO",initial=1)
        for key,uid in (("root",root),("active",active),("idle",idle),("admin",administrator),("initial",initial)):
            db.run("INSERT INTO sessions VALUES(?,?,?,?)",desk.digest(key),uid,"csrf",now+7200)
            desk.security.record_session(db,desk.digest(key),now,True)
        for key,seen,act in (("active",now,now),("idle",now-140,now-250),("initial",now,now)):
            db.run("INSERT INTO triage_presence VALUES(?,?,?,?)",desk.digest(key),"synthetic-tab",seen,act)
        ops.observe(db,desk.digest("active"),"incidencias",15,now)
        ops.observe(db,desk.digest("active"),"https://private.test/raw",1,now+1)
        ops.observe(db,desk.digest("idle"),"correo",200,now)
        assert db.one("SELECT COUNT(*) AS n FROM operation_presence")["n"]==1
        db.run("INSERT INTO activity(uid,stamp,route,action) VALUES(?,?,?,?)",active,now,"/incidencias/99123","Seguimiento")
        db.run("INSERT INTO activity(uid,stamp,route,action) VALUES(?,?,?,?)",active,now,"/incidencias/99123","NO MOSTRAR NOTA PRIVADA")
        db.conn.commit()
        def call(path,key="",query="",status=200):
            env=dict(PATH_INFO=path,REQUEST_METHOD="GET",QUERY_STRING=query,CONTENT_LENGTH="0",HTTP_COOKIE="desk="+key)
            env["wsgi.input"]=io.BytesIO(b""); result=[]
            body=b"".join(desk.application(env,lambda s,h:result.append((int(s.split()[0]),dict(h)))))
            assert result[0][0]==status,(path,key,result[0][0],body[:200])
            assert result[0][1]["Cache-Control"]=="no-store"
            return body.decode()
        route="/operacion-en-vivo"
        call(route,status=303);call(route,"initial",status=303);call(route,"admin",status=403);call(route,"active",status=403)
        landing=call(route,"root")
        assert "Operación en vivo" in landing and "Selecciona un área" in landing and "Persona visible" not in landing
        assert 'aria-label="Operación en vivo"' not in call("/","admin")
        assert 'aria-label="Operación en vivo"' in landing
        detail=call(route,"root","area="+str(department))
        assert all(s in detail for s in ("Persona visible","Persona ausente","Primer ingreso pendiente","Seguimiento","Actividad registrada"))
        assert all(s not in detail for s in ("Persona dada de baja","NO MOSTRAR NOTA PRIVADA","99123","private.test"))
        snap=ops.snapshot(db,now,str(department))
        assert snap["selected"]["available"]==1 and snap["selected"]["away"]==1
        assert snap["selected"]["people"][-1]["module"]=="Incidencias"
        assert ops.snapshot(db,now+121,str(department))["selected"]["available"]==0
        assert len(snap["recent"])==2 and snap["recent"][0]["action"]=="Actividad registrada"
        assert not ops.authorized(db,{"role":"Administrador","first_login":0},True)
        db.run("DELETE FROM sessions WHERE token=?",desk.digest("active"))
        assert db.one("SELECT COUNT(*) AS n FROM operation_presence")["n"]==0
        db.conn.close()
        print("OPERATION_LIVE_OK: private route, no-store, roster, tiers, stale presence, sanitized audit, session cleanup")
if __name__=="__main__": main()
