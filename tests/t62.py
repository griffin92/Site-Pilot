"""Sheet names read from the drawing's own text, with no AI.

Start the server with SP_TEXT_INDEX=1 (the older scripts run with it off):

    SP_TEXT_INDEX=1 SP_FAKE_FB=1 SP_TIMING=1 streamlit run app.py --server.port 8599 ...

Part 1 needs no browser: the reader against made-up sets with the title block
down the right edge, along the bottom, on mixed sheet sizes, three different
borders in one set (architect, structural, MEP), missing, and numbered with
digits only. Part 2 is the app.
"""
from drive import *
import json, subprocess

CALLS = "/tmp/sp_fake_calls.jsonl"
bad = 0


def ok(cond, text):
    global bad
    bad += 0 if cond else 1
    print(("ok  " if cond else "!!  ") + text)


def calls():
    return sum(1 for _ in open(CALLS)) if os.path.exists(CALLS) else 0


def pages(path):
    out = subprocess.run(["pdfinfo", path], capture_output=True, text=True).stdout
    return int(next(l for l in out.splitlines() if l.startswith("Pages")).split()[1])


# ------------------------------------------------------------------ part 1
sys.path.insert(0, ROOT)
import logging, warnings
warnings.filterwarnings("ignore"); logging.disable(logging.CRITICAL)
import sp_sheetread as reader

for name in ("titleblock_right", "titleblock_bottom", "titleblock_sizes", "titleblock_mixed", "titleblock_three"):
    want = json.load(open(f"{S}/{name}.json"))
    names, facts = reader.read(open(f"{S}/{name}.pdf", "rb").read(), len(want))
    real = [(i, n, t.replace("|", " ")) for i, (n, t) in enumerate(want, 1) if n]
    right = sum(1 for i, n, t in real if names.get(i, "").split(" - ")[0] == n)
    wrong = [(i, names[i]) for i, n, t in real if i in names and names[i].split(" - ")[0] != n]
    extra = [i for i in names if i not in [r[0] for r in real]]
    titles = sum(1 for i, n, t in real if names.get(i) == f"{n} - {t}")
    bad_titles = [(i, names[i]) for i, n, t in real if " - " in names.get(i, "") and names[i] != f"{n} - {t}"]
    ok(right == len(real) and not wrong and not extra, f"{name}: {right} of {len(real)} sheet numbers read, none wrong {wrong[:2]}{extra[:2]}")
    ok(not bad_titles, f"{name}: no wrong title ({titles} of {len(real)} titles read) {bad_titles[:2]}")

names, facts = reader.read(open(f"{S}/titleblock_none.pdf", "rb").read(), 5)
ok(names == {} and len(facts["blank"]) == 5, f"a scanned set: nothing named, all 5 sheets reported as having no text ({names}, {facts['blank']})")
names, facts = reader.read(open(f"{S}/titleblock_digits.pdf", "rb").read(), 12)
ok(names == {}, f"sheets numbered 1, 2, 3: nothing guessed ({names})")
names, facts = reader.read(open(f"{S}/titleblock_mixed.pdf", "rb").read(), 5, only_pages=[2, 3])
ok(list(names) == [2], f"asked for two pages only, one of them a scan: only the readable one comes back ({names})")
for name, n in (("testset", 6), ("testset2", 8), ("testset8", 1)):
    names, _ = reader.read(open(f"{S}/{name}.pdf", "rb").read(), n)
    ok(len(names) == n and names.get(1, "").startswith(("A-101", "E-101")), f"{name}: {len(names)} of {n} named, first is {names.get(1)}")

# the tutorial leaves out what a plan doesn't have (no browser needed either)
import sp_plan, sp_tutorial
sp_plan.current = lambda: "super"
order, _ = sp_tutorial.plan({"role": "pm", "goals": ["check", "money", "paper"]})
gone = [x for x in ("submittals", "changes", "blocking", "money", "closeout", "ai") if x in order]
ok(not gone and "planroom" in order and "rfi" in order, f"the tutorial on Superintendent skips lessons for tabs it doesn't have {gone}")
ok("Review RFI" in " ".join(sp_tutorial.steps("rfi", "en")) and len(sp_tutorial.steps("daily", "en")) == 4,
   "and its RFI and daily report lessons read without the AI steps")
sp_plan.current = lambda: "company"
order, _ = sp_tutorial.plan({"role": "pm", "goals": []})
ok(all(x in order for x in ("submittals", "changes", "ai")) and len(sp_tutorial.steps("daily", "en")) == 5,
   "with everything on, the tutorial is whole")

# ------------------------------------------------------------------ part 2
def tabs(pg):
    return pg.evaluate("""() => Array.from(document.querySelectorAll('[role="tab"]'))
        .filter(t => !t.closest('[data-testid="stSidebar"]')).map(t => t.innerText.trim())""")


def front(pg):
    return pg.evaluate("""() => (Array.from(document.querySelectorAll('[role="tab"][aria-selected="true"]'))
        .filter(t => !t.closest('[data-testid="stSidebar"]'))[0] || {}).innerText""")


def project():
    db = json.load(open("/tmp/sp_fake_fb/db.json"))
    return list((db.get("projects") or {}).values())


