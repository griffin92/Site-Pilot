"""Full screen: the viewer covers the page, sheets can be stepped from inside it, Esc is layered."""
from drive import *
import re, json, os
def exc(pg, tag):
    e = pg.locator('[data-testid="stException"]')
    if e.count(): print(f"!! EXCEPTION at {tag}:", e.first.inner_text()[:1500])
    if pg.get_by_text("hit a problem").count(): print(f"!! SECTION PROBLEM at {tag}:", pg.locator("code").first.inner_text()[-1500:])
def nruns(): return sum(1 for l in open("/tmp/sp_timing.log") if l.startswith("TOTAL"))
IF = 'iframe[title="sp_viewer.sp_plan_viewer"]'
COVER = """() => { const f = document.querySelector('iframe[title="sp_viewer.sp_plan_viewer"]'); const r = f.getBoundingClientRect();
  const W = innerWidth, H = innerHeight, pts = [[6,6],[150,300],[W/2,30],[W-6,6],[W-6,H-6],[6,H-6],[W/2,H/2]];
  return { rect: [r.left, r.top, r.width, r.height].map(Math.round), win: [W, H],
           on_top: pts.every(q => document.elementFromPoint(q[0], q[1]) === f), native: !!document.fullscreenElement,
           html: document.documentElement.getAttribute('data-sp-full'), freed: document.querySelectorAll('[data-sp-free]').length }; }"""
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_context(viewport={"width":1536,"height":900}, color_scheme="dark").new_page()
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    open_project(pg, name="Full", pdf=f"{S}/testset.pdf")
    pg.get_by_role("button", name=re.compile("Index 6 sheets")).click(); settle(pg,5); exc(pg,"index")
    fr = pg.frame_locator(IF)
    F = lambda: [x for x in pg.frames if "sp_plan_viewer" in x.url][0]
    stage = lambda: F().evaluate("() => { const r = document.getElementById('stage').getBoundingClientRect(); return [r.left, r.top, r.width, r.height].map(Math.round) }")
    def at(fx, fy):
        ib = pg.locator(IF).bounding_box(); r = stage(); return ib["x"] + r[0] + fx * r[2], ib["y"] + r[1] + fy * r[3]
    hint = lambda: fr.locator("#hint").inner_text()[:80]
    before = pg.evaluate(COVER); print("before:", before, "| stage", stage())
    pg.screenshot(path=f"{S}/fs0_before.png")
    fr.locator("#fullbtn").click(); time.sleep(1.0)
    c = pg.evaluate(COVER); print("full:  ", c, "| stage", stage(), "| wrap h", F().evaluate("() => document.getElementById('wrap').clientHeight"))
    print("   button:", fr.locator("#fullbtn").inner_text().strip(), "| hint:", hint())
    print("   sheet list in the bar:", fr.locator("#fsel option").count(), "sheets, on", fr.locator("#fsel option:checked").inner_text()[:40], "|", fr.locator("#fpos").inner_text())
    pg.screenshot(path=f"{S}/fs1_full.png")
    # ---- step through sheets without leaving
    fr.locator("#fnext").click(); settle(pg, 2); exc(pg, "next")
    print("next ->", fr.locator("#fsel option:checked").inner_text()[:40], "|", fr.locator("#fpos").inner_text(), "| still covering:", pg.evaluate(COVER)["on_top"])
    fr.locator("#fsel").select_option(index=4); settle(pg, 2)
    print("picked 5th ->", fr.locator("#fsel option:checked").inner_text()[:40], "|", fr.locator("#fpos").inner_text(), "| covering:", pg.evaluate(COVER)["on_top"])
    fr.locator("#wrap").focus(); pg.keyboard.press("PageUp"); settle(pg, 2)
    print("Page Up ->", fr.locator("#fsel option:checked").inner_text()[:40], "| page's own picker agrees:", (pg.locator('[data-testid="stSelectbox"]').first.text_content() or "")[:40])
    # ---- work in full screen: a measurement, Esc cancels a half-drawn one and stays
    fr.locator('button[data-tool="len"]').click(); time.sleep(.3)
    if fr.locator("#menu").is_visible(): fr.locator("#menu").get_by_text(re.compile(r'^1/4" = 1')).first.click(); time.sleep(.4); fr.locator('button[data-tool="len"]').click(); time.sleep(.3)
    pg.mouse.click(*at(.3, .4)); time.sleep(.3); pg.keyboard.press("Escape"); time.sleep(.5)
    print("Esc with a line half drawn -> still full:", pg.evaluate(COVER)["on_top"], "| html flag:", pg.evaluate(COVER)["html"])
    # ---- a punch pin: the page's dialog has to come up over the drawing
    fr.locator('button[data-tool="pin"]').click(); time.sleep(.3); pg.mouse.click(*at(.5, .5)); settle(pg, 2)
    dlg = pg.locator('[role="dialog"]')
    if dlg.count():
        bb = dlg.first.bounding_box(); top = pg.evaluate("(q) => { const e = document.elementFromPoint(q[0], q[1]); return e.tagName === 'IFRAME' ? 'FRAME' : 'dialog content'; }", [bb["x"] + bb["width"]/2, bb["y"] + 40])
        print("punch dialog in full screen: shown, on top is:", top, "| z:", pg.evaluate("() => { let e = document.querySelector('[role=dialog]'); while (e && getComputedStyle(e).zIndex === 'auto') e = e.parentElement; return e ? getComputedStyle(e).zIndex : null }"))
        pg.screenshot(path=f"{S}/fs2_dialog.png"); pg.keyboard.press("Escape"); settle(pg, 2)
    else: print("!! no punch dialog")
    print("after closing the dialog -> still full:", pg.evaluate(COVER)["on_top"])
    # ---- zoomed in: what was in the middle stays in the middle
    fr.locator('button[data-tool="pan"]').click(); time.sleep(.2)
    x, y = at(.7, .3); pg.mouse.move(x, y); [pg.mouse.wheel(0, -300) for _ in range(6)]; time.sleep(.5)
    mid = lambda: F().evaluate("() => { const w = document.getElementById('wrap'), r = document.getElementById('stage').getBoundingClientRect(), b = document.getElementById('bar').offsetHeight; return [(w.clientWidth/2 - r.left)/r.width, ((b + w.clientHeight)/2 - r.top)/r.height].map(v => Math.round(v*1000)/1000) }")
    m1 = mid(); a0 = nruns(); time.sleep(6); print("idle re-runs while full:", nruns() - a0)
    fr.locator("#wrap").focus(); pg.keyboard.press("Escape"); time.sleep(1.2)
    c = pg.evaluate(COVER); print("Esc with nothing in hand -> left:", c["html"] is None, c, "| centre before/after:", m1, mid())
    pg.screenshot(path=f"{S}/fs3_back.png")
    print("   frame back to", c["rect"], "vs before", before["rect"])
    pg.keyboard.press("Shift+F"); time.sleep(1); print("Shift+F -> full:", pg.evaluate(COVER)["on_top"], "| centre:", mid())
    # ---- the browser's own Esc (it never reaches the page): simulated by dropping native full screen
    nat = pg.evaluate(COVER)["native"]; print("browser full screen engaged:", nat)
    if nat:
        fr.locator('button[data-tool="len"]').click(); time.sleep(.3); pg.mouse.click(*at(.72, .32)); time.sleep(.3)
        pg.evaluate("() => document.exitFullscreen()"); time.sleep(.8)
        c = pg.evaluate(COVER); print("  browser Esc mid-line -> native off:", not c["native"], "| drawing still fills:", c["on_top"])
        pg.keyboard.press("Escape"); time.sleep(.4); print("  next Esc cancels the line, still fills:", pg.evaluate(COVER)["on_top"])
        fr.locator("#fullbtn").click(); time.sleep(.8); fr.locator("#fullbtn").click(); time.sleep(1)
        pg.evaluate("() => document.exitFullscreen()"); time.sleep(.8)
        c = pg.evaluate(COVER); print("  browser Esc with nothing half done -> left altogether:", c["html"] is None and not c["on_top"], "| tool kept:", fr.locator("button.t.on[data-tool]").get_attribute("data-tool"))
    else:
        fr.locator("#fullbtn").click(); time.sleep(.8)
    # ---- a photo needs the panel under the drawing
    if pg.evaluate(COVER)["html"] is None: fr.locator("#fullbtn").click(); time.sleep(.8)
    fr.locator('button[data-tool="track"]').click(); time.sleep(.4); fr.locator("#tlayer").select_option("elec"); time.sleep(.3)
    fr.locator('button[data-tm="add"]').click(); pg.mouse.click(*at(.4, .6)); time.sleep(.4)
    fr.locator('button[data-tm="photo"]').click(); pg.mouse.click(*at(.4, .6)); settle(pg, 2)
    c = pg.evaluate(COVER); print("photo on a marker -> left full screen:", c["html"] is None, "| hint:", hint(), "| panel on the page:", pg.get_by_text(re.compile("Photos? (of|for)|Add a photo", re.I)).count() > 0)
    exc(pg, "end"); print("leftovers on the page:", pg.evaluate("() => [document.querySelectorAll('[data-sp-free]').length, document.querySelectorAll('[data-sp-full]').length]"))
    print("errors", errs[:4]); b.close()
    # ---- a tablet: touch, no browser full screen, the drawing still takes the screen
    ctx = b if False else None
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_context(viewport={"width":820,"height":1180}, has_touch=True, is_mobile=True, color_scheme="dark").new_page()
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(URL); settle(pg,3); pg.get_by_role("button", name="Open project").click(); settle(pg,2)
    pg.get_by_role("button", name="Load saved drawings").click(); settle(pg,6)
    pg.get_by_role("tab", name="Plan Room").first.click(); settle(pg,3)
    fr = pg.frame_locator(IF); fr.locator("#fullbtn").tap(); time.sleep(1.2)
    c = pg.evaluate(COVER); print("tablet 820x1180 touch:", c)
    pg.screenshot(path=f"{S}/fs4_tablet.png")
    fr.locator("#fnext").tap(); settle(pg, 2); print("   next ->", fr.locator("#fsel option:checked").inner_text()[:40], "| covering:", pg.evaluate(COVER)["on_top"])
    fr.locator("#fullbtn").tap(); time.sleep(1); print("   button again -> left:", pg.evaluate(COVER)["html"] is None)
    print("errors", errs[:4]); b.close()
