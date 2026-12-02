"""Local lexical matching using RapidFuzz. No network, training or personal data export."""
from rapidfuzz import fuzz
import smart_triage as rules
import sla_catalog

# Operational phrases only, never infer a department from a single word.
AREA_PHRASES={
    "sistemas":("error consultar autorizacion portal","falla modulo autorizaciones","error iniciar sesion callmed","error generar folio plataforma"),
    "redes personas fisicas":("agendar consulta medico independiente","medico independiente convenio inactivo","actualizar directorio medico consultorio"),
    "redes personas morales":("hospital rechaza carta autorizacion","clinica convenio no reconoce","cargar lista precios proveedor"),
    "redes farmacia":("receta sin surtir falta existencias","medicamento agotado farmacia","farmacia no cuenta disponibilidad medicamento"),
}
NEGATIONS={"no","sin","nunca","cancelada","cancelado"}
PROTECTED={"nur","ean","abc","rfc","curp","callmed"}

def meaningful(words):
    return tuple(w for w in words if w not in rules.STOP and w not in rules.GENERIC)

def match(phrase,words):
    ref=meaningful(phrase)
    if not 3<=len(ref)<=12:return 0
    target=set(ref)
    if len(target)<3:return 0
    sequence=meaningful(words)
    best=0
    for i in range(len(sequence)-len(ref)+1):
        window=sequence[i:i+len(ref)]
        observed=set(window)
        if len(target&observed)<2:continue
        if (target&NEGATIONS)!=(observed&NEGATIONS):continue
        if (target&PROTECTED)!=(observed&PROTECTED):continue
        if any(w.isdigit() for w in (*ref,*window)) and {w for w in ref if w.isdigit()}!={w for w in window if w.isdigit()}:continue
        # Short acronyms must be exact, even when edit-distance is very small.
        if {w for w in ref if len(w)<=3}!={w for w in window if len(w)<=3}:continue
        score=fuzz.token_sort_ratio(" ".join(ref)," ".join(window))
        best=max(best,score)
    return best

def suggest(subject,body,records,active,project,signals):
    head,content=rules.routing_text(subject,body)
    # A local explicit denial must not become a positive fuzzy match.
    if any(rules.NO_STOCKOUT.search(" ".join(words)) for words in (head,content)):
        return None,None
    active_by_words={" ".join(rules.tokens(name)):name for name in active.values()}
    def score(phrases):
        return max((match(p,w) for p in phrases for w in (head,content)),default=0)
    areas={}
    for key,phrases in AREA_PHRASES.items():
        area=active_by_words.get(key)
        if area:
            value=score(tuple(rules.tokens(p) for p in phrases))
            if value>=92:areas[area]=value
    rows=[]
    for row in records:
        if row["archived"] or row["project"] not in (None,project):continue
        name=rules.tokens(row["name"])
        # Ignore catch-all labels; only actual catalog names and approved aliases.
        value=score((name,*rules.aliases(row)))
        if value<92:continue
        for area in set(active.get(sla_catalog.normalized_area(a)) for a in row["areas"])-{None}:
            rows.append((value,area,row))
            areas[area]=max(value,areas.get(area,0))
    if signals:
        if any(a not in signals for a in areas):return None,None
        area=next(iter(signals)) if len(signals)==1 else None
    else:
        ranked=sorted(areas,key=areas.get,reverse=True)
        if not ranked or (len(ranked)>1 and areas[ranked[0]]-areas[ranked[1]]<8):return None,None
        area=ranked[0]
    if not area:return None,None
    candidates=[x for x in rows if x[1]==area]
    candidates.sort(key=lambda x:x[0],reverse=True)
    if not candidates:return area,None
    # Ambiguity stays pending; even identical global and scoped rows are not guessed.
    if len(candidates)>1 and candidates[0][0]-candidates[1][0]<8:return area,None
    value,area,row=candidates[0]
    return area,dict(row=row,area=area,score=round(value,1),method="similitud local RapidFuzz",origin="asunto o contenido")
