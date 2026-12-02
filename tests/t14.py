from drive import *
import re, subprocess, os, collections
def exc(pg, tag):
    e = pg.locator('[data-testid="stException"]')
    if e.count(): print(f"!! EXCEPTION at {tag}:", e.first.inner_text()[:1800])
def alerts(pg, pat):
    return [x[:150].replace("\n"," ") for x in pg.locator('[data-testid="stAlertContainer"]').all_inner_texts() if re.search(pat, x)]
def text_of(pdf): return subprocess.run(["pdftotext", pdf, "-"], capture_output=True).stdout.decode().replace("\n", " | ")
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width":1500,"height":950}, color_scheme="dark")
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    open_project(pg, name="Round Three", pdf=f"{S}/testset2.pdf")
    pg.get_by_role("button", name="Index 8 sheets").click(); settle(pg,5); exc(pg,"index")
    fr = pg.frame_locator('iframe[title="sp_viewer.sp_plan_viewer"]'); F = lambda: [x for x in pg.frames if "sp_plan_viewer" in x.url][0]
    def R(): return F().evaluate("() => { const r = document.getElementById('stage').getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }")
    def click(x_in, y_in):
        r = R(); fr.locator("#wrap").click(position={"x": r[0] + x_in/36*r[2], "y": r[1] + y_in/24*r[3]})
    print("toolbar height:", F().evaluate("() => document.getElementById('bar').offsetHeight"))
    # ================= DAILY REPORT
    pg.get_by_role("tab", name="Daily Report").click(); settle(pg,1.5); exc(pg,"daily tab")
    pg.get_by_label("Jobsite city or ZIP (for weather)").fill("Annapolis, MD"); pg.keyboard.press("Tab"); settle(pg,1.5)
    pg.get_by_role("button", name="Get weather").click(); settle(pg,3); exc(pg,"weather")
    print("weather:", [pg.get_by_label(l, exact=True).input_value() for l in ("Conditions","High","Low","Precip.","Wind")])
    pg.get_by_label("Work performed").fill("framers done kitchen walls. plumber roughing bar sinks")
    pg.get_by_label("Delays and issues").fill("waiting on rfi 4")
    pg.get_by_label("Prepared by").fill("T. Griffin")
    pg.get_by_role("button", name="Tidy wording with AI").click(); settle(pg,4); exc(pg,"tidy")
    print("after tidy:", pg.get_by_label("Work performed").input_value()[:60], "|", alerts(pg, "Wording|wording"))
    print("weather kept after tidy:", pg.get_by_label("High", exact=True).input_value())
    pg.get_by_role("button", name="Save report").click(); settle(pg,3); exc(pg,"save daily")
    print("saved:", alerts(pg, "Daily report"))
    with pg.expect_download() as dl: pg.locator(".st-key-daily_dl button").click()
    dl.value.save_as(f"{S}/daily.pdf"); print("daily pdf:", text_of(f"{S}/daily.pdf")[:330])
    pg.screenshot(path=f"{S}/d1_daily.png", full_page=True)
    # weather service unreachable for another date: must degrade, not break
    open("/tmp/sp_wx_down","w").close()
    d = pg.get_by_role("spinbutton", name=re.compile("day, Report date")); d.click(); pg.keyboard.type("28"); time.sleep(.4)
    if pg.locator('[role="grid"]').count(): pg.locator('[role="grid"]').get_by_text("28", exact=True).first.click()
    else: pg.keyboard.press("Tab")
    settle(pg,3); exc(pg,"date change")
    pg.screenshot(path=f"{S}/d1b_date.png")
    print("date now:", [x.inner_text() for x in pg.get_by_role("spinbutton", name=re.compile("Report date")).all()])
    print("other date: weather note =", [t[:90] for t in pg.locator('[data-testid="stCaptionContainer"]').all_inner_texts() if "Weather:" in t], "| work field empty:", pg.get_by_label("Work performed").input_value() == "")
    os.remove("/tmp/sp_wx_down")
    # ================= PUNCH LIST
    pg.get_by_role("tab", name="Plan Room").click(); settle(pg,1.5)
    fr.locator('button[data-tool="pin"]').click(); time.sleep(.3); click(9, 13.5); settle(pg,3); exc(pg,"pin")
    dlg = pg.get_by_role("dialog"); print("dialog:", dlg.count(), dlg.locator("[data-testid='stCaptionContainer']").first.inner_text() if dlg.count() else "")
    dlg.get_by_label("What needs fixing").fill("Cover plate missing at pass-through outlet")
    dlg.get_by_label("Location").fill("Kitchen"); dlg.get_by_label("Responsible trade / sub").fill("Electrical")
    dlg.locator('input[type="file"]').first.set_input_files(f"{S}/photo1.jpg"); settle(pg,2)
    dlg.get_by_role("button", name="Add to punch list").click(); settle(pg,3.5); exc(pg,"add punch")
    print("after add: dialog open?", pg.get_by_role("dialog").count(), "|", alerts(pg, "Punch item"))
    # click the pin on the drawing: the circle sits 20px above the point
    r = R(); fr.locator("#wrap").click(position={"x": r[0] + 9/36*r[2], "y": r[1] + 13.5/24*r[3] - 20}); settle(pg,3); exc(pg,"open pin")
    dlg = pg.get_by_role("dialog"); print("pin click opens:", dlg.locator("h2, [data-testid='stDialogHeader'], header").first.inner_text()[:40] if dlg.count() else "NO DIALOG", "| photo shown:", dlg.locator("img").count())
    dlg.locator('[data-testid="stSelectbox"] input').last.click(); pg.keyboard.type("Ready for review"); pg.keyboard.press("Enter"); time.sleep(.6)
    dlg.get_by_role("button", name="Save").click(); settle(pg,3.5); exc(pg,"save punch")
    # an unpinned item from the list tab
    pg.get_by_role("tab", name="Punch List").click(); settle(pg,1.5)
    pg.get_by_role("button", name="Add item").click(); settle(pg,2.5)
    dlg = pg.get_by_role("dialog"); dlg.get_by_label("What needs fixing").fill("Touch up paint at hostess stand"); dlg.get_by_role("textbox", name="Responsible trade / sub").fill("Painting")
    dlg.get_by_role("button", name="Add to punch list").click(); settle(pg,3.5); exc(pg,"add 2")
    print("list:", alerts(pg, "open|Punch item"), "| caption:", [t for t in pg.locator('[data-testid="stCaptionContainer"]').all_inner_texts() if "ready for review" in t])
    with pg.expect_download() as dl: pg.get_by_role("button", name="List by trade (PDF)").click()
    dl.value.save_as(f"{S}/punch.pdf"); print("punch pdf:", text_of(f"{S}/punch.pdf")[:400])
    pg.screenshot(path=f"{S}/d2_punch.png")
    # show on drawing: switches to the Plan Room and zooms to the pin
    pg.get_by_role("button", name="Open item").click(); settle(pg,2.5)
    pg.get_by_role("dialog").get_by_role("button", name="Show on drawing").click(); settle(pg,3.5); exc(pg,"show")
    print("show on drawing -> Plan Room selected:", pg.get_by_role("tab", name="Plan Room").get_attribute("aria-selected"), "| zoom", fr.locator("#pct").inner_text(), "| viewer visible:", pg.locator('iframe[title="sp_viewer.sp_plan_viewer"]').is_visible())
    time.sleep(.3); pg.screenshot(path=f"{S}/d3_pin.png")
    print("errors", errs[:5])
    # ================= cost of a click with everything loaded
    if os.path.exists("/tmp/sp_timing.log"):
        open("/tmp/sp_timing.log","w").close()
        sb = pg.locator('section[data-testid="stSidebar"]'); sb.get_by_text("Entire set").click(); settle(pg,3)
        rows = [l.split() for l in open("/tmp/sp_timing.log").read().strip().split("\n") if l.strip()]
        print("one click now costs:", {n: int(ms) for n, ms in rows if int(ms) >= 3 or n == "TOTAL"})
    b.close()
