"""Meetings: the minutes, and the action items that come out of them.

A job runs on what people said they would do. Each meeting records who was
there and what was discussed; each action item has one person and one date,
and it stays on the list, meeting after meeting, until somebody closes it.
The minutes print with old business (what was still open going in) and new
business (what this meeting added). Nothing here is AI.
"""
import csv
import io
from datetime import date, datetime

import streamlit as st

import sp_ui as ui

import sp_compat as compat
import sp_directory as directory
import sp_firebase as firebase
import sp_projects as projects
import sp_rfi as pdfkit
from sp_config import COL_ACTIONS, COL_MEETINGS

KINDS = ["Owner / architect / contractor", "Owner", "Subcontractor coordination", "Preconstruction",
         "Safety", "Internal", "Other"]
STATUSES = ["Open", "Done", "Dropped"]
CLOSED = ("Done", "Dropped")
SOON = 7


# ------------------------------------------------------------------ records

def _meetings(pid):
    store = st.session_state.setdefault("_meetings", {})
    if pid not in store:
        store[pid] = firebase.doc_list(COL_MEETINGS, where=("project_id", "==", pid), limit=1000) \
            if firebase.is_live() else []
    return store[pid]


def _actions(pid):
    store = st.session_state.setdefault("_actions", {})
    if pid not in store:
        store[pid] = firebase.doc_list(COL_ACTIONS, where=("project_id", "==", pid), limit=2000) \
            if firebase.is_live() else []
    return store[pid]


def _save(col, pid, rec):
    rec["updated"] = datetime.now().isoformat()
    ok = firebase.doc_set(col, f"{pid}_{rec['n']}", rec)
    return "cloud" if ok else ("lost" if firebase.is_live() else "session")


def _say(level, text):
    st.session_state.setdefault("_meet_msgs", []).append((level, text))


def _warn(status):
    note = projects.save_note(status)
    if note:
        _say("warning", note)


def _next(rows):
    return max([int(r.get("n") or 0) for r in rows] + [0]) + 1


def _d(value):
    try:
        return date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def _tidy(v, n):
    return " ".join(str(v or "").split())[:n]


def new_meeting(pid, day, kind, title="", attendees=()):
    rows = _meetings(pid)
    rec = {"project_id": pid, "n": _next(rows), "date": day.isoformat() if hasattr(day, "isoformat") else str(day),
           "kind": kind if kind in KINDS else "Other", "title": _tidy(title, 100),
           "attendees": [_tidy(a, 90) for a in attendees if _tidy(a, 90)], "notes": "", "next": "",
           "created": datetime.now().isoformat()}
    rows.append(rec)
    return rec, _save(COL_MEETINGS, pid, rec)


def new_action(pid, text, who="", due="", meeting_n=0, opened=""):
    rows = _actions(pid)
    rec = {"project_id": pid, "n": _next(rows), "text": _tidy(text, 300), "who": _tidy(who, 90),
           "due": due.isoformat() if hasattr(due, "isoformat") else str(due or ""),
           "status": "Open", "meeting_n": int(meeting_n or 0), "closed": "",
           "opened": str(opened or date.today().isoformat())[:10], "created": datetime.now().isoformat()}
    rows.append(rec)
    return rec, _save(COL_ACTIONS, pid, rec)


def meeting_label(m):
    d = _d(m.get("date"))
    when = f"{d:%a %b} {d.day}, {d.year}" if d else "No date"
    return f"#{m.get('n')} · {when} · {m.get('title') or m.get('kind', 'Meeting')}"


# --------------------------------------------------------------- the reading

def standing(a, today):
    """(text, tone) for one action item."""
    if a.get("status") in CLOSED:
        return a.get("status"), ""
    d = _d(a.get("due"))
    if not d:
        return "Open, no date", "watch"
    days = (d - today).days
    if days < 0:
        return f"{-days} day{'s' if days != -1 else ''} late", "act"
    if days == 0:
        return "Due today", "act"
    if days <= SOON:
        return f"Due in {days} day{'s' if days != 1 else ''}", "watch"
    return f"Due {d:%b} {d.day}", ""


def old_and_new(m, actions):
    """For one meeting: (old business, new business). Old business is every
    item opened before this meeting that had not been closed by its date."""
    day = _d(m.get("date")) or date.today()
    new = [a for a in actions if a.get("meeting_n") == m.get("n")]
    old = []
    for a in actions:
        if a in new:
            continue
        opened, closed = _d(a.get("opened")) or _d(a.get("created")), _d(a.get("closed"))
        if opened and opened <= day and (not closed or closed >= day):
            old.append(a)
    key = lambda a: (_d(a.get("due")) or date.max, a.get("n", 0))
    return sorted(old, key=key), sorted(new, key=key)


