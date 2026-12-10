"""A tab in its own window, for a second monitor. Start the server with SP_AUTOLOAD=1."""
from drive import *
bad = 0
def ok(cond, text):
    global bad; bad += 0 if cond else 1; print(("ok  " if cond else "!!  ") + text)
def main_tabs(pg):
    return pg.evaluate("""() => Array.from(document.querySelectorAll('[role="tab"]')).filter(t => !t.closest('[data-testid="stSidebar"]')).length""")

with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(viewport={"width": 1500, "height": 950}); pg = ctx.new_page()
    open_project(pg, name="Two Screens"); pg.get_by_role("button", name="Index 6 sheets").click(); settle(pg, 4)
    pg.get_by_role("button", name="2nd screen").click(); time.sleep(.8)
    names = pg.locator('[data-testid="stPopoverBody"] a, [data-baseweb="popover"] a').all_inner_texts()
    ok(len(names) == 17, f"2nd screen lists every tab ({len(names)})")
    href = pg.get_by_role("link", name="Schedule", exact=True).first.get_attribute("href")
    plan_href = pg.get_by_role("link", name="Plan Room", exact=True).first.get_attribute("href")
    pg.keyboard.press("Escape")
    ok(bool(href) and "pop=Schedule" in href and "&k=" in href, f"it has a link that opens Schedule by itself ({(href or '')[:40]}...)")

    w2 = ctx.new_page(); w2.goto(URL + "/" + href.lstrip("/")); settle(w2, 9)
    ok(w2.locator('[data-testid="stException"]').count() == 0 and w2.get_by_text("hit a problem").count() == 0, "the second window opens without error")
    ok(w2.get_by_text("Schedule in its own window", exact=False).count() == 1 and w2.get_by_text("No schedule yet").count() >= 1, "it shows the schedule page, for the same project")
    ok(main_tabs(w2) == 0, f"with no tab bar ({main_tabs(w2)})")
    ok(w2.get_by_text("AI Engines").count() == 0, "and no side panel")
    ok(w2.locator('button:has-text("Load saved drawings")').count() == 0 and w2.get_by_text("Open project").count() == 0, "without asking for the project or the drawings again")

    # type a schedule in the second window, pick it up in the first
    open(f"{S}/t65_in.csv", "w").write("ID,Task Name,Start,Finish\n1,Demolition,12/01/2026,12/04/2026\n2,Framing,12/07/2026,12/11/2026\n")
    w2.get_by_text("Import a schedule", exact=False).first.click(); time.sleep(.6)
    w2.locator('[data-testid="stMain"] input[type=file]').last.set_input_files(f"{S}/t65_in.csv"); settle(w2, 4)
    w2.get_by_role("button", name="Use this schedule").click(); settle(w2, 4)
    ok(w2.get_by_text("No schedule yet").count() == 0 and w2.get_by_text("Demolition").count() >= 1, "a schedule brought in from the second window")
    ok(pg.get_by_text("No schedule yet").count() >= 1, "the first window doesn't know yet")
    pg.get_by_role("button", name="2nd screen").click(); time.sleep(.8)
    pg.locator('[class*="st-key-reload_saved"] button').first.click(); settle(pg, 8)
    ok(main_tabs(pg) >= 17, f"Reload saved keeps the project open in the first window ({main_tabs(pg)} tabs)")
    ok(pg.get_by_text("No schedule yet").count() == 0, "and the schedule saved in the other window is there")

    # the plan room in its own window
    w3 = ctx.new_page(); w3.goto(URL + "/" + plan_href.lstrip("/")); settle(w3, 10)
    ok(any("sp_plan_viewer" in (f.url or "") for f in w3.frames) and main_tabs(w3) == 0, "the plan room opens by itself too, with the drawing")

    # a link with a bad pass falls back to the ordinary way in, not to an error
    w4 = ctx.new_page(); w4.goto(URL + "/?pop=Schedule&p=nope&x=1&k=bad"); settle(w4, 5)
    ok(w4.locator('[data-testid="stException"]').count() == 0, "a stale or wrong link opens the ordinary front door, with no error")
    for w in (pg, w2, w3):
        ok(w.locator('[data-testid="stException"]').count() == 0, "no errors on the page")
    print("exceptions:", pg.locator('[data-testid="stException"]').count())
    print("FAILED" if bad else "ALL OK", bad); b.close()
