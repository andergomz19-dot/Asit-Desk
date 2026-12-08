"""Department-scoped classification management; no change to incident routing."""
import csv
import io
import sla_catalog
import routing_policy

def scope(db,uid,role,root,notice):
    if root or role=="Administrador":
        return {"global":True,"area":None}
    if role!="Supervisor":
        raise notice("Solo supervisión y administración gestionan clasificaciones.",403)
    own=routing_policy.actor_department(db,uid)
    if not own:raise notice("No tienes un departamento activo asignado.",403)
    return {"global":False,"area":sla_catalog.normalized_area(own)}

def owns(record,scope):
    if scope["global"]:return True
    return {sla_catalog.normalized_area(a) for a in record["areas"]}=={scope["area"]}

def view(db,scope):
    data=sla_catalog.catalog_view(db)
    data["records"]=[r for r in data["records"] if owns(r,scope)]
    data["departments"]=[dict(r) for r in db.rows("SELECT id,name,color FROM iam_departments WHERE active=1 AND deleted=0 ORDER BY name") if scope["global"] or sla_catalog.normalized_area(r["name"])==scope["area"]]
    data["global"]=scope["global"]
    return data

def authorize(db,scope,form,notice):
    if scope["global"]:return
    # Supervisors can edit existing exclusively-owned records, not create or archive shared/global records.
    if form.get("action")!="hierarchy_save" or not form.get("code"):
        raise notice("Solo puedes modificar clasificaciones existentes de tu departamento.",403)
    existing=next((r for r in sla_catalog.all_records(db) if r["code"]==form["code"]),None)
    dep=db.one("SELECT name FROM iam_departments WHERE active=1 AND deleted=0 AND CAST(id AS TEXT)=?",form.get("area_id",""))
    if not existing or not owns(existing,scope) or not dep or sla_catalog.normalized_area(dep["name"])!=scope["area"]:
        raise notice("Clasificación fuera de tu departamento.",403)

FIELDS=("area","subarea","nombre","descripcion","cliente","prioridad","duracion","unidad","umbral","alerta")
def bulk(db,form,priorities,notice,preview):
    raw=form.get("csv","")
    if not isinstance(raw,str) or len(raw)>240000:raise notice("Archivo CSV demasiado grande.")
    try:
        reader=csv.DictReader(io.StringIO(raw.lstrip("\ufeff")),strict=True)
        if tuple(reader.fieldnames or ())!=FIELDS:raise notice("Usa las columnas del formato oficial.")
        rows=list(reader)
    except csv.Error:raise notice("CSV inválido.")
    if not 1<=len(rows)<=100:raise notice("Se permiten de 1 a 100 registros por archivo.")
    db.run("SAVEPOINT classification_import")
    try:
        for index,row in enumerate(rows,2):
            if None in row or any(v is None for v in row.values()):raise notice("Fila "+str(index)+": columnas incompletas.")
            dep=db.one("SELECT id FROM iam_departments WHERE active=1 AND deleted=0 AND LOWER(name)=LOWER(?)",row["area"].strip())
            if not dep:raise notice("Fila "+str(index)+": área no disponible.")
            client=row["cliente"].strip()
            p=db.one("SELECT id FROM projects WHERE LOWER(name)=LOWER(?) AND NOT EXISTS(SELECT 1 FROM archived_projects a WHERE a.project=projects.id)",client) if client else None
            if client and not p:raise notice("Fila "+str(index)+": cliente no disponible.")
            duration=row["duracion"].strip() or "0"
            values=dict(action="hierarchy_save",area_id=str(dep["id"]),name=row["nombre"],description=row["descripcion"],subarea=row["subarea"],project=str(p["id"]) if p else "",priority=row["prioridad"] or "Media",duration=duration,sla="yes" if duration!="0" else "",unit=row["unidad"] or "horas",yellow_percent=row["umbral"] or "35",minutes=row["alerta"] or "0")
            try:sla_catalog.save(db,values,priorities,notice)
            except notice as exc:raise notice("Fila "+str(index)+": "+exc.message,exc.status)
        if preview:db.run("ROLLBACK TO SAVEPOINT classification_import")
        db.run("RELEASE SAVEPOINT classification_import")
    except Exception:
        db.run("ROLLBACK TO SAVEPOINT classification_import")
        db.run("RELEASE SAVEPOINT classification_import")
        raise
    return {"count":len(rows),"preview":preview}


def choices(db,projects,uid,agent):
    rows=sla_catalog.choices(db,projects)
    if not agent:return rows
    own=routing_policy.actor_department(db,uid)
    return [r for r in rows if own and sla_catalog.normalized_area(own) in {sla_catalog.normalized_area(a) for a in r["areas"]}]
