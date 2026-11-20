import io
import json
import os
import re
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

PERMISSIONS = {
    "create": "Crear incidencias",
    "manage": "Gestionar incidencias y notas internas",
    "reports": "Consultar y descargar reportes",
    "audit": "Consultar actividad de todos los usuarios",
    "slack": "Usar el canal interno de Slack",
}

def install(db, ident):
    db.run("""CREATE TABLE IF NOT EXISTS user_permissions(uid INTEGER REFERENCES users,
        permission TEXT NOT NULL, enabled INTEGER NOT NULL, PRIMARY KEY(uid,permission))""")
    db.run("CREATE TABLE IF NOT EXISTS activity_baseline(id INTEGER PRIMARY KEY,last_event INTEGER NOT NULL)")
    db.run("INSERT INTO activity_baseline SELECT 1,COALESCE(MAX(id),0) FROM events WHERE TRUE ON CONFLICT DO NOTHING")
    db.run(f"""CREATE TABLE IF NOT EXISTS activity(id {ident}, uid INTEGER REFERENCES users,
        stamp BIGINT NOT NULL, route TEXT NOT NULL, action TEXT NOT NULL)""")

def overrides(db, uid):
    return {row["permission"]: row["enabled"] for row in db.rows(
        "SELECT permission,enabled FROM user_permissions WHERE uid=?", uid)}

def workbook(series):
    from openpyxl import Workbook
    book = Workbook()
    for index, (title, rows) in enumerate(series):
        sheet = book.active if index == 0 else book.create_sheet()
        sheet.title = title[:31]
        sheet.append(("Indicador", "Cantidad"))
        for label, count in rows:
            sheet.append((label, count))
            sheet.cell(sheet.max_row, 1).data_type = "s"
        sheet.freeze_panes = "A2"
        sheet.column_dimensions["A"].width = 44
        sheet.column_dimensions["B"].width = 14
    output = io.BytesIO()
    book.save(output)
    return output.getvalue()

def slack_configured():
    return bool(os.getenv("SLACK_BOT_TOKEN") and
                re.fullmatch(r"[CG][A-Z0-9]+", os.getenv("SLACK_CHANNEL_ID", "")))

def slack_call(method, params):
    url = "https://slack.com/api/" + method
    payload = urlencode(params)
    request = Request(url + "?" + payload if method == "conversations.history" else url,
                      None if method == "conversations.history" else payload.encode(),
                      {"Authorization": "Bearer " + os.environ["SLACK_BOT_TOKEN"]})
    try:
        with urlopen(request, timeout=7) as response:
            result = json.load(response)
        if result.get("ok"):
            return result
    except (URLError, TimeoutError, ValueError):
        pass
    return None
