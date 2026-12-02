"""The schedule's date maths and the importer, with no browser: plan, actual dates, the update date, baseline, files in."""
from drive import *
import os, subprocess, warnings, logging
warnings.filterwarnings("ignore"); logging.disable(logging.WARNING)
sys.path.insert(0, ROOT)
import openpyxl
from datetime import date, timedelta
import sp_schedule as sc, sp_schedule_import as imp
ok = lambda name, cond, extra="": print(("ok  " if cond else "!!  ") + name, extra if not cond else "")
D = date.fromisoformat
dates = lambda rows: [(f'{t["start"]:%m/%d}', f'{t["end"]:%m/%d}') for t in rows]

raw = [{"wbs": 1, "task": "Demo", "work_days": 3, "predecessors": []},
       {"wbs": 2, "task": "Framing", "work_days": 5, "predecessors": [1]},
       {"wbs": 3, "task": "Rough-in", "work_days": 4, "predecessors": "2"},
       {"wbs": 4, "task": "Hood delivery", "work_days": 1, "predecessors": [], "not_before": "2026-12-21"},
       {"wbs": 5, "task": "Drywall", "work_days": "5 days", "predecessors": [3, 4, 99]}]
tasks, notes = sc.normalize_tasks(raw)
ok("a link to a task that isn't there is dropped and said", len(notes) == 1 and tasks[4]["predecessors"] == [3, 4], notes)
ok("every task gets a lasting id", len({t["id"] for t in tasks}) == 5 and all(t["id"] for t in tasks))
plan = sc.build_plan("", tasks, D("2026-12-07"))
rows = sc.scheduled(plan)
ok("plan dates, Christmas skipped", dates(rows) == [("12/07", "12/09"), ("12/10", "12/16"), ("12/17", "12/22"), ("12/21", "12/21"), ("12/23", "12/30")], dates(rows))
ok("with nothing recorded the forecast is the plan", all(t["start"] == t["plan_start"] and t["end"] == t["plan_end"] and t["state"] == "todo" for t in rows))
ok("not-before on a weekend moves to Monday", sc.scheduled(sc.revise(plan, tasks=[dict(tasks[3], not_before="2026-12-19", wbs=1)]))[0]["start"] == D("2026-12-21"))

# a schedule nobody updates does not move by itself
late = sc.standing(plan, D("2027-01-15"))
ok("unattended: dates stand, and the page says what is waiting", late["finish"] == D("2026-12-30") and len(late["to_start"]) == 5 and late["moved"] is None)

plan = sc.take_baseline(plan, D("2026-12-07"))
t2 = [dict(t) for t in plan["tasks"]]; t2[0].update(actual_start="2026-12-07", actual_finish="2026-12-11"); t2[1].update(actual_start="2026-12-14")
p2 = sc.revise(plan, tasks=t2, status_date="2026-12-14")
rows = sc.scheduled(p2)
ok("a late finish pushes what follows it", dates(rows) == [("12/07", "12/11"), ("12/14", "12/18"), ("12/21", "12/24"), ("12/21", "12/21"), ("12/28", "01/04")], dates(rows))
ok("states", [t["state"] for t in rows] == ["done", "started", "todo", "todo", "todo"])
ok("the plan's own dates are kept beside the forecast", rows[1]["plan_start"] == D("2026-12-10") and rows[1]["base_end"] == D("2026-12-16"))
s = sc.standing(p2, D("2026-12-16"))
ok("finish moved 2 working days past the baseline (New Year's Day skipped)", s["moved"] == 2 and s["base_finish"] == D("2026-12-30"), s["moved"])
s = sc.standing(p2, D("2026-12-23"))
ok("a week on with no update: framing is past its finish, two are past their start", [t["task"] for t in s["to_finish"]] == ["Framing"] and [t["task"] for t in s["to_start"]] == ["Rough-in", "Hood delivery"])
t3 = [dict(t) for t in t2]; t3[1]["remaining"] = 2
p3 = sc.revise(p2, tasks=t3, status_date="2026-12-23")
rows = sc.scheduled(p3)
ok("days left counts from the update date; unstarted work can't start before it", dates(rows) == [("12/07", "12/11"), ("12/14", "12/24"), ("12/28", "12/31"), ("12/23", "12/23"), ("01/04", "01/08")], dates(rows))
ok("done share: all, days left against days, none", [sc.done_share(t, D("2026-12-23")) for t in rows[:3]] == [1.0, 0.6, 0.0], [sc.done_share(t, D("2026-12-23")) for t in rows[:3]])
sat = [dict(t) for t in t3]; sat[1].update(actual_finish="2026-12-26", remaining=None)
ok("an actual date on a Saturday is kept as it is", sc.scheduled(sc.revise(p3, tasks=sat))[1]["end"] == D("2026-12-26") and sc.scheduled(sc.revise(p3, tasks=sat))[2]["start"] == D("2026-12-28"))
bad, n2 = sc.normalize_tasks([dict(t3[0], actual_start="2026-12-11", actual_finish="2026-12-07")])
ok("an actual finish before the actual start is left out and said", bad[0]["actual_finish"] == "" and len(n2) == 1)

