"""What goes into a schedule draft and what is done to it: the superintendent's answers, notes read off the
drawings, the scope list, the repair pass, slack, and work that could start sooner. SP_CLASSIC=0."""
from tidy import *
from datetime import date
bad = 0
def ok(cond, text):
    global bad; bad += 0 if cond else 1; print(("ok  " if cond else "!!  ") + text)
quiet()
import sp_schedule as S, sp_schedcheck as C, sp_schedplan as P, sp_ai as ai

def sched(lines, start=date(2027, 5, 3)):
    tasks, _ = S.normalize_tasks([{"wbs": i, "task": n, "work_days": d, "predecessors": a} for i, (n, d, a) in enumerate(lines, 1)])
    return tasks, S.schedule_tasks(start, [dict(t) for t in tasks])

# ---- the answers
proj = {"sched_facts": {"occupied": "Yes, the whole time", "who": "Two children and a dog", "access": "", "hours": "  "}}
txt = P.facts_text(proj)
ok(P.facts({}) == {} and P.facts_text({}) == "" and len(P.facts(proj)) == 2, "only what was answered counts")
ok("FACTS FROM THE SUPERINTENDENT" in txt and "Yes, the whole time" in txt and "Two children and a dog" in txt and "trucks" not in txt, "the answers are handed to the AI as facts of the job, the unanswered questions are not")

# ---- reading a sheet's words back into lines
W = [("SEQUENCE", 1.0, 1.0, .8, .1), ("OF", 1.9, 1.0, .2, .1), ("CONSTRUCTION", 2.2, 1.0, 1.1, .1), ("1.", 1.0, 1.2, .15, .1), ("Install", 1.2, 1.2, .5, .1), ("silt", 1.8, 1.2, .3, .1), ("fence.", 2.2, 1.2, .5, .1),
     ("STRUCTURAL", 9.0, 1.0, .9, .1), ("NOTES", 10.0, 1.0, .5, .1), ("Do", 9.0, 1.2, .2, .1), ("not", 9.3, 1.2, .25, .1), ("backfill", 9.6, 1.2, .6, .1), ("VERT", 20, 5, .1, .9)]
L = P.lines_of(W)
ok(L == ["SEQUENCE OF CONSTRUCTION", "1. Install silt fence.", "STRUCTURAL NOTES", "Do not backfill"], f"words become lines, read a column at a time, and lettering on its side is left out {L}")
ok(P.score_notes("SEQUENCE OF CONSTRUCTION 1. Install silt fence prior to clearing") >= 12 and P.score_notes("FIRST FLOOR PLAN KITCHEN 101") == 0, "a sheet is picked for what it says about order, not for being a plan")
nt = P.notes_text([(3, "C-2 - NOTES", "SEQUENCE OF CONSTRUCTION\n1. Install silt fence.")])
ok("NOTES READ FROM THE DRAWINGS" in nt and "[C-2 - NOTES]" in nt and "follow it step for step" in nt and P.notes_text([]) == "", "what was read is handed over under the sheet it came from, with the instruction to follow it")

# ---- the scope list against the lines
scope = [{"item": "Retaining walls at driveway", "sheet": "C-3", "words": ["retaining"]}, {"item": "Emergency generator", "sheet": "E-1", "words": ["generator"]},
         {"item": "Two garage doors", "sheet": "A-100", "words": ["garage", "overhead"]}]
rows_ = [{"task": "Form & Pour Driveway Retaining Walls"}, {"task": "Garage Overhead Doors"}, {"task": "Electrical Trim-Out"}]
un = P.uncovered(scope, rows_)
ok([u["item"] for u in un] == ["Emergency generator"], "a thing on the drawings that no line mentions is found; one a line covers under its own words is not")
cf = P.coverage_findings(scope, rows_)
ok(len(cf) == 1 and cf[0]["level"] == C.MISSING and "Emergency generator (E-1)" in cf[0]["title"] and cf[0]["key"].startswith("scope-"), "and reported like any other missing item, with the sheet it is on")
calls = []
ai.generate_json = lambda contents, system, **k: (calls.append(contents[0]) or [{"item": "Emergency generator", "sheet": "E-1", "words": ["Generator", "install", "new"]}, {"item": "", "words": ["x"]}, {"item": "Stuff", "words": ["work"]}])
got = P.extract_scope("SCOPE FOUND ON THE DRAWINGS\n- Emergency generator - E-1\n\nPHASE 1 ...")
ok(got == [{"item": "Emergency generator", "sheet": "E-1", "words": ["generator"]}] and P.extract_scope("PHASE 1 ...") == [], "the draft's scope list is taken as items with the words that would show a line covers them; words every task has are dropped")

# ---- the repair pass
BAD = [("Roof Coverings", 3, []), ("Exterior Window Installation", 3, [1]), ("Rough Plumbing", 5, [2]), ("Insulation", 3, [3]), ("INSPECTION HOLD - County Rough & Framing Inspection", 1, [4]),
       ("INSPECTION HOLD - County Insulation Inspection", 1, [5]), ("Gypsum Board Hanging", 4, [6]), ("Drywall Finishing", 5, [7]), ("Interior Painting", 4, [8]),
       ("INSPECTION HOLD - County Final Building Inspection", 1, [9]), ("Punch List", 3, [10]), ("Final Cleaning", 1, [9])]
