"""People: who can sign in to this copy, and which projects each can open.

BEFORE THIS, the whole program sat behind one shared password. Anyone who had
it could open every project and change anything, and there was no way to let
one more person in without handing them all of it.

NOW
  An account is an email, a name and a password of the person's own.
  The first account made is the OWNER of the copy. The owner sees every
  project, adds and removes people, and can reset a password.
  Everyone else is a MEMBER and sees only the projects shared with them (and
  the ones they made). A project is shared per person, to EDIT or to VIEW.
  View means exactly that: nothing that person does is saved, enforced where
  every save passes through (sp_firebase.guard), not by hiding buttons.

  Until the first account is made, nothing changes: the copy runs on its
  shared password (or open, with none), exactly as before.

PASSWORDS are never stored. What is kept is a salted scrypt hash, compared in
constant time. Eight wrong tries locks that account for fifteen minutes. A
new person is given a temporary password by the owner and must choose their
own the first time they sign in. There is no email sent from here, so a
forgotten password is reset by the owner (a new temporary one); an owner who
is locked out uses the copy's own password (APP_PASSWORD in Secrets) to reset.

WHO DID IT. While someone is signed in, every record saved carries their
email (`_by`) and the time (`_at`), added in sp_firebase.
"""
import hashlib
import os
import hmac
import secrets as pysecrets
import time
from datetime import datetime

import streamlit as st

import sp_firebase as firebase
from sp_config import COL_USERS

OWNER, MEMBER = "owner", "member"
EDIT, VIEW = "edit", "view"
MAX_TRIES, LOCK_MINUTES = 8, 15
MIN_PASSWORD = 12
GATE_TRIES = 5                  # wrong tries at the copy's own password before that door locks
IDLE_HOURS = 12                 # a visit left alone this long is signed out
RECHECK_SECONDS = int(os.environ.get("SP_RECHECK", "120"))   # how often a visit confirms its account is still good
COL_SIGNINS = "signins"         # who signed in, and who tried to
COL_COPY = "license"            # the copy's own settings live beside its license record
VIEW_ONLY = "You have view-only access to this project, so the change was not saved."

_WORDS = ("anchor beam cedar delta ember flint grove harbor iron joist kiln ledger mason north oak plumb "
          "quarry ridge slate timber union valley walnut yard birch copper dune eave fern granite hinge").split()


def norm(email):
    return str(email or "").strip().lower()


def _id(email):
    return hashlib.sha1(norm(email).encode()).hexdigest()[:20]


def _hash(password, salt):
    return hashlib.scrypt(str(password).encode(), salt=bytes.fromhex(salt), n=2 ** 14, r=8, p=1, dklen=32).hex()


def temp_password():
    """Something a person can read out over the phone: three words and two digits."""
    return "-".join(pysecrets.choice(_WORDS) for _ in range(3)) + f"-{pysecrets.randbelow(90) + 10}"


# What a guessing program tries first. Anything built on one of these is refused.
_COMMON = ("password", "passw0rd", "123456", "qwerty", "letmein", "welcome", "admin", "iloveyou", "monkey",
           "dragon", "football", "baseball", "sunshine", "princess", "superman", "trustno1", "abc123",
           "sitepilot", "site pilot", "construction", "contractor", "changeme", "summer20", "winter20",
           "spring20", "fall20", "111111", "000000", "asdfgh", "zxcvbn", "1q2w3e", "qazwsx")


def weak(password, about=""):
    """Why a password won't do, or ''. about: the person's email and name, which must not be in it."""
    p = str(password or "")
    low = p.lower()
    if len(p) < MIN_PASSWORD:
        return f"Use at least {MIN_PASSWORD} characters. Three or four unrelated words run together is best."
    if len(set(p)) < 6:
        return "That one is too easy to guess: it repeats the same few characters."
    squeezed = "".join(c for c in low if c.isalnum())
    if any(w.replace(" ", "") in squeezed for w in _COMMON):
        return "That one is built on a word every guessing program tries first. Pick something unrelated."
    for bit in str(about or "").lower().replace("@", " ").replace(".", " ").split():
        if len(bit) >= 4 and bit in low:
            return "Don't build it from your own name or email address."
    runs = "0123456789 abcdefghijklmnopqrstuvwxyz qwertyuiop asdfghjkl zxcvbnm".split()
    if any(low[i:i + 6] in r or low[i:i + 6][::-1] in r for r in runs for i in range(len(low) - 5)):
        return "That one has a run of keys in a row (123456, qwerty). Pick something without one."
    return ""


