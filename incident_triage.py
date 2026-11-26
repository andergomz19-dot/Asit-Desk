"""Presencia por sesión y actualización atómica de incidencias."""
import json
import closure_catalog
import sla_catalog
import re
from datetime import datetime, timezone

from workflow import AREAS

LABELS = {"online": "En línea", "away": "Ausente", "offline": "Desconectado"}


def install(db):
    db.run("""CREATE TABLE IF NOT EXISTS triage_presence(
        session_key TEXT REFERENCES sessions(token) ON DELETE CASCADE, tab TEXT NOT NULL,
        seen BIGINT NOT NULL, active BIGINT NOT NULL, PRIMARY KEY(session_key,tab))""")
    db.run("CREATE INDEX IF NOT EXISTS events_issue_stamp ON events(issue,stamp)")


def presence(db, now):
    rows = db.rows("""SELECT s.uid,MAX(p.seen) AS seen,MAX(p.active) AS active
                      FROM triage_presence p JOIN sessions s ON s.token=p.session_key
                      WHERE s.expires>? AND p.seen>=? GROUP BY s.uid""",now,now-600)
    return {r["uid"]: "online" if r["seen"]>=now-120 and r["active"]>=now-180 else "away" for r in rows}


def directory(db, uid, admin, now):
    scope = "" if admin else " AND p.id IN (SELECT project FROM members WHERE uid=?)"
    # El acceso global del actor no convierte a los administradores en responsables.
    rows = db.rows("""SELECT u.id,u.name,u.department,u.department_id,d.name AS configured_department,d.active AS department_active,p.id AS project FROM projects p JOIN users u
                      ON EXISTS(SELECT 1 FROM members m WHERE m.project=p.id AND m.uid=u.id)
                      LEFT JOIN iam_departments d ON d.id=u.department_id
                      WHERE u.password<>'disabled' AND u.active=1 AND u.role<>'Administrador'""" + scope + " ORDER BY u.name,u.id",
                   *(() if admin else (uid,)))
    states = presence(db,now)
    active={r["normalized"]:r["name"] for r in db.rows("SELECT normalized,name FROM iam_departments WHERE active=1")}
    actor=db.one("""SELECT u.department,u.department_id,d.name AS configured_department,d.active AS department_active
        FROM users u LEFT JOIN iam_departments d ON d.id=u.department_id WHERE u.id=?""",uid)
    own=(actor["configured_department"] if actor["department_id"] and actor["department_active"] else
         active.get(actor["department"].strip().casefold()) if not actor["department_id"] else None) if actor else None
    areas=dict(active) if admin else ({own.casefold():own} if own else {})
    by_area = {}
    for row in rows:
        department=(row["configured_department"] if row["department_active"] else None) if row["department_id"] else row["department"].strip()
        eligible_areas=[areas[department.casefold()]] if department and department.casefold() in areas else []
        for area in eligible_areas:
            by_area.setdefault(area,[]).append(dict(id=str(row["id"]),name=row["name"],
                project=str(row["project"]),presence=states.get(row["id"],"offline"),global_access=False))
    return dict(areas=sorted(areas.values()), users=by_area, labels=LABELS, admin=bool(admin), department=own)


def initial_assignment(db,form,project,directory,manage,notice):
    area,kind,assignee=(form.get(k,"") for k in ("area","kind","assignee"))
    if not all(isinstance(v,str) for v in (area,kind,assignee)):
        raise notice("Canalización inválida.")
    if (area or kind or assignee) and not manage:
        raise notice("No tienes permiso para asignar incidencias.",403)
    if area and area not in directory["areas"]:
        raise notice("Selecciona un área registrada.")
    if (kind or assignee) and not area:
        raise notice("Selecciona un área antes de canalizar.")
    eligible={u["id"]:u["name"] for u in directory["users"].get(area,[]) if u["project"]==str(project)}
    if assignee and assignee not in eligible:
        raise notice("Selecciona una persona activa del área con acceso al proyecto.")
    selected=next((r for r in sla_catalog.available(db,project,area) if r["code"]==kind),None) if kind else None
    if kind and not selected:
        raise notice("La clasificación no pertenece al área y proyecto.")
    return area,kind,int(assignee) if assignee else None,eligible.get(assignee),selected["name"] if selected else None


def response(data):
    return 200,[("Content-Type","application/json")],json.dumps(data).encode()