def brief(pid, today):
    """(act lines, watch lines, open count, total) for the Today page."""
    act, watch, rows = [], [], _actions(pid)
    live = [a for a in rows if a.get("status") not in CLOSED]
    for a in sorted(live, key=lambda a: (_d(a.get("due")) or date.max, a.get("n", 0))):
        text, tone = standing(a, today)
        who = f" ({a['who']})" if a.get("who") else ""
        line = f"{_tidy(a.get('text'), 80)}{who} — {text.lower()}"
        if tone == "act":
            act.append(line)
        elif tone == "watch" and _d(a.get("due")):
            watch.append(line)
    return act, watch, len(live), len(rows)


# ------------------------------------------------------------------ printing

def minutes_pdf(proj, m, actions, company=""):
    C = pdfkit._clean
    today = date.today()
    old, new = old_and_new(m, actions)
    d = _d(m.get("date"))
    pdf = pdfkit._RFIDoc(company or projects.company(proj), m.get("n"), title="MEETING MINUTES",
                         tag=f"MEETING #{m.get('n')}")
    pdf.add_page()
    pdfkit._field_grid(pdf, [
        ("Project", f"{proj.get('name', '')}" + (f"  ({proj['number']})" if proj.get("number") else "")),
        ("Meeting", m.get("title") or m.get("kind", "")),
        ("Type", m.get("kind", "")),
        ("Date", f"{d:%A, %B} {d.day}, {d.year}" if d else ""),
        ("Present", "; ".join(m.get("attendees") or []) or "-"),
    ])

    def table(title, rows, as_of_meeting):
        pdf.ln(4)
        pdf.set_font("helvetica", "B", 8.5)
        pdf.set_text_color(*pdfkit.SAFETY)
        pdf.set_x(14)
        pdf.cell(188, 6, title.upper(), new_x=pdfkit.XPos.LMARGIN, new_y=pdfkit.YPos.NEXT)
        if not rows:
            pdf.set_font("helvetica", "", 9.5)
            pdf.set_text_color(*pdfkit.INK)
            pdf.set_x(14)
            pdf.cell(188, 6, "None.", new_x=pdfkit.XPos.LMARGIN, new_y=pdfkit.YPos.NEXT)
            return
        widths = (12, 98, 34, 22, 22)
        pdf.set_font("helvetica", "B", 7.5)
        pdf.set_text_color(*pdfkit.STEEL)
        pdf.set_x(14)
        for w, h in zip(widths, ("NO.", "ACTION", "WHO", "DUE", "STATUS")):
            pdf.cell(w, 6, h)
        pdf.ln(6)
        pdf.set_draw_color(*pdfkit.LINE)
        for a in rows:
            if pdf.get_y() > pdfkit.PAGE_H - pdfkit.BOTTOM_MARGIN - 14:
                pdf.add_page()
            y = pdf.get_y()
            pdf.line(14, y, 202, y)
            pdf.set_font("helvetica", "", 9)
            pdf.set_text_color(*pdfkit.INK)
            pdf.set_xy(14 + widths[0], y + 1)
            pdf.multi_cell(widths[1] - 2, 4.6, C(a.get("text", "")))
            bottom = pdf.get_y()
            due = _d(a.get("due"))
            status = a.get("status", "Open")
            if status == "Open" and due and due < (as_of_meeting or today):
                status = "Open, late"
            for x, w, text in ((14, widths[0], str(a.get("n", ""))),
                               (14 + widths[0] + widths[1], widths[2], C(a.get("who", ""))[:22]),
                               (14 + sum(widths[:3]), widths[3], f"{due:%b} {due.day}" if due else "-"),
                               (14 + sum(widths[:4]), widths[4], status)):
                pdf.set_xy(x, y + 1)
                pdf.cell(w, 4.6, text)
            pdf.set_y(max(bottom, y + 6) + 1)
        pdf.line(14, pdf.get_y(), 202, pdf.get_y())

    table("Old business: open going into this meeting", old, d)
    table("New business: action items from this meeting", new, d)
    if str(m.get("notes", "")).strip():
        pdfkit._section(pdf, "Discussion", m["notes"])
    if str(m.get("next", "")).strip():
        pdfkit._section(pdf, "Next meeting", m["next"])
    pdf.ln(6)
    pdf.set_x(14)
    pdf.set_font("helvetica", "", 8)
    pdf.set_text_color(*pdfkit.STEEL)
    pdf.multi_cell(188, 4.4, "These minutes are the writer's record of the meeting. Corrections should be sent "
                             "in writing within three working days; otherwise they stand as written.")
    return bytes(pdf.output())


