"""Read-only operational metrics. No credentials, request bodies or customer data in output."""
import os,json,time,threading,math
from urllib.parse import urlencode,urlsplit
from urllib.request import Request,urlopen
from urllib.error import HTTPError

_LOCK=threading.Lock()
_cache=None
_CACHE_SECONDS=300
HOST="asit-desk-production.up.railway.app"

def install(db):
    db.run("""CREATE TABLE IF NOT EXISTS health_mail(
        mailbox TEXT PRIMARY KEY, attempted BIGINT NOT NULL, successful BIGINT NOT NULL, failed INTEGER NOT NULL)""")

def mail_result(db,mailbox,ok,now=None):
    stamp=int(time.time()) if now is None else int(now)
    db.run("""INSERT INTO health_mail VALUES(?,?,?,?)
        ON CONFLICT(mailbox) DO UPDATE SET attempted=excluded.attempted,
        successful=CASE WHEN excluded.failed=0 THEN excluded.successful ELSE health_mail.successful END,
        failed=excluded.failed""",mailbox,stamp,stamp if ok else 0,int(not ok))

def number(value,low=0,high=10**12):
    try:
        v=float(value)
        return round(v,3) if math.isfinite(v) and low<=v<=high else None
    except (TypeError,ValueError,OverflowError):return None

def allowed_url(value):
    try:
        u=urlsplit(str(value))
        hosts={HOST}
        configured=urlsplit(os.getenv("ASIT_PUBLIC_ORIGIN","")).hostname
        if configured:hosts.add(configured)
        return u.scheme=="https" and u.hostname in hosts and not u.username and not u.password and u.port in (None,443) and u.path.rstrip("/") in ("","/reportar","/health") and not u.query and not u.fragment
    except ValueError:return False

def parse_monitors(payload):
    if not isinstance(payload,dict) or payload.get("stat")!="ok" or not isinstance(payload.get("monitors"),list):
        raise ValueError("invalid provider response")
    result=[]
    for m in payload["monitors"][:100]:
        if not isinstance(m,dict) or not allowed_url(m.get("url")):continue
        path=urlsplit(m["url"]).path.rstrip("/")
        label={"/reportar":"Portal público","/health":"Salud del servidor"}.get(path,"Producción")
        points=[]
        for x in (m.get("response_times") or [])[:1000]:
            if isinstance(x,dict):
                stamp=number(x.get("datetime"));ms=number(x.get("value"),0,3600000)
                if stamp and ms is not None:points.append({"stamp":int(stamp),"ms":ms})
        points.sort(key=lambda x:x["stamp"])
        points=points[-96:]
        incidents=[]
        for x in (m.get("logs") or [])[:50]:
            if isinstance(x,dict) and str(x.get("type"))=="1":
                stamp=number(x.get("datetime"));duration=number(x.get("duration"))
                if stamp:incidents.append({"stamp":int(stamp),"duration":duration})
        ratios=str(m.get("custom_uptime_ratios") or "").split("-")
        status={"0":"Pausado","1":"Sin medición","2":"Operativo","8":"Inestable","9":"Caído"}.get(str(m.get("status")),"Desconocido")
        result.append(dict(label=label,status=status,uptime24=number(ratios[0],0,100),uptime7=number(ratios[1],0,100) if len(ratios)>1 else None,
                           average_ms=number(m.get("average_response_time"),0,3600000),points=points,incidents=incidents))
    return result

def provider(now):
    global _cache
    key=os.getenv("UPTIMEROBOT_API_KEY","").strip()
    if not key:return dict(status="Sin configurar",stamp=None,monitors=[])
    # One fetch per worker every five minutes, including failures. No key in URL.
    with _LOCK:
        if _cache and now-_cache["stamp"]<_CACHE_SECONDS:return _cache
        previous=_cache
        try:
            data=urlencode(dict(api_key=key,format="json",custom_uptime_ratios="1-7",response_times=1,response_times_limit=96,logs=1,logs_limit=20)).encode()
            req=Request("https://api.uptimerobot.com/v2/getMonitors",data=data,headers={"Accept":"application/json","Content-Type":"application/x-www-form-urlencoded"})
            with urlopen(req,timeout=4) as r:
                raw=r.read(2_000_001)
            if len(raw)>2_000_000:raise ValueError("oversize")
            monitors=parse_monitors(json.loads(raw))
            _cache=dict(status="Conectado" if monitors else "Sin monitores de ASIT DESK",stamp=now,data_stamp=now,monitors=monitors)
        except (OSError,ValueError,TypeError,KeyError,AttributeError):
            _cache=dict(status="Consulta no disponible",stamp=now,data_stamp=(previous or {}).get("data_stamp"),monitors=(previous or {}).get("monitors",[]))
        return _cache

def mail_status(db,now):
    from outlook import active_mailboxes
    rows=[]
    for target in active_mailboxes(db):
        mailbox=target["mailbox"]
        connected=bool(db.one("SELECT 1 FROM outlook_auth WHERE mailbox=?",mailbox))
        h=db.one("SELECT attempted,successful,failed FROM health_mail WHERE mailbox=?",mailbox)
        success=h["successful"] if h else 0
        age=max(0,now-success) if success else None
        status=("Desconectado" if not connected else "Sin medición" if not h else "Error" if h["failed"] else
                "Crítico" if age is None or age>=900 else "Advertencia" if age>=300 else "Operativo")
        rows.append(dict(name=target.get("area") or "Buzón general",status=status,last_success=success or None,age=age))
    return rows

def snapshot(db,now,pg):
    start=time.monotonic()
    db.one("SELECT 1 AS ok")
    database=dict(status="Operativo",query_ms=round((time.monotonic()-start)*1000,2),size_bytes=None,connections=None)
    if pg:
        row=db.one("SELECT pg_database_size(current_database()) AS size_bytes, (SELECT COUNT(*) FROM pg_stat_activity WHERE datname=current_database()) AS connections")
        database.update(dict(row))
    def counts(sql):
        return {str(r["status"]):int(r["n"]) for r in db.rows(sql)}
    outbox=counts("SELECT COALESCE(d.status,'en cola') AS status,COUNT(*) AS n FROM mail_out o LEFT JOIN outbox_delivery d ON d.outgoing=o.id GROUP BY COALESCE(d.status,'en cola')")
    notices=counts("SELECT status,COUNT(*) AS n FROM notification_email_delivery WHERE status<>'enviada' AND status<>'omitida' GROUP BY status")
    review=db.one("SELECT COUNT(*) AS n FROM mail_correlation_review")["n"]
    scan=db.one("SELECT scanned FROM notification_email_scan WHERE id=1")
    return dict(stamp=now,server="Operativo",database=database,uptime=provider(now),mailboxes=mail_status(db,now),
                outbox=outbox,notifications=notices,review=review,notification_scan=scan["scanned"] if scan else None)
