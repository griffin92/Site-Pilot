"""Two people, one record: a save can't silently undo someone else's. And a signed daily report."""
from drive import *
import json
bad = 0
def ok(cond, text):
    global bad; bad += 0 if cond else 1; print(("ok  " if cond else "!!  ") + text)
DBF = "/tmp/sp_fake_fb/db.json"
def rows(col): return list((json.load(open(DBF)).get(col) or {}).values())
def notes(): return sorted(rows("notes"), key=lambda r: r["n"])
def note_tab(pg):
    pg.get_by_role("tab", name="Notes").first.click(); settle(pg, 2)
def add_note(pg, text):
    pg.get_by_label("New note").fill(text); pg.get_by_role("button", name="Add note").click(); settle(pg, 3)
def edit_note(pg, text, which=0):
    if pg.locator('[data-testid="stPopoverBody"]:visible').count():
        pg.keyboard.press("Escape"); time.sleep(.5)
    panel = pg.locator('[data-testid="stMain"] [role="tabpanel"]:visible').first
    panel.locator('[data-testid="stPopover"] button').filter(has_text="Edit").nth(which).click(); time.sleep(1)
    body = pg.locator('[data-testid="stPopoverBody"]').last
    body.get_by_label("Note").fill(text); body.get_by_role("button", name="Save").click(); settle(pg, 3)
def said(pg, text): return pg.get_by_text(text, exact=False).count()

