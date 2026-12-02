from drive import *
import json
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width":1500,"height":950}, color_scheme="dark")
    pg.goto(URL); settle(pg,3); pg.locator(".st-key-open_proj button").click(); settle(pg,2)
    pg.get_by_role("button", name="Load saved drawings").click(); settle(pg,5)
    pg.get_by_role("tab", name="Daily Report").click(); settle(pg,2)
    grid = pg.locator('[data-testid="stDataFrame"]').first; grid.scroll_into_view_if_needed(); time.sleep(.5); box = grid.bounding_box(); print("grid box", {k: round(v) for k, v in box.items()})
    def cell(col_x, text):
        pg.mouse.click(box["x"] + col_x, box["y"] + 53); time.sleep(.3); pg.keyboard.type(text); time.sleep(.2); pg.keyboard.press("Enter"); time.sleep(.5)
    cell(600, "Framing"); cell(790, "4"); cell(930, "6.5")
    pg.screenshot(path=f"{S}/d6_grid.png", clip={"x": box["x"], "y": box["y"]-10, "width": box["width"], "height": 120})
    pg.get_by_role("button", name="Save report").click(); settle(pg,3)
    e = pg.locator('[data-testid="stException"]'); print("exc:", e.first.inner_text()[:800] if e.count() else None)
    print("saved:", [x[:90] for x in pg.locator('[data-testid="stAlertContainer"]').all_inner_texts() if "Daily report" in x])
    b.close()
