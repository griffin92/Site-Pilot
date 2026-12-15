"""Schedule round: start-to-start links and lags; the lived-in-house check; a line from a sentence. SP_CLASSIC=0."""
from tidy import *
from datetime import date
bad = 0
def ok(cond, text):
    global bad; bad += 0 if cond else 1; print(("ok  " if cond else "!!  ") + text)
quiet()
import sp_schedule as S, sp_schedcheck as C, sp_ai as ai
D = date
tasks, notes = S.normalize_tasks([
    {"wbs": 1, "task": "Frame", "work_days": 10},
    {"wbs": 2, "task": "Rough plumbing", "work_days": 5, "predecessors": "1SS+5"},
    {"wbs": 3, "task": "Rough electrical", "work_days": 5, "predecessors": "1ss"},
    {"wbs": 4, "task": "Insulate", "work_days": 3, "predecessors": "2, 3+2"},
    {"wbs": 5, "task": "Punch", "work_days": 2, "predecessors": "4-1"},
    {"wbs": 6, "task": "Plain", "work_days": 1, "predecessors": [1, 99]}])
ok([S.after_text(t) for t in tasks] == ["", "1SS+5", "1SS", "2, 3+2", "4-1", "1"] and len(notes) == 1, "links typed as 1SS+5, 1ss, 3+2 and 4-1 are kept and shown back the same way")
f = S.standing(S.build_plan("", tasks, D(2027, 1, 4)), D(2027, 1, 4)); r = {t["wbs"]: t for t in f["rows"]}
ok((r[2]["start"], r[3]["start"]) == (D(2027, 1, 11), D(2027, 1, 4)), "start-to-start: one starts with the framing, one five working days into it")
ok(r[4]["start"] == D(2027, 1, 18) and r[5]["start"] == D(2027, 1, 20), "a wait after a finish and an overlap before one are both counted in working days")
ok((r[1]["slack"], r[2]["slack"], r[3]["slack"]) == (0, 0, 3), "slack follows the kind of link: the framing drives the job through the line that starts inside it")
again, _ = S.normalize_tasks(f["rows"])
ok([S.after_text(t) for t in again] == [S.after_text(t) for t in tasks], "saved and read back, the links are unchanged")
moved, n = S.insert_task(tasks, {"task": "New", "work_days": 1}, follows=[1], then=[])
ok(S.after_text(moved[2]) == "1SS+5" and S.after_text(moved[5]) == "5-1", "adding a line renumbers them without losing the kind or the lag")
ai_made, _ = S.normalize_tasks([{"wbs": 1, "task": "a", "work_days": 10}, {"wbs": 2, "task": "b", "work_days": 3, "predecessors": [1], "links": {"1": {"type": "SS", "lag": 5}}},
                                {"wbs": 3, "task": "c", "work_days": 1, "predecessors": [2], "links": {"9": {"type": "SS", "lag": 5}, "2": "junk"}}])
ok(S.after_text(ai_made[1]) == "1SS+5" and S.after_text(ai_made[2]) == "2", "the AI's draft can say the same; anything malformed is a plain link")
xl = S.fill_gantt(D(2027, 1, 4), [dict(t) for t in tasks], project="P")
import openpyxl, io
ws = openpyxl.load_workbook(io.BytesIO(xl[0] if isinstance(xl, tuple) else xl)).active
cells = [str(c.value) for row in ws.iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("=")]
ok(any("WORKDAY(D" in c and ",5," in c for c in cells) and any(c.count("WORKDAY(E") and ",3," in c for c in cells), "the Excel copy carries them as formulas, so it still recalculates")

names = ["Mobilize", "Erosion controls", "Excavate addition footings", "Pour footings", "Foundation walls", "Frame addition", "Roofing", "Windows",
         "Demolish rear wall of existing house", "Kitchen demolition", "Electrical service upgrade", "Rough plumbing", "Drywall", "Kitchen cabinets", "Kitchen countertops and appliances", "Punch"]
