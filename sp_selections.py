"""Selections and allowances: what the homeowner still has to choose, by when,
and what each choice does to the money.

On a house, the schedule is driven by decisions as much as by trades. The
plumber can't rough in until the tub and valves are picked; cabinets are ten
weeks out from the day the order is signed. And most of those choices carry an
ALLOWANCE in the contract: a number the price assumed. Pick over it and the
difference is the owner's to pay; pick under and it is a credit. Lose track of
either and it surfaces at the final bill, as an argument.

One line per choice. Nothing here is AI.

  decide by   the date the answer is needed to hold the schedule
  allowance   what the contract carries for it (blank when it isn't an allowance item)
  actual      what the choice really costs, once known
  over/under  actual less allowance: worked out, never typed

The Today page and the look-ahead read the same lines this page shows.
"""
import csv
import io
from datetime import date, datetime

import streamlit as st

import sp_ui as ui

import sp_compat as compat
import sp_firebase as firebase
import sp_projects as projects
from sp_config import COL_SELECTIONS

STATUSES = ["Needed", "Options sent", "Selected", "Ordered", "On site", "Not required"]
OPEN = ("Needed", "Options sent")                 # still waiting on a decision
SOON = 10                                         # days: a decision this close is worth a nudge

# The usual choices on an addition or remodel, roughly in the order they are needed.
USUAL = [("Exterior", "Windows and exterior doors: style, color, hardware"),
         ("Exterior", "Roofing: material and color"), ("Exterior", "Siding and trim: material and color"),
         ("Plumbing", "Tub, shower pan and valves (needed before rough-in)"),
         ("Plumbing", "Sinks, faucets, toilets"), ("Electrical", "Lighting layout: recessed, fans, pendants"),
         ("Electrical", "Light fixtures"), ("Kitchen", "Cabinets: line, door style, finish"),
         ("Kitchen", "Appliances (sizes needed before cabinets are ordered)"),
         ("Kitchen", "Countertops"), ("Kitchen", "Backsplash tile"), ("Bath", "Vanities and tops"),
         ("Bath", "Tile: floors and showers"), ("Bath", "Shower glass, mirrors, accessories"),
         ("Interior", "Flooring"), ("Interior", "Interior doors and hardware"),
         ("Interior", "Trim profiles: base, casing, crown"), ("Interior", "Paint colors and sheens"),
         ("Interior", "Fireplace / mantel"), ("Interior", "Stair parts and railing")]
AREAS = ["Exterior", "Kitchen", "Bath", "Plumbing", "Electrical", "Interior", "Site", "Other"]


