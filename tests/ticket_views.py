"""Authenticated WSGI regression for ticket views; synthetic data only."""
import io
import os
import re
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def run():
    with tempfile.TemporaryDirectory() as tmp:
        for key in ("DATABASE_URL", "RAILWAY_ENVIRONMENT_ID", "MS_CLIENT_ID", "MS_CLIENT_SECRET"):
            os.environ.pop(key, None)
        os.environ.update(SQLITE_PATH=tmp+"/test.sqlite", ADMIN_RFC="DEMO000101AAA",
                          ASIT_SUPERUSER_RFC="DEMO000101AAA", ADMIN_INITIAL_PASSWORD="SoloTest12345678")
        import desk

        desk.initialize()
        db=desk.DB()
        now=int(time.time())
        root=desk.superuser.owner_id(db)
        db.run("UPDATE users SET first_login=0 WHERE id=?",root)
        area="Redes Personas Morales"
        dest="Redes Farmacia"

        def member(rfc,name,department,role):
            return db.one("INSERT INTO users(rfc,name,department,role,password,first_login) VALUES(?,?,?,?,'test',0) RETURNING id",
                          rfc,name,department,role)["id"]

        own=member("TEST000101ABC","Agente propio",area,"Agente")
        another=member("TEST000102ABC","Agente alterno",dest,"Agente")
        requester=member("TEST000103ABC","Solicitante",area,"Usuario")
        project=db.one("INSERT INTO projects(name,description,owner) VALUES('Principal','',?) RETURNING id",root)["id"]
        for token,uid in (("root",root),("own",own),("another",another),("requester",requester)):
            db.run("INSERT INTO members VALUES(?,?)",project,uid)
            db.run("INSERT INTO sessions VALUES(?,?,?,?)",desk.digest(token),uid,"csrf",now+7200)
            desk.security.record_session(db,desk.digest(token),now,True)
            db.run("INSERT INTO guided_tour_state(uid,completed,deferred_session) VALUES(?, ?, '')",uid,now)

        def issue(title,state,assignee,department=area):
            iid=desk.issue_lifecycle.create(db,project,title,"Prueba", "Media",state,requester,assignee,now-4)
            desk.assign_folio(db,iid,"general")
            db.run("INSERT INTO issue_class VALUES(?,?,?)",iid,"official-sla-16" if department==area else "",department)
            return iid

        assigned=issue("Asignada visible","En atención",own)
        external=issue("Asignada fuera de área","En atención",own,dest)
        not_mine=issue("No asignada a mí","En atención",another)
        resolve=issue("Resolución acreditada","Resuelta",another)
        close=issue("Resolución antes de cierre","Cerrada",another)
        other_result=issue("Resuelta por otra persona","Resuelta",own)
        transfer=issue("Transferida por mí","En atención",another)
        agent_transfer=issue("Transferida por agente","En atención",own)
        fake=issue("Comentario, no reasignación","Escalada",None)
        for iid,uid in ((resolve,own),(close,own),(other_result,another)):
            db.run("INSERT INTO resolutions VALUES(?,?)",iid,uid)
        db.run("INSERT INTO events(issue,author,body,stamp) VALUES(?,?,?,?)",
               fake,root,"Reasignación: A → B\nClasificación: Ejemplo",now-2)
        others={issue(f"Asignada lote {i:02d}","En atención",own) for i in range(52)}
        db.conn.commit()

        def call(path="/incidencias",token="own",form=None,status=200):
            route,_,query=path.partition("?")
            b=urlencode(dict(csrf="csrf",**form)).encode() if form is not None else b""
            env=dict(PATH_INFO=route,QUERY_STRING=query,REQUEST_METHOD="POST" if form is not None else "GET",
                     CONTENT_LENGTH=str(len(b)),CONTENT_TYPE="application/x-www-form-urlencoded",HTTP_COOKIE="desk="+token)
            env["wsgi.input"]=io.BytesIO(b)
            result=[]
            html=b"".join(desk.application(env,lambda s,h:result.append((int(s.split()[0]),dict(h))))).decode()
            assert result[0][0]==status,(path,token,result,html[:250])
            return html

        def ids(html):
            return {int(x) for x in re.findall(r'<tr [^>]*data-id="(\d+)"',html)}

        for token in ("root","own","another","requester"):
            h=call(token=token)
            assert all(label in h for label in ("Todas las incidencias","Mis asignadas","Mis reasignadas","Mis resueltas"))
            assert resolve not in ids(h)
        first=call("/incidencias?vista=asignadas&uid="+str(another))
        second=call("/incidencias?vista=asignadas&page=2")
        assert len(ids(first))==50 and len(ids(second))==4
        assert ids(first).isdisjoint(ids(second))
        assert ids(first)|ids(second)==others|{assigned,agent_transfer}
        assert "vista=asignadas&amp;page=2" in first
        assert ids(call("/incidencias?vista=asignadas&q=visible"))=={assigned}
        assert ids(call("/incidencias?vista=asignadas",token="requester"))==set()
        assert ids(call("/incidencias?vista=resueltas"))=={resolve,close}
        assert ids(call("/incidencias?vista=resueltas&estado=Cerrada"))=={close}
        assert ids(call("/incidencias?vista=resueltas",token="another"))==set()
        assert ids(call("/incidencias?vista=no-existe"))==ids(call())

        escalated_path="/incidencias?estado=Escalada&group=estatus"
        escalated=call(escalated_path,token="root")
        assert ids(escalated)=={fake}
        assert 'value="Escalada" selected>Reasignada</option>' in escalated
        assert 'data-estatus="Escalada"' in escalated
        assert '<span class="cell-name">Reasignada</span>' in escalated
        assert db.one("SELECT state FROM issues WHERE id=?",fake)["state"]=="Escalada"

        move=dict(action="send",version=now-4,state="reasignar",reassignment_area=dest,body="")
        call("/incidencias/"+str(transfer),token="root",form=move,status=303)
        call("/incidencias/"+str(agent_transfer),form=move,status=303)
        assert ids(call("/incidencias?vista=reasignadas",token="root"))=={transfer}
        assert ids(call("/incidencias?vista=reasignadas",token="own"))==set()  # Agent no longer has access.
        assert ids(call("/incidencias?vista=reasignadas",token="another"))==set()  # Not the actor.
        db.run("UPDATE issues SET state='Cerrada' WHERE id=?",transfer)
        db.conn.commit()
        assert ids(call("/incidencias?vista=reasignadas",token="root"))=={transfer}
        assert not ids(call("/incidencias?vista=reasignadas&estado=__active__",token="root"))
        db.conn.close()
        if "--browser" in sys.argv:
            verify_browser(desk, resolve, fake)


