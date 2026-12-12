"""Tomorrow's call list and weather warnings; deliveries, rentals and lock-up. SP_CLASSIC=0."""
from tidy import *
from datetime import date, timedelta
bad = 0
def ok(cond, text):
    global bad; bad += 0 if cond else 1; print(("ok  " if cond else "!!  ") + text)
quiet()
import sp_tomorrow as tm, sp_site as site, sp_schedule as sch, sp_jobtype as jt
ok(tm.next_workday(date(2027, 1, 8)) == date(2027, 1, 11) and tm.next_workday(date(2027, 1, 12)) == date(2027, 1, 13), "tomorrow is the next working day: a Friday's is Monday")
ok(tm.next_workday(date(2026, 12, 24)) > date(2026, 12, 25), "and it skips a crew holiday")
tasks = sch.normalize_tasks(jt.schedule_tasks({"id": "p", "job_type": "residential"}))[0]
plan = sch.build_plan("", tasks, date(2027, 1, 4))
laid = sch.scheduled(plan)
pour = next(t for t in laid if t["task"].startswith("Footings"))
on = tm.tasks_on(plan, pour["start"])
ok(any(t["task"].startswith("Footings") for t in on) and tm.tasks_on(None, pour["start"]) == [], "the schedule says what is on site on a given day")
sparky = {"n": 1, "name": "Sam Reyes", "company": "Bay Electric", "trade": "Electrical", "phone": "703-555-0142", "email": "sam@bay.example"}
plumber = {"n": 2, "name": "Jo Park", "company": "Park Plumbing", "trade": "Plumbing", "phone": "", "email": ""}
rough = next(t for t in laid if t["task"] == "Electrical rough-in")
both = [t for t in laid if t["task"] in ("Electrical rough-in", "Plumbing rough-in", "Mechanical rough-in")]
got = tm.due(both, [sparky, plumber])
ok([(c or {}).get("company") for c, _ in got] == ["Bay Electric", "Park Plumbing", None] and got[2][1] == ["Mechanical rough-in"],
   f"each trade due is matched to its contact, and work with nobody to call is not dropped ({[(c or {}).get('company') for c, _ in got]})")
msg = tm.message({"name": "Hartley Addition", "binder": {"address": "1420 N Example St"}}, sparky, ["Electrical rough-in"], date(2027, 2, 9), "Taylor", "7:30 a.m.")
ok(msg == "Sam, confirming Bay Electric for Tuesday, February 9 at 1420 N Example St at 7:30 a.m.: Electrical rough-in. Please reply YES to confirm, or call me if anything has changed. Taylor", f"the message is written and ready to send ({msg[:60]}...)")
D = pour["start"]
fc = lambda **k: [dict({"day": D, "rain_pct": 10, "rain_in": 0.0, "low": 45, "high": 60, "gust": 8}, **k), {"day": D + timedelta(days=1), "rain_pct": 0, "rain_in": 0, "low": 40, "high": 55, "gust": 5}]
ok(tm.weather_risks(plan, fc(), D - timedelta(days=1)) == [], "fair weather says nothing")
r = tm.weather_risks(plan, fc(rain_pct=80, rain_in=0.4), D - timedelta(days=1))
ok(len(r) == 1 and r[0][2] == "act" and "Rain" in r[0][1] and "80% chance, 0.40 in" in r[0][1] and "Footings" in r[0][1], f"rain on the day of the footings is a warning that names them ({r[0][1][:70] if r else r})")
r = tm.weather_risks(plan, fc(low=27), D - timedelta(days=1))
ok(len(r) == 1 and "Freezing" in r[0][1] and "27F" in r[0][1], "a freeze on a pour day is a warning")
r = tm.weather_risks(plan, [fc()[0], dict(fc()[1], low=25)], D - timedelta(days=1))
ok(r and r[0][0] == D and "the night after (low 25F)" in r[0][1], "and so is a freeze the night after it")
quiet_day = next(t for t in laid if t["task"].startswith("Drywall"))["start"]
ok(tm.weather_risks(plan, [{"day": quiet_day, "rain_pct": 90, "rain_in": 1.0, "low": 20, "high": 30, "gust": 40}], quiet_day) == [], "rain, wind and cold on a drywall day inside say nothing")
r = tm.weather_risks(plan, [{"day": D, "rain_pct": 80, "rain_in": .5, "low": 50, "high": 60, "gust": 5}], D - timedelta(days=4))
ok(r and r[0][2] == "watch", "four days out it is one to watch, not yet red")
# deliveries, rentals
T = date(2027, 3, 10)
dl = {"n": 1, "what": "Windows, 14 units", "supplier": "ABC", "due": "2027-03-11", "status": "Expected"}
ok(site.delivery_standing(dl, T) == ("Due Thu Mar 11", "watch") and site.delivery_standing(dl, T + timedelta(days=3)) == ("Was due Mar 11, 2 days ago", "act")
   and site.delivery_standing(dict(dl, due="2027-04-20"), T) == ("Due Apr 20", "") and site.delivery_standing(dict(dl, status="Arrived, all good"), T) == ("Arrived, all good", ""), "a delivery reads due, overdue or arrived")
