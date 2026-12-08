"""Conservative correlation for human replies; never authorize a sender by subject alone."""
import hashlib
import re
import unicodedata

PREFIX=re.compile(r"^\s*(?:(?:re|res|respuesta|aw|sv|rv|fw|fwd|reenv[ií]o)\s*:\s*)+",re.I)
REPLY_PREFIX=re.compile(r"^\s*(?:re|res|respuesta|aw|sv)\s*:",re.I)
NEW=re.compile(r"\b(?:nueva incidencia|nuevo incidente|nueva solicitud|otro problema|caso independiente|tema distinto|new issue|new request)\b",re.I)
FOLLOW=re.compile(r"\b(?:seguimiento|en respuesta|en relaci[oó]n|respecto (?:a|al)|sigue|persiste|contin[uú]a|confirmo|adjunto|actualizaci[oó]n|gracias|recibido|pendiente|resuelto|revisado|reply|following up)\b",re.I)
QUOTE=re.compile(r"(?im)^[ \t]*(?:(?:de|from|enviado|sent)\s*:|on [^\n]+ wrote\s*:|el [^\n]+ escribi[oó]\s*:).*$")
REF=re.compile(r"<[^<>\s]{1,500}@[^<>\s]{1,250}>")
NUR=re.compile(r"(?i)\b(?:nur|referencia)\s*(?:o referencia)?\s*[:#\-]?\s*([A-Z0-9][A-Z0-9\-]{4,49})\b")

def install(db):
    db.run("""CREATE TABLE IF NOT EXISTS mail_correlation_messages(
        issue INTEGER NOT NULL REFERENCES issues(id) ON DELETE CASCADE,
        digest TEXT NOT NULL, PRIMARY KEY(issue,digest))""")
    db.run("CREATE INDEX IF NOT EXISTS mail_correlation_digest_idx ON mail_correlation_messages(digest)")
    db.run("""CREATE TABLE IF NOT EXISTS mail_correlation_participants(
        issue INTEGER NOT NULL REFERENCES issues(id) ON DELETE CASCADE,
        address TEXT NOT NULL, PRIMARY KEY(issue,address))""")
    db.run("""CREATE TABLE IF NOT EXISTS mail_correlation_origins(
        issue INTEGER PRIMARY KEY REFERENCES issues(id) ON DELETE CASCADE)""")

def sender(message):
    return ((message.get("from") or {}).get("emailAddress") or {}).get("address","").strip().casefold()

def recipients(message):
    result=set()
    for key in ("toRecipients","ccRecipients"):
        for item in (message.get(key) or [])[:200]:
            address=((item.get("emailAddress") or {}).get("address") or "").strip().casefold()
            if re.fullmatch(r"[^\s<>@,;]+@[^\s<>@,;]+\.[^\s<>@,;]+",address) and len(address)<=254:
                result.add(address)
    return result

def ids(message,keys):
    found=[]
    for header in (message.get("internetMessageHeaders") or []):
        if header.get("name","").casefold() in keys:
            found.extend(REF.findall(str(header.get("value",""))[:24000]))
    if "message-id" in keys:
        raw=message.get("internetMessageId")
        if isinstance(raw,str) and REF.fullmatch(raw.strip()):found.append(raw.strip())
    return list(dict.fromkeys(found))[:32]

def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()

def normalize(subject):
    subject=PREFIX.sub("",str(subject or ""))
    return " ".join(unicodedata.normalize("NFKC",subject).casefold().split())

def current_text(body):
    # Only inspect the new message for a contradictory request, not quoted history.
    return QUOTE.split(body,maxsplit=1)[0][:4000]

def references(text):
    return {v.casefold() for v in NUR.findall(text)}

def remember(db,iid,message,address,conversation,mailbox,original=False):
    import maildesk
    for mid in ids(message,{"message-id"}):
        db.run("INSERT INTO mail_correlation_messages(issue,digest) VALUES(?,?) ON CONFLICT DO NOTHING",iid,digest(mid))
    if original:
        # Only addresses explicitly present on the original message are trusted.
        # A later participant cannot authorize arbitrary addresses by adding CC.
        for participant in recipients(message)|{address}:
            if not maildesk.is_service_address(db,participant):
                db.run("INSERT INTO mail_correlation_participants(issue,address) VALUES(?,?) ON CONFLICT DO NOTHING",iid,participant)
        if "toRecipients" in message or "ccRecipients" in message:
            db.run("INSERT INTO mail_correlation_origins(issue) VALUES(?) ON CONFLICT DO NOTHING",iid)

