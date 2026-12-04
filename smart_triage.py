"""Conservative, explainable local routing. No external model or email data transfer."""
import re
import unicodedata
from clients import ALIASES
import sla_catalog

VERSION = "5.0"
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
    "validacion de estado de cuenta": ("validar estado de cuenta", "revisar estado de cuenta", "validar el estado de cuenta", "revisar el estado de cuenta"),
    "actualizacion abc": ("actualizar abc", "actualiza abc"),
    "cambios de directorio web": ("actualizar directorio web", "modificar directorio web"),
    "formateo de usuarios y contrasenas": ("restablecer contrasena", "resetear contrasena", "recuperar contrasena"),
}
# Common first-contact formulations; exact phrases rather than isolated words.
SYNONYMS.update({
    "monto 0": ("monto cero", "importe en cero", "importe cero", "monto en ceros"),
    "transcripciones": ("transcribir receta", "transcripcion de receta", "capturar receta manuscrita"),
    "incidencia en mostrador": ("problema en mostrador", "no atienden en mostrador"),
    "falta de red proveedor": ("sin red de proveedores", "no hay proveedor de farmacia"),
    "error alta medico redes": ("error al dar de alta al medico", "no puedo dar de alta al medico"),
    "reactivacion nur": ("reactivar nur", "nur inactivo"),
    "bloqueo nur": ("bloquear nur", "solicita bloqueo de nur"),
    "nur ajuste": ("ajustar nur", "corregir nur"),
    "callmed error": ("error en callmed", "callmed no funciona", "callmed no carga"),
    "usuarios callmed": ("crear usuario callmed", "alta usuario callmed"),
    "solicitudes e incidencias relacionadas con la validacion de surtido de medicamentos": ("validar surtido de medicamentos", "validacion de surtido medico"),
    "solicitudes e incidencias de entrega de medicamentos reportadas por el cliente": ("entrega de medicamentos pendiente", "no han entregado los medicamentos", "retraso en entrega de medicamentos"),
})
SYNONYMS["falta de medicamento"] += ("no cuentan con el medicamento", "no tienen medicina", "medicamento no disponible", "no hay existencia del medicamento")
SYNONYMS["negativa de servicio"] += ("no le quisieron dar servicio", "se negaron a atender", "no quisieron atender")
SYNONYMS["liberacion de nur"] += ("solicita liberar el nur", "nur no se puede utilizar", "liberacion del nur", "nur retenido")
SYNONYMS["diferencia de precios"] += ("el costo no coincide", "diferencia de importe", "diferencia de importes", "precio distinto al autorizado", "discrepancia en el importe")
SYNONYMS["formateo de usuarios y contrasenas"] += ("olvido su contrasena", "no recuerda su contrasena")
# Stock shortages are expressed as reported events, not just catalog labels.
# Restrict gaps to grammatical modifiers; do not infer a shortage from a
# request to check availability, a prescription, a drug name, or an NUR.
STOCKOUT_PATTERNS = tuple(re.compile(p) for p in (
    r"\b(?:receta|medicamentos?) (?:medica )?(?:sin surtir|no surtid[oa]s?|pendiente de surtir) (?:por|debido a) (?:la )?(?:falta de (?:existencia[s]?|stock|disponibilidad)|desabasto)\b",
    r"\b(?:falta de (?:existencia[s]?|stock|disponibilidad)|desabasto) (?:de |del )?(?:(?:el|la|los|las) )?(?:medicamentos?|medicinas?|farmacos?)\b",
    r"\b(?:no (?:pudo|pudieron|logro|lograron) surtir|no (?:se )?surtio|no surtieron) (?:la |su )?receta (?:por|debido a) (?:la )?(?:falta de (?:existencia[s]?|stock|disponibilidad)|desabasto)\b",
    r"\bno (?:se )?(?:cuenta|cuentan|contaba|contaban) con (?:la )?(?:suficiente )?(?:disponibilidad|existencia|existencias|stock) (?:de |del )?(?:(?:el|la|los|las) )?(?:medicamentos?|medicina|medicinas|f[aá]rmacos?)\b",
    r"\b(?:sin|no (?:hay|habia|tiene|tienen|tenia|tenian)) (?:la )?(?:disponibilidad|existencia|existencias|stock) (?:de |del )?(?:(?:el|la|los|las) )?(?:medicamentos?|medicinas?|farmacos?)\b",
    r"\b(?:medicamentos?|medicinas?|farmacos?) (?:solicitad[oa]s? |recetad[oa]s? )?(?:no (?:esta|estan|estaba|estaban) disponible[s]?|sin (?:existencia[s]?|stock|disponibilidad)|(?:(?:esta|estan|estaba|estaban|quedo|quedaron) )?agotad[oa]s?)\b",
    r"\b(?:sin (?:poder )?(?:obtener|conseguir)|no (?:pudo|pudieron) (?:obtener|conseguir)) (?:el |los |la |las )?(?:medicamentos?|medicinas?|farmacos?)\b",
    r"\b(?:no (?:tienen|tiene|tenian|tenia|cuentan con|cuenta con)|no hay) (?:el |los |la |las )?(?:medicamentos?|medicinas?|farmacos?)\b",
    r"\b(?:farmacia|sucursal|mostrador) (?:les? )?(?:informo|indic[oó]|confirmo) que (?:el )?(?:medicamento|producto) (?:esta |estaba )?(?:agotado|sin existencia[s]?)\b",
))
NO_STOCKOUT = re.compile(r"\b(?:no (?:hay|existe|presenta|tiene) (?:una )?falta de medicamentos?|no (?:hay|existe) desabasto de medicamentos?|no falta (?:el )?medicamento)\b")
def stockout(words):
    text=" ".join(words)
    # Explicit denial of shortage must not be interpreted as lack of stock.
    if NO_STOCKOUT.search(text):
        return False
    return any(p.search(text) for p in STOCKOUT_PATTERNS)

