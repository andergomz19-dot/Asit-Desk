"""Render the production templates with fixtures and exercise mobile layouts."""
from pathlib import Path
import sys
import re
from urllib.parse import urlsplit, parse_qs
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from jinja2 import Environment, FileSystemLoader, select_autoescape
from playwright.sync_api import expect, sync_playwright

templates = Environment(loader=FileSystemLoader("templates"), autoescape=select_autoescape())
templates.filters["fecha"] = str
context = dict(
    user=dict(name="Ana Prueba", role="Técnico", id=1),
    permissions=dict(tasks=True,reports=True, slack=True, manage=True,state=True,admin_global=True,admin_catalogs=True,admin_mail=True,admin_projects=True,admin_academy=True,admin_security=True,admin_bulk=True,admin_delete=True,admin_status=True,admin_bulk_status=True,admin_bulk_classify=True,admin_import=True), portal_widgets=True, admin=True,
    all_issues=[dict(id=9, project=7, title="Prueba de calendario", folio="#PEXINS-00009",
                     state="Nueva", priority="Alta", assignee=1, assigned="Ana Prueba", impact="Descripción de prueba\n<etiqueta> Texto literal.",
                     updated=1795450000, kind="Reportes", area="SISTEMAS",
                     client_key="pemex", project_name="Proyecto de prueba")],
    issues=[], states=["Nueva","En atención","En espera","Escalada","Resuelta","Cerrada"],
    priorities=["Baja","Media","Alta","Crítica"], stats=[], schedule_kinds=["Reportes"],
    dashboard_people=[dict(id=1,name="Ana Prueba",active=1)], reopened_count=0,
    projects=[dict(id=7, name="Proyecto de prueba", client_key="pemex",
                   responsible="Ana Prueba", description="Soporte")],
    clients={"pemex": "PEMEX"},
)


triage_fixture={}
bi_preferences={}

