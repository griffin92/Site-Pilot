"""Pictures of full screen for the write-up, and the toolbar at a few widths."""
from drive import *
import re, os
open("/tmp/sp_fake_names", "w").write("A-100 - BASEMENT PARTITION PLAN")
IF = 'iframe[title="sp_viewer.sp_plan_viewer"]'
with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(viewport={"width":1536,"height":864}, color_scheme="dark", device_scale_factor=2); pg = ctx.new_page()
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    open_project(pg, name="Basement build-out", pdf=f"{S}/testset9.pdf")
    pg.get_by_role("button", name=re.compile("Index 1 sheet")).click(); settle(pg,5)
    fr = pg.frame_locator(IF)
    sc = fr.locator("#scalebtn"); sc.click(); time.sleep(.3); fr.locator("#menu").get_by_text(re.compile(r'^1/4" = 1')).first.click(); time.sleep(.4)
    pg.screenshot(path=f"{S}/full-screen-before.png")
    fr.locator("#fullbtn").click(); time.sleep(1.2)
    fr.locator('button[data-tool="track"]').click(); time.sleep(.4); fr.locator("#tlayer").select_option("wall"); time.sleep(.5)
    time.sleep(2.8)
    pg.screenshot(path=f"{S}/full-screen-plan-room.png")
    fr.locator("#fullbtn").click(); time.sleep(1); ctx.close(); b.close(); b = p.chromium.launch()
    # a browser that won't give the page its full screen: the drawing still takes the window
    pg2 = b.new_context(viewport={"width":1536,"height":864}, color_scheme="dark").new_page()
    pg2.add_init_script("for (const k of ['fullscreenEnabled','webkitFullscreenEnabled']) Object.defineProperty(Document.prototype, k, { get: () => false });")
    pg2.goto(URL); settle(pg2,3); pg2.get_by_role("button", name="Open project").click(); settle(pg2,2)
    pg2.get_by_role("button", name="Load saved drawings").click(); settle(pg2,6); pg2.get_by_role("tab", name="Plan Room").first.click(); settle(pg2,3)
    fr2 = pg2.frame_locator(IF); fr2.locator("#fullbtn").click(); time.sleep(1.2)
    G = lambda: [x for x in pg2.frames if "sp_plan_viewer" in x.url][0]
    print("no browser full screen allowed -> fills the window:", pg2.evaluate("() => { const f = document.querySelector('iframe[data-sp-full]'); const r = f.getBoundingClientRect(); return [r.width, r.height, !!document.fullscreenElement] }"))
    for w in (1536, 1440, 1366, 1280, 1180, 1100, 1024, 900):
        pg2.set_viewport_size({"width": w, "height": 864}); time.sleep(.8)
        print("  ", w, "wide -> toolbar height:", G().evaluate("() => document.getElementById('bar').offsetHeight"), "| drawing area:", G().evaluate("() => [document.getElementById('wrap').clientWidth, document.getElementById('wrap').clientHeight]"))
    fr2.locator("#wrap").focus(); pg2.keyboard.press("Escape"); time.sleep(1); print("Esc -> left:", pg2.evaluate("() => document.querySelectorAll('[data-sp-full]').length") == 0)
    print("errors", errs[:3]); b.close()
os.remove("/tmp/sp_fake_names")
