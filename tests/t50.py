"""Markups can be dragged: the whole thing, an arrow's end, a cloud's corner. Undo and Esc put it back."""
from drive import *
import re, json
IF = 'iframe[title="sp_viewer.sp_plan_viewer"]'
def mk():
    out = {}
    for v in json.load(open("/tmp/sp_fake_fb/db.json")).get("markups", {}).values():
        for m in json.loads(v["state_json"]).get("mk", []): out[m["t"]] = m["pts"]
    return out
r2 = lambda pts: [[round(v, 2) for v in p] for p in pts]
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_context(viewport={"width":1536,"height":900}, color_scheme="dark").new_page()
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    open_project(pg, name="Moves", pdf=f"{S}/testset10.pdf")       # a 36 x 24 sheet
    pg.get_by_role("button", name=re.compile("Index 1 sheet")).click(); settle(pg,5)
    fr = pg.frame_locator(IF); F = lambda: [x for x in pg.frames if "sp_plan_viewer" in x.url][0]
    def at(x_in, y_in):
        ib = pg.locator(IF).bounding_box(); r = F().evaluate("() => { const r = document.getElementById('stage').getBoundingClientRect(); return [r.left, r.top, r.width] }")
        return ib["x"] + r[0] + x_in * r[2] / 36, ib["y"] + r[1] + y_in * r[2] / 36
    stage = lambda: F().evaluate("() => { const r = document.getElementById('stage').getBoundingClientRect(); return [Math.round(r.left), Math.round(r.top)] }")
    hint = lambda: fr.locator("#hint").inner_text()[:70]
    def drag(a, b_, steps=6, release=True):
        pg.mouse.move(*at(*a)); pg.mouse.down(); time.sleep(.1)
        for i in range(1, steps + 1): pg.mouse.move(*at(a[0] + (b_[0] - a[0]) * i / steps, a[1] + (b_[1] - a[1]) * i / steps)); time.sleep(.03)
        if release: pg.mouse.up(); time.sleep(.3)
    fr.locator('button[data-tool="mk"]').click(); time.sleep(.4)
    fr.locator('button[data-mk="cloud"]').click(); pg.mouse.click(*at(6, 14)); time.sleep(.2); pg.mouse.click(*at(12, 19)); time.sleep(.4); fr.locator("#aski").fill("Cloud"); fr.locator("#asky").click(); time.sleep(.4)
    fr.locator('button[data-mk="arrow"]').click(); pg.mouse.click(*at(26, 6)); time.sleep(.2); pg.mouse.click(*at(22, 10)); time.sleep(.4); fr.locator("#asky").click(); time.sleep(.4)
    fr.locator('button[data-mk="text"]').click(); pg.mouse.click(*at(20, 16)); time.sleep(.4); fr.locator("#aski").fill("Move me"); pg.keyboard.press("Enter"); time.sleep(.4)
    settle(pg, 2); m0 = mk(); print("made:", {k: r2(v) for k, v in m0.items()})
    fr.locator('button[data-mk="move"]').click(); time.sleep(.2); print("hint:", hint())
    # the note, whole
    drag((20.4, 16.15), (25.4, 19.15)); settle(pg, 2); m1 = mk(); print("note dragged +5, +3 ->", r2(m1["text"]), "| cloud and arrow untouched:", m1["cloud"] == m0["cloud"] and m1["arrow"] == m0["arrow"])
    # the arrow's head only
    drag((22, 10), (18, 12)); settle(pg, 2); m2 = mk(); print("arrow head to (18,12) ->", r2(m2["arrow"]), "| tail stayed:", m2["arrow"][0] == m0["arrow"][0])
    # the arrow by its middle
    mid = [(m2["arrow"][0][0] + m2["arrow"][1][0]) / 2, (m2["arrow"][0][1] + m2["arrow"][1][1]) / 2]
    drag(mid, (mid[0] + 2, mid[1] - 1)); settle(pg, 2); m3 = mk(); print("arrow by the middle +2, -1 ->", r2(m3["arrow"]))
    # the cloud: a corner, then the body
    drag((12, 19), (15, 21)); settle(pg, 2); m4 = mk(); print("cloud corner (12,19) to (15,21) ->", r2(m4["cloud"]), "| opposite corner stayed:", m4["cloud"][0] == m0["cloud"][0])
    drag((9, 16), (11, 13)); settle(pg, 2); m5 = mk(); print("cloud by the body +2, -3 ->", r2(m5["cloud"]))
    pg.screenshot(path=f"{S}/move1.png")
    # undo twice
    fr.locator("#wrap").focus(); pg.keyboard.press("Control+z"); time.sleep(.3); settle(pg, 2); print("undo ->", r2(mk()["cloud"]), "==", r2(m4["cloud"]))
    pg.keyboard.press("Control+z"); time.sleep(.3); settle(pg, 2); print("undo ->", r2(mk()["cloud"]), "==", r2(m0["cloud"]))
    # off the sheet: stays on it
    drag((25.6, 19.15), (45, 30)); settle(pg, 2); print("note dragged far off the sheet ->", r2(mk()["text"]), "(sheet is 36 x 24)")
    # Esc mid-drag
    before = mk()["text"]; drag((35.8, 23.9), (30, 20), release=False); pg.keyboard.press("Escape"); time.sleep(.2); pg.mouse.up(); settle(pg, 2); print("Esc mid-drag -> unchanged:", mk()["text"] == before)
    # empty space still pans; a plain click says how
    s0 = stage(); drag((30, 4), (28, 5)); print("drag on empty sheet pans:", stage() != s0, "| markups unchanged:", mk()["text"] == before)
    cx = mk()["cloud"]; pg.mouse.click(*at((cx[0][0] + cx[1][0]) / 2, (cx[0][1] + cx[1][1]) / 2)); time.sleep(.3); print("click without dragging ->", hint())
    # other modes still work after moving
    fr.locator('button[data-mk="edit"]').click(); pg.mouse.click(*at((cx[0][0] + cx[1][0]) / 2, (cx[0][1] + cx[1][1]) / 2)); time.sleep(.4); print("Edit text still opens:", fr.locator("#askt").inner_text(), repr(fr.locator("#aski").input_value())); fr.locator("#askn").click()
    print("errors", errs[:3]); b.close()
