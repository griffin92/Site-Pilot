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
    ("Drawings", ["Plan Room", "Review", "Revisions", "Progress", "Blocking"]),
    ("Schedule", ["Schedule", "Look-ahead", "Inspections"]),
    ("Field", ["Daily Report", "Playbook", "Conditions", "Notes", "Photos", "Photo Walk", "Punch List",
               "Binder"]),
    ("Site", ["Tomorrow", "Logistics", "Signs", "Deliveries", "Rentals", "Lock-up"]),
    ("Office", ["Precon", "RFIs", "Submittals", "Changes", "Billing", "Sub Pay", "Budget", "Selections", "Finishes", "Closeout",
                "Estimator"]),
    ("Team", ["Directory", "Meetings", "Owner Log", "Client Update"]),
]
# Views that used to be a switch inside another tab, and the tab they belong to.
SPLIT_OUT = {"Look-ahead": "Schedule", "Billing": "Changes"}
# Pages added after the tidy-up. The old single row of tabs does not have them.
TIDY_ONLY = ("Meetings", "Sub Pay", "Budget", "Client Update", "Playbook", "Conditions", "Binder", "Owner Log",
             "Tomorrow", "Deliveries", "Rentals", "Lock-up", "Photo Walk", "Review", "Logistics", "Precon", "Signs", "Finishes")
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


# ---- the rail -----------------------------------------------------------------
# The groups are drawn as a column of icons (sp_config.THEME_CSS, "THE RAIL").
# Which icon goes on which place in the row is said here, because the row
# changes with the plan and the kind of job. Each is a 24x24 line drawing.
_ICONS = {
    "Today": '<rect x="3.5" y="3.5" width="7" height="9" rx="1.5"/><rect x="13.5" y="3.5" width="7" height="5" rx="1.5"/>'
             '<rect x="13.5" y="11.5" width="7" height="9" rx="1.5"/><rect x="3.5" y="15.5" width="7" height="5" rx="1.5"/>',
    "Drawings": '<path d="M9 4 3.5 6v14L9 18l6 2 5.5-2V4L15 6 9 4z"/><path d="M9 4v14M15 6v14"/>',
    "Schedule": '<rect x="3.5" y="5" width="17" height="15.5" rx="2"/><path d="M3.5 10h17M8 3v4M16 3v4M8 14h3M8 17h6"/>',
    "Field": '<rect x="5" y="4.5" width="14" height="16.5" rx="2"/><path d="M9 4.5V3h6v1.5M9 12.5l2 2 4-4.5"/>',
    "Site": '<path d="M2.5 16.5V7h11v9.5M13.5 10h4l3.5 3.5v3h-7.5"/><circle cx="7" cy="17.5" r="2"/><circle cx="17" cy="17.5" r="2"/>',
    "Office": '<path d="M3.5 7.5A1.5 1.5 0 0 1 5 6h4l2 2.5h8a1.5 1.5 0 0 1 1.5 1.5v8A1.5 1.5 0 0 1 19 19.5H5A1.5 1.5 0 0 1 3.5 18z"/>',
    "Team": '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c0-3.6 2.9-6 6.5-6s6.5 2.4 6.5 6M16 4.8a3.5 3.5 0 0 1 0 6.4M18.5 14.5c1.9.9 3 2.8 3 5.5"/>',
    "More": '<circle cx="5" cy="12" r="1.4"/><circle cx="12" cy="12" r="1.4"/><circle cx="19" cy="12" r="1.4"/>',
}


def rail_css(group_names):
    """The style block that puts each group's icon on its place in the rail."""
    rules = []
    for i, g in enumerate(group_names, 1):
        svg = ("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' "
               "stroke-width='1.6' stroke-linecap='round' stroke-linejoin='round'>"
               + _ICONS.get(g, _ICONS["More"]).replace('"', "'") + "</svg>")
        uri = "data:image/svg+xml," + svg.replace("<", "%3C").replace(">", "%3E").replace("#", "%23").replace('"', "'")
        rules.append(f'.st-key-main_group > div > [role="tablist"] > [role="tab"]:nth-child({i}) '
                     f'{{ --sp-ico: url("{uri}"); }}')
    return "<style>" + "\n".join(rules) + "</style>"


INKS = {"light": ("#111113", "#FFFFFF", "#F4F4F5"), "dark": ("#EDEDEE", "#0A0A0B", "#161618")}


def theme_css():
    """The two inks for the theme the page is showing right now, or '' when
    Streamlit cannot say (then the device's own light or dark setting stands)."""
    try:
        kind = st.context.theme.type
    except Exception:
        return ""
    if kind not in INKS:
        return ""
    ink, paper, back = INKS[kind]
    return (f"<style>:root {{ --text-color: {ink}; --background-color: {paper}; "
            f"--secondary-background-color: {back}; }}</style>")
