"""Clasificación de cierre y catálogos administrables, sin modificar el folio ni la asignación."""
from uuid import uuid4
from clients import CLIENTS, project_client
import sla_catalog

TERMINAL = ("Resuelta", "Cerrada")
REQUEST_TYPES = ("INTERNA", "CLIENTE", "DERECHOHABIENTE", "PROVEEDOR")
DEFAULTS = {
    "solution": ("Interna", "Cliente", "Derechohabiente", "Proveedor"),
}

def install(db):
    db.run("""CREATE TABLE IF NOT EXISTS closure_options(
        code TEXT PRIMARY KEY, category TEXT NOT NULL, name TEXT NOT NULL,
        normalized TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1,
        UNIQUE(category,normalized))""")
    db.run("""CREATE TABLE IF NOT EXISTS issue_closure(
        issue INTEGER PRIMARY KEY REFERENCES issues(id), request_type TEXT NOT NULL,
        client TEXT NOT NULL, resolver INTEGER NOT NULL REFERENCES users(id),
        resolver_name TEXT NOT NULL, area_code TEXT NOT NULL, area_name TEXT NOT NULL,
        solution_code TEXT NOT NULL, solution_name TEXT NOT NULL, description TEXT NOT NULL,
        state TEXT NOT NULL, actor INTEGER NOT NULL REFERENCES users(id), stamp BIGINT NOT NULL)""")
    # New stable codes must never reuse the historical solution-0..5 codes.
    for category, names in DEFAULTS.items():
        for index, name in enumerate(names):
            db.run("""INSERT INTO closure_options(code,category,name,normalized) VALUES(?,?,?,?)
                ON CONFLICT DO NOTHING""", ("solution-type-"+name.casefold() if category=="solution" else category+"-"+str(index)),category,name,name.casefold())
    db.run("CREATE TABLE IF NOT EXISTS closure_catalog_migrations(version INTEGER PRIMARY KEY)")
    if db.run("INSERT INTO closure_catalog_migrations(version) VALUES(2) ON CONFLICT DO NOTHING").rowcount:
        # Retire only obsolete standard names; preserve custom options and historical records.
        for name in ("Configuración", "Corrección de error", "Restablecimiento de servicio", "Asesoría", "Gestión administrativa", "Otra"):
            db.run("UPDATE closure_options SET active=0 WHERE category=\'solution\' AND normalized=?",name.casefold())
        for name in DEFAULTS["solution"]:
            db.run("UPDATE closure_options SET active=1 WHERE category=\'solution\' AND normalized=?",name.casefold())

    # The IAM department catalogue is the only live source of areas. Preserve old codes
    # for historical closures, but retire the duplicate independently managed catalogue.
    db.run("UPDATE closure_options SET active=0 WHERE category='area' AND active<>0")

def options(db, active=True):
    return [dict(x) for x in db.rows("SELECT * FROM closure_options"+(" WHERE active=1" if active else "")+" ORDER BY category,name")]

def client_options(db):
    # Projects are not clients. Several projects may refer to the same client.
    return dict(CLIENTS, general="Sin cliente externo / Interna")

def client_for_issue(issue):
    key=issue["client_key"]
    if key in CLIENTS or key=="general":
        return key
    return project_client(issue["project_name"]) or ""

def department_options(db):
    # The legacy CAT alias and the long display name refer to the same area.
    result={}
    for d in db.rows("SELECT id,name FROM iam_departments WHERE active=1 AND deleted=0 ORDER BY id"):
        norm=sla_catalog.normalized_area(d["name"])
        if norm not in result:
            result[norm]=dict(code="department-"+str(d["id"]),name=d["name"],category="area",active=1)
    return list(result.values())

