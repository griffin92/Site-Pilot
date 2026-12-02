from drive import *
import collections
def timings(tag):
    rows = [l.split() for l in open("/tmp/sp_timing.log").read().strip().split("\n") if l.strip()]
    runs = sum(1 for r in rows if r[0] == "TOTAL"); agg = collections.defaultdict(list)
    for name, ms in rows: agg[name].append(int(ms))
    print(f"[{tag}] {runs} completed runs")
    for k, v in sorted(agg.items(), key=lambda kv: -max(kv[1])): print(f"    {k:34} last {v[-1]:5} ms   max {max(v):5} ms   calls {len(v)}")
    open("/tmp/sp_timing.log", "w").close()
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width":1500,"height":950}, color_scheme="dark")
    open_project(pg, name="Heavy", pdf=f"{S}/testset5.pdf")
    pg.get_by_role("button", name="Index 8 sheets").click(); settle(pg,10)
    open("/tmp/sp_timing.log", "w").close()
    pg.get_by_role("button", name="▶").last.click(); settle(pg,6); timings("open a new sheet (first time)")
    sb = pg.locator('section[data-testid="stSidebar"]')
    sb.get_by_text("Entire set").click(); settle(pg,3); timings("an unrelated click (sheet already open)")
    sb.get_by_text("Current sheet").click(); settle(pg,3); timings("another unrelated click")
    b.close()
