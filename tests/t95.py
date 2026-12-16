"""Room signs: a sign a room with a code, and the one page that code opens with no sign-in. Start the server with
APP_PASSWORD = "walnut-ridge-timber-9" in its secrets and SP_CLASSIC=0, to prove the page needs no password and
that nothing else opens without one."""
from tidy import *
import io, re
from datetime import date
bad = 0
def ok(cond, text):
    global bad; bad += 0 if cond else 1; print(("ok  " if cond else "!!  ") + text)
quiet()
import sp_signs as SG, sp_firebase as fb, fake_fb
for name in ("is_live", "has_storage", "doc_set", "doc_get", "doc_list", "doc_delete", "upload_bytes", "download_bytes"):
    if hasattr(fake_fb, name): setattr(fb, name, getattr(fake_fb, name))
from PIL import Image

ok(SG.pairs("Floor: white oak, 5 in.\n\nBlocking at 48 in. for the vanity\nNote: see 4/A-501: both sides") ==
   [("Floor", "white oak, 5 in."), ("", "Blocking at 48 in. for the vanity"), ("Note", "see 4/A-501: both sides")], "finishes typed a line each are read as what and which")
proj = {"id": "pX", "name": "Hartley Addition", "rooms": ["Kitchen", "Primary bath", "Hall"], "drawing_index": {"1": "A-101 - FLOOR PLAN", "2": "A-501 - DETAILS", "3": "C-1 - SITE"}}
s = SG.settings(proj); rooms = SG.room_records(proj, s)
ok([(r["id"], r["room"]) for r in rooms] == [(1, "Kitchen"), (2, "Primary bath"), (3, "Hall")], "each room gets a number")
s["rooms"] = rooms; proj["rooms"] = ["Hall", "Kitchen", "Mudroom", "Primary bath"]
ok([(r["id"], r["room"]) for r in SG.room_records(proj, s)] == [(3, "Hall"), (1, "Kitchen"), (4, "Mudroom"), (2, "Primary bath")], "and keeps it when rooms are added or reordered, so a sign on the wall still opens its room")
s["sheets"] = ["A-101", "A-501"]
ok(SG.room_sheets(proj, s, {"sheets": []}) == [(1, "A-101 - FLOOR PLAN"), (2, "A-501 - DETAILS")] and SG.room_sheets(proj, s, {"sheets": ["A-501", "C-1"]}) == [(2, "A-501 - DETAILS")],
   "a room shows its own sheets or every shared one, and never a sheet that is not shared")
s.update(company="Hartley & Sons Builders", permit="B2700123", super="Sam Carter", phone="(555) 010-0142", url="https://example.test/")
img = SG.sign_image(proj, s, "Kitchen", "")
ok(img.size == (1275, 1650) and img.getpixel((20, 20)) == (17, 17, 19), "a sign is a letter-size sheet with the company across the top")
pdf = SG.signs_pdf(proj, s, rooms)
ok(pdf[:4] == b"%PDF" and pdf.count(b"/Type /Page") - pdf.count(b"/Type /Pages") == 3, "the signs are one PDF, a room to a page")
ok(SG.resolve("short")[0] is None and SG.resolve("A" * 32)[1] == "off" and SG.resolve("../../etc/passwd" + "a" * 20)[1] == "shape", "a code that was never made opens nothing")

