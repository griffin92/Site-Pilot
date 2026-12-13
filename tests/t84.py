"""Staying signed in through a refresh on a copy with the one shared password, in phone mode.
Start the server with APP_PASSWORD = "walnut-ridge-timber-9" in its secrets and SP_CLASSIC=0."""
from tidy import *
bad = 0
def ok(cond, text):
    global bad; bad += 0 if cond else 1; print(("ok  " if cond else "!!  ") + text)
def at_door(pg): return pg.get_by_placeholder("Password").count() == 1 and pg.get_by_role("button", name="Sign in").count() == 1
def cookie(ctx): return next((c for c in ctx.cookies() if c["name"] == "sp_keep"), None)
with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(viewport={"width": 390, "height": 844}); pg = ctx.new_page()
    pg.goto(URL); settle(pg, 3)
    ok(at_door(pg) and cookie(ctx) is None, "the copy asks for its password, and hands out nothing before it is given")
    pg.get_by_placeholder("Password").fill("wrong-password-123"); pg.get_by_role("button", name="Sign in").click(); settle(pg, 3)
    ok(at_door(pg) and cookie(ctx) is None and not rows("keeps"), "a wrong password earns no pass")
    pg.get_by_placeholder("Password").fill("walnut-ridge-timber-9"); pg.get_by_role("button", name="Sign in").click(); settle(pg, 4)
    k = rows("keeps")
    ok(not at_door(pg) and cookie(ctx) is not None and len(k) == 1 and k[0]["kind"] == "shared" and "walnut" not in json.dumps(db()), "the right one does, and the password itself is not stored")
    pg.reload(); settle(pg, 5)
    ok(not at_door(pg) and pg.get_by_placeholder("Riverside Commons Tenant Fit-Out").count() == 1, "a refresh on the project list stays signed in")
    pg.get_by_placeholder("Riverside Commons Tenant Fit-Out").fill("Hartley Addition")
    pg.get_by_role("button", name="Create").click(); settle(pg, 5)
    pid = rows("projects")[0]["id"]
    pg.goto(URL + "/?m=1"); settle(pg, 6)
    ok(not at_door(pg) and pg.get_by_role("button", name="Photo", exact=True).count() == 1, "opening the phone address comes straight back to the project, on the phone screen")
    pg.reload(); settle(pg, 6)
    ok(not at_door(pg) and pg.get_by_role("button", name="Photo", exact=True).count() == 1 and "m=1" in pg.url and broken(pg) == 0, "and a refresh there stays there")
    ok(len(rows("keeps")) == 1 and rows("keeps")[0]["pid"] == pid, "all on the one pass")
    ctx2 = b.new_context(); p2 = ctx2.new_page(); p2.goto(URL); settle(p2, 4)
    ok(at_door(p2), "another browser is still asked for the password")
    b.close()
print("FAILED" if bad else "ALL PASSED", bad)
