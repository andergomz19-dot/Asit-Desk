"""Dedicated role, user and department permission editor."""
import hashlib
import json
import access_policy
import iam_catalogs
import operations
import superuser

def all_roles(db):
    roles=[dict(r) for r in db.rows("SELECT name,active FROM iam_roles ORDER BY name")]
    for index,role in enumerate(roles):
        role["index"]=index
        role["raw"]=iam_catalogs.role_flags(db,role["name"])
        role["effective"]=access_policy.effective(role["raw"])
        role["protected"]=role["name"]==superuser.root_role(db)
    revision=hashlib.sha256(json.dumps(roles,sort_keys=True).encode()).hexdigest()
    return dict(kind="all",roles=roles,groups=access_policy.GROUPS,revision=revision)


def state(db,kind,target,notice):
    if kind=="all":return all_roles(db)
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
        restrictions={} if role=="Administrador" else iam_catalogs.user_department_flags(db,selected["id"])
    else:
        selected=next((d for d in departments if str(d["id"])==target),None) if target else next((d for d in departments if d["active"]),None)
        if not selected:raise notice("Departamento no disponible.",404)
        role=None
        overrides=iam_catalogs.department_flags(db,selected["id"])
        targets=[d for d in departments if d["active"] and d["id"]!=selected["id"]]
        delegated=sorted(r["target"] for r in db.rows("SELECT target FROM iam_department_delegations WHERE source=?",selected["id"]))
    raw=iam_catalogs.role_flags(db,role) if role else {k:True for k in access_policy.PERMISSIONS}
    protected=role==superuser.root_role(db) or (kind=="department" and not selected["active"])
    effective=access_policy.effective(raw) if protected and kind!="department" else iam_catalogs.combine_flags(raw,overrides,restrictions)
    signature=hashlib.sha256(json.dumps([kind,selected["id"],role,raw,overrides,restrictions,targets,delegated,protected,selected.get("active"),selected.get("department"),roles],sort_keys=True).encode()).hexdigest()
    return dict(kind=kind,selected=selected,role=role,roles=roles,users=users,departments=departments,raw=raw,overrides=overrides,restrictions=restrictions,targets=targets,delegated=delegated,
                effective=effective,protected=protected,revision=signature,groups=access_policy.GROUPS,
                parents={key:[access_policy.PERMISSIONS[p] for p in parents] for key,parents in access_policy.PARENTS.items()})

def save(db,form,actor,now,pg,env,notice):
    import iam
    import security_core as security
    if pg:db.one("SELECT pg_advisory_xact_lock(71833423)")
    current=db.one("SELECT role,active FROM users WHERE id=?",actor)
    if not current or not superuser.is_root(db,actor):
        raise notice("Acceso administrativo revocado.",403)
    kind=form.get("kind","")
    data=state(db,kind,form.get("target",""),notice)
    if form.get("revision")!=data["revision"]:raise notice("Los permisos cambiaron. Abre de nuevo la matriz antes de guardar.",409)
    if kind=="all":return save_all(db,form,data,actor,now,env,notice)
    if kind=="user" and form.get("action")=="change_role":return change_role(db,form,data,actor,now,pg,env,notice)
    if data["protected"]:raise notice("El Administrador o departamento inactivo está protegido.",403)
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
        db.run("""DELETE FROM sessions WHERE uid IN (SELECT id FROM users WHERE role<>?
            AND (department_id=? OR (department_id IS NULL AND LOWER(TRIM(department))=LOWER(?))))""",superuser.root_role(db),dep,data["selected"]["name"])
        env["desk.action"]="Permisos y colaboración de departamento: "+data["selected"]["name"]
        security.audit(db,env,now,"permisos_departamento","correcto",actor)
    return data["selected"]["id"]


