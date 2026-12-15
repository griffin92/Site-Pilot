"""Durations from quantities, where each duration came from, weather by the calendar, the county's
inspection list, and what earlier jobs show. SP_CLASSIC=0."""
from tidy import *
from datetime import date
import re
bad = 0
def ok(cond, text):
    global bad; bad += 0 if cond else 1; print(("ok  " if cond else "!!  ") + text)
quiet()
import sp_schedule as S, sp_schedcheck as C, sp_scheddays as D, sp_binder as B, sp_ai as ai

def sched(lines, start=date(2027, 1, 4)):
    tasks, _ = S.normalize_tasks([{"wbs": i, "task": n, "work_days": d, "predecessors": a} for i, (n, d, a) in enumerate(lines, 1)])
    return tasks, S.schedule_tasks(start, [dict(t) for t in tasks])

JOB = [("Mass Excavation", 3, []), ("Footing Formwork & Rebar", 2, [1]), ("INSPECTION HOLD - County Footing Inspection", 1, [2]), ("Pour Footings", 1, [3]),
       ("Form & Pour Foundation Walls", 4, [4]), ("First Floor Framing & Subfloor", 3, [5]), ("First Floor Wall Framing, Sheathing & Hold-Downs", 3, [6]),
       ("Second Floor Framing & Subfloor (after first floor walls)", 3, [7]), ("Roof Truss Setting", 2, [8]), ("Roof Sheathing", 2, [9]), ("Roof Coverings", 2, [10]),
       ("Exterior Window Installation", 2, [10]), ("Exterior Brick Veneer", 5, [12]), ("Rough Plumbing", 3, [12]), ("Rough Electrical", 3, [14]),
       ("INSPECTION HOLD - County Rough & Framing Inspection", 1, [15]), ("Insulation", 2, [16]), ("INSPECTION HOLD - County Insulation Inspection", 1, [17]),
       ("Gypsum Board Hanging", 3, [18]), ("Drywall Finishing", 3, [19]), ("Tile Installation", 2, [20]), ("Interior Painting", 3, [20]),
       ("Plumbing Trim-Out", 2, [21, 22]), ("INSPECTION HOLD - County Final Building Inspection", 1, [23])]
tasks, rows_ = sched(JOB)
Q = {"floor_sf": 1800, "found_lf": 140, "dig_cy": 240, "roof_sf": 1400, "brick_sf": 1600, "windows": 14, "baths": 3, "kitchens": 1, "tile_sf": 330}
R = D.rates({})
w = {x["wbs"]: x for x in D.from_quantities(rows_, Q, R)}
ok(w[13]["days"] == 10 and "10.0 crew-days at 160 sq ft a day" in w[13]["basis"], f"1,600 sq ft of brick at 160 a day is 10 days, and it says so ({w[13]['days']}, {w[13]['basis']})")
ok(w[6]["days"] == w[8]["days"] == 2 and "shared by 2 lines" in w[6]["basis"] and 7 in w and w[7]["rule"] == "wall_frame", "two floors of framing share the floor area between them; wall framing is its own line, hold-downs and all")
ok(w[14]["days"] == 9 and w[20]["days"] == 6 and w[21]["days"] == 6, f"plumbing by the room, drywall finishing and tile by the area ({w[14]['days']}, {w[20]['days']}, {w[21]['days']})")
ok(not any(n in w for n in (3, 16, 18, 24)) and 23 not in w, "inspections and lines with no quantity behind them are left alone")
ok(D.from_quantities(rows_, {}, R) == [] and 13 not in {x["wbs"] for x in D.from_quantities(rows_, {"floor_sf": 1800}, R)}, "no quantity, no figure: nothing is made up")
ok(D.rates({"sched_rates": {"brick": 200, "nonsense": 5, "tile": -1}})["brick"] == 200 and D.rates({"sched_rates": {"tile": -1}})["tile"] == 55, "a rate can be changed for the job; a bad one is ignored")
done = [dict(t) for t in rows_]; done[12]["state"] = "started"
ok(13 not in {x["wbs"] for x in D.from_quantities(done, Q, R)}, "work already under way is not re-timed")
new = D.apply_days(tasks, {13: 10, 21: 6})
ok(new[12]["work_days"] == 10 and new[12]["basis"] == "quantity" and new[0].get("basis", "") == "" and tasks[12]["work_days"] == 5, "applying them changes the days and marks where they came from")
t2, _ = S.normalize_tasks([dict(new[12], basis="sub"), dict(new[0], basis="rubbish")])
ok(t2[0]["basis"] == "sub" and t2[1]["basis"] == "", "the mark survives a save, and only the three kinds are kept")
ok(D.basis_counts([{"basis": "sub"}, {"basis": "quantity"}, {}, {"basis": "sub", "state": "done"}]) == {"": 1, "sub": 1, "quantity": 1}, "the count is of what is still to do")
ai.generate_json = lambda c, s, **k: {"floor_sf": "1,991", "brick_sf": None, "windows": 22, "roof_sf": "not shown", "made_up": 9}
ok(D.extract_quantities("QUANTITIES READ FROM THE DRAWINGS\n- floor area 1,991 sq ft (A-000)") == {"floor_sf": 1991.0, "windows": 22.0} and D.extract_quantities("PHASE 1") == {}, "quantities the AI read are taken only as numbers, only for the list, and only if it gave them")

