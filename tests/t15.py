from drive import *
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width":1500,"height":950}, color_scheme="dark")
    logs = []; pg.on("console", lambda m: logs.append(m.text) if "SPDBG" in m.text else None)
    pg.goto(URL); settle(pg,3); pg.locator(".st-key-open_proj button").click(); settle(pg,2)
    pg.get_by_role("button", name="Load saved drawings").click(); settle(pg,5)
    pg.get_by_role("tab", name="Punch List").click(); settle(pg,2)
    logs.append("---- open item")
    pg.get_by_role("button", name="Open item").click(); settle(pg,2.5)
    logs.append("---- show on drawing")
    pg.get_by_role("dialog").get_by_role("button", name="Show on drawing").click(); settle(pg,4)
    fr = pg.frame_locator('iframe[title="sp_viewer.sp_plan_viewer"]'); print("zoom", fr.locator("#pct").inner_text())
    print("\n".join(logs[-22:])); b.close()
