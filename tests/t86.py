"""The sequence check: a schedule's order and timing against how the work goes together. SP_CLASSIC=0."""
from tidy import *
from datetime import date, timedelta
bad = 0
def ok(cond, text):
    global bad; bad += 0 if cond else 1; print(("ok  " if cond else "!!  ") + text)
quiet()
import sp_schedcheck as C, sp_schedule as S

K = C.kinds_of
ok("rough" in K("Rough Plumbing") and "rough" not in K("Homeowner walk-through and turnover") and "inspection" in K("INSPECTION HOLD - County Insulation Inspection"),
   "a task is sorted by the words in its name, and 'walk-through' is not rough-in work")
ok("roofing" in K("Roof Coverings") and "roofing" not in K("Dampproofing, Waterproofing & Drainage") and "roofing" not in K("Wet-Area Waterproofing"), "waterproofing is not roofing")
ok(K("ORDER: Windows, Exterior Doors & Garage Doors") == {"long_lead"} and "roofing" not in K("Owner Selections (brick, roofing, tile)"), "a line about ordering something is only that")
ok("floor_framing" not in K("Foundation Wall Backfill (after first floor deck is on)") and "backfill" in K("Foundation Wall Backfill (after first floor deck is on)"), "what is in brackets explains a task and does not change its kind")
ok("final" in K("County Final Building Inspection & Certificate of Occupancy (C.O.)") and "final" not in K("Final Cleaning") and "closeout" in K("Punch List Corrections"), "finals, and what may follow them")

def sched(lines, start=date(2027, 1, 4)):
    """[(name, days, [after numbers])] -> dated rows, by the program's own calendar."""
    tasks, _ = S.normalize_tasks([{"wbs": i, "task": n, "work_days": d, "predecessors": a} for i, (n, d, a) in enumerate(lines, 1)])
    return S.schedule_tasks(start, tasks)
titles = lambda f, lv=None: [x["title"] for x in f if lv is None or x["level"] == lv]
has = lambda f, word, lv=None: any(word.lower() in t.lower() for t in titles(f, lv))

BAD = [("Erosion & Sediment Control Setup", 3, []), ("Selective Wall Demolition", 3, [1]), ("Mass Excavation", 5, [2]),
       ("Foundation Underpinning", 5, [3]), ("Footing Formwork & Rebar", 3, [4]), ("Pour Footings", 2, [5]),
       ("Form & Pour Foundation Walls", 5, [6]), ("Foundation Wall Backfill", 2, [7]), ("Pour Garage Slab-on-Grade", 2, [8]),
       ("First Floor Framing", 5, [9]), ("Wall Framing", 8, [10]), ("Roof Truss Setting", 5, [11]), ("Roof Sheathing", 3, [12]),
       ("Roof Coverings", 3, [13]), ("Exterior Window Installation", 3, [14]), ("Concrete Driveway & Apron", 4, [14]),
       ("Exterior Brick Veneer", 8, [15]), ("Paint Exterior Brick Veneer", 2, [17]), ("Fine Grading & Seeding", 2, [16]),
       ("Tree Protection & E&SC Removal", 1, [19]), ("Rough Plumbing", 5, [15]), ("Rough HVAC", 5, [15]), ("Rough Electrical", 5, [15]),
       ("INSPECTION HOLD - County Rough MEP & Framing Inspection", 1, [21, 22, 23]), ("Insulation", 3, [24]),
       ("Gypsum Board Hanging", 4, [25]), ("Drywall Finishing", 5, [26]), ("Interior Painting", 4, [27]), ("Cabinetry Installation", 3, [27]),
       ("Countertop Installation", 3, [29]), ("Electrical Trim-Out", 3, [28]),
       ("INSPECTION HOLD - County Final Building Inspection & Certificate of Occupancy", 1, [31]),
       ("Plumbing Trim-Out", 3, [32]), ("Shower Glass & Accessories", 2, [33]), ("Project Handover & Demobilization", 2, [32])]
