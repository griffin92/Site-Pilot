from drive import *
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width":1500,"height":940}, color_scheme="dark", device_scale_factor=2)
    open_project(pg, name="Sample Build-Out"); pg.get_by_role("button", name="Index 6 sheets").click(); settle(pg,4)
    fr = pg.frame_locator('iframe[title="sp_viewer.sp_plan_viewer"]'); f = [x for x in pg.frames if "sp_plan_viewer" in x.url][0]
    def R(): return f.evaluate("() => { const r = document.getElementById('stage').getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }")
    def click(x_in, y_in):
        r = R(); fr.locator("#wrap").click(position={"x": r[0] + x_in/36*r[2], "y": r[1] + y_in/24*r[3]})
    fr.locator("#scalebtn").click(); time.sleep(.3); fr.locator("#menu .opt", has_text='1/4" = 1\'-0"').first.click(); time.sleep(.4)
    # zoom toward the room
    r = R(); pg.mouse.move(0,0)
    box = pg.locator('iframe[title="sp_viewer.sp_plan_viewer"]').bounding_box()
    pg.mouse.move(box["x"] + r[0] + 10/36*r[2], box["y"] + r[1] + 12.5/24*r[3])
    for _ in range(5): pg.mouse.wheel(0, -120); time.sleep(.08)
    time.sleep(.4)
    fr.locator('button[data-tool="len"]').click(); click(4,16); click(14,16); time.sleep(.5)
    fr.locator('button[data-tool="area"]').click(); click(4,10); click(14,10); click(14,16); click(4,16); f.locator("#wrap").press("Enter"); time.sleep(.5)
    fr.locator('button[data-tool="count"]').click(); click(6,12); click(9,12); click(12,12); f.locator("#wrap").press("Enter"); time.sleep(.5)
    fr.locator('button[data-tool="len"]').click(); click(14,10); r = R()
    fr.locator("#wrap").hover(position={"x": r[0] + 14/36*r[2], "y": r[1] + 14.2/24*r[3]}); time.sleep(1.2)
    settle(pg,1.5)
    fr.locator("#wrap").hover(position={"x": r[0] + 14/36*r[2], "y": r[1] + 14.2/24*r[3]}); time.sleep(.4)
    pg.screenshot(path=f"{S}/SitePilot_measure_tool.png")
    b.close()
