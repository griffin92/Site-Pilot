"""Closeout: the paperwork and stock the owner is owed before the job is done.

O&M manuals, warranties, as-builts, attic stock, training, certificates, lien
waivers, keys. One line each, from not requested to turned over, with who it
comes from and when it is due. Same shape as the submittal log, on purpose:
nothing here is AI, and the Today page reads the same lines this page shows.
"""
import csv
import io
from datetime import date, datetime

import streamlit as st

import sp_ui as ui

import sp_compat as compat
import sp_jobtype as jobtype
import sp_firebase as firebase
import sp_projects as projects
from sp_config import COL_CLOSEOUT

STATUSES = ["Not requested", "Requested", "Received", "Turned over", "Not required"]
DONE = ("Received", "Turned over", "Not required")
KINDS = ["O&M manual", "Warranty", "As-built drawings", "Attic stock", "Training",
         "Certificate / approval", "Lien waiver", "Keys / access", "Other"]
SOON = 7

USUAL = [("As-built drawings", "Electrical as-builts"), ("As-built drawings", "Plumbing as-builts"),
         ("As-built drawings", "Mechanical as-builts"),
         ("O&M manual", "Kitchen equipment O&Ms"), ("O&M manual", "HVAC equipment O&Ms"),
         ("O&M manual", "Hood and fire suppression O&M"), ("O&M manual", "Water heater O&M"),
         ("O&M manual", "Walk-in cooler / freezer O&M"),
         ("Warranty", "General contractor one-year warranty"), ("Warranty", "HVAC equipment warranty"),
         ("Warranty", "Kitchen equipment warranties"), ("Warranty", "Subcontractor warranty letters"),
         ("Attic stock", "Floor and wall tile"), ("Attic stock", "Paint, labeled by color and room"),
         ("Attic stock", "Ceiling tile"),
         ("Training", "Kitchen equipment start-up and training"), ("Training", "Hood suppression system"),
         ("Training", "HVAC controls and thermostats"),
         ("Certificate / approval", "Certificate of occupancy"),
         ("Certificate / approval", "Health department approval"),
         ("Certificate / approval", "Fire marshal final"),
         ("Certificate / approval", "Hood suppression test certificate"),
         ("Certificate / approval", "Fire alarm certificate"),
         ("Certificate / approval", "Backflow preventer test"),
         ("Certificate / approval", "Air balance report"),
         ("Lien waiver", "Final lien waivers, all subcontractors"),
         ("Keys / access", "Keys, alarm codes and access cards")]


def _items(pid):
    store = st.session_state.setdefault("_closeout", {})
    if pid not in store:
        store[pid] = firebase.doc_list(COL_CLOSEOUT, where=("project_id", "==", pid), limit=1000) \
            if firebase.is_live() else []
    return store[pid]


def _save(pid, item):
    item["updated"] = datetime.now().isoformat()
    ok = firebase.doc_set(COL_CLOSEOUT, f"{pid}_{item['n']}", item)
    return "cloud" if ok else ("lost" if firebase.is_live() else "session")


def _say(level, text):
    st.session_state.setdefault("_close_msgs", []).append((level, text))


def _new(pid, kind, item, source="", due=""):
    items = _items(pid)
    rec = {"project_id": pid, "n": max([int(i.get("n") or 0) for i in items] + [0]) + 1,
           "kind": kind if kind in KINDS else "Other", "item": str(item).strip()[:120],
           "source": str(source).strip()[:80], "status": "Not requested", "due": due or "",
           "notes": "", "created": datetime.now().isoformat()}
    items.append(rec)
    return rec, _save(pid, rec)


def _d(value):
    try:
        return date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def brief(pid, today):
    """(lines needing action, lines to watch, outstanding count, total) for the Today page."""
    act, watch, items = [], [], _items(pid)
    out = [i for i in items if i.get("status") not in DONE]
    for i in sorted(out, key=lambda i: (_d(i.get("due")) or date.max, i.get("n", 0))):
        d = _d(i.get("due"))
        if not d:
            continue
        who = f" ({i['source']})" if i.get("source") else ""
        days = (d - today).days
        if days < 0:
            act.append(f"{i.get('item')}{who} — was due {d:%b} {d.day}; {i.get('status', '').lower()}")
        elif days <= SOON:
            watch.append(f"{i.get('item')}{who} — due {d:%a %b} {d.day}")
    return act, watch, len(out), len(items)


def _csv(items):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["No.", "Type", "Item", "From", "Status", "Due", "Notes"])
    for i in sorted(items, key=lambda i: i.get("n", 0)):
        w.writerow([i.get("n"), i.get("kind"), i.get("item"), i.get("source"), i.get("status"),
                    i.get("due"), i.get("notes")])
    return out.getvalue().encode("utf-8-sig")


