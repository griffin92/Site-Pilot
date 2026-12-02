from drive import *
open("/tmp/sp_fake_names", "w").write("A101 - FLOOR PLAN|A121 - RCP|A131 - ENLARGED PLANS AND SECTIONS|A201 - INTERIOR ELEVATIONS|A501 - DETAILS|K101 - EQUIPMENT PLAN|S201 - FRAMING PLAN|E101 - POWER PLAN")   # the index this set needs
import re
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width":1500,"height":950}, color_scheme="dark")
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    open_project(pg, name="Same Sheet", pdf=f"{S}/testset4.pdf")
    pg.get_by_role("button", name="Index 8 sheets").click(); settle(pg,4)
    e = pg.locator('[data-testid="stException"]'); print("exc:", e.first.inner_text()[:600] if e.count() else None)
    pg.get_by_role("button", name="▶").click(); settle(pg,1.5); pg.get_by_role("button", name="▶").click(); settle(pg,2.5)
    fr = pg.frame_locator('iframe[title="sp_viewer.sp_plan_viewer"]'); F = lambda: [x for x in pg.frames if "sp_plan_viewer" in x.url][0]
    def R(): return F().evaluate("() => { const r = document.getElementById('stage').getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }")
    def click(x_in, y_in, **kw):
        r = R(); fr.locator("#wrap").click(position={"x": r[0] + x_in/36*r[2], "y": r[1] + y_in/24*r[3]}, **kw)
    def where(x_in, y_in):
        r = R(); w = F().evaluate("() => [document.getElementById('wrap').clientWidth, document.getElementById('wrap').clientHeight]")
        return round((r[0] + x_in/36*r[2]) / w[0], 2), round((r[1] + y_in/24*r[3]) / w[1], 2)
    state = lambda: f"{pg.locator('.sheet-count').inner_text()} | zoom {fr.locator('#pct').inner_text()}"
    print("on:", state(), "|", pg.locator('[data-testid="stSelectbox"] input').first.input_value() if False else "")
    print("orphan note:", [t[:140] for t in pg.locator('[data-testid="stCaptionContainer"]').all_inner_texts() if "isn't in the sheet index" in t])
    pg.screenshot(path=f"{S}/w1_links.png")
    # section 2 marker at paper (13, 24-16=8)
    click(13, 8.05); settle(pg,3); e = pg.locator('[data-testid="stException"]'); print("exc:", e.first.inner_text()[:600] if e.count() else None)
    print("click 2/A131 ->", state(), "| section 2 title now at", where(17.3, 11.7), "| back button:", pg.get_by_role("button", name=re.compile("↩")).count())
    fr.locator("#zfit").click(); time.sleep(.4)
    # the title bubble itself (view 2's own title) must not be a link: click it, nothing should move
    before = state(); click(17.3, 11.75); settle(pg,2); print("click on a title bubble: unchanged =", before == state())
    # side by side, same sheet: section 3's head at the top of the cut (7, 24-20.2=3.8)
    fr.locator("#splitbtn").click(); time.sleep(.4); click(7, 3.85); settle(pg,3.5)
    print("split ->", state(), "| pane:", fr.locator("#reflabel").inner_text(), "| ring", fr.locator("#refring").is_visible())
    pg.screenshot(path=f"{S}/w2_split.png"); print("errors", errs[:4]); b.close()
import os as _os; _os.remove("/tmp/sp_fake_names")
