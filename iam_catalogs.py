"""Catálogos IAM: operaciones administrativas transaccionales, sin borrar historial."""
import re
import json
import operations
import access_policy
import superuser

BUILTINS=("Superusuario","Administrador","Supervisor","Agente","Usuario")
STANDARD=("Baja","Media","Alta","Crítica")

def defaults(role):
    return access_policy.defaults(role)

def role_flags(db,role):
    result=defaults(role)
    if role==superuser.root_role(db):
        return {k:True for k in operations.PERMISSIONS}
    for r in db.rows("SELECT action,allowed FROM iam_role_permissions WHERE role=? AND module='operacion'",role):
        if r["action"] in result:
            result[r["action"]]=bool(r["allowed"])
    return result

def department_for_user(db,uid):
    row=db.one("SELECT department_id,department FROM users WHERE id=?",uid)
    if not row:return None
    if row["department_id"] is not None:
        return db.one("SELECT id,name FROM iam_departments WHERE id=?",row["department_id"])
    # Legacy accounts without a department ID retain their configured department.
    return db.one("SELECT id,name FROM iam_departments WHERE normalized=?",str(row["department"] or "").strip().casefold())

def department_flags(db,department):
    if department is None:return {}
    return {r["permission"]:bool(r["allowed"]) for r in db.rows(
        "SELECT permission,allowed FROM iam_department_permissions WHERE department=?",department)
        if r["permission"] in access_policy.PERMISSIONS}

def user_department_flags(db,uid):
    department=department_for_user(db,uid)
    return department_flags(db,department["id"] if department else None)

def combine_flags(raw,overrides,department):
    # A departmental restriction is a security ceiling, not a source of privilege.
    configured={**raw,**overrides}
    return access_policy.effective({k:bool(v) and department.get(k,True) for k,v in configured.items()})

def effective(db,uid,role):
    if superuser.is_root(db,uid):
        return {k:True for k in access_policy.PERMISSIONS}
    if role==superuser.ROLE:return {k:False for k in access_policy.PERMISSIONS}
    return combine_flags(role_flags(db,role),operations.overrides(db,uid),{} if role=="Administrador" else user_department_flags(db,uid))

def effective_many(db, users):
    """Resolve a directory's permissions in batches, with no persistent cache.
    The caller supplies (uid, role) pairs, as for effective(). Preserve legacy
    department resolution, protected owners, overrides and departmental ceilings.
    """
    requested=dict(users)
    if not requested:
        return {}
    ids=list(requested)
    owner=superuser.owner_id(db)
    protected={owner,superuser.secondary_id(db)} if owner is not None else set()
    root_role=superuser.ROLE if owner is not None else "Administrador"
    accounts={}
    overrides={}
    for start in range(0,len(ids),400):
        batch=ids[start:start+400]
        marks=",".join("?" for _ in batch)
        for row in db.rows("SELECT id,role,active,CASE WHEN password='disabled' THEN 1 ELSE 0 END AS disabled,department_id,department FROM users WHERE id IN ("+marks+")",*batch):
            accounts[row["id"]]=dict(row)
        for row in db.rows("SELECT uid,permission,enabled FROM user_permissions WHERE uid IN ("+marks+")",*batch):
            overrides.setdefault(row["uid"],{})[row["permission"]]=row["enabled"]
    roles={role:defaults(role) for role in set(requested.values())}
    if root_role in roles:
        roles[root_role]={k:True for k in operations.PERMISSIONS}
    for row in db.rows("SELECT role,action,allowed FROM iam_role_permissions WHERE module='operacion'"):
        role=row["role"]
        if role!=root_role and role in roles and row["action"] in roles[role]:
            roles[role][row["action"]]=bool(row["allowed"])
    departments=db.rows("SELECT id,normalized FROM iam_departments")
    by_id={r["id"] for r in departments}
    by_name={r["normalized"]:r["id"] for r in departments}
    ceilings={}
    for row in db.rows("SELECT department,permission,allowed FROM iam_department_permissions"):
        if row["permission"] in access_policy.PERMISSIONS:
            ceilings.setdefault(row["department"],{})[row["permission"]]=bool(row["allowed"])
    result={}
    for uid,role in requested.items():
        account=accounts.get(uid)
        if account and account["active"] and not account["disabled"] and account["role"]==root_role and (owner is None or uid in protected):
            result[uid]={k:True for k in access_policy.PERMISSIONS}
            continue
        if role==superuser.ROLE:
            result[uid]={k:False for k in access_policy.PERMISSIONS}
            continue
        department=None
        if account and role!="Administrador":
            did=account["department_id"]
            department=(did if did in by_id else None) if did is not None else by_name.get(str(account["department"] or "").strip().casefold())
        result[uid]=combine_flags(roles[role],overrides.get(uid,{}),ceilings.get(department,{}))
    return result

