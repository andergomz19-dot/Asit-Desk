"""ASIT DESK · portal WSGI para PostgreSQL y SQLite local."""
import hashlib
import hmac
import incident_triage as triage
import issue_lifecycle
import incident_merge
import superuser
import zoho_import
import routing_policy
import access_policy
import help_center
import permission_editor
import functions_workspace
import guided_tour
import classification_catalog
import classification_workspace
import closure_catalog
import iam
import user_names
import navigation
import security_core as security
import iam_catalogs
import sla_catalog
import manual_catalog
import academy
import bi
import bi_dashboard
import personal_tasks
import personal_performance
import manuals
import operations
import notifications
import avatars
import chat_emojis
import json
import workflow
import outlook
from clients import CLIENTS, project_client, assign_folio, install_folios
import maildesk
import portal_chat
import mimetypes
import os
import re
import secrets
import sqlite3
import sys
import time
from datetime import datetime
from http import HTTPStatus
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import parse_qs, quote, urlencode

from python_multipart import parse_form
from zoneinfo import ZoneInfo

from jinja2 import Environment, FileSystemLoader, select_autoescape

ROOT = Path(__file__).resolve().parent
views = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=select_autoescape())
views.filters["fecha"] = lambda ts: datetime.fromtimestamp(ts, ZoneInfo("America/Mexico_City")).strftime("%d/%m/%Y %H:%M")
views.globals.update(clients=CLIENTS, project_client=project_client)
views.globals["emoji_packs"] = chat_emojis.PACKS
views.filters["chat_emojis"] = chat_emojis.render
STATES = ("Nueva", "En atención", "En espera", "Escalada", "Resuelta", "Cerrada")
PRIORITIES = ("Baja", "Media", "Alta", "Crítica")
ROLES = ("Administrador", "Supervisor", "Agente", "Usuario")
RFC = re.compile(r"[A-ZÑ&]{3,4}[0-9]{6}[A-Z0-9]{3}")
PG = bool(os.getenv("DATABASE_URL"))


class DB:
    def __init__(self):
        if PG:
            import psycopg2
            from psycopg2.extras import RealDictCursor
            self.conn = psycopg2.connect(os.environ["DATABASE_URL"], cursor_factory=RealDictCursor, connect_timeout=5)
        else:
            if os.getenv("RAILWAY_ENVIRONMENT_ID"):
                raise RuntimeError("Se requiere DATABASE_URL en Railway")
            self.conn = sqlite3.connect(os.getenv("SQLITE_PATH", "desk.sqlite"))
            self.conn.row_factory = sqlite3.Row
            self.conn.execute("PRAGMA foreign_keys=ON")

    def run(self, sql, *args):
        cursor = self.conn.cursor()
        cursor.execute(sql.replace("?", "%s") if PG else sql, args)
        return cursor

    def one(self, sql, *args):
        return self.run(sql, *args).fetchone()

    def rows(self, sql, *args):
        return self.run(sql, *args).fetchall()


def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    key = hashlib.scrypt(password.encode(), salt=salt.encode(), n=2**15, r=8, p=1, maxmem=64*1024**2)
    return salt + ":" + key.hex()


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


_RE_MAILTO_DUP = re.compile(r"<mailto:[^>]+>", re.IGNORECASE)
_RE_CID_LINE = re.compile(r"(?m)^\s*(?:\[cid:[^\]]+\]\s*)+\s*$\n?", re.IGNORECASE)
_RE_CID_TOKEN = re.compile(r"[ \t]*\[cid:[^\]]+\][ \t]*", re.IGNORECASE)
_RE_OUTLOOK_WARN = re.compile(
    r"(?im)^\s*(?:No suele recibir correo electr[oó]nico de\b[^\r\n]*|You don'?t often get email from\b[^\r\n]*)\s*$\n?"
)
_RE_HR_LINE = re.compile(r"(?m)^\s*_{5,}\s*$\n?")
_RE_QUOTED_SPLIT = re.compile(
    r"(?:\r?\n){1,}(?=(?:De|From)\s*:\s*[^\r\n]+\r?\n(?:Enviado(?:\s+el)?|Sent|Fecha|Date)\s*:|El\s+(?:lun|mar|mi[eé]|jue|vie|s[aá]b|dom)[^\r\n]+escribi[oó]\s*:|On\s+[^\r\n]+wrote\s*:)",
    re.IGNORECASE,
)
_RE_CC_HEADER = re.compile(r"(?im)^CC\s*:\s*(.+)$")
_RE_NAME_EMAIL = re.compile(r"^\s*\"?([^<\(\"]+?)\"?\s*[<\(]([^<>\(\)\s]+@[^<>\(\)\s]+)[>\)]\s*$")
_RE_PLAIN_EMAIL = re.compile(r"^\s*[<\(]?([^<>\(\)\s]+@[^<>\(\)\s]+)[>\)]?\s*$")
_RE_THREAD_MARKER = re.compile(
    r"(?im)^(?:_{5,}\s*\r?\n)?(?:"
    r"(?P<ol_from>(?:De|From)\s*:\s*[^\r\n]+)\r?\n"
    r"(?P<ol_date>(?:Enviado(?:\s+el)?|Sent|Fecha|Date)\s*:\s*[^\r\n]+)"
    r"(?P<ol_rest>(?:\r?\n(?!(?:De|From)\s*:)[^\r\n]*)*?\r?\n(?:Asunto|Subject)\s*:\s*[^\r\n]+)"
    r"|"
    r"(?P<gm_line>El\s+(?P<gm_date>(?:lun|mar|mi[eé]|jue|vie|s[aá]b|dom)[^,\r\n]*,\s*[^,\r\n]+),\s*(?P<gm_from>[^\r\n]+?)\s+escribi[oó]\s*:)"
    r"|"
    r"(?P<en_line>On\s+(?P<en_date>[^\r\n]+?),\s*(?P<en_from>[^\r\n]+?)\s+wrote\s*:)"
    r")\s*$"
)


def _clean_mail_text(text):
    out = _RE_MAILTO_DUP.sub("", text or "")
    out = _RE_OUTLOOK_WARN.sub("", out)
    out = _RE_CID_LINE.sub("", out)
    out = _RE_CID_TOKEN.sub(" ", out)
    out = _RE_HR_LINE.sub("", out)
    out = re.sub(r"(?m)^[ \t]+$", "", out)
    out = re.sub(r"\n{3,}", "\n\n", out)
    return out.strip()


def _extract_cc_from_block(header_block):
    cc_list = []
    seen = set()
    lines = (header_block or "").splitlines()
    collecting = False
    cc_chunks = []
    for raw_line in lines:
        line = raw_line.strip()
        if re.match(r"^(?:CC|Cc)\s*:", line):
            collecting = True
            cc_chunks.append(re.sub(r"^(?:CC|Cc)\s*:\s*", "", line))
        elif collecting:
            if re.match(r"^(?:Asunto|Subject|Para|To|De|From|Enviado|Sent|Fecha|Date)\s*:", line, re.IGNORECASE) or not line:
                collecting = False
            else:
                cc_chunks.append(line)
    joined = " ".join(cc_chunks)
    for chunk in re.split(r"\s*[;,]\s*", joined):
        rec = _parse_recipient(chunk)
        if not rec:
            continue
        key = (rec["email"] or rec["label"]).casefold()
        if key and key not in seen:
            seen.add(key)
            cc_list.append(rec)
    return cc_list


def _parse_request_thread(raw_text, fallback_name="", fallback_email="", fallback_date=""):
    cleaned_raw = _RE_MAILTO_DUP.sub("", raw_text or "")
    cleaned_raw = _RE_OUTLOOK_WARN.sub("", cleaned_raw)
    matches = list(_RE_THREAD_MARKER.finditer(cleaned_raw))
    if not matches:
        clean = _clean_mail_text(cleaned_raw)
        return [] if not clean else [{
            "display_name": fallback_name or "Solicitante",
            "display_email": (fallback_email or "").strip().lower(),
            "date_label": fallback_date or "",
            "cc_list": [],
            "body": clean,
            "is_thread": False,
        }]

    messages = []
    first_body = _clean_mail_text(cleaned_raw[:matches[0].start()])
    if first_body:
        messages.append({
            "display_name": fallback_name or "Solicitante",
            "display_email": (fallback_email or "").strip().lower(),
            "date_label": fallback_date or "",
            "cc_list": [],
            "body": first_body,
            "is_thread": True,
        })

    for idx, m in enumerate(matches):
        seg_start = m.end()
        seg_end = matches[idx + 1].start() if idx + 1 < len(matches) else len(cleaned_raw)
        seg_body = _clean_mail_text(cleaned_raw[seg_start:seg_end])
        if m.group("ol_from"):
            from_raw = re.sub(r"^(?:De|From)\s*:\s*", "", m.group("ol_from"), flags=re.IGNORECASE).strip()
            date_raw = re.sub(r"^(?:Enviado(?:\s+el)?|Sent|Fecha|Date)\s*:\s*", "", m.group("ol_date"), flags=re.IGNORECASE).strip()
            cc_list = _extract_cc_from_block(m.group("ol_rest") or "")
        elif m.group("gm_line"):
            from_raw = (m.group("gm_from") or "").strip()
            date_raw = (m.group("gm_date") or "").strip()
            cc_list = []
        else:
            from_raw = (m.group("en_from") or "").strip()
            date_raw = (m.group("en_date") or "").strip()
            cc_list = []

        rec = _parse_recipient(from_raw)
        d_name = (rec["label"] if rec else from_raw) or "Remitente"
        d_email = rec["email"] if rec else ""
        if d_email and d_name.lower() == d_email:
            d_email = ""
        messages.append({
            "display_name": d_name,
            "display_email": d_email,
            "date_label": date_raw,
            "cc_list": cc_list,
            "body": seg_body or "(Sin texto adicional)",
            "is_thread": True,
        })

    return messages


def _parse_recipient(raw):
    text = _RE_MAILTO_DUP.sub("", raw or "").strip().strip(";,")
    if not text:
        return None
    m = _RE_NAME_EMAIL.match(text)
    if m:
        name, email = m.group(1).strip(), m.group(2).strip().lower()
        return {"label": name or email, "email": email, "full": f"{name} <{email}>" if name else email}
    m = _RE_PLAIN_EMAIL.match(text)
    if m:
        email = m.group(1).strip().lower()
        return {"label": email, "email": email, "full": email}
    return {"label": text, "email": "", "full": text}


def _format_history_event(row):
    item = dict(row)
    raw_body = item.get("body") or ""
    cleaned = _RE_MAILTO_DUP.sub("", raw_body)
    display_name = (item.get("name") or "").strip()
    display_email = (item.get("author_email") or "").strip().lower()
    cc_list = []
    seen_cc = set()

    def add_cc_line(line_val):
        for chunk in re.split(r"\s*[;,]\s*", line_val):
            rec = _parse_recipient(chunk)
            if not rec:
                continue
            key = (rec["email"] or rec["label"]).casefold()
            if key and key not in seen_cc:
                seen_cc.add(key)
                cc_list.append(rec)

    lines = cleaned.splitlines()
    idx = 0
    # Parse leading email headers (De:, Para:, CC:) injected by maildesk or replies
    while idx < len(lines):
        line = lines[idx].strip()
        if not line:
            if idx > 0:
                idx += 1
                break
            idx += 1
            continue
        m_from = re.match(r"^(?:De|From)\s*:\s*(.+)$", line, re.IGNORECASE)
        if m_from and idx == 0:
            rec = _parse_recipient(m_from.group(1))
            if rec:
                if rec["email"]:
                    display_email = rec["email"]
                if rec["label"] and rec["label"].lower() != rec["email"]:
                    display_name = rec["label"]
                elif display_name.lower() in ("correo de soporte", "soporte", ""):
                    display_name = rec["label"]
            idx += 1
            continue
        m_cc = re.match(r"^CC\s*:\s*(.+)$", line, re.IGNORECASE)
        if m_cc and idx <= 3:
            add_cc_line(m_cc.group(1))
            idx += 1
            continue
        m_to = re.match(r"^(?:Para|To)\s*:\s*(.+)$", line, re.IGNORECASE)
        if m_to and idx <= 3:
            idx += 1
            continue
        break

    rest = "\n".join(lines[idx:]).strip()
    quoted_body = ""
    parts = _RE_QUOTED_SPLIT.split(rest, maxsplit=1)
    if len(parts) == 2:
        main_part, quoted_body = parts[0].strip(), parts[1].strip()
    else:
        main_part = rest

    # Collect CC recipients from quoted thread headers if none were in the top header
    if not cc_list and quoted_body:
        for m in _RE_CC_HEADER.finditer(quoted_body):
            add_cc_line(m.group(1))

    # If display_name is still just an email, check if the quoted thread has the sender's full name
    if display_email and display_name.lower() == display_email and quoted_body:
        m_named = re.search(
            r"(?:De|From)\s*:\s*\"?([^<\r\n\"]+?)\"?\s*<" + re.escape(display_email) + r">",
            quoted_body,
            re.IGNORECASE,
        )
        if m_named:
            display_name = m_named.group(1).strip()

    main_part = _RE_CID_LINE.sub("", main_part).strip()
    main_part = re.sub(r"\n{3,}", "\n\n", main_part)
    if quoted_body:
        quoted_body = _RE_CID_LINE.sub("", quoted_body).strip()
        quoted_body = re.sub(r"\n{3,}", "\n\n", quoted_body)

    item["display_name"] = display_name or item.get("name") or "Usuario"
    item["display_email"] = display_email if display_email and display_email != item["display_name"].lower() else ""
    item["cc_list"] = cc_list
    item["clean_body"] = main_part or raw_body
    item["quoted_body"] = quoted_body
    return item


def initialize():
    db = DB()
    ident = "SERIAL PRIMARY KEY" if PG else "INTEGER PRIMARY KEY"
    schema = [
        f"users(id {ident}, rfc TEXT UNIQUE NOT NULL, name TEXT NOT NULL, department TEXT NOT NULL, role TEXT NOT NULL, password TEXT NOT NULL, first_login INTEGER NOT NULL, failures INTEGER DEFAULT 0, locked_until BIGINT DEFAULT 0)",
        "sessions(token TEXT PRIMARY KEY, uid INTEGER REFERENCES users, csrf TEXT NOT NULL, expires BIGINT NOT NULL)",
        f"projects(id {ident}, name TEXT UNIQUE NOT NULL, description TEXT NOT NULL, owner INTEGER NOT NULL REFERENCES users)",
        "members(project INTEGER REFERENCES projects, uid INTEGER REFERENCES users, PRIMARY KEY(project,uid))",
        f"issues(id {ident}, project INTEGER NOT NULL REFERENCES projects, title TEXT NOT NULL, impact TEXT NOT NULL, priority TEXT NOT NULL, state TEXT NOT NULL, reporter INTEGER NOT NULL REFERENCES users, assignee INTEGER REFERENCES users, updated BIGINT NOT NULL)",
        f"events(id {ident}, issue INTEGER NOT NULL REFERENCES issues, author INTEGER NOT NULL REFERENCES users, body TEXT NOT NULL, stamp BIGINT NOT NULL)",
    ]
    try:
        for table in schema:
            db.run("CREATE TABLE IF NOT EXISTS " + table)
        binary = "BYTEA" if PG else "BLOB"
        db.run(f"""CREATE TABLE IF NOT EXISTS issue_files(
            id {ident}, issue INTEGER NOT NULL REFERENCES issues,
            filename TEXT NOT NULL, content {binary} NOT NULL)""")
        db.run("CREATE INDEX IF NOT EXISTS issue_files_issue ON issue_files(issue)")
        db.run("CREATE TABLE IF NOT EXISTS issue_clients(issue INTEGER PRIMARY KEY REFERENCES issues, client TEXT NOT NULL)")
        if PG:
            db.one("SELECT pg_advisory_xact_lock(71833422)")
        install_folios(db)
        issue_lifecycle.install(db)
        zoho_import.install(db)
        db.run("CREATE TABLE IF NOT EXISTS project_clients(project INTEGER PRIMARY KEY REFERENCES projects,client TEXT NOT NULL)")
        db.run("CREATE TABLE IF NOT EXISTS archived_projects(project INTEGER PRIMARY KEY REFERENCES projects)")
        db.run("CREATE TABLE IF NOT EXISTS intake_projects(channel TEXT PRIMARY KEY,project INTEGER REFERENCES projects)")
        for channel,name in (("public","Mesa de ayuda pública"),("mail",maildesk.PROJECT)):
            db.run("INSERT INTO intake_projects(channel,project) SELECT ?,id FROM projects WHERE name=? ON CONFLICT(channel) DO NOTHING",channel,name)
        db.run(f"CREATE TABLE IF NOT EXISTS manuals(id {ident},title TEXT NOT NULL,filename TEXT NOT NULL,mime TEXT NOT NULL,content {binary} NOT NULL,preview {binary})")
        operations.install(db,ident)
        notifications.install(db)
        db.run(f"CREATE TABLE IF NOT EXISTS profile_photos(uid INTEGER PRIMARY KEY REFERENCES users, content {binary} NOT NULL)")
        db.run(f"""CREATE TABLE IF NOT EXISTS staff_messages(id {ident},sender INTEGER NOT NULL REFERENCES users,
            recipient INTEGER NOT NULL REFERENCES users,body TEXT NOT NULL,stamp BIGINT NOT NULL)""")
        db.run(f"""CREATE TABLE IF NOT EXISTS staff_chat_files(id {ident}, message INTEGER NOT NULL
            REFERENCES staff_messages, filename TEXT NOT NULL, content {binary} NOT NULL)""")
        db.run("CREATE INDEX IF NOT EXISTS staff_chat_files_message ON staff_chat_files(message)")
        db.run("""CREATE TABLE IF NOT EXISTS staff_chat_assignments(message INTEGER PRIMARY KEY
            REFERENCES staff_messages, issue INTEGER NOT NULL REFERENCES issues)""")
        db.run("CREATE INDEX IF NOT EXISTS staff_messages_pair ON staff_messages(sender,recipient,id)")
        manual_catalog.install(db,ident)
        academy.install(db)
        db.run("CREATE TABLE IF NOT EXISTS resolutions(issue INTEGER PRIMARY KEY REFERENCES issues,uid INTEGER NOT NULL REFERENCES users)")
        db.run("CREATE TABLE IF NOT EXISTS stats_migration(version INTEGER PRIMARY KEY)")
        if db.run("INSERT INTO stats_migration VALUES(1) ON CONFLICT DO NOTHING").rowcount:
            # Earlier releases recorded state transitions as the first history line.
            actors={}
            for e in db.rows("""SELECT e.issue,e.author,e.body FROM events e JOIN issues i ON i.id=e.issue
                WHERE i.state IN ('Resuelta','Cerrada') AND e.body LIKE ? ORDER BY e.id""","Estado:%"):
                line=e["body"].splitlines()[0]
                transition=re.fullmatch(r"Estado: (.+) → (.+)",line)
                if transition and all(v in STATES for v in transition.groups()):
                    if transition[2]=="Resuelta":
                        actors[e["issue"]]=e["author"]
                    elif transition[2]!="Cerrada" or transition[1]!="Resuelta":
                        actors.pop(e["issue"],None)
            for issue,actor in actors.items():
                db.run("INSERT INTO resolutions VALUES(?,?) ON CONFLICT DO NOTHING",issue,actor)
        maildesk.install(db, ident)
        __import__('health_center').install(db)
        incident_merge.install(db)
        portal_chat.install(db, ident)
        workflow.install(db,binary,ident)
        triage.install(db)
        __import__("operations_live").install(db)
        classification_catalog.install(db)
        closure_catalog.install(db)
        if not db.one("SELECT id FROM users LIMIT 1"):
            rfc = os.environ["ADMIN_RFC"].strip().upper()
            pwd = os.environ["ADMIN_INITIAL_PASSWORD"]
            if not RFC.fullmatch(rfc) or len(pwd) < 12:
                raise ValueError("Configura ADMIN_RFC y una contraseña temporal de al menos 12 caracteres")
            db.run("INSERT INTO users(rfc,name,department,role,password,first_login) VALUES (?,?,?,?,?,1)", rfc, "Administración", "Sistemas", ROLES[0], password_hash(pwd))
        iam.install(db,PG,ident,ROLES,PRIORITIES)
        outlook.install(db)
        security.install(db,PG,ident)
        superuser.install(db,PG)
        name_counts=user_names.normalize_existing(db)
        navigation.install(db)
        guided_tour.install(db)
        bi_dashboard.install(db)
        personal_tasks.install(db,ident)
        sla_catalog.install(db,PG,ident,workflow.AREAS)
        sla_catalog.seed(db)
        import catalog_reset
        reset_counts=catalog_reset.apply_once(db,PG,os.getenv("ASIT_CATALOG_RESET",""))
        db.conn.commit()
        print("ASIT_USER_NAMES_OK "+json.dumps(name_counts,ensure_ascii=False),flush=True)
        if reset_counts is not None:
            print("ASIT_CATALOG_RESET_OK "+json.dumps(reset_counts,ensure_ascii=False),flush=True)
    finally:
        db.conn.close()