rows = S.standing(S.build_plan("", S.normalize_tasks([{"wbs": i, "task": n, "work_days": 5, "predecessors": [i - 1] if i > 1 else []} for i, n in enumerate(names, 1)])[0], D(2027, 3, 1)), D(2027, 3, 1))["rows"]
ok(C.occupied(rows, {}) == [] and C.occupied(rows, {"occupied": "No, it is empty"}) == [], "an empty house is asked nothing")
got = C.occupied(rows, {"occupied": "Yes, the whole time", "who": "Two adults, two young children and a dog"})
titles = " | ".join(g["title"] for g in got)
ok("No dust or weather separation" in titles and "protecting the floors" in titles, "lived in: the missing dust wall and floor protection are named")
ok("Children or pets" in titles, "children and a dog, and no fence in the schedule: said")
ok(any("cut off water, power" in g["title"] and g["lines"] == [11] for g in got), "the service upgrade is flagged as an outage to agree with the owners")
ok(any("without a kitchen for about" in g["title"] for g in got), "and how long they are without a kitchen is worked out")
rows2 = S.standing(S.build_plan("", S.normalize_tasks([{"wbs": i, "task": n, "work_days": 5, "predecessors": [i - 1] if i > 1 else []} for i, n in enumerate(
    names[:8] + ["Temporary dust wall at kitchen", "Floor protection", "Work-zone fence and play yard"] + names[8:], 1)])[0], D(2027, 3, 1)), D(2027, 3, 1))["rows"]
t2 = " | ".join(g["title"] for g in C.occupied(rows2, {"occupied": "Yes, part of the time", "who": "kids"}))
ok("dust" not in t2.lower().replace("dusty", "") and "floors" not in t2 and "Children" not in t2, "with those three lines in, ahead of the demolition, none of it is raised")

rows3 = [{"wbs": i, "task": n, "trade": ""} for i, n in enumerate(["Site setup", "Water service upgrade", "Final grading", "Permanent seeding"], 1)]
ai.generate_json = lambda c, s, **k: ({"task": "Demolish existing driveway", "work_days": "2", "follows": [2, 77], "then": ["4", 2], "trade": "Sitework"}, None)
line, why = S.line_from_sentence("Add two days of driveway demo after the water service, before seeding", rows3)
ok(line == {"task": "Demolish existing driveway", "work_days": 2, "follows": [2], "then": [4], "trade": "Sitework"}, "a sentence becomes a line; a number that is not in the schedule, or in both lists, is thrown out")
ai.generate_json = lambda c, s, **k: (None, RuntimeError("down"))
line, why = S.line_from_sentence("Add two days of driveway demo", rows3)
ok(line is None and "by hand" in why, "with the AI down it says so and leaves the form to be filled by hand")
ok(S.line_from_sentence("x", rows3)[0] is None, "and a word is not a sentence")

open("/tmp/t92.csv", "w").write("ID,Task Name,Duration,Start,Finish,Predecessors\n1,Site setup,2,03/01/2027,03/02/2027,\n2,Demolition,3,03/03/2027,03/05/2027,1\n"
                                "3,Excavation,4,03/08/2027,03/11/2027,2\n4,Water service,2,03/08/2027,03/09/2027,2\n5,Footings,3,03/12/2027,03/16/2027,\"3, 4\"\n")
with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(viewport={"width": 1500, "height": 1100}); pg = ctx.new_page()
    open_project(pg, name="Hartley Addition"); settle(pg, 4)
    pn = page_(pg, "Schedule", "Schedule")
    pn.get_by_text("Import a schedule", exact=False).first.click(); time.sleep(.8)
    pn.locator('input[type=file]').last.set_input_files("/tmp/t92.csv"); settle(pg, 4)
    pn.get_by_role("button", name="Use this schedule").click(); settle(pg, 5)
    pn = panel(pg).locator('[role="tabpanel"]:visible').first
    pn.get_by_text("Add a line", exact=True).click(); settle(pg, 1.5)
    ok(pn.get_by_role("button", name="Fill in").is_disabled(), "the sentence box is there, and Fill in waits for words")
    pn.get_by_role("textbox", name="Or say it in a sentence").fill("Add two days of driveway demo after the water service"); pg.keyboard.press("Tab"); settle(pg, 2)
    pn.get_by_role("button", name="Fill in").click(); settle(pg, 6)
    body = pn.inner_text()
    ok("by hand" in body and pn.get_by_role("textbox", name="Task", exact=True).count() == 1, "with no AI here, it says so and the form stays open to fill by hand")
    ok(not pg.locator('[data-testid="stException"]').count(), "nothing went wrong on the page")
    b.close()
print("FAILED" if bad else "ALL PASSED", bad)
