"""Residential jobs: the project's kind, its starting lists, the Selections tab, and what the AI is told."""
from drive import *
import json
from datetime import date, timedelta
bad = 0
def ok(cond, text):
    global bad; bad += 0 if cond else 1; print(("ok  " if cond else "!!  ") + text)
def db(): return json.load(open("/tmp/sp_fake_fb/db.json"))
def rows(col): return list((db().get(col) or {}).values())

# ---- the arithmetic, with no browser
sys.path.insert(0, ROOT)
import logging, warnings
warnings.filterwarnings("ignore"); logging.disable(logging.CRITICAL)
import sp_selections as sel, sp_jobtype as jt, sp_schedule as sched
T = date(2027, 3, 10)
s = lambda **kw: sel.standing({"status": "Needed", **kw}, T)
ok(s(need="2027-03-01")[1] == "act" and "9 days ago" in s(need="2027-03-01")[0], f"a choice past its date needs action ({s(need='2027-03-01')[0]})")
ok(s(need="2027-03-15")[1] == "watch" and s(need="2027-05-01")[1] == "" and s()[1] == "", "one due inside ten days is watched; a far one, or one with no date, is quiet")
ok(s(status="Options sent", need="2027-03-01")[0].startswith("Options are with the owner"), "options sent reads as waiting on the owner")
over = sel.standing({"status": "Ordered", "allowance": 8000, "actual": 9500}, T)
under = sel.standing({"status": "Ordered", "allowance": 8000, "actual": 7000}, T)
ok("$1,500 over the allowance" in over[0] and "$1,000 under the allowance" in under[0] and over[1] == "ok", f"over and under the allowance are worked out ({over[0]} / {under[0]})")
ok(sel.delta({"allowance": 8000}) is None and sel.delta({"actual": 100}) is None, "no over/under until both numbers are known")
tasks, notes = sched.normalize_tasks(jt.schedule_tasks())
plan = sched.build_plan("", tasks, date(2027, 3, 1), sched.CAL_STANDARD, source="manual")
laid = sched.scheduled(plan)
ok(len(laid) == 36 and not notes, f"the addition template is 36 tasks with every link good ({len(laid)}, {notes[:1]})")
by = {t["task"]: t for t in laid}
ok(by["Drywall: hang, finish, sand"]["start"] > by["Insulation and inspection"]["end"] and by["Homeowner walk-through and turnover"]["end"] == max(t["end"] for t in laid),
   f"and it runs in building order to turnover ({max(t['end'] for t in laid)})")

