"""Staying signed in through a refresh, and the ways that ends."""
from drive import *
import json, hashlib
bad = 0
def ok(cond, text):
    global bad; bad += 0 if cond else 1; print(("ok  " if cond else "!!  ") + text)
DBF = "/tmp/sp_fake_fb/db.json"
def db(): return json.load(open(DBF))
def rows(col): return list((db().get(col) or {}).values())
def edit(col, fn):
    d = db(); [fn(r) for r in d.get(col, {}).values()]; json.dump(d, open(DBF, "w"))
import logging, warnings; warnings.filterwarnings("ignore"); logging.disable(logging.CRITICAL)
sys.path.insert(0, ROOT)
import sp_keep as K
now = 1_800_000_000.0
me = {"email": "a@b.co", "hash": "H1", "active": True}
rec = {"kind": "user", "email": "a@b.co", "mark": K.mark("user", "H1"), "made": now - 3600, "seen": now - 60}
ok(K.good(rec, now, True, me) == "", "a pass in use, for a live account, under the same password, is good")
ok(K.good(dict(rec, seen=now - K.IDLE_SECONDS - 5), now, True, me) == "idle" and K.IDLE_SECONDS == 12 * 3600, "it ends after twelve hours without use, as an open visit does")
ok(K.good(dict(rec, made=now - 31 * 86400), now, True, me) == "old", "and after thirty days whatever the use")
ok(K.good(rec, now, True, dict(me, active=False)) and K.good(rec, now, True, None) and K.good(rec, now, True, dict(me, must_change=True)), "not for an account turned off, removed, or on a temporary password")
ok(K.good(rec, now, True, dict(me, hash="H2")) == "password changed", "not once the password has changed")
ok(K.good(None, now, True, me) == "unknown" and K.good(rec, now, False, None, "pw") != "", "a pass this copy never issued is nothing, and a person's pass doesn't open a copy with no accounts")
sh = {"kind": "shared", "mark": K.mark("shared", "pw"), "made": now, "seen": now}
ok(K.good(sh, now, False, None, "pw") == "" and K.good(sh, now, False, None, "other") and K.good(sh, now, True, me), "the shared password's pass dies when that password changes, and when accounts are turned on")
ok(len(K._id("x")) == 40 and K._id("x") != "x" and "x" not in K._id("x" * 43), "only a fingerprint of the pass is stored")

def at_door(pg): return pg.get_by_role("textbox", name="Email", exact=True).count() == 1
def sign_in(pg, email, pw):
    pg.get_by_role("textbox", name="Email", exact=True).fill(email); pg.get_by_role("textbox", name="Password", exact=True).fill(pw)
    pg.get_by_role("button", name="Sign in").click(); settle(pg, 4)
def cookie(ctx): return next((c for c in ctx.cookies() if c["name"] == "sp_keep"), None)

