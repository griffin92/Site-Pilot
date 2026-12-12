"""Photos by room: a batch of photographs and video, starred files, moving and removing. SP_CLASSIC=0."""
from tidy import *
bad = 0
def ok(cond, text):
    global bad; bad += 0 if cond else 1; print(("ok  " if cond else "!!  ") + text)
quiet()
import sp_photos as ph
from PIL import Image
ok(ph.is_video({"kind": "video"}) and not ph.is_video({"id": "a"}), "a file is a video only when it says so: every older photograph still counts as one")
ok(ph._ext("Walk.MOV") == "mov" and ph._ext("noext") == "" and "mov" in ph.VIDEO, "the kind of file is read from its name")
got = ph.places({"rooms": ["Kitchen", "Hall"]}, [{"area": "Front porch"}, {"area": "kitchen"}, {"area": ""}])
ok(got == ["Kitchen", "Hall", "Front porch"], "the rooms offered are the job's list, then any other place already used")
for i, c in enumerate(("#8899aa", "#aa8866", "#66aa88")):
    Image.new("RGB", (640, 480), c).save(f"/tmp/t82_{i}.jpg", "JPEG")
open("/tmp/t82_walk.mp4", "wb").write(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 4000)

def choose(pg, box, text):
    box.click(); time.sleep(.7); pg.get_by_role("option", name=text, exact=True).click(); time.sleep(.6)

