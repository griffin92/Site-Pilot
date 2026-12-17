"""A target finish, and the two things that buy time without shortening anything: the yard following the outside of
the building instead of the inside, and different trades' rough-ins run in the same weeks. SP_CLASSIC=0."""
from tidy import *
import re
from datetime import date
bad = 0
def ok(cond, text):
    global bad; bad += 0 if cond else 1; print(("ok  " if cond else "!!  ") + text)
quiet()
import sp_schedule as S, sp_schedcheck as C
names = [("Mobilize and erosion controls", 3), ("Excavate footings", 5), ("Pour footings", 3), ("Foundation walls", 8), ("Backfill", 3),
         ("Frame first floor", 10), ("Frame roof and trusses", 8), ("Roofing", 5), ("Install windows", 4),            # 9: dried in
         ("Siding", 12), ("Gutters and downspouts", 2),                                                           # 10, 11: the outside
         ("Rough plumbing", 6), ("Rough HVAC", 6), ("Rough electrical", 7), ("Rough and framing inspections", 2),     # 12-15
         ("Insulation", 4), ("Hang drywall", 6), ("Finish drywall", 8), ("Interior paint", 8), ("Cabinets", 5),
         ("Interior trim", 8), ("Flooring", 6), ("Plumbing and electrical trim-out", 5), ("Punch list", 5),          # 16-24
         ("Soil rebuild", 4), ("Exterior grading", 5), ("Permanent seeding", 2),                                      # 25-27: the yard, at the very end
         ("Remove erosion controls", 1), ("Final inspections", 3)]
tasks = [{"wbs": i, "task": n, "work_days": d, "predecessors": [i - 1] if i > 1 else []} for i, (n, d) in enumerate(names, 1)]
plan = S.build_plan("", S.normalize_tasks(tasks)[0], date(2027, 1, 4)); today = date(2027, 1, 4)
f = S.standing(plan, today); rows_ = f["rows"]
ok([s["wbs"] for s in C.site_sooner(rows_)] == [25], "soil rebuild, chained behind the punch list, is found; the grading and seeding behind it follow it and need no change")
s = C.site_sooner(rows_)[0]
ok(s["drop"] == [24] and s["add"] == [11] and "Gutters" in s["why"] and "delivery path" in s["why"], "what it needs is the last exterior line: the gutters, not the punch list")
t2 = [dict(t) for t in plan["tasks"]]
for t in t2:
    if t["wbs"] == 25: t["predecessors"] = [11]
    if t["wbs"] == 28: t["predecessors"] = [27, 24]
f2 = S.standing(S.revise(plan, tasks=t2, edited=True), today)
ok(f2["finish"] < f["finish"] and (f["finish"] - f2["finish"]).days >= 14 and {r["wbs"]: r for r in f2["rows"]}[25]["start"] < date(2027, 5, 1), f"with that one link changed the yard starts in spring and the job finishes {(f['finish'] - f2['finish']).days} days sooner")
ok(C.site_sooner(f2["rows"]) == [], "and there is nothing left to say about it")
early = [dict(t) for t in tasks]; early[1]["task"] = "Rough grading and excavate footings"
ok(not [x for x in C.site_sooner(S.standing(S.build_plan("", S.normalize_tasks(early)[0], today), today)["rows"]) if x["wbs"] == 2], "rough grading at the start of the job is not the yard")
ok(not C._is_site_finish("Erosion and sediment control inspection") and not C._is_site_finish("Order landscaping plants") and C._is_site_finish("Fine grade and topsoil") and C._is_site_finish("Soil profile rebuilding (per civil)"),
   "inspections and orders are not site work; fine grading and soil rebuilding are")
tg = C.roughs_together(rows_)
ok([(x["wbs"], x["drop"], x["add"]) for x in tg] == [(13, [12], [11]), (14, [13], [11])], "HVAC behind plumbing and electrical behind HVAC are found as rough-ins run end to end")

open("/tmp/t99.csv", "w").write("ID,Task Name,Duration,Start,Finish,Predecessors\n" + "\n".join(
    f'{t["wbs"]},{t["task"]},{t["work_days"]},{r["start"]:%m/%d/%Y},{r["end"]:%m/%d/%Y},{t["wbs"] - 1 if t["wbs"] > 1 else ""}' for t, r in zip(tasks, rows_)) + "\n")
with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(viewport={"width": 1500, "height": 1200}); pg = ctx.new_page()
    open_project(pg, name="Hartley Addition"); settle(pg, 4)
    pn = page_(pg, "Schedule", "Schedule")
    pn.get_by_text("Import a schedule", exact=False).first.click(); time.sleep(.8)
    pn.locator('input[type=file]').last.set_input_files("/tmp/t99.csv"); settle(pg, 4)
    pn.get_by_role("button", name="Use this schedule").click(); settle(pg, 6)
    t = panel(pg).inner_text()
    ok("No target finish set" in t, "with no target, the page says so")
    d = db(); list(d["projects"].values())[0]["sched_target"] = "2027-05-28"; json.dump(d, open(DBF, "w")); reload_saved(pg); settle(pg, 4)
    pn = page_(pg, "Schedule", "Schedule"); settle(pg, 3)
    t = panel(pg).inner_text()
    ok("past the target" in t and "May 28, 2027" in t and "Re-link the" in t and "Re-linking alone still leaves" in t and "Where the time is" in t and "Run the rough-ins of different trades in the same weeks" in t and "Shortening a line on paper does not build it faster" in t,
       "with a target the schedule misses, it says by how much, what re-linking buys, what running the rough-ins together buys, and where the time is")
    panel(pg).locator('[data-testid="stExpander"] summary', has_text="Sequence check:").first.click(); settle(pg, 2)
    ok("Soil rebuild" in panel(pg).inner_text() and "follows the outside of the building, not the inside" in panel(pg).inner_text(), "the Sequence check offers the yard its real predecessor")
    before = max(r["end"] for r in S.standing(S.build_plan("", S.normalize_tasks(tasks)[0], today), today)["rows"])
    panel(pg).get_by_role("button", name="Re-link them").click(); settle(pg, 6)
    t = panel(pg).inner_text()
    ok("re-linked" in t and broken(pg) == 0, "re-linking is applied")
    panel(pg).get_by_role("button", name="Run the 2 rough-ins together").click(); settle(pg, 6)
    t = panel(pg).inner_text()
    ok("now run together" in t and broken(pg) == 0 and "Run the 2 rough-ins together" not in t, "and so is running the rough-ins together, each as its own choice")
    b.close()
print("FAILED" if bad else "ALL PASSED", bad)
