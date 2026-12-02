"""Administrative bulk operations, using the normal incident transition path."""
import json
import re
import secrets
import access_policy
import incident_triage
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

def execute(db,form,issue_query,uid,admin,permissions,states,priorities,now,notice):
    if not admin or routing_policy.actor_role(db,uid)!="Administrador":
        raise notice("Gestión masiva exclusiva de administradores.",403)
    access_policy.require(permissions,"manage",notice)
    action=form.get("operation")
    if action not in ("assign","resolve") or form.get("confirm")!="yes":
        raise notice("Selecciona la operación y confirma su aplicación.")
    access_policy.require(permissions,"assign" if action=="assign" else "resolve",notice)
    if action=="resolve":
        access_policy.require(permissions,"respond",notice)
        body=form.get("body","").strip()
        if not 0<len(body)<=4000 or form.get("verified")!="yes":
            raise notice("Confirma que cada incidencia seleccionada fue atendida y documenta su solución.")
        if not any(s["code"]==form.get("closure_solution") for s in closure_catalog.directory(db,uid)["solutions"]):
            raise notice("Selecciona un tipo de solución vigente.")
    directory=incident_triage.directory(db,uid,True,now)
    results=[]
    for iid in selected(form,notice):
        row=db.one(issue_query+" WHERE i.id=?",iid)
        if not row or row["state"] in ("Resuelta","Cerrada"):
            results.append(dict(folio=str(iid),ok=False,message="No disponible o ya finalizada"))
            continue
        folio=row["folio"] or str(iid)
        if not row["area"]:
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
            if row["assignee"] is None or not row["kind"]:
                results.append(dict(folio=folio,ok=False,message="Requiere responsable y clasificación de cierre"))
                continue
            update=dict(campo="estatus",valor="Resuelta",version=row["updated"],body=body,closure_solution=form["closure_solution"])
        db.run("SAVEPOINT bulk_incident")
        try:
            incident_triage.update(db,row,update,directory,states,priorities,uid,now,notice)
        except notice as exc:
            db.run("ROLLBACK TO SAVEPOINT bulk_incident")
            db.run("RELEASE SAVEPOINT bulk_incident")
            results.append(dict(folio=folio,ok=False,message=exc.message))
        else:
            db.run("RELEASE SAVEPOINT bulk_incident")
            results.append(dict(folio=folio,ok=True,message="Asignada a "+person["name"] if action=="assign" else "Resuelta"))
    return results