# ---- weather by the calendar
cl = C.climate_for("Arlington County, VA")
ok(cl and len(cl["wet"]) == 12 and C.climate_for("Somewhere Else") is None, "the weather table is for the counties it names, and nowhere else")
LONG = [(n, d * 4 if i < 5 or "Brick" in n else d, a) for i, (n, d, a) in enumerate(JOB)]
_, winter = sched(LONG, date(2027, 1, 4))
f = C.check(winter, True, cl)
wx = [x for x in f if "weather days to expect" in x["title"]]
ok(len(wx) == 1 and "carries 0" in wx[0]["title"] and "NOAA 1991-2020 normals" in wx[0]["why"] and "half a lost day" in wx[0]["why"], f"open-air work is counted by the month it falls in, with where the figure comes from: {wx[0]['title'] if wx else None}")
exposed, lost = C.weather_days([t for t in winter if "weather_work" in C.kinds_of(t["task"])], S.holiday_set(2027), cl)
ok(0.14 < lost / exposed < 0.20, f"about one day in six in a Washington winter ({lost:.1f} of {exposed})")
_, padded = sched(LONG[:5] + [("Weather Allowance", 8, [5])] + [(n, d, [a_ + 1 if a_ >= 6 else a_ for a_ in a] if i else [6]) for i, (n, d, a) in enumerate(LONG[5:])], date(2027, 1, 4))
ok(not [x for x in C.check(padded, True, cl) if "weather days to expect" in x["title"]], "a schedule that carries about that many is not told to")
ok(not [x for x in C.check(winter, True) if "weather days to expect" in x["title"]], "and with no table for the place, no figure is given")
ok("allowance" not in C.kinds_of("Temporary Insulated Weather Wall Inside Existing House") and "allowance" in C.kinds_of("Weather Allowance: Winter Earthwork"), "a temporary weather wall is not a weather allowance")

# ---- the county's own list
insp = B.JURISDICTIONS["Arlington County, VA"]["inspections"]
ch = C.county_holds(rows_, insp)
t = [x["title"] for x in ch]
ok(any("foundation walls inspection" in x for x in t) and not any("footing inspection" in x or "insulation inspection" in x or "framing inspection" in x for x in t), f"the county's list is held against the schedule: what has a hold is not reported, what has none is {t}")
ok(all(x["level"] == C.MISSING and x["key"].startswith("county-") and x["why"] for x in ch) and C.county_holds(rows_, None) == [], "each with when the county wants it, and nothing where the county is not known")

