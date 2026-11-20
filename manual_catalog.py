import json
import re

VISIBLE = """(g.id IS NULL OR g.shared=1 OR EXISTS
    (SELECT 1 FROM manual_readers r WHERE r.group_id=g.id AND r.uid=?))"""
JOINS = """ FROM manuals m LEFT JOIN manual_paths p ON p.manual=m.id
    LEFT JOIN manual_groups g ON g.id=p.group_id """

def install(db,ident):
    for ddl in (f"manual_groups(id {ident},name TEXT NOT NULL, shared INTEGER NOT NULL)",
                "manual_paths(manual INTEGER PRIMARY KEY REFERENCES manuals,group_id INTEGER NOT NULL REFERENCES manual_groups,path TEXT NOT NULL,UNIQUE(group_id,path))",
                "manual_readers(group_id INTEGER REFERENCES manual_groups,uid INTEGER REFERENCES users,PRIMARY KEY(group_id,uid))"):
        db.run("CREATE TABLE IF NOT EXISTS "+ddl)

def audience(db,gid,form,staff,notice):
    mode=form.get("audience","")
    if mode not in ("all","selected"):
        raise notice("Selecciona quién puede consultar estos manuales.")
    allowed={str(u["id"]) for u in staff}
    readers={k[7:] for k in form if k.startswith("reader_")}
    if readers-allowed:
        raise notice("Selecciona usuarios del directorio.")
    db.run("UPDATE manual_groups SET shared=? WHERE id=?",int(mode=="all"),gid)
    db.run("DELETE FROM manual_readers WHERE group_id=?",gid)
    if mode=="selected":
        for uid in readers:
            db.run("INSERT INTO manual_readers VALUES(?,?)",gid,int(uid))

def paths_for(files,form,notice):
    if not files:
        raise notice("Selecciona los archivos.")
    if form.get("folder")!="1":
        if len(files)!=1:
            raise notice("Selecciona un solo archivo.")
        return [files[0][0]]
    try:
        paths=json.loads(form.get("paths",""))
    except ValueError:
        raise notice("Vuelve a seleccionar la carpeta.")
    if not isinstance(paths,list) or len(paths)!=len(files):
        raise notice("La lista de archivos no coincide con la carpeta.")
    roots=set()
    for path,(filename,_) in zip(paths,files):
        if not isinstance(path,str) or len(path)>1024 or not path.isprintable() or chr(92) in path:
            raise notice("La carpeta contiene una ruta inválida.")
        parts=path.split("/")
        if len(parts)<2 or len(parts)>40 or any(x in ("",".","..") for x in parts) or parts[-1]!=filename:
            raise notice("Revisa los nombres y la estructura de la carpeta.")
        roots.add(parts[0])
    if len(roots)!=1 or len(set(paths))!=len(paths):
        raise notice("Selecciona una sola carpeta con rutas únicas.")
    return paths

def catalog(db,uid,admin):
    rows=db.rows("SELECT m.id,m.title,m.filename,p.path,g.id AS gid,g.name,g.shared"+JOINS+
                 ("" if admin else " WHERE "+VISIBLE)+" ORDER BY m.id",*(() if admin else (uid,)))
    groups={}
    for row in rows:
        key=row["gid"] or -row["id"]
        group=groups.setdefault(key,dict(key=key,name=row["name"] or row["title"],shared=row["shared"]!=0,
                                        readers=set(),tree={"folders":{},"files":[]}))
        node=group["tree"]
        for part in (row["path"] or "").split("/")[1:-1]:
            node=node["folders"].setdefault(part,{"folders":{},"files":[]})
        node["files"].append(row)
    if admin:
        for r in db.rows("SELECT group_id,uid FROM manual_readers"):
            if r["group_id"] in groups:
                groups[r["group_id"]]["readers"].add(r["uid"])
    return list(groups.values())[::-1]