def render(proj):
    pid = proj["id"]
    today = date.today()
    ui.title("Closeout", "What the owner is owed at the end: manuals, warranties, as-builts, attic stock, "
               "training, certificates. Chasing these starts well before the last week.")
    for level, text in st.session_state.pop("_close_msgs", []):
        getattr(st, level, st.info)(text)
    items = _items(pid)

    with ui.adder("Add a closeout item", empty=not items):
        with st.form("close_add", clear_on_submit=True, border=ui.CLASSIC):
            c1, c2, c3, c4, c5 = st.columns([1.6, 2.8, 1.8, 1.4, 0.9], vertical_alignment="bottom")
            kind = c1.selectbox("Type", KINDS)
            item = c2.text_input("Closeout item", placeholder=jobtype.example("closeout_item"))
            source = c3.text_input("From (sub or vendor)", placeholder=jobtype.example("closeout_from"))
            due = c4.date_input("Due", value=None, format="MM/DD/YYYY")
            add = c5.form_submit_button("Add", type="primary", **compat.stretch())
    if add:
        if item.strip():
            _, status = _new(pid, kind, item, source, due.isoformat() if due else "")
            warn = projects.save_note(status)
            if warn:
                _say("warning", warn)
            st.rerun()
        else:
            st.warning("Name the item first.")
    if not items:
        st.info("Nothing here yet. Add items one at a time above, or start from the usual list "
                "and delete what this job doesn't have.")
        if st.button(f"Add the usual closeout list for {jobtype.words()}", key="close_seed"):
            status = "cloud"
            for kind, name in jobtype.usual("closeout", USUAL):
                _, got = _new(pid, kind, name)
                status = got if got != "cloud" else status
            warn = projects.save_note(status)
            if warn:
                _say("warning", warn)
            st.rerun()
        return

    counts = {s: sum(1 for i in items if i.get("status") == s) for s in STATUSES}
    need = len(items) - counts["Not required"]
    got = counts["Received"] + counts["Turned over"]
    late = sum(1 for i in items if i.get("status") not in DONE and _d(i.get("due")) and _d(i["due"]) < today)
    m = st.columns(5)
    m[0].metric("Outstanding", need - got)
    m[1].metric("Past due", late)
    m[2].metric("Requested", counts["Requested"])
    m[3].metric("Received", counts["Received"])
    m[4].metric("Turned over", counts["Turned over"])
    st.progress(got / need if need else 1.0,
                text=f"{got} of {need} in hand" + (f" · {counts['Turned over']} turned over to the owner" if counts["Turned over"] else ""))

    show = st.radio("Show", ["Outstanding", "Everything"], horizontal=True, key="close_show",
                    label_visibility="collapsed")
    shown = [i for i in sorted(items, key=lambda i: (KINDS.index(i.get("kind")) if i.get("kind") in KINDS else 99,
                                                     i.get("n", 0)))
             if show == "Everything" or i.get("status") not in DONE]
    rows = [{"No.": i["n"], "Type": i.get("kind", "Other"), "Item": i.get("item", ""),
             "From": i.get("source", ""), "Status": i.get("status", "Not requested"),
             "Due": _d(i.get("due")), "Notes": i.get("notes", "")} for i in shown]
    ver = st.session_state.get("_close_ver", 0)
    # The key changes with what is under the table; see README on editable tables.
    edited = st.data_editor(
        rows, key=f"close_tbl_{ver}_{show}", hide_index=True, **compat.stretch(),
        height=min(640, 74 + 35 * max(1, len(rows))), disabled=["No."],
        column_config={
            "No.": st.column_config.NumberColumn(width=50),
            "Type": st.column_config.SelectboxColumn(options=KINDS, required=True, width=170),
            "Item": st.column_config.TextColumn(width="large", required=True),
            "From": st.column_config.TextColumn(width="medium"),
            "Status": st.column_config.SelectboxColumn(options=STATUSES, required=True, width=140),
            "Due": st.column_config.DateColumn(format="MM/DD/YYYY", width=115),
            "Notes": st.column_config.TextColumn(width="large"),
        })
    by_n = {i["n"]: i for i in shown}
    tidy = lambda v, n: " ".join(str(v or "").split())[:n]
    changed, status = 0, "cloud"
    for row in edited:
        i = by_n.get(row.get("No."))
        if not i:
            continue
        d = row.get("Due")
        new = {"kind": row.get("Type") if row.get("Type") in KINDS else "Other",
               "item": tidy(row.get("Item"), 120) or i.get("item", ""),
               "source": tidy(row.get("From"), 80),
               "status": row.get("Status") if row.get("Status") in STATUSES else "Not requested",
               "due": d.isoformat()[:10] if hasattr(d, "isoformat") else tidy(d, 10),
               "notes": tidy(row.get("Notes"), 400)}
        old = {"kind": i.get("kind") if i.get("kind") in KINDS else "Other", "item": tidy(i.get("item"), 120),
               "source": tidy(i.get("source"), 80), "status": i.get("status", "Not requested"),
               "due": tidy(i.get("due"), 10), "notes": tidy(i.get("notes"), 400)}
        if new != old:
            i.update(new)
            got_ = _save(pid, i)
            status = got_ if got_ != "cloud" else status
            changed += 1
    if changed:
        warn = projects.save_note(status)
        if warn:
            _say("warning", warn)
        st.session_state._close_ver = ver + 1
        st.rerun()

    c1, c2, _ = st.columns([1.5, 2.2, 4], vertical_alignment="bottom")
    c1.download_button("Download as CSV", _csv(items), key="close_csv",
                       file_name=f"closeout_{today:%Y-%m-%d}.csv", mime="text/csv", **compat.stretch())
    with c2.popover("Delete a line", **compat.stretch()):
        pick = st.selectbox("Which one", [f"{i['n']} — {i.get('item', '')}" for i in
                                          sorted(items, key=lambda i: i.get("n", 0))], key="close_del_pick")
        if st.button("Delete it", key="close_del_go"):
            n = int(pick.split(" — ")[0])
            items[:] = [i for i in items if i.get("n") != n]
            if firebase.is_live() and not firebase.doc_delete(COL_CLOSEOUT, f"{pid}_{n}"):
                _say("warning", "That line could not be removed from the cloud and will come back next session.")
            st.session_state._close_ver = ver + 1
            st.rerun()
