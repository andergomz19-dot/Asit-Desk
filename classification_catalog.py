"""Catálogo administrativo. La clave estable conserva los vínculos al renombrar o archivar."""
import json
import re
from uuid import uuid4

from workflow import AREAS, TYPES

UNITS = ("minutos", "horas", "días")
ALERTS = {0: "Desactivadas", 30: "Cada 30 minutos", 60: "Cada hora", 120: "Cada 2 horas",
          240: "Cada 4 horas", 1440: "Cada 24 horas"}


def install(db):
    db.run("""CREATE TABLE IF NOT EXISTS classification_catalog (
        code TEXT PRIMARY KEY, project INTEGER REFERENCES projects, name TEXT NOT NULL,
        normalized TEXT NOT NULL, description TEXT NOT NULL DEFAULT '', priority TEXT NOT NULL DEFAULT '',
        duration INTEGER NOT NULL DEFAULT 0, unit TEXT NOT NULL DEFAULT 'minutos',
        areas TEXT NOT NULL DEFAULT '[]', people TEXT NOT NULL DEFAULT '[]',
        minutes INTEGER NOT NULL DEFAULT 0, archived INTEGER NOT NULL DEFAULT 0,
        revision INTEGER NOT NULL DEFAULT 1)""")
    db.run("""CREATE UNIQUE INDEX IF NOT EXISTS classification_project_name ON
        classification_catalog(project,normalized) WHERE archived=0""")
    for name in TYPES:
        db.run("""INSERT INTO classification_catalog(code,name,normalized) VALUES(?,?,?)
            ON CONFLICT(code) DO NOTHING""", name, name, name.casefold())


def records(db):
    result = []
    for row in db.rows("""SELECT c.*,p.name AS client FROM classification_catalog c
                          LEFT JOIN projects p ON p.id=c.project ORDER BY c.normalized,p.name"""):
        item = dict(row)
        for field in ("areas", "people"):
            item[field] = json.loads(item[field])
        result.append(item)
    return result


def options(catalog, projects, historic=()):
    historic = set(historic)
    return {c['code']: c['name'] + (' · ' + c['client'] if c['project'] in projects and c['client'] else '')
            for c in catalog if c['code'] in historic or
            (not c['archived'] and (c['project'] is None or c['project'] in projects))}


def save(db, form, projects, staff, priorities, notice):
    code = form.get('code', '')
    revision = form.get('revision', '')
    if code and not re.fullmatch(r'[1-9][0-9]{0,8}', revision):
        raise notice("Actualiza la clasificación antes de editarla.", 409)
    if form.get('action') == 'archive':
        if not code or form.get('confirm') != 'yes':
            raise notice("Confirma la eliminación de la clasificación.")
        changed = db.run("""UPDATE classification_catalog SET archived=1,revision=revision+1
                            WHERE code=? AND revision=? AND archived=0""", code, int(revision))
    else:
        project = next((p['id'] for p in projects if str(p['id']) == form.get('project')), None)
        name, description = (form.get(k, '').strip() for k in ('name', 'description'))
        priority, unit = (form.get(k) for k in ('priority', 'unit'))
        duration, minutes = form.get('duration',''), form.get('minutes','')
        import sla_catalog
        areas = [a for a in sla_catalog.area_names(db) if 'area_'+a in form]
        people = [u['id'] for u in staff if 'person_'+str(u['id']) in form]
        if (project is None or not 0 < len(name) <= 120 or not 0 < len(description) <= 4000
                or priority not in priorities or unit not in UNITS or not areas or not people
                or not re.fullmatch(r'[1-9][0-9]{0,5}', duration) or minutes not in {str(v) for v in ALERTS}):
            raise notice("Completa los ocho campos con opciones válidas.")
        values = (project, name, name.casefold(), description, priority, int(duration), unit,
                  json.dumps(areas), json.dumps(people), int(minutes))
        if code:
            if db.one("""SELECT code FROM classification_catalog WHERE project=? AND normalized=?
                         AND archived=0 AND code<>?""",project,name.casefold(),code):
                raise notice("Este cliente ya tiene una clasificación con ese nombre.",409)
            changed = db.run("""UPDATE classification_catalog SET project=?,name=?,normalized=?,description=?,
                       priority=?,duration=?,unit=?,areas=?,people=?,minutes=?,revision=revision+1
                       WHERE code=? AND revision=? AND archived=0""", *values, code, int(revision))
        else:
            changed = db.run("""INSERT INTO classification_catalog(code,project,name,normalized,description,
                       priority,duration,unit,areas,people,minutes) VALUES(?,?,?,?,?,?,?,?,?,?,?)
                       ON CONFLICT DO NOTHING""", uuid4().hex, *values)
    if not changed.rowcount:
        raise notice("La clasificación cambió o el nombre ya existe. Actualiza el catálogo.",409)
