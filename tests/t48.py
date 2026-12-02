"""Edit the words on a markup, and the label on a finish area, without remaking them."""
from drive import *
import re, json
IF = 'iframe[title="sp_viewer.sp_plan_viewer"]'
def exc(pg, tag):
    if pg.locator('[data-testid="stException"]').count(): print(f"!! EXCEPTION at {tag}:", pg.locator('[data-testid="stException"]').first.inner_text()[:1200])
def saved():
    out = []
    for v in json.load(open("/tmp/sp_fake_fb/db.json")).get("markups", {}).values():
        s_ = json.loads(v["state_json"]); out += [("mk", m["t"], m.get("text"), m["id"]) for m in s_.get("mk", [])] + [("finish", t.get("f"), t.get("tag"), t["id"]) for t in s_.get("track", []) if t.get("f")]
    return out
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_context(viewport={"width":1536,"height":900}, color_scheme="dark").new_page()
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    open_project(pg, name="Edits", pdf=f"{S}/testset10.pdf")
    pg.get_by_role("button", name=re.compile("Index 1 sheet")).click(); settle(pg,5); exc(pg,"index")
    fr = pg.frame_locator(IF); F = lambda: [x for x in pg.frames if "sp_plan_viewer" in x.url][0]
    def at(x_in, y_in):
        ib = pg.locator(IF).bounding_box(); r = F().evaluate("() => { const r = document.getElementById('stage').getBoundingClientRect(); return [r.left, r.top, r.width] }")
        return ib["x"] + r[0] + x_in * r[2] / 36, ib["y"] + r[1] + y_in * r[2] / 36
    hint = lambda: fr.locator("#hint").inner_text()[:80]
    # ---- markups
    fr.locator('button[data-tool="mk"]').click(); time.sleep(.4)
    fr.locator('button[data-mk="text"]').click(); pg.mouse.click(*at(20, 12)); time.sleep(.4); fr.locator("#aski").fill("Verfy with archtect"); pg.keyboard.press("Enter"); time.sleep(.5)
    fr.locator('button[data-mk="cloud"]').click(); pg.mouse.click(*at(6, 15)); time.sleep(.2); pg.mouse.click(*at(11, 19)); time.sleep(.4); fr.locator("#asky").click(); time.sleep(.5)
    settle(pg, 2); print("made:", [(a, b_, c) for a, b_, c, _ in saved()])
    ids = [i for *_, i in saved()]
    fr.locator('button[data-mk="edit"]').click(); time.sleep(.2); print("hint:", hint())
    pg.mouse.click(*at(30, 20)); time.sleep(.4); print("click on nothing ->", hint())
    pg.mouse.click(*at(20.3, 12.1)); time.sleep(.5); print("click the note -> asks:", fr.locator("#askt").inner_text(), "| box holds:", repr(fr.locator("#aski").input_value()))
    fr.locator("#aski").fill("Verify with architect"); pg.keyboard.press("Enter"); time.sleep(.5)
    pg.mouse.click(*at(8, 17)); time.sleep(.5); print("click the cloud -> asks:", fr.locator("#askt").inner_text(), "|", fr.locator("#askm").inner_text(), "| box holds:", repr(fr.locator("#aski").input_value()))
    fr.locator("#aski").fill("Tile T-2 here, not T-1"); fr.locator("#asky").click(); time.sleep(.5)
    settle(pg, 2); print("after edits:", [(a, b_, c) for a, b_, c, _ in saved()], "| same items, not remade:", [i for *_, i in saved()] == ids, "| count:", fr.locator("#mkcount").inner_text())
    pg.mouse.click(*at(20.3, 12.1)); time.sleep(.4); fr.locator("#aski").fill(""); fr.locator("#asky").click(); time.sleep(.4); print("blank a note ->", hint())
    pg.mouse.click(*at(8, 17)); time.sleep(.4); fr.locator("#aski").fill("changed my mind"); fr.locator("#askn").click(); time.sleep(.4)
    pg.mouse.click(*at(8, 17)); time.sleep(.4); fr.locator("#aski").fill(""); fr.locator("#asky").click(); time.sleep(.4)
    settle(pg, 2); print("cancel keeps, then blank a cloud ->", [(a, b_, c) for a, b_, c, _ in saved()])
    pg.screenshot(path=f"{S}/edit1.png")
    # ---- a finish label
    fr.locator("#scalebtn").click(); time.sleep(.3); fr.locator("#menu").get_by_text(re.compile(r'^1/4" = 1')).first.click(); time.sleep(.4)
    fr.locator('button[data-tool="track"]').click(); time.sleep(.5); fr.locator("#tlayer").select_option("paint"); time.sleep(.3)
    print("Edit label offered on Finishes:", fr.locator('button[data-tm="label"]').is_visible())
    fr.locator("#ttype").select_option("tile"); time.sleep(.3); fr.locator('button[data-tm="add"]').click(); time.sleep(.2)
    for q in [(14, 6), (18, 6), (18, 9), (14, 9)]: pg.mouse.click(*at(*q)); time.sleep(.18)
    pg.keyboard.press("Enter"); time.sleep(.5); fr.locator("#aski").fill("T-1 bar frnt"); fr.locator("#asky").click(); time.sleep(.5)
    fr.locator('button[data-tm="label"]').click(); time.sleep(.2); print("hint:", hint())
    pg.mouse.click(*at(16, 7.5)); time.sleep(.5); print("click the tile area -> asks:", fr.locator("#askt").inner_text(), "| box holds:", repr(fr.locator("#aski").input_value()))
    fr.locator("#aski").fill("T-2 bar front"); pg.keyboard.press("Enter"); time.sleep(.5); settle(pg, 2)
    print("finish now:", [(b_, c) for a, b_, c, _ in saved() if a == "finish"], "| legend:", fr.locator("#tlegend").inner_text().replace("\n", " ")[:90])
    pg.screenshot(path=f"{S}/edit2.png")
    fr.locator("#tlayer").select_option("elec"); time.sleep(.4); print("on Electrical the button is hidden:", not fr.locator('button[data-tm="label"]').is_visible(), "| mode falls back to:", fr.locator('#trackbar button.on').inner_text())
    print("errors", errs[:3]); b.close()
