"""Conservative incoming-mail correlation; no network or outbound delivery."""
import base64
import hashlib
import json
import re
import unicodedata
import time

WINDOW=30*86400
LIMIT=200
PREFIX=re.compile(r"^\s*(?:re|rv|fw|fwd|res|respuesta|reenv[ií]o)\s*:\s*",re.I)
MID=re.compile(r"<[^<>\s]{1,500}@[^<>\s]{1,250}>")
ADDRESS=re.compile(r"^[^\s<>@,;]+@[^\s<>@,;]+$")

def install(db):
    db.run("""CREATE TABLE IF NOT EXISTS mail_correlation(
        message TEXT PRIMARY KEY, issue INTEGER NOT NULL REFERENCES issues(id) ON DELETE CASCADE,
        mid TEXT NOT NULL, conversation TEXT NOT NULL, subject TEXT NOT NULL,
        sender TEXT NOT NULL, participants TEXT NOT NULL, body TEXT NOT NULL, stamp INTEGER NOT NULL, origin INTEGER NOT NULL DEFAULT 0)""")
    for col in ("mid","conversation","subject","issue"):
        db.run("CREATE INDEX IF NOT EXISTS mail_correlation_"+col+" ON mail_correlation("+col+")")
    db.run("""CREATE TABLE IF NOT EXISTS mail_correlation_review(
        message TEXT PRIMARY KEY, mailbox TEXT NOT NULL, sender TEXT NOT NULL, subject TEXT NOT NULL,
        candidates TEXT NOT NULL, reason TEXT NOT NULL, preview TEXT NOT NULL, filenames TEXT NOT NULL, payload TEXT NOT NULL, stamp INTEGER NOT NULL)""")

def normal(value):
    return " ".join(unicodedata.normalize("NFKC",str(value or "")).casefold().split())

def subject_key(value):
    value=str(value or "")
    while (m:=PREFIX.match(value)):
        value=value[m.end():]
    return normal(value)[:500]

def digest_mid(value):
    return hashlib.sha256(value.strip().encode()).hexdigest()

def headers(message):
    return {str(h.get("name","")).casefold():str(h.get("value","")) for h in message.get("internetMessageHeaders",[]) if isinstance(h,dict)}

def sender(message):
    return str(((message.get("from") or {}).get("emailAddress") or {}).get("address") or "").strip().casefold()

def participants(message,service_addresses):
    result={sender(message)}
    for field in ("toRecipients","ccRecipients"):
        for item in message.get(field,[]) or []:
            value=str((item.get("emailAddress") or {}).get("address") or "").strip().casefold()
            if len(value)<=254 and ADDRESS.fullmatch(value):result.add(value)
    return sorted(x for x in result if x and x not in service_addresses)[:100]

def body_key(value):
    return normal(re.sub(r"(?m)^\s*>\s*","",str(value or "")[:12000]))

def quote_match(incoming,previous):
    # Require a substantial, specific quoted passage, not a greeting or signature.
    old=body_key(previous)
    if len(old)<80:return False
    # First substantive excerpt is less likely to be a shared footer.
    excerpt=old[:min(240,len(old))]
    return len(set(re.findall(r"\w+",excerpt)))>=12 and excerpt in body_key(incoming)

def metadata(message,services):
    h=headers(message)
    value=message.get("internetMessageId") or h.get("message-id","")
    mid=digest_mid(value) if isinstance(value,str) and MID.fullmatch(value.strip()) else ""
    refs=[digest_mid(v) for v in MID.findall(h.get("in-reply-to","")+" "+h.get("references",""))[-50:]]
    subject=str(message.get("subject") or "")
    body=str((message.get("body") or {}).get("content") or "")
    return dict(mid=mid,refs=refs,conversation=str(message.get("conversationId") or "")[:1000],
        subject=subject_key(subject),sender=sender(message),participants=participants(message,services),
        body=body[:12000],reply=bool(PREFIX.match(subject) or refs))

def remember(db,key,iid,message,services,now,origin=False):
    m=metadata(message,services)
    db.run("""INSERT INTO mail_correlation(message,issue,mid,conversation,subject,sender,participants,body,stamp,origin)
        VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(message) DO NOTHING""",key,iid,m["mid"],m["conversation"],m["subject"],m["sender"],
        json.dumps(m["participants"]),m["body"],now,int(origin))

