"""The split pane's toolbar on a phone."""
from drive import *
IF = 'iframe[title="sp_viewer.sp_plan_viewer"]'
with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(**p.devices["iPhone 13"], color_scheme="dark"); pg = ctx.new_page()
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(URL); settle(pg,3); pg.locator(".st-key-open_proj button").tap(); settle(pg,2)
    pg.get_by_role("button", name="Load saved drawings").tap(); settle(pg,5)
    pg.get_by_role("tab", name="Plan Room").first.tap(); settle(pg, 3)
    fr = pg.frame_locator(IF); pg.locator(IF).scroll_into_view_if_needed(); time.sleep(.5)
    fr.locator("#splitbtn").tap(); settle(pg, 4)
    f = [x for x in pg.frames if "sp_plan_viewer" in x.url][0]
    print("phone: pane", fr.locator("#ref").is_visible(), "| sheet:", fr.locator("#refsel option:checked").inner_text()[:28])
    print("pane toolbar:", f.evaluate("() => { const b = document.getElementById('refbar'), w = document.getElementById('wrap'); return { bar: [b.scrollWidth, b.clientWidth, b.offsetHeight], wrap: w.clientWidth, kids: Array.from(b.children).map(e => (e.id || e.tagName) + ':' + Math.round(e.getBoundingClientRect().right)) } }"))
    pg.locator(IF).scroll_into_view_if_needed(); time.sleep(.5); pg.locator(IF).screenshot(path=f"{S}/split_phone.png"); print("errors", errs[:3]); b.close()
