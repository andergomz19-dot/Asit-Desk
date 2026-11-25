"""Pruebas WSGI de Academy y BI sobre datos aislados de SQLite."""
import io
import json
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
        from openpyxl import load_workbook
        desk.initialize()
        db=desk.DB()
        admin=db.one("SELECT id,department FROM users WHERE rfc='DEMO000101AAA'"); uid=admin["id"]
        db.run("UPDATE users SET first_login=0 WHERE id=?",uid)
        def user(rfc,name):
            return db.one("INSERT INTO users(rfc,name,department,role,password,first_login) VALUES(?,?,?,'Agente','hash-de-prueba',0) RETURNING id",rfc,name,admin["department"])["id"]
        learner=user("TEST000101ABC","Alumno prueba")
        denied=user("TEST000102ABC","Otro alumno")
        now=int(time.time())
        for cookie,actor in (("admin",uid),("learner",learner),("denied",denied)):
            db.run("INSERT INTO sessions VALUES(?,?,?,?)",desk.digest(cookie),actor,"csrf",now+7200);desk.security.record_session(db,desk.digest(cookie),int(time.time()),True)
        def course(name,shared):
            return db.one("INSERT INTO manual_groups(name,shared) VALUES(?,?) RETURNING id",name,shared)["id"]
        def lesson(gid,title,path):
            mid=db.one("INSERT INTO manuals(title,filename,mime,content) VALUES(?,?,'application/pdf',?) RETURNING id",title,path.split("/")[-1],b"%PDF-1.4\n%%EOF")["id"]
            db.run("INSERT INTO manual_paths VALUES(?,?,?)",mid,gid,path)
            return mid
        gid=course("Curso privado",0)
        mid=lesson(gid,"Guía","Curso/01 Introducción/02 Guía.pdf")
        mid2=lesson(gid,"Guía 2","Curso/02 Ejercicios/01 Guía.pdf")
        shared=course("Curso abierto",1)
        mid3=lesson(shared,"Material","Material.pdf")
        db.run("INSERT INTO manual_readers VALUES(?,?)",gid,learner)
        desk.academy.metadata(db,gid,dict(academy_area=admin["department"],academy_minutes="20",academy_mandatory="1"),desk.Notice)
        def project(name):
            return db.one("INSERT INTO projects(name,description,owner) VALUES(?,'',?) RETURNING id",name,uid)["id"]
        public=project("Cliente visible")
        private=project("Cliente reservado")
        db.run("INSERT INTO members VALUES(?,?)",public,learner)
        def ticket(pid,title,state,priority,assignee,created):
            iid=db.one("INSERT INTO issues(project,title,impact,priority,state,reporter,assignee,updated) VALUES(?,?,'',?,?,?,?,?) RETURNING id",pid,title,priority,state,uid,assignee,now)["id"]
            if created is not None:
                db.run("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?)",iid,uid,"Incidencia registrada.",created)
            return iid
        first=ticket(public,"=NO_EJECUTAR","Resuelta","Media",learner,now-3600)
        second=ticket(public,"Pendiente","Nueva","Crítica",None,now-1800)
        third=ticket(private,"Confidencial","Nueva","Alta",denied,now-900)
        unknown=ticket(public,"Sin fecha","Nueva","Media",learner,None)
        db.run("INSERT INTO issue_class(issue,kind,area) VALUES(?,'','Sistemas')",first)
        db.run("INSERT INTO resolutions VALUES(?,?)",first,learner)
        db.run("""INSERT INTO issue_closure(issue,request_type,client,resolver,resolver_name,area_code,area_name,
            solution_code,solution_name,description,state,actor,stamp) VALUES(?,'CLIENTE','pemex',?,'Técnico de prueba','area-0','Sistemas','solution-0','Asesoría','Prueba','Resuelta',?,?)""",first,learner,learner,now-600)
        db.run("""INSERT INTO issue_sla(issue,area,kind,area_assigned_at,sla_due_at,sla_completed_at,resolved_at)
            VALUES(?,'Sistemas','',?,?,?,?)""",first,now-3000,now+1800,now-600,now-600)
        db.conn.commit()
        def call(path,method="GET",payload=None,cookie="learner",csrf="csrf",expected=200):
            route,_,query=path.partition("?")
            body=json.dumps(payload or {}).encode() if method=="POST" else b""
            env=dict(PATH_INFO=route,QUERY_STRING=query,REQUEST_METHOD=method,CONTENT_LENGTH=str(len(body)),
                HTTP_COOKIE="desk="+cookie,HTTP_X_CSRFTOKEN=csrf,CONTENT_TYPE="application/json")
            env["wsgi.input"]=io.BytesIO(body)
            result=[]
            raw=b"".join(desk.application(env,lambda s,h:result.append((int(s.split()[0]),dict(h)))))
            assert result[0][0]==expected,(path,result[0][0],raw[:500])
            return raw,result[0][1]
        def api(path,**kw):
            return json.loads(call(path,**kw)[0])
        assert b"ASIT Academy" in call("/manuales")[0]
        assert b"Curso privado" not in call("/manuales",cookie="denied")[0]
        assert b"Curso abierto" in call("/manuales",cookie="denied")[0]
        assert call(f"/manuales/{mid}/ver")[1]["X-Frame-Options"]=="SAMEORIGIN"
        call(f"/manuales/{mid}/ver",cookie="denied",expected=404)
        call(f"/manuales/{mid}/descargar",cookie="denied",expected=404)
        path=f"/api/academia/lecciones/{mid}/progreso"
        api(path,method="POST",payload={"completed":True},cookie="denied",expected=404)
        api(path,method="POST",payload={"completed":True},csrf="malo",expected=403)
        result=api(path,method="POST",payload={"completed":True,"seconds_seen":7})
        course_data=next(c for c in result["courses"] if c["id"]==gid)
        assert course_data["done"]==1 and course_data["percent"]==50
        assert course_data["lessons"][0]["module"]=="01 Introducción"
        assert db.one("SELECT completed FROM progreso_capacitacion WHERE uid=? AND lesson=?",learner,mid)["completed"]==1
        assert not db.one("SELECT uid FROM progreso_capacitacion WHERE uid=? AND lesson=?",denied,mid)
        assert result["summary"]["resume"]==mid2
        assert b"Cumplimiento de capacitaci" in call("/manuales",cookie="admin")[0]
        assert desk.academy.compliance(db)[0]["lessons"]==2
        data_path="/api/reportes/bi-data"
        start=desk.bi.day(now-7200).isoformat();end=desk.bi.day(now).isoformat()
        params=urlencode(dict(date_from=start,date_to=end))
        data=api(data_path+"?"+params)
        assert {r["id"] for r in data["tickets"]}=={first}
        assert data["tickets"][0]["client"]=="PEMEX"
        assert {x[0] for x in api(data_path+"?"+params,cookie="admin")["options"]["clientes"]}=={"c:"+k for k in desk.CLIENTS}
        assert {r["id"] for r in api(data_path+"?"+params+"&"+urlencode({"cliente":json.dumps(["c:pemex","c:nafin"])}))["tickets"]}=={first}
        assert data["unknown_creation"]==0 and data["measured"]==1
        kpis={k["key"]:k["value"] for k in data["kpis"]}
        assert kpis["total"]==1 and kpis["closed"]==0 and kpis["resolution"]==0 and kpis["sla"]==100
        assert kpis["mttr"]==round(3000/3600,2) and kpis["risk"]==0
        assert data["ranking"][0]["resolved"]==1
        assert len(api(data_path+"?"+params,cookie="admin")["tickets"])==1
        assert api(data_path+"?"+params,cookie="denied")["tickets"]==[]
        query=params+"&estado=Resuelta"
        assert [r["id"] for r in api(data_path+"?"+query)["tickets"]]==[first]
        raw,_=call("/reportes/exportar-excel-bi?"+query)
        book=load_workbook(io.BytesIO(raw))
        assert book.sheetnames==["Resumen_Ejecutivo_BI","Productividad_Tecnicos","Detalle_Tickets"]
        assert book["Detalle_Tickets"].max_row==2
        assert book["Detalle_Tickets"]["B2"].data_type=="s"
        assert book["Detalle_Tickets"]["B2"].value=="=NO_EJECUTAR"
        assert b"Centro Ejecutivo BI" in call("/reportes?"+params)[0]
        db.run("INSERT INTO user_permissions(uid,permission,enabled) VALUES(?,'reports',0)",learner)
        db.conn.commit()
        api(data_path+"?"+params,expected=403)
        call("/reportes/exportar-excel-bi?"+params,expected=403)
        db.conn.close()
        desk.initialize()
        print("Academy/BI: ACL, CSRF, migración, progreso, alcance, SLA, filtros y Excel aprobados.")
if __name__=="__main__":
    main()