with sync_playwright() as p:
    b = p.chromium.launch()
    A = b.new_context(viewport={"width": 1500, "height": 950}).new_page()
    open_project(A, name="Shared Job"); A.get_by_role("button", name="Index 6 sheets").click(); settle(A, 5)
    note_tab(A); add_note(A, "Order the basement door")
    ok(len(notes()) == 1 and notes()[0].get("_rev"), "a saved record carries a mark of its last save")
    B = b.new_context(viewport={"width": 1500, "height": 950}).new_page(); B.goto(URL); settle(B, 3)
    B.get_by_role("button", name="Open project").click(); settle(B, 2)
    B.get_by_role("button", name="Load saved drawings").click(); settle(B, 5)
    note_tab(B)
    ok(said(B, "Order the basement door") >= 1, "a second window sees the note")

    # the same record, edited in both
    edit_note(A, "Order the basement door, 2'-6\" wide")
    ok(notes()[0]["text"].endswith("wide") and said(A, "Not saved") == 0, "the first window's edit saves as usual")
    edit_note(B, "Order the basement door from American Door")
    ok(notes()[0]["text"].endswith("wide"), "the second window's edit of the same note does not replace it")
    ok(said(B, "changed this record") >= 1 and B.get_by_role("button", name="Load the latest").count() == 1,
       "and that window is told, with a way to load the latest")
    B.get_by_role("button", name="Load the latest").click(); settle(B, 6)
    note_tab(B)
    ok(said(B, "2'-6\" wide") >= 1 and B.get_by_role("button", name="Load the latest").count() == 0, "loading the latest shows the other person's change and clears the notice")
    edit_note(B, "Order the basement door, 2'-6\" wide, from American Door")
    ok(notes()[0]["text"].endswith("American Door") and said(B, "Not saved") == 0, "and the change can then be made on top of it")

    # the same window saving twice is never a clash with itself
    edit_note(B, "Order the basement door, 2'-6\" wide, American Door, by Friday")
    ok(notes()[0]["text"].endswith("Friday") and B.get_by_role("button", name="Load the latest").count() == 0, "a window's own second save goes through")

    # two new records taking the same number
    add_note(B, "Second note, from window B")
    ok(len(notes()) == 2, "window B adds note 2")
    add_note(A, "Second note, from window A")          # A has not seen B's note 2
    ok(len(notes()) == 2 and notes()[1]["text"].endswith("window B"), "window A's new note does not land on top of it")
    ok(said(A, "same number") >= 1, "window A is told the number was taken")
    A.get_by_role("button", name="Load the latest").click(); settle(A, 6); note_tab(A)
    add_note(A, "Second note, from window A")
    ok(len(notes()) == 3 and notes()[2]["text"].endswith("window A") and notes()[1]["text"].endswith("window B"), "after loading the latest it is added as note 3")

    # different records at the same time are nobody's business
    add_note(B, "Fourth, from B"); B.get_by_role("button", name="Load the latest").count()
    ok(len(notes()) in (3, 4), "(B was behind by one: either refused or added)")
    if B.get_by_role("button", name="Load the latest").count():
        B.get_by_role("button", name="Load the latest").click(); settle(B, 6); note_tab(B)
    A.get_by_role("button", name="2nd screen").click(); time.sleep(.6)
    A.locator('[class*="st-key-reload_saved"] button').first.click(); settle(A, 6); A.keyboard.press("Escape"); note_tab(A)
    n = len(notes())
    edit_note(A, "Edited by A", which=0); edit_note(B, "Edited by B", which=1)
    texts = {r["text"] for r in notes()}
    ok("Edited by A" in texts and "Edited by B" in texts and len(notes()) == n and said(B, "Not saved") == 0 and said(A, "Not saved") == 0,
       "two people editing different notes both save")

    # ---- the signed daily report
    A.get_by_role("tab", name="Daily Report").first.click(); settle(A, 2)
    A.get_by_label("Work performed").fill("Framers finished kitchen walls.")
    A.get_by_label("Prepared by").fill("T. Griffin")
    A.get_by_role("button", name="Save report").click(); settle(A, 4)
    ok(len(rows("daily_reports")) == 1 and not rows("daily_reports")[0].get("locked_at"), "a daily report saves unsigned")
    A.get_by_role("button", name="Sign and lock").click(); settle(A, 4)
    r = rows("daily_reports")[0]
    ok(bool(r.get("locked_at")) and r.get("locked_by") == "T. Griffin", "signing records who and when")
    ok(A.get_by_role("button", name="Save report").count() == 0 and said(A, "Signed and locked") >= 1, "a signed report has no edit form")
    A.get_by_label("Correction or addition").fill("Electrician had 4 on site, not 3.")
    A.get_by_role("button", name="Add to the record").click(); settle(A, 4)
    r = rows("daily_reports")[0]
    ok(len(r.get("addenda") or []) == 1 and r["work"] == "Framers finished kitchen walls.", "a correction is added underneath; the report itself is untouched")
    sys.path.insert(0, ROOT)
    import logging, warnings; warnings.filterwarnings("ignore"); logging.disable(logging.CRITICAL)
    import sp_daily, subprocess
    pdf = sp_daily.build_pdf(r, {"name": "Shared Job"}); open("/tmp/t71.pdf", "wb").write(pdf)
    txt = subprocess.run(["pdftotext", "-layout", "/tmp/t71.pdf", "-"], capture_output=True, text=True).stdout
    ok("added after signing" in txt.lower() and "Electrician had 4" in txt and "Signed and locked" in txt, "the PDF prints the signing and the correction")
    ok(sp_daily._save.__defaults__ == (False,) and sp_daily.is_locked(r), "nothing saves over a signed report unless it is one of the signed actions")
    # the other window still has the unsigned copy open
    B.get_by_role("tab", name="Daily Report").first.click(); settle(B, 2)
    if B.get_by_role("button", name="Save report").count():
        B.get_by_label("Work performed").fill("Something else entirely.")
        B.get_by_role("button", name="Save report").click(); settle(B, 4)
    ok(rows("daily_reports")[0]["work"] == "Framers finished kitchen walls.", "a window that opened it before it was signed can't save over it")
    A.get_by_text("Reopen for editing", exact=True).click(); time.sleep(.6)
    A.get_by_role("button", name="Reopen this report").click(); settle(A, 3)
    A.get_by_role("button", name="Yes, reopen it").click(); settle(A, 4)
    r = rows("daily_reports")[0]
    ok(not r.get("locked_at") and len(r.get("reopened") or []) == 1 and A.get_by_role("button", name="Save report").count() == 1, "reopening is recorded and brings the form back")
    b.close()
print("ALL OK" if not bad else f"FAILED {bad}", bad)
