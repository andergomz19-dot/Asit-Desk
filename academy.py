"""Academy: lecciones existentes, autorización por manual y progreso individual."""
from pathlib import PurePosixPath
import re
import manual_catalog

def install(db):
    db.run("""CREATE TABLE IF NOT EXISTS academy_courses(
        group_id INTEGER PRIMARY KEY REFERENCES manual_groups(id),
        area TEXT NOT NULL, minutes INTEGER NOT NULL, mandatory INTEGER NOT NULL DEFAULT 0)""")
    db.run("""CREATE TABLE IF NOT EXISTS progreso_capacitacion(
        uid INTEGER NOT NULL REFERENCES users(id), lesson INTEGER NOT NULL REFERENCES manuals(id),
        completed INTEGER NOT NULL DEFAULT 0, seconds_seen INTEGER NOT NULL DEFAULT 0,
        study_seconds INTEGER NOT NULL DEFAULT 0, updated BIGINT NOT NULL,
        completed_at BIGINT, PRIMARY KEY(uid,lesson))""")
    db.run("CREATE INDEX IF NOT EXISTS academy_progress_lesson ON progreso_capacitacion(lesson)")

def areas(db):
    return [r["name"] for r in db.rows("SELECT name FROM iam_departments WHERE active=1 ORDER BY name")]

def metadata(db,gid,form,notice):
    area=form.get("academy_area","").strip() or "Operación general"
    if area!="Operación general" and area not in areas(db):
        raise notice("Selecciona un área disponible.")
    minutes=form.get("academy_minutes","")
    if not re.fullmatch(r"[0-9]{1,4}",minutes or "10") or not 1<=int(minutes or 10)<=1440:
        raise notice("Duración estimada de 1 a 1440 minutos.")
    db.run("""INSERT INTO academy_courses(group_id,area,minutes,mandatory) VALUES(?,?,?,?)
        ON CONFLICT(group_id) DO UPDATE SET area=excluded.area,minutes=excluded.minutes,mandatory=excluded.mandatory""",
        gid,area,int(minutes or 10),int(form.get("academy_mandatory")=="1"))

def natural(s):
    return tuple((1,int(x)) if x.isdigit() else (0,x.casefold()) for x in re.split(r"(\d+)",s))

def catalog(db,uid,admin):
    rows=db.rows("""SELECT m.id,m.title,m.filename,p.path,g.id AS gid,g.name,g.shared,
        a.area,a.minutes,a.mandatory,COALESCE(v.completed,0) AS completed,
        COALESCE(v.seconds_seen,0) AS seconds_seen,COALESCE(v.study_seconds,0) AS study_seconds,v.updated
        FROM manuals m LEFT JOIN manual_paths p ON p.manual=m.id
        LEFT JOIN manual_groups g ON g.id=p.group_id LEFT JOIN academy_courses a ON a.group_id=g.id
        LEFT JOIN progreso_capacitacion v ON v.lesson=m.id AND v.uid=?"""+
        ("" if admin else " WHERE "+manual_catalog.VISIBLE),*((uid,) if admin else (uid,uid)))
    groups={}
    for r in rows:
        key=r["gid"] or -r["id"]
        course=groups.setdefault(key,dict(id=key,title=r["name"] or r["title"],area=r["area"] or "Operación general",
            minutes=r["minutes"],mandatory=bool(r["mandatory"]),lessons=[],readers=[],shared=r["shared"]!=0))
        path=PurePosixPath(r["path"] or r["filename"])
        module=" / ".join(path.parts[1:-1]) or "Módulo principal"
        suffix=path.suffix.lower()
        course["lessons"].append(dict(id=r["id"],title=r["title"] if len(path.parts)==1 else path.stem,
            module=module,path=str(path),format="video" if suffix in (".mp4",".webm") else "pdf" if suffix==".pdf" else "office",
            completed=bool(r["completed"]),seconds_seen=r["seconds_seen"],study_seconds=r["study_seconds"],updated=r["updated"]))
    if admin:
        for r in db.rows("SELECT group_id,uid FROM manual_readers"):
            if r["group_id"] in groups:
                groups[r["group_id"]]["readers"].append(r["uid"])
    for c in groups.values():
        c["lessons"].sort(key=lambda x:natural(x["path"]))
        c["total"]=len(c["lessons"]);c["done"]=sum(l["completed"] for l in c["lessons"])
        c["percent"]=round(100*c["done"]/c["total"])
        c["started"]=any(l["updated"] is not None for l in c["lessons"])
        c["formats"]=sorted({l["format"] for l in c["lessons"]})
    courses=sorted(groups.values(),key=lambda c:(not c["mandatory"],natural(c["title"])))
    lessons=[l for c in courses for l in c["lessons"]]
    latest=max((l for l in lessons if l["updated"] is not None and not l["completed"]),key=lambda l:l["updated"],default=None)
    if latest is None:
        recent=max((c for c in courses if c["started"] and c["done"]<c["total"]),key=lambda c:max(l["updated"] or 0 for l in c["lessons"]),default=None)
        if recent:
            latest=next((l for l in recent["lessons"] if not l["completed"]),None)
    summary=dict(percent=round(100*sum(l["completed"] for l in lessons)/len(lessons)) if lessons else 0,
        completed=sum(c["done"]==c["total"] for c in courses),
        started=sum(c["started"] and c["done"]<c["total"] for c in courses),
        minutes=round(sum(l["study_seconds"] for l in lessons)/60),resume=latest["id"] if latest else None)
    return dict(courses=courses,summary=summary)