# rows deleted and added: numbers change, ids and the baseline stay with their tasks
edited = [dict(t) for t in p3["tasks"] if t["wbs"] != 4] + [{"task": "Final clean", "work_days": 2, "predecessors": "5"}]
new, n3 = sc.normalize_tasks(edited)
ok("renumbered 1..5, links follow, the dropped link is said", [t["wbs"] for t in new] == [1, 2, 3, 4, 5] and new[3]["predecessors"] == [3] and new[4]["predecessors"] == [4] and len(n3) == 1, (new[3]["predecessors"], new[4]["predecessors"], n3))
ok("ids kept through the renumbering", [t["id"] for t in new[:4]] == [t["id"] for t in p3["tasks"] if t["wbs"] != 4] and new[4]["id"] not in {t["id"] for t in p3["tasks"]})
rows = sc.scheduled(sc.revise(p3, tasks=new))
ok("the baseline follows the task, not its number", rows[3]["task"] == "Drywall" and rows[3]["base_end"] == D("2026-12-30") and "base_end" not in rows[4])
loop, _ = sc.normalize_tasks([{"wbs": 1, "task": "A", "work_days": 2, "predecessors": [2]}, {"wbs": 2, "task": "B", "work_days": 2, "predecessors": [1]}])
ok("a loop is flagged and still scheduled", sum(1 for t in sc.scheduled(sc.build_plan("", loop, D("2026-12-07"))) if t.get("_cycle")) == 1)
old = sc.read_plan({"text": "x", "tasks": [{"wbs": 1, "task": "A", "work_days": 2, "predecessors": []}], "start": "2026-12-07"})
ok("a schedule saved before this update still reads, with steady ids", old["tasks"][0]["id"] == "t1" and sc.scheduled(old)[0]["state"] == "todo" and not sc.kept_by_hand(old))
ok("kept by hand: an updated or imported schedule", sc.kept_by_hand(p2) and sc.kept_by_hand(sc.build_plan("", tasks, D("2026-12-07"), source="import: a.xlsx")))
w = sc.window_tasks(p3, D("2026-12-23"))
ok("look-ahead window: finished work is listed apart, not as overdue", [t["task"] for t in w["finished"]] == ["Demo"] and not w["should_be_complete"] and len(w["active"]) == 4, ([t["task"] for t in w["active"]], [t["task"] for t in w["should_be_complete"]]))

# the workbook: what a spreadsheet works out must equal what the program shows
data, _, n = sc.fill_gantt(D("2026-12-07"), p3["tasks"], project="Test", company="Co", status=D("2026-12-23"))
path = f"{S}/t56_gantt.xlsx"; open(path, "wb").write(data)
out = f"{S}/t56_out"; os.makedirs(out, exist_ok=True)
subprocess.run(["soffice", "--headless", "--convert-to", "xlsx:Calc MS Excel 2007 XML", "--outdir", out, path], capture_output=True, timeout=180)
if os.path.exists(f"{out}/t56_gantt.xlsx"):
    b = openpyxl.load_workbook(f"{out}/t56_gantt.xlsx", data_only=True)["Schedule"]
    got = [(b.cell(r, 4).value.date(), b.cell(r, 5).value.date()) for r in range(7, 12)]
    ok("workbook recalculated by a spreadsheet = the program's dates", got == [(t["start"], t["end"]) for t in sc.scheduled(p3)], got)
