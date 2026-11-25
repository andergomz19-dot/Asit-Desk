"""BI sobre el alcance de proyectos autorizado; sin cifras simuladas."""
import io
import json
import re
from collections import Counter,defaultdict
from datetime import date,datetime,timedelta
from zoneinfo import ZoneInfo
from urllib.parse import parse_qs
from openpyxl import Workbook
from openpyxl.styles import Font,PatternFill
from openpyxl.utils import get_column_letter
from clients import CLIENTS,project_client
import sla_catalog

TZ=ZoneInfo("America/Mexico_City")
TERMINAL=("Resuelta","Cerrada")
STATES=("Nueva","En atención","En espera","Escalada","Resuelta","Cerrada")
METRICS={"total":"Solicitudes finalizadas","closed":"Cerradas","resolution":"Porcentaje cerradas","sla":"SLA en verde","mttr":"MTTR promedio","risk":"Sin SLA evaluable"}

def day(ts):
    return datetime.fromtimestamp(ts,TZ).date() if ts is not None else None

def filters(env,now,notice):
    query=parse_qs(env.get("QUERY_STRING",""))
    keys=("date_from","date_to","cliente","area","responsable","prioridad","estado","sla","drill_date","drill_type")
    result={k:query.get(k,[""])[-1] for k in keys}
    if any(len(x)>4000 for x in result.values()):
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
    result.update(date_from=start.isoformat(),date_to=end.isoformat())
    if result["estado"] and result["estado"] not in STATES or result["sla"] not in ("","green","yellow","red","neutral") or result["drill_type"] not in ("","created","resolved"):
        raise notice("Filtro de exploración inválido.")
    return result,start,end

def records(db,uid,admin,now):
    scope="" if admin else " WHERE i.project IN (SELECT project FROM members WHERE uid=?)"
    args=() if admin else (uid,)
    rows=db.rows("""SELECT i.id,i.project,i.title,i.state,i.priority,i.assignee,p.name AS project_name,
        cl.client AS client_key,f.folio,cl.area_name AS area,cl.stamp AS closure_stamp,
        u.name AS assigned,u.department AS assigned_area,cl.resolver AS resolver,cl.resolver_name AS resolved_by,cl.area_name AS resolver_area,
        s.area_assigned_at,s.sla_due_at,s.sla_completed_at,s.yellow_percent,s.resolved_at,s.kind,
        e.created
        FROM issues i JOIN projects p ON p.id=i.project
        JOIN issue_closure cl ON cl.issue=i.id
        LEFT JOIN issue_folios f ON f.issue=i.id LEFT JOIN issue_class c ON c.issue=i.id
        LEFT JOIN users u ON u.id=i.assignee LEFT JOIN resolutions r ON r.issue=i.id LEFT JOIN users v ON v.id=r.uid
        LEFT JOIN issue_sla s ON s.issue=i.id
        LEFT JOIN (SELECT issue,MIN(stamp) AS created FROM events GROUP BY issue) e ON e.issue=i.id"""+scope+" ORDER BY i.id",*args)
    # Recuperar última transición registrada para cierres anteriores a la migración SLA.
    history={}
    for e in db.rows("""SELECT e.issue,e.body,e.stamp FROM events e JOIN issues i ON i.id=e.issue"""+scope+
        (" AND " if scope else " WHERE ")+"e.body LIKE ? ORDER BY e.stamp,e.id",*args,"Estado:%"):
        m=re.fullmatch(r"Estado: (.+) → (.+)",e["body"].splitlines()[0])
        if m and m[1] in STATES and m[2] in STATES:
            if m[2] in TERMINAL:
                history.setdefault(e["issue"],e["stamp"])
            else:
                history.pop(e["issue"],None)
    out=[]
    for r in rows:
        t=dict(r);terminal=t["state"] in TERMINAL
        key=t["client_key"]
        if not terminal or key not in CLIENTS:
            continue
        t["client"]=CLIENTS[key]
        t["client_group"]="c:"+key
        t["area"]=t["area"] or "Sin área"
        t["assigned"]=t["assigned"] or "Sin asignar"
        t["resolved"]=t["resolved_at"] or history.get(t["id"]) or t["closure_stamp"]
        t["assigned"]=t["resolved_by"] or "Sin asignar"
        clock=dict(t)
        if not t["sla_completed_at"] and terminal:
            clock["sla_due_at"]=None
        result=sla_catalog.evaluate(clock if clock["yellow_percent"] is not None else {},r["area"],t["state"],now)
        t["tone"]=result["tone"];t["sla_label"]=result["label"]
        t["mttr"]=round((t["resolved"]-t["created"])/3600,2) if t["resolved"] is not None and t["created"] is not None and t["resolved"]>=t["created"] else None
        t["folio"]=t["folio"] or "INC-"+str(t["id"]).zfill(4)
        out.append(t)
    return out

