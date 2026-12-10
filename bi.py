"""BI sobre el alcance de proyectos autorizado; sin cifras simuladas."""
import io
import re
from collections import Counter,defaultdict
from datetime import date,datetime,timedelta
from zoneinfo import ZoneInfo
from urllib.parse import parse_qs,urlencode
from openpyxl import Workbook
from openpyxl.styles import Font,PatternFill
from openpyxl.utils import get_column_letter
from clients import CLIENTS,project_client
import sla_catalog
import bi_explorer as explorer
import bi_dashboard as dashboard

TZ=ZoneInfo("America/Mexico_City")
TERMINAL=("Resuelta","Cerrada")
STATES=("Nueva","En atención","En espera","Escalada","Resuelta","Cerrada")
ADVANCED={"cliente_operativo":"operational_client","clasificacion":"classification","solucion":"solution","canal":"channel","tipo":"request_type","resolutor":"resolved_by","antiguedad":"age_group","proyecto":"project_name","asignado":"assigned"}
MULTI=("cliente","area","responsable","prioridad","estado","sla","productividad",*ADVANCED)
PRODUCTIVITY_LABELS={"assigned":"Asignadas","final":"Finalizadas","pending":"Pendientes","resolved":"Resueltas"}

def productivity_matches(row,key):
    if key=="assigned":return bool(row["assignee"])
    if key=="final":return row["state"] in TERMINAL
    if key=="pending":return row["state"] not in TERMINAL
    if key=="resolved":return row["state"]=="Resuelta"
    return False

def client_productivity(rows):
    groups={}
    for row in rows:
        name=row["operational_client"]
        counts=groups.setdefault(name,dict(total=0,**{k:0 for k in PRODUCTIVITY_LABELS}))
        counts["total"]+=1
        for key in PRODUCTIVITY_LABELS:counts[key]+=int(productivity_matches(row,key))
    labels=sorted(groups,key=lambda name:(name=="Sin cliente identificado",-groups[name]["total"],name.casefold()))
    return dict(labels=labels,**{k:[groups[name][k] for name in labels] for k in PRODUCTIVITY_LABELS})
METRICS={"total":"Solicitudes totales","open":"Incidencias pendientes","resolution":"Porcentaje de incidencias resueltas","sla":"Incidencias atendidas a tiempo (%)","mttr":"Tiempo promedio de resolución","risk":"Críticas o sin asignar"}

def day(ts):
    return datetime.fromtimestamp(ts,TZ).date() if ts is not None else None

def filters(env,now,notice):
    query=parse_qs(env.get("QUERY_STRING",""))
    keys=("date_from","date_to",*MULTI,"drill_date","drill_type",*explorer.DEFAULTS)
    result={k:(list(dict.fromkeys(v for v in query.get(k,[]) if v)) if k in MULTI else query.get(k,[""])[-1]) for k in keys}
    if any(len(v)>200 for values in result.values() for v in (values if isinstance(values,list) else [values])) or any(len(result[k])>100 for k in MULTI):
        raise notice("Filtro demasiado largo.")
    today=day(now)
    try:
        start=date.fromisoformat(result["date_from"]) if result["date_from"] else today.replace(day=1)
        end=date.fromisoformat(result["date_to"]) if result["date_to"] else today
        if start.year<2000 or end>today or end<start or (end-start).days>366:
            raise ValueError()
        if result["drill_date"]:
            date.fromisoformat(result["drill_date"])
    except ValueError:
        raise notice("Selecciona un periodo válido de hasta 367 días, sin fechas futuras.")
    if any(v not in PRODUCTIVITY_LABELS for v in result["productividad"]):
        raise notice("Selecciona una categoría de productividad válida.")
    result.update(date_from=start.isoformat(),date_to=end.isoformat())
    for k,v in explorer.DEFAULTS.items():
        if not result[k]:result[k]=v
    if result["pivot_selected"] not in ("","1") or result["date_basis"] not in ("created","resolved","updated") or result["pivot_row"] not in explorer.DIMENSIONS or result["pivot_col"] not in explorer.DIMENSIONS or result["pivot_metric"] not in explorer.MEASURES or result["pivot_row"]==result["pivot_col"]:
        raise notice("Selecciona dimensiones diferentes y un indicador válido.")
    if any(v not in STATES for v in result["estado"]) or any(v not in ("green","yellow","red","neutral") for v in result["sla"]) or any(v not in {"c:"+k for k in CLIENTS} for v in result["cliente"]) or result["drill_type"] not in ("","created","resolved"):
        raise notice("Filtro de exploración inválido.")
    return result,start,end

