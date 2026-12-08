"""IAM Fase 1. Conserva users, members, sessions y user_permissions."""
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
from werkzeug.security import generate_password_hash, check_password_hash
import incident_triage
import operations
import iam_catalogs
import superuser
import user_names
import routing_policy
import security_core as security
from argon2.exceptions import InvalidHashError, VerificationError

COLORS=("#2563eb","#0d9488","#7c3aed","#ea580c","#be185d","#0369a1")
ROLES={"Superusuario":"Superusuario","Administrador":"Administrador","Supervisor":"Supervisor / Coordinador","Agente":"Agente / Técnico especialista","Usuario":"Usuario"}
RFC=re.compile(r"[A-ZÑ&]{3,4}[0-9]{6}[A-Z0-9]{3}")

def hash_password(value):
    return security.HASHER.hash(value)

_dummy=None
def dummy_hash():
    global _dummy
    if _dummy is None:
        _dummy=hash_password(secrets.token_urlsafe(32))
    return _dummy

def needs_rehash(stored):
    return not stored.startswith("$argon2id$") or security.HASHER.check_needs_rehash(stored)

def verify_password(stored,value):
    if not isinstance(value,str) or len(value)>256 or not stored or stored=="disabled":
        return False
    if stored.startswith("$argon2id$"):
        try:
            return security.HASHER.verify(stored,value)
        except (VerificationError,InvalidHashError):
            return False
    if stored.startswith(("scrypt:","pbkdf2:")):
        try:
            return check_password_hash(stored,value)
        except (ValueError,TypeError):
            return False
    try:
        salt,digest=stored.split(":",1)
        candidate=hashlib.scrypt(value.encode(),salt=salt.encode(),n=2**15,r=8,p=1,maxmem=64*1024**2).hex()
        return hmac.compare_digest(candidate,digest)
    except (ValueError,TypeError):
        return False

def department(db,name):
    normal=name.casefold()
    db.run("INSERT INTO iam_departments(name,normalized,color) VALUES(?,?,?) ON CONFLICT(normalized) DO NOTHING",
           name,normal,COLORS[sum(ord(x) for x in normal)%len(COLORS)])
    return dict(db.one("SELECT * FROM iam_departments WHERE normalized=?",normal))

def sla_columns(db,pg,table):
    return {r["column_name"] for r in db.rows("SELECT column_name FROM information_schema.columns WHERE table_schema=current_schema() AND table_name=?",table)} if pg else {r["name"] for r in db.rows("PRAGMA table_info("+table+")")}

