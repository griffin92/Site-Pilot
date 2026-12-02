"""Submittals: an edit in the table saves once and settles; delete a line; markups on a touch screen."""
from drive import *
import re, json
def nruns(): return sum(1 for l in open("/tmp/sp_timing.log") if l.startswith("TOTAL"))
def exc(pg, tag):
    if pg.locator('[data-testid="stException"]').count(): print(f"!! EXCEPTION at {tag}:", pg.locator('[data-testid="stException"]').first.inner_text()[:1200])
    if pg.get_by_text("hit a problem").count(): print(f"!! SECTION PROBLEM at {tag}:", pg.locator("code").first.inner_text()[-1500:])
rows = lambda: sorted(json.load(open("/tmp/sp_fake_fb/db.json")).get("submittals", {}).values(), key=lambda r: r["n"])
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_context(viewport={"width":1700,"height":950}, color_scheme="dark").new_page()
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    open_project(pg, name="Sub job", pdf=f"{S}/testset.pdf")
    pg.get_by_role("button", name=re.compile("Index 6 sheets")).click(); settle(pg,5)
    pg.get_by_role("tab", name="Submittals").first.click(); settle(pg, 2)
    pg.get_by_role("button", name=re.compile("usual long-lead")).click(); settle(pg, 3); exc(pg, "seed")
    grid = pg.locator('[data-testid="stDataFrame"]').first; bb = grid.bounding_box()
    # the Item cell of the first row: columns are No.(50) Item(medium ~200)
    x, y = bb["x"] + 150, bb["y"] + 36 + 17
    pg.mouse.click(x, y); time.sleep(.5); pg.mouse.click(x, y); time.sleep(.3)
    pg.keyboard.type("Walk-in cooler (8x10)"); time.sleep(.3); pg.screenshot(path=f"{S}/sub_edit.png"); pg.keyboard.press("Enter"); settle(pg, 3); exc(pg, "edit")
    print("edited item ->", rows()[0]["item"])
    a0 = nruns(); time.sleep(5); print("re-runs after the edit settles:", nruns() - a0)
    pg.get_by_role("button", name="Delete a line").click(); time.sleep(.6)
    pg.get_by_role("button", name="Delete it").click(); settle(pg, 3); exc(pg, "delete")
    print("after deleting the first line:", len(rows()), "left, first is", rows()[0]["item"])
    pg.screenshot(path=f"{S}/sub3.png")
    print("errors", errs[:3]); b.close()
