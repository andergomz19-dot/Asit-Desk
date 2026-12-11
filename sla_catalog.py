"""Catálogo de cierre por área y cronómetro de SLA. Fechas UTC en segundos."""
import json
from uuid import uuid4

FARMACIA=("Proveedores","Cambio de EAN","Transcripciones","Liberación de NUR","Cambio de equivalencias","Validación de recetas","Formateo de usuarios y contraseñas","Falta de medicamento","Incidencia en mostrador","Cantidad incorrecta","Negativa de servicio","Falta de red proveedor")
MORALES=(("Monto 0",1),("Agregado",3),("Diferencia de precios",2),("Validación de estado de cuenta",1),("Actualización ABC",1),("Cambios de directorio web",1),("Carga de lista de precios",5),("Análisis de lista de precios",3),("Solicitud de reportes",2),("Otros",1))
FISICAS=(("Alta de médico / especialista",2),("Actualización de cédula o expediente",2),("Cambio de domicilio o consultorio",2),("Revisión de tabulador médico",3),("Validación de estado de cuenta",1),("Otros",1))
PRECIOS=(("Carga de lista de precios",3),("Actualización de tarifas y convenios",2),("Diferencia de precios",2),("Análisis de lista de precios",3),("Ajuste de descuentos institucionales",2),("Otros",1))
OPERACIONES=(("Seguimiento y conciliación de folios",2),("Actualización de cuenta CLABE / pagos",2),("Facturación y rechazo de XML",2),("Autorización médica / operativa",1),("Solicitud de reportes",2),("Otros",1))
SISTEMAS=(("Accesos y credenciales de portal",1),("Error en plataforma / aplicativo",1),("Configuración de catálogos o plantillas",2),("Soporte técnico y depuración",2),("Otros",1))
SEED=tuple(("Redes Farmacia","Incidencia Farmacia",n,0) for n in FARMACIA)+(
    ("Atención a Clientes (CAT)","TRACK: Área Médica","Solicitudes e incidencias relacionadas con la validación de surtido de medicamentos",0),
    ("Atención a Clientes (CAT)","TRACK: Área Comercial","Solicitudes e incidencias de entrega de medicamentos reportadas por el cliente",0),
)+tuple(("Redes Personas Morales","Personas Morales",n,d) for n,d in MORALES)+tuple(
    ("Redes Personas Físicas","Personas Físicas",n,d) for n,d in FISICAS
)+tuple(
    ("Redes Lista de Precios","Lista de Precios",n,d) for n,d in PRECIOS
)+tuple(
    ("Operaciones","Operaciones",n,d) for n,d in OPERACIONES
)+tuple(
    ("Sistemas","Sistemas",n,d) for n,d in SISTEMAS
)
TERMINAL=("Resuelta","Cerrada")

def columns(db,pg,table):
    return {r["column_name"] for r in db.rows("SELECT column_name FROM information_schema.columns WHERE table_schema=current_schema() AND table_name=?",table)} if pg else {r["name"] for r in db.rows("PRAGMA table_info("+table+")")}

def department(db,name):
    db.run("INSERT INTO iam_departments(name,normalized) VALUES(?,?) ON CONFLICT(normalized) DO NOTHING",name,name.casefold())
    return db.one("SELECT id FROM iam_departments WHERE normalized=?",name.casefold())["id"]

def install(db,pg,ident,legacy_areas):
    cols=columns(db,pg,"classification_catalog")
    for name,definition in (("area_id","INTEGER REFERENCES iam_departments(id)"),("subarea","TEXT NOT NULL DEFAULT ''"),("yellow_percent","INTEGER NOT NULL DEFAULT 35")):
        if name not in cols:
            db.run("ALTER TABLE classification_catalog ADD COLUMN "+name+" "+definition)
    for name in (*legacy_areas,*(r[0] for r in SEED),"Redes Personas Físicas"):
        department(db,name)
    for row in db.rows("SELECT code,areas FROM classification_catalog WHERE area_id IS NULL"):
        values=json.loads(row["areas"])
        if len(values)==1:
            db.run("UPDATE classification_catalog SET area_id=? WHERE code=?",department(db,values[0]),row["code"])
    db.run("""CREATE TABLE IF NOT EXISTS issue_sla(
        issue INTEGER PRIMARY KEY REFERENCES issues(id), area TEXT NOT NULL,
        kind TEXT NOT NULL, area_assigned_at BIGINT, sla_due_at BIGINT,
        sla_completed_at BIGINT, yellow_percent INTEGER NOT NULL DEFAULT 35,
        classification_close TEXT REFERENCES classification_catalog(code), resolved_at BIGINT)""")
    db.run(f"""CREATE TABLE IF NOT EXISTS sla_history(
        id {ident}, issue INTEGER NOT NULL REFERENCES issues(id), stamp BIGINT NOT NULL,
        actor INTEGER REFERENCES users(id), snapshot TEXT NOT NULL)""")

