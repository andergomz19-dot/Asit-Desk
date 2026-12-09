"""Browser presentation tests, with synthetic units and users."""
from pathlib import Path
from urllib.parse import parse_qs,urlsplit
from jinja2 import ChoiceLoader,DictLoader,Environment,FileSystemLoader,select_autoescape
from playwright.sync_api import expect,sync_playwright

env=Environment(loader=ChoiceLoader([DictLoader({
    "base.html":'<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">{% block view_assets %}{% endblock %}</head><body>{% block content %}{% endblock %}</body></html>'
}),FileSystemLoader("templates")]),autoescape=select_autoescape())
area=dict(key="2",name="Área Médica",available=1,total=2,away=1,people=[
    dict(name="Profesional de prueba",module="Incidencias",state="online",label="Disponible",initial=False),
    dict(name="Segunda persona",module=None,state="away",label="Ausente",initial=False),
])
other=dict(key="3",name="Redes Personas Físicas",available=0,total=0,away=0,people=[])

def main():
    with sync_playwright() as p:
        for name in ("chromium","webkit"):
            browser=getattr(p,name).launch()
            for width in (1366,390):
                page=browser.new_page(viewport={"width":width,"height":840})
                errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                state={"time":"12:00:00","fail":False}
                def serve(req):
                    url=urlsplit(req.request.url)
                    if url.path.startswith("/static/"):
                        return req.fulfill(path=str(Path("."+url.path)),content_type="text/css" if url.path.endswith(".css") else "application/javascript")
                    if state["fail"]:return req.fulfill(status=503,body="No disponible")
                    selected=area if parse_qs(url.query).get("area")==["2"] else None
                    html=env.get_template("operations_live.html").render(ops=dict(areas=[area,other],selected=selected,
                       recent=[dict(person="Profesional de prueba",module="Incidencias",action="Seguimiento",stamp="11:51")],
                       available=1,total=2,updated=state["time"]))
                    req.fulfill(body=html.encode("utf-8"),content_type="text/html; charset=utf-8")
                print(f"Operación en vivo: {name}, {width}px", flush=True)
                page.route("**/*",serve);page.goto("https://desk.test/operacion-en-vivo")
                expect(page.get_by_role("heading",name="Operación en vivo")).to_be_visible()
                expect(page.locator(".ops-area")).to_have_count(2)
                expect(page.get_by_text("Profesional de prueba")).to_have_count(0)
                page.get_by_role("link",name="Área Médica",exact=False).click()
                expect(page.get_by_role("heading",name="Área Médica")).to_be_visible()
                expect(page.get_by_text("Profesional de prueba",exact=True)).to_be_visible()
                expect(page.get_by_text("Seguimiento",exact=True)).to_be_visible()
                state["time"]="12:00:30";page.get_by_role("button",name="Actualizar").click()
                expect(page.get_by_text("12:00:30",exact=True)).to_be_visible()
                state["fail"]=True;page.get_by_role("button",name="Actualizar").click()
                expect(page.get_by_role("status")).to_contain_text("Se conserva la última lectura.")
                expect(page.get_by_text("Seguimiento",exact=True)).to_be_visible()
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+2")
                assert not errors,errors
                page.close()
            browser.close()
    print("OPERATION_LIVE_BROWSER_OK: desktop/mobile, area navigation, refresh and preserved failure state")
if __name__=="__main__": main()
