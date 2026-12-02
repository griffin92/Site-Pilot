from drive import *
import re, json
open("/tmp/sp_fake_names", "w").write("E-101 - POWER PLAN")
truth = json.load(open(f"{S}/testset8.json"))
for name, vp, touch in (("laptop", {"width":1536,"height":900}, False), ("phone", {"width":390,"height":844}, True)):
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_context(viewport=vp, color_scheme="dark", has_touch=touch).new_page()
        open_project(pg, name=f"Pal-{name}", pdf=f"{S}/testset8.pdf")
        pg.get_by_role("button", name=re.compile("Index 1 sheet")).click(); settle(pg,5)
        IF = 'iframe[title="sp_viewer.sp_plan_viewer"]'; fr = pg.frame_locator(IF)
        fr.locator('button[data-tool="track"]').click(); time.sleep(.5)
        bar, tb = fr.locator("#bar").bounding_box(), fr.locator("#trackbar").bounding_box()
        print(name, "| toolbar bottom", round(bar["y"] + bar["height"]), "| palette top", round(tb["y"]), "| overlaps toolbar:", tb["y"] < bar["y"] + bar["height"], "| palette fits width:", tb["x"] + tb["width"] <= vp["width"] + 1)
        fr.locator('button[data-tm="add"]').click(); time.sleep(.2)
        ib = pg.locator(IF).bounding_box()
        (pg.touchscreen.tap if touch else pg.mouse.click)(ib["x"] + ib["width"]/2, ib["y"] + ib["height"]*0.6); time.sleep(.5)
        fr.locator('button[data-tm="mark"]').click(); time.sleep(.2)
        (pg.touchscreen.tap if touch else pg.mouse.click)(ib["x"] + ib["width"]/2, ib["y"] + ib["height"]*0.6); time.sleep(.5)
        print("   add then mark by", "tap" if touch else "click", "->", fr.locator("#tlegend").inner_text().replace("\n"," "))
        pg.locator(IF).screenshot(path=f"{S}/p5_{name}.png"); b.close()
