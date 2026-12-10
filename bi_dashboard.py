"""Per-user display preferences and visual aggregates from authorized BI records."""
import json
from collections import Counter
from copy import deepcopy

WIDGETS={
    "trend":("Incidencias creadas y resueltas",("line","bar"),"line","wide",True),
    "states":("Incidencias por estado",("doughnut","pie","bar"),"doughnut","small",True),
    "priorities":("Incidencias por prioridad",("bar","doughnut","pie"),"bar","normal",True),
    "operational":("Incidencias por cliente",("bar","doughnut"),"bar","normal",True),
    "sla":("Cumplimiento de plazos por departamento",("bar",),"bar","wide",True),
    "workload":("Pendientes por responsable",("bar",),"bar","small",True),
    "classifications":("Tipos de incidencias más frecuentes",("bar","doughnut"),"bar","normal",True),
    "channels":("Cómo llegan las incidencias",("doughnut","pie","bar"),"doughnut","normal",True),
    "aging":("Tiempo de incidencias pendientes",("bar","doughnut"),"bar","normal",True),
    "clients":("Incidencias finalizadas por cliente",("bar","doughnut"),"bar","normal",False),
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
        try:return validate(json.loads(row["settings"]))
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
    return dict(priorities=group(rows,"priority"),operational=group(rows,"operational_client"),
        classifications=group(rows,"classification",12),channels=group(rows,"channel"),
        workload=group(active,"assigned",12),aging=group(active,"age_group"))
