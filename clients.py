import re
import unicodedata

CLIENTS = {
    "pemex": "PEMEX", "cnbv": "CNBV", "nafin": "Nacional Financiera",
    "bancomext": "Bancomext", "banrural": "Banrural",
    "bienestar": "Banco del Bienestar", "lyf": "Jubilados de Luz y Fuerza",
}
ALIASES = {
    "pemex": ("pemex", "petroleos mexicanos"), "cnbv": ("cnbv", "comision nacional bancaria y de valores"),
    "nafin": ("nafin", "nafinsa", "nacional financiera"), "bancomext": ("bancomext", "bancomex", "banco nacional de comercio exterior"),
    "banrural": ("banrural", "banco nacional de credito rural"), "bienestar": ("bienestar",),
    "lyf": ("lyf", "luz y fuerza"),
}

def project_client(name):
    normalized = unicodedata.normalize("NFKD", name.casefold()).encode("ascii","ignore").decode()
    words = " " + " ".join(re.findall(r"[a-z0-9]+", normalized)) + " "
    matches = [key for key, terms in ALIASES.items() if any(" "+term+" " in words for term in terms)]
    return matches[0] if len(matches) == 1 else None
