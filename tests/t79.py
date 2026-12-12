"""The owner log: decisions sent back to confirm, walkthroughs signed on the phone, notices. SP_CLASSIC=0."""
from tidy import *
from datetime import date, timedelta
bad = 0
def ok(cond, text):
    global bad; bad += 0 if cond else 1; print(("ok  " if cond else "!!  ") + text)
quiet()
import sp_owner as ow, base64, io
from PIL import Image
T = date(2027, 2, 10)
d = {"n": 1, "date": "2027-02-10", "what": "Move the pantry door 12 in toward the fridge.", "who": "Mrs. Hartley", "how": "In person", "touches": "Cost", "status": ow.D_STATUS[0]}
ok(ow.decision_standing(d, T) == ("Send it back to them to confirm", "watch") and ow.decision_standing(dict(d, touches="Nothing else"), T)[1] == "", "a new decision says to send it back; amber if it touches money")
ok(ow.decision_standing(d, T + timedelta(days=4)) == ("Not confirmed in writing, 4 days on", "act") and ow.decision_standing(dict(d, touches="Nothing else"), T + timedelta(days=4))[1] == "watch", "left unconfirmed it counts the days; red when cost or schedule ride on it")
ok(ow.decision_standing(dict(d, status=ow.D_STATUS[1]), T + timedelta(days=9)) == ("Confirmed in writing", "") and ow.decision_standing(dict(d, status=ow.D_STATUS[2], change_n=3), T)[0] == "Became a change (change 3)", "confirmed or turned into a change, it is settled")
txt = ow.confirm_text({"name": "Hartley Addition"}, d)
ok(txt.startswith("Hartley Addition: to confirm what we discussed when we spoke on site on Wednesday, February 10: Move the pantry door 12 in toward the fridge.") and "may change the price" in txt and txt.endswith("tell us what we have wrong."),
   "the confirmation reads as one plain paragraph, and says the price may change")
n = {"kind": "Water off", "date": "2027-02-11", "time": "9 a.m. to about noon", "to": "Owner", "what": "", "where": "", "extra": "We will knock first."}
head, body = ow.notice_words({}, n)
ok(head == "Water will be off" and "on Thursday, February 11, 9 a.m. to about noon" in body and body.endswith("We will knock first."), "a notice says what, when, and anything added")
ok(all("{" not in ow.notice_words({}, dict(n, kind=k, what="a concrete truck", where="the driveway"))[1] for k in ow.NOTICES), "every kind of notice fills in completely")
img = Image.new("RGB", (480, 160), "white"); buf = io.BytesIO(); img.save(buf, "PNG")
w = {"n": 2, "kind": "Pre-drywall", "date": "2027-02-10", "present": "The Hartleys; T. Griffin", "checks": [{"text": "Every outlet is where you want it", "ok": True}],
     "items": [{"room": "Kitchen", "text": "Add an outlet at the island", "done": False}, {"room": "", "text": "Move hall switch", "done": True}],
     "notes": "", "signed_by": "Ann Hartley", "signed_at": "2027-02-10T16:05:00", "sig": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()}
t = " ".join(pdf_text(ow.walk_pdf({"name": "Hartley Addition"}, w, "Builder Co")).split())
ok(all(x in t for x in ("PRE-DRYWALL WALKTHROUGH", "Kitchen: Add an outlet at the island", "[x] Move hall switch", "Owner: Ann Hartley", "Feb 10, 2027", "priced and agreed as a change")), "a walkthrough prints its list, the owner's name and when they signed")
ok(ow.walk_standing(w) == ("Signed by Ann Hartley; 1 of 2 items still open", "watch") and ow.walk_standing(dict(w, signed_at="")) == ("Not signed yet", "watch"), "a walk says whether it is signed and what is still open")

