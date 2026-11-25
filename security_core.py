"""ASIT Security I. No credentials or verification codes are logged."""
import base64
import hashlib
import hmac
import ipaddress
import os
import re
import secrets
import struct
from cryptography.fernet import Fernet, InvalidToken
from argon2 import PasswordHasher, Type

PASSWORD_MIN = 15
PASSWORD_MAX = 256
IDLE_ADMIN = 900
IDLE_STAFF = 1800
SESSION_MAX = 28800
MFA_WINDOW = 300
HASHER = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1, type=Type.ID)
COMMON = frozenset(("password12345678", "contraseña123456", "contrasena123456",
                    "123456789012345", "1234567890123456", "qwertyuiopasdfgh",
                    "administrador123", "asitdesk12345678", "passwordpassword"))

def password_ok(value):
    return (isinstance(value,str) and PASSWORD_MIN<=len(value)<=PASSWORD_MAX
            and value.casefold().strip() not in COMMON and len(set(value))>1
            and not value.isspace())

def cipher():
    # Never fall back to a hardcoded or database-stored encryption key.
    try:
        return Fernet(os.environ["ASIT_SECURITY_KEY"].encode("ascii"))
    except (KeyError, ValueError, UnicodeError) as exc:
        raise RuntimeError("ASIT_SECURITY_KEY ausente o inválida") from exc

def seal(seed):
    return cipher().encrypt(seed.encode("ascii")).decode("ascii")

def unseal(value):
    return cipher().decrypt(value.encode("ascii")).decode("ascii")

def install(db, pg, ident):
    db.run("""CREATE TABLE IF NOT EXISTS security_sessions(
        token TEXT PRIMARY KEY REFERENCES sessions(token) ON DELETE CASCADE,
        created BIGINT NOT NULL, seen BIGINT NOT NULL, mfa INTEGER NOT NULL)""")
    db.run("""CREATE TABLE IF NOT EXISTS security_mfa_policy(
        uid INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
        enabled INTEGER NOT NULL CHECK(enabled IN (0,1)))""")
    db.run("""CREATE TABLE IF NOT EXISTS security_mfa(
        uid INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
        seed TEXT NOT NULL, last_step BIGINT NOT NULL, enrolled BIGINT NOT NULL)""")
    db.run("""CREATE TABLE IF NOT EXISTS security_recovery(
        uid INTEGER REFERENCES users(id) ON DELETE CASCADE, code_hash TEXT NOT NULL,
        PRIMARY KEY(uid,code_hash))""")
    db.run("""CREATE TABLE IF NOT EXISTS security_pending(
        token TEXT PRIMARY KEY REFERENCES sessions(token) ON DELETE CASCADE,
        uid INTEGER REFERENCES users(id) ON DELETE CASCADE, password_version TEXT NOT NULL,
        seed TEXT NOT NULL, previous_seed TEXT NOT NULL, expires BIGINT NOT NULL,
        attempts INTEGER NOT NULL DEFAULT 0)""")
    db.run("""CREATE TABLE IF NOT EXISTS security_limits(
        bucket TEXT PRIMARY KEY, total INTEGER NOT NULL, expires BIGINT NOT NULL)""")
    db.run(f"""CREATE TABLE IF NOT EXISTS security_events(
        id {ident}, uid INTEGER, stamp BIGINT NOT NULL, kind TEXT NOT NULL,
        outcome TEXT NOT NULL, source TEXT NOT NULL)""")
    db.run("CREATE INDEX IF NOT EXISTS security_events_stamp ON security_events(stamp)")
    db.run("CREATE INDEX IF NOT EXISTS security_limits_expiry ON security_limits(expires)")
    # Fail before deploying an unusable encryption configuration.
    if pg or os.getenv("ASIT_SECURITY_KEY"):
        c=cipher()
        for row in db.rows("SELECT seed FROM security_mfa"):
            try:
                c.decrypt(row["seed"].encode("ascii"))
            except InvalidToken as exc:
                raise RuntimeError("ASIT_SECURITY_KEY no corresponde a los factores existentes") from exc
    # Revocar cookies antiguas que no tienen evidencia de autenticación de la nueva versión.
    db.run("DELETE FROM sessions WHERE uid IS NOT NULL AND NOT EXISTS(SELECT 1 FROM security_sessions s WHERE s.token=sessions.token)")

