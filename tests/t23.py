"""Three devices open at once (laptop, tablet, phone) while updates land -- staggered, then all at once, then back to back."""
from drive import *
import os, time as _t
R = ROOT
FILES = ["SitePilotAI_Cloud.py", "sp_viewer.py", "sp_ai_panel.py", "sp_daily.py", "sp_ai.py", "sp_rfi_panel.py", "sp_qa.py", "sp_prompts.py", "sp_punch.py", "sp_config.py"]
def nruns(): return sum(1 for l in open("/tmp/sp_timing.log") if l.startswith("TOTAL")) if os.path.exists("/tmp/sp_timing.log") else 0
def mark(gap):
    for f in FILES:
        open(f"{R}/{f}", "a").write("\n# deploy marker\n")
        if gap: _t.sleep(gap)
try:
    with sync_playwright() as p:
        b = p.chromium.launch(); pages = []
        for name, (w, h) in {"laptop": (1500, 950), "tablet": (1024, 768), "phone": (390, 844)}.items():
            pg = b.new_context(viewport={"width": w, "height": h}, color_scheme="dark").new_page()
            open_project(pg, name=f"Dev-{name}", pdf=f"{S}/testset5.pdf")
            pg.get_by_role("button", name="Index 8 sheets").click(); settle(pg, 6); pages.append((name, pg))
        def report(tag):
            _t.sleep(9)
            for name, pg in pages:
                sb = pg.locator('section[data-testid="stSidebar"]'); box = sb.bounding_box() if sb.count() else None
                print(f"  {tag:22s} {name:7s} exceptions {pg.locator('[data-testid=stException]').count()} | problem notes {pg.get_by_text('hit a problem').count()} | viewer {pg.locator('iframe[title=\"sp_viewer.sp_plan_viewer\"]').count()} | side panel drawn {sb.get_by_text('AI Engines').count()} (on screen: {bool(box and box['x'] > -50 and box['width'] > 100)})")
        report("before any update")
        for tag, gap in (("staggered 0.22 s", 0.22), ("all at once", 0), ("staggered 0.05 s", 0.05)):
            a = nruns(); mark(gap); report(tag); print(f"      re-runs caused across 3 devices: {nruns() - a}")
        a = nruns(); mark(0.1); _t.sleep(0.6); mark(0.1); report("two back to back"); print(f"      re-runs caused across 3 devices: {nruns() - a}")
        a = nruns(); _t.sleep(6); print("  idle afterwards, 6 s: re-runs =", nruns() - a)
        name, pg = pages[0]; pg.locator('section[data-testid="stSidebar"]').get_by_text("Entire set").click(); settle(pg, 3)
        print("  laptop still works after it all: exceptions", pg.locator('[data-testid=stException]').count())
        b.close()
finally:
    for f in FILES:
        src = open(f"{R}/{f}").read(); open(f"{R}/{f}", "w").write(src.replace("\n# deploy marker\n", ""))
    print("markers removed")
