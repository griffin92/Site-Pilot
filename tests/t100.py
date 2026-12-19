"""Pacing a schedule the way a builder lays one out: links that are not physical come out, trades that can share the
house start two days apart, the outside, the inside and the yard run side by side, and a duration far past the usual
comes back to it. No AI. SP_CLASSIC=0."""
from tidy import *
from datetime import date
bad = 0
def ok(cond, text):
    global bad; bad += 0 if cond else 1; print(("ok  " if cond else "!!  ") + text)
quiet()
import sp_schedule as S, sp_schedcheck as C, sp_schedpace as P
N = [("Survey and stake out", 2, ""), ("Order windows and trusses", 1, "1"), ("Silt fence and tree protection", 3, "1"),            # 1-3
     ("Excavate for footings", 4, "3"), ("Footing inspection hold", 1, "4"), ("Pour footings", 2, "5"), ("Foundation walls", 6, "6"),   # 4-7
     ("Backfill foundation", 2, "7"), ("Frame floors and walls", 12, "7"), ("Roof trusses and sheathing", 6, "9"),                # 8-10
     ("Roofing shingles", 4, "10"), ("Install windows and exterior doors", 4, "10"),                                             # 11, 12: dried in
     ("Siding and exterior trim", 9, "12"), ("Brick veneer", 12, "12"), ("Gutters and downspouts", 2, "13"),                      # 13-15
     ("Stormwater dry wells", 6, "8"), ("Interior partition framing", 6, "11, 12"),                                              # 16, 17
     ("HVAC rough-in", 6, "17"), ("Plumbing rough-in", 6, "18"), ("Electrical rough-in", 7, "19"),                                # 18-20
     ("Rough and framing inspection hold", 2, "18, 19, 20"), ("Insulation", 3, "21"), ("Insulation inspection hold", 1, "22"),    # 21-23
     ("Drywall hang, tape and finish", 11, "23"), ("Prime walls and ceilings", 3, "24"),                                          # 24, 25
     ("Wet-area waterproofing and flood test", 3, "25"), ("Kitchen cabinets", 5, "25"), ("Countertops", 8, "27"),                 # 26-28
     ("Bathroom tile", 7, "26, 28"), ("Hardwood flooring", 6, "25, 28"), ("Interior trim and doors", 7, "29, 30"),               # 29-31
     ("Interior paint", 5, "31"), ("Plumbing trim-out", 4, "28, 29"), ("Electrical trim-out", 4, "32"),                           # 32-34
     ("Garage doors", 2, "13, 32, 34"), ("Shower doors and mirrors", 3, "29, 33"),                                               # 35, 36
     ("Driveway and flatwork", 5, "24, 35"), ("Final site grading and topsoil", 4, "36"), ("Permanent seeding", 2, "38"),         # 37-39
     ("Final trade inspections", 2, "33, 34, 35, 36"), ("Stormwater as-built certification", 2, "39, 40"),                        # 40, 41
     ("Remove erosion controls and tree protection", 1, "39, 41"), ("Final building inspection and certificate of occupancy", 1, "40, 41, 42"),
     ("Final cleaning", 2, "43"), ("Punch list", 22, "44")]                                                                       # 44, 45
tasks, _ = S.normalize_tasks([{"wbs": i, "task": n, "work_days": d, "predecessors": a} for i, (n, d, a) in enumerate(N, 1)])
start = date(2027, 1, 4)
cls = {t["wbs"]: P.classify(t["task"]) for t in tasks}
ok(cls[25] == "prime" and cls[13] == "siding" and cls[17] == "int_framing" and cls[26] == "wet_proof" and cls[41] == "swm_final"
   and cls[42] == "controls_off" and cls[2] == "long_lead" and cls[39] == "seeding" and cls[21] == "rough_insp",
   "a line is classed by its name: prime before drywall, siding before framing, an order is only an order")
ok(P.classify("Dampproofing, waterproofing and perimeter drain tile") == "waterproof" and P.classify("Mechanical / HVAC Rough-In") == "rough"
   and P.classify("Brick veneer cure period hold") == "masonry_cure", "foundation waterproofing is not a utility because 'perimeter' has 'meter' in it")
