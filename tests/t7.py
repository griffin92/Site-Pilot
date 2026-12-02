from drive import *
import re, subprocess, os
def exc(pg, tag):
    e = pg.locator('[data-testid="stException"]')
    if e.count(): print(f"!! EXCEPTION at {tag}:", e.first.inner_text()[:1500])
PDF = f"{S}/testset2.pdf"
xml = subprocess.run(["pdftotext","-bbox","-f","1","-l","1",PDF,"-"],capture_output=True).stdout.decode()
words = {m.group(5): [float(m.group(i))/72 for i in range(1,5)] for m in re.finditer(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</word>', xml)}
print("word 3/A-501 at", [round(v,2) for v in words["3/A-501"]])
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width":1500,"height":950}, color_scheme="dark")
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    open_project(pg, name="Round Two", pdf=PDF)
    pg.get_by_role("button", name="Index 8 sheets").click(); settle(pg,4); exc(pg,"index")
    fr = pg.frame_locator('iframe[title="sp_viewer.sp_plan_viewer"]')
    F = lambda: [x for x in pg.frames if "sp_plan_viewer" in x.url][0]
    def R(): return F().evaluate("() => { const r = document.getElementById('stage').getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }")
    def click(x_in, y_in):
        r = R(); fr.locator("#wrap").click(position={"x": r[0] + x_in/36*r[2], "y": r[1] + y_in/24*r[3]})
    sheet = lambda: pg.locator(".sheet-count").inner_text() + " | " + fr.locator("#sheet").inner_text()
    # ---- discipline filter
    pills = pg.locator('[data-testid="stPills"] button, [data-testid="stBaseButton-pills"], [data-testid="stBaseButton-pillsActive"]')
    print("pills:", [t for t in pills.all_inner_texts()])
    pg.locator("button", has_text="K · 1").click(); settle(pg,2); print("filter K:", sheet())
    pg.locator("button", has_text="A · 3").click(); settle(pg,2); print("filter A:", sheet())
    pg.get_by_role("button", name="▶").click(); settle(pg,2); print("next in A:", sheet())
    pg.locator("button", has_text="A · 3").click(); settle(pg,2); print("cleared:", sheet())
    pg.get_by_role("button", name="◀").click(); settle(pg,2); print("prev:", sheet())
    # ---- sheet reference link
    w = words["3/A-501"]; click((w[0]+w[2])/2, (w[1]+w[3])/2); settle(pg,2.5); exc(pg,"goto"); print("after link:", sheet())
    back = pg.get_by_role("button", name=re.compile("↩")); print("back btn:", back.inner_text()); back.click(); settle(pg,2); print("after back:", sheet())
    pg.screenshot(path=f"{S}/r2_links.png")
    # ---- snap: sloppy clicks near the room's bottom corners
    fr.locator("#scalebtn").click(); time.sleep(.3); fr.locator("#menu .opt", has_text='1/4" = 1\'-0"').first.click(); time.sleep(.4)
    fr.locator('button[data-tool="len"]').click(); click(4.07,15.94); click(13.93,16.06); time.sleep(.6)
    print("snapped length:", fr.locator("#logrows .row").first.inner_text().replace("\n"," | "))
    # ---- area + cutout
    fr.locator('button[data-tool="area"]').click(); click(4.05,10.05); click(13.95,10.05); click(13.95,15.95); click(4.05,15.95); F().locator("#wrap").press("Enter"); time.sleep(.4)
    fr.locator('button[data-tool="cut"]').click(); click(8.03,13.03); click(8.97,13.03); click(8.97,13.97); click(8.03,13.97); F().locator("#wrap").press("Enter"); time.sleep(.5)
    print("area w/ cutout:", fr.locator("#logrows .row").nth(1).inner_text().replace("\n"," | "))
    # ---- run + wall height
    fr.locator('button[data-tool="path"]').click(); click(4.05,10.05); click(13.95,10.05); click(13.95,15.95); F().locator("#wrap").press("Enter"); time.sleep(.4)
    fr.locator("#logrows .row").nth(2).locator(".hb").click(); time.sleep(.2)
    fr.locator("#logrows .row").nth(2).locator("input").fill("10'"); fr.locator("#logrows .row input").press("Enter"); time.sleep(1.2); settle(pg,1.5)
    print("run w/ height:", fr.locator("#logrows .row").nth(2).inner_text().replace("\n"," | ")); print("foot:", fr.locator("#logfoot").inner_text().replace("\n"," "))
    # loupe screenshot mid-draw
    fr.locator('button[data-tool="len"]').click(); r = R(); fr.locator("#wrap").hover(position={"x": r[0] + 14.06/36*r[2], "y": r[1] + 10.05/24*r[3]}); time.sleep(.4)
    pg.screenshot(path=f"{S}/r2_measure.png"); F().locator("#wrap").press("Escape")
    pg.get_by_text("Measurement log").first.click(); settle(pg,1.5)
    print("py log cells:", [c for c in pg.locator('[data-testid="stExpander"]').filter(has_text="Measurement log").locator("canvas").count() and ["grid rendered"]])
    # ---- RFI tracking
    pg.get_by_role("tab", name="RFIs").click(); settle(pg,1)
    def new_rfi(text, due=None):
        pg.get_by_placeholder("Jane Doe, AIA").fill("Jane Doe, AIA")
        if due:
            m_, d_, y_ = due.split("/")
            for part, val in (("month", m_), ("day", d_), ("year", y_)):
                sp = pg.get_by_role("spinbutton", name=f"{part}, Response needed by"); sp.click(); pg.keyboard.type(val)
            pg.keyboard.press("Tab")
        pg.get_by_label("What's the issue? Write it however you'd say it out loud.").fill(text)
        pg.get_by_role("button", name="Draft RFI").click(); settle(pg,4); exc(pg,"draft")
        pg.get_by_role("button", name=re.compile("Issue RFI")).click(); settle(pg,3); exc(pg,"issue")
        pg.get_by_role("button", name="Start another").click(); settle(pg,2)
    new_rfi("Hood hits beam.", due="11/20/2026"); new_rfi("Door hardware conflict.")
    print("log caption:", [x for x in pg.locator('[data-testid="stAlertContainer"]').all_inner_texts() if "open" in x])
    pg.get_by_text(re.compile("Update RFI #")).click(); settle(pg,1)
    ex = pg.locator('[data-testid="stExpander"]').filter(has_text="Update RFI #")
    ex.locator('[data-testid="stSelectbox"] input').click(); pg.keyboard.type("Answered"); pg.keyboard.press("Enter"); time.sleep(.5)
    pg.screenshot(path=f"{S}/r2_rfi_form.png")
    pg.get_by_label("Response received").fill("Use hardware set 4 per revised schedule.")
    pg.get_by_role("button", name="Save").click(); settle(pg,3); exc(pg,"rfi-update")
    print("after update:", [x[:120] for x in pg.locator('[data-testid="stAlertContainer"]').all_inner_texts() if "RFI" in x or "open" in x])
    print("expander now:", pg.get_by_text(re.compile("Update RFI #")).first.inner_text())
    with pg.expect_download() as dl: pg.get_by_role("button", name="Download PDF").click()
    dl.value.save_as(f"{S}/rfi2.pdf")
    with pg.expect_download() as dl: pg.get_by_role("button", name="Download log (.csv)").click()
    dl.value.save_as(f"{S}/rfi_log.csv"); print(open(f"{S}/rfi_log.csv").read())
    pg.screenshot(path=f"{S}/r2_rfi.png", full_page=True)
    print("errors", errs[:5]); b.close()
print(subprocess.run(["pdftotext", f"{S}/rfi2.pdf", "-"], capture_output=True).stdout.decode()[-260:])
