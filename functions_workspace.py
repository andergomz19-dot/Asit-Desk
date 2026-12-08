"""Single IAM-backed function matrix. Group filters select current users, not new grants."""
import hashlib
import json
import access_policy
import iam_catalogs
import operations
import superuser

def snapshot(db):
    departments=[dict(x) for x in db.rows("SELECT id,name FROM iam_departments WHERE active=1 AND deleted=0 ORDER BY name")]
    clients=[dict(x) for x in db.rows("SELECT id,name FROM projects WHERE NOT EXISTS(SELECT 1 FROM archived_projects a WHERE a.project=projects.id) ORDER BY name")]
    roles=[r["name"] for r in db.rows("SELECT name FROM iam_roles WHERE active=1 ORDER BY name")]
    memberships={}
    for m in db.rows("SELECT uid,project FROM members ORDER BY project"):
        memberships.setdefault(m["uid"],[]).append(m["project"])
    people=[]
    role_cache={}
    dep_cache={}
    for u in db.rows("SELECT id,name,role,department,department_id,active FROM users WHERE password<>'disabled' ORDER BY name,id"):
        u=dict(u)
        protected=superuser.is_root(db,u["id"]) or u["role"]==superuser.ROLE
        dep=iam_catalogs.department_for_user(db,u["id"])
        u["department_id"]=dep["id"] if dep else None
        u["department"]=dep["name"] if dep else u["department"]
        if u["role"] not in role_cache:role_cache[u["role"]]=iam_catalogs.role_flags(db,u["role"])
        raw=role_cache[u["role"]]
        if u["department_id"] not in dep_cache:dep_cache[u["department_id"]]=iam_catalogs.department_flags(db,u["department_id"])
        restrictions={} if u["role"]=="Administrador" else dep_cache[u["department_id"]]
        overrides={k:bool(v) for k,v in operations.overrides(db,u["id"]).items() if k in access_policy.PERMISSIONS}
        u.update(protected=protected,editable=bool(u["active"] and not protected),
                 clients=memberships.get(u["id"],[]),raw=raw,restrictions=restrictions,overrides=overrides,
                 effective=iam_catalogs.effective(db,u["id"],u["role"]))
        people.append(u)
    data=dict(groups=access_policy.GROUPS,parents=access_policy.PARENTS,users=people,departments=departments,clients=clients,roles=roles)
    data["revision"]=hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest()
    return data

def save(db,form,actor,now,pg,env,notice):
    import iam
    import security_core as security
    if pg:db.one("SELECT pg_advisory_xact_lock(71833423)")
    if not superuser.is_root(db,actor):raise notice("Acceso administrativo revocado.",403)
    data=snapshot(db)
    if form.get("revision")!=data["revision"]:raise notice("La configuración cambió. Actualiza antes de guardar.",409)
    changes=form.get("changes")
    if not isinstance(changes,dict) or not changes:raise notice("No hay cambios pendientes.")
    users={str(u["id"]):u for u in data["users"]}
    total=0
    for uid,flags in changes.items():
        u=users.get(uid)
        if not u or not u["editable"]:raise notice("Usuario protegido, inactivo o no disponible.",403)
        if not isinstance(flags,dict) or not flags:raise notice("Cambios inválidos.")
        total+=len(flags)
        for key,value in flags.items():
            if key not in access_policy.PERMISSIONS or not (value=="inherit" or type(value) is bool):
                raise notice("Función o valor inválido.")
    if total>400:raise notice("Guarda un máximo de 400 cambios por operación.")
    for uid,flags in changes.items():
        iam.permissions(db,int(uid),{k:"inherit" if v=="inherit" else "1" if v else "0" for k,v in flags.items()})
        security.audit(db,env,now,"permisos_funciones","correcto",int(uid))
    env["desk.action"]="Configuración de funciones: "+str(total)+" cambios en "+str(len(changes))+" usuarios"
    return snapshot(db)