def match(db,message,mailbox,services,now):
    """Return (issue, reason, review candidates). Never match on subject alone."""
    from clients import project_client
    m=metadata(message,services)
    address=m["sender"]
    if not address:return None,"new",[]
    trusted=address not in services
    conversation=mailbox+":"+m["conversation"] if m["conversation"] else ""
    # Include the legacy mailbox-scoped conversation; same original sender is trusted as before.
    legacy=db.rows("""SELECT t.issue,t.address,o.conversation,i.title,i.impact,c.client
        FROM outlook_threads o JOIN mail_threads t ON t.issue=o.issue JOIN issues i ON i.id=t.issue
        LEFT JOIN issue_clients c ON c.issue=i.id WHERE o.conversation=?""",conversation) if conversation else []
    records={}
    def collect(rows):
        for row in rows:records[row["message"]]=dict(row)
    if m["refs"]:
        collect(db.rows("SELECT * FROM mail_correlation WHERE mid IN ("+",".join("?" for _ in m["refs"])+") LIMIT 201",*m["refs"]))
    if m["conversation"]:
        collect(db.rows("SELECT * FROM mail_correlation WHERE conversation=? LIMIT 201",m["conversation"]))
    if m["reply"] and m["subject"]:
        collect(db.rows("SELECT * FROM mail_correlation WHERE subject=? AND stamp>=? ORDER BY stamp DESC LIMIT 201",m["subject"],now-WINDOW))
    if len(records)>LIMIT:return None,"too-many-candidates",sorted({r["issue"] for r in records.values()})[:LIMIT]
    strong=set(); weak=set(); reference_issues=set(); reference_strong=set()
    incoming_client=project_client(m["subject"])
    for r in records.values():
        iid=r["issue"]
        original=db.one("SELECT t.address,c.client FROM mail_threads t LEFT JOIN issue_clients c ON c.issue=t.issue WHERE t.issue=?",iid)
        if not original:continue
        known=(set(json.loads(r["participants"]))|{original["address"].casefold(),r["sender"]})-services
        ref=bool(r["mid"] and r["mid"] in m["refs"])
        same=bool(m["conversation"] and m["conversation"]==r["conversation"])
        title=bool(m["subject"] and m["subject"]==r["subject"])
        quoted=title and quote_match(m["body"],r["body"])
        # A fresh message with the same topic is not automatically a reply.
        same=same and (m["reply"] or quoted or not title)
        if ref:reference_issues.add(iid)
        if not (ref or same or quoted):
            if title and m["reply"] and (address in known or set(m["participants"]) & known):
                weak.add(iid)
            continue
        if incoming_client and original["client"] and incoming_client!=original["client"]:
            weak.add(iid);continue
        # Same conversation across mailboxes is only sufficient with subject
        # or reference evidence. The original sender may change subject within the local thread.
        original_same=any(x["issue"]==iid and x["address"].casefold()==address for x in legacy)
        if trusted and address in known and (ref or (same and (title or original_same)) or quoted):
            strong.add(iid)
            if ref:reference_strong.add(iid)
        else:weak.add(iid)
    for r in legacy:
        iid=r["issue"]
        if incoming_client and r["client"] and incoming_client!=r["client"]:
            weak.add(iid);continue
        title=bool(m["subject"] and m["subject"]==subject_key(r["title"]))
        quoted=title and quote_match(m["body"],r["impact"])
        if not (m["reply"] or quoted or not title or (not m["mid"] and trusted and r["address"].casefold()==address)):continue
        if trusted and r["address"].casefold()==address:strong.add(iid)
        else:weak.add(iid)
    # Historical tickets without metadata: an exact subject + quoted original
    # body supplies review evidence; never assume new participants are authorized.
    if m["reply"] and m["subject"] and not strong:
        rows=db.rows("""SELECT t.issue,t.address,i.title,i.impact,c.client FROM mail_threads t
            JOIN issues i ON i.id=t.issue LEFT JOIN issue_clients c ON c.issue=i.id
            WHERE i.updated>=? ORDER BY i.updated DESC LIMIT 250""",now-WINDOW)
        for r in rows:
            if subject_key(r["title"])!=m["subject"]:continue
            if incoming_client and r["client"] and incoming_client!=r["client"]:continue
            if quote_match(m["body"],r["impact"]):
                if trusted and r["address"].casefold()==address:strong.add(r["issue"])
                else:weak.add(r["issue"])
            elif r["address"].casefold() in set(m["participants"]):weak.add(r["issue"])
    # Direct References and conflicting candidate chains must never silently merge.
    possible=strong|weak|reference_issues
    if len(reference_strong)==1 and reference_issues==reference_strong:
        return next(iter(reference_strong)),"reference",[]
    if len(strong)==1 and possible==strong:
        return next(iter(strong)),"correlated",[]
    if possible:return None,"ambiguous-or-unverified",sorted(possible)[:LIMIT]
    return None,"new",[]


