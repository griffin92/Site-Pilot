"""A licensed copy: terms on first open, the tutorial offered by itself, the customer's company on outputs,
the warnings before the end date, the grace period, and view-only after it."""
from drive import *
import re, json, os, subprocess, io, signal
from datetime import date, timedelta
ORIG = open(f"{S}/secrets.orig.toml").read(); SEC = os.path.expanduser("~/.streamlit/secrets.toml"); DBF = "/tmp/sp_fake_fb/db.json"
def serve(license_block):
    subprocess.run("pkill -f 'streamlit run'", shell=True); time.sleep(1)
    open(SEC, "w").write(ORIG + ("\n" + license_block if license_block else ""))
    env = dict(os.environ, SP_FAKE_FB="1", SP_TIMING="1")
    subprocess.Popen("nohup streamlit run app.py --server.port 8599 --server.headless true --server.runOnSave false > server.log 2>&1 &", shell=True, env=env, cwd=f"{S}/harness"); time.sleep(7)
def exc(pg, tag):
    if pg.locator('[data-testid="stException"]').count(): print(f"!! EXCEPTION at {tag}:", pg.locator('[data-testid="stException"]').first.inner_text()[:1800])
    if pg.get_by_text("hit a problem").count(): print(f"!! SECTION PROBLEM at {tag}:", pg.locator("code").first.inner_text()[-1500:])
