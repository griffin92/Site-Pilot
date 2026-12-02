"""Hunt for a refresh loop: after every step, the app must go QUIET and the side panel must still be there."""
from drive import *
import re, os, sys
W = int(sys.argv[1]) if len(sys.argv) > 1 else 1500
H = int(sys.argv[2]) if len(sys.argv) > 2 else 950
def nruns():
    if not os.path.exists("/tmp/sp_timing.log"): return 0
    return sum(1 for l in open("/tmp/sp_timing.log") if l.startswith("TOTAL"))
def quiet(pg, tag, sb):
    settle(pg, 2); a = nruns(); time.sleep(5); b = nruns()
    box = sb.bounding_box() if sb.count() else None
    onscreen = bool(box and box["x"] + box["width"] > 40 and box["width"] > 100)
    alive = pg.evaluate("""() => { const f = document.querySelector('iframe[title="sp_viewer.sp_plan_viewer"]'); if (!f) return 'none'; const was = f.dataset.seen; f.dataset.seen = '1'; return was ? 'same' : 'NEW'; }""")
    exc = pg.locator('[data-testid="stException"]').count()
    flag = "  <<<<<< LOOP" if b - a > 0 else ""
    print(f"{tag:34s} idle reruns in 5 s: {b-a:2d} | side panel on screen: {onscreen} | viewer frame: {alive} | exceptions: {exc}{flag}")
with sync_playwright() as p:
    b = p.chromium.launch(args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"])
    ctx = b.new_context(viewport={"width":W,"height":H}, color_scheme="dark", permissions=["microphone"]); pg = ctx.new_page()
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    open_project(pg, name=f"Loop{W}", pdf=f"{S}/testset2.pdf")
    pg.get_by_role("button", name="Index 8 sheets").click(); settle(pg,5)
    sb = pg.locator('section[data-testid="stSidebar"]'); fr = pg.frame_locator('iframe[title="sp_viewer.sp_plan_viewer"]')
    quiet(pg, "indexed, plan room", sb)
    pg.get_by_role("button", name="Settings").click(); time.sleep(.6)
    pg.get_by_role("textbox", name="Your company", exact=True).fill("Griffin Construction"); pg.get_by_role("button", name="Save").click()
    quiet(pg, "settings saved", sb)
    sb.get_by_placeholder("Dimensions of the walk-in cooler?").fill("How wide is the dining room?")
    sb.get_by_role("button", name="Ask the drawings").click(); settle(pg,6)
    quiet(pg, "question answered", sb)
    first = sb.locator('[data-testid="stExpander"]').first
    first.get_by_role("button", name=re.compile("◎")).first.click()
    quiet(pg, "evidence jump (already on plan)", sb)
    for tab in ("Today", "Progress", "Inspections", "Revisions", "Daily Report", "Notes", "Punch List", "Blocking", "Photos", "RFIs", "Estimator"):
        pg.get_by_role("tab", name=tab).first.click(); quiet(pg, f"tab: {tab}", sb)
    first.get_by_role("button", name=re.compile("◎")).first.click()
    quiet(pg, "evidence jump from Estimator", sb)
    sb.get_by_text("Entire set").click(); settle(pg,2)
    sb.get_by_role("tab", name="Scan").click(); settle(pg,1)
    sb.get_by_role("button", name="Clash Audit").click(); settle(pg,7)
    quiet(pg, "clash audit done", sb)
    sb.locator('[data-testid="stExpander"] summary').filter(has_text="Audit").click(); settle(pg,1)
    sb.get_by_role("button", name="Draft RFI").first.click()
    quiet(pg, "draft RFI from clash", sb)
    pg.get_by_role("textbox", name="To (name)").fill("Jane Doe, AIA"); pg.get_by_role("button", name=re.compile("Issue RFI")).click()
    quiet(pg, "RFI issued", sb)
    pg.get_by_role("tab", name="Daily Report").first.click(); settle(pg,2)
    pg.get_by_text("Talk it instead of typing").click(); settle(pg,1.5)
    rec = pg.locator('[data-testid="stAudioInput"]')
    rec.get_by_role("button").first.click(); time.sleep(3); rec.get_by_role("button").first.click()
    quiet(pg, "clip recorded", sb)
    go = pg.get_by_role("button", name="File this recording into the report")
    if go.count():
        go.click(); quiet(pg, "recording filed", sb)
        pg.get_by_role("button", name="Save report").click(); quiet(pg, "daily saved", sb)
    pg.get_by_role("tab", name="Plan Room").first.click(); quiet(pg, "back to plan room", sb)
    # the viewer itself: pan, zoom, a measurement
    box = pg.locator('iframe[title="sp_viewer.sp_plan_viewer"]').bounding_box()
    if box:
        cx, cy = box["x"] + box["width"]/2, box["y"] + box["height"]/2
        pg.mouse.move(cx, cy); pg.mouse.wheel(0, -400); time.sleep(.5); pg.mouse.down(); pg.mouse.move(cx+120, cy+60, steps=6); pg.mouse.up()
        quiet(pg, "zoomed and panned", sb)
    print("page errors:", errs[:4]); b.close()
