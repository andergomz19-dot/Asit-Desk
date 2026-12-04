"""Single protected owner; explicit activation, no generated credentials."""
import os
ROLE="Superusuario"
def owner_id(db):
    row=db.one("SELECT uid FROM iam_superuser WHERE singleton=1")
    return row["uid"] if row else None
def root_role(db):
    return ROLE if owner_id(db) is not None else "Administrador"
def is_root(db,uid):
    owner=owner_id(db)
    if owner is not None and uid!=owner:return False
    row=db.one("SELECT role,active,password FROM users WHERE id=?",uid)
    return bool(row and row["active"] and row["password"]!="disabled" and row["role"]==(ROLE if owner is not None else "Administrador"))
def owner(db):
    uid=owner_id(db)
    if uid is not None:
        if not is_root(db,uid):raise RuntimeError("Protected Superusuario account unavailable")
        return uid
    row=db.one("SELECT id FROM users WHERE role='Administrador' AND active=1 AND password<>'disabled' ORDER BY id LIMIT 1")
    if not row:raise RuntimeError("No active administrative account")
    return row["id"]
def install(db,pg):
    if pg:db.one("SELECT pg_advisory_xact_lock(71833423)")
    db.run("""CREATE TABLE IF NOT EXISTS iam_superuser(
        singleton INTEGER PRIMARY KEY CHECK(singleton=1), uid INTEGER NOT NULL UNIQUE REFERENCES users(id))""")
    db.run("CREATE UNIQUE INDEX IF NOT EXISTS iam_only_one_superuser ON users(role) WHERE role='Superusuario'")
    rfc=os.getenv("ASIT_SUPERUSER_RFC","").strip().upper()
    current=owner_id(db)
    if current is not None:
        row=db.one("SELECT id,rfc,role,active,password FROM users WHERE id=?",current)
        if not row or row["role"]!=ROLE or not row["active"] or row["password"]=="disabled" or (rfc and row["rfc"]!=rfc):
            raise RuntimeError("Superusuario configuration conflicts with protected account")
        return
    if db.one("SELECT id FROM users WHERE role=?",ROLE):raise RuntimeError("Unbound Superusuario")
    if not rfc:return
    row=db.one("SELECT id,role,active,password FROM users WHERE rfc=?",rfc)
    if not row or not row["active"] or row["password"]=="disabled":
        raise RuntimeError("Configured Superusuario account not found or inactive")
    db.run("INSERT INTO iam_roles(name,description,active,global_access) VALUES(?,?,1,1)",ROLE,"Única cuenta con control total protegido")
    db.run("UPDATE iam_roles SET global_access=0 WHERE name='Administrador'")
    import access_policy
    for key in access_policy.LEGACY_DEFAULT_KEYS:
        db.run("""INSERT INTO iam_role_permissions(role,module,action,allowed)
            VALUES('Administrador','operacion',?,1) ON CONFLICT DO NOTHING""",key)
    db.run("UPDATE users SET role=? WHERE id=?",ROLE,row["id"])
    db.run("INSERT INTO iam_superuser VALUES(1,?)",row["id"])
    db.run("DELETE FROM user_permissions WHERE uid=?",row["id"])
    import security_core as security
    for u in db.rows("SELECT id FROM users WHERE role IN ('Administrador','Superusuario')"):
        security.revoke_pending(db,u["id"])
    db.run("DELETE FROM sessions WHERE uid IN (SELECT id FROM users WHERE role IN ('Administrador','Superusuario'))")
