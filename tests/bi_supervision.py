"""BI supervision scope, calendar periods, current assignment productivity, export isolation."""
import io,json,os,sys,tempfile,time
from pathlib import Path
from urllib.parse import urlencode
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
def main():
    with tempfile.TemporaryDirectory() as tmp:
        for k in ("DATABASE_URL","RAILWAY_ENVIRONMENT_ID","ASIT_SUPERUSER_RFC","ASIT_SECOND_SUPERUSER_NAME"):
            os.environ.pop(k,None)
        from cryptography.fernet import Fernet
        os.environ.update(SQLITE_PATH=tmp+"/bi.sqlite",ADMIN_RFC="DEMO000101AAA",ADMIN_INITIAL_PASSWORD="SoloPrueba12345678",ASIT_SECURITY_KEY=Fernet.generate_key().decode())
        if os.getenv("ASIT_AUDIT_POSTGRES")=="1":
            import psycopg2
            dsn="postgresql://asit_test:asit_test@127.0.0.1:5432/asit_test"
            with psycopg2.connect(dsn) as connection:
                with connection.cursor() as cur:cur.execute("CREATE SCHEMA bi_supervision_test")
            os.environ["DATABASE_URL"]=dsn+"?options=-csearch_path%3Dbi_supervision_test"
        import desk,bi
        from openpyxl import load_workbook
        from datetime import datetime
        desk.initialize();db=desk.DB()
        now=int(time.time())
        def user(i,role,area):
            did=db.one("SELECT id FROM iam_departments WHERE name=?",area)["id"] if area else None
            uid=db.one("INSERT INTO users(rfc,name,department,department_id,role,password,first_login) VALUES(?,?,?,?,?,'test',0) RETURNING id",f"TEST001{i:03d}ABC",f"QA {i}",area,did,role)["id"]
            return uid
        sup=user(1,"Supervisor","Sistemas");agent=user(2,"Agente","Sistemas");idle=user(3,"Agente","Sistemas");other=user(4,"Agente","Redes Farmacia");missing=user(5,"Supervisor","")
        pid=db.one("INSERT INTO projects(name,description,owner) VALUES('QA BI','Sintético',1) RETURNING id")["id"]
        for uid in (sup,agent,idle,other,missing):
            db.run("INSERT INTO members VALUES(?,?)",pid,uid)
        for key,uid in (("supervisor",sup),("admin",1),("missing",missing)):
            db.run("UPDATE users SET first_login=0 WHERE id=?",uid)
            db.run("INSERT INTO sessions VALUES(?,?,?,?)",desk.digest(key),uid,"csrf",now+7200)
            desk.security.record_session(db,desk.digest(key),now,True)
        def ticket(title,area,assignee,state="Nueva"):
            iid=desk.issue_lifecycle.create(db,pid,title,"Sintético","Media",state,1,assignee,now)
            db.run("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?)",iid,1,"Creación sintética",now)
            desk.assign_folio(db,iid,"pemex")
            db.run("INSERT INTO issue_class(issue,kind,area) VALUES(?,'',?) ON CONFLICT(issue) DO UPDATE SET area=excluded.area",iid,area)
            return iid
        a=ticket("Local pendiente","Sistemas",agent);b=ticket("Local resuelta","Sistemas",agent,"Resuelta");c=ticket("FARMACIA_PRIVADA","Redes Farmacia",other)
        db.conn.commit()
        def call(path,cookie="supervisor",expected=200):
            route,_,qs=path.partition("?")
            env=dict(PATH_INFO=route,QUERY_STRING=qs,REQUEST_METHOD="GET",CONTENT_LENGTH="0",HTTP_COOKIE="desk="+cookie)
            env["wsgi.input"]=io.BytesIO(b"");got=[]
            raw=b"".join(desk.application(env,lambda s,h:got.append(int(s.split()[0]))))
            assert got[0]==expected,(path,cookie,got,raw[:500]);return raw
        path="/api/reportes/bi-data?period=day"
        data=json.loads(call(path))
        assert {r["id"] for r in data["tickets"]}=={a,b},data["tickets"]
        assert data["options"]["areas"]==["Sistemas"]
        assert str(other) not in {k for k,v in data["options"]["responsables"]}
        people={p["id"]:p for p in data["productivity"]}
        assert set(people)=={agent,idle} and people[agent]["assigned"]==2 and people[agent]["final"]==1 and people[agent]["pending"]==1 and people[agent]["rate"]==50
        assert people[idle]["assigned"]==0 and people[idle]["rate"] is None
        assert not json.loads(call(path+"&area=Redes+Farmacia"))["tickets"]
        assert not json.loads(call(path,cookie="missing"))["tickets"]
        assert c in {r["id"] for r in json.loads(call(path,cookie="admin"))["tickets"]}
        html=call("/reportes?period=day")
        assert b"FARMACIA_PRIVADA" not in html and b"bi-productivity-rows" in html
        for route in ("/reportes/exportar-excel-bi","/reportes/excel"):
            book=load_workbook(io.BytesIO(call(route+"?period=day")))
            assert all("FARMACIA_PRIVADA" not in str(cell.value) for sheet in book for row in sheet.iter_rows() for cell in row)
            assert book["Detalle_Tickets"].max_row==3
        for kind in ("day","week","month"):
            result,start,end=bi.filters({"QUERY_STRING":urlencode({"period":kind})},now,desk.Notice)
            assert end==bi.day(now) and result["period"]==kind
            assert start==end if kind=="day" else start.weekday()==0 if kind=="week" else start.day==1
        call("/api/reportes/bi-data?period=bad",expected=400)
        db.conn.close();print("BI_SUPERVISION_OK: scoped API, HTML, XLSX, zero-load agents, date presets")
        if "--browser" in sys.argv:verify_browser(desk,bi.day(now).isoformat())

