"""Canal opcional de Microsoft Graph para el buzón de soporte."""
from clients import assign_folio, intake_project, project_client, CLIENTS
import sla_catalog
import support_mail_signature
import mail_correlation
import unicodedata
from iam_catalogs import default_priority
from outlook import MAILBOX, token as delegated_token, active_mailboxes, root as mailbox_root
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
BI_FORWARDER = "incidencias.bi@amhi.mx"
BI_AREA = "Redes Lista de Precios"

def message_key(mailbox, message_id):
    # Keep the historical identifiers for the general mailbox unchanged.
    return message_id if mailbox == MAILBOX else mailbox + ":" + message_id

def is_service_address(db,address):
    return address.casefold() in (MAILBOX.casefold(),BI_FORWARDER,support_mail_signature.ADDRESS) or bool(db.one(
        "SELECT mailbox FROM area_mailboxes WHERE mailbox=?",address.casefold()))


def correlation_services(db):
    return {MAILBOX.casefold(),BI_FORWARDER,support_mail_signature.ADDRESS.casefold()} | {r["mailbox"].casefold() for r in db.rows("SELECT mailbox FROM area_mailboxes")}


def install(db, ident):
    for table in [
        "mail_threads(issue INTEGER PRIMARY KEY REFERENCES issues, address TEXT NOT NULL, tag TEXT NOT NULL UNIQUE)",
        "mail_seen(message TEXT PRIMARY KEY)",
        "mail_global_seen(identity TEXT PRIMARY KEY, issue INTEGER REFERENCES issues(id) ON DELETE SET NULL, mailbox TEXT NOT NULL)",
        "mail_requester_names(issue INTEGER PRIMARY KEY REFERENCES issues(id) ON DELETE CASCADE, name TEXT NOT NULL)",
        "mail_attachment_scans(message TEXT PRIMARY KEY, issue INTEGER NOT NULL REFERENCES issues(id))",
        "mail_attachment_scans_v2(message TEXT PRIMARY KEY, issue INTEGER NOT NULL REFERENCES issues(id) ON DELETE CASCADE)",
        "mail_inline_images(file INTEGER PRIMARY KEY REFERENCES issue_files(id) ON DELETE CASCADE)",
        "mail_cursor(mailbox TEXT PRIMARY KEY, url TEXT NOT NULL)",
        f"mail_out(id {ident}, issue INTEGER NOT NULL REFERENCES mail_threads(issue), body TEXT NOT NULL)",
        "mail_out_copies(outgoing INTEGER PRIMARY KEY REFERENCES mail_out(id) ON DELETE CASCADE, address TEXT NOT NULL)",
        "mail_contacts(email TEXT PRIMARY KEY, name TEXT NOT NULL DEFAULT '', updated INTEGER NOT NULL DEFAULT 0)",
        "mail_out_rich(outgoing INTEGER PRIMARY KEY REFERENCES mail_out(id) ON DELETE CASCADE, html TEXT NOT NULL)",
        "mail_followers(issue INTEGER NOT NULL REFERENCES issues(id) ON DELETE CASCADE, address TEXT NOT NULL, tag TEXT NOT NULL UNIQUE, added_by INTEGER REFERENCES users(id) ON DELETE SET NULL, PRIMARY KEY(issue,address))",
        "mail_follow_delivery(outgoing INTEGER PRIMARY KEY REFERENCES mail_out(id) ON DELETE CASCADE, tag TEXT NOT NULL)",
    ]:
        db.run("CREATE TABLE IF NOT EXISTS " + table)
    mail_correlation.install(db)

def display_requester_name(value):
    """A display name, never an address or a fabricated name."""
    if not isinstance(value, str):
        return ""
    value=" ".join(value.split())[:200]
    return value if value and "@" not in value else ""


def requester_names(db, issues):
    """Resolve names only for tickets already authorized by the caller."""
    result={}
    synthetic=[]
    for issue in issues:
        if issue["reporter_rfc"] in ("ASIT:CORREO","ASIT:PUBLICO","ASIT:ZOHO"):
            synthetic.append(issue["id"])
        else:
            result[issue["id"]]=display_requester_name(issue["reported"]) or "Nombre no disponible"
    for start in range(0,len(synthetic),400):
        ids=synthetic[start:start+400]
        for row in db.rows("""SELECT i.id,r.rfc, n.name AS sender_name, p.requester AS public_name,
            (SELECT MIN(u.name) FROM users u WHERE LOWER(TRIM(u.email))=LOWER(TRIM(t.address))
                AND u.rfc NOT IN ('ASIT:CORREO','ASIT:PUBLICO') HAVING COUNT(DISTINCT u.name)=1) AS known_name
            FROM issues i JOIN users r ON r.id=i.reporter
            LEFT JOIN mail_requester_names n ON n.issue=i.id
            LEFT JOIN mail_threads t ON t.issue=i.id
            LEFT JOIN public_reports p ON p.issue=i.id WHERE i.id IN ("""+",".join("?" for _ in ids)+")",*ids):
            candidates=(row["public_name"],) if row["rfc"]=="ASIT:PUBLICO" else (row["sender_name"],row["known_name"])
            result[row["id"]]=next((name for value in candidates if (name:=display_requester_name(value))),"Nombre no disponible")
    return result


def status_recipient(db,iid):
    # The original email sender takes precedence over any account profile.
    row=db.one("""SELECT t.address,u.email FROM issues i JOIN users u ON u.id=i.reporter
        LEFT JOIN mail_threads t ON t.issue=i.id WHERE i.id=?""",iid)
    address=(row["address"] or row["email"] or "").strip() if row else ""
    if not re.fullmatch(r"[^\s<>@,;]+@[^\s<>@,;]+\.[^\s<>@,;]+",address) or is_service_address(db,address):
        return None
    if address.split("@")[0].casefold() in ("mailer-daemon","postmaster"):
        return None
    return address

def copy_address(db, value, recipient):
    """A single plain SMTP address, distinct from the requester and support mailboxes."""
    value=value.strip()
    local,sep,domain=value.rpartition("@")
    if not sep or len(value)>254 or not 1<=len(local)<=64 or not re.fullmatch(r"[A-Za-z0-9!#$%&'*+/=?^`{|}~_-]+(?:\.[A-Za-z0-9!#$%&'*+/=?^`{|}~_-]+)*",local):
        return None
    if not re.fullmatch(r"(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?",domain):
        return None
    if value.casefold()==(recipient or "").casefold() or is_service_address(db,value) or local.casefold() in ("mailer-daemon","postmaster"):
        return None
    return local+"@"+domain.lower()


def _norm_header(text):
    raw=unicodedata.normalize("NFKD",str(text or "")).encode("ascii","ignore").decode().strip().casefold()
    return re.sub(r"[^a-z0-9]+"," ",raw).strip()


def _extract_contacts_from_rows(db, raw_rows):
    EMAIL_HEADERS={"correo","email","e mail","e mail address","email address","correo electronico","direccion de correo","mail","smtp","e mail 1 value","user principal name","nombre principal de usuario","upn"}
    NAME_HEADERS={"nombre","name","display name","nombre completo","nombre para mostrar","contacto","full name"}
    FIRST_HEADERS={"first name","nombre s","nombres","given name"}
    LAST_HEADERS={"last name","apellido","apellidos","surname","family name"}
    rows=[list(r) for r in raw_rows if r and any(str(c or "").strip() for c in r)]
    if not rows:
        return [],0
    first_norm=[_norm_header(c) for c in rows[0]]
    email_idx=next((i for i,h in enumerate(first_norm) if h in EMAIL_HEADERS),None)
    name_idx=next((i for i,h in enumerate(first_norm) if h in NAME_HEADERS),None)
    first_idx=next((i for i,h in enumerate(first_norm) if h in FIRST_HEADERS),None)
    last_idx=next((i for i,h in enumerate(first_norm) if h in LAST_HEADERS),None)
    has_header=email_idx is not None or name_idx is not None or first_idx is not None
    data_rows=rows[1:] if has_header else rows
    contacts,seen,skipped={},set(),0
    for r in data_rows:
        cells=[str(c or "").strip() for c in r]
        if not any(cells):
            continue
        raw_email=""
        if email_idx is not None and email_idx<len(cells):
            raw_email=cells[email_idx]
        else:
            for c in cells:
                if "@" in c and "." in c:
                    raw_email=c
                    break
        clean_email=copy_address(db,raw_email,"")
        if not clean_email:
            skipped+=1
            continue
        name=""
        if name_idx is not None and name_idx<len(cells):
            name=cells[name_idx]
        elif first_idx is not None or last_idx is not None:
            parts=[]
            if first_idx is not None and first_idx<len(cells) and cells[first_idx]:
                parts.append(cells[first_idx])
            if last_idx is not None and last_idx<len(cells) and cells[last_idx]:
                parts.append(cells[last_idx])
            name=" ".join(parts)
        else:
            for c in cells:
                if c and c!=raw_email and "@" not in c:
                    name=c
                    break
        name=display_requester_name(name)
        key=clean_email.casefold()
        if key not in seen:
            if len(contacts)>=10000:
                skipped+=1
                continue
            seen.add(key)
            contacts[key]=(clean_email,name)
        elif name and not contacts[key][1]:
            contacts[key]=(clean_email,name)
    return list(contacts.values()),skipped


