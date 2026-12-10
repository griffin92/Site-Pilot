"""Inspections: what has to be called in, what is booked, what passed.

An inspection is the gate between one phase and the next -- nothing gets
covered until it passes -- so each one is tracked from not requested through
requested and scheduled to passed or failed, and a failed one stays in view
until its re-inspection is on the list.

Two inspections are tied to the progress markers on the drawings (see
TRACK_LAYERS in sp_config): electrical and plumbing rough-in. For those the
tracker can say whether the work is actually ready to call in -- every
marker roughed in -- and when the inspection passes it offers to move those
markers on to "Inspected" together. It offers; it does not do it on its own,
because an inspector passing a room is not the same as passing the building.
"""
import csv
import io
from datetime import date, datetime

import streamlit as st

import sp_compat as compat
import sp_jobtype as jobtype
import re

import sp_firebase as firebase
import sp_progress as progress
import sp_projects as projects
import sp_viewer as viewer
from sp_config import COL_INSPECT, TRACK_LAYERS

STATUSES = ["Not requested", "Requested", "Scheduled", "Passed", "Failed", "Cancelled"]
LIVE = ("Not requested", "Requested", "Scheduled", "Failed")
# In the order a restaurant build-out usually meets them
TYPES = ["Underslab plumbing", "Underslab electrical", "Footing / slab", "Framing",
         "Electrical rough-in", "Plumbing rough-in", "Mechanical rough-in", "Gas pressure test",
         "Fire sprinkler rough-in", "Fire alarm rough-in", "Insulation", "Above-ceiling / close-in",
         "Kitchen hood and suppression", "Electrical final", "Plumbing final", "Mechanical final",
         "Fire alarm final", "Fire marshal final", "Health department", "Building final / C of O"]
AUTHORITIES = ["Building department", "Fire marshal", "Health department", "Third-party agency",
               "Landlord / owner", "Other"]
LINKED = {L["inspection"]: L for L in TRACK_LAYERS if L.get("inspection")}
# What has to pass before a wall is covered. Only the ones on the project's
# list are checked: an inspection nobody listed isn't assumed to be required.
IN_WALL = ["Framing", "Electrical rough-in", "Plumbing rough-in", "Mechanical rough-in",
           "Gas pressure test", "Insulation"]
REDO = "Re-inspection: "


def cover_gate(pid):
    """In-wall inspections on the list that have not passed, as lines for the
    pre-cover check. A failed inspection whose re-inspection passed counts
    as passed."""
    state = {}
    for i in _items(pid):
        base = i["type"][len(REDO):] if i["type"].startswith(REDO) else i["type"]
        if base in IN_WALL and i.get("status") != "Cancelled":
            state.setdefault(base, []).append(i.get("status"))
    return [f"{base} inspection has not passed ({'failed' if 'Failed' in got else got[-1].lower()})"
            for base, got in state.items() if "Passed" not in got]


def _same_place(area, room):
    a, r = (re.sub(r"[^a-z0-9]+", " ", str(x).lower()).strip() for x in (area, room))
    return bool(a) and bool(r) and (a in r or r in a)


def _stage_before_inspected(L):
    """The stage number markers sit at while waiting on this inspection."""
    names = [s["name"].lower() for s in L["stages"]]
    return names.index("inspected") if "inspected" in names else 1     # 1-based stage before it


def _items(pid):
    store = st.session_state.setdefault("_inspections", {})
    if pid not in store:
        store[pid] = firebase.doc_list(COL_INSPECT, where=("project_id", "==", pid), limit=1000) \
            if firebase.is_live() else []
    return store[pid]


def _save(pid, item):
    item["updated"] = datetime.now().isoformat()
    ok = firebase.doc_set(COL_INSPECT, f"{pid}_{item['n']}", item)
    return "cloud" if ok else ("lost" if firebase.is_live() else "session")


def _say(level, text):
    st.session_state.setdefault("_insp_msgs", []).append((level, text))