def mfa_policy(db, uid):
    row=db.one("SELECT enabled FROM security_mfa_policy WHERE uid=?",uid)
    return "role" if not row else "enabled" if row["enabled"] else "disabled"

def mfa_required(db, user):
    policy=mfa_policy(db,user["id"])
    return policy=="enabled" or (policy=="role" and user["role"]=="Administrador")

def set_mfa_policy(db, uid, policy, role):
    if policy=="role":
        db.run("DELETE FROM security_mfa_policy WHERE uid=?",uid)
    else:
        db.run("""INSERT INTO security_mfa_policy(uid,enabled) VALUES(?,?)
            ON CONFLICT(uid) DO UPDATE SET enabled=excluded.enabled""",uid,int(policy=="enabled"))
    if policy=="disabled" or (policy=="role" and role!="Administrador"):
        db.run("DELETE FROM security_recovery WHERE uid=?",uid)
        db.run("DELETE FROM security_mfa WHERE uid=?",uid)
    db.run("DELETE FROM sessions WHERE uid=?",uid)
    revoke_pending(db,uid)

def revoke_pending(db, uid):
    db.run("DELETE FROM sessions WHERE token IN (SELECT token FROM security_pending WHERE uid=?)",uid)

def source(env):
    # REMOTE_ADDR is the peer. Never trust arbitrary client X-Forwarded-For.
    try:
        return str(ipaddress.ip_address(env.get("REMOTE_ADDR","")))
    except ValueError:
        return "no-disponible"

def audit(db, env, now, kind, outcome, uid=None):
    db.run("INSERT INTO security_events(uid,stamp,kind,outcome,source) VALUES(?,?,?,?,?)",
           uid,now,kind,outcome,source(env))

