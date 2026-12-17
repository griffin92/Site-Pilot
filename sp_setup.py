"""Setting a job up: the few things everything else leans on, in the order
they lean on each other.

A new job works from the first minute, but half the program reads from a
handful of things entered once: the drawings, the room list, the schedule,
what goes on a sign. Miss one and a page three clicks away comes up empty for
no reason anyone can see. This is the list, shown on Today until it is done.

The program ticks a step itself wherever it can see the thing is there (a
drawing set stored, a schedule saved). A step it cannot see, or one that does
not apply to this job, is ticked by hand. Nothing here is AI.
"""
from datetime import datetime

import streamlit as st

import sp_compat as compat
import sp_projects as projects

# key, what to do, why it matters, the page it is done on
STEPS = [
    ("type", "Set the job type", "Residential turns on Selections, the Binder and the house checks on the schedule.", None),
    ("drawings", "Load the drawings and store them", "Choose every PDF together so they join into one set. The review, "
     "the logistics plan and the room signs all hang off it.", "Plan Room"),
    ("names", "Check the sheet names", "A sheet the program could not name cannot be linked to. Fix them under Settings, Drawings.", "Plan Room"),
    ("rooms", "Enter the room list", "Signs, the finish schedule, the walkthrough and the house manual all use it.", "Photo Walk"),
    ("facts", "Answer what the drawings can't tell it", "Who lives there, where trucks get in, which subs have given dates. "
     "In the AI panel, before the schedule is drafted.", None),
    ("schedule", "Build the schedule and run the Sequence check", "Order-by dates, the look-ahead and Today's numbers read from it.", "Schedule"),
    ("signs", "Fill in what goes on every sign, share the sheets, make the link", "Company, permit number, your name and phone, "
     "site rules. The gate sign, hold tags and shutoff tags use the same link.", "Signs"),
    ("precon", "Edit and save the preconstruction checklist", "Until it is saved, none of it shows on Today.", "Precon"),
    ("people", "Add the subs and contacts", "As they are awarded. Messages and the look-ahead use them.", "Directory"),
]
ONCE = [   # once for the whole copy, not once a job
    ("signins", "Turn on sign-ins for this copy", "Settings, People. Each person gets their own account and their own access."),
    ("backup", "See that the weekly backup has run", "Settings, People, Backups of the database."),
]


def seen(proj, drawing_index):
    """What the program can see for itself: {key: (is it done, how it stands)}."""
    pid = proj["id"]
    out = {}
    out["type"] = (bool(proj.get("job_type")), str(proj.get("job_type") or "not set").capitalize())
    n = len(drawing_index or {})
    out["drawings"] = (bool(n and proj.get("pdf_path")),
                       f"{n} sheets, stored" if n and proj.get("pdf_path") else
                       (f"{n} sheets loaded, not stored in the cloud" if n else "none loaded"))
    blank = sum(1 for k, v in (drawing_index or {}).items() if str(v).strip().lower() in ("", f"page {k}"))
    out["names"] = (bool(n) and blank == 0, f"{blank} of {n} not named" if n and blank else ("all named" if n else ""))
    rooms = [r for r in proj.get("rooms") or [] if str(r).strip()]
    out["rooms"] = (bool(rooms), f"{len(rooms)} rooms" if rooms else "still the starting list")
    try:
        import sp_schedplan as schedplan
        got = schedplan.facts(proj)
        out["facts"] = (len(got) >= 3, f"{len(got)} of {len(schedplan.QUESTIONS)} answered")
    except Exception:
        out["facts"] = (False, "")
    try:
        import sp_schedule_panel as schedule_panel
        found = (schedule_panel.brief(pid, datetime.now().date()) or {}).get("found")
        checked = bool(proj.get("sched_checked"))
        out["schedule"] = (bool(found), (f"{len(found['rows'])} lines" + ("" if checked else ", Sequence check not looked at yet"))
                           if found else "no schedule yet")
    except Exception:
        out["schedule"] = (False, "")
    s = proj.get("signs") or {}
    need = [w for w, ok in (("the sign details", s.get("company") and s.get("super") and s.get("phone")),
                            ("the shared sheets", s.get("sheets")), ("the link", s.get("token"))) if not ok]
    out["signs"] = (not need, "still needs " + ", ".join(need) if need else "ready to print")
    try:
        import sp_review as review
        rows = review.record(pid).get("checklist")
        out["precon"] = (rows is not None, f"{len(rows)} items" if rows is not None else "still the starting list, not saved")
    except Exception:
        out["precon"] = (False, "")
    try:
        import sp_directory as directory
        c = len(directory._contacts(pid))
        out["people"] = (c >= 3, f"{c} contact{'s' if c != 1 else ''}")
    except Exception:
        out["people"] = (False, "")
    try:
        import sp_users as users
        out["signins"] = (users.on(), "on" if users.on() else "everyone shares one password")
    except Exception:
        out["signins"] = (False, "")
    try:
        import sp_backup as backup
        files = backup.record().get("files") or []
        out["backup"] = (bool(files), f"last on {str(files[0].get('at', ''))[:10]}" if files else "none yet")
    except Exception:
        out["backup"] = (False, "")
    return out


