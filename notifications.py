import os
import time
import re
from urllib.error import HTTPError

def install(db):
    db.run("""CREATE TABLE IF NOT EXISTS notification_cursor(
        uid INTEGER PRIMARY KEY REFERENCES users, seen_at BIGINT NOT NULL)""")

    db.run("""CREATE TABLE IF NOT EXISTS notification_email_scan(
        id INTEGER PRIMARY KEY, started BIGINT NOT NULL, scanned BIGINT NOT NULL)""")
    now=int(time.time())
    db.run("INSERT INTO notification_email_scan VALUES(1,?,?) ON CONFLICT DO NOTHING",now,now)
    db.run("""CREATE TABLE IF NOT EXISTS notification_email_delivery(
        uid INTEGER NOT NULL REFERENCES users(id), kind TEXT NOT NULL, event_id INTEGER NOT NULL,
        stamp BIGINT NOT NULL, ref INTEGER NOT NULL, status TEXT NOT NULL, retry_at BIGINT NOT NULL DEFAULT 0,
        PRIMARY KEY(uid,kind,event_id,stamp))""")
    db.run("CREATE INDEX IF NOT EXISTS notification_email_pending ON notification_email_delivery(status,retry_at,stamp)")

def feed(db, uid, admin, manage, direct, now, since=None):
    import routing_policy
    predicate,scope_args=routing_policy.issue_scope(db,uid,admin)
    access=" AND "+predicate
    tail=" ORDER BY stamp DESC,id DESC LIMIT 51" if since is None else " WHERE stamp>=? ORDER BY stamp DESC,id DESC"
    tail_args=() if since is None else (since,)
    return db.rows("""SELECT * FROM (
        SELECT d.id,d.stamp,'direct' AS kind,d.sender AS ref,u.name AS label
        FROM staff_messages d JOIN users u ON u.id=d.sender
        LEFT JOIN user_permissions p ON p.uid=u.id AND p.permission='slack'
        WHERE d.recipient=? AND ?=1
        AND (u.role='Superusuario' OR COALESCE(p.enabled,(SELECT rp.allowed FROM iam_role_permissions rp WHERE rp.role=u.role AND rp.module='operacion' AND rp.action='slack'),CASE WHEN u.role IN ('Administrador','Supervisor','Agente') THEN 1 ELSE 0 END)=1)
        UNION ALL
        SELECT e.id,e.stamp,'issue',i.id,COALESCE(f.folio,i.title)
        FROM events e JOIN issues i ON i.id=e.issue LEFT JOIN issue_folios f ON f.issue=i.id
        WHERE e.author<>? AND (i.reporter=? OR i.assignee=?)
        AND (?=1 OR NOT EXISTS(SELECT 1 FROM internal_events n WHERE n.event=e.id))""" + access + """
        UNION ALL
        SELECT c.id,c.stamp,'chat',i.id,COALESCE(f.folio,i.title)
        FROM issue_chat c JOIN issues i ON i.id=c.issue LEFT JOIN issue_folios f ON f.issue=i.id
        WHERE ((?=1 AND i.assignee=? AND c.speaker LIKE ?) OR
               (i.reporter=? AND c.speaker NOT LIKE ?))""" + access + """
        UNION ALL
        SELECT i.id,COALESCE(s.area_assigned_at,i.updated)+((?-COALESCE(s.area_assigned_at,i.updated))/(c.minutes*60))*(c.minutes*60),
               'reminder',i.id,COALESCE(f.folio,i.title)
        FROM issues i JOIN issue_class ic ON ic.issue=i.id JOIN classification_catalog c ON c.code=ic.kind
        LEFT JOIN issue_folios f ON f.issue=i.id
        LEFT JOIN issue_sla s ON s.issue=i.id
        WHERE i.assignee=? AND i.state NOT IN ('Resuelta','Cerrada') AND c.archived=0
        AND c.minutes>0 AND COALESCE(s.area_assigned_at,i.updated)+c.minutes*60<=?
        AND (c.project IS NULL OR c.project=i.project)""" + access + """
        ) entries"""+tail,
        uid,int(direct),uid,uid,uid,int(manage),*scope_args,
        int(manage),uid,"Solicitante%",uid,"Solicitante%",*scope_args,now,uid,now,*scope_args,*tail_args)