f = C.check(sched(BAD))
ok(has(f, "Finish work is still going", C.FIX) or has(f, "after the last final", C.FIX), "plumbing trim and glass after the certificate of occupancy is a wrong order")
ok(has(f, "Erosion controls", C.FIX), "so is pulling the erosion controls while the masons are still working")
ok(has(f, "before the footing inspection") is False and has(f, "No footing inspection", C.MISSING), "a footing pour with no inspection at all is reported as missing, not as out of order")
ok(has(f, "Drywall is hung before the insulation inspection") is False and has(f, "No insulation inspection", C.MISSING), "the same for the insulation inspection")
ok(has(f, "open to the weather", C.CHECK), "a wall taken out months before the roof is on is something to check")
ok(has(f, "before the existing footing is underpinned", C.CHECK), "so is digging everything out before underpinning")
ok(has(f, "backfilled before the first floor", C.CHECK), "and backfill before the floor is framed")
ok(has(f, "driveway", C.CHECK) and has(f, "masonry is painted", C.CHECK) and has(f, "all start together", C.CHECK), "the driveway before the brick, paint on fresh brick, and three rough trades on one day")
ok(has(f, "fall in winter", C.CHECK), "winter concrete and excavation with no weather days")
ok(all(has(f, w, C.MISSING) for w in ("punch list", "gutters", "garage doors", "engineer's inspection", "owner walkthrough", "final cleaning", "long-lead")),
   f"what such a job nearly always has and this one doesn't mention ({C.headline(f)})")
ok(all(x["lines"] == sorted(x["lines"]) and x["key"] and x["why"] for x in f) and [x["level"] for x in f] == sorted((x["level"] for x in f), key=["fix", "check", "missing"].index),
   "each finding names its lines and says why, wrong orders first")
ok(C.check(sched(BAD)) == f, "the same schedule gets the same answer every time")

ORDER = [("Rough Plumbing", 5, []), ("Insulation", 3, [1]), ("INSPECTION HOLD - County Rough & Framing Inspection", 1, [2]),
         ("INSPECTION HOLD - County Insulation Inspection", 1, [3]), ("Gypsum Board Hanging", 4, [2]), ("Cabinetry Installation", 2, [5]),
         ("Drywall Finishing", 5, [6]), ("Tile Installation", 3, [7]), ("Wet-Area Waterproofing", 2, [8]), ("Final Building Inspection", 1, [9])]
f2 = C.check(sched(ORDER))
ok(has(f2, "Insulation starts before the rough", C.FIX) and has(f2, "hung before the insulation inspection", C.FIX) and has(f2, "Cabinets go in before the drywall", C.FIX) and has(f2, "Tile starts before", C.FIX),
   "covering work before its inspection, cabinets before finished drywall, tile before waterproofing")

GOOD = [("ORDER: Trusses, Windows & Cabinets", 2, []), ("Erosion & Sediment Control Setup", 2, []), ("Footing Formwork & Rebar", 3, [2]),
        ("INSPECTION HOLD - County Footing Inspection", 1, [3]), ("Pour Footings", 2, [4]), ("Form & Pour Foundation Walls", 5, [5]),
        ("Weather Allowance", 3, [6]), ("First Floor Framing", 5, [7]), ("Foundation Wall Backfill", 2, [8]), ("Wall Framing", 8, [8]),
        ("Roof Truss Setting", 5, [10]), ("Roof Sheathing", 3, [11]), ("Roof Coverings", 3, [12]), ("Exterior Window Installation", 3, [12]),
        ("Gutters & Downspouts", 1, [13]), ("Rough HVAC", 5, [13, 14]), ("Rough Plumbing", 5, [16]), ("Rough Electrical", 5, [17]),
        ("Owner Walkthrough Before Drywall", 1, [18]), ("INSPECTION HOLD - County Rough MEP & Framing Inspection", 1, [18]), ("Insulation", 3, [20, 19]),
        ("INSPECTION HOLD - County Insulation Inspection", 1, [21]), ("Gypsum Board Hanging", 4, [22]), ("Drywall Finishing", 5, [23]),
        ("Cabinetry Installation", 3, [24]), ("Countertop Template, Fabrication & Installation", 8, [25]), ("Interior Painting", 4, [24]),
        ("Plumbing Trim-Out", 3, [26]), ("Electrical Trim-Out", 3, [27]), ("Final Cleaning", 1, [28, 29]),
        ("INSPECTION HOLD - County Final Building Inspection & Certificate of Occupancy", 1, [30]), ("Punch List Corrections", 5, [31]),
        ("Tree Protection & E&SC Removal", 1, [15]), ("Project Handover", 1, [32])]