class Notice(Exception):
    def __init__(self, message, status=400):
        self.message, self.status = message, status


def value(form, key, limit=200, required=True):
    s = form.get(key, "").strip()
    if (required and not s) or len(s) > limit:
        raise Notice("Revisa los campos y su longitud.")
    return s


def choice(form, key, options):
    result = form.get(key)
    if result not in options:
        raise Notice("Selecciona una opción válida.")
    return result


def selected_projects(form, catalog):
    options={"project_"+str(p["id"]):p["id"] for p in catalog}
    requested={k for k in form if k.startswith("project_")}
    if requested-options.keys():
        raise Notice("La lista de proyectos cambió. Actualiza la ficha.")
    return {options[k] for k in requested}


def number(form, key):
    val = form.get(key, "")
    if not re.fullmatch(r"[1-9][0-9]{0,8}", val):
        raise Notice("Selecciona un registro válido.")
    return int(val)


def page(template, **data):
    return 200, [], views.get_template(template).render(**data).encode()


def redirect(path):
    return 303, [("Location", path)], b""


def upload_form(env, length, manual=False):
    limit = manuals.LIMIT if manual else 5 * 1024 * 1024
    if length <= 0 or length > limit + 65536:
        raise Notice(f"El límite es de {limit // 1048576} MB por envío.", 413)
    form, files = {}, []
    opened = []
    field_bytes = 0
    file_bytes = 0

    def field(part):
        nonlocal field_bytes
        raw = part.value or b""
        field_bytes += len(raw)
        if field_bytes > 32000 or len(form) >= (2048 if manual else 24):
            raise Notice("Formulario demasiado grande.", 413)
        form[part.field_name.decode()] = raw.decode()

    def upload(part):
        nonlocal file_bytes
        opened.append(part)
        if not part.file_name:
            return
        file_bytes += part.size
        if part.field_name != b"files" or len(files) >= (100 if manual else 5) or file_bytes > limit:
            raise Notice("Se superó el límite de archivos o de tamaño.", 413)
        name = part.file_name.decode("utf-8", "replace").replace(chr(92), "/").split("/")[-1]
        name = "".join(c for c in name if c.isprintable()).strip()[:180] or "archivo"
        part.file_object.seek(0)
        files.append((name, part.file_object.read()))

    try:
        parse_form({"Content-Type": env["CONTENT_TYPE"].encode(), "Content-Length": str(length).encode()},
                   env["wsgi.input"], field, upload)
    except (ValueError, UnicodeError, AttributeError):
        raise Notice("No se pudo leer el formulario de archivos.", 400)
    finally:
        for part in opened:
            part.close()
    return form, files


def save_files(db, iid, files, event=None):
    ids=[]
    for name, data in files:
        ids.append(db.one("INSERT INTO issue_files(issue,filename,content) VALUES(?,?,?) RETURNING id", iid, name, data)["id"])
    if event is not None:
        workflow.link_event_files(db,event,ids)
    return ids


