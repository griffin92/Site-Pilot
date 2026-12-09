"""Plans: what the Superintendent plan shows and hides, and that nothing in it calls the AI.

Run on the ordinary test server (the AI names the sheets, as in the older scripts).
"""
from drive import *
import json

CALLS = "/tmp/sp_fake_calls.jsonl"
SUPER = ["Today", "Plan Room", "Schedule", "Progress", "Inspections", "Revisions", "Daily Report",
         "Notes", "Punch List", "Photos", "RFIs", "Directory"]
PRO_ONLY = ["Submittals", "Blocking", "Changes", "Closeout", "Estimator"]
bad = 0


def ok(cond, text):
    global bad
    bad += 0 if cond else 1
    print(("ok  " if cond else "!!  ") + text)


def calls():
    return sum(1 for _ in open(CALLS)) if os.path.exists(CALLS) else 0


def tabs(pg, where):
    """Tab names in the main area ('main') or the side panel ('side')."""
    return pg.evaluate("""(where) => Array.from(document.querySelectorAll('[role="tab"]'))
        .filter(t => (!!t.closest('[data-testid="stSidebar"]')) === (where === 'side'))
        .map(t => t.innerText.trim())""", where)


def seen(pg, text):
    return pg.get_by_text(text, exact=False).count()


def set_plan(pg, label):
    pg.get_by_role("button", name="Settings").click(); time.sleep(.8)
    pg.locator('[class*="st-key-plan_pick"]').get_by_text(label, exact=True).click(); settle(pg, 3)
    pg.keyboard.press("Escape"); time.sleep(.3)


with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1500, "height": 950}, color_scheme="dark")
    errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
    open_project(pg, name="Plan Check")
    pg.get_by_role("button", name="Index 6 sheets").click(); settle(pg, 4)
    exc = pg.locator('[data-testid="stException"]')

    # ---- everything on: the way every copy ran before plans
    full = tabs(pg, "main")
    ok(len(full) == 17 and all(t in full for t in SUPER + PRO_ONLY), f"with no plan set, all 17 tabs are there ({len(full)})")
    ok(tabs(pg, "side") == ["Ask", "Find", "Scan", "Plan"], f"the side panel has Ask, Find, Scan, Plan ({tabs(pg, 'side')})")
    ok(seen(pg, "Tidy wording with AI") >= 1, "the daily report offers to tidy wording with AI")
    ok(seen(pg, "Submittals and long lead") >= 1, "Today has a submittals box")
    ok(pg.locator('button:has-text("Draft RFI")').count() >= 1, "RFIs says Draft RFI")

    # ---- Superintendent
    set_plan(pg, "Superintendent")
    ok(exc.count() == 0, "no error switching to Superintendent" + (": " + exc.first.inner_text()[:300] if exc.count() else ""))
    got = tabs(pg, "main")
    ok(got == SUPER, f"Superintendent shows exactly its 12 tabs: {got}")
    ok(tabs(pg, "side") == [], f"the side panel has no AI tabs ({tabs(pg, 'side')})")
    side = pg.locator('[data-testid="stSidebar"]').inner_text()
    ok("Find" in side and "AI Engines" not in side and "Ask the drawings" not in side, "the side panel is Find, by itself")
    ok(seen(pg, "Tidy wording with AI") == 0 and seen(pg, "Talk it instead of typing") == 0,
       "the daily report has no AI tidy and no recording")
    hits = [t.inner_text()[:80] for t in pg.get_by_text("Photo Analysis", exact=False).all()[:3]]
    ok(pg.get_by_role("button", name="Analyze Photos").count() == 0 and not hits, f"Photos has no AI review {hits}")
    ok(seen(pg, "Submittals and long lead") == 0 and seen(pg, "Closeout") == 0, "Today says nothing about tabs that are put away")
    ok(pg.locator('button:has-text("Send to Estimator")').count() == 0, "no Send to Estimator in the plan room")
    ok(seen(pg, "Have the AI draft one") == 0 and seen(pg, "Two ways to start one") >= 1, "the empty schedule offers two ways, neither the AI")

    # an RFI goes to review with the notes as written, and no AI is called
    before = calls()
    pg.get_by_role("tab", name="RFIs").click(); settle(pg, 1.5)
    ok(pg.get_by_role("button", name="Draft RFI", exact=True).count() == 0 and pg.get_by_role("button", name="Review RFI", exact=True).count() >= 1,
       "RFIs says Review RFI, not Draft RFI")
    note = "Hood on A-201 hits the beam. Can the hood drop six inches?"
    pg.get_by_label("What's the issue?", exact=False).fill(note)
    pg.get_by_role("button", name="Review RFI").click(); settle(pg, 3)
    ok(seen(pg, "Review draft") >= 1, "the review step opens")
    ok(any(note in (t.input_value() or "") for t in pg.locator("textarea").all()), "the question is the notes, word for word")
    ok(seen(pg, "AI drafting failed") == 0, "and nothing says the AI failed")
    ok(calls() == before, f"no AI call was made for it ({calls() - before})")

    # the viewer's scale menu does not offer the AI reading
    pg.get_by_role("tab", name="Plan Room").click(); settle(pg, 3)
    frame = next((f for f in pg.frames if "sp_plan_viewer" in (f.url or "")), None)
    ok(frame is not None, "the plan viewer is on the page")
    if frame:
        frame.locator("#scalebtn, #sb, button:has-text('Set scale')").first.click(); time.sleep(.6)
        menu = frame.locator("body").inner_text()
        ok("Calibrate from a known dimension" in menu, "the scale menu opens")
        ok("Read scales from the sheet" not in menu and "Printed on this sheet" not in menu,
           "and it does not offer reading the scales with the AI")
        pg.keyboard.press("Escape")

    # ---- the choice is kept: a new visit is still Superintendent
    pg.reload(); settle(pg, 4)
    pg.get_by_role("button", name="Open project").click(); settle(pg, 2)
    pg.get_by_role("button", name="Load saved drawings").click(); settle(pg, 6)
    ok(tabs(pg, "main") == SUPER, "after closing and reopening, still Superintendent")

    # ---- rename a sheet (Settings)
    pg.get_by_role("button", name="Settings").click(); time.sleep(.8)
    pg.get_by_text("Rename a sheet", exact=True).click(); time.sleep(.5)
    box = pg.locator('[class*="st-key-rn_name_1"] input')
    box.fill("A-100 - GROUND FLOOR PLAN"); box.press("Enter"); time.sleep(.4)
    pg.locator('[class*="st-key-rn_go"] button').click(); settle(pg, 3)
    pg.keyboard.press("Escape")
    db = json.load(open("/tmp/sp_fake_fb/db.json")) if os.path.exists("/tmp/sp_fake_fb/db.json") else {}
    proj = next(iter((db.get("projects") or {}).values()), {})
    ok((proj.get("drawing_index") or {}).get("1") == "A-100 - GROUND FLOOR PLAN",
       f"a renamed sheet is saved ({(proj.get('drawing_index') or {}).get('1')})")

    # ---- and back: nothing was deleted by putting tabs away
    set_plan(pg, "Everything")
    back = tabs(pg, "main")
    ok(len(back) == 17, f"back to Everything: 17 tabs ({len(back)})")
    ok(tabs(pg, "side") == ["Ask", "Find", "Scan", "Plan"], "and the AI side panel is back")
    ok(exc.count() == 0, "no errors on the page")
    ok(not errs, f"no script errors {errs[:3]}")
    print("exceptions:", exc.count())
    print("FAILED" if bad else "ALL OK", bad)
    b.close()
