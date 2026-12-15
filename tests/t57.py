"""The Schedule tab: bring a schedule in, edit it, record actual dates, baseline, versions, and the pages that read it."""
from drive import *
import re, json, openpyxl
from datetime import date, timedelta
def exc(pg, tag):
    if pg.locator('[data-testid="stException"]').count(): print(f"!! EXCEPTION at {tag}:", pg.locator('[data-testid="stException"]').first.inner_text()[:1800])
    if pg.get_by_text("hit a problem").count(): print(f"!! SECTION PROBLEM at {tag}:", pg.locator("code").first.inner_text()[-1800:])
def nruns(): return sum(1 for l in open("/tmp/sp_timing.log") if l.startswith("TOTAL"))
def plans(): return sorted([a for a in json.load(open("/tmp/sp_fake_fb/db.json")).get("artifacts", {}).values() if a["kind"] == "timeline"], key=lambda a: a["created"])
today = date.today(); S0 = today - timedelta(days=today.weekday() + 14)
wb = openpyxl.Workbook(); ws = wb.active; ws.append(["Harbor Grill - schedule"]); ws.append([])
ws.append(["ID", "Task Name", "Start", "Finish", "Predecessors", "% Complete", "Trade"])
d = lambda n: (S0 + timedelta(days=n)).strftime("%m/%d/%Y")
for r in [(1, "Demo", d(0), d(4), "", 1, "Demolition"), (2, "Framing", d(7), d(11), "1", 1, "Framing"), (3, "MEP rough-in", d(14), d(18), "2", 0.5, "Electrical"),
          (4, "Above-ceiling inspection", d(21), d(21), "3", 0, ""), (5, "Drywall", d(22), d(28), "4", 0, "Drywall"), (6, "Finishes", d(29), d(42), "5", 0, "Painting")]: ws.append(list(r))
