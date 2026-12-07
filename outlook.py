"""Consentimiento Microsoft delegado por buzón corporativo."""
import base64
import hashlib
import json
import os
import re
import secrets
import time
from datetime import datetime, timezone
from urllib.error import URLError
from urllib.parse import urlencode, quote
from urllib.request import urlopen

MAILBOX="helpdesk@amhi.mx"
TENANT = os.getenv("MS_TENANT_ID") or "organizations"
AUTH = f"https://login.microsoftonline.com/{TENANT}/oauth2/v2.0/"
CALLBACK=os.getenv("OUTLOOK_CALLBACK","https://asit-desk-production.up.railway.app/outlook/regreso")
SCOPES="offline_access User.Read Mail.Read Mail.Send User.ReadBasic.All"

def token(**params):
    params.update(client_id=os.environ["MS_CLIENT_ID"],client_secret=os.environ["MS_CLIENT_SECRET"])
    with urlopen(AUTH+"token",urlencode(params).encode(),timeout=20) as response:
        return json.load(response)


SHARED_SCOPES = SCOPES + " Mail.Read.Shared Mail.Send.Shared"
GRAPH_ROOT = "https://graph.microsoft.com/v1.0"

def install(db):
    db.run("""CREATE TABLE IF NOT EXISTS area_mailboxes(
        mailbox TEXT PRIMARY KEY, department INTEGER NOT NULL REFERENCES iam_departments(id),
        mode TEXT NOT NULL CHECK(mode IN ('direct','shared')), active INTEGER NOT NULL DEFAULT 0)""")
    db.run("""CREATE TABLE IF NOT EXISTS outlook_state_targets(
        session TEXT PRIMARY KEY, state TEXT NOT NULL, mailbox TEXT NOT NULL)""")

def root(mailbox, mode="direct"):
    return GRAPH_ROOT + ("/users/" + quote(mailbox, safe="") if mode=="shared" else "/me")

def get_mailbox(db, mailbox):
    if mailbox == MAILBOX:
        return dict(mailbox=MAILBOX, mode="direct", area=None, active=1)
    row = db.one("""SELECT b.mailbox,b.mode,b.active,d.name AS area
        FROM area_mailboxes b JOIN iam_departments d ON d.id=b.department
        WHERE b.mailbox=? AND d.active=1 AND d.deleted=0""", mailbox)
    return dict(row) if row else None

def active_mailboxes(db):
    rows = db.rows("""SELECT b.mailbox,b.mode,d.name AS area FROM area_mailboxes b
        JOIN iam_departments d ON d.id=b.department
        WHERE b.active=1 AND d.active=1 AND d.deleted=0 ORDER BY b.mailbox""")
    return [get_mailbox(db, MAILBOX)] + [dict(r) for r in rows]

