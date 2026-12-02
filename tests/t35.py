"""Pre-cover check, names, rooms, areas, photos, by-room, pace, report."""
from drive import *
import re, json, os, subprocess
open("/tmp/sp_fake_names", "w").write("A-111 - PARTITION PLAN")
def exc(pg, tag):
    e = pg.locator('[data-testid="stException"]')
    if e.count(): print(f"!! EXCEPTION at {tag}:", e.first.inner_text()[:1500])
    if pg.get_by_text("hit a problem").count(): print(f"!! SECTION PROBLEM at {tag}:", pg.locator("code").first.inner_text()[-1500:])
def db(col): return list(json.load(open("/tmp/sp_fake_fb/db.json")).get(col, {}).values())
def track(): return [t for v in db("markups") for t in json.loads(v.get("state_json") or "{}").get("track", [])]
def nruns(): return sum(1 for l in open("/tmp/sp_timing.log") if l.startswith("TOTAL"))
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_context(viewport={"width":1536,"height":900}, color_scheme="dark", accept_downloads=True).new_page()
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    open_project(pg, name="Cover2", pdf=f"{S}/testset9.pdf")
    pg.get_by_role("button", name=re.compile("Index 1 sheet")).click(); settle(pg,5); exc(pg,"index")
    IF = 'iframe[title="sp_viewer.sp_plan_viewer"]'; fr = pg.frame_locator(IF); main = pg.locator('[data-testid="stMain"]')
    F = lambda: [x for x in pg.frames if "sp_plan_viewer" in x.url][0]
    def at(x_in, y_in):
        ib = pg.locator(IF).bounding_box(); r = F().evaluate("() => { const r = document.getElementById('stage').getBoundingClientRect(); return [r.left, r.top, r.width] }")
        return ib["x"] + r[0] + x_in * r[2] / 36, ib["y"] + r[1] + y_in * r[2] / 36
    legend = lambda: fr.locator("#tlegend").inner_text().replace("\n", " ")
    mode = lambda m: (fr.locator(f'button[data-tm="{m}"]').click(), time.sleep(.25))
    layer = lambda l: (fr.locator("#tlayer").select_option(l), time.sleep(.3))
    # an inspection list first, so the gate has something to say
    pg.get_by_role("tab", name="Inspections").first.click(); settle(pg,2)
    main.get_by_role("button", name=re.compile("Add the usual list")).click(); settle(pg,4); exc(pg,"seed")
    pg.get_by_role("tab", name="Plan Room").first.click(); settle(pg,3)
    fr.locator('button[data-tool="track"]').click(); time.sleep(.5)
    fr.locator("#tlayer").select_option("wall"); time.sleep(.3); fr.locator('button[data-tm="find"]').click(); time.sleep(.3)
    pg.mouse.click(*at(24, 10)); time.sleep(.6)                               # no scale yet: the scale menu opens
    fr.get_by_text('1/4" = 1\'-0"', exact=True).first.click(); time.sleep(.5)
    fr.locator('button[data-tool="track"]').click(); time.sleep(.5)
    print("layers:", fr.locator("#tlayer option").all_inner_texts())
    # ---- walls, and two devices on the kitchen wall that are not roughed in
    layer("wall"); mode("find"); pg.mouse.click(*at(24, 10)); settle(pg, 8); exc(pg,"find walls")
    layer("elec"); mode("add"); pg.mouse.click(*at(15, 8.12)); time.sleep(.2); pg.mouse.click(*at(19, 7.9)); time.sleep(.2); pg.mouse.click(*at(26.5, 12)); time.sleep(.3)
    # ---- who is marking
    fr.locator("#twho").click(); time.sleep(.4); fr.locator("#aski").fill("Taylor"); fr.locator("#asky").click(); time.sleep(.4)
    print("name button:", fr.locator("#twho").inner_text())
    # ---- the kitchen wall up to the stage that covers it
    layer("wall"); mode("mark")
    for _ in range(2): pg.mouse.click(*at(18, 8.0)); time.sleep(.2)
    pg.mouse.click(*at(18, 8.0)); time.sleep(.6)
    print("pre-cover check shown:", fr.locator("#ask").is_visible(), "|", fr.locator("#askt").inner_text())
    for t in fr.locator("#askl li").all_inner_texts(): print("     -", t)
    pg.locator(IF).screenshot(path=f"{S}/c1_precover.png")
    fr.locator("#askn").click(); time.sleep(.4); settle(pg, 2)
    print("after 'Not yet':", legend())
    pg.mouse.click(*at(18, 8.0)); time.sleep(.5); fr.locator("#asky").click(); time.sleep(.4); settle(pg, 3)
    w = [t for t in track() if t["l"] == "wall" and t["s"] == 3]
    print("after 'Close it in anyway':", legend(), "| stored:", [(t["s"], t.get("by"), t.get("open")) for t in w])
    # a wall with nothing near it and no inspections outstanding? (inspections are, so it still asks) -- step back instead
    # ---- a room, then a ceiling from it
    layer("room"); print("room palette:", fr.locator('#trackbar button:visible').all_inner_texts())
    mode("add")
    for q in ((10.1, 8.1), (21.9, 8.1), (21.9, 13.9), (10.1, 13.9)): pg.mouse.click(*at(*q)); time.sleep(.2)
    pg.keyboard.press("Enter"); time.sleep(.5); fr.locator("#aski").fill("Kitchen 002"); fr.locator("#asky").click(); time.sleep(.5); settle(pg, 2)
    print("rooms:", legend())
    layer("ceil"); print("ceiling palette:", fr.locator('#trackbar button:visible').all_inner_texts())
    fr.locator("#troom").click(); time.sleep(.5); print("from rooms:", legend(), "(11.8 x 5.8 in at 1/4 in = 47.2 x 23.2 ft = 1,095 SF)")
    mode("mark"); pg.mouse.click(*at(16, 11)); time.sleep(.3); settle(pg, 3); print("ceiling marked:", legend())
    # ---- a photo on the long wall at x = 24
    layer("wall"); mode("photo"); pg.mouse.click(*at(24, 10)); settle(pg, 4); exc(pg,"photo pick")
    print("photo panel:", [t.replace("\n"," ")[:70] for t in main.locator('[data-testid="stMarkdownContainer"]:visible p').all_inner_texts() if "Photos" in t])
    main.locator('[data-testid="stFileUploader"]').filter(has_text="Add a photo").locator('input[type="file"]').set_input_files(f"{S}/wallphoto.jpg"); settle(pg, 3)
    main.get_by_role("button", name="Save photo").click(); settle(pg, 4); exc(pg,"photo save")
    print("after saving:", [t.replace("\n"," ")[:70] for t in main.locator('[data-testid="stMarkdownContainer"]:visible p').all_inner_texts() if "Photos" in t], "| stored photos:", len(db("track_photos")))
    main.get_by_role("button", name="Done").click(); settle(pg, 3)
    # that wall, taken to the covering stage: the photo line must be gone, the devices line too (none near it)... one is (26.5,12) -> not within 18 in
    fr.locator('button[data-tool="track"]').click() if not fr.locator("#trackbar").is_visible() else None; time.sleep(.3)
    layer("wall"); mode("mark")
    for _ in range(3): pg.mouse.click(*at(24, 10)); time.sleep(.25)
    time.sleep(.4); print("second wall's check:", [t for t in fr.locator("#askl li").all_inner_texts() if "photo" in t.lower() or "device" in t.lower()] or "no photo or device lines (inspections only)", "| lines:", fr.locator("#askl li").count())
    fr.locator("#askn").click(); time.sleep(.4)
    pg.locator(IF).screenshot(path=f"{S}/c2_all.png")
    settle(pg, 2); a0 = nruns(); time.sleep(6); print("idle re-runs:", nruns() - a0)
    # ---- progress: by room, pace, report
    pg.get_by_role("tab", name="Progress").first.click(); settle(pg, 3); exc(pg, "progress")
    print("pace:", [t[:150] for t in main.locator('[data-testid="stMarkdownContainer"]:visible li').all_inner_texts() if "a day" in t or "all of it" in t][:3])
    pg.screenshot(path=f"{S}/c3_progress.png", full_page=True)
    main.get_by_role("button", name="Build the report").click(); settle(pg, 8); exc(pg, "report")
    with pg.expect_download() as d: main.get_by_role("button", name=re.compile(r"Download \(PDF\)")).click()
    path = d.value.path(); txt = subprocess.run(["pdftotext", "-layout", path, "-"], capture_output=True, text=True).stdout
    info = subprocess.run(["pdfinfo", path], capture_output=True, text=True).stdout
    print("report:", os.path.getsize(path) // 1024, "KB,", re.search(r"Pages:\s+(\d+)", info).group(1), "pages")
    for l in [l.strip()[:120] for l in txt.splitlines() if l.strip()][:22]: print("     |", l)
    subprocess.run(["pdftoppm", "-r", "55", "-png", path, f"{S}/c4_report"])
    pg.get_by_role("tab", name="Today").first.click(); settle(pg, 3); exc(pg, "today")
    print("today:", [t[:150] for t in main.locator('li:visible').all_inner_texts() if "Walls" in t or "Ceilings" in t])
    print("errors", errs[:4]); b.close()
os.remove("/tmp/sp_fake_names")