def money(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return ""
    return f"-${abs(v):,.0f}" if v < 0 else f"${v:,.0f}"


def _num(v):
    try:
        return round(float(v), 2) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _d(value):
    try:
        return date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def _items(pid):
    store = st.session_state.setdefault("_selections", {})
    if pid not in store:
        store[pid] = firebase.doc_list(COL_SELECTIONS, where=("project_id", "==", pid), limit=1000) \
            if firebase.is_live() else []
    return store[pid]


def _save(pid, item):
    item["updated"] = datetime.now().isoformat()
    ok = firebase.doc_set(COL_SELECTIONS, f"{pid}_{item['n']}", item)
    return "cloud" if ok else ("lost" if firebase.is_live() else "session")


def _say(level, text):
    st.session_state.setdefault("_sel_msgs", []).append((level, text))


def _new(pid, area, item, need="", allowance=None):
    items = _items(pid)
    rec = {"project_id": pid, "n": max([int(i.get("n") or 0) for i in items] + [0]) + 1,
           "area": area if area in AREAS else "Other", "item": str(item).strip()[:140],
           "status": "Needed", "need": need or "", "choice": "", "allowance": _num(allowance),
           "actual": None, "notes": "", "created": datetime.now().isoformat()}
    items.append(rec)
    return rec, _save(pid, rec)


def delta(i):
    """Actual less allowance, or None when either isn't known."""
    a, c = _num(i.get("allowance")), _num(i.get("actual"))
    return None if a is None or c is None else round(c - a, 2)


def standing(i, today):
    """(plain words, tone): where one selection stands. tone is 'act', 'watch', 'ok' or ''."""
    status, need = i.get("status", "Needed"), _d(i.get("need"))
    if status == "Not required":
        return "", ""
    if status in OPEN:
        lead = "Options are with the owner" if status == "Options sent" else "Not chosen"
        if not need:
            return f"{lead}; no date set for when it's needed", ""
        days = (need - today).days
        if days < 0:
            return f"{lead} — was needed {need:%b} {need.day} ({-days} day{'s' if days != -1 else ''} ago)", "act"
        if days <= SOON:
            return f"{lead} — needed by {need:%a %b} {need.day}", "watch"
        return f"{lead}; needed by {need:%b} {need.day}", ""
    over = delta(i)
    tail = ""
    if over:
        tail = f" · {money(abs(over))} {'over' if over > 0 else 'under'} the allowance"
    if status == "Selected":
        return "Chosen, not ordered yet" + tail, "watch" if need and need <= today else ""
    return ("Ordered" if status == "Ordered" else "On site") + tail, "ok"


def totals(pid):
    """Where the allowances stand: {"allowance", "actual", "over", "open_n", "open_allowance"}."""
    items = [i for i in _items(pid) if i.get("status") != "Not required"]
    known = [i for i in items if delta(i) is not None]
    return {"allowance": sum(_num(i.get("allowance")) or 0 for i in items),
            "actual": sum(_num(i.get("actual")) or 0 for i in known),
            "against": sum(_num(i.get("allowance")) or 0 for i in known),
            "over": sum(delta(i) for i in known),
            "open_n": sum(1 for i in items if i.get("status") in OPEN),
            "priced_n": len(known), "n": len(items)}


def brief(pid, today):
    """(lines needing action, lines to watch, how many still open, total) for the Today page."""
    act, watch, items = [], [], _items(pid)
    for i in sorted(items, key=lambda i: (_d(i.get("need")) or date.max, i.get("n", 0))):
        said, tone = standing(i, today)
        if tone == "act":
            act.append(f"{i.get('item')} — {said[0].lower() + said[1:]}")
        elif tone == "watch":
            watch.append(f"{i.get('item')} — {said[0].lower() + said[1:]}")
    t = totals(pid)
    if t["over"] > 0:
        watch.append(f"Selections made so far are {money(t['over'])} over their allowances.")
    return act, watch, sum(1 for i in items if i.get("status") in OPEN), len(items)


def due_within(pid, today, end):
    """Selections still open that are needed on or before `end` (for the look-ahead)."""
    return [i for i in _items(pid) if i.get("status") in OPEN and _d(i.get("need")) and _d(i["need"]) <= end]


def _csv(items, today):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["No.", "Area", "Selection", "Status", "Decide by", "Choice", "Allowance", "Actual", "Over / under", "Notes"])
    for i in sorted(items, key=lambda i: i.get("n", 0)):
        w.writerow([i.get("n"), i.get("area"), i.get("item"), i.get("status"), i.get("need"), i.get("choice"),
                    i.get("allowance") if i.get("allowance") is not None else "",
                    i.get("actual") if i.get("actual") is not None else "",
                    delta(i) if delta(i) is not None else "", i.get("notes")])
    return out.getvalue().encode("utf-8-sig")