def install(db,pg,ident,roles,priorities):
    db.run(f"""CREATE TABLE IF NOT EXISTS iam_departments(
        id {ident}, name TEXT NOT NULL, normalized TEXT UNIQUE NOT NULL,
        description TEXT NOT NULL DEFAULT '', color TEXT NOT NULL DEFAULT '#2563eb',
        leader INTEGER REFERENCES users(id), active INTEGER NOT NULL DEFAULT 1)""")
    # Tombstone: se conserva la clave histórica y se evita recrear áreas borradas por las semillas.
    if "deleted" not in sla_columns(db,pg,"iam_departments"):
        db.run("ALTER TABLE iam_departments ADD COLUMN deleted INTEGER NOT NULL DEFAULT 0")
    db.run("""CREATE TABLE IF NOT EXISTS iam_department_permissions(
        department INTEGER NOT NULL REFERENCES iam_departments(id), permission TEXT NOT NULL,
        allowed INTEGER NOT NULL CHECK(allowed IN (0,1)), PRIMARY KEY(department,permission))""")
    db.run("""CREATE TABLE IF NOT EXISTS iam_department_delegations(
        source INTEGER NOT NULL REFERENCES iam_departments(id), target INTEGER NOT NULL REFERENCES iam_departments(id),
        PRIMARY KEY(source,target), CHECK(source<>target))""")
    db.run("""CREATE TABLE IF NOT EXISTS iam_priority_config(
        name TEXT PRIMARY KEY, weight INTEGER NOT NULL UNIQUE, color TEXT NOT NULL,
        sla_value INTEGER, sla_unit TEXT, active INTEGER NOT NULL DEFAULT 1,
        is_default INTEGER NOT NULL DEFAULT 0)""")
    db.run("""CREATE TABLE IF NOT EXISTS iam_roles(
        name TEXT PRIMARY KEY, description TEXT NOT NULL DEFAULT '', global_access INTEGER NOT NULL DEFAULT 0,
        active INTEGER NOT NULL DEFAULT 1)""")
    db.run("""CREATE TABLE IF NOT EXISTS iam_role_permissions(
        role TEXT REFERENCES iam_roles(name), module TEXT NOT NULL, action TEXT NOT NULL,
        allowed INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(role,module,action))""")
    cols={r["column_name"] for r in db.rows("SELECT column_name FROM information_schema.columns WHERE table_schema=current_schema() AND table_name='users'")} if pg else {r["name"] for r in db.rows("PRAGMA table_info(users)")}
    for name,definition in (("department_id","INTEGER REFERENCES iam_departments(id)"),("active","INTEGER NOT NULL DEFAULT 1"),("deactivated_at","BIGINT"),("email","TEXT NOT NULL DEFAULT ''")):
        if name not in cols:
            db.run("ALTER TABLE users ADD COLUMN "+name+" "+definition)
    for row in db.rows("SELECT id,department FROM users WHERE department_id IS NULL AND password<>'disabled' AND (role<>'Administrador' OR TRIM(department)<>'') ORDER BY id"):
        dep=department(db,row["department"].strip() or "Sin departamento")
        db.run("UPDATE users SET department_id=? WHERE id=?",dep["id"],row["id"])
    for index,name in enumerate(priorities,1):
        db.run("INSERT INTO iam_priority_config(name,weight,color,is_default) VALUES(?,?,?,?) ON CONFLICT DO NOTHING",
               name,index,("#16a34a","#ca8a04","#ea580c","#dc2626")[index-1],int(name=="Media"))
    for role in roles:
        db.run("INSERT INTO iam_roles(name,global_access) VALUES(?,?) ON CONFLICT DO NOTHING",role,int(role=="Administrador"))

def account(row):
    return "baja" if not row["active"] else "temporal" if row["first_login"] else "activo"

def project_ids(db):
    return {r["id"] for r in db.rows("SELECT id FROM projects WHERE NOT EXISTS(SELECT 1 FROM archived_projects a WHERE a.project=projects.id)")}

def can_manage_users(db,uid):
    account=db.one("SELECT role,active,password FROM users WHERE id=?",uid)
    return bool(account and account["active"] and account["password"]!="disabled" and iam_catalogs.effective(db,uid,account["role"]).get("admin_users",False))

def delegated_role(db,role):
    # Custom roles and privileged operations require review by Superusuario.
    return role in ("Usuario","Agente","Supervisor") and not any(
        value for key,value in iam_catalogs.role_flags(db,role).items() if key.startswith("admin_") or key=="audit")

def delegated_target(db,actor,row):
    if row["id"]==actor or not delegated_role(db,row["role"]) or row["role"]==superuser.ROLE:return False
    # Even dormant grants could become effective after changing department or role.
    return not any(value for key,value in operations.overrides(db,row["id"]).items() if key.startswith("admin_") or key=="audit")