# ------------------------------------------------------------------ storage

_SEEN_ACCOUNTS = {"yes": False}        # for the life of the server: has this copy ever shown accounts?


def everyone(fresh=False):
    """Every account on this copy. Read once per visit.

    A read that FAILS must never look like "this copy has no accounts": with
    no accounts the copy falls back to its shared password, and with no shared
    password to an open door. So a failed read keeps the list it had, and if
    there was none, the door stays shut until the accounts can be read."""
    if fresh or "_users_all" not in st.session_state:
        if not firebase.is_live():
            st.session_state["_users_all"] = []
            return []
        try:
            firebase._FB["last_error"] = ""
        except Exception:
            pass
        rows = firebase.doc_list(COL_USERS, limit=500)
        failed = not rows and bool(firebase.last_error())
        if rows:
            _SEEN_ACCOUNTS["yes"] = True
        if failed or (not rows and _SEEN_ACCOUNTS["yes"] and not st.session_state.get("_users_emptied")):
            # could not be read, or came back empty on a copy known to have accounts
            st.session_state["_users_unknown"] = True
            if "_users_all" not in st.session_state:
                st.session_state["_users_all"] = []
            return st.session_state["_users_all"]
        st.session_state.pop("_users_unknown", None)
        st.session_state["_users_all"] = rows
    return st.session_state["_users_all"]


def unknown():
    """True when the accounts could not be read, so nobody should be let in on a guess."""
    everyone()
    return bool(st.session_state.get("_users_unknown")) and not st.session_state.get("_users_all")


def on():
    """Are there accounts on this copy? (If not, it runs the old way.)"""
    return bool(everyone())


def find(email):
    e = norm(email)
    return next((u for u in everyone() if norm(u.get("email")) == e), None)


def _put(user):
    """A whole new account."""
    ok = firebase.doc_set(COL_USERS, _id(user["email"]), user)
    everyone(fresh=True)
    return ok


def _patch(email, **fields):
    """Change only these things about an account. Never the whole record: the
    copy in hand may be older than what that person has changed since (their
    own new password, for one), and writing it back would undo them."""
    ok = firebase.doc_set(COL_USERS, _id(email), fields)
    everyone(fresh=True)
    return ok


def create(email, name, role=MEMBER, password=None):
    """Make an account. With no password given, a temporary one is made and
    returned so it can be passed on. -> (user or None, temporary password or '', problem or '')"""
    email = norm(email)
    if "@" not in email or "." not in email.split("@")[-1] or " " in email:
        return None, "", "That doesn't look like an email address."
    if find(email):
        return None, "", f"{email} already has an account."
    if password and weak(password, f"{email} {name}"):
        return None, "", weak(password, f"{email} {name}")
    temp = "" if password else temp_password()
    salt = pysecrets.token_hex(16)
    user = {"email": email, "name": " ".join(str(name or "").split())[:60] or email.split("@")[0],
            "role": role if role in (OWNER, MEMBER) else MEMBER, "salt": salt, "hash": _hash(password or temp, salt),
            "must_change": not password, "active": True, "fails": 0, "locked_until": 0,
            "created": datetime.now().isoformat(), "last_in": ""}
    if not _put(user):
        return None, "", "The account could not be saved. Check the connection and try again."
    return user, temp, ""


def set_password(email, password, temporary=False):
    """-> problem or ''. temporary=True makes the person choose their own at the next sign-in."""
    user = find(email)
    if not user:
        return "No such account."
    about = f"{user.get('email', '')} {user.get('name', '')}"
    if not temporary and weak(password, about):
        return weak(password, about)
    if not temporary and hmac.compare_digest(_hash(password, user["salt"]), str(user.get("hash") or "")):
        return "That is the password you have now. Choose a different one."
    salt = pysecrets.token_hex(16)
    ok = _patch(email, salt=salt, hash=_hash(password, salt), must_change=bool(temporary), fails=0, locked_until=0)
    return "" if ok else "The password could not be saved. Check the connection and try again."