# Domain facts require an actor/object plus a problem or requested action.
# Do not infer the legal status of an unspecified "prestador".
DOMAIN_PATTERNS = {
    "redes personas fisicas": (
        r"\b(?:dificultad|problema[s]?|imposibilidad) (?:para|al) (?:agendar|programar|concertar) (?:una )?(?:cita|consulta) con (?:un |el |la )?(?:especialista|medico|doctor)\b",
        r"\b(?:no (?:puede|pueden|pudo|pudieron|logra|logran) (?:agendar|programar)|no (?:hay|tiene) (?:cita[s]?|disponibilidad)) (?:una )?(?:cita|consulta)? ?(?:con|para) (?:el |un |la )?(?:medico|especialista|doctor)\b",
        r"\b(?:medico|doctor|especialista) (?:independiente|particular) (?:sin (?:un )?convenio(?: activo)?|no (?:reconoce|acepta|tiene) (?:el |un )?convenio)\b",
        r"\b(?:medico|doctor|especialista) (?:no (?:reconoce|acepta|tiene)|rechaza) (?:el |un )?convenio\b",
        r"\b(?:convenio|contrato) (?:inactivo|vencido|no reconocido) (?:del|de un) (?:medico|especialista|doctor)\b",
        r"\b(?:revisar|regularizar|reactivar|validar|actualizar|vigencia de) (?:el |la |del |de )?(?:convenio|contrato) (?:del|de un) (?:medico|especialista|doctor) (?:independiente|particular)\b",
        r"\b(?:consultorio|medico|especialista) (?:\w+ ){0,5}(?:convenio|contrato) (?:se encuentra |esta |quedo |habia quedado )?(?:inactivo|vencido|suspendido)\b",
        r"\b(?:convenio|contrato) individual (?:se encuentra |esta |quedo |habia quedado )?(?:inactivo|vencido|suspendido)\b",
        r"\b(?:regularizar|reactivar|revisar|actualizar) (?:el |la )?(?:registro y (?:el )?)?(?:convenio|contrato) individual (?:del|de un) prestador\b",
    ),
    "redes personas morales": (
        r"\b(?:hospital|clinica|sanatorio|institucion hospitalaria) (?:no (?:acepta|reconoce|valida)|rechaza|rechazo|deniega|denego) (?:la |el |una )?(?:carta de autorizacion|autorizacion|convenio)\b",
        r"\b(?:rechazo|negativa) (?:de |del )?(?:la )?(?:carta de autorizacion|autorizacion|convenio) (?:en|por|del) (?:el |un |la )?(?:hospital|clinica|sanatorio)\b",
        r"\b(?:validacion|revision|confirmacion) de (?:el |del )?convenio (?:y autorizacion )?hospitalari[oa]\b",
        r"\b(?:hospital|clinica|sanatorio|persona moral) (?:sin (?:un )?convenio(?: activo)?|no (?:reconoce|acepta|tiene) (?:el |un )?convenio)\b",
        r"\b(?:actualizar|modificar|incorporar|registrar) (?:\w+ ){0,5}(?:directorio de prestadores institucionales|directorio institucional)\b",
        r"\b(?:validar|conciliar|revisar) (?:el )?(?:estado de cuenta|movimientos administrativos) (?:del|de un) prestador institucional\b",
    ),
    "sistemas": (
        r"\b(?:error|falla|fallo|problema) (?:al|para) (?:consultar|visualizar|cargar|generar|registrar|abrir) (?:la |una |las )?(?:autorizacion(?:es)?|folio[s]?|nur|receta[s]?) (?:en|del) (?:el |la )?(?:portal|plataforma|sistema|callmed)\b",
        r"\b(?:error|falla|fallo) (?:del|en (?:el )?) (?:modulo|pantalla|seccion) de (?:autorizaciones|autorizacion|consultas|recetas|nur)\b",
        r"\b(?:portal|plataforma|sistema|callmed) (?:no (?:carga|responde|abre|funciona|permite (?:consultar|visualizar|generar|registrar))|(?:muestra|arroja|presenta) (?:un )?error)\b",
        r"\b(?:error|falla|fallo) (?:tecnic[oa] )?(?:en|del) (?:el |la )?(?:portal|plataforma|sistema|callmed)\b",
    ),
}
DOMAIN_PATTERNS = {area:tuple(re.compile(p) for p in patterns)
                   for area,patterns in DOMAIN_PATTERNS.items()}

