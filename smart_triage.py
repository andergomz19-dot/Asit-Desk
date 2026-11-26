"""Conservative, explainable local routing. No external model or email data transfer."""
import re
import unicodedata
from clients import ALIASES
import sla_catalog

VERSION = "2.0"
# Synonyms keyed by canonical catalog names, never by mutable database IDs.
SYNONYMS = {
    "liberacion de nur": ("liberar nur", "liberar el nur", "nur bloqueado", "desbloquear nur", "desbloqueo de nur", "liberacion nur"),
    "cambio de ean": ("cambiar ean", "corregir ean", "modificar ean", "actualizar ean", "cambio ean", "ean incorrecto"),
    "falta de medicamento": ("no hay medicamento", "no tienen el medicamento", "medicamento agotado", "medicamento sin existencia", "sin stock de medicamento", "desabasto de medicamento"),
    "diferencia de precios": ("precio incorrecto", "precios distintos", "diferencia de precio", "discrepancia de precios", "precio no coincide"),
    "cambio de equivalencias": ("cambiar equivalencia", "modificar equivalencias", "actualizar equivalencias"),
    "validacion de recetas": ("validar receta", "validar recetas", "validacion receta"),
    "cantidad incorrecta": ("cantidad equivocada", "cantidad erronea", "cantidad no coincide"),
    "negativa de servicio": ("negaron el servicio", "servicio denegado", "rechazo de servicio"),
    "carga de lista de precios": ("cargar lista de precios", "importar lista de precios"),
    "analisis de lista de precios": ("analizar lista de precios", "revisar lista de precios"),
    "solicitud de reportes": ("solicito reporte", "solicitar reporte", "generar reporte", "solicitud de reporte"),
    "validacion de estado de cuenta": ("validar estado de cuenta", "revisar estado de cuenta"),
    "actualizacion abc": ("actualizar abc", "actualiza abc"),
    "cambios de directorio web": ("actualizar directorio web", "modificar directorio web"),
    "formateo de usuarios y contrasenas": ("restablecer contrasena", "resetear contrasena", "recuperar contrasena"),
}
STOP = frozenset("de del la las el los un una unos unas a al en por para y o con se que su sus".split())
GENERIC = frozenset(("otros","otras","otro","otra","general","solicitud","incidencia","soporte","ayuda","consulta"))
# Short identifiers must be exact. Never confuse NUR/EAN/ABC or numeric identifiers.
def tokens(text):
    normalized=unicodedata.normalize("NFKD",text.casefold()).encode("ascii","ignore").decode()
    return tuple(re.findall(r"[a-z0-9]+",normalized))

def clean_body(body):
    """Ignore quoted threads, signatures and link noise, not the current request."""
    lines=[]
    for line in body[:4000].splitlines():
        normalized=" ".join(tokens(line))
        if line.lstrip().startswith(">"):
            continue
        if re.match(r"^(de |from |enviado |sent |original message|mensaje original|on .+ wrote)", normalized) and (":" in line or "mensaje original" in normalized or "original message" in normalized or normalized.endswith("wrote")):
            break
        if normalized in ("saludos","saludos cordiales","atentamente","best regards","regards"):
            break
        lines.append(re.sub(r"https?://\S+", " ", line))
    return "\n".join(lines)

def near(a,b):
    if a==b:return True
    if min(len(a),len(b))<5 or any(ch.isdigit() for ch in a+b) or abs(len(a)-len(b))>1:
        return False
    if len(a)==len(b):
        differences=[i for i,(x,y) in enumerate(zip(a,b)) if x!=y]
        return len(differences)==1 or (len(differences)==2 and differences[1]==differences[0]+1 and a[differences[0]]==b[differences[1]] and a[differences[1]]==b[differences[0]])
    if len(a)>len(b):a,b=b,a
    i=0
    while i<len(a) and a[i]==b[i]:i+=1
    return a[i:]==b[i+1:]

def phrase_match(words,phrase,fuzzy=False):
    if not phrase or len(phrase)>len(words):return False
    for i in range(len(words)-len(phrase)+1):
        window=words[i:i+len(phrase)]
        if window==phrase:return True
        if fuzzy:
            changed=[(a,b) for a,b in zip(phrase,window) if a!=b]
            anchors=[a for a,b in zip(phrase,window) if a==b and a not in STOP and a not in GENERIC]
            if len(changed)==1 and anchors and near(*changed[0]):return True
    return False

