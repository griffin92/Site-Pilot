"""Schedule: Start and Finish typed by hand, and tasks dragged into a new order."""
from drive import *
import json, openpyxl
from datetime import date, timedelta
bad = 0
def ok(cond, text):
    global bad; bad += 0 if cond else 1; print(("ok  " if cond else "!!  ") + text)
def plans(): return sorted([a for a in json.load(open("/tmp/sp_fake_fb/db.json")).get("artifacts", {}).values() if a["kind"] == "timeline"], key=lambda a: a["created"])

# ---- the rule for typed dates, with no browser
sys.path.insert(0, ROOT)
import logging, warnings
warnings.filterwarnings("ignore"); logging.disable(logging.CRITICAL)
import sp_schedule_panel as panel
D = date
base = [{"id": "a", "Task": "Demo", "Days": 3, "After": "", "Start": D(2027, 1, 4), "Finish": D(2027, 1, 6), "Actual start": None, "Not before": None},
        {"id": "b", "Task": "Framing", "Days": 5, "After": "1", "Start": D(2027, 1, 7), "Finish": D(2027, 1, 13), "Actual start": None, "Not before": None},
        {"id": "c", "Task": "Rough-in", "Days": 4, "After": "2", "Start": D(2027, 1, 14), "Finish": D(2027, 1, 19), "Actual start": D(2027, 1, 14), "Not before": None}]
def typed(i, **kw):
    rows = [dict(r) for r in base]; rows[i].update(kw); return panel._hand_dates(rows, base, set())
rows, notes = typed(1, Start=D(2027, 1, 11))
ok(rows[1]["Not before"] == D(2027, 1, 11) and rows[1]["After"] == "1" and not notes, "a later Start becomes Not before, and the task still follows what it followed")
rows, notes = typed(1, Start=D(2027, 1, 5))
ok(rows[1]["Not before"] == D(2027, 1, 5) and rows[1]["After"] == "" and len(notes) == 1, f"an earlier Start drops the link that was holding it, and says so ({notes[:1]})")
rows, notes = typed(1, Finish=D(2027, 1, 15))
ok(rows[1]["Days"] == 7, f"a later Finish becomes more Days: Thu Jan 7 to Fri Jan 15 is 7 working days ({rows[1]['Days']})")
rows, notes = typed(1, Start=D(2027, 1, 11), Finish=D(2027, 1, 12))
ok(rows[1]["Days"] == 2 and rows[1]["Not before"] == D(2027, 1, 11), f"Start and Finish typed together: 2 days from the new start ({rows[1]['Days']})")
rows, notes = typed(1, Finish=D(2027, 1, 1))
ok(rows[1]["Days"] == 5 and len(notes) == 1, "a Finish before the start is ignored, and says so")
rows, notes = typed(2, Start=D(2027, 1, 20))
ok(rows[2].get("Not before") is None and rows[2]["Start"] == D(2027, 1, 14) and len(notes) == 1, "work already under way keeps its start: Actual start is the one to change")
rows, notes = panel._hand_dates([dict(r) for r in base], base, set())
ok(rows == base and not notes, "nothing typed, nothing changed")

