"""Progress tracking: find look-alikes, mark stages, roll up, feed the daily report."""
from drive import *
import re, json, os
open("/tmp/sp_fake_names", "w").write("E-101 - POWER PLAN")
truth = json.load(open(f"{S}/testset8.json"))
def exc(pg, tag):
    e = pg.locator('[data-testid="stException"]')
    if e.count(): print(f"!! EXCEPTION at {tag}:", e.first.inner_text()[:1500])
    if pg.get_by_text("hit a problem").count(): print(f"!! SECTION PROBLEM at {tag}:", pg.locator("code").first.inner_text()[-1400:])
def nruns(): return sum(1 for l in open("/tmp/sp_timing.log") if l.startswith("TOTAL"))
def saved():
    d = json.load(open("/tmp/sp_fake_fb/db.json")).get("markups", {})
    out = []
    for v in d.values(): out += [t for t in json.loads(v.get("state_json") or "{}").get("track", []) if "x" in t]
    return out
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_context(viewport={"width":1536,"height":900}, color_scheme="dark").new_page()
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    open_project(pg, name="Track", pdf=f"{S}/testset8.pdf")
    pg.get_by_role("button", name=re.compile("Index 1 sheet")).click(); settle(pg,5); exc(pg,"index")
    IF = 'iframe[title="sp_viewer.sp_plan_viewer"]'; fr = pg.frame_locator(IF)
    F = lambda: [x for x in pg.frames if "sp_plan_viewer" in x.url][0]
    def at(x_in, y_in):                       # paper inches -> page pixels
        ib = pg.locator(IF).bounding_box(); r = F().evaluate("() => { const r = document.getElementById('stage').getBoundingClientRect(); return [r.left, r.top, r.width] }")
        return ib["x"] + r[0] + x_in * r[2] / 36, ib["y"] + r[1] + y_in * r[2] / 36
    legend = lambda: fr.locator("#tlegend").inner_text().replace("\n", " ")
    hint = lambda: fr.locator("#hint").inner_text()
    fr.locator('button[data-tool="track"]').click(); time.sleep(.5)
    print("palette:", fr.locator("#trackbar").is_visible(), "| layers:", fr.locator("#tlayer option").all_inner_texts())
    # ---- box one receptacle (zoom in on it first), find the rest
    x, y = truth["recept"][1]
    px, py = at(x, y); pg.mouse.move(px, py)
    for _ in range(9): pg.mouse.wheel(0, -300); time.sleep(.12)
    time.sleep(.5); fr.locator('button[data-tm="find"]').click(); time.sleep(.3)
    a = at(x - 0.13, y - 0.13); c = at(x + 0.13, y + 0.17)
    pg.mouse.click(*a); time.sleep(.3); pg.mouse.move(*c); time.sleep(.2); pg.locator(IF).screenshot(path=f"{S}/p1_box.png"); pg.mouse.click(*c); settle(pg, 9); exc(pg, "find")
    print("after find:", hint(), "|", legend())
    tr = saved(); want = truth["recept"]
    hit = sum(1 for w in want if any(abs(w[0]-t["x"]) < .12 and abs(w[1]-t["y"]) < .12 for t in tr)); wrong = sum(1 for t in tr if not any(abs(w[0]-t["x"]) < .12 and abs(w[1]-t["y"]) < .12 for w in want))
    print(f"saved markers: {len(tr)} | on a real receptacle: {hit} of {len(want)} | wrong: {wrong}")
    fr.locator("#zfit").click(); time.sleep(.8); pg.locator(IF).screenshot(path=f"{S}/p2_found.png")
    # ---- mark some as roughed in, one all the way, step one back, remove one
    fr.locator('button[data-tm="mark"]').click(); time.sleep(.2)
    for k in range(8): pg.mouse.click(*at(*want[k])); time.sleep(.15)
    for _ in range(2): pg.mouse.click(*at(*want[0])); time.sleep(.15)
    fr.locator('button[data-tm="back"]').click(); time.sleep(.2); pg.mouse.click(*at(*want[7])); time.sleep(.2)
    fr.locator('button[data-tm="del"]').click(); time.sleep(.2); pg.mouse.click(*at(*want[63])); time.sleep(.2)
    fr.locator('button[data-tm="add"]').click(); time.sleep(.2); pg.mouse.click(*at(29.0, 12.0)); time.sleep(.2)
    settle(pg, 3); exc(pg, "mark")
    print("after marking:", legend())
    tr = saved(); print("saved:", {s: sum(1 for t in tr if t["s"] == s) for s in (0,1,2,3)}, "| dates:", sorted({v for t in tr for v in t["ts"].values()}))
    pg.locator(IF).screenshot(path=f"{S}/p3_marked.png")
    # ---- a second layer on the same sheet
    fr.locator("#tlayer").select_option("plumb"); time.sleep(.3)
    sx, sy = truth["sinks"][0]; px, py = at(sx, sy); pg.mouse.move(px, py)
    for _ in range(9): pg.mouse.wheel(0, -300); time.sleep(.12)
    time.sleep(.5); fr.locator('button[data-tm="find"]').click(); time.sleep(.3)
    pg.mouse.click(*at(sx - 0.14, sy - 0.14)); time.sleep(.3); pg.mouse.click(*at(sx + 0.14, sy + 0.14)); settle(pg, 8); exc(pg, "find 2")
    print("plumbing find:", hint(), "|", legend())
    fr.locator("#zfit").click(); time.sleep(.6); fr.locator('button[data-tm="mark"]').click(); time.sleep(.2)
    for k in range(3): pg.mouse.click(*at(*truth["sinks"][k])); time.sleep(.15)
    settle(pg, 3)
    settle(pg, 2); a0 = nruns(); time.sleep(6); print("idle re-runs with markers on the sheet:", nruns() - a0)
    # ---- roll-up
    main = pg.locator('[data-testid="stMain"]')
    pg.get_by_role("tab", name="Progress").first.click(); settle(pg, 3); exc(pg, "progress tab")
    print("progress:", [t.replace("\n"," ")[:95] for t in main.locator('[data-testid="stMarkdownContainer"]:visible p').all_inner_texts() if "tracked" in t])
    print("today's lines:", [t[:110] for t in main.locator('[data-testid="stMarkdownContainer"]:visible li').all_inner_texts()])
    pg.screenshot(path=f"{S}/p4_progress.png")
    main.get_by_role("button", name=re.compile("Add these lines")).click(); settle(pg, 3); exc(pg, "to daily")
    print("message:", [x[:110].replace("\n"," ") for x in main.locator('[data-testid="stAlertContainer"]:visible').all_inner_texts()])
    pg.get_by_role("tab", name="Daily Report").first.click(); settle(pg, 3); exc(pg, "daily")
    print("daily report work field:", repr(main.get_by_label("Work performed").input_value()[:230]))
    pg.get_by_role("tab", name="Today").first.click(); settle(pg, 3); exc(pg, "today")
    print("today card:", [t.replace("\n"," | ")[:230] for t in main.locator('[data-testid="stVerticalBlock"]:visible').all_inner_texts() if t.strip().startswith("○ Progress") or t.strip().startswith("Progress on")][:1] or [t[:160] for t in main.locator('li:visible').all_inner_texts() if "Electrical" in t or "Plumbing" in t])
    # ---- fresh session
    pg2 = b.new_context(viewport={"width":1536,"height":900}, color_scheme="dark").new_page(); pg2.goto(URL); settle(pg2,3)
    pg2.get_by_role("button", name="Open project").click(); settle(pg2,2)
    pg2.get_by_role("button", name="Load saved drawings").click(); settle(pg2,6); exc(pg2,"reopen")
    pg2.get_by_role("tab", name="Plan Room").first.click(); settle(pg2,3)
    fr2 = pg2.frame_locator(IF); fr2.locator('button[data-tool="track"]').click(); time.sleep(.6)
    print("fresh session legend:", fr2.locator("#tlegend").inner_text().replace("\n"," "))
    print("errors", errs[:4]); b.close()
os.remove("/tmp/sp_fake_names")