def consume(db, key, limit, seconds, now):
    digest=hashlib.sha256((key+":"+str(now//seconds)).encode()).hexdigest()
    db.run("DELETE FROM security_limits WHERE expires<=?",now)
    return bool(db.run("""INSERT INTO security_limits(bucket,total,expires) VALUES(?,1,?)
        ON CONFLICT(bucket) DO UPDATE SET total=security_limits.total+1
        WHERE security_limits.total<?""",digest,(now//seconds+1)*seconds,limit).rowcount)

def login_limit(db, env, rfc, now):
    # Count successful and unsuccessful requests before running the password KDF.
    return (consume(db,"login:global",300,300,now)
            and consume(db,"login:peer:"+source(env),100,300,now)
            and consume(db,"login:account:"+rfc,10,600,now))

def challenge_limit(db, env, uid, now):
    return (consume(db,"mfa:global",300,300,now)
            and consume(db,"mfa:peer:"+source(env),100,300,now)
            and consume(db,"mfa:user:"+str(uid),10,600,now))

def record_session(db, token, now, mfa):
    db.run("INSERT INTO security_sessions(token,created,seen,mfa) VALUES(?,?,?,?)",
           token,now,now,int(bool(mfa)))

def session_problem(db, session, user, now):
    if session["expires"]<=now:
        return "sesion_vencida"
    if not user or not user["active"] or user["password"]=="disabled":
        return "sesion_revocada"
    meta=db.one("SELECT * FROM security_sessions WHERE token=?",session["token"])
    if not meta or (mfa_required(db,user) and not meta["mfa"]):
        return "reautenticacion_requerida"
    idle=IDLE_ADMIN if user["role"]=="Administrador" else IDLE_STAFF
    if now-meta["created"]>=SESSION_MAX or now-meta["seen"]>=idle:
        return "sesion_vencida"
    return None

def touch(db, session, env, now):
    path=env["PATH_INFO"]
    if path.startswith("/api/presence/") or path.startswith("/api/academia/lecciones/") or path=="/notificaciones/contador":
        return
    if env["REQUEST_METHOD"]=="GET":
        if path.startswith("/api/") or env.get("HTTP_SEC_FETCH_MODE","navigate")!="navigate":
            return
    db.run("UPDATE security_sessions SET seen=? WHERE token=? AND seen<=?",
           now,session["token"],now-30)

def password_version(row):
    return hashlib.sha256((row["password"]+"\0"+row["rfc"]).encode()).hexdigest()

def begin(db, token, row, now, replace=False):
    old=db.one("SELECT seed FROM security_mfa WHERE uid=?",row["id"])
    seed=seal(base64.b32encode(secrets.token_bytes(20)).decode()) if not old or replace else ""
    previous=old["seed"] if old and replace else ""
    db.run("INSERT INTO security_pending(token,uid,password_version,seed,previous_seed,expires) VALUES(?,?,?,?,?,?)",
           token,row["id"],password_version(row),seed,previous,now+MFA_WINDOW)

def pending(db, token, now, pg, lock=False):
    p=db.one("SELECT * FROM security_pending WHERE token=?",token)
    if not p or p["expires"]<=now or p["attempts"]>=5:
        return None,None
    # Serialize all factor checks, enrollment, recovery and replacement per user.
    user=db.one("SELECT * FROM users WHERE id=?"+(" FOR UPDATE" if pg and lock else ""),p["uid"])
    if lock:
        p=db.one("SELECT * FROM security_pending WHERE token=?",token)
    if (not p or p["expires"]<=now or p["attempts"]>=5 or not user or not user["active"]
        or not mfa_required(db,user) or user["password"]=="disabled"
        or user["locked_until"]>now or not hmac.compare_digest(p["password_version"],password_version(user))):
        return None,None
    old=db.one("SELECT seed FROM security_mfa WHERE uid=?",user["id"])
    if p["seed"] and (old["seed"] if old else "")!=p["previous_seed"]:
        return None,None
    if not p["seed"] and not old:
        return None,None
    return p,user

def totp(seed, step):
    key=base64.b32decode(seed,casefold=True)
    digest=hmac.new(key,struct.pack(">Q",step),hashlib.sha1).digest()
    offset=digest[-1]&15
    return str((struct.unpack(">I",digest[offset:offset+4])[0]&0x7fffffff)%1000000).zfill(6)

def matching_step(seed, code, now, last=-1):
    if not re.fullmatch(r"[0-9]{6}",code or ""):
        return None
    for step in (now//30,now//30-1,now//30+1):
        if step>last and hmac.compare_digest(totp(seed,step),code):
            return step
    return None

def recovery_hash(code):
    normalized=(code or "").strip().lower().replace("-","").replace(" ","")
    if not re.fullmatch(r"[0-9a-f]{32}",normalized):
        return None
    return hashlib.sha256(normalized.encode("ascii")).hexdigest()

def check_factor(db, uid, code, now):
    row=db.one("SELECT * FROM security_mfa WHERE uid=?",uid)
    if not row:
        return None
    rh=recovery_hash(code)
    if rh:
        if db.run("DELETE FROM security_recovery WHERE uid=? AND code_hash=?",uid,rh).rowcount:
            return "recuperacion"
        return None
    step=matching_step(unseal(row["seed"]),code,now,row["last_step"])
    if step is not None and db.run("UPDATE security_mfa SET last_step=? WHERE uid=? AND last_step<?",step,uid,step).rowcount:
        return "totp"
    return None

def enroll(db, p, code, now):
    step=matching_step(unseal(p["seed"]),code,now)
    if step is None:
        return None
    uid=p["uid"]
    db.run("""INSERT INTO security_mfa(uid,seed,last_step,enrolled) VALUES(?,?,?,?)
        ON CONFLICT(uid) DO UPDATE SET seed=excluded.seed,last_step=excluded.last_step,enrolled=excluded.enrolled""",
        uid,p["seed"],step,now)
    db.run("DELETE FROM security_recovery WHERE uid=?",uid)
    codes=[]
    for _ in range(8):
        raw=secrets.token_hex(16)
        codes.append("-".join(raw[i:i+8] for i in range(0,32,8)))
        db.run("INSERT INTO security_recovery(uid,code_hash) VALUES(?,?)",uid,recovery_hash(raw))
    return codes
