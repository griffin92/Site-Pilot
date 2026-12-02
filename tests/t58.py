"""A re-issued set: the work on the old one comes over by sheet number, moves with the drawing, and scales with the sheet.
Also: finding a word anywhere in the set."""
from drive import *
import re, json, os, hashlib, warnings, logging
warnings.filterwarnings("ignore"); logging.disable(logging.WARNING)
sys.path.insert(0, ROOT)
from fpdf import FPDF
DBF = "/tmp/sp_fake_fb/db.json"
def exc(pg, tag):
    if pg.locator('[data-testid="stException"]').count(): print(f"!! EXCEPTION at {tag}:", pg.locator('[data-testid="stException"]').first.inner_text()[:1800])
    if pg.get_by_text("hit a problem").count(): print(f"!! SECTION PROBLEM at {tag}:", pg.locator("code").first.inner_text()[-1800:])
def nruns(): return sum(1 for l in open("/tmp/sp_timing.log") if l.startswith("TOTAL"))
ok = lambda name, cond, extra="": print(("ok  " if cond else "!!  ") + name, "" if cond else extra)
near = lambda a, b, tol=0.02: all(abs(x - y) <= tol for x, y in zip(a, b))

# ---- two issues of one set, drawn here so every position is known
def words(prefix): return [(f"{prefix}{i:02d}", 2 + 3.1 * (i % 10), 2.5 + 2.6 * (i // 10)) for i in range(60)]
def sheet(pdf, number, title, items, size=(36, 24), k=1.0):
    pdf.add_page(format=(size[0] * 72, size[1] * 72)); pdf.set_font("Helvetica", size=11 * k)
    pdf.rect(36 * k, 36 * k, (size[0] - 1) * 72, (size[1] - 1) * 72)
    for text, x, y in items: pdf.text(x * 72, y * 72, text)
    pdf.set_font("Helvetica", size=20 * k); pdf.text((size[0] - 5.5 * k) * 72, (size[1] - 1.2 * k) * 72, number); pdf.text((size[0] - 5.5 * k) * 72, (size[1] - 0.8 * k) * 72, title)
def build(path, sheets):
    pdf = FPDF(unit="pt"); pdf.set_auto_page_break(False)
    for s in sheets: sheet(pdf, *s)
    pdf.output(path)
A1, A2, A3, A4, A6 = words("KIT"), words("RCP"), words("DET"), words("SEC"), words("ELV")
build(f"{S}/t58_old.pdf", [("A-101", "FLOOR PLAN", A1), ("A-201", "CEILING PLAN", A2), ("A-301", "DETAILS", A3), ("A-401", "SECTIONS", A4), ("A-601", "ELEVATIONS", A6)])
build(f"{S}/t58_new.pdf", [
    ("A-601", "ELEVATIONS", [(t, x * .5, y * .5) for t, x, y in A6], (18, 12), .5),                 # re-issued half size
    ("A-101", "FLOOR PLAN", A1 + [("ADDED01", 30, 20)]),                                              # nothing moved
    ("A-501", "NEW DETAILS", words("NEW")),                                                         # a sheet that wasn't there
    ("A-301", "DETAILS", [(t, x + (2.0 if x > 18 else 0), y + (1.0 if x > 18 else 0)) for t, x, y in A3]),   # the right-hand details moved
    ("A-201", "CEILING PLAN", [(t, x + 1.5, y + 0.75) for t, x, y in A2])])                          # the whole plan shifted
OLD_NAMES = "A-101 - FLOOR PLAN|A-201 - CEILING PLAN|A-301 - DETAILS|A-401 - SECTIONS|A-601 - ELEVATIONS"
NEW_NAMES = "A-601 - ELEVATIONS|A-101 - FLOOR PLAN|A-501 - NEW DETAILS|A-301 - DETAILS|A-201 - CEILING PLAN"

# ---- the lining-up, with no browser
import sp_carry as carry, sp_find as find, sp_viewer as viewer, sp_ai as ai
old_b, new_b = open(f"{S}/t58_old.pdf", "rb").read(), open(f"{S}/t58_new.pdf", "rb").read()
anch = carry._anchors(old_b, 3); ok("words printed once on a sheet are remembered with their places", len(anch) >= 60 and any(a[0] == "DET07" for a in anch), len(anch))
at, pairs = carry.aligner(anch, ai.page_text(new_b, 4)); l, r = at(5, 5), at(27, 10)
ok("a mark on the side that stayed is left alone; one on the side that moved goes with it", near(l[:2], (0, 0)) and l[2] == "ok" and near(r[:2], (2.0, 1.0)) and r[2] == "ok", (l, r))
at, _ = carry.aligner(carry._anchors(old_b, 2), ai.page_text(new_b, 5)); ok("a whole plan shifted on its sheet", near(at(10, 10)[:2], (1.5, 0.75)), at(10, 10))
at, _ = carry.aligner(carry._anchors(old_b, 5), ai.page_text(new_b, 1), 0.5); ok("a half-size re-issue: scaled, then nothing left to move", near(at(5, 5)[:2], (0, 0), .03), at(5, 5))
at, _ = carry.aligner(anch, []); ok("no text on the new sheet: nothing to go by, and it says so", at(5, 5) == (0.0, 0.0, "blind"))
ok("find: counts across the set", find.search(new_b, "det07") == ([(4, 1)], True) and len(find.search(new_b, "KIT")[0]) == 1 and find.search(new_b, "KIT")[0][0] == (2, 60), find.search(new_b, "KIT")[0][:2])
ok("find: a two-word phrase, boxed where it is printed", find.search(new_b, "ceiling plan")[0] == [(5, 1)] and len(find.boxes(new_b, 5, "ceiling plan")) == 1 and len(find.boxes(new_b, 2, "KIT")) == 60, find.search(new_b, "ceiling plan"))
ok("find: nothing there", find.search(new_b, "zzzq") == ([], True))

with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(viewport={"width":1536,"height":1000}, color_scheme="dark"); pg = ctx.new_page()
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    open("/tmp/sp_fake_names", "w").write(OLD_NAMES)
    open_project(pg, name="Reissue job", pdf=f"{S}/t58_old.pdf"); pg.get_by_role("button", name=re.compile("Index 5 sheets")).click(); settle(pg,6); exc(pg, "open")
    db = json.load(open(DBF)); pid, proj = next(iter(db["projects"].items())); sig = proj["pdf_sig"]; tag = re.sub(r"[^A-Za-z0-9]", "", sig)[:14]
    # ---- work on the old set, written straight into the store
    def state(page, st, legacy=False):
        db.setdefault("markups", {})[f"{pid}_{page}" if legacy else f"{pid}_{tag}_{page}"] = {"project_id": pid, "page": page, **({} if legacy else {"sig": sig}),
            "state_json": json.dumps(st), "updated": "2026-11-20T10:00:00"}
    T = lambda i, x, y, s=1: {"id": f"t{i}", "l": "elec", "s": s, "ts": {str(k): "2026-11-20" for k in range(1, s + 1)}, "x": x, "y": y}
    state(1, {"scale": {"k": 48, "label": "1/4\" = 1'-0\"", "source": "preset"}, "items": [{"id": "m1", "type": "len", "name": "Bar", "pts": [[4, 4], [10, 4]], "k": 48}], "track": [T(1, 5, 5, 2), T(2, 20, 9)], "mk": []}, legacy=True)
    state(2, {"scale": None, "items": [], "track": [T(3, 10, 10)], "mk": [{"id": "k1", "t": "text", "pts": [[12, 6]], "text": "verify soffit", "d": "2026-11-20"}]})
    state(3, {"scale": None, "items": [], "track": [T(4, 5, 5), T(5, 27, 10)], "mk": [{"id": "k2", "t": "cloud", "pts": [[25, 8], [29, 12]], "d": "2026-11-20"}]})
    state(4, {"scale": None, "items": [], "track": [T(6, 9, 9)], "mk": []})
    state(5, {"scale": {"k": 48, "label": "1/4\" = 1'-0\"", "source": "preset"}, "items": [{"id": "m2", "type": "len", "name": "Counter", "pts": [[6, 6], [14, 6]], "k": 48}], "track": [], "mk": []})
    db.setdefault("punch", {})[f"{pid}_1"] = {"project_id": pid, "n": 1, "description": "Patch soffit", "page": 2, "x": 8.0, "y": 8.0, "sig": sig, "status": "Open", "created": "2026-11-20T10:00:00", "due": "2026-12-20", "location": "", "trade": "", "priority": "Normal", "closed": ""}
    db.setdefault("blocking", {})[f"{pid}_1"] = {"project_id": pid, "n": 1, "item": "Grab bar", "tag": "DET36", "room": "", "status": "Needed", "page": 3, "sig": sig, "boxes": [{"x": 20.6, "y": 10.2, "w": .5, "h": .15}]}
    db.setdefault("track_photos", {})[f"{pid}_t1_1"] = {"id": f"{pid}_t1_1", "project_id": pid, "sig": sig, "page": 1, "marker": "t1", "key": "x.jpg", "at": "2026-11-20T10:00:00"}
    json.dump(db, open(DBF, "w"))
    pg.reload(); settle(pg, 4); pg.get_by_role("button", name="Open project").click(); settle(pg,2); pg.get_by_role("button", name="Load saved drawings").click(); settle(pg,6); exc(pg, "reopen")
    main = pg.locator('[data-testid="stMain"]')
    # ---- the re-issue arrives
    open("/tmp/sp_fake_names", "w").write(NEW_NAMES)
    pg.get_by_role("button", name="Settings").click(); time.sleep(.8); pop = pg.locator('[data-testid="stPopoverBody"]')
    pop.locator('input[type=file]').set_input_files(f"{S}/t58_new.pdf"); settle(pg, 3); pop.get_by_role("button", name=re.compile("Switch to")).click(); settle(pg, 6); exc(pg, "swap")
    print("switched:", main.locator('[data-testid="stAlert"]').first.inner_text()[:230].replace("\n", " "))
    db = json.load(open(DBF)); meta = next(iter(db.get("past_sets", {}).values()), None)
    ok("the old set was recorded as it left", bool(meta) and sorted(meta["pages"]) == ["1", "2", "3", "4", "5"] and meta["pages"]["3"]["anchors"] >= 60 and meta["pages"]["1"]["num"] == "A101", meta and meta["pages"].get("3"))
    ok("work saved before sets had fingerprints is now marked as the old set's", db["markups"][f"{pid}_1"].get("sig") == sig)
    ok("no offer before the new sheets have names", main.locator(".st-key-carry_card").count() == 0)
    pg.get_by_role("button", name=re.compile("Index 5 sheets")).click(); settle(pg, 7); exc(pg, "index2")
    card = main.locator(".st-key-carry_card"); ok("offered once the sheets are named", card.count() == 1)
    print("card:", card.inner_text().replace("\n", " / ")[:330])
    pg.screenshot(path=f"{S}/carry1_offer.png")
    a0 = nruns(); time.sleep(4); print("idle re-runs with the offer open:", nruns() - a0)
    card.get_by_role("button", name=re.compile("Bring it over")).click(); settle(pg, 6); exc(pg, "carry")
    print("result:", " | ".join(a.inner_text().replace("\n", " ")[:260] for a in main.locator('[data-testid="stAlert"]').all()[:2]))
    db = json.load(open(DBF)); newsig = next(iter(db["projects"].values()))["pdf_sig"]; ntag = re.sub(r"[^A-Za-z0-9]", "", newsig)[:14]
    got = lambda page: json.loads(db["markups"][f"{pid}_{ntag}_{page}"]["state_json"]) if f"{pid}_{ntag}_{page}" in db["markups"] else None
    s2, s5, s4, s1 = got(2), got(5), got(4), got(1)
    ok("A-101 (now page 2): everything where it was", s2 and near(s2["items"][0]["pts"][0], (4, 4)) and near((s2["track"][0]["x"], s2["track"][0]["y"]), (5, 5)) and s2["track"][0]["s"] == 2 and s2["scale"]["k"] == 48, s2)
    ok("A-201 (now page 5): the plan moved 1.5 x 0.75 and the marks went with it", s5 and near((s5["track"][0]["x"], s5["track"][0]["y"]), (11.5, 10.75)) and near(s5["mk"][0]["pts"][0], (13.5, 6.75)), s5)
    ok("A-301 (now page 4): left side stays, right side moved 2 x 1", s4 and near((s4["track"][0]["x"], s4["track"][0]["y"]), (5, 5)) and near((s4["track"][1]["x"], s4["track"][1]["y"]), (29, 11)) and near(s4["mk"][0]["pts"][0], (27, 9)), s4)
    ok("A-601 (now page 1, half size): half the paper, same feet", s1 and near(s1["items"][0]["pts"][1], (7, 3)) and abs(s1["items"][0]["k"] - 96) < .01 and str(viewer.quantity(s1["items"][0])) == str(viewer.quantity({"type": "len", "pts": [[6, 6], [14, 6]], "k": 48})) and abs(s1["scale"]["k"] - 96) < .01, s1)
    ok("A-401 isn't in the new set: left with the old one, and said", got(3) is None and "A-401" in " ".join(a.inner_text() for a in main.locator('[data-testid="stAlert"]').all()))
    ok("the old set's own records are untouched", json.loads(db["markups"][f"{pid}_{tag}_2"]["state_json"])["track"][0]["x"] == 10)
    pin, blk, ph = db["punch"][f"{pid}_1"], db["blocking"][f"{pid}_1"], db["track_photos"][f"{pid}_t1_1"]
    ok("punch pin follows its sheet and the shift", pin["page"] == 5 and pin["sig"] == newsig and near((pin["x"], pin["y"]), (9.5, 8.75)) and pin["carried_from"]["page"] == 2, pin)
    ok("blocking mark is found again where its tag is now printed", blk["page"] == 4 and blk["sig"] == newsig and len(blk["boxes"]) == 1 and near((blk["boxes"][0]["x"], blk["boxes"][0]["y"]), (22.6, 11.19), .08), blk)
    ok("pre-cover photo follows its marker", ph["page"] == 2 and ph["sig"] == newsig)
    ok("the offer is gone", main.locator(".st-key-carry_card").count() == 0)
    # ---- on the sheets
    main.get_by_role("tab", name="Plan Room", exact=True).click(); settle(pg, 3); exc(pg, "planroom")
    def goto(label):
        cb = main.locator('.st-key-active_sheet_sel input[role="combobox"], [class*="active_sheet_sel"] input[role="combobox"]').first; cb.click(); time.sleep(.3); cb.fill(label); time.sleep(.5); pg.get_by_role("option").first.click(); settle(pg, 4)
    goto("A-201"); exc(pg, "a201"); note = main.get_by_text(re.compile("came over from A-201")).first
    if not note.count(): pg.screenshot(path=f"{S}/dbg.png", full_page=True); print("!! no note. sheet box:", main.locator('[class*="active_sheet_sel"]').first.inner_text()[:60].replace("\n", " "), "| comboboxes:", main.locator('[class*="active_sheet_sel"] input[role="combobox"]').count())
    print("A-201 note:", note.inner_text(timeout=4000)[:260]); pg.screenshot(path=f"{S}/carry2_sheet.png")
    main.get_by_role("button", name="Looks right").click(); settle(pg, 3); ok("'Looks right' puts the note away", main.get_by_text(re.compile("came over from A-201")).count() == 0)
    goto("A-301"); print("A-301 note:", main.get_by_text(re.compile("came over from A-301")).first.inner_text()[:240])
    goto("A-601"); print("A-601 note:", main.get_by_text(re.compile("came over from A-601")).first.inner_text()[:240])
    main.get_by_role("tab", name="Progress", exact=True).click(); settle(pg, 3); exc(pg, "progress")
    a0 = nruns(); time.sleep(4); print("idle re-runs after the carry:", nruns() - a0)
    # ---- find
    sb = pg.locator('section[data-testid="stSidebar"]'); sb.get_by_role("tab", name="Find").click(); settle(pg, 1)
    sb.get_by_placeholder("WIC-1, GFCI, fire caulk").fill("det07"); sb.get_by_role("button", name="Find", exact=True).click(); settle(pg, 4); exc(pg, "find")
    print("find 'det07':", sb.get_by_text(re.compile("place")).first.inner_text()[:90], "|", [x.inner_text() for x in sb.locator('[class*="st-key-find_go_"] button').all()])
    sb.locator('[class*="st-key-find_go_"] button').first.click(); settle(pg, 4); exc(pg, "find-open")
    print("   opened:", main.locator('[data-testid="stMain"] [role="tab"][aria-selected="true"], [role="tab"][aria-selected="true"]').first.inner_text(), "|", main.locator('[class*="active_sheet_sel"]').first.inner_text().replace("\n", " ")[:40]); pg.screenshot(path=f"{S}/find1.png")
    sb.get_by_placeholder("WIC-1, GFCI, fire caulk").fill("KIT"); sb.get_by_role("button", name="Find", exact=True).click(); settle(pg, 3)
    print("find 'KIT':", sb.get_by_text(re.compile("place")).first.inner_text()[:90]); sb.locator('[class*="st-key-find_go_"] button').first.click(); settle(pg, 4); pg.screenshot(path=f"{S}/find2.png")
    sb.get_by_placeholder("WIC-1, GFCI, fire caulk").fill("zzzq"); sb.get_by_role("button", name="Find", exact=True).click(); settle(pg, 3); print("find 'zzzq':", sb.get_by_text(re.compile("isn't printed anywhere")).count() == 1)
    a0 = nruns(); time.sleep(4); print("idle re-runs with a search showing:", nruns() - a0)
    print("errors", errs[:3]); b.close()
os.remove("/tmp/sp_fake_names")
