"""Administrative deletion; keep folio IDs reserved and audit independently of tickets."""
import sqlite3

def install(db):
    db.run("""CREATE TABLE IF NOT EXISTS deleted_issues(
        issue INTEGER PRIMARY KEY, folio TEXT NOT NULL, actor INTEGER NOT NULL REFERENCES users(id),
        reason TEXT NOT NULL, stamp BIGINT NOT NULL)""")

    db.run("""CREATE TABLE IF NOT EXISTS issue_new_notices(issue INTEGER PRIMARY KEY REFERENCES issues(id) ON DELETE CASCADE, stamp BIGINT NOT NULL)""")

def create(db,project,title,impact,priority,state,reporter,assignee,now):
    # SQLite INTEGER PRIMARY KEY can reuse the maximum deleted ID. Reserve it
    # through the deletion log. PostgreSQL SERIAL already uses a sequence.
    columns="project,title,impact,priority,state,reporter,assignee,updated"
    args=(project,title,impact,priority,state,reporter,assignee,now)
    if isinstance(db.conn,sqlite3.Connection):
        iid=db.one("INSERT INTO issues(id,"+columns+") SELECT COALESCE(MAX(id),0)+1,?,?,?,?,?,?,?,? FROM (SELECT id FROM issues UNION ALL SELECT issue AS id FROM deleted_issues) AS reserved RETURNING id",*args)["id"]
    else:
        iid=db.one("INSERT INTO issues("+columns+") VALUES(?,?,?,?,?,?,?,?) RETURNING id",*args)["id"]
    db.run("INSERT INTO issue_new_notices(issue,stamp) VALUES(?,?)",iid,now)
    return iid

def delete(db,iid,actor,version,confirmation,reason,now,pg,notice):
    # Do not race the mailbox worker, which may be sending a queued reply.
    if pg and not db.one("SELECT pg_try_advisory_xact_lock(71833421) AS acquired")["acquired"]:
        raise notice("El servicio de correo está sincronizando. Intenta eliminar nuevamente.",409)
    item=db.one("SELECT id,updated FROM issues WHERE id=?"+(" FOR UPDATE" if pg else ""),iid)
    if db.one("SELECT 1 FROM issue_merges WHERE duplicate=? OR principal=?",iid,iid):
        raise notice("No se puede eliminar un folio vinculado a una unión de incidencias.",409)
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


def delete_many(db,actor,form,now,pg,notice):
    """Atomic selection deletion. The outer request owns commit/rollback."""
    owner=db.one("SELECT role FROM users WHERE id=? AND active=1",actor)
    if not owner or not __import__("iam_catalogs").effective(db,actor,owner["role"]).get("admin_delete",False):
        raise notice("Solo los administradores pueden eliminar incidencias.",403)
    selection=form.get("selection")
    reason=form.get("reason")
    if not isinstance(selection,list) or not 1<=len(selection)<=2000:
        raise notice("Selecciona entre 1 y 2000 incidencias.")
    if not isinstance(reason,str) or not 1<=len(reason.strip())<=500:
        raise notice("Indica un motivo de eliminación de hasta 500 caracteres.")
    if form.get("confirmation")!="ELIMINAR "+str(len(selection)):
        raise notice("Confirma la cantidad exacta de incidencias.")
    seen=set()
    for entry in selection:
        if (not isinstance(entry,dict) or set(entry)!={"id","version","folio","state"}
            or type(entry["id"]) is not int or not 1<=entry["id"]<=999999999
            or type(entry["version"]) is not int or entry["version"]<0
            or not isinstance(entry["folio"],str) or not 1<=len(entry["folio"])<=20
            or not isinstance(entry["state"],str) or len(entry["state"])>40):
            raise notice("Selección inválida. Actualiza la bandeja.")
        if entry["id"] in seen:
            raise notice("La selección contiene incidencias duplicadas.")
        seen.add(entry["id"])
    if pg and not db.one("SELECT pg_try_advisory_xact_lock(71833421) AS acquired")["acquired"]:
        raise notice("El servicio de correo está sincronizando. Intenta nuevamente.",409)
    ordered=sorted(selection,key=lambda entry:entry["id"])
    for entry in ordered:
        item=db.one("SELECT id,updated,state FROM issues WHERE id=?"+(" FOR UPDATE" if pg else ""),entry["id"])
        f=db.one("SELECT folio FROM issue_folios WHERE issue=?",entry["id"])
        folio=f["folio"] if f else f"{entry['id']:05d}"
        if not item or item["updated"]!=entry["version"] or item["state"]!=entry["state"] or folio!=entry["folio"]:
            raise notice("Una incidencia cambió o ya no existe. Actualiza la bandeja; no se eliminó ninguna.",409)
    return [delete(db,e["id"],actor,e["version"],e["folio"],reason.strip(),now,pg,notice) for e in ordered]
