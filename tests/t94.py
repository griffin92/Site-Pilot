"""Preconstruction: the drawing review (sheets, questions, facts, schedules, conflicts), the logistics plan,
the existing-conditions walk, the checklist, the buyout and the job brief. SP_CLASSIC=0."""
from tidy import *
import re
from datetime import date, timedelta
bad = 0
def ok(cond, text):
    global bad; bad += 0 if cond else 1; print(("ok  " if cond else "!!  ") + text)
quiet()
import sp_review as R, sp_logistics as LG, sp_precon as PC, sp_photowalk as PW, sp_ai as ai
from PIL import Image

idx = {"1": "A-100 - GENERAL NOTES", "2": "A-101 - FIRST FLOOR PLAN", "3": "S.1A - FOUNDATION PLAN"}
ok(R.short("A-101 - FIRST FLOOR PLAN") == "A-101" and R.short("") == "", "a sheet is known by its number")
text = "FOOTINGS 24 IN WIDE X 12 IN DEEP 3000 PSI CONCRETE " * 8
ok(R.figures_found("Footings 24 in. wide, 12 in. deep, 3000 psi", text) is True and R.figures_found("Footings 30 in. wide", text) is False
   and R.figures_found("Slab on grade", text) is None and R.figures_found("Footings 24 in.", "short") is None, "a fact's figures are looked for in the sheet's own text")
real = open(f"{S}/testset.pdf", "rb").read()
ok(isinstance(R.sheet_text(real, 1), str) and "GENERAL NOTE" in R.sheet_text(real, 1) and R.figures_found("Type X GWB 5/8", ai.page_text(real, 1)) is True
   and R.schedule_sheets(real, {"1": "A-101 - FLOOR PLAN"}) == [], "a real sheet's words are read as text, whichever way they are handed over")
got, _ = R.clean_facts([{"topic": "Finishes", "fact": "Provide 5/8 in. type X GWB at all rated partitions", "sheet": "A-101"}], {"1": "A-101 - FLOOR PLAN"}, lambda p: R.sheet_text(real, p))
ok(len(got) == 1 and got[0]["check"] == "figures on sheet", "and a fact is checked against them")
boom, _ = R.clean_facts([{"topic": "Finishes", "fact": "Ceiling at 9 ft", "sheet": "A-101"}], {"1": "A-101 - FLOOR PLAN"}, lambda p: 1 / 0)
ok(len(boom) == 1 and boom[0]["check"] == "", "a check that cannot be made does not lose the fact")
facts, dropped = R.clean_facts([
    {"topic": "foundation", "fact": "Footings 24 in. wide x 12 in. deep, 3000 psi", "sheet": "S.1A", "where": "note 3"},
    {"topic": "nonsense", "fact": "Ceiling height 9 ft 1 in. at first floor", "sheet": "a-101"},
    {"topic": "Roof", "fact": "Trusses at 24 in. on centre", "sheet": "S-9"}, {"fact": "x", "sheet": "A-100"}, "junk",
    {"topic": "Foundation", "fact": "Footings 24 in wide x 12 in deep 3000 psi", "sheet": "S.1A"}], idx, lambda p: text)
ok(len(facts) == 2 and dropped == 3, f"what the AI read is kept only where it names a sheet in the set ({len(facts)} kept, {dropped} thrown out)")
ok(facts[0]["topic"] == "Foundation" and facts[0]["check"] == "figures on sheet" and facts[1]["topic"] == "Other" and facts[1]["check"] == "check the sheet"
   and not any(f["ok"] for f in facts), "each arrives unconfirmed, with whether its figures were found on the sheet")
both, added = R.merge_facts([dict(facts[0], ok=True)], facts)
ok(added == 1 and both[0]["ok"] is True, "reading again adds what is new and leaves a confirmed fact confirmed")
tables, dropped = R.clean_tables([
    {"schedule": "DOOR SCHEDULE", "sheet": "A-100", "columns": ["Mark", "Size", "Type"], "rows": [["101", "3-0 x 6-8", "A"], ["102", "2-8 x 6-8"], ["", "", ""], ["103", "2-6", "B", "extra"]]},
    {"schedule": "WINDOW SCHEDULE", "sheet": "Z-9", "columns": ["Mark", "Size"], "rows": [["A", "3-0"]]}, {"schedule": "X", "sheet": "A-100", "columns": ["One"], "rows": [["1"]]}], idx)
ok(len(tables) == 1 and dropped == 2 and [r["c"] for r in tables[0]["rows"]] == [["101", "3-0 x 6-8", "A"], ["102", "2-8 x 6-8", ""], ["103", "2-6", "B"]] and tables[0]["ragged"] == 2,
   "a schedule is made square, tied to a real sheet, and says how many rows had to be padded")

