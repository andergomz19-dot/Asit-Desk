"""Scoped BI cross-tabulation. All input records must already pass issue_scope."""
from collections import defaultdict
from statistics import median

DIMENSIONS={"operational_client":"Cliente operativo","client":"Cliente al cierre","area":"Área","state":"Estado",
    "priority":"Prioridad","classification":"Clasificación","solution":"Tipo de solución","request_type":"Tipo de solicitud",
    "channel":"Canal","assigned":"Responsable actual","resolved_by":"Resolutor registrado","project_name":"Proyecto",
    "sla_group":"Cumplimiento del plazo","age_group":"Antigüedad activa","month":"Mes de creación"}
MEASURES={"count":"Incidencias","open":"Activas","closed":"Resueltas / cerradas","overdue":"Activas vencidas",
    "unassigned":"Activas sin asignar","compliance":"Resueltas dentro del plazo (%)","mttr":"Tiempo promedio de resolución (horas)",
    "median":"Tiempo central de resolución (horas)","age":"Antigüedad activa promedio (h)","assignment":"Tiempo hasta asignación de área (h)",
    "reopened":"Incidencias con reapertura registrada"}
DEFAULTS={"date_basis":"created","pivot_row":"operational_client","pivot_col":"area","pivot_metric":"count",
          "pivot_a":"","pivot_b":"","pivot_selected":""}
TERMINAL=("Resuelta","Cerrada")

def dim(row,key):
    return str(row.get(key) or "Sin registro")

def measure(rows,key):
    active=[r for r in rows if r["state"] not in TERMINAL]
    terminal=[r for r in rows if r["state"] in TERMINAL]
    def mean(field,subset=rows,med=False):
        values=[r[field] for r in subset if r.get(field) is not None]
        return round(median(values) if med else sum(values)/len(values),2) if values else None
    if key=="count":return len(rows)
    if key=="open":return len(active)
    if key=="closed":return len(terminal)
    if key=="overdue":return sum(r["tone"]=="red" for r in active)
    if key=="unassigned":return sum(not r["assignee"] for r in active)
    if key=="compliance":
        assessed=[r for r in terminal if r["tone"] in ("green","red")]
        return round(sum(r["tone"]=="green" for r in assessed)*100/len(assessed),1) if assessed else None
    if key=="mttr":return mean("mttr",terminal)
    if key=="median":return mean("mttr",terminal,True)
    if key=="age":return mean("age_hours",active)
    if key=="assignment":return mean("assignment_hours")
    if key=="reopened":return sum(r.get("reopened",0)>0 for r in rows)
    raise ValueError("Indicador no disponible")

def contributing(rows,key):
    """Rows that contribute to the metric, including denominators for rates."""
    active=[r for r in rows if r["state"] not in TERMINAL]
    terminal=[r for r in rows if r["state"] in TERMINAL]
    if key=="open":return active
    if key=="closed":return terminal
    if key=="overdue":return [r for r in active if r["tone"]=="red"]
    if key=="unassigned":return [r for r in active if not r["assignee"]]
    if key=="compliance":return [r for r in terminal if r["tone"] in ("green","red")]
    if key in ("mttr","median"):return [r for r in terminal if r.get("mttr") is not None]
    if key=="age":return [r for r in active if r.get("age_hours") is not None]
    if key=="assignment":return [r for r in rows if r.get("assignment_hours") is not None]
    if key=="reopened":return [r for r in rows if r.get("reopened",0)>0]
    return rows

def matrix(rows,f):
    a,b,m=f["pivot_row"],f["pivot_col"],f["pivot_metric"]
    groups=defaultdict(list);by_a=defaultdict(list);by_b=defaultdict(list)
    for r in rows:
        x,y=dim(r,a),dim(r,b)
        groups[x,y].append(r);by_a[x].append(r);by_b[y].append(r)
    xs=sorted(by_a,key=str.casefold);ys=sorted(by_b,key=str.casefold)
    limited=len(xs)>60 or len(ys)>40
    result=dict(row_label=DIMENSIONS[a],col_label=DIMENSIONS[b],metric_label=MEASURES[m],
        total=measure(rows,m),count=len(rows),contributing_count=len(contributing(rows,m)),limited=limited,rows=[],columns=[],column_totals=[])
    if limited:return result
    result["columns"]=ys
    result["column_totals"]=[dict(value=measure(by_b[y],m),count=len(contributing(by_b[y],m))) for y in ys]
    for x in xs:
        result["rows"].append(dict(label=x,total=measure(by_a[x],m),count=len(contributing(by_a[x],m)),cells=[
            dict(value=measure(groups[x,y],m),count=len(contributing(groups[x,y],m))) for y in ys]))
    return result

def drill(rows,f):
    group=[r for r in rows if (not f["pivot_a"] or dim(r,f["pivot_row"])==f["pivot_a"]) and
        (not f["pivot_b"] or dim(r,f["pivot_col"])==f["pivot_b"])]
    return contributing(group,f["pivot_metric"]) if f["pivot_selected"]=="1" or f["pivot_a"] or f["pivot_b"] else group

def summary(rows):
    return [dict(key=k,label=v,value=measure(rows,k)) for k,v in MEASURES.items()]