def import_contacts(db, filename, data, replace=False):
    """Import email contacts from CSV or XLSX into mail_contacts."""
    import csv, io
    ext=os.path.splitext(filename or "")[1].lower()
    raw_rows=[]
    if ext==".xlsx":
        import openpyxl
        wb=openpyxl.load_workbook(io.BytesIO(data),read_only=True,data_only=True)
        try:
            ws=wb.active
            for row in ws.iter_rows(values_only=True):
                raw_rows.append(row)
        finally:
            wb.close()
    elif ext in (".csv",".txt",""):
        text=None
        for enc in ("utf-8-sig","utf-8","latin-1"):
            try:
                text=data.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            raise ValueError("No se pudo leer el archivo CSV.")
        sample=text[:4096]
        delim=";" if sample.count(";")>sample.count(",") else ","
        raw_rows=list(csv.reader(io.StringIO(text),delimiter=delim))
    else:
        raise ValueError("Formato no compatible. Sube un archivo .csv o .xlsx.")
    items,skipped=_extract_contacts_from_rows(db,raw_rows)
    if not items:
        raise ValueError("No se encontraron correos válidos en el archivo.")
    now_ts=int(time.time())
    if replace:
        db.run("DELETE FROM mail_contacts")
    for email,name in items:
        db.run("""INSERT INTO mail_contacts(email,name,updated) VALUES(?,?,?)
            ON CONFLICT(email) DO UPDATE SET
            name=CASE WHEN excluded.name<>'' THEN excluded.name ELSE mail_contacts.name END,
            updated=excluded.updated""",email.lower(),name,now_ts)
    total=db.one("SELECT COUNT(*) AS n FROM mail_contacts")["n"]
    return {"imported":len(items),"skipped":skipped,"total":total}


def contacts_template_csv():
    return "\ufeffNombre,Correo\r\nJuan Pérez,juan.perez@empresa.com\r\nMaría López,maria.lopez@cliente.com\r\n".encode("utf-8")


def copy_suggestions(db, project, area, query, recipient, actor):
    """Search active project/department accounts and the imported mail_contacts directory."""
    query=query.strip().casefold()
    if not 2<=len(query)<=80:
        return []
    # Treat SQL LIKE wildcard characters literally; directory searches must be scoped.
    pattern="%"+query.replace("!","!!").replace("%","!%").replace("_","!_")+"%"
    results,seen=[],set()
    if area:
        rows=db.rows("""SELECT u.id,u.name,u.email,u.department,u.department_id,
                d.name AS configured_department,d.active AS department_active,d.deleted AS department_deleted
            FROM members m JOIN users u ON u.id=m.uid JOIN iam_roles r ON r.name=u.role AND r.active=1
            LEFT JOIN iam_departments d ON d.id=u.department_id
            WHERE m.project=? AND u.id<>? AND u.active=1 AND u.password<>'disabled'
              AND (LOWER(u.name) LIKE ? ESCAPE '!' OR LOWER(TRIM(u.email)) LIKE ? ESCAPE '!')
            ORDER BY u.name,u.id""",project,actor,pattern,pattern)
        import routing_policy
        active=routing_policy.active_departments(db)
        wanted=routing_policy.normalized_area(area)
        for row in rows:
            if routing_policy.normalized_area(routing_policy.department_name(row,active) or "")!=wanted:
                continue
            email=copy_address(db,row["email"] or "",recipient)
            if email and email.casefold() not in seen:
                seen.add(email.casefold())
                results.append({"name":row["name"],"email":email})
                if len(results)==8:
                    break
    if len(results)<10:
        contact_rows=db.rows("""SELECT name,email FROM mail_contacts
            WHERE LOWER(name) LIKE ? ESCAPE '!' OR LOWER(email) LIKE ? ESCAPE '!'
            ORDER BY CASE WHEN LOWER(email) LIKE ? ESCAPE '!' THEN 0 ELSE 1 END, name, email
            LIMIT 15""",pattern,pattern,query.replace("!","!!").replace("%","!%").replace("_","!_")+"%")
        for row in contact_rows:
            email=copy_address(db,row["email"] or "",recipient)
            if email and email.casefold() not in seen:
                seen.add(email.casefold())
                results.append({"name":row["name"] or "","email":email})
                if len(results)==10:
                    break
    return results


def cc_registered_users(db,raw):
    """Exact address lookup, including suspended accounts; never partial directory search."""
    values=list(dict.fromkeys(x.strip().casefold() for x in re.split(r"[,;\n]",raw) if x.strip()))
    if len(values)>20 or len(raw)>5100:raise ValueError("Máximo 20 direcciones CC.")
    if not values:return []
    return [dict(row) for row in db.rows("SELECT DISTINCT LOWER(TRIM(email)) AS email,name FROM users WHERE LOWER(TRIM(email)) IN ("+",".join("?" for _ in values)+") ORDER BY email,name",*values)]

def cc_registered_message(matches):
    return "El correo "+", ".join(r["email"]+" pertenece a "+r["name"] for r in matches)+", usuario registrado en ASIT DESK. Retira esa dirección del CC y reasigna la incidencia mediante el flujo de asignación autorizado si requiere su atención."

def copy_addresses(db,raw,recipient):
    matches=cc_registered_users(db,raw)
    if matches:raise ValueError(cc_registered_message(matches))
    values=[x.strip() for x in re.split(r"[,;\n]",raw) if x.strip()]
    if len(values)>20:raise ValueError("Máximo 20 direcciones CC.")
    result=[]
    for value in values:
        address=copy_address(db,value,recipient)
        if not address:raise ValueError("Revisa las direcciones CC: deben ser válidas y distintas del solicitante y del soporte.")
        if address.casefold() not in result:result.append(address.casefold())
    return result

def followers(db,iid):
    return [dict(row) for row in db.rows("SELECT address,tag FROM mail_followers WHERE issue=? ORDER BY address",iid)]

def add_followers(db,iid,addresses,actor):
    matches=cc_registered_users(db,','.join(addresses))
    if matches:raise ValueError(cc_registered_message(matches))
    existing={row["address"] for row in followers(db,iid)}
    if len(existing|set(addresses))>20:raise ValueError("Máximo 20 seguidores por incidencia.")
    for address in addresses:
        db.run("INSERT INTO mail_followers(issue,address,tag,added_by) VALUES(?,?,?,?) ON CONFLICT(issue,address) DO NOTHING",iid,address,secrets.token_hex(16),actor)

def remove_follower(db,iid,address):
    # Cancel not-yet-delivered follower mail; never retract delivered messages.
    db.run("""DELETE FROM mail_out WHERE issue=? AND id IN (
        SELECT c.outgoing FROM mail_out_copies c JOIN mail_follow_delivery f ON f.outgoing=c.outgoing
        LEFT JOIN outbox_delivery d ON d.outgoing=c.outgoing
        WHERE c.address=? AND (d.outgoing IS NULL OR d.status='espera'))""",iid,address)
    db.run("DELETE FROM mail_followers WHERE issue=? AND address=?",iid,address)

