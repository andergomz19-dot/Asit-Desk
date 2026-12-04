"""Administrator-only historical import for Lista de Precios. No outbound mail."""
import csv
import hashlib
import io
import json
import re
import unicodedata
from datetime import datetime
from zoneinfo import ZoneInfo

import clients
import issue_lifecycle
import maildesk
import routing_policy
import sla_catalog
from iam_catalogs import priorities,default_priority

AREA="Redes Lista de Precios"
ZONE=ZoneInfo("America/Mexico_City")
STATUS={"Abierto - en proceso":"En atención","En curso":"En atención","Detenido":"En espera","Resuelto":"Resuelta","Cerrado":"Cerrada"}
REQUIRED={"Request ID","Subject","Requester Name","Created Date","Description","Technician","Status","Last Updated Time","Priority","CLIENTE PERSONALIZADO","GRUPO"}

def install(db):
    db.run("""CREATE TABLE IF NOT EXISTS zoho_imports(
        source_id TEXT PRIMARY KEY, issue INTEGER REFERENCES issues(id) ON DELETE SET NULL,
        primary_id TEXT NOT NULL, metadata TEXT NOT NULL)""")

def normal(value):
    return " ".join(unicodedata.normalize("NFKD",str(value or "").casefold()).encode("ascii","ignore").decode().split())

def clean(value):
    value=str(value or "").strip()
    return "" if value=="-" else value

def timestamp(value,notice):
    try:
        return int(datetime.strptime(value,"%Y-%m-%d %H:%M:%S").replace(tzinfo=ZONE).timestamp())
    except (ValueError,TypeError):
        raise notice("Fecha de Zoho inválida. Usa AAAA-MM-DD HH:MM:SS.")

def parse(data,notice):
    if not data or len(data)>5*1024*1024:
        raise notice("Selecciona un CSV de hasta 5 MB.")
    try:
        reader=csv.DictReader(io.StringIO(data.decode("utf-8-sig"),newline=""))
        if not reader.fieldnames or not REQUIRED.issubset(reader.fieldnames) or len(set(reader.fieldnames))!=len(reader.fieldnames):
            raise notice("El CSV no tiene las columnas de importación requeridas.")
        result=[]
        seen=set()
        for row in reader:
            if len(result)>=500 or None in row:
                raise notice("CSV inválido o con más de 500 registros.")
            if row["Status"] not in STATUS:
                raise notice("Estado no admitido. Importa incidencias activas, resueltas o cerradas.")
            source=clean(row["Request ID"])
            aliases=[x.strip() for x in clean(row.get("Duplicate IDs")).split(";") if x.strip()]
            ids=[source]+aliases
            if any(not re.fullmatch(r"[0-9]{1,18}",x) for x in ids) or len(set(ids))!=len(ids) or seen.intersection(ids):
                raise notice("ID de origen inválido o repetido.")
            seen.update(ids)
            title=clean(row["Subject"])
            body=clean(row["Description"])
            if not title or len(title)>2000 or len(body)>150000:
                raise notice("Asunto o descripción fuera de los límites admitidos.")
            # Input is prepared plaintext, never rendered as HTML.
            created=timestamp(row["Created Date"],notice)
            updated=timestamp(row["Last Updated Time"],notice) if clean(row["Last Updated Time"]) else created
            if updated<created:updated=created
            finished=None
            if STATUS[row["Status"]] in sla_catalog.TERMINAL:
                fields=("Resolved Time","Completed Date","Resolution Time") if row["Status"]=="Resuelto" else ("Completed Date","Resolved Time","Resolution Time")
                raw=next((clean(row.get(field)) for field in fields if clean(row.get(field))),"")
                if raw:
                    finished=timestamp(raw,notice)
                    if finished<created:raise notice("La fecha de resolución es anterior a la creación.")
            result.append(dict(row=row,ids=ids,source=source,title=title,body=body or "(Sin descripción en origen)",created=created,updated=updated,finished=finished))
    except (UnicodeError,csv.Error):
        raise notice("No se pudo leer el CSV UTF-8.")
    if not result:raise notice("El archivo no contiene incidencias importables.")
    return result

