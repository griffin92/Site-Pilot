from drive import *
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width":1500,"height":950}, color_scheme="dark")
    pg.goto(URL); settle(pg,3); first_project(pg); settle(pg,2)
    pg.get_by_role("button", name="Load saved drawings").click(); settle(pg,5)
    fr = pg.frame_locator('iframe[title="sp_viewer.sp_plan_viewer"]')
    print("desktop bar height:", [x for x in pg.frames if "sp_plan_viewer" in x.url][0].evaluate("() => document.getElementById('bar').offsetHeight"))
    pg.close()
    ctx = b.new_context(**p.devices["iPhone 13"], color_scheme="dark"); pg = ctx.new_page()
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(URL); settle(pg,3); first_project(pg, tap=True); settle(pg,2)
    pg.get_by_role("button", name="Load saved drawings").tap(); settle(pg,5)
    pg.get_by_role("tab", name="Plan Room").first.tap(); settle(pg, 3)
    fr = pg.frame_locator('iframe[title="sp_viewer.sp_plan_viewer"]'); f = [x for x in pg.frames if "sp_plan_viewer" in x.url][0]
    pg.locator('iframe[title="sp_viewer.sp_plan_viewer"]').scroll_into_view_if_needed(); time.sleep(.5)
    fr.locator("#splitbtn").tap(); time.sleep(.4)
    r = f.evaluate("() => { const r = document.getElementById('stage').getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }")
    fr.locator("#wrap").tap(position={"x": r[0] + 15.2/36*r[2], "y": r[1] + 13.0/24*r[3]}); settle(pg,4)
    print("phone pane:", fr.locator("#ref").is_visible(), fr.locator("#reflabel").inner_text())
    pg.locator('iframe[title="sp_viewer.sp_plan_viewer"]').scroll_into_view_if_needed(); time.sleep(.6)
    pg.screenshot(path=f"{S}/v3_phone.png"); print("errors", errs[:3]); b.close()
from PIL import Image
im = Image.open(f"{S}/v3_phone.png"); im.crop((0, 500, 1170, 2100)).resize((440, 602)).save(f"{S}/v3_phone_s.png")