def supervisor_area(db,uid):
    import routing_policy
    return routing_policy.actor_department(db,uid) if routing_policy.actor_role(db,uid)=="Supervisor" else None

def records(db,uid,admin,now):
    import routing_policy
    predicate,args=routing_policy.issue_scope(db,uid,admin)
    # Reporting scope is deliberately narrower than operational ticket permissions.
    if routing_policy.actor_role(db,uid)=="Supervisor":
        own=supervisor_area(db,uid)
        if not own:
            predicate,args="1=0",()
        else:
            aliases=(own,"CAT","Atención a Clientes (CAT)") if sla_catalog.normalized_area(own)=="cat" else (own,)
            area_expr="COALESCE(CASE WHEN i.state IN ('Resuelta','Cerrada') THEN NULLIF((SELECT clx.area_name FROM issue_closure clx WHERE clx.issue=i.id),'') END,(SELECT cx.area FROM issue_class cx WHERE cx.issue=i.id),'')"
            predicate+=" AND LOWER(TRIM("+area_expr+")) IN ("+",".join("LOWER(?)" for _ in aliases)+")"
            args=(*args,*aliases)
    scope=" WHERE "+predicate
    rows=db.rows("""SELECT i.id,i.project,i.title,i.state,i.priority,i.assignee,i.updated,p.name AS project_name,
        COALESCE(ic.client,pc.client) AS client_key,f.folio,COALESCE(c.area,'') AS area,
        u.name AS assigned,u.department AS assigned_area,r.uid AS resolver,v.name AS resolved_by,v.department AS resolver_area,
        s.area_assigned_at,s.sla_due_at,s.sla_completed_at,s.yellow_percent,s.resolved_at,s.kind,
        e.created,cl.client AS close_client,cl.area_name AS close_area,cl.resolver AS close_resolver,cl.resolver_name AS close_resolver_name,cl.stamp AS close_stamp,
        COALESCE(cc.name,c.kind,'') AS classification_name,cl.solution_name,cl.request_type,
        CASE WHEN EXISTS(SELECT 1 FROM zoho_imports zi WHERE zi.issue=i.id) THEN 'Importación Zoho' WHEN ot.issue IS NOT NULL THEN 'Correo Outlook' WHEN pr.issue IS NOT NULL THEN 'Portal público' ELSE 'Portal / otro origen' END AS channel
        FROM issues i JOIN projects p ON p.id=i.project
        LEFT JOIN issue_clients ic ON ic.issue=i.id LEFT JOIN project_clients pc ON pc.project=i.project
        LEFT JOIN issue_folios f ON f.issue=i.id LEFT JOIN issue_class c ON c.issue=i.id
        LEFT JOIN users u ON u.id=i.assignee LEFT JOIN resolutions r ON r.issue=i.id LEFT JOIN users v ON v.id=r.uid
        LEFT JOIN issue_closure cl ON cl.issue=i.id
        LEFT JOIN classification_catalog cc ON cc.code=c.kind
        LEFT JOIN outlook_threads ot ON ot.issue=i.id
        LEFT JOIN public_reports pr ON pr.issue=i.id
        LEFT JOIN issue_sla s ON s.issue=i.id
        LEFT JOIN (SELECT issue,MIN(stamp) AS created FROM events GROUP BY issue) e ON e.issue=i.id"""+scope+" ORDER BY i.id",*args)
    # Recuperar última transición registrada para cierres anteriores a la migración SLA.
    history={}
    reopened=Counter()
    for e in db.rows("""SELECT e.issue,e.body,e.stamp FROM events e JOIN issues i ON i.id=e.issue"""+scope+
        (" AND " if scope else " WHERE ")+"e.body LIKE ? ORDER BY e.stamp,e.id",*args,"Estado:%"):
        m=re.fullmatch(r"Estado: (.+) → (.+)",e["body"].splitlines()[0])
        if m and m[1] in STATES and m[2] in STATES:
            if m[2] in TERMINAL:
                history.setdefault(e["issue"],e["stamp"])
            else:
                if m[1] in TERMINAL:reopened[e["issue"]]+=1
                history.pop(e["issue"],None)
    out=[]
    for r in rows:
        t=dict(r);terminal=t["state"] in TERMINAL
        key=t["close_client"] if terminal else None
        # Only terminal tickets with an official client recorded at closure count by client.
        t["client"]=CLIENTS.get(key,"Sin cliente de cierre")
        t["client_group"]="c:"+key if key in CLIENTS else ""
        operational=key if key in CLIENTS else t["client_key"] or project_client(t["project_name"])
        t["operational_client"]=CLIENTS.get(operational,"Sin cliente identificado")
        t["classification"]=t["classification_name"] or "Sin clasificación"
        t["solution"]=t["solution_name"] if terminal and t["solution_name"] else "Sin solución registrada"
        t["request_type"]=t["request_type"] if terminal and t["request_type"] else "Sin tipo registrado"
        t["reopened"]=reopened[t["id"]]
        if terminal and t["close_resolver"]:
            t["resolver"]=t["close_resolver"];t["resolved_by"]=t["close_resolver_name"];t["resolver_area"]=t["close_area"]
        t["area"]=(t["close_area"] if terminal else None) or t["area"] or "Sin área"
        t["assigned"]=t["assigned"] or "Sin asignar"
        t["resolved"]=(t["resolved_at"] or history.get(t["id"]) or t["close_stamp"]) if terminal else None
        clock=dict(t)
        if not t["sla_completed_at"] and terminal:
            clock["sla_due_at"]=None
        result=sla_catalog.evaluate(clock if clock["yellow_percent"] is not None else {},r["area"],t["state"],now)
        t["tone"]=result["tone"];t["sla_label"]=result["label"]
        t["mttr"]=round((t["resolved"]-t["created"])/3600,2) if t["resolved"] is not None and t["created"] is not None and t["resolved"]>=t["created"] else None
        t["folio"]=t["folio"] or "INC-"+str(t["id"]).zfill(4)
        t["resolved_by"]=t["resolved_by"] if terminal and t["resolved_by"] else "Sin resolución atribuida"
        t["sla_group"]={"green":"Verde","yellow":"Amarillo","red":"Rojo","neutral":"Sin SLA evaluable"}[t["tone"]]
        t["age_hours"]=round((now-t["created"])/3600,2) if not terminal and t["created"] is not None and now>=t["created"] else None
        h=t["age_hours"]
        t["age_group"]="No activa" if terminal else "Sin fecha" if h is None else "Menos de 24 h" if h<24 else "1–3 días" if h<72 else "3–7 días" if h<168 else "7 días o más"
        a=t["area_assigned_at"]
        t["assignment_hours"]=round((a-t["created"])/3600,2) if a is not None and t["created"] is not None and a>=t["created"] else None
        t["month"]=day(t["created"]).strftime("%Y-%m") if t["created"] is not None else "Sin fecha"
        out.append(t)
    return out

