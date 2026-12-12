"""Phone mode: the program for one thumb, standing in a doorway.

The full program is built for a desk. On site the job is to CAPTURE: a
photograph, a note, what the owner just said, what turned up behind the
wall, whether the windows arrived whole, that the house is locked. This
screen is those and nothing else: what needs you today at the top, then one
large button per thing, each opening the shortest form that will do. Every
entry lands in the same record the full program reads.

It is turned on from Menu, or by opening the app with ?m=1 on the end of its
address (save that to the phone's home screen). It asks for the same sign-in
as everything else.

Dictation: every text box here takes the phone keyboard's microphone.
Nothing here is AI.
"""
import html
from datetime import date
from urllib.parse import quote

import streamlit as st

import sp_brief as brief
import sp_compat as compat
import sp_conditions as conditions
import sp_daily as daily
import sp_firebase as firebase
import sp_jobtype as jobtype
import sp_notes as notes
import sp_owner as owner
import sp_photos as photos
import sp_photowalk as photowalk
import sp_plan as plans
import sp_playbook as playbook
import sp_projects as projects
import sp_site as site
import sp_tomorrow as tomorrow
import sp_users as users

ACTIONS = [("photo", "Photo"), ("note", "Note"), ("report", "Add to today's report"), ("decision", "Owner said"),
           ("discovery", "Found something"), ("delivery", "Delivery"), ("checks", "Checks"),
           ("walk", "Photo walk"), ("tomorrow", "Tomorrow"), ("lockup", "Lock up")]
IMG = ["jpg", "jpeg", "png", "heic", "webp"]


def on():
    """Is this visit in phone mode? ?m=1 turns it on, ?m=0 off; after that it is remembered."""
    try:
        m = st.query_params.get("m")
    except Exception:
        m = None
    if m == "1":
        st.session_state["_phone"] = True
    elif m == "0":
        st.session_state["_phone"] = False
    return bool(st.session_state.get("_phone"))


def turn(state):
    st.session_state["_phone"] = bool(state)
    st.session_state.pop("_phone_do", None)
    try:
        st.query_params["m"] = "1" if state else "0"
    except Exception:
        pass


def _done(text, level="success"):
    st.session_state["_phone_msg"] = (level, text)
    st.session_state.pop("_phone_do", None)
    st.session_state["_phone_ver"] = st.session_state.get("_phone_ver", 0) + 1


def _note(status):
    """A save's warning, or '' when it reached the cloud."""
    return projects.save_note(status) or ""


def _photo(proj):
    pid = proj["id"]
    rooms = photos.places(proj, photos.list_media(pid))
    last = st.session_state.get("photo_last_room")
    with st.form("ph_photo", clear_on_submit=True):
        files = st.file_uploader("Photographs and video", type=IMG + list(photos.VIDEO), accept_multiple_files=True,
                                 help="Choose as many as you like from the camera roll. They are all filed "
                                      "under the one room.")
        room = st.selectbox("Room", [photos.NO_ROOM] + rooms, index=(rooms.index(last) + 1) if last in rooms else 0)
        cap = st.text_input("What it is", placeholder="Rough plumbing before insulation")
        star = st.checkbox("Star these as important")
        to_report = st.checkbox("Mention it in today's daily report")
        if st.form_submit_button("Save", type="primary", **compat.stretch()):
            if not files:
                st.warning("Take or choose a photograph first.")
                return
            area = "" if room == photos.NO_ROOM else room
            added, problems, _ = photos.add_media(pid, files, caption=cap, area=area, fav=star)
            st.session_state["photo_last_room"] = area
            if to_report and cap.strip():
                daily.append_work(pid, date.today().isoformat(), [cap.strip()], site._me())
            _done(f"{added} file{'s' if added != 1 else ''} saved" + (f" to {area}." if area else ".")
                  + (" " + problems[0] if problems else ""), "warning" if problems else "success")
            st.rerun()


def _a_note(proj):
    with st.form("ph_note", clear_on_submit=True):
        text = st.text_area("Note", height=110, placeholder="Call the tile supplier about the bullnose")
        due = st.date_input("Due (optional)", value=None, format="MM/DD/YYYY")
        if st.form_submit_button("Save", type="primary", **compat.stretch()):
            if text.strip():
                _, status = notes.add(proj["id"], text, due.isoformat() if due else "", source="phone")
                _done("Note saved." + (" " + _note(status) if _note(status) else ""))
                st.rerun()
            else:
                st.warning("Write the note first.")