def public_state(db,uid,now):
    root=superuser.is_root(db,uid)
    departments=[dict(r) for r in db.rows("SELECT id,name,color,active FROM iam_departments WHERE deleted=0 ORDER BY name")]
    projects=[dict(r) for r in db.rows("SELECT id,name FROM projects WHERE NOT EXISTS(SELECT 1 FROM archived_projects a WHERE a.project=projects.id) ORDER BY name")]
    allowed={p["id"] for p in projects}
    assigned={}
    for r in db.rows("SELECT project,uid FROM members ORDER BY project"):
        if r["project"] in allowed:
            assigned.setdefault(r["uid"],[]).append(r["project"])
    overrides={}
    for r in db.rows("SELECT uid,permission,enabled FROM user_permissions"):
        overrides.setdefault(r["uid"],{})[r["permission"]]=r["enabled"]
    presence=incident_triage.presence(db,now)
    people=[]
    for r in db.rows("""SELECT u.id,u.name,u.rfc,u.email,u.department,u.department_id,u.role,
        u.active,u.first_login,u.deactivated_at,d.name AS department_name,d.color AS department_color
        FROM users u LEFT JOIN iam_departments d ON d.id=u.department_id WHERE u.password<>'disabled'
        ORDER BY u.name,u.id"""):
        p=dict(r)
        p.update(department_tone=COLORS.index(r["department_color"]) if r["department_color"] in COLORS else 0,
            status=account(r),presence=presence.get(r["id"],"offline") if r["active"] else "offline",
            projects=assigned.get(r["id"],[]),overrides={} if superuser.is_root(db,r["id"]) else overrides.get(r["id"],{}),global_access=iam_catalogs.effective(db,r["id"],r["role"]).get("admin_global",False),protected=superuser.is_root(db,r["id"]),
            mfa_policy=security.mfa_policy(db,r["id"]),mfa_enabled=security.mfa_required(db,r),
            mfa_enrolled=bool(db.one("SELECT uid FROM security_mfa WHERE uid=?",r["id"])),
            initials="".join(w[0].upper() for w in r["name"].split()[:2]) or "U")
        p["manageable"]=root or delegated_target(db,uid,r)
        people.append(p)
    return dict(users=people,departments=departments,projects=projects,roles={k:v for k,v in iam_catalogs.active_roles(db).items() if root or delegated_role(db,k)},
        permissions=operations.PERMISSIONS,actor=uid,can_manage_permissions=root,can_manage_operational_roles=root or routing_policy.actor_role(db,uid)=="Administrador",kpis=dict(
        active=sum(p["status"]=="activo" for p in people),
        online=sum(p["active"] and p["presence"]=="online" for p in people),
        temporary=sum(p["status"]=="temporal" for p in people),
        inactive=sum(p["status"]=="baja" for p in people),
        departments=sum(d["active"] for d in departments),clients=len(projects),users=len(people),roles=db.one("SELECT COUNT(*) AS n FROM iam_roles WHERE active=1")["n"]))

def string(data,key,limit,notice,required=True):
    v=data.get(key,"")
    if not isinstance(v,str) or len(v.strip())>limit or (required and not v.strip()):
        raise notice("Revisa el campo "+key+".")
    return v.strip()

def target(db,uid,pg,notice):
    row=db.one("SELECT * FROM users WHERE id=? AND password<>'disabled'"+(" FOR UPDATE" if pg else ""),uid)
    if not row:
        raise notice("Usuario no disponible.",404)
    return row

def protect(db,row,actor,role,active,notice):
    if role==superuser.ROLE or row["role"]==superuser.ROLE:
        if row["id"] not in superuser.protected_ids(db) or row["id"]!=actor or role!=superuser.ROLE or not active:
            raise notice("Las cuentas Superusuario están protegidas, no son transferibles y no se pueden suspender.",409)
        return
    if superuser.owner_id(db) is not None:return
    if row["id"]==actor and (not active or role!="Administrador"):
        raise notice("No puedes suspender o retirar tu propio acceso administrativo.",409)
    if row["role"]=="Administrador" and row["active"] and (not active or role!="Administrador"):
        if not db.one("SELECT id FROM users WHERE role='Administrador' AND active=1 AND password<>'disabled' AND id<>?",row["id"]):
            raise notice("Debe permanecer al menos un administrador activo.",409)

def credentials(data,notice):
    mode=data.get("modo_password","temporal")
    if mode=="temporal":
        while True:
            raw=secrets.token_urlsafe(24)
            if any(c.isupper() for c in raw) and any(c.islower() for c in raw) and any(c.isdigit() for c in raw):
                return hash_password(raw),1,raw
    if mode!="manual":
        raise notice("Modo de contraseña inválido.")
    raw=data.get("password")
    if not security.password_ok(raw) or raw!=data.get("password_confirm"):
        raise notice("Usa de 15 a 256 caracteres, evita contraseñas comunes y confirma la contraseña.")
    return hash_password(raw),int(data.get("must_change_password") is True),None

