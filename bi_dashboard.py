"""Per-user display preferences and visual aggregates from authorized BI records."""
import json
from collections import Counter
from copy import deepcopy

WIDGETS={
    "operational":("Incidencias por cliente",("bar","doughnut"),"bar","normal",True),
    "agents":("Incidencias resueltas por agente",("bar",),"bar","normal",True),
    "areas":("Desempeño por departamento",("bar",),"bar","full",True),
    "trend":("Tendencia operativa",("line","bar"),"line","wide",True),
    "states":("Incidencias por estado",("doughnut","pie","bar"),"doughnut","small",True),
    "priorities":("Distribución por prioridad",("bar","doughnut","pie"),"bar","normal",True),
    "sla":("Semáforo SLA por área",("bar",),"bar","wide",True),
    "workload":("Carga activa por responsable",("bar",),"bar","small",True),
    "classifications":("Principales clasificaciones",("bar","doughnut"),"bar","normal",True),
    "channels":("Canales de recepción",("doughnut","pie","bar"),"doughnut","normal",True),
    "aging":("Antigüedad de incidencias activas",("bar","doughnut"),"bar","normal",True),
    "clients":("Clientes oficiales al cierre",("bar","doughnut"),"bar","normal",False),
}
PALETTES=("ocean","aurora","sunset")
THEMES=("light","dark")
KPI_KEYS=("total","open","resolution","sla","mttr","risk","compliance","overdue","unassigned","median")
DEFAULT_KPIS=("total","open","resolution","compliance","mttr","overdue")

def defaults():
    return dict(palette="ocean",theme="light",motion=True,density="comfortable",kpis=list(DEFAULT_KPIS),
        widgets=[dict(key=k,visible=v[4],type=v[2],width=v[3]) for k,v in WIDGETS.items()])

def catalog():
    return {k:dict(label=v[0],types=list(v[1])) for k,v in WIDGETS.items()}

def install(db):
    db.run("""CREATE TABLE IF NOT EXISTS bi_dashboard_preferences(
        uid INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE, settings TEXT NOT NULL)""")

def migrate(raw):
    """Preserve saved choices; place new analysis widgets first for legacy defaults."""
    if not isinstance(raw,dict) or not isinstance(raw.get("widgets"),list):return raw
    items=raw["widgets"]
    if len(items)!=len(WIDGETS)-2 or any(not isinstance(w,dict) for w in items):return raw
    keys=[w.get("key") for w in items]
    if set(keys)!=set(WIDGETS)-{"agents","areas"}:return raw
    result=deepcopy(raw)
    added=[w for w in defaults()["widgets"] if w["key"] in ("agents","areas")]
    if keys==["trend","states","priorities","operational","sla","workload","classifications","channels","aging","clients"]:
        by_key={w["key"]:w for w in result["widgets"]+added}
        result["widgets"]=[by_key[k] for k in WIDGETS]
    else:result["widgets"]=added+result["widgets"]
    return result

def validate(raw):
    if not isinstance(raw,dict) or set(raw)!={"palette","theme","motion","density","widgets","kpis"}:raise ValueError()
    if raw["palette"] not in PALETTES or raw["theme"] not in THEMES or type(raw["motion"]) is not bool or raw["density"] not in ("comfortable","compact"):raise ValueError()
    kpis=raw["kpis"]
    if not isinstance(kpis,list) or not 1<=len(kpis)<=len(KPI_KEYS) or any(not isinstance(k,str) or k not in KPI_KEYS for k in kpis) or len(set(kpis))!=len(kpis):raise ValueError()
    items=raw["widgets"]
    if not isinstance(items,list) or len(items)!=len(WIDGETS):raise ValueError()
    seen=set()
    for w in items:
        if not isinstance(w,dict) or set(w)!={"key","visible","type","width"}:raise ValueError()
        k=w["key"]
        if not isinstance(k,str) or k not in WIDGETS or k in seen or type(w["visible"]) is not bool or w["type"] not in WIDGETS[k][1] or w["width"] not in ("small","normal","wide","full"):raise ValueError()
        seen.add(k)
    if not any(w["visible"] for w in items):raise ValueError()
    return deepcopy(raw)

