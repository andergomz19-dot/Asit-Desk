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
        for iid in (first,second,unknown):
            db.run("INSERT INTO issue_class(issue,kind,area) VALUES(?,'','Sistemas')",iid)
        db.run("INSERT INTO resolutions VALUES(?,?)",first,learner)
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
        assert {r["id"] for r in data["tickets"]}=={first,second}
        assert data["unknown_creation"]==1 and data["measured"]==1
        kpis={k["key"]:k["value"] for k in data["kpis"]}
        assert kpis["total"]==2 and kpis["open"]==1 and kpis["resolution"]==50 and kpis["sla"]==100
        assert kpis["mttr"]==round(3000/3600,2) and kpis["risk"]==1
        assert data["ranking"][0]["resolved"]==1
        assert len(api(data_path+"?"+params,cookie="admin")["tickets"])==3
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
        # An unclassified or foreign-area ticket must not enter the agent BI even within a shared project.
        hidden=ticket(public,"Solicitud de otra área","Nueva","Media",None,now-300)
        db.run("INSERT INTO issue_class(issue,kind,area) VALUES(?,'','Redes Farmacia')",hidden)
        pending=ticket(public,"Pendiente de canalización","Nueva","Media",None,now-300)
        db.conn.commit()
        assert {r["id"] for r in api(data_path+"?"+params)["tickets"]}=={first,second}
        assert {hidden,pending}.issubset({r["id"] for r in api(data_path+"?"+params,cookie="admin")["tickets"]})
        # Acceptance diagnostics for the next release. Aggregate failures so that
        # all new requirements are exercised even when the first one fails.
        failures=[]
        def verify(name,passed,detail=""):
            print(("PASS " if passed else "FAIL ")+name+" "+str(detail),flush=True)
            if not passed:failures.append(name)
        multi=api(data_path+"?"+params+"&estado=Resuelta&estado=Nueva")
        verify("BI multiseleccion OR dentro de estado",{r["id"] for r in multi["tickets"]}=={first,second},[r["id"] for r in multi["tickets"]])
        data_admin=api(data_path+"?"+params,cookie="admin")
        expected_clients={"c:"+k for k in desk.CLIENTS}
        actual_clients={k for k,v in data_admin["options"]["clientes"]}
        verify("BI catalogo de siete clientes sin proyectos duplicados",actual_clients==expected_clients,sorted(actual_clients))
        dep=db.one("SELECT id,name FROM iam_departments WHERE normalized=?", "sistemas")
        db.run("UPDATE users SET department=?,department_id=? WHERE id=?",dep["name"],dep["id"],learner)
        own=desk.triage.directory(db,learner,False,now)
        verify("Canalizacion restringida al departamento del operador",set(own["areas"])=={dep["name"]},own["areas"])
        global_directory=desk.triage.directory(db,uid,True,now)
        verify("Administrador mantiene acceso a varios departamentos",len(global_directory["areas"])>1,global_directory["areas"])
        # A real maildesk.receive call with an isolated database, not a live mailbox.
        def incoming(identifier,subject,body):
            desk.maildesk.receive(db,dict(id=identifier,conversationId=identifier,subject=subject,body=dict(content=body),**{"from":{"emailAddress":{"address":"prueba@example.test"}}}))
            return db.one("SELECT i.id,i.assignee FROM issues i JOIN outlook_threads t ON t.issue=i.id WHERE t.message=?",identifier)
        matched=incoming("acceptance-matched","PEMEX Cambio de EAN","Solicito un cambio de EAN para farmacia.")
        unknown_mail=incoming("acceptance-unknown","Solicitud sin referencia XYZ","Información insuficiente XYZ")
        assigned_class=db.one("SELECT kind,area FROM issue_class WHERE issue=?",matched["id"])
        verify("Correo con coincidencia explicita clasifica departamento y tipo",bool(assigned_class and assigned_class["kind"] and assigned_class["area"]=="Redes Farmacia"),dict(assigned_class) if assigned_class else None)
        known=db.one("SELECT client FROM issue_clients WHERE issue=?",matched["id"])
        verify("Correo identifica cliente explicito",bool(known and known["client"]=="pemex"))
        unknown_class=db.one("SELECT area,kind FROM issue_class WHERE issue=?",unknown_mail["id"])
        verify("Correo ambiguo permanece sin asignacion",unknown_mail["assignee"] is None and (not unknown_class or not (unknown_class["area"] or unknown_class["kind"])))
        folio=db.one("SELECT folio FROM issue_folios WHERE issue=?",matched["id"])["folio"]
        verify("Folio nuevo exclusivamente numerico",folio.isdigit(),folio)
        # Exercise the actual mailbox ingestion with typos, synonyms, context,
        # quoted history, client conflicts, and authorization in isolated storage.
        bancomext=project("BANCOMEXT")
        farm=db.one("SELECT id,name FROM iam_departments WHERE normalized=?","redes farmacia")
        operator=user("TEST000103ABC","Agente farmacia")
        db.run("UPDATE users SET department=?,department_id=? WHERE id=?",farm["name"],farm["id"],operator)
        db.run("INSERT INTO members VALUES(?,?)",bancomext,operator)
        db.run("UPDATE classification_catalog SET people=? WHERE code='official-sla-4'",json.dumps([operator,uid]))
        def check_class(identifier,subject,body,code=None,client=None,assigned=None,area_only=None,priority=None):
            ticket=incoming(identifier,subject,body)
            classification=db.one("SELECT kind,area FROM issue_class WHERE issue=?",ticket["id"])
            linked=db.one("SELECT client FROM issue_clients WHERE issue=?",ticket["id"])
            record=db.one("SELECT project,state,priority FROM issues WHERE id=?",ticket["id"])
            if priority is not None:
                assert record["priority"]==priority,(subject,record["priority"],priority)
            assert ((classification["kind"] or None) if classification else None)==code,(subject,classification)
            assert (classification["area"] if classification else None)==("Redes Farmacia" if code else area_only),(subject,classification)
            assert (linked["client"] if linked else None)==client,(subject,linked)
            assert ticket["assignee"]==assigned,(subject,ticket["assignee"])
            if assigned:
                assert record["state"]=="En atención" and record["project"]==bancomext
            if code:
                assert classification["area"]=="Redes Farmacia"
                assert desk.sla_catalog.snapshot(db,ticket["id"])["kind"]==code
                assert db.one("SELECT id FROM events WHERE issue=? AND body LIKE ?",ticket["id"],"Clasificación automática v5.0:%")
            else:
                assert record["state"]=="Nueva"
                if area_only:
                    assert desk.sla_catalog.snapshot(db,ticket["id"])["area"]==area_only
                    assert db.one("SELECT id FROM events WHERE issue=? AND body LIKE ?",ticket["id"],"Canalización automática v5.0:%Clasificación automática pendiente de revisión:%")
                else:
                    assert db.one("SELECT id FROM events WHERE issue=? AND body LIKE ?",ticket["id"],"Clasificación automática pendiente de revisión:%")
        check_class("v2-typo","Liveracion de NUR BANCOMEX","Favor de apoyar.", "official-sla-4","bancomext",operator)
        check_class("v2-accent","Liberación de NUR BANCOMEXT","Apoyo con la solicitud.", "official-sla-4","bancomext",operator)
        check_class("v2-synonym","Favor de liberar el NUR BANCOMEX","Gracias.", "official-sla-4","bancomext",operator)
        check_class("v2-context","BANCOMEX: liberar por favor NUR","Gracias.", "official-sla-4","bancomext",operator)
        check_class("v2-body","Solicitud BANCOMEX","No tienen el medicamento.", "official-sla-8","bancomext")
        check_class("v2-ean","PEMEX: solicito cambiar EAN","Apoyo por favor.", "official-sla-2","pemex")
        check_class("v2-acronym","Liberación de NVR BANCOMEX","Apoyo por favor.", None,"bancomext")
        check_class("v2-ambiguous","Liberación de NUR y cambio de EAN BANCOMEX","Apoyo por favor.", None,"bancomext",area_only="Redes Farmacia")
        check_class("v3-area-only","Solicitud técnica BANCOMEX","No puede iniciar sesión en Callmed",None,"bancomext",area_only="Sistemas")
        check_class("v2-conflict","Liberación de NUR BANCOMEX","Solicitud para PEMEX.", None,None)
        check_class("v2-negated","No se requiere liberación de NUR BANCOMEX","Gracias.", None,"bancomext")
        check_class("v2-quoted","Solicitud sin detalle BANCOMEX","Gracias.\nDe: otro@example.test\nLiberación de NUR PEMEX", None,"bancomext")
        # Aliases configured in the description are only used for an active
        # catalog entry, without trusting arbitrary email instructions.
        db.run("UPDATE classification_catalog SET description=? WHERE code='official-sla-4'","Liberación de NUR\nSinónimos: habilitar folio nur")
        check_class("v2-custom","Habilitar folio NUR BANCOMEX","Apoyo.", "official-sla-4","bancomext",operator)
        db.run("UPDATE users SET active=0 WHERE id=?",operator)
        check_class("v2-disabled","Desbloquear NUR BANCOMEX","Apoyo.", "official-sla-4","bancomext")
        db.run("UPDATE classification_catalog SET archived=1 WHERE code='official-sla-4'")
        check_class("v2-archived","Liberacion de NUR BANCOMEX","Apoyo.", None,"bancomext",area_only="Redes Farmacia")
        db.run("UPDATE classification_catalog SET archived=0 WHERE code='official-sla-4'")
        from test_department_mailboxes import CAT_STOCKOUT_REPORT
        check_class("v31-cat-stockout","Reporte de incidencia por llamada",CAT_STOCKOUT_REPORT,"official-sla-8","pemex")
        check_class("v31-availability","Consulta de disponibilidad PEMEX","Validar la disponibilidad del medicamento y confirmar otra farmacia.",None,"pemex")
        check_class("v31-conflict","Reporte mixto PEMEX","No cuenta con disponibilidad del medicamento. El sistema no responde.",None,"pemex")
        check_class("v32-portal","CNBV | Error al consultar autorización en portal | NUR 0000000000","Reporte CAT",None,"cnbv",area_only="Sistemas",priority="Media")
        check_class("v32-stockout","PEMEX | Receta sin surtir por falta de existencias | NUR 0000000000","Reporte CAT","official-sla-8","pemex",priority="Alta")
        check_class("v32-hospital","PEMEX | Hospital rechaza carta de autorización | NUR 0000000000","Reporte CAT",None,"pemex",area_only="Redes Personas Morales",priority="Alta")
        check_class("v32-specialist","CNBV | Dificultad para agendar consulta con especialista | NUR 0000000000","Reporte CAT",None,"cnbv",area_only="Redes Personas Físicas",priority="Media")
        check_class("v32-provider","CNBV | Prestador no reconoce convenio","Reporte CAT",None,"cnbv",priority="Media")
        check_class("v32-provider-physical","CNBV | Prestador no reconoce convenio","Médico independiente sin convenio activo",None,"cnbv",area_only="Redes Personas Físicas",priority="Media")
        check_class("v32-provider-moral","PEMEX | Prestador no reconoce convenio","Hospital no reconoce el convenio",None,"pemex",area_only="Redes Personas Morales",priority="Media")
        qa_notice="Datos ficticios; no corresponde a una solicitud de atención real. No contactar proveedores ni gestionar servicios reales. "
        check_class("v4-qa-farm","PEMEX | Receta sin surtir por falta de existencias",qa_notice+"La farmacia informó que no cuenta con disponibilidad del medicamento.","official-sla-8","pemex",priority="Alta")
        check_class("v4-qa-pf","CNBV | Dificultad para agendar consulta con especialista",qa_notice+"Médico independiente sin convenio activo.",None,"cnbv",area_only="Redes Personas Físicas",priority="Media")
        check_class("v4-qa-pm","PEMEX | Hospital rechaza carta de autorización",qa_notice+"El hospital no acepta el convenio.",None,"pemex",area_only="Redes Personas Morales",priority="Alta")
        check_class("v4-qa-sys","CNBV | Error al consultar autorización en portal",qa_notice+"El módulo de autorizaciones no carga.",None,"cnbv",area_only="Sistemas",priority="Media")
        check_class("v4-qa-review","CNBV | Prestador no reconoce convenio",qa_notice+"Tipo de prestador desconocido.",None,"cnbv",priority="Media")
        duplicate=project("QA PEMEX duplicado")
        duplicate2=project("QA PEMEX duplicado B")
        for pid in (duplicate,duplicate2):
            db.run("INSERT INTO project_clients(project,client) VALUES(?,?)",pid,"pemex")
        check_class("v4-duplicate-global","PEMEX | Falta de medicamento","No cuenta con disponibilidad del medicamento.","official-sla-8","pemex",priority="Media")
        check_class("v4-duplicate-area","PEMEX | Error al consultar autorización en portal","Reporte CAT",None,"pemex",area_only="Sistemas",priority="Media")
        check_class("v4-duplicate-conflict","PEMEX | Falta de medicamento","El sistema no responde.",None,"pemex",priority="Media")
        ticket=db.one("SELECT i.id,i.project,i.assignee FROM issues i JOIN outlook_threads t ON t.issue=i.id WHERE t.message=?","v4-duplicate-global")
        assert ticket["project"]==db.one("SELECT project FROM intake_projects WHERE channel=?","mail")["project"]
        assert ticket["assignee"] is None
        assert db.one("SELECT id FROM events WHERE issue=? AND body LIKE ?",ticket["id"],"%proyecto pendiente de revisión%")
        db.conn.commit()
        before=dict(db.one("SELECT project,state,assignee,updated FROM issues WHERE id=?",ticket["id"]))
        before_events=db.one("SELECT COUNT(*) AS n FROM events WHERE issue=?",ticket["id"])["n"]
        page,_=call("/incidencias/"+str(ticket["id"]),cookie="admin")
        assert b'id="triage-diagnostic"' in page and "proyecto pendiente".encode() in page
        assert dict(db.one("SELECT project,state,assignee,updated FROM issues WHERE id=?",ticket["id"]))==before
        assert db.one("SELECT COUNT(*) AS n FROM events WHERE issue=?",ticket["id"])["n"]==before_events
        call("/incidencias/"+str(ticket["id"]),cookie="learner",expected=404)
        for pid in (duplicate,duplicate2):
            db.run("INSERT INTO archived_projects(project) VALUES(?)",pid)
        print("Clasificador contextual: 33 casos de recepción y diagnóstico admin aprobados.",flush=True)
        # Attribute a resolved ticket from the email intake channel to the customer
        # recorded on closure, not to the intake project or the preliminary client.
        db.run("UPDATE issues SET state='Resuelta' WHERE id=?",matched["id"])
        db.run("UPDATE issue_clients SET client='bancomext' WHERE issue=?",matched["id"])
        db.run("""INSERT INTO issue_closure(issue,request_type,client,resolver,resolver_name,area_code,area_name,solution_code,solution_name,description,state,actor,stamp)
            VALUES(?,'CLIENTE','pemex',?,'Administrador','area-0','Sistemas','solution-0','Configuracion','Prueba','Resuelta',?,?)""",matched["id"],uid,uid,now)
        db.conn.commit()
        closure_rows=desk.bi.records(db,uid,True,now)
        closed=next((r for r in closure_rows if r["id"]==matched["id"]),{})
        verify("BI usa cliente del cierre en vez del preliminar",closed.get("client_group")=="c:pemex",closed.get("client_group"))
        after=api(data_path+"?"+params,cookie="admin")
        verify("BI grafico no incluye canales de mesa de ayuda",not any("mesa de ayuda" in x.casefold() for x in after["charts"]["clients"]["labels"]),after["charts"]["clients"]["labels"])
        # A historical administrator resolver must not appear in the BI filter catalog.
        allowed_people={k:v for k,v in after["options"]["responsables"]}
        assert str(uid) not in allowed_people
        assert str(learner) in allowed_people
        assert "0" in allowed_people
        stale=api(data_path+"?"+params+"&responsable="+str(uid),cookie="admin")
        assert stale["filters"]["responsable"]==[]
        assert all(k.startswith("c:") for k,v in after["options"]["clientes"])
        assert not failures,"Requisitos nuevos pendientes: "+", ".join(failures)
        db.run("INSERT INTO user_permissions(uid,permission,enabled) VALUES(?,'reports',0)",learner)
        db.conn.commit()
        api(data_path+"?"+params,expected=403)
        call("/reportes/exportar-excel-bi?"+params,expected=403)

        # Diagnostic reproducer only: no real mailbox, no production rows.
        # Reproduce the five exact QA subjects and substantive message content.
        qa=[
            ("[PRUEBA V3.2-01] PEMEX | Receta sin surtir por falta de existencias","pemex","PEMEX","El personal de farmacia informó que no cuenta con disponibilidad del medicamento solicitado. El derechohabiente acudió dos veces y continúa sin obtenerlo.","Confirmar disponibilidad y una alternativa de surtimiento.","Redes Farmacia","official-sla-8","Alta"),
            ("[PRUEBA V3.2-02] CNBV | Dificultad para agendar consulta con especialista","cnbv","CNBV","El médico independiente indicó que su convenio no está activo y el solicitante no ha podido agendar una consulta con el especialista.","Revisar el convenio y confirmar opciones de consulta.","Redes Personas Físicas",None,"Media"),
            ("[PRUEBA V3.2-03] PEMEX | Hospital rechaza carta de autorización","pemex","PEMEX","El hospital rechaza la carta de autorización presentada por el solicitante y no acepta el convenio para brindar la atención programada.","Validar el convenio y la autorización hospitalaria.","Redes Personas Morales",None,"Alta"),
            ("[PRUEBA V3.2-04] CNBV | Error al consultar autorización en portal","cnbv","CNBV","Al intentar consultar una autorización en el portal aparece un mensaje de error. El módulo de autorizaciones no carga correctamente.","Revisar la falla del módulo y restablecer la consulta.","Sistemas",None,"Media"),
            ("[PRUEBA V3.2-05] CNBV | Prestador no reconoce convenio","cnbv","CNBV","El prestador informó que no reconoce el convenio. No se cuenta con información sobre el tipo de prestador ni su razón social.","Identificar el tipo de prestador y revisar el convenio.",None,None,"Media"),
        ]
        def qa_body(case):
            s,key,client,desc,request,*_=case
            return ("Buen día, equipo de Mesa de Ayuda.\n\nPRUEBA CONTROLADA DE ASIT DESK V3.2. Datos ficticios; no corresponde a una solicitud de atención real. No contactar proveedores ni gestionar servicios reales.\n\nCliente: "+client+"\nNombre del solicitante: Usuario de prueba\nReferencia: QA-V32-"+s.split("-")[1].split("]")[0]+"\n\nDescripción de la incidencia:\n"+desc+"\n\nSolicitud del cliente:\n"+request+"\n\nAgente CAT: Pruebas de sistemas\n\nSaludos.")
        def qa_receive(case,scenario,n):
            s,key,client,desc,req,expected_area,expected_kind,expected_priority=case
            body=qa_body(case)
            if scenario!="original":
                body=body.replace("no corresponde a una solicitud de atención real","simulación de una incidencia")
            ticket=incoming("diagnostic-"+scenario+"-"+str(n),s,body)
            result=db.one("SELECT i.project,i.priority,i.state,i.assignee,c.area,c.kind,ic.client FROM issues i LEFT JOIN issue_class c ON c.issue=i.id LEFT JOIN issue_clients ic ON ic.issue=i.id WHERE i.id=?",ticket["id"])
            audit=db.one("SELECT body FROM events WHERE issue=? AND body LIKE '%Clasificación automática%' ORDER BY id DESC",ticket["id"])
            print("QA_DIAGNOSTICO",scenario,n,json.dumps(dict(result),ensure_ascii=False),audit["body"] if audit else "SIN AUDITORIA",flush=True)
            return dict(result),audit["body"] if audit else ""
        # Control: exactly one active project per client, with explicit mapping.
        for key,label in (("pemex","PEMEX"),("cnbv","CNBV")):
            existing=[p["id"] for p in db.rows("SELECT p.id,p.name,pc.client FROM projects p LEFT JOIN project_clients pc ON pc.project=p.id WHERE NOT EXISTS(SELECT 1 FROM archived_projects a WHERE a.project=p.id) AND NOT EXISTS(SELECT 1 FROM intake_projects q WHERE q.project=p.id)") if (p["client"] or desk.project_client(p["name"]))==key]
            for pid in existing:
                db.run("INSERT INTO archived_projects(project) VALUES(?) ON CONFLICT DO NOTHING",pid)
            pid=project("QA "+label+" principal")
            db.run("INSERT INTO project_clients(project,client) VALUES(?,?)",pid,key)
        # Original disclaimer contains a generic negation recognized as cancellation.
        for n,case in enumerate(qa,1):
            result,audit=qa_receive(case,"original",n)
            assert result["client"]==case[1] and not result["area"] and not result["kind"] and result["priority"]=="Media",result
            assert "solicitud negada o cancelada" in audit,audit
        for n,case in enumerate(qa,1):
            result,audit=qa_receive(case,"control",n)
            assert result["client"]==case[1],result
            assert result["area"]==case[5],(case[0],result,audit)
            assert (result["kind"] or None)==case[6],result
            assert result["priority"]==case[7],result
        # Reproduction of the early return when two active projects represent one client.
        duplicates=[]
        for key,label in (("pemex","PEMEX"),("cnbv","CNBV")):
            pid=project("QA "+label+" duplicado")
            db.run("INSERT INTO project_clients(project,client) VALUES(?,?)",pid,key)
            duplicates.append(pid)
        for n,case in enumerate(qa,1):
            result,audit=qa_receive(case,"duplicados",n)
            assert result["client"]==case[1] and not result["area"] and not result["kind"] and result["assignee"] is None and result["priority"]=="Media",result
            assert "varios proyectos activos para el cliente" in audit,audit
        for pid in duplicates:
            db.run("INSERT INTO archived_projects(project) VALUES(?)",pid)
        # Other candidate causes: inactive departments and ambiguous clients.
        for n,case in enumerate(qa[:4],1):
            db.run("UPDATE iam_departments SET active=0 WHERE name=?",case[5])
            result,audit=qa_receive(case,"area-inactiva",n)
            assert not result["area"] and result["client"]==case[1],(result,audit)
            db.run("UPDATE iam_departments SET active=1 WHERE name=?",case[5])
        print("QA_DIAGNOSTICO: 19 casos de recepción ejecutados; originales 5, control 5, duplicados 5, áreas inactivas 4.",flush=True)

        db.conn.close()
        desk.initialize()
        print("Academy/BI: ACL, CSRF, migración, progreso, alcance, SLA, filtros y Excel aprobados.")
if __name__=="__main__":
    main()