with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(viewport={"width": 1400, "height": 1000}); pg = ctx.new_page()
    open_project(pg, name="Hartley Addition"); settle(pg, 4)
    pid = rows("projects")[0]["id"]
    pn = page_(pg, "Field", "Photos")
    ok(pn.get_by_text("No photos", exact=False).count() == 1 and broken(pg) == 0, "the page opens empty")
    pn.get_by_text("Add photos and videos").click(); settle(pg, 1.5)
    pn.locator('input[type="file"]').first.set_input_files(["/tmp/t82_0.jpg", "/tmp/t82_1.jpg", "/tmp/t82_walk.mp4"]); settle(pg, 2.5)
    form = pn.locator('[data-testid="stForm"]').first
    choose(pg, form.locator('[data-testid="stSelectbox"]').first, "Kitchen")
    form.get_by_role("textbox", name="Caption").fill("Before insulation")
    form.get_by_role("button", name="Upload", exact=True).click(); settle(pg, 6)
    r = rows("photos")
    vid = [x for x in r if x.get("kind") == "video"]
    ok(len(r) == 3 and all(x["area"] == "Kitchen" and x["caption"] == "Before insulation" for x in r), "two photographs and a video go in as one batch, all filed under the room")
    ok(len(vid) == 1 and vid[0]["path"].startswith(f"projects/{pid}/videos/") and vid[0]["path"].endswith(".mp4") and vid[0]["size"] > 4000 and not vid[0]["dated"],
       "the video is stored as it is, and says it is dated by upload")
    pn = panel(pg).locator('[role="tabpanel"]:visible').first
    ok(pn.get_by_text("Added 3 files to Kitchen.").count() == 1 and pn.get_by_text("3 files", exact=False).count() >= 1, "and the page says where they went")
    ok(pn.locator('[data-testid="stImage"] img, [data-testid="stImage"]').count() >= 2 and pn.get_by_role("button", name="Play", exact=True).count() == 1 and broken(pg) == 0, "photographs show as pictures, the video as a tile to play")

    # ---- a second batch to another room, starred on the way in
    pn.locator('input[type="file"]').first.set_input_files(["/tmp/t82_2.jpg"]); settle(pg, 2)
    form = pn.locator('[data-testid="stForm"]').first
    seen = form.locator('[data-testid="stSelectbox"]').first.inner_text() + "|" + "|".join(form.locator('[data-testid="stSelectbox"] input').evaluate_all("els => els.map(e => e.value)"))
    ok("Kitchen" in seen, f"the room last used is offered first [{seen}]")
    choose(pg, form.locator('[data-testid="stSelectbox"]').first, "Hall")
    form.get_by_text("Star these as important").click(); time.sleep(.4)
    form.get_by_role("button", name="Upload", exact=True).click(); settle(pg, 5)
    r = rows("photos")
    ok(len(r) == 4 and [x for x in r if x["area"] == "Hall"][0].get("fav") is True, "a batch can be starred as it goes in")

    # ---- by room
    pn = panel(pg).locator('[role="tabpanel"]:visible').first
    room = pn.locator('[class*="st-key-photo_area"]')
    room.click(); time.sleep(.7)
    opts = [o.inner_text() for o in pg.get_by_role("option").all()]
    ok(opts == ["All rooms", "Kitchen (3)", "Hall (1)"], f"the rooms with files are listed with their counts {opts}")
    pg.get_by_role("option", name="Kitchen (3)").click(); settle(pg, 2.5)
    ok(pn.get_by_text("3 files in Kitchen").count() == 1 and pn.get_by_role("button", name="☆ Star").count() == 3, "choosing a room shows only that room")

    # ---- star one
    pn.get_by_role("button", name="☆ Star").first.click(); settle(pg, 3)
    r = rows("photos")
    ok(sum(1 for x in r if x.get("fav")) == 2 and pn.get_by_role("button", name="★ Starred").count() == 1, "a tap stars a file and it is saved")
    pn.get_by_text("★ Starred (2)").click(); settle(pg, 2.5)
    ok(pn.get_by_text("1 file in Kitchen").count() == 1 and pn.get_by_role("button", name="★ Starred").count() == 1, "Starred shows only the starred files in that room")
    pn.get_by_role("button", name="★ Starred").first.click(); settle(pg, 3)
    ok(sum(1 for x in rows("photos") if x.get("fav")) == 1 and pn.get_by_text("Nothing starred here yet").count() == 1, "a second tap takes the star off")

    # ---- the video
    pn.get_by_text("Videos (1)").click(); settle(pg, 2.5)
    ok(pn.get_by_text("1 file in Kitchen").count() == 1, "Videos shows only video")
    pn.get_by_role("button", name="Play", exact=True).click(); settle(pg, 3)
    ok(pn.locator("video").count() == 1 and broken(pg) == 0, "Play opens it in a player")

    # ---- move, then remove
    pn.get_by_text("Everything", exact=True).click(); settle(pg, 2)
    pn.get_by_text("Move a file to another room, or remove it").click(); settle(pg, 1.5)
    fix = pn.locator('[data-testid="stForm"]').last
    choose(pg, fix.locator('[data-testid="stSelectbox"]').first, "Hall")
    fix.get_by_role("button", name="Save", exact=True).click(); settle(pg, 4)
    r = rows("photos")
    ok(sum(1 for x in r if x["area"] == "Hall") == 2 and len(r) == 4, "a file is moved to another room")
    pn = panel(pg).locator('[role="tabpanel"]:visible').first
    ok(pn.get_by_text("2 files in Kitchen").count() == 1 and broken(pg) == 0, "and the room it left shows one fewer")
    fix = pn.locator('[data-testid="stForm"]').last
    fix.get_by_text("Remove this file from the job for good").click(); time.sleep(.4)
    fix.get_by_role("button", name="Save", exact=True).click(); settle(pg, 4)
    dbg = [len(rows("photos")), pn.locator('[data-testid="stAlert"]').all_inner_texts(), pn.locator('[data-testid="stCaptionContainer"]').all_inner_texts()[:4]]
    ok(len(rows("photos")) == 3 and pn.get_by_text("1 file in Kitchen").count() == 1 and broken(pg) == 0, f"a file is removed for good {dbg}")

    # ---- still there after loading again, and on the phone
    reload_saved(pg)
    pn = page_(pg, "Field", "Photos")
    ok(pn.get_by_text("3 files", exact=False).count() >= 1 and pn.get_by_text("★ Starred (1)").count() == 1, "the rooms and the star are there after loading again")
    pg.locator('[data-testid="stPopover"]').filter(has_text="Menu").locator("button").first.click(); time.sleep(1)
    pg.get_by_role("button", name="Phone mode").click(); settle(pg, 4)
    pg.set_viewport_size({"width": 390, "height": 844}); settle(pg, 2)
    pg.get_by_role("button", name="Photo", exact=True).click(); settle(pg, 2.5)
    pg.locator('input[type="file"]').first.set_input_files(["/tmp/t82_0.jpg", "/tmp/t82_1.jpg", "/tmp/t82_walk.mp4"]); settle(pg, 2.5)
    choose(pg, pg.locator('[data-testid="stForm"] [data-testid="stSelectbox"]').first, "Laundry")
    pg.get_by_text("Star these as important").click(); time.sleep(.4)
    pg.get_by_role("button", name="Save", exact=True).click(); settle(pg, 6)
    r = [x for x in rows("photos") if x["area"] == "Laundry"]
    ok(len(r) == 3 and all(x.get("fav") for x in r) and sum(1 for x in r if x.get("kind") == "video") == 1 and pg.get_by_text("3 files saved to Laundry.").count() == 1,
       "on the phone a batch of photographs and video is filed under a room and starred")
    ok(broken(pg) == 0, "nothing broke")
    b.close()
print("FAILED" if bad else "ALL PASSED", bad)