with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1500, "height": 1100})
    open_project(pg, name="Hartley Addition"); settle(pg, 4)
    pid = rows("projects")[0]["id"]
    op = page_(pg, "Team", "Owner Log")
    ok(broken(pg) == 0 and op.get_by_text("Nothing written down yet").count() == 1, "Owner Log is a page under Team")
    op.get_by_role("textbox", name="What was decided or asked for").fill("Move the pantry door 12 in toward the fridge.")
    op.get_by_role("textbox", name="Who said it").fill("Mrs. Hartley")
    op.get_by_role("button", name="Write it down").click(); settle(pg, 3.5)
    ds = rows("decisions")
    ok(len(ds) == 1 and ds[0]["status"] == ow.D_STATUS[0] and ds[0]["who"] == "Mrs. Hartley", "a decision is written down as said, not yet confirmed")
    op = panel(pg).locator('[role="tabpanel"]:visible').first
    ok(op.get_by_text("to confirm what we discussed", exact=False).count() >= 1 and op.get_by_role("link", name="As a text").count() == 1, "with the words to send back, as a text or an email")
    href = op.get_by_role("link", name="As a text").get_attribute("href")
    ok(href.startswith("sms:?&body=Hartley%20Addition"), "the text link opens the phone's messages with it written")
    put("decisions", {f"{pid}_1": dict(ds[0], touches="Cost", date=(date.today() - timedelta(days=4)).isoformat())}); reload_saved(pg)
    group(pg, "Today")
    ok(pg.get_by_text("not confirmed in writing, 4 days on", exact=False).count() >= 1, "an unconfirmed decision that touches cost is on Today")
    op = page_(pg, "Team", "Owner Log")
    op.get_by_role("button", name="Make this a change").click(); settle(pg, 4)
    ok(len(rows("changes")) == 1 and rows("changes")[0]["origin"] == "Owner request" and rows("decisions")[0]["status"] == ow.D_STATUS[2], "it becomes a change, and the decision says so")

    # ---- a walkthrough, signed
    op = panel(pg).locator('[role="tabpanel"]:visible').first
    op.get_by_text("Walkthroughs", exact=True).click(); settle(pg, 2.5)
    op = panel(pg).locator('[role="tabpanel"]:visible').first
    op.get_by_role("textbox", name="Who is walking").fill("The Hartleys; T. Griffin")
    op.get_by_role("button", name="Start", exact=True).click(); settle(pg, 4)
    ws = rows("walkthroughs")
    ok(len(ws) == 1 and ws[0]["kind"] == "Pre-drywall" and len(ws[0]["checks"]) == len(ow.WALKS["Pre-drywall"]), "a pre-drywall walk starts with its own list of what to look at")
    op = panel(pg).locator('[role="tabpanel"]:visible').first
    op.get_by_role("textbox", name="Room").fill("Kitchen"); op.get_by_role("textbox", name="Item").fill("Add an outlet at the island")
    op.locator('[data-testid="stForm"]').filter(has_text="Item").get_by_role("button", name="Add", exact=True).click(); settle(pg, 3.5)
    ok(rows("walkthroughs")[0]["items"] == [{"room": "Kitchen", "text": "Add an outlet at the island", "done": False}], "an item is added to the list")
    op = panel(pg).locator('[role="tabpanel"]:visible').first
    op.get_by_role("textbox", name="Owner's name").fill("Ann Hartley"); op.get_by_role("textbox", name="Owner's name").press("Tab"); settle(pg, 2)
    frame = op.frame_locator('iframe[title*="sp_signer"]').first
    pad = frame.locator("#pad"); pad.scroll_into_view_if_needed(); box = pad.bounding_box()
    ok(frame.locator("#use").is_disabled(), "an empty box can't be used as a signature")
    pg.mouse.move(box["x"] + 30, box["y"] + 90); pg.mouse.down()
    for k in range(1, 30): pg.mouse.move(box["x"] + 30 + k * 9, box["y"] + 90 + (25 if k % 2 else -25))
    pg.mouse.up(); time.sleep(.4)
    frame.locator("#use").click(); settle(pg, 4.5)
    w1 = rows("walkthroughs")[0]
    ok(w1.get("signed_by") == "Ann Hartley" and w1.get("signed_at") and str(w1.get("sig", "")).startswith("data:image/png;base64,") and 500 < len(w1["sig"]) < 400000,
       f"the owner signs on the screen and the signature is kept ({len(w1.get('sig', ''))} characters)")
    op = panel(pg).locator('[role="tabpanel"]:visible').first
    ok(op.get_by_text("Signed by Ann Hartley", exact=False).count() >= 1 and op.get_by_role("textbox", name="Item").count() == 0, "once signed the list is closed")
    op.get_by_text("Kitchen: Add an outlet at the island", exact=True).click(); settle(pg, 3)
    ok(rows("walkthroughs")[0]["items"][0]["done"] is True, "but items can still be ticked off as they are done")
    with pg.expect_download() as dl: panel(pg).get_by_role("button", name="Download the walkthrough (PDF)").click()
    dl.value.save_as("/tmp/t79.pdf")
    import subprocess
    t = subprocess.run(["pdftotext", "-layout", "/tmp/t79.pdf", "-"], capture_output=True, text=True).stdout
    imgs = subprocess.run(["pdfimages", "-list", "/tmp/t79.pdf"], capture_output=True, text=True).stdout
    ok("Owner: Ann Hartley" in t and "Add an outlet at the island" in t and len(imgs.strip().split("\n")) >= 3, "and the record downloads with the signature on it")

    # ---- a notice
    op = panel(pg).locator('[role="tabpanel"]:visible').first
    op.get_by_text("Notices", exact=True).click(); settle(pg, 2.5)
    op = panel(pg).locator('[role="tabpanel"]:visible').first
    op.get_by_role("textbox", name="Time").fill("9 a.m. to about noon")
    op.get_by_role("button", name="Write the notice").click(); settle(pg, 4)
    ok(len(rows("notices")) == 1 and rows("notices")[0]["kind"] == "Water off", "a notice is written")
    op = panel(pg).locator('[role="tabpanel"]:visible').first
    ok(op.get_by_text("Water will be off", exact=True).count() >= 1 and op.get_by_text("9 a.m. to about noon", exact=False).count() >= 1, "and reads back in plain words")
    with pg.expect_download() as dl: op.get_by_role("button", name="Print it (PDF)").click()
    dl.value.save_as("/tmp/t79n.pdf")
    t = subprocess.run(["pdftotext", "-layout", "/tmp/t79n.pdf", "-"], capture_output=True, text=True).stdout
    ok("Water will be off" in t and "Thank you for your patience" in t, "and prints as a one-page letter")
    ok(broken(pg) == 0, "nothing faulted")
    b.close()
print("ALL OK" if not bad else f"FAILED {bad}", bad)
