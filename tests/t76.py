"""Security: the second step (authenticator codes), guess limits, the sign-in record, and being signed out. SP_RECHECK=1."""
from drive import *
import json, re, base64
bad = 0
def ok(cond, text):
    global bad; bad += 0 if cond else 1; print(("ok  " if cond else "!!  ") + text)
DBF = "/tmp/sp_fake_fb/db.json"
def db(): return json.load(open(DBF))
def rows(col): return list((db().get(col) or {}).values())
def user(email): return next(u for u in rows("users") if u["email"] == email)
import logging, warnings; warnings.filterwarnings("ignore"); logging.disable(logging.CRITICAL)
sys.path.insert(0, ROOT)
import sp_users as U
sec = base64.b32encode(b"12345678901234567890").decode()
ok((U.totp_at(sec, 59 // 30), U.totp_at(sec, 1111111109 // 30), U.totp_at(sec, 2000000000 // 30)) == ("287082", "081804", "279037"),
   "the codes match the published test values for the standard every authenticator app uses")
now = 1000 * 30 + 5
ok(U.totp_step(U.totp_at(sec, 1000), sec, now) == 1000 and U.totp_step(U.totp_at(sec, 999), sec, now) == 999 and U.totp_step(U.totp_at(sec, 1001), sec, now) == 1001
   and U.totp_step(U.totp_at(sec, 997), sec, now) == 0 and U.totp_step("12345", sec, now) == 0 and U.totp_step(U.totp_at(sec, 1000), "", now) == 0,
   "a code is good for its half minute and one either side, and not otherwise")
ok(U.totp_step(U.totp_at(sec, 1000), sec, now, after=1000) == 0 and U.totp_step(U.totp_at(sec, 1001), sec, now, after=1000) == 1001, "a code already used can't be used again")
ok(len(U.totp_new()) == 32 and U.totp_new() != U.totp_new() and U.totp_uri("a@b.co", "KEY").startswith("otpauth://totp/Site%20Pilot:a%40b.co?secret=KEY") and (U.totp_qr("otpauth://x") or b"")[:4] == b"\x89PNG",
   "each person gets a key of their own, as a square to scan")
A = "taylor@example.com Taylor Griffin"
ok(not U.weak("timberridgewalnut7", A) and not U.weak("granite-harbor-77", A) and all(U.weak(p, A) for p in
   ("short", "Password2026!!", "sitepilot-rocks-1", "aaaaaaaaaaaa", "taylor.griffin99", "house-qwerty-8841", "my123456789house")),
   "passwords: long and unrelated passes; short, common, repeated, keyboard runs and your own name do not")
# the copy's own password: five wrong tries lock it, and each lock is longer
U._GATE_LOCAL.clear()
for _ in range(4): U.gate_wrong("shared")
w4 = U.gate_wait("shared"); U.gate_wrong("shared"); w5 = U.gate_wait("shared")
U._GATE_LOCAL["shared"]["locked_until"] = 0
for _ in range(5): U.gate_wrong("shared")
w10 = U.gate_wait("shared"); U.gate_right("shared")
ok(w4 == 0 and 14 <= w5 <= 16 and 29 <= w10 <= 31 and U.gate_wait("shared") == 0 and U._GATE_LOCAL["shared"]["locks"] == 0,
   f"the copy's password locks after five wrong tries, for twice as long each time, and clears on the right one ({w4}, {w5}, {w10})")

def code_for(email, ahead=0):
    u = user(email); return U.totp_at(u["totp_secret"], int(time.time() // 30) + ahead)
def sign_in(pg, email, pw):
    pg.get_by_role("textbox", name="Email", exact=True).fill(email); pg.get_by_role("textbox", name="Password", exact=True).fill(pw)
    pg.get_by_role("button", name="Sign in").click(); settle(pg, 3)
def settings(pg, section=None):
    pg.get_by_role("button", name="Settings").click(); time.sleep(.9)
    if section: pg.locator('[data-testid="stPopoverBody"]').get_by_text(re.compile(section)).first.click(); time.sleep(.7)
    return pg.locator('[data-testid="stPopoverBody"]')
def enroll(scope, pg):
    key = scope.locator('[data-testid="stCode"]').first.inner_text().replace(" ", "").strip()
    scope.get_by_role("textbox", name="Code from the app").fill(U.totp_at(key, int(time.time() // 30)))
    scope.get_by_role("button", name="Turn it on").click(); settle(pg, 3.5)
    return key

with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(viewport={"width": 1500, "height": 1000}); pg = ctx.new_page()
    open_project(pg, name="Secure Job"); pg.get_by_role("button", name="Index 6 sheets").click(); settle(pg, 4)
    body = settings(pg)
    f = body.locator('[data-testid="stForm"]', has_text="Make my account and turn on sign-ins")
    f.get_by_role("textbox", name="Your name", exact=True).fill("Taylor Owner"); f.get_by_role("textbox", name="Your email", exact=True).fill("owner@example.com")
    f.get_by_role("textbox", name="Choose a password", exact=True).fill("Password2026!!"); f.get_by_role("textbox", name="Password again", exact=True).fill("Password2026!!")
    f.get_by_role("button", name="Make my account and turn on sign-ins").click(); settle(pg, 2.5)
    ok(len(rows("users")) == 0 and pg.get_by_text("every guessing program tries first").count() >= 1, "a password built on a common word is refused")
    f.get_by_role("textbox", name="Choose a password", exact=True).fill("granite-harbor-77"); f.get_by_role("textbox", name="Password again", exact=True).fill("granite-harbor-77")
    f.get_by_role("button", name="Make my account and turn on sign-ins").click(); settle(pg, 4)
    pg.keyboard.press("Escape")
    ok(len(rows("users")) == 1 and not user("owner@example.com").get("totp_on"), "the owner's account is made, with no second step yet")

    # ---- the owner can't require it of everyone before having it themselves
    body = settings(pg, "Security for the whole copy")
    body.get_by_role("button", name="Require it of everyone").click(); settle(pg, 2.5)
    ok(pg.get_by_text("Set up your own first").count() >= 1 and not (db().get("license") or {}).get("security", {}).get("require_totp"), "the owner must set up their own second step before requiring it of everyone")
    pg.keyboard.press("Escape"); time.sleep(.4)

    # ---- setting it up
    body = settings(pg, r"Two-step sign-in \(off\)")
    ok(body.locator("img").count() >= 1 and body.locator('[data-testid="stCode"]').count() == 1, "setting up shows a square to scan and the key to type")
    body.get_by_role("textbox", name="Code from the app").fill("000000"); body.get_by_role("button", name="Turn it on").click(); settle(pg, 2.5)
    ok(not user("owner@example.com").get("totp_on") and pg.get_by_text("That code isn't right").count() >= 1, "a wrong code does not turn it on")
    body = pg.locator('[data-testid="stPopoverBody"]')
    if not body.locator('[data-testid="stCode"]').count(): body = settings(pg, r"Two-step sign-in \(off\)")
    enroll(body, pg)
    u = user("owner@example.com")
    ok(u.get("totp_on") and len(u.get("totp_secret", "")) == 32, "the right code turns it on")
    pg.keyboard.press("Escape"); time.sleep(.4)

    # ---- signing in now takes both
    body = settings(pg); body.get_by_role("button", name="Sign out").click(); settle(pg, 3)
    sign_in(pg, "owner@example.com", "granite-harbor-77")
    ok(pg.get_by_text("Enter the 6-digit code").count() == 1 and pg.get_by_role("button", name="Open project").count() == 0, "the right password alone no longer gets in: a code is asked for")
    pg.get_by_role("textbox", name="Code").fill("000000"); pg.get_by_role("button", name="Sign in").click(); settle(pg, 3)
    ok(pg.get_by_text("That code isn't right").count() >= 1 and user("owner@example.com").get("fails") == 1, "a wrong code is refused and counted")
    pg.get_by_role("textbox", name="Code").fill(code_for("owner@example.com", 1)); pg.get_by_role("button", name="Sign in").click(); settle(pg, 4)
    ok(pg.get_by_text("Enter the 6-digit code").count() == 0 and pg.locator('[class*="st-key-spcard_open"], .title-block').count() >= 1, "the right code gets in")
    used = user("owner@example.com")["totp_last"]

    # ---- a code somebody watched can't be replayed
    got, said = None, ""
    ok(U.totp_step(U.totp_at(u["totp_secret"], used), u["totp_secret"], used * 30 + 3, after=used) == 0, "the code just used would be refused a second time")

    # ---- require it of everyone; a new person is walked through it
    if pg.get_by_role("button", name="Open project").count():
        pg.get_by_role("button", name="Open project").click(); settle(pg, 3)
        if pg.get_by_role("button", name="Load saved drawings").count(): pg.get_by_role("button", name="Load saved drawings").click(); settle(pg, 4)
    body = settings(pg, "Security for the whole copy")
    body.get_by_role("button", name="Require it of everyone").click(); settle(pg, 3)
    ok((db().get("license") or {}).get("security", {}).get("require_totp") is True, "with their own set up, the owner can require it of everyone")
    pg.keyboard.press("Escape"); time.sleep(.4)
    body = settings(pg, r"Accounts on this copy")
    form = body.locator('[data-testid="stForm"]', has_text="Add them")
    form.get_by_role("textbox", name="Name", exact=True).fill("Pat Manager"); form.get_by_role("textbox", name="Email", exact=True).fill("pat@example.com")
    form.get_by_role("button", name="Add them").click(); settle(pg, 3)
    note = pg.get_by_text(re.compile(r"Account made for pat@example.com"))
    if note.count() == 0: settings(pg)
    temp = re.search(r"Temporary password:\s*([a-z]+-[a-z]+-[a-z]+-\d\d)", note.first.inner_text()).group(1)
    pg.keyboard.press("Escape")
    ctx2 = b.new_context(viewport={"width": 1500, "height": 1000}); p2 = ctx2.new_page(); p2.goto(URL); settle(p2, 3)
    sign_in(p2, "pat@example.com", temp)
    p2.get_by_role("textbox", name="New password", exact=True).fill("cedar-quarry-kiln-52"); p2.get_by_role("textbox", name="Again", exact=True).fill("cedar-quarry-kiln-52")
    p2.get_by_role("button", name="Save and continue").click(); settle(p2, 3.5)
    ok(p2.get_by_text("One more step, Pat Manager").count() == 1 and p2.get_by_role("button", name="Open project").count() == 0, "a new person is stopped at the door until they set up the second step")
    enroll(p2.locator('[data-testid="stMain"]'), p2)
    ok(user("pat@example.com").get("totp_on") and p2.get_by_text("One more step").count() == 0, "and is let in once they have")

    # ---- a lost phone: the owner resets it
    time.sleep(1.5); pg.get_by_role("tab", name="Notes").first.click(); settle(pg, 2.5)      # the owner's window catches up
    body = settings(pg, r"Accounts on this copy")
    body.get_by_role("button", name="Reset their second step").click(); settle(pg, 3)
    ok(not user("pat@example.com").get("totp_on") and user("pat@example.com").get("totp_secret") == "", "the owner can reset someone's second step")
    pg.keyboard.press("Escape"); time.sleep(.4)

    # ---- turning an account off ends a visit already under way
    body = settings(pg, r"Accounts on this copy")
    body.locator('[class*="st-key-act_pat"] button').first.click(); settle(pg, 3)
    ok(user("pat@example.com").get("active") is False, "the owner turns the account off")
    pg.keyboard.press("Escape")
    time.sleep(2.5)
    p2.get_by_role("button", name="Tutorial").first.click(); settle(p2, 4)      # anything that makes the page run again
    ok(p2.get_by_text("This account has been turned off").count() >= 1 and p2.get_by_role("textbox", name="Email", exact=True).count() == 1, "and the visit that was already signed in is signed out")

    # ---- the record
    log = rows("signins")
    whats = [r["what"] for r in log]
    ok(any(w == "wrong code" for w in whats) and any(w == "signed in with a code" for w in whats) and any("turned on the second step" in w for w in whats)
       and any("second step turned off by owner@example.com" in w for w in whats) and all("granite" not in json.dumps(r) for r in log),
       f"sign-ins, failed tries and changes are on record, with no passwords in it ({len(log)} entries)")
    body = settings(pg, "Security for the whole copy")
    body.get_by_text("Show the sign-in record").click(); settle(pg, 3)
    ok(pg.locator('[data-testid="stPopoverBody"]').get_by_text("failed tries", exact=False).count() >= 1, "and the owner can read it in Settings")
    b.close()
print("ALL OK" if not bad else f"FAILED {bad}", bad)
