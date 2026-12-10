"""Department scoped BI, productivity and period regressions. Disposable database only."""
import io,json,os,sys,tempfile,time
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlencode
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
def main():
    with tempfile.TemporaryDirectory() as tmp:
        for key in ("DATABASE_URL","RAILWAY_ENVIRONMENT_ID","ASIT_SUPERUSER_RFC","ASIT_SECOND_SUPERUSER_NAME"):
            os.environ.pop(key,None)
        from cryptography.fernet import Fernet
        os.environ.update(SQLITE_PATH=tmp+"/bi.sqlite",ADMIN_RFC="DEMO000101AAA",ADMIN_INITIAL_PASSWORD="SoloPrueba12345678",ASIT_SECURITY_KEY=Fernet.generate_key().decode())
        if os.getenv("ASIT_AUDIT_POSTGRES")=="1":
            import psycopg2
            dsn="postgresql://asit_test:asit_test@127.0.0.1:5432/asit_test"
            with psycopg2.connect(dsn) as c:
                with c.cursor() as cur:cur.execute("CREATE SCHEMA bi_department_test")
            os.environ["DATABASE_URL"]=dsn+"?options=-csearch_path%3Dbi_department_test"
        import desk,bi
        from openpyxl import load_workbook
        desk.initialize()
        db=desk.DB();now=int(time.time())
        db.run("UPDATE users SET first_login=0 WHERE id=1")
        def user(i,role,area):
            dep=db.one("SELECT id FROM iam_departments WHERE name=?",area)["id"] if area else None
            return db.one("INSERT INTO users(rfc,name,department,department_id,role,password,first_login) VALUES(?,?,?,?,?,'test',0) RETURNING id",f"BIQA001{i:03d}ABC",f"Persona {i}",area or "",dep,role)["id"]
        supervisor=user(1,"Supervisor","Sistemas");agent=user(2,"Agente","Sistemas");zero=user(3,"Agente","Sistemas")
        foreign=user(4,"Agente","Redes Farmacia");other_supervisor=user(5,"Supervisor","Redes Farmacia");no_area=user(6,"Supervisor",None)
        pid=db.one("INSERT INTO projects(name,description,owner) VALUES(?,?,?) RETURNING id","Proyecto QA BI","",1)["id"]
        for uid in (supervisor,agent,zero,foreign,other_supervisor,no_area):
            db.run("INSERT INTO members VALUES(?,?)",pid,uid)
        def ticket(title,area,assignee,state):
            iid=desk.issue_lifecycle.create(db,pid,title,"QA","Media",state,1,assignee,now)
            db.run("INSERT INTO issue_class(issue,kind,area) VALUES(?,?,?) ON CONFLICT(issue) DO UPDATE SET area=excluded.area",iid,"",area)
            db.run("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?)",iid,1,"Incidencia registrada.",now)
            return iid
        pending=ticket("BI-PENDIENTE","Sistemas",agent,"Nueva")
        finished=ticket("BI-FINALIZADA","Sistemas",agent,"Resuelta")
        confidential=ticket("BI-OTRO-DEPARTAMENTO","Redes Farmacia",foreign,"Nueva")
        db.run("INSERT INTO resolutions(issue,uid) VALUES(?,?) ON CONFLICT(issue) DO UPDATE SET uid=excluded.uid",finished,zero)
        db.conn.commit()
        for uid in (1,supervisor,agent,other_supervisor,no_area):
            key="bi-test-"+str(uid)
            db.run("INSERT INTO sessions VALUES(?,?,?,?)",desk.digest(key),uid,"csrf",now+7200)
            desk.security.record_session(db,desk.digest(key),now,True)
        db.conn.commit()
        def call(uid,path,params=None,expected=200):
            env=dict(PATH_INFO=path,QUERY_STRING=urlencode(params or {},doseq=True),REQUEST_METHOD="GET",CONTENT_LENGTH="0",HTTP_COOKIE="desk=bi-test-"+str(uid))
            env["wsgi.input"]=io.BytesIO(b"");result=[]
            raw=b"".join(desk.application(env,lambda s,h:result.append(int(s.split()[0]))))
            assert result[0]==expected,(path,result[0],raw[:200])
            return raw
        def data(uid,params=None):
            return json.loads(call(uid,"/api/reportes/bi-data",params or {"period":"day"}))
        d=data(supervisor);assert {r["id"] for r in d["tickets"]}=={pending,finished},d["tickets"]
        assert d["options"]["areas"]==["Sistemas"]
        assert foreign not in {int(i) for i,n in d["options"]["responsables"]}
        prod={r["id"]:r for r in d["productivity"]}
        assert set(prod)=={agent,zero}
        assert (prod[agent]["assigned"],prod[agent]["finalized"],prod[agent]["pending"],prod[agent]["completion"])==(2,1,1,50.0)
        assert prod[zero]["assigned"]==0 and prod[zero]["resolved"]==1 and prod[zero]["completion"] is None
        assert not data(supervisor,{"period":"day","area":"Redes Farmacia"})["tickets"]
        assert {r["id"] for r in data(other_supervisor)["tickets"]}=={confidential}
        assert not data(no_area)["tickets"] and not data(no_area)["productivity"]
        assert {r["id"] for r in data(1)["tickets"]}=={pending,finished,confidential}
        assert confidential not in {r["id"] for r in data(agent)["tickets"]}
        for fmt in ("","ejecutivo"):
            book=load_workbook(io.BytesIO(call(supervisor,"/reportes/exportar-excel-bi",{"period":"day","entrega":fmt})))
            rows=list(book["Detalle_Tickets"].iter_rows(min_row=2,values_only=True))
            assert {r[1] for r in rows}=={"BI-PENDIENTE","BI-FINALIZADA"}
        assert b"BI-OTRO-DEPARTAMENTO" not in call(supervisor,"/reportes",{"period":"day"})
        for period in ("day","week","month"):
            f,first,last=bi.filters({"QUERY_STRING":"period="+period},now,desk.Notice)
            today=bi.day(now);assert last==today
            assert first==(today if period=="day" else today-timedelta(days=today.weekday()) if period=="week" else today.replace(day=1))
        print("BI_DEPARTMENT_OK: supervisor isolation, no-area denial, admin scope, assigned cohort, exports and calendar")
        db.conn.close()
if __name__=="__main__":main()
