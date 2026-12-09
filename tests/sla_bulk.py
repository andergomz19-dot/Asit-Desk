"""Pruebas de integración de SLA y carga masiva, exclusivamente en BD temporal."""
import base64
import csv
import io
import json
import os
import sys
import tempfile
import time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

def main():
    with tempfile.TemporaryDirectory() as tmp:
        os.environ.pop("DATABASE_URL",None)
        os.environ.pop("RAILWAY_ENVIRONMENT_ID",None)
        os.environ.update(SQLITE_PATH=tmp+"/desk.sqlite",ADMIN_RFC="DEMO000101AAA",ADMIN_INITIAL_PASSWORD="SoloPrueba12345")
        import desk
        import bulk_users
        import sla_catalog
        from openpyxl import load_workbook
        desk.initialize()
        db=desk.DB()
        official=[r for r in sla_catalog.all_records(db) if r["code"].startswith("official-sla-")]
        # Production extended the catalogue after the original 24-entry fixture.
        expected={(area.casefold(),track,name,days) for area,track,name,days in sla_catalog.SEED}
        assert len(official)==len(expected)
        assert {(r["department_name"].casefold(),r["subarea"],r["name"],r["duration"]) for r in official}==expected
        assert sla_catalog.seed(db)==0
        db.run("UPDATE users SET first_login=0 WHERE id=1")
        now=int(time.time())
        db.run("INSERT INTO sessions VALUES(?,?,?,?)",desk.digest("admin"),1,"token",now+7200);desk.security.record_session(db,desk.digest("admin"),int(time.time()),True)
        db.run("INSERT INTO projects(name,description,owner) VALUES('Cliente prueba','',1)")
        pid=db.one("SELECT id FROM projects WHERE name='Cliente prueba'")["id"]
        db.run("INSERT INTO issues(project,title,impact,priority,state,reporter,updated) VALUES(?,?,?,'Media','Nueva',1,?)",pid,"Prueba SLA","Prueba",now)
        iid=db.one("SELECT id FROM issues WHERE title='Prueba SLA'")["id"]
        resolver=db.one("INSERT INTO users(rfc,name,department,role,password,first_login) VALUES(?,?,?,?,?,0) RETURNING id","TEST960101ABC","Agente de resolución","Redes Personas Morales","Agente","test")["id"]
        db.run("INSERT INTO members VALUES(?,?)",pid,resolver)
        db.conn.commit()
        def call(path,method="GET",payload=None,status=200,csrf="token"):
            route,_,query=path.partition("?")
            body=json.dumps(payload).encode() if payload is not None else b""
            env=dict(PATH_INFO=route,QUERY_STRING=query,REQUEST_METHOD=method,CONTENT_TYPE="application/json",CONTENT_LENGTH=str(len(body)),HTTP_COOKIE="desk=admin",HTTP_X_CSRFTOKEN=csrf)
            env["wsgi.input"]=io.BytesIO(body)
            got=[]
            raw=b"".join(desk.application(env,lambda s,h:got.append(int(s.split()[0]))))
            assert got==[status],(path,got,raw[:500])
            return raw
        url="/incidencias/"+str(iid)+"/quick-update"
        switch=json.loads(call(url,"POST",dict(campo="area",valor="Redes Personas Morales",version=now)))
        assert switch["sla"]["area_assigned_at"] and switch["sla"]["sla_due_at"] is None
        start=switch["sla"]["area_assigned_at"]
        sample=dict(area_assigned_at=100,sla_due_at=100+86400,yellow_percent=35)
        assert sla_catalog.evaluate(sample,"Redes","Nueva",100)["tone"]=="green"
        assert sla_catalog.evaluate(sample,"Redes","Nueva",100+int(86400*.65))["tone"]=="yellow"
        assert sla_catalog.evaluate(sample,"Redes","Nueva",100+86400)["tone"]=="red"
        assert sla_catalog.evaluate(dict(sample,sla_completed_at=110),"Redes","Cerrada",999999)["tone"]=="green"
        select=json.loads(call(url,"POST",dict(campo="kind",valor="official-sla-16",version=switch["version"])))
        assert select["sla"]["sla_due_at"]==start+3*86400
        version=select["version"]
        priority=json.loads(call(url,"POST",dict(campo="prioridad",valor="Alta",version=version)))
        assert priority["sla"]["area_assigned_at"]==start and priority["sla"]["sla_due_at"]==start+3*86400
        call(url,"POST",dict(campo="estatus",valor="Resuelta",version=priority["version"]),status=400)
        from urllib.parse import urlencode
        def close_detail(data,status=303):
            body=urlencode(dict(data,csrf="token")).encode()
            env=dict(PATH_INFO="/incidencias/"+str(iid),QUERY_STRING="",REQUEST_METHOD="POST",
                     CONTENT_TYPE="application/x-www-form-urlencoded",CONTENT_LENGTH=str(len(body)),HTTP_COOKIE="desk=admin")
            env["wsgi.input"]=io.BytesIO(body)
            got=[]
            raw=b"".join(desk.application(env,lambda s,h:got.append(int(s.split()[0]))))
            assert got==[status],(got,raw[:500])
        closure=dict(state="Resuelta",version=priority["version"],body="Solución verificada.",
            closure_client="pemex",closure_resolver=str(resolver),closure_solution="solution-type-cliente")
        close_detail(dict(closure,closure_solution=""),400)
        close_detail(dict(closure,closure_resolver="1"),400)
        close_detail(closure)
        closed=sla_catalog.snapshot(db,iid)
        assert closed["sla_completed_at"] and closed["classification_close"]=="official-sla-16"
        frozen=closed["sla_completed_at"]
        closure.update(state="Cerrada",version=db.one("SELECT updated FROM issues WHERE id=?",iid)["updated"])
        close_detail(closure)
        assert sla_catalog.snapshot(db,iid)["sla_completed_at"]==frozen
        assert ('data-id="'+str(iid)+'"').encode() not in call("/incidencias")
        archived=call("/incidencias?estado=__closed__")
        assert ('data-id="'+str(iid)+'"').encode() in archived and b"data-sla" in archived
        assert b"data-sla" in call("/incidencias/"+str(iid))
        directory=call("/usuarios")
        assert b'href="/control-de-acceso/carga-masiva"' in directory and b"Carga masiva de usuarios" in directory
        assert b"Carga masiva de usuarios" in call("/control-de-acceso/carga-masiva")
        base="/api/admin/usuarios/"
        book=load_workbook(io.BytesIO(call(base+"layout-template?format=xlsx")))
        assert "Catálogos Válidos" in book.sheetnames
        assert tuple(c.value for c in book["Carga_Usuarios"][1])==bulk_users.HEADERS
        assert call(base+"layout-template?format=csv").startswith(b"\xef\xbb\xbf")
        def payload(rows):
            s=io.StringIO();w=csv.writer(s);w.writerow(bulk_users.HEADERS);w.writerows(rows)
            return dict(filename="test.csv",file=base64.b64encode(s.getvalue().encode("utf-8-sig")).decode())
        p=payload([("Usuario prueba","TEST000101ABC","","Redes Farmacia","Técnico","Cliente prueba","activo","temporal"),
                   ("Fila inválida","MAL","","Redes Farmacia","Usuario","No existe","activo","temporal")])
        count=db.one("SELECT COUNT(*) AS n FROM users")["n"]
        call(base+"bulk-preview","POST",p,status=403,csrf="malo")
        prev=json.loads(call(base+"bulk-preview","POST",p))
        assert prev["summary"]["ready"]==1 and prev["summary"]["errors"]==1
        assert db.one("SELECT COUNT(*) AS n FROM users")["n"]==count
        commit=dict(p,fingerprint=prev["fingerprint"],duplicate_policy="skip")
        call(base+"bulk-commit","POST",dict(commit,fingerprint="incorrecto"),status=409)
        result=json.loads(call(base+"bulk-commit","POST",commit))
        assert result["created"]==1 and result["skipped"]==1
        row=db.one("SELECT id,first_login,password,role FROM users WHERE rfc='TEST000101ABC'")
        assert row["first_login"] and row["role"]=="Agente"
        assert db.one("SELECT project FROM members WHERE uid=?",row["id"])["project"]==pid
        report=load_workbook(io.BytesIO(base64.b64decode(result["reports"]["xlsx"])),read_only=True)
        raw=report.active["E2"].value
        assert desk.iam.verify_password(row["password"],raw) and raw!=row["password"]
        second=json.loads(call(base+"bulk-preview","POST",p))
        assert second["rows"][0]["existing_id"]==row["id"]
        skipped=json.loads(call(base+"bulk-commit","POST",dict(p,fingerprint=second["fingerprint"],duplicate_policy="skip")))
        assert skipped["created"]==0 and not skipped["reports"]
        assert db.one("SELECT password FROM users WHERE id=?",row["id"])["password"]==row["password"]
        admin_payload=payload([("Admin comodín","GLOB000101ABC","","","Administrador","","activo","temporal")])
        admin_preview=json.loads(call(base+"bulk-preview","POST",admin_payload))
        assert admin_preview["summary"]["ready"]==1
        admin_commit=dict(admin_payload,fingerprint=admin_preview["fingerprint"],duplicate_policy="skip",confirm_admin=True)
        assert json.loads(call(base+"bulk-commit","POST",admin_commit))["created"]==1
        assert db.one("SELECT department_id FROM users WHERE rfc='GLOB000101ABC'")["department_id"] is None
        db.conn.close()
        print("SLA y carga masiva: semilla, reloj, cierre, layout, previsualización, validación y persistencia aprobados.")
if __name__=="__main__":
    main()
