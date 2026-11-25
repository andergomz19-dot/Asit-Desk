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

def assign_folio(db, issue, client):
    # Soporte sin cliente tiene una serie propia; no reutiliza el contador GEN histórico.
    prefix = PREFIX.get(client)
    counter = prefix or "INCSOP"
    row = db.one("""INSERT INTO folio_counters(prefix,last_number) VALUES(?,1)
        ON CONFLICT(prefix) DO UPDATE SET last_number=folio_counters.last_number+1
        RETURNING last_number""", counter)
    label = prefix + "INS" if prefix else "INCSOP"
    folio = f"#{label}-{row['last_number']:05d}"
    db.run("INSERT INTO issue_folios(issue,folio) VALUES(?,?)", issue, folio)
    return folio

def install_folios(db):
    db.run("CREATE TABLE IF NOT EXISTS folio_counters(prefix TEXT PRIMARY KEY,last_number INTEGER NOT NULL)")
    db.run("CREATE TABLE IF NOT EXISTS issue_folios(issue INTEGER PRIMARY KEY REFERENCES issues,folio TEXT UNIQUE NOT NULL)")
    for row in db.rows("""SELECT i.id,c.client,p.name FROM issues i JOIN projects p ON p.id=i.project
        LEFT JOIN issue_clients c ON c.issue=i.id LEFT JOIN issue_folios f ON f.issue=i.id
        WHERE f.issue IS NULL ORDER BY i.id"""):
        assign_folio(db,row["id"],row["client"] or project_client(row["name"]))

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