def portal(db, env, append_header):
    path, method = env["PATH_INFO"], env["REQUEST_METHOD"]
    now = int(time.time())
    if path == "/health":
        db.one("SELECT id FROM users LIMIT 1")
        return 200, [], b"ok"
    cookie = SimpleCookie()
    cookie.load(env.get("HTTP_COOKIE", ""))
    token = cookie["desk"].value if "desk" in cookie else ""
    key = digest(token)
    session = db.one("SELECT * FROM sessions WHERE token=?", key)
    issued_key=None
    def new_session(uid,mfa=False):
        nonlocal issued_key
        raw = secrets.token_urlsafe(32)
        csrf = secrets.token_urlsafe(32)
        db.run("DELETE FROM sessions WHERE expires<=? OR token=?", now, key)
        issued_key=digest(raw)
        db.run("INSERT INTO sessions VALUES(?,?,?,?)", issued_key, uid, csrf, now + security.SESSION_MAX)
        if uid is not None:
            security.record_session(db,issued_key,now,mfa)
        secure = "; Secure" if PG or env.get("wsgi.url_scheme") == "https" else ""
        append_header(("Set-Cookie", f"desk={raw}; HttpOnly; SameSite=Lax; Path=/{secure}"))
        return csrf

    user = db.one("SELECT * FROM users WHERE id=?", session["uid"]) if session and session["uid"] else None
    if session:
        problem=security.session_problem(db,session,user,now) if session["uid"] is not None else ("sesion_vencida" if session["expires"]<=now else None)
        if problem:
            if session["uid"] is not None:
                security.audit(db,env,now,problem,"denegado",session["uid"])
            db.run("DELETE FROM sessions WHERE token=?",key)
            db.conn.commit()
            user=None
            session=None
        elif user:
            security.touch(db,session,env,now)
    env["desk.actor"] = user["id"] if user else None
    form, files = {}, []
    iam_api=path.startswith("/api/admin/")
    if method == "POST" or (iam_api and method in ("PUT","PATCH","DELETE")):
        length = int(env.get("CONTENT_LENGTH") or 0)
        is_api = iam_api or path=="/api/tareas" or path=="/api/ayuda" or path.startswith("/api/academia/") or path=="/api/reportes/preferencias" or path == "/api/presence/heartbeat" or re.fullmatch(r"/incidencias/[1-9][0-9]{0,8}/quick-update",path)
        if is_api:
            if env.get("CONTENT_TYPE","").split(";")[0] != "application/json" or not 0 < length <= (750000 if path in ("/api/admin/usuarios/bulk-preview","/api/admin/usuarios/bulk-commit") else 250000 if path in ("/api/admin/incidencias/eliminar-seleccion","/api/admin/incidencias/estado-seleccion","/api/admin/incidencias/clasificacion-seleccion") else 32768 if iam_api else 2048 if path == "/api/presence/heartbeat" else 8192):
                raise Notice("Se requiere un objeto JSON válido.",400)
            try:
                form = json.loads(env["wsgi.input"].read(length))
            except (UnicodeError,ValueError):
                raise Notice("JSON inválido.")
            if not isinstance(form,dict):
                raise Notice("Se requiere un objeto JSON.")
            form["csrf"]=env.get("HTTP_X_CSRFTOKEN","")
            if not user or user["first_login"]:
                raise Notice("Inicia sesión para continuar.",403)
        elif env.get("CONTENT_TYPE","").split(";")[0].lower() == "multipart/form-data":
            public_upload = path in ("/reportar","/seguimiento") and session is not None
            manual = path == "/manuales" and user and iam_catalogs.effective(db,user["id"],user["role"])["admin_academy"] and not user["first_login"]
            profile_upload = path == "/perfil" and user and not user["first_login"]
            template_img_upload = path == "/plantillas/imagen" and user and not user["first_login"]
            zoho_upload = path == "/incidencias/importar-zoho" and user and iam_catalogs.effective(db,user["id"],user["role"])["admin_import"] and not user["first_login"]
            contacts_upload = path == "/outlook/directorio" and user and iam_catalogs.effective(db,user["id"],user["role"])["admin_mail"] and not user["first_login"]
            if not manual and not profile_upload and not template_img_upload and not public_upload and not zoho_upload and not contacts_upload and (not user or user["first_login"] or not re.fullmatch(r"/(?:incidencias/(?:nueva|[1-9][0-9]{0,8}(?:/chat)?)|chat-interno/[1-9][0-9]{0,8})",path)):
                raise Notice("Solicitud no disponible.", 403)
            form, files = upload_form(env, length, manual)
        else:
            if length <= 0 or length > (900000 if path=="/clasificaciones" else 32000):
                raise Notice("Formulario no válido.", 400)
            form = {k:v[-1] for k,v in parse_qs(env["wsgi.input"].read(length).decode()).items()}
        if not session or not hmac.compare_digest(session["csrf"].encode(), form.get("csrf","").encode()):
            raise Notice("La sesión del formulario venció. Vuelve a abrir la página.", 403)
    elif method != "GET":
        raise Notice("Método no disponible.", 405)
    env["desk.action"]={"assign":"Reasignación","draft":"Guardar borrador","send":"Seguimiento","delete":"Archivar proyecto"}.get(str(form.get("action","")))
    ctx = dict(user=user,permissions={}, csrf=session["csrf"] if session else "", states=STATES, priorities=PRIORITIES, roles=ROLES, path=path)
    # Mantener las mismas opciones de navegación en las vistas autenticadas tempranas.
    if user and not user["first_login"] and path in ("/clave","/control-de-acceso/clave","/reportar"):
        ctx["admin"]=superuser.is_root(db,user["id"])
        ctx["permissions"]=iam_catalogs.effective(db,user["id"],user["role"])
        ctx["menu_items"],_=navigation.choices(db,user["id"],ctx["permissions"])
    client = (parse_qs(env.get("QUERY_STRING","")).get("cliente",[""])[0] if method=="GET" else form.get("cliente",""))
    if path in ("/reportar","/incidencias/nueva"):
        if client and client not in CLIENTS and client != "general":
            raise Notice("Selecciona un cliente del directorio.")
        ctx["selected_client"] = client
    if path in ("/reportar", "/consultar", "/seguimiento"):
        if method == "GET" and not session:
            ctx["csrf"] = new_session(None)
        if path == "/reportar":
            if method == "GET":
                return page("publico.html", **ctx)
            portal_chat.limit(db,"recepcion-publica",80,3600,Notice)
            portal_chat.limit(db,"recepcion:"+key,5,3600,Notice)
            matches = [p["id"] for p in db.rows("SELECT p.id,p.name,pc.client FROM projects p LEFT JOIN project_clients pc ON pc.project=p.id WHERE NOT EXISTS(SELECT 1 FROM archived_projects a WHERE a.project=p.id)") if client in CLIENTS and (p["client"] or project_client(p["name"])) == client]
            name = value(form,"name",100)
            live_chat = form.get("action") == "start_chat"
            if live_chat:
                if client not in CLIENTS:
                    raise Notice("Selecciona un cliente para iniciar el chat.")
                department = value(form,"department",120)
                summary = value(form,"summary",1800)
                title = summary[:200]
                impact = f"Solicitante: {name}\nDepartamento: {department}\nCliente: {CLIENTS[client]}\n\n{summary}"
            else:
                title, impact = value(form,"title"), value(form,"impact",4000)
                # Optional contact data stays in the case, never in the shared public account.
                contact=[]
                for field,label,maximum in (("contact_email","Correo de contacto",254),("contact_phone","Teléfono",40),("reference","Referencia",100)):
                    entry=value(form,field,maximum,False)
                    if entry:
                        if field=="contact_email" and not re.fullmatch(r"[^\s<>@,;]+@[^\s<>@,;]+\.[^\s<>@,;]+",entry):
                            raise Notice("Ingresa un correo de contacto válido.")
                        contact.append(label+": "+" ".join(entry.split()))
                if contact:
                    impact="\n".join(contact)+"\n\n"+impact
                    if len(impact)>4000:
                        raise Notice("La descripción y los datos de contacto superan 4,000 caracteres.")

            iid, code = portal_chat.create(db,name,title,impact,key,now, matches[0] if len(matches)==1 else None)
            if client in CLIENTS:
                db.run("INSERT INTO issue_clients VALUES(?,?)", iid, client)
            registration=db.one("SELECT id FROM events WHERE issue=? ORDER BY id LIMIT 1",iid)
            save_files(db, iid, files,registration["id"] if registration else None)
            folio = assign_folio(db,iid,client)
            if live_chat:
                db.run("INSERT INTO issue_chat(issue,speaker,message,stamp) VALUES(?,?,?,?)",iid,"Solicitante · "+name,summary,now)
                db.run("INSERT INTO waiting_public_chats VALUES(?)",iid)
                portal_chat.dispatch(db,now,issue=iid)
                return redirect("/seguimiento#chat-"+code)
            return page("publico.html", **ctx, iid=iid, code=code, folio=folio)
        if path == "/consultar":
            if method == "GET":
                return page("publico.html", **ctx)
            report = db.one("SELECT issue FROM public_reports WHERE access_hash=?",digest(value(form,"code",100)))
            if not report:
                raise Notice("Revisa tu código privado de seguimiento.",404)
            portal_chat.grant(db,key,report["issue"])
            return redirect("/seguimiento")
        report = db.one("SELECT issue FROM public_access WHERE session_token=?",key)
        if not report:
            return redirect("/consultar")
        return portal_chat.conversation(db,report["issue"],"Solicitante",path,ctx,form,method,page,redirect,Notice,files)
    public_file=re.fullmatch(r"/seguimiento/archivo/(\d+)",path)
    if public_file and method=="GET":
        file=db.one("""SELECT f.filename,f.content FROM public_access p JOIN chat_files c ON 1=1
            JOIN issue_files f ON f.id=c.file AND f.issue=p.issue
            WHERE p.session_token=? AND f.id=?""",key,int(public_file[1]))
        if not file:
            raise Notice("Archivo no disponible.",404)
        return 200,[("Content-Type","application/octet-stream"),("Content-Disposition","attachment; filename*=UTF-8''"+quote(file["filename"],safe=""))],bytes(file["content"])
    if path == "/mfa":
        p,account=security.pending(db,key,now,PG,method=="POST") if session and not user else (None,None)
        if not p:
            return redirect("/login" if not user else "/")
        context=dict(ctx, user=None, enrolling=bool(p["seed"]), seed=security.unseal(p["seed"]) if p["seed"] else "")
        if method=="GET":
            return page("mfa.html",**context)
        if not security.challenge_limit(db,env,account["id"],now):
            security.audit(db,env,now,"mfa_limite","bloqueado",account["id"])
            return 429,[("Retry-After","600")],views.get_template("mfa.html").render(**context,error="Demasiados intentos. Vuelve a iniciar sesión más tarde.").encode()
        code=form.get("code","").strip()
        codes=security.enroll(db,p,code,now) if p["seed"] else None
        factor=("enrolamiento" if codes is not None else None) if p["seed"] else security.check_factor(db,account["id"],code,now)
        if not factor:
            attempts=p["attempts"]+1
            db.run("UPDATE security_pending SET attempts=? WHERE token=?",attempts,key)
            security.audit(db,env,now,"mfa","denegado",account["id"])
            if attempts>=5:
                db.run("DELETE FROM sessions WHERE token=?",key)
                return redirect("/login")
            return page("mfa.html",**context,error="Código no válido. Usa un código vigente que no hayas utilizado.")
        if codes is not None:
            db.run("DELETE FROM sessions WHERE uid=?",account["id"])
            security.revoke_pending(db,account["id"])
        csrf=new_session(account["id"],mfa=True)
        security.audit(db,env,now,"mfa_"+factor,"correcto",account["id"])
        security.audit(db,env,now,"inicio_sesion","correcto",account["id"])
        next_path="/clave" if account["first_login"] else "/"
        if codes is not None:
            return page("mfa_recovery.html",**dict(ctx,user=None,csrf=csrf,codes=codes,next_path=next_path))
        return redirect(next_path)
    if path == "/login":
        if user:
            return redirect("/")
        if method == "GET":
            if not session:
                ctx["csrf"] = new_session(None)
            return page("login.html", **ctx)
        rfc = form.get("rfc","").strip().upper()[:64]
        if not security.login_limit(db,env,rfc,now):
            security.audit(db,env,now,"inicio_sesion","limitado")
            return 429,[("Retry-After","600")],views.get_template("login.html").render(**ctx,error="Acceso no disponible. Inténtalo más tarde.").encode()
        row = db.one("SELECT * FROM users WHERE rfc=?" + (" FOR UPDATE" if PG else ""), rfc)
        password=form.get("password","")
        usable=bool(row and row["active"] and row["password"]!="disabled" and row["locked_until"]<=now)
        valid=iam.verify_password(row["password"] if usable else iam.dummy_hash(),password)
        if not usable or not valid:
            lock=0
            if usable:
                failures = row["failures"] + 1
                lock=now+min(3600,300*2**min(4,(failures//5)-1)) if failures>=5 and failures%5==0 else 0
                db.run("UPDATE users SET failures=?,locked_until=? WHERE id=?",failures,lock,row["id"])
            security.audit(db,env,now,"inicio_sesion","bloqueado" if lock>now or (row and row["locked_until"]>now) else "denegado",row["id"] if row else None)
            return page("login.html", **ctx, error="Acceso no disponible. Revisa tus datos o inténtalo más tarde.")
        db.run("UPDATE users SET failures=0,locked_until=0 WHERE id=?", row["id"])
        if iam.needs_rehash(row["password"]):
            db.run("UPDATE users SET password=? WHERE id=?",iam.hash_password(password),row["id"])
            row=db.one("SELECT * FROM users WHERE id=?",row["id"])
        if security.mfa_required(db,row):
            new_session(None)
            security.begin(db,issued_key,row,now)
            security.audit(db,env,now,"contraseña_correcta_mfa_pendiente","pendiente",row["id"])
            return redirect("/mfa")
        env["desk.actor"]=row["id"]
        new_session(row["id"])
        security.audit(db,env,now,"inicio_sesion","correcto",row["id"])
        return redirect("/clave" if row["first_login"] else "/")
    if not user:
        if iam_api or path.startswith(("/api/academia/","/api/reportes/","/api/tareas","/api/health-center")) or path=="/api/ayuda":
            raise Notice("Inicia sesión para continuar.",401)
        return redirect("/login")
    uid, admin = user["id"], superuser.is_root(db,user["id"])
    env["desk.control_total"]=admin
    permissions=iam_catalogs.effective(db,uid,user["role"])
    global_operations=routing_policy.global_operations(db,uid,admin)
    agent=user["role"]=="Agente"
    visibility,visibility_args=routing_policy.issue_scope(db,uid,admin)
    if path == "/salir" and method == "POST":
        security.audit(db,env,now,"cierre_sesion","correcto",uid)
        db.run("DELETE FROM sessions WHERE token=?", key)
        append_header(("Set-Cookie","desk=; Max-Age=0; HttpOnly; SameSite=Lax; Path=/"+("; Secure" if PG or env.get("wsgi.url_scheme")=="https" else "")))
        return redirect("/login")
    if path in ("/clave","/control-de-acceso/clave"):
        if method == "GET":
            if user["first_login"] and path!="/clave":return redirect("/clave")
            return page("clave.html", **ctx)
        new = form.get("password","")
        old = form.get("current","")
        if not security.consume(db,"password-change:"+str(uid),5,600,now):
            security.audit(db,env,now,"cambio_contraseña","limitado",uid)
            return 429,[("Retry-After","600")],views.get_template("clave.html").render(**ctx,error="Demasiados intentos. Inténtalo más tarde.").encode()
        if PG:
            user=db.one("SELECT * FROM users WHERE id=? FOR UPDATE",uid)
        if not iam.verify_password(user["password"],old):
            security.audit(db,env,now,"cambio_contraseña","denegado",uid)
            return page("clave.html",**ctx,error="La contraseña actual es incorrecta.")
        if not security.password_ok(new) or new != form.get("confirm") or new == old:
            return page("clave.html",**ctx,error="Usa una contraseña nueva de 15 a 256 caracteres que no sea común.")
        verified=db.one("SELECT mfa FROM security_sessions WHERE token=?",key)
        if not verified or (security.mfa_required(db,user) and not verified["mfa"]):
            return redirect("/login")
        db.run("UPDATE users SET password=?,first_login=0 WHERE id=?", iam.hash_password(new), uid)
        db.run("DELETE FROM sessions WHERE uid=?", uid)
        security.revoke_pending(db,uid)
        new_session(uid,mfa=bool(verified["mfa"]))
        security.audit(db,env,now,"cambio_contraseña","correcto",uid)
        return redirect("/")
    if user["first_login"]:
        if iam_api or path.startswith(("/api/academia/","/api/reportes/","/api/tareas","/api/health-center")) or path=="/api/ayuda":
            raise Notice("Cambia tu contraseña antes de continuar.",403)
        return redirect("/clave")
    if path=="/operacion-en-vivo":
        import operations_live
        if not operations_live.authorized(db,user,admin):
            raise Notice("Operación en vivo está reservada al Superusuario.",403)
        if method!="GET":raise Notice("Método no disponible.",405)
    if path in ("/health-center","/api/health-center"):
        if not admin:raise Notice("Centro de monitoreo reservado al Superusuario.",403)
        if method!="GET":raise Notice("Método no disponible.",405)
        if path.startswith("/api/"):
            import health_center
            return iam.reply(health_center.snapshot(db,now,PG))
    if path=="/api/admin/incidencias/unir-seleccion":
        if method!="POST":
            raise Notice("Método no disponible.",405)
        result=incident_merge.merge(db,uid,form,now,PG,Notice)
        env["desk.action"]="Unión de "+str(result["merged"])+" duplicadas al folio "+result["folio"]
        return 200,[("Content-Type","application/json")],json.dumps(result).encode()
    if path=="/api/admin/incidencias/eliminar-seleccion":
        if not permissions["admin_delete"]:
            raise Notice("Solo los administradores pueden eliminar incidencias.",403)
        if method!="POST":
            raise Notice("Método no disponible.",405)
        folios=issue_lifecycle.delete_many(db,uid,form,now,PG,Notice)
        env["desk.action"]="Eliminación masiva de "+str(len(folios))+" incidencias"
        return 200,[("Content-Type","application/json")],json.dumps({"deleted":len(folios),"folios":folios}).encode()
    if path=="/api/admin/incidencias/estado-seleccion":
        if not permissions.get("admin_bulk_status",False):
            raise Notice("No tienes permiso para modificar estatus de bandeja masivo.",403)
        if method!="POST":
            raise Notice("Método no disponible.",405)
        target=form.get("target","")
        if target not in ("Resuelta","Cerrada"):
            raise Notice("Estado destino inválido.")
        sel=form.get("selection")
        if not isinstance(sel,list) or not 1<=len(sel)<=2000:
            raise Notice("Selecciona al menos una incidencia.")
        note=(form.get("note") or "").strip()[:1000]
        ids=[]
        for item_sel in sel:
            if isinstance(item_sel,dict) and str(item_sel.get("id","")).isdigit():
                ids.append(int(item_sel["id"]))
        ids=list(dict.fromkeys(ids))
        if not ids:
            raise Notice("Selección inválida.")
        updated_ids=[]
        for iid in sorted(ids):
            incident_merge.writable(db,iid,Notice)
            row=db.one("SELECT id,state,updated FROM issues WHERE id=?",iid)
            if not row:
                continue
            old_state=row["state"]
            new_ts=max(now,(row["updated"] or 0)+1)
            db.run("UPDATE issues SET state=?,updated=? WHERE id=?",target,new_ts,iid)
            db.run("UPDATE issue_sla SET sla_completed_at=COALESCE(sla_completed_at,?),resolved_at=COALESCE(resolved_at,?) WHERE issue=?",now,now,iid)
            triage.resolution(db,iid,uid,target)
            body=f"Estado: {old_state} → {target} (acción masiva sin correo)"
            if note:
                body+="\nNota de cierre: "+note
            ev=db.one("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?) RETURNING id",iid,uid,body,now)
            if ev:
                db.run("INSERT INTO internal_events VALUES(?)",ev["id"])
            updated_ids.append(iid)
        env["desk.action"]=f"Cambio masivo a {target} de {len(updated_ids)} incidencias"
        return 200,[("Content-Type","application/json")],json.dumps({"updated":len(updated_ids),"ids":updated_ids,"target":target}).encode()
    if path=="/api/recorrido":
        if method!="POST":raise Notice("Método no disponible.",405)
        return iam.reply(guided_tour.save(db,uid,session["csrf"],form.get("action"),Notice))
    if path=="/api/admin/incidencias/clasificacion-seleccion":
        if not permissions.get("admin_bulk_classify",False):
            raise Notice("No tienes permiso para modificar clasificación de bandeja masivo.",403)
        if method!="POST":
            raise Notice("Método no disponible.",405)
        kind=(form.get("kind") or "").strip()
        if not kind:
            raise Notice("Selecciona una clasificación válida.")
        sel=form.get("selection")
        if not isinstance(sel,list) or not 1<=len(sel)<=2000:
            raise Notice("Selecciona al menos una incidencia.")
        ids=[]
        for item_sel in sel:
            if isinstance(item_sel,dict) and str(item_sel.get("id","")).isdigit():
                ids.append(int(item_sel["id"]))
        ids=list(dict.fromkeys(ids))
        if not ids:
            raise Notice("Selección inválida.")
        targets=[]
        kind_name=""
        for iid in sorted(ids):
            if not routing_policy.can_view_issue(db,uid,admin,iid,archived=True):
                continue
            incident_merge.writable(db,iid,Notice)
            row=db.one("""SELECT i.*,COALESCE(c.area,'') AS area,COALESCE(c.kind,'') AS kind
                FROM issues i LEFT JOIN issue_class c ON c.issue=i.id WHERE i.id=?""",iid)
            if not row or not routing_policy.can_view_issue(db,uid,admin,iid):
                continue
            area=(row["area"] or "").strip()
            if not area:
                raise Notice("Todas las incidencias seleccionadas deben tener un área asignada.")
            if not admin and not routing_policy.can_manage_area(db,uid,False,area):
                raise Notice("No tienes permiso para clasificar incidencias del área "+area+".",403)
            avail=sla_catalog.available(db,row["project"],area)
            match_kind=next((r for r in avail if r["code"]==kind),None)
            if not match_kind:
                raise Notice(f"La clasificación seleccionada no pertenece al área {area}.")
            if not kind_name:
                kind_name=match_kind["name"]
            targets.append((row,area))
        if not targets:
            raise Notice("No hay incidencias disponibles para clasificar.")
        updated_ids=[]
        sla_map={}
        for row,area in targets:
            iid=row["id"]
            new_ts=max(now,(row["updated"] or 0)+1)
            db.run("""INSERT INTO issue_class(issue,kind,area) VALUES(?,?,?)
                ON CONFLICT(issue) DO UPDATE SET kind=excluded.kind,area=excluded.area""",iid,kind,area)
            sla_catalog.update(db,dict(row),area,kind,row["state"],uid,now,Notice)
            db.run("UPDATE issues SET updated=? WHERE id=?",new_ts,iid)
            ev=db.one("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?) RETURNING id",
                      iid,uid,f"Clasificación: {kind_name} (acción masiva)",now)
            if ev:
                db.run("INSERT INTO internal_events VALUES(?)",ev["id"])
            updated_ids.append(iid)
            sla_map[str(iid)]=sla_catalog.view_clock(sla_catalog.snapshot(db,iid),area,row["state"],now)
        env["desk.action"]=f"Clasificación masiva ({kind_name}) de {len(updated_ids)} incidencias"
        return 200,[("Content-Type","application/json")],json.dumps({"updated":len(updated_ids),"ids":updated_ids,"kind":kind,"kind_name":kind_name,"slas":sla_map}).encode()
    access_policy.check_module(permissions,path,Notice)
    if path=="/api/admin/funciones":
        if not admin:raise Notice("La configuración de funciones está reservada a Superusuario.",403)
        if method=="GET":return iam.reply(functions_workspace.snapshot(db))
        if method=="POST":
            return iam.reply(functions_workspace.save(db,form,uid,now,PG,env,Notice))
        raise Notice("Método no disponible.",405)
    if iam_api:
        return iam.api(db,env,path,method,form,user,now,PG,Notice)
    access_policy.route(permissions,path,method,Notice)
    if path=="/roles":
        if not admin:
            raise Notice("Solo administración puede configurar roles y permisos.",403)
        if method=="POST":
            target=permission_editor.save(db,form,uid,now,PG,env,Notice)
            return redirect("/roles?"+urlencode(dict(kind=form["kind"],target=target,guardado=1)))
        params=parse_qs(env.get("QUERY_STRING",""))
        matrix=permission_editor.state(db,params.get("kind",["role"])[-1],params.get("target",[""])[-1],Notice)
        # Shared context is assembled below so the standard navigation stays available.
    active_priorities=iam_catalogs.priorities(db)
    ctx["priorities"]=active_priorities
    ctx["priority_colors"]={r["name"]:r["color"] for r in db.rows("SELECT name,color FROM iam_priority_config")}
    ctx["active_priorities"]=active_priorities
    ctx["default_priority"]=iam_catalogs.default_priority(db)
    ctx["permissions"]=permissions
    ctx["initial_classifier"]=routing_policy.initial_classifier(permissions)
    ctx["portal_widgets"]=True
    ctx["admin"]=admin
    ctx["root_role"]=superuser.root_role(db)
    ctx["tour"]=guided_tour.context(db,uid,session["csrf"],permissions,user["role"],admin)
    ctx["menu_items"],menu_options=navigation.choices(db,uid,permissions)
    ctx["home_tab"]=parse_qs(env.get("QUERY_STRING","")).get("tab",["panel"])[0]
    if path=="/" and "tab" in parse_qs(env.get("QUERY_STRING","")):
        tab=ctx["home_tab"]
        if tab in access_policy.HOME:
            access_policy.require(permissions,access_policy.HOME[tab],Notice)
    ctx["own_photo"]=bool(db.one("SELECT uid FROM profile_photos WHERE uid=?",uid))
    if path=="/operacion-en-vivo":
        area=parse_qs(env.get("QUERY_STRING","")).get("area",[""])[0]
        return page("operations_live.html",**ctx,ops=operations_live.snapshot(db,now,area))
    if path=="/health-center":
        return page("health_center.html",**ctx)
    if path=="/incidencias/importar-zoho":
        if not permissions["admin_import"]:raise Notice("No tienes permiso para importar incidencias.",403)
        if method=="GET":return page("importar_zoho.html",**ctx,planned=None,imported=None)
        if len(files)!=1 or not files[0][0].lower().endswith(".csv"):raise Notice("Adjunta un único archivo CSV.")
        data=files[0][1]
        fingerprint=hashlib.sha256(data).hexdigest()
        planned=zoho_import.plan(db,zoho_import.parse(data,Notice),Notice)
        if form.get("action")=="importar":
            if form.get("confirm")!="IMPORTAR" or form.get("fingerprint")!=fingerprint:
                raise Notice("Vuelve a cargar el mismo archivo de la vista previa y confirma IMPORTAR.")
            count,planned=zoho_import.apply(db,planned,uid,now,Notice)
            env["desk.action"]="Importación histórica de Zoho: "+str(count)
            return page("importar_zoho.html",**ctx,planned=planned,imported=count,fingerprint=fingerprint)
        return page("importar_zoho.html",**ctx,planned=planned,imported=None,fingerprint=fingerprint)
    if path=="/roles":
        return page("roles_global.html" if matrix["kind"]=="all" else "roles.html",**ctx,matrix=matrix,saved=params.get("guardado")==["1"])
    if path=="/ayuda":
        if method!="GET":raise Notice("Método no disponible.",405)
        return page("ayuda.html",**ctx,articles=help_center.visible(permissions),ai_enabled=permissions.get("help_ai",False) and help_center.configured())
    if path=="/api/ayuda":
        if method!="POST":raise Notice("Método no disponible.",405)
        if set(form)-{"question","csrf"}:raise Notice("Consulta de ayuda inválida.")
        question=help_center.validate(form.get("question"),Notice)
        use_ai=bool(permissions.get("help_ai",False) and help_center.configured())
        # Persist limits before network calls; never hold database locks during AI requests.
        allowed=security.consume(db,"help:user:"+str(uid),6,60,now)
        if use_ai and allowed:
            allowed=(security.consume(db,"help:daily:"+str(uid),30,86400,now) and
                     security.consume(db,"help:global",300,86400,now))
        db.conn.commit()
        if not allowed:
            return 429,[("Content-Type","application/json"),("Retry-After","60")],json.dumps({"error":"Límite de consultas alcanzado. Puedes consultar los procedimientos del manual."}).encode()
        env["desk.action"]="Consulta de ayuda"
        return iam.reply(help_center.reply(question,permissions,use_ai))
    if path=="/menu-lateral":
        if method=="POST":
            navigation.save(db,uid,permissions,form.get("menu_order",""),form.get("action")=="reset",Notice)
            return redirect("/menu-lateral")
        selected=[item["key"] for item in ctx["menu_items"]]
        ordered=ctx["menu_items"]+[item for item in menu_options if item["key"] not in selected]
        return page("menu_lateral.html",**ctx,menu_options=ordered,selected_menu=selected)
    if path=="/seguridad":
        if not permissions["admin_security"]:
            raise Notice("Solo administración puede consultar la auditoría de seguridad.",403)
        if method=="POST":
            if form.get("action")!="replace_mfa" or not security.mfa_required(db,user):
                raise Notice("Acción no disponible.")
            if not security.consume(db,"mfa-replace:"+str(uid),5,600,now):
                security.audit(db,env,now,"reemplazo_mfa","limitado",uid)
                return 429,[("Retry-After","600")],b"Demasiados intentos."
            if PG:
                user=db.one("SELECT * FROM users WHERE id=? FOR UPDATE",uid)
            factor=security.check_factor(db,uid,form.get("code","").strip(),now) if iam.verify_password(user["password"],form.get("password","")) else None
            if factor:
                new_session(None)
                security.begin(db,issued_key,user,now,replace=True)
                security.audit(db,env,now,"reemplazo_mfa","pendiente",uid)
                return redirect("/mfa")
            security.audit(db,env,now,"reemplazo_mfa","denegado",uid)
            ctx["error"]="Verifica tu contraseña y un código vigente no utilizado, o un código de recuperación."
        events=db.rows("""SELECT e.*,u.name FROM security_events e LEFT JOIN users u ON u.id=e.uid
            ORDER BY e.stamp DESC,e.id DESC LIMIT 200""")
        return page("seguridad.html",**ctx,events=events,mfa_enabled=security.mfa_required(db,user),recovery_count=db.one("SELECT COUNT(*) AS n FROM security_recovery WHERE uid=?",uid)["n"])
    if path == "/api/presence/heartbeat" and method=="POST":
        age=form.get("age")
        tab=form.get("tab","")
        if not isinstance(tab,str) or not re.fullmatch(r"[a-f0-9-]{36}",tab) or type(age) is not int or not 0<=age<=601:
            raise Notice("Actividad inválida.")
        db.run("""INSERT INTO triage_presence VALUES(?,?,?,?) ON CONFLICT(session_key,tab) DO UPDATE SET
                  seen=excluded.seen,active=CASE WHEN excluded.active>=excluded.seen-600
                  THEN excluded.active ELSE 0 END""",key,tab,now,now-age if age<=600 else 0)
        __import__("operations_live").observe(db,key,form.get("module"),age,now)
        if permissions["manage"] and permissions["ticket_chat"] and permissions["respond"] and not permissions["notifications"]:
            db.run("""INSERT INTO support_presence(uid,stamp) VALUES(?,?) ON CONFLICT(uid) DO UPDATE SET stamp=excluded.stamp""",uid,now)
            portal_chat.dispatch(db,now,agent=uid)
        return triage.response({"ok":True})
    if path == "/api/incidencias/presencia-areas" and method=="GET":
        return triage.response(triage.directory(db,uid,admin,now))
    photo_route=re.fullmatch(r"/perfil/foto/([1-9][0-9]{0,8})",path)
    if photo_route and method=="GET":
        photo=db.one("SELECT content FROM profile_photos WHERE uid=?",int(photo_route[1]))
        if not photo:
            raise Notice("Foto no disponible.",404)
        return 200,[("Content-Type","image/webp")],bytes(photo["content"])
    if path=="/perfil":
        if method=="GET":
            return page("perfil.html",**ctx, presets=(*range(1,13),14))
        if form.get("action")=="remove":
            db.run("DELETE FROM profile_photos WHERE uid=?",uid)
        else:
            if "preset" in form:
                preset = form["preset"]
                if preset not in {str(i) for i in (*range(1,13),14)}:
                    raise Notice("Selecciona un avatar de la galería.")
                photo = (ROOT/"static"/f"avatar-pack-{preset}.webp").read_bytes()
            else:
                if len(files)!=1:
                    raise Notice("Selecciona una foto de perfil.")
                try:
                    photo=avatars.normalize(files[0][1])
                except ValueError as exc:
                    raise Notice(str(exc))
            db.run("""INSERT INTO profile_photos VALUES(?,?) ON CONFLICT(uid)
                DO UPDATE SET content=excluded.content""",uid,photo)
        return redirect(path)
    if path in ("/notificaciones","/notificaciones/contador"):
        cursor=db.one("SELECT seen_at FROM notification_cursor WHERE uid=?",uid)
        seen=cursor["seen_at"] if cursor else 0
        if method=="POST" and path=="/notificaciones":
            stamp=form.get("through","")
            if not re.fullmatch(r"[0-9]{1,12}",stamp):
                raise Notice("Actualiza las notificaciones.")
            db.run("""INSERT INTO notification_cursor VALUES(?,?) ON CONFLICT(uid) DO UPDATE
                SET seen_at=excluded.seen_at WHERE notification_cursor.seen_at<excluded.seen_at""",
                uid,min(now,int(stamp)))
            return redirect(path)
        if method!="GET":
            raise Notice("Método no disponible.",405)
        if path.endswith("/contador") and permissions["manage"] and permissions["ticket_chat"] and permissions["respond"]:
            db.run("""INSERT INTO support_presence(uid,stamp) VALUES(?,?) ON CONFLICT(uid)
                DO UPDATE SET stamp=excluded.stamp WHERE support_presence.stamp < excluded.stamp-25""",uid,now)
            portal_chat.dispatch(db,now,agent=uid)
        alerts=notifications.browser_feed(db,uid,admin,permissions["manage"] and permissions["tickets"],permissions["slack"],now)
        unread=sum(a["stamp"]>seen for a in alerts)
        if path.endswith("/contador"):
            return 200,[("Content-Type","application/json")],json.dumps({
                "new_issue":notifications.latest_new_issue(db,uid,admin,permissions["manage"] and permissions["tickets"] and permissions["notifications"]),"count":unread,"direct":sum(a["kind"]=="direct" and a["stamp"]>seen for a in alerts),"latest":f"{alerts[0]['kind']}:{alerts[0]['id']}:{alerts[0]['stamp']}" if unread else ""
            }).encode()
        return page("notificaciones.html",**ctx,alerts=alerts,unread=unread,
                    groups=notifications.grouped_browser(db,alerts,seen),
                    pending=notifications.operational_pending(db,uid,admin,permissions["manage"] and permissions["tickets"]),
                    through=alerts[0]["stamp"] if alerts else seen,seen=seen)
    staff_file=re.fullmatch(r"/chat-interno/archivo/([1-9][0-9]{0,9})",path)
    if staff_file and method=="GET":
        file=db.one("""SELECT f.filename,f.content FROM staff_chat_files f JOIN staff_messages m ON m.id=f.message
            WHERE f.id=? AND (m.sender=? OR m.recipient=?)""",int(staff_file[1]),uid,uid) if permissions["slack"] else None
        if not file:
            raise Notice("Archivo no disponible.",404)
        return 200,[("Content-Type","application/octet-stream"),
            ("Content-Disposition","attachment; filename*=UTF-8''"+quote(file["filename"],safe=""))],bytes(file["content"])
    direct_chat=re.fullmatch(r"/chat-interno(?:/([1-9][0-9]{0,8}))?",path)
    if path=="/slack" and method=="GET":
        return redirect("/chat-interno")
    if direct_chat:
        if not permissions["slack"]:
            raise Notice("No tienes acceso al chat interno.",403)
        people=db.rows("""SELECT u.id,u.name,u.role,u.department,u.department_id,d.name AS department_name,d.active AS department_active,
            EXISTS(SELECT 1 FROM sessions s WHERE s.uid=u.id AND s.expires>?) AS active_session,
            (SELECT COUNT(*) FROM staff_messages sm WHERE sm.sender=u.id AND sm.recipient=?
             AND sm.stamp>COALESCE((SELECT seen_at FROM notification_cursor WHERE uid=?),0)) AS unread,
            EXISTS(SELECT 1 FROM profile_photos a WHERE a.uid=u.id) AS has_photo FROM users u
            LEFT JOIN iam_departments d ON d.id=u.department_id WHERE u.id<>? AND u.password<>'disabled' AND u.active=1
            ORDER BY u.name,u.id""",now,uid,uid,uid)
        people=[person for person in people if iam_catalogs.effective(db,person["id"],person["role"])["slack"]]
        live = triage.presence(db,now)
        departments={r["name"].casefold():r["name"] for r in db.rows("SELECT name FROM iam_departments WHERE active=1")}
        people = [dict(person,presence=live.get(person["id"],"offline"),
                       presence_label=triage.LABELS[live.get(person["id"],"offline")],
                       department_group=(person["department_name"] if person["department_active"] else None) if person["department_id"] else departments.get((person["department"] or "").strip().casefold())) for person in people]
        for person in people:
            person["department_group"]=person["department_group"] or ("Administración" if person["role"]=="Administrador" else "Sin departamento")
        people.sort(key=lambda p:(p["department_group"].casefold(),p["name"].casefold(),p["id"]))
        contact=None
        messages=[]
        attachments={}
        assignable=[]
        can_assign=False
        if direct_chat[1]:
            contact=next((person for person in people if person["id"]==int(direct_chat[1])),None)
            if not contact:
                raise Notice("Conversación no disponible.",404)
            recipient=contact["id"]
            assignment_scope=""" FROM issues i LEFT JOIN issue_folios f ON f.issue=i.id
                WHERE i.state NOT IN ('Resuelta','Cerrada')
                AND NOT EXISTS(SELECT 1 FROM archived_projects a WHERE a.project=i.project)
                AND EXISTS(SELECT 1 FROM members m WHERE m.project=i.project AND m.uid=?)"""
            args=[recipient]
            assignment_scope+=" AND "+visibility
            args.extend(visibility_args)
            chat_directory=triage.directory(db,uid,admin,now)
            eligible_pairs={(a,int(u["project"])) for a,users in chat_directory["users"].items() for u in users if u["id"]==str(recipient)}
            can_assign=bool(permissions["assign"] and eligible_pairs)
            # Presence is informative only: assignment eligibility never depends on a live session.
            # Ordinary agents cannot manually assign an incident before its initial classification.
            if not routing_policy.initial_classifier(permissions):
                assignment_scope+=" AND EXISTS(SELECT 1 FROM issue_class c WHERE c.issue=i.id AND TRIM(c.area)<>\x27\x27 AND TRIM(c.kind)<>\x27\x27)"
            if eligible_pairs:
                conditions=[]
                for a,pid in sorted(eligible_pairs):
                    conditions.append("(i.project=? AND EXISTS(SELECT 1 FROM issue_class c WHERE c.issue=i.id AND c.area=?))")
                    args.extend((pid,a))
                assignment_scope+=" AND ("+" OR ".join(conditions)+")"
            else:
                assignment_scope+=" AND 1=0"
            issue_fields="SELECT i.id,i.title,i.updated,i.state,i.assignee,COALESCE(f.folio,'#'||CAST(i.id AS TEXT)) AS folio"
            if permissions["assign"] and method=="GET":
                assignable=db.rows(issue_fields+assignment_scope+" ORDER BY i.updated DESC,i.id DESC LIMIT 20",*args)
            if method=="POST" and form.get("assignment"):
                access_policy.require(permissions,"assign",Notice)
                iid=number(form,"assignment")
                issue=db.one(issue_fields+assignment_scope+" AND i.id=?",*args,iid)
                if not issue:
                    raise Notice("La incidencia ya no está disponible para asignar a esta persona.",404)
                incident_merge.writable(db,iid,Notice)
                result=db.run("""UPDATE issues SET assignee=?,state=CASE WHEN state='Nueva' THEN 'En atención' ELSE state END,updated=? WHERE id=? AND updated=?
                    AND state NOT IN ('Resuelta','Cerrada')
                    AND EXISTS(SELECT 1 FROM members m WHERE m.project=issues.project AND m.uid=?)""",
                    recipient,max(now,issue["updated"]+1),iid,issue["updated"],recipient)
                if not result.rowcount:
                    raise Notice("La incidencia cambió. Actualiza la conversación.",409)
                message=db.one("INSERT INTO staff_messages(sender,recipient,body,stamp) VALUES(?,?,?,?) RETURNING id",
                               uid,recipient,"Incidencia asignada: "+issue["folio"]+" · "+issue["title"],now)["id"]
                db.run("INSERT INTO staff_chat_assignments VALUES(?,?)",message,iid)
                db.run("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?)",
                       iid,uid,"Responsable: "+contact["name"]+("\nEstado: Nueva → En atención" if issue["state"]=="Nueva" else ""),now)
                maildesk.queue_update(db,iid,issue["state"],"En atención" if issue["state"]=="Nueva" else issue["state"],
                    ["Responsable: "+contact["name"]] if issue["assignee"]!=recipient else [])
                env["desk.action"]="Asignación desde chat"
                return redirect(path)
            if method=="POST":
                portal_chat.limit(db,f"staff-chat:{uid}",50,600,Notice)
                body=value(form,"message",2000,not files)
                message=db.one("INSERT INTO staff_messages(sender,recipient,body,stamp) VALUES(?,?,?,?) RETURNING id",
                               uid,recipient,body,now)["id"]
                for filename,data in files:
                    db.run("INSERT INTO staff_chat_files(message,filename,content) VALUES(?,?,?)",message,filename,data)
                env["desk.action"]="Mensaje interno"
                return redirect(path)
            messages=db.rows("""SELECT m.id,m.sender,m.body,m.stamp,a.issue FROM staff_messages m LEFT JOIN staff_chat_assignments a ON a.message=m.id
                WHERE (m.sender=? AND m.recipient=?) OR (m.sender=? AND m.recipient=?) ORDER BY m.id DESC LIMIT 100""",
                uid,recipient,recipient,uid)[::-1]
            if agent:
                messages=[m for m in messages if not m["issue"] or routing_policy.can_view_issue(db,uid,admin,m["issue"])]
            if messages:
                ids=[m["id"] for m in messages]
                placeholders=",".join("?" for _ in ids)
                for f in db.rows(f"SELECT id,message,filename FROM staff_chat_files WHERE message IN ({placeholders}) ORDER BY id",*ids):
                    attachments.setdefault(f["message"],[]).append(f)
        elif method!="GET":
            raise Notice("Selecciona un destinatario.")
        return page("chat_interno.html",**ctx,people=people,contact=contact,messages=messages,attachments=attachments,assignable=assignable,can_assign=can_assign)
    if path in ("/reportes","/reportes/excel","/api/reportes/bi-data","/reportes/exportar-excel-bi") and not permissions["reports"]:
        raise Notice("No tienes acceso a Reportes.",403)
    scope = "" if global_operations else " WHERE p.id IN (SELECT project FROM members WHERE uid=?)"
    args = () if global_operations else (uid,)
    issue_scope=" WHERE "+visibility
    projects = db.rows("SELECT p.*,u.name AS responsible,pc.client AS client_key FROM projects p LEFT JOIN project_clients pc ON pc.project=p.id JOIN users u ON u.id=p.owner"+scope+(" AND " if scope else " WHERE ")+"NOT EXISTS(SELECT 1 FROM archived_projects a WHERE a.project=p.id) ORDER BY p.name", *args)
    allowed = {p["id"] for p in projects}
    ctx.update(projects=projects, admin=admin)
    staff = db.rows("SELECT id,name,role,department FROM users WHERE password<>'disabled' AND active=1 ORDER BY name") if any(permissions[k] for k in ("admin_global","admin_catalogs","admin_projects","admin_academy")) else []
    if path=="/funciones":
        if not admin:raise Notice("La configuración de funciones está reservada a Superusuario.",403)
        if method!="GET":raise Notice("Método no disponible.",405)
        return page("funciones.html",**ctx)
    if path=="/configuracion-general":
        if method!="GET":raise Notice("Método no disponible.",405)
        cards=[]
        if admin:cards.append(dict(label="Funciones",icon="list-checks",tone="indigo",href="/funciones",count=len(access_policy.PERMISSIONS)))
        if permissions.get("admin_users"):
            counts=iam.public_state(db,uid,now)["kpis"]
            for key,label,icon,tone,href in (
                ("users","Usuarios","users","blue","/control-de-acceso?tab=usuarios"),
                ("roles","Roles","shield-check","violet","/control-de-acceso?tab=roles"),
                ("departments","Departamentos","building","amber","/control-de-acceso?tab=departamentos"),
                ("clients","Clientes","network","green","/control-de-acceso/clientes")):
                if key=="roles" and not (admin or user["role"]=="Administrador"):continue
                if key=="clients" and not permissions.get("projects"):continue
                cards.append(dict(label=label,icon=icon,tone=tone,href=href,count=counts.get(key,0)))
        elif permissions.get("projects"):
            hidden={x["project"] for x in db.rows("SELECT project FROM intake_projects WHERE channel IN (?,?)","public","mail")}
            cards.append(dict(label="Clientes",icon="network",tone="green",href="/proyectos",count=sum(p["id"] not in hidden and p["name"].strip().lower() not in ("mesa de ayuda por correo","mesa de ayuda pública") for p in projects)))
        if admin or user["role"] in ("Administrador","Supervisor"):
            if admin or user["role"]=="Administrador" or routing_policy.actor_department(db,uid):
                cs=classification_workspace.scope(db,uid,user["role"],admin,Notice)
                records=classification_workspace.view(db,cs)["records"]
                cards.append(dict(label="Clasificaciones",icon="tags",tone="cyan",href="/clasificaciones",count=sum(not x["archived"] for x in records)))
        for permission,label,icon,tone,href in (
            ("admin_users","Prioridades y SLA","timer","rose","/control-de-acceso?tab=prioridades"),
            ("templates","Plantillas","files","indigo","/plantillas"),
            ("admin_mail","Buzones","mail","cyan","/outlook"),
            ("admin_security","Seguridad","shield-check","violet","/seguridad"),
            ("profile","Preferencias","user-check","blue","/perfil"),
            ("reports","Reportes BI","chart-column","teal","/reportes")):
            if permissions.get(permission):
                cards.append(dict(label=label,icon=icon,tone=tone,href=href,count=None))
        if admin:
            cards.append(dict(label="ASIT Health Center",icon="heart-pulse",tone="teal",href="/health-center",count=None))
        if permissions.get("help",False):
            cards.append(dict(label="Centro de ayuda IA",icon="bot",tone="cyan",href="/ayuda",count=None))
        return page("configuracion_general.html",**ctx,settings_cards=cards)
    if path == "/clasificaciones/cierre":
        if not (admin or user["role"]=="Administrador"):
            raise Notice("Solo administración puede gestionar catálogos de cierre.",403)
        if method=="POST":
            if PG:
                db.one("SELECT pg_advisory_xact_lock(71833424)")
            closure_catalog.manage_option(db,form,Notice)
            env["desk.action"]="Actualizar catálogo de cierre"
            return redirect(path)
        show_inactive=parse_qs(env.get("QUERY_STRING","")).get("inactivas",["0"])[-1]=="1"
        return page("catalogo_cierre.html",**ctx,options=closure_catalog.options(db,not show_inactive),show_inactive=show_inactive,
                    departments=closure_catalog.department_options(db),canonical_clients=CLIENTS)
    if path in ("/clasificaciones","/clasificaciones/carga-masiva"):
        scope=classification_workspace.scope(db,uid,user["role"],admin,Notice)
        if path.endswith("/carga-masiva"):
            if not scope["global"]:raise Notice("Carga masiva reservada a administración.",403)
            if method!="GET":raise Notice("Método no disponible.",405)
            return page("clasificaciones_bulk.html",**ctx)
        if method=="POST":
            if PG:db.one("SELECT pg_advisory_xact_lock(71833423)")
            action=form.get("action","")
            classification_workspace.authorize(db,scope,form,Notice)
            if action=="hierarchy_seed":
                sla_catalog.seed(db)
            elif action in ("bulk_preview","bulk_import"):
                result=classification_workspace.bulk(db,form,active_priorities,Notice,action=="bulk_preview")
                env["desk.action"]="Validar carga de clasificaciones" if action=="bulk_preview" else "Importar clasificaciones"
                return iam.reply(result)
            elif action in ("hierarchy_save","hierarchy_archive"):
                sla_catalog.save(db,form,active_priorities,Notice)
            else:
                classification_catalog.save(db,form,projects,staff,active_priorities,Notice)
            env["desk.action"]="Actualizar clasificación"
            if env.get("HTTP_ACCEPT")=="application/json":
                return iam.reply(classification_workspace.view(db,scope))
            return redirect(path)
        if method!="GET":raise Notice("Método no disponible.",405)
        params=parse_qs(env.get("QUERY_STRING",""))
        hierarchy=classification_workspace.view(db,scope)
        if params.get("editar") and not any(c["code"]==params["editar"][-1] for c in hierarchy["records"]):
            raise Notice("Clasificación no disponible.",404)
        return page("clasificaciones.html",**ctx,query=params.get("q",[""])[-1],
                    units=classification_catalog.UNITS,intervals=classification_catalog.ALERTS,
                    hierarchy=hierarchy,classification_global=scope["global"])
    if path=="/outlook/correlacion":
        if not permissions["admin_mail"] or not (admin or user["role"]=="Administrador"):
            raise Notice("Solo administración puede revisar la correlación de correos.",403)
        if method=="POST":
            try:
                if PG:db.one("SELECT pg_advisory_xact_lock(71833421)")
                maildesk.mail_correlation.resolve_review(db,form.get("message",""),form.get("decision",""))
            except ValueError as exc:
                raise Notice(str(exc))
            env["desk.action"]="Resolución administrativa de correlación de correo"
            return redirect("/outlook/correlacion")
        return page("mail_correlation.html",reviews=maildesk.mail_correlation.review_rows(db),**ctx)
    if path in ("/outlook","/outlook/regreso"):
        if not permissions["admin_mail"]:
            raise Notice("Solo administración puede conectar el buzón.",403)
        if path=="/outlook" and method=="GET" and (admin or user["role"]=="Administrador"):
            ctx["correlation_review_count"]=db.one("SELECT COUNT(*) AS n FROM mail_correlation_review")["n"]
        return outlook.route(db,path,method,key,parse_qs(env.get("QUERY_STRING","")),ctx,page,redirect,Notice,maildesk.graph,form=form)
    if path=="/outlook/directorio/plantilla" and method=="GET":
        if not permissions["admin_mail"]:
            raise Notice("Solo administración puede gestionar el directorio de correos.",403)
        return 200,[("Content-Type","text/csv; charset=utf-8"),
            ("Content-Disposition",'attachment; filename="directorio_correos_plantilla.csv"')],maildesk.contacts_template_csv()
    if path=="/outlook/directorio" and method=="POST":
        if not permissions["admin_mail"]:
            raise Notice("Solo administración puede gestionar el directorio de correos.",403)
        action=form.get("action","import")
        if action=="import":
            if not files:
                raise Notice("Selecciona un archivo .csv o .xlsx para subir.")
            filename,blob=files[0]
            try:
                stats=maildesk.import_contacts(db,filename,blob,replace=form.get("replace")=="1")
            except ValueError as exc:
                raise Notice(str(exc))
            env["desk.action"]="Importación de directorio de correos ("+str(stats["imported"])+")"
            return redirect(f"/outlook?dir_ok={stats['imported']}&dir_skip={stats['skipped']}")
        if action=="add":
            raw_email=form.get("email","").strip()
            clean_email=maildesk.copy_address(db,raw_email,"")
            if not clean_email:
                raise Notice("Ingresa un correo electrónico válido.")
            clean_name=maildesk.display_requester_name(form.get("name",""))
            db.run("""INSERT INTO mail_contacts(email,name,updated) VALUES(?,?,?)
                ON CONFLICT(email) DO UPDATE SET name=excluded.name, updated=excluded.updated""",
                clean_email.lower(),clean_name,now)
            env["desk.action"]="Alta en directorio de correos"
            return redirect("/outlook?dir_msg=Contacto+guardado+en+el+directorio.")
        if action=="delete":
            target_email=form.get("email","").strip().lower()
            if target_email:
                db.run("DELETE FROM mail_contacts WHERE email=?",target_email)
            return redirect("/outlook?dir_msg=Contacto+eliminado+del+directorio.")
        if action=="clear":
            db.run("DELETE FROM mail_contacts")
            env["desk.action"]="Vaciado de directorio de correos"
            return redirect("/outlook?dir_msg=Se+vaci%C3%B3+el+directorio+de+correos.")
        raise Notice("Acción no disponible.")
    if path=="/plantillas/imagen":
        if method!="POST":
            raise Notice("Método no disponible.",405)
        if not files:
            raise Notice("Selecciona o pega una imagen PNG, JPG, GIF o WebP.")
        fname,blob=files[0]
        mime,_ext=workflow.template_image_mime(blob)
        if not mime:
            raise Notice("Formato no compatible. Usa una imagen PNG, JPG, GIF o WebP.")
        if len(blob)>1500000:
            raise Notice("La imagen de firma puede pesar hasta 1.5 MB.")
        count_row=db.one("SELECT COUNT(*) AS n FROM personal_template_images WHERE uid=?",uid)
        if (count_row["n"] if count_row else 0)>=30:
            raise Notice("Alcanzaste el máximo de 30 imágenes guardadas en plantillas.")
        img_id=db.one("""INSERT INTO personal_template_images(uid,filename,mime,content,stamp)
            VALUES(?,?,?,?,?) RETURNING id""",uid,fname,mime,blob,now)["id"]
        db.conn.commit()
        return 200,[("Content-Type","application/json")],json.dumps({"ok":True,"id":img_id,"url":f"/plantillas/imagen/{img_id}","filename":fname}).encode()
    tpl_img=re.fullmatch(r"/plantillas/imagen/([1-9][0-9]{0,9})",path)
    if tpl_img and method=="GET":
        row=db.one("SELECT filename,mime,content FROM personal_template_images WHERE id=? AND uid=?",int(tpl_img[1]),uid)
        if not row:
            raise Notice("Imagen no disponible.",404)
        return 200,[("Content-Type",row["mime"]),("Content-Disposition","inline; filename*=UTF-8''"+quote(row["filename"],safe="")),("X-Content-Type-Options","nosniff"),("Cache-Control","private, max-age=86400")],bytes(row["content"])
    if path=="/plantillas":
        import rich_reply
        if method=="POST":
            tpl_action=form.get("action","save")
            if tpl_action=="delete":
                target_name=value(form,"name",80)
                db.run("DELETE FROM personal_templates WHERE uid=? AND name=?",uid,target_name)
                return redirect(path+"?msg=eliminada")
            tpl_name=value(form,"name",80)
            raw_html=form.get("body_html","")
            clean_html,clean_text=("","")
            if raw_html:
                try:
                    clean_html,clean_text=rich_reply.sanitize(raw_html)
                except ValueError as exc:
                    raise Notice(str(exc))
            body_text=(clean_text if clean_html else value(form,"body",4000,False)).strip()
            if not body_text and not clean_html:
                raise Notice("Escribe el texto de la plantilla o inserta una imagen de firma.")
            db.run("""INSERT INTO personal_templates(uid,name,body,body_html) VALUES(?,?,?,?)
                ON CONFLICT(uid,name) DO UPDATE SET body=excluded.body, body_html=excluded.body_html""",
                uid,tpl_name,body_text[:4000],clean_html)
            return redirect(path+"?msg=guardada")
        tpl_msg=parse_qs(env.get("QUERY_STRING","")).get("msg",[""])[0]
        tpl_images=db.rows("SELECT id,filename FROM personal_template_images WHERE uid=? ORDER BY id DESC LIMIT 20",uid)
        return page("plantillas.html",templates=workflow.template_items(db,uid),template_images=tpl_images,tpl_msg=tpl_msg,**ctx)
    route = re.fullmatch(r"/proyectos/([1-9][0-9]*)",path)
    if route:
        pid = int(route[1])
        project = next((p for p in projects if p["id"]==pid),None)
        if not project:
            raise Notice("Proyecto no disponible.",404)
        if method=="GET":
            return page("proyecto.html",project=project,**ctx)
        if not permissions["admin_projects"]:
            raise Notice("No tienes permiso para administrar proyectos.",403)
        if form.get("action")=="delete":
            if form.get("confirm")!="yes":
                raise Notice("Confirma la eliminación del proyecto.")
            db.run("INSERT INTO archived_projects(project) VALUES(?) ON CONFLICT DO NOTHING",pid)
            return redirect("/proyectos")
        name=value(form,"name")
        if db.one("SELECT id FROM projects WHERE name=? AND id<>?", name,pid):
            raise Notice("Ya existe un proyecto con ese nombre.")
        client_key=project["client_key"] or project_client(project["name"]) or project_client(name)
        if client_key:
            db.run("INSERT INTO project_clients VALUES(?,?) ON CONFLICT DO NOTHING",pid,client_key)
        db.run("UPDATE projects SET name=?,description=? WHERE id=?",name,value(form,"description",4000,False),pid)
        return redirect(path)
    if path=="/api/tareas":
        access_policy.require(permissions,"tasks",Notice)
        if method=="GET":return iam.reply(personal_tasks.snapshot(db,uid,user["role"]))
        if method=="POST":
            env["desk.action"]="Actualización de tarea personal"
            return iam.reply(personal_tasks.mutate(db,uid,user["role"],form,now,Notice))
        raise Notice("Método no disponible.",405)
    if path=="/api/reportes/mi-desempeno":
        access_policy.require(permissions,"dashboard",Notice)
        if method!="GET":raise Notice("Método no disponible.",405)
        period=parse_qs(env.get("QUERY_STRING","")).get("period",["today"])[-1]
        if period not in personal_performance.PERIODS:raise Notice("Periodo inválido.")
        return iam.reply(personal_performance.snapshot(db,uid,admin,period,now,permissions["manage"]))
    if path=="/api/reportes/preferencias":
        access_policy.require(permissions,"reports",Notice)
        if method=="GET":
            return iam.reply({"settings":bi_dashboard.load(db,uid)})
        if method=="POST":
            env["desk.action"]="Personalización de Reportes BI"
            return iam.reply({"settings":bi_dashboard.save(db,uid,form,Notice)})
        raise Notice("Método no disponible.",405)
    if path=="/reportes/excel" and method=="GET" and bi.report_department(db,uid) is not None:
        access_policy.require(permissions,"export",Notice)
        data=bi.dataset(db,uid,admin,env,now,Notice)
        return 200,[("Content-Type","application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),("Content-Disposition",'attachment; filename="ASIT_DESK_BI.xlsx"')],bi.workbook(data)
    if path in ("/api/reportes/bi-data","/reportes/exportar-excel-bi") and method=="GET":
        if path=="/reportes/exportar-excel-bi":
            access_policy.require(permissions,"export",Notice)
            fmt=parse_qs(env.get("QUERY_STRING","")).get("entrega",[""])[-1]
            if fmt:
                access_policy.require(permissions,"export",Notice)
                import bi_delivery
                mime,filename,content=bi_delivery.deliver(db,uid,admin,env,now,Notice,fmt)
                return 200,[("Content-Type",mime),("Content-Disposition",'attachment; filename="'+filename+'"'),("Cache-Control","no-store")],content
        data=bi.dataset(db,uid,admin,env,now,Notice)
        if path.startswith("/api/"):
            return iam.reply(data)
        return 200,[("Content-Type","application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
            ("Content-Disposition",'attachment; filename="ASIT_DESK_BI.xlsx"')],bi.workbook(data)
    lesson=re.fullmatch(r"/api/academia/lecciones/([1-9][0-9]{0,8})/progreso",path)
    if lesson and method=="POST":
        return iam.reply(academy.progress(db,uid,permissions["admin_academy"],int(lesson[1]),form,now,Notice,PG))
    if path=="/manuales":
        if method=="POST":
            if not permissions["admin_academy"]:
                raise Notice("No tienes permiso para cargar manuales.",403)
            paths=manual_catalog.paths_for(files,form,Notice)
            folder=form.get("folder")=="1"
            title=paths[0].split("/")[0] if folder else value(form,"title")
            gid=db.one("INSERT INTO manual_groups(name,shared) VALUES(?,0) RETURNING id",title)["id"]
            manual_catalog.audience(db,gid,form,staff,Notice)
            academy.metadata(db,gid,form,Notice)
            for rel,(filename,data) in zip(paths,files):
                try:
                    mime,preview=manuals.prepare(filename,data,Notice)
                except Notice as exc:
                    raise Notice(rel+" · "+exc.message,exc.status)
                mid=db.one("INSERT INTO manuals(title,filename,mime,content,preview) VALUES(?,?,?,?,?) RETURNING id",filename if folder else title,filename,mime,data,preview)["id"]
                db.run("INSERT INTO manual_paths VALUES(?,?,?)",mid,gid,rel)
            return redirect(path)
        return page("manuales.html",academy=academy.catalog(db,uid,permissions["admin_academy"]),academy_areas=academy.areas(db),compliance=academy.compliance(db) if permissions["admin_academy"] else [],staff=staff,**ctx)
    access=re.fullmatch(r"/manuales/acceso/(-?[1-9][0-9]*)",path)
    if access and method=="POST":
        if not permissions["admin_academy"]:
            raise Notice("No tienes permiso para cambiar accesos de manuales.",403)
        gid=int(access[1])
        if gid<0:
            mid=-gid
            row=db.one("SELECT title,filename FROM manuals WHERE id=?"+(" FOR UPDATE" if PG else ""),mid)
            if not row:
                raise Notice("Manual no disponible.",404)
            existing=db.one("SELECT group_id FROM manual_paths WHERE manual=?",mid)
            if existing:
                gid=existing["group_id"]
            else:
                gid=db.one("INSERT INTO manual_groups(name,shared) VALUES(?,1) RETURNING id",row["title"])["id"]
                db.run("INSERT INTO manual_paths VALUES(?,?,?)",mid,gid,row["filename"])
        if not db.one("SELECT id FROM manual_groups WHERE id=?",gid):
            raise Notice("Carpeta no disponible.",404)
        manual_catalog.audience(db,gid,form,staff,Notice)
        if "academy_area" in form:
            academy.metadata(db,gid,form,Notice)
        return redirect("/manuales")
    route=re.fullmatch(r"/manuales/([1-9][0-9]*)/(ver|descargar)",path)
    if route and method=="GET":
        if not permissions["admin_academy"] and not db.one("SELECT m.id"+manual_catalog.JOINS+"WHERE m.id=? AND "+manual_catalog.VISIBLE,int(route[1]),uid):
            raise Notice("Manual no disponible.",404)
        return manuals.serve(db,int(route[1]),route[2]=="descargar",Notice,env.get("HTTP_RANGE",""))
    if path=="/control-de-acceso/carga-masiva":
        if not admin:raise Notice("Carga masiva reservada a Superusuario.",403)
        if method!="GET":raise Notice("Método no disponible.",405)
        return page("access_bulk.html",**ctx)
    profile_route = re.fullmatch(r"/usuarios/([1-9][0-9]{0,8})",path)
    if profile_route or path in ("/usuarios","/configuraciones/usuarios","/control-de-acceso"):
        if not permissions["admin_users"]:
            raise Notice("Solo administración puede gestionar usuarios.",403)
        if method!="GET":
            raise Notice("Usa el nuevo directorio para gestionar accesos.",405)
        if profile_route:
            return redirect("/usuarios?tab=usuarios&editar="+profile_route[1])
        return page("usuarios.html",**ctx,iam=iam.public_state(db,uid,now))
    if path in ("/proyectos","/control-de-acceso/clientes"):
        access_policy.require(permissions,"projects",Notice)
        if path.startswith("/control-de-acceso/"):access_policy.require(permissions,"admin_users",Notice)
        if method == "POST":
            if not permissions["admin_projects"]:
                raise Notice("Acceso restringido.",403)
            owner = number(form,"owner")
            if not any(x["id"]==owner for x in staff):
                raise Notice("Responsable inválido.")
            p = db.one("INSERT INTO projects(name,description,owner) VALUES(?,?,?) ON CONFLICT(name) DO NOTHING RETURNING id", value(form,"name"),value(form,"description",4000,False),owner)
            if not p:
                raise Notice("Ya existe un proyecto con ese nombre.")
            db.run("INSERT INTO members VALUES(?,?)",p["id"],owner)
            return redirect(path)
        hidden_project_ids={r["project"] for r in db.rows("SELECT project FROM intake_projects WHERE channel IN (?,?)","public","mail")}
        return page("proyectos.html", **ctx, staff=staff,hidden_project_ids=hidden_project_ids)
    if path == "/miembros" and method=="POST" and permissions["admin_projects"]:
        project, member = number(form,"project"), number(form,"member")
        if project not in allowed or not any(x["id"]==member for x in staff):
            raise Notice("Proyecto o integrante inválido.")
        db.run("INSERT INTO members VALUES(?,?) ON CONFLICT DO NOTHING",project,member)
        return redirect("/proyectos")
    if path == "/incidencias/nueva":
        if method=="POST":
            if files:access_policy.require(permissions,"attach",Notice)
            if form.get("area") or form.get("kind") or form.get("assignee"):
                routing_policy.require_initial_classification(permissions,"","",Notice)
            if form.get("area") or form.get("kind"):access_policy.require(permissions,"classify",Notice)
            if form.get("assignee"):access_policy.require(permissions,"assign",Notice)
        if not permissions["create"]:
            raise Notice("No tienes permiso para crear incidencias internas.",403)
        directory=triage.directory(db,uid,admin,now) if permissions["manage"] else {"areas":[],"users":{},"labels":{}}
        if method == "GET":
            # Solo incluir responsables de proyectos activos que el actor puede seleccionar.
            directory["users"]={a:[u for u in people if int(u["project"]) in allowed] for a,people in directory["users"].items()}
            return page("nueva.html", **ctx,assignment_directory=directory,
                        assignment_kinds=classification_workspace.choices(db,allowed,uid,agent) if permissions["manage"] else [])
        project = number(form,"project")
        if project not in allowed:
            raise Notice("Acceso restringido al proyecto.",403)
        selected_project = next(p for p in projects if p["id"] == project)
        project_key = selected_project["client_key"] or project_client(selected_project["name"])
        if client in CLIENTS and project_key not in (None,client):
            raise Notice("El proyecto pertenece a otro cliente.")
        area,kind,assignee,assigned_name,kind_name=triage.initial_assignment(db,form,project,directory,permissions["manage"],Notice)
        if agent and not area:
            area=routing_policy.actor_department(db,uid)
            if not area:
                raise Notice("Tu cuenta no tiene un departamento activo.",403)
        initial_state="En atención" if assignee is not None else STATES[0]
        row = {"id":issue_lifecycle.create(db,project,value(form,"title"),value(form,"impact",4000),choice(form,"priority",active_priorities),initial_state,uid,assignee,now)}
        registration=db.one("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?) RETURNING id",row["id"],uid,"Incidencia registrada.",now)["id"]
        assign_folio(db,row["id"],client if client in CLIENTS else project_key)
        if client in CLIENTS:
            db.run("INSERT INTO issue_clients VALUES(?,?)",row["id"],client)
        if area:
            db.run("INSERT INTO issue_class(issue,kind,area) VALUES(?,?,?)",row["id"],kind,area)
            sla_catalog.update(db,dict(id=row["id"],project=project,state=STATES[0],area="",kind="",priority=form["priority"]),area,kind,initial_state,uid,now,Notice)
            event=db.one("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?) RETURNING id",
                         row["id"],uid,"Área: Sin área → "+area+"\nResponsable: Sin asignar → "+(assigned_name or "Sin asignar")+
                         ("\nClasificación: "+kind_name if kind_name else "")+("\nEstado: Nueva → En atención" if assignee is not None else ""),now)
            db.run("INSERT INTO internal_events VALUES(?)",event["id"])
        save_files(db, row["id"], files,registration)
        maildesk.queue_update(db,row["id"],None,initial_state,
            [x for x in (("Área: "+area) if area else "",("Responsable: "+assigned_name) if assigned_name else "",("Clasificación: "+kind_name) if kind_name else "") if x],created=True)
        return redirect("/incidencias/"+str(row["id"]))
    allowed.update(p["id"] for p in db.rows("SELECT p.id FROM projects p"+scope,*args))
    chat = re.fullmatch(r"/incidencias/([1-9][0-9]{0,8})/chat",path)
    if chat:
        iid = int(chat[1])
        issue = db.one("SELECT project,reporter FROM issues WHERE id=?",iid)
        if not issue or not routing_policy.can_view_issue(db,uid,admin,iid,archived=True) or (not permissions["manage"] and issue["reporter"] != uid):
            raise Notice("Conversación no disponible.",404)
        if method=="POST":
            incident_merge.lock(db,iid)
        if incident_merge.principal(db,iid) is not None and not (
                permissions["manage"] and permissions["ticket_chat"] and incident_merge.has_private_followup(db,iid)):
            raise Notice("Conversación no disponible.",404)
        if method=="POST":
            access_policy.require(permissions,"respond",Notice)
            if files:access_policy.require(permissions,"attach",Notice)
        speaker = ("Equipo · " if permissions["manage"] else "Solicitante · ") + user["name"]
        return portal_chat.conversation(db,iid,speaker,path,ctx,form,method,page,redirect,Notice,files)
    download = re.fullmatch(r"/incidencias/([1-9][0-9]{0,8})/archivos/([1-9][0-9]{0,9})", path)
    if download and method == "GET":
        iid, fid = map(int, download.groups())
        issue = db.one("SELECT project FROM issues WHERE id=?", iid)
        if not issue or not routing_policy.can_view_issue(db,uid,admin,iid,archived=True):
            raise Notice("Archivo no disponible.", 404)
        file = db.one("SELECT filename,content FROM issue_files WHERE issue=? AND id=? AND (?=1 OR id NOT IN(SELECT file FROM internal_files))", iid, fid,int(permissions["manage"]))
        if not file:
            raise Notice("Archivo no disponible.", 404)
        filename = quote(file["filename"], safe="")
        # Preview only passive formats with a matching byte signature; other files download.
        content=bytes(file["content"])
        if parse_qs(env.get("QUERY_STRING","")).get("ver")==["1"]:
            mime=next((m for signature,m in ((b"%PDF-","application/pdf"),(b"\x89PNG\r\n\x1a\n","image/png"),(b"\xff\xd8\xff","image/jpeg"),(b"GIF87a","image/gif"),(b"GIF89a","image/gif")) if content.startswith(signature)),None)
            if not mime and len(content)>=12 and content[:4]==b"RIFF" and content[8:12]==b"WEBP":
                mime="image/webp"
            if mime:
                return 200,[("Content-Type",mime),("Content-Disposition","inline; filename*=UTF-8\x27\x27"+filename)],content
        return 200, [("Content-Type", "application/octet-stream"),
                     ("Content-Disposition", "attachment; filename*=UTF-8''" + filename)], bytes(file["content"])
    issue_query = """SELECT i.*,COALESCE(ic.client,pc.client) AS client_key,f.folio,(SELECT MIN(h.folio) FROM issue_folio_history h WHERE h.issue=i.id) AS historic_folio,p.name AS project_name,u.name AS assigned,r.name AS reported,r.rfc AS reporter_rfc,COALESCE(c.kind,'') AS kind,COALESCE(c.area,'') AS area
                    FROM issues i LEFT JOIN issue_clients ic ON ic.issue=i.id LEFT JOIN issue_folios f ON f.issue=i.id LEFT JOIN issue_class c ON c.issue=i.id JOIN projects p ON p.id=i.project LEFT JOIN project_clients pc ON pc.project=p.id LEFT JOIN users u ON u.id=i.assignee
                    JOIN users r ON r.id=i.reporter"""
    if path=="/incidencias/gestion-masiva":
        import bulk_incidents
        if not permissions["admin_bulk"]:
            raise Notice("No tienes permiso de gestión masiva.",403)
        access_policy.require(permissions,"manage",Notice)
        results=None
        if method=="POST":
            results=bulk_incidents.execute(db,form,issue_query,uid,admin,permissions,STATES,active_priorities,now,Notice)
            env["desk.action"]="Gestión masiva: "+str(sum(r["ok"] for r in results))+" incidencias actualizadas"
        items=db.rows(issue_query+" WHERE "+incident_merge.ACTIVE+" AND i.state NOT IN ('Resuelta','Cerrada') ORDER BY i.updated DESC,i.id DESC LIMIT 100")
        return page("bulk_incidents.html",**ctx,issues=items,results=results,solutions=closure_catalog.directory(db,uid)["solutions"])
    deletion = re.fullmatch(r"/incidencias/([1-9][0-9]{0,8})/eliminar",path)
    if deletion:
        if not permissions["admin_delete"]:
            raise Notice("No tienes permiso para eliminar incidencias.",403)
        iid=int(deletion[1])
        if method=="GET":
            item=db.one(issue_query+" WHERE i.id=?",iid)
            if not item:
                raise Notice("Incidencia no disponible.",404)
            return page("eliminar_incidencia.html",**ctx,item=item,folio=item["folio"] or f"{iid:05d}")
        folio=issue_lifecycle.delete(db,iid,uid,form.get("version",""),form.get("confirmacion",""),
                                     value(form,"motivo",500),now,PG,Notice)
        env["desk.action"]="Eliminación de incidencia "+folio
        return redirect("/incidencias?eliminadas=1")
    quick = re.fullmatch(r"/incidencias/([1-9][0-9]{0,8})/quick-update",path)
    if quick and method=="POST":
        if not permissions["manage"]:
            raise Notice("No tienes permiso para gestionar incidencias.",403)
        iid=int(quick[1])
        if not routing_policy.can_view_issue(db,uid,admin,iid,archived=True):
            raise Notice("Incidencia no disponible.",404)
        incident_merge.writable(db,iid,Notice)
        item=db.one(issue_query+" WHERE i.id=?",iid)
        if not item or not routing_policy.can_view_issue(db,uid,admin,iid):
            raise Notice("Incidencia no disponible.",404)
        if form.get("campo")=="estatus" and not permissions["admin_status"]:
            raise Notice("Solo los administradores pueden cambiar el estado desde la bandeja.",403)
        required={"area":"classify","kind":"classify","responsable":"assign","prioridad":"priority","estatus":"state"}.get(form.get("campo"))
        if required:access_policy.require(permissions,required,Notice)
        env["desk.action"]="Canalización rápida"
        return triage.update(db,item,form,triage.directory(db,uid,admin,now),STATES,active_priorities,uid,now,Notice)
    cc_lookup = re.fullmatch(r"/incidencias/([1-9][0-9]{0,8})/cc-sugerencias",path)
    if cc_lookup and method=="GET":
        iid=int(cc_lookup[1])
        item=db.one(issue_query+" WHERE i.id=?",iid)
        if not item or not routing_policy.can_view_issue(db,uid,admin,iid):
            raise Notice("Incidencia no disponible.",404)
        access_policy.require(permissions,"manage",Notice)
        access_policy.require(permissions,"respond",Notice)
        if item["area"] and not routing_policy.can_manage_area(db,uid,admin,item["area"]):
            raise Notice("No tienes permiso para responder en esta área.",403)
        recipient=maildesk.status_recipient(db,iid)
        params=parse_qs(env.get("QUERY_STRING",""))
        query=params.get("q",[""])[-1]
        if params.get("validate")==["1"]:
            if not recipient:raise Notice("Esta incidencia no tiene correo válido.",400)
            try:matches=maildesk.cc_registered_users(db,query)
            except ValueError as exc:raise Notice(str(exc))
            return iam.reply(dict(blocked=bool(matches),message=maildesk.cc_registered_message(matches) if matches else ""))
        suggestions,corporate,directory_status=maildesk.directory_suggestions(db,item["project"],item["area"],query,recipient,uid) if recipient else ([],False,"unavailable")
        return 200,[("Content-Type","application/json; charset=utf-8"),("Cache-Control","private, no-store")],json.dumps({"suggestions":suggestions,"corporate":corporate,"directory_status":directory_status},ensure_ascii=False).encode()

    match = re.fullmatch(r"/incidencias/([1-9][0-9]{0,8})",path)
    if match:
        iid = int(match[1])
        item = db.one(issue_query+" WHERE i.id=?",iid)
        if not item or not routing_policy.can_view_issue(db,uid,admin,iid,archived=True):
            raise Notice("Incidencia no disponible.",404)
        if method=="POST":
            incident_merge.writable(db,iid,Notice)
        target=incident_merge.principal(db,iid)
        if target is not None:
            internal=int(permissions["manage"])
            archive_events=db.rows("""SELECT e.body,e.stamp,u.name FROM events e JOIN users u ON u.id=e.author
                WHERE e.issue=? AND (?=1 OR NOT EXISTS(SELECT 1 FROM internal_events x WHERE x.event=e.id))
                ORDER BY e.stamp,e.id""",iid,internal)
            archive_messages=db.rows("SELECT speaker,message,stamp FROM issue_chat WHERE issue=? ORDER BY stamp,id",iid) if permissions["ticket_chat"] and (internal or item["reporter"]==uid) else []
            archive_files=db.rows("""SELECT f.id,f.filename FROM issue_files f WHERE f.issue=?
                AND (?=1 OR NOT EXISTS(SELECT 1 FROM internal_files k WHERE k.file=f.id)) ORDER BY f.id""",iid,internal)
            main=db.one("SELECT folio FROM issue_folios WHERE issue=?",target) if routing_policy.can_view_issue(db,uid,admin,target) else None
            return page("incidencia_unida.html",**ctx,item=item,history=archive_events,messages=archive_messages,
                        archives=archive_files,main_id=target if main else None,main=main,
                        private_chat=permissions["manage"] and permissions["ticket_chat"] and incident_merge.has_private_followup(db,iid))
        ctx["merged_folios"]=[
            row for row in db.rows("""SELECT im.duplicate AS id,im.stamp,i.title,f.folio FROM issue_merges im
                JOIN issues i ON i.id=im.duplicate LEFT JOIN issue_folios f ON f.issue=i.id
                WHERE im.principal=? ORDER BY im.stamp,im.duplicate""",iid)
            if permissions["manage"] and routing_policy.can_view_issue(db,uid,admin,row["id"],archived=True)
        ]
        ctx["merge_success"]=bool(ctx["merged_folios"] and parse_qs(env.get("QUERY_STRING","")).get("resultado")==["unida"])
        team = db.rows("""SELECT u.id,u.name FROM users u WHERE
            (u.active=1 AND u.password<>'disabled' AND (u.role=? OR EXISTS(SELECT 1 FROM members m WHERE m.project=? AND m.uid=u.id)))
            OR u.id=? ORDER BY u.name""",superuser.root_role(db),item["project"],item["assignee"])
        manage = permissions["manage"]
        mail = db.one("SELECT address FROM mail_threads WHERE issue=?", iid)
        classification=db.one("SELECT kind,area FROM issue_class WHERE issue=?",iid) or {"kind":"","area":""}
        entries = classification_catalog.records(db)
        detail_directory=triage.directory(db,uid,admin,now)
        allowed_areas=detail_directory["areas"]
        reassignment_areas=[]
        # A one-way handoff is not permission to manage the receiving area.
        agent_handoff=bool(agent and manage and permissions.get("reassign_department") and classification["area"]
            and sla_catalog.normalized_area(classification["area"])==sla_catalog.normalized_area(routing_policy.actor_department(db,uid) or "")
            and item["state"] not in ("Resuelta","Cerrada"))
        if agent_handoff:
            source=sla_catalog.normalized_area(classification["area"])
            reassignment_areas=sorted(a for key,a in routing_policy.active_departments(db).items() if key!=source)
        elif (manage and global_operations and not agent and permissions["state"] and permissions["classify"]
                and item["state"] not in ("Resuelta","Cerrada")
                and (routing_policy.initial_classifier(permissions) or routing_policy.is_classified(classification["area"],classification["kind"]))):
            source=sla_catalog.normalized_area(classification["area"] or "")
            can_reclassify=routing_policy.initial_classifier(permissions)
            reassignment_areas=[a for a in allowed_areas if sla_catalog.normalized_area(a)!=source
                and (can_reclassify or any(r["code"]==classification["kind"] for r in sla_catalog.available(db,item["project"],a)))]
        if method=="POST" and manage and classification["area"] and not routing_policy.can_manage_area(db,uid,admin,classification["area"]):
            raise Notice("Solo el departamento responsable puede modificar esta incidencia.",403)
        kinds = {r["code"]:r["name"] for r in sla_catalog.all_records(db) if not r["archived"] and r["project"] in (None,item["project"]) and any(sla_catalog.normalized_area(a)==sla_catalog.normalized_area(b) for a in r["areas"] for b in allowed_areas)}
        if classification["kind"] and classification["kind"] not in kinds:
            kinds[classification["kind"]]=next((r["name"] for r in entries if r["code"]==classification["kind"]),classification["kind"])
        selected_type = next((c for c in entries if c["code"] == classification["kind"]), None)
        draft=workflow.draft_data(db,iid,uid)
        raw_cc=form.get("cc_email","").strip() if method=="POST" else ""
        if method=="POST" and form.get("action")=="remove_cc":
            access_policy.require(permissions,"manage",Notice)
            access_policy.require(permissions,"respond",Notice)
            if PG and not db.one("SELECT pg_try_advisory_xact_lock(71833421) AS acquired")["acquired"]:
                raise Notice("El servicio de correo está sincronizando. Intenta retirar el seguidor nuevamente.",409)
            address=form.get("remove_address","").strip().casefold()
            if str(item["updated"])!=form.get("version"):raise Notice("La incidencia cambió. Recarga el detalle.",409)
            if not db.run("UPDATE issues SET updated=? WHERE id=? AND updated=?",max(now,item["updated"]+1),iid,item["updated"]).rowcount:raise Notice("La incidencia cambió.",409)
            maildesk.remove_follower(db,iid,address)
            event=db.one("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?) RETURNING id",iid,uid,"Se retiró un destinatario de seguimiento CC.",now)["id"]
            db.run("INSERT INTO internal_events VALUES(?)",event)
            return redirect(path)
        if raw_cc and form.get("action") not in (None,"send"):
            raise Notice("La copia CC solo se puede usar al enviar una respuesta al solicitante.")
        if method=="POST" and form.get("action")=="assign":
            access_policy.require(permissions,"assign",Notice)
            routing_policy.require_initial_classification(permissions,classification["area"],classification["kind"],Notice)
            assignee=number(form,"assignee") if form.get("assignee") else None
            names={int(u["id"]):u["name"] for u in routing_policy.area_people(detail_directory,classification["area"]) if u["project"]==str(item["project"])}
            if not classification["area"] or not any(sla_catalog.normalized_area(a)==sla_catalog.normalized_area(classification["area"]) for a in allowed_areas):
                raise Notice("Canaliza la incidencia a un departamento autorizado antes de asignarla.",403)
            if assignee is not None and assignee not in names:
                raise Notice("Selecciona un integrante del proyecto.")
            if not db.run("UPDATE issues SET assignee=?,state=CASE WHEN state='Nueva' AND CAST(? AS INTEGER) IS NOT NULL THEN 'En atención' ELSE state END,updated=? WHERE id=? AND updated=?",assignee,assignee,max(now,item["updated"]+1),iid,int(form["version"]) if re.fullmatch(r"[0-9]{1,18}",form.get("version","")) else -1).rowcount:
                raise Notice("La incidencia cambió. Actualiza la bandeja.",409)
            db.run("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?)",iid,uid,"Responsable: "+names.get(assignee,"Sin asignar")+("\nEstado: Nueva → En atención" if assignee is not None and item["state"]=="Nueva" else ""),now)
            maildesk.queue_update(db,iid,item["state"],"En atención" if assignee is not None and item["state"]=="Nueva" else item["state"],
                ["Responsable: "+names.get(assignee,"Sin asignar")] if assignee!=item["assignee"] else [])
            return redirect("/incidencias"+("?"+env["QUERY_STRING"] if env.get("QUERY_STRING") else ""))
        if method == "POST":
            import rich_reply
            form=rich_reply.prepare(form,Notice)
            reassigning=form.get("state")=="reasignar"
            if form.get("action")=="draft":
                access_policy.require(permissions,"draft",Notice)
                if files:access_policy.require(permissions,"attach",Notice)
                draft_form=dict(form,state=item["state"]) if reassigning else form
                workflow.save_draft(db,iid,uid,draft_form,files,Notice)
                return redirect(path+"?guardado=1")
            if reassigning:
                if not reassignment_areas:
                    raise Notice("No tienes permiso para reasignar esta incidencia o no hay áreas de destino disponibles.",403)
                destination_area=form.get("reassignment_area","")
                if destination_area not in reassignment_areas:
                    raise Notice("Selecciona un área de destino activa y diferente de la actual.")
                # Reassign only the area: assignees and case categories are revalidated for it below.
                form={k:v for k,v in form.items() if k not in ("assignee","kind")}
                form.update(state="Escalada",area=destination_area)
                if agent_handoff:
                    # Only area transfer is granted; never accept injected priority or assignment fields.
                    form.pop("priority",None)
                    env["desk.action"]="Reasignación departamental"
            if form.get("use_files")=="yes":
                access_policy.require(permissions,"draft",Notice)
                access_policy.require(permissions,"attach",Notice)
                saved=db.rows("SELECT name,content FROM draft_files WHERE issue=? AND uid=? ORDER BY id",iid,uid)
                files=[(f["name"],bytes(f["content"])) for f in saved]+files
            if len(files)>5 or sum(len(v) for _,v in files)>5242880:
                raise Notice("Hasta 5 archivos y 5 MB por envío.")
            body = value(form,"body",4000,False)
            body_html=form.get("body_html","")
            has_content=bool(body or body_html or files)
            if has_content:access_policy.require(permissions,"respond",Notice)
            if files:access_policy.require(permissions,"attach",Notice)
            changes = []
            closing=manage and closure_catalog.needs(item["state"],form.get("state",""))
            mode="client" if closing else form.get("mode","client")
            if mode not in ("client","internal") or (mode=="internal" and not manage):
                raise Notice("Opción de respuesta no disponible.",403)
            cc_email=""
            if raw_cc:
                access_policy.require(permissions,"manage",Notice)
                access_policy.require(permissions,"respond",Notice)
                if form.get("mode","client")!="client" or mode!="client" or not (body or body_html or files):
                    raise Notice("La copia CC requiere una respuesta al solicitante.")
                recipient=maildesk.status_recipient(db,iid)
                if not recipient:
                    raise Notice("Esta incidencia no tiene un correo válido para enviar una copia.")
                try:cc_addresses=maildesk.copy_addresses(db,raw_cc,recipient)
                except ValueError as exc:raise Notice(str(exc))
                cc_email=",".join(cc_addresses)
                if not cc_email:raise Notice("Captura al menos una dirección CC válida.")
                if re.search(r"/(?:consultar|seguimiento)(?:/)?(?:[?#]|%23)",body,re.I):
                    raise Notice("Quita el enlace privado de seguimiento antes de enviar una copia CC.")
            state_change=manage and form.get("state",item["state"])!=item["state"]
            if mode=="client" and manage and not body and not body_html and not files and not state_change and not any(k in form for k in ("priority","assignee","area","kind")):
                raise Notice("Escribe una respuesta para el cliente.")
            if manage and mode=="client" and maildesk.status_recipient(db,iid) and sum(len(v) for _,v in files)>2800000:
                raise Notice("Para enviar la respuesta por correo, los adjuntos deben sumar como máximo 2.8 MB.")
            if manage:
                state = choice(form,"state",STATES)
                if agent and state=="Escalada" and state!=item["state"] and not (reassigning and agent_handoff):
                    raise Notice("Solo supervisión puede escalar incidencias.",403)
                access_policy.transition(permissions,item["state"],state,Notice)
                priority = choice(form,"priority",(*active_priorities,item["priority"])) if "priority" in form else item["priority"]
                assignee = (number(form,"assignee") if form.get("assignee") else None) if "assignee" in form else item["assignee"]
                if priority!=item["priority"]:access_policy.require(permissions,"priority",Notice)
                if assignee!=item["assignee"]:
                    access_policy.require(permissions,"assign",Notice)
                    routing_policy.require_initial_classification(permissions,classification["area"],classification["kind"],Notice)
                if state=="Nueva" and item["state"]=="Nueva" and assignee is not None:
                    state="En atención"
                names = {x["id"]:x["name"] for x in team}
                if assignee is not None and assignee not in names:
                    raise Notice("Selecciona un integrante del proyecto.")
                for label,old,new in [("Estado",item["state"],state),("Prioridad",item["priority"],priority),("Responsable",item["assigned"],names.get(assignee))]:
                    if old != new:
                        changes.append(f"{label}: {old or 'Sin asignar'} → {new or 'Sin asignar'}")
                kind=form.get("kind",classification["kind"])
                area=form.get("area",classification["area"])
                if (area!=classification["area"] or kind!=classification["kind"]) and not (reassigning and agent_handoff):
                    access_policy.require(permissions,"classify",Notice)
                    routing_policy.require_initial_classification(permissions,classification["area"],classification["kind"],Notice)
                    routing_policy.require_initial_classification(permissions,area,kind,Notice)
                if kind not in ("",*kinds) or area not in ("",classification["area"],*allowed_areas,*(reassignment_areas if reassigning and agent_handoff else [])):
                    raise Notice("Revisa el tipo y área seleccionados.")
                if not admin and not (reassigning and agent_handoff) and (area!=classification["area"] or kind!=classification["kind"] or assignee!=item["assignee"]) and area not in allowed_areas:
                    raise Notice("No puedes canalizar fuera de tu departamento.",403)
                eligible={int(u["id"]) for u in routing_policy.area_people(detail_directory,area) if u["project"]==str(item["project"])}
                if reassigning and agent_handoff:
                    assignee=None
                    if item["assignee"] is not None:
                        changes.append("Responsable anterior retirado al cambiar de área.")
                if area!=classification["area"] and assignee==item["assignee"] and assignee not in eligible:
                    assignee=None
                if assignee is not None and assignee not in eligible and (assignee!=item["assignee"] or area!=classification["area"]):
                    raise Notice("Selecciona un responsable del departamento autorizado.",403)
                if area!=classification["area"] and kind==classification["kind"] and kind and not any(r["code"]==kind for r in sla_catalog.available(db,item["project"],area)):
                    kind=""
                if area!=classification["area"] and classification["area"] and global_operations and state not in ("Resuelta","Cerrada"):
                    access_policy.require(permissions,"state",Notice)
                    if state!="Escalada":
                        changes.append("Estado: "+state+" → Escalada")
                    state="Escalada"
                    if not reassigning:
                        changes.append("Escalamiento: "+classification["area"]+" → "+area)
                    if assignee is None and item["assignee"] is not None:
                        changes.append("Responsable anterior retirado al cambiar de área.")
                if reassigning:
                    changes.append("Reasignación: "+(classification["area"] or "Sin área")+" → "+area)
                if (kind,area)!=(classification["kind"],classification["area"]):
                    if not (reassigning and agent_handoff):
                        routing_policy.require_initial_classification(permissions,area,kind,Notice)
                    db.run("""INSERT INTO issue_class VALUES(?,?,?) ON CONFLICT(issue)
                        DO UPDATE SET kind=excluded.kind,area=excluded.area""",iid,kind,area)
                    changes.append("Clasificación: "+(kinds.get(kind) or "Sin tipo")+" · "+(area or "Sin área"))
                # Compare-and-swap prevents concurrent agents from overwriting each other.
                version = form.get("version","")
                result = db.run("UPDATE issues SET state=?,priority=?,assignee=?,updated=? WHERE id=? AND updated=?",state,priority,assignee,max(now,item["updated"]+1),iid,int(version) if version.isdigit() else -1)
                if not result.rowcount:
                    raise Notice("Otra persona actualizó la incidencia. Recarga el detalle.",409)
                if closing:
                    closing_item=dict(item,area=area,kind=kind,assignee=assignee)
                    form=closure_catalog.prepare_resolution(db,closing_item,form,body,uid,Notice)
                sla_catalog.update(db,dict(item,priority=priority),area,kind,state,uid,now,Notice,form.get("closure_classification",""))
                if closing:
                    closure_catalog.save(db,closing_item,form,state,uid,now,Notice)
                elif state!=item["state"]:
                    triage.resolution(db,iid,uid,state)
            else:
                db.run("UPDATE issues SET updated=CASE WHEN updated>=? THEN updated+1 ELSE ? END WHERE id=?",now,now,iid)
            file_ids=[]
            for name,data in files:
                file_id=db.one("INSERT INTO issue_files(issue,filename,content) VALUES(?,?,?) RETURNING id",iid,name,data)["id"]
                file_ids.append(file_id)
                if mode=="internal":
                    db.run("INSERT INTO internal_files VALUES(?)",file_id)
            if files:
                changes.append("Archivos adjuntos: "+", ".join(n for n,_ in files))
            if body_html:
                # Copy any personal template signature image into issue_files as inline-only.
                tpl_map={}
                for m_tid in re.finditer(r'src="/plantillas/imagen/([1-9][0-9]{0,9})"',body_html):
                    tid=int(m_tid.group(1))
                    if tid in tpl_map or len(tpl_map)>=5:
                        continue
                    timg=db.one("SELECT filename,content FROM personal_template_images WHERE id=? AND uid=?",tid,uid)
                    if timg:
                        nfid=db.one("INSERT INTO issue_files(issue,filename,content) VALUES(?,?,?) RETURNING id",iid,timg["filename"],bytes(timg["content"]))["id"]
                        db.run("INSERT INTO mail_inline_images(file) VALUES(?) ON CONFLICT DO NOTHING",nfid)
                        if mode=="internal":
                            db.run("INSERT INTO internal_files VALUES(?)",nfid)
                        tpl_map[tid]=nfid
                for tid,nfid in tpl_map.items():
                    body_html=re.sub(
                        rf'<img\s+src="/plantillas/imagen/{tid}"(?:\s+data-tpl-img="{tid}")?',
                        f'<img src="/incidencias/{iid}/archivos/{nfid}?ver=1" data-inline-fid="{nfid}"',
                        body_html,
                    )
                body_html,_=rich_reply.sanitize(body_html)
            if not changes and not body and not body_html:
                raise Notice("Escribe un comentario o modifica la atención.")
            if mode=="client" and manage and (body or body_html or files):
                msg=db.one("INSERT INTO issue_chat(issue,speaker,message,stamp) VALUES(?,?,?,?) RETURNING id",
                           iid,user["name"],body or "[Firma adjunta]",now)["id"]
                for fid in file_ids:
                    db.run("INSERT INTO chat_files VALUES(?,?)",msg,fid)
            if manage:
                if cc_email and form.get("cc_follow")=="1":
                    try:maildesk.add_followers(db,iid,cc_addresses,uid)
                    except ValueError as exc:raise Notice(str(exc))
                public_changes=[x for x in changes if not x.startswith("Estado:") and (mode=="client" or not x.startswith("Archivos adjuntos:"))]
                maildesk.queue_update(db,iid,item["state"],state,public_changes,
                    body if mode=="client" else "",file_ids if mode=="client" else (),cc_email=cc_email,
                    body_html=body_html if mode=="client" else "",support_reply=mode=="client")
            elif body or body_html or files:
                maildesk.queue_update(db,iid,item["state"],item["state"],["Se recibió una nueva respuesta del solicitante."])
            event=db.one("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?) RETURNING id",iid,uid,"\n".join(changes+[body]).strip(),now)["id"]
            if body_html:
                db.run("INSERT INTO event_rich_replies(event,html,changes) VALUES(?,?,?)",event,body_html,"\n".join(changes))
            if mode=="internal":
                db.run("INSERT INTO internal_events VALUES(?)",event)
            workflow.link_event_files(db,event,file_ids)
            workflow.clear_draft(db,iid,uid)
            destination="/incidencias?resultado="+("resuelta" if state=="Resuelta" else "cerrada")+"&folio="+str(iid) if closing else path
            if reassigning:
                destination="/incidencias?resultado=reasignada" if agent_handoff else path+"?resultado=reasignada"
            if env.get("HTTP_ACCEPT")=="application/json":
                message=("Incidencia resuelta correctamente." if state=="Resuelta" else "Incidencia cerrada correctamente.") if closing else ("Incidencia reasignada correctamente." if reassigning else "Seguimiento guardado correctamente.")
                return 200,[("Content-Type","application/json")],json.dumps(dict(ok=True,location=destination,message=message)).encode()
            return redirect(destination)
        raw_history=db.rows("""SELECT e.*,u.name,COALESCE(u.email,'') AS author_email,private.event AS private FROM events e JOIN users u ON u.id=e.author
            LEFT JOIN internal_events private ON private.event=e.id WHERE issue=? AND (?=1 OR private.event IS NULL) ORDER BY e.id DESC""",iid,int(manage))
        history=[_format_history_event(r) for r in raw_history]
        # Use only the rich fragment belonging to each already authorized event.
        import rich_reply
        for entry in history:
            formatted=db.one("SELECT html,changes FROM event_rich_replies WHERE event=?",entry["id"])
            if formatted:
                entry["rich_html"],_=rich_reply.sanitize(formatted["html"])
                entry["rich_changes"]=formatted["changes"]
        if permissions["admin_catalogs"]:
            import ai_triage
            import smart_triage
            ctx["triage_diagnostic"]={"version":smart_triage.VERSION,"ai_enabled":ai_triage.enabled(),"is_mail":False}
            if db.one("SELECT issue FROM outlook_threads WHERE issue=?",iid):
                details=ctx["triage_diagnostic"]
                details["is_mail"]=True
                details["recorded"]=next((e["body"] for e in history if e["private"] and e["body"].startswith(("Clasificación automática","Canalización automática"))),"No hay diagnóstico registrado para esta recepción.")
                intake=db.one("SELECT project FROM intake_projects WHERE channel=?","mail")
                if intake:
                    explanation={}
                    client,project,kind,area,assignee=maildesk.classify_mail(db,item["title"],item["impact"],intake["project"],explanation,allow_ai=False)
                    details.update(reason=explanation.get("reason",""),area=area or "",classification=kind["name"] if kind else "",project_pending=explanation.get("project_pending",False))
        raw_inline=db.rows("""SELECT f.id,f.filename,f.content FROM issue_files f JOIN mail_inline_images m ON m.file=f.id
            WHERE f.issue=? AND (?=1 OR f.id NOT IN(SELECT file FROM internal_files)) ORDER BY f.id""",iid,int(manage))
        inline_ids={r["id"] for r in raw_inline}
        attached=[r for r in db.rows("SELECT id,filename FROM issue_files WHERE issue=? AND (?=1 OR id NOT IN(SELECT file FROM internal_files)) ORDER BY id",iid,int(manage)) if r["id"] not in inline_ids]
        inline_all=[]
        for r in raw_inline:
            is_sig=bool(re.search(r"firma|signature|logo|footer|pie|banner",r["filename"] or "",re.I))
            if not is_sig and r["content"]:
                try:
                    import io as _io
                    from PIL import Image as _PILImage
                    with _PILImage.open(_io.BytesIO(bytes(r["content"]))) as _im:
                        w,h=_im.size
                        if h>0 and ((w/h>=2.25 and h<=650) or (w<=360 and h<=360)):
                            is_sig=True
                except Exception:
                    pass
            inline_all.append({"id":r["id"],"filename":r["filename"],"is_signature":is_sig})
        event_files={eid:[f for f in grp if f["id"] not in inline_ids] for eid,grp in workflow.history_files(db,iid,manage).items()}
        linked_ids={f["id"] for group in event_files.values() for f in group}
        ctx.update(event_files=event_files,unlinked_files=[f for f in attached if f["id"] not in linked_ids])
        pending=db.rows("""SELECT COALESCE(d.status,'en cola') AS status FROM mail_out o LEFT JOIN outbox_delivery d ON d.outgoing=o.id
            WHERE o.issue=? ORDER BY o.id""",iid) if manage else []
        ctx["deliveries"]=pending
        ctx["has_notification_email"]=bool(maildesk.status_recipient(db,iid)) if manage else False
        ctx["sla"]=sla_catalog.view_clock(sla_catalog.snapshot(db,iid),item["area"],item["state"],now)
        if manage:
            ctx.update(closure_client=closure_catalog.client_for_issue(item),
                       closure_data=dict(closure_catalog.directory(db,uid,item),classifications=classification_workspace.choices(db,{item["project"]},uid,agent)),
                       closure_record=dict(closure_catalog.existing(db,iid),classification=sla_catalog.snapshot(db,iid).get("classification_close","")))
        params=parse_qs(env.get("QUERY_STRING",""))
        loaded=draft if permissions["draft"] and params.get("borrador")==["1"] else {}
        ctx.update(reassignment_areas=reassignment_areas, reassigned=item["state"]=="Escalada" and params.get("resultado")==["reasignada"])
        ctx["detail_states"]=access_policy.state_options(permissions,item["state"],STATES)
        if agent and item["state"]!="Escalada":
            ctx["detail_states"]=[s for s in ctx["detail_states"] if s!="Escalada"]
        if loaded and loaded.get("state",item["state"]) not in ctx["detail_states"]:
            loaded=dict(loaded,state=item["state"])
        saved_files=db.rows("SELECT name,LENGTH(content) AS size FROM draft_files WHERE issue=? AND uid=? ORDER BY id",iid,uid) if loaded else []
        ctx.update(draft=loaded,has_draft=bool(draft),saved_files=saved_files,saved=params.get("guardado")==["1"],
            templates=workflow.templates(db,uid),templates_map=workflow.template_map(db,uid),classification=classification,kinds=kinds,entries=entries,selected_type=selected_type,areas=list(dict.fromkeys([*triage.directory(db,uid,admin,now)["areas"],*([classification["area"]] if classification["area"] else [])])))
        suggested = None
        eligible_ids={int(u["id"]) for u in routing_policy.area_people(detail_directory,classification["area"]) if u["project"]==str(item["project"])}
        if manage and not item["assignee"] and eligible_ids:
            candidates=db.rows("""SELECT u.id,u.name,COUNT(i.id) AS workload FROM members m
                JOIN users u ON u.id=m.uid LEFT JOIN issues i ON i.assignee=u.id AND i.state NOT IN ('Resuelta','Cerrada') AND NOT EXISTS (SELECT 1 FROM issue_merges im WHERE im.duplicate=i.id)
                WHERE m.project=? AND u.role='Agente' AND u.active=1 AND u.password<>'disabled' GROUP BY u.id,u.name ORDER BY COUNT(i.id),u.name,u.id""",item["project"])
            suggested=next((u for u in candidates if u["id"] in eligible_ids),None)
        if item["priority"] not in active_priorities:
            ctx["priorities"]=(*active_priorities,item["priority"])
        detail_people={a:[u for u in detail_directory["users"].get(a,[]) if u["project"]==str(item["project"])] for a in allowed_areas}
        team=[u for u in team if u["id"] in eligible_ids]
        ctx["detail_people"]=detail_people
        requester_name=maildesk.requester_names(db,[item])[iid]
        reporter_contact=db.one("SELECT email FROM users WHERE id=?",item["reporter"])
        requester_email=(mail["address"] if mail else (reporter_contact["email"] or "" if reporter_contact else "")).strip()
        zoho_source=zoho_import.source(db,iid)
        if zoho_source:requester_email=zoho_source.get("Email id","")
        cc_available=bool(manage and permissions["respond"] and maildesk.status_recipient(db,iid)
                          and (not classification["area"] or routing_policy.can_manage_area(db,uid,admin,classification["area"])))
        request_thread=_parse_request_thread(item["impact"],requester_name,requester_email,views.filters["fecha"](item["updated"]))
        inline_by_id={img["id"]:img for img in inline_all}
        placed_inline=set()
        for msg in request_thread:
            parts=re.split(r"\[\[IMG:(\d+)\]\]",msg.get("body") or "")
            segs=[]
            for idx,chunk in enumerate(parts):
                if idx%2==0:
                    cleaned=chunk.strip("\n")
                    if cleaned.strip():
                        segs.append({"kind":"text","text":cleaned})
                else:
                    fid=int(chunk)
                    img=inline_by_id.get(fid)
                    if img:
                        if segs and segs[-1]["kind"]=="image_row":
                            segs[-1]["images"].append(img)
                        else:
                            segs.append({"kind":"image_row","images":[img]})
                        placed_inline.add(fid)
            msg["segments"]=segs
        # Unplaced inline images: content photos first, email signatures always at the bottom.
        inline_images=sorted([img for img in inline_all if img["id"] not in placed_inline],key=lambda x:(1 if x["is_signature"] else 0,x["id"]))
        return page("detalle.html", cc_followers=maildesk.followers(db,iid) if cc_available else [], cc_available=cc_available, notification_recipient=maildesk.status_recipient(db,iid) or "", zoho_source=zoho_source, requester_name=requester_name, requester_email=requester_email, request_thread=request_thread, inline_images=inline_images, attached=attached, suggested=suggested, can_chat=permissions["ticket_chat"] and (manage or item["reporter"]==uid), **ctx, item=item, team=team, manage=manage, history=history, mail=mail)
    if path=="/incidencias" and method=="GET":
        query_values=parse_qs(env.get("QUERY_STRING",""), keep_blank_values=True)
        query={k:v[-1] for k,v in query_values.items()}
        per_page=50
        ctx["can_merge"]=admin and user["role"]==superuser.ROLE
        raw_page=query.get("page","1")
        page_num=int(raw_page) if raw_page.isdigit() and int(raw_page)>=1 else 1
        clauses=[visibility]
        where_args=list(visibility_args)
        active_filters=0
        ticket_views={"todas":"Todas las incidencias","asignadas":"Mis asignadas",
                      "reasignadas":"Mis reasignadas","resueltas":"Mis resueltas"}
        view=query.get("vista","todas")
        if view not in ticket_views:
            view="todas"
        if view=="todas":
            query.pop("vista",None)
        if view=="asignadas":
            clauses.append("i.assignee=?")
            where_args.append(uid)
        elif view=="reasignadas":
            # Match the explicit Reasignar event, not the current status or assignee.
            # The matching SLA change distinguishes a workflow event from a reply.
            clauses.append("""EXISTS (SELECT 1 FROM events e WHERE e.issue=i.id AND e.author=?
                AND (e.body LIKE ? OR e.body LIKE ?)
                AND EXISTS (SELECT 1 FROM sla_history sh WHERE sh.issue=e.issue AND sh.actor=e.author AND sh.stamp=e.stamp))""")
            where_args.extend((uid,"Reasignación: % → %\nClasificación: %","%\nReasignación: % → %\nClasificación: %"))
        elif view=="resueltas":
            clauses.extend(("i.state IN ('Resuelta','Cerrada')",
                "COALESCE((SELECT cl.resolver FROM issue_closure cl WHERE cl.issue=i.id),"
                "(SELECT r.uid FROM resolutions r WHERE r.issue=i.id))=?"))
            where_args.append(uid)
        # Filters and pagination always narrow the same permission-scoped query.
        view_fields={k:query[k] for k in ("q","area","proyecto","clasificacion","prioridad","group")
                     if k in query and query[k]!="__all__"}
        sel_state=query.get("estado","__all__")
        if sel_state in ("","__all__"):
            if view in ("todas","asignadas"):
                clauses.append("i.state NOT IN ('Resuelta','Cerrada')")
        elif sel_state=="__active__":
            clauses.append("i.state NOT IN ('Resuelta','Cerrada')")
            active_filters+=1
        elif sel_state=="__all_states__":
            active_filters+=1
        elif sel_state=="__closed__":
            clauses.append("i.state IN ('Resuelta','Cerrada')")
            active_filters+=1
        else:
            clauses.append("i.state=?")
            where_args.append(sel_state)
            active_filters+=1
        if "area" in query and query["area"]!="__all__":
            clauses.append("COALESCE(c.area,'')=?")
            where_args.append(query["area"])
            active_filters+=1
        sel_user=query.get("usuario","__all__")
        if sel_user and sel_user!="__all__":
            if sel_user=="ninguno":
                clauses.append("i.assignee IS NULL")
            elif sel_user.isdigit():
                clauses.append("i.assignee=?")
                where_args.append(int(sel_user))
            active_filters+=1
        sel_proj=query.get("proyecto","__all__")
        if sel_proj and sel_proj!="__all__" and sel_proj.isdigit():
            clauses.append("i.project=?")
            where_args.append(int(sel_proj))
            active_filters+=1
        if "clasificacion" in query and query["clasificacion"]!="__all__":
            clauses.append("COALESCE(c.kind,'')=?")
            where_args.append(query["clasificacion"])
            active_filters+=1
        sel_prio=query.get("prioridad","__all__")
        if sel_prio and sel_prio!="__all__":
            clauses.append("i.priority=?")
            where_args.append(sel_prio)
            active_filters+=1
        q_text=(query.get("q","") or "").strip()
        if q_text:
            like=f"%{q_text.lower()}%"
            clauses.append("""(LOWER(i.title) LIKE ? OR LOWER(COALESCE(f.folio,'')) LIKE ? OR CAST(i.id AS TEXT) LIKE ?
                OR LOWER(COALESCE(u.name,'')) LIKE ? OR LOWER(COALESCE(c.area,'')) LIKE ?
                OR EXISTS(SELECT 1 FROM mail_requester_names mrn WHERE mrn.issue=i.id AND LOWER(mrn.name) LIKE ?)
                OR EXISTS(SELECT 1 FROM issue_folio_history h WHERE h.issue=i.id AND LOWER(h.folio) LIKE ?))""")
            where_args.extend([like]*7)
            active_filters+=1
        filter_where=" WHERE "+" AND ".join(clauses)
        count_from="""FROM issues i LEFT JOIN issue_folios f ON f.issue=i.id LEFT JOIN issue_class c ON c.issue=i.id
                      JOIN projects p ON p.id=i.project LEFT JOIN users u ON u.id=i.assignee JOIN users r ON r.id=i.reporter"""
        count_row=db.one("SELECT COUNT(*) AS n "+count_from+filter_where,*where_args)
        total_filtered=count_row["n"] if count_row else 0
        total_pages=max(1,(total_filtered+per_page-1)//per_page)
        page_num=min(page_num,total_pages)
        offset=(page_num-1)*per_page
        issues=db.rows(issue_query+filter_where+" ORDER BY i.updated DESC,i.id DESC LIMIT ? OFFSET ?",*where_args,per_page,offset)
        page_ids=[i["id"] for i in issues]
        page_sla=sla_catalog.snapshots(db,page_ids)
        schedule_kinds=classification_catalog.options(classification_catalog.records(db),allowed,(i["kind"] for i in issues))
        requester_names=maildesk.requester_names(db,issues) if issues else {}
        ctx["issue_success"]=""
        result=query.get("resultado","")
        if result=="reasignada":
            ctx["issue_success"]="Incidencia reasignada correctamente. El departamento de destino continuará la atención."
        if result in ("resuelta","cerrada") and query.get("folio","").isdigit():
            target="Resuelta" if result=="resuelta" else "Cerrada"
            resolved=db.one("SELECT i.id,f.folio,i.state FROM issues i LEFT JOIN issue_folios f ON f.issue=i.id WHERE i.id=? AND i.state=?",int(query["folio"]),target)
            if resolved:
                ctx["issue_success"]="Incidencia "+(resolved["folio"] or str(resolved["id"]))+" "+result+" correctamente."
        ctx["priorities"]=iam_catalogs.priorities(db,False)
        directory=triage.directory(db,uid,admin,now)
        editable_areas={sla_catalog.normalized_area(a) for a in directory["areas"]}
        relevant_areas=editable_areas|{sla_catalog.normalized_area(i["area"]) for i in issues if i["area"]}
        ctx["area_colors"]={}
        for department in db.rows("SELECT name,color FROM iam_departments WHERE deleted=0 ORDER BY active DESC,id"):
            key=sla_catalog.normalized_area(department["name"])
            if key in relevant_areas and re.fullmatch(r"#[0-9a-fA-F]{6}",department["color"] or ""):
                ctx["area_colors"].setdefault(key,department["color"])
        ctx["route_editable"]={i["id"]:admin or not i["area"] or sla_catalog.normalized_area(i["area"]) in editable_areas for i in issues}
        staff_names={u["id"]:u["name"] for staff in directory["users"].values() for u in staff}
        staff_names.update({str(i["assignee"]):i["assigned"] for i in issues if i["assignee"]})
        if permissions["manage"] and page_ids:
            ctx["closure_data"]=dict(closure_catalog.directory(db,uid),classifications=classification_workspace.choices(db,{i["project"] for i in issues},uid,agent))
            placeholders=",".join("?" for _ in page_ids)
            ctx["closure_records"]={str(r["issue"]):dict(r,classification=page_sla.get(r["issue"],{}).get("classification_close","")) for r in db.rows(f"SELECT * FROM issue_closure WHERE issue IN ({placeholders})",*page_ids)}
        else:
            ctx.update(closure_data={},closure_records={})
        created_map=triage.creation_times(db," WHERE i.id IN ("+",".join("?" for _ in page_ids)+")",page_ids) if page_ids else {}
        base_params={k:v for k,v in query.items() if k in (*view_fields,"vista","estado","usuario") and v!="__all__"}
        def _page_url(p):
            params=dict(base_params,page=str(p))
            return "/incidencias?"+urlencode(params)
        pagination=dict(page=page_num,per_page=per_page,total=total_filtered,total_pages=total_pages,
                        start=(offset+1 if total_filtered else 0),end=min(offset+len(issues),total_filtered),
                        prev_url=_page_url(page_num-1) if page_num>1 else "",
                        next_url=_page_url(page_num+1) if page_num<total_pages else "",
                        active_filters=active_filters+int(bool(query.get("group"))))
        return page("incidencias.html",**ctx,issues=issues,visible_ids=set(page_ids),query=query,manage=permissions["manage"],
                    ticket_view=view,ticket_views=ticket_views,view_fields=view_fields,
                    directory=directory,staff_names=staff_names,schedule_kinds=schedule_kinds,query_values=query_values,requester_names=requester_names,
                    created=created_map,presence=triage.presence(db,now),sla_records=sla_catalog.clocks(db,issues,now,page_sla),pagination=pagination)
    if path in ("/","/reportes","/reportes/excel") and method=="GET":
        query_values=parse_qs(env.get("QUERY_STRING",""))
        query = {k:v[-1] for k,v in query_values.items()}
        issues = db.rows(issue_query+issue_scope+" ORDER BY i.updated DESC,i.id DESC", *visibility_args)
        schedule_kinds = classification_catalog.options(classification_catalog.records(db), allowed, (i["kind"] for i in issues))
        requester_names=maildesk.requester_names(db,issues) if path=="/incidencias" else {}
        filtered = [i for i in issues if (not query_values.get("clasificacion") or i["kind"] in query_values["clasificacion"]) and (not query_values.get("usuario") or str(i["assignee"] or "ninguno") in query_values["usuario"]) and (not query_values.get("estado") or i["state"] in query_values["estado"]) and (not query_values.get("proyecto") or str(i["project"]) in query_values["proyecto"]) and query.get("q","").casefold() in (i["title"]+" "+(i["folio"] or "")+" "+str(i["id"])+" "+(i["historic_folio"] or "")+" "+requester_names.get(i["id"],"")).casefold()]
        if path=="/incidencias":
            ctx["issue_success"]=""
            result=query.get("resultado","")
            if result in ("resuelta","cerrada") and query.get("folio","").isdigit():
                target="Resuelta" if result=="resuelta" else "Cerrada"
                resolved=next((i for i in issues if str(i["id"])==query["folio"] and i["state"]==target),None)
                if resolved:
                    ctx["issue_success"]="Incidencia "+(resolved["folio"] or str(resolved["id"]))+" "+result+" correctamente."
            if not query_values.get("estado"):
                filtered=[i for i in filtered if i["state"] not in ("Resuelta","Cerrada")]
            ctx["priorities"]=iam_catalogs.priorities(db,False)
            directory=triage.directory(db,uid,admin,now)
            editable_areas={sla_catalog.normalized_area(a) for a in directory["areas"]}
            relevant_areas=editable_areas|{sla_catalog.normalized_area(i["area"]) for i in issues if i["area"]}
            ctx["area_colors"]={}
            for department in db.rows("SELECT name,color FROM iam_departments WHERE deleted=0 ORDER BY active DESC,id"):
                key=sla_catalog.normalized_area(department["name"])
                if key in relevant_areas and re.fullmatch(r"#[0-9a-fA-F]{6}",department["color"] or ""):
                    ctx["area_colors"].setdefault(key,department["color"])
            ctx["route_editable"]={i["id"]:admin or not i["area"] or sla_catalog.normalized_area(i["area"]) in editable_areas for i in issues}
            staff_names={u["id"]:u["name"] for staff in directory["users"].values() for u in staff}
            staff_names.update({str(i["assignee"]):i["assigned"] for i in issues if i["assignee"]})
            if permissions["manage"]:
                ctx["closure_data"]=dict(closure_catalog.directory(db,uid),classifications=classification_workspace.choices(db,{i["project"] for i in issues},uid,agent))
                ids={i["id"] for i in issues}
                ctx["closure_records"]={str(r["issue"]):dict(r,classification=sla_catalog.snapshot(db,r["issue"]).get("classification_close","")) for r in db.rows("SELECT * FROM issue_closure") if r["issue"] in ids}
            else:
                ctx.update(closure_data={},closure_records={})
            return page("incidencias.html",**ctx,issues=issues,visible_ids={i["id"] for i in filtered},query=query,manage=permissions["manage"],
                        directory=directory,staff_names=staff_names,schedule_kinds=schedule_kinds,query_values=query_values,requester_names=requester_names,
                        created=triage.creation_times(db,issue_scope,visibility_args),presence=triage.presence(db,now),sla_records=sla_catalog.clocks(db,issues,now))
        teams={}
        for member in db.rows("SELECT m.project,u.id,u.name FROM members m JOIN users u ON u.id=m.uid JOIN projects p ON p.id=m.project"+scope+" ORDER BY u.name",*args):
            teams.setdefault(member["project"],[]).append(member)
        people={r["assignee"]:r["assigned"] for r in issues if r["assignee"]}
        for group in teams.values():
            people.update({u["id"]:u["name"] for u in group})
        stats=[]
        if path in ("/","/reportes","/reportes/excel"):
            from collections import Counter
            customers=Counter({name:0 for name in CLIENTS.values()})
            for issue in issues:
                key=issue["client_key"] or project_client(issue["project_name"])
                customers[CLIENTS.get(key,"Sin cliente identificado")]+=1
            resolvers=db.rows("""SELECT u.id,u.name,COUNT(*) AS n FROM resolutions x JOIN users u ON u.id=x.uid
                JOIN issues i ON i.id=x.issue JOIN projects p ON p.id=i.project"""+issue_scope+" GROUP BY u.id,u.name ORDER BY n DESC,u.name",*visibility_args)
            counts=[(r["name"],r["n"]) for r in resolvers]
            unknown=sum(i["state"] in ("Resuelta","Cerrada") for i in issues)-sum(n for _,n in counts)
            if unknown:
                counts.append(("Sin resolución atribuida",unknown))
            stats=[("Solicitudes creadas por cliente",customers.most_common()),("Incidencias resueltas por usuario",counts)]
        if path.startswith("/reportes"):
            states=[(state,sum(i["state"]==state for i in issues)) for state in STATES]
            active=[i for i in issues if i["state"] not in ("Resuelta","Cerrada")]
            series=[("Totales",[("Solicitudes totales",len(issues)),("Abiertas",len(active)),
                ("Pendientes · en espera",dict(states)["En espera"]),
                ("Sin asignar",sum(i["assignee"] is None for i in active)),
                ("Críticas activas",sum(i["priority"]=="Crítica" for i in active)),
                ("Resueltas",dict(states)["Resuelta"]),("Cerradas",dict(states)["Cerrada"])]),
                ("Incidencias por estado",states),("Prioridad de las abiertas",
                    [(priority,sum(i["priority"]==priority for i in active)) for priority in iam_catalogs.priorities(db,False)]),*stats]
            if path=="/reportes/excel":
                return 200,[("Content-Type","application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
                            ("Content-Disposition",'attachment; filename="asit-desk-resumen.xlsx"')],operations.workbook(series)
            users=db.rows("SELECT id,name FROM users WHERE role NOT IN (\'Administrador\',\'Superusuario\') AND active=1 AND password<>\'disabled\' ORDER BY name") if permissions["audit"] else []
            selected=query.get("usuario","") if permissions["audit"] else str(uid)
            if selected and not re.fullmatch(r"[1-9][0-9]{0,8}",selected):
                raise Notice("Selecciona un usuario válido.")
            if permissions["audit"] and selected and int(selected) not in {u["id"] for u in users}:
                selected=""
            offset=int(query["desde"]) if re.fullmatch(r"[0-9]{1,8}",query.get("desde","")) else 0
            activity=db.rows("""SELECT u.name,a.stamp,a.route,a.action FROM (
                SELECT id,uid,stamp,route,action FROM activity
                UNION ALL
                SELECT -e.id,e.author,e.stamp,'/incidencias/' || CAST(e.issue AS TEXT),'Seguimiento histórico'
                FROM events e WHERE e.id<=(SELECT last_event FROM activity_baseline WHERE id=1)
                ) a JOIN users u ON u.id=a.uid
                WHERE (?=0 OR a.uid=?) ORDER BY a.stamp DESC, a.id DESC LIMIT 101 OFFSET ?""",
                int(selected or 0),int(selected or 0),offset)
            if agent:
                # Activity routes may refer to tickets outside the current department.
                visible_ids={i["id"] for i in issues}
                activity=[a for a in activity if not (m:=re.match(r"/incidencias/([0-9]+)(?:/|$)",a["route"])) or int(m[1]) in visible_ids]
            report=bi.dataset(db,uid,admin,env,now,Notice)
            if report["report_department"] is not None:
                # The separate audit log is not department-scoped; never expose it in restricted BI.
                activity=[];users=[]
            return page("reportes.html",**ctx,bi=report,series=series,activity=activity[:100],users=users,
                        selected=selected if permissions["audit"] else "",offset=offset,more=len(activity)>100)
        dashboard_people=[]
        reopened_count=0
        reopened=set()
        dashboard_sla={}
        if path=="/":
            dashboard_people=db.rows("""SELECT DISTINCT u.id,u.name,CASE WHEN EXISTS(
                SELECT 1 FROM sessions s WHERE s.uid=u.id AND s.expires>?) THEN 1 ELSE 0 END AS active
                FROM users u JOIN members m ON m.uid=u.id JOIN projects p ON p.id=m.project"""+scope+
                (" AND " if scope else " WHERE ")+"u.password<>'disabled' AND u.active=1 AND NOT EXISTS(SELECT 1 FROM archived_projects a WHERE a.project=p.id) ORDER BY u.name",
                now,*args)
            reopened={row["issue"] for row in db.rows("""SELECT DISTINCT e.issue FROM events e JOIN issues i ON i.id=e.issue
                JOIN projects p ON p.id=i.project"""+issue_scope+" AND e.body LIKE ?",*visibility_args,"Estado: Resuelta → En atención%")}
            reopened_count=sum(i["id"] in reopened and i["state"] not in ("Resuelta","Cerrada") for i in issues)
            dashboard_sla=sla_catalog.clocks(db,issues,now)
        return page("panel.html",stats=stats,teams=teams,people=sorted(people.items(), key=lambda pair:pair[1]),
                    dashboard_people=dashboard_people,reopened_count=reopened_count,reopened_ids=reopened,dashboard_sla=dashboard_sla,schedule_kinds=schedule_kinds,
                    manage=permissions["manage"],qs=urlencode(query), **ctx, issues=filtered, all_issues=issues, query=query)
    raise Notice("Página no disponible.",404)


def application(env, start_response):
    path = env.get("PATH_INFO","/")
    form_targets = "'self' https://login.microsoftonline.com" if path == "/outlook" else "'self'"
    frame=bool(re.fullmatch(r"/manuales/[1-9][0-9]*/ver",path))
    ancestors="'self'" if frame else "'none'"
    image_sources = "; img-src 'self' data:" if re.fullmatch(r"/incidencias/[1-9][0-9]*",path) else ""
    headers = [("X-Content-Type-Options","nosniff"),("X-Frame-Options","SAMEORIGIN" if frame else "DENY"),("Referrer-Policy","no-referrer"),
               ("Permissions-Policy","camera=(), microphone=(), geolocation=(), payment=(), usb=()"),
               ("Cross-Origin-Resource-Policy","same-origin"),
               ("Content-Security-Policy",f"default-src 'self'{image_sources}; object-src 'none'; frame-ancestors {ancestors}; form-action {form_targets}; base-uri 'none'")]
    if PG or env.get("wsgi.url_scheme")=="https":
        headers.append(("Strict-Transport-Security","max-age=31536000"))
    if path=="/service-worker.js" and env.get("REQUEST_METHOD")=="GET":
        start_response("200 OK",headers+[("Content-Type","text/javascript; charset=utf-8"),("Cache-Control","no-cache")])
        return [(ROOT/"static"/"service-worker.js").read_bytes()]
    if path.startswith("/static/"):
        filename = path.removeprefix("/static/")
        file = ROOT/"static"/filename
        if re.fullmatch(r"[a-z0-9_.-]+",filename) and file.is_file():
            start_response("200 OK",headers+[("Content-Type",mimetypes.guess_type(filename)[0] or "application/octet-stream"),("Content-Length",str(file.stat().st_size))])
            return env.get("wsgi.file_wrapper", __import__("wsgiref.util",fromlist=["FileWrapper"]).FileWrapper)(file.open("rb"),65536)
    db = DB()
    try:
        try:
            code, extra, body = portal(db,env,headers.append)
            actor=env.get("desk.actor")
            method=env["REQUEST_METHOD"]
            if actor and not path.startswith("/api/academia/") and path not in ("/api/presence/heartbeat","/api/admin/usuarios/bulk-preview") and ((method in ("POST","PUT","PATCH","DELETE") and code in (200,303) and (path!="/login" or code==303))
                          or (method=="GET" and code==200 and (path.endswith("/descargar") or path in ("/reportes/excel","/reportes/exportar-excel-bi")))):
                action=env.get("desk.action") or ("Descarga" if method=="GET" else {
                    "/login":"Inicio de sesión","/salir":"Cierre de sesión",
                    "/clave":"Cambio de contraseña","/slack":"Mensaje en Slack",
                    "/incidencias/nueva":"Creación de incidencia"}.get(path,"Actualización"))
                db.run("INSERT INTO activity(uid,stamp,route,action) VALUES(?,?,?,?)",actor,int(time.time()),path,action)
            audited_write=method in ("POST","PUT","PATCH","DELETE") and path not in ("/salir","/clave","/control-de-acceso/clave","/api/presence/heartbeat","/api/admin/usuarios/bulk-preview","/api/ayuda","/api/recorrido") 
            if actor and env.get("desk.control_total") and audited_write:
                # No request bodies, credentials, cookies, or query strings enter the audit trail.
                target=str(env.get("desk.audit_target",""))[:160]
                action=str(env.get("desk.action",""))[:180]
                event="control_total: "+method+" "+path[:240]+(" · "+target if target else "")+(" · "+action if action else "")
                outcome="correcto" if 200<=code<400 else "rechazado "+str(code)
                security.audit(db,env,int(time.time()),event,outcome,actor)
            elif actor and path.startswith("/api/admin/") and method in ("POST","PUT","PATCH","DELETE") and code==200:
                security.audit(db,env,int(time.time()),"operacion_administrativa","correcto",actor)
            db.conn.commit()
        except Notice as err:
            db.conn.rollback()
            if err.status in (401,403):
                security.audit(db,env,int(time.time()),"acceso_denegado",str(err.status),env.get("desk.actor"))
            if env.get("desk.control_total") and env.get("desk.actor") and env["REQUEST_METHOD"] in ("POST","PUT","PATCH","DELETE"):
                security.audit(db,env,int(time.time()),"control_total: "+env["REQUEST_METHOD"]+" "+path[:240],"rechazado "+str(err.status),env["desk.actor"])
            if err.status in (401,403) or (env.get("desk.control_total") and env.get("desk.actor") and env["REQUEST_METHOD"] in ("POST","PUT","PATCH","DELETE")):
                db.conn.commit()
            if path.endswith("/quick-update") or path.startswith("/api/") or path=="/plantillas/imagen" or (path=="/clasificaciones" and env.get("HTTP_ACCEPT")=="application/json") or (env.get("REQUEST_METHOD")=="POST" and re.fullmatch(r"/incidencias/[1-9][0-9]{0,8}",path) and env.get("HTTP_ACCEPT")=="application/json"):
                code,extra,body=err.status,[("Content-Type","application/json")],json.dumps({"error":err.message}).encode()
            else:
                code, extra, body = err.status, [], views.get_template("error.html").render(message=err.message).encode()
    finally:
        db.conn.close()
    if not any(k == "Content-Type" for k, _ in extra):
        extra.append(("Content-Type","text/html; charset=utf-8"))
    start_response(f"{code} {HTTPStatus(code).phrase}",headers+extra+[("Cache-Control","no-store")])
    return [body]


if __name__=="__main__":
    initialize()
    if sys.argv[1:] != ["init"]:
        from wsgiref.simple_server import make_server
        make_server("127.0.0.1",8000,application).serve_forever()