new, rep = P.pace(tasks, start)
by = {t["wbs"]: t for t in new}
was = S.standing(S.build_plan("", tasks, start), start); now = S.standing(S.build_plan("", new, start), start)
weeks = lambda f: (f["finish"] - start).days / 7
ok(rep["saved"] >= 40 and weeks(was) > 29 and weeks(now) < 22, f"a chained {weeks(was):.0f}-week draft comes out at {weeks(now):.0f} weeks, {rep['saved']} working days sooner")
ok(S.after_text(by[19]) == "18SS+2" and S.after_text(by[20]) == "19SS+2", "plumbing starts 2 days after mechanical starts, electrical 2 days after plumbing")
ok(by[29]["predecessors"] == [26] and 28 not in by[30]["predecessors"] and 29 not in by[31]["predecessors"], "tile waits for the waterproofing, not the countertops; flooring and trim do not wait for the tile or the tops")
ok(S.after_text(by[26]).startswith("24SS+") and 25 not in by[26]["predecessors"], "wet-area waterproofing starts once the board is hung, partway through the drywall line")
ok(by[35]["predecessors"] == [13], "garage doors follow the siding, not the paint and the electrician")
ok(set(by[38]["predecessors"]) == {14, 15, 16}, "the yard follows the outside of the building (brick, gutters, dry wells), not the shower doors")
ok(set(by[42]["predecessors"]) >= {37} and 40 not in by[41]["predecessors"], "erosion controls wait for the driveway; the stormwater sign-off does not wait for the trades' finals")
ok(by[2]["predecessors"] == [] and by[45]["work_days"] == 7 and any("22 working days brought to 7" in c["what"] for c in rep["changes"]),
   "ordering starts on the first day, and a 22-day punch list is brought to the usual")
ok(not [f for f in C.check(now["rows"], True) if f["level"] == "fix"], "the sequence check finds no wrong order in the result")
r = {t["wbs"]: t for t in now["rows"]}
ok(r[14]["start"] <= r[20]["end"] and r[16]["start"] < r[11]["start"], "brick runs beside the rough-ins, and the dry wells beside the framing")
again, rep2 = P.pace(new, start)
ok(not rep2["changes"], "pacing a paced schedule changes nothing")
sub = [dict(t) for t in tasks]; sub[44]["basis"] = "sub"; sub[18]["actual_start"] = "2027-04-20"
n3, rep3 = P.pace(sub, start); b3 = {t["wbs"]: t for t in n3}
ok(b3[45]["work_days"] == 22 and S.after_text(b3[19]) == "18", "a sub's duration and a line already started are left as they are")
ok("6 to 7 months" in P.PACE_FOR_AI and "2 working days after mechanical STARTS" in P.PACE_FOR_AI and P.PACE_FOR_AI in (lambda: __import__("inspect").getsource(S.generate_timeline) and P.PACE_FOR_AI)(),
   "the same pace is given to the AI in words when it drafts")
ok(len(P.pace(tasks[:5], start)[1]["changes"]) == 0, "a list too short to be a schedule is left alone")

rows_ = was["rows"]
open("/tmp/t100.csv", "w").write("ID,Task Name,Duration,Start,Finish,Predecessors\n" + "\n".join(
    f'{t["wbs"]},"{t["task"]}",{t["work_days"]},{r["start"]:%m/%d/%Y},{r["end"]:%m/%d/%Y},"{";".join(map(str, t["predecessors"]))}"' for t, r in zip(tasks, rows_)) + "\n")
with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(viewport={"width": 1500, "height": 1200}); pg = ctx.new_page()
    open_project(pg, name="Hartley Addition"); settle(pg, 4)
    pn = page_(pg, "Schedule", "Schedule")
    pn.get_by_text("Import a schedule", exact=False).first.click(); time.sleep(.8)
    pn.locator('input[type=file]').last.set_input_files("/tmp/t100.csv"); settle(pg, 4)
    pn.get_by_role("button", name="Use this schedule").click(); settle(pg, 6)
    t = panel(pg).inner_text()
    ok("Laid out the way a builder runs it" in t and "sooner" in t and "weeks down to" in t and "long duration" in t, "the Schedule page offers to pace it and says what that buys")
    panel(pg).locator('[data-testid="stExpander"] summary', has_text="What pacing would change").first.click(); settle(pg, 2)
    ok("starts 2 working days after" in panel(pg).inner_text() and "no longer waits for" in panel(pg).inner_text(), "every change is listed before anything is done")
    panel(pg).get_by_role("button", name="Pace it").click(); settle(pg, 7)
    t = panel(pg).inner_text()
    ok("Paced:" in t and "Laid out the way a builder runs it" not in t and "changes just made" in t and broken(pg) == 0, "pacing is applied, the offer goes away and the changes stay listed")
    b.close()
print("FAILED" if bad else "ALL PASSED", bad)
