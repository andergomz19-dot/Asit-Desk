"""Idempotent demo dataset seeder for testing environments.

Activated ONLY when environment variable ``ASIT_SEED_DEMO=1`` is set.
Safe for both PostgreSQL and SQLite; never duplicates existing records.
"""

from __future__ import annotations

import hashlib
import secrets
import struct
import time
import unicodedata
import zlib


DEMO_PASSWORD_PLAIN = "PruebasAsit2026!"

DEMO_AREAS = [
    ("Operaciones", "#eb2438"),
    ("Redes Farmacia", "#aed3ea"),
    ("Redes Lista de Precios", "#9124eb"),
    ("Redes Personas Físicas", "#37904d"),
    ("Redes Personas Morales", "#eb6924"),
    ("Sistemas", "#e90c0c"),
]

DEMO_PROJECTS = [
    ("BANCO BIENESTAR", "Soporte y operaciones Banco del Bienestar"),
    ("BANCOMEXT", "Atención de incidencias y redes BANCOMEXT"),
    ("BANRURAL", "Gestión de solicitudes y convenios BANRURAL"),
    ("CNBV", "Mesa de ayuda y seguimiento CNBV"),
    ("LYF INDEP", "Soporte operativo Luz y Fuerza / INDEP"),
    ("NAFIN", "Atención a proveedores y redes NAFIN"),
    ("PEMEX", "Operaciones de red médica y farmacias PEMEX"),
    ("SOLICITUDES INTERNAS", "Requerimientos internos ASIT"),
]

DEMO_USERS = [
    ("ADMN900101PR1", "Admin Pruebas", "Sistemas", "Administrador"),
    ("SUPV910202PR2", "Laura Méndez", "Operaciones", "Supervisor"),
    ("SUPV920303PR3", "Carlos Ramírez", "Redes Farmacia", "Supervisor"),
    ("AGNT930404PR1", "Valeria Gómez", "Redes Farmacia", "Agente"),
    ("AGNT940505PR2", "Diego Morales", "Operaciones", "Agente"),
    ("AGNT950606PR3", "Sofía Herrera", "Redes Lista de Precios", "Agente"),
    ("AGNT960707PR4", "Andrés Castillo", "Redes Personas Físicas", "Agente"),
    ("AGNT970808PR5", "Mariana Ruiz", "Redes Personas Morales", "Agente"),
    ("AGNT980909PR6", "Jorge Navarro", "Sistemas", "Agente"),
    ("AGNT991010PR7", "Deivy Arturo Amador Azpeytia", "Sistemas", "Agente"),
    ("USUA940505PR1", "Fernando Ortega", "Operaciones", "Usuario"),
    ("USUA950606PR2", "Patricia Vega", "Redes Farmacia", "Usuario"),
    ("USUA960707PR3", "Ricardo Luna", "Sistemas", "Usuario"),
]

SHOWCASE_TITLE = (
    "[DEMO] Alta en red de farmacias + actualización de lista de precios "
    "(con capturas, historial y adjuntos)"
)