def domain_facts(words):
    text=" ".join(words)
    return {area for area,patterns in DOMAIN_PATTERNS.items() if any(p.search(text) for p in patterns)}

def priority_hint(subject,body,area):
    """Escalation for concrete operational impact, not a generic urgency word."""
    head,content=routing_text(subject,body)
    key=" ".join(tokens(area or ""))
    if key=="redes farmacia" and any(stockout(w) for w in (head,content)):
        return "Alta"
    if key=="redes personas morales" and any(
        re.search(r"\b(?:hospital|clinica|sanatorio) (?:no (?:acepta|reconoce|valida)|rechaza|rechazo|deniega|denego) (?:la |una )?(?:carta de autorizacion|autorizacion)\b"," ".join(w))
        for w in (head,content)):
        return "Alta"
    return None

STOP = frozenset("de del la las el los un una unos unas a al en por para y o con se que su sus".split())
GENERIC = frozenset(("otros","otras","otro","otra","general","solicitud","incidencia","soporte","ayuda","consulta"))
# Single-token matches are exact, never fuzzy. Common metadata/operation words
# are too ambiguous even if they appear in a catalog description.
AMBIGUOUS_KEYWORDS = GENERIC | STOP | frozenset("no sin nunca error falla problema problemas cliente usuario usuarios datos nombre correo telefono solicitud solicitudes reporte reportes sistema plataforma proveedor proveedores medicamento medicamentos precio precios medico medicos hospital clinica agregado actualizacion cambio validacion revisar apoyo urgente prueba".split())
EXACT_IDENTIFIERS = frozenset(("ean","nur","abc"))
def specific_keyword(word):
    return word not in AMBIGUOUS_KEYWORDS and not word.isdigit() and (len(word)>=4 or word in EXACT_IDENTIFIERS)