with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1500, "height": 950}, color_scheme="dark")
    errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
    exc = pg.locator('[data-testid="stException"]')

    # ---- a set with lettering: named as it opens, no button, no AI
    open_project(pg, name="Read Right", pdf=f"{S}/titleblock_right.pdf"); settle(pg, 4)
    ok(exc.count() == 0, "the set opens" + (": " + exc.first.inner_text()[:300] if exc.count() else ""))
    ok(pg.get_by_text("Read 24 of 24 sheet numbers straight from the drawings").count() == 1, "it says 24 of 24 sheet numbers were read")
    ok(pg.get_by_text("Sheet Indexer").count() == 0, "no indexer box: there is nothing left to name")
    ok(pg.locator('button:has-text("Index 24 sheets")').count() == 0, "no Index button to press")
    ok(front(pg) == "Plan Room", f"it lands on the plan room ({front(pg)})")
    idx = project()[0].get("drawing_index") or {}
    ok(idx.get("1") == "G-001 - COVER SHEET" and idx.get("9") == "A-401 - ENLARGED PLANS AND INTERIOR ELEVATIONS" and idx.get("24") == "FP-101 - FIRE PROTECTION PLAN",
       f"the names are saved: {idx.get('1')} / {idx.get('9')} / {idx.get('24')}")
    ok(calls() == 0, f"no AI call was made ({calls()})")
    log = open("/tmp/sp_timing.log").read() if os.path.exists("/tmp/sp_timing.log") else ""
    ok("sp_viewer.sheet_links" in log, "the plan room worked out the click-throughs for the sheet on screen")
    runs = [int(l.split()[1]) for l in log.splitlines() if l.startswith("TOTAL")]
    print("    script runs (ms):", runs[-6:])

    # opening it again does not read it again
    pg.reload(); settle(pg, 4)
    pg.get_by_role("button", name="Open project").click(); settle(pg, 2)
    pg.get_by_role("button", name="Load saved drawings").click(); settle(pg, 6)
    ok(pg.get_by_text("straight from the drawings").count() == 0 and pg.get_by_text("Sheet Indexer").count() == 0,
       "opened again: nothing is read twice")

    # ---- part readable, part scan: the readable sheets are named, the scan is left for the AI or for typing
    pg.get_by_role("button", name="Projects").click(); settle(pg, 2)
    open_project(pg, name="Read Mixed", pdf=f"{S}/titleblock_mixed.pdf"); settle(pg, 4)
    ok(pg.get_by_text("Read 4 of 5 sheet numbers straight from the drawings").count() == 1, "mixed set: 4 of 5 read")
    card = pg.locator('[class*="st-key-spcard_index"]')
    ok(card.count() == 1 and "4 of 5 sheets were named from the drawing's own text" in card.inner_text(), "the indexer box says what was read and what was not")
    ok(card.locator('button:has-text("Read 1 sheets with the AI")').count() == 1, "with the AI tools on, it offers the AI for the one that is left")
    before = calls()
    card.locator('button:has-text("Read 1 sheets with the AI")').click(); settle(pg, 5)
    mixed = next(pr for pr in project() if pr.get("name") == "Read Mixed")
    ok(calls() - before >= 1 and not (mixed["drawing_index"]["3"]).lower().startswith("page "),
       f"the AI names the scan ({mixed['drawing_index']['3']}), and only then is it called ({calls() - before})")
    ok(mixed["drawing_index"]["1"] == "A-101 - FIRST FLOOR PLAN", f"the sheets read from text keep their names ({mixed['drawing_index']['1']})")

    # ---- a scan on the Superintendent plan: no AI wording, the reading still works, typing works
    pg.get_by_role("button", name="Settings").click(); time.sleep(.8)
    pg.locator('[class*="st-key-plan_pick"]').get_by_text("Superintendent", exact=True).click(); settle(pg, 3)
    pg.keyboard.press("Escape")
    pg.get_by_role("button", name="Projects").click(); settle(pg, 2)
    open_project(pg, name="Read Scan", pdf=f"{S}/titleblock_none.pdf"); settle(pg, 4)
    card = pg.locator('[class*="st-key-spcard_index"]')
    text = card.inner_text() if card.count() else ""
    ok("could not be read from this file" in text and "no text in them" in text, "a scan: the box says the file has no text to read")
    ok(" AI" not in text and "AI " not in text, f"and on Superintendent it does not talk about the AI")
    ok(card.locator('button:has-text("Read the 5 remaining sheets")').count() == 1, "it offers to read the remaining sheets")
    ok(len(tabs(pg)) == 12, f"the set is usable meanwhile: 12 tabs ({len(tabs(pg))})")
    card.get_by_text("Name sheets manually", exact=False).click(); time.sleep(.5)
    box = pg.locator('[class*="st-key-manual_2"] input'); box.fill("A-201 - ELEVATIONS"); box.press("Enter"); time.sleep(.3)
    pg.locator('[class*="st-key-save_manual"] button').click(); settle(pg, 3)
    scan = next(pr for pr in project() if pr.get("name") == "Read Scan")
    ok(scan["drawing_index"]["2"] == "A-201 - ELEVATIONS", f"a name typed by hand is saved ({scan['drawing_index']['2']})")
    before = calls()
    pg.locator('[class*="st-key-spcard_index"] button:has-text("remaining sheets")').click(); settle(pg, 5)
    scan = next(pr for pr in project() if pr.get("name") == "Read Scan")
    left = [k for k, v in scan["drawing_index"].items() if str(v).lower().startswith("page ")]
    ok(calls() - before >= 1 and not left, f"reading the rest names them ({calls() - before} background call), none left unnamed {left}")
    ok(exc.count() == 0, "no errors on the page" + (": " + exc.first.inner_text()[:300] if exc.count() else ""))
    ok(not errs, f"no script errors {errs[:3]}")
    print("exceptions:", exc.count())
    print("FAILED" if bad else "ALL OK", bad)
    b.close()
