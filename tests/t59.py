"""The look-ahead: each activity coming up, cross-checked against the other logs; corrections; Today, the Directory, the PDF."""
from drive import *
import re, json, io, openpyxl, subprocess
from datetime import date, timedelta
DBF = "/tmp/sp_fake_fb/db.json"
def exc(pg, tag):
    if pg.locator('[data-testid="stException"]').count(): print(f"!! EXCEPTION at {tag}:", pg.locator('[data-testid="stException"]').first.inner_text()[:1800])
    if pg.get_by_text("hit a problem").count(): print(f"!! SECTION PROBLEM at {tag}:", pg.locator("code").first.inner_text()[-1800:])
def nruns(): return sum(1 for l in open("/tmp/sp_timing.log") if l.startswith("TOTAL"))
def total_ms(): return [int(l.split()[1]) for l in open("/tmp/sp_timing.log") if l.startswith("TOTAL")]
ok = lambda name, cond, extra="": print(("ok  " if cond else "!!  ") + name, "" if cond else extra)
today = date.today()
def wd(n):                    # the n-th working day from today (0 = today or the next working day)
    d = today
    while d.weekday() > 4: d += timedelta(days=1)
    while n:
        d += timedelta(days=1 if n > 0 else -1)
        if d.weekday() < 5: n -= 1 if n > 0 else -1
    return d
us = lambda d: d.strftime("%m/%d/%Y"); long = lambda d: d.strftime("%B %d, %Y")
wb = openpyxl.Workbook(); ws = wb.active; ws.append(["ID", "Task Name", "Start", "Finish", "Predecessors", "% Complete", "Trade"])
for r in [(1, "Framing", us(wd(-12)), us(wd(-6)), "", 1, "Framing"), (2, "MEP rough-in", us(wd(-5)), us(wd(2)), "1", 0.5, ""),
          (3, "Above-ceiling inspection", us(wd(3)), us(wd(3)), "2", 0, ""), (4, "Hang drywall", us(wd(4)), us(wd(8)), "3", 0, "Drywall"),
          (5, "Hood install", us(wd(7)), us(wd(8)), "", 0, "Mechanical"), (6, "Flooring install", us(wd(11)), us(wd(13)), "4", 0, "Flooring"),
          (7, "Millwork install", us(wd(12)), us(wd(14)), "", 0, "Millwork"), (8, "Kitchen equipment set", us(wd(17)), us(wd(18)), "6", 0, "")]: ws.append(list(r))