def plan(db,items,notice):
    area=routing_policy.active_departments(db).get(sla_catalog.normalized_area(AREA))
    if not area:raise notice("Activa primero el departamento Redes Lista de Precios.")
    existing={}
    for row in db.rows("SELECT i.id,i.title,f.folio FROM issues i LEFT JOIN issue_folios f ON f.issue=i.id"):
        existing.setdefault(normal(row["title"]),[]).append(str(row["folio"] or row["id"]))
    ids={row["source_id"]:row["issue"] for row in db.rows("SELECT source_id,issue FROM zoho_imports")}
    projects={}
    for p in db.rows("""SELECT p.id,p.name,pc.client FROM projects p LEFT JOIN project_clients pc ON pc.project=p.id
        WHERE NOT EXISTS(SELECT 1 FROM archived_projects a WHERE a.project=p.id)
        AND NOT EXISTS(SELECT 1 FROM intake_projects a WHERE a.project=p.id)"""):
        key=p["client"] or clients.project_client(p["name"])
        if key:projects.setdefault(key,[]).append(p)
    priority_names=priorities(db)
    catalog=sla_catalog.all_records(db)
    candidates={}
    result=[]
    for item in items:
        row=item["row"]
        client_raw=clean(row["CLIENTE PERSONALIZADO"])
        client={"lyf indep":"lyf","banbien":"bienestar"}.get(normal(client_raw)) or clients.project_client(client_raw)
        if not client and not client_raw:client=clients.project_client(item["title"])
        matches=projects.get(client,[])
        project=matches[0]["id"] if len(matches)==1 else None
        group=clean(row["GRUPO"])
        group_name={"carga lista de precios":"carga de lista de precios"}.get(normal(group),normal(group))
        valid=[r for r in catalog if not r["archived"] and r["project"] in (None,project) and any(sla_catalog.normalized_area(a)==sla_catalog.normalized_area(area) for a in r["areas"]) and group_name and normal(r["name"])==group_name]
        scoped=[r for r in valid if project is not None and r["project"]==project]
        valid=scoped or valid
        kind=valid[0]["code"] if len(valid)==1 else ""
        technician=clean(row["Technician"])
        if project not in candidates:candidates[project]=routing_policy.candidates(db,project=project) if project is not None else []
        people=[p for p in candidates[project] if normal(p["name"])==normal(technician) and normal(p["area"])==normal(area)]
        assignee=people[0]["id"] if len(people)==1 else None
        pmap={"medium":"Media","normal":"Media","high":"Alta","low":"Baja","urgent":"Crítica"}
        priority=pmap.get(normal(row["Priority"]),clean(row["Priority"]))
        if priority not in priority_names:priority=default_priority(db)
        duplicates=existing.get(normal(item["title"][:200]),[])
        decision="Ya importado" if any(i in ids for i in item["ids"]) else "Revisar coincidencia" if duplicates else "Importar"
        result.append(dict(item,area=area,client=client,project=project,project_name=matches[0]["name"] if project else "Entrada general (revisar cliente)",kind=kind,group=group,technician=technician,assignee=assignee,priority=priority,state=STATUS[row["Status"]],decision=decision,duplicates=duplicates))
    return result

