"""Meetings: minutes, and action items that carry forward until closed. SP_CLASSIC=0."""
from tidy import *
from datetime import date, timedelta
bad = 0
def ok(cond, text):
    global bad; bad += 0 if cond else 1; print(("ok  " if cond else "!!  ") + text)
quiet()
import sp_meetings as mt
T = date(2027, 1, 14)
a_late = {"n": 1, "text": "Send tile layout", "who": "Pat", "due": "2027-01-10", "status": "Open", "opened": "2027-01-07", "meeting_n": 1}
a_soon = {"n": 2, "text": "Confirm appliance delivery", "who": "Bay Supply", "due": "2027-01-18", "status": "Open", "opened": "2027-01-07", "meeting_n": 1}
a_done = {"n": 3, "text": "Order windows", "who": "", "due": "2027-01-09", "status": "Done", "opened": "2027-01-07", "closed": "2027-01-09", "meeting_n": 1}
a_new = {"n": 4, "text": "Price the added outlet", "who": "Pat", "due": "", "status": "Open", "opened": "2027-01-14", "meeting_n": 2}
a_closed_at = {"n": 5, "text": "Approve cabinet shop drawings", "who": "Owner", "due": "2027-01-13", "status": "Done", "opened": "2027-01-07", "closed": "2027-01-14", "meeting_n": 1}
acts = [a_late, a_soon, a_done, a_new, a_closed_at]
ok(mt.standing(a_late, T) == ("4 days late", "act") and mt.standing(a_soon, T) == ("Due in 4 days", "watch")
   and mt.standing(a_done, T) == ("Done", "") and mt.standing(a_new, T) == ("Open, no date", "watch")
   and mt.standing(dict(a_late, due="2027-01-14"), T) == ("Due today", "act"), "an action item reads late, due soon, done or undated")
m1 = {"n": 1, "date": "2027-01-07", "kind": "Owner", "title": "Owner meeting 1", "attendees": ["Pat — Builder Co", "Sam Owner"], "notes": "Walked the framing.", "next": ""}
m2 = {"n": 2, "date": "2027-01-14", "kind": "Owner", "title": "Owner meeting 2", "attendees": ["Pat — Builder Co"], "notes": "Reviewed tile.\nOwner asked for one more outlet.", "next": "Thu Jan 21, 10:00, on site"}
old, new = mt.old_and_new(m2, acts)
ok([a["n"] for a in old] == [1, 5, 2] and [a["n"] for a in new] == [4],
   f"old business is what was still open going in (including one closed at the meeting); new business is what it added ({[a['n'] for a in old]}, {[a['n'] for a in new]})")
old1, new1 = mt.old_and_new(m1, acts)
ok(old1 == [] and sorted(a["n"] for a in new1) == [1, 2, 3, 5], "the first meeting has no old business")
txt = pdf_text(mt.minutes_pdf({"id": "p", "name": "Addition", "number": "27-01"}, m2, acts, "Builder Co"))
ok(all(w in txt for w in ("MEETING MINUTES", "Owner meeting 2", "Send tile layout", "Open, late", "Price the added outlet", "Reviewed tile", "Thu Jan 21", "Pat")) and "Order windows" not in txt,
   "the minutes print old business, new business, the discussion and the next meeting; an item closed before it is left off")

with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1500, "height": 1000})
    open_project(pg, name="Meeting Job"); settle(pg, 4)
    pid = rows("projects")[0]["id"]
    today = date.today()
    mp = page_(pg, "Team", "Meetings")
    ok(broken(pg) == 0 and mp.get_by_text("No action items yet", exact=False).count() == 1, "Meetings is a page under Team and opens on the action items")
    mp.get_by_role("textbox", name="Action", exact=True).fill("Call the surveyor"); mp.get_by_role("button", name="Add", exact=True).click(); settle(pg, 3)
    ok(len(rows("actions")) == 1 and rows("actions")[0]["status"] == "Open" and rows("actions")[0]["meeting_n"] == 0, "an action item can be added with no meeting")
    mp = panel(pg).locator('[role="tabpanel"]:visible').first
    mp.get_by_text("Meetings", exact=True).last.click(); settle(pg, 2)
    mp = panel(pg).locator('[role="tabpanel"]:visible').first
    mp.get_by_label("Title").fill("Owner meeting 1"); mp.get_by_role("button", name="Start", exact=True).click(); settle(pg, 3.5)
    ok(len(rows("meetings")) == 1 and rows("meetings")[0]["title"] == "Owner meeting 1", "a meeting is started")
    mp = panel(pg).locator('[role="tabpanel"]:visible').first
    ok(mp.get_by_text("Old business", exact=False).count() >= 1 and mp.get_by_text("still open going into this meeting (1)", exact=False).count() == 1, "it opens with the item already open as old business")
    mp.get_by_label("Discussion").fill("Walked the framing. Owner wants the window moved.")
    mp.get_by_label("Others present").fill("Sam Owner; Lee Architect")
    mp.get_by_role("button", name="Save minutes").click(); settle(pg, 3)
    m = rows("meetings")[0]
    ok(m["notes"].startswith("Walked the framing") and m["attendees"] == ["Sam Owner", "Lee Architect"], "the minutes save with who was there")
    mp = panel(pg).locator('[role="tabpanel"]:visible').first
    form = mp.locator('[data-testid="stForm"]').filter(has_text="Action")
    form.get_by_role("textbox", name="Action", exact=True).fill("Price moving the window"); form.get_by_role("button", name="Add", exact=True).click(); settle(pg, 3)
    acts_db = sorted(rows("actions"), key=lambda a: a["n"])
    ok(len(acts_db) == 2 and acts_db[1]["meeting_n"] == 1 and acts_db[1]["opened"] == today.isoformat(), "an action item added in the meeting is its new business")
    with pg.expect_download() as dl: panel(pg).get_by_role("button", name="Download minutes (PDF)").click()
    dl.value.save_as("/tmp/t72.pdf")
    import subprocess
    txt = subprocess.run(["pdftotext", "-layout", "/tmp/t72.pdf", "-"], capture_output=True, text=True).stdout
    ok("Call the surveyor" in txt and "Price moving the window" in txt and "Sam Owner" in txt, "the minutes download with both lists")

    # a late item shows on Today and lands on Meetings
    late = (today - timedelta(days=3)).isoformat()
    put("actions", {f"{pid}_1": dict(acts_db[0], due=late)})
    reload_saved(pg); group(pg, "Today")
    ok(pg.get_by_text("Call the surveyor", exact=False).count() >= 1 and pg.get_by_text("3 days late", exact=False).count() >= 1, "a late action item is on the Today page")
    pg.get_by_role("button", name="Open Action items").click(); settle(pg, 3)
    sel = [t.inner_text().strip() for t in pg.locator(f'{MAIN} [role="tab"][aria-selected="true"]:visible').all()]
    ok(sel[:2] == ["Team", "Meetings"], f"and its button lands on Team > Meetings ({sel})")
    ok(broken(pg) == 0, "nothing faulted")
    b.close()
print("ALL OK" if not bad else f"FAILED {bad}", bad)
