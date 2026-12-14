"""Sheets with no text in them (a consultant's set drawn as shapes) are read as pictures, once,
and then name and link like the rest. Start with SP_CLASSIC=0 SP_TEXT_INDEX=1 SP_AUTOLOAD=1 SP_OCR=1."""
from tidy import *
bad = 0
def ok(cond, text):
    global bad; bad += 0 if cond else 1; print(("ok  " if cond else "!!  ") + text)
quiet()
import sp_ocr as ocr, sp_ai as ai, sp_viewer as viewer, sp_sheetread as sheetread
SET = f"{ROOT}/tests/fixtures/textless_structural.pdf"      # 12 sheets of text, then 5 structural sheets that are pictures
b = open(SET, "rb").read()
ok(ocr.available(), "this machine can read pictures")
ok(ocr.textless(b, 17) == [13, 14, 15, 16, 17], "the sheets with no text of their own are found, and only those")
ok(viewer._canon("$.3C") == viewer._canon("S.3C") and viewer._canon("A-1O1") == viewer._canon("A-101"), "a $ read for an S, or an O for a 0, still matches")
ok(viewer._loose({"S3A": 3, "S3C": 4, "A101": 6}) == {"S3A": 3, "S3C": 4, "A101": 6} and "A1B1" not in viewer._loose({"A181": 1, "A1B1": 2}) and viewer._loose({"A181": 1, "A1B1": 2}) == {},
   "but a loose match two sheets share is not used at all")
before = viewer.sheet_links(b, 14, {str(i): f"Page {i}" for i in range(1, 18)} | {"15": "S.3A - X", "16": "S.3C - X", "17": "S.3F - X"})[0]
ok(before == [], "before it is read, the structural plan has no links (this is what was reported)")
words = ocr.read_page(b, 14)
got = {w[0].upper().replace("$", "S") for w in words}
ok({"S.3A", "S.3F", "S.3C", "8/S.3A", "4/S.3A"} <= got and {"9", "6", "1", "8"} <= got, f"the markers' sheet numbers and view numbers are read off the picture")
ai.set_read(ai.doc_key(b), {p: ocr.read_page(b, p) for p in (13, 14, 15, 16, 17)})
names, facts = sheetread.read(b, 17)
ok([names.get(p, "")[:4].strip() for p in (13, 14, 15, 16, 17)] == ["S.1", "S.2", "S.3A", "S.3C", "S.3F"] and facts["named"] == 17, f"and the sheets name themselves from their title blocks ({facts['named']} of 17)")
links = viewer.sheet_links(b, 14, {str(k): v for k, v in names.items()})[0]
ok(sorted((l["page"], l["view"]) for l in links) == [(15, "4"), (15, "6"), (15, "8"), (15, "9"), (16, "8"), (17, "1")], "every marker on the plan is a link to the right sheet and view")
ok(all(0 < l["x"] < 36 and 0 < l["y"] < 24 for l in links), "each placed on the sheet where the marker is")
ai.set_read(ai.doc_key(b), {})

with sync_playwright() as p:
    br = p.chromium.launch(); ctx = br.new_context(viewport={"width": 1500, "height": 1000}); pg = ctx.new_page()
    pg.goto(URL); settle(pg, 2.5)
    pg.get_by_placeholder("Riverside Commons Tenant Fit-Out").fill("Two Sets")
    pg.get_by_role("button", name="Create").click(); settle(pg)
    pg.locator('input[type="file"]').first.set_input_files(SET)
    said = False
    for _ in range(160):
        time.sleep(0.7)
        said = said or pg.get_by_text("Read the lettering on 5 sheets", exact=False).count() >= 1
        if said and (rows("projects")[0].get("ocr") or {}).get("done"): break
    settle(pg, 8)
    proj = rows("projects")[0]
    rec, index = proj.get("ocr") or {}, proj.get("drawing_index") or {}
    ok(rec.get("done") and rec.get("pages") == 5 and rec.get("path", "").endswith(".json.gz"), f"opening the set reads its five picture sheets by itself and keeps the result ({rec.get('pages')})")
    ok([str(index.get(str(p), ""))[:4].strip() for p in (13, 14, 15, 16, 17)] == ["S.1", "S.2", "S.3A", "S.3C", "S.3F"] and str(index.get("6", "")).startswith("A-101"),
       f"all seventeen sheets are named, the structural ones from their pictures")
    ok(said and broken(pg) == 0, "and it says what it did")
    pg.reload(); settle(pg, 9)
    ok(broken(pg) == 0 and (rows("projects")[0].get("ocr") or {}).get("pages") == 5, "opening it again does not read them again")
    br.close()
print("FAILED" if bad else "ALL PASSED", bad)