def active_roles(db):
    import iam
    return {r["name"]:iam.ROLES.get(r["name"],r["name"]) for r in db.rows("SELECT name FROM iam_roles WHERE active=1 AND name<>\'Superusuario\' ORDER BY name")}

def priorities(db,active=True):
    return tuple(r["name"] for r in db.rows("SELECT name FROM iam_priority_config"+(" WHERE active=1" if active else "")+" ORDER BY weight"))

def default_priority(db):
    row=db.one("SELECT name FROM iam_priority_config WHERE active=1 AND is_default=1")
    return row["name"] if row else "Media"

def state(db,uid,now):
    import iam
    directory=iam.public_state(db,uid,now)
    departments=[]
    for r in db.rows("SELECT d.*,u.name AS leader_name FROM iam_departments d LEFT JOIN users u ON u.id=d.leader WHERE d.deleted=0 ORDER BY d.name"):
        item=dict(r)
        item["members"]=db.one("SELECT COUNT(*) AS n FROM users WHERE active=1 AND password<>'disabled' AND department_id=?",r["id"])["n"]
        item["tickets"]=db.one("""SELECT COUNT(*) AS n FROM issue_class c JOIN issues i ON i.id=c.issue
             WHERE LOWER(c.area)=LOWER(?) AND i.state NOT IN ('Resuelta','Cerrada')""",r["name"])["n"]
        departments.append(item)
    roles=[]
    for r in db.rows("SELECT * FROM iam_roles ORDER BY name"):
        roles.append(dict(r,permissions=role_flags(db,r["name"]),members=db.one("SELECT COUNT(*) AS n FROM users WHERE role=? AND password<>'disabled'",r["name"])["n"],builtin=r["name"] in BUILTINS,protected=r["name"]==superuser.root_role(db)))
    return dict(directory=directory,departments=departments,roles=roles,priorities=[dict(r) for r in db.rows("SELECT * FROM iam_priority_config ORDER BY weight")],permissions=operations.PERMISSIONS,groups=access_policy.GROUPS)

def color(data,notice):
    c=data.get("color")
    if not isinstance(c,str) or not re.fullmatch(r"#[0-9a-fA-F]{6}",c):
        raise notice("Selecciona un color hexadecimal válido.")
    return c.lower()

def flag(data,key,notice,default=True):
    v=data.get(key,default)
    if type(v) is not bool:
        raise notice("Estado inválido.")
    return int(v)

def references_department(db,d):
    name=d["name"]
    # Preservar referencias documentales y SLA históricos.
    if db.one("SELECT id FROM users WHERE department_id=? OR LOWER(department)=LOWER(?)",d["id"],name):
        return True
    if db.one("SELECT issue FROM issue_class WHERE LOWER(area)=LOWER(?)",name) or db.one("SELECT issue FROM issue_sla WHERE LOWER(area)=LOWER(?)",name):
        return True
    if db.one("SELECT code FROM classification_catalog WHERE area_id=?",d["id"]) or db.one("SELECT group_id FROM academy_courses WHERE LOWER(area)=LOWER(?)",name):
        return True
    return False

