"""Exercise production task modal on Chromium and WebKit without live data."""
from pathlib import Path
from urllib.parse import urlsplit
from jinja2 import Environment,FileSystemLoader,select_autoescape
from playwright.sync_api import sync_playwright,expect
env=Environment(loader=FileSystemLoader("templates"),autoescape=select_autoescape())
markup=env.get_template("partials/_tasks_table.html").render(csrf="test")
html='<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="/static/personal-tasks.css"><script defer src="/static/personal-tasks.js"></script></head><body>'+markup+'</body></html>'
def main():
    with sync_playwright() as p:
        for engine in ("chromium","webkit"):
            browser=getattr(p,engine).launch()
            for width,can_assign in ((1280,True),(390,True),(390,False)):
                print(f"Testing {engine}, width={width}, assign={can_assign}",flush=True)
                page=browser.new_page(viewport=dict(width=width,height=844),has_touch=True)
                page.on("pageerror",lambda exc: print("PAGE_ERROR",exc,flush=True))
                people=[dict(id=1,name="Ana creadora"),dict(id=2,name="Agente autorizado")]
                data=dict(uid=1,people=people,assignable=[1,2] if can_assign else [1],supervisor=True,tasks=[],permissions=dict(tasks_create=True,tasks_edit=True,tasks_delete=True,tasks_assign=can_assign,tasks_manage_team=can_assign))
                sent=[]
                def serve(route):
                    path=urlsplit(route.request.url).path
                    if path=="/api/tareas":
                        if route.request.method=="POST":
                            assert route.request.headers["x-csrftoken"]=="test"
                            sent.append(route.request.post_data_json)
                        route.fulfill(json=data)
                    elif path.startswith("/static/"):
                        route.fulfill(path=str(Path("."+path)),content_type="text/css" if path.endswith(".css") else "application/javascript")
                    else:route.fulfill(body=html,content_type="text/html; charset=utf-8")
                page.route("**/*",serve)
                page.goto("https://desk.test/?tab=tareas")
                assert page.evaluate("document.characterSet").upper()=="UTF-8"
                page.get_by_role("button",name="Filtrar tareas",exact=True).click()
                expect(page.locator("#pt-filters")).to_be_visible()
                page.locator("#pt-person").select_option("2")
                page.locator("#pt-filters").get_by_role("button",name="Cerrar",exact=True).click()
                expect(page.locator("#pt-filters")).to_be_hidden()
                expect(page.locator("#pt-scope")).to_contain_text("Vista de equipo")
                page.get_by_role("button",name="Crear tarea en Nuevas").click()
                expect(page.locator("#pt-owner")).to_have_value("1")
                expect(page.locator("#pt-title")).to_be_focused()
                expect(page.get_by_role("radio",name="Amarillo")).to_be_checked()
                expect(page.locator("#pt-editor input[name=pt-color]")).to_have_count(8)
                if can_assign:
                    expect(page.locator("#pt-owner")).to_be_enabled()
                    page.locator("#pt-owner").select_option("2")
                else:expect(page.locator("#pt-owner")).to_be_disabled()
                page.get_by_role("radio",name="Rojo").check()
                page.locator("#pt-title").fill("Tarea sintética")
                page.locator("#pt-due").fill("2026-12-09")
                page.locator("#pt-description").fill("Detalle de prueba")
                assert page.evaluate("document.querySelector('#pt-editor').scrollWidth <= document.querySelector('#pt-editor').clientWidth+1")
                expect(page.locator("#pt-editor")).to_be_visible()
                more=page.locator("#pt-more")
                expect(more).to_be_visible()
                expect(more).to_be_enabled()
                expect(more).to_have_attribute("aria-label","Guardar y añadir otra")
                more.scroll_into_view_if_needed()
                page.get_by_role("button",name="Guardar y añadir otra",exact=True).click(timeout=10000)
                expect(page.locator("#pt-title")).to_have_value("")
                expect(page.locator("#pt-owner")).to_have_value("1")
                expect(page.get_by_role("radio",name="Amarillo")).to_be_checked()
                assert sent and sent[0]["owner"]==(2 if can_assign else 1) and sent[0]["color"]=="red" and sent[0]["due"]=="2026-12-09"
                page.locator("#pt-cancel").click()
                expect(page.locator("#pt-editor")).to_be_hidden()
                page.close()
            browser.close()
    print("TASKS_BROWSER_OK Chromium/WebKit, desktop/mobile, owner, permissions, colors and create another")
if __name__=="__main__":main()
