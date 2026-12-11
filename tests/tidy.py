"""Helpers for scripts that drive the grouped layout (run them with SP_CLASSIC=0)."""
from drive import *
import json
MAIN = '[data-testid="stMainBlockContainer"]'
DBF = "/tmp/sp_fake_fb/db.json"
def db(): return json.load(open(DBF))
def rows(col): return list((db().get(col) or {}).values())
def put(col, recs):
    """Write records straight into the fake database: {doc id: record}."""
    d = db(); d.setdefault(col, {}).update(recs); json.dump(d, open(DBF, "w"))
def outer(pg): return pg.locator(f'{MAIN} [data-testid="stTabs"]').first.locator('[role="tablist"]').first.locator('[role="tab"]')
def group(pg, name):
    outer(pg).filter(has_text=name).first.click(); settle(pg, 1.5)
def panel(pg): return pg.locator(f'{MAIN} [role="tabpanel"]:visible').first
def page_(pg, grp, name):
    group(pg, grp)
    panel(pg).locator('[role="tablist"]').first.get_by_role("tab", name=name, exact=True).click(); settle(pg, 1.8)
    return panel(pg).locator('[role="tabpanel"]:visible').first
def reload_saved(pg):
    pg.locator('[data-testid="stPopover"]').filter(has_text="Menu").locator("button").first.click(); time.sleep(1)
    pg.locator('[class*="st-key-reload_saved"] button').first.click(); settle(pg, 7)
    pg.keyboard.press("Escape"); time.sleep(.4)
def broken(pg): return pg.locator('[data-testid="stException"]:visible').count() + pg.get_by_text("ran into a problem", exact=False).count()
def stats(where): return [" ".join(t.split()) for t in where.locator(".chg-stats > div").all_inner_texts()]
def quiet():
    import logging, warnings
    warnings.filterwarnings("ignore"); logging.disable(logging.CRITICAL)
    sys.path.insert(0, ROOT); os.environ["SP_CLASSIC"] = "0"
def pdf_text(data, path="/tmp/_t.pdf"):
    import subprocess
    open(path, "wb").write(data)
    return subprocess.run(["pdftotext", "-layout", path, "-"], capture_output=True, text=True).stdout