def directory_suggestions(db,project,area,query,recipient,actor):
    local=copy_suggestions(db,project,area,query,recipient,actor)
    query=query.strip()
    if not 2<=len(query)<=80 or not any(ch.isalnum() for ch in query):return local,False,"query"
    account=db.one("SELECT refresh FROM outlook_auth WHERE mailbox=?",MAILBOX)
    if not account:return local,False,"unconnected"
    try:
        # Request only the delegated basic profile scope. Do not replace the
        # mailbox worker's refresh token from a concurrent HTTP request.
        try:
            auth=delegated_token(grant_type="refresh_token",refresh_token=account["refresh"],scope="https://graph.microsoft.com/User.ReadBasic.All")
        except HTTPError as exc:
            if exc.code not in (400,401,403):raise
            # Existing sessions may already have granted Graph scopes.
            auth=delegated_token(grant_type="refresh_token",refresh_token=account["refresh"])
        literal=query.replace("'","''")
        fields=("displayName","givenName","surname","mail","userPrincipalName")
        params={"$select":"displayName,mail","$top":"30","$filter":" or ".join(f"startswith({field},'{literal}')" for field in fields)}
        data=graph("https://graph.microsoft.com/v1.0/users?"+urlencode(params),auth["access_token"])
        found=[]
        seen=set()
        for row in data.get("value",[]):
            email=copy_address(db,row.get("mail") or "",recipient)
            if email and email.casefold() not in seen:
                found.append({"name":display_requester_name(row.get("displayName")) or email,"email":email})
                seen.add(email.casefold())
        for row in local:
            if row["email"].casefold() not in seen:found.append(row)
        return found[:20],True,"available"
    except HTTPError as exc:
        return local,False,"consent_required" if exc.code in (400,401,403) else "unavailable"
    except (OSError,ValueError,KeyError,TypeError,AttributeError):
        return local,False,"unavailable"

def queue_update(db,iid,old,new,changes=(),body="",file_ids=(),created=False,cc_email="",body_html="",*,support_reply=False):
    """One transactional notification per effective operation, never for a draft."""
    changes=[str(x) for x in changes if x]
    if not (created or old!=new or changes or body or file_ids):
        return None
    address=status_recipient(db,iid)
    if not address:
        return None
    db.run("INSERT INTO mail_threads(issue,address,tag) VALUES(?,?,?) ON CONFLICT(issue) DO NOTHING",
           iid,address,secrets.token_hex(8))
    ticket=db.one("""SELECT i.title,f.folio FROM issues i
        LEFT JOIN issue_folios f ON f.issue=i.id WHERE i.id=?""",iid)
    folio=ticket["folio"] or f"{iid:05d}"
    message=f"ASIT DESK · {'Registro' if created else 'Actualización'} de solicitud {folio}\nAsunto: {ticket['title']}\n"
    if old!=new and not created:
        message+=f"Estado anterior: {old or 'Sin registro'}\nNuevo estado: {new}\n"
    else:
        message+=f"Estado actual: {new}\n"
    if changes:
        message+="\nCambios registrados:\n"+"\n".join("- "+x for x in changes)+"\n"
    rich_prefix=message+"\nRespuesta del equipo de soporte:\n"
    if body:
        message+="\nRespuesta del equipo de soporte:\n"+body+"\n"
    rich_suffix=""
    if file_ids:
        rich_suffix+="\nSe incluyen archivos adjuntos.\n"
    rich_suffix+="\nSaludos,\nMesa de servicio ASIT DESK"
    if file_ids:
        message+="\nSe incluyen archivos adjuntos.\n"
    message+="\nSaludos,\nMesa de servicio ASIT DESK"
    outgoing=db.one("INSERT INTO mail_out(issue,body) VALUES(?,?) RETURNING id",iid,message)["id"]
    signature = support_mail_signature.MARKER if support_reply and (body or body_html or file_ids) else ""
    html_body = ""
    if body_html:
        import rich_reply
        html_body = rich_reply.render_mail(rich_prefix,body_html,rich_suffix)
    if signature or html_body:
        db.run("INSERT INTO mail_out_rich VALUES(?,?)",outgoing,signature+html_body)
    for fid in file_ids:
        db.run("INSERT INTO outbox_files(outgoing,file) VALUES(?,?)",outgoing,fid)
    # Each follower gets a separate new message, never the requester's quoted
    # Outlook thread or private public-access URL. Internal notes are not shared.
    targets={row["address"]:row["tag"] for row in followers(db,iid)}
    for address_copy in copy_addresses(db,cc_email,address) if cc_email else ():
        targets.setdefault(address_copy,None)
    safe_body=body if not re.search(r"/(?:consultar|seguimiento)(?:/)?(?:[?#]|%23)",body,re.I) else ""
    for address_copy,tag in targets.items():
        if not copy_address(db,address_copy,address) or cc_registered_users(db,address_copy):continue
        if not (old!=new or changes or safe_body or file_ids or cc_email):continue
        copy_body=f"ASIT DESK · Copia de la respuesta a la solicitud {folio}\nEstado actual: {new}\n"
        if old!=new:copy_body+=f"Estado anterior: {old}\n"
        copy_prefix=copy_body+"\n"
        if safe_body:copy_body+="\n"+safe_body+"\n"
        elif body:copy_body+="\nSe registró una respuesta.\n"
        if changes and not safe_body:copy_body+="\nSe actualizó la solicitud.\n"
        if file_ids:copy_body+="\nSe incluyen los archivos adjuntos de esta respuesta.\n"
        if tag:copy_body+="\nRecibes este correo por el seguimiento autorizado de esta incidencia. Puedes responder a este mensaje para agregar un comentario al mismo folio.\n"
        copy_id=db.one("INSERT INTO mail_out(issue,body) VALUES(?,?) RETURNING id",iid,copy_body)["id"]
        db.run("INSERT INTO mail_out_copies(outgoing,address) VALUES(?,?)",copy_id,address_copy)
        copy_html = ""
        if body_html and safe_body:
            import rich_reply
            suffix=copy_body[len(copy_prefix)+len(safe_body):]
            copy_html = rich_reply.render_mail(copy_prefix,body_html,suffix)
        if signature or copy_html:
            db.run("INSERT INTO mail_out_rich VALUES(?,?)",copy_id,signature+copy_html)
        if tag:db.run("INSERT INTO mail_follow_delivery VALUES(?,?)",copy_id,tag)
        for fid in file_ids:
            db.run("INSERT INTO outbox_files(outgoing,file) VALUES(?,?)",copy_id,fid)
    return outgoing


def queue_status(db,iid,old,new,body="",file_ids=()):
    if old==new:
        return None
    return queue_update(db,iid,old,new,body=body,file_ids=file_ids)

def ensure_chat_link(db,iid,address):
    code=secrets.token_urlsafe(32)
    result=db.run("""INSERT INTO public_reports(issue,access_hash,requester) VALUES(?,?,?)
        ON CONFLICT(issue) DO NOTHING""",iid,hashlib.sha256(code.encode()).hexdigest(),address)
    if result.rowcount:
        origin=os.getenv("ASIT_PUBLIC_ORIGIN","https://asit-desk-production.up.railway.app").rstrip("/")
        return origin+"/consultar#"+code
    return None

def mail_words(text):
    return " "+" ".join(re.findall(r"[a-z0-9]+",unicodedata.normalize("NFKD",text.casefold()).encode("ascii","ignore").decode()))+" "

