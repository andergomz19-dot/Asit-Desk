"""Single catalogue of feature permissions and dependency rules.
Administrative/security controls remain reserved to the protected administrator.
"""
GROUPS = {
    "Incidencias": {
        "tickets":"Consultar bandeja, detalle e historial",
        "create":"Crear incidencias",
        "manage":"Gestionar incidencias y notas internas",
        "assign":"Asignar o reasignar responsables",
        "reassign_department":"Reasignar incidencias propias del departamento a otra área",
        "receive_assignment":"Recibir incidencias como responsable (manual y automático)",
        "cross_area":"Gestionar incidencias en departamentos expresamente autorizados",
        "initial_classify":"Clasificar y canalizar inicialmente solicitudes pendientes",
        "classify":"Cambiar área y clasificación",
        "priority":"Cambiar prioridad",
        "state":"Cambiar estado operativo",
        "resolve":"Resolver incidencias",
        "close":"Cerrar incidencias",
        "reopen":"Reabrir incidencias",
        "respond":"Enviar respuestas y comentarios",
        "attach":"Adjuntar archivos a incidencias",
        "download":"Abrir y descargar adjuntos",
        "draft":"Guardar y recuperar borradores",
        "ticket_chat":"Chat de la incidencia",
        "templates":"Usar y personalizar plantillas de respuesta",
    },
    "Inicio y organización": {
        "dashboard":"Consultar panel de actividades",
        "scheduler":"Consultar programador",
        "availability":"Consultar disponibilidad de usuarios",
        "tasks":"Mostrar sección Tareas",
        "reminders":"Mostrar sección Recordatorios",
        "announcements":"Mostrar sección Anuncios",
        "projects":"Consultar proyectos y clientes",
    },
    "Comunicación": {
        "slack":"Usar el chat interno",
        "notifications":"Consultar notificaciones y avisos",
    },
    "Reportes y aprendizaje": {
        "reports":"Consultar reportes y BI",
        "export":"Exportar reportes a Excel",
        "audit":"Consultar actividad de todos los usuarios",
        "academy":"Consultar ASIT Academy / Soluciones",
        "academy_download":"Descargar materiales de aprendizaje",
        "academy_progress":"Registrar avance de aprendizaje",
    },
    "Centro de ayuda": {
        "help":"Consultar centro de ayuda y manual operativo",
        "help_ai":"Preguntar al asistente de ayuda con IA",
    },
    "Preferencias y accesos": {
        "profile":"Editar foto y avatar propios",
        "callmed":"Mostrar acceso externo a Callmed",
    },
}
GROUPS["Inicio y organización"].pop("tasks")
GROUPS["Inicio y organización"].pop("projects")
GROUPS["Tareas personales y de equipo"]={"tasks":"Consultar organizador personal","tasks_create":"Crear tareas propias","tasks_edit":"Editar y mover tareas propias","tasks_delete":"Eliminar tareas propias","tasks_team":"Consultar tareas de agentes del departamento","tasks_assign":"Asignar tareas al equipo","tasks_manage_team":"Gestionar tareas del equipo","tasks_global":"Gestionar tareas de todos los departamentos"}
combined=GROUPS.pop("Reportes y aprendizaje")
GROUPS["Reportes BI"]={k:combined[k] for k in ("reports","export","audit")}
GROUPS["Reportes BI"]["export"]="Exportar PDF y Excel"
GROUPS["ASIT Academy"]={k:combined[k] for k in ("academy","academy_download","academy_progress")}
GROUPS["Clientes y proyectos"]={"projects":"Consultar proyectos y clientes"}
PERMISSIONS={k:v for group in GROUPS.values() for k,v in group.items()}
# Frozen existing permissions; never expand when adding a module.
LEGACY_DEFAULT_KEYS=frozenset(["tickets","create","manage","assign","receive_assignment","cross_area","initial_classify","classify","priority","state","resolve","close","reopen","respond","attach","download","draft","ticket_chat","templates","dashboard","scheduler","availability","tasks","reminders","announcements","projects","slack","notifications","reports","export","audit","academy","academy_download","academy_progress","help","help_ai","profile","callmed","tareas"])
ADMIN_OPERATIONS={
    'admin_users':'Administrar usuarios y equipos (sin control de permisos ni cuentas privilegiadas)',
    'admin_global':'Consultar y gestionar incidencias de todas las áreas y clientes',
    'admin_catalogs':'Administrar clasificaciones y catálogos de cierre',
    'admin_mail':'Administrar buzones e integración de correo',
    'admin_projects':'Administrar proyectos y miembros',
    'admin_academy':'Administrar manuales y capacitación',
    'admin_security':'Consultar auditoría de seguridad',
    'admin_bulk':'Gestionar incidencias masivamente',
    'admin_delete':'Eliminar incidencias',
    'admin_status':'Modificar estatus desde la bandeja',
    'admin_bulk_status':'Modificar estatus de bandeja masivo',
    'admin_bulk_classify':'Modificar clasificación de bandeja masivo',
    'admin_import':'Importar incidencias de Zoho',
}
GROUPS["Administración IAM y seguridad"]={k:ADMIN_OPERATIONS[k] for k in ("admin_users","admin_security")}
GROUPS["Configuración operativa"]={k:ADMIN_OPERATIONS[k] for k in ("admin_catalogs","admin_mail")}
GROUPS["Clientes y proyectos"]["admin_projects"]=ADMIN_OPERATIONS["admin_projects"]
GROUPS["ASIT Academy"]["admin_academy"]=ADMIN_OPERATIONS["admin_academy"]
GROUPS["Incidencias"].update({k:ADMIN_OPERATIONS[k] for k in ("admin_global","admin_bulk","admin_delete","admin_status","admin_bulk_status","admin_import")})
PERMISSIONS.update(ADMIN_OPERATIONS)
MODULE_ROUTES={}