def _csv(actions, meetings):
    by_n = {m.get("n"): m for m in meetings}
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["No.", "Action", "Who", "Due", "Status", "Opened", "Closed", "From meeting"])
    for a in sorted(actions, key=lambda a: a.get("n", 0)):
        m = by_n.get(a.get("meeting_n"))
        w.writerow([a.get("n"), a.get("text"), a.get("who"), a.get("due"), a.get("status"), a.get("opened"),
                    a.get("closed"), meeting_label(m) if m else ""])
    return out.getvalue().encode("utf-8-sig")


# --------------------------------------------------------------------- pages

def _people(pid):
    """Names to offer for attendees and for who owns an action."""
    out = []
    for c in directory._contacts(pid):
        who = " — ".join(x for x in (c.get("name"), c.get("company")) if x)
        if who and who not in out:
            out.append(who)
    return out


def _action_table(pid, rows, key, today, meetings):
    by_m = {m.get("n"): m for m in meetings}
    view = [{"No.": a["n"], "Action": a.get("text", ""), "Who": a.get("who", ""), "Due": _d(a.get("due")),
             "Status": a.get("status", "Open"), "Standing": standing(a, today)[0],
             "From": (f"Meeting #{a['meeting_n']}" if by_m.get(a.get("meeting_n")) else "")} for a in rows]
    ver = st.session_state.get("_meet_ver", 0)
    edited = st.data_editor(
        view, key=f"{key}_{ver}", hide_index=True, **compat.stretch(),
        height=min(560, 74 + 35 * max(1, len(view))), disabled=["No.", "Standing", "From"],
        column_config={
            "No.": st.column_config.NumberColumn(width=50),
            "Action": st.column_config.TextColumn(width="large", required=True),
            "Who": st.column_config.TextColumn(width="medium"),
            "Due": st.column_config.DateColumn(format="MM/DD/YYYY", width=115),
            "Status": st.column_config.SelectboxColumn(options=STATUSES, required=True, width=110),
            "Standing": st.column_config.TextColumn(width=130),
            "From": st.column_config.TextColumn(width=110),
        })
    by_n = {a["n"]: a for a in rows}
    changed, status = 0, "cloud"
    for row in edited:
        a = by_n.get(row.get("No."))
        if not a:
            continue
        d = row.get("Due")
        new = {"text": _tidy(row.get("Action"), 300) or a.get("text", ""), "who": _tidy(row.get("Who"), 90),
               "due": d.isoformat()[:10] if hasattr(d, "isoformat") else _tidy(d, 10),
               "status": row.get("Status") if row.get("Status") in STATUSES else "Open"}
        old = {"text": _tidy(a.get("text"), 300), "who": _tidy(a.get("who"), 90), "due": _tidy(a.get("due"), 10),
               "status": a.get("status", "Open")}
        if new != old:
            if new["status"] in CLOSED and old["status"] not in CLOSED:
                new["closed"] = today.isoformat()
            elif new["status"] not in CLOSED:
                new["closed"] = ""
            a.update(new)
            got = _save(COL_ACTIONS, pid, a)
            status = got if got != "cloud" else status
            changed += 1
    if changed:
        _warn(status)
        st.session_state._meet_ver = ver + 1
        st.rerun()


