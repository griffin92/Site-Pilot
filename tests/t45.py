"""Closeout list, its line on Today, and every tab sitting still (no re-run loops)."""
from drive import *
import re, json
from datetime import date, timedelta
def nruns(): return sum(1 for l in open("/tmp/sp_timing.log") if l.startswith("TOTAL"))
def exc(pg, tag):
    if pg.locator('[data-testid="stException"]').count(): print(f"!! EXCEPTION at {tag}:", pg.locator('[data-testid="stException"]').first.inner_text()[:1200])
    if pg.get_by_text("hit a problem").count(): print(f"!! SECTION PROBLEM at {tag}:", pg.locator("code").first.inner_text()[-1500:])
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_context(viewport={"width":1536,"height":900}, color_scheme="dark").new_page()
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    open_project(pg, name="Close job", pdf=f"{S}/testset.pdf")
    pg.get_by_role("button", name=re.compile("Index 6 sheets")).click(); settle(pg,5)
    pg.get_by_role("tab", name="Today").first.click(); settle(pg, 2)
    print("Today before any closeout list mentions it:", pg.get_by_role("button", name="Open Closeout").count() > 0)
    pg.get_by_role("tab", name="Closeout").first.click(); settle(pg, 2); exc(pg, "closeout")
    pg.get_by_role("button", name=re.compile("usual closeout list")).click(); settle(pg, 3); exc(pg, "seed")
    due = date.today() - timedelta(days=3)
    pg.get_by_placeholder("Walk-in cooler warranty", exact=True).fill("Roofing warranty"); pg.get_by_placeholder("Mechanical sub", exact=True).fill("Acme Roofing")
    pg.locator('[data-testid="stForm"]', has_text="Closeout item").locator('[role="spinbutton"]').first.click(); pg.keyboard.type(due.strftime("%m%d%Y")); time.sleep(.3); pg.keyboard.press("Escape"); time.sleep(.3)
    pg.locator('[data-testid="stForm"]', has_text="Closeout item").get_by_role("button", name="Add", exact=True).click(); settle(pg, 3); exc(pg, "add")
    rows = sorted(json.load(open("/tmp/sp_fake_fb/db.json")).get("closeout", {}).values(), key=lambda r: r["n"])
    print("stored:", len(rows), "| last:", {k: rows[-1][k] for k in ("kind", "item", "source", "due", "status")})
    print("metrics:", " | ".join(m.inner_text().replace("\n", " ") for m in pg.locator('[data-testid="stTabPanel"]:visible [data-testid="stMetric"]').all()))
    pg.screenshot(path=f"{S}/close1.png")
    pg.get_by_role("tab", name="Today").first.click(); settle(pg, 2); exc(pg, "today")
    box = pg.get_by_text(re.compile("Roofing warranty"))
    print("Today:", box.first.inner_text()[:140] if box.count() else "MISSING")
    for tab in ["Today", "Plan Room", "Progress", "Inspections", "Submittals", "Revisions", "Daily Report", "Notes", "Punch List", "Blocking", "Photos", "RFIs", "Closeout", "Directory", "Estimator"]:
        pg.get_by_role("tab", name=tab, exact=True).first.click(); settle(pg, 2); a0 = nruns(); time.sleep(3.5)
        n = nruns() - a0; exc(pg, tab)
        if n: print(f"!! {tab}: {n} re-runs while idle")
    print("every tab visited; idle re-runs reported above if any")
    print("errors", errs[:3]); b.close()
