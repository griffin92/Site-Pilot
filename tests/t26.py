"""The tiled viewer on a big sheet: how many pieces are up at each zoom, and what it looks like."""
from drive import *
import re
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_context(viewport={"width": 1536, "height": 864}, device_scale_factor=1.25, color_scheme="dark").new_page()
    errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(URL); settle(pg, 2.5)
    pg.get_by_placeholder("Riverside Commons Tenant Fit-Out").fill("Tiles"); pg.get_by_role("button", name="Create").click(); settle(pg)
    pg.locator('input[type="file"]').first.set_input_files(f"{S}/testset6.pdf"); settle(pg, 3)
    pg.get_by_role("button", name=re.compile("Index 3 sheets")).click(); settle(pg, 6)
    fr = pg.frame_locator('iframe[title="sp_viewer.sp_plan_viewer"]')
    F = lambda: [x for x in pg.frames if "sp_plan_viewer" in x.url][0]
    def up(): return F().evaluate("() => document.querySelectorAll('#stage img').length - 1")
    def state(tag): print(f"{tag:26s} zoom {fr.locator('#pct').inner_text():>5s} | full-resolution pieces on the page: {up():2d} of 24")
    box = pg.locator('iframe[title="sp_viewer.sp_plan_viewer"]').bounding_box(); cx, cy = box["x"] + box["width"]/2, box["y"] + box["height"]/2
    fshot = lambda n: pg.locator('iframe[title="sp_viewer.sp_plan_viewer"]').screenshot(path=f"{S}/z_{n}.png")
    state("fitted to the window"); fshot("fit")
    pg.mouse.move(cx, cy)
    for i in range(1, 19):
        pg.mouse.wheel(0, -300); time.sleep(.12)
        if i in (4, 8, 12, 15, 18): time.sleep(.5); state(f"wheel in x{i}"); fshot(f"in{i}")
    pg.mouse.down(); pg.mouse.move(cx - 420, cy - 260, steps=14); pg.mouse.up(); time.sleep(.5); state("panned"); fshot("pan")
    fr.locator("#zfit").click(); time.sleep(.6); state("fit again")
    fr.locator("#zfull").click(); time.sleep(.6); state("100% button"); fshot("full")
    # a seam: put the join between two pieces (x = 1024 px, y = 1024 px) in the middle of the view
    F().evaluate("() => 0")
    print("page errors:", errs[:3]); b.close()
