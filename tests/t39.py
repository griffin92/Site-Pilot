"""An update lands while one device is in full screen."""
from drive import *
import os, re, time as _t
R = ROOT
FILES = ["SitePilotAI_Cloud.py", "sp_viewer.py", "sp_ai_panel.py", "sp_daily.py", "sp_ai.py", "sp_progress.py", "sp_config.py", "sp_markup.py", "sp_submittals.py", "sp_brief.py", "sp_closeout.py", "sp_rfi_panel.py", "sp_directory.py", "sp_license.py", "sp_tutorial.py", "sp_firebase.py", "sp_schedule.py", "sp_projects.py"]
IF = 'iframe[title="sp_viewer.sp_plan_viewer"]'
STATE = """() => { const f = document.querySelector('iframe[title="sp_viewer.sp_plan_viewer"]'); if (!f) return 'no viewer';
  const W = innerWidth, H = innerHeight; return { flag: document.documentElement.getAttribute('data-sp-full'), frame_flag: f.getAttribute('data-sp-full'),
    covers: [[6,6],[W-6,6],[W/2,H/2],[6,H-6]].every(q => document.elementFromPoint(q[0], q[1]) === f), freed: document.querySelectorAll('[data-sp-free]').length }; }"""
try:
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_context(viewport={"width": 1500, "height": 950}, color_scheme="dark").new_page()
        errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
        open_project(pg, name="Dev-full", pdf=f"{S}/testset5.pdf")
        pg.get_by_role("button", name="Index 8 sheets").click(); settle(pg, 6)
        fr = pg.frame_locator(IF); fr.locator("#fullbtn").click(); _t.sleep(1); fr.locator("#fnext").click(); settle(pg, 2)
        print("before the update:", pg.evaluate(STATE), "|", fr.locator("#fsel option:checked").inner_text()[:30])
        for gap in (0.2, 0):
            for f in FILES:
                open(f"{R}/{f}", "a").write("\n# deploy marker\n"); _t.sleep(gap)
            _t.sleep(10); settle(pg, 2)
            st = pg.evaluate(STATE)
            print(f"after an update (gap {gap}):", st, "| exceptions", pg.locator('[data-testid=stException]').count(), "| problem notes", pg.get_by_text('hit a problem').count())
            if isinstance(st, dict) and st["flag"]: print("    still usable:", fr.locator("#fsel option:checked").inner_text()[:30], "| sheet drawn:", fr.locator("#stage img").count() > 0)
        if pg.evaluate(STATE) != 'no viewer' and pg.evaluate(STATE)["flag"]:
            fr.locator("#fullbtn").click(); _t.sleep(1)
        print("left cleanly:", pg.evaluate(STATE)); print("errors", errs[:3]); b.close()
finally:
    for f in FILES:
        s = open(f"{R}/{f}").read()
        while s.endswith("\n# deploy marker\n"): s = s[:-len("\n# deploy marker\n")]
        open(f"{R}/{f}", "w").write(s)
