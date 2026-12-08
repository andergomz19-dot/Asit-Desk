"""Integración Fase 2: catálogos, ACL efectivos, SLA y matriz transaccional."""
import io,json,os,sys,tempfile,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

def main():
    with tempfile.TemporaryDirectory() as tmp:
        os.environ.pop("DATABASE_URL",None);os.environ.pop("RAILWAY_ENVIRONMENT_ID",None)
        os.environ.update(SQLITE_PATH=tmp+"/desk.sqlite",ADMIN_RFC="DEMO000101AAA",ADMIN_INITIAL_PASSWORD="SoloPrueba12345")
        import desk
        desk.initialize()
        db=desk.DB()
        now=int(time.time())
        db.run("UPDATE users SET first_login=0 WHERE id=1")
        db.run("INSERT INTO sessions VALUES(?,?,?,?)",desk.digest("admin"),1,"csrf",now+7200);desk.security.record_session(db,desk.digest("admin"),int(time.time()),True)
        pid=db.one("INSERT INTO projects(name,description,owner) VALUES('Proyecto IAM 2','',1) RETURNING id")["id"]
        db.conn.commit()
        def call(path,method="GET",payload=None,cookie="admin",csrf="csrf",expected=200):
            body=json.dumps(payload or {}).encode() if method!="GET" else b""
            env=dict(PATH_INFO=path,REQUEST_METHOD=method,QUERY_STRING="",CONTENT_LENGTH=str(len(body)),HTTP_COOKIE="desk="+cookie,HTTP_X_CSRFTOKEN=csrf,CONTENT_TYPE="application/json")
            env["wsgi.input"]=io.BytesIO(body);result=[]
            raw=b"".join(desk.application(env,lambda s,h:result.append(int(s.split()[0]))))
            assert result==[expected],(path,result,raw[:500])
            return json.loads(raw) if path.startswith("/api/admin/") else raw
        base="/api/admin/catalogos"
        d=dict(nombre="Área prueba",descripcion="Operación",color="#2563eb",responsable=1,activo=True)
        call(base+"/departamentos","POST",d,csrf="malo",expected=403)
        state=call(base+"/departamentos","POST",d)
        dep=next(x["id"] for x in state["departments"] if x["name"]=="Área prueba")
        call(base+"/departamentos","POST",d,expected=409)
        call(base+"/departamentos/"+str(dep),"PUT",dict(d,descripcion="Editada"))
        flags=dict(create=False,manage=False,reports=False,audit=False,slack=False)
        role=dict(nombre="Consulta limitada",descripcion="Prueba",activo=True,permisos=flags)
        call(base+"/roles","POST",role)
        # Old case-variant is removable only if it is unused; never re-create it.
        db.run("INSERT INTO iam_roles(name,description,active,global_access) VALUES(?,?,1,0)","SUPERUSUARIO","Alias legado")
        db.conn.commit()
        call(base+"/roles","PUT",dict(role,nombre="SUPERUSUARIO"),expected=409)
        call(base+"/roles","DELETE",{"nombre":"SUPERUSUARIO"})
        call(base+"/roles","POST",dict(role,nombre="SUPERUSUARIO"),expected=409)
        call(base+"/roles","DELETE",{"nombre":"Superusuario"},expected=409)
        assert not db.one("SELECT name FROM iam_roles WHERE name=?", "SUPERUSUARIO")
        assert db.one("SELECT id FROM security_events WHERE uid=1 AND kind LIKE ? AND outcome=?", "control_total: DELETE /api/admin/catalogos/roles%Rol: SUPERUSUARIO%","correcto")
        assert db.one("SELECT id FROM security_events WHERE uid=1 AND kind LIKE ? AND outcome=?", "control_total: POST /api/admin/catalogos/roles%","rechazado 409")
        call(base+"/roles","PUT",dict(role,nombre="Administrador"),expected=409)
        u=call("/api/admin/usuarios","POST",dict(nombre_completo="Perfil prueba",rfc="TEST000101ABC",email="",rol=role["nombre"],departamento_id=dep,proyectos_ids=[],modo_password="temporal",estatus_cuenta="activo",permisos={}))["id"]
        db.run("UPDATE users SET first_login=0 WHERE id=?",u)
        db.run("INSERT INTO sessions VALUES(?,?,?,?)",desk.digest("user"),u,"csrf",now+7200);desk.security.record_session(db,desk.digest("user"),int(time.time()),True)
        db.conn.commit()
        call(base,cookie="user",expected=403)
        call("/reportes",cookie="user",expected=403)
        call("/incidencias/nueva",cookie="user",expected=403)
        call(base+"/roles","DELETE",{"nombre":role["nombre"]},expected=409)
        call(base+"/departamentos/"+str(dep),"DELETE",{},expected=409)
        matrix=dict(proyecto=pid,cambios=[dict(uid=u,anterior=False,asignado=True)])
        call(base+"/asignaciones","PUT",matrix)
        assert db.one("SELECT uid FROM members WHERE uid=? AND project=?",u,pid)
        call(base+"/asignaciones","PUT",matrix,expected=409)
        call(base+"/asignaciones","PUT",dict(proyecto=pid,cambios=[dict(uid=u,anterior=True,asignado=False),dict(uid=1,anterior=False,asignado=True)]),expected=409)
        assert db.one("SELECT uid FROM members WHERE uid=? AND project=?",u,pid)
        call(base+"/roles","PUT",dict(role,permisos=dict(flags,reports=True,create=True)))
        assert not db.one("SELECT uid FROM sessions WHERE uid=?",u)
        db.run("INSERT INTO sessions VALUES(?,?,?,?)",desk.digest("user"),u,"csrf",now+7200);desk.security.record_session(db,desk.digest("user"),int(time.time()),True);db.conn.commit()
        assert b"Centro Ejecutivo BI" in call("/reportes",cookie="user")
        priority=dict(nombre="Urgente prueba",original="",peso=5,color="#dc2626",activo=True,predeterminada=True,sla_valor=2,sla_unidad="horas")
        call(base+"/prioridades","POST",priority)
        assert desk.iam_catalogs.default_priority(db)=="Urgente prueba"
        assert "Urgente prueba" in desk.iam_catalogs.priorities(db)
        iid=db.one("INSERT INTO issues(project,title,impact,priority,state,reporter,updated) VALUES(?, 'SLA','',?,'Nueva',1,?) RETURNING id",pid,"Urgente prueba",now)["id"]
        clock=desk.sla_catalog.update(db,dict(id=iid,project=pid,area="",kind="",state="Nueva",priority="Urgente prueba"),"Área prueba","","Nueva",1,now,desk.Notice)
        assert clock["sla_due_at"]==now+7200
        db.conn.commit()
        call(base+"/prioridades","DELETE",{"original":"Urgente prueba"},expected=409)
        call(base+"/prioridades","PUT",dict(priority,original="Urgente prueba",activo=False),expected=409)
        call(base+"/departamentos/"+str(dep),"PUT",dict(d,activo=False),expected=409)
        call(base+"/asignaciones","PUT",dict(proyecto=pid,cambios=[dict(uid=u,anterior=True,asignado=False)]))
        assert not db.one("SELECT uid FROM members WHERE uid=? AND project=?",u,pid)
        # Administrador elimina incluso áreas base o referenciadas, sin borrar historial.
        cat=next(x for x in call(base)["departments"] if x["name"]=="CAT")
        call(base+"/departamentos/"+str(cat["id"]),"DELETE",{"confirm":"CAT"},cookie="user",expected=403)
        call(base+"/departamentos/"+str(cat["id"]),"DELETE",{"confirm":"CAT"})
        assert "CAT" not in desk.triage.directory(db,1,True,now)["areas"]
        assert not any(x["id"]==cat["id"] for x in call(base)["departments"])
        linked=call(base+"/departamentos/"+str(dep),"DELETE",{"confirm":d["nombre"]})
        assert not any(x["id"]==dep for x in linked["departments"])
        assert db.one("SELECT department_id FROM users WHERE id=?",u)["department_id"]==dep
        assert db.one("SELECT area,sla_due_at FROM issue_sla WHERE issue=?",iid)["sla_due_at"]==now+7200
        db.conn.close()
        desk.initialize()
        db=desk.DB()
        assert not any(x["id"] in (cat["id"],dep) for x in call(base)["departments"])
        assert db.one("SELECT deleted,active FROM iam_departments WHERE id=?",cat["id"])["deleted"]==1
        assert "CAT" not in desk.triage.directory(db,1,True,now)["areas"]
        restored=call(base+"/departamentos","POST",dict(d,nombre="CAT"))
        assert any(x["id"]==cat["id"] and x["active"] for x in restored["departments"])
        assert "CAT" in desk.triage.directory(db,1,True,now)["areas"]
        assert desk.iam_catalogs.default_priority(db)=="Urgente prueba"
        assert desk.iam_catalogs.role_flags(db,role["nombre"])["reports"]
        # Reset solicitado explícitamente; no se ejecuta sin el token exacto.
        import catalog_reset
        assert catalog_reset.apply_once(db,False,"") is None
        assert catalog_reset.apply_once(db,False,"incorrecto") is None
        assert db.one("SELECT id FROM iam_departments WHERE deleted=0")
        db.run("INSERT INTO issue_class(issue,kind,area) VALUES(?,?,?)",iid,"","Área prueba")
        db.conn.commit()
        prior_counts={t:db.one("SELECT COUNT(*) AS n FROM "+t)["n"] for t in ("users","issues","issue_class","issue_sla","sla_history","classification_catalog","closure_options")}
        db.conn.close()
        os.environ["ASIT_CATALOG_RESET"]=catalog_reset.RESET_ID
        desk.initialize()
        db=desk.DB()
        assert not call(base)["departments"]
        assert not desk.triage.directory(db,1,True,now)["areas"]
        assert not db.one("SELECT code FROM classification_catalog WHERE archived=0")
        assert not desk.closure_catalog.options(db)
        assert all(db.one("SELECT COUNT(*) AS n FROM "+t)["n"]==n for t,n in prior_counts.items())
        assert db.one("SELECT sla_due_at FROM issue_sla WHERE issue=?",iid)["sla_due_at"]==now+7200
        assert db.one("SELECT area FROM issue_class WHERE issue=?",iid)["area"]=="Área prueba"
        assert b"Mostrar inactivas" in call("/clasificaciones/cierre")
        db.conn.close()
        desk.initialize()
        db=desk.DB()
        assert not call(base)["departments"]
        assert not db.one("SELECT code FROM classification_catalog WHERE archived=0")
        assert not desk.closure_catalog.options(db)
        call(base+"/departamentos","POST",dict(d,nombre="Nueva área tras limpieza"))
        db.conn.close()
        desk.initialize()
        db=desk.DB()
        assert [x["name"] for x in call(base)["departments"]]==["Nueva área tras limpieza"]
        assert not db.one("SELECT code FROM classification_catalog WHERE archived=0")
        os.environ.pop("ASIT_CATALOG_RESET",None)
        db.conn.close()
        print("IAM Fase 2: CRUD, ACL, sesiones, protección histórica, matriz, prioridad SLA y vaciado único verificados.")
if __name__=="__main__":main()