def values(value):
    if not value:
        return []
    if value.startswith("["):
        try:
            parsed=json.loads(value)
            if isinstance(parsed,list) and all(isinstance(v,str) and len(v)<=200 for v in parsed):
                return parsed
        except ValueError:
            pass
    return [value]

def selected(rows,f):
    return [r for r in rows if
        (not f["cliente"] or r["client_group"] in values(f["cliente"])) and
        (not f["area"] or r["area"] in values(f["area"])) and
        (not f["responsable"] or str(r["resolver"] or 0) in values(f["responsable"])) and
        (not f["prioridad"] or r["priority"] in values(f["prioridad"])) and
        (not f["estado"] or f["estado"]==r["state"]) and
        (not f["sla"] or f["sla"]==r["tone"])]

def cohort(rows,start,end):
    return [r for r in rows if r["closure_stamp"] is not None and start<=day(r["closure_stamp"])<=end]

def avg(values):
    return round(sum(values)/len(values),2) if values else None

def pct(n,d):
    return round(n*100/d,1) if d else None

def metrics(rows):
    closed=sum(r["state"]=="Cerrada" for r in rows)
    measured=[r for r in rows if r["tone"]!="neutral"]
    return dict(total=len(rows),closed=closed,resolution=pct(closed,len(rows)),
        sla=pct(sum(r["tone"]=="green" for r in measured),len(measured)),
        mttr=avg([r["mttr"] for r in rows if r["mttr"] is not None]),
        risk=len(rows)-len(measured))

def ranking(rows):
    people={}
    def person(key,name,area):
        return people.setdefault(key,dict(name=name,area=area or "Sin departamento",assigned=0,resolved=0,times=[],sla=[]))
    for r in rows:
        if r["assignee"]:
            person(r["assignee"],r["assigned"],r["assigned_area"])["assigned"]+=1
        if r["state"] in TERMINAL and r["resolver"]:
            p=person(r["resolver"],r["resolved_by"] or "Sin nombre",r["resolver_area"]);p["resolved"]+=1
            if r["mttr"] is not None:p["times"].append(r["mttr"])
            if r["tone"]!="neutral":p["sla"].append(r["tone"]=="green")
    return sorted([dict(id=k,name=p["name"],area=p["area"],assigned=p["assigned"],resolved=p["resolved"],mttr=avg(p["times"]),sla=pct(sum(p["sla"]),len(p["sla"]))) for k,p in people.items()],key=lambda x:(-x["resolved"],-x["assigned"],x["name"]))