def verify_browser(desk,today):
    from threading import Thread
    from wsgiref.simple_server import WSGIRequestHandler,make_server
    from playwright.sync_api import expect,sync_playwright
    class Quiet(WSGIRequestHandler):
        def log_message(self,*args):pass
    with make_server("127.0.0.1",0,desk.application,handler_class=Quiet) as server:
        worker=Thread(target=server.serve_forever,daemon=True);worker.start()
        base=f"http://127.0.0.1:{server.server_port}"
        try:
            with sync_playwright() as p:
                for engine in ("chromium","webkit"):
                    browser=getattr(p,engine).launch()
                    for width in (1366,390):
                        ctx=browser.new_context(viewport={"width":width,"height":850},service_workers="block")
                        ctx.add_cookies([{"name":"desk","value":"supervisor","url":base}])
                        page=ctx.new_page()
                        errors=[];requests=[]
                        page.on("pageerror",lambda e:errors.append(str(e)))
                        page.on("request",lambda r:requests.append(r.url) if "/api/reportes/bi-data?" in r.url else None)
                        page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base+"/") else r.abort())
                        page.clock.install()
                        page.goto(base+"/reportes?period=day",wait_until="domcontentloaded")
                        expect(page.locator("#bi-productivity-rows .bi-agent-link")).to_have_count(2)
                        expect(page.locator("#bi-range-label")).to_contain_text("Por día")
                        assert page.locator("#bi").evaluate("el=>getComputedStyle(el).backgroundColor")=="rgb(244, 247, 251)"
                        assert not page.locator("[data-bi-quick='cliente_operativo'],[data-bi-group='cliente'],[data-bi-group='cliente_operativo']").count()
                        assert not page.locator(".bi-range").evaluate("el=>el.open")
                        for period,label in (("week","Por semana"),("month","Por mes"),("day","Por día")):
                            page.locator("#bi-range-label").click()
                            with page.expect_response(lambda r:"/api/reportes/bi-data?" in r.url and "period="+period in r.url):
                                page.locator("[data-bi-quick-period='"+period+"']").click()
                            expect(page.locator("#bi-range-label")).to_contain_text(label)
                            assert not page.locator(".bi-range").evaluate("el=>el.open")
                        page.locator("#bi-range-label").click()
                        page.locator("#bi-custom-period").click()
                        expect(page.locator("#bi-custom-dates")).to_be_visible()
                        page.locator("[data-bi-quick='date_from']").fill(today)
                        page.locator("[data-bi-quick='date_to']").fill(today)
                        with page.expect_response(lambda r:"/api/reportes/bi-data?" in r.url and "period=custom" in r.url):
                            page.locator("#bi-custom-apply").click()
                        expect(page.locator("#bi-range-label")).to_contain_text("Personalizado")
                        assert not page.locator(".bi-range").evaluate("el=>el.open")
                        initial=len(requests)
                        page.clock.fast_forward(290000)
                        assert len(requests)==initial,(requests,initial)
                        with page.expect_response(lambda r:"/api/reportes/bi-data?" in r.url):
                            page.clock.fast_forward(12000)
                        assert len(requests)==initial+1
                        assert not errors,errors
                        assert page.locator("#bi").evaluate("el=>el.getBoundingClientRect().right <= innerWidth+1")
                        ctx.close()
                    browser.close()
        finally:
            server.shutdown();worker.join()
    print("BI_BROWSER_OK: desktop/mobile, light theme, period close, calendar, five-minute refresh")
if __name__=="__main__":main()