def departments(db,path,method,data,notice):
    import iam
    match=re.fullmatch(r"/api/admin/catalogos/departamentos(?:/([1-9][0-9]*))?",path)
    if not match:raise notice("Ruta inválida.",404)
    ident=int(match[1]) if match[1] else None
    old=db.one("SELECT * FROM iam_departments WHERE id=? AND deleted=0",ident) if ident else None
    if ident and not old:raise notice("Departamento no disponible.",404)
    if method=="DELETE" and old:
        if data.get("confirm")!=old["name"]:
            raise notice("Confirma la eliminación del departamento por su nombre.",409)
        # No borrar FK, tickets, cursos ni SLA; dejar de ofrecer el área para nuevas asignaciones.
        db.run("UPDATE iam_departments SET active=0,deleted=1 WHERE id=?",ident)
        db.run("DELETE FROM iam_department_delegations WHERE source=? OR target=?",ident,ident)
        return
    if not ((method=="POST" and not ident) or (method=="PUT" and old)):
        raise notice("Método inválido.",405)
    name=iam.string(data,"nombre",100,notice)
    desc=iam.string(data,"descripcion",1000,notice,False)
    active=flag(data,"activo",notice);c=color(data,notice)
    leader=data.get("responsable")
    if leader is not None and (type(leader) is not int or not db.one("SELECT id FROM users WHERE id=? AND active=1 AND password<>'disabled'",leader)):
        raise notice("Selecciona un responsable activo.")
    existing=db.one("SELECT id,deleted FROM iam_departments WHERE normalized=? AND id<>?",name.casefold(),ident or 0)
    if existing and (old or not existing["deleted"]):
        raise notice("El departamento ya existe o está reservado por su historial.",409)
    if old:
        if name!=old["name"] and references_department(db,old):
            raise notice("No se cambia el nombre de un departamento referenciado. Crea el nuevo departamento y reasigna los registros.",409)
        if not active and (db.one("SELECT id FROM users WHERE department_id=? AND active=1",ident) or db.one("SELECT code FROM classification_catalog WHERE area_id=? AND archived=0",ident) or db.one("SELECT c.issue FROM issue_class c JOIN issues i ON i.id=c.issue WHERE LOWER(c.area)=LOWER(?) AND i.state NOT IN ('Resuelta','Cerrada')",old["name"])):
            raise notice("Reasigna usuarios, clasificaciones y tickets abiertos antes de desactivar.",409)
        db.run("UPDATE iam_departments SET name=?,normalized=?,description=?,color=?,leader=?,active=? WHERE id=?",name,name.casefold(),desc,c,leader,active,ident)
        if not active:db.run("DELETE FROM iam_department_delegations WHERE source=? OR target=?",ident,ident)
    elif existing:
        # Crear explícitamente el mismo nombre restaura su identidad y vínculos.
        db.run("UPDATE iam_departments SET name=?,description=?,color=?,leader=?,active=?,deleted=0 WHERE id=?",name,desc,c,leader,active,existing["id"])
    else:
        db.run("INSERT INTO iam_departments(name,normalized,description,color,leader,active) VALUES(?,?,?,?,?,?)",name,name.casefold(),desc,c,leader,active)

def priority(db,method,data,notice):
    import iam
    oldname=data.get("original","")
    if not isinstance(oldname,str):raise notice("Prioridad inválida.")
    old=db.one("SELECT * FROM iam_priority_config WHERE name=?",oldname) if oldname else None
    if oldname and not old:raise notice("Prioridad no disponible.",404)
    used=bool(old and (db.one("SELECT id FROM issues WHERE priority=?",oldname) or db.one("SELECT code FROM classification_catalog WHERE priority=?",oldname)))
    if method=="DELETE":
        if not old or oldname in STANDARD or old["is_default"] or used:
            raise notice("No se elimina una prioridad base, predeterminada o con historial.",409)
        db.run("DELETE FROM iam_priority_config WHERE name=?",oldname);return
    if not ((method=="POST" and not old) or (method=="PUT" and old)):raise notice("Método inválido.",405)
    name=iam.string(data,"nombre",60,notice)
    if old and name!=oldname and (used or oldname in STANDARD):raise notice("El nombre está protegido por el historial.",409)
    if db.one("SELECT name FROM iam_priority_config WHERE LOWER(name)=LOWER(?) AND name<>?",name,oldname):raise notice("Prioridad duplicada.",409)
    weight=data.get("peso")
    if type(weight) is not int or not 1<=weight<=10000 or db.one("SELECT name FROM iam_priority_config WHERE weight=? AND name<>?",weight,oldname):
        raise notice("El peso debe ser un entero único entre 1 y 10000.")
    active=flag(data,"activo",notice);default=flag(data,"predeterminada",notice,False)
    if default and not active or old and old["is_default"] and not default:
        raise notice("Primero selecciona otra prioridad predeterminada.",409)
    if not active and db.one("SELECT code FROM classification_catalog WHERE priority=? AND archived=0",oldname):
        raise notice("Reasigna las clasificaciones activas antes de desactivar esta prioridad.",409)
    val=data.get("sla_valor");unit=data.get("sla_unidad")
    if val is None:unit=None
    elif type(val) is not int or not 1<=val<=36500 or unit not in ("minutos","horas","días"):
        raise notice("SLA inválido.")
    c=color(data,notice)
    if default:db.run("UPDATE iam_priority_config SET is_default=0")
    if old:db.run("UPDATE iam_priority_config SET name=?,weight=?,color=?,sla_value=?,sla_unit=?,active=?,is_default=? WHERE name=?",name,weight,c,val,unit,active,default,oldname)
    else:db.run("INSERT INTO iam_priority_config(name,weight,color,sla_value,sla_unit,active,is_default) VALUES(?,?,?,?,?,?,?)",name,weight,c,val,unit,active,default)