got = LG.legend_lines([{"kind": "Dumpster", "note": "20 yd"}, {"kind": "Dumpster", "note": ""}, {"kind": "Fence line", "note": "6 ft panels"}])
ok(got[0][0] == "D" and got[0][2] == "Dumpster (2): 20 yd" and got[1][2] == "Fence line: 6 ft panels", "the legend has a line a kind, with its notes")
img = Image.new("RGB", (800, 600), (255, 255, 255))
LG.draw(img, 8.0, [{"n": 1, "kind": "Fence line", "x": 1, "y": 1, "run": 1}, {"n": 2, "kind": "Fence line", "x": 6, "y": 1, "run": 1}, {"n": 3, "kind": "Dumpster", "x": 4, "y": 4, "run": None}])
ok(img.getpixel((350, 100)) == (200, 90, 0) and img.getpixel((400, 400)) != (255, 255, 255) and img.getpixel((350, 300)) == (255, 255, 255), "a fence is drawn as a line through its points, a dumpster as a mark")

ok(len(PW.pairs([], "existing")) == sum(len(s) for _, s in PW.EXISTING) > 20 and PW.pairs(["Kitchen"], "insulation")[0] == ("Kitchen", PW.SHOTS[0]), "the walk before work starts goes round the lot, not room by room")

today = date(2027, 1, 4)
crows = [{"item": "Permit", "auto": "", "done": True, "due": "2027-01-01"}, {"item": "Locate", "auto": "", "done": False, "due": "2027-01-02", "who": "Superintendent"},
        {"item": "Fence", "auto": "", "done": False, "due": "2027-01-08"}, {"item": "Sheets", "auto": "sheets", "done": True, "due": "2027-01-01"}]
st_ = PC.standing(crows, {"sheets": (False, "1 of 3 reviewed")}, today)
ok([(d, l, s) for _, d, l, s in st_] == [(True, False, False), (False, True, False), (False, False, True), (False, True, False)], "a row is late or due this week by its date; a counted row cannot be ticked by hand")
tasks = [{"task": "Rough plumbing", "trade": "Plumber", "start": date(2027, 4, 5)}, {"task": "Frame walls", "trade": "Framing", "start": date(2027, 3, 1)}, {"task": "Top out plumbing", "trade": "", "start": date(2027, 3, 20)}]
need = PC.need_dates([{"trade": "Plumbing", "need": ""}, {"trade": "Framing", "need": "2027-02-01"}, {"trade": "Tile", "need": ""}], tasks)
ok(need == {"Plumbing": date(2027, 2, 27)}, "a trade with no date is offered one three weeks ahead of its first line on the schedule")
won, live, budget, awarded, urgent = PC.buyout_standing([{"trade": "Framing", "stage": "Awarded", "amount": 40000, "budget": 38000, "need": "2027-01-20"},
    {"trade": "Plumbing", "stage": "Out to bid", "budget": 20000, "need": "2027-01-25"}, {"trade": "Tile", "stage": "Not started"}], today)
ok((won, live, budget, awarded) == (1, 2, 58000.0, 40000.0) and [r["trade"] for r in urgent] == ["Plumbing"], "the buyout knows what is awarded and what is needed soon and is not")