tasks, _ = sched(BAD)
fixed_json = [{"wbs": 1, "task": "Roof Coverings", "work_days": 3, "predecessors": []}, {"wbs": 2, "task": "Exterior Window Installation", "work_days": 3, "predecessors": [1]},
              {"wbs": 3, "task": "Rough Plumbing", "work_days": 5, "predecessors": [2]}, {"wbs": 4, "task": "INSPECTION HOLD - County Rough & Framing Inspection", "work_days": 1, "predecessors": [3]},
              {"wbs": 5, "task": "Insulation", "work_days": 3, "predecessors": [4]}, {"wbs": 6, "task": "INSPECTION HOLD - County Insulation Inspection", "work_days": 1, "predecessors": [5]},
              {"wbs": 7, "task": "Gypsum Board Hanging", "work_days": 4, "predecessors": [6]}, {"wbs": 8, "task": "Drywall Finishing", "work_days": 5, "predecessors": [7]},
              {"wbs": 9, "task": "Interior Painting", "work_days": 4, "predecessors": [8]}, {"wbs": 10, "task": "Emergency Generator Set & Hookup", "work_days": 2, "predecessors": [9]},
              {"wbs": 11, "task": "Final Cleaning", "work_days": 1, "predecessors": [9, 10]}, {"wbs": 12, "task": "INSPECTION HOLD - County Final Building Inspection", "work_days": 1, "predecessors": [11]},
              {"wbs": 13, "task": "Punch List", "work_days": 3, "predecessors": [12]}]
asked = []
ai.generate_json = lambda contents, system, **k: (asked.append(contents[0]) or (fixed_json, None))
out, notes = P.repair(tasks, date(2027, 5, 3), S.CAL_STANDARD, got, residential=False)
ok(len(asked) >= 1 and "Insulation starts before the rough" in asked[0] and "Emergency generator" in asked[0] and '"task":"Insulation"' in asked[0], "what the checks found, and the schedule itself, go back to the AI to be put right")
ok([t["task"] for t in out][3:5] == ["INSPECTION HOLD - County Rough & Framing Inspection", "Insulation"] and any("Generator" in t["task"] for t in out), "the corrected draft is the one kept")
ok(len(notes) == 1 and "corrected" in notes[0] and "before you saw it" in notes[0], f"and the superintendent is told it was corrected")
ai.generate_json = lambda contents, system, **k: ([t for t in fixed_json[:6]], None)
out2, n2 = P.repair(tasks, date(2027, 5, 3), S.CAL_STANDARD, got, residential=False)
ok(out2 == tasks and n2 == [], "a 'repair' that drops half the lines is thrown away")
worse = [dict(t) for t in BAD and [{"wbs": i, "task": n, "work_days": d, "predecessors": a} for i, (n, d, a) in enumerate(BAD, 1)]]
worse[6]["predecessors"] = [2]
ai.generate_json = lambda contents, system, **k: (worse, None)
out3, n3 = P.repair(tasks, date(2027, 5, 3), S.CAL_STANDARD, got, residential=False)
ok(out3 == tasks and n3 == [], "so is one that checks out no better than the draft")
ai.generate_json = lambda contents, system, **k: (None, RuntimeError("down"))
ok(P.repair(tasks, date(2027, 5, 3), S.CAL_STANDARD, got)[0] == tasks, "and if the AI cannot be reached the draft stands as it was")

# ---- slack
_, r = sched([("A", 2, []), ("B", 5, [1]), ("C", 2, [1]), ("D", 3, [2, 3]), ("E", 1, [])])
sl = S.slack(r, S.holiday_set(2027))
ok(sl == {1: 0, 2: 0, 3: 3, 4: 0, 5: 9}, f"a line on the longest chain has no slack; one beside it can slip by the difference; one nothing waits on, to the end {sl}")
r[0]["state"] = "done"
ok(1 not in S.slack(r, S.holiday_set(2027)), "a finished line has none to show")

# ---- work waiting on the other half of the job
CHAIN = [("Roof Coverings", 3, []), ("Exterior Window Installation", 3, [1]), ("Rough Plumbing", 5, [2]), ("Rough Electrical", 5, [3]), ("Insulation", 3, [4]), ("Gypsum Board Hanging", 4, [5]),
         ("Drywall Finishing", 5, [6]), ("Exterior Brick Veneer", 10, [7]), ("Rough Grading & Soil Preparation", 3, [8]), ("Interior Painting", 4, [9]), ("Concrete Driveway", 4, [10]), ("Final Building Inspection", 1, [11])]
