"""A markup starts an RFI: the note and the sheet arrive in the form."""
from drive import *
import re
IF = 'iframe[title="sp_viewer.sp_plan_viewer"]'
def exc(pg, tag):
    if pg.locator('[data-testid="stException"]').count(): print(f"!! EXCEPTION at {tag}:", pg.locator('[data-testid="stException"]').first.inner_text()[:1200])
    if pg.get_by_text("hit a problem").count(): print(f"!! SECTION PROBLEM at {tag}:", pg.locator("code").first.inner_text()[-1500:])
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_context(viewport={"width":1536,"height":900}, color_scheme="dark").new_page()
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    open_project(pg, name="RFI job", pdf=f"{S}/testset.pdf")
    pg.get_by_role("button", name=re.compile("Index 6 sheets")).click(); settle(pg,5)
    fr = pg.frame_locator(IF); F = lambda: [x for x in pg.frames if "sp_plan_viewer" in x.url][0]
    def at(fx, fy):
        ib = pg.locator(IF).bounding_box(); r = F().evaluate("() => { const r = document.getElementById('stage').getBoundingClientRect(); return [r.left, r.top, r.width, r.height] }"); return ib["x"] + r[0] + fx * r[2], ib["y"] + r[1] + fy * r[3]
    fr.locator("#fullbtn").click(); time.sleep(1)
    fr.locator('button[data-tool="mk"]').click(); time.sleep(.4)
    pg.mouse.click(*at(.30, .30)); time.sleep(.2); pg.mouse.click(*at(.48, .46)); time.sleep(.4)
    fr.locator("#aski").fill("Hood conflicts with beam"); fr.locator("#asky").click(); time.sleep(.5)
    fr.locator('button[data-mk="rfi"]').click(); time.sleep(.2); pg.mouse.click(*at(.75, .75)); time.sleep(.4); print("miss ->", fr.locator("#hint").inner_text()[:70])
    pg.mouse.click(*at(.40, .40)); settle(pg, 3); exc(pg, "to rfi")
    print("tab now:", pg.locator('[role="tab"][aria-selected="true"]').first.inner_text(), "| full screen left:", pg.evaluate("() => document.querySelectorAll('[data-sp-full]').length") == 0)
    print("banner:", pg.get_by_text(re.compile("Started from a markup")).first.inner_text()[:90] if pg.get_by_text(re.compile("Started from a markup")).count() else "MISSING")
    print("issue box:", pg.get_by_label(re.compile("What's the issue")).input_value())
    print("drawing refs:", pg.locator('[data-testid="stMultiSelect"]').first.inner_text().replace("\n", " ")[:80])
    pg.screenshot(path=f"{S}/rfi_seed.png")
    pg.get_by_role("button", name="Clear", exact=True).click(); settle(pg, 2); print("cleared -> box:", repr(pg.get_by_label(re.compile("What's the issue")).input_value()))
    print("errors", errs[:3]); b.close()
