"""Revision compare and the Today brief."""
from drive import *
import re, json, os, subprocess
open("/tmp/sp_fake_names", "w").write("A-101 - FLOOR PLAN|A-401 - INTERIOR ELEVATIONS|S-201 - FRAMING PLAN")
def exc(pg, tag):
    e = pg.locator('[data-testid="stException"]')
    if e.count(): print(f"!! EXCEPTION at {tag}:", e.first.inner_text()[:1500])
    if pg.get_by_text("hit a problem").count(): print(f"!! SECTION PROBLEM at {tag}:", pg.locator("code").first.inner_text()[-1400:])
def nruns(): return sum(1 for l in open("/tmp/sp_timing.log") if l.startswith("TOTAL"))
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_context(viewport={"width":1536,"height":900}, color_scheme="dark", accept_downloads=True).new_page()
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    open_project(pg, name="Rev2", pdf=f"{S}/testset7.pdf")
    pg.get_by_role("button", name="Index 3 sheets").click(); settle(pg,5); exc(pg,"index")
    print("after indexing a new set, lands on:", pg.locator('[data-testid="stMain"] [role="tab"][aria-selected="true"]').first.inner_text())
    main = pg.locator('[data-testid="stMain"]')
    # ---------- revisions
    pg.get_by_role("tab", name="Revisions").first.click(); settle(pg,2); exc(pg,"rev tab")
    main.locator('[data-testid="stFileUploader"]').filter(has_text="re-issued set").locator('input[type="file"]').set_input_files(f"{S}/testset7b.pdf"); settle(pg,3); exc(pg,"upload")
    main.get_by_role("button", name=re.compile("Compare testset7b")).click(); settle(pg,8); exc(pg,"compare")
    print("metrics:", [m.replace("\n"," ") for m in main.locator('[data-testid="stMetric"]:visible').all_inner_texts()])
    print("sheets:", [t[:90] for t in main.locator('[data-testid="stCaptionContainer"]:visible').all_inner_texts() if t.startswith("Sheets ")])
    box = lambda: [t.replace("\n"," ")[:110] for t in main.locator('[data-testid="stVerticalBlockBorderWrapper"]:visible, [data-testid="stVerticalBlock"] > div[data-testid="stLayoutWrapper"]:visible').all_inner_texts() if re.match(r"^\d+\.", t.strip())]
    rows = lambda: [t.replace("\n"," ")[:100] for t in main.locator('[data-testid="stMarkdownContainer"]:visible p').all_inner_texts() if re.match(r"^\d+\.", t.strip())]
    print("found (before AI):", rows())
    print("pictures:", main.locator('[data-testid="stImage"]:visible img, [data-testid="stImageContainer"]:visible img').count())
    pg.screenshot(path=f"{S}/v1_rev.png", full_page=False)
    main.get_by_role("button", name=re.compile("Write the change list")).click(); settle(pg,6); exc(pg,"describe")
    print("message:", [x[:80].replace("\n"," ") for x in main.locator('[data-testid="stAlertContainer"]:visible').all_inner_texts()])
    print("after AI:", rows())
    main.get_by_role("button", name="Send to notes").first.click(); settle(pg,3); exc(pg,"note")
    with pg.expect_download() as d: main.get_by_role("button", name=re.compile(r"Change list \(PDF\)")).click()
    txt = subprocess.run(["pdftotext", "-layout", d.value.path(), "-"], capture_output=True, text=True).stdout
    print("PDF:", [l.strip()[:95] for l in txt.splitlines() if l.strip()][:13])
    subprocess.run(["pdftoppm", "-r", "60", "-png", "-f", "1", "-l", "1", d.value.path(), f"{S}/v3_pdf"])
    pg.mouse.wheel(0, 900); time.sleep(.8); pg.screenshot(path=f"{S}/v2_rev_detail.png")
    settle(pg, 2); a = nruns(); time.sleep(6); print("idle re-runs with a comparison loaded:", nruns() - a)
    # ---------- today
    pg.get_by_role("tab", name="Notes").first.click(); settle(pg,2)
    pg.get_by_label("New note").fill("Call American Door about the 2'-6\" basement door")
    pg.get_by_role("button", name="Add note").click(); settle(pg,3)
    pg.get_by_role("tab", name="Today").first.click(); settle(pg,3); exc(pg,"today")
    print("today headline:", [x[:110].replace("\n"," ") for x in main.locator('[data-testid="stAlertContainer"]:visible').all_inner_texts()][:1])
    print("weather:", [t[:110] for t in main.locator('[data-testid="stCaptionContainer"]:visible').all_inner_texts()][:1])
    cards = [t.replace("\n"," | ")[:150] for t in main.locator('[data-testid="stVerticalBlockBorderWrapper"]:visible').all_inner_texts()]
    for c in cards[:8]: print("   card:", c)
    pg.screenshot(path=f"{S}/v4_today.png")
    main.get_by_role("button", name="Open Notes").click(); settle(pg,3)
    print("Open Notes ->", pg.locator('[data-testid="stMain"] [role="tab"][aria-selected="true"]').first.inner_text())
    # ---------- reopen in a fresh session: lands on Today, change list still there
    pg2 = b.new_context(viewport={"width":1536,"height":900}, color_scheme="dark").new_page(); pg2.goto(URL); settle(pg2,3)
    pg2.get_by_role("button", name="Open project").click(); settle(pg2,2)
    pg2.get_by_role("button", name="Load saved drawings").click(); settle(pg2,6); exc(pg2,"reopen")
    print("an existing project opens on:", pg2.locator('[data-testid="stMain"] [role="tab"][aria-selected="true"]').first.inner_text())
    pg2.get_by_role("tab", name="Revisions").first.click(); settle(pg2,2); exc(pg2,"rev reopen")
    m2 = pg2.locator('[data-testid="stMain"]')
    print("fresh session revisions:", [m.replace("\n"," ") for m in m2.locator('[data-testid="stMetric"]:visible').all_inner_texts()][:2], "|", [t[:70] for t in m2.locator('[data-testid="stMarkdownContainer"]:visible p').all_inner_texts() if re.match(r"^\d+\.", t.strip())][:2])
    pg2.get_by_role("tab", name="Plan Room").first.click(); settle(pg2,3)
    fr = pg2.frame_locator('iframe[title="sp_viewer.sp_plan_viewer"]'); print("plan room after landing on Today: zoom", fr.locator("#pct").inner_text())
    print("errors", errs[:4]); b.close()
os.remove("/tmp/sp_fake_names")
