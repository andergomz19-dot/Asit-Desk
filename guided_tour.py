"""Versioned, per-account onboarding state. No permissions or business records are modified."""
import hashlib
import chato

VERSION=1

def install(db):
    db.run("""CREATE TABLE IF NOT EXISTS guided_tour_state(
        uid INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
        completed INTEGER NOT NULL DEFAULT 0,
        deferred_session TEXT NOT NULL DEFAULT '')""")

def marker(csrf):
    return hashlib.sha256(("asit-tour-session:"+csrf).encode()).hexdigest()

def steps(flags,role,root):
    rows=[]
    def add(key,url,selector,title,description):
        rows.append(dict(key=key,url=url,selector=selector,title=title,description=description))
    add("navigation","/",".module-menu-main","Tu espacio de trabajo","Usa la barra lateral para cambiar de módulo. Los accesos visibles dependen de tu perfil.")
    for permission,tab,title,description in (
        ("dashboard","panel","Inicio","Consulta el resumen de la operación y los indicadores disponibles."),
        ("scheduler","programador","Agenda","Consulta los compromisos y actividades programadas."),
        ("availability","disponibilidad","Disponibilidad","Consulta la disponibilidad de los integrantes autorizados."),
        ("tasks","tareas","Tareas","Organiza tus actividades; si supervisas un equipo, consulta las tareas que tengas autorizadas.")):
        if flags.get(permission):add(tab,"/?tab="+tab,"[data-tab-target='"+tab+"']",title,description)
    if flags.get("tickets"):
        add("tickets","/incidencias","#triage","Incidencias","Consulta solicitudes, estados y responsables dentro de tu alcance.")
        add("ticket-filters","/incidencias","#open-filters","Filtrar incidencias","El embudo abre los filtros de cliente, área, responsable y estado.")
        if flags.get("create"):add("new-ticket","/incidencias","a[href='/incidencias/nueva']","Nueva incidencia","Usa el icono de alta para registrar una solicitud. El recorrido no crea registros.")
    if flags.get("notifications"):add("notices","/notificaciones",".nt-feed","Notificaciones","Consulta tus avisos agrupados y distingue los pendientes operativos de los mensajes sin leer.")
    if chato.enabled():
        if flags.get("help"):add("chato","/","#chato-launch","Conoce a Chato","Abre el avatar para resolver dudas, preparar borradores y organizar tu trabajo según tus permisos.")
    elif flags.get("slack"):add("chat","/","[data-floating-toggle]","Chat interno","Abre el chat para comunicarte con tus compañeros sin salir del portal.")
    if flags.get("reports"):
        add("bi","/reportes","#bi","Reportes BI","Analiza el volumen de incidencias, productividad, SLA y desempeño por área.")
        add("bi-controls","/reportes",".bi-hero .ab-actions","Controles del tablero","Actualiza los datos, personaliza el tablero y exporta cuando tu perfil lo permita.")
    if flags.get("academy"):add("academy","/manuales","main .ab-page","ASIT Academy","Consulta los materiales de capacitación y soluciones disponibles.")
    add("settings","/configuracion-general",".uw-orbits","Configuración General","Las burbujas de colores abren las secciones que tu perfil tiene autorizadas.")
    if flags.get("admin_users"):
        add("access","/control-de-acceso","#access-nav-toggle","Control de Acceso","Pulsa el icono de Control de Acceso para desplegar usuarios, grupos, roles y clientes.")
        add("groups","/control-de-acceso?tab=departamentos","[data-catalog-tab='departamentos']","Grupos","Consulta y configura departamentos y equipos de acuerdo con tus permisos.")
        if root or role=="Administrador":add("roles","/control-de-acceso?tab=roles","[data-catalog-tab='roles']","Roles","Consulta los perfiles operativos y sus permisos.")
        if flags.get("projects"):add("clients","/control-de-acceso/clientes",".projects-directory-grid","Clientes","Consulta el directorio de clientes y sus asignaciones.")
        add("priorities","/control-de-acceso?tab=prioridades","[data-catalog-tab='prioridades']","Prioridades y SLA","Consulta la configuración de prioridades y tiempos.")
    elif flags.get("projects"):add("clients","/proyectos",".projects-directory-grid","Clientes","Consulta los clientes a los que tienes acceso.")
    if root or role in ("Administrador","Supervisor"):
        add("classification","/clasificaciones","#cls-groups","Asignación y Clasificación","Selecciona un departamento para consultar sus clasificaciones autorizadas.")
    if root:
        add("functions","/funciones","#fn-modules","Funciones","Abre un módulo para ver sus funciones y configurar permisos de usuarios autorizados.")
        add("functions-filter","/funciones","#fn-filter","Selección de usuarios","Filtra por departamento, cliente, rol o usuario. Los cambios solo se aplican al guardarlos.")
    if flags.get("templates"):add("templates","/plantillas","main","Plantillas","Consulta y utiliza las plantillas disponibles.")
    if flags.get("admin_mail"):add("mail","/outlook","main","Buzones","Administra las conexiones y buzones autorizados.")
    if flags.get("admin_security"):add("security","/seguridad","main","Seguridad","Consulta los registros de seguridad y auditoría.")
    if flags.get("help"):add("help","/ayuda","#help-center","Centro de ayuda","Consulta instrucciones y procedimientos para usar ASIT DESK.")
    add("account","/","#sdesk-profile-trigger","Mi cuenta","Desde tu avatar puedes abrir tu cuenta, cambiar la contraseña o cerrar sesión.")
    add("restart","/","#tour-launch","Repetir recorrido","Puedes iniciar de nuevo esta guía con el icono de recorrido de la barra lateral.")
    return rows

def context(db,uid,csrf,flags,role,root):
    row=db.one("SELECT completed,deferred_session FROM guided_tour_state WHERE uid=?",uid)
    sid=marker(csrf)
    return dict(version=VERSION,session=sid[:20],offer=not row or (row["completed"]<VERSION and row["deferred_session"]!=sid),steps=steps(flags,role,root))

def save(db,uid,csrf,action,notice):
    if action not in ("later","complete"):raise notice("Acción de recorrido inválida.")
    if action=="complete":
        db.run("""INSERT INTO guided_tour_state(uid,completed,deferred_session) VALUES(?,?,'')
            ON CONFLICT(uid) DO UPDATE SET completed=excluded.completed,deferred_session=''""",uid,VERSION)
    else:
        db.run("""INSERT INTO guided_tour_state(uid,completed,deferred_session) VALUES(?,0,?)
            ON CONFLICT(uid) DO UPDATE SET deferred_session=excluded.deferred_session""",uid,marker(csrf))
    return {"ok":True}
