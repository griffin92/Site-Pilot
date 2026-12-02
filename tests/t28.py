from drive import *
import re
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_context(viewport={"width":1536,"height":900}, color_scheme="dark").new_page()
    open_project(pg, name="Look", pdf=f"{S}/testset2.pdf")
    pg.get_by_role("button", name="Index 8 sheets").click(); settle(pg,5)
    sb = pg.locator('section[data-testid="stSidebar"]')
    sb.get_by_text("Entire set").click(); settle(pg,2); sb.get_by_role("tab", name="Scan").click(); settle(pg,1)
    sb.get_by_role("button", name="Clash Audit").click(); settle(pg,7)
    sb.get_by_role("button", name="Watch List").click(); settle(pg,7)
    box = sb.locator('[data-testid="stExpander"]').filter(has_text="Audit —"); box.locator("summary").click(); settle(pg,1)
    box.get_by_role("button", name="Note").first.click(); settle(pg,3)
    box = sb.locator('[data-testid="stExpander"]').filter(has_text="Audit —")
    for name in ("Draft RFI", "Note", "Dismiss"):
        el = box.get_by_role("button", name=name).first
        fits = el.evaluate("e => { const p = e.querySelector('p') || e; return p.scrollWidth <= p.clientWidth + 1 }") if el.count() else None
        print(name, "| label fully visible:", fits, "|", el.bounding_box() if el.count() else None)
    sb.screenshot(path=f"{S}/n6_side.png")
    wb = sb.locator('[data-testid="stExpander"]').filter(has_text="Watch list —"); wb.locator("summary").click(); settle(pg,1)
    wb.scroll_into_view_if_needed(); sb.screenshot(path=f"{S}/n7_side_watch.png")
    b.close()
