"""Inspections tied to markers, and duct runs."""
from drive import *
import re, json, os
open("/tmp/sp_fake_names", "w").write("E-101 - POWER PLAN")
truth = json.load(open(f"{S}/testset8.json"))
def exc(pg, tag):
    e = pg.locator('[data-testid="stException"]')
    if e.count(): print(f"!! EXCEPTION at {tag}:", e.first.inner_text()[:1500])
    if pg.get_by_text("hit a problem").count(): print(f"!! SECTION PROBLEM at {tag}:", pg.locator("code").first.inner_text()[-1400:])
def db(col): return list(json.load(open("/tmp/sp_fake_fb/db.json")).get(col, {}).values())
def track(): return [t for v in db("markups") for t in json.loads(v.get("state_json") or "{}").get("track", [])]
def nruns(): return sum(1 for l in open("/tmp/sp_timing.log") if l.startswith("TOTAL"))
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_context(viewport={"width":1536,"height":900}, color_scheme="dark").new_page()
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    open_project(pg, name="Insp4", pdf=f"{S}/testset8.pdf")
    pg.get_by_role("button", name=re.compile("Index 1 sheet")).click(); settle(pg,5); exc(pg,"index")
    IF = 'iframe[title="sp_viewer.sp_plan_viewer"]'; fr = pg.frame_locator(IF); main = pg.locator('[data-testid="stMain"]')
    F = lambda: [x for x in pg.frames if "sp_plan_viewer" in x.url][0]
    def at(x_in, y_in):
        ib = pg.locator(IF).bounding_box(); r = F().evaluate("() => { const r = document.getElementById('stage').getBoundingClientRect(); return [r.left, r.top, r.width] }")
        return ib["x"] + r[0] + x_in * r[2] / 36, ib["y"] + r[1] + y_in * r[2] / 36
    legend = lambda: fr.locator("#tlegend").inner_text().replace("\n", " ")
    caps = lambda pat: [t[:150] for t in main.locator('[data-testid="stCaptionContainer"]:visible').all_inner_texts() if re.search(pat, t)]
    fr.locator('button[data-tool="track"]').click(); time.sleep(.5)
    x, y = truth["recept"][1]; pg.mouse.move(*at(x, y))
    for _ in range(9): pg.mouse.wheel(0, -300); time.sleep(.12)
    time.sleep(.5); fr.locator('button[data-tm="find"]').click(); time.sleep(.3)
    pg.mouse.click(*at(x - 0.13, y - 0.13)); time.sleep(.3); pg.mouse.click(*at(x + 0.13, y + 0.17)); settle(pg, 9)
    fr.locator("#zfit").click(); time.sleep(.8); fr.locator('button[data-tm="mark"]').click(); time.sleep(.2)
    for k in range(3): pg.mouse.click(*at(*truth["recept"][k])); time.sleep(.12)
    settle(pg, 3); print("markers:", legend())
    # ---- inspections: seed, readiness
    pg.get_by_role("tab", name="Inspections").first.click(); settle(pg,2); exc(pg,"insp tab")
    main.get_by_role("button", name=re.compile("Add the usual list")).click(); settle(pg,4); exc(pg,"seed")
    print("seeded:", len(db("inspections")), "| metrics:", [m.replace("\n"," ") for m in main.locator('[data-testid="stMetric"]:visible').all_inner_texts()][:3])
    print("readiness:", caps("Electrical rough-in"))
    # ---- finish roughing in, then pass the inspection in the table
    pg.get_by_role("tab", name="Plan Room").first.click(); settle(pg,2)
    for k in range(3, 64): pg.mouse.click(*at(*truth["recept"][k])); time.sleep(.07)
    settle(pg, 4); print("all roughed in:", legend())
    pg.get_by_role("tab", name="Inspections").first.click(); settle(pg,2)
    print("readiness now:", caps("Electrical rough-in"))
    pg.get_by_role("tab", name="Today").first.click(); settle(pg,2)
    print("today, inspections card:", [t[:140] for t in main.locator('li:visible').all_inner_texts() if "ready to call" in t])
    pg.get_by_role("tab", name="Inspections").first.click(); settle(pg,2)
    grid = main.locator('[data-testid="stDataFrame"]:visible, [data-testid="stDataEditor"]:visible').first; grid.scroll_into_view_if_needed(); time.sleep(.6); gb = grid.bounding_box()
    pg.mouse.click(gb["x"] + 390, gb["y"] + 36 + 35 * 4 + 17); time.sleep(.6)            # row 5 = Electrical rough-in, Status
    pg.mouse.dblclick(gb["x"] + 390, gb["y"] + 36 + 35 * 4 + 17); time.sleep(.9)
    pg.keyboard.type("Passed"); time.sleep(.4); pg.keyboard.press("Enter"); settle(pg,4); exc(pg,"edit")
    print("after the edit:", [(i["type"], i["status"]) for i in db("inspections") if i["type"] == "Electrical rough-in"])
    pg.screenshot(path=f"{S}/i1_passed.png")
    main.get_by_role("button", name=re.compile("Move all 64 to Inspected")).click(); settle(pg,4); exc(pg,"advance")
    print("message:", [x[:70] for x in main.locator('[data-testid="stAlertContainer"]:visible').all_inner_texts()], "| stored stages:", {s: sum(1 for t in track() if t["s"] == s) for s in (0,1,2,3)})
    # the sheet is still open in the viewer from before: it must show the new stages, and not save the old ones back
    pg.get_by_role("tab", name="Plan Room").first.click(); settle(pg,3)
    print("viewer after the pass:", legend())
    pg.mouse.click(*at(*truth["recept"][0])); settle(pg,3)
    print("one more tap, then stored:", {s: sum(1 for t in track() if t["s"] == s) for s in (0,1,2,3)})
    # ---- a failed one
    recs = json.load(open("/tmp/sp_fake_fb/db.json"))
    # ---- duct runs
    fr.locator("#tlayer").select_option("duct"); time.sleep(.3)
    print("duct palette:", [t for t in fr.locator('#trackbar button:visible').all_inner_texts()])
    fr.locator('button[data-tm="add"]').click(); time.sleep(.2); pg.mouse.click(*at(5, 16)); time.sleep(.4)
    print("no scale yet ->", fr.locator("#hint").inner_text()[:70])
    fr.get_by_text('1/4" = 1\'-0"', exact=True).first.click(); time.sleep(.5)
    fr.locator('button[data-tool="track"]').click(); time.sleep(.3); fr.locator("#tlayer").select_option("duct"); time.sleep(.2); fr.locator('button[data-tm="add"]').click(); time.sleep(.2)
    for q in ((5, 16), (11, 16), (11, 19)): pg.mouse.click(*at(*q)); time.sleep(.25)
    pg.locator(IF).screenshot(path=f"{S}/i2_run_draft.png"); pg.keyboard.press("Enter"); time.sleep(.5)
    for q in ((20, 16), (26, 16)): pg.mouse.click(*at(*q)); time.sleep(.25)
    fr.locator("#trunfin").click(); time.sleep(.5)
    print("two runs drawn (6+3 in and 6 in of paper at 1/4 scale = 36 ft and 24 ft):", legend())
    fr.locator('button[data-tm="mark"]').click(); time.sleep(.2); pg.mouse.click(*at(8, 16)); settle(pg,3)
    print("first run marked installed:", legend(), "| stored runs:", [(t["s"], len(t["pts"]), t["k"]) for t in track() if t["l"] == "duct"])
    pg.locator(IF).screenshot(path=f"{S}/i3_runs.png")
    pg.get_by_role("tab", name="Progress").first.click(); settle(pg,3); exc(pg,"progress")
    print("progress:", [t.replace("\n"," ")[:90] for t in main.locator('[data-testid="stMarkdownContainer"]:visible p').all_inner_texts() if "tracked" in t])
    print("day lines:", [t[:100] for t in main.locator('[data-testid="stMarkdownContainer"]:visible li').all_inner_texts()])
    settle(pg, 2); a0 = nruns(); time.sleep(6); print("idle re-runs:", nruns() - a0)
    print("errors", errs[:4]); b.close()
os.remove("/tmp/sp_fake_names")
