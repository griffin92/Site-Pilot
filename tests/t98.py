"""The job setup list on Today: what the program can see is ticked by itself, the rest by hand. SP_CLASSIC=0."""
from tidy import *
bad = 0
def ok(cond, text):
    global bad; bad += 0 if cond else 1; print(("ok  " if cond else "!!  ") + text)
quiet()
import sp_setup as SU
with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(viewport={"width": 1500, "height": 1200}); pg = ctx.new_page()
    open_project(pg, name="Hartley Addition"); settle(pg, 4)
    group(pg, "Today"); settle(pg, 3)
    t = panel(pg).inner_text()
    total = len(SU.STEPS) + len(SU.ONCE)
    ok(f"Set up this job: 3 of {total} done" in t and "✓ Set the job type · Commercial" in t, "a new job with its drawings loaded shows the setup list on Today, three steps already seen as done")
    ok("✓ Load the drawings and store them · 6 sheets, stored" in t and "✓ Check the sheet names · all named" in t and "○ Enter the room list · still the starting list" in t
       and "○ Build the schedule and run the Sequence check · no schedule yet" in t and "once for the whole copy" in t.lower(), "each step says how it stands")
    d = db(); pr = list(d["projects"].values())[0]; pid = pr["id"]
    pr["rooms"] = ["Kitchen", "Hall"]; pr["job_type"] = "residential"
    pr["signs"] = {"company": "Hartley & Sons", "super": "Sam Carter", "phone": "(555) 010-0142", "sheets": ["A-101"]}
    d.setdefault("precon", {})[pid] = {"project_id": pid, "checklist": [{"item": "Permit", "auto": "", "done": False, "due": ""}]}
    json.dump(d, open(DBF, "w")); reload_saved(pg); settle(pg, 4)
    group(pg, "Today"); settle(pg, 3)
    ok(not panel(pg).get_by_text("Mark done").first.is_visible(), "past the first few steps the list is folded away, out of the day's way")
    panel(pg).get_by_text(f"Set up this job: 5 of {total} done").click(); settle(pg, 1.5)
    t = panel(pg).inner_text()
    ok(f"Set up this job: 5 of {total} done" in t and "✓ Enter the room list · 2 rooms" in t and "✓ Set the job type · Residential" in t and "○ Fill in what goes on every sign, share the sheets, make the link · still needs the link" in t
       and "✓ Edit and save the preconstruction checklist · 1 items" in t, "as things are entered elsewhere the list ticks them itself, and says what a half-done step still needs")
    panel(pg).locator(".st-key-setup_tick_people button").click(); settle(pg, 3)
    t = panel(pg).inner_text()
    ok(rows("projects")[0]["setup_done"] == ["people"] and f"6 of {total} done" in t and "✓ Add the subs and contacts · ticked by hand" in t, "a step can be ticked by hand")
    panel(pg).locator(".st-key-setup_untick_people button").click(); settle(pg, 3)
    ok(rows("projects")[0]["setup_done"] == [] and f"5 of {total} done" in panel(pg).inner_text(), "and unticked")
    panel(pg).locator(".st-key-setup_go_schedule button").click(); settle(pg, 4)
    ok(outer(pg).nth(2).get_attribute("aria-selected") == "true", "Open takes you to the page where the step is done")
    group(pg, "Today"); settle(pg, 3)
    panel(pg).get_by_role("button", name="Put this list away").click(); settle(pg, 3)
    ok("Set up this job" not in panel(pg).inner_text() and rows("projects")[0]["setup_hidden"] is True and broken(pg) == 0, "the list can be put away")
    pg.get_by_role("button", name="Settings").click(); time.sleep(1.2)
    pg.get_by_role("button", name="Show the job setup list on Today again").click(); settle(pg, 3)
    pg.keyboard.press("Escape"); group(pg, "Today"); settle(pg, 3)
    ok("Set up this job" in panel(pg).inner_text(), "and brought back from Settings")
    b.close()
print("FAILED" if bad else "ALL PASSED", bad)