with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(viewport={"width": 1500, "height": 1100}); pg = ctx.new_page()
    open_project(pg, name="Hartley Addition"); settle(pg, 4)
    pid = rows("projects")[0]["id"]
    # ---- the Plan Room bar
    group(pg, "Drawings"); settle(pg, 2)
    pn = panel(pg)
    ok(pn.get_by_text("Review of this sheet").count() >= 1, "under the drawing: this sheet's review status and a box for a question")
    box = pg.get_by_placeholder("e.g. Footing step at grid 3 is not dimensioned").first
    box.fill("Is the footing step at grid 3 dimensioned anywhere?"); pg.keyboard.press("Tab"); settle(pg, 1.5)
    pg.get_by_role("button", name="Add question").first.click(); settle(pg, 3)
    qs = list(json.load(open(DBF)).get("questions", {}).values())
    ok(len(qs) == 1 and qs[0]["status"] == "Open" and qs[0]["page"] == 1 and qs[0]["sheet"], "a question typed there is kept with its sheet")
    # ---- the pin tool: one click, three kinds of pin
    def drop(fx, fy):
        el = pg.locator('iframe[title*="sp_plan_viewer"]').first; bb = el.bounding_box()
        fr = [f for f in pg.frames if "sp_plan_viewer" in f.url][0]
        fr.locator('button[data-tool="pin"]').click(); time.sleep(.4)
        pg.mouse.click(bb["x"] + bb["width"] * fx, bb["y"] + bb["height"] * fy); settle(pg, 2.5)
        return pg.locator('[role="dialog"]')
    dlg = drop(.42, .5)
    ok(dlg.count() == 1 and dlg.get_by_text("Question about the drawings").count() == 1 and dlg.get_by_text("Site logistics").count() == 1, "the pin tool asks what the pin is: punch item, question or site logistics")
    dlg.get_by_text("Question about the drawings").click(); settle(pg, 1.5)
    dlg.get_by_label("The question").fill("Does this wall line up with the footing below?"); dlg.get_by_role("button", name="Keep the question").click(); settle(pg, 3)
    qs2 = [q for q in rows("questions") if q.get("x") is not None]
    ok(len(qs2) == 1 and qs2[0]["n"] == 2 and 0 < qs2[0]["x"] < 40 and pg.locator('[role="dialog"]').count() == 0, "chosen as a question, it is kept with the spot it was pinned to")
    dlg = drop(.3, .4)
    dlg.get_by_text("Site logistics").click(); settle(pg, 1.5)
    dlg.get_by_label("Note (optional)").fill("12 ft double gate"); pg.keyboard.press("Tab"); time.sleep(.5)
    dlg.get_by_role("button", name="Place it").click(); settle(pg, 3)
    lg = rows("logistics")
    ok(len(lg) == 1 and lg[0]["kind"] == "Gate or site entrance" and lg[0]["note"] == "12 ft double gate" and len(lg[0]["phases"]) == 3, "chosen as site logistics, a gate is placed there for every phase")
    d = db(); d["questions"].pop(f"{pid}_2"); d["logistics"] = {}; json.dump(d, open(DBF, "w"))
    # ---- more of both, as if placed the same way
    d = json.load(open(DBF)); sig = list(d["projects"].values())[0].get("pdf_sig", "")
    d.setdefault("questions", {})[f"{pid}_2"] = {"project_id": pid, "n": 2, "text": "Beam pocket height?", "sheet": qs[0]["sheet"], "page": 1, "x": 5.0, "y": 5.0, "sig": sig, "who": "Structural engineer", "status": "Open", "answer": "", "created": "2027-01-04T09:00:00"}
    for n, (kind, x, y, run) in enumerate([("Fence line", 3, 3, 1), ("Fence line", 12, 3, 1), ("Fence line", 12, 9, 1), ("Dumpster", 6, 6, None), ("Gate or site entrance", 3, 6, None)], 1):
        d.setdefault("logistics", {})[f"{pid}_{n}"] = {"project_id": pid, "n": n, "kind": kind, "page": 1, "x": x, "y": y, "sig": sig, "note": "20 yd" if kind == "Dumpster" else "", "run": run, "phases": LG.PHASES[:2], "created": "2027-01-04T09:00:00"}
    json.dump(d, open(DBF, "w"))
    reload_saved(pg); settle(pg, 4)
    # ---- Review
    pn = page_(pg, "Drawings", "Review")
    ok("0 of 6 sheets reviewed" in pn.inner_text(), "Review opens on the sheets, none reviewed yet")
    pn.get_by_text("Questions (2)", exact=True).click(); settle(pg, 2)
    pn = panel(pg).locator('[role="tabpanel"]:visible').first
    ok("2 open, 0 answered" in pn.inner_text() and pn.get_by_role("button", name=re.compile("Meeting agenda")).count() == 1, "both questions are on the list, with an agenda to download")
    with pg.expect_download() as dl: pn.get_by_role("button", name=re.compile("Meeting agenda")).click()
    agenda = open(dl.value.path()).read()
    ok("STRUCTURAL ENGINEER" in agenda and "Q2" in agenda and "Answer: ____" in agenda and "ARCHITECT" in agenda, "the agenda groups them by who they are for, with room for the answer")
    pn.locator('[data-testid="stExpander"]', has_text="Q2").locator("summary").click(); time.sleep(.8)
    ex = pn.locator('[data-testid="stExpander"]', has_text="Q2")
    ex.get_by_label("Answer").fill("9 ft 2 in. to top of pocket, per engineer"); pg.keyboard.press("Tab"); time.sleep(.6)
    ex.get_by_role("button", name="Answered").click(); settle(pg, 3)
    q2 = json.load(open(DBF))["questions"][f"{pid}_2"]
    ok(q2["status"] == "Answered" and "9 ft 2 in." in q2["answer"], "an answer closes the question and is kept")
    pn = panel(pg).locator('[role="tabpanel"]:visible').first
    pn.get_by_text("Facts", exact=True).click(); settle(pg, 2)
    pn = panel(pg).locator('[role="tabpanel"]:visible').first
    pn.get_by_text("Add a fact by hand").first.click(); time.sleep(.8)
    pn.get_by_label("The fact").fill("Footings 24 in. wide x 12 in. deep"); pn.get_by_role("button", name="Add the fact").click(); settle(pg, 3)
    rec = json.load(open(DBF))["precon"][pid]
    ok(len(rec["facts"]) == 1 and rec["facts"][0]["ok"] is True and rec["facts"][0]["by"] == "you", "a fact typed by hand is kept, and counts as confirmed")
    pn = panel(pg).locator('[role="tabpanel"]:visible').first
    pn.get_by_text("Conflicts", exact=True).click(); settle(pg, 2)
    pn = panel(pg).locator('[role="tabpanel"]:visible').first
    pn.get_by_role("button", name="Check the set").click(); settle(pg, 8)
    rec = json.load(open(DBF))["precon"][pid]
    ok("findings" in rec and rec.get("findings_at") and broken(pg) == 0, f"the set is checked for sheets pointed at and missing ({len(rec['findings'])} found), with or without the AI")
    # ---- Logistics
    pn = page_(pg, "Site", "Logistics"); settle(pg, 4)
    txt = pn.inner_text()
    ok(pn.locator("img").count() >= 1 and "Not on this phase's plan yet: portable toilet, material laydown, truck route" in txt, "Logistics draws the phase's plan and names what it does not show yet")
    ok("Fence line" in txt or pn.locator('[data-testid="stDataFrame"], [data-testid="stDataEditor"]').count() >= 1, "with everything placed on the sheet listed under it")
    pn.get_by_role("button", name="Make the PDF").click(); settle(pg, 6)
    with pg.expect_download() as dl: pn.get_by_role("button", name="Download the plan (PDF)").click()
    pdf = open(dl.value.path(), "rb").read()
    ok(pdf[:4] == b"%PDF" and len(pdf) > 20000 and dl.value.suggested_filename == "logistics-site-work-and-foundation.pdf", "the plan downloads as a PDF named for its phase")
    # ---- Precon
    pn = page_(pg, "Office", "Precon"); settle(pg, 3)
    txt = pn.inner_text()
    ok(f"1 of {len(PC.START_LIST)} done" in txt and "A starting list for a house addition" in txt, "Preconstruction opens on a starting checklist, with the logistics plan already counted as drawn")
    pn.get_by_role("button", name="Save the checklist").click(); settle(pg, 3)
    rec = json.load(open(DBF))["precon"][pid]
    ok(len(rec["checklist"]) == len(PC.START_LIST) and sum(1 for r in rec["checklist"] if r["auto"]) == 4, "saving makes it this job's, with the four counted rows still counted")
    pn = panel(pg).locator('[role="tabpanel"]:visible').first
    pn.get_by_text("Job brief", exact=True).click(); settle(pg, 3)
    txt = panel(pg).locator('[role="tabpanel"]:visible').first.inner_text()
    ok("JOB BRIEF - Hartley Addition" in txt and "6 sheets. 0 reviewed" in txt and "OPEN QUESTIONS (1)" in txt and "Footings 24 in. wide x 12 in. deep [" in txt and "BEFORE THE JOB STARTS (1 of" in txt,
       "the job brief is put together from the sheets, the confirmed facts, the open questions and the checklist")
    pn = panel(pg).locator('[role="tabpanel"]:visible').first
    pn.get_by_text("Buyout", exact=True).click(); settle(pg, 3)
    pn = panel(pg).locator('[role="tabpanel"]:visible').first
    pn.get_by_role("button", name="Save the buyout").click(); settle(pg, 3)
    ok(len(json.load(open(DBF))["precon"][pid]["buyout"]) == len(PC.TRADES) and "Awarded" in panel(pg).inner_text(), "the buyout starts from a list of trades and shows where it stands once saved")
    # ---- the walk, and Today
    pn = page_(pg, "Field", "Photo Walk"); settle(pg, 2)
    ok(pn.get_by_text("Which walk").count() >= 1 and broken(pg) == 0, "the photo walk still opens")
    group(pg, "Today"); settle(pg, 3)
    ok("Preconstruction" in panel(pg).inner_text() and broken(pg) == 0, "Today has a preconstruction card")
    b.close()
print("FAILED" if bad else "ALL PASSED", bad)