def _new(pid, kind, area="", authority="", redo_of=None):
    items = _items(pid)
    rec = {"project_id": pid, "n": max([int(i.get("n") or 0) for i in items] + [0]) + 1,
           "type": str(kind).strip()[:80], "area": str(area).strip()[:80],
           "authority": authority, "status": "Not requested", "scheduled": "", "window": "",
           "inspector": "", "result": "", "redo_of": redo_of, "advanced": False,
           "created": datetime.now().isoformat()}
    items.append(rec)
    return rec, _save(pid, rec)


def _when(i):
    try:
        return date.fromisoformat(str(i.get("scheduled") or "")[:10])
    except ValueError:
        return None


def readiness(pid, sig, kind, area=""):
    """For an inspection tied to markers on the drawings:
    {"layer", "total", "waiting" (not yet roughed in), "ready" (roughed in,
    awaiting inspection), "from_stage", "room", "ids"} -- or None if nothing
    is tracked.

    If the inspection's Area names an outlined room ("Kitchen" against a room
    called "Kitchen 002"), only what is inside that room counts, and "ids"
    lists those markers so a pass moves them and no others.
    """
    L = LINKED.get(kind[len(REDO):] if kind.startswith(REDO) else kind)
    if not L:
        return None
    stage = _stage_before_inspected(L)
    by_page = progress.rooms(pid, sig)
    wanted = {name for found in by_page.values() for name, _ in found if _same_place(area, name)}
    marks = []
    for page, state in viewer._markups(pid, sig).items():
        if not isinstance(page, int):
            continue
        for t in state.get("track") or []:
            if t["l"] == L["id"] and (not wanted or progress.room_of(page, t, by_page) in wanted):
                marks.append(t)
    if not marks:
        return None
    return {"layer": L, "total": len(marks), "from_stage": stage,
            "room": ", ".join(sorted(wanted)), "ids": {t["id"] for t in marks} if wanted else None,
            "waiting": sum(1 for t in marks if t["s"] < stage),
            "ready": sum(1 for t in marks if t["s"] == stage)}


def brief(pid, sig, today):
    """(lines that need action, lines to keep an eye on, open count) for the Today page."""
    act, watch = [], []
    items = _items(pid)
    redone = {i.get("redo_of") for i in items if i.get("redo_of")}
    for i in items:
        name = i["type"] + (f" ({i['area']})" if i.get("area") else "")
        d, s = _when(i), i.get("status")
        if s == "Scheduled" and d:
            days = (d - today).days
            win = f", {i['window']}" if i.get("window") else ""
            if days == 0:
                act.append(f"{name} — TODAY{win}")
            elif days < 0:
                act.append(f"{name} — was scheduled {d:%b} {d.day}; record the result")
            elif days <= 3:
                watch.append(f"{name} — {d:%a %b} {d.day}{win}")
        elif s == "Failed" and i.get("n") not in redone:
            act.append(f"{name} — failed; no re-inspection on the list yet")
        elif s == "Requested":
            watch.append(f"{name} — requested, not yet scheduled")
        elif s == "Not requested":
            r = readiness(pid, sig, i["type"], i.get("area", ""))
            if r and r["waiting"] == 0 and r["ready"]:
                watch.append(f"{name} — all {r['ready']} {r['layer']['name'].lower()} are "
                             f"roughed in; ready to call in")
    return act, watch, sum(1 for i in items if i.get("status") in LIVE)


def _csv(items):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["No.", "Inspection", "Area", "By", "Status", "Scheduled", "Time", "Inspector", "Result / notes"])
    for i in sorted(items, key=lambda i: i.get("n", 0)):
        w.writerow([i.get("n"), i.get("type"), i.get("area"), i.get("authority"), i.get("status"),
                    i.get("scheduled"), i.get("window"), i.get("inspector"), i.get("result")])
    return out.getvalue().encode("utf-8-sig")


