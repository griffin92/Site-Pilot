"""How much browser memory does the Plan Room cost on first load, vs after leaving the tab and coming back?"""
from drive import *
import os, sys, subprocess, re
def browser_mb():
    tot = 0; kinds = {}
    for pid in os.listdir("/proc"):
        if not pid.isdigit(): continue
        try:
            cmd = open(f"/proc/{pid}/cmdline").read().replace("\0", " ")
            if "chrom" not in cmd or "--headless" not in cmd and "--type=" not in cmd: continue
            pss = 0
            for l in open(f"/proc/{pid}/smaps_rollup"):
                if l.startswith("Pss:"): pss = int(l.split()[1]) / 1024
            m = re.search(r"--type=([\w-]+)", cmd); kind = m.group(1) if m else "browser"
            kinds[kind] = kinds.get(kind, 0) + pss; tot += pss
        except Exception: continue
    return round(tot), {k: round(v) for k, v in kinds.items() if v > 30}
W, H, DPR = 1536, 864, 1.25                    # the laptop in the video: 1920x1080 at 125 %
with sync_playwright() as p:
    b = p.chromium.launch(args=sys.argv[1:]); pg = b.new_context(viewport={"width": W, "height": H}, device_scale_factor=DPR, color_scheme="dark").new_page()
    pg.goto(URL); settle(pg, 2.5); print("app open, no project:        ", browser_mb())
    pg.get_by_placeholder("Riverside Commons Tenant Fit-Out").fill("Big sheets"); pg.get_by_role("button", name="Create").click(); settle(pg)
    pg.locator('input[type="file"]').first.set_input_files(f"{S}/testset6.pdf"); settle(pg, 3)
    pg.get_by_role("button", name=re.compile("Index 3 sheets")).click(); settle(pg, 6); time.sleep(4)
    fr = pg.frame_locator('iframe[title="sp_viewer.sp_plan_viewer"]')
    print("plan room, FIRST load:       ", browser_mb(), "| zoom", fr.locator("#pct").inner_text())
    pg.mouse.move(200, 400); pg.mouse.move(300, 500, steps=10); time.sleep(2)
    print("  after moving the mouse:    ", browser_mb())
    pg.get_by_role("tab", name="Daily Report").first.click(); settle(pg, 2); time.sleep(2)
    print("on the Daily Report tab:     ", browser_mb())
    pg.get_by_role("tab", name="Plan Room").first.click(); settle(pg, 2); time.sleep(4)
    print("plan room, AFTER coming back:", browser_mb(), "| zoom", fr.locator("#pct").inner_text())
    box = pg.locator('iframe[title="sp_viewer.sp_plan_viewer"]').bounding_box(); cx, cy = box["x"] + box["width"]/2, box["y"] + box["height"]/2
    pg.mouse.move(cx, cy)
    for _ in range(14): pg.mouse.wheel(0, -300); time.sleep(.15)
    time.sleep(3); print("zoomed right in:             ", browser_mb(), "| zoom", fr.locator("#pct").inner_text())
    pg.mouse.down(); pg.mouse.move(cx - 300, cy - 200, steps=12); pg.mouse.up(); time.sleep(3)
    print("  after panning there:       ", browser_mb())
    b.close()