def apply(db,planned,uid,now,notice):
    # Same advisory lock as mail intake and administrative deletion.
    if not isinstance(db.conn,__import__("sqlite3").Connection):
        if not db.one("SELECT pg_try_advisory_xact_lock(71833421) AS acquired")["acquired"]:
            raise notice("El correo está sincronizando. Reintenta la importación.",409)
    # Re-plan inside lock so concurrent mail/import cannot silently duplicate.
    planned=plan(db,[dict(p) for p in planned],notice)
    db.run("""INSERT INTO users(rfc,name,department,role,password,first_login) VALUES(?,?,?,'Usuario',?,1)
        ON CONFLICT(rfc) DO NOTHING""","ASIT:ZOHO","Historial de Zoho","Mesa de ayuda","disabled")
    actor=db.one("SELECT id FROM users WHERE rfc=?","ASIT:ZOHO")["id"]
    count=0
    for p in planned:
        if p["decision"]!="Importar":continue
        row=p["row"]
        project=p["project"] or clients.intake_project(db,"mail",maildesk.PROJECT,"Solicitudes recibidas por correo electrónico",uid)
        iid=issue_lifecycle.create(db,project,p["title"][:200],p["body"],p["priority"],p["state"],actor,p["assignee"],p["created"])
        clients.assign_folio(db,iid,p["client"])
        if p["client"]:db.run("INSERT INTO issue_clients VALUES(?,?)",iid,p["client"])
        db.run("INSERT INTO issue_class(issue,kind,area) VALUES(?,?,?)",iid,p["kind"],p["area"])
        # Historical import does not fabricate a historical SLA or a new-ticket alert.
        db.run("DELETE FROM issue_new_notices WHERE issue=?",iid)
        db.run("UPDATE issues SET updated=? WHERE id=?",p["updated"],iid)
        name=maildesk.display_requester_name(clean(row["Requester Name"]))
        if name:db.run("INSERT INTO mail_requester_names(issue,name) VALUES(?,?)",iid,name)
        metadata={k:clean(v) for k,v in row.items() if k not in ("Description","Duplicate IDs")}
        metadata["Duplicate IDs"]=p["ids"][1:]
        metadata["Imported by"]=uid
        metadata["Imported at"]=now
        payload=json.dumps(metadata,ensure_ascii=False)
        for sid in p["ids"]:
            db.run("INSERT INTO zoho_imports(source_id,issue,primary_id,metadata) VALUES(?,?,?,?)",sid,iid,p["source"],payload)
        detail="Importación histórica de Zoho · ID "+p["source"]+"\nEstado original: "+row["Status"]+"\nTécnico original: "+(p["technician"] or "Sin asignar")+"\nGrupo original: "+(p["group"] or "Sin clasificación")+"\nCliente original: "+(clean(row["CLIENTE PERSONALIZADO"]) or "Sin cliente")+"\nFecha original: "+row["Created Date"]
        if p["ids"][1:]:detail+="\nReferencias duplicadas: "+", ".join(p["ids"][1:])
        db.run("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?)",iid,actor,detail,p["created"])
        if p["state"] in sla_catalog.TERMINAL:
            # Preserve known completion timestamps for reporting, without inventing
            # SLA start/deadline or attributing the resolution to the importer.
            if p["finished"] is not None:
                db.run("""INSERT INTO issue_sla(issue,area,kind,sla_completed_at,resolved_at,yellow_percent)
                    VALUES(?,?,?,?,?,35)""",iid,p["area"],p["kind"],p["finished"],p["finished"])
            resolver=clean(row.get("Resolution submitted by"))
            if resolver and p["project"] is not None:
                eligible=[person for person in routing_policy.candidates(db,project=p["project"])
                          if normal(person["name"])==normal(resolver) and normal(person["area"])==normal(p["area"])]
                if len(eligible)==1:
                    db.run("INSERT INTO resolutions(issue,uid) VALUES(?,?)",iid,eligible[0]["id"])
            if p["finished"] is not None:
                note="Estado histórico: "+p["state"]+" (Zoho)"
                if resolver:note+="\nResolución registrada por: "+resolver
                resolution=clean(row.get("Resolution"))
                if resolution:note+="\nRespuesta original: "+resolution
                db.run("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?)",iid,actor,note,p["finished"])
        count+=1
    return count,planned

def source(db,iid):
    row=db.one("SELECT source_id,metadata FROM zoho_imports WHERE issue=? AND source_id=primary_id",iid)
    if not row:return None
    return dict(id=row["source_id"],**json.loads(row["metadata"]))
