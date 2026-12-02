from drive import *
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width":1500,"height":950}, color_scheme="dark")
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(URL); settle(pg,3); pg.screenshot(path=f"{S}/b0_gate.png")
    open_project(pg); pg.screenshot(path=f"{S}/b1_loaded.png")
    pg.get_by_role("button", name="Index 6 sheets").click(); settle(pg,3); pg.screenshot(path=f"{S}/b2_indexed.png")
    # next sheet
    pg.get_by_role("button", name="▶").click(); settle(pg,2)
    print("after next:", pg.locator('[data-testid="stSelectbox"]').first.inner_text()[:60])
    pg.get_by_role("button", name="▶").click(); settle(pg,2)
    print("after next2:", pg.locator('[data-testid="stSelectbox"]').first.inner_text()[:60])
    pg.screenshot(path=f"{S}/b3_nav.png")
    print("errors", errs)
    b.close()
