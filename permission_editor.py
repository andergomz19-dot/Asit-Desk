"""Dedicated role, user and department permission editor."""
import hashlib
import json
import access_policy
import iam_catalogs
import operations

def state(db,kind,target,notice):
    roles=[dict(r) for r in db.rows("SELECT name,description,active FROM iam_roles ORDER BY name")]
    users=[dict(r) for r in db.rows("SELECT id,name,role,department,active FROM users WHERE password<>'disabled' ORDER BY name,id")]
    departments=[dict(r) for r in db.rows("SELECT id,name,description,active FROM iam_departments WHERE deleted=0 ORDER BY name,id")]
    if kind not in ("role","user","department"):
        raise notice("Selecciona rol, usuario o departamento.")
    restrictions={}
    targets=[]
    delegated=[]
    if kind=="role":
        selected=next((r for r in roles if r["name"]==target),None) if target else next((r for r in roles if r["name"]=="Agente"),None)
        if not selected:raise notice("Rol no disponible.",404)
        role=selected["name"]
        selected=dict(selected,id=role)
        overrides={}
    elif kind=="user":
        selected=next((r for r in users if str(r["id"])==target),None) if target else next((r for r in users if r["role"]!="Administrador"),users[0] if users else None)
        if not selected:raise notice("Usuario no disponible.",404)
        role=selected["role"]
        overrides={k:bool(v) for k,v in operations.overrides(db,selected["id"]).items() if k in access_policy.PERMISSIONS}
        restrictions=iam_catalogs.user_department_flags(db,selected["id"])
    else:
        selected=next((d for d in departments if str(d["id"])==target),None) if target else next((d for d in departments if d["active"]),None)
        if not selected:raise notice("Departamento no disponible.",404)
        role=None
        overrides=iam_catalogs.department_flags(db,selected["id"])
        targets=[d for d in departments if d["active"] and d["id"]!=selected["id"]]
        delegated=sorted(r["target"] for r in db.rows("SELECT target FROM iam_department_delegations WHERE source=?",selected["id"]))
    raw=iam_catalogs.role_flags(db,role) if role else {k:True for k in access_policy.PERMISSIONS}
    protected=role=="Administrador" or (kind=="department" and not selected["active"])
    effective=access_policy.effective(raw) if protected and kind!="department" else iam_catalogs.combine_flags(raw,overrides,restrictions)
    signature=hashlib.sha256(json.dumps([kind,selected["id"],role,raw,overrides,restrictions,targets,delegated,protected],sort_keys=True).encode()).hexdigest()
    return dict(kind=kind,selected=selected,role=role,roles=roles,users=users,departments=departments,raw=raw,overrides=overrides,restrictions=restrictions,targets=targets,delegated=delegated,
                effective=effective,protected=protected,revision=signature,groups=access_policy.GROUPS,
                parents={key:[access_policy.PERMISSIONS[p] for p in parents] for key,parents in access_policy.PARENTS.items()})

def save(db,form,actor,now,pg,env,notice):
    import iam
    import security_core as security
    if pg:db.one("SELECT pg_advisory_xact_lock(71833423)")
    current=db.one("SELECT role,active FROM users WHERE id=?",actor)
    if not current or not current["active"] or current["role"]!="Administrador":
        raise notice("Acceso administrativo revocado.",403)
    kind=form.get("kind","")
    data=state(db,kind,form.get("target",""),notice)
    if data["protected"]:raise notice("El Administrador o departamento inactivo está protegido.",403)
    if form.get("revision")!=data["revision"]:raise notice("Los permisos cambiaron. Abre de nuevo la matriz antes de guardar.",409)
    settings={key:form.get("perm_"+key) for key in access_policy.PERMISSIONS}
    valid=("0","1") if kind=="role" else ("inherit","0","1")
    if any(v not in valid for v in settings.values()):raise notice("Matriz de permisos incompleta o inválida.")
    if kind=="role":
        role=data["selected"]["name"]
        for key,value in settings.items():
            db.run("""INSERT INTO iam_role_permissions(role,module,action,allowed) VALUES(?,'operacion',?,?)
                ON CONFLICT(role,module,action) DO UPDATE SET allowed=excluded.allowed""",role,key,int(value))
        db.run("DELETE FROM sessions WHERE uid IN (SELECT id FROM users WHERE role=?)",role)
        env["desk.action"]="Permisos de rol: "+role
        security.audit(db,env,now,"permisos_rol","correcto",actor)
    elif kind=="user":
        uid=data["selected"]["id"]
        iam.permissions(db,uid,settings)
        env["desk.action"]="Permisos de usuario #"+str(uid)
        security.audit(db,env,now,"permisos_usuario","correcto",uid)
    else:
        dep=data["selected"]["id"]
        targets={"area_"+str(d["id"]):d["id"] for d in data["targets"]}
        submitted={k for k in form if k.startswith("area_")}
        if submitted!=set(targets) or any(form.get(k) not in ("0","1") for k in targets):
            raise notice("La matriz de colaboración cambió. Actualiza antes de guardar.",409)
        for key,value in settings.items():
            if value=="inherit":
                db.run("DELETE FROM iam_department_permissions WHERE department=? AND permission=?",dep,key)
            else:
                db.run("""INSERT INTO iam_department_permissions(department,permission,allowed) VALUES(?,?,?)
                    ON CONFLICT(department,permission) DO UPDATE SET allowed=excluded.allowed""",dep,key,int(value))
        db.run("DELETE FROM iam_department_delegations WHERE source=?",dep)
        for key,target in targets.items():
            if form[key]=="1":db.run("INSERT INTO iam_department_delegations(source,target) VALUES(?,?)",dep,target)
        db.run("""DELETE FROM sessions WHERE uid IN (SELECT id FROM users WHERE role<>'Administrador'
            AND (department_id=? OR (department_id IS NULL AND LOWER(TRIM(department))=LOWER(?))))""",dep,data["selected"]["name"])
        env["desk.action"]="Permisos y colaboración de departamento: "+data["selected"]["name"]
        security.audit(db,env,now,"permisos_departamento","correcto",actor)
    return data["selected"]["id"]
