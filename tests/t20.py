"""A deploy lands on a running app, with Streamlit's own file watching ON (as on Cloud)."""
from drive import *
import os, time as _t
R = ROOT
def runs():
    if not os.path.exists("/tmp/sp_timing.log"): return 0, []
    rows = [l.split() for l in open("/tmp/sp_timing.log").read().strip().split("\n") if l.strip()]
    return sum(1 for r in rows if r[0] == "TOTAL"), [int(r[1]) for r in rows if r[0] == "TOTAL"]
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width":1500,"height":950}, color_scheme="dark")
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    open_project(pg, name="Deploy", pdf=f"{S}/testset5.pdf")
    pg.get_by_role("button", name="Index 8 sheets").click(); settle(pg,6)
    sb = pg.locator('section[data-testid="stSidebar"]')
    open("/tmp/sp_timing.log","w").close(); _t.sleep(6)
    print("idle for 6 s before the deploy: runs =", runs()[0])
    # ---- the deploy: several files change at once
    files = ["SitePilotAI_Cloud.py", "sp_viewer.py", "sp_ai_panel.py", "sp_daily.py", "sp_ai.py", "sp_rfi_panel.py", "sp_qa.py", "sp_prompts.py"]
    for f in files:                       # like a pull: files land one after another, not all at once
        open(f"{R}/{f}", "a").write("\n# deploy marker\n"); _t.sleep(0.22)
    for sec in (3, 6, 10, 15, 20):
        _t.sleep(sec - (3 if sec == 3 else {6:3,10:6,15:10,20:15}[sec]) if sec != 3 else 3)
        n, ms = runs()
        print(f"  {sec:2d} s after: runs so far = {n:3d}  durations(ms) = {ms[-6:]}  | sidebar visible: {sb.is_visible()} | exceptions: {pg.locator('[data-testid=stException]').count()} | viewer frames: {pg.locator('iframe[title=\"sp_viewer.sp_plan_viewer\"]').count()}")
    open("/tmp/sp_timing.log","w").close(); _t.sleep(6); print("then idle 6 s: runs =", runs()[0])
    sb.get_by_text("Entire set").click(); settle(pg,3); n, ms = runs(); print("one click after the deploy: runs =", n, ms)
    print("errors", errs[:4]); b.close()
# Undo ONLY what this test added. (An earlier version ran `git checkout -- .`,
# which also threw away uncommitted work in the repo.)
for f in files:
    src = open(f"{R}/{f}").read()
    open(f"{R}/{f}", "w").write(src.replace("\n# deploy marker\n", ""))
print("markers removed")
