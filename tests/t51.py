"""Split: the same sheet twice, any sheet by picking, links still open beside; the pane as its own window."""
from drive import *
import re, json, subprocess
PDF = f"{S}/testset2.pdf"; IF = 'iframe[title="sp_viewer.sp_plan_viewer"]'
def exc(pg, tag):
    if pg.locator('[data-testid="stException"]').count(): print(f"!! EXCEPTION at {tag}:", pg.locator('[data-testid="stException"]').first.inner_text()[:1500])
    if pg.get_by_text("hit a problem").count(): print(f"!! SECTION PROBLEM at {tag}:", pg.locator("code").first.inner_text()[-1500:])
def nruns(): return sum(1 for l in open("/tmp/sp_timing.log") if l.startswith("TOTAL"))
with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(viewport={"width":1536,"height":900}, color_scheme="dark"); pg = ctx.new_page()
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    open_project(pg, name="Split", pdf=PDF); pg.get_by_role("button", name="Index 8 sheets").click(); settle(pg,4)
    fr = pg.frame_locator(IF); F = lambda: [x for x in pg.frames if "sp_plan_viewer" in x.url][0]
    pane = lambda: {"open": fr.locator("#ref").is_visible(), "sheet": fr.locator("#refsel option:checked").inner_text()[:30] if fr.locator("#ref").is_visible() else None, "view": fr.locator("#reflabel").inner_text() if fr.locator("#ref").is_visible() else None}
    mainsheet = lambda: fr.locator("#sheet").inner_text()[:30]
    rv = lambda: F().evaluate("() => document.getElementById('refstage').style.transform")
    mv = lambda: F().evaluate("() => document.getElementById('stage').style.transform")
    fr.locator("#splitbtn").click(); settle(pg, 3); exc(pg, "split")
    print("Split ->", pane(), "| main:", mainsheet(), "| list has", fr.locator("#refsel option").count(), "sheets | hint:", fr.locator("#hint").inner_text()[:60])
    # the two sides move independently
    ib = pg.locator(IF).bounding_box(); rb = fr.locator("#refview").bounding_box(); m0, r0 = mv(), rv()
    pg.mouse.move(rb["x"] + rb["width"] * .7, rb["y"] + rb["height"] * .3); [pg.mouse.wheel(0, -300) for _ in range(5)]; time.sleep(.5)
    print("zoom the right side: right moved", rv() != r0, "| left stayed", mv() == m0, "| right tiles shown:", fr.locator("#refstage img").count())
    pg.screenshot(path=f"{S}/split1.png")
    # pick another sheet by name
    fr.locator("#refsel").select_option(index=5); settle(pg, 3); exc(pg, "pick"); print("picked the 6th ->", pane(), "| main still:", mainsheet())
    a0 = nruns(); time.sleep(4); print("idle re-runs with the pane open:", nruns() - a0)
    # a hyperlink still opens beside
    xml = subprocess.run(["pdftotext","-bbox","-f","1","-l","1",PDF,"-"],capture_output=True).stdout.decode()
    w = [[float(m.group(i)) for i in range(1,5)] for m in re.finditer(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</word>', xml) if m.group(5) == "3/A-501"]
    r = F().evaluate("() => { const r = document.getElementById('stage').getBoundingClientRect(); return [r.left, r.top, r.width, r.height] }")
    pg.mouse.click(ib["x"] + r[0] + (w[0][0] + w[0][2]) / 2 / (36 * 72) * r[2], ib["y"] + r[1] + (w[0][1] + w[0][3]) / 2 / (24 * 72) * r[3]); settle(pg, 3); exc(pg, "link")
    print("clicked the 3/A-501 reference ->", pane(), "| main still:", mainsheet())
    # ---- its own window
    rb = fr.locator("#refview").bounding_box(); pg.mouse.move(rb["x"] + rb["width"] * .5, rb["y"] + rb["height"] * .5); [pg.mouse.wheel(0, -300) for _ in range(3)]; time.sleep(.4)
    with ctx.expect_page() as pp: fr.locator("#refpop").click()
    pop = pp.value; pop.wait_for_function("() => document.querySelectorAll('#stage img').length > 0", timeout=15000); time.sleep(.6)
    perrs = []; pop.on("pageerror", lambda e: perrs.append(str(e)))
    info = lambda: pop.evaluate("() => ({ title: document.title, sheet: document.querySelector('#sel option:checked').textContent.slice(0, 30), imgs: document.querySelectorAll('#stage img').length, note: document.getElementById('note').textContent, sheets: document.querySelectorAll('#sel option').length, t: document.getElementById('stage').style.transform.slice(0, 50) })")
    settle(pg, 3); print("\npopped out ->", info()); print("   main: pane", pane()["open"], "| split button on:", "on" in (fr.locator("#splitbtn").get_attribute("class") or ""), "| hint:", fr.locator("#hint").inner_text()[:60])
    pop.set_viewport_size({"width": 1400, "height": 900}); time.sleep(.4); pop.screenshot(path=f"{S}/split2_popup.png")
    t0 = info()["t"]; pop.mouse.move(700, 500); [pop.mouse.wheel(0, -300) for _ in range(4)]; time.sleep(.5); print("   zoom in the window: moved", info()["t"] != t0, "| pictures on the page:", info()["imgs"])
    pop.mouse.move(700, 500); pop.mouse.down(); pop.mouse.move(600, 430, steps=4); pop.mouse.up(); time.sleep(.3); print("   drag pans:", info()["t"])
    # change sheets from the second window
    a0 = nruns(); pop.locator("#sel").select_option(index=1); time.sleep(.4); print("   pick the 2nd sheet there -> note:", repr(info()["note"]))
    pop.wait_for_function("() => document.getElementById('note').textContent === ''", timeout=20000); settle(pg, 3); exc(pg, "pop pick")
    print("   ->", info(), "| runs it took:", nruns() - a0); a1 = nruns(); time.sleep(4); print("   idle re-runs after:", nruns() - a1, "| main unchanged:", mainsheet(), "| pane still closed:", not pane()["open"])
    # the main window keeps working: measure something
    fr.locator('button[data-tool="mk"]').click(); time.sleep(.3); fr.locator('button[data-mk="text"]').click(); pg.mouse.click(ib["x"] + 400, ib["y"] + 400); time.sleep(.4); fr.locator("#aski").fill("still works"); pg.keyboard.press("Enter"); settle(pg, 2)
    print("main still saves:", [m["text"] for v in json.load(open("/tmp/sp_fake_fb/db.json"))["markups"].values() for m in json.loads(v["state_json"]).get("mk", [])])
    # main window gone
    pg.close(); time.sleep(.5); pop.locator("#sel").select_option(index=3); time.sleep(.6); print("main closed, pick again ->", info()["note"][:80], "| still showing:", info()["sheet"])
    print("errors", errs[:3], perrs[:3]); b.close()
