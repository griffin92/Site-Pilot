from drive import *
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width":1500,"height":950}, color_scheme="dark")
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e))); pg.on("console", lambda m: errs.append("console:"+m.text) if m.type=="error" else None)
    pg.goto(URL); settle(pg,3); pg.screenshot(path=f"{S}/n0_gate.png")
    open_project(pg); pg.screenshot(path=f"{S}/n1_loaded.png")
    exc = pg.locator('[data-testid="stException"]')
    print("exceptions:", exc.count(), exc.first.inner_text()[:1500] if exc.count() else "")
    pg.get_by_role("button", name="Index 6 sheets").click(); settle(pg,4); pg.screenshot(path=f"{S}/n2_indexed.png")
    print("exceptions:", exc.count(), exc.first.inner_text()[:1500] if exc.count() else "")
    sel = pg.locator('[data-testid="stSelectbox"]').first
    print("sheet:", sel.inner_text()[:40])
    pg.get_by_role("button", name="▶").click(); settle(pg,2); print("next:", sel.inner_text()[:40])
    pg.get_by_role("button", name="▶").click(); settle(pg,2); print("next2:", sel.inner_text()[:40])
    pg.get_by_role("button", name="◀").click(); settle(pg,2); print("prev:", sel.inner_text()[:40])
    pg.screenshot(path=f"{S}/n3_nav.png")
    print("errors", errs[:8])
    b.close()