def directory(db, uid, issue=None):
    import iam_catalogs
    areas=department_options(db)
    clients=client_options(db)
    people=[]
    if issue is not None:
        client=client_for_issue(issue)
        if client:
            clients={client:clients[client]}
        target=sla_catalog.normalized_area(issue["area"] or "")
        areas=[a for a in areas if sla_catalog.normalized_area(a["name"])==target] if target else []
        if areas:
            for u in db.rows("""SELECT u.id,u.name,u.role,u.department,u.department_id,d.name AS department_name,
                       d.active AS department_active,d.deleted AS department_deleted
                FROM users u JOIN members m ON m.uid=u.id AND m.project=?
                LEFT JOIN iam_departments d ON d.id=u.department_id
                JOIN iam_roles r ON r.name=u.role AND r.active=1
                WHERE u.active=1 AND u.password<>'disabled' AND u.role<>'Administrador'
                ORDER BY u.name,u.id""",issue["project"]):
                department=(u["department_name"] if u["department_active"] and not u["department_deleted"] else "") if u["department_id"] else u["department"]
                if sla_catalog.normalized_area(department or "")!=target:
                    continue
                if not iam_catalogs.effective(db,u["id"],u["role"])["manage"]:
                    continue
                people.append(dict(id=u["id"],name=u["name"]))
    return dict(request_types=REQUEST_TYPES,clients=clients,people=people,areas=areas,
                solutions=[x for x in options(db) if x["category"]=="solution"],actor=str(uid))

def existing(db,iid):
    row=db.one("SELECT * FROM issue_closure WHERE issue=?",iid)
    return dict(row) if row else {}

def needs(old,new):
    return new in TERMINAL and old != new

def prepare_resolution(db,issue,form,body,uid,notice):
    """Reuse current routing. Incomplete tickets can supply missing closure fields."""
    if not isinstance(body,str) or not body.strip():
        raise notice("Redacta la respuesta antes de resolver o cerrar la incidencia.")
    data=directory(db,uid,issue)
    result=dict(form)
    client=client_for_issue(issue)
    submitted_client=form.get("closure_client","")
    if client and submitted_client and submitted_client!=client:
        raise notice("El cliente no coincide con el de la incidencia.")
    if not client:
        client=submitted_client
    if client not in data["clients"]:
        raise notice("Selecciona el cliente de la resolución.")
    assigned=str(issue["assignee"] or "")
    people={str(p["id"]) for p in data["people"]}
    submitted_resolver=form.get("closure_resolver","")
    if assigned in people and submitted_resolver and submitted_resolver!=assigned:
        raise notice("La persona que resolvió debe coincidir con el responsable del ticket.")
    resolver=assigned if assigned in people else submitted_resolver
    if resolver not in people:
        raise notice("Selecciona una persona activa del área, con permiso de gestión y acceso al proyecto.")
    normalized=sla_catalog.normalized_area(issue["area"] or "")
    area=next((a for a in data["areas"] if sla_catalog.normalized_area(a["name"])==normalized),None) if normalized else None
    if not area:
        raise notice("Clasifica el área de la incidencia en la bandeja antes de resolverla.")
    choices=sla_catalog.available(db,issue["project"],issue["area"])
    codes={r["code"] for r in choices}
    kind=issue["kind"] if issue["kind"] in codes else form.get("closure_classification","")
    if kind not in codes:
        raise notice("Selecciona la clasificación de cierre del área.")
    selected=next((s for s in data["solutions"] if s["code"]==form.get("closure_solution")),None)
    if not selected:
        raise notice("Selecciona un tipo de solución vigente.")
    previous=existing(db,issue["id"])
    request_type=selected["name"].strip().upper()
    if request_type not in REQUEST_TYPES:
        request_type=previous.get("request_type") if previous.get("client")==client else None
    result.update(closure_request_type=request_type if request_type in REQUEST_TYPES else ("INTERNA" if client=="general" else "CLIENTE"),
                   closure_client=client,closure_resolver=resolver,closure_area=area["code"],
                   closure_classification=kind,closure_description=body[:500])
    return result