def serve(route):
    path = urlsplit(route.request.url).path
    if path=="/tour-test":
        tour=dict(version=1,session="test-mascot",offer=True,steps=[
            dict(key="first",url="/tour-test",selector="#tour-demo-nav",title="Tu espacio",description="Usa el menú para cambiar de módulo."),
            dict(key="last",url="/tour-test",selector="#tour-demo-help",title="Ayuda",description="Consulta los procedimientos disponibles.")])
        markup=templates.get_template("partials/_guided_tour.html").render(tour=tour,csrf="test")
        route.fulfill(body='<!doctype html><html lang="es"><head><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="/static/guided-tour.css"><script defer src="/static/guided-tour.js"></script></head><body><main><button id="tour-launch">Repetir recorrido</button><div id="tour-demo-nav">Menú</div><div id="tour-demo-help">Ayuda</div></main>'+markup+'</body></html>',content_type="text/html")
    elif path=="/api/recorrido":
        route.fulfill(json={"ok":True})
    elif path in ("/reportar","/consultar"):
        data=dict(context,user=None,portal_widgets=False,selected_client="pemex",csrf="test",clients={"pemex":"PEMEX","cnbv":"CNBV","nafin":"Nacional Financiera","bancomext":"Bancomext","banrural":"Banrural","bienestar":"Banco del Bienestar","lyf":"Jubilados de Luz y Fuerza"})
        route.fulfill(body=templates.get_template("publico.html").render(path=path,**data),content_type="text/html")
    elif path in ("/", "/proyectos"):
        template = "panel.html" if path == "/" else "proyectos.html"
        data=dict(context)
        if path=="/proyectos" and urlsplit(route.request.url).query=="all=1":
            data["projects"]=context["projects"]+[dict(id=i,name="Cliente de prueba "+str(i),client_key="pemex",responsible="Ana Prueba",description="Soporte") for i in range(8,17)]+[dict(id=i,name=name,client_key=None,responsible="Ana Prueba",description="Soporte") for i,name in [(17,"Mesa de ayuda por correo"),(18,"Mesa de ayuda pública")]]
            data["project_client"]=lambda name:None
            data["hidden_project_ids"]={17,18}
        html = templates.get_template(template).render(path=path, **data)
        route.fulfill(body=html, content_type="text/html")
    elif path == "/proyectos/7":
        route.fulfill(body=templates.get_template("proyecto.html").render(path=path,project=context["projects"][0],csrf="test",**context),content_type="text/html")
    elif path == "/menu-lateral":
        options=[dict(key=k,label=l,icon=i,url="/") for k,l,i in [("inicio","Inicio","inicio"),("solicitudes","Mis solicitudes","incidencias"),("tareas","Tareas","tareas"),("reportes","Reportes BI","bi"),("soluciones","Soluciones","academy")]]
        route.fulfill(body=templates.get_template("menu_lateral.html").render(path=path,menu_options=options,selected_menu=[o["key"] for o in options],csrf="test",**context),content_type="text/html")
    elif path == "/incidencias/nueva":
        directory=dict(areas=["Sistemas","Redes Farmacia"],users={"Sistemas":[dict(id="1",name="Ana Prueba",project="7",presence="offline"),dict(id="2",name="Otro proyecto",project="8",presence="online")]},labels=dict(offline="Desconectado",online="En línea"))
        route.fulfill(body=templates.get_template("nueva.html").render(path=path,selected_client="pemex",project_client=lambda x:None,assignment_directory=directory,assignment_kinds=[dict(code="prueba",name="Guía",subarea="",project=7,areas=["Sistemas"],duration=2,unit="horas")],csrf="test",**context),content_type="text/html")
    elif path in ("/manuales","/api/academia/lecciones/101/progreso"):
        complete=path.startswith("/api/")
        course=dict(id=8,title="Curso de prueba",area="Sistemas",minutes=12,mandatory=True,readers=[],shared=True,
            lessons=[dict(id=101,title="Guía de trabajo",module="01 Introducción",path="Guía.xlsx",format="office",completed=complete,seconds_seen=0,study_seconds=0,updated=1 if complete else None)],
            total=1,done=int(complete),percent=100 if complete else 0,started=complete,formats=["office"])
        data=dict(courses=[course],summary=dict(percent=course["percent"],completed=int(complete),started=0,minutes=0,resume=None))
        if complete:
            if route.request.post_data_json.get("completed"):
                route.fulfill(json=data)
            else:
                course["done"]=course["percent"]=data["summary"]["percent"]=data["summary"]["completed"]=0
                course["lessons"][0]["completed"]=False
                route.fulfill(json=data)
        else:
            route.fulfill(body=templates.get_template("manuales.html").render(path=path,academy=data,academy_areas=["Sistemas"],compliance=[],staff=[],csrf="test",**context),content_type="text/html")
    elif path=="/api/reportes/mi-desempeno":
        period=parse_qs(urlsplit(route.request.url).query).get("period",["today"])[-1]
        n={"today":2,"7d":5,"month":9}[period]
        route.fulfill(json=dict(period=period,from_date="2026-12-01",to_date="2026-12-09",attended=n,pending=3,resolved=1,
            sla=dict(percent=100,met=1,late=0,unknown=0),risk=dict(green=1,yellow=1,red=1,neutral=0),
            mttr=dict(seconds=5400,samples=1,unknown=0),trend=dict(labels=["09/12"],attended=[n],resolved=[1])))
    elif path=="/api/reportes/preferencias":
        import bi_dashboard
        key=id(route.request.frame.page)
        if route.request.method=="POST":
            assert route.request.headers.get("x-csrftoken")=="test"
            bi_preferences[key]=bi_dashboard.validate(route.request.post_data_json["settings"])
        route.fulfill(json={"settings":bi_preferences.get(key,bi_dashboard.defaults())})
    elif path in ("/reportes","/api/reportes/bi-data"):
        import bi_dashboard
        filters=dict(date_from="2026-11-01",date_to="2026-11-25",cliente=[],area=[],responsable=[],prioridad=[],estado=[],sla=[],drill_date="",drill_type="",date_basis="created",pivot_row="operational_client",pivot_col="area",pivot_metric="count",pivot_a="",pivot_b="",pivot_selected="",cliente_operativo=[],clasificacion=[],solucion=[],canal=[],tipo=[],resolutor=[],antiguedad=[],proyecto=[],asignado=[])
        filters.update({k:v if isinstance(filters[k],list) else v[-1] for k,v in parse_qs(urlsplit(route.request.url).query).items() if k in filters})
        data=dict(filters=filters,today="2026-11-25",kpis=[dict(key="total",label="Solicitudes totales",value=1,delta=1,relative=None)],options=dict(clientes=[["c:pemex","PEMEX"],["c:nafin","Nacional Financiera"]],areas=["Sistemas"],responsables=[["1","Ana"]],prioridades=["Alta"]),
            charts=dict(trend=dict(labels=["2026-11-23"],created=[1],resolved=[0]),states=dict(labels=["Nueva"],values=[1]),clients=dict(labels=["PEMEX","Nacional Financiera"],ids=["c:pemex","c:nafin"],values=[1,0]),sla=dict(labels=["Sistemas"],green=[1],yellow=[0],red=[0],neutral=[0])),
            ranking=[dict(id=1,name="Ana",area="Sistemas",assigned=12,resolved=8,mttr=2,sla=90)],tickets=[dict(id=9,folio="INC-9",title="Prueba",client="Proyecto prueba",area="Sistemas",state="Nueva",priority="Alta",sla="En tiempo",tone="green",assigned="Ana")],measured=1,unknown_creation=0,unknown_mttr=0)
        def agent(ident,name,assigned,resolved,area):
            return dict(id=ident,name=name,area=area,assigned=assigned,resolved=resolved,rate=round(100*resolved/assigned,1),pending=assigned-resolved,overdue=0)
        sys_agents=[agent(1,"Ana",12,8,"Sistemas"),agent(2,"Bruno",10,5,"Sistemas"),agent(3,"Carla",10,2,"Sistemas"),agent(4,"Diego",8,0,"Sistemas")]
        eva=agent(6,"Eva",8,6,"Redes Farmacia")
        data["department_productivity"]=[
            dict(area="Sistemas",evaluated=4,unassigned=1,top=sys_agents,bottom=list(reversed(sys_agents))),
            dict(area="Redes Farmacia",evaluated=1,unassigned=0,top=[eva],bottom=[eva])]
        if (route.request.frame.page.viewport_size or {}).get("width",0)>=1000:
            for ix,group in enumerate(data["department_productivity"],10):
                full=[agent(ix*10+j,"Nombre Agente "+str(ix*10+j)+" Apellido",20,19-j*2,group["area"]) for j in range(8)]
                group.update(evaluated=8,unassigned=2,top=full[:4],bottom=list(reversed(full[-4:])))
            for ix,area in enumerate(("CAT","Redes Personas Físicas","Redes Personas Morales","Redes Lista de Precios"),20):
                agents=[agent(ix*10+j,"Agente "+str(ix*10+j),10,9-j,area) for j in range(8)]
                data["department_productivity"].append(dict(area=area,evaluated=8,unassigned=0,top=agents[:4],bottom=list(reversed(agents[-4:]))))
        for group in data["department_productivity"]:
            all_agents={p["id"]:p for p in group["top"]+group["bottom"]}
            assigned=sum(p["assigned"] for p in all_agents.values())
            resolved=sum(p["resolved"] for p in all_agents.values())
            group.update(assigned=assigned,resolved=resolved,rate=round(resolved*100/assigned,1) if assigned else None)
        data["executive"]=dict(areas=[dict(area=g["area"],total=40,final=20,backlog=20,late=5,sla=80,mttr=3) for g in data["department_productivity"]])
        data["options"]["advanced"]={k:[] for k in ("cliente_operativo","clasificacion","solucion","canal","tipo","resolutor","antiguedad","proyecto","asignado")}
        data["explorer"]=dict(dimensions=dict(operational_client="Cliente operativo",area="Área",state="Estado",assigned="Responsable",priority="Prioridad",solution="Solución",classification="Clasificación",channel="Canal"),measures=dict(count="Incidencias",open="Activas",compliance="SLA"),matrix=dict(row_label="Cliente",col_label="Área",metric_label="Incidencias",count=1,total=1,limited=False,columns=["Sistemas"],column_totals=[dict(value=1,count=1)],rows=[dict(label="PEMEX",total=1,count=1,cells=[dict(value=1,count=1)])]),summary=[dict(label="Incidencias",value=1)],quality=dict(without_client=0,without_classification=0,without_sla=0,without_resolution_date=0))
        data["dashboard"]=dict(settings=bi_preferences.get(id(route.request.frame.page),bi_dashboard.defaults()),catalog=bi_dashboard.catalog(),defaults=bi_dashboard.defaults())
        data["visual_kpis"]=[]
        data["visual_charts"]={k:dict(labels=["Sistemas"],values=[1],omitted=0,population=1) for k in ("priorities","operational","classifications","channels","workload","aging")}
        data["visual_charts"]["operational"]=dict(labels=["PEMEX","Sin cliente identificado"],values=[1,2],omitted=0,population=3)
        if (route.request.frame.page.viewport_size or {}).get("width",0)>=1000:
            data["kpis"]=[dict(key=k,label=label,value=value,delta=1,relative=None) for k,label,value in (
                ("total","Solicitudes totales",240),("open","Incidencias pendientes",85),
                ("resolution","Porcentaje resuelto",64.6),("sla","Incidencias a tiempo (%)",82.5),
                ("mttr","Tiempo promedio de resolución",12.5),("risk","Críticas o sin asignar",7))]
            data["charts"]["states"]=dict(labels=["Nueva","En atención","En espera","Escalada","Resuelta","Cerrada"],values=[24,35,16,10,100,55])
            data["visual_charts"]["operational"]=dict(labels=["PEMEX","CNBV","Nacional Financiera","Bancomext","Banrural","Banco del Bienestar","Jubilados de Luz y Fuerza"],values=[60,40,35,30,30,25,20],omitted=0,population=240)

        if path.startswith("/api/"):
            route.fulfill(json=data)
        else:
            route.fulfill(body=templates.get_template("reportes.html").render(path=path,bi=data,activity=[],users=[],offset=0,more=False,csrf="test",**context),content_type="text/html")
    elif path=="/configuracion-general":
        cards=[dict(label="Control de Acceso",icon="users",tone="blue",href="/usuarios",count=1),dict(label="Centro de ayuda IA",icon="bot",tone="cyan",href="/ayuda",count=None)]
        route.fulfill(body=templates.get_template("configuracion_general.html").render(path=path,settings_cards=cards,csrf="test",**context),content_type="text/html")
    elif path=="/ayuda":
        topics=[dict(id="asignacion",title="Asignar responsables",keywords="asignar responsable",steps=["Pulsa Responsable.","Selecciona al agente autorizado."]),dict(id="sla",title="Revisar SLA",keywords="sla",steps=["Consulta el semáforo SLA."])]
        route.fulfill(body=templates.get_template("ayuda.html").render(path=path,articles=topics,ai_enabled=True,csrf="test",**context),content_type="text/html")
    elif path=="/api/ayuda":
        assert route.request.post_data_json=={"question":"¿Cómo asigno una incidencia?"}
        assert route.request.headers.get("x-csrftoken")=="test"
        route.fulfill(json=dict(answer="Elige el responsable autorizado. <script>texto literal</script>",mode="ia",sources=[dict(id="asignacion",title="Asignar responsables")]))
    elif path=="/roles":
        query=urlsplit(route.request.url).query
        kind="department" if "kind=department" in query else "user" if "kind=user" in query else "role"
        selected=dict(id=2,name="Agente de prueba",department="Sistemas") if kind=="user" else dict(id=1,name="Sistemas",description="Departamento de prueba") if kind=="department" else dict(id="Agente",name="Agente",description="Rol de prueba")
        flags=dict(manage=True,resolve=True,reports=False)
        matrix=dict(kind=kind,selected=selected,role="Agente",roles=[dict(name="Agente",active=True)],users=[dict(id=2,name="Agente de prueba",role="Agente",active=True)],raw=flags,overrides={"resolve":False} if kind=="user" else {},effective=dict(flags,resolve=kind=="role"),protected=False,revision="fixture",groups={"Incidencias":{"manage":"Gestionar incidencias","resolve":"Resolver incidencias"},"Reportes":{"reports":"Consultar reportes"}},parents={"resolve":["Gestionar incidencias"]})
        if kind=="department":
            matrix.update(departments=[dict(id=1,name="Sistemas",active=True),dict(id=2,name="Redes Farmacia",active=True)],targets=[dict(id=2,name="Redes Farmacia")],delegated=[],overrides={"resolve":False},restrictions={})
        route.fulfill(body=templates.get_template("roles.html").render(path=path,matrix=matrix,saved=False,csrf="test",**context),content_type="text/html")
    elif path in ("/usuarios","/api/admin/catalogos"):
        data=dict(users=[dict(id=1,name="Ana Prueba",rfc="TEST000101ABC",email="",department="Sistemas",department_id=1,department_name="Sistemas",department_tone=0,role="Administrador",global_access=True,protected=True,status="activo",presence="online",initials="AP",projects=[],overrides={})],
                  departments=[dict(id=1,name="Sistemas",active=1,color="#2563eb")],projects=[dict(id=7,name="PEMEX")],
                  roles={"Administrador":"Administrador","Usuario":"Usuario"},permissions={"manage":"Gestionar incidencias"},
                  actor=1,can_manage_permissions=True,kpis=dict(active=1,online=1,temporary=0,inactive=0,departments=1,clients=1))
        if path.startswith("/api/"):
            data["users"][0]["active"]=1
            route.fulfill(json=dict(directory=data,departments=[dict(id=1,name="Sistemas",description="",leader_name=None,color="#2563eb",members=1,tickets=0,active=1)],priorities=[dict(name="Media",weight=2,color="#ca8a04",active=1,is_default=1,sla_value=None,sla_unit=None)],roles=[dict(name="Administrador",members=1,description="",permissions={"manage":True},active=1,protected=True)],permissions=data["permissions"]))
        else:
            route.fulfill(body=templates.get_template("usuarios.html").render(path=path,iam=data,csrf="test",**context),content_type="text/html")
    elif path == "/incidencias":
        data=dict(context,issues=context["all_issues"],schedule_kinds={},visible_ids={9},csrf="test",path=path,areas=["SISTEMAS","CAT","REDES"],
                  area_colors={"sistemas":"#2563eb","cat":"#0d9488","redes":"#ea580c"},directory=dict(users={"Sistemas":[dict(id="2",name="Agente desconectado",project="7",presence="offline"),dict(id="3",name="Agente de otro proyecto",project="8",presence="online")]},areas=["SISTEMAS","CAT"],labels=dict(offline="Desconectado",online="En línea"),admin=True),
                  presence={},staff_names={"1":"Ana Prueba"},query={},created={},manage=True,requester_names={9:"María Pérez"})
        params={k:v[-1] for k,v in parse_qs(urlsplit(route.request.url).query,keep_blank_values=True).items()}
        # Model the actual server-side filtering/pagination contract.
        page_key=route.request.frame.page
        if params.get("multi")=="1":
            first=dict(context["all_issues"][0])
            triage_fixture[page_key]=[first,dict(first,id=10,folio="#PEXINS-00010",title="Soporte CAT",area="CAT",state="En atención",priority="Media"),
                dict(first,id=11,folio="#PEXINS-00011",title="Soporte redes",area="REDES",state="Nueva",priority="Alta"),
                dict(first,id=12,folio="#PEXINS-00012",title="Cierre CAT",area="CAT",state="Cerrada",priority="Alta")]
        source=triage_fixture.setdefault(page_key,[dict(context["all_issues"][0])])
        sel=params.get("estado","__all__")
        def matches(i):
            if sel in ("","__all__") and i["state"] in ("Resuelta","Cerrada"):return False
            if sel=="__closed__" and i["state"] not in ("Resuelta","Cerrada"):return False
            if sel not in ("","__all__","__all_states__","__closed__") and i["state"]!=sel:return False
            if params.get("area","__all__")!="__all__" and i["area"]!=params["area"]:return False
            if params.get("prioridad","__all__")!="__all__" and i["priority"]!=params["prioridad"]:return False
            q=params.get("q","").lower()
            return not q or q in (i["title"]+" "+i["folio"]+" María Pérez").lower()
        rows=[i for i in source if matches(i)]
        data.update(issues=rows,visible_ids={i["id"] for i in rows},query=params,
            pagination=dict(page=1,per_page=50,total=len(rows),total_pages=1,start=1 if rows else 0,end=len(rows),prev_url="",next_url="",
                active_filters=sum(k in params and params[k] not in ("","__all__") for k in ("estado","area","prioridad","q"))))
        route.fulfill(body=templates.get_template("incidencias.html").render(**data),content_type="text/html")
    elif path=="/incidencias/9":
        item=dict(context["all_issues"][0],state="En atención",folio="00009",kind="reportes",area="Sistemas",reported="Solicitante")
        catalog=dict(clients={"pemex":"PEMEX"},people=[dict(id=1,name="Ana Prueba")],areas=[dict(code="area-0",name="Sistemas")],solutions=[dict(code="solution-type-"+v.lower(),name=v) for v in ("Interna","Cliente","Derechohabiente","Proveedor")],classifications=[dict(code="reportes",name="Reportes",project=None,areas=["Sistemas"])])
        data=dict(context,item=item,manage=True,can_chat=True,attached=[],history=[],mail=None,reassignment_areas=["Redes Farmacia","Redes Personas Morales"],cc_available=True,has_notification_email=True,requester_name="María Pérez",requester_email="maria@example.test",deliveries=[],draft={},saved=False,has_draft=False,saved_files=[],templates={},classification=dict(area="Sistemas",kind="reportes"),selected_type=dict(duration=1,unit="días"),closure_data=catalog,closure_record={},sla={},project_client=lambda name:None,csrf="test")
        if urlsplit(route.request.url).query=="rol=solicitante":
            data.update(manage=False,cc_available=False,has_notification_email=False,permissions=dict(respond=True,attach=True))
        if urlsplit(route.request.url).query=="rol=sin-adjuntos":
            data.update(manage=False,cc_available=False,has_notification_email=False,permissions=dict(respond=True,attach=False))
        route.fulfill(body=templates.get_template("detalle.html").render(path=path,**data),content_type="text/html",
            headers={"Content-Security-Policy":"default-src 'self'; img-src 'self' data:"})
    elif path=="/incidencias/9/cc-sugerencias":
        assert route.request.method == "GET"
        query=parse_qs(urlsplit(route.request.url).query)
        if query.get("validate")==["1"]:
            blocked="interno@example.test" in [x.strip().lower() for x in query.get("q",[""])[-1].split(",")]
            route.fulfill(json=dict(blocked=blocked,message="El correo interno@example.test pertenece a Usuario interno QA. Retira esa dirección del CC y reasigna la incidencia." if blocked else ""))
        else:
            route.fulfill(json={"suggestions":[{"name":"Contacto de prueba","email":"cc.prueba@example.test"}]})
    elif path=="/incidencias/9/quick-update":
        payload=route.request.post_data_json
        if payload["campo"]=="estatus":
            assert payload==dict(campo="estatus",valor="En espera",version=1795450000)
            triage_fixture[route.request.frame.page][0]["state"]="En espera"
            route.fulfill(json=dict(area="SISTEMAS",responsable="1",estatus="En espera",prioridad="Alta",kind="Reportes",version=1795450000))
        else:
            assert payload==dict(campo="area",valor="CAT",version=1795450000)
            triage_fixture[route.request.frame.page][0].update(area="CAT",state="Nueva",assignee=None,assigned=None)
            route.fulfill(json=dict(area="CAT",responsable="",estatus="Nueva",prioridad="Alta",version=1795450001))
    elif path in ("/chat-interno", "/chat-interno/2"):
        peer = dict(id=2, name="Brandon Prueba", role="Agente", active_session=False, unread=3, department_group="Sistemas", presence="offline", presence_label="Desconectado")
        other = dict(id=3, name="Contacto Redes", role="Agente", active_session=True, unread=0, department_group="Redes", presence="online", presence_label="En línea")
        templates.filters.update(fecha=str, chat_emojis=str)
        html = templates.get_template("chat_interno.html").render(
            path=path, people=[peer,other], contact=peer if path.endswith("/2") else None, can_assign=True,
            messages=[dict(id=i, sender=2, body="Mensaje de prueba", stamp=i) for i in range(50)],
            attachments={}, assignable=[dict(id=9, folio="PEXINS-00009", title="Prueba")], emoji_packs={}, **context)
        route.fulfill(body=html, content_type="text/html")
    elif path.startswith("/static/") and re.fullmatch(r"[a-z0-9_.-]+",path.removeprefix("/static/")) and Path(path[1:]).is_file():
        route.fulfill(path=path[1:])
    else:
        route.fulfill(status=404, body="")