def selected(rows,f):
    def matches(key,*values):
        return not f[key] or any(v in f[key] for v in values)
    return [r for r in rows if
        matches("cliente",r["client_group"]) and matches("area",r["area"]) and
        matches("responsable",str(r["assignee"] or 0),str(r["resolver"] or 0)) and
        matches("prioridad",r["priority"]) and matches("estado",r["state"]) and matches("sla",r["tone"]) and
        (not f.get("productividad") or any(productivity_matches(r,k) for k in f["productividad"])) and
        all(matches(k,explorer.dim(r,field)) for k,field in ADVANCED.items())]

def cohort(rows,start,end,basis="created"):
    return [r for r in rows if r[basis] is not None and start<=day(r[basis])<=end]

def avg(values):
    return round(sum(values)/len(values),2) if values else None

def pct(n,d):
    return round(n*100/d,1) if d else None

def metrics(rows):
    active=[r for r in rows if r["state"] not in TERMINAL]
    measured=[r for r in rows if r["tone"]!="neutral"]
    return dict(total=len(rows),open=len(active),resolution=pct(len(rows)-len(active),len(rows)),
        sla=pct(sum(r["tone"]=="green" for r in measured),len(measured)),
        mttr=avg([r["mttr"] for r in rows if r["mttr"] is not None]),
        risk=sum(r["priority"]=="Crítica" or not r["assignee"] for r in active))

