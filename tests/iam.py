"""Integración IAM WSGI/SQLite: no usa cuentas ni datos de producción."""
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
        desk.initialize()
        db=desk.DB()
        admin=db.one("SELECT id,password,department_id FROM users WHERE rfc='DEMO000101AAA'")
        uid=admin["id"]; dep=admin["department_id"]
        assert dep and desk.iam.verify_password(admin["password"],"SoloPrueba12345")
        db.run("UPDATE users SET first_login=0 WHERE id=?",uid)
        db.run("INSERT INTO sessions VALUES(?,?,?,?)",desk.digest("admin"),uid,"csrf",int(time.time())+7200);desk.security.record_session(db,desk.digest("admin"),int(time.time()),True)
        db.run("INSERT INTO projects(name,description,owner) VALUES('Cliente IAM','',?)",uid)
        pid=db.one("SELECT id FROM projects WHERE name='Cliente IAM'")["id"]
        db.conn.commit()
        def call(path,method="GET",payload=None,cookie="admin",csrf="csrf",expected=200,form=False):
            body=(urlencode(dict(payload or {},csrf=csrf)).encode() if form else json.dumps(payload or {}).encode()) if method!="GET" else b""
            env=dict(PATH_INFO=path,REQUEST_METHOD=method,QUERY_STRING="",CONTENT_LENGTH=str(len(body)),
                HTTP_COOKIE="desk="+cookie,HTTP_X_CSRFTOKEN=csrf,CONTENT_TYPE="application/x-www-form-urlencoded" if form else "application/json")
            env["wsgi.input"]=io.BytesIO(body)
            result=[]
            raw=b"".join(desk.application(env,lambda s,h:result.append((int(s.split()[0]),h))))
            assert result[0][0]==expected,(path,result[0][0],raw[-500:])
            return json.loads(raw) if path.startswith("/api/admin/") else (raw,result[0][1])
        api="/api/admin/usuarios"
        assert b"Directorio de usuarios" in call("/usuarios")[0]
        assert b"Personalizar men" in call("/menu-lateral")[0]
        # Existing stored preferences retain their order and replace Agenda with Tareas.
        db.run("INSERT INTO navigation_preferences(uid,menu_order) VALUES(?,?)",uid,json.dumps(["programador","inicio","solicitudes","tareas"]))
        db.conn.commit()
        raw=call("/")[0]
        assert raw.count(b'data-menu-key="tareas"')==1
        assert raw.index(b'data-menu-key="tareas"')<raw.index(b'data-menu-key="inicio"')<raw.index(b'data-menu-key="solicitudes"')
        assert b'data-menu-key="programador"' not in raw
        assert "tareas" not in [x["key"] for x in desk.navigation.choices(db,uid,{"scheduler":True,"tasks":False})[0]]
        call("/menu-lateral","POST",{"menu_order":json.dumps(["tareas","inicio","solicitudes"])},form=True,expected=303)
        raw=call("/")[0]
        assert raw.index(b'data-menu-key="tareas"')<raw.index(b'data-menu-key="inicio"')<raw.index(b'data-menu-key="solicitudes"')
        assert b'data-menu-key="reportes"' not in raw
        call("/menu-lateral","POST",{"menu_order":json.dumps(["reportes","reportes"])},form=True,expected=400)
        call("/menu-lateral","POST",{"menu_order":"[]"},form=True,csrf="wrong",expected=403)
        call("/menu-lateral","POST",{"action":"reset"},form=True,expected=303)
        assert b'data-menu-key="reportes"' in call("/")[0]
        data=call(api)
        assert data["users"] and all("password" not in u for u in data["users"])
        payload=dict(nombre_completo="PRUEBA AGENTE",rfc="TEST000101ABC",email="test@example.invalid",rol="Agente",
            departamento_id=dep,proyectos_ids=[pid],modo_password="temporal",estatus_cuenta="activo",permisos={"manage":"1"})
        call(api,"POST",payload,csrf="malo",expected=403)
        created=call(api,"POST",payload)
        target=created["id"]; temporary=created["temp_password"]
        row=db.one("SELECT * FROM users WHERE id=?",target)
        assert row["name"]=="Prueba Agente"
        assert row["first_login"] and row["active"] and desk.iam.verify_password(row["password"],temporary)
        assert db.one("SELECT uid FROM members WHERE uid=? AND project=?",target,pid)
        assert temporary not in json.dumps(call(api))
        call(api,"POST",payload,expected=400)
        db.run("UPDATE users SET first_login=0 WHERE id=?",target)
        db.run("INSERT INTO sessions VALUES(?,?,?,?)",desk.digest("agent"),target,"csrf",int(time.time())+7200);desk.security.record_session(db,desk.digest("agent"),int(time.time()),True)
        db.run("INSERT INTO issues(project,title,impact,priority,state,reporter,assignee,updated) VALUES(?,?,?,'Media','Nueva',?,?,?)",pid,"Historial","Prueba",target,target,int(time.time()))
        db.conn.commit()
        call(api,cookie="agent",expected=403)
        call(api+"/"+str(uid)+"/status","PATCH",{"estatus_cuenta":"baja"},expected=409)
        call(api+"/"+str(target)+"/status","PATCH",{"estatus_cuenta":"baja"})
        assert not db.one("SELECT active FROM users WHERE id=?",target)["active"]
        assert not db.one("SELECT uid FROM sessions WHERE uid=?",target)
        assert db.one("SELECT id FROM issues WHERE reporter=?",target)
        call(api,cookie="agent",expected=401)
        call(api+"/"+str(target),"DELETE",{"confirm":"TEST000101ABC"},expected=409)
        call(api+"/"+str(target)+"/status","PATCH",{"estatus_cuenta":"activo"})
        assert db.one("SELECT active FROM users WHERE id=?",target)["active"]
        call(api+"/"+str(target)+"/password","POST",{"modo_password":"manual","password":"weak","password_confirm":"weak"},expected=400)
        result=call(api+"/"+str(target)+"/password","POST",{"modo_password":"manual","password":"ManualPrueba123","password_confirm":"ManualPrueba123","must_change_password":False,"revoke_sessions":True})
        assert result["temp_password"] is None
        assert desk.iam.verify_password(db.one("SELECT password FROM users WHERE id=?",target)["password"],"ManualPrueba123")
        # Administrador sin departamento: alta, edición y migración idempotente.
        global_payload=dict(payload,rfc="GLOB000101ABC",nombre_completo="Admin comodín",rol="Administrador",departamento_id=None,proyectos_ids=[],permisos={})
        glob=call(api,"POST",global_payload)["id"]
        assert db.one("SELECT department_id,department FROM users WHERE id=?",glob)["department_id"] is None
        assert db.one("SELECT department FROM users WHERE id=?",glob)["department"]==""
        call(api+"/"+str(glob),"PUT",dict(global_payload,departamento_id=dep))
        call(api+"/"+str(glob),"PUT",global_payload)
        # Denegaciones antiguas no restringen a administradores.
        for key in desk.operations.PERMISSIONS:
            db.run("INSERT INTO user_permissions(uid,permission,enabled) VALUES(?,?,0) ON CONFLICT(uid,permission) DO UPDATE SET enabled=0",glob,key)
        db.run("UPDATE users SET first_login=0 WHERE id=?",glob)
        db.run("INSERT INTO sessions VALUES(?,?,?,?)",desk.digest("global"),glob,"csrf",int(time.time())+7200);desk.security.record_session(db,desk.digest("global"),int(time.time()),True)
        db.conn.commit()
        assert all(desk.iam_catalogs.effective(db,glob,"Administrador").values())
        assert not next(u for u in call(api)["users"] if u["id"]==glob)["overrides"]
        for route in ("/incidencias","/incidencias/nueva","/reportes","/chat-interno","/manuales","/usuarios"):
            call(route,cookie="global")
        call(api,cookie="global")
        call(api+"/"+str(glob),"PUT",dict(global_payload,rol="Agente"),expected=400)
        call(api,"POST",dict(payload,rfc="NODE000101ABC",departamento_id=None),expected=400)
        # A credential-less test user with no historical references can be deleted.
        other=call(api,"POST",dict(payload,rfc="OTRO000101ABC",nombre_completo="Sin historial",proyectos_ids=[]))
        call(api+"/"+str(other["id"]),"DELETE",{"confirm":"OTRO000101ABC"})
        assert not db.one("SELECT id FROM users WHERE id=?",other["id"])
        # Bulk management validates the entire selection and preserves history.
        a=call(api,"POST",dict(payload,rfc="MASA000101ABC",nombre_completo="Lote A",proyectos_ids=[]))["id"]
        b=call(api,"POST",dict(payload,rfc="MASB000101ABC",nombre_completo="Lote B",proyectos_ids=[]))["id"]
        bulk=api+"/gestion-masiva"
        def selection(*ids):
            return [dict(id=x,rfc=db.one("SELECT rfc FROM users WHERE id=?",x)["rfc"],status=desk.iam.account(db.one("SELECT * FROM users WHERE id=?",x)),role=db.one("SELECT role FROM users WHERE id=?",x)["role"],department_id=db.one("SELECT department_id FROM users WHERE id=?",x)["department_id"]) for x in ids]
        def run_bulk(action,ids,confirmation,expected=200,**extra):
            return call(bulk,"POST",dict(selection=selection(*ids),action=action,reason="Prueba de lote",confirmation=confirmation,**extra),expected=expected)
        run_bulk("suspend",(a,b),"SUSPENDER 2")
        assert all(not db.one("SELECT active FROM users WHERE id=?",x)["active"] for x in (a,b))
        run_bulk("activate",(a,b),"REACTIVAR 2")
        run_bulk("suspend",(a,uid),"SUSPENDER 2",expected=409)
        assert db.one("SELECT active FROM users WHERE id=?",a)["active"]
        run_bulk("delete",(a,target),"ELIMINAR 2",expected=409)
        assert db.one("SELECT id FROM users WHERE id=?",a)
        run_bulk("delete",(a,b),"ELIMINAR 2")
        assert not db.one("SELECT id FROM users WHERE id=?",a)
        assert not db.one("SELECT id FROM users WHERE id=?",b)
        assert db.one("SELECT id FROM security_events WHERE uid=? AND kind=?",uid,"gestion_masiva_usuario: delete #"+str(a))
        # Validate that running the additive migration again preserves the same departments and users.
        desk.initialize()
        assert db.one("SELECT department_id FROM users WHERE id=?",target)["department_id"]==dep
        assert db.one("SELECT department_id FROM users WHERE id=?",glob)["department_id"] is None
        db.conn.close()
        print("IAM: alta, permisos, hash legado y nuevo, suspensión, historial, reset y eliminación verificados")
if __name__=="__main__":
    main()
