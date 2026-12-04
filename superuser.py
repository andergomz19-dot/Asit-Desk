"""Two explicitly bound protected owners; no generated credentials."""
import os
ROLE="Superusuario"
def owner_id(db):
    row=db.one("SELECT uid FROM iam_superuser WHERE singleton=1")
    return row["uid"] if row else None
def secondary_id(db):
    row=db.one("SELECT uid FROM iam_secondary_superuser WHERE singleton=1")
    return row["uid"] if row else None

def protected_ids(db):
    return {uid for uid in (owner_id(db),secondary_id(db)) if uid is not None}

def root_role(db):
    return ROLE if owner_id(db) is not None else "Administrador"
def is_root(db,uid):
    owner=owner_id(db)
    if owner is not None and uid not in protected_ids(db):return False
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
    db.run("""CREATE TABLE IF NOT EXISTS iam_secondary_superuser(
        singleton INTEGER PRIMARY KEY CHECK(singleton=1), uid INTEGER NOT NULL UNIQUE REFERENCES users(id))""")
    rfc=os.getenv("ASIT_SUPERUSER_RFC","").strip().upper()
    current=owner_id(db)
    if current is not None:
        row=db.one("SELECT id,rfc,role,active,password FROM users WHERE id=?",current)
        if not row or row["role"]!=ROLE or not row["active"] or row["password"]=="disabled" or (rfc and row["rfc"]!=rfc):
            raise RuntimeError("Superusuario configuration conflicts with protected account")
        install_secondary(db,current)
        return
    if db.one("SELECT id FROM users WHERE role=?",ROLE) or secondary_id(db) is not None:raise RuntimeError("Unbound Superusuario")
    if not rfc:
        if os.getenv("ASIT_SECOND_SUPERUSER_NAME","").strip():raise RuntimeError("Primary Superusuario must be activated first")
        return
    row=db.one("SELECT id,role,active,password FROM users WHERE rfc=?",rfc)
    if not row or not row["active"] or row["password"]=="disabled":
        raise RuntimeError("Configured Superusuario account not found or inactive")
    db.run("INSERT INTO iam_roles(name,description,active,global_access) VALUES(?,?,1,1)",ROLE,"Única cuenta con control total protegido")
    db.run("UPDATE iam_roles SET global_access=0 WHERE name='Administrador'")
    import access_policy
    # Old Administrador was unconditional; preserve effective access. Archive
    # formerly ignored individual overrides rather than activating stale denials.
    db.run("CREATE TABLE IF NOT EXISTS iam_legacy_admin_overrides(uid INTEGER, permission TEXT, enabled INTEGER, PRIMARY KEY(uid,permission))")
    db.run("INSERT INTO iam_legacy_admin_overrides SELECT p.uid,p.permission,p.enabled FROM user_permissions p JOIN users u ON u.id=p.uid WHERE u.role='Administrador' ON CONFLICT DO NOTHING")
    db.run("DELETE FROM user_permissions WHERE uid IN (SELECT id FROM users WHERE role='Administrador')")
    for key in access_policy.LEGACY_DEFAULT_KEYS & access_policy.PERMISSIONS.keys():
        db.run("""INSERT INTO iam_role_permissions(role,module,action,allowed)
            VALUES('Administrador','operacion',?,1) ON CONFLICT(role,module,action) DO UPDATE SET allowed=1""",key)
    db.run("UPDATE users SET role=? WHERE id=?",ROLE,row["id"])
    db.run("INSERT INTO iam_superuser VALUES(1,?)",row["id"])
    db.run("DELETE FROM user_permissions WHERE uid=?",row["id"])
    import security_core as security
    for u in db.rows("SELECT id FROM users WHERE role IN ('Administrador','Superusuario')"):
        security.revoke_pending(db,u["id"])
    db.run("DELETE FROM sessions WHERE uid IN (SELECT id FROM users WHERE role IN ('Administrador','Superusuario'))")
    install_secondary(db,row["id"])

def install_secondary(db,primary):
    # Name is only used for a single initial lookup. Thereafter the account ID
    # is immutable; an environment change cannot transfer ownership.
    name=" ".join(os.getenv("ASIT_SECOND_SUPERUSER_NAME","").split()).casefold()
    bound=secondary_id(db)
    if bound is not None:
        row=db.one("SELECT id,name,role,active,password FROM users WHERE id=?",bound)
        if bound==primary or not row or row["role"]!=ROLE or not row["active"] or row["password"]=="disabled" or (name and " ".join(row["name"].split()).casefold()!=name):
            raise RuntimeError("Secondary Superusuario configuration conflicts with protected account")
    elif name:
        matches=[dict(row) for row in db.rows("SELECT id,name,role,active,password FROM users")
                 if " ".join(row["name"].split()).casefold()==name]
        if len(matches)!=1:
            raise RuntimeError("Secondary Superusuario name must identify exactly one existing account")
        row=matches[0]
        if row["id"]==primary or not row["active"] or row["password"]=="disabled" or row["role"]==ROLE:
            raise RuntimeError("Secondary Superusuario account is not eligible")
        # Remove old one-owner index only after validating the account.
        db.run("DROP INDEX IF EXISTS iam_only_one_superuser")
        db.run("INSERT INTO iam_secondary_superuser VALUES(1,?)",row["id"])
        db.run("UPDATE users SET role=? WHERE id=?",ROLE,row["id"])
        db.run("DELETE FROM user_permissions WHERE uid=?",row["id"])
        import security_core as security
        security.revoke_pending(db,row["id"])
        db.run("DELETE FROM sessions WHERE uid=?",row["id"])
        bound=row["id"]
    expected={primary} if bound is None else {primary,bound}
    actual={row["id"] for row in db.rows("SELECT id FROM users WHERE role=?",ROLE)}
    if actual!=expected:
        raise RuntimeError("Unbound Superusuario")
    if bound is None:
        db.run("CREATE UNIQUE INDEX IF NOT EXISTS iam_only_one_superuser ON users(role) WHERE role='Superusuario'")
    db.run("UPDATE iam_roles SET description=? WHERE name=?", "Cuentas autorizadas con control total protegido",ROLE)