def area_names(db):
    return [r["name"] for r in db.rows("SELECT name FROM iam_departments WHERE active=1 ORDER BY name")]

def seed(db):
    added=0
    for index,(area,track,name,days) in enumerate(SEED,1):
        dep=department(db,area)
        if db.one("SELECT id FROM iam_departments WHERE id=? AND deleted=1",dep):
            continue
        existing=db.one("SELECT code FROM classification_catalog WHERE area_id=? AND normalized=? AND project IS NULL AND archived=0",dep,name.casefold())
        if existing:
            continue
        added+=db.run("""INSERT INTO classification_catalog(code,name,normalized,description,priority,duration,unit,areas,area_id,subarea)
            VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(code) DO NOTHING""","official-sla-"+str(index),name,name.casefold(),name,"Media",days,"días",json.dumps([area]),dep,track).rowcount
    return added

def all_records(db):
    result=[]
    for row in db.rows("""SELECT c.*,p.name AS client,d.name AS department_name
          FROM classification_catalog c LEFT JOIN projects p ON p.id=c.project
          LEFT JOIN iam_departments d ON d.id=c.area_id ORDER BY c.normalized,c.code"""):
        item=dict(row)
        item["areas"]=json.loads(item["areas"])
        item["people"]=json.loads(item["people"])
        item["requiere_sla"]=item["duration"]>0
        item["sla_horas"]=duration_seconds(item)/3600
        result.append(item)
    return result

def normalized_area(value):
    value=value.casefold().strip()
    return "cat" if value=="atención a clientes (cat)" else value

def available(db,project,area):
    if not area:
        return []
    return [r for r in all_records(db) if not r["archived"] and r["project"] in (None,project)
            and normalized_area(area) in {normalized_area(a) for a in r["areas"]}]

def duration_seconds(row):
    return row["duration"]*{"minutos":60,"horas":3600,"días":86400}.get(row["unit"],0) if row else 0

def snapshot(db,iid):
    r=db.one("SELECT * FROM issue_sla WHERE issue=?",iid)
    return dict(r) if r else {}

