"""Canal opcional de Microsoft Graph para el buzón de soporte."""
from clients import assign_folio, intake_project, project_client
from iam_catalogs import default_priority
from outlook import MAILBOX, token as delegated_token
import hashlib
import base64
import json
import os
import re
import secrets
import time
from datetime import datetime, timezone
from urllib.error import HTTPError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen

GRAPH = "https://graph.microsoft.com/v1.0/me"
PROJECT = "Mesa de ayuda por correo"

def install(db, ident):
    for table in [
        "mail_threads(issue INTEGER PRIMARY KEY REFERENCES issues, address TEXT NOT NULL, tag TEXT NOT NULL UNIQUE)",
        "mail_seen(message TEXT PRIMARY KEY)",
        "mail_cursor(mailbox TEXT PRIMARY KEY, url TEXT NOT NULL)",
        f"mail_out(id {ident}, issue INTEGER NOT NULL REFERENCES mail_threads(issue), body TEXT NOT NULL)",
    ]:
        db.run("CREATE TABLE IF NOT EXISTS " + table)

def ensure_chat_link(db,iid,address):
    code=secrets.token_urlsafe(32)
    result=db.run("""INSERT INTO public_reports(issue,access_hash,requester) VALUES(?,?,?)
        ON CONFLICT(issue) DO NOTHING""",iid,hashlib.sha256(code.encode()).hexdigest(),address)
    if result.rowcount:
        origin=os.getenv("ASIT_PUBLIC_ORIGIN","https://asit-desk-production.up.railway.app").rstrip("/")
        return origin+"/consultar#"+code
    return None

def receive(db, message):
    if "@removed" in message:
        return
    address = message.get("from", {}).get("emailAddress", {}).get("address", "").strip().lower()
    headers = {h["name"].lower(): h["value"].lower() for h in message.get("internetMessageHeaders", [])}
    if not re.fullmatch(r"[^\s<>@,;]+@[^\s<>@,;]+", address) or address == MAILBOX:
        return
    automatic = (headers.get("auto-submitted","no")!="no" or
                 headers.get("return-path","").strip()=="<>" or "list-id" in headers or
                 headers.get("precedence") in ("list","bulk","junk") or
                 address.split("@")[0] in ("mailer-daemon","postmaster"))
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
    conversation = MAILBOX + ":" + (message.get("conversationId") or message["id"])
    thread = db.one("""SELECT t.issue FROM outlook_threads o JOIN mail_threads t ON t.issue=o.issue
        WHERE o.conversation=? AND t.address=?""",conversation,address)
    event_body = "De: " + address + "\n" + body
    if thread:
        iid = thread["issue"]
        db.run("UPDATE outlook_threads SET message=? WHERE issue=?",message["id"],iid)
        db.run("INSERT INTO issue_chat(issue,speaker,message,stamp) VALUES(?,?,?,?)",
               iid,"Solicitante · correo",body,now)
        if not automatic and db.run(
            "UPDATE issues SET state='En atención' WHERE id=? AND state='Resuelta'", iid
        ).rowcount:
            db.run("DELETE FROM resolutions WHERE issue=?", iid)
            event_body = "Estado: Resuelta → En atención\n" + event_body
        db.run("UPDATE issues SET updated=CASE WHEN updated>=? THEN updated+1 ELSE ? END WHERE id=?", now, now, iid)
    else:
        owner = db.one("SELECT id FROM users WHERE role='Administrador' ORDER BY id LIMIT 1")["id"]
        pid = intake_project(db,"mail",PROJECT,"Solicitudes recibidas por correo electrónico",owner)
        iid = db.one("INSERT INTO issues(project,title,impact,priority,state,reporter,updated) VALUES(?,?,?,?,'Nueva',?,?) RETURNING id",
                     pid, subject[:200], body, default_priority(db), uid, now)["id"]
        db.run("INSERT INTO mail_threads VALUES(?,?,?)", iid, address, secrets.token_hex(8))
        db.run("INSERT INTO outlook_threads VALUES(?,?,?)",iid,conversation,message["id"])
        client = project_client(subject)
        folio = assign_folio(db,iid,client)
        if client:
            db.run("INSERT INTO issue_clients VALUES(?,?)",iid,client)
        if not automatic:
            link=ensure_chat_link(db,iid,address)
            db.run("INSERT INTO mail_out(issue,body) VALUES(?,?)", iid, f"Registramos tu solicitud con el folio {folio}. Continúa la conversación con el equipo de soporte en este enlace privado:\n{link}")
    db.run("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?)", iid, uid, event_body, now)

def graph(url, token, payload=None, prefer='IdType="ImmutableId", outlook.body-content-type="text"'):
    if urlsplit(url).netloc != "graph.microsoft.com" or urlsplit(url).scheme != "https":
        raise ValueError("Enlace de Microsoft Graph inválido")
    headers = {"Authorization":"Bearer "+token, "Prefer":prefer, "Content-Type":"application/json"}
    with urlopen(Request(url, data=json.dumps(payload).encode() if payload is not None else None, headers=headers), timeout=25) as response:
        data = response.read()
        return json.loads(data) if data else {}

def sync(db):
    account=db.one("SELECT refresh FROM outlook_auth WHERE mailbox=?",MAILBOX)
    if not account:
        return
    auth=delegated_token(grant_type="refresh_token",refresh_token=account["refresh"])
    token=auth["access_token"]
    if auth.get("refresh_token"):
        db.run("UPDATE outlook_auth SET refresh=? WHERE mailbox=? AND refresh=?",auth["refresh_token"],MAILBOX,account["refresh"])
        db.conn.commit()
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
                message = graph(GRAPH+"/messages/"+quote(row["id"],safe="")+"?$select=id,conversationId,from,subject,body,internetMessageHeaders",token)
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
    for item in db.rows("""SELECT o.*,t.address,m.message FROM mail_out o JOIN mail_threads t ON t.issue=o.issue
            JOIN outlook_threads m ON m.issue=o.issue LEFT JOIN outbox_delivery d ON d.outgoing=o.id
            WHERE m.conversation LIKE ? AND (d.outgoing IS NULL OR (d.status='espera' AND d.retry_at<=?))
            ORDER BY o.id LIMIT 50""", MAILBOX + ":%", int(time.time())):
        files=db.rows("""SELECT f.filename,f.content FROM outbox_files x JOIN issue_files f ON f.id=x.file
            WHERE x.outgoing=?""",item["id"])
        reply={"body":{"contentType":"Text","content":item["body"]},"toRecipients":[{"emailAddress":{"address":item["address"]}}]}
        if files:
            reply["attachments"]=[{"@odata.type":"#microsoft.graph.fileAttachment","name":f["filename"],
                "contentBytes":base64.b64encode(bytes(f["content"])).decode()} for f in files]
        # Persist the attempt before the external call. If its outcome is unknown,
        # keep it visible for review instead of mailing the same reply twice.
        db.run("""INSERT INTO outbox_delivery VALUES(?,'por confirmar',0) ON CONFLICT(outgoing)
            DO UPDATE SET status='por confirmar',retry_at=0""",item["id"])
        db.conn.commit()
        try:
            graph(GRAPH+"/messages/"+quote(item["message"],safe="")+"/reply",token,{"message":reply})
        except HTTPError as exc:
            retry = exc.code in (401,429)
            delay = exc.headers.get("Retry-After","60")
            db.run("UPDATE outbox_delivery SET status=?,retry_at=? WHERE outgoing=?",
                   "espera" if retry else f"revisar HTTP {exc.code}",int(time.time())+(int(delay) if delay.isdigit() else 60),item["id"])
            db.conn.commit()
            continue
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
