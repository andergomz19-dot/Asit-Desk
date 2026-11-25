"""Personal menu preferences: visibility only; authorization remains in the routes."""
import json

CATALOG = (
    ("inicio","Inicio","/","inicio",None),
    ("solicitudes","Mis solicitudes","/incidencias","incidencias",None),
    ("programador","Programador","/?tab=programador","calendar-days",None),
    ("reportes","Reportes","/reportes","bi","reports"),
    ("soluciones","Soluciones","/manuales","academy",None),
    ("disponibilidad","Disponibilidad de usuarios","/?tab=disponibilidad","users",None),
    ("tareas","Tareas","/?tab=tareas","tareas",None),
    ("recordatorios","Recordatorios","/?tab=recordatorios","alarm-clock",None),
    ("anuncios","Anuncios","/?tab=anuncios","megaphone",None),
    ("proyectos","Proyectos / clientes","/proyectos","folder-kanban",None),
    ("plantillas","Plantillas","/plantillas","files",None),
    ("portal","Portal público","/reportar","globe",None),
)
DEFAULT = tuple(item[0] for item in CATALOG[:5])

def install(db):
    db.run("""CREATE TABLE IF NOT EXISTS navigation_preferences(
        uid INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
        menu_order TEXT NOT NULL)""")

def available(permissions):
    return [dict(key=k,label=label,url=url,icon=icon) for k,label,url,icon,permission in CATALOG
            if permission is None or permissions.get(permission)]

def choices(db,uid,permissions):
    options=available(permissions)
    by_key={o["key"]:o for o in options}
    row=db.one("SELECT menu_order FROM navigation_preferences WHERE uid=?",uid)
    order=json.loads(row["menu_order"]) if row else DEFAULT
    return [by_key[k] for k in order if k in by_key],options

def save(db,uid,permissions,raw,reset,notice):
    if reset:
        db.run("DELETE FROM navigation_preferences WHERE uid=?",uid)
        return
    try:
        order=json.loads(raw)
    except (TypeError,ValueError):
        raise notice("Orden de menú inválido.")
    allowed={o["key"] for o in available(permissions)}
    if (not isinstance(order,list) or len(order)>len(allowed) or
        any(not isinstance(k,str) or k not in allowed for k in order) or len(set(order))!=len(order)):
        raise notice("Selecciona únicamente accesos permitidos, sin duplicados.")
    db.run("""INSERT INTO navigation_preferences(uid,menu_order) VALUES(?,?)
        ON CONFLICT(uid) DO UPDATE SET menu_order=excluded.menu_order""",uid,json.dumps(order))