def hold(db,key,message,attachments,skipped,mailbox,forced_area,candidates,reason,now):
    # Keep all evidence, including attachments, without assigning a folio.
    payload=dict(message={k:v for k,v in message.items() if k!="_inline_cids"},
        inline_cids=[[k[0],k[1].hex(),v] for k,v in message.get("_inline_cids",{}).items()],
        attachments=[[a[0],base64.b64encode(bytes(a[1])).decode(),bool(len(a)>2 and a[2])] for a in attachments],
        skipped=list(skipped),forced_area=forced_area)
    db.run("""INSERT INTO mail_correlation_review(message,mailbox,sender,subject,candidates,reason,preview,filenames,payload,stamp)
        VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(message) DO NOTHING""",key,mailbox,sender(message),
        str(message.get("subject") or "")[:500],json.dumps(candidates),reason,
        str((message.get("body") or {}).get("content") or "")[:4000],json.dumps([a[0] for a in attachments]),json.dumps(payload),now)

def review_rows(db):
    rows=[]
    for row in db.rows("SELECT message,mailbox,sender,subject,candidates,reason,preview,filenames,stamp FROM mail_correlation_review ORDER BY stamp LIMIT 100"):
        item=dict(row)
        item["body"]=item.pop("preview")
        item["files"]=json.loads(item.pop("filenames"))
        item["candidates"]=[]
        for iid in json.loads(row["candidates"]):
            ticket=db.one("""SELECT i.id,i.title,i.impact,f.folio,t.address FROM issues i
                JOIN mail_threads t ON t.issue=i.id LEFT JOIN issue_folios f ON f.issue=i.id WHERE i.id=?""",iid)
            if ticket:item["candidates"].append(dict(ticket))
        rows.append(item)
    return rows

def resolve_review(db,key,decision):
    import sqlite3
    import maildesk
    lock="" if isinstance(db.conn,sqlite3.Connection) else " FOR UPDATE"
    row=db.one("SELECT * FROM mail_correlation_review WHERE message=?"+lock,key)
    if not row:raise ValueError("El correo ya fue revisado o no está disponible.")
    allowed=json.loads(row["candidates"])
    if decision=="new":chosen=0
    elif re.fullmatch(r"[0-9]{1,12}",decision) and int(decision) in allowed:chosen=int(decision)
    else:raise ValueError("Selecciona una incidencia candidata o crea una nueva.")
    p=json.loads(row["payload"])
    message=p["message"]
    message["_inline_cids"]={(a,bytes.fromhex(b)):c for a,b,c in p["inline_cids"]}
    files=[(a,base64.b64decode(b),c) for a,b,c in p["attachments"]]
    identity=maildesk.global_message_identity(message,row["sender"])
    db.run("DELETE FROM mail_seen WHERE message=?",key)
    if identity:
        db.run("DELETE FROM mail_global_seen WHERE identity=? AND issue IS NULL AND mailbox=?",identity,row["mailbox"])
    result=maildesk.receive(db,message,files,p["skipped"],row["mailbox"],p["forced_area"],review_decision=chosen)
    if not result:raise ValueError("No fue posible procesar el correo; se conservó para revisión.")
    db.run("DELETE FROM mail_correlation_review WHERE message=?",key)
    return result