def wanted_projects(db,data,notice):
    wanted=data.get("proyectos_ids")
    allowed=project_ids(db)
    if not isinstance(wanted,list) or any(type(x) is not int or x not in allowed for x in wanted):
        raise notice("Revisa los clientes asignados.")
    return set(wanted)

def profile(db,data,uid,notice):
    name=user_names.normalize(string(data,"nombre_completo",200,notice))
    rfc=string(data,"rfc",13,notice).upper()
    if not RFC.fullmatch(rfc) or db.one("SELECT id FROM users WHERE rfc=? AND id<>?",rfc,uid or 0):
        raise notice("El RFC debe ser válido y único.")
    email=string(data,"email",254,notice,False)
    if email and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",email):
        raise notice("Correo electrónico inválido.")
    role=data.get("rol")
    if not isinstance(role,str) or role not in iam_catalogs.active_roles(db) or role==superuser.ROLE:
        raise notice("Rol inválido.")
    dep=data.get("departamento_id")
    if role=="Administrador" and dep is None:
        d={"id":None,"name":""}
    elif type(dep) is not int or not (d:=db.one("SELECT id,name FROM iam_departments WHERE id=? AND active=1",dep)):
        raise notice("Selecciona un departamento activo.")
    settings=data.get("permisos",{})
    if not isinstance(settings,dict) or any(k not in operations.PERMISSIONS or v not in ("inherit","0","1") for k,v in settings.items()):
        raise notice("Permisos individuales inválidos.")
    return name,rfc,email,role,d,wanted_projects(db,data,notice),{} if role==superuser.root_role(db) else settings

def assign(db,uid,wanted):
    current={r["project"] for r in db.rows("SELECT project FROM members WHERE uid=?",uid)} & project_ids(db)
    for pid in current-wanted:
        db.run("DELETE FROM members WHERE uid=? AND project=?",uid,pid)
    for pid in wanted-current:
        db.run("INSERT INTO members(project,uid) VALUES(?,?) ON CONFLICT DO NOTHING",pid,uid)

def permissions(db,uid,settings):
    for key,value in settings.items():
        if value=="inherit":
            db.run("DELETE FROM user_permissions WHERE uid=? AND permission=?",uid,key)
        else:
            db.run("INSERT INTO user_permissions(uid,permission,enabled) VALUES(?,?,?) ON CONFLICT(uid,permission) DO UPDATE SET enabled=excluded.enabled",uid,key,int(value))

def status_change(db,row,status,actor,now,notice):
    if status not in ("activo","temporal","baja"):
        raise notice("Estatus inválido.")
    active=int(status!="baja")
    protect(db,row,actor,row["role"],active,notice)
    first=int(bool(row["first_login"]) or status=="temporal")
    db.run("UPDATE users SET active=?,deactivated_at=?,first_login=? WHERE id=?",
           active,(row["deactivated_at"] or now) if not active else None,first,row["id"])
    if not active or (first and not row["first_login"]):
        db.run("DELETE FROM sessions WHERE uid=?",row["id"])
        security.revoke_pending(db,row["id"])

def physical_delete(db,row,actor,notice):
    protect(db,row,actor,row["role"],False,notice)
    uid=row["id"]
    if db.one("SELECT id FROM issues WHERE reporter=? OR assignee=?",uid,uid) or db.one("SELECT id FROM events WHERE author=?",uid):
        return False
    # No se borra historial. Si cualquier FK histórica impide la baja física,
    # se revierten también los cambios de accesos y se ofrece suspensión.
    db.run("SAVEPOINT iam_delete")
    try:
        for table in ("sessions","members","user_permissions","profile_photos","support_presence"):
            db.run("DELETE FROM "+table+" WHERE uid=?",uid)
        db.run("DELETE FROM users WHERE id=?",uid)
    except Exception as exc:
        db.run("ROLLBACK TO SAVEPOINT iam_delete")
        db.run("RELEASE SAVEPOINT iam_delete")
        if isinstance(exc,sqlite3.IntegrityError) or getattr(exc,"pgcode",None)=="23503":
            return False
        raise
    db.run("RELEASE SAVEPOINT iam_delete")
    return True

