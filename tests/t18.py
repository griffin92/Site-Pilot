"""Reproduce the deploy failure: a module changes on disk and Streamlit does NOT notice."""
from drive import *
import os, subprocess, time as _t
V = ROOT + "/sp_viewer.py"
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width":1500,"height":950}, color_scheme="dark")
    open_project(pg, name="Stale", pdf=f"{S}/testset2.pdf"); settle(pg,3)
    exc = lambda: pg.locator('[data-testid="stException"]').count()
    print("loaded, exceptions:", exc(), "| viewer:", pg.locator('iframe[title="sp_viewer.sp_plan_viewer"]').count())
    # 'deploy': the module on disk changes its interface; the file watcher is off, so nothing reloads it
    src = open(V).read()
    open(V, "w").write(src.replace("def render(proj, file_bytes, page_num, sheet_label, drawing_index=None, pins=None,", "def render(proj, file_bytes, page_num, sheet_label, drawing_index=None, pins=None, marker=open('/tmp/sp_reimported','a').write('x'),"))
    _t.sleep(1.2)
    sb = pg.locator('section[data-testid="stSidebar"]'); sb.get_by_text("Entire set").click(); settle(pg,4)
    print("after the module changed on disk: exceptions:", exc(), "| module re-imported:", os.path.exists("/tmp/sp_reimported"), "| viewer:", pg.locator('iframe[title="sp_viewer.sp_plan_viewer"]').count())
    sb.get_by_text("Current sheet").click(); settle(pg,3)
    n = len(open("/tmp/sp_reimported").read()) if os.path.exists("/tmp/sp_reimported") else 0
    sb.get_by_text("Entire set").click(); settle(pg,3)
    print("re-imported again on later clicks (should be False):", (len(open("/tmp/sp_reimported").read()) if os.path.exists("/tmp/sp_reimported") else 0) != n)
    open(V, "w").write(src); b.close()