def _one_meeting(proj, m, actions, meetings, today):
    pid = proj["id"]
    people = _people(pid)
    with st.form(f"meet_edit_{m['n']}", border=False):
        c1, c2, c3 = st.columns([1.2, 1.8, 2.4])
        day = c1.date_input("Date", value=_d(m.get("date")) or today, format="MM/DD/YYYY")
        kind = c2.selectbox("Type", KINDS, index=KINDS.index(m.get("kind")) if m.get("kind") in KINDS else len(KINDS) - 1)
        title = c3.text_input("Title", value=m.get("title", ""), placeholder="Weekly owner meeting 4")
        here = [a for a in (m.get("attendees") or [])]
        picked = st.multiselect("Present (from the Directory)", people, default=[a for a in here if a in people])
        others = st.text_input("Others present", value="; ".join(a for a in here if a not in people),
                               placeholder="Names separated by semicolons")
        notes = st.text_area("Discussion", value=m.get("notes", ""), height=170,
                             placeholder="What was talked about and decided, in the order it came up. "
                                         "Anything somebody has to DO goes below as an action item.")
        nxt = st.text_input("Next meeting", value=m.get("next", ""), placeholder="Thursday Dec 17, 10:00, on site")
        if st.form_submit_button("Save minutes", type="primary"):
            m.update(date=day.isoformat(), kind=kind, title=_tidy(title, 100), notes=notes.strip()[:6000],
                     next=_tidy(nxt, 160),
                     attendees=picked + [_tidy(x, 90) for x in others.split(";") if _tidy(x, 90)])
            _warn(_save(COL_MEETINGS, pid, m))
            _say("success", "Minutes saved.")
            st.rerun()

    old, new = old_and_new(m, actions)
    st.markdown(f"**New business** — action items from this meeting ({len(new)})")
    with st.form(f"meet_act_{m['n']}", clear_on_submit=True, border=True):
        a1, a2, a3, a4 = st.columns([3.4, 1.8, 1.2, 0.8], vertical_alignment="bottom")
        text = a1.text_input("Action", placeholder="Send revised tile layout to the owner")
        who = a2.selectbox("Who", [""] + people, accept_new_options=True) if _accepts_new() \
            else a2.text_input("Who", placeholder="Name or company")
        due = a3.date_input("Due", value=None, format="MM/DD/YYYY")
        if a4.form_submit_button("Add", type="primary", **compat.stretch()):
            if text.strip():
                _, status = new_action(pid, text, who or "", due or "", m["n"], opened=m.get("date"))
                _warn(status)
                st.rerun()
            else:
                st.warning("Say what has to be done first.")
    if new:
        _action_table(pid, new, f"meet_new_{m['n']}", today, meetings)
    st.markdown(f"**Old business** — still open going into this meeting ({len(old)})")
    if old:
        st.caption("Go down this list in the meeting. Mark what got done; move the date on what didn't.")
        _action_table(pid, old, f"meet_old_{m['n']}", today, meetings)
    else:
        st.caption("Nothing was open going in.")

    c1, c2, _ = st.columns([1.6, 1.6, 3], vertical_alignment="center")
    try:
        c1.download_button("Download minutes (PDF)", minutes_pdf(proj, m, actions),
                           f"Minutes_{m.get('date', '')}_{m['n']}.pdf", "application/pdf",
                           key=f"meet_pdf_{m['n']}", type="primary", **compat.stretch())
    except Exception as e:
        c1.caption(f"The PDF could not be built: {e}")
    ask = f"_meet_del_{m['n']}"
    if not st.session_state.get(ask):
        if c2.button("Delete this meeting", key=f"meet_del_{m['n']}", **compat.stretch()):
            st.session_state[ask] = True
            st.rerun()
    else:
        st.warning(f"Delete meeting #{m['n']} and its minutes? Its {len(new)} action item"
                   f"{'s' if len(new) != 1 else ''} stay on the list.")
        d1, d2, _ = st.columns([1.2, 1, 4])
        if d1.button("Yes, delete it", key=f"meet_del_yes_{m['n']}", type="primary", **compat.stretch()):
            meetings[:] = [x for x in meetings if x.get("n") != m["n"]]
            if firebase.is_live() and not firebase.doc_delete(COL_MEETINGS, f"{pid}_{m['n']}"):
                _say("warning", "That meeting could not be removed from the cloud and will come back next session.")
            st.session_state.pop(ask, None)
            st.session_state.pop("meet_pick", None)
            st.rerun()
        if d2.button("Cancel", key=f"meet_del_no_{m['n']}", **compat.stretch()):
            st.session_state.pop(ask, None)
            st.rerun()


def _accepts_new():
    """Newer Streamlit lets a selectbox take a typed value that isn't on its list."""
    try:
        import inspect
        return "accept_new_options" in inspect.signature(st.selectbox).parameters
    except Exception:
        return False


