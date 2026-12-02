from drive import *
open("/tmp/sp_fake_names", "w").write("A-101 - FLOOR PLAN|A-201 - RCP|A-301 - BUILDING SECTIONS|A-401 - INTERIOR ELEVATIONS|A-501 - DETAILS|K-101 - KITCHEN EQUIPMENT PLAN|S-201 - FRAMING PLAN|E-101 - POWER PLAN")   # the index this set needs
import re
def exc(pg, tag):
    e = pg.locator('[data-testid="stException"]')
    if e.count(): print(f"!! EXCEPTION at {tag}:", e.first.inner_text()[:1500])
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width":1500,"height":950}, color_scheme="dark")
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    open_project(pg, name="Views", pdf=f"{S}/testset3.pdf")
    pg.get_by_role("button", name="Index 8 sheets").click(); settle(pg,4); exc(pg,"index")
    fr = pg.frame_locator('iframe[title="sp_viewer.sp_plan_viewer"]')
    F = lambda: [x for x in pg.frames if "sp_plan_viewer" in x.url][0]
    def R(): return F().evaluate("() => { const r = document.getElementById('stage').getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }")
    def click(x_in, y_in, **kw):
        r = R(); fr.locator("#wrap").click(position={"x": r[0] + x_in/36*r[2], "y": r[1] + y_in/24*r[3]}, **kw)
    def where(x_in, y_in):   # where a paper point sits in the frame, as fractions of the main viewport
        r = R(); w = F().evaluate("() => [document.getElementById('wrap').clientWidth, document.getElementById('wrap').clientHeight]")
        return round((r[0] + x_in/36*r[2]) / w[0], 2), round((r[1] + y_in/24*r[3]) / w[1], 2)
    state = lambda: f"{pg.locator('.sheet-count').inner_text()} | {fr.locator('#sheet').inner_text()} | zoom {fr.locator('#pct').inner_text()}"
    back = lambda: (pg.get_by_role("button", name=re.compile("↩")).click(), settle(pg,2.5))
    print("start:", state())
    # 1. section bubble 2 / A-301
    click(15.2, 13.0); settle(pg,3); exc(pg,"section"); print("section marker ->", state(), "| view 2 title sits at", where(19.4, 10.09))
    pg.screenshot(path=f"{S}/v1_section.png"); back()
    # 2. interior elevation marker, the '2' on the right, then the '4' on the left
    click(9.40, 13.01); settle(pg,3); exc(pg,"elev2"); print("elevation 2 ->", state(), "| title at", where(19.4, 10.09)); back()
    click(8.61, 13.01); settle(pg,3); exc(pg,"elev4"); print("elevation 4 ->", state(), "| title at", where(19.4, 21.39)); back()
    # 3. side by side
    fr.locator("#splitbtn").click(); time.sleep(.4)
    click(17.8, 3.95); settle(pg,3.5); exc(pg,"split")
    print("split: main", state(), "| pane:", fr.locator("#reflabel").inner_text(), "| pane visible", fr.locator("#ref").is_visible(), "| ring", fr.locator("#refring").is_visible())
    time.sleep(.5); pg.screenshot(path=f"{S}/v2_split.png")
    # measure in the main half with the pane open
    fr.locator("#scalebtn").click(); time.sleep(.3); fr.locator("#menu .opt", has_text='1/4" = 1\'-0"').first.click(); time.sleep(.4)
    fr.locator('button[data-tool="len"]').click(); click(4.05, 15.95); click(13.95, 16.05); time.sleep(1); settle(pg,1.5)
    print("measure beside pane:", fr.locator("#logrows .row").all_inner_texts(), "| pane still", fr.locator("#reflabel").inner_text())
    fr.locator('button[data-tool="pan"]').click()
    # 4. a sheet-only reference, into the pane
    click(19.4, 4.95); settle(pg,3.5); print("pane ->", fr.locator("#reflabel").inner_text(), "| ring", fr.locator("#refring").is_visible())
    # 5. flip the main sheet; the reference stays put
    pg.get_by_role("button", name="▶").click(); settle(pg,2.5); print("after next: main", state(), "| pane", fr.locator("#reflabel").inner_text())
    pg.get_by_role("button", name="◀").click(); settle(pg,2.5)
    # 6. promote the pane to the main sheet
    fr.locator("#refopen").click(); settle(pg,3); exc(pg,"open"); print("open ->", state(), "| pane visible", fr.locator("#ref").is_visible())
    back(); print("back ->", state())
    # 7. shift-click with side-by-side off
    fr.locator("#splitbtn").click(); time.sleep(.3)
    click(15.2, 13.0, modifiers=["Shift"]); settle(pg,3.5); print("shift-click: main", state(), "| pane:", fr.locator("#reflabel").inner_text())
    fr.locator("#refclose").click(); settle(pg,2.5); print("closed: pane visible", fr.locator("#ref").is_visible())
    print("errors", errs[:5]); b.close()
import os as _os; _os.remove("/tmp/sp_fake_names")