def load(db,uid):
    row=db.one("SELECT settings FROM bi_dashboard_preferences WHERE uid=?",uid)
    if row:
        try:return validate(migrate(json.loads(row["settings"])))
        except (ValueError,TypeError,KeyError):pass
    return defaults()

def save(db,uid,form,notice):
    if form.get("action")=="reset":
        db.run("DELETE FROM bi_dashboard_preferences WHERE uid=?",uid)
        return defaults()
    try:settings=validate(form.get("settings"))
    except (ValueError,TypeError,KeyError):raise notice("Configuración de tablero inválida.")
    db.run("""INSERT INTO bi_dashboard_preferences(uid,settings) VALUES(?,?)
        ON CONFLICT(uid) DO UPDATE SET settings=excluded.settings""",uid,json.dumps(settings,ensure_ascii=False))
    return settings

def aggregates(rows):
    active=[r for r in rows if r["state"] not in ("Resuelta","Cerrada")]
    def group(source,key,limit=None):
        counts=Counter(str(r.get(key) or "Sin registro") for r in source)
        groups=sorted(counts.items(),key=lambda x:(-x[1],x[0].casefold()))
        shown=groups[:limit] if limit else groups
        return dict(labels=[x for x,_ in shown],values=[v for _,v in shown],omitted=len(groups)-len(shown),population=len(source))
    terminal=[r for r in rows if r["state"] in ("Resuelta","Cerrada")]
    from collections import defaultdict
    from colorsys import hls_to_rgb
    by_agent=defaultdict(list);by_area=defaultdict(list)
    for r in terminal:by_agent[str(r.get("resolver") or 0)].append(r)
    for r in rows:by_area[r["area"]].append(r)
    agent_rows=sorted(by_agent.items(),key=lambda x:(-len(x[1]),x[0]))
    agent_names=Counter(rs[0]["resolved_by"] for _,rs in agent_rows)
    agents=dict(ids=[k for k,_ in agent_rows],labels=[rs[0]["resolved_by"]+(" · "+k if agent_names[rs[0]["resolved_by"]]>1 else "") for k,rs in agent_rows],values=[len(rs) for _,rs in agent_rows],population=len(terminal),omitted=0)
    areas=[]
    for name,rs in sorted(by_area.items(),key=lambda x:(-len(x[1]),x[0].casefold())):
        closed=[r for r in rs if r["state"] in ("Resuelta","Cerrada")]
        active_rows=[r for r in rs if r["state"] not in ("Resuelta","Cerrada")]
        assessed=[r for r in closed if r["tone"] in ("green","red")]
        times=[r["mttr"] for r in closed if r["mttr"] is not None]
        areas.append(dict(label=name,total=len(rs),closed=len(closed),active=len(active_rows),overdue=sum(r["tone"]=="red" for r in active_rows),
            unassigned=sum(not r["assignee"] for r in active_rows),evaluated=len(assessed),sla=round(sum(r["tone"]=="green" for r in assessed)*100/len(assessed),1) if assessed else None,
            mttr=round(sum(times)/len(times),2) if times else None,time_sample=len(times)))
    return dict(agents=agents,areas=dict(labels=[a["label"] for a in areas],active=[a["active"] for a in areas],closed=[a["closed"] for a in areas],performance=areas),
        priorities=group(rows,"priority"),operational=group(rows,"operational_client"),
        classifications=group(rows,"classification",12),channels=group(rows,"channel"),
        workload=group(active,"assigned",12),aging=group(active,"age_group"))

def color_catalog(clients,areas):
    """Distinct colors across the complete configured catalog, independent of filtering."""
    from colorsys import hls_to_rgb
    fixed=("#2563eb","#0891b2","#7c3aed","#c2410c","#047857","#be185d","#a16207","#4338ca","#0f766e","#b91c1c","#0369a1","#a21caf")
    def assign(labels):
        out={}
        for i,label in enumerate(sorted(set(labels),key=lambda x:(x.casefold(),x))):
            if i<len(fixed):color=fixed[i]
            else:
                rgb=hls_to_rgb(((i-len(fixed))*0.61803398875+.13)%1,.39,.72)
                color="#"+''.join(f"{round(v*255):02x}" for v in rgb)
                while color in out.values():
                    n=(int(color[1:],16)+0x010101)%0x1000000;color=f"#{n:06x}"
            out[label]=color
        return out
    return dict(clients=assign(clients),areas=assign(areas))
