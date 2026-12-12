"""House jobs: the phase playbook, the existing-conditions record and discovery log, and order-by dates. SP_CLASSIC=0."""
from tidy import *
from datetime import date, timedelta
bad = 0
def ok(cond, text):
    global bad; bad += 0 if cond else 1; print(("ok  " if cond else "!!  ") + text)
quiet()
import sp_playbook as pb, sp_conditions as cd, sp_selections as sel, sp_jobtype as jt, sp_schedule as sch
RES = {"id": "p", "job_type": "residential"}

# ---- the playbook's content hangs together
keys = [p[0] for p in pb.PHASES]
ok(len(keys) == 16 and len(set(keys)) == 16, f"sixteen phases, each with its own key ({len(keys)})")
every = [c for p in pb.PHASES for c in pb.checks(p)]
ok(len({c[0] for c in every}) == len(every) and len(every) > 180, f"every check has an id of its own ({len(every)} checks)")
ok(all(p[3].get("before") and p[3].get("cover") and p[3].get("inspect") and p[4] for p in pb.PHASES), "every phase has all four parts")
ok(all(len(t) <= 135 for _, _, t in every), f"no check runs past a line and a half ({max(len(t) for _, _, t in every)})")
# every line of the usual house schedule belongs to exactly one phase
tasks = sch.normalize_tasks(jt.schedule_tasks(RES))[0]
owner = {t["task"]: [p[0] for p in pb.PHASES if any(w in t["task"].lower() for w in p[2])] for t in tasks}
ok(all(len(v) == 1 for v in owner.values()), f"every line of the house schedule belongs to exactly one phase ({[k for k, v in owner.items() if len(v) != 1]})")
T = date(2027, 1, 4)                                   # a Monday
plan = sch.build_plan("", tasks, T)
when = pb.timing(plan, T)
ok(set(when) == set(keys) and when["precon"][2] == "active" and when["precon"][0] == T and when["closeout"][2] == "ahead"
   and when["framing"][0] > when["foundation"][0] > when["footings"][0], "each phase takes its dates from its lines of the schedule")
nxt = [x[0][0] for x in pb.up_next("p", T, plan)]
ok(nxt[0] == "precon" and "footings" in nxt and "framing" not in nxt, f"what is under way or starts within ten days is up next ({nxt})")
ok(pb.timing(None, T) == {} and pb.timing({"tasks": []}, T) == {}, "with no schedule there is no timing, and nothing breaks")

# ---- order-by dates
ok(sel.order_date(date(2027, 3, 15), 8) == date(2027, 1, 11) and sel.order_date(date(2027, 3, 15), 0) == date(2027, 3, 8)
   and sel.order_date(None, 8) is None and sel.order_date(date(2027, 3, 15), "") is None, "order by = the day it is needed, less the lead, less a week in hand")
starts = {"Cabinets and vanities": date(2027, 4, 5)}
cab = {"item": "Cabinets", "status": "Needed", "need": "", "lead_weeks": 10, "for_task": "Cabinets and vanities"}
by = sel.order_by(cab, starts)                         # Apr 5 less 70 less 7 = Jan 18
ok(by == date(2027, 1, 18), f"cabinets ten weeks out, needed Apr 5, are ordered by Jan 18 ({by})")
ok(sel.standing(cab, date(2026, 12, 1), starts) == ("Not chosen; order by Jan 18", ""), "well ahead, it just says when")
ok(sel.standing(cab, date(2027, 1, 12), starts) == ("Not chosen — order by Mon Jan 18 to make Cabinets and vanities", "watch"), "inside ten days it is one to watch")
s = sel.standing(cab, date(2027, 1, 21), starts)
ok(s[1] == "act" and "had to be ordered by Jan 18 to make Cabinets and vanities (3 days ago)" in s[0], f"past it, it is red and says what it is holding up ({s[0]})")
s = sel.standing(dict(cab, status="Selected"), date(2027, 1, 21), starts)
ok(s[1] == "act" and s[0].startswith("Chosen, not ordered — had to be ordered by Jan 18"), "chosen but not ordered is just as late")
ok(sel.standing(dict(cab, status="Ordered"), date(2027, 1, 21), starts) == ("Ordered", "ok"), "once ordered it is green")
ok(sel.standing(dict(cab, need="2027-01-05"), date(2026, 12, 30), starts)[0].startswith("Not chosen — needed by Tue Jan 5"), "an earlier decide-by date still rules")
ok(sel.standing(dict(cab, for_task="A line not on the schedule"), date(2027, 1, 21), starts) == ("Not chosen; no date set for when it's needed", ""),
   "tied to a line that isn't on the schedule, it claims nothing")