g = C.check(sched(GOOD, date(2027, 4, 5)))
ok(g == [], f"a schedule in a sound order gets nothing ({titles(g)})")
done = sched(BAD)
for t in done: t["state"] = "done"
ok(C.check(done) == [] or all(x["level"] == C.MISSING and not x["lines"] for x in C.check(done)), "work that has all happened is not second-guessed")
ok(C.check(sched(BAD[:5])) == [], "a handful of lines is too little to judge")
ok("SEQUENCE RULES" in C.RULES_FOR_AI and "certificate of occupancy" in C.RULES_FOR_AI, "the same rules are given to the AI that drafts a schedule")

csv = "ID,Task Name,Start,Finish,Predecessors\n" + "".join(f'{t["wbs"]},"{t["task"]}",{t["start"]:%m/%d/%Y},{t["end"]:%m/%d/%Y},"{", ".join(map(str, t["predecessors"]))}"\n' for t in sched(BAD))
open("/tmp/t86.csv", "w").write(csv)
with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(viewport={"width": 1500, "height": 1100}); pg = ctx.new_page()
    open_project(pg, name="Hartley Addition"); settle(pg, 4)
    pn = page_(pg, "Schedule", "Schedule")
    pn.get_by_text("Import a schedule", exact=False).first.click(); time.sleep(.8)
    pn.locator('input[type=file]').last.set_input_files("/tmp/t86.csv"); settle(pg, 4)
    pn.get_by_role("button", name="Use this schedule").click(); settle(pg, 5)
    pn = panel(pg).locator('[role="tabpanel"]:visible').first
    head = pn.get_by_text("Sequence check:", exact=False).first
    label = head.inner_text()
    ok("to fix" in label and "to check" in label and "missing" in label and broken(pg) == 0, f"the Schedule page says what it found: {label}")
    head.click(); settle(pg, 1.5)
    ok(pn.get_by_text("Erosion controls and tree protection come down", exact=False).count() == 1 and pn.get_by_text("No AI", exact=False).count() >= 1, "and opens to each finding, in words, with its lines")
    n_before = pn.get_by_role("button", name="Looked into it").count()
    fixes = pn.get_by_text("Fix", exact=True).count()
    ok(n_before >= 8 and fixes >= 2 and n_before == pn.get_by_text("Check", exact=True).count() + pn.get_by_text("Missing", exact=True).count(), f"a check or a missing item can be set aside; a wrong order cannot ({fixes} fixes, {n_before} others)")
    pn.get_by_role("button", name="Looked into it").first.click(); settle(pg, 3)
    pn = panel(pg).locator('[role="tabpanel"]:visible').first
    ok(pn.get_by_role("button", name="Looked into it").count() == n_before - 1 and pn.get_by_text("1 set aside as looked into.").count() == 1 and len(rows("projects")[0].get("sched_checked") or []) == 1,
       "one set aside is gone from the list and remembered with the job")
    pn.get_by_role("button", name="Show them again").click(); settle(pg, 3)
    pn = panel(pg).locator('[role="tabpanel"]:visible').first
    ok(pn.get_by_role("button", name="Looked into it").count() == n_before, "and can be brought back")
    group(pg, "Today"); settle(pg, 3)
    ok(pg.get_by_text("in the wrong order", exact=False).count() >= 1 and broken(pg) == 0, "the Today page says the schedule has things in the wrong order")
    b.close()
print("FAILED" if bad else "ALL PASSED", bad)
