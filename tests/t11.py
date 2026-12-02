from drive import *
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width":1680,"height":1000}, color_scheme="dark", device_scale_factor=2)
    open_project(pg, name="Sample Build-Out", pdf=f"{S}/testset3.pdf"); pg.get_by_role("button", name="Index 8 sheets").click(); settle(pg,4)
    fr = pg.frame_locator('iframe[title="sp_viewer.sp_plan_viewer"]'); F = lambda: [x for x in pg.frames if "sp_plan_viewer" in x.url][0]
    def R(): return F().evaluate("() => { const r = document.getElementById('stage').getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }")
    fr.locator("#splitbtn").click(); time.sleep(.4)
    r = R(); fr.locator("#wrap").click(position={"x": r[0] + 15.2/36*r[2], "y": r[1] + 13.0/24*r[3]}); settle(pg,3.5)
    # zoom the main half in on the marker and hover it
    box = pg.locator('iframe[title="sp_viewer.sp_plan_viewer"]').bounding_box(); r = R()
    pg.mouse.move(box["x"] + r[0] + 12/36*r[2], box["y"] + r[1] + 12.5/24*r[3])
    for _ in range(9): pg.mouse.wheel(0, -120); time.sleep(.08)
    time.sleep(.4); r = R()
    fr.locator("#wrap").hover(position={"x": r[0] + 15.2/36*r[2], "y": r[1] + 13.0/24*r[3]}); time.sleep(.5)
    pg.screenshot(path=f"{S}/SitePilot_side_by_side.png"); b.close()