moved = {"Cabinets and vanities": date(2027, 4, 19)}
ok(sel.order_by(cab, moved) == date(2027, 2, 1), "when the schedule moves two weeks, so does the order date")
ok(all(t in {x["task"] for x in tasks} for _, t in sel.TYPICAL.values()) and set(sel.TYPICAL) == {n for _, n in sel.USUAL},
   "every usual selection has a typical lead time and a real line of the house schedule")

# ---- discoveries
D = date(2027, 2, 10)
d = {"n": 1, "found": "2027-02-10", "what": "Rotted sill", "where": "Kitchen", "status": "Open", "told_how": "Not told yet", "told_on": "", "stopped": False}
ok(cd.standing(d, D) == ("Tell the owner today, before any work on it", "watch") and cd.standing(dict(d, stopped=True), D)[1] == "act", "a new discovery says to tell the owner today; red if work has stopped")
ok(cd.standing(d, D + timedelta(days=3)) == ("Owner not told, 3 days on", "act"), "left untold, it turns red and counts the days")
t = dict(d, told_how="In person", told_on="2027-02-10", status="Owner told")
ok(cd.standing(t, D + timedelta(days=1)) == ("Owner told; needs a price and a decision", "") and cd.standing(t, D + timedelta(days=5))[1] == "watch", "told, it waits on a price")
ok(cd.standing(dict(t, status="Priced"), D)[0].startswith("Priced") and cd.standing(dict(t, status="Resolved"), D) == ("Resolved", ""), "then on the owner, then it is closed")
txt = pdf_text(cd.notice_pdf({"id": "p", "name": "Hartley Addition", "client": "The Hartleys"}, dict(t, kind="Rot or water damage", change_n=4), [], "Builder Co"))
ok(all(w in txt for w in ("NOTICE OF CONCEALED CONDITION", "Rotted sill", "The Hartleys", "not part of the contract", "change 4", "In person".lower(), "Received by owner")), "the notice to the owner prints what, where, that it is extra, and when they were told")
txt = pdf_text(cd.survey_pdf({"id": "p", "name": "Hartley Addition", "client": "The Hartleys"}, [{"n": 1, "area": "Kitchen", "state": "Worn", "note": "Crack in ceiling at window."}], lambda r: [], "Builder Co"))
ok(all(w in txt for w in ("EXISTING CONDITIONS", "KITCHEN", "Condition: Worn", "Crack in ceiling", "Owner, and date", "Builder, and date")), "the before-work record prints each area with a place for both to sign")

