"""People: accounts, signing in, which projects each person can open, and view-only."""
from drive import *
import json, re
bad = 0
def ok(cond, text):
    global bad; bad += 0 if cond else 1; print(("ok  " if cond else "!!  ") + text)
DBF = "/tmp/sp_fake_fb/db.json"
def db(): return json.load(open(DBF))
def rows(col): return list((db().get(col) or {}).values())
def projects_shown(pg):
    pg.locator('[class*="st-key-spcard_open"] [data-testid="stSelectbox"]').first.click(); time.sleep(.5)
    names = pg.locator('[role="option"]').all_inner_texts(); pg.keyboard.press("Escape"); return names
def sign_in(pg, email, pw):
    pg.get_by_role("textbox", name="Email", exact=True).fill(email); pg.get_by_role("textbox", name="Password", exact=True).fill(pw)
    pg.get_by_role("button", name="Sign in").click(); settle(pg, 3)
def add_person(pg, name, email, owner=False):
    pg.get_by_role("button", name="Settings").click(); time.sleep(.8)
    pg.get_by_text(re.compile(r"Accounts on this copy")).click(); time.sleep(.6)
    form = pg.locator('[data-testid="stForm"]', has_text="Add them")
    form.get_by_role("textbox", name="Name", exact=True).fill(name); form.get_by_role("textbox", name="Email", exact=True).fill(email)
    if owner: form.get_by_text("An owner: sees and runs everything").click()
    form.get_by_role("button", name="Add them").click(); settle(pg, 3)
    note = pg.get_by_text(re.compile(r"Account made for " + re.escape(email)))
    if note.count() == 0:
        pg.get_by_role("button", name="Settings").click(); time.sleep(.8)
    said = note.first.inner_text()
    pg.keyboard.press("Escape")
    return re.search(r"Temporary password:\s*([a-z]+-[a-z]+-[a-z]+-\d\d)", said).group(1)

