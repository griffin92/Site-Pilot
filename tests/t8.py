from drive import *
with sync_playwright() as p:
    b = p.chromium.launch()
    # desktop: viewer ends at the window bottom with the filter row present
    pg = b.new_page(viewport={"width":1500,"height":950}, color_scheme="dark")
    open_project(pg, name="Fit", pdf=f"{S}/testset2.pdf"); pg.get_by_role("button", name="Index 8 sheets").click(); settle(pg,4)
    box = pg.locator('iframe[title="sp_viewer.sp_plan_viewer"]').bounding_box(); print("desktop iframe bottom:", round(box["y"]+box["height"]), "of 950")
    fr = pg.frame_locator('iframe[title="sp_viewer.sp_plan_viewer"]')
    pg.mouse.move(box["x"]+600, box["y"]+300); time.sleep(.3); pg.screenshot(path=f"{S}/r2_desktop.png")
    pg.close()
    # phone, touch
    ctx = b.new_context(**p.devices["iPhone 13"], color_scheme="dark"); pg = ctx.new_page()
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(URL); settle(pg,3)
    first_project(pg, tap=True); settle(pg,2)
    pg.get_by_role("button", name="Load saved drawings").tap(); settle(pg,5)
    pg.get_by_role("tab", name="Plan Room").first.tap(); settle(pg, 3)
    e = pg.locator('[data-testid="stException"]'); print("phone exc:", e.first.inner_text()[:500] if e.count() else None)
    fr = pg.frame_locator('iframe[title="sp_viewer.sp_plan_viewer"]')
    pg.locator('iframe[title="sp_viewer.sp_plan_viewer"]').scroll_into_view_if_needed(); time.sleep(.5)
    fr.locator("#scalebtn").tap(); time.sleep(.4); fr.locator("#menu .opt", has_text='1/4" = 1\'-0"').first.tap(); time.sleep(.4)
    fr.locator('button[data-tool="len"]').tap()
    f = [x for x in pg.frames if "sp_plan_viewer" in x.url][0]
    r = f.evaluate("() => { const r = document.getElementById('stage').getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }")
    for x_in, y_in in ((4.2,15.9),(13.8,16.1)):
        fr.locator("#wrap").tap(position={"x": r[0] + x_in/36*r[2], "y": r[1] + y_in/24*r[3]}); time.sleep(.4)
    time.sleep(1); print("phone rows:", fr.locator("#logrows .row").all_inner_texts())
    pg.screenshot(path=f"{S}/r2_phone.png"); print("errors", errs[:3]); b.close()