ok(site.delivery_standing(dict(dl, status=site.D_PROBLEM, problem="2 cracked"), T) == ("Short or damaged: 2 cracked", "act"), "short or damaged stays red until it is sorted out")
lift = {"n": 1, "kind": "Rental", "item": "Scissor lift", "start": "2027-03-01", "back": "2027-03-12", "rate": 300, "per": "week", "status": "On site"}
ok(site.on_rent(lift, T) == (10, 600.0) and site.on_rent(dict(lift, per="day", rate=50), T) == (10, 500.0) and site.on_rent(dict(lift, rate=None), T) == (10, None), "a rental's cost is counted by each started day or week")
ok(site.rental_standing(lift, T) == ("Due back Fri Mar 12: call it off", "watch") and site.rental_standing(lift, T + timedelta(days=5)) == ("Due back Mar 12, 3 days ago: still costing money", "act"), "a rental says when to call it off, and when it is costing money for nothing")
ok(site.on_rent(dict(lift, status="Returned", ended="2027-03-05"), T) == (5, 300.0) and site.rental_standing(dict(lift, kind="Service", item="Dumpster"), T)[0] == "Service due Fri Mar 12", "a returned rental stops counting; a service reads as a service")

with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1500, "height": 1100})
    open_project(pg, name="Hartley Addition"); settle(pg, 4)
    pid = rows("projects")[0]["id"]; today = date.today()
    put("projects", {pid: dict(rows("projects")[0], job_type="residential")}); reload_saved(pg)
    page_(pg, "Schedule", "Schedule").get_by_role("button", name="Start from a typical addition schedule").click(); settle(pg, 6)
    day = tm.next_workday(today)
    art_id, art = [(k, a) for k, a in db()["artifacts"].items() if a.get("kind") == "timeline"][-1]
    import json as _json
    as_text = isinstance(art.get("payload"), str)
    body = _json.loads(art["payload"]) if as_text else art["payload"]
    first = body["tasks"][0]
    if not first.get("trade"):                         # the first day is the permit: give it a trade so there is someone to call
        first["trade"] = "Excavation"
        art["payload"] = _json.dumps(body) if as_text else body
        put("artifacts", {art_id: art}); reload_saved(pg)
    live = sch.read_plan(body)
    due_tasks = tm.tasks_on(live, day)
    trade = next((t.get("trade") for t in due_tasks if t.get("trade")), "")
    put("contacts", {f"{pid}_1": {"project_id": pid, "n": 1, "name": "Dana Cole", "company": (trade or "Nobody") + " Co", "trade": "Other", "phone": "703-555-0111", "email": "dana@cole.example", "notes": ""}})
    reload_saved(pg)
    tp = page_(pg, "Site", "Tomorrow")
    ok(broken(pg) == 0 and tp.get_by_text(f"{day:%A, %B} {day.day}").count() >= 1, f"Tomorrow is a page under Site and names the next working day ({len(due_tasks)} lines due, trade {trade!r})")
    if trade:
        ok(tp.get_by_text(f"{trade} Co", exact=False).count() >= 1 and tp.get_by_role("link", name="Text").count() >= 1, "the sub due tomorrow is listed with a text link")
        href = tp.get_by_role("link", name="Text").first.get_attribute("href")
        ok(href.startswith("sms:7035550111?&body=Dana%2C%20confirming"), f"the link opens a text to their number with the message written ({href[:50]})")
        tp.get_by_text("Confirmed", exact=True).first.click(); settle(pg, 3.5)
        c = rows("confirmations")
        ok(len(c) == 1 and c[0]["date"] == day.isoformat() and c[0]["state"] == {"1": "Confirmed"}, "marking them confirmed is saved against that day")
        put("confirmations", {list(db()["confirmations"])[0]: dict(c[0], state={"1": "Can't make it"})}); reload_saved(pg)
        group(pg, "Today")
        ok(pg.get_by_text("can't make it", exact=False).count() >= 1, "a sub who can't make it is on Today in red")
    else:
        ok(tp.get_by_text("Nobody in the Directory for", exact=False).count() + tp.get_by_text("nothing on site that day", exact=False).count() >= 1, "with nobody to call, the page says so")

    # ---- deliveries
    dp = page_(pg, "Site", "Deliveries")
    dp.get_by_role("textbox", name="What").fill("Windows, 14 units"); dp.get_by_role("textbox", name="From").fill("ABC Supply")
    dp.get_by_role("button", name="Add", exact=True).click(); settle(pg, 3.5)
    ds = rows("deliveries")
    ok(len(ds) == 1 and ds[0]["status"] == "Expected" and ds[0]["supplier"] == "ABC Supply", "a delivery is added as expected")
    put("deliveries", {f"{pid}_1": dict(ds[0], due=day.isoformat())}); reload_saved(pg)
    tp = page_(pg, "Site", "Tomorrow")
    ok(tp.get_by_text("Arriving").count() == 1 and tp.get_by_text("Windows, 14 units from ABC Supply", exact=False).count() == 1, "a delivery due that day shows on tomorrow's list")
    dp = page_(pg, "Site", "Deliveries")
    form = dp.locator('[data-testid="stForm"]').filter(has_text="What was short or damaged")
    form.locator('[data-testid="stSelectbox"]').first.click(); time.sleep(.7); pg.get_by_role("option", name=site.D_PROBLEM).click(); time.sleep(.5)
    form.get_by_role("textbox", name="What was short or damaged").fill("2 of 14 have cracked glass")
    form.get_by_role("button", name="Save", exact=True).click(); settle(pg, 4)
    d1 = rows("deliveries")[0]
    ok(d1["status"] == site.D_PROBLEM and d1["problem"].startswith("2 of 14") and d1["arrived"] == today.isoformat(), "what arrived short or damaged is recorded with the day")
    group(pg, "Today")
    ok(pg.get_by_text("short or damaged: 2 of 14", exact=False).count() >= 1, "and stays on Today until it is sorted out")

    # ---- rentals
    rp = page_(pg, "Site", "Rentals")
    rp.get_by_role("textbox", name="What").fill("19 ft scissor lift"); rp.get_by_role("textbox", name="From").fill("Sunbelt")
    rp.get_by_role("spinbutton", name="Rate ($)").fill("300")
    rp.get_by_role("button", name="Add", exact=True).click(); settle(pg, 3.5)
    rs = rows("rentals")
    ok(len(rs) == 1 and rs[0]["rate"] == 300 and rs[0]["per"] == "week" and rs[0]["status"] == "On site", "a rental is added, on site, at its rate")
    put("rentals", {f"{pid}_1": dict(rs[0], start=(today - timedelta(days=9)).isoformat(), back=(today - timedelta(days=2)).isoformat())}); reload_saved(pg)
    rp = page_(pg, "Site", "Rentals")
    ok(rp.get_by_text("$600").count() >= 1, "ten days at 300 a week has cost 600 so far")
    group(pg, "Today")
    ok(pg.get_by_text("still costing money", exact=False).count() >= 1, "a rental past its return date is on Today")

    # ---- lock-up
    lp = page_(pg, "Site", "Lock-up")
    boxes = lp.locator('[data-testid="stForm"] [data-testid="stCheckbox"]')
    ok(boxes.count() == len(site.LOCKUP), f"the lock-up walk has its {len(site.LOCKUP)} checks")
    for k in range(boxes.count() - 1): boxes.nth(k).locator("label").click(); time.sleep(.12)
    lp.get_by_role("button", name="Locked up").click(); settle(pg, 4)
    ls = rows("lockups")
    ok(len(ls) == 1 and ls[0]["date"] == today.isoformat() and len(ls[0]["done"]) == len(site.LOCKUP) - 1 and ls[0]["at"], "locking up records the time and what was ticked")
    lp = panel(pg).locator('[role="tabpanel"]:visible').first
    ok(lp.get_by_text("Locked up today at", exact=False).count() == 1 and lp.get_by_text("Left unticked", exact=False).count() == 1, "and the page says it is done, and what was left unticked")
    ok(broken(pg) == 0, "nothing faulted")
    b.close()
print("ALL OK" if not bad else f"FAILED {bad}", bad)