def register_module(key,label,routes):
    """Register an authenticated module, denied by default to ordinary roles."""
    if not key or key in PERMISSIONS or not routes or any(not p.startswith("/") or p=="/" for p in routes):
        raise ValueError("Invalid or duplicate module permission")
    GROUPS.setdefault("Módulos adicionales",{})[key]=label
    PERMISSIONS[key]=label
    MODULE_ROUTES[key]=tuple(routes)

def check_module(flags,path,notice):
    for key,paths in MODULE_ROUTES.items():
        if any(path==prefix or path.startswith(prefix+"/") for prefix in paths):require(flags,key,notice)
LEGACY=frozenset(("create","manage","reports","audit","slack"))
PARENTS={
    "tasks_create":("tasks",),"tasks_edit":("tasks",),"tasks_delete":("tasks",),"tasks_team":("tasks",),"tasks_assign":("tasks_team","tasks_create"),"tasks_manage_team":("tasks_team","tasks_edit"),"tasks_global":("tasks_team",),
    "admin_bulk":("admin_global","manage"),"admin_delete":("admin_global","manage"),
    "admin_status":("state",),"admin_bulk_status":("state",),"admin_bulk_classify":("classify",),"admin_import":("tickets",),
    "admin_projects":("projects",),"admin_academy":("academy",),
    "help_ai":("help",),
    "create":("tickets",), "manage":("tickets",),
    "assign":("manage",), "receive_assignment":("manage",), "cross_area":("manage",), "initial_classify":("classify",), "classify":("manage",), "priority":("manage",),
    "state":("manage",), "reassign_department":("manage","state"), "respond":("tickets",),
    "resolve":("state","respond"),"close":("state","respond"),"reopen":("state",),
    "attach":("tickets",),"download":("tickets",),"draft":("respond",),
    "ticket_chat":("tickets",),"templates":("respond",),
    "dashboard":("tickets",),"scheduler":("tickets",),"availability":("tickets",),
    "export":("reports",),"audit":("reports",),
    "academy_download":("academy",),"academy_progress":("academy",),
}
HOME={"panel":"dashboard","programador":"scheduler","disponibilidad":"availability",
      "tareas":"tasks","recordatorios":"reminders","anuncios":"announcements"}

def defaults(role):
    builtins=("Administrador","Supervisor","Agente","Usuario")
    result={key:key in LEGACY_DEFAULT_KEYS for key in PERMISSIONS if key not in LEGACY}
    result.update(create=role in builtins,manage=role in builtins[:3],reports=role in builtins,
                  audit=role=="Administrador",slack=role in builtins[:3])
    result.update({k:role=="Administrador" for k in ADMIN_OPERATIONS})
    result["initial_classify"]=role in ("Administrador","Supervisor")
    result["reassign_department"]=role in ("Administrador","Supervisor","Agente")
    result.update(tasks_create=role in builtins,tasks_edit=role in builtins,tasks_delete=role in builtins,
                  tasks_team=role in ("Administrador","Supervisor"),tasks_assign=role in ("Administrador","Supervisor"),tasks_manage_team=role in ("Administrador","Supervisor"),tasks_global=role=="Administrador")
    return result

def effective(flags):
    result={key:bool(flags.get(key,False)) for key in PERMISSIONS}
    for _ in range(len(PARENTS)):
        for key,parents in PARENTS.items():
            result[key]=result[key] and all(result[parent] for parent in parents)
    return result

def require(flags,key,notice):
    if not flags.get(key,False):
        raise notice("No tienes permiso para: "+PERMISSIONS[key]+".",403)

def transition(flags,old,new,notice):
    if old==new:
        return
    require(flags,"state",notice)
    if new=="Resuelta":
        require(flags,"resolve",notice)
    elif new=="Cerrada":
        require(flags,"close",notice)
    elif old in ("Resuelta","Cerrada"):
        require(flags,"reopen",notice)

def state_options(flags,old,states):
    if not flags.get("state"):
        return [old]
    if old in ("Resuelta","Cerrada") and not flags.get("reopen"):
        states=[s for s in states if s in ("Resuelta","Cerrada")]
    return [s for s in states if s==old or (s!="Resuelta" or flags.get("resolve")) and (s!="Cerrada" or flags.get("close"))]

def route(flags,path,method,notice):
    def under(root):
        return path==root or path.startswith(root+"/")
    if under("/incidencias") or path=="/api/incidencias/presencia-areas":
        require(flags,"tickets",notice)
    if under("/reportes") or under("/api/reportes"):
        require(flags,"reports",notice)
        if path in ("/reportes/excel","/reportes/exportar-excel-bi"):
            require(flags,"export",notice)
    if under("/ayuda") or under("/api/ayuda"):
        require(flags,"help",notice)
    if under("/manuales") or under("/api/academia"):
        require(flags,"academy",notice)
        if path.endswith("/descargar"):require(flags,"academy_download",notice)
        if path.endswith("/progreso"):require(flags,"academy_progress",notice)
    if under("/proyectos"):require(flags,"projects",notice)
    if under("/notificaciones"):require(flags,"notifications",notice)
    if under("/chat-interno") or path=="/slack":require(flags,"slack",notice)
    if path=="/perfil":require(flags,"profile",notice)
    if under("/plantillas"):require(flags,"templates",notice)
    if path.startswith("/incidencias/") and "/archivos/" in path:require(flags,"download",notice)
    if path.startswith("/incidencias/") and path.endswith("/chat"):require(flags,"ticket_chat",notice)
