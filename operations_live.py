"""Read-only operational activity, with ephemeral coarse-grained module presence."""
from datetime import datetime
from zoneinfo import ZoneInfo

MODULES = {
    "inicio": "Inicio", "incidencias": "Incidencias", "reportes": "Reportes BI",
    "tareas": "Tareas", "correo": "Correo operativo", "academia": "ASIT Academy",
    "proyectos": "Proyectos", "configuracion": "Configuración",
}
TZ = ZoneInfo("America/Mexico_City")
LABELS = {"online": "Disponible", "away": "Ausente", "offline": "Sin señal reciente"}
EVENTS = {
    "Creación de incidencia", "Reasignación", "Seguimiento", "Guardar borrador", "Reasignación departamental",
    "Canalización rápida", "Asignación desde chat", "Actualización de tarea personal", "Descarga",
    "Inicio de sesión", "Cierre de sesión",
}

def authorized(db, user, admin):
    # is_root alone has a legacy administrator fallback when no protected owner exists.
    return bool(admin and user["role"] == "Superusuario" and not user["first_login"])

def install(db):
    db.run("""CREATE TABLE IF NOT EXISTS operation_presence(
        session_key TEXT PRIMARY KEY REFERENCES sessions(token) ON DELETE CASCADE,
        module TEXT NOT NULL, seen BIGINT NOT NULL)""")
    db.run("CREATE INDEX IF NOT EXISTS activity_recent_operation ON activity(stamp,id)")

def observe(db, session_key, module, age, now):
    if not isinstance(module, str) or module not in MODULES or age > 90:
        return
    db.run("""INSERT INTO operation_presence(session_key,module,seen) VALUES(?,?,?)
              ON CONFLICT(session_key) DO UPDATE SET module=excluded.module,seen=excluded.seen
              WHERE operation_presence.seen<=excluded.seen""", session_key,module,now)

def module_for(route):
    route=route.split("/",2)[1] if route.startswith("/") else ""
    return {"incidencias":"incidencias","reportes":"reportes","tareas":"tareas","proyectos":"proyectos",
            "outlook":"correo","academia":"academia","usuarios":"configuracion",
            "configuraciones":"configuracion","login":"inicio","salir":"inicio"}.get(route)

def snapshot(db, now, selected):
    from incident_triage import presence
    live = presence(db, now)
    current = {}
    for row in db.rows("""SELECT s.uid,p.module,p.seen FROM operation_presence p
                 JOIN sessions s ON s.token=p.session_key
                 WHERE s.expires>? AND p.seen>=? ORDER BY p.seen DESC,s.uid,p.module""",now,now-120):
        if row["module"] in MODULES:
            current.setdefault(row["uid"], MODULES[row["module"]])
    def group(key, name):
        return dict(key=key,name=name,available=0,away=0,total=0,people=[])
    areas = {str(d["id"]):group(str(d["id"]),d["name"]) for d in
             db.rows("SELECT id,name FROM iam_departments WHERE active=1 ORDER BY name,id")}
    areas["sin-area"]=group("sin-area","Sin área activa")
    by_user = {}
    for row in db.rows("""SELECT id,name,department_id,first_login FROM users
                          WHERE active=1 AND password<>'disabled' AND role<>'Superusuario' ORDER BY name,id"""):
        g=areas.get(str(row["department_id"]),areas["sin-area"])
        state="offline" if row["first_login"] else live.get(row["id"],"offline")
        g["total"]+=1
        g["available"]+=state=="online"
        g["away"]+=state=="away"
        g["people"].append(dict(name=row["name"],state=state,label=LABELS[state],
                 module=current.get(row["id"]) if state=="online" else None,initial=bool(row["first_login"])))
        by_user[row["id"]]=(g["key"],row["name"])
    if not areas["sin-area"]["total"]:
        del areas["sin-area"]
    selected=areas.get(selected)
    recent=[]
    if selected is not None:
        filters = "u.department_id=?" if selected["key"]!="sin-area" else """NOT EXISTS(
                   SELECT 1 FROM iam_departments d WHERE d.id=u.department_id AND d.active=1)"""
        parameters=(int(selected["key"]),) if selected["key"]!="sin-area" else ()
        for a in db.rows("""SELECT a.uid,a.stamp,a.route,a.action FROM activity a JOIN users u ON u.id=a.uid
                         WHERE a.stamp>=? AND u.active=1 AND u.password<>'disabled' AND u.role<>'Superusuario' AND """+
                         filters+" ORDER BY a.stamp DESC,a.id DESC LIMIT 150",now-86400,*parameters):
            module=module_for(a["route"])
            member=by_user.get(a["uid"])
            if member and module:
                name=a["action"] if a["action"] in EVENTS else "Actividad registrada"
                recent.append(dict(person=member[1],module=MODULES[module],action=name,
                                   stamp=datetime.fromtimestamp(a["stamp"],TZ).strftime("%H:%M · %d/%m")))
                if len(recent)>=30: break
    return dict(areas=list(areas.values()),selected=selected,recent=recent,
                available=sum(g["available"] for g in areas.values()),
                total=sum(g["total"] for g in areas.values()),
                updated=datetime.fromtimestamp(now,TZ).strftime("%H:%M:%S"))