def dataset(db,uid,admin,env,now,notice):
    f,start,end=filters(env,now,notice)
    all_rows=records(db,uid,admin,now)
    scoped=selected(all_rows,f)
    current=cohort(scoped,start,end)
    span=(end-start).days+1
    previous=cohort(scoped,start-timedelta(days=span),start-timedelta(days=1))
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
    projects=Counter((r["client_group"],r["client"]) for r in current)
    configured=[("c:"+key,name) for key,name in CLIENTS.items()]
    if not admin:
        visible={r["client_group"] for r in all_rows}
        for p in db.rows("SELECT p.name,pc.client FROM projects p JOIN members m ON m.project=p.id LEFT JOIN project_clients pc ON pc.project=p.id WHERE m.uid=?",uid):
            key=p["client"] or project_client(p["name"])
            if key in CLIENTS:visible.add("c:"+key)
        configured=[p for p in configured if p[0] in visible]
    areas=sorted({r["area"] for r in current})
    sla_counts=Counter((r["area"],r["tone"]) for r in current)
    options=dict(clientes=sorted(configured,key=lambda x:x[1]),
        areas=sorted({r["area"] for r in all_rows}),prioridades=sorted({r["priority"] for r in all_rows}),
        responsables=sorted({(str(r["assignee"] or 0),r["assigned"]) for r in all_rows}|{(str(r["resolver"]),r["resolved_by"]) for r in all_rows if r["resolver"]},key=lambda x:x[1] or ""))
    detail=[dict(id=r["id"],folio=r["folio"],title=r["title"],client=r["client"],project=r["project_name"],area=r["area"],state=r["state"],priority=r["priority"],sla=r["sla_label"],tone=r["tone"],assigned=r["assigned"],created=day(r["created"]).isoformat() if r["created"] is not None else "",resolved=day(r["resolved"]).isoformat() if r["resolved"] else "",mttr=r["mttr"]) for r in sorted(current,key=lambda x:(x["created"] or 0,x["id"]),reverse=True)]
    return dict(filters=f,today=day(now).isoformat(),kpis=kpis,options=options,unknown_creation=sum(r["created"] is None for r in scoped),
        charts=dict(trend=dict(labels=[d.isoformat() for d in days],created=[created[d] for d in days],resolved=[resolved[d] for d in days]),
            states=dict(labels=list(STATES),values=[sum(r["state"]==s for r in current) for s in STATES]),
            clients=dict(labels=[p[1] for p in configured],ids=[p[0] for p in configured],values=[projects[p] for p in configured]),
            sla=dict(labels=areas,**{tone:[sla_counts[a,tone] for a in areas] for tone in ("green","yellow","red","neutral")})),
        ranking=ranking(current),tickets=detail,measured=sum(r["tone"]!="neutral" for r in current),unknown_mttr=sum(r["state"] in TERMINAL and r["mttr"] is None for r in current))

def workbook(data):
    wb=Workbook();ws=wb.active;ws.title="Resumen_Ejecutivo_BI"
    def fill(sheet,headers,rows):
        sheet.append(headers)
        for row in rows:
            sheet.append(row)
            for c in sheet[sheet.max_row]:
                if isinstance(c.value,str):c.data_type="s"
        for c in sheet[1]:
            c.font=Font(color="FFFFFF",bold=True);c.fill=PatternFill("solid",fgColor="1E3A8A")
        sheet.freeze_panes="A2";sheet.auto_filter.ref=sheet.dimensions
        for i,h in enumerate(headers,1):sheet.column_dimensions[get_column_letter(i)].width=min(60,max(18,len(h)+5))
    fill(ws,("Indicador","Valor","Delta absoluto","Delta %"),[(k["label"],k["value"],k["delta"],k["relative"]) for k in data["kpis"]])
    ws.append(["Filtros aplicados"]); 
    for k,v in data["filters"].items():
        ws.append([k,v]);ws.cell(ws.max_row,2).data_type="s"
    ws.append(["Tickets con SLA evaluable",data["measured"]]);ws.append(["Sin fecha de creación",data["unknown_creation"]])
    fill(wb.create_sheet("Productividad_Tecnicos"),("Técnico","Departamento","Asignadas","Resueltas","MTTR (h)","SLA (%)"),[(r["name"],r["area"],r["assigned"],r["resolved"],r["mttr"],r["sla"]) for r in data["ranking"]])
    keys=("folio","title","client","project","area","state","priority","sla","assigned","created","resolved","mttr")
    fill(wb.create_sheet("Detalle_Tickets"),("Folio","Asunto","Cliente","Proyecto","Área","Estado","Prioridad","SLA","Responsable","Creado","Resuelto","MTTR (h)"),[tuple(r[k] for k in keys) for r in data["tickets"]])
    out=io.BytesIO();wb.save(out);return out.getvalue()