def save_all(db,form,data,actor,now,env,notice):
    import security_core as security
    expected={"perm_"+str(role["index"])+"_"+key for role in data["roles"] if not role["protected"] for key in access_policy.PERMISSIONS}
    submitted={k for k in form if k.startswith("perm_")}
    if submitted!=expected or any(form[k] not in ("0","1") for k in expected):
        raise notice("La matriz global está incompleta o incluye permisos protegidos.")
    changed=[]
    for role in data["roles"]:
        if role["protected"]:continue
        values={k:form["perm_"+str(role["index"])+"_"+k]=="1" for k in access_policy.PERMISSIONS}
        if values==role["raw"]:continue
        for key,value in values.items():
            db.run("""INSERT INTO iam_role_permissions(role,module,action,allowed) VALUES(?,'operacion',?,?)
                ON CONFLICT(role,module,action) DO UPDATE SET allowed=excluded.allowed""",role["name"],key,int(value))
        for row in db.rows("SELECT id FROM users WHERE role=?",role["name"]):
            security.revoke_pending(db,row["id"])
        db.run("DELETE FROM sessions WHERE uid IN (SELECT id FROM users WHERE role=?)",role["name"])
        changed.append(role["name"])
    env["desk.action"]="Matriz global de roles: "+(", ".join(changed) or "Sin cambios")
    security.audit(db,env,now,"permisos_roles_global","correcto",actor)
    return ""


def change_role(db,form,data,actor,now,pg,env,notice):
    import iam
    import security_core as security
    uid=data["selected"]["id"]
    row=iam.target(db,uid,pg,notice)
    role=form.get("new_role","")
    if row["role"]==superuser.ROLE:raise notice("Superusuario es un rol reservado a las cuentas protegidas.",409)
    if role==superuser.ROLE:
        if superuser.owner_id(db)!=actor or superuser.secondary_id(db) is not None or not row["active"]:
            raise notice("Solo el titular puede autorizar una segunda cuenta activa, una única vez.",409)
        if form.get("confirm_rfc","").strip().upper()!=row["rfc"] or form.get("confirm_superuser")!="1":
            raise notice("Confirma el RFC exacto del usuario y la autorización de control total.",409)
        account=db.one("SELECT * FROM users WHERE id=?",actor)
        if not security.consume(db,"secondary-superuser:"+str(actor),5,600,now):
            raise notice("Demasiados intentos. Intenta más tarde.",429)
        valid=iam.verify_password(account["password"],form.get("admin_password",""))
        if valid and security.mfa_required(db,account):
            valid=bool(security.check_factor(db,actor,form.get("admin_code","").strip()[:40],now))
        if not valid:raise notice("Confirma tu contraseña y código de verificación si está habilitado.",403)
        try:superuser.bind_secondary(db,uid)
        except ValueError:raise notice("La cuenta secundaria no está disponible.",409)
        env["desk.action"]="Autorización de segundo Superusuario #"+str(uid)
        security.audit(db,env,now,"segundo_superusuario","correcto",uid)
        return uid
    if role not in iam_catalogs.active_roles(db):raise notice("Selecciona un rol activo.")
    if row["role"]!=data["role"]:raise notice("El rol cambió. Actualiza la pantalla.",409)
    iam.protect(db,row,actor,role,row["active"],notice)
    if role==row["role"]:return uid
    if role!="Administrador":
        department=iam_catalogs.department_for_user(db,uid)
        if not department or not db.one("SELECT id FROM iam_departments WHERE id=? AND active=1 AND deleted=0",department["id"]):
            raise notice("Asigna un departamento activo desde Usuarios antes de cambiar este rol.")
    if form.get("overrides") not in ("reset","keep"):raise notice("Selecciona cómo tratar los permisos individuales.")
    # Role transitions across the administrative boundary require fresh credentials.
    if role=="Administrador" or row["role"]=="Administrador":
        account=db.one("SELECT * FROM users WHERE id=?",actor)
        password=form.get("admin_password","")
        code=form.get("admin_code","")
        if not security.consume(db,"role-change:"+str(actor),5,600,now):
            raise notice("Demasiados intentos. Intenta más tarde.",429)
        valid=iam.verify_password(account["password"],password)
        if valid and security.mfa_required(db,account):
            valid=bool(security.check_factor(db,actor,code.strip()[:40],now))
        if not valid:raise notice("Confirma tu contraseña y código de verificación si está habilitado.",403)
    if form["overrides"]=="reset" or (superuser.owner_id(db) is None and (role=="Administrador" or row["role"]=="Administrador")):
        db.run("DELETE FROM user_permissions WHERE uid=?",uid)
    db.run("UPDATE users SET role=? WHERE id=?",role,uid)
    db.run("DELETE FROM sessions WHERE uid=?",uid)
    security.revoke_pending(db,uid)
    env["desk.action"]="Rol de usuario #"+str(uid)+": "+row["role"]+" → "+role
    security.audit(db,env,now,"cambio_rol_usuario","correcto",uid)
    return uid
