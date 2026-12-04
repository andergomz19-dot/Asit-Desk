"""Render the production templates with fixtures and exercise mobile layouts."""
from pathlib import Path
import re
from urllib.parse import urlsplit

from jinja2 import Environment, FileSystemLoader, select_autoescape
from playwright.sync_api import expect, sync_playwright

templates = Environment(loader=FileSystemLoader("templates"), autoescape=select_autoescape())
templates.filters["fecha"] = str
context = dict(
    user=dict(name="Ana Prueba", role="Técnico", id=1),
    permissions=dict(reports=True, slack=True, manage=True,state=True,admin_global=True,admin_catalogs=True,admin_mail=True,admin_projects=True,admin_academy=True,admin_security=True,admin_bulk=True,admin_delete=True,admin_status=True,admin_import=True), portal_widgets=True, admin=True,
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


def serve(route):
    path = urlsplit(route.request.url).path
    if path in ("/", "/proyectos"):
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
        options=[dict(key=k,label=l,icon=i,url="/") for k,l,i in [("inicio","Inicio","inicio"),("solicitudes","Mis solicitudes","incidencias"),("programador","Programador","calendar-days"),("reportes","Reportes","bi"),("soluciones","Soluciones","academy")]]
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
    elif path in ("/reportes","/api/reportes/bi-data"):
        from urllib.parse import parse_qs
        filters=dict(date_from="2026-11-01",date_to="2026-11-23",cliente=[],area=[],responsable=[],prioridad=[],estado=[],sla=[],drill_date="",drill_type="")
        filters.update({k:v if isinstance(filters[k],list) else v[-1] for k,v in parse_qs(urlsplit(route.request.url).query).items() if k in filters})
        data=dict(filters=filters,today="2026-11-23",kpis=[dict(key="total",label="Solicitudes totales",value=1,delta=1,relative=None)],options=dict(clientes=[["c:pemex","PEMEX"],["c:nafin","Nacional Financiera"]],areas=["Sistemas"],responsables=[["1","Ana"]],prioridades=["Alta"]),
            charts=dict(trend=dict(labels=["2026-11-23"],created=[1],resolved=[0]),states=dict(labels=["Nueva"],values=[1]),clients=dict(labels=["PEMEX","Nacional Financiera"],ids=["c:pemex","c:nafin"],values=[1,0]),sla=dict(labels=["Sistemas"],green=[1],yellow=[0],red=[0],neutral=[0])),
            ranking=[],tickets=[dict(id=9,folio="INC-9",title="Prueba",client="Proyecto prueba",area="Sistemas",state="Nueva",priority="Alta",sla="En tiempo",tone="green",assigned="Ana")],measured=1,unknown_creation=0,unknown_mttr=0)
        if path.startswith("/api/"):
            route.fulfill(json=data)
        else:
            route.fulfill(body=templates.get_template("reportes.html").render(path=path,bi=data,activity=[],users=[],offset=0,more=False,**context),content_type="text/html")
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
                  actor=1,kpis=dict(active=1,online=1,temporary=0,inactive=0,departments=1,clients=1))
        if path.startswith("/api/"):
            data["users"][0]["active"]=1
            route.fulfill(json=dict(directory=data,departments=[dict(id=1,name="Sistemas",description="",leader_name=None,color="#2563eb",members=1,tickets=0,active=1)],priorities=[dict(name="Media",weight=2,color="#ca8a04",active=1,is_default=1,sla_value=None,sla_unit=None)],roles=[dict(name="Administrador",members=1,description="",permissions={"manage":True},active=1,protected=True)],permissions=data["permissions"]))
        else:
            route.fulfill(body=templates.get_template("usuarios.html").render(path=path,iam=data,csrf="test",**context),content_type="text/html")
    elif path == "/incidencias":
        data=dict(context,issues=context["all_issues"],schedule_kinds={},visible_ids={9},csrf="test",
                  area_colors={"sistemas":"#2563eb","cat":"#0d9488","redes":"#ea580c"},directory=dict(users={"Sistemas":[dict(id="2",name="Agente desconectado",project="7",presence="offline"),dict(id="3",name="Agente de otro proyecto",project="8",presence="online")]},areas=["SISTEMAS","CAT"],labels=dict(offline="Desconectado",online="En línea"),admin=True),
                  presence={},staff_names={"1":"Ana Prueba"},query={},created={},manage=True,requester_names={9:"María Pérez"})
        if urlsplit(route.request.url).query=="multi=1":
            first=context["all_issues"][0]
            extra=[dict(first,id=10,folio="#PEXINS-00010",title="Soporte CAT",area="CAT",state="En atención",priority="Media"),
                   dict(first,id=11,folio="#PEXINS-00011",title="Soporte redes",area="REDES",state="Nueva",priority="Alta"),
                   dict(first,id=12,folio="#PEXINS-00012",title="Cierre CAT",area="CAT",state="Cerrada",priority="Alta")]
            data.update(issues=[first,*extra],visible_ids={9,10,11,12})
        route.fulfill(body=templates.get_template("incidencias.html").render(**data),content_type="text/html")
    elif path=="/incidencias/9":
        item=dict(context["all_issues"][0],state="En atención",folio="00009",kind="reportes",area="Sistemas",reported="Solicitante")
        catalog=dict(clients={"pemex":"PEMEX"},people=[dict(id=1,name="Ana Prueba")],areas=[dict(code="area-0",name="Sistemas")],solutions=[dict(code="solution-type-"+v.lower(),name=v) for v in ("Interna","Cliente","Derechohabiente","Proveedor")],classifications=[dict(code="reportes",name="Reportes",project=None,areas=["Sistemas"])])
        data=dict(context,item=item,manage=True,can_chat=True,attached=[],history=[],mail=None,reassignment_areas=["Redes Farmacia","Redes Personas Morales"],cc_available=True,has_notification_email=True,requester_name="María Pérez",requester_email="maria@example.test",deliveries=[],draft={},saved=False,has_draft=False,saved_files=[],templates={},classification=dict(area="Sistemas",kind="reportes"),selected_type=dict(duration=1,unit="días"),closure_data=catalog,closure_record={},sla={},project_client=lambda name:None,csrf="test")
        route.fulfill(body=templates.get_template("detalle.html").render(path=path,**data),content_type="text/html")
    elif path=="/incidencias/9/cc-sugerencias":
        assert route.request.method == "GET"
        route.fulfill(json={"suggestions":[{"name":"Contacto de prueba","email":"cc.prueba@example.test"}]})
    elif path=="/incidencias/9/quick-update":
        payload=route.request.post_data_json
        if payload["campo"]=="estatus":
            assert payload==dict(campo="estatus",valor="En espera",version=1795450000)
            route.fulfill(json=dict(area="SISTEMAS",responsable="1",estatus="En espera",prioridad="Alta",kind="Reportes",version=1795450000))
        else:
            assert payload==dict(campo="area",valor="CAT",version=1795450000)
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
        browser = getattr(playwright, engine).launch()
        for path, view in [("/", "resumen"), ("/proyectos", "proyectos")]:
            # Fresh browser per view to release decoded images and compositor resources.
            page = browser.new_page(**playwright.devices[device], service_workers="block", reduced_motion="reduce")
            page.route("**/*", serve)
            print(f"Testing {engine}: {view}", flush=True)
            page.goto("https://desk.test" + path)
            if view == "resumen":
                entry = page.get_by_role("navigation", name="Navegación principal").get_by_role("link", name="Mis solicitudes")
                expect(entry).to_have_attribute("title", "Mis solicitudes")
                menu = entry.locator("xpath=ancestor::nav")
                assert not menu.locator(".module-menu-main").inner_text().strip()
                assert menu.locator(".module-menu-main a").evaluate_all("els=>els.map(e=>e.getAttribute('aria-label'))")==["Inicio","Mis solicitudes","Programador","Reportes","Soluciones"]
                expect(page.locator("[data-home-tabs]")).to_have_class("home-tabs icon-submenu")
                assert not page.locator("[data-home-tabs]").inner_text().strip()
                expect(page.locator("body>.asit-topbar .profile-link")).to_be_visible()
                expect(page.locator("body>.asit-topbar button[aria-label='Cerrar sesión']")).to_be_visible()
                assert page.locator("body>.asit-topbar [data-theme],body>.asit-topbar .notice-menu,body>.asit-topbar a[href*='callmed.mx']").count()==0
                expect(menu.locator(".module-menu-utilities [data-theme]")).to_be_visible()
                expect(menu.locator(".module-menu-utilities a[aria-label='Abrir Callmed']")).to_have_attribute("href","https://admin.callmed.mx/Home.aspx")
                expect(menu.locator(".notice-bell")).to_be_visible()
                settings_link=menu.locator(".module-menu-utilities a[aria-label='Configuraciones']")
                expect(settings_link).to_be_visible()
                assert menu.locator(".module-menu-main a[aria-label='Configuraciones']").count()==0
                assert menu.locator(".notice-bell").bounding_box()["x"]<settings_link.bounding_box()["x"]<menu.locator("button[data-theme]").bounding_box()["x"]
                page.evaluate("document.querySelector('main').style.minHeight='2400px'")
                page.evaluate("window.scrollTo(0,700)")
                page.wait_for_function("window.scrollY > 500")
                assert menu.evaluate("e=>Math.abs(e.getBoundingClientRect().top-document.querySelector('.asit-topbar').getBoundingClientRect().bottom)<2")
                expect(menu.locator(".module-menu-utilities [data-theme]")).to_be_in_viewport()
                page.evaluate("window.scrollTo(0,0); document.querySelector('main').style.minHeight=''")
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
                expect(page.locator("button[data-theme] .asit-art-sun-moon")).to_be_visible()
                expect(entry.locator(".asit-hex-incidencias")).to_be_visible()
                assert entry.locator(".asit-hex").evaluate("e => getComputedStyle(e).backgroundImage.includes('asit-icono-v3-incidencias.webp')")
                entry.focus()
                expect(page.locator(".menu-tooltip")).to_have_text("Mis solicitudes")
                expect(page.locator(".menu-tooltip")).to_be_visible()
                entry.press("Escape")
                expect(page.locator(".menu-tooltip")).to_be_hidden()
                assert page.locator("[data-home-tabs] button").count() == 6
                assert page.locator(".activity-kpis article").count() == 16
                assert page.locator("#home-panel table").count()==0
                expect(page.locator("[data-kpi=total] [data-kpi-value]")).to_have_text("1")
                page.locator("[data-kpi=total]").tap()
                expect(page.locator("#dashboard-drill")).to_be_visible()
                expect(page.locator(".dashboard-result")).to_have_count(1)
                expect(page.locator(".dashboard-result")).to_have_attribute("href","/incidencias/9")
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
                expect(page.locator(".project-card-item .asit-hex-pemex")).to_be_visible()
                assert abs(page.locator(".project-card-item .asit-hex-pemex").bounding_box()["width"]-62.4)<1
                expect(page.locator(".project-card-item")).to_have_text("Proyecto de prueba")
                assert page.locator(".project-card-item p,.project-card-item small,.project-code-badge").count()==0
                assert not page.locator(".project-management").evaluate("e=>e.open")
                assert page.locator(".project-card-item .asit-hex-pemex").evaluate("e => getComputedStyle(e).backgroundImage.includes('asit-art-1.webp')")
                settings=page.get_by_role("navigation",name="Secciones de Configuraciones")
                expect(settings).to_be_visible()
                expect(settings.get_by_role("link",name="Proyectos / clientes")).to_have_attribute("aria-current","page")
                expect(settings.get_by_role("link",name="Usuarios y equipos")).to_have_attribute("href","/usuarios")
                assert settings.locator("img,svg").count()==0
                assert not settings.inner_text().strip()
                expect(settings.get_by_role("link",name="Personalizar menú lateral")).to_have_attribute("href","/menu-lateral")
                expect(page.get_by_role("navigation",name="Navegación principal").get_by_role("link",name="Configuraciones")).to_be_visible()
            for theme in ("dark", "light"):
                if page.locator("html").get_attribute("data-theme") != theme:
                    page.locator("button[data-theme]").tap()
                expect(page.locator("html")).to_have_attribute("data-theme", theme)
                # Independientes: decodificación, proporción y asignación en ambos temas.
                checks = {"configuracion":"configuracion","incidencias":"incidencias","calendar-days":"programador","bi":"reportes","users":"usuarios","list-checks":"personalizar-menu","files":"plantillas"}
                results = page.evaluate("""async checks => {
                    const results = {};
                    for (const [key,name] of Object.entries(checks)) {
                        const e = document.createElement('span');
                        e.className = 'asit-art asit-art-' + key;
                        document.body.append(e);
                        try {
                            const s = getComputedStyle(e);
                            const url = '/static/asit-icono-v3-' + name + '.webp';
                            const img = new Image();
                            img.src = url;
                            await img.decode();
                            results[key] = s.backgroundImage.includes(url) && s.backgroundSize === '100% 100%' && s.backgroundPosition === '50% 50%' && img.naturalWidth === 512 && img.naturalHeight === 512;
                        } finally { e.remove(); }
                    }
                    return results;
                }""", checks)
                assert all(results.values()), (engine,theme,results)
                if view == "proyectos":
                    for label,name in [("Usuarios y equipos","usuarios"),("Personalizar menú lateral","personalizar-menu"),("Plantillas","plantillas"),("Reportes","reportes")]:
                        icon=settings.get_by_role("link",name=label,exact=True).locator(".asit-art")
                        assert icon.evaluate("(e,n)=>getComputedStyle(e).backgroundImage.includes('/static/asit-icono-v3-'+n+'.webp')",name),label
                # Las capturas deben ser deterministas incluso con efectos luminosos.
                print(f"Screenshot {engine}: {view} / {theme}", flush=True)
                page.screenshot(path=f"screenshots/{engine}-{view}-{theme}.png", full_page=True, scale="css",
                                animations="disabled", timeout=60000)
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
        assert json.loads(page.locator("[name=menu_order]").input_value())==["solicitudes","inicio","programador","soluciones"]
        page.goto("https://desk.test/incidencias")
        expect(page.locator("#open-filters .asit-art-filter")).to_be_visible()
        assert page.locator("#open-filters .asit-art-filter").evaluate("e=>getComputedStyle(e).width")=="16px"
        row=page.locator("tr[data-id]")
        expect(page.locator("#triage th")).to_have_count(9)
        expect(page.locator("#triage th [data-sort=solicitante]")).to_contain_text("Solicitante")
        expect(row.locator(".triage-requester")).to_have_text("María Pérez")
        expect(page.locator("#select-visible-incidents")).to_be_visible()
        expect(row.locator(".incident-row-check")).to_have_count(1)
        expect(row.locator("button[data-cell=estatus]")).to_have_count(1)
        expect(row.locator("[data-cell=estatus]")).to_be_visible()
        row.locator("button[data-cell=estatus]").tap()
        page.get_by_role("button",name="En espera",exact=True).tap()
        page.get_by_role("button",name="Guardar ➔").tap()
        expect(row).to_have_attribute("data-estatus","En espera")
        page.goto("https://desk.test/incidencias")
        expect(page.locator("#filters-modal")).to_be_hidden()
        page.locator("#open-filters").tap()
        expect(page.locator("#filters-modal")).to_be_visible()
        expect(page.locator('[data-filter=area][value="CAT"]')).to_be_visible()
        page.locator('[data-filter=area][value="CAT"]').check()
        expect(page.locator("#count")).to_have_text("Mostrando 1 de 1 incidencias")
        page.locator("#cancel-filters").tap()
        expect(page.locator("#filters-modal")).to_be_hidden()
        row.locator(".triage-preview-trigger").tap()
        expect(page.locator("#triage-preview")).to_be_visible()
        expect(page.locator("#triage-preview-text")).to_contain_text("<etiqueta> Texto literal.")
        expect(page.locator("#triage-preview-text etiqueta")).to_have_count(0)
        page.locator("#triage-preview-close").tap()
        expect(page.locator("#triage-preview")).to_be_hidden()
        expect(page.locator("tr[data-id]")).to_have_count(1)
        row.locator("[data-cell=responsable]").tap()
        expect(page.locator("#choices")).to_contain_text("Agente desconectado")
        expect(page.locator("#choices")).not_to_contain_text("Agente de otro proyecto")
        page.locator("#dismiss").tap()
        department=row.locator("[data-cell=area]")
        expect(department).to_have_css("border-top-color","rgb(37, 99, 235)")
        department.tap()
        page.get_by_role("button",name="CAT",exact=True).tap()
        expect(row).to_have_attribute("data-area","SISTEMAS")
        page.get_by_role("button",name="Guardar ➔").tap()
        expect(row).to_have_attribute("data-area","CAT")
        expect(department).to_have_text("CAT")
        expect(department).to_have_css("border-top-color","rgb(13, 148, 136)")
        expect(row.locator("[data-cell=responsable]")).to_have_text("Sin asignar")
        row.locator("[data-cell=responsable]").tap()
        expect(page.locator("#choices")).to_contain_text("No hay responsables activos")
        expect(page.locator("#choices a")).to_have_attribute("href","/usuarios")
        page.locator("#dismiss").tap()
        page.locator("#open-filters").tap()
        page.locator('[data-filter=area][value="SISTEMAS"]').check()
        page.locator("#apply-filters").tap()
        expect(page.locator("#filters-modal")).to_be_hidden()
        expect(page.locator("#filter-count")).to_have_text("1")
        expect(page.locator("#count")).to_have_text("Mostrando 0 de 1 incidencias")
        page.get_by_role("button",name="Limpiar filtros").tap()
        page.locator("#open-filters").tap()
        expect(page.locator('[data-filter=area]:checked')).to_have_count(0)
        page.locator("#group").select_option("area")
        page.locator("#apply-filters").tap()
        expect(page.locator(".group-title")).to_have_text("CAT (1)")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.goto("https://desk.test/incidencias/9")
        expect(page.locator(".issue-detail-layout")).to_be_visible()
        expect(page.locator(".issue-detail-summary")).to_contain_text("María Pérez")
        expect(page.locator(".issue-detail-summary")).to_contain_text("maria@example.test")
        for selector,label in ((".issue-request-body h2","Solicitud original"),(".issue-follow-form h2","Responder"),(".issue-history h2","Historial de la incidencia")):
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
        expect(trigger.get_by_text("Respuestas rápidas",exact=True)).to_be_visible()
        icon=trigger.locator(".issue-quick-icon")
        assert icon.bounding_box()["width"]==32 and icon.bounding_box()["height"]==32
        expect(quick_templates.locator("select")).to_be_hidden()
        trigger.tap()
        expect(quick_templates.locator("select")).to_be_visible()
        trigger.tap()
        expect(trigger.get_by_text("Respuestas rápidas",exact=True)).to_be_visible()
        cc=page.locator("#issue-cc-email")
        expect(cc).to_have_attribute("type","email")
        expect(cc).to_have_attribute("data-cc-url","/incidencias/9/cc-sugerencias")
        cc.fill("cc")
        expect(page.get_by_role("option",name="Contacto de prueba · cc.prueba@example.test")).to_be_visible()
        cc.press("ArrowDown")
        cc.press("Enter")
        expect(cc).to_have_value("cc.prueba@example.test")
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
                overflowing: [...document.querySelectorAll('main .issue-detail-layout *')].filter(e=>{
                    const r=e.getBoundingClientRect();return r.width && (r.right>innerWidth+1 || r.left < -1);
                }).map(e=>({tag:e.tagName,cls:e.className,right:e.getBoundingClientRect().right})).slice(0,20)
            })""")
            assert metrics["scroll"]<=metrics["width"],metrics
            assert not metrics["overflowing"],metrics
        assert_detail_fits()

        expect(page.locator("#issue-follow-form select[name=kind],#issue-follow-form select[name=area],#issue-follow-form select[name=assignee]")).to_have_count(0)
        expect(page.locator("#closure-inline")).to_be_hidden()
        expect(page.locator("#closure-dialog")).to_have_count(0)
        for target in ("Resuelta","Cerrada"):
            page.locator("#issue-follow-form select[name=state]").select_option(target)
            expect(page.locator("#closure-inline")).to_be_visible()
            expect(page.locator("#issue-follow-form select[name=state]")).to_have_value(target)
        expect(page.locator("[name=closure_client]")).to_have_value("pemex")
        expect(page.locator("[name=closure_resolver]")).to_have_value("1")
        expect(page.locator("[name=closure_area]")).to_have_value("area-0")
        expect(page.locator("[name=closure_classification]")).to_have_value("reportes")
        expect(page.locator("[name=closure_request_type]")).to_have_count(0)
        assert set(page.locator("[name=closure_solution] option").all_text_contents())=={"Seleccionar…","Interna","Cliente","Derechohabiente","Proveedor"}
        page.locator("#issue-follow-form textarea[name=body]").fill("Respuesta de prueba")
        page.locator("#issue-follow-form select[name=state]").select_option("En atención")
        expect(page.locator("#closure-inline")).to_be_hidden()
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
        page.locator("#issue-follow-form input[type=file]").set_input_files({"name":"evidencia.txt","mimeType":"text/plain","buffer":b"prueba"})
        assert_detail_fits()
        page.locator("#issue-follow-form button[value=send]").tap()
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
        expect(page.locator("#bulk-users")).to_be_visible()
        expect(page.locator("#iam-rows tr")).to_have_count(1)
        page.locator("#iam-search").fill("no existe")
        expect(page.locator("#iam-empty")).to_be_visible()
        page.locator("#iam-reset").tap()
        page.locator("#iam-new").tap()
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
        expect(page.locator("#iam-permission-hint")).to_contain_text("todos los permisos")
        expect(page.locator('[data-permission="manage"]')).to_be_disabled()
        expect(page.locator('[data-permission="manage"]')).to_have_value("1")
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
        page.get_by_role("tab",name="Departamentos",exact=True).tap()
        expect(page.locator("#catalog-content")).to_contain_text("Sistemas")
        page.get_by_role("tab",name="Prioridades y SLA",exact=True).tap()
        expect(page.locator("#catalog-content")).to_contain_text("Media")
        page.get_by_role("tab",name="Roles y permisos",exact=True).tap()
        expect(page.locator("#catalog-content")).to_contain_text("Reservado al administrador" if False else "Administración de seguridad")
        page.get_by_role("tab",name="Usuario ↔ Clientes",exact=True).tap()
        expect(page.locator("#catalog-content")).to_contain_text("Acceso global por rol")
        assert "tab=clientes" in page.url
        page.get_by_role("tab",name="Directorio de usuarios",exact=True).tap()
        expect(page.locator("#iam-directory")).to_be_visible()
        page.goto("https://desk.test/manuales")
        expect(page.locator("#acad-title .asit-hex-academy")).to_be_visible()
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
        expect(page.locator("#bi-title .asit-hex-bi")).to_be_visible()
        expect(page.locator("#bi-chart-states")).to_be_visible()
        assert page.evaluate("Boolean(window.Chart && Chart.getChart(document.querySelector('#bi-chart-states')))")
        expect(page.locator("#bi-filter-dialog")).not_to_be_visible()
        page.locator("#bi-filter-open").tap()
        expect(page.locator("#bi-filter-dialog")).to_be_visible()
        page.locator('[data-bi-group="cliente"] [data-bi-all]').tap()
        expect(page.locator('[data-bi-filter="cliente"]:checked')).to_have_count(2)
        page.locator("#bi-filter-cancel").tap()
        expect(page.locator("#bi-filter-dialog")).not_to_be_visible()
        assert "cliente=" not in page.url
        page.locator("#bi-filter-open").tap()
        expect(page.locator('[data-bi-filter="cliente"]:checked')).to_have_count(0)
        page.locator('[data-bi-group="cliente"] [data-bi-all]').tap()
        page.locator("#bi-filter-apply").tap()
        expect(page.locator("#bi-filter-dialog")).not_to_be_visible()
        expect(page.locator("#bi-filter-count")).to_have_text("2")
        expect(page.locator("#bi-export")).to_have_attribute("href",__import__("re").compile("cliente=c%3Apemex.*cliente=c%3Anafin"))
        page.locator("#bi-filter-open").tap()
        page.locator("#bi-reset").tap()
        page.locator("#bi-filter-apply").tap()
        expect(page.locator("#bi-filter-count")).not_to_be_visible()
        page.locator(".bi-states .bi-chart-data summary").tap()
        page.locator("#bi-alt-states button").first.tap()
        expect(page.locator("#bi-drill")).to_contain_text("Nueva")
        expect(page.locator("#bi-export")).to_have_attribute("href",__import__("re").compile("estado=Nueva"))
        expect(page.locator("#bi-tickets a")).to_have_attribute("href","/incidencias/9")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        # Isolate desktop rendering from the long mobile session to release browser resources.
        page.close()
        browser.close()
        browser=getattr(playwright,engine).launch()
        desktop=browser.new_page(viewport={"width":1720,"height":864},service_workers="block",reduced_motion="reduce")
        desktop.route("**/*",serve)
        desktop.goto("https://desk.test/proyectos?all=1")
        expect(desktop.locator(".project-card-item")).to_have_count(10)
        assert abs(desktop.locator(".project-card-item .asit-hex-pemex").first.bounding_box()["width"]-80.6)<1
        expect(desktop.get_by_role("link",name="Mesa de ayuda por correo",exact=True)).to_have_count(0)
        expect(desktop.get_by_role("link",name="Mesa de ayuda pública",exact=True)).to_have_count(0)
        assert desktop.locator(".project-card-item[href='/proyectos/17'],.project-card-item[href='/proyectos/18']").count()==0
        # Internal projects remain available to administrative membership management.
        expect(desktop.locator(".project-management select[name=project] option[value='17']")).to_have_count(1)
        expect(desktop.locator(".project-management select[name=project] option[value='18']")).to_have_count(1)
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
        badge_count[0]=5
        desktop.evaluate("window.dispatchEvent(new Event('focus'))")
        desktop.wait_for_function("window.__appBadge===5")
        expect(desktop.locator("[data-notice-count]")).to_have_text("5")
        badge_count[0]=0
        desktop.evaluate("window.dispatchEvent(new Event('online'))")
        desktop.wait_for_function("window.__appBadge===0")
        expect(desktop.locator("[data-notice-count]")).to_be_hidden()
        desktop.unroute("**/notificaciones/contador",badge_feed)
        # A public page of the same origin must not call clearAppBadge.
        guest=browser.new_page(service_workers="block")
        guest.route("**/badge-public-fixture",lambda r:r.fulfill(
            body='<body><script src="/static/desk.js"></script></body>',content_type="text/html"))
        guest.route("**/static/desk.js",serve)
        guest.add_init_script("navigator.clearAppBadge=async()=>{window.__guestCleared=true;}")
        guest.goto("https://desk.test/badge-public-fixture")
        guest.wait_for_function("typeof refreshNotices==='function'")
        assert guest.evaluate("window.__guestCleared") is None
        guest.close()
        rail=desktop.locator(".module-menu")
        desktop.evaluate("document.querySelector('main').style.minHeight='2400px';window.scrollTo(0,900)")
        desktop.wait_for_function("window.scrollY > 500")
        assert rail.evaluate("e=>Math.abs(e.getBoundingClientRect().top-document.querySelector('.asit-topbar').getBoundingClientRect().bottom)<2")
        assert rail.evaluate("e=>Math.abs(e.getBoundingClientRect().bottom-innerHeight)<2")
        util=rail.locator(".module-menu-utilities")
        assert util.evaluate("e=>Math.abs(e.getBoundingClientRect().bottom-e.closest('nav').getBoundingClientRect().bottom)<12")
        assert util.locator("a[aria-label='Abrir Callmed']").bounding_box()["y"]>util.locator("button[data-theme]").bounding_box()["y"]>util.locator("a[aria-label='Configuraciones']").bounding_box()["y"]>util.locator(".notice-bell").bounding_box()["y"]
        expect(util.locator(".notice-bell")).to_be_in_viewport()
        util.locator(".notice-bell").click()
        expect(util.locator(".notice-dropdown")).to_be_visible()
        expect(util.locator("[data-issue-sound]")).to_be_visible()
        assert util.locator(".notice-dropdown").evaluate("e=>{const r=e.getBoundingClientRect();return r.left>=0&&r.right<=innerWidth&&r.bottom<=innerHeight&&r.top>=0}")
        desktop.keyboard.press("Escape")
        expect(util.locator(".notice-dropdown")).to_be_hidden()
        desktop.evaluate("window.scrollTo(0,0);document.querySelector('main').style.minHeight=''")
        expect(desktop.locator("html")).to_have_attribute("data-theme","light")
        expect(desktop.locator("#filters-modal")).to_be_hidden()
        assert desktop.locator("#triage-controls").evaluate("e=>e.getBoundingClientRect().height")==0
        assert desktop.locator(".triage-scroll").evaluate("e=>e.getBoundingClientRect().top")<250
        desktop.locator("#open-filters").click()
        expect(desktop.locator("#filters-modal")).to_be_visible()
        desktop.locator("#search").fill("no existe")
        desktop.locator("#apply-filters").click()
        expect(desktop.locator("#count")).to_have_text("Mostrando 0 de 1 incidencias")
        desktop.locator("#open-filters").click()
        desktop.locator("#modal-reset").click()
        desktop.locator("#apply-filters").click()
        expect(desktop.locator("#count")).to_have_text("Mostrando 1 de 1 incidencias")
        assert desktop.evaluate("document.documentElement.scrollWidth <= innerWidth")
        desktop.locator("tr[data-id] .subject").hover()
        expect(desktop.locator("#triage-preview")).to_be_visible()
        expect(desktop.locator("#triage-preview-text")).to_contain_text("Descripción de prueba")
        desktop.keyboard.press("Escape")
        expect(desktop.locator("#triage-preview")).to_be_hidden()
        desktop.locator("button[data-theme]").click()
        desktop.reload(wait_until="domcontentloaded",timeout=60000)
        expect(desktop.locator("html")).to_have_attribute("data-theme","dark")
        desktop.locator("#triage").screenshot(path=f"screenshots/{engine}-incidencias-compacta-dark.png",animations="disabled",timeout=60000)
        desktop.locator("button[data-theme]").click()
        expect(desktop.locator("html")).to_have_attribute("data-theme","light")
        desktop.locator("#triage").screenshot(path=f"screenshots/{engine}-incidencias-compacta-light.png",animations="disabled",timeout=60000)
        desktop.locator("#open-filters").click()
        expect(desktop.locator("#filters-modal")).to_be_visible()
        desktop.locator("#filters-modal").screenshot(path=f"screenshots/{engine}-filtros-modal.png",animations="disabled",timeout=60000)
        desktop.keyboard.press("Escape")
        expect(desktop.locator("#filters-modal")).to_be_hidden()
        desktop.goto("https://desk.test/incidencias?multi=1",wait_until="domcontentloaded")
        expect(desktop.locator("#count")).to_have_text("Mostrando 3 de 4 incidencias")
        expect(desktop.locator("tr[data-estatus=Cerrada]")).to_be_hidden()
        desktop.locator('tr[data-id="9"] .incident-row-check').check()
        expect(desktop.locator("#incident-selected-count")).to_have_text("1 seleccionadas")
        assert desktop.locator("#select-visible-incidents").evaluate("e=>e.indeterminate")
        desktop.locator("#select-visible-incidents").check()
        expect(desktop.locator(".incident-row-check:checked")).to_have_count(3)
        expect(desktop.locator('tr[data-id="12"] .incident-row-check')).not_to_be_checked()
        desktop.locator("#open-filters").click()
        desktop.locator('[data-filter=estatus][value="Cerrada"]').check()
        desktop.locator("#apply-filters").click()
        expect(desktop.locator("#count")).to_have_text("Mostrando 1 de 4 incidencias")
        expect(desktop.locator("tr[data-estatus=Cerrada]")).to_be_visible()
        expect(desktop.locator(".incident-row-check:checked")).to_have_count(0)
        desktop.locator("#select-visible-incidents").check()
        expect(desktop.locator(".incident-row-check:checked")).to_have_count(1)
        desktop.locator("#delete-incident-selection").click()
        expect(desktop.locator("#incident-delete-dialog")).to_be_visible()
        expect(desktop.locator("#incident-delete-list li")).to_have_text("#PEXINS-00012 · Cerrada")
        expect(desktop.locator("#confirm-incident-delete")).to_be_disabled()
        desktop.locator("#incident-delete-reason").fill("Prueba sintética")
        desktop.locator("#incident-delete-confirm").fill("ELIMINAR 1")
        expect(desktop.locator("#confirm-incident-delete")).to_be_enabled()
        desktop.locator("#cancel-incident-delete-bottom").click()
        expect(desktop.locator("#incident-delete-dialog")).to_be_hidden()
        desktop.locator("#reset").click()
        expect(desktop.locator(".incident-row-check:checked")).to_have_count(0)
        desktop.locator("#open-filters").click()
        desktop.locator('[data-filter=area][value="SISTEMAS"]').check()
        desktop.locator('[data-filter=area][value="CAT"]').check()
        desktop.locator('[data-filter=estatus][value="Nueva"]').check()
        desktop.locator('[data-filter=estatus][value="En atención"]').check()
        desktop.locator("#apply-filters").click()
        expect(desktop.locator("#count")).to_have_text("Mostrando 2 de 4 incidencias")
        expect(desktop.locator("tr[data-id]:visible")).to_have_count(2)
        expect(desktop.locator("#filter-count")).to_have_text("4")
        desktop.locator("#open-filters").click()
        expect(desktop.locator('[data-filter=area]:checked')).to_have_count(2)
        desktop.locator('[data-filter=prioridad][value="Alta"]').check()
        desktop.locator("#apply-filters").click()
        expect(desktop.locator("#count")).to_have_text("Mostrando 1 de 4 incidencias")
        desktop.locator("#open-filters").click()
        desktop.locator('[data-filter-group=area] [data-check-none]').click()
        desktop.locator("#cancel-filters").click()
        expect(desktop.locator("#count")).to_have_text("Mostrando 1 de 4 incidencias")
        desktop.locator("#reset").click()
        expect(desktop.locator("#count")).to_have_text("Mostrando 3 de 4 incidencias")
        desktop.goto("https://desk.test/roles",wait_until="domcontentloaded")
        expect(desktop.get_by_role("heading",name="Roles y tipos de usuario")).to_be_visible()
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
        desktop.locator('a[aria-label="Centro de ayuda IA"]').click()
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
        desktop.close()
        browser.close()