# ---- what earlier jobs show
plan = S.build_plan("", [dict(tasks[5], trade="Framing", actual_start="2027-01-18", actual_finish="2027-01-22"), dict(tasks[6], trade="framing", actual_start="2027-01-25", actual_finish="2027-01-28"),
                         dict(tasks[8], trade="Framing", actual_start="2027-02-08", actual_finish="2027-02-10"), dict(tasks[13], trade="Plumbing", actual_start="2027-03-01", actual_finish="2027-03-03"),
                         dict(tasks[14], trade="Electrical")], date(2027, 1, 4))
h = D.history_from([plan, None, {}])
ok(h["Framing"]["n"] == 3 and h["Framing"]["planned"] == 8 and h["Framing"]["actual"] == 12 and h["Framing"]["ratio"] == 1.5 and "Electrical" not in h, f"planned against actual, by trade, from lines with both dates {h}")
ok("Framing: actual durations have run 1.50 times" in D.history_text(h) and "Plumbing" not in D.history_text(h) and D.history_text({}) == "", "told to the AI only where there are enough tasks and a real difference")

# ---- on the page
csv = "ID,Task Name,Duration,Predecessors,Trade\n" + "".join(f'{i},"{n}",{d},"{", ".join(map(str, a))}",\n' for i, (n, d, a) in enumerate(LONG, 1))
open("/tmp/t89.csv", "w").write(csv)
with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(viewport={"width": 1600, "height": 1300}); pg = ctx.new_page()
    open_project(pg, name="Hartley Addition"); settle(pg, 4)
    pr = rows("projects")[0]
    put("projects", {pr["id"]: dict(pr, sched_qty={"brick_sf": 1600, "floor_sf": 1800}, binder={"jurisdiction": "Arlington County, VA"})})
    reload_saved(pg)
    pn = page_(pg, "Schedule", "Schedule")
    pn.get_by_text("Import a schedule", exact=False).first.click(); time.sleep(.8)
    pn.locator('input[type=file]').last.set_input_files("/tmp/t89.csv"); settle(pg, 4)
    pn.get_by_role("button", name="Use this schedule").click(); settle(pg, 5)
    pn = panel(pg).locator('[role="tabpanel"]:visible').first
    txt = pn.inner_text()
    ok("0 confirmed by a sub, 0 worked out from quantities, 24 estimates" in txt.replace("**", "") and broken(pg) == 0, "the page counts where the durations came from")
    pn.get_by_text("Sequence check:", exact=False).first.click(); settle(pg, 1.5)
    box = pn.locator('[data-testid="stExpander"]').filter(has_text="Sequence check:").first.inner_text()
    ok("The county's list has a foundation walls inspection" in box and "weather days to expect" in box, "the sequence check brings in the county's list and the weather for a job whose county is set")
    pn.get_by_text("Durations from quantities", exact=True).click(); settle(pg, 2)
    qb = pn.locator('[data-testid="stExpander"]').filter(has_text="Durations from quantities").first
    qt = qb.inner_text()
    ok("lines are covered by a quantity" in qt and "would change" in qt and "the finish" in qt and broken(pg) == 0, "quantities kept with the job are worked out into days, with what using them does to the finish")
    f0 = S.standing(S.read_plan([r for r in rows("artifacts") if r.get("kind") == "timeline"][-1]["payload"]), date.today())["finish"]
    qb.get_by_role("button", name=re.compile(r"Use these \d+ durations")).click(); settle(pg, 5)
    plan1 = [r for r in rows("artifacts") if r.get("kind") == "timeline"][-1]["payload"]
    by = {t["task"]: t for t in plan1["tasks"]}
    ok(by["Exterior Brick Veneer"]["work_days"] == 10 and by["Exterior Brick Veneer"]["basis"] == "quantity" and by["Rough Plumbing"]["work_days"] == 3 and by["Rough Plumbing"].get("basis", "") == "",
       "one press sets them, marks them as from quantities, and leaves lines with no quantity alone")
    pn = panel(pg).locator('[role="tabpanel"]:visible').first
    ok("durations set from quantities" in pn.inner_text() and "worked out from quantities" in pn.inner_text() and "0 worked out" not in pn.inner_text() and broken(pg) == 0, "and the count on the page follows")
    b.close()
print("FAILED" if bad else "ALL PASSED", bad)
