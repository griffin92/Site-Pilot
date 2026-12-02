"""Sheets saved under the old document naming are still read, and the newer save wins."""
from drive import *
import re, json
IF = 'iframe[title="sp_viewer.sp_plan_viewer"]'
DBF = "/tmp/sp_fake_fb/db.json"
with sync_playwright() as p:
    b = p.chromium.launch()
    def session(first=False):
        pg = b.new_context(viewport={"width":1536,"height":900}, color_scheme="dark").new_page()
        if first:
            open_project(pg, name="Legacy", pdf=f"{S}/testset.pdf"); pg.get_by_role("button", name=re.compile("Index 6 sheets")).click(); settle(pg,5)
        else:
            pg.goto(URL); settle(pg,3); pg.get_by_role("button", name="Open project").click(); settle(pg,2)
            pg.get_by_role("button", name="Load saved drawings").click(); settle(pg,6); pg.get_by_role("tab", name="Plan Room").first.click(); settle(pg,3)
        return pg
    def note(pg, fx, text):
        fr = pg.frame_locator(IF); F = [x for x in pg.frames if "sp_plan_viewer" in x.url][0]
        ib = pg.locator(IF).bounding_box(); r = F.evaluate("() => { const r = document.getElementById('stage').getBoundingClientRect(); return [r.left, r.top, r.width, r.height] }")
        fr.locator('button[data-tool="mk"]').click(); time.sleep(.4); fr.locator('button[data-mk="text"]').click(); pg.mouse.click(ib["x"] + r[0] + fx * r[2], ib["y"] + r[1] + .5 * r[3]); time.sleep(.4)
        fr.locator("#aski").fill(text); pg.keyboard.press("Enter"); settle(pg, 2)
    count = lambda pg: (pg.frame_locator(IF).locator('button[data-tool="mk"]').click(), time.sleep(.5), pg.frame_locator(IF).locator("#mkcount").inner_text())[2]
    pg = session(True); note(pg, .3, "first"); pg.close()
    db = json.load(open(DBF)); (k, v), = db["markups"].items(); pid = v["project_id"]
    db["markups"] = {f"{pid}_1": v}; json.dump(db, open(DBF, "w")); print("renamed", k, "->", f"{pid}_1", "(the old naming)")
    pg = session(); print("old-style document read:", count(pg)); note(pg, .6, "second"); pg.close()
    db = json.load(open(DBF)); print("documents now:", [(k, len(json.loads(v["state_json"])["mk"])) for k, v in db["markups"].items()])
    pg = session(); print("fresh session sees:", count(pg)); pg.close(); b.close()
