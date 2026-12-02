from drive import *
import json, os
def exc(pg, tag):
    e = pg.locator('[data-testid="stException"]')
    if e.count(): print(f"!! EXCEPTION at {tag}:", e.first.inner_text()[:1500])
def alerts(pg, tag):
    a = pg.locator('[data-testid="stAlertContainer"]').all_inner_texts()
    print(f"[{tag}] alerts:", [x[:150].replace("\n"," ") for x in a])
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width":1500,"height":950}, color_scheme="dark")
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    open_project(pg)
    pg.get_by_role("button", name="Index 6 sheets").click(); settle(pg,4); exc(pg,"index")
    sb = pg.locator('section[data-testid="stSidebar"]')
    # ---- ASK
    sb.get_by_placeholder("Dimensions of the walk-in cooler?").fill("Dimensions of the walk-in cooler?")
    sb.get_by_role("button", name="Ask the drawings").click(); settle(pg,5); exc(pg,"ask")
    pg.screenshot(path=f"{S}/s1_ask.png")
    print("ask expander:", sb.locator('[data-testid="stExpander"]').first.inner_text()[:260].replace("\n"," | "))
    # ---- SCAN
    sb.get_by_text("Entire set").click(); settle(pg,1.5)
    sb.get_by_role("tab", name="Scan").click(); settle(pg,1)
    sb.get_by_role("button", name="Clash Audit").click(); settle(pg,6); exc(pg,"clash")
    sb.get_by_role("button", name="Material Takeoff").click(); settle(pg,6); exc(pg,"takeoff")
    for e in sb.locator('[data-testid="stExpander"] summary').all(): 
        if e.is_visible(): e.click()
    settle(pg,1); pg.screenshot(path=f"{S}/s2_scan.png", full_page=True)
    alerts(pg,"scan")
    # ---- PLAN
    sb.get_by_role("tab", name="Plan").click(); settle(pg,1)
    sb.get_by_text("Work to a deadline").click(); settle(pg,1.5)
    sb.get_by_role("button", name="Generate Timeline").click(); settle(pg,6); exc(pg,"timeline")
    pg.screenshot(path=f"{S}/s3_plan.png", full_page=True)
    alerts(pg,"plan"); print("kv:", sb.locator(".kv").inner_text().replace("\n"," | "))
    with pg.expect_download() as dl:
        sb.get_by_role("button", name="Download Gantt (.xlsx)").click()
    dl.value.save_as(f"{S}/gantt_ui.xlsx"); print("gantt bytes", os.path.getsize(f"{S}/gantt_ui.xlsx"))
    sb.get_by_role("button", name="Build Look-Ahead").click(); settle(pg,4); exc(pg,"look")
    # ---- ESTIMATOR
    pg.get_by_role("tab", name="Estimator").click(); settle(pg,1)
    pg.get_by_role("button", name="Generate from Drawings").click(); settle(pg,6); exc(pg,"est")
    pg.screenshot(path=f"{S}/s4_est.png", full_page=True); alerts(pg,"est")
    pg.get_by_role("button", name="Save to project").click(); settle(pg,2); alerts(pg,"est-save")
    # ---- PHOTOS
    pg.get_by_role("tab", name="Photos").click(); settle(pg,1)
    pg.get_by_text("Add photos").click(); settle(pg,1)
    pg.locator('input[type="file"]').last.set_input_files([f"{S}/photo1.jpg", f"{S}/photo2.jpg", f"{S}/photo3.jpg"]); settle(pg,2)
    pg.get_by_placeholder("e.g. Kitchen, Level 2 East").fill("Kitchen")
    pg.get_by_role("button", name="Upload", exact=True).click(); settle(pg,4); exc(pg,"photos")
    pg.get_by_role("button", name="Analyze Photos").click(); settle(pg,4); exc(pg,"photo-analyze")
    pg.screenshot(path=f"{S}/s5_photos.png", full_page=True); alerts(pg,"photos")
    # ---- RFI
    pg.get_by_role("tab", name="RFIs").click(); settle(pg,1)
    pg.get_by_placeholder("Jane Doe, AIA").fill("Jane Doe, AIA")
    pg.locator("textarea").filter(has=pg.locator("xpath=.")).nth(0)
    pg.get_by_label("What's the issue? Write it however you'd say it out loud.").fill("Hood on K-101 hits the W12 beam. Can we drop the hood 6\"?")
    pg.get_by_role("button", name="Draft RFI").click(); settle(pg,4); exc(pg,"rfi-draft")
    pg.screenshot(path=f"{S}/s6_rfi_review.png", full_page=True)
    pg.get_by_role("button", name="Issue RFI #1").click(); settle(pg,3); exc(pg,"rfi-issue")
    pg.screenshot(path=f"{S}/s7_rfi_issued.png", full_page=True); alerts(pg,"rfi")
    with pg.expect_download() as dl:
        pg.get_by_role("button", name="Download RFI #1 (PDF)").click()
    dl.value.save_as(f"{S}/rfi_ui.pdf"); print("rfi bytes", os.path.getsize(f"{S}/rfi_ui.pdf"))
    pg.get_by_role("button", name="Start another").click(); settle(pg,2); exc(pg,"rfi-another")
    print("errors", errs[:5])
    b.close()
