"""The license on this copy of Site Pilot: whose it is, until when, and what
happens when it lapses.

Each customer runs their own copy -- their own link, password, database and
AI key -- and the license lives in that copy's Secrets, beside the password:

    [license]
    licensee = "ABC Builders LLC"       # who this copy is licensed to
    company  = "ABC Builders"           # the name printed on what it makes (optional)
    expires  = "2027-12-31"             # leave out for a license with no end date
    contact  = "Taylor Griffin, 410-555-0100"   # who to call to renew
    licensor = "Taylor Griffin"         # who grants it; named in the terms
    terms    = true                     # ask for the terms to be accepted on first open
    grace_days = 7                      # days of full use after the end date
    law      = "Maryland"               # governing law named in the terms (optional)

Whoever hosts the copy holds the Secrets, so the customer cannot change the
date. That, not a clever key, is what makes the date stick: a key checked by
code the customer could read and edit would only look like protection.

A copy with no [license] block is the owner's own: nothing is checked, and no
company name is assumed -- each project carries its own.

When a license ends there is a grace period of full use with a warning, and
after it the copy becomes VIEW ONLY: everything can still be read, exported
and printed, and nothing new is saved (see sp_firebase.guard). A contractor's
records are theirs; a lapsed license must never hold them hostage.
"""
import hashlib
import os
from datetime import date, datetime, timedelta

import streamlit as st

WARN_DAYS = 30
TERMS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "TERMS.md")
TERMS_DOC = ("license", "terms")            # (collection, document) holding the acceptance


def _raw():
    try:
        block = st.secrets.get("license")
        return dict(block) if block else {}
    except Exception:
        return {}


def _date(value):
    try:
        return date.fromisoformat(str(value).strip()[:10])
    except (TypeError, ValueError):
        return None


def info(today=None):
    """Everything the rest of the program needs to know, in one dict.

    state: "unset"   no license block: the owner's own copy
           "ok"      licensed and current
           "soon"    ends within WARN_DAYS
           "grace"   ended, still fully usable for a few days
           "expired" view only
    """
    raw = _raw()
    today = today or date.today()
    out = {"state": "unset", "licensee": "", "company": "", "expires": None, "contact": "",
           "licensor": "", "terms": False, "law": "", "days": None, "locks_on": None}
    if not raw:
        return out
    try:
        grace = max(0, int(raw.get("grace_days", 7)))
    except (TypeError, ValueError):
        grace = 7
    out.update(licensee=str(raw.get("licensee") or "").strip(),
               company=str(raw.get("company") or raw.get("licensee") or "").strip(),
               contact=str(raw.get("contact") or "").strip(),
               licensor=str(raw.get("licensor") or "").strip(),
               law=str(raw.get("law") or "").strip(),
               terms=str(raw.get("terms", "")).strip().lower() in ("true", "1", "yes"),
               expires=_date(raw.get("expires")), state="ok")
    if raw.get("expires") and not out["expires"]:
        out["bad_date"] = str(raw.get("expires"))       # a typo must not read as "never expires"
    if out["expires"]:
        days = (out["expires"] - today).days
        out["days"] = days
        out["locks_on"] = out["expires"] + timedelta(days=grace + 1)
        if days < -grace:
            out["state"] = "expired"
        elif days < 0:
            out["state"] = "grace"
        elif days <= WARN_DAYS:
            out["state"] = "soon"
    return out


def read_only():
    """True once the license has ended and the grace period is over."""
    return info()["state"] == "expired"


def company():
    """The name this copy prints on what it makes, or '' if none is set."""
    return info()["company"]


def _md(d):
    return f"{d:%B} {d.day}, {d.year}"


def notice(i=None):
    """(level, text) to show across the top of the app, or None."""
    i = i or info()
    who = f" Contact {i['contact']} to renew." if i["contact"] else ""
    if i.get("bad_date"):
        return "warning", (f"The license end date in this copy's settings (\"{i['bad_date']}\") isn't a date "
                           f"the program can read. It should look like 2027-12-31.")
    if i["state"] == "expired":
        return "error", (f"**View only.** The license for {i['licensee'] or 'this copy'} ended on "
                         f"{_md(i['expires'])}. Everything can still be opened, exported and printed, "
                         f"but nothing new is saved and the AI tools are off.{who}")
    if i["state"] == "grace":
        return "error", (f"**The license ended on {_md(i['expires'])}.** The program keeps working until "
                         f"{_md(i['locks_on'])}, then becomes view only.{who}")
    if i["state"] == "soon":
        n = i["days"]
        return "warning", (f"The license for {i['licensee'] or 'this copy'} ends "
                           + ("today" if n == 0 else f"in {n} day{'s' if n != 1 else ''}")
                           + f", on {_md(i['expires'])}.{who}")
    return None


def pill(i=None):
    """A short status for the title block, as (text, kind) or None."""
    i = i or info()
    if i["state"] == "unset":
        return None
    if i["state"] == "expired":
        return "View only", "warn"
    if i["state"] in ("grace", "soon"):
        return ("License ended" if i["state"] == "grace" else f"License: {i['days']}d left"), "warn"
    return "Licensed", "live"


# ------------------------------------------------------------------ the terms

def terms_text(i=None):
    """The terms as shown, with the names filled in. '' if there is no file."""
    i = i or info()
    try:
        with open(TERMS_FILE, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return ""
    law = (f"the laws of the State of {i['law']}" if i["law"]
           else "the laws of the state where the Licensor is located")
    return (text.replace("{licensor}", i["licensor"] or "the Licensor")
                .replace("{licensee}", i["licensee"] or "the Licensee")
                .replace("{law}", law))


def terms_version(text):
    """Changes whenever the wording does, so changed terms are accepted again."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:10]


def acceptance(firebase):
    """The stored acceptance record for this copy, or None."""
    cache = st.session_state.get("_terms_rec")
    if cache is None:
        cache = (firebase.doc_get(*TERMS_DOC) if firebase.is_live() else None) or {}
        st.session_state._terms_rec = cache
    return cache or None


def accept(firebase, name, title, version, licensee):
    rec = {"name": name.strip()[:80], "title": title.strip()[:80], "version": version,
           "licensee": licensee, "accepted_at": datetime.now().isoformat(timespec="seconds")}
    st.session_state._terms_rec = rec
    return firebase.doc_set(*TERMS_DOC, rec) if firebase.is_live() else False