def ranking(rows):
    people={}
    def person(key,name,area):
        return people.setdefault(key,dict(name=name,area=area or "Sin departamento",assigned=0,assigned_final=0,resolved=0,times=[],sla=[]))
    for r in rows:
        if r["assignee"]:
            p=person(r["assignee"],r["assigned"],r["assigned_area"]);p["assigned"]+=1
            p["assigned_final"]+=int(r["state"] in TERMINAL)
        if r["state"] in TERMINAL and r["resolver"]:
            p=person(r["resolver"],r["resolved_by"] or "Sin nombre",r["resolver_area"]);p["resolved"]+=1
            if r["mttr"] is not None:p["times"].append(r["mttr"])
            if r["tone"]!="neutral":p["sla"].append(r["tone"]=="green")
    return sorted([dict(id=k,name=p["name"],area=p["area"],assigned=p["assigned"],assigned_final=p["assigned_final"],pending=p["assigned"]-p["assigned_final"],resolved=p["resolved"],mttr=avg(p["times"]),sla=pct(sum(p["sla"]),len(p["sla"]))) for k,p in people.items()],key=lambda x:(-x["assigned"],-x["assigned_final"],x["name"]))

def dataset(db,uid,admin,env,now,notice,record_cache=None):
    f,start,end=filters(env,now,notice)
    all_rows=records(db,uid,admin,now) if record_cache is None else record_cache
    # Report filter choices are active configured staff, never administrators.
    # Preserve historic attribution in unfiltered data; do not rewrite old closures.
    import routing_policy
    global_scope=routing_policy.global_operations(db,uid,admin)
    supervisor=routing_policy.actor_role(db,uid)=="Supervisor"
    own=supervisor_area(db,uid) if supervisor else None
    if supervisor:
        all_rows=[r for r in all_rows if own and sla_catalog.normalized_area(r["area"])==sla_catalog.normalized_area(own)]
    staff_scope="" if global_scope else """ AND (u.id=? OR EXISTS(SELECT 1 FROM members a JOIN members b ON a.project=b.project
        WHERE a.uid=u.id AND b.uid=? AND NOT EXISTS(SELECT 1 FROM archived_projects p WHERE p.project=a.project)))"""
    staff=db.rows("""SELECT u.id,u.name,u.role,u.department,u.department_id,d.name AS configured_department,d.active AS department_active,d.deleted AS department_deleted FROM users u LEFT JOIN iam_departments d ON d.id=u.department_id WHERE u.active=1 AND u.password<>'disabled'
        AND u.role NOT IN ('Administrador','Superusuario')"""+staff_scope+" ORDER BY u.name,u.id",*(() if global_scope else (uid,uid)))
    active_departments=routing_policy.active_departments(db)
    staff_areas={u["id"]:routing_policy.department_name(u,active_departments) for u in staff}
    if supervisor:
        staff=[u for u in staff if own and sla_catalog.normalized_area(staff_areas[u["id"]] or "")==sla_catalog.normalized_area(own)]
    staff_options=[(str(u["id"]),u["name"]) for u in staff]+[("0","Sin asignar")]
    eligible_staff={k for k,v in staff_options}
    # Old bookmarked filters must not retain administrative or out-of-scope IDs.
    f["responsable"]=[v for v in f["responsable"] if v in eligible_staff]
    scoped=selected(all_rows,f)
    current=cohort(scoped,start,end,f["date_basis"])
    span=(end-start).days+1
    previous=cohort(scoped,start-timedelta(days=span),start-timedelta(days=1),f["date_basis"])
    if f["drill_date"]:
        d=date.fromisoformat(f["drill_date"])
        current=[r for r in scoped if start<=d<=end and day(r["resolved"] if f["drill_type"]=="resolved" else r["created"])==d]
        previous=[]
    m=metrics(current);prev=metrics(previous)
    kpis=[]
    for k,label in METRICS.items():
        v,b=m[k],prev[k]
        delta=None if v is None or b is None or f["drill_date"] else round(v-b,2)
        relative=None if delta is None or not b else round(delta*100/b,1)
        kpis.append(dict(key=k,label=label,value=v,delta=delta,relative=relative))
    days=[start+timedelta(days=i) for i in range(span)]
    trend_rows=current if f["drill_date"] else scoped
    created=Counter(day(r["created"]) for r in trend_rows if r["created"] is not None)
    resolved=Counter(day(r["resolved"]) for r in trend_rows if r["resolved"] is not None)
    # Client graph uses the closure period, not the original intake channel/date.
    client_rows=[r for r in scoped if r["client_group"] and r["resolved"] is not None and start<=day(r["resolved"])<=end]
    if f["drill_date"]:
        client_rows=[r for r in client_rows if day(r["resolved"] if f["drill_type"]=="resolved" else r["created"])==date.fromisoformat(f["drill_date"])]
    projects=Counter(r["client_group"] for r in client_rows)
    client_options=sorted([("c:"+k,v) for k,v in CLIENTS.items()],key=lambda x:x[1].casefold())
    areas=sorted({r["area"] for r in current})
    sla_counts=Counter((r["area"],r["tone"]) for r in current)
    from iam_catalogs import priorities
    options=dict(clientes=client_options,
        areas=([own] if own else []) if supervisor else sla_catalog.area_names(db),prioridades=priorities(db),
        responsables=staff_options,
        advanced={k:sorted({explorer.dim(r,field) for r in all_rows},key=str.casefold) for k,field in ADVANCED.items()})
    matrix=explorer.matrix(current,f)
    detail_rows=explorer.drill(current,f)
    detail=[dict(id=r["id"],folio=r["folio"],title=r["title"],client=r["client"],project=r["project_name"],area=r["area"],state=r["state"],priority=r["priority"],sla=r["sla_label"],tone=r["tone"],assigned=r["assigned"],created=day(r["created"]).isoformat() if r["created"] is not None else "",resolved=day(r["resolved"]).isoformat() if r["resolved"] else "",mttr=r["mttr"],operational_client=r["operational_client"],classification=r["classification"],
        solution=r["solution"],request_type=r["request_type"],channel=r["channel"],resolved_by=r["resolved_by"],
        age_hours=r["age_hours"],assignment_hours=r["assignment_hours"],reopened=r["reopened"],
        updated=day(r["updated"]).isoformat(),sla_group=r["sla_group"],age_group=r["age_group"],month=r["month"])
        for r in sorted(detail_rows,key=lambda x:(x["created"] or 0,x["id"]),reverse=True)]
    visual_kpis=[]
    for key in ("compliance","overdue","unassigned","median"):
        val=explorer.measure(current,key);prior=explorer.measure(previous,key)
        delta=None if val is None or prior is None or f["drill_date"] else round(val-prior,2)
        visual_kpis.append(dict(key=key,label={"compliance":"Cierres dentro del tiempo acordado (%)","overdue":"Incidencias vencidas","unassigned":"Incidencias pendientes sin asignar","median":"Tiempo central de resolución (h)"}[key],value=val,delta=delta,relative=None if delta is None or not prior else round(delta*100/prior,1)))
    rank=ranking(current)
    rank_by_id={str(r["id"]):r for r in rank}
    selected_areas={sla_catalog.normalized_area(a) for a in f["area"]}
    agents=[]
    for u in staff:
        area=staff_areas[u["id"]]
        if u["role"]!="Agente" or not area or (selected_areas and sla_catalog.normalized_area(area) not in selected_areas) or (f["responsable"] and str(u["id"]) not in f["responsable"]):
            continue
        agent=dict(rank_by_id.get(str(u["id"]),dict(id=u["id"],name=u["name"],assigned=0,assigned_final=0,pending=0,resolved=0,mttr=None,sla=None)))
        agent.update(name=u["name"],area=area)
        agents.append(agent)
    agents.sort(key=lambda r:(-r["assigned"],-r["assigned_final"],r["name"]))
    return dict(client_productivity=client_productivity(current),agent_productivity=agents,filters=f,delivery_query=urlencode(f,doseq=True),today=day(now).isoformat(),kpis=kpis,visual_kpis=visual_kpis,options=options,
        dashboard=dict(settings=dashboard.load(db,uid),catalog=dashboard.catalog(),defaults=dashboard.defaults()),
        visual_charts=dashboard.aggregates(current),
        executive=dict(areas=[dict(area=a,total=sum(r['area']==a for r in current),final=sum(r['area']==a and r['state'] in TERMINAL for r in current),backlog=sum(r['area']==a and r['state'] not in TERMINAL for r in current),late=sum(r['area']==a and r['state'] not in TERMINAL and r['tone']=='red' for r in current),sla=pct(sum(r['area']==a and r['state'] in TERMINAL and r['tone']=='green' for r in current),sum(r['area']==a and r['state'] in TERMINAL and r['tone']!='neutral' for r in current)),mttr=avg([r['mttr'] for r in current if r['area']==a and r['mttr'] is not None])) for a in areas]),unknown_creation=sum(r["created"] is None for r in scoped),
        charts=dict(trend=dict(labels=[d.isoformat() for d in days],created=[created[d] for d in days],resolved=[resolved[d] for d in days]),
            states=dict(labels=list(STATES),values=[sum(r["state"]==s for r in current) for s in STATES]),
            clients=dict(labels=[v for k,v in client_options],ids=[k for k,v in client_options],values=[projects[k] for k,v in client_options]),
            sla=dict(labels=areas,**{tone:[sla_counts[a,tone] for a in areas] for tone in ("green","yellow","red","neutral")})),
        ranking=rank,tickets=detail,measured=sum(r["tone"]!="neutral" for r in detail_rows),unknown_mttr=sum(r["state"] in TERMINAL and r["mttr"] is None for r in current),
        explorer=dict(dimensions=explorer.DIMENSIONS,measures=explorer.MEASURES,matrix=matrix,summary=explorer.summary(current),
            quality=dict(total=len(current),without_client=sum(r["operational_client"]=="Sin cliente identificado" for r in current),
                without_classification=sum(r["classification"]=="Sin clasificación" for r in current),
                without_sla=sum(r["tone"]=="neutral" for r in current),
                without_resolution_date=sum(r["state"] in TERMINAL and r["resolved"] is None for r in current))))