with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1600, "height": 1050})
    open_project(pg, name="Hartley Addition"); settle(pg, 4)
    pid = rows("projects")[0]["id"]; today = date.today()
    ok("Playbook" not in [t.inner_text().strip() for t in page_(pg, "Field", "Notes").page.locator(f'{MAIN} [role="tab"]:visible').all()], "a commercial job has no Playbook page")
    put("projects", {pid: dict(rows("projects")[0], job_type="residential")})
    reload_saved(pg)

    # ---- the playbook, before there is a schedule
    pbp = page_(pg, "Field", "Playbook")
    ok(broken(pg) == 0 and pbp.get_by_text("Costly if missed").count() == 1 and pbp.get_by_text("Before it starts").count() >= 1, "a house job has the Playbook, with a phase open")
    first = pb.PHASES[0][3]["before"][0]
    pbp.get_by_text(first, exact=True).click(); settle(pg, 3)
    rec = next(r for r in rows("playbook") if r["phase"] == "precon")
    ok(rec["done"] == [pb.item_id(first)], "ticking a check saves it")
    pbp = panel(pg).locator('[role="tabpanel"]:visible').first
    pbp.get_by_placeholder("Something this builder or this county always wants").fill("Call Mrs. Hartley before 8am deliveries")
    pbp.get_by_role("button", name="Add", exact=True).click(); settle(pg, 3)
    rec = next(r for r in rows("playbook") if r["phase"] == "precon")
    ok(len(rec["extra"]) == 1 and rec["extra"][0]["text"].startswith("Call Mrs. Hartley"), "a check of your own is added to the phase")
    ok(panel(pg).get_by_text("Call Mrs. Hartley before 8am deliveries").count() == 1, "and shows with the rest")
    with pg.expect_download() as dl: panel(pg).get_by_role("button", name="Print this phase (PDF)").click()
    dl.value.save_as("/tmp/t77.pdf")
    import subprocess
    txt = subprocess.run(["pdftotext", "-layout", "/tmp/t77.pdf", "-"], capture_output=True, text=True).stdout
    ok("[x]" in txt and "Call Mrs. Hartley" in txt and "COSTLY IF MISSED" in txt and "Not the building code" in txt, "the phase prints with what is ticked, your own check, and the caution")

    # ---- with a schedule, the phases coming up show here and on Today
    s = page_(pg, "Schedule", "Schedule")
    s.get_by_role("button", name="Start from a typical addition schedule").click(); settle(pg, 6)
    pbp = page_(pg, "Field", "Playbook")
    ok(pbp.get_by_text("Up next on the schedule").count() == 1 and pbp.get_by_text("Before breaking ground", exact=True).count() >= 1, "with a schedule the phases coming up are at the top")
    group(pg, "Today")
    ok(pg.get_by_text("checks before", exact=False).count() >= 1, "and Today says which checks are still open")

    # ---- order-by on the selections page
    sp = page_(pg, "Office", "Selections")
    sp.get_by_role("button", name="Add the usual selections for a house addition or remodel").click(); settle(pg, 6)
    sp = panel(pg).locator('[role="tabpanel"]:visible').first
    sp.get_by_role("button", name="Fill in typical lead times for 20 selections").click(); settle(pg, 6)
    picks = {i["item"]: i for i in rows("selections")}
    c = picks["Cabinets: line, door style, finish"]
    ok(c.get("lead_weeks") == 10 and c.get("for_task") == "Cabinets and vanities" and all(i.get("for_task") for i in picks.values()), "typical lead times and the schedule line each is needed for are filled in")
    group(pg, "Today"); settle(pg, 2)
    ok(pg.get_by_text("order by", exact=False).count() + pg.get_by_text("had to be ordered by", exact=False).count() >= 1, "Today shows what has to be ordered and by when")

    # ---- conditions: the record before work
    cp = page_(pg, "Field", "Conditions")
    cp.get_by_role("button", name="Start from the usual rooms and areas").click(); settle(pg, 6)
    ok(len(rows("condition_survey")) == len(cd.ROOMS), f"the before-work record starts from the usual {len(cd.ROOMS)} areas")
    cp = panel(pg).locator('[role="tabpanel"]:visible').first
    ok(cp.get_by_text("no photograph", exact=False).count() == 1, "and says which have no photograph yet")
    form = cp.locator('[data-testid="stForm"]').filter(has_text="What is already there").last
    form.get_by_role("textbox", name="What is already there").fill("Chip in driveway apron, left side.")
    form.locator('input[type="file"]').set_input_files(f"{S}/photo1.jpg") if os.path.exists(f"{S}/photo1.jpg") else None
    form.get_by_role("button", name="Save", exact=True).click(); settle(pg, 4)
    r1 = sorted(rows("condition_survey"), key=lambda r: r["n"])[0]
    ok(r1["note"].startswith("Chip in driveway"), "an area's notes save")

    # ---- a discovery
    cp = panel(pg).locator('[role="tabpanel"]:visible').first
    cp.get_by_text("Discoveries", exact=True).click(); settle(pg, 2.5)
    cp = panel(pg).locator('[role="tabpanel"]:visible').first
    cp.get_by_role("textbox", name="Where").fill("North kitchen wall")
    cp.get_by_role("textbox", name="What was found").fill("Sill plate rotted through under the old window.")
    cp.get_by_role("button", name="Log it").click(); settle(pg, 4)
    ds = rows("discoveries")
    ok(len(ds) == 1 and ds[0]["status"] == "Open" and ds[0]["told_how"] == "Not told yet", "a discovery is logged as open, owner not yet told")
    ok(pg.get_by_text("The owner has not been told yet").count() >= 1, "and the page says to tell them today")
    cp = panel(pg).locator('[role="tabpanel"]:visible').first
    cp.get_by_role("button", name="Make this a change").click(); settle(pg, 4)
    ch = rows("changes")
    ok(len(ch) == 1 and ch[0]["origin"] == "Field condition" and ch[0]["ref"] == "Discovery 1" and rows("discoveries")[0]["change_n"] == ch[0]["n"], "it becomes a line in the change log, each pointing at the other")
    group(pg, "Today"); settle(pg, 2)
    ok(pg.get_by_text("Sill plate rotted through", exact=False).count() >= 1, "and it is on Today until the owner is told")
    ok(broken(pg) == 0, "nothing faulted")
    b.close()
print("ALL OK" if not bad else f"FAILED {bad}", bad)
