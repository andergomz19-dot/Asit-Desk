"""Consentimiento Microsoft delegado para un único buzón corporativo de soporte."""
import base64
import hashlib
import json
import os
import secrets
import time
from datetime import datetime, timezone
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import urlopen

MAILBOX="helpdesk@amhi.mx"
TENANT = os.getenv("MS_TENANT_ID") or "organizations"
AUTH = f"https://login.microsoftonline.com/{TENANT}/oauth2/v2.0/"
CALLBACK=os.getenv("OUTLOOK_CALLBACK","https://asit-desk-production.up.railway.app/outlook/regreso")
SCOPES="offline_access User.Read Mail.Read Mail.Send"

def token(**params):
    params.update(client_id=os.environ["MS_CLIENT_ID"],client_secret=os.environ["MS_CLIENT_SECRET"])
    with urlopen(AUTH+"token",urlencode(params).encode(),timeout=20) as response:
        return json.load(response)

def route(db,path,method,session,params,ctx,page,redirect,notice,graph):
    if path=="/outlook" and method=="GET":
        return page("outlook.html",mailbox=MAILBOX,connected=db.one("SELECT mailbox FROM outlook_auth WHERE mailbox=?",MAILBOX),callback=CALLBACK,**ctx)
    if path=="/outlook" and method=="POST":
        if not all(os.getenv(k) for k in ("MS_CLIENT_ID","MS_CLIENT_SECRET")):
            raise notice("Configura la aplicación Microsoft en Railway.")
        verifier=secrets.token_urlsafe(48)
        challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        state=secrets.token_urlsafe(32)
        db.run("""INSERT INTO outlook_states VALUES(?,?,?,?) ON CONFLICT(session) DO UPDATE SET
            state=excluded.state,verifier=excluded.verifier,expires=excluded.expires""",session,state,verifier,int(time.time())+600)
        return redirect(AUTH+"authorize?"+urlencode(dict(client_id=os.environ["MS_CLIENT_ID"],redirect_uri=CALLBACK,response_type="code",scope=SCOPES,state=state,code_challenge=challenge,code_challenge_method="S256",login_hint=MAILBOX)))
    row=db.one("SELECT * FROM outlook_states WHERE session=?",session)
    if method!="GET" or not row or row["expires"]<time.time() or row["state"]!=params.get("state",[""])[0] or not params.get("code"):
        raise notice("Autorización incompleta. Abre Outlook en el menú y vuelve a conectar.")
    try:
        auth=token(grant_type="authorization_code",code=params["code"][0],redirect_uri=CALLBACK,code_verifier=row["verifier"])
        me=graph("https://graph.microsoft.com/v1.0/me?$select=mail,userPrincipalName",auth["access_token"])
        if MAILBOX not in ((me.get("mail") or "").lower(),(me.get("userPrincipalName") or "").lower()):
            raise notice("Debes autorizar la cuenta "+MAILBOX)
        db.run("INSERT INTO outlook_auth VALUES(?,?) ON CONFLICT(mailbox) DO UPDATE SET refresh=excluded.refresh",MAILBOX,auth["refresh_token"])
    except (URLError,KeyError,TimeoutError):
        raise notice("Microsoft no completó la conexión. Revisa los permisos y el URI de redirección.")
    start=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    delta="https://graph.microsoft.com/v1.0/me/mailFolders/inbox/messages/delta?"+urlencode({"$filter":"receivedDateTime ge "+start,"$select":"id","changeType":"created"})
    db.run("INSERT INTO mail_cursor VALUES(?,?) ON CONFLICT(mailbox) DO NOTHING",MAILBOX,delta)
    db.run("DELETE FROM outlook_states WHERE session=?",session)
    return redirect("/outlook")