def valid_address(mailbox):
    return len(mailbox)<=254 and bool(re.fullmatch(r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)+",mailbox))

def route(db,path,method,session,params,ctx,page,redirect,notice,graph,form=None):
    form=form or {}
    if path=="/outlook" and method=="GET":
        accounts=[dict(get_mailbox(db,MAILBOX),connected=bool(db.one("SELECT 1 FROM outlook_auth WHERE mailbox=?",MAILBOX)))]
        accounts += [dict(r) for r in db.rows("""SELECT b.*,d.name AS area,d.active AS department_active,d.deleted AS department_deleted,
            CASE WHEN a.mailbox IS NULL THEN 0 ELSE 1 END AS connected
            FROM area_mailboxes b JOIN iam_departments d ON d.id=b.department
            LEFT JOIN outlook_auth a ON a.mailbox=b.mailbox ORDER BY d.name,b.mailbox""")]
        contacts_count=db.one("SELECT COUNT(*) AS n FROM mail_contacts")["n"]
        contacts=[dict(r) for r in db.rows("SELECT name,email FROM mail_contacts ORDER BY name,email LIMIT 200")]
        dir_notice=""
        if params.get("dir_ok"):
            ok_n=params["dir_ok"][-1]
            skip_n=params.get("dir_skip",["0"])[-1]
            dir_notice=f"Se cargaron {ok_n} correos al directorio" + (f" ({skip_n} filas omitidas)." if skip_n!="0" else ".")
        elif params.get("dir_msg"):
            dir_notice=params["dir_msg"][-1]
        return page("outlook.html",mailbox=MAILBOX,connected=accounts[0]["connected"],accounts=accounts,
                    departments=db.rows("SELECT id,name FROM iam_departments WHERE active=1 AND deleted=0 ORDER BY name"),
                    callback=CALLBACK,contacts_count=contacts_count,contacts=contacts,dir_notice=dir_notice,**ctx)
    if path=="/outlook" and method=="POST":
        action=form.get("action","connect")
        mailbox=form.get("mailbox",MAILBOX).strip().lower()
        if action=="save":
            department=form.get("department","")
            mode=form.get("mode","direct")
            if mailbox==MAILBOX or not valid_address(mailbox) or mode not in ("direct","shared"):
                raise notice("Indica un buzón corporativo válido distinto del general.")
            if not re.fullmatch(r"[0-9]{1,9}",department) or not db.one(
                "SELECT id FROM iam_departments WHERE id=? AND active=1 AND deleted=0",int(department)):
                raise notice("Selecciona un departamento activo.")
            existing=db.one("SELECT mode FROM area_mailboxes WHERE mailbox=?",mailbox)
            if existing and existing["mode"]!=mode:
                raise notice("El modo de un buzón registrado no puede cambiarse para conservar su historial.")
            db.run("""INSERT INTO area_mailboxes(mailbox,department,mode,active) VALUES(?,?,?,0)
                ON CONFLICT(mailbox) DO UPDATE SET department=excluded.department""",mailbox,int(department),mode)
            return redirect("/outlook")
        target=get_mailbox(db,mailbox)
        if not target:
            raise notice("Buzón o departamento no disponible.")
        if action in ("enable","disable"):
            if mailbox==MAILBOX:
                raise notice("El buzón general se conserva independiente.")
            if action=="enable" and not db.one("SELECT 1 FROM outlook_auth WHERE mailbox=?",mailbox):
                raise notice("Autoriza el buzón con Microsoft antes de activarlo.")
            db.run("UPDATE area_mailboxes SET active=? WHERE mailbox=?",int(action=="enable"),mailbox)
            return redirect("/outlook")
        if action!="connect":
            raise notice("Acción no disponible.")
        if not all(os.getenv(k) for k in ("MS_CLIENT_ID","MS_CLIENT_SECRET")):
            raise notice("Configura la aplicación Microsoft en Railway.")
        verifier=secrets.token_urlsafe(48)
        challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        state=secrets.token_urlsafe(32)
        db.run("""INSERT INTO outlook_states VALUES(?,?,?,?) ON CONFLICT(session) DO UPDATE SET
            state=excluded.state,verifier=excluded.verifier,expires=excluded.expires""",session,state,verifier,int(time.time())+600)
        db.run("""INSERT INTO outlook_state_targets VALUES(?,?,?) ON CONFLICT(session) DO UPDATE SET
            state=excluded.state,mailbox=excluded.mailbox""",session,state,mailbox)
        shared=target["mode"]=="shared"
        return redirect(AUTH+"authorize?"+urlencode(dict(client_id=os.environ["MS_CLIENT_ID"],redirect_uri=CALLBACK,
            response_type="code",scope=SHARED_SCOPES if shared else SCOPES,state=state,code_challenge=challenge,
            code_challenge_method="S256",login_hint=MAILBOX if shared else mailbox,
            **({"prompt":"consent"} if mailbox==MAILBOX else {}))))
    row=db.one("SELECT * FROM outlook_states WHERE session=?",session)
    if method!="GET" or not row or row["expires"]<time.time() or row["state"]!=params.get("state",[""])[0] or not params.get("code"):
        raise notice("Autorización incompleta. Abre Outlook y vuelve a conectar.")
    pending=db.one("SELECT mailbox FROM outlook_state_targets WHERE session=? AND state=?",session,row["state"])
    mailbox=pending["mailbox"] if pending else MAILBOX
    target=get_mailbox(db,mailbox)
    if not target:
        raise notice("El buzón ya no está disponible.")
    shared=target["mode"]=="shared"
    expected=MAILBOX if shared else mailbox
    try:
        auth=token(grant_type="authorization_code",code=params["code"][0],redirect_uri=CALLBACK,code_verifier=row["verifier"])
        me=graph(GRAPH_ROOT+"/me?$select=mail,userPrincipalName",auth["access_token"])
        if expected not in ((me.get("mail") or "").lower(),(me.get("userPrincipalName") or "").lower()):
            raise notice("Debes autorizar la cuenta "+expected)
        if shared:
            graph(root(mailbox,"shared")+"/mailFolders/inbox?$select=id",auth["access_token"])
        db.run("INSERT INTO outlook_auth VALUES(?,?) ON CONFLICT(mailbox) DO UPDATE SET refresh=excluded.refresh",mailbox,auth["refresh_token"])
    except (URLError,KeyError,TimeoutError):
        raise notice("Microsoft no completó la conexión. Revisa el consentimiento, permisos de Exchange y URI de redirección.")
    start=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    delta=root(mailbox,target["mode"])+"/mailFolders/inbox/messages/delta?"+urlencode({"$filter":"receivedDateTime ge "+start,"$select":"id","changeType":"created"})
    db.run("INSERT INTO mail_cursor VALUES(?,?) ON CONFLICT(mailbox) DO NOTHING",mailbox,delta)
    db.run("DELETE FROM outlook_states WHERE session=?",session)
    db.run("DELETE FROM outlook_state_targets WHERE session=?",session)
    return redirect("/outlook")
