"""Chato: permission-aware, read-only assistant for the QA workspace.
Only explicit, screened questions, safe module identifiers and curated procedures
can reach the optional AI provider. No records, identity, DOM or credentials.
"""
import os
import re
import help_center

MODULES=(
    ("inicio","Inicio","/",None,("acceso",)),
    ("incidencias","Incidencias","/incidencias","tickets",("bandeja","registro","asignacion","seguimiento","cierre","sla")),
    ("tareas","Tareas","/?tab=tareas","tasks",("tareas",)),
    ("reportes","Reportes BI","/reportes","reports",("reportes",)),
    ("academy","ASIT Academy","/manuales","academy",("academy",)),
    ("plantillas","Plantillas","/plantillas","templates",("seguimiento","configuracion")),
    ("notificaciones","Notificaciones","/notificaciones","notifications",("notificaciones",)),
    ("configuracion","Configuración","/configuracion-general",None,("configuracion","permisos")),
    ("ayuda","Manual de ayuda","/ayuda","help",("acceso",)),
)
MODES=("guide","draft","plan")
EXTRA=(
    dict(id="tareas",title="Organizar tareas",permission="tasks",keywords="tarea tareas organizar actividad actividades pendientes plan checklist lista seguimiento tablero kanban asignar equipo",
         steps=("Abre Tareas desde el menú disponible. Consulta tus actividades y su estado.",
                "Si tienes permiso para crear, registra una tarea con título breve, descripción y fecha.",
                "Divide el trabajo en pasos verificables y actualiza el estado cuando corresponda.",
                "Solo con permisos de equipo puedes consultar o asignar tareas de otras personas.")),
    dict(id="notificaciones",title="Consultar avisos",permission="notifications",keywords="notificacion notificaciones aviso avisos campana pendientes",
         steps=("Abre la campana o la sección de Notificaciones. Consulta los avisos permitidos.",
                "Revisa el origen del aviso antes de actuar. Marca como leído cuando corresponda.")),
    dict(id="chato",title="Trabajar con Chato",permission="help",keywords="chato asistente ayuda ia inteligencia artificial redactar borrador respuesta plan organizar pasos",
         steps=("Elige el módulo y el tipo de ayuda en el avatar de Chato.",
                "Usa preguntas generales y ejemplos ficticios, nunca nombres, folios reales, datos médicos o credenciales.",
                "Revisa las respuestas y los borradores. Chato no ejecuta ni modifica registros.",
                "Si la IA no está disponible, sigue las instrucciones y plantillas locales.")),
)
FOLIO=re.compile(r"(?i)\b(?:PEXINS|GENINS|INCSOP|INC|TT)[\s#-]*\d{2,}\b")
def enabled():
    return os.environ.get("ASIT_CHATO_ENABLED","").strip()=="1"

def modules(flags):
    return [dict(id=k,label=label,url=url) for k,label,url,perm,_ in MODULES if perm is None or flags.get(perm,False)]

def current_module(path,tab,flags):
    if path=="/":
        key="tareas" if tab=="tareas" else "inicio"
    else:
        key={"incidencias":"incidencias","reportes":"reportes","manuales":"academy","plantillas":"plantillas","notificaciones":"notificaciones","ayuda":"ayuda"}.get(path.split("/")[1],"configuracion")
    return key if key in {m["id"] for m in modules(flags)} else "inicio"

def articles(flags):
    base=[a for a in help_center.visible(flags) if a["id"]!="chat"]
    return base+[a for a in EXTRA if flags.get(a["permission"],False)]

def validate(form,flags,notice):
    if set(form)-{"question","csrf","module","intent","history"}:
        raise notice("Consulta de Chato inválida.")
    module=form.get("module","inicio")
    mode=form.get("intent","guide")
    if not isinstance(module,str) or module not in {m["id"] for m in modules(flags)}:
        raise notice("No tienes acceso a ese módulo.",403)
    if not isinstance(mode,str) or mode not in MODES:
        raise notice("Tipo de ayuda inválido.")
    if mode=="draft" and not (flags.get("respond") or flags.get("draft") or flags.get("templates") or flags.get("tasks")):
        raise notice("No tienes permiso para esta ayuda de redacción.",403)
    history=form.get("history",[])
    if not isinstance(history,list) or len(history)>2:
        raise notice("Historial de consulta inválido.")
    def screen(q):
        q=help_center.validate(q,notice)
        if FOLIO.search(q):
            raise notice("Usa ejemplos ficticios, sin folios reales.")
        return q
    return dict(question=screen(form.get("question")),module=module,intent=mode,history=[screen(q) for q in history])

def reply(query,flags,use_ai):
    available=articles(flags)
    module=query["module"]
    focus=next(row[4] for row in MODULES if row[0]==module)
    focused=[a for a in available if a["id"] in focus]
    matched=help_center.matches(" ".join(query["history"]+[query["question"]]),available)
    selected=list({a["id"]:a for a in (matched+focused)}.values())[:5]
    sources=[dict(id=a["id"],title=a["title"]) for a in selected]
    # The link comes from the server allowlist; the model never creates routes.
    links=[m for m in modules(flags) if m["id"]==module and module!="inicio"]
    answer=help_center.provider(query["question"],selected,flags,chato_context=dict(module=module,intent=query["intent"],history=query["history"])) if use_ai else None
    if answer:
        return dict(answer=answer,mode="ia",sources=sources,links=links)
    if query["intent"]=="draft":
        answer=("Borrador general para adaptar y revisar antes de enviar:\n\n"
                "Buen día. Estamos revisando la solicitud y verificando la información necesaria. "
                "Compartiremos una actualización cuando contemos con el resultado de la revisión. "
                "Gracias por tu paciencia.\n\n"
                "No afirmes que una acción se realizó hasta verificarlo. Usa únicamente información autorizada.")
    elif query["intent"]=="plan":
        answer=("Plan de trabajo sugerido:\n1. Define qué necesitas resolver.\n2. Revisa la información y los permisos disponibles.\n"
                "3. Divide el trabajo en pasos y prioriza los pendientes.\n4. Registra avances en el módulo autorizado.\n"
                "5. Verifica el resultado antes de finalizar.")
    elif selected:
        a=selected[0]
        answer=a["title"]+"\n\n"+"\n".join(str(i)+". "+step for i,step in enumerate(a["steps"],1))
    else:
        answer="No encontré un procedimiento autorizado para esa consulta. Elige un módulo o consulta al administrador."
    return dict(answer=answer,mode="manual",sources=sources,links=links)

def context(path,tab,flags):
    return dict(module=current_module(path,tab,flags),modules=modules(flags),
                ai=bool(flags.get("help_ai") and help_center.configured()),
                draft=bool(flags.get("respond") or flags.get("draft") or flags.get("templates") or flags.get("tasks")))