def render(proj):
    pid, sig = proj["id"], proj.get("pdf_sig", "")
    st.markdown('<div class="section-title">Inspections</div>', unsafe_allow_html=True)
    st.caption("Every inspection from not requested to passed. Electrical and plumbing rough-in "
               "are tied to the markers on the drawings: this page says when they are ready to "
               "call in, and a pass can move those markers on to Inspected.")
    for level, text in st.session_state.pop("_insp_msgs", []):
        getattr(st, level, st.info)(text)
    items = _items(pid)

    with st.form("insp_add", clear_on_submit=True, border=True):
        c1, c2, c3, c4 = st.columns([2.4, 1.6, 1.8, 1], vertical_alignment="bottom")
        kind = c1.selectbox("Inspection", TYPES + ["Other (name it in Area)"])
        area = c2.text_input("Area or name", placeholder=jobtype.example("inspection_area"))
        auth = c3.selectbox("By", jobtype.RES_AUTHORITIES if jobtype.residential() else AUTHORITIES)
        add = c4.form_submit_button("Add", type="primary", **compat.stretch())
    if add:
        name, where = (area or "Other inspection", "") if kind.startswith("Other") else (kind, area)
        _, status = _new(pid, name, where, auth)
        warn = projects.save_note(status)
        if warn:
            _say("warning", warn)
        st.rerun()
    if not items:
        st.info("No inspections yet. Add them one at a time above, or start from the usual list.")
        if st.button(f"Add the usual list for {jobtype.words()}", key="insp_seed"):
            status = "cloud"
            for t in (jobtype.RES_INSPECTIONS if jobtype.residential() else TYPES):
                _, got = _new(pid, t, "", "Building department" if jobtype.residential()
                              else "Health department" if t == "Health department"
                              else "Fire marshal" if "Fire" in t or "hood" in t.lower()
                              else "Building department")
                status = got if got != "cloud" else status
            warn = projects.save_note(status)
            if warn:
                _say("warning", warn)
            st.rerun()
        return

    today = date.today()
    counts = {s: sum(1 for i in items if i.get("status") == s) for s in STATUSES}
    m = st.columns(5)
    m[0].metric("Not requested", counts["Not requested"])
    m[1].metric("Requested", counts["Requested"])
    m[2].metric("Scheduled", counts["Scheduled"])
    m[3].metric("Passed", counts["Passed"])
    m[4].metric("Failed", counts["Failed"])

    show = st.radio("Show", ["Still to do", "Everything"], horizontal=True, key="insp_show",
                    label_visibility="collapsed")
    shown = [i for i in sorted(items, key=lambda i: i.get("n", 0))
             if show == "Everything" or i.get("status") in LIVE]
    rows = [{"No.": i["n"], "Inspection": i.get("type", ""), "Area": i.get("area", ""),
             "Status": i.get("status", "Not requested"), "Scheduled": _when(i),
             "Time": i.get("window", ""), "Inspector": i.get("inspector", ""),
             "Result / notes": i.get("result", "")} for i in shown]
    ver = st.session_state.get("_insp_ver", 0)
    # The key changes with what is under the table; see README on editable tables.
    edited = st.data_editor(
        rows, key=f"insp_tbl_{ver}_{show}", hide_index=True, **compat.stretch(),
        height=min(520, 74 + 35 * max(1, len(rows))), disabled=["No.", "Inspection"],
        column_config={
            "No.": st.column_config.NumberColumn(width=55),
            "Inspection": st.column_config.TextColumn(width="medium"),
            "Status": st.column_config.SelectboxColumn(options=STATUSES, required=True, width=130),
            "Scheduled": st.column_config.DateColumn(format="MM/DD/YYYY", width=115),
            "Time": st.column_config.TextColumn(width=90, help="A time or a window, e.g. 8-12."),
            "Result / notes": st.column_config.TextColumn(width="large"),
        })
    by_n = {i["n"]: i for i in shown}
    tidy = lambda v, n: " ".join(str(v or "").split())[:n]
    changed, status = 0, "cloud"
    for row in edited:
        i = by_n.get(row.get("No."))
        if not i:
            continue
        d = row.get("Scheduled")
        new = {"status": row.get("Status") if row.get("Status") in STATUSES else "Not requested",
               "scheduled": d.isoformat()[:10] if hasattr(d, "isoformat") else tidy(d, 10),
               "area": tidy(row.get("Area"), 80), "window": tidy(row.get("Time"), 40),
               "inspector": tidy(row.get("Inspector"), 60), "result": tidy(row.get("Result / notes"), 400)}
        old = {"status": i.get("status", "Not requested"), "scheduled": tidy(i.get("scheduled"), 10),
               "area": tidy(i.get("area"), 80), "window": tidy(i.get("window"), 40),
               "inspector": tidy(i.get("inspector"), 60), "result": tidy(i.get("result"), 400)}
        if new != old:
            # A date makes it scheduled, unless a result has already been recorded
            if new["scheduled"] and not old["scheduled"] and new["status"] in ("Not requested", "Requested"):
                new["status"] = "Scheduled"
            i.update(new)
            got = _save(pid, i)
            status = got if got != "cloud" else status
            changed += 1
    if changed:
        warn = projects.save_note(status)
        if warn:
            _say("warning", warn)
        st.session_state._insp_ver = ver + 1
        st.rerun()

    # ---- what the drawings say about readiness; what a result should set off ----
    redone = {i.get("redo_of") for i in items if i.get("redo_of")}
    for i in sorted(items, key=lambda i: i.get("n", 0)):
        name = i["type"] + (f" ({i['area']})" if i.get("area") else "")
        r = readiness(pid, sig, i["type"], i.get("area", ""))
        if r and i.get("status") in ("Not requested", "Requested", "Scheduled"):
            what = r["layer"]["name"].lower() + (f" in {r['room']}" if r["room"] else "")
            if r["waiting"]:
                st.caption(f":orange[●] **{name}** — not ready: {r['waiting']} of {r['total']} "
                           f"{what} are not marked roughed in on the drawings yet.")
            elif r["ready"]:
                st.caption(f":green[●] **{name}** — ready: all {r['ready']} {what} waiting on "
                           f"it are marked roughed in.")
        if r and i.get("status") == "Passed" and not i.get("advanced") and r["ready"]:
            with st.container(border=True):
                st.markdown(f"**{name} passed.** {r['ready']} {r['layer']['name'].lower()}"
                            + (f" in {r['room']}" if r["room"] else "")
                            + " are marked and waiting on it.")
                c1, c2, _ = st.columns([2.2, 1.6, 3])
                if c1.button(f"Move all {r['ready']} to Inspected", key=f"insp_adv_{i['n']}",
                             type="primary", **compat.stretch(),
                             help="Only the ones in this inspection's room, if its Area names a "
                                  "room you have outlined; otherwise on every sheet. If the "
                                  "inspector only passed part, mark those in the Plan Room instead."):
                    moved, got = viewer.advance_markers(pid, sig, r["layer"]["id"], r["from_stage"],
                                                        (_when(i) or today).isoformat(),
                                                        only_ids=r["ids"])
                    i["advanced"] = True
                    _save(pid, i)
                    _say("success", f"Moved {moved} markers to Inspected.")
                    warn = projects.save_note(got)
                    if warn:
                        _say("warning", warn)
                    st.rerun()
                if c2.button("Leave them as they are", key=f"insp_skip_{i['n']}", **compat.stretch()):
                    i["advanced"] = True
                    _save(pid, i)
                    st.rerun()
        if i.get("status") == "Failed" and i["n"] not in redone:
            c1, c2 = st.columns([4, 1.4], vertical_alignment="center")
            c1.caption(f":red[●] **{name}** failed"
                       + (f": {i['result']}" if i.get("result") else ".")
                       + " It has no re-inspection on the list.")
            if c2.button("Add re-inspection", key=f"insp_redo_{i['n']}", **compat.stretch()):
                _new(pid, f"Re-inspection: {i['type']}", i.get("area", ""), i.get("authority", ""),
                     redo_of=i["n"])
                st.rerun()

    st.download_button("Inspection log (CSV)", key="insp_csv", data=_csv(items),
                       file_name=f"Inspections_{str(proj.get('name', 'project')).replace(' ', '_')}.csv",
                       mime="text/csv")
