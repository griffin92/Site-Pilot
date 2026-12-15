"""Blocking: scan, list, marks on the sheet, status tracking, schedule PDF."""
from drive import *
import re, json, os, glob, subprocess
open("/tmp/sp_fake_names", "w").write("A-101 - FLOOR PLAN|A-401 - INTERIOR ELEVATIONS|S-201 - FRAMING PLAN")
def exc(pg, tag):
    e = pg.locator('[data-testid="stException"]')
    if e.count(): print(f"!! EXCEPTION at {tag}:", e.first.inner_text()[:1500])
    if pg.get_by_text("hit a problem").count(): print(f"!! SECTION PROBLEM at {tag}:", pg.locator("code").first.inner_text()[-1200:])
def store():
    d = json.load(open("/tmp/sp_fake_fb/db.json")).get("blocking", {})
    return sorted([v for v in d.values() if "Blocking" in str(v.get("project_id", "")) or True], key=lambda r: r.get("n", 0))
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_context(viewport={"width":1536,"height":900}, color_scheme="dark", accept_downloads=True).new_page()
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    open_project(pg, name="Blocking3", pdf=f"{S}/testset7.pdf")
    pg.get_by_role("button", name="Index 3 sheets").click(); settle(pg,5); exc(pg,"index")
    pg.get_by_role("tab", name="Blocking").first.click(); settle(pg,2); exc(pg,"tab")
    main = pg.locator('[data-testid="stMain"]')
    print("choices:", [t for t in main.locator('[data-testid="stRadio"] label').all_inner_texts() if "heet" in t])
    main.get_by_role("button", name=re.compile("Scan 2 sheets")).click(); settle(pg,8); exc(pg,"scan")
    print("message:", [x[:130].replace("\n"," ") for x in main.locator('[data-testid="stAlertContainer"]').all_inner_texts() if "Found" in x or "did not" in x])
    print("metrics:", [m.replace("\n"," ")[:40] for m in main.locator('[data-testid="stMetric"]').all_inner_texts()])
    print("optional:", [t[:70] for t in main.locator('[data-testid="stCaptionContainer"]').all_inner_texts() if "optional" in t])
    print("open by room:", [t for t in main.locator('[data-testid="stCaptionContainer"]').all_inner_texts() if "Still open" in t])
    rows = store()
    for r in rows: print("   stored:", f"B{r['n']}", r["item"][:30], "|", r["kind"], "| page", r.get("page"), "| marks", len(r.get("boxes") or []), "| height", repr(r.get("height")), "| called out", r.get("called_out"))
    pg.screenshot(path=f"{S}/b1_tab.png")
    # ---- sign one off in the table: the first row's Status cell
    grid = main.locator('[data-testid="stDataFrame"]:visible, [data-testid="stDataEditor"]:visible').first; grid.scroll_into_view_if_needed(); time.sleep(.6); gb = grid.bounding_box()
    pg.mouse.dblclick(gb["x"] + 60 + 60, gb["y"] + 36 + 17); time.sleep(.8)
    pg.keyboard.type("Installed"); time.sleep(.4); pg.keyboard.press("Enter"); settle(pg,3); exc(pg,"edit")
    print("after editing the first row:", [(f"B{r['n']}", r["status"]) for r in store()], "|", [m.replace("\n"," ")[:40] for m in main.locator('[data-testid="stMetric"]').all_inner_texts()][:2])
    # ---- marks on the sheet
    pick = main.locator('[data-testid="stSelectbox"]').filter(has_text="Show on the drawing")
    print("jump list has:", pick.inner_text().replace("\n"," ")[:120])
    main.get_by_role("button", name="Show", exact=True).click(); settle(pg,4); exc(pg,"show")
    fr = pg.frame_locator('iframe[title="sp_viewer.sp_plan_viewer"]')
    print("show ->", pg.get_by_role("tab", name="Plan Room").first.get_attribute("aria-selected"), "| sheet", fr.locator("#sheet").inner_text() if fr.locator("#sheet").count() else "?", "| zoom", fr.locator("#pct").inner_text())
    pg.screenshot(path=f"{S}/b2_marks.png")
    fr.locator("#zfit").click(); time.sleep(.8); pg.locator('iframe[title="sp_viewer.sp_plan_viewer"]').screenshot(path=f"{S}/b3_marks_fit.png")
    # ---- re-scan keeps the status
    pg.get_by_role("tab", name="Blocking").first.click(); settle(pg,2)
    main.get_by_role("button", name=re.compile("Scan 2 sheets")).click(); settle(pg,8); exc(pg,"rescan")
    print("re-scan:", [x[:130].replace("\n"," ") for x in main.locator('[data-testid="stAlertContainer"]').all_inner_texts() if "Found" in x], "| statuses", [(f"B{r['n']}", r["status"]) for r in store()])
    # ---- the schedule
    with pg.expect_download() as d: main.get_by_role("button", name=re.compile("Blocking schedule")).click()
    path = d.value.path(); txt = subprocess.run(["pdftotext", "-layout", path, "-"], capture_output=True, text=True).stdout
    print("PDF:", os.path.getsize(path), "bytes |", [l.strip()[:90] for l in txt.splitlines() if l.strip()][:14])
    subprocess.run(["pdftoppm", "-r", "70", "-png", "-f", "1", "-l", "1", path, f"{S}/b4_pdf"])
    with pg.expect_download() as d: main.get_by_role("button", name=re.compile("Spreadsheet")).click()
    print("CSV first lines:", open(d.value.path(), encoding="utf-8-sig").read().splitlines()[:2])
    # ---- add one by hand
    main.get_by_text("Add an item yourself").click(); settle(pg,1)
    main.get_by_label("Item", exact=True).last.fill("Menu board over the pass"); main.get_by_label("Room", exact=True).last.fill("KITCHEN 110")
    main.get_by_role("button", name="Add to the list").click(); settle(pg,3); exc(pg,"add")
    print("after adding by hand:", len(store()), "items |", [r["item"] for r in store() if r.get("source") == "you"])
    # ---- with items on the list, the page must still go quiet
    def nruns(): return sum(1 for l in open("/tmp/sp_timing.log") if l.startswith("TOTAL"))
    settle(pg, 2); a = nruns(); time.sleep(6); print("idle re-runs with a blocking list on screen:", nruns() - a)
    print("errors", errs[:4]); b.close()
os.remove("/tmp/sp_fake_names")