def classify_mail(db,subject,body,intake,diagnostic=None,forced_area=None,allow_ai=True):
    import smart_triage
    import ai_triage
    import lexical_triage
    def note(reason,**extra):
        if diagnostic is not None:
            diagnostic.update({"version":smart_triage.VERSION,"reason":reason,"ai_enabled":ai_triage.enabled(),**extra})
    # Client identification uses only the current subject and unquoted body.
    clients=smart_triage.clients_in(subject[:200])|smart_triage.clients_in(smart_triage.clean_body(body))
    if len(clients)>1:
        note("varios clientes mencionados")
        return None,intake,None,None,None
    client=next(iter(clients),None)
    project=intake
    matching_projects=[]
    if client in CLIENTS:
        matching_projects=[p["id"] for p in db.rows("""SELECT p.id,p.name,pc.client FROM projects p
            LEFT JOIN project_clients pc ON pc.project=p.id
            WHERE NOT EXISTS(SELECT 1 FROM archived_projects a WHERE a.project=p.id)
            AND NOT EXISTS(SELECT 1 FROM intake_projects q WHERE q.project=p.id)""")
            if (p["client"] or project_client(p["name"]))==client]
        if len(matching_projects)==1:project=matching_projects[0]
    from routing_policy import active_departments, candidates
    active=active_departments(db)
    records=sla_catalog.all_records(db)
    if forced_area:
        key=sla_catalog.normalized_area(forced_area)
        active={k:v for k,v in active.items() if k==key}
        records=[r for r in records if any(sla_catalog.normalized_area(a)==key for a in r["areas"])]
    # Project ambiguity must not erase an independently confirmed department.
    # Keep the ticket in intake, never select a project or assign a person.
    if len(matching_projects)>1:
        agreed=[]
        for candidate_project in matching_projects:
            evidence,problem=smart_triage.area_evidence(subject,body,records,active,candidate_project)
            scoped_active={k:v for k,v in active.items() if not evidence or v in evidence}
            choice,why=smart_triage.decide(subject,body,records,scoped_active,candidate_project,intake)
            if problem or len(evidence)>1 or "negada o cancelada" in why or (choice and evidence and choice["area"] not in evidence):
                agreed.append((None,None))
                continue
            area=choice["area"] if choice else smart_triage.decide_department(subject,body,records,active,candidate_project,why)[0]
            if not choice and why in ("sin coincidencia suficiente","contexto insuficiente para confirmar"):
                suggested,lexical=lexical_triage.suggest(subject,body,records,active,candidate_project,evidence)
                area=area or suggested
                choice=lexical
            agreed.append((area,choice))
        areas={a for a,_ in agreed}
        area=next(iter(areas)) if len(areas)==1 and None not in areas else None
        reason="varios proyectos activos para el cliente ("+str(len(matching_projects))+"); proyecto pendiente de revisión"
        # Only a global classification identical for every candidate is portable.
        choices=[w for _,w in agreed]
        if area and all(w and w["row"]["project"] is None for w in choices) and len({w["row"]["code"] for w in choices})==1:
            choice=choices[0]
            note(reason,method=choice["method"],origin=choice["origin"],score=choice["score"],eligible=0,project_pending=True)
            return client,intake,choice["row"],area,None
        note(reason+("; área confirmada por todos los proyectos" if area else "; área no inequívoca"),project_pending=True)
        return client,intake,None,area,None
    # Department first: establish the area before looking for a category.
    # Only a unique, non-conflicting signal can scope category selection.
    signals,error=smart_triage.area_evidence(subject,body,records,active,project)
    scoped_active={k:v for k,v in active.items() if not signals or v in signals}
    winner,reason=smart_triage.decide(subject,body,records,scoped_active,project,intake)
    if not forced_area and (error or len(signals)>1 or (winner and signals and winner["area"] not in signals)):
        note(error or "varios departamentos posibles",version=smart_triage.VERSION)
        return client,intake,None,None,None
    ai_used=False
    lexical_used=False
    ai_status=""
    if winner is None:
        local_reason=reason
        area,reason=smart_triage.decide_department(subject,body,records,active,project,reason)
        # Local library runs before the external API; it cannot override rule conflicts.
        if local_reason in ("sin coincidencia suficiente","contexto insuficiente para confirmar") and not error and len(signals)<=1:
            suggested,lexical=lexical_triage.suggest(subject,body,records,active,project,signals)
            if lexical:
                winner=lexical
                lexical_used=True
            elif suggested and not area:
                area=suggested
                reason="área sugerida por RapidFuzz; clasificación específica pendiente"
        # Never ask AI to override a cancellation, explicit invalid destination
        # or disagreement between departments. Dedicated mailboxes stay scoped.
        if winner is None and "negada o cancelada" not in reason and not error and len(signals)<=1 and not forced_area and allow_ai and ai_triage.enabled():
            suggestion,ai_status=ai_triage.suggest(subject,body,records,active,project,signals)
            if suggestion:
                area=suggestion["area"]
                if suggestion["row"]:
                    winner=dict(row=suggestion["row"],area=area,method="IA semántica validada por catálogo",origin="asunto y contenido minimizados",score=None)
                    ai_used=True
                else:
                    reason="área sugerida por IA; clasificación específica pendiente"
        if winner is None:
            note(reason+(" | "+ai_status if ai_status else " | IA desactivada" if not ai_triage.enabled() else ""),version=smart_triage.VERSION)
            return (client,project,None,area,None) if area else (client,intake,None,None,None)
    row,area=winner["row"],winner["area"]
    # Only a unique, active catalog-authorized person in the project's area.
    people=[u["id"] for u in candidates(db,project=project)
            if sla_catalog.normalized_area(u["area"])==sla_catalog.normalized_area(area) and u["id"] in row["people"]]
    # AI cannot select users; semantic-only area evidence requires human assignment.
    assignee=people[0] if len(people)==1 and (not (ai_used or lexical_used) or area in signals) else None
    note("clasificada",method=winner["method"],origin=winner["origin"],score=winner["score"],eligible=len(people),version=smart_triage.VERSION,ai_used=ai_used)
    return client,project,row,area,assignee

def global_message_identity(message,address):
    # Graph's immutable ID is mailbox-specific. Internet Message-ID is the
    # cross-mailbox identity; bind it to the original sender to avoid merging
    # unrelated mail using the same identifier. Never deduplicate by subject.
    value=message.get("internetMessageId") or next((h["value"] for h in message.get("internetMessageHeaders",[]) if h["name"].casefold()=="message-id"),"")
    if not isinstance(value,str):return None
    value=value.strip()
    if not re.fullmatch(r"<[^<>\s]{1,500}@[^<>\s]{1,250}>",value):return None
    return hashlib.sha256((address.casefold()+"\n"+value).encode()).hexdigest()


def prefer_bi_duplicate(db,iid,uid,now):
    from incident_merge import principal
    if principal(db,iid) is not None:
        return
    # Preserve the folio, existing conversation and work already in progress.
    # Only untouched new tickets are automatically rerouted.
    from routing_policy import active_departments
    target=active_departments(db).get(sla_catalog.normalized_area(BI_AREA))
    issue=db.one("""SELECT i.*,COALESCE(c.area,'') AS area,COALESCE(c.kind,'') AS kind
        FROM issues i LEFT JOIN issue_class c ON c.issue=i.id WHERE i.id=?""",iid)
    if not target or not issue or issue["area"]==target:return
    if issue["state"]=="Nueva" and issue["assignee"] is None:
        db.run("""INSERT INTO issue_class(issue,kind,area) VALUES(?,?,?)
            ON CONFLICT(issue) DO UPDATE SET kind=excluded.kind,area=excluded.area""",iid,"",target)
        sla_catalog.update(db,dict(issue),target,"",issue["state"],uid,now,ValueError)
        db.run("UPDATE issues SET updated=CASE WHEN updated>=? THEN updated+1 ELSE ? END WHERE id=?",now,now,iid)
        detail="Copia recibida por BI; canalización prioritaria a "+target
    else:
        detail="Copia recibida por BI; conservar atención en curso y revisar canalización a "+target
    event=db.one("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?) RETURNING id",iid,uid,detail,now)
    db.run("INSERT INTO internal_events VALUES(?)",event["id"])


def bi_forwarded(message, mailbox=MAILBOX):
    """Detect a BI forward in the general mailbox, never text in the body."""
    if mailbox.casefold()!=MAILBOX.casefold():
        return False
    address=(message.get("from") or {}).get("emailAddress",{}).get("address","").strip().casefold()
    headers={}
    for h in message.get("internetMessageHeaders",[]):
        headers.setdefault(h["name"].casefold(),[]).append(h["value"].casefold().strip())
    # Exchange's inbox-rule header may preserve the original From. Match
    # the complete mailbox value, not a substring or an arbitrary X header.
    if any(v.strip("<> \t")==BI_FORWARDER for v in headers.get("x-ms-exchange-inbox-rules-loop",[])):
        return True
    # Mailbox forwarding (ForwardingAddress / ForwardingSmtpAddress) uses
    # original SMTP address followed by tenant GUID, not the inbox-rule header.
    for value in headers.get("x-ms-exchange-forwardingloop",[]):
        if value.split(";",1)[0].strip("<> \t")==BI_FORWARDER:
            return True
    # Forwarding can preserve the original To/Cc fields. BI is an explicit
    # destination even when the message also reaches the general mailbox.
    for field in ("toRecipients","ccRecipients"):
        if any((entry.get("emailAddress") or {}).get("address","").strip().casefold()==BI_FORWARDER
               for entry in message.get(field,[])):
            return True
    # BI is a dedicated intake address: a message sent from it is routed
    # directly regardless of language or presence of a forwarding prefix.
    sender=(message.get("sender") or {}).get("emailAddress",{}).get("address","").strip().casefold()
    return address==BI_FORWARDER or sender==BI_FORWARDER


