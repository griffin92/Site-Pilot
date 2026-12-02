from drive import *
import json
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width":1500,"height":950}, color_scheme="dark")
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    open_project(pg)
    pg.get_by_role("button", name="Index 6 sheets").click(); settle(pg,4)
    fr = pg.frame_locator('iframe[title="sp_viewer.sp_plan_viewer"]')
    frame = [f for f in pg.frames if "sp_plan_viewer" in f.url][0]
    def pt(x_in, y_in):
        r = frame.evaluate("() => { const r = document.getElementById('stage').getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }")
        return r[0] + x_in/36*r[2], r[1] + y_in/24*r[3]
    def click(x_in, y_in, **kw):
        x, y = pt(x_in, y_in); fr.locator("#wrap").click(position={"x": x, "y": y}, **kw)
    # 1. measuring without a scale is refused
    fr.locator('button[data-tool="len"]').click(); time.sleep(0.4)
    print("hint:", fr.locator("#hint").inner_text()); print("menu open:", fr.locator("#menu").is_visible())
    pg.screenshot(path=f"{S}/m1_menu.png")
    fr.locator("#menu .opt", has_text='1/4" = 1\'-0"').first.click(); time.sleep(0.5)
    print("scale btn:", fr.locator("#scalebtn").inner_text())
    # 2. length across the 40' room edge: (4,16) -> (14,16) paper inches
    fr.locator('button[data-tool="len"]').click(); click(4,16); click(14,16); time.sleep(0.6)
    # 3. area of the room
    fr.locator('button[data-tool="area"]').click(); click(4,10); click(14,10); click(14,16); click(4,16); frame.locator("#wrap").press("Enter"); time.sleep(0.4)
    # 4. run with 3 points: 10in + 6in paper = 64'
    fr.locator('button[data-tool="path"]').click(); click(4,10.02); click(14,10.02); click(14,16.02); frame.locator("#wrap").press("Enter"); time.sleep(0.4)
    # 5. count
    fr.locator('button[data-tool="count"]').click(); click(20,5); click(21,5); click(22,5); frame.locator("#wrap").press("Enter"); time.sleep(1.2)
    settle(pg,1.5)
    rows = fr.locator("#logrows .row").all_inner_texts(); print("rows:", [r.replace("\n"," | ") for r in rows]); print("foot:", fr.locator("#logfoot").inner_text().replace("\n"," "))
    pg.screenshot(path=f"{S}/m2_measured.png")
    # 6. calibrate on the same edge, type 40'
    fr.locator('button[data-tool="cal"]').click(); click(4,16.5); click(14,16.5); time.sleep(0.3)
    fr.locator("#calin").fill("40'-0\""); fr.locator("#calok").click(); time.sleep(0.5)
    print("cal hint:", fr.locator("#hint").inner_text()); print("scale btn:", fr.locator("#scalebtn").inner_text())
    # 7. calibrate to a non-standard value: 10 paper inches = 20' -> k=24 (1/2")... use 23'
    fr.locator('button[data-tool="cal"]').click(); click(4,16.5); click(14,16.5); time.sleep(0.3)
    fr.locator("#calin").fill("23' 4 1/2\""); fr.locator("#calok").click(); time.sleep(0.5)
    print("cal hint2:", fr.locator("#hint").inner_text()); print("scale btn:", fr.locator("#scalebtn").inner_text())
    settle(pg,1.5)
    # python-side log
    pg.get_by_text("Measurement log").first.click(); settle(pg,1)
    pg.screenshot(path=f"{S}/m3_log.png", full_page=True)
    print("log header:", pg.get_by_text("Measurement log").first.inner_text())
    # persistence across sheet change
    pg.get_by_role("button", name="▶").click(); settle(pg,2); print("sheet2 rows:", fr.locator("#logrows .row").count(), fr.locator("#scalebtn").inner_text())
    pg.get_by_role("button", name="◀").click(); settle(pg,2); print("back rows:", fr.locator("#logrows .row").count(), fr.locator("#scalebtn").inner_text())
    pg.screenshot(path=f"{S}/m3b.png"); pg.get_by_role("button", name="Send to Estimator").click(); settle(pg,2)
    pg.get_by_role("tab", name="Estimator").click(); settle(pg,1.5); pg.screenshot(path=f"{S}/m4_est.png", full_page=True)
    exc = pg.locator('[data-testid="stException"]'); print("exceptions:", exc.count(), exc.first.inner_text()[:1200] if exc.count() else "")
    print("errors", errs[:5])
    b.close()
