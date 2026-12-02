"""The viewer is torn off the page while full: the page must not be left stuck."""
from drive import *
import re
IF = 'iframe[title="sp_viewer.sp_plan_viewer"]'
LEFT = "() => ({ html: document.documentElement.getAttribute('data-sp-full'), freed: document.querySelectorAll('[data-sp-free]').length, native: !!document.fullscreenElement, frames: document.querySelectorAll('iframe[data-sp-full]').length })"
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_context(viewport={"width":1536,"height":900}, color_scheme="dark").new_page()
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    open_project(pg, name="Torn", pdf=f"{S}/testset.pdf"); pg.get_by_role("button", name=re.compile("Index 6 sheets")).click(); settle(pg,5)
    fr = pg.frame_locator(IF); fr.locator("#fullbtn").click(); time.sleep(1); print("full:", pg.evaluate(LEFT))
    pg.evaluate("() => { const f = document.querySelector('iframe[title=\"sp_viewer.sp_plan_viewer\"]'); window._par = f.parentElement; window._f = f; f.remove(); }"); time.sleep(1)
    print("frame removed ->", pg.evaluate(LEFT))
    # a viewer that starts on a page still carrying the flags (its predecessor never got to tidy up)
    open_project(pg, name='Torn2', pdf=f'{S}/testset.pdf'); pg.get_by_role('button', name=re.compile('Index 6 sheets')).click(); settle(pg,5)
    pg.evaluate("() => { document.documentElement.setAttribute('data-sp-full','1'); document.querySelector('[data-testid=stMain]').setAttribute('data-sp-free','1'); }")
    F = [x for x in pg.frames if "sp_plan_viewer" in x.url][0]; F.evaluate("() => location.reload()"); settle(pg, 4)
    print("fresh viewer on a flagged page ->", pg.evaluate(LEFT), "| button there:", pg.frame_locator(IF).locator("#fullbtn").is_visible())
    print("errors", errs[:3]); b.close()