def update(db,issue,area,kind,state,actor,now,notice,close_code="",allow_incomplete=False):
    old=snapshot(db,issue["id"])
    old_state=issue["state"]
    changed_area=area!=issue["area"]
    changed_kind=kind!=issue["kind"]
    terminal=state in TERMINAL
    reopening=old_state in TERMINAL and not terminal
    rows=available(db,issue["project"],area)
    selected=next((r for r in rows if r["code"]==kind),None)
    if changed_kind and kind and not selected:
        raise notice("La clasificación debe pertenecer al área y cliente de la incidencia.")
    closure=next((r for r in rows if r["code"]==close_code),None)
    if allow_incomplete:
        owner=db.one("SELECT role FROM users WHERE id=? AND active=1",actor)
        if not owner or not __import__("iam_catalogs").effective(db,actor,owner["role"]).get("admin_bulk",False) or state!="Resuelta" or old_state in TERMINAL:
            raise notice("Excepción reservada a resolución masiva administrativa.",403)
    if terminal and state!=old_state and not closure and not allow_incomplete:
        raise notice("Selecciona una clasificación de cierre activa del área actual.")
    if old_state in TERMINAL and terminal and (changed_area or changed_kind):
        raise notice("Reabre la incidencia antes de cambiar su área o clasificación.")
    if not (changed_area or changed_kind or state!=old_state):
        return old
    # No inventar fecha de asignación de incidencias anteriores a la migración.
    if changed_area or reopening:
        start=now if area else None
    else:
        start=old.get("area_assigned_at")
    if old_state in TERMINAL and terminal:
        due=old.get("sla_due_at")
        end=old.get("sla_completed_at") or now
        percent=old.get("yellow_percent",35)
    else:
        # A falta de clasificación, solo aplicar política de área cuando es inequívoca.
        durations={duration_seconds(r) for r in rows}
        policy=selected or (closure if not kind else None)
        if not kind and not policy and len(durations)==1 and rows:
            policy=rows[0]
        seconds=duration_seconds(policy)
        # Prioridad como respaldo únicamente si no hay política de área/clasificación.
        # Nunca sustituye una clasificación documental ni reinicia un SLA vigente.
        if area and not rows and not kind and not policy:
            fallback=db.one("SELECT sla_value,sla_unit FROM iam_priority_config WHERE name=? AND active=1",issue.get("priority") or "")
            if fallback and fallback["sla_value"]:
                seconds=fallback["sla_value"]*{"minutos":60,"horas":3600,"días":86400}.get(fallback["sla_unit"],0)
        if changed_area or changed_kind or reopening or (terminal and not old.get("sla_due_at") and not kind and closure):
            due=start+seconds if start is not None and seconds else None
            percent=policy["yellow_percent"] if policy else 35
        else:
            due=old.get("sla_due_at")
            percent=old.get("yellow_percent",35)
        end=now if terminal else None
    resolved=old.get("resolved_at")
    if reopening:
        resolved=None
    if terminal and state!=old_state:
        resolved=resolved or now
    record=dict(issue=issue["id"],area=area,kind=kind,area_assigned_at=start,
        sla_due_at=due,sla_completed_at=end,yellow_percent=percent,
        classification_close=None if reopening else (close_code or None) if allow_incomplete else close_code or old.get("classification_close"),resolved_at=resolved)
    db.run("""INSERT INTO issue_sla(issue,area,kind,area_assigned_at,sla_due_at,sla_completed_at,yellow_percent,classification_close,resolved_at)
        VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(issue) DO UPDATE SET area=excluded.area,kind=excluded.kind,
        area_assigned_at=excluded.area_assigned_at,sla_due_at=excluded.sla_due_at,sla_completed_at=excluded.sla_completed_at,
        yellow_percent=excluded.yellow_percent,classification_close=excluded.classification_close,resolved_at=excluded.resolved_at""",*record.values())
    db.run("INSERT INTO sla_history(issue,stamp,actor,snapshot) VALUES(?,?,?,?)",issue["id"],now,actor,json.dumps(record,ensure_ascii=False))
    return record

