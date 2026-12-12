"""Phone mode and the guided photo walk. SP_CLASSIC=0."""
from tidy import *
from datetime import date
bad = 0
def ok(cond, text):
    global bad; bad += 0 if cond else 1; print(("ok  " if cond else "!!  ") + text)
quiet()
import sp_photowalk as pw, io
from PIL import Image
R = ["Kitchen", "Hall"]
ok(pw.todo(R, {})[0] == ("Kitchen", pw.SHOTS[0]) and len(pw.todo(R, {})) == 12, "the walk starts at the first wall of the first room: six shots a room")
done = {pw.key("Kitchen", s): "abc" for s in pw.SHOTS[:5]}; done[pw.key("Kitchen", pw.SHOTS[5])] = pw.SKIP
ok(pw.todo(R, done)[0] == ("Hall", pw.SHOTS[0]) and pw.progress(R, done) == (5, 1, 12), "it moves to the next room when one is done, and counts what was skipped")
ok(pw.progress(R, dict(done, **{"Old room|Floor": "x"})) == (5, 1, 12), "a room taken off the list no longer counts")
ok(pw.caption("insulation", "Kitchen", pw.SHOTS[1]) == "Before insulation: Kitchen, wall 2", "each photograph is captioned with exactly what it is")
img = Image.new("RGB", (640, 480), "#8899aa"); img.save("/tmp/t81.jpg", "JPEG")

