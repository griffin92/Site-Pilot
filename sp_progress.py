"""Progress: what has been marked off on the drawings, added up.

The marking happens in the Plan Room (the Track tool): a marker on a
receptacle goes yellow when it is roughed in, blue when it is inspected,
green when it is trimmed out. This module only counts. It reads the markers
that are saved with each sheet and answers three questions: how far along is
each kind of thing, sheet by sheet; what moved on a given day; and how to
say that in a daily report.

Nothing here is estimated. A percentage is markers at the last stage over
markers placed -- so it is only as complete as the marking is, and says so.
"""
from datetime import date

import streamlit as st

import sp_compat as compat
import sp_daily as daily
import sp_viewer as viewer
from sp_config import TRACK_LAYERS


def tracked(pid, sig, drawing_index):
    """[(page, sheet label, marker)] for every marker in the project."""
    out = []
    for page, state in viewer._markups(pid, sig).items():
        if not isinstance(page, int):
            continue
        label = str(drawing_index.get(str(page), f"Page {page}"))
        for t in state.get("track") or []:
            out.append((page, label, t))
    return out


def totals(rows):
    """{layer id: {"total", "by_stage": [n at stage 0, 1, 2, ...]}}"""
    out = {L["id"]: {"total": 0, "by_stage": [0] * (len(L["stages"]) + 1)} for L in TRACK_LAYERS}
    for _, _, t in rows:
        o = out.get(t["l"])
        if o and 0 <= t["s"] < len(o["by_stage"]):
            o["total"] += 1
            o["by_stage"][t["s"]] += 1
    return out


def day_lines(rows, day_iso):
    """What was marked on one day, as sentences for a daily report.

    A marker tapped through two stages in a day is reported at each stage --
    both things happened.
    """
    lines = []
    for L in TRACK_LAYERS:
        for k, stage in enumerate(L["stages"], 1):
            by_sheet = {}
            for _, label, t in rows:
                if t["l"] == L["id"] and (t.get("ts") or {}).get(str(k)) == day_iso:
                    num = label.split(" - ")[0]
                    by_sheet[num] = by_sheet.get(num, 0) + 1
            n = sum(by_sheet.values())
            if n:
                unit = L["unit"] + ("s" if n != 1 else "")
                where = ", ".join(f"{s} ({c})" for s, c in sorted(by_sheet.items()))
                lines.append(f"{L['name'].split(' (')[0]}: {n} {unit} {stage['name'].lower()} — {where}.")
    return lines


def brief_lines(rows):
    """One line per layer in use, for the Today page."""
    out = []
    tot = totals(rows)
    for L in TRACK_LAYERS:
        t = tot[L["id"]]
        if not t["total"]:
            continue
        done = t["by_stage"][-1]
        mid = " · ".join(f"{t['by_stage'][k]} {s['name'].lower()}"
                         for k, s in enumerate(L["stages"][:-1], 1) if t["by_stage"][k])
        out.append(f"{L['name'].split(' (')[0]} — {done} of {t['total']} "
                   f"{L['stages'][-1]['name'].lower()} ({round(100 * done / t['total'])}%)"
                   + (f" · {mid}" if mid else "")
                   + (f" · {t['by_stage'][0]} not started" if t["by_stage"][0] else ""))
    return out


def render(proj, drawing_index):
    pid, sig = proj["id"], proj.get("pdf_sig", "")
    st.markdown('<div class="section-title">Progress</div>', unsafe_allow_html=True)
    st.caption("What has been marked off on the drawings, added up. Mark items in the Plan "
               "Room with the **Track** tool: place markers (or box one symbol and let it find "
               "the look-alikes), then tap each one as it is roughed in, inspected and finished.")
    msg = st.session_state.pop("_prog_msg", None)
    if msg:
        getattr(st, msg[0], st.info)(msg[1])
    rows = tracked(pid, sig, drawing_index)
    if not rows:
        st.info("Nothing is being tracked yet. Open a power or plumbing plan in the Plan Room, "
                "choose Track in the toolbar, and place the first markers.")
        return

    tot = totals(rows)
    for L in TRACK_LAYERS:
        t = tot[L["id"]]
        if not t["total"]:
            continue
        with st.container(border=True):
            done = t["by_stage"][-1]
            st.markdown(f"**{L['name']}** · {t['total']} tracked · "
                        f"{round(100 * done / t['total'])}% {L['stages'][-1]['name'].lower()}")
            cols = st.columns(len(L["stages"]) + 1)
            cols[0].metric("Not started", t["by_stage"][0])
            for k, s in enumerate(L["stages"], 1):
                # reached this stage or gone past it
                reached = sum(t["by_stage"][k:])
                cols[k].metric(s["name"], t["by_stage"][k],
                               help=f"{reached} of {t['total']} have reached this stage or beyond.")
            st.progress(done / t["total"])
            sheets = {}
            for _, label, m in rows:
                if m["l"] == L["id"]:
                    sheets.setdefault(label, [0] * (len(L["stages"]) + 1))[m["s"]] += 1
            table = [dict({"Sheet": label, "Not started": c[0]},
                          **{s["name"]: c[k] for k, s in enumerate(L["stages"], 1)},
                          **{"Total": sum(c)})
                     for label, c in sorted(sheets.items())]
            st.dataframe(table, hide_index=True, **compat.stretch(),
                         height=min(320, 40 + 35 * len(table)))

    st.markdown('<div class="module-tag">By day</div>', unsafe_allow_html=True)
    c1, c2 = st.columns([1.2, 4], vertical_alignment="bottom")
    day = c1.date_input("Day", value=date.today(), format="MM/DD/YYYY", key="prog_day")
    lines = day_lines(rows, day.isoformat())
    if not lines:
        st.caption(f"Nothing was marked on {day:%A, %B} {day.day}.")
        return
    for line in lines:
        st.markdown(f"- {line}")
    if c2.button("Add these lines to that day's daily report", key="prog_to_daily",
                 help="They go into Work performed as a draft. Nothing is saved until you "
                      "read the report and save it."):
        n = daily.add_to_work(pid, day.isoformat(), lines)
        st.session_state["_prog_msg"] = (
            ("success", f"Added {n} line{'s' if n != 1 else ''} to the {day:%b} {day.day} report "
                        f"as a draft. Open the Daily Report tab, check it, and save.")
            if n else ("info", "Those lines are already in that day's report."))
        st.rerun()
    st.caption("A count is only what has been marked. If the marking is behind, so is this.")