def receive(db, message, attachments=(), skipped=(), mailbox=MAILBOX, forced_area=None, *, review_decision=None):
    if "@removed" in message:
        return
    address = message.get("from", {}).get("emailAddress", {}).get("address", "").strip().lower()
    headers = {h["name"].lower(): h["value"].lower() for h in message.get("internetMessageHeaders", [])}
    subject = message.get("subject") or "(Sin asunto)"
    from_bi=bi_forwarded(message,mailbox)
    # Never allow a forward to turn a portal-generated notice or a message
    # from another service account into a new incident.
    if not re.fullmatch(r"[^\s<>@,;]+@[^\s<>@,;]+", address):
        return
    if is_service_address(db,address) and not (from_bi and address==BI_FORWARDER):
        return
    if from_bi and re.match(r"^\s*(?:(?:fw|fwd|rv|reenv[ií]o|re)\s*:\s*)*ASIT DESK\b",subject,re.I):
        return
    auto_submitted=headers.get("auto-submitted","no").split(";",1)[0].strip()
    automatic = (auto_submitted!="no" and not (from_bi and auto_submitted=="auto-forwarded") or
                 headers.get("return-path","").strip()=="<>" or "list-id" in headers or
                 headers.get("precedence") in ("list","bulk","junk") or
                 address.split("@")[0] in ("mailer-daemon","postmaster"))
    if from_bi and automatic:
        return
    if from_bi or mailbox.casefold()==BI_FORWARDER:
        forced_area=BI_AREA
    if not db.run("INSERT INTO mail_seen VALUES(?) ON CONFLICT DO NOTHING", message_key(mailbox,message["id"])).rowcount:
        return
    body = (message.get("body", {}).get("content") or "(Sin texto)")[:4000]
    now = int(time.time())
    # Dedicated internal actor. It has no usable login or project membership.
    actor = "ASIT:CORREO"
    db.run("INSERT INTO users(rfc,name,department,role,password,first_login) VALUES(?,?,?,'Usuario',?,1) ON CONFLICT(rfc) DO NOTHING",
           actor, "Correo de soporte", "Mesa de ayuda", "disabled")
    uid = db.one("SELECT id FROM users WHERE rfc=?", actor)["id"]
    identity=global_message_identity(message,address)
    if identity:
        claimed=db.run("INSERT INTO mail_global_seen(identity,issue,mailbox) VALUES(?,NULL,?) ON CONFLICT DO NOTHING",identity,mailbox)
        if not claimed.rowcount:
            existing=db.one("SELECT issue FROM mail_global_seen WHERE identity=?",identity)
            if existing and existing["issue"] is not None and (from_bi or mailbox.casefold()==BI_FORWARDER):
                meta=mail_correlation.metadata(message,correlation_services(db))
                prior=db.one("SELECT origin FROM mail_correlation WHERE issue=? AND mid=? AND sender=?",existing["issue"],meta["mid"],address) if meta["mid"] else None
                if prior is None or prior["origin"]:
                    prefer_bi_duplicate(db,existing["issue"],uid,now)
            return
    # Only a still-authorized address with its unguessable per-ticket reply tag
    # can append a follower reply. Never treat unmatched CC replies as new tickets.
    tag_match=re.search(r"\[ASITCC:([0-9a-f]{32})\]",subject,re.I)
    if tag_match:
        follower=db.one("SELECT f.issue,i.state FROM mail_followers f JOIN issues i ON i.id=f.issue WHERE f.tag=? AND f.address=?",tag_match[1].lower(),address)
        if not follower or automatic:return
        iid=follower["issue"]
        if identity:db.run("UPDATE mail_global_seen SET issue=? WHERE identity=?",iid,identity)
        chat_id=db.one("INSERT INTO issue_chat(issue,speaker,message,stamp) VALUES(?,?,?,?) RETURNING id",iid,"Seguidor · "+address,body,now)["id"]
        db.run("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?)",iid,uid,"De: "+address+"\nComentario de seguimiento CC:\n"+body,now)
        store_attachments(db,iid,message_key(mailbox,message["id"]),attachments,skipped,uid,now,chat_id,
                      html_body=message.get("_html_body") if chat_id is None else None,
                      inline_cids=message.get("_inline_cids") if chat_id is None else None)
        db.run("UPDATE issues SET updated=CASE WHEN updated>=? THEN updated+1 ELSE ? END WHERE id=?",now,now,iid)
        # Do not reopen, change the original thread, or broadcast quoted content.
        queue_update(db,iid,follower["state"],follower["state"],["Se recibió un comentario de seguimiento."])
        return
    conversation = mailbox + ":" + (message.get("conversationId") or message["id"])
    services=correlation_services(db)
    key=message_key(mailbox,message["id"])
    if review_decision is not None:
        iid=review_decision if isinstance(review_decision,int) and review_decision>0 else None
        if iid and not db.one("SELECT issue FROM mail_threads WHERE issue=?",iid):
            raise ValueError("La incidencia seleccionada ya no está disponible.")
        thread={"issue":iid} if iid else None
    elif automatic:
        thread=db.one("""SELECT t.issue FROM outlook_threads o JOIN mail_threads t ON t.issue=o.issue
            WHERE o.conversation=? AND t.address=?""",conversation,address)
    else:
        correlated,reason,candidates=mail_correlation.match(db,message,mailbox,services,now)
        if candidates:
            mail_correlation.hold(db,key,message,attachments,skipped,mailbox,forced_area,candidates,reason,now)
            return
        thread={"issue":correlated} if correlated else None
    event_body = "De: " + address + "\n" + body
    chat_id=None
    if thread:
        source = thread["issue"]
        from incident_merge import alert_principal, has_private_followup, principal
        target = principal(db,source)
        # The original validated thread remains the authorization key. Only
        # consolidate new replies when the main ticket still has the same sender.
        iid = source
        if target is not None and not has_private_followup(db,source):
            destination = db.one("""SELECT t.address,i.project,p.name,COALESCE(c.client,pc.client) AS client
                FROM mail_threads t JOIN issues i ON i.id=t.issue JOIN projects p ON p.id=i.project
                LEFT JOIN issue_clients c ON c.issue=i.id LEFT JOIN project_clients pc ON pc.project=i.project
                WHERE t.issue=?""",target)
            origin = db.one("""SELECT i.project,p.name,COALESCE(c.client,pc.client) AS client,t.address
                FROM issues i JOIN projects p ON p.id=i.project JOIN mail_threads t ON t.issue=i.id
                LEFT JOIN issue_clients c ON c.issue=i.id LEFT JOIN project_clients pc ON pc.project=i.project
                WHERE i.id=?""",source)
            if (destination and origin and destination["address"].strip().casefold()==address
                    and origin["address"].strip().casefold()==address
                    and destination["project"]==origin["project"]
                    and (destination["client"] or project_client(destination["name"])) ==
                        (origin["client"] or project_client(origin["name"]))):
                iid = target
        original=db.one("SELECT t.address,o.conversation FROM mail_threads t LEFT JOIN outlook_threads o ON o.issue=t.issue WHERE t.issue=?",source)
        same_sender=original and original["address"].casefold()==address
        if same_sender and original["conversation"]==conversation:
            db.run("UPDATE outlook_threads SET message=? WHERE issue=?",message["id"],source)
        speaker="Solicitante · correo" if same_sender else "Participante · "+address
        chat_id=db.one("INSERT INTO issue_chat(issue,speaker,message,stamp) VALUES(?,?,?,?) RETURNING id",
               iid,speaker,body,now)["id"]
        audit=db.one("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?) RETURNING id",iid,uid,
            "Correlación de correo: "+("revisión administrativa" if review_decision is not None else "seguimiento verificado")+" · folio conservado",now)
        db.run("INSERT INTO internal_events VALUES(?)",audit["id"])
        previous=db.one("""SELECT i.*,COALESCE(c.area,'') AS area,COALESCE(c.kind,'') AS kind
            FROM issues i LEFT JOIN issue_class c ON c.issue=i.id WHERE i.id=?"""+(" FOR UPDATE OF i" if not isinstance(db.conn,__import__("sqlite3").Connection) else ""),iid)
        if target is not None and iid==source:
            if not automatic:
                alert_principal(db,target,previous["reporter"],now)
        elif not automatic and previous["state"]=="Resuelta" and db.run(
            "UPDATE issues SET state='En atención' WHERE id=? AND state='Resuelta'", iid
        ).rowcount:
            sla_catalog.update(db,dict(previous),previous["area"],previous["kind"],"En atención",uid,now,ValueError)
            db.run("DELETE FROM resolutions WHERE issue=?", iid)
            event_body = "Estado: Resuelta → En atención\n" + event_body
            queue_status(db,iid,"Resuelta","En atención")
        elif not automatic:
            current=db.one("SELECT state FROM issues WHERE id=?",iid)["state"]
            queue_update(db,iid,current,current,["Se recibió tu respuesta por correo."])
        if target is None or iid==target:
            db.run("UPDATE issues SET updated=CASE WHEN updated>=? THEN updated+1 ELSE ? END WHERE id=?", now, now, iid)
    else:
        owner = __import__("superuser").owner(db)
        pid = intake_project(db,"mail",PROJECT,"Solicitudes recibidas por correo electrónico",owner)
        diagnostic={}
        client,project,classification,area,assignee=(classify_mail(db,subject,body,pid,diagnostic,forced_area=forced_area) if forced_area else classify_mail(db,subject,body,pid,diagnostic)) if not automatic else (project_client(subject),pid,None,None,None)
        if forced_area:
            from routing_policy import active_departments
            area=active_departments(db).get(sla_catalog.normalized_area(forced_area))
        if from_bi:
            diagnostic["reason"]="Regla de reenvío de Lista de Precios (incidencias.bi) | "+diagnostic.get("reason","")
            if not area:
                classification,assignee=None,None
        priority=default_priority(db)
        # Escalate concrete incidents only after successful area routing.
        # Respect active configured priorities and never lower the default.
        if area and not automatic and not diagnostic.get("reason","").startswith(("solicitud negada","varios clientes","varios proyectos")):
            import smart_triage
            from iam_catalogs import priorities
            hint=smart_triage.priority_hint(subject,body,area)
            if hint:
                configured=priorities(db)
                if hint in configured and (priority not in configured or configured.index(hint)>configured.index(priority)):
                    priority=hint
        from issue_lifecycle import create as create_issue
        state="En atención" if assignee is not None else "Nueva"
        iid = create_issue(db,project,subject[:200],body,priority,state,uid,assignee,now)
        if classification:
            db.run("INSERT INTO issue_class(issue,kind,area) VALUES(?,?,?)",iid,classification["code"],area)
            sla_catalog.update(db,dict(id=iid,project=project,priority=priority,area="",kind="",state="Nueva"),area,classification["code"],state,uid,now,ValueError)
            e=db.one("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?) RETURNING id",iid,uid,"Clasificación automática v"+diagnostic["version"]+": "+area+" · "+classification["name"]+" | Evidencia: "+diagnostic["method"]+" en "+diagnostic["origin"]+(" | Motor: IA semántica; sin puntuación calibrada | " if diagnostic.get("ai_used") else " | Puntuación de regla: "+str(diagnostic["score"])+"/100 | ")+("Responsable autorizado asignado." if assignee is not None else "Sin asignar: "+str(diagnostic["eligible"])+" candidatos autorizados; revisión si corresponde.")+(" | "+diagnostic["reason"] if diagnostic.get("project_pending") else ""),now)
            db.run("INSERT INTO internal_events VALUES(?)",e["id"])
        else:
            if area:
                db.run("INSERT INTO issue_class(issue,kind,area) VALUES(?,?,?)",iid,"",area)
                sla_catalog.update(db,dict(id=iid,project=project,priority=priority,area="",kind="",state="Nueva"),area,"",state,uid,now,ValueError)
            if not automatic:
                e=db.one("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?) RETURNING id",iid,uid,("Canalización automática v"+diagnostic.get("version", "5.0")+": "+area+" | " if area else "")+"Clasificación automática pendiente de revisión: "+diagnostic.get("reason","sin evidencia suficiente"),now)
                db.run("INSERT INTO internal_events VALUES(?)",e["id"])
        if from_bi:
            e=db.one("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?) RETURNING id",iid,uid,
                     "Regla de reenvío: incidencias.bi@amhi.mx → "+(area or "área inactiva; revisión requerida"),now)
            db.run("INSERT INTO internal_events VALUES(?)",e["id"])
        db.run("INSERT INTO mail_threads VALUES(?,?,?)", iid, address, secrets.token_hex(8))
        sender_name=display_requester_name(message.get("from", {}).get("emailAddress", {}).get("name"))
        if sender_name:
            db.run("INSERT INTO mail_requester_names(issue,name) VALUES(?,?)",iid,sender_name)
        db.run("INSERT INTO outlook_threads VALUES(?,?,?)",iid,conversation,message["id"])
        folio = assign_folio(db,iid,client)
        if client:
            db.run("INSERT INTO issue_clients VALUES(?,?)",iid,client)
        if not automatic and not is_service_address(db,address):
            link=ensure_chat_link(db,iid,address)
            db.run("INSERT INTO mail_out(issue,body) VALUES(?,?)", iid, f"Registramos tu solicitud con el folio {folio}.\nEstado actual: {state}.\nContinúa la conversación con el equipo de soporte en este enlace privado:\n{link}")
    if not automatic:
        mail_correlation.remember(db,key,iid,message,services,now,origin=not bool(thread))
    if identity:
        db.run("UPDATE mail_global_seen SET issue=? WHERE identity=?",iid,identity)
    db.run("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?)", iid, uid, event_body, now)
    store_attachments(db,iid,message_key(mailbox,message["id"]),attachments,skipped,uid,now,chat_id,
                      html_body=message.get("_html_body") if chat_id is None else None,
                      inline_cids=message.get("_inline_cids") if chat_id is None else None)
    return iid