else:
    print("--  (no spreadsheet program here to recalculate the workbook)")
back = imp.read("own.xlsx", data, D("2026-12-23"))
ok("the program's own workbook comes back in with the same dates and states", [(t["start"], t["end"], t["state"]) for t in sc.scheduled(back)] == [(t["start"], t["end"], t["state"]) for t in sc.scheduled(p3)],
   [(t["task"], str(t["start"]), str(t["end"]), t["state"]) for t in sc.scheduled(back)])

# files from elsewhere
wb = openpyxl.Workbook(); ws = wb.active
ws.append(["Harbor Grill TI - Schedule"]); ws.append([])
ws.append(["ID", "Task Name", "Duration", "Start", "Finish", "Predecessors", "% Complete", "Resource Names", "Outline Level"])
for r in [(1, "Preconstruction", "10 days", "Mon 11/30/26", "Fri 12/11/26", "", 1, "", 1), (2, "Permit", "5 days", "Mon 11/30/26", "Fri 12/4/26", "", 1, "GC", 2),
          (3, "Demo", "5 days", "Mon 12/7/26", "Fri 12/11/26", "2", 1, "Demo sub", 2), (4, "Rough-in", "15 days", "Mon 12/14/26", "Wed 1/6/27", "", 0.2, "", 1),
          (5, "Framing", "1 wk", "Mon 12/14/26", "Fri 12/18/26", "3", 0.4, "Framer", 2), (6, "Plumbing rough", "4 days", "Wed 12/16/26", "Mon 12/21/26", "5SS+2 days", 0, "Plumber", 2),
          (7, "Electrical rough", "5 days", "Mon 12/21/26", "Mon 12/28/26", "5", 0, "Electrician", 2), (8, "Hood install", "2 days", "Mon 1/4/27", "Tue 1/5/27", "7FS+3 days", 0, "Mech", 2),
          (9, "Above-ceiling inspection", "0 days", "Wed 1/6/27", "Wed 1/6/27", "6,7,8,99", 0, "", 2)]: ws.append(list(r))