def browser_feed(db,uid,admin,manage,direct,now):
    """New-ticket alerts for authorized managers, including unassigned tickets."""
    alerts=list(feed(db,uid,admin,manage,direct,now))
    if manage:
        import routing_policy
        predicate,args=routing_policy.issue_scope(db,uid,admin)
        new=db.rows("""SELECT n.issue AS id,n.stamp,'new_issue' AS kind,n.issue AS ref,COALESCE(f.folio,i.title) AS label
            FROM issue_new_notices n JOIN issues i ON i.id=n.issue
            LEFT JOIN issue_folios f ON f.issue=i.id WHERE """+predicate+" ORDER BY n.stamp DESC,n.issue DESC LIMIT 51",*args)
        alerts.extend(new)
    return sorted(alerts,key=lambda item:(item["stamp"],item["id"],item["kind"]),reverse=True)[:51]


def latest_new_issue(db,uid,admin,manage):
    """Only count tickets visible under the existing access policy."""
    if not manage:return 0
    import routing_policy
    predicate,args=routing_policy.issue_scope(db,uid,admin)
    row=db.one("SELECT COALESCE(MAX(i.id),0) AS latest FROM issues i WHERE "+predicate,*args)
    return int(row["latest"])


def registered_address(db,user):
    from outlook import valid_address
    from maildesk import is_service_address
    address=(user["email"] or "").strip().lower()
    if not address or not valid_address(address) or is_service_address(db,address):
        return None
    if address.split("@")[0] in ("mailer-daemon","postmaster"):
        return None
    return address

def collect_email(db,now):
    """Use the same notification feed, independently of browser sessions/read state."""
    import iam_catalogs
    checkpoint=db.one("SELECT started,scanned FROM notification_email_scan WHERE id=1")
    if not checkpoint:
        return
    since=max(checkpoint["started"],checkpoint["scanned"]-120)
    for user in db.rows("SELECT id,role,email FROM users WHERE active=1 AND password<>'disabled'"):
        uid=user["id"]
        flags=iam_catalogs.effective(db,uid,user["role"])
        if not flags.get("notifications") or not registered_address(db,user):
            continue
        for item in feed(db,uid,__import__("superuser").is_root(db,user["id"]),flags.get("manage",False),flags.get("slack",False),now,since=since):
            db.run("""INSERT INTO notification_email_delivery(uid,kind,event_id,stamp,ref,status,retry_at)
                VALUES(?,?,?,?,?,'pendiente',0) ON CONFLICT DO NOTHING""",uid,item["kind"],item["id"],item["stamp"],item["ref"])
    db.run("UPDATE notification_email_scan SET scanned=? WHERE id=1",now)