def workbook(data,as_object=False):
    wb=Workbook();ws=wb.active;ws.title="Resumen_Ejecutivo_BI"
    def fill(sheet,headers,rows):
        sheet.append(headers)
        for row in rows:
            sheet.append(row)
            for c in sheet[sheet.max_row]:
                if isinstance(c.value,str):c.data_type="s"
        for c in sheet[1]:
            # Pivot columns are sourced from user-configured labels. Never
            # allow a dynamic header to become an executable Excel formula.
            if isinstance(c.value,str):c.data_type="s"
            c.font=Font(color="FFFFFF",bold=True);c.fill=PatternFill("solid",fgColor="1E3A8A")
        sheet.freeze_panes="A2";sheet.auto_filter.ref=sheet.dimensions
        for i,h in enumerate(headers,1):sheet.column_dimensions[get_column_letter(i)].width=min(60,max(18,len(h)+5))
    fill(ws,("Indicador","Valor","Delta absoluto","Delta %"),[(k["label"],k["value"],k["delta"],k["relative"]) for k in data["kpis"]])
    ws.append(["Filtros aplicados"]); 
    for k,v in data["filters"].items():
        ws.append([k,", ".join(v) if isinstance(v,list) else v]);ws.cell(ws.max_row,2).data_type="s"
    ws.append(["Detalle_Tickets","Seleccionado por celda; los indicadores y el cruce reflejan toda la consulta filtrada." if data["filters"]["pivot_selected"] or data["filters"]["pivot_a"] or data["filters"]["pivot_b"] else "Toda la consulta filtrada"])
    ws.append(["Tickets con SLA evaluable en detalle",data["measured"]]);ws.append(["Sin fecha de creación",data["unknown_creation"]])
    fill(wb.create_sheet("Productividad_Tecnicos"),("Técnico","Departamento","Asignadas","Resueltas","MTTR (h)","SLA (%)"),[(r["name"],r["area"],r["assigned"],r["resolved"],r["mttr"],r["sla"]) for r in data["ranking"]])
    keys=("folio","title","client","project","area","state","priority","sla","assigned","created","resolved","mttr",
        "operational_client","classification","solution","request_type","channel","resolved_by","updated","age_hours","assignment_hours","reopened")
    fill(wb.create_sheet("Detalle_Tickets"),("Folio","Asunto","Cliente al cierre","Proyecto","Área","Estado","Prioridad","SLA","Responsable","Creado","Resuelto","MTTR (h)",
        "Cliente operativo","Clasificación","Tipo de solución","Tipo de solicitud","Canal","Resolutor","Última actualización","Antigüedad activa (h)","Asignación de área (h)","Reaperturas registradas"),[tuple(r[k] for k in keys) for r in data["tickets"]])
    exp=data["explorer"];matrix=exp["matrix"]
    pivot=wb.create_sheet("Cruce_BI")
    if matrix["limited"]:
        fill(pivot,("Aviso",),[("Demasiados grupos. Reduce los filtros o cambia dimensiones.",)])
    else:
        fill(pivot,(matrix["row_label"]+" / "+matrix["col_label"],*matrix["columns"],"Total "+matrix["metric_label"]),
            [(r["label"],*(cell["value"] for cell in r["cells"]),r["total"]) for r in matrix["rows"]]+
            [("TOTAL",*(x["value"] for x in matrix["column_totals"]),matrix["total"])])
    fill(wb.create_sheet("Indicadores_Operativos"),("Indicador","Valor"),[(x["label"],x["value"]) for x in exp["summary"]])
    trend=data["charts"]["trend"]
    fill(wb.create_sheet("Tendencia_Diaria"),("Fecha","Creadas","Resueltas"),list(zip(trend["labels"],trend["created"],trend["resolved"])))
    fill(wb.create_sheet("Calidad_Datos"),("Control","Cantidad"),list(exp["quality"].items())+
        [("Sin creación registrada (alcance filtrado)",data["unknown_creation"]),("Sin MTTR",data["unknown_mttr"])])
    if as_object:return wb
    out=io.BytesIO();wb.save(out);return out.getvalue()
