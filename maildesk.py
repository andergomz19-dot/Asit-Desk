"""Canal opcional de Microsoft Graph para el buzón de soporte."""
from clients import assign_folio, intake_project, project_client
import json
import os
import re
import secrets
import time
from datetime import datetime, timezone
from urllib.error import HTTPError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen

MAILBOX = "egomez@amhi.mx"
GRAPH = "https://graph.microsoft.com/v1.0/users/" + quote(MAILBOX, safe="")
PROJECT = "Mesa de ayuda por correo"

def install(db, ident):
    for table in [
        "mail_threads(issue INTEGER PRIMARY KEY REFERENCES issues, address TEXT NOT NULL, tag TEXT NOT NULL UNIQUE)",
        "mail_seen(message TEXT PRIMARY KEY)",
        "mail_cursor(mailbox TEXT PRIMARY KEY, url TEXT NOT NULL)",
        f"mail_out(id {ident}, issue INTEGER NOT NULL REFERENCES mail_threads(issue), body TEXT NOT NULL)",
    ]:
        db.run("CREATE TABLE IF NOT EXISTS " + table)

def receive(db, message):
    if "@removed" in message:
        return
    address = message.get("from", {}).get("emailAddress", {}).get("address", "").strip().lower()
    headers = {h["name"].lower(): h["value"].lower() for h in message.get("internetMessageHeaders", [])}
    if (not re.fullmatch(r"[^\s<>@,;]+@[^\s<>@,;]+", address) or address == MAILBOX
            or headers.get("auto-submitted", "no") != "no" or headers.get("return-path","").strip() == "<>"
            or headers.get("precedence") in ("list", "bulk", "junk") or "list-id" in headers
            or address.split("@")[0] in ("mailer-daemon","postmaster")):
        return
    if not db.run("INSERT INTO mail_seen VALUES(?) ON CONFLICT DO NOTHING", message["id"]).rowcount:
        return
    subject = message.get("subject") or "(Sin asunto)"
    body = (message.get("body", {}).get("content") or "(Sin texto)")[:4000]
    now = int(time.time())
    # Dedicated internal actor. It has no usable login or project membership.
    actor = "ASIT:CORREO"
    db.run("INSERT INTO users(rfc,name,department,role,password,first_login) VALUES(?,?,?,'Usuario',?,1) ON CONFLICT(rfc) DO NOTHING",
           actor, "Correo de soporte", "Mesa de ayuda", "disabled")
    uid = db.one("SELECT id FROM users WHERE rfc=?", actor)["id"]
    match = re.search(r"\[ASIT-(\d+)-([0-9a-f]{16})\]", subject)
    thread = None
    if match and len(match[1]) <= 9:
        thread = db.one("SELECT issue FROM mail_threads WHERE issue=? AND tag=? AND address=?", int(match[1]), match[2], address)
    if thread:
        iid = thread["issue"]
        db.run("UPDATE issues SET updated=CASE WHEN updated>=? THEN updated+1 ELSE ? END WHERE id=?", now, now, iid)
    else:
        owner = db.one("SELECT id FROM users WHERE role='Administrador' ORDER BY id LIMIT 1")["id"]
        pid = intake_project(db,"mail",PROJECT,"Solicitudes recibidas por correo electrónico",owner)
        iid = db.one("INSERT INTO issues(project,title,impact,priority,state,reporter,updated) VALUES(?,?,?,'Media','Nueva',?,?) RETURNING id",
                     pid, subject[:200], body, uid, now)["id"]
        db.run("INSERT INTO mail_threads VALUES(?,?,?)", iid, address, secrets.token_hex(8))
        client = project_client(subject)
        folio = assign_folio(db,iid,client)
        if client:
            db.run("INSERT INTO issue_clients VALUES(?,?)",iid,client)
        db.run("INSERT INTO mail_out(issue,body) VALUES(?,?)", iid, f"Registramos tu solicitud con el folio {folio}. Responde a este mensaje para agregar información.")
    db.run("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?)", iid, uid, "De: " + address + "\n" + body, now)

def graph(url, token, payload=None, prefer='IdType="ImmutableId", outlook.body-content-type="text"'):
    if urlsplit(url).netloc != "graph.microsoft.com" or urlsplit(url).scheme != "https":
        raise ValueError("Enlace de Microsoft Graph inválido")
    headers = {"Authorization":"Bearer "+token, "Prefer":prefer, "Content-Type":"application/json"}
    with urlopen(Request(url, data=json.dumps(payload).encode() if payload is not None else None, headers=headers), timeout=25) as response:
        data = response.read()
        return json.loads(data) if data else {}

def sync(db):
    auth = urlencode({"client_id":os.environ["MS_CLIENT_ID"], "client_secret":os.environ["MS_CLIENT_SECRET"],
                      "scope":"https://graph.microsoft.com/.default", "grant_type":"client_credentials"}).encode()
    tenant = quote(os.environ["MS_TENANT_ID"], safe="")
    with urlopen(f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token", data=auth, timeout=20) as result:
        token = json.load(result)["access_token"]
    cursor = db.one("SELECT url FROM mail_cursor WHERE mailbox=?", MAILBOX)
    if cursor:
        url = cursor["url"]
    else:
        start = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        url = GRAPH + "/mailFolders/inbox/messages/delta?" + urlencode({"$filter":"receivedDateTime ge "+start, "$select":"id", "changeType":"created"})
        db.run("INSERT INTO mail_cursor VALUES(?,?)", MAILBOX, url)
        db.conn.commit()
    for _ in range(10):
        page = graph(url, token)
        for row in page["value"]:
            if "@removed" in row or db.one("SELECT message FROM mail_seen WHERE message=?", row["id"]):
                continue
            try:
                message = graph(GRAPH+"/messages/"+quote(row["id"],safe="")+"?$select=id,from,subject,body,internetMessageHeaders",token)
            except HTTPError as exc:
                if exc.code == 404:
                    continue
                raise
            receive(db, message)
        url = page.get("@odata.nextLink") or page["@odata.deltaLink"]
        db.run("UPDATE mail_cursor SET url=? WHERE mailbox=?",url,MAILBOX)
        db.conn.commit()
        if "@odata.nextLink" not in page:
            break
    for item in db.rows("SELECT o.*,t.tag,t.address,i.title FROM mail_out o JOIN mail_threads t ON t.issue=o.issue JOIN issues i ON i.id=o.issue ORDER BY o.id LIMIT 50"):
        subject = f"[ASIT-{item['issue']}-{item['tag']}] {item['title']}"
        graph(GRAPH+"/sendMail", token, {"message":{"subject":subject, "body":{"contentType":"Text","content":item["body"]},
              "toRecipients":[{"emailAddress":{"address":item["address"]}}], "internetMessageHeaders":[{"name":"x-asit-desk","value":"notification"}]}})
        db.run("DELETE FROM mail_out WHERE id=?",item["id"])
        db.conn.commit()

def run_worker(log):
    from desk import DB
    while True:
        db = None
        delay = 60
        try:
            db = DB()
            if db.one("SELECT pg_try_advisory_lock(71833421) AS acquired")["acquired"]:
                sync(db)
        except HTTPError as exc:
            log.warning("Microsoft Graph HTTP %s", exc.code)
            retry = exc.headers.get("Retry-After","")
            if retry.isdigit():
                delay = max(delay,int(retry))
        except Exception as exc:
            log.warning("Sincronización de correo pendiente (%s)",type(exc).__name__)
        finally:
            if db:
                db.conn.close()
        time.sleep(delay)