with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(viewport={"width": 1400, "height": 1000}); pg = ctx.new_page()
    open_project(pg, name="Hartley Addition"); settle(pg, 4)
    pid = rows("projects")[0]["id"]; today = date.today().isoformat()
    pg.locator('[data-testid="stPopover"]').filter(has_text="Menu").locator("button").first.click(); time.sleep(1)
    pg.get_by_role("button", name="Phone mode").click(); settle(pg, 4)
    pg.set_viewport_size({"width": 390, "height": 844}); settle(pg, 2)
    ok(pg.locator(f'{MAIN} [role="tab"]').count() == 0 and pg.get_by_role("button", name="Photo", exact=True).count() == 1 and pg.get_by_role("button", name="Lock up").count() == 1,
       "phone mode is one screen of buttons, with no tabs")
    ok("m=1" in pg.url, "and the address carries it, to save to the home screen")
    box = pg.get_by_role("button", name="Photo", exact=True).bounding_box()
    ok(box["height"] >= 54 and box["width"] >= 150, f"the buttons are thumb-sized ({round(box['width'])} x {round(box['height'])})")
    ok(pg.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 2"), "nothing runs off the side of the screen")
    ok(pg.get_by_text("Nothing is late").count() == 1 and broken(pg) == 0, "it opens on what needs you today")

    pg.get_by_role("button", name="Note", exact=True).click(); settle(pg, 2.5)
    pg.get_by_role("textbox", name="Note").fill("Call the tile supplier about the bullnose")
    pg.get_by_role("button", name="Save", exact=True).click(); settle(pg, 3.5)
    ns = rows("notes")
    ok(len(ns) == 1 and ns[0]["text"].startswith("Call the tile") and ns[0]["source"] == "phone" and pg.get_by_text("Note saved").count() == 1, "a note is saved from the phone and it says so")
    ok(pg.get_by_role("button", name="Photo", exact=True).count() == 1, "and the screen goes back to the buttons")

    pg.get_by_role("button", name="Add to today's report").click(); settle(pg, 2.5)
    pg.get_by_role("textbox", name="What got done").fill("Framers finished the second-floor walls.")
    pg.get_by_role("button", name="Add to today's report").click(); settle(pg, 3.5)
    dr = rows("daily_reports")
    ok(len(dr) == 1 and dr[0]["date"] == today and dr[0]["work"] == "Framers finished the second-floor walls.", "a line for the daily report is saved straight away, not left as a draft")
    pg.get_by_role("button", name="Add to today's report").click(); settle(pg, 2.5)
    pg.get_by_role("textbox", name="What got done").fill("Plumber started rough-in.")
    pg.get_by_role("button", name="Add to today's report").click(); settle(pg, 3.5)
    ok(rows("daily_reports")[0]["work"] == "Framers finished the second-floor walls.\nPlumber started rough-in." and len(rows("daily_reports")) == 1, "a second line is added to the same report")

    pg.get_by_role("button", name="Owner said").click(); settle(pg, 2.5)
    pg.get_by_role("textbox", name="What the owner decided or asked for").fill("Wants the hall light on a dimmer.")
    pg.get_by_role("button", name="Write it down").click(); settle(pg, 3.5)
    ok(len(rows("decisions")) == 1 and pg.get_by_text("to confirm what we discussed", exact=False).count() >= 1 and pg.get_by_role("link", name="Send it as a text").count() == 1,
       "what the owner said is written down, with the text to send back ready")

    pg.get_by_role("button", name="Found something").click(); settle(pg, 2.5)
    pg.get_by_role("textbox", name="Where").fill("North kitchen wall")
    pg.get_by_role("textbox", name="What you found").fill("Sill plate rotted under the old window")
    pg.locator('input[type="file"]').first.set_input_files("/tmp/t81.jpg"); settle(pg, 1.5)
    pg.get_by_role("button", name="Log it").click(); settle(pg, 4.5)
    ds = rows("discoveries")
    ok(len(ds) == 1 and len(ds[0]["photo_ids"]) == 1 and len(rows("photos")) == 1, "a discovery is logged with its photograph")
    ok(pg.get_by_text("1 waiting on you").count() + pg.get_by_text("waiting on you", exact=False).count() >= 1 or pg.get_by_text("Tell the owner today", exact=False).count() >= 1, "and the screen says the owner has to be told")

    pg.get_by_role("button", name="Photo", exact=True).click(); settle(pg, 2.5)
    pg.locator('input[type="file"]').first.set_input_files("/tmp/t81.jpg"); settle(pg, 1.5)
    pg.get_by_role("textbox", name="What it is").fill("Rough plumbing, primary bath")
    pg.get_by_role("button", name="Save", exact=True).click(); settle(pg, 4.5)
    ok(len(rows("photos")) == 2 and any(p_.get("caption") == "Rough plumbing, primary bath" for p_ in rows("photos")), "a photograph is saved with its caption")

    # ---- the photo walk, on the phone
    pg.get_by_role("button", name="Photo walk").click(); settle(pg, 3)
    ok(pg.get_by_text("Next: Kitchen").count() == 1 and pg.get_by_text("Wall 1 (the wall with the door)").count() >= 1 and pg.get_by_text("0 of 72 taken").count() == 1, "the walk names the first room and wall, of 72 shots")
    pg.locator('input[type="file"]').first.set_input_files("/tmp/t81.jpg"); settle(pg, 5)
    w = rows("photo_walks")
    ok(len(w) == 1 and w[0]["stage"] == "insulation" and list(w[0]["shots"]) == ["Kitchen|" + pw.SHOTS[0]] and len(rows("photos")) == 3, "taking the picture files it and marks that wall done")
    ok(any(p_.get("caption") == "Before insulation: Kitchen, wall 1" and p_.get("area") == "Kitchen" for p_ in rows("photos")), "captioned with the walk, the room and the wall")
    ok(pg.get_by_text("Wall 2 (to its right)").count() >= 1 and pg.get_by_text("1 of 72 taken").count() == 1, "and it moves straight to the next wall")
    pg.get_by_role("button", name="Skip the rest of Kitchen").click(); settle(pg, 4)
    ok(pg.get_by_text("Next: Dining room").count() == 1 and pg.get_by_text("1 of 72 taken, 5 skipped").count() == 1, "skipping the rest of a room moves to the next one")
    pg.get_by_role("button", name="← Back").click(); settle(pg, 2.5)

    # ---- lock up
    pg.get_by_role("button", name="Lock up").click(); settle(pg, 3)
    pg.get_by_role("button", name="Locked up").click(); settle(pg, 4)
    ok(len(rows("lockups")) == 1 and rows("lockups")[0]["at"], "locking up from the phone is recorded with the time")

    # ---- back to the full program, and straight in by the address
    if pg.get_by_role("button", name="← Back").count(): pg.get_by_role("button", name="← Back").click(); settle(pg, 2.5)
    pg.get_by_role("button", name="Full program").click(); settle(pg, 5)
    pg.set_viewport_size({"width": 1400, "height": 1000}); settle(pg, 2)
    ok(pg.locator(f'{MAIN} [role="tab"]').count() >= 7 and "m=0" in pg.url, "Full program brings the tabs back")
    wp = page_(pg, "Field", "Photo Walk")
    ok(wp.get_by_text("Where it stands").count() == 1 and wp.get_by_text("1 of 72 taken, 5 skipped").count() == 1 and broken(pg) == 0, "the full program's Photo Walk page shows the same walk")
    p2 = ctx.new_page(); p2.set_viewport_size({"width": 390, "height": 844}); p2.goto(URL + "/?m=1"); settle(p2, 4)
    p2.get_by_role("button", name="Open project").first.click(); settle(p2, 5)
    ok(p2.get_by_role("button", name="Photo", exact=True).count() == 1 and p2.locator(f'{MAIN} [role="tab"]').count() == 0, "opening the app with ?m=1 goes straight to the phone screen once a project is open")
    b.close()
print("ALL OK" if not bad else f"FAILED {bad}", bad)