with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(viewport={"width": 1500, "height": 1000}); pg = ctx.new_page()
    # two projects, made before there are any accounts
    open_project(pg, name="Alpha Office"); pg.get_by_role("button", name="Index 6 sheets").click(); settle(pg, 4)
    pg.get_by_role("button", name="Projects").click(); settle(pg, 2)
    open_project(pg, name="Beta Addition"); pg.get_by_role("button", name="Index 6 sheets").click(); settle(pg, 4)

    # ---- the first account turns sign-ins on
    pg.get_by_role("button", name="Settings").click(); time.sleep(.8)
    f = pg.locator('[data-testid="stForm"]', has_text="Make my account and turn on sign-ins")
    f.get_by_role("textbox", name="Your name", exact=True).fill("Taylor Owner"); f.get_by_role("textbox", name="Your email", exact=True).fill("Owner@Example.com")
    f.get_by_role("textbox", name="Choose a password", exact=True).fill("short"); f.get_by_role("textbox", name="Password again", exact=True).fill("short")
    f.get_by_role("button", name="Make my account and turn on sign-ins").click(); settle(pg, 2)
    ok(len(rows("users")) == 0 and pg.get_by_text("Use at least 10 characters").count() >= 1, "a short password is refused")
    f.get_by_role("textbox", name="Choose a password", exact=True).fill("granite-harbor-77"); f.get_by_role("textbox", name="Password again", exact=True).fill("granite-harbor-77")
    f.get_by_role("button", name="Make my account and turn on sign-ins").click(); settle(pg, 4)
    us = rows("users")
    ok(len(us) == 1 and us[0]["email"] == "owner@example.com" and us[0]["role"] == "owner", f"the first account is the owner ({[u['email'] for u in us]})")
    ok("granite" not in json.dumps(us) and len(us[0]["hash"]) == 64 and us[0]["salt"], "the password itself is not stored, only a salted hash")
    pg.keyboard.press("Escape")

    # ---- the owner adds two people
    t_pm = add_person(pg, "Pat Manager", "pat@example.com")
    t_arch = add_person(pg, "Ari Architect", "ari@example.com")
    ok(bool(t_pm) and bool(t_arch) and len(rows("users")) == 3, f"two members added, each with a temporary password ({t_pm})")
    # share: Pat can work on Alpha, Ari can look at Alpha; nobody gets Beta
    d = db(); alpha = next(k for k, v in d["projects"].items() if v["name"] == "Alpha Office")
    beta = next(k for k, v in d["projects"].items() if v["name"] == "Beta Addition")
    pg.get_by_role("button", name="Projects").click(); settle(pg, 2)
    pg.locator('[class*="st-key-spcard_open"] [data-testid="stSelectbox"]').first.click(); time.sleep(.5)
    pg.locator('[role="option"]', has_text="Alpha Office").click(); time.sleep(.4)
    pg.get_by_role("button", name="Open project").click(); settle(pg, 2)
    pg.get_by_role("button", name="Load saved drawings").click(); settle(pg, 6)
    pg.get_by_role("button", name="Settings").click(); time.sleep(.8)
    pg.get_by_text(re.compile(r"Who can open Alpha Office")).click(); time.sleep(.6)
    share = pg.locator('[data-testid="stForm"]', has_text="Save who can open it")
    share.locator('[data-testid="stMultiSelect"]').nth(0).locator("input").click(); time.sleep(.4)
    pg.locator('[role="option"]', has_text="pat@example.com").click(); time.sleep(.3); share.get_by_text("Can work on it").click(); time.sleep(.3)
    share.locator('[data-testid="stMultiSelect"]').nth(1).locator("input").click(); time.sleep(.4)
    pg.locator('[role="option"]', has_text="ari@example.com").click(); time.sleep(.3); share.get_by_text("Can work on it").click(); time.sleep(.3)
    share.get_by_role("button", name="Save who can open it").click(); settle(pg, 4)
    m = db()["projects"][alpha].get("members")
    ok(m == [{"email": "pat@example.com", "access": "edit"}, {"email": "ari@example.com", "access": "view"}], f"the project is shared: {m}")
    ok(db()["projects"][alpha].get("_by") == "owner@example.com", "and the record says who changed it")

    # ---- a new visit: the front door asks who you are
    c2 = b.new_context(viewport={"width": 1500, "height": 1000}); p2 = c2.new_page(); p2.goto(URL); settle(p2, 3)
    ok(p2.get_by_role("textbox", name="Email", exact=True).count() == 1 and p2.get_by_text("Open Project").count() == 0, "a new visit gets the sign-in screen, not the projects")
    sign_in(p2, "pat@example.com", "not-the-password")
    ok(p2.get_by_text("don't match an account here").count() == 1, "a wrong password says so, without saying which part was wrong")
    sign_in(p2, "nobody@example.com", "whatever-it-is")
    ok(p2.get_by_text("don't match an account here").count() == 1, "and says the same for an email with no account")
    sign_in(p2, "PAT@example.com", t_pm)
    ok(p2.get_by_text("Choose a password of your own").count() == 1, "the temporary password gets Pat as far as choosing a real one")
    p2.get_by_role("textbox", name="New password", exact=True).fill("timber-ridge-walnut"); p2.get_by_role("textbox", name="Again", exact=True).fill("timber-ridge-walnut")
    p2.get_by_role("button", name="Save and continue").click(); settle(p2, 4)
    shown = projects_shown(p2)
    ok(len(shown) == 1 and "Alpha Office" in shown[0], f"Pat sees only the project shared with her ({shown})")
    p2.get_by_role("button", name="Open project").click(); settle(p2, 2); p2.get_by_role("button", name="Load saved drawings").click(); settle(p2, 6)
    main2 = p2.locator('[data-testid="stMain"]')
    main2.get_by_role("tab", name="Notes", exact=True).click(); settle(p2, 2)
    before = len(rows("inspections"))
    main2.get_by_role("tab", name="Inspections", exact=True).click(); settle(p2, 2)
    main2.locator('button:has-text("Add the usual list for")').first.click(); settle(p2, 6)
    insp = [i for i in rows("inspections") if i.get("project_id") == alpha]
    ok(len(insp) > 0 and all(i.get("_by") == "pat@example.com" for i in insp), f"Pat can work on it, and her records carry her name ({len(insp)} inspections)")
    p2.get_by_role("button", name="Settings").click(); time.sleep(.8)
    ok(p2.get_by_text(re.compile("Accounts on this copy")).count() == 0 and p2.get_by_text("Run this copy as").count() == 0 and p2.get_by_text(re.compile("Who can open")).count() == 0,
       "a member's Settings has no accounts, no sharing and no plan switch")
    p2.keyboard.press("Escape")
    # Pat makes a project of her own: hers, and the other member can't see it
    p2.get_by_role("button", name="Projects").click(); settle(p2, 2)
    p2.get_by_placeholder("Riverside Commons Tenant Fit-Out").fill("Pat's Job"); p2.get_by_role("button", name="Create").click(); settle(p2, 3)
    mine = next(v for v in db()["projects"].values() if v["name"] == "Pat's Job")
    ok(mine.get("owner_email") == "pat@example.com", "a project Pat makes is hers")

    # ---- view only
    c3 = b.new_context(viewport={"width": 1500, "height": 1000}); p3 = c3.new_page(); p3.goto(URL); settle(p3, 3)
    sign_in(p3, "ari@example.com", t_arch)
    p3.get_by_role("textbox", name="New password", exact=True).fill("copper-valley-birch"); p3.get_by_role("textbox", name="Again", exact=True).fill("copper-valley-birch")
    p3.get_by_role("button", name="Save and continue").click(); settle(p3, 4)
    shown = projects_shown(p3)
    ok(len(shown) == 1 and "Alpha Office" in shown[0], f"Ari sees Alpha only, not Beta and not Pat's Job ({shown})")
    p3.get_by_role("button", name="Open project").click(); settle(p3, 2); p3.get_by_role("button", name="Load saved drawings").click(); settle(p3, 6)
    main3 = p3.locator('[data-testid="stMain"]')
    ok(main3.locator('[role="tab"]').count() >= 17, "Ari can open it and look")
    n_close = len(rows("closeout"))
    main3.get_by_role("tab", name="Closeout", exact=True).click(); settle(p3, 2)
    main3.locator('button:has-text("Add the usual closeout list")').first.click(); settle(p3, 5)
    ok(len(rows("closeout")) == n_close, f"but nothing Ari does is saved ({len(rows('closeout')) - n_close} records written)")
    ok(p3.get_by_text("view-only access", exact=False).count() >= 1, "and the screen says why")
    ok(any(u["email"] == "ari@example.com" and not u.get("must_change") for u in rows("users")), "Ari's own password change was saved all the same")

    # ---- turned off, and signing out
    if pg.get_by_text(re.compile(r"Accounts on this copy")).count() == 0:
        pg.get_by_role("button", name="Settings").click(); time.sleep(.8)
    if pg.get_by_role("button", name="Turn off").count() == 0:
        pg.get_by_text(re.compile(r"Accounts on this copy")).click(); time.sleep(.6)
    pg.get_by_role("button", name="Turn off").first.click(); settle(pg, 3)       # Ari sorts first of the members
    c4 = b.new_context(viewport={"width": 1500, "height": 1000}); p4 = c4.new_page(); p4.goto(URL); settle(p4, 3)
    sign_in(p4, "ari@example.com", "copper-valley-birch")
    ok(p4.get_by_text("has been turned off").count() == 1, "an account that is turned off can't sign in")
    for _ in range(8):
        sign_in(p4, "pat@example.com", "wrong-wrong-wrong")
    sign_in(p4, "pat@example.com", "timber-ridge-walnut")
    ok(p4.get_by_text("Too many wrong tries").count() == 1, "eight wrong tries lock an account, even against the right password")
    sign_in(p4, "owner@example.com", "granite-harbor-77")
    shown = projects_shown(p4)
    ok(len(shown) == 3, f"the owner signs in on a new visit and sees every project ({len(shown)})")
    p4.get_by_role("button", name="Sign out").click(); settle(p4, 3)
    ok(p4.get_by_role("textbox", name="Email", exact=True).count() == 1, "signing out goes back to the sign-in screen")
    for w in (pg, p2, p3):
        ok(w.locator('[data-testid="stException"]').count() == 0 and w.get_by_text("hit a problem").count() == 0, "no errors on the page")
    print("exceptions:", pg.locator('[data-testid="stException"]').count())
    print("FAILED" if bad else "ALL OK", bad); b.close()
