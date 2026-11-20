"""Manuales privados y vista PDF para documentos de Office."""
import os
from pathlib import Path
import subprocess
import tempfile
from urllib.parse import quote

LIMIT = 32 * 1024 * 1024
OFFICE = {".doc",".docx",".xls",".xlsx",".ppt",".pptx"}
MEDIA = {".mp4":"video/mp4",".webm":"video/webm",".pdf":"application/pdf"}

def prepare(name, data, notice):
    ext = Path(name).suffix.lower()
    if not data:
        raise notice("El archivo está vacío.")
    if ext in MEDIA:
        valid = {".pdf": data.startswith(b"%PDF-"), ".mp4": data[4:8]==b"ftyp",
                 ".webm": data.startswith(bytes.fromhex("1a45dfa3"))}
        if not valid[ext]:
            raise notice("El contenido del archivo no coincide con su extensión.")
        return MEDIA[ext], None
    if ext not in OFFICE:
        raise notice("Selecciona un PDF, un documento de Office o un video MP4 o WebM.")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        source = root / ("manual"+ext)
        source.write_bytes(data)
        try:
            subprocess.run(["libreoffice", "-env:UserInstallation="+(root/"profile").as_uri(),
                "--headless","--convert-to","pdf","--outdir",tmp,str(source)],timeout=25,
                check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                env={**os.environ,"HOME":tmp})
            preview = root/"manual.pdf"
            if preview.stat().st_size > LIMIT:
                raise notice("La vista en PDF supera los 32 MB.")
            return "application/pdf", preview.read_bytes()
        except (OSError,subprocess.SubprocessError):
            raise notice("No se pudo abrir el documento. Verifica que sea válido y que esté sin contraseña.")

def serve(db, mid, download, notice, range_header):
    row = db.one("SELECT filename,mime,content,preview FROM manuals WHERE id=?",mid)
    if not row:
        raise notice("Manual no disponible.",404)
    mime = "application/octet-stream" if download else row["mime"]
    data = bytes(row["content"] if download or row["preview"] is None else row["preview"])
    name = row["filename"] if download or row["preview"] is None else Path(row["filename"]).stem+".pdf"
    disposition = "attachment" if download else "inline"
    headers = [("Content-Type",mime),("Content-Disposition",disposition+"; filename*=UTF-8''"+quote(name,safe=""))]
    if mime.startswith("video/"):
        import re
        headers.append(("Accept-Ranges","bytes"))
        if range_header:
            m = re.fullmatch(r"bytes=(\d{0,15})-(\d{0,15})",range_header)
            size=len(data)
            if m and any(m.groups()):
                start=int(m[1]) if m[1] else max(0,size-int(m[2]))
                end=min(int(m[2]),size-1) if all(m.groups()) else size-1
                if start<=end<size:
                    return 206,headers+[("Content-Range",f"bytes {start}-{end}/{size}")],data[start:end+1]
            return 416,headers+[("Content-Range",f"bytes */{size}")],b""
    return 200,headers,data
