import json

TYPES = ("Error alta médico - redes","Modificación a remesa","NUR Ajuste","Reactivación NUR","Reportes","Soporte Callmed","Sustituciones","Tabulador médico","Usuarios Callmed","Actualización Padrones","Ajuste Final","Bloqueo NUR","Callmed Error","Callmed Listas Precios","Cambio de costos","Depuración","Desarrollo - Adecuaciones Callmed")
AREAS = ("CAT","REDES","MÉDICA","FINANZAS","SISTEMAS","OPERACIONES","COMERCIAL","LEGAL","PROVEEDOR","SOPORTE")
TEMPLATES = {
"Apertura de solicitud": """Estimado(a) usuario:

Hemos recibido correctamente su solicitud y se ha generado el ticket correspondiente para su atención.

Nuestro equipo revisará la información proporcionada y realizará las gestiones necesarias para brindarle una solución.

Le mantendremos informado(a) sobre los avances a través de este medio.

Gracias por comunicarse con nuestra mesa de ayuda.""",
"Validación por parte del usuario": """Estimado(a) usuario:

Se ha realizado la gestión correspondiente a su solicitud.

Agradeceremos que pueda validar lo realizado y confirmarnos si el inconveniente fue solucionado o si requiere alguna asistencia adicional.

Quedamos atentos a su confirmación para continuar con el seguimiento de su ticket.

Gracias por su colaboración.""",
"Solución de solicitud": """Estado: Resuelto

Estimado(a) usuario:

Le informamos que su solicitud ha sido atendida satisfactoriamente.

Se realizaron las acciones correspondientes para solucionar el inconveniente reportado.

Por favor, verifique que el servicio o proceso funcione correctamente.

Si presenta alguna dificultad adicional, puede comunicarse con nuestra mesa de ayuda indicando el número de ticket.

Gracias por contactarnos.""",
"Cierre de solicitud": """Estimado(a) usuario:

Damos por finalizada su solicitud, debido a que la atención y las acciones correspondientes han sido completadas.

Procederemos con el cierre del ticket.

Agradecemos su comunicación y confianza en nuestro equipo de soporte.

Quedamos a su disposición para futuras solicitudes."""
}

def install(db,binary,ident):
    for table in (
        "issue_class(issue INTEGER PRIMARY KEY REFERENCES issues,kind TEXT NOT NULL,area TEXT NOT NULL)",
        "personal_templates(uid INTEGER REFERENCES users,name TEXT,body TEXT NOT NULL,PRIMARY KEY(uid,name))",
        "issue_drafts(issue INTEGER REFERENCES issues,uid INTEGER REFERENCES users,data TEXT NOT NULL,PRIMARY KEY(issue,uid))",
        f"draft_files(id {ident},issue INTEGER REFERENCES issues,uid INTEGER REFERENCES users,name TEXT NOT NULL,content {binary} NOT NULL)",
        "internal_events(event INTEGER PRIMARY KEY REFERENCES events)",
        "event_rich_replies(event INTEGER PRIMARY KEY REFERENCES events(id) ON DELETE CASCADE, html TEXT NOT NULL, changes TEXT NOT NULL)",
        "internal_files(file INTEGER PRIMARY KEY REFERENCES issue_files)",
        "event_files(event INTEGER REFERENCES events(id) ON DELETE CASCADE,file INTEGER REFERENCES issue_files(id) ON DELETE CASCADE,PRIMARY KEY(event,file))",
        "outlook_auth(mailbox TEXT PRIMARY KEY,refresh TEXT NOT NULL)",
        "outlook_states(session TEXT PRIMARY KEY,state TEXT NOT NULL,verifier TEXT NOT NULL,expires BIGINT NOT NULL)",
        "outlook_threads(issue INTEGER PRIMARY KEY REFERENCES mail_threads,conversation TEXT NOT NULL,message TEXT NOT NULL)",
        "outbox_delivery(outgoing INTEGER PRIMARY KEY REFERENCES mail_out ON DELETE CASCADE,status TEXT NOT NULL,retry_at BIGINT NOT NULL)",
        "outbox_files(outgoing INTEGER REFERENCES mail_out ON DELETE CASCADE,file INTEGER REFERENCES issue_files,PRIMARY KEY(outgoing,file))",
        "chat_files(message INTEGER REFERENCES issue_chat,file INTEGER REFERENCES issue_files,PRIMARY KEY(message,file))"
    ):
        db.run("CREATE TABLE IF NOT EXISTS "+table)
    db.run("CREATE INDEX IF NOT EXISTS outlook_conversation_idx ON outlook_threads(conversation)")

def link_event_files(db,event,files):
    for fid in files:
        db.run("INSERT INTO event_files(event,file) VALUES(?,?) ON CONFLICT DO NOTHING",event,fid)

def history_files(db,iid,manage):
    # Check both the event and file visibility; never infer historical associations by filename.
    rows=db.rows("""SELECT x.event,f.id,f.filename FROM event_files x JOIN events e ON e.id=x.event
        JOIN issue_files f ON f.id=x.file AND f.issue=e.issue
        WHERE e.issue=? AND (?=1 OR (NOT EXISTS(SELECT 1 FROM internal_events n WHERE n.event=e.id)
        AND NOT EXISTS(SELECT 1 FROM internal_files n WHERE n.file=f.id))) ORDER BY f.id""",iid,int(manage))
    result={}
    for row in rows:
        result.setdefault(row["event"],[]).append(dict(row))
    return result

def templates(db,uid):
    result=TEMPLATES.copy()
    result.update({r["name"]:r["body"] for r in db.rows("SELECT name,body FROM personal_templates WHERE uid=? ORDER BY name",uid)})
    return result

def clear_draft(db,iid,uid):
    for table in ("draft_files","issue_drafts"):
        db.run("DELETE FROM "+table+" WHERE issue=? AND uid=?",iid,uid)

def draft_data(db,iid,uid):
    row=db.one("SELECT data FROM issue_drafts WHERE issue=? AND uid=?",iid,uid)
    return json.loads(row["data"]) if row else {}

def save_draft(db,iid,uid,form,files,notice):
    data={k:form.get(k,"") for k in ("version","body","body_html","mode","kind","area","state","priority","assignee")}
    if form.get("use_files")!="yes":
        db.run("DELETE FROM draft_files WHERE issue=? AND uid=?",iid,uid)
    kept=db.one("SELECT COUNT(*) AS n,COALESCE(SUM(length(content)),0) AS size FROM draft_files WHERE issue=? AND uid=?",iid,uid)
    if kept["n"]+len(files)>5 or kept["size"]+sum(len(b) for _,b in files)>5*1024*1024:
        raise notice("El borrador admite hasta 5 archivos y 5 MB en total.")
    db.run("""INSERT INTO issue_drafts VALUES(?,?,?) ON CONFLICT(issue,uid)
        DO UPDATE SET data=excluded.data""",iid,uid,json.dumps(data))
    for name,data in files:
        db.run("INSERT INTO draft_files(issue,uid,name,content) VALUES(?,?,?,?)",iid,uid,name,data)
