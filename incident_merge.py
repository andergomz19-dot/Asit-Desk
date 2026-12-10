"""Non-destructive duplicate consolidation. Original ACLs, folios and clocks stay intact."""
import sqlite3

ACTIVE = "NOT EXISTS (SELECT 1 FROM issue_merges im WHERE im.duplicate=i.id)"

def install(db):
    db.run("""CREATE TABLE IF NOT EXISTS issue_merges(
        duplicate INTEGER PRIMARY KEY REFERENCES issues(id),
        principal INTEGER NOT NULL REFERENCES issues(id),
        actor INTEGER NOT NULL REFERENCES users(id), stamp BIGINT NOT NULL,
        CHECK (duplicate<>principal))""")
    db.run("CREATE INDEX IF NOT EXISTS issue_merges_principal ON issue_merges(principal)")

def principal(db, iid):
    row = db.one("SELECT principal FROM issue_merges WHERE duplicate=?", iid)
    return row["principal"] if row else None

def lock(db, iid):
    return db.one("SELECT id FROM issues WHERE id=?" +
                  ("" if isinstance(db.conn, sqlite3.Connection) else " FOR UPDATE"), iid)

def has_private_followup(db, iid):
    return bool(db.one("SELECT 1 FROM public_reports WHERE issue=?", iid))

def alert_principal(db, target, actor, now):
    # Never copy a private conversation, recipient, file, or code into another folio.
    event = db.one("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?) RETURNING id",
                   target, actor,
                   "Nuevo mensaje en el seguimiento privado de un folio unido. Consulta Folios unidos.", now)
    db.run("INSERT INTO internal_events VALUES(?)", event["id"])

def writable(db, iid, notice):
    lock(db, iid)
    if principal(db, iid) is not None:
        raise notice("Este folio fue unido a otra incidencia y es de solo lectura.", 409)

def merge(db, uid, form, now, pg, notice):
    import superuser
    if superuser.owner_id(db) is None or not superuser.is_root(db, uid):
        raise notice("Solo el Superusuario puede unir incidencias.", 403)
    selection, keep = form.get("selection"), form.get("principal")
    if type(keep) is not int or not isinstance(selection, list) or not 2 <= len(selection) <= 50:
        raise notice("Selecciona de 2 a 50 incidencias y elige el folio principal.")
    versions = {}
    for entry in selection:
        if (not isinstance(entry, dict) or set(entry) != {"id", "version"} or
            type(entry["id"]) is not int or not 1 <= entry["id"] <= 999999999 or
            type(entry["version"]) is not int or not 0 <= entry["version"] < 2**63 or
            entry["id"] in versions):
            raise notice("Selección inválida. Actualiza el listado.")
        versions[entry["id"]] = entry["version"]
    if keep not in versions or form.get("confirmed") is not True:
        raise notice("Confirma el folio principal de la selección.")
    if pg and not db.one("SELECT pg_try_advisory_xact_lock(71833421) AS acquired")["acquired"]:
        raise notice("El correo está sincronizando. Intenta unirlas de nuevo.", 409)

    from clients import CLIENTS, project_client
    from mail_correlation import subject_key
    records = {}
    for iid in sorted(versions):
        lock(db, iid)
        item = db.one("""SELECT i.id,i.project,i.updated,p.name,i.state,i.title,
            COALESCE(ic.client,pc.client) AS client,cl.client AS close_client,f.folio,
            COALESCE(c.area,'') AS area
            FROM issues i JOIN projects p ON p.id=i.project
            LEFT JOIN issue_clients ic ON ic.issue=i.id
            LEFT JOIN project_clients pc ON pc.project=i.project
            LEFT JOIN issue_folios f ON f.issue=i.id
            LEFT JOIN issue_closure cl ON cl.issue=i.id
            LEFT JOIN issue_class c ON c.issue=i.id WHERE i.id=?""", iid)
        if not item or item["updated"] != versions[iid] or principal(db, iid) is not None:
            raise notice("Una incidencia cambió o ya fue unida. Actualiza el listado; no se unió ninguna.", 409)
        records[iid] = item
    main = records[keep]
    # A terminal principal must not swallow an active incident.
    terminal = ("Resuelta", "Cerrada")
    if main["state"] in terminal and any(r["state"] not in terminal for r in records.values()):
        raise notice("Selecciona un folio principal activo para conservar la atención.")
    dest = db.one("SELECT address FROM mail_threads WHERE issue=?", keep)
    sources = [iid for iid in records if iid != keep]
    def client(r):
        return r["client"] or project_client(r["name"]) or (r["close_client"] if r["state"] in terminal else None)
    def verified(r):
        key=client(r)
        # Never derive the client from the email subject; conflicting closure and
        # operational classifications require correction before cross-scope merging.
        return key if key in CLIENTS and (not r["close_client"] or r["close_client"]==key) else None
    def terminal_equivalent(r):
        from sla_catalog import normalized_area
        subject=subject_key(main["title"])
        return (main["state"] in terminal and r["state"] in terminal
                and verified(main) is not None and verified(main)==verified(r)
                and len(subject)>=12 and subject==subject_key(r["title"])
                and bool(main["area"]) and normalized_area(main["area"])==normalized_area(r["area"]))
    for iid in sources:
        record=records[iid]
        if client(record)!=client(main):
            raise notice("Los folios pertenecen a clientes distintos o falta identificar el cliente. Revisa la clasificación antes de unir.")
        equivalent=terminal_equivalent(record)
        if record["project"]!=main["project"] and not equivalent:
            raise notice("Proyectos distintos: solo se permiten duplicados finalizados con el mismo cliente identificado, área y asunto equivalente.")

        if db.one("SELECT 1 FROM issue_merges WHERE principal=?", iid):
            raise notice("Un folio que ya reúne duplicados debe mantenerse como principal.", 409)
        if db.one("SELECT 1 FROM mail_out WHERE issue=?", iid):
            raise notice("Hay un correo pendiente de entrega o revisión en un duplicado.", 409)
        if db.one("SELECT 1 FROM mail_followers WHERE issue=?", iid):
            raise notice("Un folio con personas en copia debe mantenerse como principal.")
        sender = db.one("SELECT address FROM mail_threads WHERE issue=?", iid)
        if sender and not has_private_followup(db,iid) and (not dest or sender["address"].strip().casefold() != dest["address"].strip().casefold()) and not equivalent:
            raise notice("Remitentes distintos: verifica el cliente, área y asunto; ambos folios deben estar finalizados o contar con seguimiento privado.")
    for iid in sources:
        db.run("INSERT INTO issue_merges(duplicate,principal,actor,stamp) VALUES(?,?,?,?)", iid, keep, uid, now)
    return {"principal": keep, "folio": main["folio"] or f"{keep:05d}", "merged": len(sources)}