def update(db, issue, form, directory, states, priorities, uid, now, notice):
    field, value = form.get("campo"), form.get("valor")
    if field=="estatus":
        raise notice("Abre la incidencia para modificar su estado.",403)
    if field not in ("area","responsable","prioridad","kind") or not isinstance(value,str):
        raise notice("Campo u opción inválida.")
    iid, project = issue["id"],str(issue["project"])
    assignee,area,state,priority = issue["assignee"],issue["area"],issue["state"],issue["priority"]
    kind=issue["kind"]
    changes = []
    if field in ("kind","responsable") and not directory.get("admin",False) and area not in directory["areas"]:
        raise notice("La incidencia pertenece a otro departamento o está sin canalizar.",403)
    if field == "area":
        if value not in directory["areas"]:
            raise notice("Selecciona un área registrada.")
        if area!=value:
            changes.append(f"Área: {area or 'Sin área'} → {value}")
        area = value
        if area!=issue["area"] and kind and not any(r["code"]==kind for r in sla_catalog.available(db,issue["project"],area)):
            kind=""
            changes.append("Clasificación anterior retirada al cambiar de área.")
    if field=="kind":
        if value and not any(r["code"]==value for r in sla_catalog.available(db,issue["project"],area)):
            raise notice("Selecciona una clasificación activa de esta área.")
        if kind!=value:
            changes.append("Clasificación: "+(next((r["name"] for r in sla_catalog.available(db,issue["project"],area) if r["code"]==value),None) or "Sin clasificar"))
        kind=value
    if field in ("area","responsable"):
        eligible = {u["id"]:u["name"] for u in directory["users"].get(area,[]) if u["project"]==project}
        if field=="responsable" and (not area or (value and value not in eligible)):
            raise notice("Selecciona una persona del área con acceso al proyecto.")
        new = (int(value) if value else None) if field=="responsable" else (
            assignee if str(assignee) in eligible else None)
        if new != assignee:
            changes.append(f"Responsable: {issue['assigned'] or 'Sin asignar'} → {eligible.get(str(new),'Sin asignar')}")
        if new is not None and state=="Nueva":
            changes.append("Estado: Nueva → En atención")
            state="En atención"
        assignee = new
    if field=="prioridad":
        if value not in priorities and value!=priority:
            raise notice("Prioridad inválida.")
        if priority!=value:
            changes.append(f"Prioridad: {priority} → {value}")
        priority=value
    if form.get("version") != issue["updated"]:
        raise notice("Otra persona modificó esta incidencia. Actualiza la bandeja antes de continuar.",409)
    version=max(now,issue["updated"]+1)
    if not db.run("""UPDATE issues SET state=?,priority=?,assignee=?,updated=?
                     WHERE id=? AND updated=?""",state,priority,assignee,version,iid,issue["updated"]).rowcount:
        raise notice("Cambió la incidencia. Actualiza la bandeja.",409)
    if (area,kind)!=(issue["area"],issue["kind"]):
        db.run("""INSERT INTO issue_class(issue,kind,area) VALUES(?,?,?)
                  ON CONFLICT(issue) DO UPDATE SET area=excluded.area,kind=excluded.kind""",iid,kind,area)
    clock=sla_catalog.update(db,dict(issue,priority=priority),area,kind,state,uid,now,notice,form.get("closure_classification",""))
    if closure_catalog.needs(issue["state"],state):
        closure_catalog.save(db,issue,form,state,uid,now,notice)
    elif state!=issue["state"]:
        resolution(db,iid,uid,state)
    from maildesk import queue_update
    queue_update(db,iid,issue["state"],state,[x for x in changes if not x.startswith("Estado:")])
    if changes:
        event=db.one("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?) RETURNING id",
                     iid,uid,"\n".join(changes),now)
        db.run("INSERT INTO internal_events VALUES(?)",event["id"])
    return response(dict(version=version,area=area,responsable=str(assignee or ""),estatus=state,prioridad=priority,kind=kind,sla=sla_catalog.view_clock(clock,area,state,now),
                         **({"closure":dict(closure_catalog.existing(db,iid),classification=clock.get("classification_close",""))} if closure_catalog.needs(issue["state"],state) else {})))


def resolution(db,iid,uid,state):
    if state=="Resuelta":
        db.run("INSERT INTO resolutions VALUES(?,?) ON CONFLICT(issue) DO UPDATE SET uid=excluded.uid",iid,uid)
    elif state!="Cerrada":
        db.run("DELETE FROM resolutions WHERE issue=?",iid)


def creation_times(db,scope,args):
    rows=db.rows("""SELECT e.issue,MIN(e.stamp) AS created FROM events e
                    JOIN issues i ON i.id=e.issue JOIN projects p ON p.id=i.project"""+scope+
                 " GROUP BY e.issue",*args)
    return {r["issue"]:(datetime.fromtimestamp(r["created"],timezone.utc).isoformat(),r["created"]) for r in rows}