# Short identifiers must be exact. Never confuse NUR/EAN/ABC or numeric identifiers.
def tokens(text):
    normalized=unicodedata.normalize("NFKD",text.casefold()).encode("ascii","ignore").decode()
    return tuple(re.findall(r"[a-z0-9]+",normalized))

def clean_body(body):
    """Ignore quoted threads, signatures and link noise, not the current request."""
    lines=[]
    source=body[:4000].splitlines()
    for index,line in enumerate(source):
        normalized=" ".join(tokens(line))
        if line.lstrip().startswith(">"):
            continue
        if re.match(r"^(original message|mensaje original|on .+ wrote|el .+ escribio)", normalized):
            break
        # A standalone "De:" can be a field in CAT intake. Stop only at a
        # recognizable forwarded header block, not at an isolated field.
        if re.match(r"^\s*(de|from|enviado|sent)\s*:",line,re.I):
            following=source[index+1:index+6]
            if re.match(r"^\s*(de|from)\s*:\s*[^\n]*@[^\s]+",line,re.I) or sum(bool(re.match(r"^\s*(de|from|enviado|sent|para|to|asunto|subject|fecha|date)\s*:",s,re.I)) for s in following)>=2:
                break
        if normalized in ("saludos","saludos cordiales","atentamente","best regards","regards"):
            break
        lines.append(re.sub(r"https?://\S+", " ", line).replace("**","").replace("__",""))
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
        if re.match(r"^\s*(sin[oó]nimos|alias|palabras? clave)\s*:",line,re.I):
            result.extend(tokens(s) for s in re.split(r"[;|,]",line.split(":",1)[1])[:20])
    return tuple(p for p in dict.fromkeys(result) if (len(p)==1 and specific_keyword(p[0])) or (2<=len(p)<=12 and len([w for w in p if w not in STOP and w not in GENERIC])>=2))

def evidence(row,words):
    name=tokens(row["name"])
    if " ".join(name)=="falta de medicamento":
        if NO_STOCKOUT.search(" ".join(words)):
            return (0,"sin falta de medicamento reportada")
        if stockout(words):
            return (96,"hecho contextual de desabasto")
    # A specific single-token catalog label is a valid exact keyword.
    if len(name)==1 and specific_keyword(name[0]) and phrase_match(words,name):
        return (96,"palabra clave exacta")
    if len([w for w in name if w not in STOP and w not in GENERIC])>=2:
        if phrase_match(words,name):return (100,"exacta")
        if phrase_match(words,name,True):return (92,"ortográfica")
    for phrase in aliases(row):
        if phrase_match(words,phrase):return (96,"palabra clave exacta" if len(phrase)==1 else "sinónimo")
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

def identifier_evidence(row,words):
    """A precise identifier may narrow to a department, not invent a subtype."""
    names=set(tokens(row["name"]))
    matches=names & EXACT_IDENTIFIERS & set(words)
    return bool(matches)

def decide(subject,body,records,active_areas,project,intake):
    """Return candidate and evidence; abstain rather than guessing across categories."""
    head,content=routing_text(subject,body)
    for words in (head,content):
        if re.search(r"\b(?:no (?:se )?(?:requiere|necesita|solicita|procede|corresponde(?! a (?:una |la )?solicitud de atencion real))|sin necesidad de|cancelar (?:la |el )?solicitud|ya (?:se )?(?:resolvio|soluciono)|solicitud cancelada)\b"," ".join(words)):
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
    if not candidates:
        # Identifier-only fallback is evaluated against all active catalog rows.
        for row in records:
            if row["archived"] or row["project"] not in (None,project):continue
            h=96 if identifier_evidence(row,head) else 0
            b=96 if identifier_evidence(row,content) else 0
            if not max(h,b):continue
            for area in dict.fromkeys(active_areas.get(sla_catalog.normalized_area(a)) for a in row["areas"]):
                if area:candidates.append(dict(row=row,area=area,score=96,method="identificador exacto",origin="asunto" if h else "contenido",head=h,body=b))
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
    winner=unique[0]
    if len(unique)>1:
        # Only discard weak, context-only competitors when the leading
        # category has strong independent corroboration in both sources.
        if not (winner["head"]>=90 and winner["body"]>=90
                and all(c["score"]<90 for c in unique[1:])):
            return None,"varias clasificaciones posibles"
    if winner["score"]<90:
        # Context-only matches require corroboration in both subject and body.
        if not (winner["head"]>=86 and winner["body"]>=86):
            return None,"contexto insuficiente para confirmar"
    if winner["head"]>=90 and winner["body"]>=90:
        winner.update(origin="asunto y contenido",method=winner["method"]+" corroborada")
    return winner,""