with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1600, "height": 1000})
    pg.goto(URL); settle(pg, 2.5)
    pg.locator('[data-testid="stRadio"]').get_by_text("Residential", exact=True).click(); time.sleep(.3)
    pg.get_by_placeholder("Riverside Commons Tenant Fit-Out").fill("Hartley Addition")
    pg.get_by_role("button", name="Create").click(); settle(pg)
    pg.locator('input[type="file"]').first.set_input_files(f"{S}/testset.pdf"); settle(pg, 3)
    pg.get_by_role("button", name="Index 6 sheets").click(); settle(pg, 5)
    main = pg.locator('[data-testid="stMain"]')
    tabs = lambda: pg.evaluate("""() => Array.from(document.querySelectorAll('[role="tab"]')).filter(t => !t.closest('[data-testid="stSidebar"]')).map(t => t.innerText.trim())""")
    proj = rows("projects")[0]
    ok(proj.get("job_type") == "residential", f"the project is saved as residential ({proj.get('job_type')})")
    t = tabs()
    ok("Selections" in t and t.index("Selections") == t.index("Schedule") + 1 and len(t) == 18, f"it has a Selections tab, next to Schedule ({len(t)} tabs)")

    # inspections: the residential list
    main.get_by_role("tab", name="Inspections", exact=True).click(); settle(pg, 2)
    main.get_by_role("button", name="Add the usual list for a house addition or remodel").click(); settle(pg, 5)
    insp = [i.get("type") or i.get("kind") or i.get("name") for i in rows("inspections")]
    ok("Footing" in insp and "Insulation" in insp and "Health department" not in insp and "Kitchen hood and suppression" not in insp,
       f"inspections start from the house list ({len(insp)}: {insp[:3]}...)")

    # selections: start from the usual list
    main.get_by_role("tab", name="Selections", exact=True).click(); settle(pg, 2)
    main.get_by_role("button", name="Add the usual selections for a house addition or remodel").click(); settle(pg, 6)
    picks = rows("selections")
    ok(len(picks) == 20 and any("Cabinets" in i["item"] for i in picks), f"selections start from the usual twenty ({len(picks)})")
    ok(main.get_by_text("Waiting on a choice", exact=True).count() >= 1 and main.get_by_text("Over / under so far").count() == 1, "with the counts and the allowance total across the top")

    # the schedule template
    main.get_by_role("tab", name="Schedule", exact=True).click(); settle(pg, 2)
    main.get_by_role("button", name="Start from a typical addition schedule").click(); settle(pg, 5)
    plans = [a for a in rows("artifacts") if a["kind"] == "timeline"]
    ok(len(plans) == 1 and len(plans[0]["payload"]["tasks"]) == 36, "the typical addition schedule lands as 36 tasks")
    ok(main.get_by_text("Tie-in to existing house", exact=False).count() >= 1, "and shows in the table")

    # the AI is told it is a house
    sb = pg.locator('[data-testid="stSidebar"]')
    sb.locator("textarea").first.fill("What size is the new beam?"); sb.get_by_role("button", name="Ask the drawings").click(); settle(pg, 6)
    calls = [json.loads(l) for l in open("/tmp/sp_fake_calls.jsonl")]
    ok(calls[-1].get("res") is True, "a question to the AI carries the note that this is residential work")
    ok(pg.locator('[data-testid="stException"]').count() == 0 and pg.get_by_text("hit a problem").count() == 0, "no errors on the page")

    # a commercial job is as it was
    pg.get_by_role("button", name="Projects").click(); settle(pg, 2)
    ok(pg.locator('[data-testid="stRadio"] input:checked').count() >= 1 and "Residential" in pg.locator('[data-testid="stRadio"] label:has(input:checked)').first.inner_text(),
       "a new project starts on the kind of the one made last")
    pg.locator('[data-testid="stRadio"]').get_by_text("Restaurant build-out", exact=True).click(); time.sleep(.3)
    pg.get_by_placeholder("Riverside Commons Tenant Fit-Out").fill("Bistro")
    pg.get_by_role("button", name="Create").click(); settle(pg)
    pg.locator('input[type="file"]').first.set_input_files(f"{S}/testset.pdf"); settle(pg, 3)
    pg.get_by_role("button", name="Index 6 sheets").click(); settle(pg, 5)
    t = tabs()
    ok("Selections" not in t and len(t) == 17, f"a commercial job has no Selections tab ({len(t)} tabs)")
    ok(main.locator('button:has-text("Add the usual list for a restaurant build-out")').count() == 1, "and keeps the restaurant lists")
    sb = pg.locator('[data-testid="stSidebar"]')
    sb.locator("textarea").first.fill("How big is the cooler?"); sb.get_by_role("button", name="Ask the drawings").click(); settle(pg, 6)
    calls = [json.loads(l) for l in open("/tmp/sp_fake_calls.jsonl")]
    ok(calls[-1].get("res") is False, "and its AI questions carry no residential note")
    # an office fit-out and a ground-up building each start from their own lists
    for label, name, button, has, hasnt, sched, n in (
            ("Office / tenant fit-out", "Suite 400", "Add the usual list for an office fit-out", "Above-ceiling", "Kitchen hood and suppression", "Start from a typical office fit-out schedule", 31),
            ("Ground-up commercial", "Medical Office Building", "Add the usual list for a ground-up building", "Special inspection: concrete", "Health department", "Start from a typical ground-up building schedule", 38)):
        pg.get_by_role("button", name="Projects").click(); settle(pg, 2)
        pg.locator('[data-testid="stRadio"]').get_by_text(label, exact=True).click(); time.sleep(.3)
        pg.get_by_placeholder("Riverside Commons Tenant Fit-Out").fill(name)
        pg.get_by_role("button", name="Create").click(); settle(pg)
        pg.locator('input[type="file"]').first.set_input_files(f"{S}/testset.pdf"); settle(pg, 3)
        pg.get_by_role("button", name="Index 6 sheets").click(); settle(pg, 5)
        pid = next(p_["id"] for p_ in rows("projects") if p_["name"] == name)
        ok("Selections" not in tabs() and len(tabs()) == 17, f"{label}: the 17 tabs, no Selections")
        main.get_by_role("tab", name="Inspections", exact=True).click(); settle(pg, 2)
        main.get_by_role("button", name=button).click(); settle(pg, 6)
        mine = [i for i in rows("inspections") if i.get("project_id") == pid]
        kinds = [i.get("type") or i.get("kind") or i.get("name") for i in mine]
        ok(has in kinds and hasnt not in kinds, f"{label}: its own inspections ({len(kinds)})")
        if "Ground-up" in label:
            who = {(i.get("type") or i.get("kind") or i.get("name")): i.get("authority") or i.get("by") for i in mine}
            ok(who.get("Special inspection: concrete") == "Special inspector / testing agency" and who.get("Fire marshal final") == "Fire marshal",
               f"with a starting guess at who makes each ({who.get('Special inspection: concrete')})")
        main.get_by_role("tab", name="Schedule", exact=True).click(); settle(pg, 2)
        main.get_by_role("button", name=sched).click(); settle(pg, 5)
        mine = [a_ for a_ in rows("artifacts") if a_["kind"] == "timeline" and a_.get("project_id") == pid]
        ok(len(mine) == 1 and len(mine[0]["payload"]["tasks"]) == n, f"{label}: its schedule template, {n} tasks")
        sb = pg.locator('[data-testid="stSidebar"]')
        sb.locator("textarea").first.fill("What is the ceiling height?"); sb.get_by_role("button", name="Ask the drawings").click(); settle(pg, 6)
        calls = [json.loads(l) for l in open("/tmp/sp_fake_calls.jsonl")]
        ok(calls[-1].get("job") == ("OFFICE" if "Office" in label else "GROUND-UP"), f"{label}: the AI is told so ({calls[-1].get('job')})")
    ok(pg.locator('[data-testid="stException"]').count() == 0 and pg.get_by_text("hit a problem").count() == 0, "no errors on the page")
    print("exceptions:", pg.locator('[data-testid="stException"]').count())
    print("FAILED" if bad else "ALL OK", bad); b.close()
