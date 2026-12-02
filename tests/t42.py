"""Markups (cloud, arrow, note), their export as a PDF, and the submittal / long-lead log."""
from drive import *
import re, json, os, subprocess
from datetime import date, timedelta
def exc(pg, tag):
    e = pg.locator('[data-testid="stException"]')
    if e.count(): print(f"!! EXCEPTION at {tag}:", e.first.inner_text()[:1500])
    if pg.get_by_text("hit a problem").count(): print(f"!! SECTION PROBLEM at {tag}:", pg.locator("code").first.inner_text()[-1800:])
def nruns(): return sum(1 for l in open("/tmp/sp_timing.log") if l.startswith("TOTAL"))
IF = 'iframe[title="sp_viewer.sp_plan_viewer"]'
with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(viewport={"width":1536,"height":900}, color_scheme="dark", accept_downloads=True, device_scale_factor=2); pg = ctx.new_page()
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    open_project(pg, name="Markup job", pdf=f"{S}/testset.pdf")
    pg.get_by_role("button", name=re.compile("Index 6 sheets")).click(); settle(pg,5); exc(pg,"index")
    fr = pg.frame_locator(IF); F = lambda: [x for x in pg.frames if "sp_plan_viewer" in x.url][0]
    def at(fx, fy):
        ib = pg.locator(IF).bounding_box(); r = F().evaluate("() => { const r = document.getElementById('stage').getBoundingClientRect(); return [r.left, r.top, r.width, r.height] }"); return ib["x"] + r[0] + fx * r[2], ib["y"] + r[1] + fy * r[3]
    hint = lambda: fr.locator("#hint").inner_text()[:90]
    fr.locator('button[data-tool="mk"]').click(); time.sleep(.4); print("palette:", fr.locator("#mkbar").is_visible(), "| hint:", hint())
    pg.mouse.click(*at(.30, .30)); time.sleep(.2); pg.mouse.move(*at(.4, .4)); time.sleep(.2); pg.mouse.click(*at(.48, .46)); time.sleep(.4)
    print("cloud -> asks:", fr.locator("#askt").inner_text(), "|", fr.locator("#askm").inner_text())
    fr.locator("#aski").fill("Verify dimension with architect before framing"); fr.locator("#asky").click(); time.sleep(.5)
    fr.locator('button[data-mk="arrow"]').click(); pg.mouse.click(*at(.70, .25)); time.sleep(.2); pg.mouse.click(*at(.55, .40)); time.sleep(.4)
    fr.locator("#aski").fill("Move outlet 6\" left"); fr.locator("#asky").click(); time.sleep(.4)
    fr.locator('button[data-mk="arrow"]').click(); pg.mouse.click(*at(.20, .70)); time.sleep(.2); pg.mouse.click(*at(.30, .62)); time.sleep(.4); fr.locator("#asky").click(); time.sleep(.4)
    fr.locator('button[data-mk="text"]').click(); pg.mouse.click(*at(.60, .70)); time.sleep(.4)
    fr.locator("#aski").fill("HOLD: awaiting RFI 12"); pg.keyboard.press("Enter"); time.sleep(.5)
    fr.locator('button[data-mk="text"]').click(); pg.mouse.click(*at(.8, .8)); time.sleep(.3); fr.locator("#askn").click(); time.sleep(.3)
    print("after cloud, 2 arrows, note, one cancelled:", fr.locator("#mkcount").inner_text(), "| log:", fr.locator("#logbtn").inner_text())
    settle(pg, 2); pg.screenshot(path=f"{S}/mk1.png")
    # undo, remove
    fr.locator("#wrap").focus(); pg.keyboard.press("Control+z"); time.sleep(.4); print("undo ->", fr.locator("#mkcount").inner_text())
    fr.locator('button[data-mk="text"]').click(); pg.mouse.click(*at(.60, .70)); time.sleep(.4); fr.locator("#aski").fill("HOLD: awaiting RFI 12"); pg.keyboard.press("Enter"); time.sleep(.5)
    fr.locator('button[data-mk="del"]').click(); pg.mouse.click(*at(.25, .66)); time.sleep(.5); print("remove the plain arrow ->", fr.locator("#mkcount").inner_text())
    settle(pg, 2)
    db = json.load(open("/tmp/sp_fake_fb/db.json")); st_ = [json.loads(v["state_json"]) for v in db.get("markups", {}).values()]
    print("saved:", [(m["t"], m.get("text", "")[:24], m.get("d")) for s_ in st_ for m in s_.get("mk", [])], "| measurements saved:", sum(len(s_["items"]) for s_ in st_))
    a0 = nruns(); time.sleep(5); print("idle re-runs with markups on:", nruns() - a0)
    # export
    fr.locator("#mkexport").click(); settle(pg, 6); exc(pg, "export")
    print("panel:", pg.get_by_text(re.compile("with 3 markups")).first.inner_text()[:120] if pg.get_by_text(re.compile("with 3 markups")).count() else "MISSING")
    with pg.expect_download() as dl: pg.get_by_role("button", name="Download PDF").click()
    path = f"{S}/mk_export.pdf"; dl.value.save_as(path); print("file:", dl.value.suggested_filename, os.path.getsize(path), "bytes")
    info = subprocess.run(["pdfinfo", path], capture_output=True).stdout.decode(); print("   ", [l for l in info.splitlines() if l.startswith(("Pages", "Page size"))])
    subprocess.run(["pdftoppm", "-r", "40", "-png", "-singlefile", path, f"{S}/mk_export"])
    a0 = nruns(); time.sleep(4); print("idle re-runs with the export panel open:", nruns() - a0)
    pg.get_by_role("button", name="Done").click(); settle(pg, 2); print("panel closed:", pg.get_by_role("button", name="Download PDF").count() == 0)
    # a fresh session sees them
    pg2 = b.new_context(viewport={"width":1536,"height":900}, color_scheme="dark").new_page()
    pg2.goto(URL); settle(pg2,3); pg2.get_by_role("button", name="Open project").click(); settle(pg2,2)
    pg2.get_by_role("button", name="Load saved drawings").click(); settle(pg2,6); pg2.get_by_role("tab", name="Plan Room").first.click(); settle(pg2,3)
    f2 = pg2.frame_locator(IF); f2.locator('button[data-tool="mk"]').click(); time.sleep(.5); print("fresh session:", f2.locator("#mkcount").inner_text()); pg2.screenshot(path=f"{S}/mk2.png"); pg2.close()
    # ---- submittals and long lead
    pg.get_by_role("tab", name="Submittals").first.click(); settle(pg, 2); exc(pg, "submittals")
    pg.get_by_role("button", name=re.compile("usual long-lead")).click(); settle(pg, 3); exc(pg, "seed")
    print("seeded:", pg.locator('[data-testid="stMetric"]').first.inner_text().replace("\n", " "))
    need = date.today() + timedelta(days=30)
    pg.get_by_placeholder("Walk-in cooler", exact=True).fill("Basement door 2'-6\""); pg.get_by_placeholder("American Door", exact=True).fill("American Door")
    pg.get_by_label("Lead (weeks)").first.fill("8"); pg.get_by_label("Needed on site").first.locator('[role="spinbutton"]').first.click(); pg.keyboard.type(need.strftime("%m%d%Y")); time.sleep(.3); pg.keyboard.press("Escape"); time.sleep(.3)
    pg.locator('[data-testid="stForm"]', has_text="Lead (weeks)").get_by_role("button", name="Add", exact=True).click(); settle(pg, 3); exc(pg, "add")
    print("metrics:", " | ".join(m.inner_text().replace("\n", " ") for m in pg.locator('[data-testid="stMetric"]').all()))
    db = json.load(open("/tmp/sp_fake_fb/db.json")); rows = sorted(db.get("submittals", {}).values(), key=lambda r: r["n"])
    print("stored:", len(rows), "| last:", {k: rows[-1][k] for k in ("item", "vendor", "lead", "need", "status")})
    pg.screenshot(path=f"{S}/sub1.png")
    a0 = nruns(); time.sleep(5); print("idle re-runs on Submittals:", nruns() - a0)
    pg.get_by_role("tab", name="Today").first.click(); settle(pg, 2); exc(pg, "today")
    box = pg.locator('[data-testid="stVerticalBlockBorderWrapper"]', has_text="Submittals and long lead")
    print("Today:", (box.last.inner_text() if box.count() else pg.get_by_text(re.compile("Submittals and long lead")).first.inner_text())[:260].replace("\n", " / "))
    pg.screenshot(path=f"{S}/sub2.png")
    print("errors", errs[:4]); b.close()