Path("screenshots").mkdir(exist_ok=True)
with sync_playwright() as playwright:
    for engine, device in [("chromium", "Pixel 7"), ("webkit", "iPhone 13")]:
        import os
        if os.environ.get("ASIT_UI_ENGINE") not in (None, engine):
            continue
        binary = os.environ.get("ASIT_CHROMIUM_EXECUTABLE") if engine=="chromium" else None
        browser = getattr(playwright, engine).launch(**({"executable_path": binary} if binary else {}))
        # Public client flow: both browsers, validation, preview, attachment and no overflow.
        public=browser.new_page(**playwright.devices[device],service_workers="block",reduced_motion="reduce")
        public.route("**/*",serve)
        public.goto("https://desk.test/reportar")
        # The supplied GIF is served locally; the original static avatar is the reduced-motion fallback.
        mascot=public.locator("#pp-mascot-animated")
        still=public.locator("#pp-mascot-still")
        toggle=public.locator("#pp-mascot-toggle")
        expect(mascot).to_have_attribute("src","/static/portal-avatar.gif")
        expect(mascot).to_be_hidden()
        expect(still).to_be_visible()
        expect(toggle).to_have_text("Reproducir animación")
        public.wait_for_function("document.querySelector('#pp-mascot-still img').naturalWidth > 0")
        public.emulate_media(reduced_motion="no-preference")
        expect(mascot).to_be_visible()
        public.wait_for_function("document.querySelector('#pp-mascot-animated').naturalWidth > 0")
        expect(toggle).to_have_text("Pausar animación")
        assert public.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
        def assert_mascot_bounds():
            stage=public.locator(".pp-mascot-stage").bounding_box()
            control=toggle.bounding_box()
            assert stage["y"]+stage["height"] <= control["y"]+1,(stage,control)
            assert toggle.evaluate("""el=>{const r=el.getBoundingClientRect();return el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))}""")
        toggle.scroll_into_view_if_needed()
        assert_mascot_bounds()
        toggle.click()
        expect(mascot).to_be_hidden()
        expect(still).to_be_visible()
        toggle.scroll_into_view_if_needed()
        assert_mascot_bounds()
        toggle.click()
        expect(mascot).to_be_visible()
        public.emulate_media(reduced_motion="reduce")
        expect(still).to_be_visible()
        guide=public.locator("#pp-guide-message")
        expect(guide).to_contain_text("Elige el logotipo")
        expect(public.locator("#pp-guide-label")).to_have_text("TU GUÍA · PASO 1 DE 4")
        cards=public.locator("#pp-report .pp-client-card")
        expect(cards).to_have_count(8)
        expect(public.locator("#pp-report .pp-client-logo img")).to_have_count(7)
        expect(public.locator('#pp-report input[name=cliente][value=pemex]')).to_be_checked()
        public.locator("#pp-report .pp-client-card").filter(has_text="Nacional Financiera").click()
        expect(public.locator('#pp-report input[name=cliente][value=nafin]')).to_be_checked()
        expect(guide).to_contain_text("Seleccionaste Nacional Financiera")
        public.locator("#pp-report .pp-client-card").filter(has_text="Solicitud general / otro cliente").click()
        expect(public.locator('#pp-report input[name=cliente][value=general]')).to_be_checked()
        public.locator("#pp-report .pp-client-card").filter(has_text="Nacional Financiera").click()
        public.locator("#pp-next").click()
        expect(public.locator("[data-pp-step='0']")).to_be_visible()
        expect(guide).to_contain_text("nombre completo")
        public.locator("#pp-report [name=name]").fill("Persona de prueba")
        public.locator("#pp-report [name=contact_email]").fill("cliente@example.test")
        public.locator("#pp-next").click()
        expect(guide).to_contain_text("qué ocurrió")
        public.locator("#pp-report [name=title]").fill("Solicitud de prueba")
        public.locator("#pp-report [name=impact]").fill("Descripción de prueba")
        public.locator("#pp-next").click()
        expect(guide).to_contain_text("5 archivos")
        public.locator("#pp-report [name=files]").set_input_files({"name":"prueba.txt","mimeType":"text/plain","buffer":b"evidencia"})
        public.locator("#pp-next").click()
        expect(guide).to_contain_text("Ya casi terminamos")
        expect(public.locator("#pp-summary")).to_contain_text("Nacional Financiera")
        expect(public.locator("#pp-summary")).to_contain_text("cliente@example.test")
        expect(public.locator("#pp-summary")).to_contain_text("prueba.txt")
        expect(public.locator("#pp-send")).to_be_visible()
        assert public.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
        public.locator("#pp-prev").click()
        expect(public.locator("[data-pp-step='2']")).to_be_visible()
        expect(guide).to_contain_text("5 archivos")
        public.goto("https://desk.test/consultar")
        expect(public.locator("input[name=code]")).to_be_visible()
        expect(public.locator(".pp-mascot")).to_have_count(0)
        expect(public.locator("#pp-guide")).to_have_count(0)
        public.close()
        tour_page=browser.new_page(**playwright.devices[device],service_workers="block",reduced_motion="reduce")
        tour_page.route("**/*",serve)
        tour_page.goto("https://desk.test/tour-test")
        expect(tour_page.locator("#tour-welcome")).to_be_visible()
        expect(tour_page.locator("#tour-welcome-title")).to_contain_text("¡Hola!")
        tour_page.wait_for_function("document.querySelector('.tour-mascot-welcome').naturalWidth > 0")
        tour_page.locator("#tour-start").click()
        expect(tour_page.locator("#tour-card")).to_be_visible()
        expect(tour_page.locator(".tour-mascot-avatar")).to_be_visible()
        expect(tour_page.locator("#tour-description")).to_have_text("Usa el menú para cambiar de módulo.")
        expect(tour_page.locator("#tour-prev")).to_be_disabled()
        tour_page.locator("#tour-next").click()
        expect(tour_page.locator("#tour-title")).to_have_text("Ayuda")
        tour_page.locator("#tour-prev").click()
        expect(tour_page.locator("#tour-title")).to_have_text("Tu espacio")
        tour_page.locator("#tour-next").click()
        with tour_page.expect_request(lambda r:r.method=="POST" and r.url.endswith("/api/recorrido")) as completed:
            tour_page.locator("#tour-next").click()
        assert "action=complete" in completed.value.post_data
        expect(tour_page.locator("#tour-card")).to_be_hidden()
        tour_page.locator("#tour-launch").click()
        expect(tour_page.locator("#tour-welcome")).to_be_visible()
        with tour_page.expect_request(lambda r:r.method=="POST" and r.url.endswith("/api/recorrido")) as postponed:
            tour_page.locator("#tour-later").click()
        assert "action=later" in postponed.value.post_data
        expect(tour_page.locator("#tour-welcome")).to_be_hidden()
        tour_page.close()
        # Test CC on the actual detail template before unrelated navigation checks.
        cc_page=browser.new_page(**playwright.devices[device],service_workers="block",reduced_motion="reduce")
        cc_page.route("**/*",serve)
        cc_page.goto("https://desk.test/incidencias/9")
        cc=cc_page.locator("#issue-cc-email")
        expect(cc).to_be_hidden()
        cc_page.locator(".issue-reply-options > summary").click()
        expect(cc).to_be_visible()
        assert cc.evaluate("e=>e.multiple")
        expect(cc_page.locator("[name=cc_follow]")).to_have_value("1")
        cc.fill("cc")
        expect(cc_page.get_by_role("option",name="Contacto de prueba · cc.prueba@example.test")).to_be_visible()
        cc.press("ArrowDown");cc.press("Enter")
        expect(cc).to_have_value("cc.prueba@example.test")
        cc.fill("cc.prueba@example.test,INTERNO@example.test")
        alert=cc_page.locator("#issue-cc-registered-alert")
        expect(alert).to_be_visible()
        expect(alert).to_contain_text("Usuario interno QA")
        expect(alert).to_contain_text("reasigna la incidencia")
        assert not cc.evaluate("e=>e.checkValidity()")
        cc_page.locator("#issue-cc-follow").focus()
        expect(alert).to_be_visible()
        cc.fill("cc.prueba@example.test,otro@example.test")
        expect(alert).to_be_hidden()
        assert cc.evaluate("e=>e.checkValidity()")
        assert cc_page.evaluate("new FormData(document.querySelector('#issue-follow-form')).get('cc_email')")=="cc.prueba@example.test,otro@example.test"
        # Native select avoids iOS checkbox activation quirks; validate the real submitted values.
        follow=cc_page.locator("#issue-cc-follow")
        expect(follow).to_be_visible()
        expect(follow).to_be_enabled()
        follow.select_option("0")
        expect(follow).to_have_value("0")
        assert cc_page.evaluate("new FormData(document.querySelector('#issue-follow-form')).get('cc_follow')")=="0"
        follow.select_option("1")
        expect(follow).to_have_value("1")
        assert cc_page.evaluate("new FormData(document.querySelector('#issue-follow-form')).get('cc_follow')")=="1"
        # Paste a table as HTML using the same clipboard event the editor handles.
        cc_page.locator("#rich-reply-editor").focus()
        cc_page.evaluate("""() => {
          const el=document.querySelector('#rich-reply-editor');
          const data=new DataTransfer();
          data.setData('text/html','<table><tr><th>Columna</th><th>Valor</th></tr><tr><td><b>Dato</b></td><td>100</td></tr></table><script>window.pasteUnsafe=true</script>');
          el.dispatchEvent(new ClipboardEvent('paste',{clipboardData:data,bubbles:true,cancelable:true}));
        }""")
        expect(cc_page.locator("#rich-reply-editor table")).to_be_visible()
        expect(cc_page.locator("#rich-reply-editor th")).to_have_count(2)
        assert cc_page.evaluate("new FormData(document.querySelector('#issue-follow-form')).get('body_html').includes('<table>')")
        assert cc_page.evaluate("!window.pasteUnsafe")
        paste_capture = """({selector,size}) => {
          const target=document.querySelector(selector);
          const data=new DataTransfer();
          const canvas=document.createElement('canvas');
          canvas.width=canvas.height=2;
          canvas.getContext('2d').fillRect(0,0,2,2);
          const png=Uint8Array.from(atob(canvas.toDataURL('image/png').split(',')[1]),c=>c.charCodeAt(0));
          data.items.add(new File([size ? new Uint8Array(size) : png], 'image.png', {type:'image/png'}));
          target.focus();
          target.dispatchEvent(new ClipboardEvent('paste',{clipboardData:data,bubbles:true,cancelable:true}));
        }"""
        rich_selector="#rich-reply-editor"
        cc_page.evaluate(paste_capture, {"selector":rich_selector})
        expect(cc_page.locator(".issue-pending-file img")).to_be_visible()
        expect(cc_page.locator(".issue-pending-file img")).to_have_js_property("naturalWidth", 2)
        assert cc_page.evaluate("new FormData(document.querySelector('#issue-follow-form')).get('files').type")=="image/png"
        expect(cc_page.locator("#rich-reply-editor table")).to_be_visible()
        cc_page.locator("input[name=files]").set_input_files({"name":"archivo.txt","mimeType":"text/plain","buffer":b"prueba"})
        expect(cc_page.locator(".issue-pending-file")).to_have_count(2)
        assert cc_page.evaluate("[...new FormData(document.querySelector('#issue-follow-form')).getAll('files')].map(f=>f.type)") == ["image/png","text/plain"]
        cc_page.get_by_role("button",name=re.compile("^Quitar captura")).click()
        expect(cc_page.locator(".issue-pending-file")).to_have_count(1)
        cc_page.evaluate(paste_capture, {"selector":rich_selector,"size":5*1024*1024})
        expect(cc_page.locator("#issue-upload-feedback")).to_contain_text("5 MB")
        expect(cc_page.locator(".issue-pending-file")).to_have_count(1)
        cc_page.evaluate(paste_capture, {"selector":rich_selector,"size":2800000})
        cc_page.locator('#issue-follow-form button[value=send]').click()
        expect(cc_page.locator("#issue-upload-feedback")).to_contain_text("2.8 MB")
        expect(cc_page.locator(".issue-pending-file")).to_have_count(2)
        options=cc_page.locator(".issue-reply-options > summary")
        options.click()
        expect(cc).to_be_hidden()
        options.click()
        expect(cc).to_be_visible()
        cc_page.goto("https://desk.test/incidencias/9?rol=solicitante")
        body_selector="#rich-reply-editor"
        cc_page.locator(body_selector).fill("Una evidencia para el seguimiento")
        cc_page.evaluate(paste_capture, {"selector":body_selector})
        expect(cc_page.locator(body_selector)).to_have_text("Una evidencia para el seguimiento")
        expect(cc_page.locator("textarea[name=body]")).to_have_value("Una evidencia para el seguimiento")
        expect(cc_page.locator(".issue-pending-file img")).to_be_visible()
        assert cc_page.evaluate("new FormData(document.querySelector('#issue-follow-form')).get('files').type")=="image/png"
        cc_page.goto("https://desk.test/incidencias/9?rol=sin-adjuntos")
        cc_page.evaluate(paste_capture, {"selector":body_selector})
        expect(cc_page.locator("input[name=files], .issue-pending-file")).to_have_count(0)
        cc_page.close()
        print(f"CC múltiple, seguimiento, tablas y capturas: {engine} aprobado",flush=True)
        if "--cc-only" in sys.argv:
            browser.close()
            continue
        for path, view in [("/", "resumen"), ("/proyectos", "proyectos")]:
            # Fresh browser per view to release decoded images and compositor resources.
            page = browser.new_page(**playwright.devices[device], service_workers="block", reduced_motion="reduce")
            page.route("**/*", serve)
            print(f"Testing {engine}: {view}", flush=True)
            page.goto("https://desk.test" + path)
            if view == "resumen":
                entry = page.get_by_role("navigation", name="Navegación principal").get_by_role("link", name="Incidencias")
                expect(entry).to_have_attribute("title", "Incidencias")
                expect(entry).to_have_attribute("href", "/incidencias")
                menu = entry.locator("xpath=ancestor::nav")
                assert menu.locator(".module-menu-main a").evaluate_all("els=>els.map(e=>e.getAttribute('aria-label'))")==["Inicio","Incidencias","Tareas","Reportes BI"]
                expect(menu.get_by_role("link",name="Tareas",exact=True)).to_have_attribute("href","/?tab=tareas")
                expect(entry.locator(".rail-label")).to_have_text("Tickets")
                expect(entry.locator("svg")).to_be_visible()
                expect(page.locator("[data-home-tabs]")).to_have_class("home-tabs icon-submenu")
                assert not page.locator("[data-home-tabs]").inner_text().strip()
                profile=menu.locator("#sdesk-profile-trigger")
                expect(profile).to_be_visible()
                profile.tap()
                expect(menu.get_by_role("button",name="Cerrar sesión")).to_be_visible()
                profile.tap()
                expect(menu.get_by_role("button",name="Cerrar sesión")).to_be_hidden()
                expect(menu.get_by_role("link",name="Abrir Callmed")).to_have_attribute("href","https://admin.callmed.mx/Home.aspx")
                expect(menu.locator(".notice-bell")).to_be_visible()
                expect(menu.get_by_role("link",name="Configuraciones")).to_be_visible()
                assert menu.locator(".module-menu-main a[aria-label='Configuraciones']").count()==0
                # Todos los atlas nuevos deben decodificar en Chromium y WebKit.
                for asset, count in enumerate((21,26,39,22,33,3,17),1):
                    dimensions = page.evaluate("""async asset => {
                        const img = new Image();
                        img.src = '/static/asit-art-' + asset + '.webp';
                        await img.decode();
                        return [img.naturalWidth, img.naturalHeight];
                    }""", asset)
                    cell=128 if asset==1 else 96
                    assert dimensions==[cell*8,cell*((count+7)//8)], (asset,dimensions)
                expect(page.get_by_role("tab",name="Programador")).to_have_attribute("data-asit-action","calendar-days")
                assert page.locator("[data-home-tabs] button").count() == 4
                assert page.locator(".activity-kpis article").count() == 8
                assert page.locator(".activity-kpis table").count()==0
                expect(page.locator("#mp-attended")).to_have_text("2")
                expect(page.locator("#mp-pending")).to_have_text("3")
                expect(page.locator("#mp-mttr")).to_have_text("1 h 30 min")
                expect(page.locator("#mp-sla")).to_have_text("100%")
                expect(page.locator("#mp-period-label")).to_have_text("Hoy")
                for label,n in (("Últimos 7 días","5"),("Mes actual","9"),("Hoy","2")):
                    page.locator("#mp-period").tap()
                    expect(page.locator("#mp-period-label")).to_have_text(label)
                    expect(page.locator("#mp-attended")).to_have_text(n)
                    expect(page.locator("#mp-pending")).to_have_text("3")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+2")
                expect(page.locator("[data-kpi=total] [data-kpi-value]")).to_have_text("1")
                page.locator("[data-kpi=total]").tap()
                expect(page.locator("#dashboard-drill")).to_be_visible()
                expect(page.locator(".sdesk-drill-row")).to_have_count(1)
                expect(page.locator(".sdesk-drill-row")).to_have_attribute("href","/incidencias/9")
                page.locator("#dashboard-drill [data-dashboard-close]").last.tap()
                page.get_by_role("tab", name="Programador").tap()
                assert "tab=programador" in page.url
                assert page.locator(".calendar-day").count() >= 28
                expect(page.locator("#schedule-filters")).to_be_hidden()
                page.locator("[data-workspace-filter-open='schedule-filters']").tap()
                expect(page.locator("#schedule-filters")).to_be_visible()
                page.locator("[data-calendar-state]").select_option("Nueva")
                page.locator("#schedule-filters [data-workspace-filter-apply]").tap()
                expect(page.locator("#schedule-filters")).to_be_hidden()
                expect(page.locator("[data-workspace-filter-open='schedule-filters'] b")).to_have_text("1")
                page.locator("[data-workspace-filter-open='schedule-filters']").tap()
                page.locator("[data-calendar-state]").select_option("Cerrada")
                page.locator("#schedule-filters [data-workspace-filter-cancel]").last.tap()
                expect(page.locator("[data-calendar-state]")).to_have_value("Nueva")
                page.get_by_role("tab", name="Panel de información").tap()
            else:
                assert page.locator(".project-card-item").get_attribute("href") == "/proyectos/7"
                expect(page.locator(".project-card-item .project-card-top svg")).to_be_visible()
                expect(page.locator(".project-card-item")).to_have_text("Proyecto de prueba")
                assert page.locator(".project-card-item p,.project-card-item small,.project-code-badge").count()==0
                assert not page.locator("#client-editor").evaluate("e=>e.open")
                page.get_by_role("button",name="Nuevo cliente / asignar integrante").tap()
                expect(page.locator("#client-editor")).to_be_visible()
                page.locator("#client-editor [data-uw-close]").tap()
                expect(page.locator("#client-editor")).to_be_hidden()
                expect(page.locator(".project-card-item .project-card-top svg")).to_have_attribute("aria-hidden","true")
                settings=page.get_by_role("navigation",name="Secciones de Configuraciones")
                expect(settings).to_be_visible()
                expect(settings.get_by_role("link",name="Control de Acceso")).to_have_attribute("aria-current","page")
                expect(settings.get_by_role("link",name="Control de Acceso")).to_have_attribute("href","/control-de-acceso")
                expect(settings.get_by_role("link",name="Control de Acceso").locator("svg")).to_be_visible()
                expect(settings.get_by_role("link",name="Funciones")).to_have_attribute("href","/funciones")
                expect(settings.get_by_role("link",name="Configuración general")).to_have_attribute("href","/configuracion-general")
                expect(page.get_by_role("navigation",name="Navegación principal").get_by_role("link",name="Configuraciones")).to_be_visible()
            # The current interface uses a fixed light theme and inline SVGs.
            expect(page.locator("html")).to_have_attribute("data-theme","light")
            for link in page.locator(".module-menu-main a").all():
                expect(link.locator("svg")).to_be_visible()
                expect(link.locator("svg")).to_have_attribute("aria-hidden","true")
            page.screenshot(path=f"screenshots/{engine}-{view}-light.png",full_page=True,scale="css",animations="disabled",timeout=60000)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.close()
            browser.close()
            browser = getattr(playwright, engine).launch()
        page = browser.new_page(**playwright.devices[device], service_workers="block", reduced_motion="reduce")
        page.route("**/*", serve)
        page.goto("https://desk.test/proyectos")
        assert page.locator(".chat-bubble").bounding_box()["width"]>=58
        page.locator(".chat-bubble").tap()
        widget = page.locator(".asit-chat-widget")
        search = widget.locator("input[type=search]")
        expect(widget.locator("[data-chat-department-group]")).to_have_count(2)
        search.fill("Redes")
        expect(widget.locator("[data-chat-department-group]:visible")).to_have_count(1)
        expect(widget.locator(".chat-person-card:visible")).to_have_count(1)
        search.fill("sin resultado")
        assert widget.locator("[data-no-match]").is_visible()
        search.fill("brandon")
        widget.locator(".chat-person-card:visible").tap()
        expect(widget.locator(".chat-conversation-topbar .chat-presence-dot")).to_have_attribute("aria-label","Desconectado")
        expect(widget.locator(".chat-conversation-topbar")).not_to_contain_text("Desconectado")
        expect(widget.locator(".chat-back-btn")).to_have_attribute("data-chat-tip","Volver a contactos")
        stream = widget.locator(".chat-messages-stream")
        stream.wait_for()
        page.wait_for_function("""() => {
            const s = document.querySelector('.asit-chat-widget .chat-messages-stream');
            return s && s.scrollHeight > s.clientHeight && s.scrollHeight - s.scrollTop - s.clientHeight < 4;
        }""")
        assert widget.evaluate("e => e.scrollHeight <= e.clientHeight + 1")
        widget.locator("textarea").fill("Hola")
        widget.locator("textarea").press("Shift+Enter")
        assert "\n" in widget.locator("textarea").input_value()
        page.screenshot(path=f"screenshots/{engine}-chat.png")
        # Capture native form data locally before it reaches the transport.
        page.evaluate("""document.addEventListener('submit', event => {
            event.preventDefault();
            event.stopImmediatePropagation();
            const data = new FormData(event.target, event.submitter);
            window.sent = [data.get('message'), data.get('files')?.name, data.get('assignment')];
        }, true)""")
        widget.locator('input[type=file]').set_input_files(
            dict(name="prueba.txt", mimeType="text/plain", buffer=b"Archivo de prueba"))
        expected_text = widget.locator("textarea").input_value()
        widget.locator("textarea").press("Enter")
        assert page.evaluate("window.sent") == [expected_text, "prueba.txt", None], page.evaluate("window.sent")
        widget.locator(".chat-options > summary").tap()
        expect(widget.locator(".chat-assignment summary")).to_have_attribute("data-chat-tip","Asignar incidencia")
        widget.locator(".chat-assignment summary").tap()
        widget.locator("button[name=assignment]").tap()
        assert page.evaluate("window.sent[2]") == "9"
        widget.locator("[data-floating-toggle]").tap()
        assert widget.is_hidden()
        # Reabrir el navegador tras las capturas y chat: libera recursos sin omitir interacción.
        page.close()
        browser.close()
        browser=getattr(playwright,engine).launch()
        page=browser.new_page(**playwright.devices[device],service_workers="block",reduced_motion="reduce")
        page.route("**/*",serve)
        page.goto("https://desk.test/menu-lateral")
        page.locator("[data-menu-option='solicitudes'] [data-menu-up]").tap()
        page.locator("[data-menu-option='reportes'] input").uncheck()
        import json
        assert json.loads(page.locator("[name=menu_order]").input_value())==["solicitudes","inicio","tareas","soluciones"]
        page.goto("https://desk.test/incidencias")
        expect(page.locator("#open-filters svg")).to_be_visible()
        row=page.locator("tr[data-id]")
        expect(page.locator("#triage th")).to_have_count(10)
        expect(page.locator("#triage th [data-sort=solicitante]")).to_contain_text("Solicitante")
        expect(row.locator(".triage-requester")).to_have_text("María Pérez")
        expect(page.locator("#select-visible-incidents")).to_be_visible()
        expect(row.locator(".incident-row-check")).to_have_count(1)
        expect(row.locator("button[data-cell=estatus]")).to_have_count(1)
        expect(row.locator("[data-cell=estatus]")).to_be_visible()
        row.locator("button[data-cell=estatus]").tap()
        page.get_by_role("button",name="En espera",exact=True).tap()
        page.locator("#chooser").get_by_role("button",name="Guardar",exact=True).tap()
        expect(row).to_have_attribute("data-estatus","En espera")
        page.goto("https://desk.test/incidencias")
        expect(page.locator("#filters-modal")).to_be_hidden()
        page.locator("#open-filters").tap()
        expect(page.locator("#filters-modal")).to_be_visible()
        page.locator('select[data-filter=area]').select_option("CAT")
        expect(page.locator("#count")).to_have_text("Mostrando 1–1 de 1 incidencias · Página 1 de 1")
        page.locator("#cancel-filters").tap()
        expect(page.locator("#filters-modal")).to_be_hidden()
        row.locator(".subject").focus()
        expect(page.locator("#triage-preview")).to_be_visible()
        expect(page.locator("#triage-preview-text")).to_contain_text("<etiqueta> Texto literal.")
        expect(page.locator("#triage-preview-text etiqueta")).to_have_count(0)
        page.keyboard.press("Escape")
        expect(page.locator("#triage-preview")).to_be_hidden()
        expect(page.locator("tr[data-id]")).to_have_count(1)
        row.locator("[data-cell=responsable]").tap()
        expect(page.locator("#choices")).to_contain_text("Agente desconectado")
        expect(page.locator("#choices")).not_to_contain_text("Agente de otro proyecto")
        page.locator("#dismiss").tap()
        department=row.locator("[data-cell=area]")
        assert department.evaluate("e=>e.style.getPropertyValue('--department-color')")=="#2563eb"
        department.tap()
        page.get_by_role("button",name="CAT",exact=True).tap()
        expect(row).to_have_attribute("data-area","SISTEMAS")
        page.locator("#chooser").get_by_role("button",name="Guardar",exact=True).tap()
        expect(row).to_have_attribute("data-area","CAT")
        expect(department).to_have_text("CAT")
        assert department.evaluate("e=>e.style.getPropertyValue('--department-color')")=="#0d9488"
        expect(row.locator("[data-cell=responsable]")).to_have_text("Sin asignar")
        row.locator("[data-cell=responsable]").tap()
        expect(page.locator("#choices")).to_contain_text("No hay responsables activos")
        expect(page.locator("#choices a")).to_have_attribute("href","/usuarios")
        page.locator("#dismiss").tap()
        page.locator("#open-filters").tap()
        page.locator('select[data-filter=area]').select_option("SISTEMAS")
        page.locator("#apply-filters").tap()
        expect(page.locator("#filters-modal")).to_be_hidden()
        expect(page.locator("#filter-count")).to_have_text("1")
        expect(page.locator("#count")).to_have_text("Mostrando 0 de 0 incidencias")
        page.get_by_role("button",name="Limpiar filtros").tap()
        page.locator("#open-filters").tap()
        expect(page.locator('select[data-filter=area]')).to_have_value("__all__")
        page.locator("#group").select_option("area")
        page.locator("#apply-filters").tap()
        expect(page.locator(".group-title")).to_have_text("CAT (1)")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.goto("https://desk.test/incidencias/9")
        expect(page.locator(".sdp-detail-shell")).to_be_visible()
        # The current production detail uses conversation/details tabs and a native history.
        history=page.locator("details.issue-history")
        expect(history).to_be_visible()
        expect(page.locator(".sdesk-history-body")).to_be_hidden()
        history.locator("summary").first.tap()
        expect(page.locator(".sdesk-history-body")).to_be_visible()
        expect(page.locator(".sdesk-history-empty")).to_have_text("Sin movimientos registrados.")
        history.locator("summary").first.tap()
        expect(page.locator(".sdesk-history-body")).to_be_hidden()
        expect(page.locator(".sdp-request-card")).to_be_visible()
        expect(page.locator(".sdp-props-card")).to_contain_text("María Pérez")
        expect(page.locator(".sdp-props-card")).to_contain_text("maria@example.test")
        conversation_tab=page.get_by_role("tab",name="Conversación",exact=True)
        details_tab=page.get_by_role("tab",name="Detalles",exact=True)
        expect(page.locator("[data-sdp-panel=detalles]")).to_be_hidden()
        details_tab.tap()
        expect(details_tab).to_have_attribute("aria-selected","true")
        expect(conversation_tab).to_have_attribute("aria-selected","false")
        expect(page.locator("[data-sdp-panel=detalles]")).to_be_visible()
        expect(page.locator("[data-sdp-panel=conversacion]")).to_be_hidden()
        expect(page.locator("#issue-follow-form")).to_be_hidden()
        details_tab.focus()
        details_tab.press("ArrowLeft")
        expect(conversation_tab).to_be_focused()
        expect(page.locator("[data-sdp-panel=detalles]")).to_be_hidden()
        expect(page.locator("#issue-follow-form")).to_be_visible()
        details_tab.tap()
        expect(page.locator("#issue-follow-form")).to_be_hidden()
        conversation_tab.tap()
        expect(page.locator("#issue-follow-form")).to_be_visible()
        for selector,label in ((".sdp-section-label","Descripción"),(".issue-follow-form h2","Respuesta"),(".issue-history h2","Historial de la incidencia")):
            heading=page.locator(selector).first
            heading.evaluate("el=>el.scrollIntoView({block:'center',behavior:'instant'})")
            expect(heading).to_have_text(label)
            expect(heading).to_be_visible()
        save_draft=page.get_by_role("button",name="Guardar borrador",exact=True)
        show_draft=page.get_by_role("button",name="Mostrar borrador",exact=True)
        expect(save_draft).to_have_attribute("value","draft")
        expect(show_draft).to_be_disabled()
        for action in (save_draft,show_draft):
            expect(action).not_to_have_class(re.compile("asit-action-art"))
            explicit_icon=action.locator(".issue-draft-icon")
            expect(explicit_icon).to_be_visible()
            expect(explicit_icon).to_have_attribute("aria-hidden","true")
            expect(explicit_icon).to_have_css("width","20px")
        quick_templates=page.locator(".issue-template-menu")
        trigger=quick_templates.locator("summary")
        expect(trigger).to_contain_text("Plantillas")
        expect(trigger.locator("svg")).to_be_visible()
        expect(quick_templates.locator("select")).to_be_hidden()
        trigger.tap()
        expect(quick_templates.locator("select")).to_be_visible()
        trigger.tap()
        expect(quick_templates.locator("select")).to_be_hidden()
        cc=page.locator("#issue-cc-email")
        expect(cc).to_be_hidden()
        page.locator(".issue-reply-options > summary").tap()
        expect(cc).to_be_visible()
        expect(cc).to_have_attribute("type","email")
        assert cc.evaluate("e=>e.multiple")
        expect(page.locator("[name=cc_follow]")).to_have_value("1")
        expect(cc).to_have_attribute("data-cc-url","/incidencias/9/cc-sugerencias")
        cc.fill("cc")
        expect(page.get_by_role("option",name="Contacto de prueba · cc.prueba@example.test")).to_be_visible()
        cc.press("ArrowDown")
        cc.press("Enter")
        expect(cc).to_have_value("cc.prueba@example.test")
        cc.fill("cc.prueba@example.test, otro@example.test")
        assert [v.strip() for v in cc.input_value().split(",")]==["cc.prueba@example.test","otro@example.test"]
        cc.fill("cc.prueba@example.test")
        expect(page.locator("#issue-cc-email-options")).to_be_hidden()
        state=page.locator("#issue-follow-form select[name=state]")
        area=page.locator('select[name=reassignment_area]')
        expect(area).to_be_hidden()
        state.select_option(label="Reasignar")
        expect(area).to_be_visible()
        expect(area).to_have_attribute("required","")
        assert set(area.locator("option").all_text_contents())=={"Selecciona un área","Redes Farmacia","Redes Personas Morales"}
        expect(page.get_by_role("button",name="Confirmar reasignación")).to_be_visible()
        area.select_option("Redes Farmacia")
        state.select_option("En atención")
        expect(area).to_be_hidden()
        expect(area).to_be_disabled()
        expect(page.get_by_role("button",name="Enviar",exact=True)).to_be_visible()
        # Check genuine viewport containment, before and after resolution.
        def assert_detail_fits():
            metrics=page.evaluate("""() => ({
                width: innerWidth, scroll: document.documentElement.scrollWidth,
                overflowing: [...document.querySelectorAll('main .sdp-detail-shell *')].filter(e=>{
                    const r=e.getBoundingClientRect();return r.width && (r.right>innerWidth+1 || r.left < -1);
                }).map(e=>({tag:e.tagName,cls:e.className,right:e.getBoundingClientRect().right})).slice(0,20)
            })""")
            assert metrics["scroll"]<=metrics["width"],metrics
            assert not metrics["overflowing"],metrics
        assert_detail_fits()

        expect(page.locator("#issue-follow-form select[name=kind],#issue-follow-form select[name=area],#issue-follow-form select[name=assignee]")).to_have_count(0)
        modal=page.locator("#closure-modal")
        expect(modal).to_be_hidden()
        for target in ("Resuelta","Cerrada"):
            state.select_option(target)
            expect(modal).to_be_visible()
            expect(state).to_have_value(target)
            page.locator("#cancel-closure-modal").tap()
            expect(modal).to_be_hidden()
            expect(state).to_have_value("En atención")
        state.select_option("Resuelta")
        expect(modal).to_be_visible()
        expect(page.locator("[name=closure_client]")).to_have_value("pemex")
        expect(page.locator("[name=closure_resolver]")).to_have_value("1")
        expect(page.locator("[name=closure_area]")).to_have_value("area-0")
        expect(page.locator("[name=closure_classification]")).to_have_value("reportes")
        expect(page.locator("[name=closure_request_type]")).to_have_count(0)
        assert set(page.locator("[name=closure_solution] option").all_text_contents())=={"Seleccionar…","Interna","Cliente","Derechohabiente","Proveedor"}
        page.locator("[name=closure_solution]").select_option("solution-type-cliente")
        page.locator("#save-closure-modal").tap()
        expect(modal).to_be_hidden()
        expect(page.locator("#closure-summary")).to_be_visible()
        page.locator("#issue-follow-form button[value=send]").tap()
        expect(page.locator("#issue-follow-error")).to_contain_text("Escribe una respuesta")
        page.locator("#rich-reply-editor").fill("Respuesta de prueba")
        state.select_option("En atención")
        expect(page.locator("#closure-summary")).to_be_hidden()
        expect(page.locator("#issue-follow-form textarea[name=body]")).to_have_value("Respuesta de prueba")
        page.evaluate("""window.fetchOriginal=window.fetch;window.fetch=async (url, opts)=>{
          if(url==='/incidencias/9' && opts?.method==='POST'){
            window.resolutionSent=Object.fromEntries(opts.body);
            return new Response(JSON.stringify({error:'Conflicto de prueba'}),{status:409,headers:{'Content-Type':'application/json'}});
          }
          return window.fetchOriginal(url,opts);
        };""")
        page.locator("#issue-follow-form select[name=state]").select_option("Resuelta")
        page.locator("[name=closure_solution]").select_option("solution-type-cliente")
        page.locator("#save-closure-modal").tap()
        expect(modal).to_be_hidden()
        page.locator("#issue-follow-form input[type=file]").set_input_files({"name":"evidencia.txt","mimeType":"text/plain","buffer":b"prueba"})
        assert_detail_fits()
        page.locator("#issue-follow-form button[value=send]").tap()
        # A rejected request must retain confirmed classification and entered data.
        expect(page.locator("#issue-follow-error")).to_contain_text("Conflicto de prueba")
        expect(page.locator("#issue-follow-form textarea[name=body]")).to_have_value("Respuesta de prueba")
        assert page.locator("#issue-follow-form input[type=file]").evaluate("e=>e.files[0].name")=="evidencia.txt"
        assert page.evaluate("window.resolutionSent.body")=="Respuesta de prueba"
        assert page.evaluate("window.resolutionSent.cc_email")=="cc.prueba@example.test"
        assert page.evaluate("window.resolutionSent.closure_solution")=="solution-type-cliente"
        assert page.evaluate("window.resolutionSent.state")=="Resuelta"
        expect(page.locator("#issue-follow-form button[value=send]")).to_be_enabled()
        assert_detail_fits()
        page.evaluate("""window.fetch=async (url,opts)=>url==='/incidencias/9'&&opts?.method==='POST'
          ?new Response(JSON.stringify({ok:true,location:'/incidencias?resultado=resuelta&folio=9'}),{headers:{'Content-Type':'application/json'}})
          :window.fetchOriginal(url,opts);""")
        page.locator("#issue-follow-form button[value=send]").tap()
        page.wait_for_url("**/incidencias?resultado=resuelta&folio=9")
        # Exercise the actual mobile reassignment controls and JSON redirect using synthetic data.
        page.goto("https://desk.test/incidencias/9")
        state=page.locator("#issue-follow-form select[name=state]")
        area=page.locator('select[name=reassignment_area]')
        state.select_option(label="Reasignar")
        expect(area).to_be_visible()
        expect(area).to_have_attribute("required","")
        area.select_option("Redes Farmacia")
        page.route("**/incidencias/9", lambda route: route.fulfill(json=dict(ok=True,location="/incidencias?resultado=reasignada")) if route.request.method=="POST" else route.fallback())
        with page.expect_request(lambda request: request.method=="POST" and request.url.endswith("/incidencias/9")) as sent:
            page.get_by_role("button",name="Confirmar reasignación").tap()
        payload=sent.value.post_data or ""
        assert "reassignment_area" in payload and "Redes Farmacia" in payload and "reasignar" in payload
        page.wait_for_url("**/incidencias?resultado=reasignada")
        page.goto("https://desk.test/incidencias/nueva?cliente=pemex")
        expect(page.locator("#new-assignee")).to_be_disabled()
        page.locator("#new-area").select_option("Sistemas")
        expect(page.locator("#new-assignee option")).to_have_count(2)
        expect(page.locator("#new-assignee option").nth(1)).to_have_text("Ana Prueba · Desconectado")
        page.locator("#new-assignee").select_option("1")
        page.locator("#new-kind").select_option("prueba")
        expect(page.locator("#new-sla-status")).to_contain_text("2 horas")
        page.locator("#new-area").select_option("Redes Farmacia")
        expect(page.locator("#new-assignee")).to_be_disabled()
        expect(page.locator("#new-assignee")).to_have_value("")
        expect(page.locator("#new-kind")).to_be_disabled()
        expect(page.locator("#new-assignment-status")).to_contain_text("No hay usuarios")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.goto("https://desk.test/usuarios")
        expect(page.get_by_role("link",name="Carga masiva de usuarios")).to_have_attribute("href","/control-de-acceso/carga-masiva")
        expect(page.locator("#iam-rows tr")).to_have_count(1)
        page.locator("#iam-nav-filter").tap()
        expect(page.locator("#iam-filter-dialog")).to_be_visible()
        page.locator("#iam-search").fill("no existe")
        page.locator("#iam-filter-done").tap()
        expect(page.locator("#iam-empty")).to_be_visible()
        page.locator("#iam-nav-filter").tap()
        page.locator("#iam-reset").tap()
        page.locator("#iam-filter-done").tap()
        page.locator("#iam-nav-new").tap()
        expect(page.locator("#iam-drawer")).to_be_visible()
        expect(page.locator('[name="mfa_policy"]')).to_have_value("role")
        expect(page.locator("#iam-mfa-status")).to_contain_text("Solo contraseña")
        page.locator('[name="mfa_policy"]').select_option("enabled")
        expect(page.locator("#iam-mfa-confirm")).to_be_visible()
        expect(page.locator('[name="mfa_admin_password"]')).to_be_editable()
        page.locator('[name="mfa_policy"]').select_option("role")
        expect(page.locator("#iam-mfa-confirm")).to_be_hidden()
        page.locator('#iam-user-form [name="rol"]').select_option("Administrador")
        expect(page.locator("#iam-mfa-status")).to_contain_text("Solo contraseña")
        expect(page.locator("#iam-dept-hint")).to_be_visible()
        expect(page.locator("#iam-permission-hint")).to_contain_text("Heredar")
        expect(page.locator('[data-permission="manage"]')).to_be_enabled()
        expect(page.locator('[data-permission="manage"]')).to_have_value("inherit")
        page.locator('[data-permission="manage"]').select_option("0")
        expect(page.locator('[data-permission="manage"]')).to_have_value("0")
        page.locator('[data-permission="manage"]').select_option("inherit")
        assert not page.locator('#iam-user-form [name="departamento_id"]').evaluate("e => e.required")
        page.locator('#iam-user-form [name="rol"]').select_option("Usuario")
        expect(page.locator('[data-permission="manage"]')).to_be_enabled()
        expect(page.locator('[data-permission="manage"]')).to_have_value("inherit")
        assert page.locator('#iam-user-form [name="departamento_id"]').evaluate("e => e.required")
        page.locator("#iam-drawer [data-close]").first.tap()
        page.locator('[data-action="password"]').tap()
        expect(page.locator("#iam-password")).to_be_visible()
        page.locator('#iam-password [name="modo_password"][value="manual"]').check()
        expect(page.locator("#iam-password [data-manual]")).to_be_visible()
        page.locator("#iam-password [data-close]").first.tap()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.locator("#access-nav-toggle").tap()
        page.get_by_role("tab",name="Grupos",exact=True).tap()
        expect(page.locator("#catalog-content")).to_contain_text("Sistemas")
        page.get_by_role("tab",name="Prioridades y SLA",exact=True).tap()
        expect(page.locator("#catalog-content")).to_contain_text("Media")
        page.get_by_role("tab",name="Roles",exact=True).tap()
        expect(page.locator("#catalog-content")).to_contain_text("Reservado al administrador" if False else "Administración de seguridad")
        page.get_by_role("tab",name="Clientes",exact=True).tap()
        expect(page.locator("#catalog-content")).to_contain_text("Acceso global por rol")
        assert "tab=clientes" in page.url
        page.get_by_role("tab",name="Directorio de usuarios",exact=True).tap()
        expect(page.locator("#iam-directory")).to_be_visible()
        page.goto("https://desk.test/manuales")
        expect(page.locator("#acad-title svg")).to_be_visible()
        expect(page.locator("#acad-courses .acad-course")).to_have_count(1)
        page.get_by_role("button",name="Iniciar curso",exact=True).tap()
        expect(page.locator("#acad-classroom")).to_be_visible()
        expect(page.get_by_role("link",name="Descargar material")).to_be_visible()
        page.locator("#acad-done").tap()
        expect(page.locator("#acad-done")).to_have_text("Lección completada")
        page.locator("#acad-close").tap()
        expect(page.locator("#acad-global-label")).to_have_text("100% completado")
        page.get_by_role("button",name="+ Publicar manual",exact=True).tap()
        expect(page.locator("#acad-publish")).to_be_visible()
        page.locator("#acad-publish-close").tap()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.goto("https://desk.test/reportes")
        expect(page.locator("#bi-title svg")).to_be_visible()
        expect(page.locator("#bi")).to_have_attribute("data-bi-theme","light")
        expect(page.locator("#bi")).to_have_css("background-color","rgb(237, 244, 251)")
        expect(page.locator(".settings-tabs")).to_have_count(0)
        expect(page.locator(".bi-hero .bi-filter-rail")).to_be_visible()
        expect(page.locator(".bi-agent-legend")).to_contain_text("Resueltas / asignadas")
        top=page.locator('.bi-productivity-card[data-area="Sistemas"] [data-ranking="top"]')
        bottom=page.locator('.bi-productivity-card[data-area="Sistemas"] [data-ranking="bottom"]')
        expect(top.locator(".bi-productivity-agent")).to_have_count(4)
        expect(bottom.locator(".bi-productivity-agent")).to_have_count(4)
        expect(top.locator(".bi-agent-ratio").first).to_have_text("8 / 12")
        expect(top.locator(".bi-productivity-agent").first).to_have_attribute("aria-label",re.compile("8 resueltas / 12 asignadas"))
        expect(top.locator(".bi-productivity-rate").first).to_have_text(re.compile(r"66[.,]7%"))
        expect(top.locator(".bi-productivity-pending").first).to_have_text("P 4")
        expect(bottom.locator(".bi-productivity-agent").first).to_have_attribute("aria-label",re.compile("Diego.*0 resueltas / 8 asignadas"))
        expect(bottom.locator(".bi-productivity-rate").first).to_have_text("0%")
        expect(page.locator(".bi-general-agent")).to_have_count(4)
        expect(page.locator(".bi-productivity-head,#bi-productivity-next,#bi-productivity-prev,.bi-productivity-page")).to_have_count(0)
        expect(page.locator(".bi-productivity-card")).to_have_count(2)
        expect(top.locator(".bi-productivity-fill").first).to_have_attribute("style",re.compile(r"width:\s*66\.7%"))
        expect(bottom.locator(".bi-productivity-fill").first).to_have_attribute("style",re.compile(r"width:\s*0%"))
        expect(top.locator(".bi-productivity-track").first).to_be_visible()
        expect(page.locator('.bi-productivity-card[data-area="Sistemas"] .bi-area-rate')).to_contain_text("37.5%")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        expect(page.locator(".bi-logo-tile")).to_have_count(1)
        expect(page.locator(".bi-logo-tile")).to_have_attribute("aria-label",re.compile("PEMEX"))
        expect(page.locator(".bi-logo-tile small")).to_have_text(re.compile(r"100(?:[.,]0+)?%"))
        expect(page.locator("#bi-alt-operational")).not_to_contain_text("Sin cliente identificado")
        page.locator("#bi-customize").tap()
        expect(page.locator("#bi-custom-dialog")).to_be_visible()
        page.locator("#bi-theme").select_option("dark")
        page.locator("#bi-palette").select_option("aurora")
        page.get_by_label("Tipo de gráfica: Incidencias creadas y resueltas",exact=True).select_option("bar")
        page.get_by_label("Tamaño: Incidencias creadas y resueltas",exact=True).select_option("full")
        page.get_by_role("button",name="Bajar Incidencias creadas y resueltas",exact=True).tap()
        # Keep the test's existing KPI fixture valid.
        page.locator("#bi-custom-save").tap()
        expect(page.locator("#bi-custom-dialog")).not_to_be_visible()
        expect(page.locator("#bi")).to_have_attribute("data-bi-theme","dark")
        expect(page.locator("#bi")).to_have_css("background-color","rgb(8, 24, 44)")
        expect(page.locator("#bi")).to_have_attribute("data-bi-palette","aurora")
        expect(page.locator('[data-bi-widget="trend"]')).to_have_attribute("data-bi-width","full")
        assert page.evaluate("Chart.getChart(document.querySelector('#bi-chart-trend')).config.type")=="bar"
        expect(page.locator("#bi-widget-grid > article").first).to_have_attribute("data-bi-widget","states")
        page.reload()
        expect(page.locator("#bi")).to_have_attribute("data-bi-theme","dark")
        page.locator("#bi-customize").tap()
        page.locator("#bi-custom-reset").tap()
        page.locator("#bi-custom-save").tap()
        expect(page.locator("#bi")).to_have_attribute("data-bi-theme","light")
        expect(page.locator(".bi-extra")).not_to_have_attribute("open","")
        page.locator(".bi-extra > summary").tap()
        expect(page.locator('[data-bi-expand="states"]')).to_be_visible()
        page.locator('[data-bi-expand="states"]').tap()
        expect(page.locator("#bi-expanded-dialog")).to_be_visible()
        page.locator("#bi-expanded-close").tap()
        expect(page.locator("#bi-chart-states")).to_be_visible()
        # Both PDF entry points are intentional: the header and the delivery panel.
        for selector,fmt in (("#bi-delivery-xlsx","ejecutivo"),("#bi-print","pdf"),("#bi-delivery-pdf","pdf"),("#bi-delivery-zip","areas")):
            expect(page.locator(selector)).to_have_attribute("href",re.compile(r"entrega="+fmt+r"(?:&|$)"))
        expect(page.locator("#bi-print")).to_be_visible()
        page.locator("#bi-delivery-panel > summary").tap()
        expect(page.locator("#bi-delivery-pdf")).to_be_visible()
        expect(page.locator("#bi-delivery-xlsx")).to_be_visible()
        expect(page.locator("#bi-delivery-zip")).to_be_visible()
        page.locator("#bi-delivery-panel > summary").tap()
        assert page.evaluate("Boolean(window.Chart && Chart.getChart(document.querySelector('#bi-chart-states')))")
        # Direct periods, calendar range and two-minute refresh countdown.
        expect(page.locator('[data-bi-quick="cliente_operativo"]')).to_have_count(0)
        expect(page.locator('[data-bi-group="cliente"],[data-bi-group="cliente_operativo"]')).to_have_count(0)
        expect(page.locator('[data-bi-quick-period="month"]')).to_have_attribute("aria-pressed","true")
        expect(page.locator("#bi-clock")).to_have_text(re.compile(r"^(02:00|01:[0-5][0-9])$"))
        page.locator('[data-bi-quick-period="week"]').tap()
        expect(page.locator("#bi-range-label")).to_have_text("2026-11-23 — 2026-11-25")
        expect(page.locator("#bi-export")).to_have_attribute("href",re.compile("date_from=2026-11-23&date_to=2026-11-25"))
        page.locator('[data-bi-quick-period="day"]').tap()
        expect(page.locator("#bi-export")).to_have_attribute("href",re.compile("date_from=2026-11-25&date_to=2026-11-25"))
        expect(page.locator('[data-bi-quick-period="day"]')).to_have_attribute("aria-pressed","true")
        page.locator("#bi-calendar-open").tap()
        expect(page.locator("#bi-calendar-dialog")).to_be_visible()
        page.locator("#bi-calendar-from").fill("2026-11-10")
        page.locator("#bi-calendar-to").fill("2026-11-15")
        page.locator("#bi-calendar-apply").tap()
        expect(page.locator("#bi-calendar-dialog")).not_to_be_visible()
        expect(page.locator("#bi-export")).to_have_attribute("href",re.compile("date_from=2026-11-10&date_to=2026-11-15"))
        expect(page.locator("#bi-calendar-open")).to_have_class(re.compile("is-selected"))
        page.locator('[data-bi-quick-period="month"]').tap()
        expect(page.locator("#bi-export")).to_have_attribute("href",re.compile("date_from=2026-11-01&date_to=2026-11-25"))
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        expect(page.locator("#bi-filter-dialog")).not_to_be_visible()
        page.locator("#bi-filter-open").tap()
        expect(page.locator("#bi-filter-dialog")).to_be_visible()
        page.locator('[data-bi-group="area"] [data-bi-all]').tap()
        page.locator('[data-bi-group="prioridad"] [data-bi-all]').tap()
        expect(page.locator('[data-bi-filter="area"]:checked')).to_have_count(1)
        page.locator("#bi-filter-cancel").tap()
        expect(page.locator("#bi-filter-dialog")).not_to_be_visible()
        assert "area=" not in page.url and "prioridad=" not in page.url
        page.locator("#bi-filter-open").tap()
        expect(page.locator('[data-bi-filter="area"]:checked')).to_have_count(0)
        page.locator('[data-bi-group="area"] [data-bi-all]').tap()
        page.locator('[data-bi-group="prioridad"] [data-bi-all]').tap()
        page.locator("#bi-filter-apply").tap()
        expect(page.locator("#bi-filter-dialog")).not_to_be_visible()
        expect(page.locator("#bi-filter-count")).to_have_text("2")
        expect(page.locator("#bi-export")).to_have_attribute("href",re.compile("area=Sistemas.*prioridad=Alta"))
        page.locator("#bi-filter-open").tap()
        page.locator("#bi-reset").tap()
        page.locator("#bi-filter-apply").tap()
        expect(page.locator("#bi-filter-count")).not_to_be_visible()
        page.locator(".bi-states .bi-chart-data summary").tap()
        page.locator("#bi-alt-states button").first.tap()
        expect(page.locator("#bi-drill")).to_contain_text("Nueva")
        expect(page.locator("#bi-export")).to_have_attribute("href",__import__("re").compile("estado=Nueva"))
        expect(page.locator("#bi-tickets a")).to_have_attribute("href","/incidencias/9")
        page.locator('#bi-explorer-panel summary').tap()
        page.locator('#bi-pivot-table button').first.tap()
        expect(page.locator('#bi-detail-scope')).to_contain_text('PEMEX')
        expect(page.locator('#bi-export')).to_have_attribute("href",re.compile("pivot_a=PEMEX"))
        page.locator('#bi-pivot-clear').tap()
        expect(page.locator('#bi-pivot-clear')).to_be_hidden()
        page.locator('#bi-ticket-search').fill('no existe')
        expect(page.locator('#bi-tickets a')).to_have_count(0)
        page.locator('#bi-ticket-search').fill('')
        expect(page.locator('#bi-tickets a')).to_have_count(1)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        # Isolate desktop rendering from the long mobile session to release browser resources.
        page.close()
        browser.close()
        browser=getattr(playwright,engine).launch()
        # The activity dashboard must fit real desktop viewports without clipping.
        for width,height in ((1024,768),(1280,720),(1366,768),(1920,1080)):
            fit=browser.new_page(viewport={"width":width,"height":height},service_workers="block",reduced_motion="reduce")
            fit.route("**/*",serve)
            fit.goto("https://desk.test/")
            expect(fit.locator("#mp-content")).to_be_visible()
            expect(fit.locator("#mp-period-label")).to_have_text("Hoy")
            fit.evaluate("document.fonts.ready")
            for period in ("Hoy","Últimos 7 días","Mes actual"):
                expect(fit.locator("#mp-period-label")).to_have_text(period)
                sizes=fit.evaluate("""() => {
                    const root=document.querySelector('#home-panel'), main=root.closest('main');
                    const nodes=[...root.querySelectorAll('.sdesk-kpi-card,.mp-kpis article,.mp-chart,#my-performance #mp-content > .mp-footnote,#mp-period')];
                    return {document:document.documentElement.scrollHeight,body:document.body.scrollHeight,viewport:innerHeight,
                        mainScroll:main.scrollHeight,mainClient:main.clientHeight,rootBottom:root.getBoundingClientRect().bottom,
                        outside:nodes.filter(n=>{let r=n.getBoundingClientRect();return r.bottom>innerHeight+2||r.top<0||r.right>innerWidth+2}).map(n=>n.className||n.id),
                        clipped:nodes.filter(n=>n.scrollHeight>n.clientHeight+2).map(n=>n.className||n.id),
                        geometry:[...root.querySelectorAll('.sdesk-panel-head,.sdesk-kpi-grid,.mp-head,#mp-status,.mp-kpis,.mp-charts,.mp-canvas,.mp-ring,.mp-legend,.mp-risk,#my-performance #mp-content > .mp-footnote')].map(n=>({name:n.className||n.id,top:Math.round(n.getBoundingClientRect().top),height:Math.round(n.getBoundingClientRect().height)}))};
                }""")
                assert sizes["document"]<=height+2 and sizes["body"]<=height+2 and sizes["rootBottom"]<=height+2 and not sizes["outside"] and not sizes["clipped"] and sizes["mainScroll"]<=sizes["mainClient"]+2,(engine,width,height,period,sizes)
                fit.locator("#mp-period").click()
            fit.locator("#mp-values-open").click()
            expect(fit.locator("#mp-values-dialog")).to_be_visible()
            expect(fit.locator("#mp-values")).to_contain_text("09/12")
            fit.locator("#mp-values-close").click()
            expect(fit.locator("#mp-values-dialog")).to_be_hidden()
            fit.get_by_role("tab",name="Programador").click()
            expect(fit.locator("#home-panel")).to_be_hidden()
            fit.get_by_role("tab",name="Panel de información").click()
            expect(fit.locator("#mp-content")).to_be_visible()
            print(f"ACTIVITY_FIT_OK {engine} {width}x{height}",flush=True)
            fit.close()
        desktop=browser.new_page(viewport={"width":1720,"height":864},service_workers="block",reduced_motion="reduce")
        desktop.route("**/*",serve)
        for width,height in ((1366,768),(1720,864)):
            desktop.set_viewport_size({"width":width,"height":height})
            desktop.goto("https://desk.test/incidencias/9")
            expect(desktop.locator(".issue-history")).to_be_visible()
            expect(desktop.locator(".module-menu-main a[data-menu-key=tareas]")).to_have_attribute("href","/?tab=tareas")
            assert desktop.locator(".sdp-request-card").bounding_box()["y"] < desktop.locator(".issue-history").bounding_box()["y"]
            assert desktop.locator(".issue-follow-form").bounding_box()["y"] > desktop.locator(".sdp-request-card").bounding_box()["y"]
            assert desktop.locator(".sdp-props-col").bounding_box()["x"] > desktop.locator(".sdp-main-col").bounding_box()["x"]
            desktop.locator(".issue-history summary").first.click()
            expect(desktop.locator(".sdesk-history-body")).to_be_visible()
            for label in ("En atención","Resuelta"):
                desktop.locator("#issue-follow-form select[name=state]").select_option(label)
                if label=="Resuelta":
                    expect(desktop.locator("#closure-modal")).to_be_visible()
                    expect(desktop.locator("[name=closure_solution]")).to_be_in_viewport()
                    desktop.locator("#cancel-closure-modal").click()
                for selector in ("#issue-follow-form button[value=send]","#rich-reply-editor"):
                    control=desktop.locator(selector)
                    control.scroll_into_view_if_needed()
                    expect(control).to_be_in_viewport()
                assert desktop.evaluate("document.documentElement.scrollWidth <= innerWidth+2")
        desktop.set_viewport_size({"width":1720,"height":864})
        desktop.goto("https://desk.test/proyectos?all=1")
        expect(desktop.locator(".project-card-item")).to_have_count(10)
        expect(desktop.locator(".project-card-item .project-card-top svg").first).to_be_visible()
        expect(desktop.get_by_role("link",name="Mesa de ayuda por correo",exact=True)).to_have_count(0)
        expect(desktop.get_by_role("link",name="Mesa de ayuda pública",exact=True)).to_have_count(0)
        assert desktop.locator(".project-card-item[href='/proyectos/17'],.project-card-item[href='/proyectos/18']").count()==0
        # Internal projects remain available to administrative membership management.
        expect(desktop.locator("#client-editor select[name=project] option[value='17']")).to_have_count(1)
        expect(desktop.locator("#client-editor select[name=project] option[value='18']")).to_have_count(1)
        assert desktop.locator(".project-card-item").evaluate_all("els=>els.every(e=>e.getBoundingClientRect().bottom<=innerHeight&&e.getBoundingClientRect().right<=innerWidth)")
        assert desktop.evaluate("document.documentElement.scrollWidth <= innerWidth")
        desktop.locator(".project-card-item").first.click()
        expect(desktop.locator(".project-detail-info")).to_contain_text("Ana Prueba")
        expect(desktop.locator(".project-detail-info")).to_contain_text("Soporte")
        # Mock the platform's badging API; validate set and clear, not OS rendering.
        desktop.add_init_script("""(() => {
            Object.defineProperty(navigator,'setAppBadge',{configurable:true,value:async n=>{window.__appBadge=n;}});
            Object.defineProperty(navigator,'clearAppBadge',{configurable:true,value:async ()=>{window.__appBadge=0;}});
        })()""")
        badge_count=[3]
        def badge_feed(route):
            route.fulfill(json=dict(count=badge_count[0],latest="new_issue:9:1795450000" if badge_count[0] else "",direct=0,new_issue=9))
        desktop.route("**/notificaciones/contador",badge_feed)
        desktop.goto("https://desk.test/incidencias")
        desktop.wait_for_function("window.__appBadge===3")
        expect(desktop.locator("[data-notice-count]")).to_have_text("3")
        badge_count[0]=0
        desktop.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        desktop.wait_for_function("window.__appBadge===0")
        expect(desktop.locator("[data-notice-count]")).to_be_hidden()
        desktop.unroute("**/notificaciones/contador",badge_feed)
        rail=desktop.locator(".module-menu")
        # The current desktop layout fixes the document and scrolls only the table.
        desktop.evaluate("""() => {
            const pane=document.querySelector('.triage-scroll');
            const sample=document.createElement('div');sample.id='test-scroll-content';
            sample.style.height='2400px';pane.append(sample);pane.scrollTop=900;
        }""")
        desktop.wait_for_function("document.querySelector('.triage-scroll').scrollTop > 500")
        assert desktop.evaluate("window.scrollY===0")
        assert rail.evaluate("e=>Math.abs(e.getBoundingClientRect().top)<2")
        assert rail.evaluate("e=>Math.abs(e.getBoundingClientRect().bottom-innerHeight)<2")
        util=rail.locator(".module-menu-utilities")
        # The rail has intentional bottom padding. Verify alignment to the
        # content box, not an arbitrary distance from the border box.
        rail_position=util.evaluate("""e=>{
            const nav=e.closest('nav'),s=getComputedStyle(nav);
            return {gap:nav.getBoundingClientRect().bottom-e.getBoundingClientRect().bottom,
                padding:parseFloat(s.paddingBottom)+parseFloat(s.borderBottomWidth)};
        }""")
        assert abs(rail_position["gap"]-rail_position["padding"])<2,rail_position
        assert util.locator("a[aria-label='Abrir Callmed']").bounding_box()["y"]>util.locator("a[aria-label='Configuraciones']").bounding_box()["y"]>util.locator(".notice-bell").bounding_box()["y"]
        expect(util.locator(".notice-bell")).to_be_in_viewport()
        util.locator(".notice-bell").click()
        expect(util.locator(".notice-dropdown")).to_be_visible()
        expect(util.locator("[data-issue-sound]")).to_be_visible()
        assert util.locator(".notice-dropdown").evaluate("e=>{const r=e.getBoundingClientRect();return r.left>=0&&r.right<=innerWidth&&r.bottom<=innerHeight&&r.top>=0}")
        desktop.keyboard.press("Escape")
        expect(util.locator(".notice-dropdown")).to_be_hidden()
        desktop.evaluate("document.getElementById('test-scroll-content').remove();document.querySelector('.triage-scroll').scrollTop=0")
        expect(desktop.locator("html")).to_have_attribute("data-theme","light")
        expect(desktop.locator("#filters-modal")).to_be_hidden()
        expect(desktop.locator("#quick-search")).to_be_visible()
        assert desktop.locator(".triage-scroll").evaluate("e=>e.getBoundingClientRect().top")<250
        desktop.locator("#quick-search").fill("no existe")
        desktop.locator("#quick-search").press("Enter")
        expect(desktop.locator("#count")).to_have_text("Mostrando 0 de 0 incidencias")
        desktop.locator("#open-filters").click()
        desktop.locator("#modal-reset").click()
        desktop.locator("#apply-filters").click()
        expect(desktop.locator("#count")).to_have_text("Mostrando 1–1 de 1 incidencias · Página 1 de 1")
        assert desktop.evaluate("document.documentElement.scrollWidth <= innerWidth")
        desktop.locator("tr[data-id] .subject").hover()
        expect(desktop.locator("#triage-preview")).to_be_visible()
        expect(desktop.locator("#triage-preview-text")).to_contain_text("Descripción de prueba")
        desktop.keyboard.press("Escape")
        expect(desktop.locator("#triage-preview")).to_be_hidden()
        expect(desktop.locator("html")).to_have_attribute("data-theme","light")
        desktop.locator("#triage").screenshot(path=f"screenshots/{engine}-incidencias-compacta-light.png",animations="disabled",timeout=60000)
        desktop.locator("#open-filters").click()
        expect(desktop.locator("#filters-modal")).to_be_visible()
        desktop.locator("#filters-modal").screenshot(path=f"screenshots/{engine}-filtros-modal.png",animations="disabled",timeout=60000)
        desktop.keyboard.press("Escape")
        expect(desktop.locator("#filters-modal")).to_be_hidden()
        desktop.goto("https://desk.test/incidencias?multi=1",wait_until="domcontentloaded")
        expect(desktop.locator("#count")).to_have_text("Mostrando 1–3 de 3 incidencias · Página 1 de 1")
        expect(desktop.locator("tr[data-estatus=Cerrada]")).to_have_count(0)
        desktop.locator('tr[data-id="9"] .incident-row-check').check()
        expect(desktop.locator("#incident-selected-count")).to_have_text("1 seleccionadas")
        assert desktop.locator("#select-visible-incidents").evaluate("e=>e.indeterminate")
        desktop.locator("#select-visible-incidents").check()
        expect(desktop.locator(".incident-row-check:checked")).to_have_count(3)
        expect(desktop.locator('tr[data-id="12"]')).to_have_count(0)
        desktop.locator("#open-filters").click()
        desktop.locator('select[data-filter=estatus]').select_option("Cerrada")
        desktop.locator("#apply-filters").click()
        expect(desktop.locator("#count")).to_have_text("Mostrando 1–1 de 1 incidencias · Página 1 de 1")
        expect(desktop.locator("tr[data-estatus=Cerrada]")).to_be_visible()
        expect(desktop.locator(".incident-row-check:checked")).to_have_count(0)
        desktop.locator("#select-visible-incidents").check()
        expect(desktop.locator(".incident-row-check:checked")).to_have_count(1)
        desktop.locator("#delete-incident-selection").click()
        expect(desktop.locator("#incident-delete-dialog")).to_be_visible()
        expect(desktop.locator("#incident-delete-list li")).to_have_text("#PEXINS-00012 · Cerrada")
        # The current confirmation dialog submits the selection, reason and
        # count itself; test the actual HTTP contract using an intercepted request.
        expect(desktop.locator("#confirm-incident-delete")).to_be_enabled()
        captured=[]
        def reject_delete(route):
            captured.append(route.request.post_data_json)
            assert route.request.headers.get("x-csrftoken")=="test"
            route.fulfill(status=409,json={"error":"Conflicto simulado; no se eliminó ninguna incidencia."})
        desktop.route("**/api/admin/incidencias/eliminar-seleccion",reject_delete)
        desktop.locator("#confirm-incident-delete").click()
        expect(desktop.locator("#incident-delete-error")).to_contain_text("Conflicto simulado")
        assert captured==[dict(selection=[dict(id=12,version=1795450000,folio="#PEXINS-00012",state="Cerrada")],reason="Eliminación desde bandeja",confirmation="ELIMINAR 1")],captured
        expect(desktop.locator("tr[data-id='12']")).to_be_visible()
        desktop.unroute("**/api/admin/incidencias/eliminar-seleccion",reject_delete)
        desktop.locator("#cancel-incident-delete-bottom").click()
        expect(desktop.locator("#incident-delete-dialog")).to_be_hidden()
        desktop.locator("#reset").click()
        expect(desktop.locator(".incident-row-check:checked")).to_have_count(0)
        desktop.locator("#open-filters").click()
        desktop.locator('select[data-filter=area]').select_option("CAT")
        desktop.locator('select[data-filter=estatus]').select_option("En atención")
        desktop.locator("#apply-filters").click()
        expect(desktop.locator("#count")).to_have_text("Mostrando 1–1 de 1 incidencias · Página 1 de 1")
        expect(desktop.locator("tr[data-id]")).to_have_count(1)
        expect(desktop.locator("tr[data-id='10']")).to_be_visible()
        expect(desktop.locator("#filter-count")).to_have_text("2")
        desktop.locator("#open-filters").click()
        expect(desktop.locator('select[data-filter=area]')).to_have_value("CAT")
        desktop.locator('select[data-filter=prioridad]').select_option("Alta")
        desktop.locator("#apply-filters").click()
        expect(desktop.locator("#count")).to_have_text("Mostrando 0 de 0 incidencias")
        desktop.locator("#open-filters").click()
        desktop.locator('select[data-filter=area]').select_option("__all__")
        desktop.locator("#cancel-filters").click()
        expect(desktop.locator("#count")).to_have_text("Mostrando 0 de 0 incidencias")
        desktop.locator("#reset").click()
        expect(desktop.locator("#count")).to_have_text("Mostrando 1–3 de 3 incidencias · Página 1 de 1")
        desktop.goto("https://desk.test/roles",wait_until="domcontentloaded")
        expect(desktop.get_by_role("heading",name="Centro de administración IAM",exact=True)).to_be_visible()
        expect(desktop.locator('[name=perm_resolve]')).to_have_value("1")
        desktop.locator("#permission-search").fill("resolver")
        expect(desktop.locator("[data-permission-row]:visible")).to_have_count(1)
        desktop.locator("#permission-search").fill("")
        desktop.locator('[data-permission-all="0"]').click()
        expect(desktop.locator('[name=perm_resolve]')).to_have_value("0")
        desktop.locator('a[href="/roles?kind=user"]').click()
        expect(desktop.locator('[name=perm_resolve]')).to_have_value("0")
        desktop.locator('[data-permission-all="inherit"]').click()
        expect(desktop.locator('[name=perm_resolve]')).to_have_value("inherit")
        desktop.locator('a[href="/roles?kind=department"]').click()
        expect(desktop.locator('[name=perm_resolve]')).to_have_value("0")
        expect(desktop.locator('#department-delegations')).to_be_visible()
        expect(desktop.locator('[name=area_2]')).to_have_value("0")
        desktop.locator('[name=area_2]').select_option("1")
        desktop.locator("#permission-search").fill("farmacia")
        expect(desktop.locator('#department-delegations')).to_be_visible()
        desktop.locator("#permission-search").fill("")
        expect(desktop.locator('[name=area_2]')).to_have_value("1")
        desktop.locator(".permissions-page").screenshot(path=f"screenshots/{engine}-roles-permisos.png",animations="disabled",timeout=60000)
        desktop.set_viewport_size({"width":390,"height":844})
        assert desktop.evaluate("document.documentElement.scrollWidth <= innerWidth")
        expect(desktop.locator("#permission-search")).to_be_visible()
        desktop.locator("#sdesk-profile-trigger").click()
        expect(desktop.locator("#sdesk-profile-menu")).to_be_visible()
        expect(desktop.locator("#sdesk-profile-menu .account-key")).to_have_attribute("href","/control-de-acceso/clave")
        expect(desktop.locator("#sdesk-profile-menu .account-admin")).to_be_visible()
        expect(desktop.get_by_role("button",name="Cerrar sesión",exact=True)).to_be_visible()
        desktop.keyboard.press("Escape")
        expect(desktop.locator("#sdesk-profile-menu")).to_be_hidden()
        desktop.get_by_role("link",name="Configuraciones",exact=True).click()
        expect(desktop.get_by_role("heading",name="Configuración General",exact=True)).to_be_visible()
        desktop.locator('.uw-orbit[href="/ayuda"]').click()
        expect(desktop.get_by_role("heading",name="Centro de ayuda",exact=True)).to_be_visible()
        desktop.locator("#help-search").fill("responsable")
        expect(desktop.locator("#help-sla")).to_be_hidden()
        desktop.locator("#help-search").fill("")
        desktop.locator("#help-question").fill("¿Cómo asigno una incidencia?")
        desktop.locator("#help-send").click()
        expect(desktop.locator(".help-answer")).to_contain_text("Elige el responsable autorizado.")
        expect(desktop.locator(".help-answer script")).to_have_count(0)
        desktop.locator(".help-answer a").click()
        expect(desktop.locator("#help-asignacion")).to_have_attribute("open","")
        assert desktop.evaluate("document.documentElement.scrollWidth <= innerWidth")
        desktop.locator("#help-clear").click()
        expect(desktop.locator(".help-answer")).to_have_count(0)
        desktop.locator(".help-center").screenshot(path=f"screenshots/{engine}-centro-ayuda.png",animations="disabled",timeout=60000)
        for width,height,count in ((1280,720,6),(1366,768,6),(1920,1080,6)):
            desktop.set_viewport_size({"width":width,"height":height})
            desktop.goto("https://desk.test/reportes")
            expect(desktop.locator("#bi-productivity-panel")).to_be_visible()
            expect(desktop.locator(".bi-productivity-card")).to_have_count(count)
            expect(desktop.locator(".bi-logo-tile")).to_have_count(7)
            expect(desktop.locator(".bi-state-chip")).to_have_count(6)
            # All essential blocks must be in view, with realistic six areas and seven clients.
            expect(desktop.locator(".settings-tabs")).to_have_count(0)
            expect(desktop.locator(".bi-rank-top")).to_have_count(count)
            expect(desktop.locator(".bi-rank-bottom")).to_have_count(count)
            expect(desktop.locator(".bi-rank-top .bi-productivity-agent")).to_have_count(count*4)
            expect(desktop.locator(".bi-rank-bottom .bi-productivity-agent")).to_have_count(count*4)
            expect(desktop.locator(".bi-general-agent")).to_have_count(4)
            for selector in ("#bi-kpis","#bi-productivity-panel","#bi-clients-overview","#bi-general-top","#bi-state-ribbon","#bi-executive",".bi-extra > summary"):
                bounds=desktop.locator(selector).evaluate("(el)=>({top:el.getBoundingClientRect().top,bottom:el.getBoundingClientRect().bottom,viewport:innerHeight})")
                assert bounds["top"]>=0 and bounds["bottom"]<=bounds["viewport"],(engine,width,height,selector,bounds)
            assert desktop.evaluate("document.documentElement.scrollWidth <= innerWidth")
            expect(desktop.locator(".bi-productivity-head,#bi-productivity-next,#bi-productivity-prev,.bi-productivity-page")).to_have_count(0)
            expect(desktop.locator(".bi-productivity-fill")).to_have_count(48)
            expect(desktop.locator(".bi-area-rate-track")).to_have_count(6)
            assert desktop.locator(".bi-productivity-track").evaluate_all("(els)=>els.every(e=>e.getBoundingClientRect().width>=10)")
            print(f"BI_OVERVIEW_FIT_OK {engine} {width}x{height}",flush=True)
            desktop.screenshot(path=f"screenshots/{engine}-bi-fit-{width}x{height}.png",animations="disabled",timeout=60000)
        desktop.close()
        browser.close()