_, r = sched(CHAIN)
so = C.sooner(r)
ok([(s["wbs"], s["drop"], s["add"]) for s in so] == [(8, [7], [2]), (10, [9], [7])], f"brick chained behind drywall needs only the windows in; paint chained behind grading needs only the drywall {[(s['wbs'], s['drop'], s['add']) for s in so]}")
ok(not any(s["wbs"] == 11 for s in so) and "do not depend on each other" in so[0]["why"], "the driveway may properly wait for both, and each suggestion says why")
_, good = sched([("Roof Coverings", 3, []), ("Exterior Window Installation", 3, [1]), ("Rough Plumbing", 5, [2]), ("Insulation", 3, [3]), ("Gypsum Board Hanging", 4, [4]), ("Exterior Brick Veneer", 10, [2]), ("Gutters", 1, [6]), ("Interior Painting", 4, [5])])
ok(C.sooner(good) == [], "a schedule already run in two tracks gets no suggestion")
ok("PARALLEL TRACKS" in C.RULES_FOR_AI and "Split grading" in C.RULES_FOR_AI, "and the AI is told to draft in tracks")

# ---- on the page
csv = "ID,Task Name,Duration,Predecessors\n" + "".join(f'{i},"{n}",{d},"{", ".join(map(str, a))}"\n' for i, (n, d, a) in enumerate(CHAIN, 1))
open("/tmp/t88.csv", "w").write(csv)
with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(viewport={"width": 1600, "height": 1200}); pg = ctx.new_page()
    open_project(pg, name="Hartley Addition"); settle(pg, 4)
    pn = page_(pg, "Schedule", "Schedule")
    pn.get_by_text("Import a schedule", exact=False).first.click(); time.sleep(.8)
    pn.locator('input[type=file]').last.set_input_files("/tmp/t88.csv"); settle(pg, 4)
    pn.get_by_role("button", name="Use this schedule").click(); settle(pg, 5)
    pn = panel(pg).locator('[role="tabpanel"]:visible').first
    t0 = pn.inner_text()
    ok("lines still to do drive the finish" in t0 and "drives the finish" in t0 and broken(pg) == 0, "the page says how many lines drive the finish, and the chart marks them")
    plan0 = [r for r in rows("artifacts") if r.get("kind") == "timeline"][-1]["payload"]
    f0 = S.standing(S.read_plan(plan0), date.today())["finish"]
    head = pn.get_by_text("Sequence check:", exact=False).first
    ok("2 could start sooner" in head.inner_text(), f"and that two lines could start sooner: {head.inner_text()}")
    head.click(); settle(pg, 1.5)
    box = pn.locator('[data-testid="stExpander"]').filter(has_text="Sequence check:").first
    bt = box.inner_text()
    ok("2 lines are waiting on work in the other half of the job" in bt and "Line 8 Exterior Brick Veneer starts" in bt and "sooner" in bt and "The finish comes in by" in bt,
       "each with where it would start, and what the whole change does to the finish")
    box.get_by_role("button", name="Re-link them").click(); settle(pg, 5)
    plan1 = [r for r in rows("artifacts") if r.get("kind") == "timeline"][-1]["payload"]
    link = {t["task"]: t["predecessors"] for t in plan1["tasks"]}
    f1 = S.standing(S.read_plan(plan1), date.today())
    ok(link["Exterior Brick Veneer"] == [2] and link["Interior Painting"] == [7] and f1["finish"] < f0 and len([r for r in rows("artifacts") if r.get("kind") == "timeline"]) == 2,
       f"one press re-links the brick to the windows AND the paint to the drywall, the finish comes in ({f0} to {f1['finish']}), and the old schedule is kept")
    by = {t["task"]: t for t in f1["rows"]}
    ok(by["Interior Painting"]["start"] > by["Drywall Finishing"]["end"] and by["Exterior Brick Veneer"]["start"] < by["Gypsum Board Hanging"]["start"] and not [x for x in C.check(f1["rows"]) if x["level"] == C.FIX],
       "paint still follows the drywall, the brick now runs beside the inside work, and nothing is out of order")
    pn = panel(pg).locator('[role="tabpanel"]:visible').first
    ok("2 lines re-linked" in pn.inner_text() and "could start sooner" not in pn.inner_text() and broken(pg) == 0, "the page says so, and has no more to suggest")

    # the questions, in the AI panel
    pg.get_by_role("button", name="AI panel", exact=True).click(); settle(pg, 2)
    sb = pg.locator('section[data-testid="stSidebar"]'); sb.get_by_role("tab", name="Plan").click(); settle(pg, 2)
    q = sb.get_by_text("What the drawings can't tell it", exact=False).first
    ok("0 of 7 answered" in q.inner_text(), "the AI panel asks what the drawings can't tell it")
    q.click(); settle(pg, 1.5)
    sb.get_by_label("Who is there?", exact=False).fill("Two adults, two children and a dog"); time.sleep(.3)
    sb.get_by_label("Where do trucks", exact=False).fill("Right side only"); time.sleep(.3)
    sb.get_by_role("button", name="Save the answers").click(); settle(pg, 4)
    f = rows("projects")[0].get("sched_facts") or {}
    ok(f.get("who") == "Two adults, two children and a dog" and f.get("access") == "Right side only" and "2 of 7 answered" in sb.inner_text() and broken(pg) == 0, "the answers are kept with the job")
    b.close()
print("FAILED" if bad else "ALL PASSED", bad)