def reset(email):
    """Owner's reset: a new temporary password. -> (temporary password, problem)"""
    temp = temp_password()
    problem = set_password(email, temp, temporary=True)
    return ("" if problem else temp), problem


def set_active(email, active):
    return _patch(email, active=bool(active)) if find(email) else False


def set_role(email, role):
    return _patch(email, role=role) if find(email) and role in (OWNER, MEMBER) else False


# ------------------------------------------------------------------ signing in

def sign_in(email, password):
    """-> (user or None, what to tell them). Says the same thing for a wrong
    email as for a wrong password."""
    everyone(fresh=True)
    user = find(email)
    wrong = "That email and password don't match an account here."
    if not user:
        _hash(password, "00" * 16)                 # spend the same time either way
        log(email, False, "no such account")
        return None, wrong
    now = time.time()
    if float(user.get("locked_until") or 0) > now:
        mins = int((float(user["locked_until"]) - now) // 60) + 1
        return None, f"Too many wrong tries. This account is locked for another {mins} minute{'s' if mins != 1 else ''}."
    if not hmac.compare_digest(_hash(password, user["salt"]), str(user.get("hash") or "")):
        fails = int(user.get("fails") or 0) + 1
        if fails >= MAX_TRIES:
            _patch(email, fails=0, locked_until=now + LOCK_MINUTES * 60)
            log(email, False, "wrong password; account locked")
        else:
            _patch(email, fails=fails)
            log(email, False, "wrong password")
        return None, wrong
    if not user.get("active", True):
        log(email, False, "account is turned off")
        return None, "This account has been turned off. Ask whoever runs this copy."
    if user.get("totp_on"):
        return find(email), ""                     # the password is right; the code is still to come
    _patch(email, fails=0, locked_until=0, last_in=datetime.now().isoformat())
    log(email, True, "signed in")
    return find(email), ""


# ------------------------------------------------- the second step: a code
# A password can be guessed, phished or reused from somewhere that was
# broken into. The second step is a six-digit code from an authenticator app
# on the person's phone (Google Authenticator, Microsoft Authenticator, 1Password,
# Authy: they all speak this, RFC 6238). The phone and this copy share a key,
# set up once by scanning a square; the code is that key and the time, hashed.
# Somebody with the password and not the phone gets nowhere.

def totp_new():
    import base64
    return base64.b32encode(pysecrets.token_bytes(20)).decode().rstrip("=")


def totp_at(secret, step):
    import base64
    import struct
    key = base64.b32decode(secret + "=" * (-len(secret) % 8), casefold=True)
    digest = hmac.new(key, struct.pack(">Q", int(step)), "sha1").digest()
    at = digest[-1] & 0x0F
    return f"{(struct.unpack('>I', digest[at:at + 4])[0] & 0x7FFFFFFF) % 1000000:06d}"


def totp_step(code, secret, now=None, after=0):
    """The time step this code is good for, or 0. One step either side of now is
    allowed for a phone whose clock is a little off; a step at or before `after`
    is not, so a code somebody watched being typed can't be used a second time."""
    code = "".join(c for c in str(code or "") if c.isdigit())
    if len(code) != 6 or not secret:
        return 0
    step = int((now or time.time()) // 30)
    for s in (step, step - 1, step + 1):
        if s > int(after or 0) and hmac.compare_digest(totp_at(secret, s), code):
            return s
    return 0


def totp_uri(email, secret, issuer="Site Pilot"):
    from urllib.parse import quote
    return f"otpauth://totp/{quote(issuer)}:{quote(email)}?secret={secret}&issuer={quote(issuer)}&digits=6&period=30"


def totp_qr(uri):
    """The square to scan, as PNG bytes, or None when the drawing library isn't there
    (the key can always be typed in by hand instead)."""
    try:
        import io
        import segno
        out = io.BytesIO()
        segno.make(uri, error="m").save(out, kind="png", scale=5, border=2)
        return out.getvalue()
    except Exception:
        return None


def totp_turn_on(email, secret, code):
    """Confirm the phone is set up by taking one code from it. -> problem or ''."""
    step = totp_step(code, secret)
    if not step:
        return "That code isn't right. Check the phone's clock is set automatically, and use the newest code."
    ok = _patch(email, totp_secret=secret, totp_on=True, totp_last=step)
    log(email, True, "turned on the second step")
    return "" if ok else "It could not be saved. Check the connection and try again."


def totp_turn_off(email, by=""):
    ok = _patch(email, totp_secret="", totp_on=False, totp_last=0)
    log(email, True, f"second step turned off{' by ' + by if by else ''}")
    return ok


def totp_check(email, code):
    """The second half of signing in. -> (user or None, what to tell them). Wrong
    codes count toward the same lock as wrong passwords."""
    everyone(fresh=True)
    user = find(email)
    if not user or not user.get("totp_on"):
        return None, "Sign in again."
    now = time.time()
    if float(user.get("locked_until") or 0) > now:
        mins = int((float(user["locked_until"]) - now) // 60) + 1
        return None, f"Too many wrong tries. This account is locked for another {mins} minute{'s' if mins != 1 else ''}."
    step = totp_step(code, user.get("totp_secret"), now, after=user.get("totp_last"))
    if not step:
        fails = int(user.get("fails") or 0) + 1
        if fails >= MAX_TRIES:
            _patch(email, fails=0, locked_until=now + LOCK_MINUTES * 60)
            log(email, False, "wrong code; account locked")
        else:
            _patch(email, fails=fails)
            log(email, False, "wrong code")
        return None, "That code isn't right. Use the newest one in the app."
    _patch(email, fails=0, locked_until=0, last_in=datetime.now().isoformat(), totp_last=step)
    log(email, True, "signed in with a code")
    return find(email), ""


# --------------------------------------------------- the copy's own settings

def copy_setting(name, default=None):
    if "_copy_settings" not in st.session_state:
        st.session_state["_copy_settings"] = (firebase.doc_get(COL_COPY, "security") or {}) if firebase.is_live() else {}
    return st.session_state["_copy_settings"].get(name, default)


def set_copy_setting(name, value):
    copy_setting(name)
    st.session_state["_copy_settings"][name] = value
    return firebase.doc_set(COL_COPY, "security", {name: value}) if firebase.is_live() else True


def must_enroll(user):
    """Has the owner said everyone uses the second step, and this person hasn't set it up?"""
    return bool(user) and bool(copy_setting("require_totp")) and not user.get("totp_on")


# ------------------------------------------------ the copy's own password
# The shared password (and the owner's way back in) is one secret for the
# whole copy, so guesses at it are counted for the whole copy too: a program
# trying passwords from a thousand addresses is still one door.

_GATE_LOCAL = {}


def _gate(kind):
    if firebase.is_live():
        return (firebase.doc_get(COL_COPY, f"gate_{kind}") or {})
    return _GATE_LOCAL.get(kind, {})


def _gate_put(kind, rec):
    _GATE_LOCAL[kind] = rec
    if firebase.is_live():
        firebase.doc_set(COL_COPY, f"gate_{kind}", rec)


def gate_wait(kind):
    """Minutes this door is locked for, or 0."""
    left = float(_gate(kind).get("locked_until") or 0) - time.time()
    return int(left // 60) + 1 if left > 0 else 0


def gate_wrong(kind):
    rec = _gate(kind)
    fails = int(rec.get("fails") or 0) + 1
    locks = int(rec.get("locks") or 0)
    if fails >= GATE_TRIES:
        # each lock in a row is twice as long: 15 minutes, 30, an hour, up to a day
        minutes = min(24 * 60, LOCK_MINUTES * (2 ** locks))
        _gate_put(kind, {"fails": 0, "locks": locks + 1, "locked_until": time.time() + minutes * 60})
        log(f"({kind})", False, f"wrong password for the copy; that door is locked for {minutes} minutes")
    else:
        _gate_put(kind, {"fails": fails, "locks": locks, "locked_until": 0})
        log(f"({kind})", False, "wrong password for the copy")


def gate_right(kind):
    if _gate(kind):
        _gate_put(kind, {"fails": 0, "locks": 0, "locked_until": 0})


# ------------------------------------------------------------ the record

def log(email, ok, what):
    """Every sign-in and every failed try, for the owner to read. Never in the way."""
    try:
        if not firebase.is_live():
            return
        now = datetime.now()
        firebase.doc_set(COL_SIGNINS, f"{now:%Y%m%d%H%M%S}_{pysecrets.token_hex(3)}",
                         {"at": now.isoformat(timespec="seconds"), "email": norm(email)[:80],
                          "ok": bool(ok), "what": str(what)[:120]})
    except Exception:
        pass


def recent(limit=60):
    """The latest entries, newest first. Older ones are cleared out as it grows."""
    if not firebase.is_live():
        return []
    rows = sorted(firebase.doc_list(COL_SIGNINS, limit=1500), key=lambda r: r.get("at", ""), reverse=True)
    for old in rows[600:]:
        if old.get("_id"):
            firebase.doc_delete(COL_SIGNINS, old["_id"])
    return rows[:limit]


def still_good():
    """Called on every run of a signed-in visit. Signs it out when it has sat
    idle too long, or when the account behind it has since been turned off,
    removed, or had its password changed somewhere else. -> why it ended, or ''."""
    user = st.session_state.get("_user")
    if not user:
        return ""
    now = time.time()
    last = st.session_state.get("_seen_at") or now
    st.session_state["_seen_at"] = now
    if now - last > IDLE_HOURS * 3600:
        sign_out()
        return f"You were signed out after {IDLE_HOURS} hours without use."
    if now - (st.session_state.get("_checked_at") or 0) > RECHECK_SECONDS:
        st.session_state["_checked_at"] = now
        everyone(fresh=True)
        fresh = find(user.get("email"))
        if not fresh or not fresh.get("active", True):
            sign_out()
            return "This account has been turned off."
        if fresh.get("hash") != user.get("hash") and not user.get("must_change"):
            sign_out()
            return "This account's password was changed. Sign in again with the new one."
        st.session_state["_user"] = fresh
    return ""


def current():
    """The person signed in to this visit, or None."""
    return st.session_state.get("_user")


def set_current(user):
    st.session_state["_user"] = user
    st.session_state["_authed"] = True
    st.session_state["_seen_at"] = st.session_state["_checked_at"] = time.time()


def sign_out():
    try:
        import sp_keep                      # it imports this module
        sp_keep.forget()                    # the browser's pass stops working too
    except Exception:
        pass
    for k in list(st.session_state.keys()):
        del st.session_state[k]
    st.session_state["_keep_tried"] = st.session_state["_keep_drop"] = True


def email():
    return norm((current() or {}).get("email"))


def is_owner(user=None):
    user = current() if user is None else user
    return bool(user) and user.get("role") == OWNER


# ---------------------------------------------------------- who can open what

def members(proj):
    """[{"email", "access"}] for a project."""
    out = []
    for m in (proj or {}).get("members") or []:
        if isinstance(m, dict) and m.get("email"):
            out.append({"email": norm(m["email"]), "access": VIEW if m.get("access") == VIEW else EDIT})
    return out


def access(proj, user=None):
    """'owner', 'edit', 'view' or '' : what this person may do with this project.
    With no accounts on the copy, everyone who got in is the owner."""
    if not on():
        return OWNER
    user = current() if user is None else user
    if not user or not proj:
        return ""
    if user.get("role") == OWNER or norm(proj.get("owner_email")) == norm(user.get("email")):
        return OWNER
    # A project made before there were accounts belongs to the copy's owner alone.
    mine = next((m for m in members(proj) if m["email"] == norm(user.get("email"))), None)
    return mine["access"] if mine else ""


def visible(projects_list, user=None):
    return [p for p in projects_list if access(p, user)]


def view_only():
    """Is the signed-in person only allowed to look at the project that is open?"""
    try:
        if not current():
            return False
        return access(st.session_state.get("active_project")) == VIEW
    except Exception:
        return False


def stamp():
    """{"_by", "_at"} to add to a record being saved, or {} when nobody is signed in."""
    try:
        who = email()
    except Exception:
        who = ""
    return {"_by": who, "_at": datetime.now().isoformat()} if who else {}