def save(db,form,priorities,notice):
    code=form.get("code","")
    old=db.one("SELECT * FROM classification_catalog WHERE code=?",code) if code else None
    if code and (not old or str(old["revision"])!=form.get("revision")):
        raise notice("La clasificación cambió. Actualiza la vista.",409)
    if form.get("action")=="hierarchy_archive":
        if not old or form.get("confirm")!="yes":
            raise notice("Confirma el archivado.")
        db.run("UPDATE classification_catalog SET archived=1,revision=revision+1 WHERE code=?",code)
        return
    name=form.get("name","").strip()
    description=form.get("description","").strip()
    track=form.get("subarea","").strip()
    dep=db.one("SELECT id,name FROM iam_departments WHERE active=1 AND CAST(id AS TEXT)=?",form.get("area_id",""))
    project=form.get("project","")
    if project:
        p=db.one("SELECT id FROM projects WHERE CAST(id AS TEXT)=? AND NOT EXISTS(SELECT 1 FROM archived_projects a WHERE a.project=projects.id)",project)
        if not p:
            raise notice("Cliente no disponible.")
        project=p["id"]
    else:
        project=None
    if not dep or not 0<len(name)<=120 or len(description)>4000 or len(track)>120:
        raise notice("Revisa área, nombre, descripción y subárea.")
    if form.get("priority") not in priorities:
        raise notice("Prioridad inválida.")
    try:
        duration=int(form.get("duration","0")) if form.get("sla")=="yes" else 0
        yellow=int(form.get("yellow_percent","35"))
        minutes=int(form.get("minutes","0"))
    except ValueError:
        raise notice("Revisa los valores de tiempo.")
    unit=form.get("unit","horas")
    if (not 0<=duration<=999999 or form.get("sla")=="yes" and duration==0 or unit not in ("minutos","horas","días")
        or not 1<=yellow<=99 or minutes not in (0,30,60,120,240,1440)):
        raise notice("Tiempo o frecuencia no válidos.")
    if db.one("""SELECT code FROM classification_catalog WHERE normalized=? AND area_id=? AND archived=0 AND code<>?
        AND (project=? OR (project IS NULL AND CAST(? AS INTEGER) IS NULL))""",name.casefold(),dep["id"],code,project,project):
        raise notice("Ya existe esa clasificación para el área y cliente.",409)
    values=(project,name,name.casefold(),description,form["priority"],duration,unit,json.dumps([dep["name"]]),dep["id"],track,yellow,minutes)
    if old:
        db.run("""UPDATE classification_catalog SET project=?,name=?,normalized=?,description=?,priority=?,duration=?,unit=?,areas=?,
            area_id=?,subarea=?,yellow_percent=?,minutes=?,archived=0,revision=revision+1 WHERE code=?""",*values,code)
    else:
        db.run("""INSERT INTO classification_catalog(project,name,normalized,description,priority,duration,unit,areas,area_id,subarea,yellow_percent,minutes,code)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",*values,uuid4().hex)

def choices(db,projects):
    return [dict(code=r["code"],name=r["name"],subarea=r["subarea"],areas=r["areas"],project=r["project"],duration=r["duration"],unit=r["unit"])
        for r in all_records(db) if not r["archived"] and (r["project"] is None or r["project"] in projects)]

def human_duration(seconds):
    minutes=abs(int(seconds))//60
    days,rem=divmod(minutes,1440)
    hours,mins=divmod(rem,60)
    return f"{days}d {hours}h" if days else f"{hours}h {mins}m" if hours else f"{mins}m"

def evaluate(clock,area,state,now):
    start=clock.get("area_assigned_at")
    due=clock.get("sla_due_at")
    completed=clock.get("sla_completed_at")
    if not area:
        return dict(tone="neutral",label="Pendiente de área",remaining_seconds=None)
    if start is None:
        return dict(tone="neutral",label="Sin fecha SLA registrada",remaining_seconds=None)
    if due is None:
        return dict(tone="neutral",label="Sin SLA" if clock.get("kind") else "Sin SLA / por clasificar",remaining_seconds=None)
    closed=state in TERMINAL and completed is not None
    remaining=due-(completed if closed else now)
    if closed:
        tone="green" if remaining>=0 else "red"
        label="Cumplido en tiempo" if remaining>=0 else "Fuera de SLA +"+human_duration(remaining)
    elif remaining<=0:
        tone="red";label="Vencido "+human_duration(remaining)
    else:
        total=max(1,due-start)
        tone="yellow" if remaining/total<=clock.get("yellow_percent",35)/100 or total==86400 and remaining<=14400 else "green"
        label=human_duration(remaining)+" restantes"
    return dict(tone=tone,label=label,remaining_seconds=remaining)

def view_clock(clock,area,state,now):
    return dict(clock,server_now=now,display=evaluate(clock,area,state,now))

def snapshots(db,issue_ids):
    """Read only the requested issue clocks, in bounded batches for SQLite and PostgreSQL."""
    ids=list(dict.fromkeys(issue_ids))
    by_id={}
    for start in range(0,len(ids),400):
        batch=ids[start:start+400]
        marks=",".join("?" for _ in batch)
        by_id.update({r["issue"]:dict(r) for r in db.rows("SELECT * FROM issue_sla WHERE issue IN ("+marks+")",*batch)})
    return by_id

def clocks(db,issues,now,by_id=None):
    if by_id is None:
        by_id=snapshots(db,(i["id"] for i in issues))
    return {i["id"]:view_clock(by_id.get(i["id"],{}),i["area"],i["state"],now) for i in issues}

def catalog_view(db):
    return dict(records=all_records(db),departments=[dict(r) for r in db.rows("SELECT id,name FROM iam_departments WHERE active=1 ORDER BY name")])