# Department-only routing is deliberately separate from catalog classification.
# These rules are used only for existing active departments and never select a person.
AREA_SIGNALS = {
    "redes farmacia": ("no hay medicamento", "no tienen el medicamento", "no tienen medicina",
        "medicamento agotado", "no cuentan con el medicamento", "medicamento sin existencia",
        "medicamento no disponible", "farmacia no surte", "no surtieron la receta",
        "farmacia no acepta receta", "desabasto de medicamento", "problema en mostrador",
        "cambio de ean", "ean incorrecto", "liberar nur", "liberar el nur", "liberacion del nur",
        "liberacion de nur", "nur retenido", "validar receta", "validacion de recetas", "cambio de equivalencias"),
    "redes personas morales": ("alta de proveedor persona moral", "contrato de persona moral",
        "facturacion de persona moral", "lista de precios de proveedor", "diferencia de precios",
        "precio no coincide", "validar estado de cuenta", "validar el estado de cuenta", "validacion de estado de cuenta", "actualizar abc",
        "cargar lista de precios", "carga de lista de precios", "cambios de directorio web", "actualizar directorio institucional"),
    "redes personas fisicas": ("alta de medico", "alta del medico", "registro de medico",
        "actualizar datos del medico", "actualizar los datos del medico", "actualizar el domicilio del medico", "actualizar directorio de medicos", "tabulador medico",
        "consultorio no aparece en directorio"),
    "sistemas": ("error de acceso a callmed", "no puedo iniciar sesion en callmed",
        "no puede iniciar sesion en callmed", "callmed no funciona", "callmed no carga",
        "error de servidor", "sistema no responde", "pantalla en blanco del sistema",
        "error de conexion a la plataforma", "no abre la plataforma"),
}

def routing_text(subject,body):
    # Ignore administrative fields that are not the actual incident.
    lines=[]
    for line in clean_body(body).splitlines():
        if re.match(r"^\s*(?:de|from|nombre(?: del (?:cliente|agente|paciente|solicitante))?|tel[eé]fono(?: de contacto)?|correo(?: electr[oó]nico)?|rfc|curp|folio|nur(?: o referencia)?|referencia|fecha(?: y hora)?(?: de (?:la )?llamada)?|agente(?: cat)?|captur[oó]|atendido por|[aá]rea de origen|canal|cliente|proyecto|[aá]rea destino|[aá]rea responsable|departamento destino)\s*:",line,re.I):
            continue
        lines.append(line)
    # Separate completed historical statements and explicit scope exclusions
    # from current requests. Keep unresolved and contradictory reports intact.
    current=[]
    text="\n".join(lines)
    has_positive_request=bool(re.search(r"(?im)^\s*solicitud del cliente\s*:\s*(?:\n\s*)?(?:revisar|regularizar|validar|confirmar|investigar|localizar|reproducir|solicito|solicitamos|apoyar|gestionar|corregir|restablecer)\b",text))
    for line in lines:
        for sentence in re.split(r"(?<=[.!?])\s+",line):
            normalized=" ".join(tokens(sentence))
            historical=bool(re.search(r"\b(?:antecedente[s]?|en otro periodo|anteriormente|previamente|historica|historico|historicas|historicos)\b",normalized))
            closed=bool(re.search(r"\b(?:ya (?:fue|fueron|esta|estan) (?:atendid[oa]s?|resuelt[oa]s?|cerrad[oa]s?)|ya atendid[oa]s?|conversacion historica independiente|reporte historico independiente)\b",normalized))
            if historical and closed and not re.search(r"\b(?:sigue|continua|reaparece|persiste|actualmente|pendiente de resolver)\b",normalized):
                continue
            if has_positive_request and re.match(r"^no se solicita (?:(?:modificar|cambiar|actualizar) (?:el |la |los |las )?|(?:una |la )?nueva autorizacion(?: ni sustituir el medicamento)?$)",normalized) and not re.search(r"\b(?:cancelad[oa]|cancelar|ya se resolvio|sin embargo|pero)\b",normalized):
                continue
            # A comparison of possible labels, not evidence of either problem.
            if re.match(r"^se busca distinguir\b",normalized) and not re.search(r"\b(?:ocurrio|reporta|presenta|sigue|persiste)\b",normalized):
                continue
            current.append(sentence)
    return tokens(subject[:200]),tokens("\n".join(current))