with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(viewport={"width": 1500, "height": 1000}); pg = ctx.new_page()
    open_project(pg, name="Hartley Addition"); pg.get_by_role("button", name="Index 6 sheets").click(); settle(pg, 4)
    ok(cookie(ctx) is None and not rows("keeps"), "a copy with no password and no accounts hands out no pass")
    pg.get_by_role("button", name="Settings").click(); time.sleep(.9)
    f = pg.locator('[data-testid="stPopoverBody"]').locator('[data-testid="stForm"]', has_text="Make my account and turn on sign-ins")
    f.get_by_role("textbox", name="Your name", exact=True).fill("Taylor Owner"); f.get_by_role("textbox", name="Your email", exact=True).fill("owner@example.com")
    f.get_by_role("textbox", name="Choose a password", exact=True).fill("granite-harbor-77"); f.get_by_role("textbox", name="Password again", exact=True).fill("granite-harbor-77")
    f.get_by_role("button", name="Make my account and turn on sign-ins").click(); settle(pg, 5)
    pg.keyboard.press("Escape"); settle(pg, 2)
    c = cookie(ctx); k = rows("keeps")
    ok(c is not None and len(c["value"]) >= 40 and c["sameSite"] == "Strict" and c["path"] == "/", "once signed in, the browser is handed a pass, for this site only")
    ok(len(k) == 1 and k[0]["kind"] == "user" and k[0]["email"] == "owner@example.com" and c["value"] not in json.dumps(db()), "the copy keeps a fingerprint of it, never the pass itself")
    pid = rows("projects")[0]["id"]
    ok(k[0].get("pid") == pid, "with the project that is open")

    pg.reload(); settle(pg, 7)
    dbg = [at_door(pg), pg.get_by_text("Hartley Addition").count(), pg.locator('[role="tab"]').count(), pg.get_by_role("button", name="Open project").count(), pg.locator('[data-testid="stMainBlockContainer"]').inner_text()[:300]]
    ok(not at_door(pg) and pg.get_by_text("Hartley Addition").count() >= 1 and pg.get_by_role("button", name="Open project").count() == 0, f"a refresh comes back signed in, in the same project {dbg}")
    ok(len(rows("keeps")) == 1 and cookie(ctx)["value"] == c["value"], "on the same pass")
    pg.reload(); settle(pg, 7)
    ok(not at_door(pg) and pg.locator('[data-testid="stException"]').count() == 0, "and again")

    # ---- a second browser with no pass gets the door
    ctx2 = b.new_context(); p2 = ctx2.new_page(); p2.goto(URL); settle(p2, 4)
    ok(at_door(p2), "another browser, with no pass, is asked to sign in")
    ctx2.add_cookies([{"name": "sp_keep", "value": "A" * 43, "url": URL}]); p2.reload(); settle(p2, 4)
    ok(at_door(p2) and len(rows("keeps")) == 1, "and a made-up pass opens nothing")
    ctx2.close()

    # ---- back to the project list: a refresh stays there
    pg.locator('[data-testid="stPopover"]').filter(has_text="Menu").locator("button").first.click() if pg.locator('[data-testid="stPopover"]').filter(has_text="Menu").count() else None
    time.sleep(.8)
    if pg.get_by_role("button", name="Projects").count():
        pg.get_by_role("button", name="Projects").first.click(); settle(pg, 4)
    else:
        pg.keyboard.press("Escape"); pg.get_by_role("button", name="Switch project").first.click(); settle(pg, 4)
    ok(rows("keeps")[0].get("pid") == "" , "leaving the project is remembered too")
    pg.reload(); settle(pg, 6)
    ok(not at_door(pg) and pg.get_by_role("button", name="Open project").count() == 1, "so a refresh on the project list stays signed in, on the list")

    # ---- signing out ends it
    pg.get_by_role("button", name="Sign out").first.click(); settle(pg, 4)
    ok(at_door(pg) and not rows("keeps") and (cookie(ctx) is None or cookie(ctx)["value"] == ""), "Sign out ends the pass here and in the browser")
    pg.reload(); settle(pg, 5)
    ok(at_door(pg), "a refresh after signing out stays signed out")

    # ---- the pass dies with the account, the password, and with time
    sign_in(pg, "owner@example.com", "granite-harbor-77")
    ok(not at_door(pg) and len(rows("keeps")) == 1, "signing in again issues a new pass")
    edit("keeps", lambda r: r.update(seen=time.time() - 13 * 3600))
    pg.reload(); settle(pg, 5)
    ok(at_door(pg) and not rows("keeps"), "a pass unused for thirteen hours no longer works, and is cleared")
    sign_in(pg, "owner@example.com", "granite-harbor-77")
    edit("users", lambda r: r.update(hash="changed-elsewhere"))
    pg.reload(); settle(pg, 5)
    ok(at_door(pg) and not rows("keeps"), "nor one issued under a password that has since changed")
    b.close()
print("FAILED" if bad else "ALL PASSED", bad)