def progress(db,uid,admin,mid,data,now,notice,pg):
    if not db.one("SELECT m.id"+manual_catalog.JOINS+"WHERE m.id=?"+("" if admin else " AND "+manual_catalog.VISIBLE),*((mid,) if admin else (mid,uid))):
        raise notice("Lección no disponible.",404)
    if pg:
        db.one("SELECT pg_advisory_xact_lock(71833425,?)",uid)
    seconds=data.get("seconds_seen",0);study=data.get("study_seconds",0);done=data.get("completed",False)
    if type(seconds) is not int or not 0<=seconds<=86400 or type(study) is not int or not 0<=study<=30 or type(done) is not bool:
        raise notice("Progreso inválido.")
    old=db.one("SELECT * FROM progreso_capacitacion WHERE uid=? AND lesson=?",uid,mid)
    # Acotar el tiempo reportado al transcurrido en servidor; no equivale a una certificación.
    increment=min(study,max(0,now-old["updated"])) if old else 0
    completed=int(done or bool(old and old["completed"]))
    seen=seconds if "seconds_seen" in data else (old["seconds_seen"] if old else 0)
    total=(old["study_seconds"] if old else 0)+increment
    completed_at=(old["completed_at"] if old else None) or (now if completed else None)
    db.run("""INSERT INTO progreso_capacitacion(uid,lesson,completed,seconds_seen,study_seconds,updated,completed_at)
        VALUES(?,?,?,?,?,?,?) ON CONFLICT(uid,lesson) DO UPDATE SET completed=excluded.completed,
        seconds_seen=excluded.seconds_seen,study_seconds=excluded.study_seconds,updated=excluded.updated,completed_at=excluded.completed_at""",
        uid,mid,completed,seen,total,now,completed_at)
    return catalog(db,uid,admin)

def compliance(db):
    return [dict(r) for r in db.rows("""SELECT u.name,u.department,g.name AS course,COUNT(m.id) AS lessons,
        SUM(CASE WHEN v.completed=1 THEN 1 ELSE 0 END) AS completed
        FROM academy_courses a JOIN manual_groups g ON g.id=a.group_id
        JOIN manual_paths p ON p.group_id=g.id JOIN manuals m ON m.id=p.manual
        JOIN users u ON LOWER(u.department)=LOWER(a.area) AND u.active=1 AND u.password<>'disabled'
        LEFT JOIN progreso_capacitacion v ON v.uid=u.id AND v.lesson=m.id
        WHERE a.mandatory=1 AND (u.role IN ('Administrador','Superusuario') OR g.shared=1 OR EXISTS(
          SELECT 1 FROM manual_readers r WHERE r.group_id=g.id AND r.uid=u.id))
        GROUP BY u.id,u.name,u.department,g.id,g.name ORDER BY u.department,u.name,g.name""")]
