"""Prueba de integración sobre una base SQLite temporal. Ejecutar desde la raíz."""
import json
import io
import os
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    with tempfile.TemporaryDirectory() as tmp:
        os.environ.pop("DATABASE_URL", None)
        os.environ.pop("RAILWAY_ENVIRONMENT_ID", None)
        os.environ.update(SQLITE_PATH=tmp+"/desk.sqlite", ADMIN_RFC="DEMO000101AAA",
                          ADMIN_INITIAL_PASSWORD="solo-prueba-local")
        import desk
        desk.initialize()
        db = desk.DB()
        db.run("UPDATE users SET first_login=0")
        db.run("""INSERT INTO users(rfc,name,department,role,password,first_login)
                  VALUES('TEST000101ABC','Técnico','CAT','Agente','test',0)""")
        now = int(time.time())
        for uid in (1,2):
            db.run("INSERT INTO sessions VALUES(?,?,?,?)",desk.digest(str(uid)),uid,"token",now+7200);desk.security.record_session(db,desk.digest(str(uid)),int(time.time()),True)
        db.run("INSERT INTO projects(name,description,owner) VALUES('Cliente A','',1),('Cliente B','',1)")
        db.run("INSERT INTO members VALUES(1,2)")
        for project in (1,2):
            db.run("""INSERT INTO issues(project,title,impact,priority,state,reporter,assignee,updated)
                      VALUES(?,?,'Prueba','Media','Nueva',1,2,?)""",project,f"Prueba cliente {project}",now)
        db.conn.commit()

        def request(path, data=None, user=1, status=200):
            route, _, query = path.partition('?')
            body = urlencode(dict(csrf="token", **data)).encode() if data is not None else b""
            env = dict(PATH_INFO=route,QUERY_STRING=query,REQUEST_METHOD="POST" if body else "GET",
                       CONTENT_LENGTH=str(len(body)),HTTP_COOKIE=f"desk={user}")
            env["wsgi.input"] = io.BytesIO(body)
            result = []
            html = b"".join(desk.application(env, lambda s,h:result.append(int(s.split()[0])))).decode()
            assert result == [status], (path,result,html[-600:])
            return html

        request("/clasificaciones", user=2, status=403)
        assert "Sin área asignada" in request("/clasificaciones")
        assert "Subárea / Track" in request("/clasificaciones?nueva=1")
        form = dict(project="1",name="Prueba NUR",description="Revisión",priority="Alta",
                    duration="2",unit="horas",area_CAT="on",person_2="on",minutes="30")
        request("/clasificaciones",dict(form,duration="0"),status=400)
        request("/clasificaciones",form,status=303)
        code = db.one("SELECT code FROM classification_catalog WHERE name='Prueba NUR'")["code"]
        assert code in request("/incidencias/1")
        assert code not in request("/incidencias/2")
        assert "Prueba NUR" in request("/clasificaciones?q=CAT")
        incident = dict(version=now,state="Nueva",priority="Alta",assignee="2",mode="internal",kind=code,area="CAT")
        request("/incidencias/2",incident,status=400)
        request("/incidencias/1",incident,status=303)
        listing = request("/incidencias?clasificacion="+code)
        # Server-side filtering must exclude nonmatching rows, not hide them
        # in the DOM (pagination deliberately does not load the other records).
        import re
        assert re.search(r'<tr\s+data-id="1"',listing)
        assert not re.search(r'<tr\s+(?:hidden\s+)?data-id="2"',listing)
        assert "Mostrando 1–1 de 1 incidencias" in listing
        unfiltered=request("/incidencias")
        assert re.search(r'<tr\s+data-id="2"',unfiltered)
        assert f'data-kind="{code}"' in request("/?tab=programador",user=2)
        stamp = db.one("SELECT updated FROM issues WHERE id=1")["updated"]
        assigned_at=db.one("SELECT area_assigned_at FROM issue_sla WHERE issue=1")["area_assigned_at"]
        for elapsed, count in ((1799,0),(1800,1),(3600,1)):
            rows = desk.notifications.feed(db,2,False,True,True,assigned_at+elapsed)
            notices = [r for r in rows if r["kind"]=="reminder"]
            assert len(notices)==count and (not count or notices[0]["stamp"]==assigned_at+(elapsed//1800)*1800), (elapsed, notices)
        update = dict(form,code=code,revision="1",name="NUR revisado")
        request("/clasificaciones",update,status=303)
        request("/clasificaciones",update,status=409)
        request("/clasificaciones",dict(action="archive",confirm="yes",code=code,revision="2"),status=303)
        desk.initialize()
        assert "NUR revisado" in request("/incidencias")
        assert db.one("SELECT archived FROM classification_catalog WHERE code=?",code)["archived"]==1
        assert not any(r["kind"]=="reminder" for r in desk.notifications.feed(db,2,False,True,True,assigned_at+3600))
        def api(path, payload, user=1, csrf="token", status=200):
            body=json.dumps(payload).encode()
            env=dict(PATH_INFO=path, REQUEST_METHOD="POST", CONTENT_TYPE="application/json",
                     CONTENT_LENGTH=str(len(body)), HTTP_COOKIE=f"desk={user}", HTTP_X_CSRFTOKEN=csrf)
            env["wsgi.input"]=io.BytesIO(body)
            result=[]
            raw=b"".join(desk.application(env,lambda s,h:result.append(int(s.split()[0]))))
            assert result==[status],(result,raw)
            return json.loads(raw)

        url="/incidencias/1/quick-update"
        switch=dict(campo="area",valor="REDES",version=stamp)
        api(url,switch,csrf="invalid",status=403)
        api("/incidencias/2/quick-update",switch,user=2,status=404)
        result=api(url,switch)
        assert result["responsable"]=="" and result["area"]=="REDES" and result["estatus"]=="Escalada"
        api(url,switch,status=409)
        api(url,dict(campo="responsable",valor="2",version=result["version"]),status=400)
        result=api(url,dict(campo="area",valor="CAT",version=result["version"]))
        result=api(url,dict(campo="responsable",valor="2",version=result["version"]))
        assert result["estatus"]=="Escalada"
        assert 'button class="triage-pill" data-cell="estatus"' in request("/incidencias")
        payload=dict(campo="estatus",valor="Resuelta",version=result["version"])
        api(url,payload,status=400)
        assert db.one("SELECT state FROM issues WHERE id=1")["state"]=="Escalada"
        # Complete classification from detail in this regression; the resolver and area are derived from the ticket.
        detail=dict(state="Resuelta",version=result["version"],body="Configuración validada.",
                    closure_client="pemex",closure_solution="solution-type-cliente",closure_classification="official-sla-13")
        request("/incidencias/1",dict(detail,closure_solution=""),status=400)
        request("/incidencias/1",dict(detail,closure_solution="solution-0"),status=400)
        # Existing legacy records are retained but no obsolete standard options are active.
        db.run("INSERT INTO closure_options(code,category,name,normalized,active) VALUES(?,?,?,?,1) ON CONFLICT DO NOTHING","solution-0","solution","Configuración","configuración")
        db.run("DELETE FROM closure_catalog_migrations WHERE version=2")
        desk.closure_catalog.install(db)
        db.conn.commit()
        assert db.one("SELECT active FROM closure_options WHERE code=?","solution-0")["active"]==0
        assert {x["name"] for x in desk.closure_catalog.directory(db,1)["solutions"]}=={"Interna","Cliente","Derechohabiente","Proveedor"}
        request("/incidencias/1",detail,status=303)
        assert db.one("SELECT state FROM issues WHERE id=1")["state"]=="Resuelta"
        assert db.one("SELECT uid FROM resolutions WHERE issue=1")["uid"]==2
        assert desk.sla_catalog.normalized_area(db.one("SELECT area_name FROM issue_closure WHERE issue=1")["area_name"])=="cat"
        stamp=db.one("SELECT updated FROM issues WHERE id=1")["updated"]
        api(url,dict(campo="estatus",valor="Cerrada",version=stamp),status=400)
        request("/incidencias/1",dict(detail,state="Cerrada",version=stamp),status=303)
        assert db.one("SELECT state FROM issues WHERE id=1")["state"]=="Cerrada"
        assert db.one("SELECT classification_close FROM issue_sla WHERE issue=1")["classification_close"]=="official-sla-13"
        assert db.one("SELECT archived FROM classification_catalog WHERE code=?",code)["archived"]==1
        beat=dict(tab="00000000-0000-4000-8000-000000000002",age=0)
        api("/api/presence/heartbeat",beat,user=2)
        assert desk.triage.presence(db,int(time.time()))[2]=="online"
        api("/api/presence/heartbeat",dict(beat,age=601),user=2)
        assert desk.triage.presence(db,int(time.time()))[2]=="away"
        request("/salir",{},user=2,status=303)
        assert 2 not in desk.triage.presence(db,int(time.time()))
        db.conn.close()


if __name__ == "__main__":
    main()