SAMPLE_TICKETS = [
    ("PEMEX", "Error al cargar layout de precios Q4 en portal", "Redes Lista de Precios", "Incidencia", "Alta", "En atención"),
    ("BANCO BIENESTAR", "Solicitud de alta de proveedor persona moral", "Redes Personas Morales", "Solicitud", "Media", "Nueva"),
    ("NAFIN", "Actualización de cuenta CLABE para reembolsos", "Operaciones", "Solicitud", "Alta", "En espera"),
    ("CNBV", "Validación de credenciales de acceso al portal web", "Sistemas", "Incidencia", "Crítica", "En atención"),
    ("BANCOMEXT", "Revisión de tabulador médico zona norte", "Redes Personas Físicas", "Solicitud", "Media", "Nueva"),
    ("BANRURAL", "Cambio de domicilio fiscal en expediente de farmacia", "Redes Farmacia", "Solicitud", "Baja", "Resuelta"),
    ("LYF INDEP", "Conciliación de folios pendientes de autorización", "Operaciones", "Incidencia", "Alta", "En atención"),
    ("SOLICITUDES INTERNAS", "Configuración de plantilla de respuesta para SLA", "Sistemas", "Solicitud", "Baja", "Cerrada"),
    ("PEMEX", "Desfase en catálogo de medicamentos controlados", "Redes Farmacia", "Incidencia", "Crítica", "En atención"),
    ("NAFIN", "Alta de especialista en red médica metropolitana", "Redes Personas Físicas", "Solicitud", "Media", "Resuelta"),
    ("BANCO BIENESTAR", "Rechazo de archivo XML en facturación electrónica", "Operaciones", "Incidencia", "Alta", "Nueva"),
    ("CNBV", "Actualización de lista de precios convenio 2026", "Redes Lista de Precios", "Solicitud", "Media", "En espera"),
    ("BANCOMEXT", "Bloqueo de usuario tras cambio de contraseña", "Sistemas", "Incidencia", "Media", "Cerrada"),
    ("LYF INDEP", "Incorporación de clínica de diagnóstico al directorio", "Redes Personas Morales", "Solicitud", "Alta", "En atención"),
    ("PEMEX", "Reporte mensual de tiempos de atención por sucursal", "Operaciones", "Solicitud", "Baja", "Resuelta"),
    ("BANRURAL", "Corrección de razón social en convenio vigente", "Redes Personas Morales", "Solicitud", "Media", "Nueva"),
    ("NAFIN", "Error 500 al descargar acuse en formato PDF", "Sistemas", "Incidencia", "Alta", "En atención"),
    ("BANCO BIENESTAR", "Solicitud de ampliación de horario en farmacia afiliada", "Redes Farmacia", "Solicitud", "Baja", "Cerrada"),
    ("CNBV", "Ajuste de descuento en lista de precios institucional", "Redes Lista de Precios", "Solicitud", "Alta", "Nueva"),
    ("SOLICITUDES INTERNAS", "Depuración de accesos inactivos en mesa de ayuda", "Sistemas", "Solicitud", "Media", "Resuelta"),
    ("PEMEX", "Seguimiento a folio escalado de autorización médica", "Operaciones", "Incidencia", "Crítica", "En espera"),
    ("BANCOMEXT", "Verificación de cédula profesional de médico especialista", "Redes Personas Físicas", "Solicitud", "Media", "En atención"),
    ("LYF INDEP", "Carga masiva de sucursales nuevas en red farmacia", "Redes Farmacia", "Solicitud", "Alta", "Nueva"),
    ("BANRURAL", "Duda sobre vigencia de tarifas 2026", "Redes Lista de Precios", "Solicitud", "Baja", "Cerrada"),
]


def _normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", (text or "").strip().lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _password_hash(password: str) -> str:
    salt = secrets.token_hex(16)
    key = hashlib.scrypt(
        password.encode(),
        salt=salt.encode(),
        n=2**15,
        r=8,
        p=1,
        maxmem=64 * 1024**2,
    )
    return salt + ":" + key.hex()


def _insert_returning_id(db, pg: bool, sql: str, *args) -> int:
    if pg:
        return int(db.one(sql + " RETURNING id", *args)["id"])
    return int(db.run(sql, *args).lastrowid)