def standing(proj, drawing_index):
    """[(key, title, why, page, done, by hand?, how it stands)] and (done, total)."""
    auto = seen(proj, drawing_index)
    by_hand = set(proj.get("setup_done") or [])
    rows = []
    for key, title, why, page in STEPS + [(k, t, w, None) for k, t, w in ONCE]:
        ok, note = auto.get(key, (False, ""))
        rows.append((key, title, why, page, ok or key in by_hand, key in by_hand and not ok, note))
    return rows, (sum(1 for r in rows if r[4]), len(rows))


def render(proj, drawing_index, tabs=()):
    """On Today, until it is done or put away."""
    if proj.get("setup_hidden"):
        return
    rows, (done, total) = standing(proj, drawing_index)
    if done == total:
        return
    pid = proj["id"]
    # Its title carries the count, so Streamlit takes it for a new box each time the count
    # changes and would shut it under the hand that just ticked a step. Once touched, it stays open.
    with st.expander(f"Set up this job: {done} of {total} done", expanded=done < 4 or bool(st.session_state.get("_setup_open"))):
        st.caption("In the order they lean on each other. The program ticks a step when it can see it is done; tick "
                   "one yourself if it does not apply to this job.")
        for k, (key, title, why, page, ok, hand, note) in enumerate(rows):
            if k == len(STEPS):
                st.markdown('<div class="module-tag" style="margin-top:12px">Once for the whole copy</div>', unsafe_allow_html=True)
            c1, c2, c3 = st.columns([5, 1.1, 1.2], vertical_alignment="center")
            c1.markdown(("✓ " if ok else "○ ") + f"**{title}**" + (f" · {note}" if note and not hand else (" · ticked by hand" if hand else "")))
            if not ok:
                c1.caption(why)
                if page and page in tabs and c2.button("Open", key=f"setup_go_{key}", **compat.stretch()):
                    st.session_state._goto_tab = page
                    st.rerun()
                if c3.button("Mark done", key=f"setup_tick_{key}", **compat.stretch()):
                    st.session_state["_setup_open"] = True
                    new = sorted(set(proj.get("setup_done") or []) | {key})
                    proj["setup_done"] = new
                    projects.update_project(pid, setup_done=new)
                    st.rerun()
            elif hand and c3.button("Untick", key=f"setup_untick_{key}", **compat.stretch()):
                st.session_state["_setup_open"] = True
                new = sorted(set(proj.get("setup_done") or []) - {key})
                proj["setup_done"] = new
                projects.update_project(pid, setup_done=new)
                st.rerun()
        if st.button("Put this list away", key="setup_hide", help="It comes back from Settings, Project, if you want it."):
            proj["setup_hidden"] = True
            projects.update_project(pid, setup_hidden=True)
            st.rerun()