def bulk_manage(db,env,data,actor,now,pg,notice):
    if not superuser.is_root(db,actor):
        raise notice("Gestión masiva reservada a Superusuario.",403)
    actions={"suspend":"SUSPENDER","activate":"REACTIVAR","department":"CAMBIAR","delete":"ELIMINAR"}
    action=data.get("action")
    selection=data.get("selection")
    reason=string(data,"reason",200,notice)
    if action not in actions or not isinstance(selection,list) or not 1<=len(selection)<=100:
        raise notice("Selecciona una acción y de 1 a 100 usuarios.")
    if data.get("confirmation")!=actions[action]+" "+str(len(selection)):
        raise notice("Confirma la operación y el número de usuarios.",409)
    rows=[];seen=set()
    for item in selection:
        if not isinstance(item,dict) or type(item.get("id")) is not int or item["id"] in seen:
            raise notice("Selección inválida.")
        uid=item["id"];seen.add(uid)
        row=target(db,uid,pg,notice)
        if uid==actor or uid in superuser.protected_ids(db) or row["role"]==superuser.ROLE:
            raise notice("No se modifican cuentas de control total ni tu propia cuenta en lotes.",409)
        if (item.get("rfc"),item.get("status"),item.get("role"),item.get("department_id"))!=(row["rfc"],account(row),row["role"],row["department_id"]):
            raise notice("El directorio cambió. Actualiza la selección.",409)
        rows.append(row)
    dep=None
    if action=="department":
        did=data.get("department_id")
        if type(did) is not int or not (dep:=db.one("SELECT id,name FROM iam_departments WHERE id=? AND active=1 AND deleted=0",did)):
            raise notice("Selecciona un departamento activo.")
    for row in rows:
        uid=row["id"]
        if action=="delete":
            if not physical_delete(db,row,actor,notice):
                raise notice("La cuenta #"+str(uid)+" conserva historial. No se eliminó ninguna cuenta del lote; puedes suspenderla.",409)
        elif action=="department":
            db.run("UPDATE users SET department=?,department_id=? WHERE id=?",dep["name"],dep["id"],uid)
            if row["department_id"]!=dep["id"]:
                db.run("DELETE FROM sessions WHERE uid=?",uid)
                security.revoke_pending(db,uid)
        else:
            status_change(db,row,"baja" if action=="suspend" else "activo",actor,now,notice)
        security.audit(db,env,now,"gestion_masiva_usuario: "+action+" #"+str(uid),"correcto",actor)
    env["desk.action"]="Gestión masiva: "+action+" "+str(len(rows))+" usuarios · Motivo: "+reason
    return reply(dict(ok=True,updated=len(rows)))

def reply(data,status=200):
    return status,[("Content-Type","application/json; charset=utf-8")],json.dumps(data,ensure_ascii=False).encode()

def mfa_choice(data, current, notice):
    policy=data.get("mfa_policy",current)
    if policy not in ("role","enabled","disabled"):
        raise notice("Configuración de verificación de dos pasos inválida.")
    return policy

def confirm_mfa_change(db,env,data,actor,now,pg):
    if not security.consume(db,"mfa-policy:"+str(actor),5,600,now):
        security.audit(db,env,now,"politica_mfa","limitado",actor)
        return reply({"error":"Demasiados intentos. Intenta más tarde."},429)
    account=db.one("SELECT * FROM users WHERE id=?"+(" FOR UPDATE" if pg else ""),actor)
    password=data.get("mfa_admin_password","")
    code=data.get("mfa_admin_code","")
    valid=account and superuser.is_root(db,actor) and verify_password(account["password"],password)
    if valid and security.mfa_required(db,account):
        valid=isinstance(code,str) and bool(security.check_factor(db,actor,code.strip()[:40],now))
    if not valid:
        security.audit(db,env,now,"politica_mfa","denegado",actor)
        return reply({"error":"Confirma tu contraseña y, si está habilitado, un código de verificación vigente o de recuperación."},403)
    return None

