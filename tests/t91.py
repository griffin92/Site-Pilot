"""Drawings round: several PDFs chosen together are joined into one set; a sheet number that lost its
letters is given them back from its neighbours; a scrap is not taken for a title; a sheet number read
in two pieces still links."""
from drive import *
bad = 0
def ok(cond, text):
    global bad; bad += 0 if cond else 1; print(("ok  " if cond else "!!  ") + text)
import logging, warnings; warnings.filterwarnings("ignore"); logging.disable(logging.CRITICAL)
sys.path.insert(0, ROOT)
import sp_ai as ai, sp_sheetread as r, sp_viewer as v
a = open(f"{S}/testset.pdf", "rb").read(); b = open(f"{S}/testset2.pdf", "rb").read()
one = ai.join_pdfs([("arch.pdf", a), ("struct.pdf", b)])
ok(ai.page_count(one) == ai.page_count(a) + ai.page_count(b), f"two files joined are one set of {ai.page_count(one)} sheets")
ok(ai.page_words(one, 1)[:5] == ai.page_words(a, 1)[:5] and ai.page_words(one, 7)[:5] == ai.page_words(b, 1)[:5], "in the order given, with their text intact")
ok(ai.join_pdfs([("x.pdf", a)]) is a, "one file is left exactly as it is")
try:
    ai.join_pdfs([("arch.pdf", a), ("notes.pdf", b"not a pdf at all")]); ok(False, "a bad file is refused")
except ValueError as e:
    ok("notes.pdf" in str(e), f"a file that is not a PDF is named, in plain words ({str(e)[:60]}...)")
ok(ai.joined_name(["Arch.pdf", "Struct.PDF"]) == "Arch + Struct.pdf", "the set is named for the files it was made of")

ok(not r._sound_title("- oO faa)") and not r._sound_title("A1 fo"), "a scrap from a picture-read title block is not a title")
ok(all(r._sound_title(t) for t in ("FOUNDATION PLAN", "First floor plan", "ROOF PLAN & DETAILS", "SECTIONS (NEW)", "2ND FLOOR FRAMING PLAN")), "real titles are")

ai.set_read(ai.doc_key(a), {2: [("-102", 33.1, 22.3, 0.5, 0.26), ("PLAN", 10, 10, 1, 0.2)]})
nums = {1: ("A-101", 33.0, 22.3, 0.62, 0.26), 3: ("A-103", 33.0, 22.3, 0.62, 0.26)}
real = ai.page_words
ai.page_words = lambda fb, p: [("-102", 33.1, 22.3, 0.5, 0.26)] if p == 2 else []
r._fill_gaps(a, 6, nums)
ok(nums.get(2, ("",))[0] == "A-102", "-102 between A-101 and A-103 is A-102")
nums = {1: ("A-101", 33.0, 22.3, 0.62, 0.26), 3: ("A-102", 33.0, 22.3, 0.62, 0.26)}
r._fill_gaps(a, 6, nums)
ok(2 not in nums, "but not when another sheet already has that number")
ai.page_words = lambda fb, p: [("-102", 5.0, 3.0, 0.5, 0.26)] if p == 2 else []
nums = {1: ("A-101", 33.0, 22.3, 0.62, 0.26)}
r._fill_gaps(a, 6, nums)
ok(2 not in nums, "nor when the digits are nowhere near where the number goes")
ai.page_words = real

got = v._rejoined([("A-", 5.0, 22.0, 0.3, 0.2), ("100", 5.4, 22.0, 0.45, 0.2), ("B-", 9.0, 3.0, 0.3, 0.2), ("200", 15.0, 3.0, 0.45, 0.2)])
ok([g[0] for g in got] == ["A-100"] and abs(got[0][3] - 0.85) < 0.01, "'A-' and '100' side by side are one sheet number again; pieces far apart are not")

with sync_playwright() as p:
    br = p.chromium.launch(); pg = br.new_page(viewport={"width": 1500, "height": 950})
    pg.goto(URL); settle(pg, 2.5)
    pg.get_by_placeholder("Riverside Commons Tenant Fit-Out").fill("Two Sets")
    pg.get_by_role("button", name="Create").click(); settle(pg)
    pg.locator('input[type="file"]').first.set_input_files([f"{S}/testset.pdf", f"{S}/testset2.pdf"]); settle(pg, 3)
    body = pg.locator("body").inner_text()
    ok("Order to join them in" in body, "two files chosen together: the order is asked for")
    ok(pg.get_by_role("button", name="Join 2 files and open").count() == 1, "and nothing opens until the word is given")
    pg.get_by_role("button", name="Join 2 files and open").click(); settle(pg, 6)
    body = pg.locator("body").inner_text()
    ok("14 sheets" in body.lower() or "14 unnamed" in body, "the set that opens has both files' sheets")
    ok(not pg.locator('[data-testid="stException"]').count(), "nothing went wrong on the page")
    br.close()
print("FAILED" if bad else "ALL PASSED", bad)
