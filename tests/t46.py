"""Switch a project to a different drawing set, switch back, and remove the drawings."""
from drive import *
import re, json, os
IF = 'iframe[title="sp_viewer.sp_plan_viewer"]'
def exc(pg, tag):
    if pg.locator('[data-testid="stException"]').count(): print(f"!! EXCEPTION at {tag}:", pg.locator('[data-testid="stException"]').first.inner_text()[:1500])
    if pg.get_by_text("hit a problem").count(): print(f"!! SECTION PROBLEM at {tag}:", pg.locator("code").first.inner_text()[-1500:])
blobs = lambda: sorted(f.split("__")[-1] for f in os.listdir("/tmp/sp_fake_fb/blobs") if f.endswith(".pdf"))
def rec():
    p_ = list(json.load(open("/tmp/sp_fake_fb/db.json"))["projects"].values())[0]; return {k: p_.get(k) for k in ("pdf_name", "sheet_count")} | {"sig": (p_.get("pdf_sig") or "")[:8], "index": len(p_.get("drawing_index") or {})}
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_context(viewport={"width":1536,"height":900}, color_scheme="dark").new_page()
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    open_project(pg, name="Aiko", pdf=f"{S}/testset.pdf")
    pg.get_by_role("button", name=re.compile("Index 6 sheets")).click(); settle(pg,5)
    fr = pg.frame_locator(IF); F = lambda: [x for x in pg.frames if "sp_plan_viewer" in x.url][0]
    def at(fx, fy):
        ib = pg.locator(IF).bounding_box(); r = F().evaluate("() => { const r = document.getElementById('stage').getBoundingClientRect(); return [r.left, r.top, r.width, r.height] }"); return ib["x"] + r[0] + fx * r[2], ib["y"] + r[1] + fy * r[3]
    fr.locator('button[data-tool="mk"]').click(); time.sleep(.4); fr.locator('button[data-mk="text"]').click(); pg.mouse.click(*at(.5, .5)); time.sleep(.4)
    fr.locator("#aski").fill("Old set note"); pg.keyboard.press("Enter"); settle(pg, 2)
    pg.get_by_role("tab", name="Notes").first.click(); settle(pg, 2); pg.get_by_placeholder(re.compile("Change basement door")).fill("Keep me"); pg.get_by_role("button", name="Add note").click(); settle(pg, 2)
    print("start:", rec(), "| stored files:", blobs())
    def settings(): pg.get_by_role("button", name="Settings").click(); time.sleep(.8)
    # ---- switch to another set
    settings(); print("settings says:", pg.get_by_text(re.compile("On this project:")).first.inner_text())
    pg.locator('[data-testid="stPopoverBody"] input[type=file]').first.set_input_files(f"{S}/testset2.pdf"); settle(pg, 3)
    pg.get_by_role("button", name=re.compile("Switch to testset2.pdf")).click(); settle(pg, 5); exc(pg, "swap")
    print("after switch:", rec(), "| stored files:", blobs())
    print("  messages:", [m.inner_text()[:110].replace("\n", " ") for m in pg.locator('[data-testid="stAlert"]').all()][:3])
    print("  index prompt:", pg.get_by_role("button", name=re.compile("Index 8 sheets")).count() == 1)
    pg.get_by_role("button", name=re.compile("Index 8 sheets")).click(); settle(pg, 5); exc(pg, "index2")
    fr.locator('button[data-tool="mk"]').click(); time.sleep(.5); print("  markups on the new set's first sheet:", repr(fr.locator("#mkcount").inner_text()))
    fr.locator('button[data-mk="text"]').click(); pg.mouse.click(*at(.4, .4)); time.sleep(.4); fr.locator("#aski").fill("New set note"); pg.keyboard.press("Enter"); settle(pg, 2)
    print("  stored markups:", [(k, v["sig"][:6], [m.get("text") for m in json.loads(v["state_json"]).get("mk", [])]) for k, v in json.load(open("/tmp/sp_fake_fb/db.json"))["markups"].items()])
    pg.get_by_role("tab", name="Notes").first.click(); settle(pg, 2); print("  note still there:", pg.get_by_text("Keep me").count() > 0)
    # the same set again -> says so
    settings(); pg.locator('[data-testid="stPopoverBody"] input[type=file]').first.set_input_files(f"{S}/testset2.pdf"); settle(pg, 3)
    pg.get_by_role("button", name=re.compile("Switch to testset2.pdf")).click(); settle(pg, 3); print("same set again ->", pg.get_by_text(re.compile("already has")).count() > 0); pg.keyboard.press("Escape"); time.sleep(.5)
    # a fresh session loads the NEW one
    pg2 = b.new_context(viewport={"width":1536,"height":900}, color_scheme="dark").new_page()
    pg2.goto(URL); settle(pg2,3); pg2.get_by_role("button", name="Open project").click(); settle(pg2,2)
    print("fresh session offers:", pg2.get_by_text(re.compile("On file:")).first.inner_text()); pg2.get_by_role("button", name="Load saved drawings").click(); settle(pg2,6)
    print("  and opens with", pg2.locator(".sheet-count").first.inner_text() if pg2.locator(".sheet-count").count() else "?", "| exceptions", pg2.locator('[data-testid="stException"]').count()); pg2.close()
    # ---- back to the first set: its markup returns
    pg.reload(); settle(pg, 4); pg.get_by_role("button", name="Open project").click(); settle(pg,2); pg.get_by_role("button", name="Load saved drawings").click(); settle(pg,6)
    settings(); pg.locator('[data-testid="stPopoverBody"] input[type=file]').first.set_input_files(f"{S}/testset.pdf"); settle(pg, 3)
    pg.get_by_role("button", name=re.compile("Switch to testset.pdf")).click(); settle(pg, 5); exc(pg, "swap back")
    pg.get_by_role("button", name=re.compile("Index 6 sheets")).click(); settle(pg, 5)
    fr = pg.frame_locator(IF); fr.locator('button[data-tool="mk"]').click(); time.sleep(.5)
    print("back on the first set:", rec(), "| stored:", blobs(), "| its markup:", fr.locator("#mkcount").inner_text())
    # ---- remove
    settings(); pg.get_by_text("Remove the drawings without loading new ones").click(); time.sleep(.6)
    pg.get_by_role("button", name="Remove drawings").click(); settle(pg, 4); exc(pg, "remove")
    print("after remove:", rec(), "| stored:", blobs())
    print("  message:", [m.inner_text()[:90].replace("\n", " ") for m in pg.locator('[data-testid="stAlert"]').all()][:2], "| load card:", pg.get_by_text("Load Drawings").count() > 0, "| offers a saved file:", pg.get_by_role("button", name="Load saved drawings").count() > 0)
    settings(); pg.screenshot(path=f"{S}/swap_removed.png"); print("  settings now:", pg.get_by_text(re.compile("No drawing set on this project")).count() > 0); pg.keyboard.press("Escape")
    print("errors", errs[:3]); b.close()