def aliases(row):
    canonical=" ".join(tokens(row["name"]))
    result=[tokens(s) for s in SYNONYMS.get(canonical,())]
    # Existing admin description field supports explicit, auditable aliases.
    for line in (row.get("description") or "").splitlines():
        if re.match(r"^\s*(sin[oó]nimos|alias)\s*:",line,re.I):
            result.extend(tokens(s) for s in re.split(r"[;|,]",line.split(":",1)[1])[:20])
    return tuple(p for p in dict.fromkeys(result) if 2<=len(p)<=12 and len([w for w in p if w not in STOP and w not in GENERIC])>=2)

def evidence(row,words):
    name=tokens(row["name"])
    # A generic or single-token category cannot auto-route on its own.
    if len([w for w in name if w not in STOP and w not in GENERIC])>=2:
        if phrase_match(words,name):return (100,"exacta")
        if phrase_match(words,name,True):return (92,"ortográfica")
    for phrase in aliases(row):
        if phrase_match(words,phrase):return (96,"sinónimo")
        if phrase_match(words,phrase,True):return (90,"sinónimo ortográfico")
        core_alias=tuple(w for w in phrase if w not in STOP and w not in GENERIC)
        if len(core_alias)==2 and any(len(w)<=4 for w in core_alias):
            # Permit a few intervening words around a precise acronym, never a fuzzy acronym.
            for i in range(len(words)):
                if words[i]==core_alias[0] and core_alias[1] in words[i+1:i+5]:
                    return (93,"sinónimo contextual")
    # Context with two strong anchors in the same short window. At least one
    # exact anchor and no fuzzy short identifiers. No arbitrary word overlap.
    core=tuple(w for w in name if w not in STOP and w not in GENERIC)
    if len(core)>=2 and len(core)<=4:
        for i in range(len(words)):
            window=words[i:i+7]
            if all(w in window for w in core):
                return (86,"contextual")
    return (0,"sin coincidencia")

def clients_in(text):
    words=tokens(text)
    return {key for key,variants in ALIASES.items() if any(phrase_match(words,tokens(v)) for v in variants)}

def decide(subject,body,records,active_areas,project,intake):
    """Return candidate and evidence; abstain rather than guessing across categories."""
    head=tokens(subject[:200]);content=tokens(clean_body(body))
    for words in (head,content):
        if re.search(r"\b(?:no (?:se )?(?:requiere|necesita|solicita|procede|corresponde)|sin necesidad de|cancelar (?:la |el )?solicitud)\b"," ".join(words)):
            return None,"solicitud negada o cancelada; requiere revisión"
    candidates=[]
    for row in records:
        if row["archived"] or row["project"] not in (None,project):continue
        h,hm=evidence(row,head)
        b,bm=evidence(row,content)
        if not max(h,b):continue
        score,method,origin=(h,hm,"asunto") if h>=b else (b,bm,"contenido")
        # A subject that contains multiple requests is inherently ambiguous.
        for area in dict.fromkeys(active_areas.get(sla_catalog.normalized_area(a)) for a in row["areas"]):
            if area:candidates.append(dict(row=row,area=area,score=score,method=method,origin=origin,head=h,body=b))
    if not candidates:return None,"sin coincidencia suficiente"
    # A client-specific copy of precisely the same catalog entry and area
    # supersedes a global copy; different areas remain ambiguous.
    grouped={}
    for c in candidates:
        key=(" ".join(tokens(c["row"]["name"])),c["area"])
        grouped.setdefault(key,[]).append(c)
    unique=[]
    for group in grouped.values():
        scoped=[c for c in group if c["row"]["project"] is not None and c["row"]["project"]==project and project!=intake]
        unique.extend(scoped or group)
    unique.sort(key=lambda c:(c["score"],c["head"],c["body"]),reverse=True)
    if len(unique)>1:
        return None,"varias clasificaciones posibles"
    winner=unique[0]
    if winner["score"]<90:
        # Context-only matches require corroboration in both subject and body.
        if not (winner["head"]>=86 and winner["body"]>=86):
            return None,"contexto insuficiente para confirmar"
    return winner,""
