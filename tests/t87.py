"""Adding one line to a schedule where it belongs. SP_CLASSIC=0."""
from tidy import *
from datetime import date
bad = 0
def ok(cond, text):
    global bad; bad += 0 if cond else 1; print(("ok  " if cond else "!!  ") + text)
quiet()
import sp_schedule as S
raw = [{"wbs": i, "task": n, "work_days": d, "predecessors": a, "trade": "T" + str(i)} for i, (n, d, a) in enumerate(
    [("Site setup", 2, []), ("Demolition", 3, [1]), ("Excavation", 4, [2]), ("Water service", 2, [2]), ("Footings", 3, [3, 4])], 1)]
tasks, _ = S.normalize_tasks(raw); ids = {t["task"]: t["id"] for t in tasks}
out, n = S.insert_task(tasks, {"task": "Temporary fence", "work_days": 2, "trade": "Fencing"}, follows=[2], then=[3])
ok(n == 3 and [(t["wbs"], t["task"], t["predecessors"]) for t in out] == [(1, "Site setup", []), (2, "Demolition", [1]), (3, "Temporary fence", [2]), (4, "Excavation", [3]), (5, "Water service", [2]), (6, "Footings", [4, 5])],
   "a line put between two others is listed there, the later lines renumbered and every link following its line")
ok(all(t["id"] == ids[t["task"]] and t["trade"] == "T" + str(i) for i, t in zip((1, 2, 3, 4, 5), [x for x in out if x["task"] != "Temporary fence"])) and out[2]["trade"] == "Fencing" and out[2]["id"],
   "nothing else about the other lines changes, and the new one gets its own lasting id")
out2, n2 = S.insert_task(tasks, {"task": "Mailbox", "work_days": 1}, follows=[], then=[])
ok(n2 == 6 and out2[-1]["predecessors"] == [] and [t["predecessors"] for t in out2[:5]] == [t["predecessors"] for t in tasks], "a line that follows nothing goes at the end and holds nothing up")
out3, _ = S.insert_task(tasks, {"task": "X", "work_days": 1}, follows=[2], then=[2, 99, 5])
ok(out3[5]["predecessors"] == [4, 5, 3] and out3[1]["predecessors"] == [1], "a line cannot wait for itself, and a number that isn't there is ignored")
loop, _ = S.insert_task(tasks, {"task": "X", "work_days": 1}, follows=[5], then=[1])
ok(S.standing(S.build_plan("", loop, date(2027, 3, 1)), date(2027, 3, 1))["cycles"] >= 1, "waiting on something that waits on it is a loop, and is counted as one")

open("/tmp/t87.csv", "w").write("ID,Task Name,Duration,Start,Finish,Predecessors\n1,Site setup,2,03/01/2027,03/02/2027,\n2,Demolition,3,03/03/2027,03/05/2027,1\n"
                                "3,Excavation,4,03/08/2027,03/11/2027,2\n4,Water service,2,03/08/2027,03/09/2027,2\n5,Footings,3,03/12/2027,03/16/2027,\"3, 4\"\n")
def choose(pg, box, text):
    box.locator("input").first.click(); time.sleep(.4); pg.keyboard.type(text.split(" · ")[-1], delay=20); time.sleep(.6)
    pg.keyboard.press("Enter"); time.sleep(.6); pg.keyboard.press("Escape"); time.sleep(.3)
with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(viewport={"width": 1500, "height": 1100}); pg = ctx.new_page()
    open_project(pg, name="Hartley Addition"); settle(pg, 4)
    pn = page_(pg, "Schedule", "Schedule")
    pn.get_by_text("Import a schedule", exact=False).first.click(); time.sleep(.8)
    pn.locator('input[type=file]').last.set_input_files("/tmp/t87.csv"); settle(pg, 4)
    pn.get_by_role("button", name="Use this schedule").click(); settle(pg, 5)
    pn = panel(pg).locator('[role="tabpanel"]:visible').first
    pn.get_by_text("Add a line", exact=True).click(); settle(pg, 1.5)
    ok(pn.get_by_text("Name the task to see where it lands.").count() == 1 and pn.get_by_role("button", name="Add the line").count() == 0, "nothing can be added until the line has a name")
    pn.get_by_role("textbox", name="Task", exact=True).fill("Temporary fence and play yard"); pg.keyboard.press("Tab"); settle(pg, 2)
    pn.get_by_label("Working days", exact=True).first.fill("2"); pg.keyboard.press("Tab"); settle(pg, 2)
    ms = pn.locator('[data-testid="stMultiSelect"]')
    choose(pg, ms.nth(0), "2 · Demolition"); settle(pg, 2.5)
    txt = lambda: pn.locator('[data-testid="stExpander"]').filter(has_text="Add a line").first.inner_text()
    ok("Following line 2 today: 3 Excavation, 4 Water service." in txt() and "Line 3: Mon Mar 8 to Tue Mar 9. The finish does not move." in txt(),
       "it shows what follows that line today, and where the new line lands, before anything is saved")
    choose(pg, pn.locator('[data-testid="stMultiSelect"]').nth(1), "3 · Excavation"); settle(pg, 2.5)
    ok("The finish moves from Mar 16, 2027 to Mar 18, 2027, 2 working days later." in txt(), "putting it ahead of the excavation shows the finish moving by its two days")
    pn.get_by_role("textbox", name="Trade").fill("Fencing"); pg.keyboard.press("Tab"); settle(pg, 1.5)
    pn.get_by_role("button", name="Add the line").click(); settle(pg, 5)
    plan = S.read_plan(db_latest := [r for r in rows("artifacts") if r.get("kind") == "timeline"][-1]["payload"]) if rows("artifacts") else None
    t = plan["tasks"]
    ok([(x["wbs"], x["task"], x["predecessors"]) for x in t] == [(1, "Site setup", []), (2, "Demolition", [1]), (3, "Temporary fence and play yard", [2]), (4, "Excavation", [3]), (5, "Water service", [2]), (6, "Footings", [4, 5])] and t[2]["trade"] == "Fencing" and t[2]["work_days"] == 2,
       "saved: listed third, the excavation now waits for it, the water service does not")
    pn = panel(pg).locator('[role="tabpanel"]:visible').first
    ok("Line 3 added: Temporary fence and play yard" in pn.inner_text() and "Mar 18, 2027" in pn.inner_text() and broken(pg) == 0, "the page says so and shows the new finish")
    kept = [r for r in rows("artifacts") if r.get("kind") == "timeline"]
    ok(len(kept) == 2 and any("added line 3" in str(r.get("label")) for r in kept), "and the schedule as it was is kept as an earlier version")
    b.close()
print("FAILED" if bad else "ALL PASSED", bad)