def graph(url, token, payload=None, prefer='IdType="ImmutableId", outlook.body-content-type="text"'):
    if urlsplit(url).netloc != "graph.microsoft.com" or urlsplit(url).scheme != "https":
        raise ValueError("Enlace de Microsoft Graph inválido")
    headers = {"Authorization":"Bearer "+token, "Prefer":prefer, "Content-Type":"application/json"}
    with urlopen(Request(url, data=json.dumps(payload).encode() if payload is not None else None, headers=headers), timeout=25) as response:
        data = response.read()
        return json.loads(data) if data else {}

MAX_INBOUND_FILES=25
MAX_INBOUND_BYTES=20*1024*1024

def fetch_attachments(message_id,token,graph_root=GRAPH,cids=None):
    """Retrieve actual file bytes from Graph, not attachment names in HTML."""
    root=graph_root+"/messages/"+quote(message_id,safe="")+"/attachments"
    url=root+"?$select=id,name,size,isInline&$top=50"
    files,skipped=[],[]
    total=0
    for _ in range(10):
        page=graph(url,token)
        for item in page.get("value",[]):
            name="".join(ch for ch in str(item.get("name") or "archivo") if ch.isprintable()).replace("/", "_").replace("\\", "_")[:180] or "archivo"
            if item.get("@odata.type")!="#microsoft.graph.fileAttachment":
                skipped.append(name+" (tipo no admitido)")
                continue
            size=item.get("size")
            if len(files)>=MAX_INBOUND_FILES or not isinstance(size,int) or size<0 or size>MAX_INBOUND_BYTES-total:
                skipped.append(name+" (límite de archivos o tamaño)")
                continue
            detail=graph(root+"/"+quote(item["id"],safe=""),token)
            encoded=detail.get("contentBytes")
            if not isinstance(encoded,str):
                raise ValueError("Graph no devolvió los bytes del adjunto")
            if len(encoded)>4*((MAX_INBOUND_BYTES-total+2)//3):
                skipped.append(name+" (límite de tamaño)")
                continue
            data=base64.b64decode(encoded,validate=True)
            if len(data)>MAX_INBOUND_BYTES-total:
                skipped.append(name+" (límite de tamaño)")
                continue
            inline=bool(item.get("isInline") or detail.get("isInline") or detail.get("contentId"))
            cid=str(detail.get("contentId") or "").strip("<> ").lower()
            if inline and support_mail_signature.is_signature_image(data):
                continue
            # Only byte-verified passive image types can be displayed in the portal.
            if inline and image_mime(data):
                files.append((name,data,True))
                if cids is not None and cid:
                    cids[(name,hashlib.sha256(data).digest())]=cid
            else:
                files.append((name,data))
            total+=len(data)
        url=page.get("@odata.nextLink")
        if not url:
            return files,skipped
    skipped.append("Listado de adjuntos excedió el límite de páginas")
    return files,skipped

def image_mime(data):
    return next((mime for signature,mime in ((b"\x89PNG\r\n\x1a\n","image/png"),
        (b"\xff\xd8\xff","image/jpeg"),(b"GIF87a","image/gif"),(b"GIF89a","image/gif")) if data.startswith(signature)),None)

def html_to_body_with_markers(html_text, cid_map):
    """Convert Outlook HTML body to safe plain text, placing [[IMG:id]] where cid images appear."""
    if not html_text or not cid_map:
        return None
    from html.parser import HTMLParser
    class _Parser(HTMLParser):
        def __init__(self):
            super().__init__()
            self.parts=[]
            self.skip=0
            self.matched=False
        def handle_starttag(self, tag, attrs):
            t=tag.lower()
            if t in ("style","script","head"):
                self.skip+=1
                return
            if self.skip:
                return
            if t=="br":
                self.parts.append("\n")
            elif t=="img":
                src=dict((k.lower(),v or "") for k,v in attrs).get("src","")
                if src.lower().startswith("cid:"):
                    cid=src[4:].strip("<> ").lower()
                    fid=cid_map.get(cid)
                    if fid:
                        self.parts.append(f"\n[[IMG:{fid}]]\n")
                        self.matched=True
        def handle_endtag(self, tag):
            t=tag.lower()
            if t in ("style","script","head") and self.skip:
                self.skip-=1
                return
            if self.skip:
                return
            if t in ("p","div","li","tr","h1","h2","h3","h4","blockquote"):
                self.parts.append("\n")
        def handle_data(self, data):
            if not self.skip and data:
                self.parts.append(data)
    p=_Parser()
    p.feed(html_text)
    if not p.matched:
        return None
    text="".join(p.parts).replace("\r\n","\n").replace("\r","\n")
    text=re.sub(r"[ \t]+\n","\n",text)
    text=re.sub(r"\n{3,}","\n\n",text).strip()
    return text[:4000] if text else None


def store_attachments(db,iid,message_id,files,skipped,actor,now,chat_id=None,backfill=False,html_body=None,inline_cids=None):
    if not db.run("INSERT INTO mail_attachment_scans_v2(message,issue) VALUES(?,?) ON CONFLICT DO NOTHING",message_id,iid).rowcount:
        return
    db.run("INSERT INTO mail_attachment_scans(message,issue) VALUES(?,?) ON CONFLICT DO NOTHING",message_id,iid)
    cid_map={}
    cids=inline_cids or {}
    if backfill:
        # Older versions lacked per-attachment IDs. Do not duplicate identical
        # bytes and filenames already retained for the same issue.
        existing={(r["filename"],hashlib.sha256(bytes(r["content"])).digest()):r["id"] for r in db.rows(
            "SELECT id,filename,content FROM issue_files WHERE issue=? AND id NOT IN (SELECT file FROM internal_files)",iid)}
        missing=[]
        for entry in files:
            filename,data=entry[:2]
            key=(filename,hashlib.sha256(data).digest())
            fid=existing.get(key)
            if fid is not None:
                if len(entry)>2 and entry[2]:
                    db.run("INSERT INTO mail_inline_images(file) VALUES(?) ON CONFLICT DO NOTHING",fid)
                    if key in cids:
                        cid_map[cids[key]]=fid
            else:missing.append(entry)
        files=missing
    if files:
        real_file_ids=[]
        real_file_names=[]
        for entry in files:
            filename,data=entry[:2]
            is_inline=bool(len(entry)>2 and entry[2])
            fid=db.one("INSERT INTO issue_files(issue,filename,content) VALUES(?,?,?) RETURNING id",iid,filename,data)["id"]
            if is_inline:
                db.run("INSERT INTO mail_inline_images(file) VALUES(?) ON CONFLICT DO NOTHING",fid)
                key=(filename,hashlib.sha256(data).digest())
                if key in cids:
                    cid_map[cids[key]]=fid
            else:
                real_file_ids.append(fid)
                real_file_names.append(filename)
        if real_file_ids:
            if chat_id is None:
                chat_id=db.one("INSERT INTO issue_chat(issue,speaker,message,stamp) VALUES(?,?,?,?) RETURNING id",
                               iid,"Solicitante · correo","Archivos adjuntos del correo recibido.",now)["id"]
            for fid in real_file_ids:
                db.run("INSERT INTO chat_files(message,file) VALUES(?,?)",chat_id,fid)
            event=db.one("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?) RETURNING id",iid,actor,
                   "Archivos recibidos por correo: "+", ".join(real_file_names),now)["id"]
            from workflow import link_event_files
            link_event_files(db,event,real_file_ids)
            db.run("UPDATE issues SET updated=CASE WHEN updated>=? THEN updated+1 ELSE ? END WHERE id=?",now,now,iid)
    if html_body and cid_map and not backfill:
        marked=html_to_body_with_markers(html_body,cid_map)
        if marked:
            db.run("UPDATE issues SET impact=? WHERE id=?",marked,iid)
    if skipped:
        event=db.one("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?) RETURNING id",iid,actor,
                     "Adjuntos de correo no importados: "+", ".join(skipped)[:2000],now)["id"]
        db.run("INSERT INTO internal_events VALUES(?)",event)

def recover_attachments(db,token,mailbox=MAILBOX,graph_root=GRAPH):
    """Bounded backfill for the last inbound message retained on existing tickets."""
    prefix=mailbox+":"
    key_prefix="" if mailbox==MAILBOX else prefix
    for row in db.rows("""SELECT o.issue,o.message,t.address,o.conversation,i.reporter
        FROM outlook_threads o JOIN mail_threads t ON t.issue=o.issue JOIN issues i ON i.id=o.issue
        LEFT JOIN mail_attachment_scans s ON s.message=(? || o.message)
        WHERE s.message IS NULL AND substr(o.conversation,1,?)=? ORDER BY o.issue DESC LIMIT 10""",key_prefix,len(prefix),prefix):
        try:
            message=graph(graph_root+"/messages/"+quote(row["message"],safe="")+"?$select=id,conversationId,from,hasAttachments",token)
            sender=(message.get("from") or {}).get("emailAddress",{}).get("address","").strip().lower()
            if sender!=row["address"].strip().lower() or mailbox+":"+(message.get("conversationId") or message["id"])!=row["conversation"]:
                files,skipped=[],["No se pudo comprobar la correspondencia del mensaje original"]
            else:
                # Graph hasAttachments is false for inline-only messages.
                files,skipped=fetch_attachments(row["message"],token) if mailbox==MAILBOX else fetch_attachments(row["message"],token,graph_root)
        except HTTPError as exc:
            if exc.code!=404:
                raise
            files,skipped=[],["Mensaje o adjunto original no disponible en Outlook"]
        store_attachments(db,row["issue"],message_key(mailbox,row["message"]),files,skipped,row["reporter"],int(time.time()))
        db.conn.commit()

def recover_inline_history(db,token,mailbox=MAILBOX,graph_root=GRAPH):
    """Recheck previously scanned inbound messages in bounded batches."""
    prefix=mailbox+":"
    # Original general mailbox message keys are unprefixed; other mailboxes
    # use a mailbox prefix. Never fetch a different mailbox's messages.
    match="s.message NOT LIKE ?" if mailbox==MAILBOX else "substr(s.message,1,?)=?"
    args=("%:%",) if mailbox==MAILBOX else (len(prefix),prefix)
    rows=db.rows("""SELECT s.message,s.issue,t.address,o.conversation,i.reporter
        FROM mail_attachment_scans s JOIN issues i ON i.id=s.issue
        JOIN mail_threads t ON t.issue=s.issue JOIN outlook_threads o ON o.issue=s.issue
        LEFT JOIN mail_attachment_scans_v2 v ON v.message=s.message
        WHERE v.message IS NULL AND """+match+""" AND substr(o.conversation,1,?)=?
        ORDER BY s.issue DESC,s.message LIMIT 10""",*args,len(prefix),prefix)
    for row in rows:
        mid=row["message"] if mailbox==MAILBOX else row["message"][len(prefix):]
        try:
            message=graph(graph_root+"/messages/"+quote(mid,safe="")+"?$select=id,conversationId,from,hasAttachments",token)
            sender=(message.get("from") or {}).get("emailAddress",{}).get("address","").strip().lower()
            if sender!=row["address"].strip().lower() or prefix+(message.get("conversationId") or message.get("id",""))!=row["conversation"]:
                files,skipped=[],["No se pudo verificar el correo histórico"]
            else:
                files,skipped=fetch_attachments(mid,token,graph_root)
        except HTTPError as exc:
            if exc.code!=404:raise
            files,skipped=[],["Correo histórico no disponible en Outlook"]
        store_attachments(db,row["issue"],row["message"],files,skipped,row["reporter"],int(time.time()),backfill=True)
        db.conn.commit()

def sync(db,mailbox=MAILBOX,mode="direct",forced_area=None):
    graph_root=mailbox_root(mailbox,mode)
    prefix=mailbox+":"
    account=db.one("SELECT refresh FROM outlook_auth WHERE mailbox=?",mailbox)
    if not account:
        return
    auth=delegated_token(grant_type="refresh_token",refresh_token=account["refresh"])
    token=auth["access_token"]
    if auth.get("refresh_token"):
        db.run("UPDATE outlook_auth SET refresh=? WHERE mailbox=? AND refresh=?",auth["refresh_token"],mailbox,account["refresh"])
        db.conn.commit()
    cursor = db.one("SELECT url FROM mail_cursor WHERE mailbox=?", mailbox)
    if cursor:
        url = cursor["url"]
    else:
        start = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        url = graph_root + "/mailFolders/inbox/messages/delta?" + urlencode({"$filter":"receivedDateTime ge "+start, "$select":"id", "changeType":"created"})
        db.run("INSERT INTO mail_cursor VALUES(?,?)", mailbox, url)
        db.conn.commit()
    for _ in range(10):
        page = graph(url, token)
        for row in page["value"]:
            if "@removed" in row or db.one("SELECT message FROM mail_seen WHERE message=?", message_key(mailbox,row["id"])):
                continue
            try:
                message = graph(graph_root+"/messages/"+quote(row["id"],safe="")+"?$select=id,conversationId,internetMessageId,from,sender,toRecipients,ccRecipients,subject,body,internetMessageHeaders,hasAttachments",token)
            except HTTPError as exc:
                if exc.code == 404:
                    continue
                raise
            # Inline-only emails report hasAttachments=false. Enumerate the
            # actual attachment collection instead of trusting that flag.
            inline_cids={}
            files,skipped=fetch_attachments(message["id"],token,cids=inline_cids) if mailbox==MAILBOX else fetch_attachments(message["id"],token,graph_root,cids=inline_cids)
            if inline_cids:
                message["_inline_cids"]=inline_cids
                try:
                    html_msg=graph(graph_root+"/messages/"+quote(message["id"],safe="")+"?$select=body",token,prefer='IdType="ImmutableId", outlook.body-content-type="html"')
                    if (html_msg.get("body") or {}).get("contentType","").lower()=="html":
                        message["_html_body"]=html_msg["body"].get("content","")
                except Exception:
                    pass
            if mailbox==MAILBOX:
                receive(db,message,files,skipped)
            else:
                receive(db,message,files,skipped,mailbox,forced_area)
        url = page.get("@odata.nextLink") or page["@odata.deltaLink"]
        db.run("UPDATE mail_cursor SET url=? WHERE mailbox=?",url,mailbox)
        db.conn.commit()
        if "@odata.nextLink" not in page:
            break
    if mailbox==MAILBOX:
        recover_attachments(db,token)
    else:
        recover_attachments(db,token,mailbox,graph_root)
    recover_inline_history(db,token,mailbox,graph_root)
    for item in db.rows("""SELECT o.*,t.address,m.message,i.title,f.folio,c.address AS copy_address,fd.tag AS follower_tag FROM mail_out o JOIN mail_threads t ON t.issue=o.issue
            JOIN issues i ON i.id=o.issue LEFT JOIN issue_folios f ON f.issue=i.id
            LEFT JOIN outlook_threads m ON m.issue=o.issue LEFT JOIN outbox_delivery d ON d.outgoing=o.id
            LEFT JOIN mail_out_copies c ON c.outgoing=o.id
            LEFT JOIN mail_follow_delivery fd ON fd.outgoing=o.id
            WHERE ((m.issue IS NULL AND ?=1) OR substr(m.conversation,1,?)=?) AND (d.outgoing IS NULL OR (d.status='espera' AND d.retry_at<=?))
            ORDER BY o.id LIMIT 50""", int(mailbox==MAILBOX),len(prefix),prefix,int(time.time())):
        if item["follower_tag"] and not db.one("SELECT issue FROM mail_followers WHERE issue=? AND address=? AND tag=?",item["issue"],item["copy_address"],item["follower_tag"]):
            db.run("DELETE FROM mail_out WHERE id=?",item["id"]);db.conn.commit();continue
        files=db.rows("""SELECT f.filename,f.content FROM outbox_files x JOIN issue_files f ON f.id=x.file
            WHERE x.outgoing=?""",item["id"])
        rich=db.one("SELECT html FROM mail_out_rich WHERE outgoing=?",item["id"])
        body, branding = support_mail_signature.content(item["body"],rich["html"] if rich else "",mailbox==MAILBOX)
        reply={"body":body,"toRecipients":[{"emailAddress":{"address":item["copy_address"] or item["address"]}}]}
        if mode=="shared":
            reply["from"]={"emailAddress":{"address":mailbox}}
        if files:
            reply["attachments"]=[{"@odata.type":"#microsoft.graph.fileAttachment","name":f["filename"],
                "contentBytes":base64.b64encode(bytes(f["content"])).decode()} for f in files]
        if branding:
            reply.setdefault("attachments",[]).append(branding)
        if rich and rich["html"]:
            seen_cids=set()
            for m_cid in re.finditer(r"cid:asit-inline-([1-9][0-9]{0,9})@amhi\.mx",rich["html"]):
                fid=int(m_cid.group(1))
                if fid in seen_cids:
                    continue
                seen_cids.add(fid)
                inline_row=db.one("SELECT filename,content FROM issue_files WHERE issue=? AND id=?",item["issue"],fid)
                if inline_row:
                    raw_img=bytes(inline_row["content"])
                    imime="image/webp" if len(raw_img)>=12 and raw_img[:4]==b"RIFF" and raw_img[8:12]==b"WEBP" else (image_mime(raw_img) or "image/png")
                    reply.setdefault("attachments",[]).append({
                        "@odata.type":"#microsoft.graph.fileAttachment",
                        "name":inline_row["filename"],
                        "contentType":imime,
                        "isInline":True,
                        "contentId":f"asit-inline-{fid}@amhi.mx",
                        "contentBytes":base64.b64encode(raw_img).decode(),
                    })
        # Persist the attempt before the external call. If its outcome is unknown,
        # keep it visible for review instead of mailing the same reply twice.
        db.run("""INSERT INTO outbox_delivery VALUES(?,'por confirmar',0) ON CONFLICT(outgoing)
            DO UPDATE SET status='por confirmar',retry_at=0""",item["id"])
        db.conn.commit()
        try:
            if item["copy_address"]:
                reply["subject"]="ASIT DESK · Copia de respuesta "+(item["folio"] or f"{item['issue']:05d}")
                if item["follower_tag"]:reply["subject"]+=" [ASITCC:"+item["follower_tag"]+"]"
                graph(graph_root+"/sendMail",token,{"message":reply,"saveToSentItems":True})
            elif item["message"]:
                graph(graph_root+"/messages/"+quote(item["message"],safe="")+"/reply",token,{"message":reply})
            else:
                reply["subject"]="ASIT DESK · Solicitud "+(item["folio"] or f"{item['issue']:05d}")+" · "+item["title"]
                graph(graph_root+"/sendMail",token,{"message":reply,"saveToSentItems":True})
        except HTTPError as exc:
            retry = exc.code in (401,429)
            delay = exc.headers.get("Retry-After","60")
            db.run("UPDATE outbox_delivery SET status=?,retry_at=? WHERE outgoing=?",
                   "espera" if retry else f"revisar HTTP {exc.code}",int(time.time())+(int(delay) if delay.isdigit() else 60),item["id"])
            db.conn.commit()
            continue
        db.run("DELETE FROM mail_out WHERE id=?",item["id"])
        db.conn.commit()

    if mailbox==MAILBOX:
        import notifications
        notifications.collect_email(db,int(time.time()))
        db.conn.commit()
        notifications.deliver_email(db,token,graph,graph_root,int(time.time()))

def run_worker(log):
    from desk import DB
    while True:
        db = None
        delay = 60
        try:
            db = DB()
            if db.one("SELECT pg_try_advisory_lock(71833421) AS acquired")["acquired"]:
                for target in active_mailboxes(db):
                    try:
                        connected=bool(db.one("SELECT 1 FROM outlook_auth WHERE mailbox=?",target["mailbox"]))
                        sync(db,target["mailbox"],target["mode"],target["area"])
                        if connected:
                            __import__("health_center").mail_result(db,target["mailbox"],True)
                            db.conn.commit()
                    except HTTPError as exc:
                        db.conn.rollback()
                        __import__("health_center").mail_result(db,target["mailbox"],False)
                        db.conn.commit()
                        log.warning("Microsoft Graph HTTP %s; buzón pendiente",exc.code)
                        retry=exc.headers.get("Retry-After","")
                        if retry.isdigit():
                            delay=max(delay,int(retry))
                    except Exception as exc:
                        db.conn.rollback()
                        __import__("health_center").mail_result(db,target["mailbox"],False)
                        db.conn.commit()
                        log.warning("Sincronización de buzón pendiente (%s)",type(exc).__name__)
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
