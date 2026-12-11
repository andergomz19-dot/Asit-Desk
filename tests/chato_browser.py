"""Browser smoke test for the Chato avatar on desktop and mobile."""
import json,sys
from pathlib import Path
from jinja2 import Environment,FileSystemLoader,select_autoescape
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import chato

def main():
    cfg=chato.context("/incidencias/123","panel",{"help":True,"tickets":True,"tasks":True,"respond":True})
    env=Environment(loader=FileSystemLoader(str(ROOT/"templates")),autoescape=select_autoescape())
    markup=env.get_template("partials/_chato.html").render(chato=cfg,csrf="test-csrf")
    html='<html lang="es"><head><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="/static/chato.css"></head><body><main>Incidencias</main>'+markup+'<script src="/static/chato.js"></script></body></html>'
    with sync_playwright() as p:
        browser=p.chromium.launch()
        for width,height in ((1280,800),(390,844),(360,640)):
            page=browser.new_page(viewport=dict(width=width,height=height))
            sent=[]
            def route(r):
                path=r.request.url.split("https://asit.test",1)[-1]
                if path=="/":
                    return r.fulfill(body=html,content_type="text/html")
                if path=="/api/ayuda":
                    data=json.loads(r.request.post_data)
                    assert r.request.headers.get("x-csrftoken")=="test-csrf"
                    sent.append(data)
                    return r.fulfill(json=dict(mode="manual",answer="Consulta los filtros. <script>no ejecutar</script>",sources=[dict(id="bandeja",title="Bandeja")],links=[dict(url="/incidencias"),dict(url="https://malicious.test")]))
                if path.startswith("/static/"):
                    file=ROOT/"static"/path.split("/")[-1]
                    if file.is_file():return r.fulfill(path=str(file))
                return r.fulfill(status=404,body="")
            page.route("https://asit.test/**",route)
            page.goto("https://asit.test/")
            expect(page.locator("#chato-panel")).to_be_hidden()
            page.locator("#chato-launch").click()
            expect(page.locator("#chato-panel")).to_be_visible()
            expect(page.locator("#chato-module")).to_have_value("incidencias")
            assert page.locator("#chato-panel").bounding_box()["width"]<=width
            page.locator("#chato-question").fill("¿Cómo filtro las incidencias?")
            page.locator("#chato-send").click()
            expect(page.locator(".chato-answer")).to_contain_text("Consulta los filtros.")
            assert sent[0]==dict(question="¿Cómo filtro las incidencias?",module="incidencias",intent="guide",history=[])
            assert page.locator(".chato-answer script").count()==0
            assert page.locator('.chato-answer a[href="https://malicious.test"]').count()==0
            page.locator("#chato-question").fill("¿Y después?")
            page.locator("#chato-send").click()
            expect(page.locator(".chato-answer")).to_have_count(2)
            assert sent[1]["history"]==["¿Cómo filtro las incidencias?"]
            page.locator("#chato-clear").click()
            expect(page.locator(".chato-answer")).to_have_count(0)
            page.locator("#chato-close").click()
            expect(page.locator("#chato-panel")).to_be_hidden()
            page.close()
        browser.close()
    print("Chato: navegador, avatar, contexto, historial, seguridad de enlaces y tamaños verificados.",flush=True)
if __name__=="__main__":main()
