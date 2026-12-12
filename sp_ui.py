"""How the screen is laid out: the groups the tabs sit in, and the two small
habits every page shares (a title whose explanation is one tap away, and an
"add" form that stays folded until it is wanted).

SP_CLASSIC=1 brings back the layout from before the tidy-up: one long row of
tabs, the full title block, explanations and add-forms always open. The older
test scripts were written against that and run with it; nothing else should.
"""
import os

import streamlit as st

CLASSIC = os.environ.get("SP_CLASSIC", "0") == "1"

# The order a job is worked in, not the order the tabs were built in.
GROUPS = [
    ("Today", ["Today"]),
    ("Drawings", ["Plan Room", "Revisions", "Progress", "Blocking"]),
    ("Schedule", ["Schedule", "Look-ahead", "Inspections"]),
    ("Field", ["Daily Report", "Playbook", "Conditions", "Notes", "Photos", "Photo Walk", "Punch List",
               "Binder"]),
    ("Site", ["Tomorrow", "Deliveries", "Rentals", "Lock-up"]),
    ("Office", ["RFIs", "Submittals", "Changes", "Billing", "Sub Pay", "Budget", "Selections", "Closeout",
                "Estimator"]),
    ("Team", ["Directory", "Meetings", "Owner Log", "Client Update"]),
]
# Views that used to be a switch inside another tab, and the tab they belong to.
SPLIT_OUT = {"Look-ahead": "Schedule", "Billing": "Changes"}
# Pages added after the tidy-up. The old single row of tabs does not have them.
TIDY_ONLY = ("Meetings", "Sub Pay", "Budget", "Client Update", "Playbook", "Conditions", "Binder", "Owner Log",
             "Tomorrow", "Deliveries", "Rentals", "Lock-up", "Photo Walk")
# Pages that are only for house jobs.
HOUSE_ONLY = ("Selections", "Playbook", "Binder")
# Where the AI panel has something to work on. Elsewhere it starts closed.
AI_SCREENS = {"Plan Room", "Revisions", "Progress", "Blocking", "Estimator"}


def groups(tabs):
    """The groups for the tabs this copy and this job have, empty ones left out."""
    have = set(tabs) | {new for new, parent in SPLIT_OUT.items() if parent in tabs}
    out = [(g, [s for s in names if s in have]) for g, names in GROUPS]
    placed = {s for _, names in out for s in names}
    extra = [t for t in tabs if t not in placed]           # a tab nobody gave a home to still shows
    if extra:
        out.append(("More", extra))
    return [(g, names) for g, names in out if names]


def sections(tabs):
    return [s for _, names in groups(tabs) for s in names]


def title(name, about="", modern=None):
    """A page's heading. The explanation sits behind the (?) beside it."""
    if CLASSIC:
        st.markdown(f'<div class="section-title">{name}</div>', unsafe_allow_html=True)
        if about:
            st.caption(about)
        return
    st.markdown(f'<div class="section-title">{modern or name}</div>', unsafe_allow_html=True,
                help=about or None)


def about(text):
    """A line of explanation that only the old layout shows in full."""
    if CLASSIC:
        st.caption(text)


def adder(label, empty=False):
    """Where an "add" form goes: folded away once the list has something in it."""
    if CLASSIC:
        return st.container()
    return st.expander(label, expanded=bool(empty))
