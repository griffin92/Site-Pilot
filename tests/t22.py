"""One section fails: the others, and the side panel, must still be there."""
from drive import *
import os
def state(pg, sb, tag):
    out = {}
    for tab in ("Plan Room", "Daily Report", "Punch List", "Photos", "RFIs", "Estimator"):
        pg.get_by_role("tab", name=tab).first.click(); settle(pg, 1.2)
        panel = pg.locator('[data-baseweb="tab-panel"]:visible, [role="tabpanel"]:visible').first
        txt = panel.inner_text() if panel.count() else ""
        out[tab] = ("PROBLEM NOTE" if "hit a problem" in txt else f"{len(txt)} chars")
    box = sb.bounding_box() if sb.count() else None
    print(f"{tag}: side panel {'on screen' if box and box['width'] > 100 else 'MISSING'}, ask box {sb.get_by_role('button', name='Ask the drawings').count()} | uncontained exceptions: {pg.locator('[data-testid=stException]').count()}")
    print("   ", out)
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width":1500,"height":950}, color_scheme="dark")
    open_project(pg, name="Contain", pdf=f"{S}/testset2.pdf")
    pg.get_by_role("button", name="Index 8 sheets").click(); settle(pg,5)
    sb = pg.locator('section[data-testid="stSidebar"]')
    state(pg, sb, "healthy            ")
    open("/tmp/sp_break","w").write("sp_daily"); state(pg, sb, "daily report broken")
    pg.get_by_role("tab", name="Daily Report").first.click(); settle(pg,1.5)
    print("    what the user reads:", pg.locator('[data-testid="stAlertContainer"]:visible').first.inner_text()[:150].replace("\n"," "))
    pg.screenshot(path=f"{S}/c1_contained.png")
    open("/tmp/sp_break","w").write("sp_ai_panel"); state(pg, sb, "AI panel broken    ")
    print("    side panel says:", sb.inner_text()[:90].replace("\n"," "))
    os.remove("/tmp/sp_break"); state(pg, sb, "healed             ")
    b.close()
