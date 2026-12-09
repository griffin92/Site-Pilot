"""Opening a project opens its saved drawings. Start the server with SP_AUTOLOAD=1."""
import sys; sys.path.insert(0, "/home/claude/site-pilot/tests")
from drive import *
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1500, "height": 950})
    open_project(pg, name="Auto"); pg.get_by_role("button", name="Index 6 sheets").click(); settle(pg, 4)
    pg.reload(); settle(pg, 4)
    pg.get_by_role("button", name="Open project").click(); settle(pg, 7)
    tabs = pg.locator('[role="tab"]').count()
    print(("ok  " if tabs >= 17 and pg.locator('button:has-text("Load saved drawings")').count() == 0 else "!!  ")
          + f"reopening a project loads its drawings with no button press ({tabs} tabs)")
    print("exceptions:", pg.locator('[data-testid="stException"]').count()); b.close()