def render(proj):
    pid = proj["id"]
    today = date.today()
    ui.title("Meetings", "Minutes for each meeting, and one running list of action items. An item has one "
                         "person and one date, and it shows up as old business at every meeting until "
                         "someone closes it. Late ones show on the Today page.")
    for level, text in st.session_state.pop("_meet_msgs", []):
        getattr(st, level, st.info)(text)
    meetings, actions = _meetings(pid), _actions(pid)
    people = _people(pid)

    view = st.radio("View", ["Action items", "Meetings"], horizontal=True, key="meet_view",
                    label_visibility="collapsed")

    if view == "Action items":
        live = [a for a in actions if a.get("status") not in CLOSED]
        late = sum(1 for a in live if standing(a, today)[1] == "act")
        if actions:
            m = st.columns(4)
            m[0].metric("Open", len(live))
            m[1].metric("Late or due today", late)
            m[2].metric("No date", sum(1 for a in live if not _d(a.get("due"))))
            m[3].metric("Closed", len(actions) - len(live))
        with ui.adder("Add an action item", empty=not actions):
            with st.form("act_add", clear_on_submit=True, border=ui.CLASSIC):
                a1, a2, a3, a4 = st.columns([3.4, 1.8, 1.2, 0.8], vertical_alignment="bottom")
                text = a1.text_input("Action", placeholder="Confirm appliance delivery date with the supplier")
                who = a2.selectbox("Who", [""] + people, accept_new_options=True, key="act_add_who") \
                    if _accepts_new() else a2.text_input("Who", placeholder="Name or company")
                due = a3.date_input("Due", value=None, format="MM/DD/YYYY")
                add = a4.form_submit_button("Add", type="primary", **compat.stretch())
        if add:
            if text.strip():
                _, status = new_action(pid, text, who or "", due or "")
                _warn(status)
                st.rerun()
            else:
                st.warning("Say what has to be done first.")
        if not actions:
            st.info("No action items yet. Add one above, or start a meeting under **Meetings** and add them "
                    "as they come up.")
            return
        show = st.radio("Show", ["Open", "Everything"], horizontal=True, key="act_show",
                        label_visibility="collapsed")
        rows = sorted(actions if show == "Everything" else live,
                      key=lambda a: (a.get("status") in CLOSED, _d(a.get("due")) or date.max, a.get("n", 0)))
        if rows:
            _action_table(pid, rows, f"act_tbl_{show}", today, meetings)
        else:
            st.success("Nothing open.")
        c1, c2, _ = st.columns([1.5, 2.2, 4], vertical_alignment="bottom")
        c1.download_button("Download as CSV", _csv(actions, meetings), key="act_csv",
                           file_name=f"action_items_{today:%Y-%m-%d}.csv", mime="text/csv", **compat.stretch())
        with c2.popover("Delete an action item", **compat.stretch()):
            pick = st.selectbox("Which one", [f"{a['n']} — {_tidy(a.get('text'), 60)}" for a in
                                              sorted(actions, key=lambda a: a.get("n", 0))], key="act_del_pick")
            st.caption("For one added by mistake. One that was done or dropped should be marked that way, "
                       "so the record shows it.")
            if st.button("Delete it", key="act_del_go"):
                n = int(pick.split(" — ")[0])
                actions[:] = [a for a in actions if a.get("n") != n]
                if firebase.is_live() and not firebase.doc_delete(COL_ACTIONS, f"{pid}_{n}"):
                    _say("warning", "That item could not be removed from the cloud and will come back next session.")
                st.rerun()
        return

    # ---- meetings
    with ui.adder("Start a meeting", empty=not meetings):
        with st.form("meet_add", clear_on_submit=True, border=ui.CLASSIC):
            c1, c2, c3, c4 = st.columns([1.2, 1.9, 2.4, 0.9], vertical_alignment="bottom")
            day = c1.date_input("Date", value=today, format="MM/DD/YYYY")
            kind = c2.selectbox("Type", KINDS)
            title = c3.text_input("Title", placeholder="Weekly owner meeting 1")
            start = c4.form_submit_button("Start", type="primary", **compat.stretch())
    if start:
        # the same people are usually back: start from who was at the last one of this kind
        earlier = sorted([m for m in meetings if m.get("kind") == kind], key=lambda m: m.get("date", ""))
        rec, status = new_meeting(pid, day, kind, title, (earlier[-1].get("attendees") if earlier else ()) or ())
        _warn(status)
        st.session_state["meet_pick"] = rec["n"]
        st.rerun()
    if not meetings:
        st.info("No meetings yet. Start one above: it opens with every action item still open, ready to go "
                "down the list.")
        return
    order = sorted(meetings, key=lambda m: (m.get("date", ""), m.get("n", 0)), reverse=True)
    ns = [m["n"] for m in order]
    if st.session_state.get("meet_pick") not in ns:
        st.session_state["meet_pick"] = ns[0]
    n = st.selectbox("Meeting", ns, key="meet_pick",
                     format_func=lambda k: meeting_label(next(m for m in order if m["n"] == k)))
    _one_meeting(proj, next(m for m in order if m["n"] == n), actions, meetings, today)
