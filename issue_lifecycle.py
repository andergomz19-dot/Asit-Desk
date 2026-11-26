"""Administrative deletion; keep folio IDs reserved and audit independently of tickets."""
import sqlite3

def install(db):
    db.run("""CREATE TABLE IF NOT EXISTS deleted_issues(
        issue INTEGER PRIMARY KEY, folio TEXT NOT NULL, actor INTEGER NOT NULL REFERENCES users(id),
        reason TEXT NOT NULL, stamp BIGINT NOT NULL)""")

def create(db,project,title,impact,priority,state,reporter,assignee,now):
    # SQLite INTEGER PRIMARY KEY can reuse the maximum deleted ID. Reserve it
    # through the deletion log. PostgreSQL SERIAL already uses a sequence.
    columns="project,title,impact,priority,state,reporter,assignee,updated"
    args=(project,title,impact,priority,state,reporter,assignee,now)
    if isinstance(db.conn,sqlite3.Connection):
        return db.one("INSERT INTO issues(id,"+columns+") SELECT COALESCE(MAX(id),0)+1,?,?,?,?,?,?,?,? FROM (SELECT id FROM issues UNION ALL SELECT issue AS id FROM deleted_issues) AS reserved RETURNING id",*args)["id"]
    return db.one("INSERT INTO issues("+columns+") VALUES(?,?,?,?,?,?,?,?) RETURNING id",*args)["id"]

def delete(db,iid,actor,version,confirmation,reason,now,pg,notice):
    # Do not race the mailbox worker, which may be sending a queued reply.
    if pg and not db.one("SELECT pg_try_advisory_xact_lock(71833421) AS acquired")["acquired"]:
        raise notice("El servicio de correo está sincronizando. Intenta eliminar nuevamente.",409)
    item=db.one("SELECT id,updated FROM issues WHERE id=?"+(" FOR UPDATE" if pg else ""),iid)
    if not item:
        raise notice("Incidencia no disponible.",404)
    row=db.one("SELECT folio FROM issue_folios WHERE issue=?",iid)
    folio=row["folio"] if row else f"{iid:05d}"
    if confirmation!=folio:
        raise notice("Escribe el folio exacto para confirmar.")
    if str(item["updated"])!=str(version):
        raise notice("La incidencia cambió. Abre nuevamente la confirmación.",409)
    if not reason or len(reason)>500:
        raise notice("Indica un motivo de eliminación de hasta 500 caracteres.")
    db.run("INSERT INTO deleted_issues(issue,folio,actor,reason,stamp) VALUES(?,?,?,?,?)",iid,folio,actor,reason,now)
    # Remove dependent links before their parent rows. Keep internal staff
    # messages and the external mailbox intact; their ticket link is detached.
    for sql in (
        "DELETE FROM event_files WHERE event IN (SELECT id FROM events WHERE issue=?)",
        "DELETE FROM event_files WHERE file IN (SELECT id FROM issue_files WHERE issue=?)",
        "DELETE FROM outbox_files WHERE outgoing IN (SELECT id FROM mail_out WHERE issue=?)",
        "DELETE FROM outbox_files WHERE file IN (SELECT id FROM issue_files WHERE issue=?)",
        "DELETE FROM outbox_delivery WHERE outgoing IN (SELECT id FROM mail_out WHERE issue=?)",
        "DELETE FROM chat_files WHERE message IN (SELECT id FROM issue_chat WHERE issue=?)",
        "DELETE FROM chat_files WHERE file IN (SELECT id FROM issue_files WHERE issue=?)",
        "DELETE FROM internal_files WHERE file IN (SELECT id FROM issue_files WHERE issue=?)",
        "DELETE FROM internal_events WHERE event IN (SELECT id FROM events WHERE issue=?)",
    ):
        db.run(sql,iid)
    for table in ("mail_attachment_scans","mail_out","outlook_threads","mail_threads","public_access","public_reports",
                  "waiting_public_chats","issue_chat","staff_chat_assignments","draft_files","issue_drafts",
                  "sla_history","issue_sla","issue_closure","resolutions","issue_class","issue_clients",
                  "issue_folio_history","issue_folios","issue_files","events"):
        db.run("DELETE FROM "+table+" WHERE issue=?",iid)
    if not db.run("DELETE FROM issues WHERE id=? AND updated=?",iid,item["updated"]).rowcount:
        raise notice("La incidencia cambió. Intenta nuevamente.",409)
    return folio