def _report(proj):
    iso = date.today().isoformat()
    if daily.is_locked(daily._reports(proj["id"]).get(iso)):
        st.info("Today's report is signed. Add a correction from the Daily Report page.")
        return
    with st.form("ph_report", clear_on_submit=True):
        text = st.text_area("What got done", height=110, placeholder="Framers finished the second-floor walls. "
                                                                      "Plumber started rough-in, 2 men.")
        if st.form_submit_button("Add to today's report", type="primary", **compat.stretch()):
            lines = [x.strip() for x in text.split("\n") if x.strip()]
            if lines:
                n, status = daily.append_work(proj["id"], iso, lines, site._me())
                _done((f"Added {n} line{'s' if n != 1 else ''} to today's report and saved it. Finish it (crew, weather) "
                       f"and sign it from the Daily Report page." if n else "That was already in today's report.")
                      + (" " + _note(status) if n and _note(status) else ""))
                st.rerun()
            else:
                st.warning("Say what got done.")


def _decision(proj):
    with st.form("ph_dec", clear_on_submit=True):
        what = st.text_area("What the owner decided or asked for", height=100,
                            placeholder="Wants the hall light on a dimmer. Keep the old window.")
        who = st.text_input("Who said it", placeholder="Mrs. Hartley")
        touches = st.selectbox("It touches", owner.TOUCHES)
        if st.form_submit_button("Write it down", type="primary", **compat.stretch()):
            if what.strip():
                rec, status = owner.new_decision(proj["id"], what, who, "In person", touches, heard=owner._me())
                st.session_state["_phone_confirm"] = owner.confirm_text(proj, rec)
                _done("Written down. Send it back to them to confirm:" + (" " + _note(status) if _note(status) else ""))
                st.rerun()
            else:
                st.warning("Say what was decided.")


def _discovery(proj):
    pid = proj["id"]
    with st.form("ph_disc", clear_on_submit=True):
        where = st.text_input("Where", placeholder="North kitchen wall")
        what = st.text_area("What you found", height=90, placeholder="Sill plate rotted under the old window")
        kind = st.selectbox("Kind", conditions.KINDS)
        stopped = st.checkbox("Work has stopped in this area")
        files = st.file_uploader("Photograph it before anything is touched", type=IMG, accept_multiple_files=True)
        if st.form_submit_button("Log it", type="primary", **compat.stretch()):
            if what.strip():
                rec, _ = conditions.new_discovery(pid, where, what, kind)
                rec["stopped"] = bool(stopped)
                if files:
                    conditions.add_photos(pid, rec, files, f"Discovery {rec['n']}: {what.strip()[:60]}")
                status = conditions._save(conditions.COL_DISCOVERIES, pid, rec)
                _done("Logged. Tell the owner today, before any work on it." + (" " + _note(status) if _note(status) else ""),
                      "warning")
                st.rerun()
            else:
                st.warning("Say what you found.")


def _delivery(proj):
    pid, today = proj["id"], date.today()
    waiting = sorted([d for d in site.deliveries(pid) if d.get("status") == "Expected"],
                     key=lambda d: (d.get("due") or "9", d.get("n", 0)))
    with st.form("ph_del", clear_on_submit=True):
        names = ["Something not on the list"] + [f"{d['n']} — {d.get('what', '')}" for d in waiting]
        pick = st.selectbox("Which delivery", names, index=1 if waiting else 0)
        what = st.text_input("What it is (if not on the list)")
        good = st.radio("How did it arrive", ["All good", "Short or damaged"], horizontal=True)
        where = st.text_input("Where it was put", placeholder="Garage, off the floor")
        problem = st.text_input("What is short or damaged")
        files = st.file_uploader("Photograph the load and any damage", type=IMG, accept_multiple_files=True)
        if st.form_submit_button("Save", type="primary", **compat.stretch()):
            if pick == names[0]:
                if not what.strip():
                    st.warning("Say what was delivered.")
                    return
                d, _ = site.new_delivery(pid, what, due=today)
            else:
                d = next(x for x in waiting if x["n"] == int(pick.split(" — ")[0]))
            d.update(status="Arrived, all good" if good == "All good" else site.D_PROBLEM, arrived=today.isoformat(),
                     where=" ".join(where.split())[:120] or d.get("where", ""), problem=" ".join(problem.split())[:300],
                     checked_by=site._me())
            if files:
                before = {p.get("id") for p in photos.list_photos(pid)}
                photos.add_photos(pid, files, caption=f"Delivery {d['n']}: {d.get('what', '')[:60]}", area="Deliveries")
                d["photo_ids"] = list(d.get("photo_ids") or []) + [p["id"] for p in photos.list_photos(pid)
                                                                   if p.get("id") not in before]
            status = site._save(site.COL_DELIVERIES, pid, d)
            _done("Delivery recorded." if good == "All good" else
                  "Recorded as short or damaged. Note it on the driver's copy before you sign, and call the supplier today.",
                  "success" if good == "All good" else "warning")
            if _note(status):
                st.session_state["_phone_msg"] = ("warning", _note(status))
            st.rerun()