def deliver_email(db,token,graph,graph_root,now):
    """One durable attempt per notification. No ticket details or chat text in mail."""
    import iam_catalogs
    import routing_policy
    for item in db.rows("""SELECT * FROM notification_email_delivery
        WHERE status IN ('pendiente','espera') AND retry_at<=?
        ORDER BY stamp,event_id LIMIT 50""",now):
        key=(item["uid"],item["kind"],item["event_id"],item["stamp"])
        def status(value,retry=0):
            db.run("UPDATE notification_email_delivery SET status=?,retry_at=? WHERE uid=? AND kind=? AND event_id=? AND stamp=?",value,retry,*key)
        user=db.one("SELECT id,role,email FROM users WHERE id=? AND active=1 AND password<>'disabled'",item["uid"])
        flags=iam_catalogs.effective(db,user["id"],user["role"]) if user else {}
        address=registered_address(db,user) if user else None
        if not address or not flags.get("notifications") or (item["kind"]=="direct" and not flags.get("slack")) or (item["kind"]!="direct" and not routing_policy.can_view_issue(db,user["id"],__import__("superuser").is_root(db,user["id"]),item["ref"])):
            status("omitida")
            db.conn.commit()
            continue
        # Avoid disclosing case or chat details to a potentially outdated address.
        origin=os.getenv("ASIT_PUBLIC_ORIGIN","https://asit-desk-production.up.railway.app").strip().rstrip("/") or "https://asit-desk-production.up.railway.app"
        text=f"Tienes una nueva notificación en ASIT DESK. Inicia sesión para consultar el aviso en:\n{origin}/notificaciones\n\nEste mensaje es automático; consulta el portal para responder."
        payload={"message":{"subject":"ASIT DESK · Nueva notificación","body":{"contentType":"Text","content":text},
                            "toRecipients":[{"emailAddress":{"address":address}}]},"saveToSentItems":True}
        status("por confirmar")
        db.conn.commit()
        try:
            graph(graph_root+"/sendMail",token,payload)
        except HTTPError as exc:
            delay=exc.headers.get("Retry-After","60")
            status("espera" if exc.code in (401,429) else "revisar HTTP "+str(exc.code),now+(int(delay) if delay.isdigit() else 60))
        except Exception:
            # Unknown delivery outcome: do not automatically duplicate a message.
            status("por confirmar")
        else:
            status("enviada")
        db.conn.commit()


def grouped_browser(db,alerts,seen):
    """Collapse repeated events without changing delivery or unread cursor semantics."""
    definitions=(
        ("reminder","Recordatorios de atención","amber"),
        ("new_issue","Nuevas incidencias","blue"),
        ("chat","Conversaciones de incidencias","teal"),
        ("direct","Mensajes internos","violet"),
        ("issue","Actividad de incidencias","slate"),
    )
    refs=sorted({a["ref"] for a in alerts if a["kind"]!="direct"})
    states={}
    if refs:
        marks=",".join("?" for _ in refs)
        states={x["id"]:x["state"] for x in db.rows("SELECT id,state FROM issues WHERE id IN ("+marks+")",*refs)}
    result=[]
    for kind,label,color in definitions:
        rows={}
        for a in alerts:
            if a["kind"]!=kind:continue
            key=a["ref"]
            if key not in rows:
                state=states.get(key) if kind!="direct" else None
                rows[key]=dict(ref=key,label=a["label"],stamp=a["stamp"],state=state,count=0,unread=0,
                    href=("/chat-interno/" if kind=="direct" else "/incidencias/")+str(key)+("/chat" if kind=="chat" else ""))
            rows[key]["count"]+=1
            rows[key]["unread"]+=int(a["stamp"]>seen)
        items=sorted(rows.values(),key=lambda x:(bool(x["unread"]),x["stamp"]),reverse=True)
        result.append(dict(kind=kind,label=label,color=color,items=items,unread=sum(x["unread"] for x in items),count=sum(x["count"] for x in items)))
    return result

def operational_pending(db,uid,admin,manage):
    """Current work, independent of whether a notification has been read."""
    if not manage:return []
    import routing_policy
    predicate,args=routing_policy.issue_scope(db,uid,admin)
    result=[]
    for key,label,condition,params in (
        ("assigned","Mis incidencias pendientes","i.assignee=?",(uid,)),
        ("unassigned","Incidencias por asignar","i.assignee IS NULL",()),
    ):
        where=" WHERE ("+predicate+") AND "+condition+" AND i.state NOT IN ('Resuelta','Cerrada')"
        total=db.one("SELECT COUNT(*) AS n FROM issues i"+where,*args,*params)["n"]
        rows=db.rows("SELECT i.id,i.state,COALESCE(f.folio,i.title) AS label FROM issues i LEFT JOIN issue_folios f ON f.issue=i.id"+where+" ORDER BY i.updated DESC,i.id DESC LIMIT 50",*args,*params)
        result.append(dict(key=key,label=label,total=total,items=[dict(x) for x in rows]))
    return result
