"""Full screen with a trade filter on, and following a sheet reference while full."""
from drive import *
import re, json
PDF = f"{S}/testset2.pdf"
IF = 'iframe[title="sp_viewer.sp_plan_viewer"]'
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_context(viewport={"width":1536,"height":900}, color_scheme="dark").new_page()
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    open_project(pg, name="Trades", pdf=PDF)
    pg.get_by_role("button", name="Index 8 sheets").click(); settle(pg,4)
    fr = pg.frame_locator(IF); F = lambda: [x for x in pg.frames if "sp_plan_viewer" in x.url][0]
    cur = lambda: fr.locator("#fsel option:checked").inner_text()[:34] + " | " + fr.locator("#fpos").inner_text()
    full = lambda: pg.evaluate("() => document.documentElement.getAttribute('data-sp-full')")
    fr.locator("#fullbtn").click(); time.sleep(1); print("whole set:", fr.locator("#fsel option").count(), "sheets |", cur())
    fr.locator("#wrap").focus(); pg.keyboard.press("Escape"); time.sleep(1)
    pg.locator("button", has_text="A · 3").click(); settle(pg,2)
    fr.locator("#fullbtn").click(); time.sleep(1); print("filter A on:", fr.locator("#fsel option").all_inner_texts(), "|", cur())
    fr.locator("#fnext").click(); settle(pg,2); print("  next:", cur()); fr.locator("#fnext").click(); settle(pg,2); print("  next:", cur(), "| next disabled:", fr.locator("#fnext").is_disabled())
    fr.locator("#fprev").click(); settle(pg,2); fr.locator("#fprev").click(); settle(pg,2); print("  back to:", cur(), "| prev disabled:", fr.locator("#fprev").is_disabled())
    # a sheet reference, clicked while full
    links = F().evaluate("() => 1")
    import subprocess
    xml = subprocess.run(["pdftotext","-bbox","-f","1","-l","1",PDF,"-"],capture_output=True).stdout.decode()
    w = [[float(m.group(i)) for i in range(1,5)] for m in re.finditer(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</word>', xml) if m.group(5) == "3/A-501"]
    if w:
        x0, y0, x1, y1 = w[0]; W, H = 36 * 72, 24 * 72
        r = F().evaluate("() => { const r = document.getElementById('stage').getBoundingClientRect(); return [r.left, r.top, r.width, r.height] }")
        pg.mouse.click(r[0] + (x0 + x1) / 2 / W * r[2], r[1] + (y0 + y1) / 2 / H * r[3]); settle(pg, 3)
        print("followed 3/A-501 while full ->", cur(), "| still full:", full(), "| list now:", fr.locator("#fsel option").count(), "sheets")
    else: print("no link word found")
    pg.screenshot(path=f"{S}/fs5_link.png")
    fr.locator("#fullbtn").click(); time.sleep(1); print("left:", full() is None, "| page picker:", pg.locator(".sheet-count").inner_text())
    print("errors", errs[:4]); b.close()