def save(db,issue,form,state,uid,now,notice):
    directory_data=directory(db,uid,issue)
    def field(key):
        v=form.get("closure_"+key,"")
        return v.strip() if isinstance(v,str) else ""
    request_type,client,resolver,area,solution,description=(field(k) for k in ("request_type","client","resolver","area","solution","description"))
    person=next((p for p in directory_data["people"] if str(p["id"])==resolver),None)
    area_obj=next((a for a in directory_data["areas"] if a["code"]==area),None)
    solution_obj=next((a for a in directory_data["solutions"] if a["code"]==solution),None)
    if request_type not in REQUEST_TYPES or client not in directory_data["clients"] or not person or not area_obj or not solution_obj or not 0<len(description)<=500:
        raise notice("Completa todos los campos de la clasificación de cierre con opciones vigentes.")
    iid=issue["id"]
    db.run("""INSERT INTO issue_closure(issue,request_type,client,resolver,resolver_name,area_code,area_name,
        solution_code,solution_name,description,state,actor,stamp) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(issue) DO UPDATE SET request_type=excluded.request_type,client=excluded.client,
        resolver=excluded.resolver,resolver_name=excluded.resolver_name,area_code=excluded.area_code,
        area_name=excluded.area_name,solution_code=excluded.solution_code,solution_name=excluded.solution_name,
        description=excluded.description,state=excluded.state,actor=excluded.actor,stamp=excluded.stamp""",
        iid,request_type,client,person["id"],person["name"],area,area_obj["name"],solution,solution_obj["name"],description,state,uid,now)
    db.run("INSERT INTO resolutions VALUES(?,?) ON CONFLICT(issue) DO UPDATE SET uid=excluded.uid",iid,person["id"])
    summary="Clasificación de cierre · "+state+"\nTipo: "+request_type+"\nCliente: "+directory_data["clients"][client]+"\nResolvió: "+person["name"]+"\nÁrea: "+area_obj["name"]+"\nTipo de solución: "+solution_obj["name"]+"\nSolución: "+description
    code=form.get("closure_classification","")
    documented=db.one("SELECT name,subarea FROM classification_catalog WHERE code=?",code) if code else None
    if documented:
        summary+="\nClasificación documental: "+documented["name"]+(" · "+documented["subarea"] if documented["subarea"] else "")
    event=db.one("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?) RETURNING id",iid,uid,summary,now)
    db.run("INSERT INTO internal_events VALUES(?)",event["id"])

def manage_option(db,form,notice):
    category=form.get("category","")
    code=form.get("code","")
    action=form.get("action","")
    name=form.get("name","").strip()
    if action!="add" and not code:
        raise notice("Selecciona una opción del catálogo.")
    if category=="area":
        raise notice("Las áreas se administran únicamente en Configuración / Departamentos.",403)
    if category not in DEFAULTS or action not in ("add","rename","disable","enable"):
        raise notice("Acción de catálogo inválida.")
    if action in ("add","rename") and not 0<len(name)<=100:
        raise notice("Escribe un nombre de hasta 100 caracteres.")
    if action in ("add","rename") and db.one("SELECT code FROM closure_options WHERE category=? AND normalized=? AND code<>?",category,name.casefold(),code if action=="rename" else ""):
        raise notice("Ya existe una opción con ese nombre.")
    if action=="add":
        db.run("INSERT INTO closure_options(code,category,name,normalized) VALUES(?,?,?,?)",uuid4().hex,category,name,name.casefold())
    elif action=="rename":
        if not db.run("UPDATE closure_options SET name=?,normalized=? WHERE code=? AND category=?",name,name.casefold(),code,category).rowcount:
            raise notice("Opción no disponible.",404)
    else:
        if not db.run("UPDATE closure_options SET active=? WHERE code=? AND category=?",int(action=="enable"),code,category).rowcount:
            raise notice("Opción no disponible.",404)