PW = "walnut-ridge-timber-9"
with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(viewport={"width": 1500, "height": 1100}); pg = ctx.new_page()
    pg.goto(URL); settle(pg, 3)
    pg.get_by_placeholder("Password").fill(PW); pg.get_by_role("button", name="Sign in").click(); settle(pg, 4)
    pg.get_by_placeholder("Riverside Commons Tenant Fit-Out").fill("Hartley Addition"); pg.get_by_role("button", name="Create").click(); settle(pg)
    pg.locator('input[type="file"]').first.set_input_files(f"{S}/testset.pdf"); settle(pg, 6)
    pid = rows("projects")[0]["id"]
    pn = page_(pg, "Site", "Signs"); settle(pg, 2)
    ok("Anyone who scans a sign" in pn.inner_text() and "No link yet" in pn.inner_text(), "the Signs page says plainly who can see what is shared, and starts with no link")
    pn.get_by_label("Company name").fill("Hartley & Sons Builders"); pn.get_by_label("Permit number").fill("B2700123")
    pn.get_by_label("Superintendent").fill("Sam Carter"); pn.get_by_label("Phone to call or text").fill("(555) 010-0142")
    pn.get_by_role("button", name="Save", exact=True).click(); settle(pg, 3)
    sg = rows("projects")[0]["signs"]
    ok(sg["company"] == "Hartley & Sons Builders" and sg["permit"] == "B2700123" and len(sg["rules"]) == len(SG.RULES), "what goes on every sign is kept")
    box = panel(pg).locator('[data-testid="stMultiSelect"]', has_text="Sheets shared through the signs").locator("input")
    box.click(); box.type("A-101"); pg.keyboard.press("Enter"); time.sleep(.5); pg.keyboard.press("Escape"); settle(pg, 2)
    panel(pg).get_by_role("button", name="Share these 1 sheets").click(); settle(pg, 3)
    panel(pg).get_by_role("button", name="Make the link").click(); settle(pg, 3)
    sg = rows("projects")[0]["signs"]; token = sg.get("token", "")
    links = db().get("signlinks", {})
    ok(len(token) >= 30 and sg["on"] and sg["sheets"] == ["A-101"] and len(links) == 1 and token not in json.dumps(links) and list(links.values())[0]["project_id"] == pid,
       "making the link gives the job a long random code; the door record holds only a fingerprint of it")
    pn = panel(pg)
    pn.locator('[data-testid="stExpander"]', has_text="Kitchen").first.locator("summary").click(); time.sleep(.8)
    ex = pn.locator('[data-testid="stExpander"]', has_text="Kitchen").first
    ex.get_by_label("Finishes and fixtures, one to a line").fill("Floor: 5 in. white oak, natural\nWalls: SW 7008 Alabaster")
    ex.get_by_label("Notes for this room, one to a line").fill("Ceiling 9 ft 1 in.")
    ex.get_by_role("button", name="Save this room").click(); settle(pg, 3)
    sg = rows("projects")[0]["signs"]; kit = next(r for r in sg["rooms"] if r["room"] == "Kitchen")
    ok("white oak" in kit["finishes"] and kit["notes"] == "Ceiling 9 ft 1 in.", "a room's finishes and notes are kept")
    panel(pg).get_by_role("button", name=re.compile(r"Make \d+ signs?")).click(); settle(pg, 8)
    with pg.expect_download() as dl: panel(pg).get_by_role("button", name="Download the signs (PDF)").click()
    pdf = open(dl.value.path(), "rb").read()
    ok(pdf[:4] == b"%PDF" and len(pdf) > 30000, "the signs download as a PDF")
    url = SG.room_url({"token": token, "url": URL}, kit["id"])

    # ---- someone else's phone: no password, no session
    ph = b.new_context(**p.devices["iPhone 13"]); p2 = ph.new_page()
    p2.goto(url); settle(p2, 6)
    txt = p2.locator("body").inner_text()
    ok("Kitchen" in txt and "white oak" in txt and "Ceiling 9 ft 1 in." in txt and "Sam Carter" in txt and "B2700123" in txt and p2.get_by_placeholder("Password").count() == 0,
       "a scan opens the room's page with no password: finishes, notes, who to call")
    sel = p2.locator('[data-testid="stSelectbox"] input').first.input_value()
    ok(p2.locator('[data-testid="stImage"] img').count() == 1 and "A-101" in sel and "A-501" not in sel + txt, "with the shared sheet, and no sheet that was not shared")
    ok(p2.get_by_role("tab").count() == 0 and "Settings" not in txt and "Schedule" not in txt and p2.get_by_role("button", name="Menu", exact=True).count() == 0, "and nothing else of the program on it")
    p2.get_by_label("Your name and company").first.fill("Lee, Carter Electric"); p2.get_by_label("Your question about this room").fill("Is the island pendant box centered on the sink?")
    p2.get_by_role("button", name="Send").click(); settle(p2, 4)
    qs = rows("questions")
    ok(len(qs) == 1 and "island pendant" in qs[0]["text"] and "Lee, Carter Electric, Kitchen" in qs[0]["text"] and qs[0]["source"] == "room sign" and "Sent to the superintendent" in p2.locator("body").inner_text(),
       "a question sent from the room lands in the superintendent's list with who asked and where")
    ok(list(db()["signlinks"].values())[0].get("opens") == 1, "and the visit is counted")
    p2.goto(URL + "/?sign=" + "Z" * 32 + "&r=1"); settle(p2, 5)
    t2 = p2.locator("body").inner_text()
    ok("this code is not active" in t2.lower() and "Kitchen" not in t2, "a made-up code opens nothing")
    p2.goto(URL); settle(p2, 4)
    ok(p2.get_by_placeholder("Password").count() == 1 and "Hartley" not in p2.locator("body").inner_text(), "without a code, the same phone is asked for the password like anyone else")
    p2.goto(URL + f"/?sign={token}"); settle(p2, 5)
    ok("Which room?" in p2.locator("body").inner_text() and p2.get_by_role("link", name="Kitchen").count() == 1, "the code with no room offers the rooms")

    # ---- switched off, then replaced
    d = db(); pr = list(d["projects"].values())[0]; pr["signs"]["on"] = False; h = list(d["signlinks"])[0]; d["signlinks"][h]["on"] = False; json.dump(d, open(DBF, "w"))
    p3 = b.new_context().new_page(); p3.goto(url); settle(p3, 5)
    ok("this code is not active" in p3.locator("body").inner_text().lower(), "switched off, every sign stops opening")
    d = db(); pr = list(d["projects"].values())[0]; pr["signs"]["on"] = True; d["signlinks"][h]["on"] = True; d["signlinks"][h]["expires"] = "2020-01-01"; json.dump(d, open(DBF, "w"))
    p3.goto(url); settle(p3, 5)
    ok("this code is not active" in p3.locator("body").inner_text().lower(), "past its end date, the same")
    d = db(); d["signlinks"][h]["expires"] = ""; pr = list(d["projects"].values())[0]; pr["signs"]["token"] = "N" * 32; json.dump(d, open(DBF, "w"))
    p3.goto(url); settle(p3, 5)
    ok("this code is not active" in p3.locator("body").inner_text().lower(), "and once the link is replaced, the old signs are dead")
    b.close()
print("FAILED" if bad else "ALL PASSED", bad)