def roles(db,method,data,notice):
    import iam
    name=iam.string(data,"nombre",60,notice)
    old=db.one("SELECT * FROM iam_roles WHERE name=?",name)
    # The exact protected role is immutable. An obsolete case-variant may only
    # be removed after all its users are reassigned, never created or edited.
    if name in (superuser.ROLE,superuser.root_role(db)) or (name.casefold()==superuser.ROLE.casefold() and method!="DELETE"):
        raise notice("El rol de control total está protegido.",409)
    used=bool(db.one("SELECT id FROM users WHERE role=?",name))
    if method=="DELETE":
        if not old or name in BUILTINS or used:raise notice("Reasigna los usuarios antes de eliminar; los roles base están protegidos.",409)
        db.run("DELETE FROM iam_role_permissions WHERE role=?",name)
        db.run("DELETE FROM iam_roles WHERE name=?",name);return
    if not ((method=="POST" and not old) or (method=="PUT" and old)):raise notice("Rol duplicado o método inválido.",409)
    if db.one("SELECT name FROM iam_roles WHERE LOWER(name)=LOWER(?) AND name<>?",name,name):raise notice("Rol duplicado.",409)
    active=flag(data,"activo",notice)
    if not active and (used or name in BUILTINS):raise notice("No se desactiva un rol base o con usuarios asociados.",409)
    flags=data.get("permisos")
    if not isinstance(flags,dict) or set(flags) not in (set(operations.PERMISSIONS),access_policy.LEGACY) or any(type(v) is not bool for v in flags.values()):
        raise notice("Matriz de permisos inválida.")
    desc=iam.string(data,"descripcion",1000,notice,False)
    if old:db.run("UPDATE iam_roles SET description=?,active=? WHERE name=?",desc,active,name)
    else:db.run("INSERT INTO iam_roles(name,description,active,global_access) VALUES(?,?,?,0)",name,desc,active)
    for k,v in flags.items():
        db.run("""INSERT INTO iam_role_permissions(role,module,action,allowed) VALUES(?,'operacion',?,?)
            ON CONFLICT(role,module,action) DO UPDATE SET allowed=excluded.allowed""",name,k,int(v))
    db.run("DELETE FROM sessions WHERE uid IN (SELECT id FROM users WHERE role=?)",name)

def matrix(db,data,notice,actor=None):
    import iam
    project=data.get("proyecto");changes=data.get("cambios")
    if type(project) is not int or project not in iam.project_ids(db) or not isinstance(changes,list) or not 0<len(changes)<=200:
        raise notice("Proyecto o lote inválido (máximo 200 cambios).")
    ids=set()
    for c in changes:
        if not isinstance(c,dict) or type(c.get("uid")) is not int or type(c.get("asignado")) is not bool or type(c.get("anterior")) is not bool or c["uid"] in ids:
            raise notice("Cambio de acceso inválido.")
        ids.add(c["uid"])
        u=iam.target(db,c["uid"],False,notice)
        if actor is not None and not superuser.is_root(db,actor) and not iam.delegated_target(db,actor,u):raise notice("Cuenta protegida: requiere Superusuario.",403)
        if superuser.is_root(db,u["id"]) or not u["active"]:raise notice("No se modifican accesos globales o cuentas suspendidas.",409)
        exists=bool(db.one("SELECT uid FROM members WHERE project=? AND uid=?",project,u["id"]))
        if exists!=c["anterior"]:raise notice("La asignación cambió. Actualiza la matriz.",409)
    for c in changes:
        if c["asignado"]:db.run("INSERT INTO members(project,uid) VALUES(?,?) ON CONFLICT DO NOTHING",project,c["uid"])
        else:db.run("DELETE FROM members WHERE project=? AND uid=?",project,c["uid"])

def api(db,env,path,method,data,actor,now,notice):
    import iam
    root="/api/admin/catalogos"
    if path==root and method=="GET":return iam.reply(state(db,actor,now))
    if path.startswith(root+"/departamentos"):departments(db,path,method,data,notice)
    elif path==root+"/prioridades":priority(db,method,data,notice)
    elif path==root+"/roles":roles(db,method,data,notice)
    elif path==root+"/asignaciones" and method=="PUT":matrix(db,data,notice,actor)
    else:raise notice("Ruta de catálogo no disponible.",404)
    if path==root+"/roles":env["desk.audit_target"]="Rol: "+str(data.get("nombre",""))[:60]
    elif path==root+"/prioridades":env["desk.audit_target"]="Prioridad: "+str(data.get("original") or data.get("nombre",""))[:60]
    elif path.startswith(root+"/departamentos"):env["desk.audit_target"]="Departamento: "+str(data.get("nombre") or data.get("confirm",""))[:100]
    elif path==root+"/asignaciones":env["desk.audit_target"]="Proyecto #"+str(data.get("proyecto",""))[:20]
    env["desk.action"]="Administración de catálogos IAM"
    return iam.reply(state(db,actor,now))
