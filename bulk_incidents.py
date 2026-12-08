"""Administrative bulk operations, using the normal incident transition path."""
import json
import re
import secrets
import access_policy
import incident_triage
import incident_merge
import routing_policy
import sla_catalog
import closure_catalog

def selected(form,notice):
    raw=form.get("selection","")
    if not isinstance(raw,str) or len(raw)>2400:
        raise notice("Selecciona hasta 100 folios.")
    parts=[s for s in re.split(r"[\s,;]+",raw.strip()) if s]
    if not parts or len(parts)>100 or any(not re.fullmatch(r"[0-9]{1,9}",s) or int(s)==0 for s in parts):
        raise notice("Selecciona de 1 a 100 folios numéricos.")
    return list(dict.fromkeys(int(s) for s in parts))

def resolve_incomplete(db,row,body,solution,uid,now,permissions,notice):
    """Administrative resolution with incomplete documentation; do not fabricate a resolver."""
    if not permissions.get("admin_bulk",False):
        raise notice("Gestión masiva exclusiva de administradores.",403)
    access_policy.transition(permissions,row["state"],"Resuelta",notice)
    access_policy.require(permissions,"respond",notice)
    iid=row["id"]
    data=closure_catalog.directory(db,uid,row)
    client=closure_catalog.client_for_issue(row)
    active_kind=next((r for r in sla_catalog.available(db,row["project"],row["area"]) if r["code"]==row["kind"]),None)
    person=next((p for p in data["people"] if p["id"]==row["assignee"]),None)
    selected_solution=next((s for s in data["solutions"] if s["code"]==solution),None)
    missing=[]
    if not client: missing.append("cliente")
    if not data["areas"]: missing.append("departamento vigente")
    if not person: missing.append("responsable autorizado")
    if not active_kind: missing.append("clasificación vigente")
    if not selected_solution: missing.append("tipo de solución")
    if not body: missing.append("respuesta de atención")
    if not missing:
        raise notice("La incidencia tiene documentación completa; utiliza el cierre ordinario.")
    if not db.run("UPDATE issues SET state='Resuelta',updated=? WHERE id=? AND updated=? AND state NOT IN ('Resuelta','Cerrada')",
                  max(now,row["updated"]+1),iid,row["updated"]).rowcount:
        raise notice("Cambió la incidencia. Actualiza la bandeja.",409)
    sla_catalog.update(db,row,row["area"],row["kind"],"Resuelta",uid,now,notice,
                       active_kind["code"] if active_kind else "",allow_incomplete=True)
    previous=closure_catalog.existing(db,iid)
    summary="Resolución masiva administrativa · documentación incompleta\nCampos pendientes: "+", ".join(missing)
    if selected_solution:
        summary+="\nTipo de solución indicado: "+selected_solution["name"]
    if previous:
        summary+="\nRegistro de cierre anterior conservado como historial: "+json.dumps(previous,ensure_ascii=False,default=str)
        db.run("DELETE FROM issue_closure WHERE issue=?",iid)
    # No atribuir una resolución documental a un responsable sin registro completo.
    db.run("DELETE FROM resolutions WHERE issue=?",iid)
    event=db.one("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?) RETURNING id",iid,uid,summary,now)
    db.run("INSERT INTO internal_events VALUES(?)",event["id"])
    if body:
        actor=db.one("SELECT name FROM users WHERE id=?",uid)
        db.run("INSERT INTO issue_chat(issue,speaker,message,stamp) VALUES(?,?,?,?)",iid,actor["name"],body,now)
    db.run("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?)",iid,uid,("Estado: "+row["state"]+" → Resuelta\n"+body).strip(),now)
    from maildesk import queue_update
    queue_update(db,iid,row["state"],"Resuelta",body=body)
    return ", ".join(missing)

def execute(db,form,issue_query,uid,admin,permissions,states,priorities,now,notice):
    if not permissions.get("admin_bulk",False):
        raise notice("Gestión masiva exclusiva de administradores.",403)
    access_policy.require(permissions,"manage",notice)
    action=form.get("operation")
    if action not in ("assign","resolve") or form.get("confirm")!="yes":
        raise notice("Selecciona la operación y confirma su aplicación.")
    access_policy.require(permissions,"assign" if action=="assign" else "resolve",notice)
    if action=="resolve":
        access_policy.require(permissions,"respond",notice)
        body=form.get("body","").strip()
        if len(body)>4000:
            raise notice("La respuesta opcional admite hasta 4000 caracteres.")
        solution=form.get("closure_solution","")
        if solution and not any(s["code"]==solution for s in closure_catalog.directory(db,uid)["solutions"]):
            solution=""
    directory=incident_triage.directory(db,uid,True,now)
    results=[]
    selection=selected(form,notice)
    for iid in sorted(selection):
        incident_merge.writable(db,iid,notice)
    for iid in selection:
        row=db.one(issue_query+" WHERE i.id=?",iid)
        if not row or row["state"] in ("Resuelta","Cerrada"):
            results.append(dict(folio=str(iid),ok=False,message="No disponible o ya finalizada"))
            continue
        folio=row["folio"] or str(iid)
        if action=="assign" and not row["area"]:
            results.append(dict(folio=folio,ok=False,message="Pendiente de canalización"))
            continue
        if action=="assign":
            if row["assignee"] is not None:
                results.append(dict(folio=folio,ok=False,message="Conserva responsable actual"))
                continue
            candidates=routing_policy.area_people(directory,row["area"])
            choices=[p for p in candidates if p["project"]==str(row["project"])]
            if not choices:
                results.append(dict(folio=folio,ok=False,message="Sin responsables autorizados"))
                continue
            person=secrets.choice(choices)
            update=dict(campo="responsable",valor=person["id"],version=row["updated"])
        else:
            data=closure_catalog.directory(db,uid,row)
            complete=bool(body and solution and closure_catalog.client_for_issue(row) and data["areas"] and
                any(p["id"]==row["assignee"] for p in data["people"]) and
                any(r["code"]==row["kind"] for r in sla_catalog.available(db,row["project"],row["area"])))
            update=dict(campo="estatus",valor="Resuelta",version=row["updated"],body=body,closure_solution=solution)
        db.run("SAVEPOINT bulk_incident")
        try:
            pending=""
            if action=="resolve" and not complete:
                pending=resolve_incomplete(db,row,body,solution,uid,now,permissions,notice)
            else:
                incident_triage.update(db,row,update,directory,states,priorities,uid,now,notice)
        except notice as exc:
            db.run("ROLLBACK TO SAVEPOINT bulk_incident")
            db.run("RELEASE SAVEPOINT bulk_incident")
            results.append(dict(folio=folio,ok=False,message=exc.message))
        else:
            db.run("RELEASE SAVEPOINT bulk_incident")
            results.append(dict(folio=folio,ok=True,message="Asignada a "+person["name"] if action=="assign" else "Resuelta · documentación pendiente: "+pending if pending else "Resuelta"))
    return results
