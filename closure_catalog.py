"""Clasificación de cierre y catálogos administrables, sin modificar el folio ni la asignación."""
from uuid import uuid4
from clients import CLIENTS
import sla_catalog

TERMINAL = ("Resuelta", "Cerrada")
REQUEST_TYPES = ("INTERNA", "CLIENTE", "DERECHOHABIENTE", "PROVEEDOR")
DEFAULTS = {
    "area": ("Sistemas", "Redes Personas Físicas", "Redes Personas Morales", "Redes Farmacia", "Atención a Clientes (CAT)"),
    "solution": ("Configuración", "Corrección de error", "Restablecimiento de servicio", "Asesoría", "Gestión administrativa", "Otra"),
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
    for category, names in DEFAULTS.items():
        for index, name in enumerate(names):
            db.run("""INSERT INTO closure_options(code,category,name,normalized) VALUES(?,?,?,?)
                ON CONFLICT DO NOTHING""", category+"-"+str(index),category,name,name.casefold())

def options(db, active=True):
    return [dict(x) for x in db.rows("SELECT * FROM closure_options"+(" WHERE active=1" if active else "")+" ORDER BY category,name")]

def client_options(db):
    values = dict(CLIENTS)
    for row in db.rows("""SELECT p.id,p.name,pc.client FROM projects p
        LEFT JOIN project_clients pc ON pc.project=p.id
        WHERE NOT EXISTS(SELECT 1 FROM archived_projects a WHERE a.project=p.id)
        AND NOT EXISTS(SELECT 1 FROM intake_projects q WHERE q.project=p.id)"""):
        if row["client"] not in values:
            values["project:"+str(row["id"])]=row["name"]
    values["general"]="Sin cliente externo / Interna"
    return values

def directory(db, uid):
    people=[dict(x) for x in db.rows("""SELECT id,name FROM users
        WHERE password<>'disabled' AND active=1 AND (id=? OR COALESCE((SELECT p.enabled FROM user_permissions p WHERE p.uid=users.id AND p.permission='manage'),CASE WHEN role='Administrador' THEN 1 ELSE COALESCE((SELECT rp.allowed FROM iam_role_permissions rp WHERE rp.role=users.role AND rp.module='operacion' AND rp.action='manage'),CASE WHEN role IN ('Supervisor','Agente') THEN 1 ELSE 0 END) END)=1)
        ORDER BY name,id""",uid)]
    return dict(request_types=REQUEST_TYPES, clients=client_options(db), people=people,
        areas=[x for x in options(db) if x["category"]=="area"],
        solutions=[x for x in options(db) if x["category"]=="solution"], actor=str(uid))

def existing(db,iid):
    row=db.one("SELECT * FROM issue_closure WHERE issue=?",iid)
    return dict(row) if row else {}

def needs(old,new):
    return new in TERMINAL and old != new

def save(db,issue,form,state,uid,now,notice):
    directory_data=directory(db,uid)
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
        if action=="disable" and len([x for x in options(db) if x["category"]==category])<=1:
            raise notice("Debe quedar al menos una opción activa.")
        if not db.run("UPDATE closure_options SET active=? WHERE code=? AND category=?",int(action=="enable"),code,category).rowcount:
            raise notice("Opción no disponible.",404)