def render(proj):
    pid = proj["id"]
    today = date.today()
    ui.title("Selections", "What the owner still has to choose, the date each answer is needed to hold the schedule, "
               "and how each choice lands against its allowance.")
    for level, text in st.session_state.pop("_sel_msgs", []):
        getattr(st, level, st.info)(text)
    items = _items(pid)

    with ui.adder("Add a selection", empty=not items):
        with st.form("sel_add", clear_on_submit=True, border=ui.CLASSIC):
            c1, c2, c3, c4, c5 = st.columns([1.3, 3.0, 1.4, 1.3, 0.9], vertical_alignment="bottom")
            area = c1.selectbox("Area", AREAS)
            item = c2.text_input("Selection", placeholder="Primary bath floor tile")
            need = c3.date_input("Decide by", value=None, format="MM/DD/YYYY",
                                 help="The date the answer is needed: the order date for long-lead items, "
                                      "or the rough-in it holds.")
            allow = c4.number_input("Allowance ($)", value=None, min_value=0.0, step=100.0, format="%.2f",
                                    help="What the contract carries for it. Leave blank if it isn't an allowance item.")
            add = c5.form_submit_button("Add", type="primary", **compat.stretch())
    if add:
        if item.strip():
            _, status = _new(pid, area, item, need.isoformat() if need else "", allow)
            warn = projects.save_note(status)
            if warn:
                _say("warning", warn)
            st.rerun()
        else:
            st.warning("Name the selection first.")
    if not items:
        st.info("Nothing here yet. Add selections one at a time above, or start from the usual list "
                "and delete what this job doesn't have. Then give each one a **Decide by** date.")
        if st.button("Add the usual selections for a house addition or remodel", key="sel_seed"):
            status = "cloud"
            for area_, name in USUAL:
                _, got = _new(pid, area_, name)
                status = got if got != "cloud" else status
            warn = projects.save_note(status)
            if warn:
                _say("warning", warn)
            st.rerun()
        return

    t = totals(pid)
    late = sum(1 for i in items if standing(i, today)[1] == "act")
    m = st.columns(5)
    m[0].metric("Waiting on a choice", t["open_n"])
    m[1].metric("Past the date needed", late)
    m[2].metric("Allowances in the contract", money(t["allowance"]) or "$0")
    m[3].metric("Chosen so far", money(t["actual"]) or "$0",
                help=f"Actual cost of the {t['priced_n']} selections that have both an allowance and an actual.")
    m[4].metric("Over / under so far", ("+" if t["over"] > 0 else "") + (money(t["over"]) or "$0"),
                help="Actual less allowance, for the selections priced so far. Over is the owner's to pay; "
                     "under is a credit. Settle each one as a change order rather than at the final bill.")
    if t["over"] and t["priced_n"]:
        st.caption(f"{t['priced_n']} of {t['n']} selections are priced. Against {money(t['against'])} of allowance "
                   f"they come to {money(t['actual'])}: **{money(abs(t['over']))} {'over' if t['over'] > 0 else 'under'}**.")

    show = st.radio("Show", ["Waiting on a choice", "Everything"], horizontal=True, key="sel_show",
                    label_visibility="collapsed")
    shown = [i for i in sorted(items, key=lambda i: (_d(i.get("need")) or date.max, i.get("n", 0)))
             if show == "Everything" or i.get("status") in OPEN]
    mark = {"act": "🔴 ", "watch": "🟠 ", "ok": "🟢 ", "": ""}
    rows = []
    for i in shown:
        said, tone = standing(i, today)
        rows.append({"No.": i["n"], "Area": i.get("area", "Other"), "Selection": i.get("item", ""),
                     "Standing": mark[tone] + said, "Status": i.get("status", "Needed"),
                     "Decide by": _d(i.get("need")), "Choice": i.get("choice", ""),
                     "Allowance": _num(i.get("allowance")), "Actual": _num(i.get("actual")),
                     "Over / under": delta(i), "Notes": i.get("notes", "")})
    ver = st.session_state.get("_sel_ver", 0)
    # The key changes with what is under the table; see README on editable tables.
    edited = st.data_editor(
        rows, key=f"sel_tbl_{ver}_{show}", hide_index=True, **compat.stretch(),
        height=min(680, 74 + 35 * max(1, len(rows))), disabled=["No.", "Standing", "Over / under"],
        column_config={
            "No.": st.column_config.NumberColumn(width=50),
            "Area": st.column_config.SelectboxColumn(options=AREAS, required=True, width=110),
            "Selection": st.column_config.TextColumn(width="large", required=True),
            "Standing": st.column_config.TextColumn(width=300, help="Worked out from the rest of the line."),
            "Status": st.column_config.SelectboxColumn(options=STATUSES, required=True, width=125),
            "Decide by": st.column_config.DateColumn(format="MM/DD/YYYY", width=110),
            "Choice": st.column_config.TextColumn(width="medium", help="What was picked: maker, model, color."),
            "Allowance": st.column_config.NumberColumn(format="dollar", min_value=0, step=0.01, width=105),
            "Actual": st.column_config.NumberColumn(format="dollar", min_value=0, step=0.01, width=105),
            "Over / under": st.column_config.NumberColumn(format="dollar", width=110,
                                                          help="Actual less allowance. Worked out."),
            "Notes": st.column_config.TextColumn(width="large"),
        })
    by_n = {i["n"]: i for i in shown}
    tidy = lambda v, n: " ".join(str(v or "").split())[:n]
    changed, status = 0, "cloud"
    for row in edited:
        i = by_n.get(row.get("No."))
        if not i:
            continue
        d = row.get("Decide by")
        new = {"area": row.get("Area") if row.get("Area") in AREAS else "Other",
               "item": tidy(row.get("Selection"), 140) or i.get("item", ""),
               "status": row.get("Status") if row.get("Status") in STATUSES else "Needed",
               "need": d.isoformat()[:10] if hasattr(d, "isoformat") else tidy(d, 10),
               "choice": tidy(row.get("Choice"), 160),
               "allowance": _num(row.get("Allowance")), "actual": _num(row.get("Actual")),
               "notes": tidy(row.get("Notes"), 400)}
        old = {"area": i.get("area") if i.get("area") in AREAS else "Other", "item": tidy(i.get("item"), 140),
               "status": i.get("status", "Needed"), "need": tidy(i.get("need"), 10),
               "choice": tidy(i.get("choice"), 160), "allowance": _num(i.get("allowance")),
               "actual": _num(i.get("actual")), "notes": tidy(i.get("notes"), 400)}
        if new != old:
            i.update(new)
            got_ = _save(pid, i)
            status = got_ if got_ != "cloud" else status
            changed += 1
    if changed:
        warn = projects.save_note(status)
        if warn:
            _say("warning", warn)
        st.session_state._sel_ver = ver + 1
        st.rerun()

    c1, _ = st.columns([1.5, 6], vertical_alignment="bottom")
    c1.download_button("Download as CSV", _csv(items, today), key="sel_csv",
                       file_name=f"selections_{today:%Y-%m-%d}.csv", mime="text/csv", **compat.stretch())