def hydrate_legacy(db,message,mailbox,fetch):
    conv=message.get("conversationId")
    address=sender(message)
    if not conv or not address:return
    # No blanket mailbox scan. Check the existing anchor, and only when
    # a different sender arrives on an older conversation.
    candidates=db.rows("""SELECT o.issue,o.message,t.address FROM outlook_threads o
        JOIN mail_threads t ON t.issue=o.issue LEFT JOIN mail_correlation_origins c ON c.issue=o.issue
        WHERE o.conversation=? AND t.address<>? AND c.issue IS NULL LIMIT 8""",mailbox+":"+conv,address)
    for row in candidates:
        try:
            prior=fetch(row["message"])
        except Exception:
            continue
        if sender(prior)!=row["address"] or prior.get("conversationId")!=conv or prior.get("id")!=row["message"]:
            continue
        remember(db,row["issue"],prior,row["address"],mailbox+":"+conv,mailbox,original=True)

def match(db,message,address,mailbox,conversation,subject,body,automatic=False):
    # Match exact Outlook conversation or a stored RFC Message-ID reference.
    # Do not trust subject/body alone, and never infer membership from a domain.
    parents=[digest(v) for v in ids(message,{"in-reply-to"})]
    linked=ids(message,{"in-reply-to","references"})
    hashes=list(dict.fromkeys(parents+[digest(v) for v in linked]))
    params=[conversation]
    extra=""
    if hashes:
        extra=" OR EXISTS(SELECT 1 FROM mail_correlation_messages cm WHERE cm.issue=o.issue AND cm.digest IN ("+",".join("?" for _ in hashes)+"))"
        params+=hashes
    candidates=db.rows("""SELECT o.issue,o.conversation,t.address,i.title,i.impact
        FROM outlook_threads o JOIN mail_threads t ON t.issue=o.issue JOIN issues i ON i.id=o.issue
        WHERE (o.conversation=?"""+extra+") ORDER BY o.issue LIMIT 51",*params)
    if not candidates:return None,""
    if len(candidates)>50:return None,"múltiples coincidencias de conversación"
    approved=[]
    new_text=current_text(body)
    for row in candidates:
        iid=row["issue"]
        original=address==row["address"]
        same=row["conversation"]==conversation and bool(message.get("conversationId"))
        if automatic and not (original and same):continue
        direct=False
        if hashes:
            direct=bool(db.one("SELECT 1 FROM mail_correlation_messages WHERE issue=? AND digest IN ("+",".join("?" for _ in hashes)+") LIMIT 1",iid,*hashes))
        parent=bool(parents and db.one("SELECT 1 FROM mail_correlation_messages WHERE issue=? AND digest IN ("+",".join("?" for _ in parents)+") LIMIT 1",iid,*parents))
        rank=3 if parent else (2 if direct else 1)
        if not same and not direct:continue
        if not original and not db.one("SELECT 1 FROM mail_correlation_participants WHERE issue=? AND address=?",iid,address):
            # Explicit current followers retain their existing ASITCC path;
            # no implicit permission to post or receive private links.
            continue
        same_subject=bool(normalize(subject) and normalize(subject)==normalize(row["title"]))
        old_refs=references(row["title"]+"\n"+row["impact"])
        body_refs=references(new_text)
        new_refs=body_refs or references(normalize(subject))
        if NEW.search(new_text) or (old_refs and new_refs and old_refs.isdisjoint(new_refs)):
            continue
        # The original sender can continue the actual Outlook conversation,
        # including a changed subject (legacy behavior).
        if original and same:
            approved.append((row,rank,"remitente original y conversación"+(" con referencia técnica" if direct else "")))
        elif same_subject and (direct or (same and (REPLY_PREFIX.search(subject) or FOLLOW.search(new_text) or QUOTE.search(body)))):
            approved.append((row,rank,"participante autorizado, asunto y "+("referencia técnica" if direct else "contexto de respuesta en la conversación")))
    if approved:
        top=max(a[1] for a in approved)
        best=[a for a in approved if a[1]==top]
        if len(best)==1:return best[0][0],best[0][2]
    return None,"conversación o referencias coincidentes sin vínculo único y autorizado"