wb.save(f"{S}/t56_msp.xlsx")
p = imp.read("msp.xlsx", open(f"{S}/t56_msp.xlsx", "rb").read(), D("2026-12-16")); rows = sc.scheduled(p)
ok("Excel from Project: headings out, dates as in the file", [t["task"] for t in rows][:3] == ["Permit", "Demo", "Framing"] and dates(rows) == [("11/30", "12/04"), ("12/07", "12/11"), ("12/14", "12/18"), ("12/16", "12/21"), ("12/21", "12/28"), ("01/04", "01/05"), ("01/06", "01/06")], dates(rows))
ok("   percent complete became actual dates and days left", [t["state"] for t in rows][:4] == ["done", "done", "started", "todo"] and rows[2]["remaining"] == 3 and p["status_date"] == "2026-12-16")
ok("   a start-to-start link is held as a date, a lagged one as link + date", rows[3]["predecessors"] == [] and rows[3]["not_before"] == "2026-12-16" and rows[5]["predecessors"] == [5] and rows[5]["not_before"] == "2027-01-04")
ok("   phase from the heading, trade from the resource", rows[2]["phase"] == "Rough-in" and rows[2]["trade"] == "Framer")
ok("   every shortfall is said", len(p["notes"]) == 5, p["notes"])
slip = [dict(t) for t in p["tasks"]]; slip[2]["remaining"] = 8
ok("   after import a slip pushes what is linked behind it, not what isn't", [dates(sc.scheduled(sc.revise(p, tasks=slip)))[i] for i in (3, 4)] == [("12/16", "12/21"), ("12/29", "01/05")], dates(sc.scheduled(sc.revise(p, tasks=slip))))
open(f"{S}/t56_plain.csv", "w").write("Activity,Start Date,End Date,Trade\nDemo,12/7/2026,12/9/2026,Demo\nFraming,12/10/2026,12/16/2026,Framing\nSaturday pour,12/19/2026,12/19/2026,Concrete\n")
p = imp.read("plain.csv", open(f"{S}/t56_plain.csv", "rb").read(), D("2026-12-01"))
ok("a bare CSV of dates: held where they are, and told nothing is linked", dates(sc.scheduled(p)) == [("12/07", "12/09"), ("12/10", "12/16"), ("12/21", "12/21")] and any("links one task" in n for n in p["notes"]) and p["status_date"] is None, p["notes"])
open(f"{S}/t56_logic.csv", "w").write("#;Task;Days;After\n1;Demo;3;\n2;Framing;5;1\n3;Drywall;4;2\n")
p = imp.read("logic.csv", open(f"{S}/t56_logic.csv", "rb").read(), D("2026-12-16"))
ok("durations and links only (semicolons): runs from today", dates(sc.scheduled(p)) == [("12/16", "12/18"), ("12/21", "12/28"), ("12/29", "01/04")], dates(sc.scheduled(p)))
xml = """<?xml version="1.0" encoding="UTF-8"?><Project xmlns="http://schemas.microsoft.com/project"><Name>Harbor</Name>
<Tasks><Task><UID>0</UID><ID>0</ID><Name>Harbor</Name><OutlineLevel>0</OutlineLevel><Summary>1</Summary></Task>
<Task><UID>10</UID><ID>1</ID><Name>Shell</Name><OutlineLevel>1</OutlineLevel><Summary>1</Summary><Start>2026-12-07T08:00:00</Start><Finish>2026-12-18T17:00:00</Finish></Task>
<Task><UID>11</UID><ID>2</ID><Name>Demo</Name><OutlineLevel>2</OutlineLevel><Summary>0</Summary><Start>2026-12-07T08:00:00</Start><Finish>2026-12-09T17:00:00</Finish><PercentComplete>100</PercentComplete><ActualStart>2026-12-07T08:00:00</ActualStart><ActualFinish>2026-12-10T17:00:00</ActualFinish></Task>
<Task><UID>12</UID><ID>3</ID><Name>Framing</Name><OutlineLevel>2</OutlineLevel><Summary>0</Summary><Start>2026-12-11T08:00:00</Start><Finish>2026-12-17T17:00:00</Finish><PercentComplete>0</PercentComplete><PredecessorLink><PredecessorUID>11</PredecessorUID><Type>1</Type><LinkLag>0</LinkLag></PredecessorLink></Task>
<Task><UID>13</UID><ID>4</ID><Name>Turnover</Name><OutlineLevel>2</OutlineLevel><Summary>0</Summary><Milestone>1</Milestone><Start>2026-12-18T08:00:00</Start><Finish>2026-12-18T08:00:00</Finish><PredecessorLink><PredecessorUID>12</PredecessorUID><Type>1</Type></PredecessorLink></Task>
<Task><UID>14</UID><IsNull>1</IsNull></Task></Tasks>
<Resources><Resource><UID>1</UID><Name>ACME Framing</Name></Resource></Resources>
<Assignments><Assignment><TaskUID>12</TaskUID><ResourceUID>1</ResourceUID></Assignment></Assignments></Project>"""
p = imp.read("harbor.xml", xml.encode(), D("2026-12-11")); rows = sc.scheduled(p)
ok("Microsoft Project XML: tasks, links, actual dates, resource, phase", [(t["task"], t["state"], t["predecessors"], t["trade"], t["phase"]) for t in rows] == [("Demo", "done", [], "", "Shell"), ("Framing", "todo", [1], "ACME Framing", "Shell"), ("Turnover", "todo", [2], "", "Shell")] and rows[0]["end"] == D("2026-12-10"), [(t["task"], t["state"], t["predecessors"], t["trade"], t["phase"], str(t["end"])) for t in rows])
for name, body in (("x.mpp", b"zz"), ("x.xer", b"zz"), ("x.xls", b"zz"), ("x.docx", b"zz"), ("junk.csv", b"a,b\n1,2\n"), ("bad.xml", b"<a><b></a>"), ("other.xml", b"<a/>"), ("bad.xlsx", b"zz")):
    try: imp.read(name, body, D("2026-12-11")); print("!!  no refusal for", name)
    except imp.NotASchedule as e: ok(f"refused in words: {name}", len(str(e)) > 30)
