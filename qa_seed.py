"""Synthetic QA fixture. Never run outside the dedicated Railway project."""
import os, random, time, json
from urllib.parse import urlsplit
from collections import Counter

def run():
    if (os.environ.get("RAILWAY_PROJECT_ID")!="cbed1d13-ef76-410f-b449-7380bae38f1f"
        or os.environ.get("RAILWAY_ENVIRONMENT_ID")!="53cab827-2703-4fa5-994d-cd78ff67dd02"
        or os.environ.get("RAILWAY_SERVICE_ID")!="27f438e7-36e1-4ced-b584-de448c4af205"
        or urlsplit(os.environ.get("DATABASE_URL","")).hostname!="postgres.railway.internal"):
        raise RuntimeError("QA seed: wrong environment")
    from desk import DB, initialize, password_hash
    from clients import CLIENTS, assign_folio
    from superuser import owner
    from issue_lifecycle import create
    import sla_catalog
    initialize()
    db=DB()
    try:
        db.one("SELECT pg_advisory_xact_lock(719302500)")
        db.run("CREATE TABLE IF NOT EXISTS qa_fixture_runs(version INTEGER PRIMARY KEY)")
        if not db.run("INSERT INTO qa_fixture_runs VALUES(1) ON CONFLICT DO NOTHING").rowcount:
            print("QA_FIXTURE_ALREADY_APPLIED",flush=True)
            return
        if db.one("SELECT mailbox FROM outlook_auth LIMIT 1"):
            raise RuntimeError("QA seed refuses connected mailboxes")
        rng=random.Random(20261207)
        now=int(time.time())
        admin=owner(db)
        areas=[
            ("Sistemas",250,["Error de acceso al portal","Falla de conectividad","Restablecimiento de contraseña","Error en reporte"]),
            ("Redes Personas Físicas",400,["Validación de proveedor","Actualización de directorio","Alta de consultorio","Negativa de servicio"]),
            ("Redes Personas Morales",400,["Monto 0","Diferencia de precios","Actualización ABC","Validación de estado de cuenta"]),
            ("Redes Lista de Precios",350,["Carga de lista de precios","Validación de tarifa","Diferencia de tabulador","Actualización de catálogo"]),
            ("Redes Farmacia",450,["Falta de medicamento","Cambio de EAN","Validación de recetas","Liberación de NUR"]),
            ("Atención a Clientes (CAT)",650,["Seguimiento de solicitud","Queja de atención","Validación de cobertura","Solicitud de información"])]
        # Accounts have no shared/default password; admin can issue individual resets.
        import secrets
        password=password_hash(secrets.token_urlsafe(32))
        people={}
        reporters=[]
        def user(n,area,dep,role):
            rfc="QATX%06dAAA"%n
            return db.one("INSERT INTO users(rfc,name,department,department_id,role,password,first_login,email,active) VALUES(?,?,?,?,?,?,1,?,1) RETURNING id",rfc,"QA "+role+" "+str(n),area,dep,role,password,"qa"+str(n)+"@example.invalid")["id"]
        for a,(area,count,topics) in enumerate(areas):
            dep=sla_catalog.department(db,area)
            lead=user(a*7+1,area,dep,"Supervisor")
            agents=[user(a*7+i+2,area,dep,"Agente") for i in range(6)]
            people[area]=(dep,lead,agents)
        for i in range(70):
            area=areas[i%6][0]
            reporters.append(user(100+i,area,people[area][0],"Usuario"))
        projects={}
        for key,name in CLIENTS.items():
            pid=db.one("INSERT INTO projects(name,description,owner) VALUES(?,?,?) ON CONFLICT(name) DO UPDATE SET name=excluded.name RETURNING id","QA · "+name,"Cliente ficticio para simulación operativa",admin)["id"]
            projects[key]=pid
            db.run("INSERT INTO project_clients(project,client) VALUES(?,?) ON CONFLICT(project) DO NOTHING",pid,key)
            for uid in reporters+[u for dep,lead,agents in people.values() for u in [lead,*agents]]:
                db.run("INSERT INTO members(project,uid) VALUES(?,?) ON CONFLICT DO NOTHING",pid,uid)
        states=[s for s,n in [("Nueva",200),("En atención",450),("En espera",200),("Escalada",100),("Resuelta",950),("Cerrada",600)] for _ in range(n)]
        rng.shuffle(states)
        ix=0
        for a,(area,count,topics) in enumerate(areas):
            dep,lead,agents=people[area]
            codes=[]
            for j,topic in enumerate(topics):
                code="qa-fixture-%d-%d"%(a,j)
                db.run("INSERT INTO classification_catalog(code,name,normalized,description,priority,duration,unit,areas,area_id,people) VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(code) DO NOTHING",code,"QA · "+topic,("QA · "+topic).casefold(),"Clasificación de simulación","Media",24+j*12,"horas",json.dumps([area]),dep,json.dumps(agents))
                codes.append(code)
            for _ in range(count):
                state=states[ix];ix+=1
                key=rng.choice(list(projects));pid=projects[key]
                reporter=rng.choice(reporters);agent=rng.choice(agents)
                assigned=None if state=="Nueva" else agent
                priority=rng.choices(["Baja","Media","Alta","Crítica"],[20,45,27,8])[0]
                j=rng.randrange(len(topics))
                created=now-rng.randint(2,90)*86400-rng.randrange(86400) if state in ("Resuelta","Cerrada") else now-rng.randint(1,14)*86400-rng.randrange(3600)
                started=created+rng.randint(60,7200) if assigned else None
                due=started+(24+j*12)*3600 if started else None
                terminal=state in ("Resuelta","Cerrada")
                ended=min(now-60,started+rng.randint(2,96)*3600) if terminal else None
                updated=ended or (started or created)
                title="QA %04d · %s · %s"%(ix,CLIENTS[key],topics[j])
                body="SIMULACIÓN: solicitud ficticia de "+topics[j].lower()+". Referencia QA-"+str(ix)+". Sin datos personales."
                iid=create(db,pid,title,body,priority,state,reporter,assigned,created)
                assign_folio(db,iid,key)
                db.run("UPDATE issues SET updated=? WHERE id=?",updated,iid)
                db.run("INSERT INTO issue_clients(issue,client) VALUES(?,?)",iid,key)
                db.run("INSERT INTO issue_class(issue,kind,area) VALUES(?,?,?)",iid,codes[j],area)
                db.run("INSERT INTO issue_sla(issue,area,kind,area_assigned_at,sla_due_at,sla_completed_at,yellow_percent,resolved_at) VALUES(?,?,?,?,?,?,35,?)",iid,area,codes[j],started,due,ended,ended)
                db.run("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?)",iid,reporter,"Solicitud ficticia registrada",created)
                if assigned:
                    db.run("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?)",iid,lead,"Estado: Nueva → En atención",started)
                    db.run("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?)",iid,agent,"QA: revisión y seguimiento de la solicitud.",updated)
                if state in ("En espera","Escalada"):
                    db.run("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?)",iid,agent,"Estado: En atención → "+state,updated)
                if terminal:
                    db.run("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?)",iid,agent,"Estado: En atención → Resuelta",ended)
                    if state=="Cerrada":
                        db.run("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?)",iid,agent,"Estado: Resuelta → Cerrada",ended)
                    db.run("INSERT INTO resolutions(issue,uid) VALUES(?,?)",iid,agent)
                    name=db.one("SELECT name FROM users WHERE id=?",agent)["name"]
                    db.run("INSERT INTO issue_closure(issue,request_type,client,resolver,resolver_name,area_code,area_name,solution_code,solution_name,description,state,actor,stamp) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",iid,"CLIENTE",key,agent,name,"department-"+str(dep),area,"solution-type-cliente","Cliente","QA: validación concluida.",state,agent,ended)
        assert ix==2500
        totals=db.rows("SELECT state,COUNT(*) AS total FROM issues WHERE title LIKE ? GROUP BY state","QA %")
        assert sum(x["total"] for x in totals)==2500
        db.conn.commit()
        print("QA_FIXTURE_OK "+json.dumps({"tickets":ix,"states":[dict(x) for x in totals],"users":112,"clients":7},ensure_ascii=False),flush=True)
    finally:
        db.conn.close()

if __name__=="__main__":
    run()