D = lambda n: (date.today() + timedelta(days=n)).isoformat()
alerts = lambda pg: [a.inner_text().replace("\n", " ")[:210] for a in pg.locator('[data-testid="stAlert"]').all()][:3]
subprocess.run("rm -rf /tmp/sp_fake_fb /tmp/sp_timing.log", shell=True)
try:
  with sync_playwright() as p:
    b = p.chromium.launch()
    # ---------------- A: current license, terms asked
    serve(f'[license]\nlicensee = "ABC Builders LLC"\ncompany = "ABC Builders"\nexpires = "{D(200)}"\ncontact = "Taylor Griffin, 410-555-0100"\nlicensor = "Taylor Griffin"\nterms = true\nlaw = "Maryland"\n')
    ctx = b.new_context(viewport={"width":1536,"height":950}, color_scheme="dark", accept_downloads=True); pg = ctx.new_page()
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(URL); settle(pg, 4); exc(pg, "terms")
    main = pg.locator('[data-testid="stMain"]')
    print("A. first open -> terms screen:", pg.get_by_role("button", name="Accept and continue").count() == 1, "| project list hidden:", pg.get_by_role("button", name="Create").count() == 0)
    t = main.inner_text(); print("   names filled in:", "between Taylor Griffin" in t and "ABC Builders LLC" in t, "| law:", "State of Maryland" in t, "| leftover placeholders:", re.findall(r"\{[a-z]+\}", t))
    pg.screenshot(path=f"{S}/lic0_terms.png")
    pg.get_by_role("button", name="Accept and continue").click(); settle(pg, 2); print("   accept with nothing filled ->", alerts(pg))
    pg.get_by_label("Your full name").fill("Maria Lopez"); pg.get_by_label("Your title").fill("Owner"); pg.get_by_text(re.compile("I have authority")).click(); time.sleep(.3)
    pg.get_by_role("button", name="Accept and continue").click(); settle(pg, 3); exc(pg, "accepted")
    rec = json.load(open(DBF))["license"]["terms"]; print("   recorded:", {k: rec[k] for k in ("name", "title", "licensee", "version")}, rec["accepted_at"][:10])
    dlg = pg.locator('[role="dialog"]'); print("   tutorial offered by itself:", dlg.count() == 1, "| has the don't-show box:", dlg.get_by_text("Don't show this when the program opens").count() == 1)
    dlg.get_by_text("Don't show this when the program opens").click(); time.sleep(.3); dlg.get_by_role("button", name="Not now").click(); settle(pg, 3)
    print("   'don't show' stored for the copy:", json.load(open(DBF))["license"].get("tutorial"))
    open_project(pg, name="ABC job", pdf=f"{S}/testset.pdf") if False else None
    pg.get_by_placeholder("Riverside Commons Tenant Fit-Out").fill("ABC job"); pg.get_by_role("button", name="Create").click(); settle(pg, 3)
    pg.locator('input[type=file]').first.set_input_files(f"{S}/testset.pdf"); settle(pg, 6); pg.get_by_role("button", name=re.compile("Index 6 sheets")).click(); settle(pg, 6); exc(pg, "index")
    print("   title block:", pg.locator(".title-block").inner_text().replace("\n", " ")[-60:], "| banner:", alerts(pg))
    pg.get_by_role("button", name="Settings").click(); time.sleep(.8)
    pop = pg.locator('[data-testid="stPopoverBody"]'); print("   Settings: company defaults to", repr(pop.get_by_role("textbox", name="Your company").input_value()), "|", [c.inner_text()[:130] for c in pop.locator('[data-testid="stCaptionContainer"]').all() if "icensed" in c.inner_text() or "accepted" in c.inner_text()])
    pg.keyboard.press("Escape"); time.sleep(.4)
    # a punch list PDF carries the customer's name, not anyone else's
    pg.get_by_role("tab", name="Notes").first.click(); settle(pg, 2); pg.get_by_placeholder(re.compile("Change basement door")).fill("Licensed note"); pg.get_by_role("button", name="Add note").click(); settle(pg, 2)
    print("   note saved while licensed:", len(json.load(open(DBF)).get("notes", {})))
    pg.close()
    pg = ctx.new_page(); pg.goto(URL); settle(pg, 4)
    print("   second session: straight to projects (no terms, no pop-up):", pg.get_by_role("button", name="Open project").count() == 1 and pg.locator('[role="dialog"]').count() == 0); pg.close()
    # ---------------- B: 10 days left
    serve(f'[license]\nlicensee = "ABC Builders LLC"\nexpires = "{D(10)}"\ncontact = "Taylor Griffin, 410-555-0100"\n')
    pg = ctx.new_page(); pg.goto(URL); settle(pg, 4); print("\nB. 10 days left ->", alerts(pg)); pg.close()
    # ---------------- C: ended 3 days ago, in grace
    serve(f'[license]\nlicensee = "ABC Builders LLC"\nexpires = "{D(-3)}"\ncontact = "Taylor Griffin, 410-555-0100"\n')
    pg = ctx.new_page(); pg.goto(URL); settle(pg, 4); print("\nC. ended 3 days ago ->", alerts(pg))
    pg.get_by_role("button", name="Open project").click(); settle(pg, 2); pg.get_by_role("button", name="Load saved drawings").click(); settle(pg, 6)
    pg.get_by_role("tab", name="Notes").first.click(); settle(pg, 2); pg.get_by_placeholder(re.compile("Change basement door")).fill("Grace note"); pg.get_by_role("button", name="Add note").click(); settle(pg, 2)
    print("   still saves in the grace period:", len(json.load(open(DBF)).get("notes", {})), "notes"); pg.close()
    # ---------------- D: ended 20 days ago -> view only
    serve(f'[license]\nlicensee = "ABC Builders LLC"\nexpires = "{D(-20)}"\ncontact = "Taylor Griffin, 410-555-0100"\n')
    pg = ctx.new_page(); pg.on("pageerror", lambda e: errs.append(str(e))); pg.goto(URL); settle(pg, 4); print("\nD. ended 20 days ago ->", alerts(pg)[:1])
    pg.get_by_role("button", name="Open project").click(); settle(pg, 2); pg.get_by_role("button", name="Load saved drawings").click(); settle(pg, 6); exc(pg, "view only open")
    print("   opens and reads: sheets", pg.locator(".title-block").inner_text().replace("\n", " ")[:80])
    pg.get_by_role("tab", name="Notes").first.click(); settle(pg, 2); print("   old notes readable:", pg.get_by_text("Licensed note").count() > 0 and pg.get_by_text("Grace note").count() > 0)
    before = json.dumps(json.load(open(DBF)), sort_keys=True)
    pg.get_by_placeholder(re.compile("Change basement door")).fill("Should not save"); pg.get_by_role("button", name="Add note").click(); settle(pg, 3)
    print("   add a note ->", [a for a in alerts(pg) if "view only" in a.lower() and "not saved" in a.lower()][:1])
    pg.get_by_role("tab", name="Submittals").first.click(); settle(pg, 2); pg.get_by_role("button", name=re.compile("usual long-lead")).click(); settle(pg, 3)
    pg.get_by_role("tab", name="Plan Room").first.click(); settle(pg, 3)
    fr = pg.frame_locator('iframe[title="sp_viewer.sp_plan_viewer"]'); fr.locator('button[data-tool="mk"]').click(); time.sleep(.3); fr.locator('button[data-mk="text"]').click()
    ib = pg.locator('iframe[title="sp_viewer.sp_plan_viewer"]').bounding_box(); pg.mouse.click(ib["x"] + 400, ib["y"] + 400); time.sleep(.4); fr.locator("#aski").fill("nope"); pg.keyboard.press("Enter"); settle(pg, 3)
    print("   database unchanged after trying a note, a submittal list and a markup:", json.dumps(json.load(open(DBF)), sort_keys=True) == before)
    # AI is off
    side = pg.locator('[data-testid="stSidebar"]'); side.locator("textarea").first.fill("How big is the cooler?"); side.get_by_role("button", name="Ask the drawings").click(); settle(pg, 4)
    print("   ask the AI ->", [a.inner_text().replace("\n", " ")[:90] for a in pg.locator('[data-testid="stAlert"]', has_text="AI tools are off").all()][:1])
    pg.screenshot(path=f"{S}/lic1_viewonly.png"); pg.close()
    # ---------------- E: a date that isn't one
    serve('[license]\nlicensee = "ABC Builders LLC"\nexpires = "12/31/2027"\n')
    pg = ctx.new_page(); pg.goto(URL); settle(pg, 4); print("\nE. unreadable date ->", alerts(pg)[:1]); pg.close()
    print("errors", errs[:3]); b.close()
finally:
    open(SEC, "w").write(ORIG); subprocess.run("pkill -f 'streamlit run'", shell=True)
