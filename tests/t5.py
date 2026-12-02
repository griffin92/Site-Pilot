from drive import *
from PIL import Image
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width":1500,"height":900}, color_scheme="dark")
    pg.goto(URL); settle(pg,3); pg.screenshot(path=f"{S}/v_gate.png"); pg.close()
    pg = b.new_page(viewport={"width":1180,"height":820}, color_scheme="light")
    open_project(pg); pg.get_by_role("button", name="Index 6 sheets").click(); settle(pg,4)
    fr = pg.frame_locator('iframe[title="sp_viewer.sp_plan_viewer"]'); f = [x for x in pg.frames if "sp_plan_viewer" in x.url][0]
    fr.locator("#scalebtn").click(); time.sleep(.3); fr.locator("#menu .opt", has_text='1/4" = 1\'-0"').first.click(); time.sleep(.4)
    fr.locator('button[data-tool="area"]').click()
    def click(x_in, y_in):
        r = f.evaluate("() => { const r = document.getElementById('stage').getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }")
        fr.locator("#wrap").click(position={"x": r[0] + x_in/36*r[2], "y": r[1] + y_in/24*r[3]})
    click(4,10); click(14,10); click(14,16)
    r = f.evaluate("() => { const r = document.getElementById('stage').getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }")
    fr.locator("#wrap").hover(position={"x": r[0] + 6/36*r[2], "y": r[1] + 17/24*r[3]}); time.sleep(.3)
    pg.screenshot(path=f"{S}/v_light.png")
    sb = pg.locator('section[data-testid="stSidebar"]'); sb.get_by_role("tab", name="Scan").click(); settle(pg,1)
    pg.screenshot(path=f"{S}/v_light_scan.png", clip={"x":0,"y":0,"width":300,"height":820})
    b.close()
a = Image.open(f"{S}/v_gate.png"); a = a.resize((int(a.width*0.6), int(a.height*0.6))); a.save(f"{S}/v_gate_s.png")