wb.save(f"{S}/t59_in.xlsx")
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_context(viewport={"width":1536,"height":1100}, color_scheme="dark", accept_downloads=True).new_page()
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    open_project(pg, name="Lookahead job", pdf=f"{S}/testset.pdf"); pg.get_by_role("button", name=re.compile("Index 6 sheets")).click(); settle(pg,5); exc(pg, "open")
    main = pg.locator('[data-testid="stMain"]'); tab = lambda name: (main.get_by_role("tab", name=name, exact=True).click(), settle(pg, 2))
    tab("Schedule"); main.locator(".st-key-sch_view").get_by_text("Look-ahead", exact=True).click(); settle(pg, 2); exc(pg, "empty")
    ok("with no schedule the look-ahead says where to get one", main.get_by_text(re.compile("there isn't one yet")).count() == 1)
    main.locator(".st-key-sch_view").get_by_text("Schedule", exact=True).click(); settle(pg, 2)
    box = main.locator('[data-testid="stExpander"]', has_text="Import a schedule"); box.locator('input[type=file]').set_input_files(f"{S}/t59_in.xlsx"); settle(pg, 3)
    box.get_by_role("button", name="Use this schedule").click(); settle(pg, 3); exc(pg, "import")
    # ---- the other logs, written straight into the store
    db = json.load(open(DBF)); pid = next(iter(db["projects"]))
    def put(col, n, **f): db.setdefault(col, {})[f"{pid}_{n}"] = {"project_id": pid, "n": n, **f}
    sub = dict(spec="", vendor="", sent="", back="", need="", ordered="", eta="", delivered="", notes="", created="2026-11-01T08:00:00")
    put("submittals", 1, **{**sub, "item": "Kitchen exhaust hood and fans", "vendor": "CaptiveAire", "status": "Submitted", "sent": wd(-3).isoformat(), "lead": 8})
    put("submittals", 2, **{**sub, "item": "LVT flooring", "status": "Approved", "lead": 1})
    put("submittals", 3, **{**sub, "item": "Light fixtures", "status": "Not submitted", "lead": 6})
    put("submittals", 4, **{**sub, "item": "Millwork", "status": "Approved", "lead": 4, "ordered": wd(-15).isoformat(), "eta": wd(9).isoformat()})
    rfi = dict(question="?", status="Open", date=long(wd(-9)), priority="Normal", recipient={"name": "Dana Reyes", "company": "Studio R"}, created="2026-11-20T08:00:00")
    db.setdefault("rfis", {})[f"{pid}_1"] = {"project_id": pid, "number": 1, **rfi, "subject": "Hood mounting height above range", "due": long(wd(5))}
    db["rfis"][f"{pid}_2"] = {"project_id": pid, "number": 2, **rfi, "subject": "Door hardware finish", "due": long(wd(-3))}
    ins = dict(area="", authority="County", window="", created="2026-11-20T08:00:00")
    put("inspections", 1, **{**ins, "type": "Electrical rough-in", "status": "Passed", "scheduled": wd(-2).isoformat()})
    put("inspections", 2, **{**ins, "type": "Plumbing rough-in", "status": "Scheduled", "scheduled": wd(5).isoformat()})
    put("inspections", 3, **{**ins, "type": "Framing", "status": "Not requested", "scheduled": ""})
    for n, st_ in ((1, "Needed"), (2, "Needed"), (3, "Installed")): put("blocking", n, item=f"Grab bar {n}", status=st_, room="Restroom", kind="grab", tag="", page=None, sig="", boxes=[])
    put("notes", 1, text="Confirm drywall stocking with the supplier", due=wd(1).isoformat(), done=False, done_at="", source="", sheet="", origin="", created="2026-11-20T08:00:00")
    put("changes", 1, title="Raise hood 6 in. per RFI 1", desc="", origin="RFI answer", ref="RFI 1", status="Submitted", price=3400.0, cost=2600.0, days=0, proceed=False, found=wd(-4).isoformat(), noticed=wd(-3).isoformat(), sent=wd(-2).isoformat(), decided="", notes="", created="2026-11-25T08:00:00")
    put("contacts", 1, company="Summit Drywall", name="Luis Ortega", trade="Framing / drywall", email="luis@summit.example", phone="", role="", notes="")
    json.dump(db, open(DBF, "w"))
    pg.reload(); settle(pg, 4); pg.get_by_role("button", name="Open project").click(); settle(pg,2); pg.get_by_role("button", name="Load saved drawings").click(); settle(pg,6); exc(pg, "reopen")
    main = pg.locator('[data-testid="stMain"]')
    def opened(title):
        ex = main.locator('[data-testid="stExpander"]', has_text=title)
        if ex.locator("details").first.get_attribute("open") is None: ex.locator("summary").first.click(); time.sleep(.9)
        return ex
    # ---- Today points at it
    txt = main.locator('[data-testid="stTabPanel"]:visible').inner_text().replace("\n", " / ")
    print("Today:", txt[txt.index("Look-ahead ·") - 2: txt.upper().index("OPEN LOOK-AHEAD") + 15][:560] if "Look-ahead ·" in txt else "!! no Look-ahead box")
    main.get_by_role("button", name="Open Look-ahead").click(); settle(pg, 3); exc(pg, "open-la")
    ok("the Today box opens the Schedule tab on the look-ahead", main.locator(".la-task").count() >= 5 and main.locator('[role="tab"][aria-selected="true"]').first.inner_text() == "Schedule", main.locator(".la-task").count())
    task = lambda name: main.locator(".la-task", has_text=name).first.inner_text().replace("\n", " | ")
    print("summary:", main.get_by_text(re.compile("activities coming up")).first.inner_text()[:170])
    for name in ("MEP rough-in", "Above-ceiling inspection", "Hang drywall", "Hood install", "Flooring install", "Millwork install"): print(f"  {task(name)[:640]}")
    d = task("Hang drywall"); h = task("Hood install"); f = task("Flooring install")
    ok("drywall: the plumbing inspection booked too late, framing not requested, blocking, the note; the passed one is not listed",
       "Plumbing rough-in inspection is booked" in d and "not before this starts" in d and "Framing inspection has not been requested" in d and "Blocking: 2 of 3 not in" in d and "Confirm drywall stocking" in d and "Electrical rough-in" not in d, d)
    ok("drywall: follows the inspection ahead of it", "Follows 3 Above-ceiling inspection" in d, d)
    ok("hood: the submittal that can't arrive in time, and its RFI, by the same word", "Kitchen exhaust hood and fans" in h and "after this starts" in h and "RFI 1" in h and "same word: hood" in h and "CaptiveAire" in h, h)
    ok("hood: a change that covers the work and isn't approved is in its way, with its price", "Change 1 (Raise hood 6 in. per RFI 1, $3,400) is not approved" in h and "With the owner" in h, h)
    ok("flooring: its material is listed; the light fixtures (no matching activity) are not", "LVT flooring" in f and "Light fixtures" not in d + h + f, f)
    ok("an inspection on the schedule that isn't on the Inspections list is called out", "isn't on the Inspections list yet" in task("Above-ceiling inspection"))
    ok("kitchen equipment (week 4) is not in a 3-week look-ahead; finished framing is not either", main.locator(".la-task", has_text="Kitchen equipment set").count() == 0 and main.locator(".la-task", has_text=re.compile(r"^\s*1\s*Framing")).count() == 0)
    loose = main.get_by_text(re.compile("Also needing action")).count(); print("also needing action:", main.locator('[data-testid="stTabPanel"]:visible li', has_text="RFI 2").first.inner_text()[:90] if loose else "!! none")
    pg.screenshot(path=f"{S}/la1.png", full_page=True)
    a0 = nruns(); time.sleep(4); print("idle re-runs on the look-ahead:", nruns() - a0, "| last script runs (ms):", total_ms()[-3:])
    main.get_by_text("4 weeks", exact=True).click(); settle(pg, 3); ok("four weeks brings the later activity in", main.locator(".la-task", has_text="Kitchen equipment set").count() == 1)
    main.get_by_text("3 weeks", exact=True).click(); settle(pg, 3)
    # ---- order-by dates from the schedule
    ex = opened("needed on site")
    print("needed-on-site offer:", ex.inner_text().replace("\n", " ")[:260]); ex.get_by_role("button", name="Use these dates").click(); settle(pg, 3); exc(pg, "need")
    db = json.load(open(DBF)); ok("the schedule's start became the submittal's needed-on-site date", db["submittals"][f"{pid}_2"]["need"] == wd(11).isoformat() and db["submittals"][f"{pid}_1"]["need"] == wd(7).isoformat(), (db["submittals"][f"{pid}_2"]["need"], db["submittals"][f"{pid}_1"]["need"]))
    # ---- corrections
    ex = opened("Correct this list")
    cb = ex.locator('input[role="combobox"]').first; cb.click(); time.sleep(.4); cb.fill("Blocking"); time.sleep(.6); pg.get_by_role("option").first.click(); settle(pg, 2)
    ex = opened("Correct this list")
    ex.get_by_role("button", name="Not in the way").click(); settle(pg, 3); exc(pg, "dismiss")
    ok("a line taken off is gone", "Blocking: 2 of 3" not in task("Hang drywall"), task("Hang drywall"))
    ex = opened("Correct this list")
    cb = ex.locator('input[role="combobox"]').nth(1); cb.click(); time.sleep(.4); cb.fill("Flooring"); time.sleep(.6); pg.get_by_role("option").first.click(); time.sleep(.5)
    ex.get_by_placeholder("Owner hasn't picked the tile").fill("Owner hasn't picked the floor colour"); ex.get_by_placeholder("Owner", exact=True).fill("Owner"); ex.get_by_role("button", name="Add", exact=True).click(); settle(pg, 3); exc(pg, "add")
    ok("a hold added by hand shows on its activity", "Owner hasn't picked the floor colour" in task("Flooring install") and "added by hand" in task("Flooring install"), task("Flooring install"))
    db = json.load(open(DBF)); print("stored corrections:", [(h["state"], h.get("text", "")[:40]) for h in db.get("holds", {}).values()])
    pg.reload(); settle(pg, 4); pg.get_by_role("button", name="Open project").click(); settle(pg,2); pg.get_by_role("button", name="Load saved drawings").click(); settle(pg,6)
    main = pg.locator('[data-testid="stMain"]'); tab("Schedule"); main.locator(".st-key-sch_view").get_by_text("Look-ahead", exact=True).click(); settle(pg, 3)
    ok("corrections are still there in a new session", "Blocking: 2 of 3" not in task("Hang drywall") and "Owner hasn't picked the floor colour" in task("Flooring install"))
    # ---- on paper, and to the sub
    with pg.expect_download() as dl: main.get_by_role("button", name="Download look-ahead (PDF)").click()
    path = f"{S}/t59_lookahead.pdf"; dl.value.save_as(path); text = subprocess.run(["pdftotext", "-layout", path, "-"], capture_output=True).stdout.decode()
    ok("the PDF carries the activities and what is in the way", "3-WEEK LOOK-AHEAD" in text and "Hang drywall" in text and "Plumbing rough-in inspection is booked" in text and "Clear to go" in text, text[:400])
    subprocess.run(["pdftoppm", "-r", "70", "-png", "-f", "1", "-l", "1", path, f"{S}/t59_pdf"])
    tab("Directory"); exc(pg, "directory"); pg.screenshot(path=f"{S}/la_dir.png")
    body = main.locator('[data-testid="stTabPanel"]:visible').inner_text()
    print("Directory, drywall sub: mentions the section:", "In the way of that work" in body, "| drywall line there:", bool(re.search(r"Hang drywall \(starts", body)))
    print("errors", errs[:3]); b.close()
