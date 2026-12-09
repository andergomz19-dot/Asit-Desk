"""Browser checks for the command center, without live credentials or real monitor calls."""
from pathlib import Path
from urllib.parse import urlsplit
from jinja2 import Environment,FileSystemLoader,select_autoescape
from playwright.sync_api import sync_playwright,expect

env=Environment(loader=FileSystemLoader("templates"),autoescape=select_autoescape())
env.globals.update(svg=lambda name,size:"")
# Render the actual template, replacing only shared shell in the fixture.
from jinja2 import DictLoader,ChoiceLoader
env.loader=ChoiceLoader([DictLoader({"base.html":"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">{% block view_assets %}{% endblock %}</head><body>{% block content %}{% endblock %}</body></html>""","ui-icon.html":"{% macro svg(name,size) %}<svg width='{{size}}' height='{{size}}' aria-hidden='true'></svg>{% endmacro %}"}),env.loader])
html=env.get_template("health_center.html").render()
stamp=1796842800
monitor=dict(label="Producción",status="Operativo",uptime24=99.9,uptime7=99.99,average_ms=73,points=[dict(stamp=stamp-300,ms=55),dict(stamp=stamp,ms=91)],incidents=[dict(stamp=stamp-600,duration=60)])
other=dict(monitor,label="Portal público",points=[dict(stamp=stamp,ms=42)],incidents=[])
def main():
    with sync_playwright() as pw:
        for engine in ("chromium","webkit"):
            browser=getattr(pw,engine).launch()
            for width,height in ((1366,768),(390,844)):
                page=browser.new_page(viewport=dict(width=width,height=height),reduced_motion="reduce")
                state={"mode":"ok"}
                errors=[];page.on("pageerror",lambda exc:errors.append(str(exc)))
                def serve(route):
                    path=urlsplit(route.request.url).path
                    if path=="/api/health-center":
                        if state["mode"]=="error":return route.fulfill(status=503,body="error")
                        unavailable=state["mode"]=="stale"
                        route.fulfill(json=dict(stamp=stamp,server="Operativo",database=dict(status="Operativo",query_ms=1.25,size_bytes=900000000,connections=3),uptime=dict(status="Consulta no disponible" if unavailable else "Conectado",data_stamp=stamp,monitors=[monitor,other]),mailboxes=[dict(name="Buzón general",status="Operativo",last_success=stamp)],outbox={},notifications={},review=0,notification_scan=stamp))
                    elif path.startswith("/static/"):
                        route.fulfill(path=str(Path("."+path)),content_type="text/css" if path.endswith(".css") else "application/javascript")
                    else:route.fulfill(body=html,content_type="text/html; charset=utf-8")
                page.route("**/*",serve);page.goto("https://desk.test/health-center")
                expect(page.locator("#hc-global")).to_have_text("Operativo")
                expect(page.locator(".hc-kpi")).to_have_count(6)
                expect(page.locator("#hc-chart svg")).to_be_visible()
                page.locator("#hc-monitor-select").select_option("1")
                expect(page.locator("#hc-chart-summary")).to_contain_text("42 ms")
                page.locator(".hc-samples summary").click()
                expect(page.locator("#hc-samples tbody tr")).to_have_count(1)
                page.locator(".hc-samples summary").click()
                page.locator("#hc-history-open").click()
                expect(page.locator("#hc-history-dialog")).to_be_visible()
                page.locator("#hc-history-dialog [data-hc-close]").click()
                expect(page.locator("#hc-history-dialog")).to_be_hidden()
                page.locator("#hc-infra-open").click()
                expect(page.locator("#hc-infra")).to_contain_text("Conexiones PostgreSQL")
                page.locator("#hc-infra-dialog [data-hc-close]").click()
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+2")
                state["mode"]="stale";page.locator("#hc-refresh").click()
                expect(page.locator("#hc-global")).to_have_text("Sin medición completa")
                expect(page.locator("#hc-monitors")).to_contain_text("Sin confirmar")
                state["mode"]="error";page.locator("#hc-refresh").click()
                expect(page.locator("#hc-global")).to_have_text("Sin conexión")
                assert not errors,errors
                page.close()
            browser.close()
    print("HEALTH_CENTER_BROWSER_OK: Chromium/WebKit, desktop/mobile, charts, dialogs, stale and failure")
if __name__=="__main__":main()
