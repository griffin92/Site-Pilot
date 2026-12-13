"""Staying signed in through a refresh.

A browser refresh starts a new visit, and a new visit knows nothing: on a
phone, where a pull on the page refreshes it, that meant the sign-in screen
several times a day. So once a person is fully signed in, their browser is
given a long random pass in a cookie, and this copy keeps only a fingerprint
of it. A new visit that arrives with a good pass is let straight back in, to
the project it had open.

What keeps it safe:
- the pass is random and the database holds only its hash, so reading the
  database does not hand anyone a way in;
- it is issued only after the whole sign-in (password, and the code when
  two-step is on), never part-way;
- it ends after the same hours without use as an open visit does, and after
  MAX_DAYS regardless;
- it ends at once on Sign out, when the account is turned off, and when the
  password it was issued under changes;
- the cookie is sent only over https and only to this site.
"""
import hashlib
import secrets as pysecrets
import time

import streamlit as st

import sp_firebase as firebase
import sp_users as users

COL_KEEPS = "keeps"
COOKIE = "sp_keep"
IDLE_SECONDS = users.IDLE_HOURS * 3600
MAX_DAYS = 30
TOUCH_SECONDS = 600             # how often a visit in use renews its pass

USER, SHARED = "user", "shared"


def _id(token):
    return hashlib.sha256(("keep|" + str(token)).encode()).hexdigest()[:40]


def mark(kind, secret):
    """What the pass was issued under, so it dies when that changes."""
    return hashlib.sha256(f"{kind}|{secret}".encode()).hexdigest()[:24]


def _cookie():
    try:
        return st.context.cookies.get(COOKIE)
    except Exception:
        return None


def good(rec, now, accounts_on, person=None, copy_password=None):
    """Is this stored pass still a way in? -> '' or why not."""
    if not rec:
        return "unknown"
    try:
        made, seen = float(rec.get("made") or 0), float(rec.get("seen") or 0)
    except Exception:
        return "damaged"
    if now - seen > IDLE_SECONDS:
        return "idle"
    if now - made > MAX_DAYS * 86400:
        return "old"
    if accounts_on:
        if rec.get("kind") != USER or not person:
            return "no account"
        if not person.get("active", True) or person.get("must_change"):
            return "account off"
        if rec.get("mark") != mark(USER, person.get("hash")):
            return "password changed"
        return ""
    if rec.get("kind") != SHARED or not copy_password:
        return "wrong kind"
    return "" if rec.get("mark") == mark(SHARED, copy_password) else "password changed"


def arrive(copy_password=None):
    """Once per visit, before the front door: let a returning browser back in."""
    ss = st.session_state
    if ss.get("_keep_tried"):
        return
    ss["_keep_tried"] = True
    if ss.get("_user") or ss.get("_authed"):
        return
    token = _cookie()
    if not token or len(str(token)) < 30 or not firebase.is_live():
        return
    try:
        if users.unknown():
            return                           # the accounts can't be read: nobody is let in
        rec = firebase.doc_get(COL_KEEPS, _id(token))
        on = users.on()
        person = users.find(rec.get("email")) if (rec and on) else None
        why = good(rec, time.time(), on, person, copy_password)
        if not why and on and users.must_enroll(person):
            why = "second step required"
        if why:
            if rec:
                firebase.doc_delete(COL_KEEPS, _id(token))
            ss["_keep_drop"] = True
            return
        if on:
            users.set_current(person)
        else:
            ss["_authed"] = True
        ss["_keep_token"], ss["_keep_rec"] = token, rec
        if rec.get("pid"):
            ss["_keep_pid"] = rec["pid"]
        _touch(rec.get("pid") or "", force=True)
    except Exception:
        return                               # never in the way of signing in the usual way


def _touch(pid, force=False):
    ss = st.session_state
    rec, token = ss.get("_keep_rec") or {}, ss.get("_keep_token")
    now = time.time()
    if not token or not (force or pid != (rec.get("pid") or "") or now - float(rec.get("seen") or 0) > TOUCH_SECONDS):
        return
    fields = {"seen": now, "pid": pid}
    if firebase.doc_set(COL_KEEPS, _id(token), fields):
        rec.update(fields)
        ss["_keep_rec"] = rec


def _sweep(now):
    """Clear out passes nobody has used. Runs when a new one is issued."""
    try:
        for old in firebase.doc_list(COL_KEEPS, limit=400):
            if old.get("_id") and now - float(old.get("seen") or 0) > IDLE_SECONDS:
                firebase.doc_delete(COL_KEEPS, old["_id"])
    except Exception:
        pass


def hold(pid="", copy_password=None):
    """Past the front door: issue this browser its pass, or keep it current."""
    ss = st.session_state
    try:
        if not firebase.is_live():
            return
        if ss.get("_keep_token"):
            return _touch(pid or "")
        person = users.current()
        if person:
            rec = {"kind": USER, "email": person.get("email"), "mark": mark(USER, person.get("hash"))}
        elif ss.get("_authed") and copy_password and not users.on():
            rec = {"kind": SHARED, "email": "", "mark": mark(SHARED, copy_password)}
        else:
            return
        if ss.get("_keep_failed"):
            return                           # a view-only copy saves nothing: don't try on every run
        now = time.time()
        token = pysecrets.token_urlsafe(32)
        rec.update(made=now, seen=now, pid=pid or "")
        if firebase.doc_set(COL_KEEPS, _id(token), rec):
            ss["_keep_token"], ss["_keep_rec"], ss["_keep_send"] = token, rec, token
            _sweep(now)
        else:
            ss["_keep_failed"] = True
    except Exception:
        pass


def forget():
    """Sign out: the pass stops working now, whatever the browser still holds."""
    try:
        token = st.session_state.get("_keep_token") or _cookie()
        if token and firebase.is_live():
            firebase.doc_delete(COL_KEEPS, _id(token))
    except Exception:
        pass


def take_pid():
    """The project the returning browser had open, once."""
    return st.session_state.pop("_keep_pid", None)


_JS = """<script>(function(){try{var d=(window.parent||window).document;
var s=(d.location.protocol==='https:')?'; Secure':'';
d.cookie='%s=%s; path=/; max-age=%d; SameSite=Strict'+s;}catch(e){}})();</script>"""


def emit():
    """Hand the browser its pass, or take it back. Draws nothing. The slot is
    made on every run, used or not, so the page below it never shifts (a shift
    would close whatever menu was open)."""
    ss = st.session_state
    slot = st.empty()
    if ss.get("_keep_send"):
        code = _JS % (COOKIE, ss.pop("_keep_send"), MAX_DAYS * 86400)
    elif ss.get("_keep_drop"):
        ss.pop("_keep_drop")
        code = _JS % (COOKIE, "", 0)
    else:
        return
    with slot:
        try:
            st.html(code, unsafe_allow_javascript=True)
        except TypeError:                        # an older Streamlit: a hidden frame does the same
            import streamlit.components.v1 as components
            components.html(code, height=0)
