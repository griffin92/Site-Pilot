from drive import *
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width":1500,"height":950}, color_scheme="dark")
    open_project(pg, name="Probe", pdf=f"{S}/testset2.pdf")
    pg.get_by_role("button", name="Index 8 sheets").click(); settle(pg,4)
    e = pg.locator('[data-testid="stException"]'); print("exc:", e.first.inner_text()[:800] if e.count() else None)
    print(pg.locator('[data-testid="stSelectbox"]').count(), pg.locator(".sheet-count").all_inner_texts())
    print([x.get_attribute("data-testid") for x in pg.locator('[data-testid*="ill"]').all()][:6])
    print(pg.evaluate("() => [...document.querySelectorAll('button')].map(b => b.innerText).filter(t => t.includes('·')).slice(0,10)"))
    pg.screenshot(path=f"{S}/r2_probe.png"); b.close()
