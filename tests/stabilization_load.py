# -*- coding: utf-8 -*-
"""Bounded, read-only load on a local disposable PostgreSQL CI schema, never Railway."""
import concurrent.futures as cf
import io, json, math, os, sys, time, uuid
from pathlib import Path
from collections import Counter, defaultdict
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
def main():
    if os.getenv("GITHUB_ACTIONS")!="true":raise SystemExit("Only the isolated GitHub Actions runner may execute this test.")
    for key in ("DATABASE_URL","RAILWAY_ENVIRONMENT_ID","MS_CLIENT_ID","MS_CLIENT_SECRET","UPTIMEROBOT_API_KEY","OPENAI_API_KEY"):
        os.environ.pop(key,None)
    import psycopg2
    from psycopg2 import sql
    from cryptography.fernet import Fernet
    dsn="postgresql://asit_test:asit_test@127.0.0.1:5432/asit_test"
    schema="load_"+uuid.uuid4().hex
    admin=psycopg2.connect(dsn)
    admin.autocommit=True
    try:
        with admin.cursor() as cursor:cursor.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        os.environ.update(DATABASE_URL=dsn+"?options=-csearch_path%3D"+schema,ADMIN_RFC="DEMO000101AAA",ASIT_SUPERUSER_RFC="DEMO000101AAA",ADMIN_INITIAL_PASSWORD="SoloPrueba12345678",ASIT_SECURITY_KEY=Fernet.generate_key().decode())
        import desk
        desk.initialize()
        db=desk.DB();now=int(time.time());root=desk.superuser.owner_id(db)
        db.run("UPDATE users SET first_login=0 WHERE id=?",root)
        dep=db.one("SELECT id FROM iam_departments WHERE name=?","Sistemas")["id"]
        pid=db.one("INSERT INTO projects(name,description,owner) VALUES(?,?,?) RETURNING id","QA carga","Sintético",root)["id"]
        users=[]
        for i in range(50):
            uid=db.one("INSERT INTO users(rfc,name,department,department_id,role,password,first_login) VALUES(?,?,?,?,?,'test',0) RETURNING id",f"TSTX001{i:03d}ABC",f"Agente QA {i}","Sistemas",dep,"Agente")["id"]
            db.run("INSERT INTO members VALUES(?,?)",pid,uid)
            key=f"load-session-{i}"
            db.run("INSERT INTO sessions VALUES(?,?,?,?)",desk.digest(key),uid,"csrf",now+7200)
            desk.security.record_session(db,desk.digest(key),now,True)
            users.append((key,uid))
        for i in range(350):
            iid=desk.issue_lifecycle.create(db,pid,f"Solicitud sintética {i}","Carga controlada","Media","Nueva",root,users[i%50][1],now)
            desk.assign_folio(db,iid,"pemex")
            db.run("INSERT INTO issue_clients(issue,client) VALUES(?,?) ON CONFLICT(issue) DO UPDATE SET client=excluded.client",iid,"pemex")
            db.run("INSERT INTO issue_class(issue,kind,area) VALUES(?,?,?) ON CONFLICT(issue) DO UPDATE SET kind=excluded.kind,area=excluded.area",iid,"","Sistemas")
        predicate,args=desk.routing_policy.issue_scope(db,users[0][1],False)
        assert db.one("SELECT COUNT(*) AS n FROM issues i WHERE "+predicate,*args)["n"]==350
        db.conn.commit();db.conn.close()
        routes=["/","/incidencias","/health"]
        def hit(task):
            index,path=task
            env=dict(PATH_INFO=path,REQUEST_METHOD="GET",QUERY_STRING="",CONTENT_LENGTH="0",HTTP_COOKIE="desk="+users[index%50][0])
            env["wsgi.input"]=io.BytesIO(b"");result=[]
            start=time.perf_counter()
            try:
                b=b"".join(desk.application(env,lambda s,h:result.append(int(s.split()[0]))))
                status=result[0]
                if path=="/incidencias" and b"Solicitud sint" not in b: status=598
            except Exception as err:
                status=500
                print("LOAD_EXCEPTION",type(err).__name__,flush=True)
            return path,status,(time.perf_counter()-start)*1000
        # Compare exact baseline files in a separate subprocess on the same runner,
        # with identical seeded data and deterministic warm-up; no external credentials.
        for i,route in enumerate(routes):
            _,status,_=hit((i,route))
            assert status==200,(route,status)
        mode=os.environ.get("ASIT_LOAD_VARIANT","candidate")
        for repetition in range(3):
            for concurrency in (5,15,50):
                tasks=[(i,routes[i%len(routes)]) for i in range(concurrency*3)]
                started=time.perf_counter()
                with cf.ThreadPoolExecutor(max_workers=concurrency) as pool:rows=list(pool.map(hit,tasks))
                times=sorted(x[2] for x in rows);statuses=Counter(x[1] for x in rows)
                by=defaultdict(list)
                for path,status,ms in rows:by[path].append(ms)
                percentile=lambda v:round(sorted(v)[math.ceil(len(v)*.95)-1],1)
                summary=dict(variant=mode,repetition=repetition+1,concurrency=concurrency,requests=len(rows),statuses=dict(statuses),p95_ms=percentile(times),per_route_p95={p:percentile(v) for p,v in by.items()},elapsed_s=round(time.perf_counter()-started,2))
                print("LOAD_RESULT "+json.dumps(summary,sort_keys=True),flush=True)
                assert statuses=={200:len(rows)},summary
        print("LOAD_OK: 50 sessions, 350 visible synthetic tickets; timings are diagnostic")
    finally:
        with admin.cursor() as cursor:cursor.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
        admin.close()
if __name__=="__main__":main()
