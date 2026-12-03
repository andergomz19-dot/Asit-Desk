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
        AND (u.role='Administrador' OR COALESCE(p.enabled,(SELECT rp.allowed FROM iam_role_permissions rp WHERE rp.role=u.role AND rp.module='operacion' AND rp.action='slack'),CASE WHEN u.role IN ('Supervisor','Agente') THEN 1 ELSE 0 END)=1)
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


def registered_address(db,user):
    from outlook import valid_address
    from maildesk import is_service_address
    address=(user["email"] or "").strip().lower()
    if not address or not valid_address(address) or is_service_address(db,address):
        return None
    if address.split("@")[0] in ("mailer-daemon","postmaster"):
        return None
    return address

def queue_assignment(db,iid,previous,event_id,now):
    """Persist an actual assignment in the same transaction, without a session check."""
    row=db.one("SELECT assignee FROM issues WHERE id=?",iid)
    if not row or row["assignee"]==previous:
        return
    # A queued notice to an earlier responsible person becomes obsolete.
    db.run("UPDATE notification_email_delivery SET status='omitida',retry_at=0 WHERE kind='assignment' AND ref=? AND status IN ('pendiente','espera')",iid)
    if row["assignee"] is None:
        return
    db.run("""INSERT INTO notification_email_delivery(uid,kind,event_id,stamp,ref,status,retry_at)
        VALUES(?,'assignment',?,?,?,'pendiente',0) ON CONFLICT DO NOTHING""",row["assignee"],event_id,now,iid)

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
        for item in feed(db,uid,user["role"]=="Administrador",flags.get("manage",False),flags.get("slack",False),now,since=since):
            # An assignment event has its own durable, more useful notice.
            if item["kind"]=="issue" and db.one("SELECT 1 FROM notification_email_delivery WHERE uid=? AND kind='assignment' AND event_id=? AND ref=?",uid,item["id"],item["ref"]):
                continue
            if item["kind"]=="direct" and db.one("""SELECT 1 FROM staff_chat_assignments a JOIN notification_email_delivery x ON x.ref=a.issue
                WHERE a.message=? AND x.uid=? AND x.kind='assignment' AND x.stamp=?""",item["id"],uid,item["stamp"]):
                continue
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
        if not address or not flags.get("notifications") or (item["kind"]=="direct" and not flags.get("slack")) or (item["kind"]!="direct" and not routing_policy.can_view_issue(db,user["id"],user["role"]=="Administrador",item["ref"])):
            status("omitida")
            db.conn.commit()
            continue
        if item["kind"]=="assignment":
            current=db.one("SELECT assignee,state FROM issues WHERE id=?",item["ref"])
            if not current or current["assignee"]!=user["id"] or current["state"] in ("Resuelta","Cerrada") or not flags.get("receive_assignment"):
                status("omitida")
                db.conn.commit()
                continue
        # Avoid disclosing case or chat details to a potentially outdated address.
        text="Tienes una nueva notificación en ASIT DESK. Inicia sesión para consultar el aviso en https://portal.asitdesk.com.mx/notificaciones.\n\nEste mensaje es automático; consulta el portal para responder."
        payload={"message":{"subject":"ASIT DESK · Nueva notificación","body":{"contentType":"Text","content":text},
                            "toRecipients":[{"emailAddress":{"address":address}}]},"saveToSentItems":True}
        if item["kind"]=="assignment":
            import os
            origin=os.getenv("ASIT_PUBLIC_ORIGIN","https://asit-desk-production.up.railway.app").rstrip("/")
            payload["message"]["subject"]="ASIT DESK · Nueva incidencia asignada"
            payload["message"]["body"]["content"]="Se te asignó una incidencia en ASIT DESK. No necesitas estar conectado para recibir este aviso.\n\nConsulta el folio, la prioridad y los detalles al iniciar sesión: "+origin+"/incidencias/"+str(item["ref"])+"\n\nMensaje automático; atiende la solicitud desde el portal."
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