def verify_browser(desk, resolved_id, escalated_id):
    from threading import Thread
    from wsgiref.simple_server import WSGIRequestHandler, make_server
    from playwright.sync_api import expect, sync_playwright

    class QuietHandler(WSGIRequestHandler):
        def log_message(self,*_args):
            pass

    with make_server("127.0.0.1",0,desk.application,handler_class=QuietHandler) as server:
        worker=Thread(target=server.serve_forever,daemon=True)
        worker.start()
        base=f"http://127.0.0.1:{server.server_port}"
        try:
            with sync_playwright() as p:
                for engine in os.environ.get("TICKET_TEST_ENGINES","chromium,webkit").split(","):
                    binary=os.environ.get("TICKET_CHROME") if engine=="chromium" else None
                    browser=getattr(p,engine).launch(**({"executable_path":binary} if binary else {}))
                    for width in (1280,390):
                        c=browser.new_context(viewport={"width":width,"height":850},service_workers="block")
                        c.add_cookies([{"name":"desk","value":"own","url":base}])
                        page=c.new_page()
                        page.set_default_navigation_timeout(8000)
                        page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base+"/") else r.abort())
                        page.goto(base+"/incidencias",wait_until="domcontentloaded")
                        selector=page.get_by_role("combobox",name="Vista de incidencias")
                        expect(selector).to_be_visible()
                        expect(selector).to_have_value("todas")
                        assert selector.evaluate("el => el.getBoundingClientRect().right <= innerWidth")
                        with page.expect_navigation():
                            selector.select_option("resueltas")
                        expect(selector).to_have_value("resueltas")
                        expect(page.locator("#triage tbody tr[data-id]:visible")).to_have_count(2)
                        with page.expect_navigation():
                            page.get_by_role("searchbox",name="Buscar incidencias").press_sequentially("acreditada")
                            page.locator("#quick-search").press("Enter")
                        assert "vista=resueltas" in page.url and "q=acreditada" in page.url
                        expect(page.locator(f"#triage tbody tr[data-id='{resolved_id}']")).to_be_visible()
                        expect(page.locator("#triage tbody tr[data-id]:visible")).to_have_count(1)
                        clear=page.get_by_role("button",name="Limpiar búsqueda")
                        expect(clear).to_be_visible()
                        with page.expect_navigation():
                            clear.click()
                        assert "vista=resueltas" in page.url and "q=" not in page.url
                        expect(page.locator("#quick-search")).to_have_value("")
                        expect(clear).to_be_hidden()
                        expect(page.locator("#triage tbody tr[data-id]:visible")).to_have_count(2)
                        with page.expect_navigation():
                            page.locator("#quick-search").fill("acreditada")
                            page.get_by_role("button",name="Buscar",exact=True).click()
                        expect(page.locator("#triage tbody tr[data-id]:visible")).to_have_count(1)
                        with page.expect_navigation():
                            page.locator("#reset").click()
                        expect(selector).to_have_value("resueltas")
                        expect(page.locator("#triage tbody tr[data-id]:visible")).to_have_count(2)
                        c.add_cookies([{"name":"desk","value":"root","url":base}])
                        page.goto(base+"/incidencias?"+urlencode({"estado":"Escalada","group":"estatus","q":"Comentario, no reasignación"}),wait_until="domcontentloaded")
                        badge=page.locator(f"tr[data-id='{escalated_id}'] [data-cell='estatus']")
                        expect(badge).to_have_text("Reasignada")
                        expect(badge).to_have_attribute("data-asit-action","status-escalada")
                        expect(page.locator(".group-title")).to_contain_text("Reasignada (1)")
                        badge.evaluate("el => el.click()")
                        expect(page.locator("#choices").get_by_role("button",name="Reasignada",exact=True)).to_have_attribute("aria-pressed","true")
                        c.close()
                    browser.close()
        finally:
            server.shutdown()
            worker.join()


if __name__=="__main__":
    run()
    print("Vistas de incidencias: actor, alcance, estatus, búsqueda y paginación correctos")