def _checks(proj):
    pid, today = proj["id"], date.today()
    if not jobtype.residential(proj):
        st.info("Phase checks are for house jobs.")
        return
    nxt = playbook.up_next(pid, today)
    if not nxt:
        st.info("Nothing on the schedule is under way or starting in the next ten days. Open the Playbook in the "
                "full program to pick a phase.")
        return
    for phase, start, end, state in nxt[:3]:
        rec = playbook._rec(pid, phase[0])
        done = set(rec.get("done") or [])
        open_ = [c for c in playbook.checks(phase, rec.get("extra") or []) if c[0] not in done and c[1] != "inspect"]
        st.markdown(f"**{phase[1]}** · {len(open_)} open")
        for iid, _, text in open_[:14]:
            if st.checkbox(text, key=f"ph_pb_{phase[0]}_{iid}"):
                playbook.set_done(pid, phase[0], iid, True)
                st.rerun()
        if not open_:
            st.caption("Everything is ticked.")


def render(proj):
    pid, today = proj["id"], date.today()
    st.markdown(f'<div class="title-line phone-top"><span class="tl-name">{html.escape(proj.get("name") or "")}</span>'
                f'<span class="tl-meta">{today:%a %b} {today.day}</span></div>', unsafe_allow_html=True)
    clashes = firebase.conflicts()
    if clashes:
        st.warning(clashes[-1] + " Open the full program and press Load the latest.")
    msg = st.session_state.pop("_phone_msg", None)
    if msg:
        getattr(st, msg[0], st.info)(msg[1])
    confirm = st.session_state.pop("_phone_confirm", None)
    if confirm:
        st.code(confirm, language=None)
        st.link_button("Send it as a text", "sms:?&body=" + quote(confirm), **compat.stretch())

    do = st.session_state.get("_phone_do")
    if do:
        label = dict(ACTIONS).get(do, "")
        c1, c2 = st.columns([1, 2.4], vertical_alignment="center")
        if c1.button("← Back", key="phone_back", **compat.stretch()):
            st.session_state.pop("_phone_do", None)
            st.rerun()
        c2.markdown(f"### {label}")
        if users.view_only() and do not in ("tomorrow",):
            st.info("This sign-in can look but not add.")
        elif do == "photo":
            _photo(proj)
        elif do == "note":
            _a_note(proj)
        elif do == "report":
            _report(proj)
        elif do == "decision":
            _decision(proj)
        elif do == "discovery":
            _discovery(proj)
        elif do == "delivery":
            _delivery(proj)
        elif do == "checks":
            _checks(proj)
        elif do == "walk":
            photowalk.render(proj, compact=True)
        elif do == "tomorrow":
            tomorrow.render(proj, compact=True)
        elif do == "lockup":
            site.render_lockup(proj, compact=True)
        return

    # ---- what needs you, shortest form
    try:
        sections = brief.gather(proj, today)
    except Exception:
        sections = []
    late = [(s["title"], line) for s in sections if s.get("tone") == "act" for line in (s.get("lines") or [])]
    if late:
        with st.container(border=True):
            st.markdown(f"**{len(late)} waiting on you**")
            for title, line in late[:6]:
                st.markdown(f"- **{title}:** {line}")
            if len(late) > 6:
                st.caption(f"and {len(late) - 6} more on the Today page.")
    else:
        st.success("Nothing is late.")

    # One column, in the order they are reached for: two side by side would stack
    # on a phone as all of the left column, then all of the right.
    for key, label in ACTIONS:
        if key in ("tomorrow", "lockup", "delivery") and not plans.has_tab({"tomorrow": "Tomorrow", "lockup": "Lock-up",
                                                                           "delivery": "Deliveries"}[key]):
            continue
        if st.button(label, key=f"phone_{key}", **compat.stretch(),
                              type="primary" if key in ("photo", "note") else "secondary"):
            st.session_state["_phone_do"] = key
            st.rerun()
    last = site.last_lockup(pid)
    if last and last.get("date") == today.isoformat():
        st.caption("Locked up today.")
    st.divider()
    c1, c2 = st.columns(2)
    if c1.button("Full program", key="phone_full", **compat.stretch()):
        turn(False)
        st.rerun()
    if c2.button("Projects", key="phone_projects", **compat.stretch()):
        projects.close_project()
        st.rerun()
