"""The AI panel: deleting a saved answer or a saved scan asks first, and deletes every saved copy."""
from drive import *
import json
bad = 0
def ok(cond, text):
    global bad; bad += 0 if cond else 1; print(("ok  " if cond else "!!  ") + text)
def saved(kind):
    db = json.load(open("/tmp/sp_fake_fb/db.json"))
    return [a for a in (db.get("artifacts") or {}).values() if a.get("kind") == kind]

with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1500, "height": 950})
    open_project(pg, name="Delete Check"); pg.get_by_role("button", name="Index 6 sheets").click(); settle(pg, 4)
    sb = pg.locator('[data-testid="stSidebar"]')
    for q in ("How big is the cooler?", "What is the ceiling height?"):
        sb.locator("textarea").first.fill(q); sb.get_by_role("button", name="Ask the drawings").click(); settle(pg, 5)
    ok(len(saved("qa")) == 2, f"two answers saved ({len(saved('qa'))})")

    # the newest answer is open: Delete asks first
    sb.get_by_role("button", name="Delete", exact=True).first.click(); settle(pg, 2)
    ok(sb.get_by_text("Delete this question and its answer? This can't be undone.").count() == 1, "Delete asks to confirm")
    ok(len(saved("qa")) == 2, "nothing is deleted by the first press")
    sb.get_by_role("button", name="Keep it").click(); settle(pg, 2)
    ok(len(saved("qa")) == 2 and sb.get_by_text("This can't be undone").count() == 0, "Keep it backs out")
    sb.get_by_role("button", name="Delete", exact=True).first.click(); settle(pg, 2)
    sb.get_by_role("button", name="Yes, delete").click(); settle(pg, 3)
    left = saved("qa")
    ok(len(left) == 1 and left[0]["payload"]["q"] == "How big is the cooler?", f"only the answer chosen is gone ({[a['payload']['q'] for a in left]})")
    ok(sb.get_by_text("What is the ceiling height?").count() == 0 and sb.get_by_text("How big is the cooler?").count() >= 1, "and it is off the screen")

    # a scan: run it twice so there is an older copy behind the newest
    sb.get_by_role("tab", name="Scan").click(); settle(pg, 1)
    for _ in range(2):
        sb.get_by_role("button", name="Clash Audit").click(); settle(pg, 10)
    ok(len(saved("audit")) == 2, f"two clash audits saved ({len(saved('audit'))})")
    sb.locator('[class*="st-key-del_audit"] button').first.click(); settle(pg, 2)
    ok(sb.get_by_text("Delete the saved Clash Audit?").count() == 1, "deleting the audit asks first")
    sb.get_by_role("button", name="Yes, delete").click(); settle(pg, 3)
    ok(len(saved("audit")) == 0, f"every saved copy is gone, so the older one doesn't come back ({len(saved('audit'))})")
    ok(sb.locator('[class*="st-key-del_audit"]').count() == 0, "and the audit is off the screen")
    pg.reload(); settle(pg, 4); pg.get_by_role("button", name="Open project").click(); settle(pg, 2)
    pg.get_by_role("button", name="Load saved drawings").click(); settle(pg, 6)
    sb = pg.locator('[data-testid="stSidebar"]')
    ok(sb.get_by_text("What is the ceiling height?").count() == 0 and sb.get_by_text("How big is the cooler?").count() >= 1, "after reopening, the deleted answer is still gone")
    print("exceptions:", pg.locator('[data-testid="stException"]').count())
    print("FAILED" if bad else "ALL OK", bad); b.close()