def _make_png(width: int, height: int, bg_rgb: tuple[int, int, int], bar_rgb: tuple[int, int, int]) -> bytes:
    """Generate a tiny valid PNG image using only stdlib (zlib + struct)."""
    rows = []
    bar_h = max(4, height // 5)
    for y in range(height):
        rgb = bar_rgb if y < bar_h else bg_rgb
        row = b"\x00" + bytes(rgb) * width
        rows.append(row)
    raw = b"".join(rows)

    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack("!I", len(data)) + tag + data + struct.pack("!I", crc)

    ihdr = struct.pack("!IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw, 6))
        + chunk(b"IEND", b"")
    )


def apply_once(db, pg: bool, flag: str) -> dict | None:
    """Seed realistic demo departments, projects, users, and tickets when flag == '1'."""
    if (flag or "").strip() != "1":
        return None

    now = int(time.time())
    counts = {"areas": 0, "projects": 0, "users": 0, "tickets": 0, "showcase": 0}

    # 1. Ensure the 6 core areas exist with exact colors
    dept_ids: dict[str, int] = {}
    for name, color in DEMO_AREAS:
        norm = _normalize(name)
        row = db.one("SELECT id FROM iam_departments WHERE normalized=?", norm)
        if row:
            dept_ids[name] = int(row["id"])
            db.run("UPDATE iam_departments SET name=?, color=?, deleted=0 WHERE id=?", name, color, dept_ids[name])
        else:
            dept_ids[name] = _insert_returning_id(
                db,
                pg,
                "INSERT INTO iam_departments(name,normalized,color,deleted) VALUES(?,?,?,0)",
                name,
                norm,
                color,
            )
            counts["areas"] += 1

    # 2. Ensure demo users exist
    admin_row = db.one("SELECT id FROM users ORDER BY id ASC LIMIT 1")
    owner_id = int(admin_row["id"]) if admin_row else None
    pwd_hash = _password_hash(DEMO_PASSWORD_PLAIN)

    user_ids: dict[str, int] = {}
    area_agents: dict[str, int] = {}
    for rfc, name, dept, role in DEMO_USERS:
        row = db.one("SELECT id FROM users WHERE rfc=?", rfc)
        if row:
            uid = int(row["id"])
        else:
            uid = _insert_returning_id(
                db,
                pg,
                "INSERT INTO users(rfc,name,department,role,password,first_login) VALUES(?,?,?,?,?,0)",
                rfc,
                name,
                dept,
                role,
                pwd_hash,
            )
            if dept in dept_ids:
                try:
                    db.run("UPDATE users SET department_id=? WHERE id=?", dept_ids[dept], uid)
                except Exception:
                    pass
            counts["users"] += 1
        user_ids[rfc] = uid
        if role == "Agente":
            area_agents[dept] = uid
        if owner_id is None:
            owner_id = uid

    # 3. Ensure 8 client projects exist and add all demo users as members
    project_ids: dict[str, int] = {}
    for pname, pdesc in DEMO_PROJECTS:
        row = db.one("SELECT id FROM projects WHERE name=?", pname)
        if row:
            pid = int(row["id"])
        else:
            pid = _insert_returning_id(
                db,
                pg,
                "INSERT INTO projects(name,description,owner) VALUES(?,?,?)",
                pname,
                pdesc,
                owner_id,
            )
            counts["projects"] += 1
        project_ids[pname] = pid
        for uid in set([owner_id, *user_ids.values()]):
            db.run("INSERT INTO members(project,uid) VALUES(?,?) ON CONFLICT DO NOTHING", pid, uid)

    # 4. Seed sample tickets (only if fewer than 15 issues exist)
    existing_issues = int(db.one("SELECT COUNT(*) AS n FROM issues")["n"])
    if existing_issues < 15:
        reporters = [user_ids["USUA940505PR1"], user_ids["USUA950606PR2"], user_ids["USUA960707PR3"]]
        for idx, (proj_name, title, area, kind, prio, state) in enumerate(SAMPLE_TICKETS):
            pid = project_ids[proj_name]
            rep = reporters[idx % len(reporters)]
            asg = None if state == "Nueva" else area_agents.get(area, owner_id)
            ts = now - (idx + 1) * 7200
            impact = (
                f"Solicitud de prueba correspondiente a {proj_name} ({area}).\n\n"
                f"Detalle: {title}. Se requiere seguimiento y confirmación por parte del área asignada."
            )
            iid = _insert_returning_id(
                db,
                pg,
                "INSERT INTO issues(project,title,impact,priority,state,reporter,assignee,updated) VALUES(?,?,?,?,?,?,?,?)",
                pid,
                title,
                impact,
                prio,
                state,
                rep,
                asg,
                ts,
            )
            db.run("INSERT INTO issue_class(issue,kind,area) VALUES(?,?,?) ON CONFLICT DO NOTHING", iid, kind, area)
            db.run(
                "INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?)",
                iid,
                rep,
                "Incidencia registrada.",
                ts - 600,
            )
            if state != "Nueva" and asg:
                db.run(
                    "INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?)",
                    iid,
                    asg,
                    "Recibido, estamos revisando la información para dar respuesta a la brevedad.",
                    ts,
                )
            counts["tickets"] += 1

    # 4b. Ensure a demo ticket assigned to a long responsible name exists for layout testing
    long_name_title = "Validación de accesos y permisos en mesa de servicio"
    if not db.one("SELECT id FROM issues WHERE title=?", long_name_title):
        deivy_id = user_ids.get("AGNT991010PR7")
        pid = project_ids.get("SOLICITUDES INTERNAS") or next(iter(project_ids.values()))
        rep = reporters[0]
        iid = _insert_returning_id(
            db,
            pg,
            "INSERT INTO issues(project,title,impact,priority,state,reporter,assignee,updated) VALUES(?,?,?,?,?,?,?,?)",
            pid,
            long_name_title,
            "Ticket de prueba para validar la visualización de responsables con nombre largo en la bandeja.",
            "Media",
            "En atención",
            rep,
            deivy_id,
            now - 120,
        )
        db.run("INSERT INTO issue_class(issue,kind,area) VALUES(?,?,?) ON CONFLICT DO NOTHING", iid, "Solicitud", "Sistemas")
        db.run("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?)", iid, rep, "Incidencia registrada.", now - 600)
        if deivy_id:
            db.run("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?)", iid, deivy_id, "En revisión por el área de Sistemas.", now - 120)
        counts["tickets"] += 1

    # 5. Seed the showcase ticket with inline screenshot, horizontal signature images,
    #    real email attachments, and 4 history events (with per-person attachments)
    showcase = db.one("SELECT id FROM issues WHERE title=?", SHOWCASE_TITLE)
    if not showcase:
        pid = project_ids["PEMEX"]
        rep = user_ids["USUA940505PR1"]
        agente = user_ids["AGNT930404PR1"]
        supv = user_ids["SUPV920303PR3"]
        t0 = now - 3600 * 6
        impact = (
            "Buen día equipo,\n\n"
            "Solicitamos su apoyo para dar de alta las 3 nuevas sucursales en la red de farmacias "
            "y actualizar la lista de precios vigente. Al intentar cargar el archivo en el portal "
            "nos muestra la siguiente pantalla de error:\n\n"
            "[cid:captura-error-portal.png]\n\n"
            "Adjunto la solicitud firmada en PDF y el layout de precios en Excel.\n\n"
            "Quedo atento, muchas gracias.\n"
            "Fernando Ortega · Coordinación Comercial\n"
            "[cid:firma-logo.png] [cid:firma-certificado.png]"
        )
        iid = _insert_returning_id(
            db,
            pg,
            "INSERT INTO issues(project,title,impact,priority,state,reporter,assignee,updated) VALUES(?,?,?,?,?,?,?,?)",
            pid,
            SHOWCASE_TITLE,
            impact,
            "Alta",
            "En atención",
            rep,
            agente,
            now - 900,
        )
        db.run(
            "INSERT INTO issue_class(issue,kind,area) VALUES(?,?,?) ON CONFLICT DO NOTHING",
            iid,
            "Solicitud",
            "Redes Farmacia",
        )
        tag = f"DEMO-TAG-{iid}"
        db.run(
            "INSERT INTO mail_threads(issue,address,tag) VALUES(?,?,?) ON CONFLICT DO NOTHING",
            iid,
            "fernando.ortega@benavides.mx",
            tag,
        )
        db.run(
            "INSERT INTO mail_requester_names(issue,name) VALUES(?,?) ON CONFLICT DO NOTHING",
            iid,
            "Fernando Ortega",
        )

        # Inline images (marked in mail_inline_images so they do NOT appear in Archivos adjuntos)
        inline_specs = [
            ("captura-error-portal.png", _make_png(420, 210, (241, 245, 249), (15, 23, 42))),
            ("firma-logo.png", _make_png(140, 44, (238, 242, 255), (79, 70, 229))),
            ("firma-certificado.png", _make_png(120, 44, (236, 253, 245), (16, 185, 129))),
        ]
        for fname, content in inline_specs:
            fid = _insert_returning_id(
                db, pg, "INSERT INTO issue_files(issue,filename,content) VALUES(?,?,?)", iid, fname, content
            )
            db.run("INSERT INTO mail_inline_images(file) VALUES(?) ON CONFLICT DO NOTHING", fid)

        # Real initial email attachments (shown in foldable Archivos adjuntos)
        init_files = [
            ("Solicitud_Alta_Farmacia_2026.pdf", b"%PDF-1.4\n% Documento de prueba ASIT DESK\n%%EOF\n"),
            ("Lista_Precios_Sucursales.xlsx", b"PK\x03\x04Demo Excel ASIT DESK\n"),
        ]
        for fname, content in init_files:
            _insert_returning_id(
                db, pg, "INSERT INTO issue_files(issue,filename,content) VALUES(?,?,?)", iid, fname, content
            )

        # Event 1: system registration (no attachments)
        _insert_returning_id(
            db, pg, "INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?)", iid, rep, "Incidencia registrada.", t0
        )

        # Event 2: Agent reply WITH 1 attachment
        ev2 = _insert_returning_id(
            db,
            pg,
            "INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?)",
            iid,
            agente,
            "Hola Fernando, ya recibimos los documentos y revisamos la captura. "
            "Te comparto el checklist de validación para confirmar los códigos postales de las 3 sucursales.",
            t0 + 3600,
        )
        f_ev2 = _insert_returning_id(
            db,
            pg,
            "INSERT INTO issue_files(issue,filename,content) VALUES(?,?,?)",
            iid,
            "Checklist_Validacion_Red.pdf",
            b"%PDF-1.4\n% Checklist validacion\n%%EOF\n",
        )
        db.run("INSERT INTO event_files(event,file) VALUES(?,?) ON CONFLICT DO NOTHING", ev2, f_ev2)

        # Event 3: Requester reply WITHOUT attachments
        _insert_returning_id(
            db,
            pg,
            "INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?)",
            iid,
            rep,
            "De: Fernando Ortega <fernando.ortega@benavides.mx>\n\n"
            "Perfecto Valeria, confirmo que los códigos postales son correctos (06600, 03100 y 11560). "
            "No es necesario adjuntar nada adicional de nuestra parte.",
            t0 + 7200,
        )

        # Event 4: Supervisor update WITH 2 attachments
        ev4 = _insert_returning_id(
            db,
            pg,
            "INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?)",
            iid,
            supv,
            "Autorizado el alta en red y cargada la lista de precios en ambiente de validación. "
            "Adjunto acuse de autorización y evidencia de pantalla.",
            now - 900,
        )
        f_ev4a = _insert_returning_id(
            db,
            pg,
            "INSERT INTO issue_files(issue,filename,content) VALUES(?,?,?)",
            iid,
            "Acuse_Autorizacion.pdf",
            b"%PDF-1.4\n% Acuse autorizacion\n%%EOF\n",
        )
        f_ev4b = _insert_returning_id(
            db,
            pg,
            "INSERT INTO issue_files(issue,filename,content) VALUES(?,?,?)",
            iid,
            "Evidencia_Pantalla.png",
            _make_png(320, 160, (240, 253, 244), (22, 163, 74)),
        )
        db.run("INSERT INTO event_files(event,file) VALUES(?,?) ON CONFLICT DO NOTHING", ev4, f_ev4a)
        db.run("INSERT INTO event_files(event,file) VALUES(?,?) ON CONFLICT DO NOTHING", ev4, f_ev4b)

        counts["showcase"] = iid

    return counts
