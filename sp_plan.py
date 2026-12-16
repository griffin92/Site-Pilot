"""Which plan this copy is on, and what that plan includes.

ONE PLACE. Every "is this in the plan?" question in the program is answered
here, so moving a feature from one plan to another is an edit to PLANS and
nothing else.

THE PLANS
  super    Superintendent. What one person in the field uses every day: the
           plan room, schedule and look-ahead, progress, inspections, daily
           report, punch list, photos, RFIs, notes, re-issued sets, the
           directory. No AI tools.
  pro      Everything in Superintendent, plus the AI sidebar and the AI
           buttons, changes and T&M, submittals, blocking, closeout and the
           estimator.
  company  Everything. (Several people on the same jobs belongs here once it
           is built; today it includes what Pro does.)

WHERE THE PLAN COMES FROM, first match wins
  1. Secrets: `plan = "super"` inside the [license] block, or a top-level
     `PLAN = "super"`. A copy whose plan is set there cannot change it from
     inside the program.
  2. The choice made in Settings, on a copy whose Secrets name no plan. That
     is the owner trying a plan out; it is kept in the database so it holds
     until it is changed back.
  3. Otherwise everything is on, which is how every copy ran before plans.

NO AI DOES NOT MEAN NO SHEET NAMES. Sheet numbers are read from the drawing's
own text (sp_sheetread). Where a copy has an AI key, sheets the text can't
settle may still be read by the AI in the background: that is plumbing, not
an AI tool, and `background_ai()` is the one door it goes through.
"""
import contextlib

import streamlit as st

ALL_TABS = ["Today", "Plan Room", "Schedule", "Progress", "Inspections", "Submittals", "Revisions",
            "Daily Report", "Notes", "Punch List", "Blocking", "Photos", "RFIs", "Changes",
            "Closeout", "Directory", "Estimator", "Selections",
            "Meetings", "Sub Pay", "Budget", "Client Update", "Playbook", "Conditions", "Binder", "Owner Log",
            "Tomorrow", "Deliveries", "Rentals", "Lock-up", "Photo Walk",
            "Review", "Logistics", "Precon", "Signs", "Finishes"]

# Tabs a superintendent's plan leaves out. Everything else is in every plan.
PRO_TABS = ("Submittals", "Blocking", "Changes", "Closeout", "Estimator", "Sub Pay", "Budget")

PLANS = {
    "super": {"name": "Superintendent", "ai": False,
              "tabs": [t for t in ALL_TABS if t not in PRO_TABS]},
    "pro": {"name": "Pro", "ai": True, "tabs": list(ALL_TABS)},
    "company": {"name": "Company", "ai": True, "tabs": list(ALL_TABS)},
}
DEFAULT = "company"

_ALIASES = {"super": "super", "superintendent": "super", "field": "super",
            "pro": "pro", "professional": "pro",
            "company": "company", "full": "company", "everything": "company", "all": "company"}

CHOICE_DOC = ("license", "plan")       # (collection, document) holding the Settings choice
_KEY = "_plan_choice"

_background = 0                        # >0 while background sheet reading may use the AI


def _secret():
    """The plan named in Secrets, as written, or ''."""
    try:
        top = st.secrets.get("PLAN")
        if top:
            return str(top).strip()
        block = st.secrets.get("license")
        return str((dict(block) if block else {}).get("plan") or "").strip()
    except Exception:
        return ""


def fixed():
    """True when Secrets name the plan, so it can't be changed in Settings."""
    return bool(_secret())


def problem():
    """Words for Settings when Secrets name a plan that doesn't exist, else ''."""
    raw = _secret()
    if raw and raw.lower() not in _ALIASES:
        return (f'The plan in Secrets reads "{raw}", which is not one of super, pro or company. '
                f"This copy is running as Superintendent until that is corrected.")
    return ""


def _choice():
    """The Settings choice, read from the database once per session."""
    if _KEY not in st.session_state:
        picked = ""
        try:
            import sp_firebase as firebase
            if firebase.is_live():
                picked = str((firebase.doc_get(*CHOICE_DOC) or {}).get("plan") or "")
        except Exception:
            picked = ""
        st.session_state[_KEY] = picked if picked in PLANS else ""
    return st.session_state[_KEY]


def current():
    """'super', 'pro' or 'company'."""
    raw = _secret()
    if raw:
        # A typo must not quietly switch everything on.
        return _ALIASES.get(raw.lower(), "super")
    return _choice() or DEFAULT


def choose(key):
    """Settings: run this copy as `key` from now on. Returns False if it couldn't be kept."""
    if fixed() or key not in PLANS:
        return False
    st.session_state[_KEY] = "" if key == DEFAULT else key
    try:
        import sp_firebase as firebase
        if firebase.is_live():
            return bool(firebase.doc_set(*CHOICE_DOC, {"plan": key}))
    except Exception:
        return False
    return True


def name(key=None):
    return PLANS[key or current()]["name"]


def has_ai():
    """Are the AI tools (sidebar, drafting, scans) part of this plan?"""
    return bool(PLANS[current()]["ai"])


def tabs():
    return list(PLANS[current()]["tabs"])


def has_tab(tab):
    return tab in PLANS[current()]["tabs"]


@contextlib.contextmanager
def background_ai():
    """Around the one background job that may use the AI on any plan:
    reading the sheet names the drawing's text couldn't settle."""
    global _background
    _background += 1
    try:
        yield
    finally:
        _background -= 1


def ai_blocked():
    """Belt and braces for sp_ai: an AI call on a plan without the AI tools.

    The screens already hide those tools; this catches one that was missed.
    It never raises, and when it can't tell it lets the call through.
    """
    if _background:
        return False
    try:
        return not has_ai()
    except Exception:
        return False
