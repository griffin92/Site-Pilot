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
MIN_PASSWORD = 10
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


def weak(password):
    """Why a password won't do, or ''."""
    p = str(password or "")
    if len(p) < MIN_PASSWORD:
        return f"Use at least {MIN_PASSWORD} characters. A few words run together is fine."
    if p.lower() in ("password12", "1234567890", "qwertyuiop") or len(set(p)) < 5:
        return "That one is too easy to guess."
    return ""


# ------------------------------------------------------------------ storage

def everyone(fresh=False):
    """Every account on this copy. Read once per visit."""
    if fresh or "_users_all" not in st.session_state:
        st.session_state["_users_all"] = firebase.doc_list(COL_USERS, limit=500) if firebase.is_live() else []
    return st.session_state["_users_all"]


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
    if password and weak(password):
        return None, "", weak(password)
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
    if not temporary and weak(password):
        return weak(password)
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
        return None, wrong
    now = time.time()
    if float(user.get("locked_until") or 0) > now:
        mins = int((float(user["locked_until"]) - now) // 60) + 1
        return None, f"Too many wrong tries. This account is locked for another {mins} minute{'s' if mins != 1 else ''}."
    if not hmac.compare_digest(_hash(password, user["salt"]), str(user.get("hash") or "")):
        fails = int(user.get("fails") or 0) + 1
        if fails >= MAX_TRIES:
            _patch(email, fails=0, locked_until=now + LOCK_MINUTES * 60)
        else:
            _patch(email, fails=fails)
        return None, wrong
    if not user.get("active", True):
        return None, "This account has been turned off. Ask whoever runs this copy."
    _patch(email, fails=0, locked_until=0, last_in=datetime.now().isoformat())
    return find(email), ""


def current():
    """The person signed in to this visit, or None."""
    return st.session_state.get("_user")


def set_current(user):
    st.session_state["_user"] = user
    st.session_state["_authed"] = True


def sign_out():
    for k in list(st.session_state.keys()):
        del st.session_state[k]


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
