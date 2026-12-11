"""Favorite sheets: the handful of drawings you open twenty times a day, one
tap away at the top of the plan room.

Favorites belong to the person, not the project: with sign-ins on, each
person keeps their own list; without them, the copy has one list. They are
kept by sheet number as well as page, so when a re-issued set replaces the
drawings, a favorite follows its sheet to wherever it now sits.
"""
import hashlib
from datetime import datetime

import streamlit as st

import sp_firebase as firebase
import sp_users as users
from sp_config import COL_FAVS

MAX = 12


def _who():
    email = users.email() if users.on() else ""
    return hashlib.sha1(email.encode()).hexdigest()[:16] if email else "everyone"


def _number(label):
    """The sheet number at the front of a label: 'A-101 - FLOOR PLAN' -> 'A-101'."""
    return str(label or "").split(" - ")[0].split("  ·  ")[0].strip().upper()


def _rec(pid):
    store = st.session_state.setdefault("_favs", {})
    key = (pid, _who())
    if key not in store:
        got = firebase.doc_get(COL_FAVS, f"{pid}_{_who()}") if firebase.is_live() else None
        store[key] = got or {"project_id": pid, "who": _who(), "sig": "", "pages": [], "numbers": {}}
    return store[key]


def pages(proj, drawing_index):
    """This person's favorite pages on the set now loaded, in the order they were added."""
    rec, sig = _rec(proj["id"]), proj.get("pdf_sig", "")
    have = {int(k) for k in drawing_index}
    if rec.get("sig") and rec["sig"] != sig:
        # A different set: find each favorite again by its sheet number.
        by_number = {}
        for k, label in drawing_index.items():
            by_number.setdefault(_number(label), int(k))
        moved = [by_number[n] for n in (rec.get("numbers") or {}).values() if n and n in by_number]
        rec["pages"] = list(dict.fromkeys(moved))
        _keep(proj, rec, drawing_index)
    return [p for p in rec.get("pages") or [] if p in have]


def _keep(proj, rec, drawing_index):
    rec["sig"] = proj.get("pdf_sig", "")
    rec["numbers"] = {str(p): _number(drawing_index.get(str(p))) for p in rec["pages"]}
    rec["updated"] = datetime.now().isoformat()
    if firebase.is_live():
        return firebase.doc_set(COL_FAVS, f"{proj['id']}_{_who()}", rec)
    return True


def toggle(proj, drawing_index, page):
    """Add the sheet, or take it off. -> 'added', 'removed', 'full' or 'lost'."""
    rec = _rec(proj["id"])
    now = pages(proj, drawing_index)
    if page in now:
        rec["pages"], did = [p for p in now if p != page], "removed"
    elif len(now) >= MAX:
        return "full"
    else:
        rec["pages"], did = now + [page], "added"
    return did if _keep(proj, rec, drawing_index) else "lost"
