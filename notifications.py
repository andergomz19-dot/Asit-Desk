def install(db):
    db.run("""CREATE TABLE IF NOT EXISTS notification_cursor(
        uid INTEGER PRIMARY KEY REFERENCES users, seen_at BIGINT NOT NULL)""")

def feed(db, uid, admin, manage, direct, since):
    access = "" if admin else " AND EXISTS(SELECT 1 FROM members m WHERE m.project=i.project AND m.uid=?)"
    scope_args = () if admin else (uid,)
    return db.rows("""SELECT * FROM (
        SELECT d.id,d.stamp,'direct' AS kind,d.sender AS ref,u.name AS label
        FROM staff_messages d JOIN users u ON u.id=d.sender
        LEFT JOIN user_permissions p ON p.uid=u.id AND p.permission='slack'
        WHERE d.recipient=? AND ?=1
        AND COALESCE(p.enabled,CASE WHEN u.role IN ('Administrador','Supervisor','Agente') THEN 1 ELSE 0 END)=1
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
        ) entries ORDER BY stamp DESC,id DESC LIMIT 51""",
        uid,int(direct),uid,uid,uid,int(manage),*scope_args,
        int(manage),uid,"Solicitante%",uid,"Solicitante%",*scope_args)
