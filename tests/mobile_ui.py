"""Render the production templates with fixtures and exercise mobile layouts."""
from pathlib import Path
from urllib.parse import urlsplit

from jinja2 import Environment, FileSystemLoader, select_autoescape
from playwright.sync_api import sync_playwright

templates = Environment(loader=FileSystemLoader("templates"), autoescape=select_autoescape())
context = dict(
    user=dict(name="Ana Prueba", role="Técnico", id=1),
    permissions=dict(reports=True, slack=True), portal_widgets=True, admin=True,
    all_issues=[], issues=[], states=["Nueva"], priorities=["Media"], stats=[],
    projects=[dict(id=7, name="Proyecto de prueba", client_key="pemex",
                   responsible="Ana Prueba", description="Soporte")],
    clients={"pemex": "PEMEX"},
)


def serve(route):
    path = urlsplit(route.request.url).path
    if path in ("/", "/proyectos"):
        template = "panel.html" if path == "/" else "proyectos.html"
        html = templates.get_template(template).render(path=path, **context)
        route.fulfill(body=html, content_type="text/html")
    elif path.startswith("/static/") and Path(path[1:]).is_file():
        route.fulfill(path=path[1:])
    else:
        route.fulfill(status=404, body="")


Path("screenshots").mkdir(exist_ok=True)
with sync_playwright() as playwright:
    for engine, device in [("chromium", "Pixel 7"), ("webkit", "iPhone 13")]:
        browser = getattr(playwright, engine).launch()
        page = browser.new_page(**playwright.devices[device], service_workers="block")
        page.route("**/*", serve)
        for path, view in [("/", "resumen"), ("/proyectos", "proyectos")]:
            page.goto("https://desk.test" + path)
            if view == "resumen":
                grid = page.locator(".kpi-grid")
                assert grid.locator("article").count() == 7
                assert grid.evaluate("e => getComputedStyle(e).gridTemplateColumns.split(' ').length") == 1
            else:
                assert page.locator(".project-card-item").get_attribute("href") == "/proyectos/7"
            for theme in ("dark", "light"):
                if page.locator("html").get_attribute("data-theme") != theme:
                    page.locator("button[data-theme]").tap()
                assert page.locator("html").get_attribute("data-theme") == theme
                page.screenshot(path=f"screenshots/{engine}-{view}-{theme}.png", full_page=True)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        browser.close()