# ---- in the app
today = date.today(); S0 = today + timedelta(days=(7 - today.weekday()) % 7 + 7)       # a Monday, next week or the one after
d = lambda n: (S0 + timedelta(days=n)).strftime("%m/%d/%Y")
wb = openpyxl.Workbook(); ws = wb.active; ws.append(["ID", "Task Name", "Start", "Finish", "Predecessors"])
for r in [(1, "Demo", d(0), d(2), ""), (2, "Framing", d(3), d(9), "1"), (3, "Rough-in", d(10), d(15), "2"), (4, "Drywall", d(16), d(21), "3")]: ws.append(list(r))
wb.save(f"{S}/t66_in.xlsx")
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1536, "height": 1100})
    open_project(pg, name="Order job"); pg.get_by_role("button", name="Index 6 sheets").click(); settle(pg, 5)
    main = pg.locator('[data-testid="stMain"]'); main.get_by_role("tab", name="Schedule", exact=True).click(); settle(pg, 2)
    main.locator('[data-testid="stExpander"]', has_text="Import a schedule").locator("input[type=file]").set_input_files(f"{S}/t66_in.xlsx"); settle(pg, 4)
    main.get_by_role("button", name="Use this schedule").click(); settle(pg, 4)
    names = lambda: [t["task"] for t in plans()[-1]["payload"]["tasks"]]
    ok(names() == ["Demo", "Framing", "Rough-in", "Drywall"], f"schedule in: {names()}")
    ends = lambda: {t["task"]: (t["start"].isoformat(), t["end"].isoformat()) for t in __import__("sp_schedule").scheduled(plans()[-1]["payload"])}
    before = ends()

    # type a later Start for Rough-in (row 3): the preview shows it and what follows it move
    grid = main.locator('[class*="st-key-sch_tbl_"] [data-testid="stDataFrame"]').first
    grid.scroll_into_view_if_needed(); time.sleep(.7); bb = grid.bounding_box(); x, y = bb["x"] + 640, bb["y"] + 36 + 35 * 2 + 17
    pg.mouse.move(x - 9, y - 4); time.sleep(.15); pg.mouse.move(x, y); time.sleep(.15); pg.mouse.click(x, y); time.sleep(.4)
    pg.keyboard.press("Enter"); time.sleep(.5); pg.keyboard.type((S0 + timedelta(days=14)).strftime("%m%d%Y"), delay=40); time.sleep(.3); pg.keyboard.press("Enter"); settle(pg, 2)
    pv = pg.locator('[class*="st-key-sch_preview"]')
    text = pv.inner_text() if pv.count() else ""
    ok("If you save this" in text and "Rough-in" in text and "Drywall" in text, "typing a Start for Rough-in shows it and Drywall moving, before saving")
    main.get_by_role("button", name="Save changes").click(); settle(pg, 4)
    after = ends(); want = (S0 + timedelta(days=14)).isoformat()
    ok(after["Rough-in"][0] == want, f"saved: Rough-in starts on the date typed ({after['Rough-in'][0]} vs {want})")
    ok(after["Drywall"][0] > before["Drywall"][0] and after["Framing"] == before["Framing"], "what follows it moved with it, what comes before did not")

    # reorder: move Demo down one with the arrow, save
    main.locator('[data-testid="stExpander"]', has_text="Reorder tasks").locator("summary").first.click(); settle(pg, 2)
    fr = next(f for f in pg.frames if "sp_sorter" in (f.url or ""))
    ok(fr.locator("li").count() == 4, f"the reorder list has the four tasks ({fr.locator('li').count()})")
    fr.locator("li").nth(0).locator("button.down").click(); settle(pg, 2)
    ok(main.get_by_role("button", name="Save this order").count() == 1 and names()[0] == "Demo", "moving a task offers Save this order, and saves nothing yet")
    dates_before = ends()
    main.get_by_role("button", name="Save this order").click(); settle(pg, 4)
    ok(names() == ["Framing", "Demo", "Rough-in", "Drywall"], f"saved in the new order: {names()}")
    ok(ends() == dates_before, "and no date moved: the links followed the new numbers")

    # drag: Drywall (last) to the top by its handle
    main.locator('[data-testid="stExpander"]', has_text="Reorder tasks").locator("summary").first.click(); settle(pg, 2)
    main.locator('[data-testid="stExpander"]', has_text="Reorder tasks").scroll_into_view_if_needed(); time.sleep(.5)
    fr = next(f for f in pg.frames if "sp_sorter" in (f.url or ""))
    g = fr.locator("li").nth(3).locator(".grip").bounding_box(); t0 = fr.locator("li").nth(0).bounding_box()
    pg.mouse.move(g["x"] + 6, g["y"] + 8); pg.mouse.down(); pg.mouse.move(g["x"] + 6, g["y"] - 30, steps=5); pg.mouse.move(t0["x"] + 20, t0["y"] + 3, steps=8); pg.mouse.up(); settle(pg, 2)
    main.get_by_role("button", name="Save this order").click(); settle(pg, 4)
    ok(names() == ["Drywall", "Framing", "Demo", "Rough-in"], f"dragged to the top and saved: {names()}")
    ok(pg.locator('[data-testid="stException"]').count() == 0, "no errors on the page")
    print("exceptions:", pg.locator('[data-testid="stException"]').count())
    print("FAILED" if bad else "ALL OK", bad); b.close()