wb.save(f"{S}/t57_in.xlsx")
X = {"Task": 180, "Days": 480, "After": 548, "Actual start": 953, "Actual finish": 1053, "Days left": 1144}   # past the Slack column (118 wide)
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_context(viewport={"width":1536,"height":1100}, color_scheme="dark", accept_downloads=True).new_page()
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    open_project(pg, name="Sched job", pdf=f"{S}/testset.pdf"); pg.get_by_role("button", name=re.compile("Index 6 sheets")).click(); settle(pg,5); exc(pg, "open")
    main = pg.locator('[data-testid="stMain"]'); tab = lambda name: (main.get_by_role("tab", name=name, exact=True).click(), settle(pg, 2))
    metrics = lambda: [" ".join(t.split()).replace(" ", "=", 1) if not t.startswith(("Under way", "Waiting on")) else " ".join(t.split()) for t in main.locator(".sch-stats > div").all_inner_texts()]
    tab("Today"); print("Today with no schedule:", main.get_by_text(re.compile("No schedule yet. Bring yours in")).count() == 1)
    tab("Schedule"); exc(pg, "tab"); print("empty page says how to start:", main.get_by_text(re.compile("Three ways to start one")).count() == 1, "| import box open:", main.locator('[data-testid="stExpander"]', has_text="Import a schedule").locator('input[type=file]').count() == 1)
    def cell(row, col, text=None, clear=False):
        grid = main.locator('[data-testid="stDataFrame"]').last if main.locator('.st-key-sch_tbl_0, [class*="st-key-sch_tbl_"]').count() == 0 else main.locator('[class*="st-key-sch_tbl_"] [data-testid="stDataFrame"]').first
        grid.scroll_into_view_if_needed(); time.sleep(.7); bb = grid.bounding_box(); x, y = bb["x"] + X[col], bb["y"] + 36 + 35 * row + 17
        pg.mouse.move(x - 9, y - 4); time.sleep(.15); pg.mouse.move(x, y); time.sleep(.15)   # the grid only takes a click from a pointer it has seen move over it
        pg.mouse.click(x, y); time.sleep(.4)
        if clear: pg.keyboard.press("Delete"); time.sleep(.5)
        pg.keyboard.press("Enter"); time.sleep(.5)       # select, then open the cell
        if text is not None: pg.keyboard.type(text, delay=40); time.sleep(.3); pg.keyboard.press("Enter"); time.sleep(.6)
    # ---- bring one in
    box = main.locator('[data-testid="stExpander"]', has_text="Import a schedule")
    box.locator('input[type=file]').set_input_files(f"{S}/t57_in.xlsx"); settle(pg, 3); exc(pg, "upload")
    print("preview:", box.get_by_text(re.compile("6 tasks")).inner_text()[:110])
    box.get_by_role("button", name="Use this schedule").click(); settle(pg, 3); exc(pg, "use")
    print("after import:", metrics(), "|", main.get_by_text(re.compile("is now this project's schedule")).count())
    print("   updated-through line:", main.get_by_text(re.compile("Updated through")).first.inner_text()[:60], "| chart rows:", main.locator(".sch-row").count() - 1)
    pg.screenshot(path=f"{S}/sch2_imported.png")
    f0 = metrics()[1]
    g = main.locator('[class*="st-key-sch_tbl_"] [data-testid="stDataFrame"]').first; g.scroll_into_view_if_needed(); gb = g.bounding_box(); pg.screenshot(path=f"{S}/sch_grid.png", clip={"x": gb["x"], "y": gb["y"], "width": gb["width"], "height": 150})
    # ---- edit a duration, add a task
    cell(4, "Days", "8"); settle(pg, 1.5)
    print("typed a new duration -> unsaved note:", main.get_by_text("Unsaved changes.").count() == 1, "| finish not moved yet:", metrics()[1] == f0)
    cell(6, "Task", "Final clean"); settle(pg, 1.5); cell(6, "After", "6"); settle(pg, 1.5)
    main.get_by_role("button", name="Save changes").click(); settle(pg, 3); exc(pg, "save1")
    last = plans()[-1]["payload"]
    print("saved:", main.locator('[data-testid="stAlert"]', has_text="Saved.").first.inner_text()[:200])
    print("   drywall days:", last["tasks"][4]["work_days"], "| new task:", last["tasks"][-1]["task"], "#", last["tasks"][-1]["wbs"], "after", last["tasks"][-1]["predecessors"], "| baseline taken:", bool(last.get("baseline")), "| finish moved:", metrics()[1] != f0)
    print("   metrics:", metrics())
    # ---- the weekly update: MEP rough-in finished today
    cell(2, "Actual finish", today.strftime("%m%d%Y")); settle(pg, 1.5); pg.screenshot(path=f"{S}/sch_typed.png")
    pv = pg.locator('[class*="st-key-sch_preview"]')
    print(("ok  " if pv.count() and "If you save this" in pv.inner_text() else "!!  ") + "typing an actual date shows what saving it would do, before saving:",
          (pv.inner_text()[:160].replace("\n", " ") if pv.count() else "no preview"))
    main.get_by_role("button", name="Save changes").click(); settle(pg, 3); exc(pg, "save2")
    last = plans()[-1]["payload"]
    print("actual finish typed and saved:", last["tasks"][2]["actual_finish"], "| metrics:", metrics())
    pg.screenshot(path=f"{S}/sch3_updated.png", full_page=True)
    # an actual date in the future is refused
    a0 = nruns(); time.sleep(4); print("idle re-runs on the Schedule tab:", nruns() - a0)
    # ---- date order, baseline, versions
    main.get_by_role("button", name="Put in date order").click(); settle(pg, 3); exc(pg, "order"); print("date order:", main.get_by_text("Tasks are now listed in date order.").count() == 1)
    main.locator('[data-testid="stExpander"]', has_text="Earlier versions").locator("summary").click(); time.sleep(.8)
    ex = main.locator('[data-testid="stExpander"]', has_text="Earlier versions")
    cb = ex.locator('input[role="combobox"]').first; cb.click(); time.sleep(.6)
    if not pg.get_by_role("option").count(): cb.press("ArrowDown"); time.sleep(.8)
    opts = pg.get_by_role("option").all_inner_texts()
    if not opts: pg.screenshot(path=f"{S}/dbg.png", full_page=True); print("!! no options; expander text:", ex.inner_text()[:300])
    print("versions kept:", len(opts), "|", opts[0][-60:], "|", opts[-1][-50:])
    pg.get_by_role("option").nth(len(opts) - 1).click(); settle(pg, 2)
    ex = main.locator('[data-testid="stExpander"]', has_text="Earlier versions")
    if not ex.get_by_role("button", name="Bring this version back").count(): ex.locator("summary").click(); time.sleep(.8)
    ex.get_by_role("button", name="Bring this version back").click(); settle(pg, 3); exc(pg, "restore")
    print("brought back the first version:", main.get_by_text(re.compile("That version is the schedule again")).count() == 1, "| tasks now:", len(plans()[-1]["payload"]["tasks"]), "| versions stored:", len(plans()))
    # ---- the workbook
    with pg.expect_download() as dl: main.get_by_role("button", name="Download Gantt (.xlsx)").click()
    path = f"{S}/t57_gantt.xlsx"; dl.value.save_as(path); wv = openpyxl.load_workbook(path, data_only=True)["Schedule"]
    print("workbook:", dl.value.suggested_filename, "| updated through:", str(wv["D5"].value)[:10], "| first rows:", [(wv.cell(r, 2).value, str(wv.cell(r, 4).value)[:10], wv.cell(r, 8).value) for r in (7, 8, 9)])
    # ---- the pages that read it
    tab("Today"); exc(pg, "today"); txt = main.locator('[data-testid="stTabPanel"]:visible').inner_text().replace("\n", " / ")
    print("Today's schedule box:", txt[txt.index("Schedule ·") - 2: txt.upper().index("OPEN SCHEDULE") + 13] if "Schedule ·" in txt else "!! not there")
    sb = pg.locator('section[data-testid="stSidebar"]'); sb.get_by_role("tab", name="Plan").click(); settle(pg, 1.5)
    print("AI panel: asks before replacing a kept schedule:", sb.get_by_text("Replace the schedule this project is being run from").count() == 1, "| Generate disabled:", sb.get_by_role("button", name="Generate Timeline").is_disabled(), "| no re-date offer:", sb.get_by_role("button", name=re.compile("Re-date")).count() == 0)
    print("   panel summary:", sb.locator(".kv").first.inner_text().replace("\n", " / ")[:170])
    tab("Daily Report"); exc(pg, "daily"); tab("Directory"); exc(pg, "dir"); tab("Progress"); exc(pg, "progress")
    # ---- a schedule whose dates have gone by with nothing recorded
    open(f"{S}/t57_past.csv", "w").write("Task,Start,Finish,After,Trade\n" + "\n".join([f"Demo,{d(0)},{d(4)},,Demolition", f"Framing,{d(7)},{d(11)},1,Framing", f"Rough-in,{d(14)},{d(25)},2,Electrical", f"Drywall,{d(28)},{d(32)},3,Drywall"]) + "\n")
    tab("Schedule"); box = main.locator('[data-testid="stExpander"]', has_text="Import a schedule"); box.locator("summary").click(); time.sleep(.8)
    box.locator('input[type=file]').set_input_files(f"{S}/t57_past.csv"); settle(pg, 3); exc(pg, "upload2")
    print("replacing needs a yes:", box.get_by_role("button", name="Use this schedule").is_disabled())
    box.get_by_text("Replace the schedule this project has now").click(); settle(pg, 1.5); box.get_by_role("button", name="Use this schedule").click(); settle(pg, 3); exc(pg, "use2")
    print("nothing recorded:", metrics(), "|", main.get_by_text(re.compile("Not updated yet")).count() == 1)
    print("   warning:", main.locator('[data-testid="stAlert"]', has_text="Waiting on an update").inner_text()[:230])
    n0 = len(plans()); future = (today + timedelta(days=9)).strftime("%m%d%Y")
    cell(0, "Actual start", future); settle(pg, 1.5); main.get_by_role("button", name="Save changes").click(); settle(pg, 3); exc(pg, "future")
    print("an actual date in the future:", main.locator('[data-testid="stAlert"]', has_text="Not saved").inner_text()[:150], "| stored:", len(plans()) == n0)
    cell(0, "Actual start", (S0).strftime("%m%d%Y"), clear=True); settle(pg, 1); cell(0, "Actual finish", (S0 + timedelta(days=4)).strftime("%m%d%Y")); settle(pg, 1)
    cell(1, "Actual start", (S0 + timedelta(days=8)).strftime("%m%d%Y")); settle(pg, 1); cell(1, "Days left", "4"); settle(pg, 1.5)
    main.get_by_role("button", name="Save changes").click(); settle(pg, 3); exc(pg, "save3"); last = plans()[-1]["payload"]
    print("update saved:", [(t["task"], t["actual_start"], t["actual_finish"], t["remaining"]) for t in last["tasks"][:2]], "| through", last["status_date"], "| baseline", bool(last["baseline"]))
    print("   now:", metrics(), "|", main.get_by_text(re.compile("Waiting on an update —")).count(), "warnings")
    pg.screenshot(path=f"{S}/sch4_slipped.png", full_page=True)
    pg.emulate_media(color_scheme="light"); settle(pg, 2); pg.screenshot(path=f"{S}/sch5_light.png")
    pg.set_viewport_size({"width": 390, "height": 844}); settle(pg, 2.5); exc(pg, "phone"); pg.screenshot(path=f"{S}/sch6_phone.png")
    print("phone: chart", main.locator(".sch").first.bounding_box()["width"], "wide in a", 390, "screen | page scrolls sideways:", pg.evaluate("document.documentElement.scrollWidth > window.innerWidth + 2"))
    print("errors", errs[:3]); # delete the schedule: asks first, then every version goes
    print("errors", errs[:3]); n_before = len(plans())
    print("errors", errs[:3]); main.get_by_text("Delete this schedule", exact=True).first.click(); settle(pg, 1)
    print("errors", errs[:3]); main.get_by_role("button", name="Delete this schedule").click(); settle(pg, 2)
    print("errors", errs[:3]); print(("ok  " if len(plans()) == n_before and main.get_by_text("Delete the whole schedule").count() == 1 else "!!  ") + "Delete asks first and removes nothing yet")
    print("errors", errs[:3]); main.get_by_role("button", name="Yes, delete it").click(); settle(pg, 3)
    print("errors", errs[:3]); print(("ok  " if len(plans()) == 0 and main.get_by_text("No schedule yet").count() >= 1 else "!!  ") + f"after confirming, all {n_before} versions are gone and the page is back to 'No schedule yet' ({len(plans())} left)")
    print("errors", errs[:3]); exc(pg, "delete")
    print("errors", errs[:3]); b.close()
