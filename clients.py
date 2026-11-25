import re
import unicodedata

CLIENTS = {
    "pemex": "PEMEX", "cnbv": "CNBV", "nafin": "Nacional Financiera",
    "bancomext": "Bancomext", "banrural": "Banrural",
    "bienestar": "Banco del Bienestar", "lyf": "Jubilados de Luz y Fuerza",
}
ALIASES = {
    "pemex": ("pemex", "petroleos mexicanos"), "cnbv": ("cnbv", "comision nacional bancaria y de valores"),
    "nafin": ("nafin", "nafinsa", "nacional financiera"), "bancomext": ("bancomext", "bancomex", "banco nacional de comercio exterior"),
    "banrural": ("banrural", "banco nacional de credito rural"), "bienestar": ("bienestar",),
    "lyf": ("lyf", "luz y fuerza"),
}

def project_client(name):
    normalized = unicodedata.normalize("NFKD", name.casefold()).encode("ascii","ignore").decode()
    words = " " + " ".join(re.findall(r"[a-z0-9]+", normalized)) + " "
    matches = [key for key, terms in ALIASES.items() if any(" "+term+" " in words for term in terms)]
    return matches[0] if len(matches) == 1 else None

PREFIX = {"pemex":"PEX", "cnbv":"CNB", "nafin":"NAF", "bancomext":"BCX",
          "banrural":"BRU", "bienestar":"BIE", "lyf":"LYF"}

def assign_folio(db, issue, client=None):
    # La clave primaria de incidencia es única en todos los canales y clientes.
    # No reiniciar secuencias ni reutilizar el sufijo de las series anteriores.
    folio = f"{int(issue):05d}"
    db.run("INSERT INTO issue_folios(issue,folio) VALUES(?,?) ON CONFLICT(issue) DO NOTHING", issue, folio)
    return db.one("SELECT folio FROM issue_folios WHERE issue=?",issue)["folio"]

def install_folios(db):
    db.run("CREATE TABLE IF NOT EXISTS folio_counters(prefix TEXT PRIMARY KEY,last_number INTEGER NOT NULL)")
    db.run("CREATE TABLE IF NOT EXISTS issue_folios(issue INTEGER PRIMARY KEY REFERENCES issues,folio TEXT UNIQUE NOT NULL)")
    db.run("CREATE TABLE IF NOT EXISTS issue_folio_history(issue INTEGER REFERENCES issues,folio TEXT UNIQUE NOT NULL, PRIMARY KEY(issue,folio))")
    # Guardar el folio anterior antes de migrar; enlaces por ID y correos existentes no cambian.
    for row in db.rows("SELECT issue,folio FROM issue_folios ORDER BY issue"):
        numeric=f"{row['issue']:05d}"
        if row["folio"]!=numeric:
            db.run("INSERT INTO issue_folio_history(issue,folio) VALUES(?,?) ON CONFLICT DO NOTHING",row["issue"],row["folio"])
            db.run("UPDATE issue_folios SET folio=? WHERE issue=?",numeric,row["issue"])
    for row in db.rows("SELECT i.id FROM issues i LEFT JOIN issue_folios f ON f.issue=i.id WHERE f.issue IS NULL ORDER BY i.id"):
        assign_folio(db,row["id"])

def intake_project(db, channel, name, description, owner):
    pid = db.one("""SELECT p.id FROM intake_projects q JOIN projects p ON p.id=q.project
        WHERE q.channel=? AND NOT EXISTS(SELECT 1 FROM archived_projects a WHERE a.project=p.id)""",channel)
    if pid:
        return pid["id"]
    candidate = name
    index = 1
    while True:
        db.run("INSERT INTO projects(name,description,owner) VALUES(?,?,?) ON CONFLICT(name) DO NOTHING",candidate,description,owner)
        pid = db.one("""SELECT p.id FROM projects p WHERE p.name=? AND NOT EXISTS
            (SELECT 1 FROM archived_projects a WHERE a.project=p.id)""",candidate)
        if pid:
            db.run("""INSERT INTO intake_projects(channel,project) VALUES(?,?)
                ON CONFLICT(channel) DO UPDATE SET project=excluded.project""",channel,pid["id"])
            return pid["id"]
        index += 1
        candidate = f"{name} ({index})"
