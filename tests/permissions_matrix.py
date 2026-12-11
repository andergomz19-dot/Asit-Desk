"""Authorization regression: role changes, individual overrides and direct URL access."""
import io,json,os,sys,tempfile,time
from pathlib import Path
from urllib.parse import urlencode
from cryptography.fernet import Fernet
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

def main():
    with tempfile.TemporaryDirectory() as tmp:
        os.environ.pop("DATABASE_URL",None)
        os.environ.pop("RAILWAY_ENVIRONMENT_ID",None)
        pg=os.getenv("ASIT_AUDIT_POSTGRES")=="1"
        if pg:
            import psycopg2
            dsn="postgresql://asit_test:asit_test@127.0.0.1:5432/asit_test"
            with psycopg2.connect(dsn) as conn:
                with conn.cursor() as cur:cur.execute("CREATE SCHEMA permission_matrix_tests")
            conn.close()
            os.environ["DATABASE_URL"]=dsn+"?options=-csearch_path%3Dpermission_matrix_tests"
        os.environ.update(SQLITE_PATH=tmp+"/matrix.sqlite",ADMIN_RFC="DEMO000101AAA",ADMIN_INITIAL_PASSWORD="SoloPrueba12345",ASIT_SECURITY_KEY=Fernet.generate_key().decode())
        import desk,access_policy,permission_editor,iam_catalogs
        desk.initialize()
        db=desk.DB()
        now=int(time.time())
        area="Redes Personas Morales"
        dep=db.one("SELECT id FROM iam_departments WHERE name=?",area)["id"]
        db.run("UPDATE users SET first_login=0 WHERE id=1")
        def user(rfc,name,role="Agente",department=area):
            did=db.one("SELECT id FROM iam_departments WHERE name=?",department)["id"]
            return db.one("INSERT INTO users(rfc,name,department,department_id,role,password,first_login) VALUES(?,?,?,?,?,'test',0) RETURNING id",rfc,name,department,did,role)["id"]
        agent=user("TEST000101ABC","Agente A")
        second=user("TEST000102ABC","Agente B")
        supervisor=user("TEST000103ABC","Supervisor PM","Supervisor")
        other=user("TEST000104ABC","Agente Farmacia",department="Redes Farmacia")
        def session(cookie,uid):
            db.run("INSERT INTO sessions VALUES(?,?,?,?) ON CONFLICT(token) DO NOTHING",desk.digest(cookie),uid,"csrf",now+7200)
            db.run("DELETE FROM security_sessions WHERE token=?",desk.digest(cookie))
            desk.security.record_session(db,desk.digest(cookie),now,True)
        for cookie,uid in (("admin",1),("agent",agent),("second",second),("supervisor",supervisor)):session(cookie,uid)
        pid=db.one("INSERT INTO projects(name,description,owner) VALUES('Proyecto de pruebas','',1) RETURNING id")["id"]
        for u in (agent,second,supervisor,other):db.run("INSERT INTO members VALUES(?,?)",pid,u)
        iid=desk.issue_lifecycle.create(db,pid,"Incidencia de prueba","Descripción","Media","En atención",agent,agent,now)
        desk.assign_folio(db,iid,"pemex")
        db.run("INSERT INTO issue_clients VALUES(?,?)",iid,"pemex")
        db.run("INSERT INTO issue_class VALUES(?,?,?)",iid,"official-sla-16",area)
        db.conn.commit()
        def call(url,cookie="agent",data=None,status=200,api=False,csrf="csrf"):
            path,_,qs=url.partition("?")
            if data is None:body=b""
            else:body=(json.dumps(data) if api else urlencode(dict(data,csrf=csrf))).encode()
            env=dict(PATH_INFO=path,QUERY_STRING=qs,REQUEST_METHOD="GET" if data is None else "POST",CONTENT_LENGTH=str(len(body)),CONTENT_TYPE="application/json" if api else "application/x-www-form-urlencoded",HTTP_COOKIE="desk="+cookie,HTTP_X_CSRFTOKEN=csrf)
            env["wsgi.input"]=io.BytesIO(body)
            got=[]
            raw=b"".join(desk.application(env,lambda s,h:got.append((int(s.split()[0]),dict(h)))))
            assert got[0][0]==status,(url,status,got[0][0],raw[:500])
            return raw
        def matrix(kind,target,changes):
            view=permission_editor.state(db,kind,str(target),desk.Notice)
            values={k:("1" if view["raw"][k] else "0") if kind=="role" else ("1" if view["overrides"].get(k) else "0") if k in view["overrides"] else "inherit" for k in access_policy.PERMISSIONS}
            values.update(changes)
            return dict(kind=kind,target=target,revision=view["revision"],**{"perm_"+k:v for k,v in values.items()})
        url="/incidencias/"+str(iid)
        assert b"Roles y tipos de usuario" in call("/roles",cookie="admin")
        call("/roles?kind=user",cookie="admin")
        call("/roles",status=403)
        call("/roles",data=matrix("role","Agente",{}),status=403)
        call("/roles",cookie="admin",data=matrix("role","Administrador",{"manage":"0"}),status=403)
        call("/roles",cookie="admin",data=matrix("user",1,{"manage":"0"}),status=403)
        assert iam_catalogs.effective(db,agent,"Agente")["manage"]
        assert b"Matriz de todos los roles" in call("/roles?kind=all",cookie="admin")
        call("/roles?kind=all",status=403)
        view=permission_editor.all_roles(db)
        global_form=dict(kind="all",target="",revision=view["revision"])
        for role in view["roles"]:
            if not role["protected"]:
                for k,v in role["raw"].items():global_form["perm_"+str(role["index"])+"_"+k]="1" if v else "0"
        idx=next(r["index"] for r in view["roles"] if r["name"]=="Agente")
        admin_idx=next(r["index"] for r in view["roles"] if r["protected"])
        call("/roles",cookie="admin",data=dict(global_form,**{"perm_"+str(admin_idx)+"_manage":"0"}),status=400)
        global_form["perm_"+str(idx)+"_manage"]="0"
        call("/roles",cookie="admin",data=global_form,status=303)
        assert not iam_catalogs.effective(db,agent,"Agente")["manage"]
        call("/roles",cookie="admin",data=global_form,status=409)
        global_form["revision"]=permission_editor.all_roles(db)["revision"]
        global_form["perm_"+str(idx)+"_manage"]="1"
        call("/roles",cookie="admin",data=global_form,status=303)
        for cookie,uid in (("agent",agent),("second",second)):session(cookie,uid)
        role_test=user("TEST000199ABC","Cambio de rol")
        db.run("INSERT INTO members VALUES(?,?)",pid,role_test)
        db.run("INSERT INTO user_permissions VALUES(?,?,?)",role_test,"manage",0)
        session("role_test",role_test);db.conn.commit()
        def change_form(uid,role):
            current=permission_editor.state(db,"user",str(uid),desk.Notice)
            return dict(kind="user",target=str(uid),revision=current["revision"],action="change_role",new_role=role,overrides="reset")
        call("/roles",data=change_form(role_test,"Supervisor"),status=403)
        call("/roles",cookie="admin",data=change_form(role_test,"Administrador"),status=403)
        call("/roles",cookie="admin",data=change_form(1,"Agente"),status=409)
        call("/roles",cookie="admin",data=change_form(role_test,"Supervisor"),status=303)
        assert db.one("SELECT role FROM users WHERE id=?",role_test)["role"]=="Supervisor"
        assert db.one("SELECT uid FROM members WHERE uid=? AND project=?",role_test,pid)
        assert not db.one("SELECT uid FROM user_permissions WHERE uid=?",role_test)
        assert not db.one("SELECT uid FROM sessions WHERE uid=?",role_test)
        call("/roles",cookie="admin",data=change_form(role_test,"Agente"),status=303)
        db.conn.commit()
        # Unrouted incidents are hidden from agents until supervision routes them.
        pending=desk.issue_lifecycle.create(db,pid,"Pendiente de supervisor","Datos de prueba","Media","Nueva",agent,None,now)
        desk.assign_folio(db,pending,"pemex")
        db.conn.commit()
        pending_url="/incidencias/"+str(pending)
        assert b"Pendiente de supervisor" not in call("/incidencias")
        assert b"Pendiente de supervisor" in call("/incidencias",cookie="supervisor")
        call(pending_url,status=404)
        call(pending_url,cookie="supervisor")
        assert b'new-assignee' not in call("/incidencias/nueva?cliente=general")
        assert b'new-assignee' in call("/incidencias/nueva?cliente=general",cookie="supervisor")
        def quick(path,field,value,who="agent",status=200):
            ident=int(path.rsplit("/",1)[1])
            current=db.one("SELECT updated FROM issues WHERE id=?",ident)["updated"]
            return call(path+"/quick-update",cookie=who,data=dict(campo=field,valor=value,version=current),api=True,status=status)
        # Operational hierarchy: supervisor sees all projects, agents only their area.
        independent=db.one("INSERT INTO projects(name,description,owner) VALUES('Proyecto independiente','',1) RETURNING id")["id"]
        db.run("INSERT INTO members VALUES(?,?)",independent,other)
        foreign=desk.issue_lifecycle.create(db,independent,"Folio externo de seguridad","Contenido reservado","Media","Nueva",other,None,now)
        desk.assign_folio(db,foreign,"pemex")
        db.run("INSERT INTO issue_class VALUES(?,?,?)",foreign,"official-sla-1","Redes Farmacia")
        attachment=db.one("INSERT INTO issue_files(issue,filename,content) VALUES(?,?,?) RETURNING id",foreign,"privado.txt",b"secreto")["id"]
        transfer=desk.issue_lifecycle.create(db,pid,"Solicitud de escalamiento","Prueba","Media","En atención",agent,agent,now)
        desk.assign_folio(db,transfer,"pemex")
        db.run("INSERT INTO issue_class VALUES(?,?,?)",transfer,"official-sla-16",area)
        session("other",other)
        db.conn.commit()
        foreign_url="/incidencias/"+str(foreign)
        assert b"Folio externo de seguridad" not in call("/incidencias")
        assert b"Folio externo de seguridad" in call("/incidencias",cookie="supervisor")
        call(foreign_url,status=404)
        call(foreign_url+"/chat",status=404)
        call(foreign_url+"/archivos/"+str(attachment),status=404)
        quick(foreign_url,"prioridad","Alta",status=404)
        assert all(x["id"]!=foreign for x in desk.bi.records(db,agent,False,now))
        assert any(x["id"]==foreign for x in desk.bi.records(db,supervisor,False,now))
        assert b"secreto"==call(foreign_url+"/archivos/"+str(attachment),cookie="supervisor")
        transfer_url="/incidencias/"+str(transfer)
        quick(transfer_url,"area","Redes Farmacia",status=400)
        quick(transfer_url,"area","Redes Farmacia",who="supervisor")
        assert db.one("SELECT state,assignee FROM issues WHERE id=?",transfer)["state"]=="Escalada"
        assert db.one("SELECT assignee FROM issues WHERE id=?",transfer)["assignee"] is None
        assert db.one("SELECT area FROM issue_class WHERE issue=?",transfer)["area"]=="Redes Farmacia"
        call(transfer_url,status=404)
        call(transfer_url,cookie="other")
        call(transfer_url,cookie="supervisor")
        # The detail action requires an active, different destination and the existing permissions.
        from_detail=desk.issue_lifecycle.create(db,pid,"Reasignación desde detalle","Prueba","Media","En atención",agent,agent,now)
        desk.assign_folio(db,from_detail,"pemex")
        db.run("INSERT INTO issue_class VALUES(?,?,?)",from_detail,"official-sla-16",area)
        db.run("UPDATE users SET email=? WHERE id=?","reasignar@example.test",agent)
        db.conn.commit()
        detail_url="/incidencias/"+str(from_detail)
        supervisor_html=call(detail_url,cookie="supervisor")
        assert b'<option value="reasignar">Reasignar</option>' in supervisor_html
        assert b'<option value="Redes Farmacia">Redes Farmacia</option>' in supervisor_html
        assert ('<option value="'+area+'">').encode() not in supervisor_html
        assert b'value="reasignar"' in call(detail_url)
        submit=dict(action="send",version=now,state="reasignar",reassignment_area="Redes Farmacia",body="")
        # Direct area edits and raw Escalada are still forbidden.
        call(detail_url,data=dict(submit,state="Escalada"),status=403)
        call(detail_url,data=dict(submit,state="En atención",area="Redes Farmacia"),status=400)
        call(detail_url,data=dict(submit,reassignment_area=area),status=400)
        call(detail_url,data=dict(submit,reassignment_area="Área inexistente"),status=400)
        call(detail_url,data=submit,csrf="incorrecto",status=403)
        call(detail_url,cookie="other",data=submit,status=404)
        db.run("INSERT INTO user_permissions VALUES(?,?,?)",agent,"reassign_department",0);db.conn.commit()
        assert b'value="reasignar"' not in call(detail_url)
        call(detail_url,data=submit,status=403)
        db.run("DELETE FROM user_permissions WHERE uid=? AND permission=?",agent,"reassign_department");db.conn.commit()
        # Separate real agent handoff, including an unclassified issue already routed to own area.
        handoff=desk.issue_lifecycle.create(db,pid,"Reasignación agente","Prueba","Media","En atención",agent,agent,now)
        desk.assign_folio(db,handoff,"pemex")
        db.run("INSERT INTO issue_class VALUES(?,?,?)",handoff,"",area)
        db.conn.commit()
        handoff_url="/incidencias/"+str(handoff)
        assert b'value="reasignar"' in call(handoff_url)
        call(handoff_url,data=dict(submit,version=now-1),status=409)
        call(handoff_url,data=dict(submit,assignee=other,kind="official-sla-1",priority="Alta"),status=303)
        moved=db.one("SELECT state,assignee,priority FROM issues WHERE id=?",handoff)
        assert moved["state"]=="Escalada" and moved["assignee"] is None and moved["priority"]=="Media"
        assert db.one("SELECT area,kind FROM issue_class WHERE issue=?",handoff)["area"]=="Redes Farmacia"
        assert db.one("SELECT kind FROM issue_class WHERE issue=?",handoff)["kind"]==""
        assert db.one("SELECT 1 FROM events WHERE issue=? AND body LIKE ?",handoff,"%Reasignación:%")
        assert db.one("SELECT COUNT(*) AS n FROM mail_out WHERE issue=?",handoff)["n"]==1
        call(handoff_url,status=404)
        call(handoff_url,cookie="other")
        assert "Incidencia reasignada correctamente".encode() in call("/incidencias?resultado=reasignada")
        call(detail_url,cookie="supervisor",data=dict(submit,reassignment_area=""),status=400)
        call(detail_url,cookie="supervisor",data=dict(submit,reassignment_area=area),status=400)
        call(detail_url,cookie="supervisor",data=dict(submit,reassignment_area="Área inexistente"),status=400)
        call(detail_url,cookie="supervisor",data=submit,csrf="incorrecto",status=403)
        call(detail_url,cookie="supervisor",data=submit,status=303)
        assert db.one("SELECT state,assignee FROM issues WHERE id=?",from_detail)["state"]=="Escalada"
        assert db.one("SELECT assignee FROM issues WHERE id=?",from_detail)["assignee"] is None
        assert db.one("SELECT area,kind FROM issue_class WHERE issue=?",from_detail)["area"]=="Redes Farmacia"
        assert db.one("SELECT kind FROM issue_class WHERE issue=?",from_detail)["kind"]==""
        assert db.one("SELECT area_assigned_at FROM issue_sla WHERE issue=?",from_detail)["area_assigned_at"]>=now
        assert db.one("SELECT COUNT(*) AS n FROM mail_out WHERE issue=?",from_detail)["n"]==1
        html=call(detail_url+"?resultado=reasignada",cookie="supervisor")
        assert "Incidencia reasignada correctamente al área Redes Farmacia".encode() in html
        assert ("Reasignación: "+area+" → Redes Farmacia").encode() in html
        call(detail_url,status=404)
        call(detail_url,cookie="other")
        call(detail_url,cookie="supervisor",data=dict(submit,reassignment_area=area),status=409)
        assert db.one("SELECT area FROM issue_class WHERE issue=?",from_detail)["area"]=="Redes Farmacia"
        # Inline state changes are admin-only, including direct API requests.
        inline=desk.issue_lifecycle.create(db,pid,"Prueba estado desde bandeja","Datos de prueba","Media","En atención",agent,agent,now)
        desk.assign_folio(db,inline,"pemex")
        db.run("INSERT INTO issue_clients VALUES(?,?)",inline,"pemex")
        db.run("INSERT INTO issue_class VALUES(?,?,?)",inline,"official-sla-16",area)
        db.run("UPDATE users SET email=? WHERE id=?","qa@example.test",agent)
        db.conn.commit()
        inline_url="/incidencias/"+str(inline)
        assert b'button class="triage-pill" data-cell="estatus"' in call("/incidencias",cookie="admin")
        for who in ("agent","supervisor"):
            assert b'button class="triage-pill" data-cell="estatus"' not in call("/incidencias",cookie=who)
            quick(inline_url,"estatus","En espera",who=who,status=403)
        version=db.one("SELECT updated FROM issues WHERE id=?",inline)["updated"]
        call(inline_url+"/quick-update",cookie="admin",data=dict(campo="estatus",valor="En espera",version=version),api=True,csrf="wrong",status=403)
        quick(inline_url,"estatus","Inexistente",who="admin",status=400)
        result=json.loads(quick(inline_url,"estatus","En espera",who="admin"))
        assert result["estatus"]=="En espera"
        assert db.one("SELECT state FROM issues WHERE id=?",inline)["state"]=="En espera"
        assert db.one("SELECT body FROM events WHERE issue=? AND body LIKE ?",inline,"%Estado:%En espera%")
        assert db.one("SELECT id FROM mail_out WHERE issue=? AND body LIKE ?",inline,"%Nuevo estado: En espera%")
        call(inline_url+"/quick-update",cookie="admin",data=dict(campo="estatus",valor="En atención",version=version),api=True,status=409)
        quick(inline_url,"estatus","Resuelta",who="admin",status=400)
        assert db.one("SELECT state FROM issues WHERE id=?",inline)["state"]=="En espera"
        assert not db.one("SELECT issue FROM issue_closure WHERE issue=?",inline)
        def close_inline(state):
            version=db.one("SELECT updated FROM issues WHERE id=?",inline)["updated"]
            payload=dict(campo="estatus",valor=state,version=version,body="Respuesta de prueba",closure_solution="solution-type-cliente")
            return json.loads(call(inline_url+"/quick-update",cookie="admin",data=payload,api=True))
        result=close_inline("Resuelta")
        assert result["estatus"]=="Resuelta" and result["closure"]["solution_code"]=="solution-type-cliente"
        assert db.one("SELECT message FROM issue_chat WHERE issue=? AND message=?",inline,"Respuesta de prueba")
        assert db.one("SELECT id FROM mail_out WHERE issue=? AND body LIKE ?",inline,"%Respuesta de prueba%")
        assert desk.sla_catalog.snapshot(db,inline)["classification_close"]=="official-sla-16"
        assert close_inline("Cerrada")["estatus"]=="Cerrada"
        quick(inline_url,"estatus","Nueva",who="admin")
        assert not db.one("SELECT issue FROM resolutions WHERE issue=?",inline)
        assert desk.sla_catalog.snapshot(db,inline)["resolved_at"] is None
        db.run("UPDATE users SET email='' WHERE id=?",agent)
        db.conn.commit()
        print("Estatus en bandeja: admin exclusivo, CSRF, concurrencia, respuesta obligatoria, cierre, reapertura, correo y SLA verificados.",flush=True)

        # Department restrictions cap individual grants; cross-area access is explicit,
        # directional and never adds project membership.
        pharmacy=db.one("SELECT id FROM iam_departments WHERE name='Redes Farmacia'")["id"]
        def department_matrix(department,changes=None,delegations=()):
            view=permission_editor.state(db,"department",str(department),desk.Notice)
            values=matrix("department",department,changes or {})
            values.update({"area_"+str(d["id"]):"1" if d["id"] in delegations else "0" for d in view["targets"]})
            return values
        assert "Colaboración entre departamentos".encode() in call("/roles?kind=department&target="+str(dep),cookie="admin")
        call("/roles?kind=department",status=403)
        # Help is authenticated, read-only, permission-aware and rate-limited.
        from unittest.mock import patch, MagicMock
        import help_center
        query={"question":"¿Por qué no aparece un responsable al asignar una incidencia?"}
        assert b'Centro de ayuda' in call("/ayuda")
        call("/api/ayuda",status=405)
        call("/api/ayuda",cookie="missing",data=query,api=True,status=403)
        call("/api/ayuda",data=query,api=True,csrf="wrong",status=403)
        call("/api/ayuda",data={"question":"Correo ejemplo@example.test"},api=True,status=400)
        call("/api/ayuda",data={"question":"Mi paciente necesita atención"},api=True,status=400)
        call("/api/ayuda",data={"question":"ayuda","ticket_id":iid},api=True,status=400)
        with patch.dict(os.environ,{"OPENAI_API_KEY":""}):
            answer=json.loads(call("/api/ayuda",data=query,api=True))
            assert answer["mode"]=="manual" and answer["sources"][0]["id"]=="asignacion"
            assert "desconectado" in answer["answer"]
        fake=MagicMock()
        fake.open.return_value.__enter__.return_value.read.return_value=json.dumps(dict(status="completed",output=[dict(type="message",content=[dict(type="output_text",text="Respuesta simulada")])])).encode()
        with patch.dict(os.environ,{"OPENAI_API_KEY":"test-only","ASIT_HELP_MODEL":"gpt-6-luna"}),patch.object(help_center,"build_opener",return_value=fake):
            answer=json.loads(call("/api/ayuda",data=query,api=True))
            assert answer["mode"]=="ia" and answer["answer"]=="Respuesta simulada"
            request=fake.open.call_args.args[0]
            payload=json.loads(request.data)
            assert request.full_url=="https://api.openai.com/v1/responses" and payload["store"] is False
            sent=json.loads(payload["input"])
            assert sent["question"]==query["question"] and sent["permissions"]["assign"]
            assert "Agente A" not in payload["input"] and "Incidencia de prueba" not in payload["input"]
            assert "test-only" not in payload["input"]
            assert all("steps" in a for a in sent["manual"])
        call("/roles",cookie="admin",data=department_matrix(dep,{"help_ai":"0"}),status=303)
        session("agent",agent);session("second",second);session("supervisor",supervisor);db.conn.commit()
        assert not iam_catalogs.effective(db,agent,"Agente")["help_ai"]
        with patch.dict(os.environ,{"OPENAI_API_KEY":"test-only"}),patch.object(help_center,"provider",side_effect=AssertionError("AI must be blocked")):
            answer=json.loads(call("/api/ayuda",data=query,api=True))
            assert answer["mode"]=="manual"
        call("/roles",cookie="admin",data=department_matrix(dep,{"help_ai":"inherit"}),status=303)
        session("agent",agent);session("second",second);session("supervisor",supervisor);db.conn.commit()
        call("/roles",cookie="admin",data=matrix("user",agent,{"help":"0","help_ai":"1"}),status=303)
        assert not iam_catalogs.effective(db,agent,"Agente")["help_ai"]
        call("/ayuda",status=403)
        call("/api/ayuda",data=query,api=True,status=403)
        assert b'href="/ayuda"' not in call("/configuracion-general")
        call("/roles",cookie="admin",data=matrix("user",agent,{"help":"inherit","help_ai":"inherit"}),status=303)
        assert b'href="/ayuda"' in call("/configuracion-general")
        with patch.dict(os.environ,{"OPENAI_API_KEY":""}):
            for _ in range(6):call("/api/ayuda",cookie="second",data=query,api=True)
            call("/api/ayuda",cookie="second",data=query,api=True,status=429)
        assert db.one("SELECT assignee,state FROM issues WHERE id=?",iid)["assignee"]==agent
        with patch.dict(os.environ,{"ASIT_CHATO_ENABLED":"1","OPENAI_API_KEY":""}):
            page_html=call("/incidencias")
            assert b'id="chato-assistant"' in page_html and b'data-floating-toggle' not in page_html
            q=dict(question="Como organizar una actividad",module="tareas",intent="plan",history=[])
            result=json.loads(call("/api/ayuda",cookie="supervisor",data=q,api=True))
            assert result["mode"]=="manual" and "Plan de trabajo" in result["answer"]
            call("/api/ayuda",cookie="supervisor",data=dict(q,question="Consulta INC-12345"),api=True,status=400)
            call("/api/ayuda",cookie="supervisor",data=dict(q,ticket_id=iid),api=True,status=400)
        print("Centro de ayuda: autenticación, CSRF, datos sensibles, IA simulada, permisos y límites verificados.",flush=True)
        denied=department_matrix(dep,{"assign":"0"})
        call("/roles",cookie="admin",data=denied,status=303)
        call("/roles",cookie="admin",data=denied,status=409)
        assert not iam_catalogs.effective(db,agent,"Agente")["assign"]
        assert iam_catalogs.effective(db,1,"Administrador")["assign"]
        call("/roles",cookie="admin",data=matrix("user",agent,{"assign":"1"}),status=303)
        assert not iam_catalogs.effective(db,agent,"Agente")["assign"]
        session("agent",agent);session("second",second);session("supervisor",supervisor);db.conn.commit()
        quick(url,"responsable",str(second),status=403)
        call("/roles",cookie="admin",data=department_matrix(dep,{"assign":"inherit"}),status=303)
        session("agent",agent);session("second",second);session("supervisor",supervisor);session("other",other);db.conn.commit()
        assert iam_catalogs.effective(db,agent,"Agente")["assign"]
        call("/roles",cookie="admin",data=matrix("user",agent,{"assign":"inherit"}),status=303)
        session("agent",agent);db.conn.commit()
        quick(url,"responsable",str(second),who="other",status=404)
        call("/roles",cookie="admin",data=department_matrix(pharmacy,delegations=(dep,)),status=303)
        session("other",other);db.conn.commit()
        assert not desk.routing_policy.can_manage_area(db,other,False,area)
        assert not desk.routing_policy.can_manage_area(db,agent,False,"Redes Farmacia")
        quick(url,"responsable",str(second),who="other",status=404)
        quick(url,"responsable",str(agent),who="other",status=404)
        call("/roles",cookie="admin",data=matrix("user",other,{"cross_area":"0"}),status=303)
        session("other",other);db.conn.commit()
        quick(url,"responsable",str(second),who="other",status=404)
        call("/roles",cookie="admin",data=matrix("user",other,{"cross_area":"inherit"}),status=303)
        session("other",other);db.conn.commit()
        call("/roles",cookie="admin",data=matrix("user",second,{"receive_assignment":"0"}),status=303)
        session("second",second);db.conn.commit()
        quick(url,"responsable",str(second),status=400)
        call("/roles",cookie="admin",data=matrix("user",second,{"receive_assignment":"inherit"}),status=303)
        session("second",second);db.conn.commit()
        assert not iam_catalogs.effective(db,agent,"Agente")["initial_classify"]
        call("/roles",cookie="admin",data=matrix("user",agent,{"initial_classify":"1"}),status=303)
        session("agent",agent);db.conn.commit()
        assert iam_catalogs.effective(db,agent,"Agente")["initial_classify"]
        call("/roles",cookie="admin",data=matrix("user",agent,{"initial_classify":"inherit"}),status=303)
        session("agent",agent);db.conn.commit()
        assert not iam_catalogs.effective(db,agent,"Agente")["initial_classify"]
        db.run("DELETE FROM members WHERE uid=? AND project=?",other,pid);db.conn.commit()
        quick(url,"responsable",str(second),who="other",status=404)
        db.run("INSERT INTO members VALUES(?,?)",pid,other);db.conn.commit()
        call("/roles",cookie="admin",data=department_matrix(pharmacy),status=303)
        session("other",other);db.conn.commit()
        assert not desk.routing_policy.can_manage_area(db,other,False,area)
        assert db.one("SELECT id FROM security_events WHERE kind='permisos_departamento'")
        print("Restricciones de departamento, colaboración direccional y aislamiento de proyectos verificados.",flush=True)
        for field,value in (("area",area),("kind","official-sla-16"),("responsable",str(second))):
            quick(pending_url,field,value,status=404)
        call(pending_url,data=dict(action="assign",version=now,assignee=second),status=404)
        call(pending_url,data=dict(version=now,state="Nueva",body="Prueba",area=area,kind="official-sla-16",assignee=second),status=404)
        assert not db.one("SELECT issue FROM issue_class WHERE issue=?",pending)
        quick(pending_url,"area",area,who="supervisor")
        assert b"Pendiente de supervisor" in call("/incidencias")
        assert "Pendiente de clasificación por un supervisor".encode() in call(pending_url)
        quick(pending_url,"kind","official-sla-16",status=403)
        quick(pending_url,"responsable",str(second),status=403)
        call("/chat-interno/"+str(second),data=dict(assignment=pending),status=404)
        quick(pending_url,"kind","official-sla-16",who="supervisor")
        db.run("DELETE FROM sessions WHERE uid=?",second)
        db.conn.commit()
        assert desk.triage.presence(db,now).get(second,"offline")=="offline"
        assert not db.one("SELECT token FROM sessions WHERE uid=?",second)
        quick(pending_url,"responsable",str(other),status=400)
        quick(pending_url,"responsable",str(second))
        assert db.one("SELECT assignee,state FROM issues WHERE id=?",pending)["assignee"]==second
        assert db.one("SELECT state FROM issues WHERE id=?",pending)["state"]=="En atención"
        quick(pending_url,"kind","",status=403)
        quick(pending_url,"responsable",str(agent))
        call("/chat-interno/"+str(second),data=dict(assignment=pending),status=303)
        assert db.one("SELECT assignee FROM issues WHERE id=?",pending)["assignee"]==second
        # Supervisor permission can still be explicitly revoked through the matrix.
        call("/roles",cookie="admin",data=matrix("user",supervisor,dict(classify="0")),status=303)
        quick(pending_url,"kind","official-sla-16",who="supervisor",status=403)
        session("second",second);db.conn.commit()
        print("Clasificación inicial exclusiva del supervisor; visibilidad y asignación offline por área verificadas.",flush=True)
        changes=matrix("role","Agente",dict(reports="0",resolve="0",assign="0",priority="0",classify="0",academy="0",notifications="0",slack="0",scheduler="0",projects="0"))
        call("/roles",cookie="admin",data=changes,csrf="wrong",status=403)
        call("/roles",cookie="admin",data=changes,status=303)
        call("/roles",cookie="admin",data=changes,status=409)
        # Role edits invalidate active sessions; reauthenticate isolated fixtures.
        session("agent",agent);session("second",second);db.conn.commit()
        for who in ("agent","second"):
            for path in ("/reportes","/api/reportes/bi-data","/reportes/exportar-excel-bi","/manuales","/manuales/1/ver","/notificaciones/contador","/chat-interno","/?tab=programador","/proyectos"):
                call(path,cookie=who,status=403)
        raw=call("/incidencias")
        assert b'data-menu-key="reportes"' not in raw and b'data-menu-key="programador"' not in raw
        assert b'title="Notificaciones"' not in raw
        assert b'title="Roles y tipos de usuario"' not in raw
        detail=call(url)
        assert b'<option value="Resuelta"' not in detail
        version=db.one("SELECT updated FROM issues WHERE id=?",iid)["updated"]
        for field,value in (("prioridad","Alta"),("responsable",str(second)),("kind","official-sla-16"),("area",area)):
            call(url+"/quick-update",data=dict(campo=field,valor=value,version=version),api=True,status=403)
        call(url,data=dict(version=version,state="Resuelta",body="Prueba",closure_solution="solution-type-cliente"),status=403)
        assert db.one("SELECT state,priority,assignee FROM issues WHERE id=?",iid)["state"]=="En atención"
        # User-specific allow overrides role denial, without bypassing parent module permissions.
        call("/roles",cookie="admin",data=matrix("user",agent,dict(reports="1",export="0",resolve="1",respond="0",academy_download="1")),status=303)
        flags=iam_catalogs.effective(db,agent,"Agente")
        assert flags["reports"] and not flags["export"] and not flags["resolve"] and not flags["academy_download"]
        call("/reportes");call("/reportes/exportar-excel-bi",status=403);call("/reportes",cookie="second",status=403)
        call(url,data=dict(version=version,state="En atención",body="Respuesta bloqueada"),status=403)
        call("/roles",cookie="admin",data=matrix("user",agent,dict(reports="inherit",respond="inherit",resolve="inherit")),status=303)
        assert not iam_catalogs.effective(db,agent,"Agente")["reports"]
        call("/reportes",status=403)
        # Disable module, even an explicit individual grant of a child cannot bypass it.
        call("/roles",cookie="admin",data=matrix("user",agent,dict(tickets="0",create="1",manage="1",download="1")),status=303)
        for path in ("/incidencias",url,"/incidencias/nueva",url+"/archivos/1",url+"/chat","/api/incidencias/presencia-areas"):
            call(path,status=403)
        assert not iam_catalogs.effective(db,agent,"Agente")["manage"]
        home=call("/")
        assert b'id="home-panel"' not in home and b'id="home-programador"' not in home
        assert b'data-menu-key="solicitudes"' not in home
        assert all(iam_catalogs.effective(db,1,"Administrador").values())
        call("/incidencias",cookie="admin")
        assert db.one("SELECT id FROM security_events WHERE kind='permisos_usuario'")
        assert db.one("SELECT id FROM security_events WHERE kind='permisos_rol'")
        print("Permission matrix: "+str(len(access_policy.PERMISSIONS))+" functions; role/user inheritance, dependency rules, access control, stale edits, CSRF, admin protection and audit verified.",flush=True)
        # Activation uses an existing exact account, never a new credential.
        import superuser
        original_password=db.one("SELECT password FROM users WHERE id=?",role_test)["password"]
        with patch.dict(os.environ,{"ASIT_SUPERUSER_RFC":"TEST000199ABC"}):
            superuser.install(db,pg)
            superuser.install(db,pg)
        db.conn.commit()
        assert superuser.owner_id(db)==role_test and superuser.is_root(db,role_test)
        assert db.one("SELECT password FROM users WHERE id=?",role_test)["password"]==original_password
        assert db.one("SELECT role FROM users WHERE id=1")["role"]=="Administrador"
        assert not superuser.is_root(db,1)
        assert all(iam_catalogs.effective(db,role_test,"Superusuario").values())
        # Preserve the former administrator's legacy privileges, without
        # silently granting new global/team task permissions after promotion.
        admin_flags=iam_catalogs.effective(db,1,"Administrador")
        legacy=(access_policy.LEGACY_DEFAULT_KEYS | access_policy.ADMIN_OPERATIONS.keys()) & access_policy.PERMISSIONS.keys()
        assert all(admin_flags[k] for k in legacy), [k for k in legacy if not admin_flags[k]]
        assert not admin_flags["tasks_global"]
        assert not admin_flags["tasks_team"]
        assert admin_flags["tasks_create"] and admin_flags["tasks_edit"] and admin_flags["tasks_delete"]
        assert not db.one("SELECT token FROM sessions WHERE uid=1")
        session("root",role_test);session("admin",1);db.conn.commit()
        call("/roles",cookie="admin",status=403)
        call("/usuarios",cookie="admin")
        assert iam_catalogs.effective(db,1,"Administrador")["admin_users"]
        assert not iam_catalogs.effective(db,agent,"Agente")["admin_users"]
        call("/usuarios",cookie="agent",status=403)
        call("/api/admin/usuarios/"+str(role_test)+"/password",cookie="admin",data={},api=True,status=403)
        call("/api/admin/usuarios/1/password",cookie="admin",data={},api=True,status=403)
        call("/api/admin/catalogos/roles",cookie="admin",data={},api=True,status=403)
        call("/api/admin/usuarios/bulk-commit",cookie="admin",data={},api=True,status=403)
        assert b"Cuenta protegida" in call("/usuarios",cookie="admin")
        # Normal account management remains available without permission escalation.
        delegated_data=dict(nombre_completo="Operativo delegado",rfc="TEST000188ABC",email="",rol="Agente",departamento_id=dep,proyectos_ids=[pid],permisos={},modo_password="temporal")
        call("/api/admin/usuarios",cookie="admin",data=dict(delegated_data,rol="Administrador"),api=True,status=403)
        call("/api/admin/usuarios",cookie="admin",data=dict(delegated_data,permisos={"admin_users":"1"}),api=True,status=403)
        created=json.loads(call("/api/admin/usuarios",cookie="admin",data=delegated_data,api=True))
        assert created["ok"] and db.one("SELECT role FROM users WHERE id=?",created["id"])["role"]=="Agente"
        call("/roles",cookie="root",data=matrix("role","Administrador",{"admin_users":"0"}),status=303)
        session("admin",1);db.conn.commit()
        call("/usuarios",cookie="admin",status=403)
        call("/roles",cookie="root",data=matrix("role","Administrador",{"admin_users":"1"}),status=303)
        session("admin",1);db.conn.commit()
        call("/incidencias",cookie="admin")
        assert b"Superusuario" in call("/roles?kind=all",cookie="root")
        call("/roles",cookie="root",data=matrix("role","Administrador",{"reports":"0"}),status=303)
        assert not iam_catalogs.effective(db,1,"Administrador")["reports"]
        assert iam_catalogs.effective(db,role_test,"Superusuario")["reports"]
        call("/roles",cookie="root",data=matrix("user",1,{"reports":"1"}),status=303)
        assert iam_catalogs.effective(db,1,"Administrador")["reports"]
        call("/roles",cookie="root",data=change_form(role_test,"Agente"),status=409)
        call("/roles",cookie="root",data=change_form(agent,"Superusuario"),status=409)
        call("/roles",cookie="root",data=matrix("role","Superusuario",{"manage":"0"}),status=403)
        # New module is visible in the matrix but never granted by default.
        access_policy.register_module("module_future_demo","Módulo de prueba futuro",("/modulo-futuro",))
        assert iam_catalogs.effective(db,role_test,"Superusuario")["module_future_demo"]
        for account,role in ((1,"Administrador"),(agent,"Agente"),(supervisor,"Supervisor")):
            assert not iam_catalogs.effective(db,account,role)["module_future_demo"]
        session("admin",1);db.conn.commit()
        call("/modulo-futuro",cookie="admin",status=403)
        assert "Módulo de prueba futuro".encode() in call("/roles?kind=all",cookie="root")
        call("/roles",cookie="root",data=matrix("role","Administrador",{"module_future_demo":"1"}),status=303)
        assert iam_catalogs.effective(db,1,"Administrador")["module_future_demo"]
        # Explicit second owner promotion; preserve both protected accounts.
        second_owner_password=db.one("SELECT password FROM users WHERE id=?",supervisor)["password"]
        second_name=db.one("SELECT name FROM users WHERE id=?",supervisor)["name"]
        # A missing or ambiguous name cannot promote anyone.
        for requested,ambiguous in (("Cuenta inexistente",False),(second_name,True)):
            db.run("SAVEPOINT secondary_lookup")
            if ambiguous:db.run("UPDATE users SET name=? WHERE id=?",second_name,agent)
            try:
                with patch.dict(os.environ,{"ASIT_SECOND_SUPERUSER_NAME":requested}):
                    superuser.install(db,pg)
            except RuntimeError:
                db.run("ROLLBACK TO SAVEPOINT secondary_lookup")
            else:
                raise AssertionError("Invalid secondary account lookup succeeded")
            finally:
                db.run("RELEASE SAVEPOINT secondary_lookup")
            assert superuser.protected_ids(db)=={role_test}
        session("second_owner_old",supervisor)
        with patch.dict(os.environ,{"ASIT_SECOND_SUPERUSER_NAME":second_name}):
            superuser.install(db,pg)
            superuser.install(db,pg)
        db.conn.commit()
        assert superuser.protected_ids(db)=={role_test,supervisor}
        assert superuser.owner_id(db)==role_test
        assert superuser.is_root(db,supervisor)
        assert all(iam_catalogs.effective(db,supervisor,"Superusuario").values())
        assert db.one("SELECT password FROM users WHERE id=?",supervisor)["password"]==second_owner_password
        assert not db.one("SELECT uid FROM sessions WHERE uid=?",supervisor)
        assert not superuser.is_root(db,agent) and not superuser.is_root(db,1)
        session("second_root",supervisor);db.conn.commit()
        assert b"Superusuario" in call("/roles?kind=all",cookie="second_root")
        call("/roles",cookie="second_root",data=matrix("role","Administrador",{"reports":"0"}),status=303)
        call("/roles",cookie="second_root",data=change_form(role_test,"Agente"),status=409)
        call("/roles",cookie="root",data=change_form(supervisor,"Agente"),status=409)
        call("/roles",cookie="second_root",data=change_form(agent,"Superusuario"),status=409)
        call("/api/admin/usuarios/"+str(role_test)+"/password",cookie="second_root",data={},api=True,status=409)
        call("/api/admin/usuarios/"+str(supervisor)+"/password",cookie="root",data={},api=True,status=409)
        try:
            with patch.dict(os.environ,{"ASIT_SECOND_SUPERUSER_NAME":"Un usuario distinto"}):
                superuser.install(db,pg)
        except RuntimeError:
            db.conn.rollback()
        else:
            raise AssertionError("Protected account transfer must fail")
        assert superuser.protected_ids(db)=={role_test,supervisor}
        print("Dos Superusuarios protegidos, Administrador editable y módulos nuevos denegados a otros roles verificados.",flush=True)
        db.conn.close()

if __name__=="__main__":main()