def department_evidence(subject,body,active_areas):
    """Department intent independent of the specific classification catalog."""
    head,content=routing_text(subject,body)
    signals=set()
    active_by_words={" ".join(tokens(k)):v for k,v in active_areas.items()}
    active_by_words.update({" ".join(tokens(v)):v for v in active_areas.values()})
    for key in domain_facts(head)|domain_facts(content):
        if key in active_by_words:
            signals.add(active_by_words[key])
    pharmacy=active_by_words.get("redes farmacia")
    if pharmacy and any(stockout(words) for words in (head,content)):
        signals.add(pharmacy)
    for key,phrases in AREA_SIGNALS.items():
        area=active_by_words.get(key)
        if area and any(phrase_match(words,tokens(phrase)) for words in (head,content) for phrase in phrases):
            signals.add(area)
    # Only an explicit destination field, not a generic mention of CAT or a sender's department.
    for line in clean_body(body).splitlines():
        match=re.match(r"^\s*(?:[aá]rea destino|[aá]rea responsable|departamento destino)\s*:\s*(.+?)\s*$",line,re.I)
        if match:
            area=active_by_words.get(" ".join(tokens(match[1])))
            if area:
                signals.add(area)
            else:
                return set(),"destino explícito no reconocido o inactivo"
    return signals-{None},""

def area_evidence(subject,body,records,active_areas,project):
    """Resolve operational department first; catalog evidence only corroborates or exposes conflicts."""
    signals,error=department_evidence(subject,body,active_areas)
    if error:return set(),error
    head,content=routing_text(subject,body)
    for row in records:
        if row["archived"] or row["project"] not in (None,project):
            continue
        if max(evidence(row,head)[0],evidence(row,content)[0])>=90:
            signals.update(active_areas.get(sla_catalog.normalized_area(a)) for a in row["areas"])
    signals.discard(None)
    if not signals:
        for row in records:
            if row["archived"] or row["project"] not in (None,project):continue
            if identifier_evidence(row,head) or identifier_evidence(row,content):
                signals.update(active_areas.get(sla_catalog.normalized_area(a)) for a in row["areas"])
        signals.discard(None)
    if not signals:
        # A configured department name or distinctive short form is a valid
        # department-only signal even when there is no matching SLA category.
        for area in set(active_areas.values()):
            label=tokens(area)
            if not label or label==("cat",) or label==("atencion","a","clientes","cat"):continue
            variants=[label] if len(label)>1 or specific_keyword(label[0]) else []
            if label[:1]==("redes",) and len(label)>2:
                variants.append(label[1:])
            if any(phrase_match(w,p) for w in (head,content) for p in variants):
                signals.add(area)
    return signals-{None},""

def decide_department(subject,body,records,active_areas,project,reason=""):
    if "negada o cancelada" in reason:
        return None,reason
    signals,error=area_evidence(subject,body,records,active_areas,project)
    if error:
        return None,error
    if len(signals)>1:
        return None,"varios departamentos posibles"
    if len(signals)==1:
        return next(iter(signals)),"área inequívoca; clasificación específica pendiente"
    return None,reason or "sin evidencia departamental suficiente"
