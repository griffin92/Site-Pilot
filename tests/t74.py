"""The client update: drafted from the week's records, edited, saved, printed. SP_CLASSIC=0."""
from tidy import *
from datetime import date, timedelta
bad = 0
def ok(cond, text):
    global bad; bad += 0 if cond else 1; print(("ok  " if cond else "!!  ") + text)
quiet()
import sp_update as up
ok(up.week_of(date(2027, 1, 14)) == (date(2027, 1, 11), date(2027, 1, 17)), "a week runs Monday to Sunday")
ok(up.span(date(2027, 1, 11), date(2027, 1, 17)) == "January 11 to 17, 2027" and up.span(date(2027, 1, 25), date(2027, 1, 31)) == "January 25 to 31, 2027"
   and up.span(date(2027, 1, 28), date(2027, 2, 3)) == "January 28 to February 3, 2027", "the week reads plainly, across a month end too")
A, B = date(2027, 1, 11), date(2027, 1, 17)
reports = {"2027-01-08": {"work": "Before the week.", "weather_impact": "None"},
           "2027-01-12": {"work": "Framed the  addition walls.\nSet trusses.", "weather_impact": "None"},
           "2027-01-13": {"work": "", "weather_impact": "Lost day"},
           "2027-01-15": {"work": "Sheathed the roof.", "weather_impact": "Minor"}}
sels = [{"n": 1, "area": "Primary bath", "item": "Floor tile", "status": "Needed", "need": "2027-01-22"},
        {"n": 2, "area": "Kitchen", "item": "Faucet", "status": "Options sent", "need": "2027-01-14"},
        {"n": 3, "area": "Kitchen", "item": "Range", "status": "Ordered", "need": "2027-01-12"},
        {"n": 4, "area": "Mudroom", "item": "Bench stain", "status": "Needed", "need": "2027-04-01"},
        {"n": 5, "area": "Hall", "item": "Paint color", "status": "Needed", "need": ""}]
chgs = [{"n": 1, "title": "Added recessed lights", "price": 1850, "status": "Submitted", "proceed": False},
        {"n": 2, "title": "Move window", "price": 900, "status": "Approved"},
        {"n": 3, "title": "Extra outlet", "price": 300, "status": "Priced", "proceed": True},
        {"n": 4, "title": "Deck stairs", "price": "", "status": "Submitted", "proceed": True}]
import sp_schedule as sch
plan = sch.build_plan("", sch.normalize_tasks([{"task": "Rough plumbing", "days": 3}, {"task": "Rough electrical", "days": 4}])[0], date(2027, 1, 18))
d = up.draft({"id": "p", "job_type": "residential"}, A, B, reports=reports, plan=plan, sels=sels, chgs=chgs)
ok(d["done"].split("\n") == ["Tue Jan 12: Framed the addition walls. Set trusses.", "Fri Jan 15: Sheathed the roof.", "Weather cost us 1 working day this week."],
   f"what got done is the week's daily reports in order, with the lost day ({d['done']!r})")
ok("Rough plumbing: Mon Jan 18" in d["next"] and "Rough electrical" in d["next"], f"what's next comes from the schedule ({d['next']!r})")
need = d["need"].split("\n")
ok(len(need) == 3 and need[0].startswith("Kitchen — Faucet: was needed by Thu Jan 14") and need[1] == "Primary bath — Floor tile: needed by Fri Jan 22" and need[2] == "Hall — Paint color: still to be chosen",
   f"what is needed from the owner: late first, then by date; nothing ordered, nothing months away ({need})")
cash = d["money"].split("\n")
ok(len(cash) == 3 and "Change 1, Added recessed lights ($1,850): with you for approval." == cash[0] and "under way" in cash[1] and "price to follow" in cash[2] and "going ahead" in cash[2],
   f"changes: the ones waiting on the owner, and the ones going ahead unsigned ({cash})")
empty = up.draft({"id": "p"}, A, B, reports={}, plan=None, sels=[], chgs=[])
ok(not any(empty.values()), "a week with nothing on record drafts nothing, rather than making something up")
rec = {"n": 1, "from": A.isoformat(), "to": B.isoformat(), "parts": dict(d, note="Thanks for your patience with the weather."), "by": "T. Griffin, 410-555-0100"}
txt = pdf_text(up.build_pdf({"id": "p", "name": "Addition", "number": "27-01", "client": "The Owners"}, rec, (), "Builder Co"))
ok(all(w in txt for w in ("PROJECT UPDATE", "January 11 to 17, 2027", "The Owners", "WHAT GOT DONE", "Sheathed the roof", "WHAT WE NEED FROM YOU", "Floor tile", "Added recessed lights", "Thanks for your patience", "T. Griffin")),
   "the update prints with every part")
plain = up.as_text({"name": "Addition"}, rec)
ok(plain.startswith("Addition — update for January 11 to 17, 2027") and "- Fri Jan 15: Sheathed the roof." in plain and "WHAT'S NEXT" in plain, "and reads as plain text for an email")

with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1500, "height": 1000})
    open_project(pg, name="Update Job"); settle(pg, 4)
    pid = rows("projects")[0]["id"]
    today = date.today(); mon = today - timedelta(days=today.weekday())
    put("daily_reports", {f"{pid}_{mon.isoformat()}": {"project_id": pid, "date": mon.isoformat(), "work": "Poured the footings.", "weather_impact": "None", "manpower": [], "prepared_by": "T. Griffin"}})
    put("changes", {f"{pid}_1": {"project_id": pid, "n": 1, "title": "Added hose bib", "price": 450, "status": "Submitted", "found": mon.isoformat()}})
    reload_saved(pg)
    u = page_(pg, "Team", "Client Update")
    ok(broken(pg) == 0 and u.get_by_role("button", name="Draft this week's update").count() == 1, "Client Update is a page under Team")
    u.get_by_role("button", name="Draft this week's update").click(); settle(pg, 3.5)
    u = panel(pg).locator('[role="tabpanel"]:visible').first
    ok("Poured the footings." in u.get_by_role("textbox", name="What got done", exact=True).input_value() and "Added hose bib ($450)" in u.get_by_role("textbox", name="Changes and cost", exact=True).input_value(), "the draft fills in from the daily report and the change log")
    ok(len(rows("client_updates")) == 0, "nothing is saved by drafting")
    u.get_by_role("textbox", name="A note from us", exact=True).fill("Inspection is Thursday.")
    u.get_by_role("textbox", name="From", exact=True).fill("T. Griffin")
    u.get_by_role("button", name="Save and build the PDF").click(); settle(pg, 4)
    ups = rows("client_updates")
    ok(len(ups) == 1 and ups[0]["parts"]["note"] == "Inspection is Thursday." and ups[0]["from"] == mon.isoformat(), "the edited update is saved for that week")
    u = panel(pg).locator('[role="tabpanel"]:visible').first
    with pg.expect_download() as dl: u.get_by_role("button", name="Download update 1 (PDF)").first.click()
    dl.value.save_as("/tmp/t74.pdf")
    import subprocess
    txt = subprocess.run(["pdftotext", "-layout", "/tmp/t74.pdf", "-"], capture_output=True, text=True).stdout
    ok("Poured the footings" in txt and "Inspection is Thursday" in txt and "Update Job" in txt, "and downloads as a PDF")
    u.get_by_role("button", name="Save and build the PDF").click(); settle(pg, 4)
    ok(len(rows("client_updates")) == 1, "saving the same week again updates it rather than making a second")
    ok(broken(pg) == 0, "nothing faulted")
    b.close()
print("ALL OK" if not bad else f"FAILED {bad}", bad)