def api(db,env,path,method,data,user,now,pg,notice):
    actor=user["id"]
    root=superuser.is_root(db,actor)
    if not can_manage_users(db,actor):
        raise notice("No tienes permiso para administrar usuarios y equipos.",403)
    if not root and path in ("/api/admin/usuarios/layout-template","/api/admin/usuarios/bulk-preview","/api/admin/usuarios/bulk-commit"):
        raise notice("Importación masiva reservada a Superusuario.",403)
    if method=="GET" and path=="/api/admin/usuarios/layout-template":
        import bulk_users
        return bulk_users.layout(db,env,notice)
    if method=="GET" and path=="/api/admin/usuarios":
        return reply(public_state(db,actor,now))
    if pg:
        db.one("SELECT pg_advisory_xact_lock(71833423)")
        fresh=db.one("SELECT role,active FROM users WHERE id=?",actor)
        if not fresh or not can_manage_users(db,actor):
            raise notice("Acceso administrativo revocado.",403)
    if method=="POST" and path in ("/api/admin/usuarios/bulk-preview","/api/admin/usuarios/bulk-commit"):
        import bulk_users
        if path.endswith("bulk-preview"):
            return reply(bulk_users.preview(db,bulk_users.parse(data,notice),actor,notice))
        return bulk_users.commit(db,env,data,actor,now,notice)
    if path=="/api/admin/usuarios/gestion-masiva" and method=="POST":
        return bulk_manage(db,env,data,actor,now,pg,notice)
    if path.startswith("/api/admin/catalogos"):
        if not root and path=="/api/admin/catalogos/roles":
            if user["role"]!="Administrador":raise notice("Operación reservada a administración.",403)
            name=data.get("nombre","")
            if name not in ("Usuario","Agente","Supervisor") or not delegated_role(db,name) or method!="PUT":
                raise notice("La administración de roles privilegiados o nuevos requiere Superusuario.",403)
            flags=data.get("permisos")
            if not isinstance(flags,dict) or any(v and (key.startswith("admin_") or key in ("audit","tasks_global")) for key,v in flags.items()):
                raise notice("Los privilegios globales requieren Superusuario.",403)
        if not root and path.startswith("/api/admin/catalogos/departamentos") and method=="DELETE":
            raise notice("La eliminación de grupos requiere Superusuario.",403)
        return iam_catalogs.api(db,env,path,method,data,actor,now,notice)
    if path=="/api/admin/departamentos" and method=="POST":
        name=string(data,"nombre",100,notice)
        existing=db.one("SELECT id,deleted FROM iam_departments WHERE normalized=?",name.casefold())
        if existing and not existing["deleted"]:
            raise notice("El departamento ya existe.",409)
        if existing:
            db.run("UPDATE iam_departments SET deleted=0,active=1 WHERE id=?",existing["id"])
        dep=department(db,name)
        env["desk.action"]="Alta de departamento"
        return reply({"ok":True,"department":{k:dep[k] for k in ("id","name","color","active")}})
    if path=="/api/admin/usuarios" and method=="POST":
        name,rfc,email,role,dep,projects,settings=profile(db,data,None,notice)
        policy=mfa_choice(data,"role",notice)
        if not root and (not delegated_role(db,role) or policy!="role" or any(v!="inherit" for v in settings.values())):
            raise notice("Solo Superusuario puede conceder permisos, roles privilegiados o cambiar políticas de seguridad.",403)
        hashed,first,raw=credentials(data,notice)
        status=data.get("estatus_cuenta","activo")
        if status not in ("activo","temporal","baja"):
            raise notice("Estatus inválido.")
        first=int(first or status=="temporal")
        active=int(status!="baja")
        if policy!="role":
            denied=confirm_mfa_change(db,env,data,actor,now,pg)
            if denied:return denied
        row=db.one("""INSERT INTO users(rfc,name,department,department_id,role,password,first_login,email,active,deactivated_at)
            VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(rfc) DO NOTHING RETURNING id""",
            rfc,name,dep["name"],dep["id"],role,hashed,first,email,active,None if active else now)
        if not row:
            raise notice("El RFC ya existe.",409)
        assign(db,row["id"],projects);permissions(db,row["id"],settings)
        if policy!="role":
            security.set_mfa_policy(db,row["id"],policy,role)
            security.audit(db,env,now,"politica_mfa_"+policy+"_por_"+str(actor),"correcto",row["id"])
        env["desk.action"]="Alta de usuario #"+str(row["id"])
        return reply(dict(ok=True,id=row["id"],rfc=rfc,temp_password=raw))
    match=re.fullmatch(r"/api/admin/usuarios/([1-9][0-9]{0,8})(?:/(status|password|clientes))?",path)
    if not match:
        raise notice("Ruta de administración no disponible.",404)
    uid=int(match[1]);action=match[2];row=target(db,uid,pg,notice)
    if not root and not delegated_target(db,actor,row):
        raise notice("Cuenta protegida: requiere Superusuario.",403)
    env["desk.action"]="Administración de usuario #"+str(uid)
    if row["role"]==superuser.ROLE and ((method=="PUT" and not action) or method=="DELETE" or action in ("status","clientes") or (action=="password" and uid!=actor)):
        raise notice("La cuenta Superusuario y su RFC están protegidos.",409)
    if method=="PUT" and not action:
        name,rfc,email,role,dep,projects,settings=profile(db,data,uid,notice)
        status=data.get("estatus_cuenta",account(row))
        if status not in ("activo","temporal","baja"):
            raise notice("Estatus inválido.")
        protect(db,row,actor,role,status!="baja",notice)
        current_policy=security.mfa_policy(db,uid)
        policy=mfa_choice(data,current_policy,notice)
        policy_changed=policy!=current_policy
        if not root:
            if not delegated_role(db,role) or policy_changed or any(v!="inherit" for v in settings.values()):
                raise notice("Solo Superusuario puede modificar permisos individuales o seguridad.",403)
            settings={} # preserve existing grants and denials, never reset them
        if policy_changed:
            denied=confirm_mfa_change(db,env,data,actor,now,pg)
            if denied:return denied
        db.run("UPDATE users SET name=?,rfc=?,email=?,role=?,department=?,department_id=? WHERE id=?",
               name,rfc,email,role,dep["name"],dep["id"],uid)
        assign(db,uid,projects);permissions(db,uid,settings)
        status_change(db,row,status,actor,now,notice)
        if policy_changed:
            security.set_mfa_policy(db,uid,policy,role)
            security.audit(db,env,now,"politica_mfa_"+policy+"_por_"+str(actor),"correcto",uid)
        revoked=policy_changed or role!=row["role"] or rfc!=row["rfc"] or status=="baja" or (status=="temporal" and not row["first_login"])
        if revoked:
            db.run("DELETE FROM sessions WHERE uid=?",uid)
            security.revoke_pending(db,uid)
        return reply(dict(ok=True,relogin=revoked and uid==actor))
    if method=="PATCH" and action=="status":
        status_change(db,row,data.get("estatus_cuenta"),actor,now,notice)
        return reply(dict(ok=True,relogin=uid==actor and data.get("estatus_cuenta")=="temporal"))
    if method=="POST" and action=="password":
        hashed,first,raw=credentials(data,notice)
        # A password reset always invalidates all authenticated and pending sessions.
        revoke=True
        security.revoke_pending(db,uid)
        db.run("UPDATE users SET password=?,first_login=?,failures=0,locked_until=0 WHERE id=?",hashed,first,uid)
        if revoke:
            db.run("DELETE FROM sessions WHERE uid=?",uid)
        env["desk.action"]="Restablecimiento de contraseña #"+str(uid)
        return reply(dict(ok=True,rfc=row["rfc"],temp_password=raw,relogin=revoke and uid==actor))
    if method=="PUT" and action=="clientes":
        assign(db,uid,wanted_projects(db,data,notice))
        return reply({"ok":True})
    if method=="DELETE" and not action:
        if data.get("confirm")!=row["rfc"]:
            raise notice("Confirma el RFC exacto del usuario.",409)
        if not physical_delete(db,row,actor,notice):
            return reply({"ok":False,"suggest_soft_delete":True,"error":"El usuario conserva historial o referencias. Aplica baja lógica."},409)
        env["desk.action"]="Eliminación de usuario #"+str(uid)
        return reply({"ok":True})
    raise notice("Método no disponible.",405)
