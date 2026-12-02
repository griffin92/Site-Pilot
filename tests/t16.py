from drive import *
import re, json
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width":1500,"height":950}, color_scheme="dark")
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    # a NEW session against the same stored project
    pg.goto(URL); settle(pg,3); pg.locator(".st-key-open_proj button").click(); settle(pg,2)
    pg.get_by_role("button", name="Load saved drawings").click(); settle(pg,5)
    e = pg.locator('[data-testid="stException"]'); print("exc:", e.first.inner_text()[:800] if e.count() else None)
    pg.get_by_role("tab", name="Daily Report").click(); settle(pg,2)
    print("recalled report:", [t[:70] for t in pg.locator('[data-testid="stCaptionContainer"]').all_inner_texts() if "on file" in t or "reports ·" in t])
    print("recalled work text:", pg.get_by_label("Work performed").input_value()[:50], "| weather:", pg.get_by_label("High", exact=True).input_value())
    # manpower grid: type a crew in, then save
    grid = pg.locator('[data-testid="stDataFrame"]').first; box = grid.bounding_box()
    pg.mouse.click(box["x"] + 150, box["y"] + 52); pg.keyboard.type("ABC Framing"); pg.keyboard.press("Tab")
    pg.keyboard.type("Framing"); pg.keyboard.press("Tab"); pg.keyboard.type("4"); pg.keyboard.press("Tab"); pg.keyboard.type("8"); pg.keyboard.press("Enter"); time.sleep(.5)
    pg.get_by_role("button", name="Save report").click(); settle(pg,3)
    e = pg.locator('[data-testid="stException"]'); print("exc:", e.first.inner_text()[:800] if e.count() else None)
    print("saved:", [x[:90] for x in pg.locator('[data-testid="stAlertContainer"]').all_inner_texts() if "Daily report" in x])
    pg.screenshot(path=f"{S}/d4_daily.png", full_page=True)
    pg.get_by_role("tab", name="Punch List").click(); settle(pg,2)
    print("recalled punch:", [t for t in pg.locator('[data-testid="stCaptionContainer"]').all_inner_texts() if "ready for review" in t])
    pg.screenshot(path=f"{S}/d5_punch.png")
    # the pin is still on the sheet: click it
    pg.get_by_role("tab", name="Plan Room").click(); settle(pg,2.5)
    fr = pg.frame_locator('iframe[title="sp_viewer.sp_plan_viewer"]'); f = [x for x in pg.frames if "sp_plan_viewer" in x.url][0]
    fr.locator("#zfit").click(); time.sleep(.4)
    r = f.evaluate("() => { const r = document.getElementById('stage').getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }")
    fr.locator("#wrap").click(position={"x": r[0] + 9/36*r[2], "y": r[1] + 13.5/24*r[3] - 20}); settle(pg,3)
    d = pg.get_by_role("dialog"); print("pin recalled and clickable:", d.count() == 1, "| photo:", d.locator("img").count())
    print("errors", errs[:4]); b.close()
db = json.load(open("/tmp/sp_fake_fb/db.json")); print({k: len(v) for k, v in db.items()})
rep = list(db["daily_reports"].values())[0]; print("stored manpower:", rep.get("manpower"), "| weather source:", rep["weather"].get("source"))
pn = db["punch"]; print("stored punch:", [(v["n"], v["status"], v.get("page"), bool(v.get("photo_open"))) for v in pn.values()])
