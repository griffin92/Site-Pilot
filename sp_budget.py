"""Budget: what the job was bought for, line by line, against what it is
actually costing.

The estimate is a number from before the job started. This page is that
number kept alive: each line has a budget; subcontracts and purchase orders
are what has been COMMITTED against it; sub invoices and other bills are what
has actually been SPENT. The forecast for a line is what is committed plus
what is still to buy, and the difference from the budget is the over or under
-- seen while there is still time to do something about it.

Billing (sp_billing) is in sell dollars, what the owner pays. Everything here
is in cost dollars. Every figure is added up here, not by the AI.
"""
import csv
import io
from datetime import date, datetime

import streamlit as st

import sp_ui as ui

import sp_billing as billing
import sp_changes as changes
import sp_compat as compat
import sp_firebase as firebase
import sp_projects as projects
import sp_subpay as subpay
from sp_config import COL_BUDGET, COL_COSTS

KINDS = ["Committed (PO or order)", "Paid or invoiced"]
money = subpay.money
_num, _d, _tidy = subpay._num, subpay._d, subpay._tidy


def _say(level, text):
    st.session_state.setdefault("_bud_msgs", []).append((level, text))


def _warn(status):
    note = projects.save_note(status)
    if note:
        _say("warning", note)


def lines(pid):
    store = st.session_state.setdefault("_budget", {})
    if pid not in store:
        store[pid] = firebase.doc_list(COL_BUDGET, where=("project_id", "==", pid), limit=1000) \
            if firebase.is_live() else []
    return store[pid]


def costs(pid):
    store = st.session_state.setdefault("_costs", {})
    if pid not in store:
        store[pid] = firebase.doc_list(COL_COSTS, where=("project_id", "==", pid), limit=5000) \
            if firebase.is_live() else []
    return store[pid]


def _save(col, pid, rec):
    rec["updated"] = datetime.now().isoformat()
    ok = firebase.doc_set(col, f"{pid}_{rec['n']}", rec)
    return "cloud" if ok else ("lost" if firebase.is_live() else "session")


def _next(rows):
    return max([int(r.get("n") or 0) for r in rows] + [0]) + 1


def new_line(pid, code, desc, budget=0.0):
    rows = lines(pid)
    rec = {"project_id": pid, "n": _next(rows), "code": _tidy(code, 12), "desc": _tidy(desc, 100),
           "budget": _num(budget), "to_go": "", "notes": "", "created": datetime.now().isoformat()}
    rows.append(rec)
    return rec, _save(COL_BUDGET, pid, rec)


def new_cost(pid, line_n, amount, vendor="", desc="", kind=KINDS[1], day=None):
    rows = costs(pid)
    rec = {"project_id": pid, "n": _next(rows), "budget_n": int(line_n or 0), "vendor": _tidy(vendor, 80),
           "desc": _tidy(desc, 160), "amount": _num(amount), "kind": kind if kind in KINDS else KINDS[1],
           "date": (day or date.today()).isoformat(), "created": datetime.now().isoformat()}
    rows.append(rec)
    return rec, _save(COL_COSTS, pid, rec)


def label(line):
    return f"{line.get('code') or line.get('n')} — {line.get('desc', '')}".strip(" —")


# --------------------------------------------------------------- arithmetic

def figure(line, its_subs, sub_figs, its_costs):
    """One budget line, added up.

    committed  subcontracts on this line (with their approved changes) plus orders entered here
    spent      sub invoices accepted or paid, plus bills entered here
    to go      what is still to buy. Left blank, it is taken to be the rest of the
               budget: nobody has said otherwise yet. Enter 0 once a line is bought out.
    forecast   the greater of committed and spent, plus to go
    """
    budget = _num(line.get("budget"))
    committed = round(sum(sub_figs[s["n"]]["total"] for s in its_subs)
                      + sum(_num(c.get("amount")) for c in its_costs if c.get("kind") == KINDS[0]), 2)
    spent = round(sum(sub_figs[s["n"]]["accepted"] for s in its_subs)
                  + sum(_num(c.get("amount")) for c in its_costs if c.get("kind") == KINDS[1]), 2)
    # A bill with no order behind it is still money gone: it counts toward what the line will cost.
    loose = round(sum(_num(c.get("amount")) for c in its_costs if c.get("kind") == KINDS[1]), 2)
    base = max(round(committed + loose, 2), spent)
    said = line.get("to_go") not in (None, "")
    to_go = max(0.0, _num(line.get("to_go"))) if said else max(0.0, round(budget - base, 2))
    forecast = round(base + to_go, 2)
    return {"budget": budget, "committed": committed, "spent": spent, "to_go": to_go, "to_go_said": said,
            "forecast": forecast, "var": round(budget - forecast, 2)}


def figure_all(pid):
    """({line n: figure}, totals, {"subs": unassigned subcontracts, "costs": unassigned costs})."""
    the_lines = lines(pid)
    ns = {l["n"] for l in the_lines}
    sub_figs, _ = subpay.figure_all(pid)
    subs_by, costs_by = {}, {}
    for s in subpay.subs(pid):
        subs_by.setdefault(s.get("budget_n") if s.get("budget_n") in ns else 0, []).append(s)
    for c in costs(pid):
        costs_by.setdefault(c.get("budget_n") if c.get("budget_n") in ns else 0, []).append(c)
    out = {l["n"]: figure(l, subs_by.get(l["n"], []), sub_figs, costs_by.get(l["n"], [])) for l in the_lines}
    keys = ("budget", "committed", "spent", "to_go", "forecast", "var")
    totals = {k: round(sum(f[k] for f in out.values()), 2) for k in keys}
    # What has no line still costs money: it is in the totals, and said so.
    loose = figure({"budget": 0, "to_go": 0}, subs_by.get(0, []), sub_figs, costs_by.get(0, []))
    for k in ("committed", "spent", "forecast"):
        totals[k] = round(totals[k] + loose[k], 2)
    totals["var"] = round(totals["budget"] - totals["forecast"], 2)
    return out, totals, {"subs": subs_by.get(0, []), "costs": costs_by.get(0, []), "figure": loose}


def margin(proj, totals):
    """(revised contract, projected margin, margin %) or None when the contract isn't set."""
    r = changes.rollup(proj)
    if not r.get("contract"):
        return None
    left = round(r["revised"] - totals["forecast"], 2)
    return r["revised"], left, round(100.0 * left / r["revised"], 1) if r["revised"] else 0.0


def brief(proj, today):
    """(act lines, watch lines, number of budget lines) for the Today page."""
    pid = proj["id"]
    the_lines = lines(pid)
    if not the_lines:
        return [], [], 0
    figs, totals, loose = figure_all(pid)
    watch = [f"{label(l)} — forecast {money(-figs[l['n']]['var'])} over its budget"
             for l in sorted(the_lines, key=lambda l: figs[l["n"]]["var"]) if figs[l["n"]]["var"] < -0.005]
    act = []
    m = margin(proj, totals)
    if m and m[1] < 0:
        act.append(f"The job is forecast to cost {money(-m[1])} more than the contract pays")
    if loose["subs"] or loose["costs"]:
        n = len(loose["subs"]) + len(loose["costs"])
        watch.append(f"{n} subcontract{'s' if n != 1 else ''} or cost{'s' if n != 1 else ''} not put against a budget line")
    return act, watch, len(the_lines)


def _csv(pid):
    the_lines = sorted(lines(pid), key=lambda l: (str(l.get("code") or "zz"), l.get("n", 0)))
    figs, totals, _ = figure_all(pid)
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Code", "Description", "Budget", "Committed", "Spent", "Still to buy", "Forecast", "Over / under", "Notes"])
    for l in the_lines:
        f = figs[l["n"]]
        w.writerow([l.get("code"), l.get("desc"), f["budget"], f["committed"], f["spent"], f["to_go"],
                    f["forecast"], f["var"], l.get("notes")])
    w.writerow(["", "TOTAL", totals["budget"], totals["committed"], totals["spent"], totals["to_go"],
                totals["forecast"], totals["var"], ""])
    return out.getvalue().encode("utf-8-sig")


# --------------------------------------------------------------------- pages

def _budget_table(proj, today):
    pid = proj["id"]
    rows = lines(pid)
    with ui.adder("Add a budget line", empty=not rows):
        with st.form("bud_add", clear_on_submit=True, border=ui.CLASSIC):
            c1, c2, c3, c4 = st.columns([0.9, 3.2, 1.5, 0.8], vertical_alignment="bottom")
            code = c1.text_input("Code", placeholder="09")
            desc = c2.text_input("Description", placeholder="Finishes")
            amount = c3.number_input("Budget ($)", min_value=0.0, step=1000.0, format="%.2f")
            add = c4.form_submit_button("Add", type="primary", **compat.stretch())
    if add:
        if desc.strip() or code.strip():
            _, status = new_line(pid, code, desc, amount)
            _warn(status)
            st.rerun()
        else:
            st.warning("Give the line a code or a description.")
    if not rows:
        st.info("No budget yet. Add lines one at a time above, or start from a list and fill in the numbers. "
                "These are **cost** dollars: what you expect to pay, not what the owner pays you.")
        c1, c2, _ = st.columns([2.2, 2.6, 3])
        if c1.button("Start from the usual cost codes", key="bud_seed_usual", **compat.stretch()):
            status = "cloud"
            for code, name in billing.USUAL:
                if name != "Overhead and profit":
                    _, got = new_line(pid, code, name)
                    status = got if got != "cloud" else status
            _warn(status)
            st.rerun()
        sov = billing._sov(pid)
        if sov and c2.button(f"Start from the schedule of values ({len(sov)} lines)", key="bud_seed_sov",
                             **compat.stretch(),
                             help="Copies the lines and their values. Those are sell values, with your markup "
                                  "in them: lower each one to what it should cost."):
            status = "cloud"
            for r in sorted(sov, key=lambda r: r.get("n", 0)):
                _, got = new_line(pid, r.get("code", ""), r.get("desc", ""), r.get("value", 0))
                status = got if got != "cloud" else status
            _warn(status)
            _say("info", "Copied from the schedule of values. Those are sell values: lower each to its cost.")
            st.rerun()
        return

    figs, totals, loose = figure_all(pid)
    m = margin(proj, totals)
    cells = [("Budget", money(totals["budget"]), f"{len(rows)} lines", ""),
             ("Committed", money(totals["committed"]), "subcontracts and orders", ""),
             ("Spent", money(totals["spent"]), "accepted invoices and bills", ""),
             ("Forecast final cost", money(totals["forecast"]), "", "key"),
             ("Over / under budget", money(totals["var"]), "over" if totals["var"] < 0 else "under" if totals["var"] > 0 else "",
              "act" if totals["var"] < -0.005 else "")]
    if m:
        cells.append(("Projected margin", money(m[1]), f"{m[2]:g}% of {money(m[0])}", "act" if m[1] < 0 else ""))
    st.markdown(changes._stats(cells), unsafe_allow_html=True)
    if not m:
        st.caption("Enter the contract amount under Changes → Contract terms to see the projected margin.")

    order = sorted(rows, key=lambda l: (str(l.get("code") or "zz"), l.get("n", 0)))
    view = [{"No.": l["n"], "Code": l.get("code", ""), "Description": l.get("desc", ""),
             "Budget": figs[l["n"]]["budget"], "Committed": figs[l["n"]]["committed"],
             "Spent": figs[l["n"]]["spent"],
             "Still to buy": figs[l["n"]]["to_go"] if figs[l["n"]]["to_go_said"] else None,
             "Forecast": figs[l["n"]]["forecast"], "Over / under": figs[l["n"]]["var"],
             "Notes": l.get("notes", "")} for l in order]
    ver = st.session_state.get("_bud_ver", 0)
    cash = lambda w=118: st.column_config.NumberColumn(format="dollar", width=w)
    edited = st.data_editor(
        view, key=f"bud_tbl_{ver}", hide_index=True, **compat.stretch(),
        height=min(680, 74 + 35 * len(view)), disabled=["No.", "Committed", "Spent", "Forecast", "Over / under"],
        column_config={
            "No.": st.column_config.NumberColumn(width=50),
            "Code": st.column_config.TextColumn(width=70),
            "Description": st.column_config.TextColumn(width="medium", required=True),
            "Budget": st.column_config.NumberColumn(format="dollar", min_value=0.0, width=118),
            "Committed": cash(), "Spent": cash(),
            "Still to buy": st.column_config.NumberColumn(
                format="dollar", min_value=0.0, width=118,
                help="What is left to buy on this line. Leave it empty and the rest of the budget is assumed. "
                     "Enter 0 once the line is bought out, and any saving shows."),
            "Forecast": cash(),
            "Over / under": st.column_config.NumberColumn(format="dollar", width=118,
                                                           help="Budget less forecast. Negative is over."),
            "Notes": st.column_config.TextColumn(width="medium"),
        })
    by_n = {l["n"]: l for l in rows}
    changed, status = 0, "cloud"
    for row in edited:
        l = by_n.get(row.get("No."))
        if not l:
            continue
        tg = row.get("Still to buy")
        new = {"code": _tidy(row.get("Code"), 12), "desc": _tidy(row.get("Description"), 100) or l.get("desc", ""),
               "budget": _num(row.get("Budget")), "to_go": "" if tg in (None, "") or tg != tg else _num(tg),
               "notes": _tidy(row.get("Notes"), 300)}
        old = {"code": _tidy(l.get("code"), 12), "desc": _tidy(l.get("desc"), 100), "budget": _num(l.get("budget")),
               "to_go": "" if l.get("to_go") in (None, "") else _num(l.get("to_go")),
               "notes": _tidy(l.get("notes"), 300)}
        if new != old:
            l.update(new)
            got = _save(COL_BUDGET, pid, l)
            status = got if got != "cloud" else status
            changed += 1
    if changed:
        _warn(status)
        st.session_state._bud_ver = ver + 1
        st.rerun()
    over = [l for l in order if figs[l["n"]]["var"] < -0.005]
    if over:
        st.warning("**Forecast over budget:** " + "; ".join(
            f"{label(l)} by {money(-figs[l['n']]['var'])}" for l in over[:6]) + ("; and more." if len(over) > 6 else "."))
    if loose["subs"] or loose["costs"]:
        st.warning(f"{money(loose['figure']['forecast'])} is not against any budget line "
                   f"({len(loose['subs'])} subcontracts, {len(loose['costs'])} costs). It is in the totals above. "
                   f"Put each on a line under **Subcontracts and costs**.")
    c1, c2, _ = st.columns([1.5, 2.0, 4], vertical_alignment="bottom")
    c1.download_button("Download as CSV", _csv(pid), key="bud_csv",
                       file_name=f"budget_{today:%Y-%m-%d}.csv", mime="text/csv", **compat.stretch())
    with c2.popover("Delete a budget line", **compat.stretch()):
        pick = st.selectbox("Which one", [f"{l['n']} — {label(l)}" for l in order], key="bud_del_pick")
        st.caption("Subcontracts and costs on it are kept and show as not on any line.")
        if st.button("Delete it", key="bud_del_go"):
            n = int(pick.split(" — ")[0])
            rows[:] = [l for l in rows if l.get("n") != n]
            if firebase.is_live() and not firebase.doc_delete(COL_BUDGET, f"{pid}_{n}"):
                _say("warning", "That line could not be removed from the cloud and will come back next session.")
            st.rerun()


def _assign(proj, today):
    pid = proj["id"]
    rows = sorted(lines(pid), key=lambda l: (str(l.get("code") or "zz"), l.get("n", 0)))
    if not rows:
        st.info("Set up the budget lines first, under **Budget**.")
        return
    names = ["(not on a line)"] + [f"{l['n']} — {label(l)}" for l in rows]
    name_of = lambda n: next((x for x in names[1:] if int(x.split(" — ")[0]) == n), names[0])
    n_of = lambda text: int(text.split(" — ")[0]) if text and text != names[0] else 0

    st.markdown("**Subcontracts**")
    the_subs = sorted(subpay.subs(pid), key=lambda s: s.get("n", 0))
    if not the_subs:
        st.caption("None yet. They are entered under Sub Pay, and show here to be put against a budget line.")
    else:
        figs, _ = subpay.figure_all(pid)
        view = [{"No.": s["n"], "Sub": s.get("company", ""), "Subcontract and changes": figs[s["n"]]["total"],
                 "Invoices accepted": figs[s["n"]]["accepted"], "Budget line": name_of(s.get("budget_n") or 0)}
                for s in the_subs]
        ver = st.session_state.get("_bud_sub_ver", 0)
        edited = st.data_editor(
            view, key=f"bud_subs_{ver}", hide_index=True, **compat.stretch(),
            height=74 + 35 * len(view), disabled=["No.", "Sub", "Subcontract and changes", "Invoices accepted"],
            column_config={
                "No.": st.column_config.NumberColumn(width=50),
                "Subcontract and changes": st.column_config.NumberColumn(format="dollar", width=170),
                "Invoices accepted": st.column_config.NumberColumn(format="dollar", width=150),
                "Budget line": st.column_config.SelectboxColumn(options=names, required=True, width="large"),
            })
        by_n = {s["n"]: s for s in the_subs}
        changed, status = 0, "cloud"
        for row in edited:
            s = by_n.get(row.get("No."))
            if s and n_of(row.get("Budget line")) != int(s.get("budget_n") or 0):
                s["budget_n"] = n_of(row.get("Budget line"))
                got = subpay.save(subpay.COL_SUBS, pid, s)
                status = got if got != "cloud" else status
                changed += 1
        if changed:
            _warn(status)
            st.session_state._bud_sub_ver = ver + 1
            st.rerun()

    st.markdown("**Other costs** — material orders, rentals, permits, your own labor: anything not on a subcontract")
    the_costs = costs(pid)
    with ui.adder("Enter a cost", empty=not the_costs):
        with st.form("cost_add", clear_on_submit=True, border=ui.CLASSIC):
            c1, c2, c3, c4, c5, c6, c7 = st.columns([2.2, 1.6, 2.2, 1.6, 1.2, 1.2, 0.8], vertical_alignment="bottom")
            line = c1.selectbox("Budget line", names[1:])
            vendor = c2.text_input("Vendor", placeholder="ABC Supply")
            desc = c3.text_input("For", placeholder="Framing lumber, first drop")
            kind = c4.selectbox("Kind", KINDS, index=1,
                                help="Committed: ordered, not yet billed. Paid or invoiced: a bill you have. "
                                     "When the bill for an order arrives, change the order's line to Paid or "
                                     "invoiced rather than entering it twice.")
            amount = c5.number_input("Amount ($)", min_value=0.0, step=100.0, format="%.2f")
            day = c6.date_input("Dated", value=today, format="MM/DD/YYYY")
            add = c7.form_submit_button("Add", type="primary", **compat.stretch())
    if add:
        if amount > 0:
            _, status = new_cost(pid, n_of(line), amount, vendor, desc, kind, day)
            _warn(status)
            st.rerun()
        else:
            st.warning("Enter the amount.")
    if the_costs:
        shown = sorted(the_costs, key=lambda c: (c.get("date", ""), c.get("n", 0)), reverse=True)
        view = [{"No.": c["n"], "Dated": _d(c.get("date")), "Vendor": c.get("vendor", ""), "For": c.get("desc", ""),
                 "Kind": c.get("kind", KINDS[1]), "Amount": _num(c.get("amount")),
                 "Budget line": name_of(c.get("budget_n") or 0)} for c in shown]
        ver = st.session_state.get("_cost_ver", 0)
        edited = st.data_editor(
            view, key=f"cost_tbl_{ver}", hide_index=True, **compat.stretch(),
            height=min(520, 74 + 35 * len(view)), disabled=["No."],
            column_config={
                "No.": st.column_config.NumberColumn(width=50),
                "Dated": st.column_config.DateColumn(format="MM/DD/YYYY", width=110),
                "Vendor": st.column_config.TextColumn(width="medium"),
                "For": st.column_config.TextColumn(width="large"),
                "Kind": st.column_config.SelectboxColumn(options=KINDS, required=True, width=190),
                "Amount": st.column_config.NumberColumn(format="dollar", min_value=0.0, width=120),
                "Budget line": st.column_config.SelectboxColumn(options=names, required=True, width="large"),
            })
        by_c = {c["n"]: c for c in the_costs}
        iso = lambda d: d.isoformat()[:10] if hasattr(d, "isoformat") else _tidy(d, 10)
        changed, status = 0, "cloud"
        for row in edited:
            c = by_c.get(row.get("No."))
            if not c:
                continue
            new = {"date": iso(row.get("Dated")) or c.get("date", ""), "vendor": _tidy(row.get("Vendor"), 80),
                   "desc": _tidy(row.get("For"), 160), "kind": row.get("Kind") if row.get("Kind") in KINDS else KINDS[1],
                   "amount": _num(row.get("Amount")), "budget_n": n_of(row.get("Budget line"))}
            old = {"date": _tidy(c.get("date"), 10), "vendor": _tidy(c.get("vendor"), 80), "desc": _tidy(c.get("desc"), 160),
                   "kind": c.get("kind", KINDS[1]), "amount": _num(c.get("amount")), "budget_n": int(c.get("budget_n") or 0)}
            if new != old:
                c.update(new)
                got = _save(COL_COSTS, pid, c)
                status = got if got != "cloud" else status
                changed += 1
        if changed:
            _warn(status)
            st.session_state._cost_ver = ver + 1
            st.rerun()
        with st.popover("Delete a cost"):
            pick = st.selectbox("Which one", [f"{c['n']} — {c.get('vendor', '')} {money(c.get('amount'))}" for c in
                                              sorted(the_costs, key=lambda c: c.get("n", 0))], key="cost_del_pick")
            if st.button("Delete it", key="cost_del_go"):
                n = int(pick.split(" — ")[0])
                the_costs[:] = [c for c in the_costs if c.get("n") != n]
                if firebase.is_live() and not firebase.doc_delete(COL_COSTS, f"{pid}_{n}"):
                    _say("warning", "That cost could not be removed from the cloud and will come back next session.")
                st.rerun()


def render(proj):
    today = date.today()
    ui.title("Budget", "Each line's budget against what is committed and what has been spent, with a forecast "
                       "of where it will finish. In cost dollars: what you pay, not what the owner pays you. "
                       "Subcontracts come across from Sub Pay. The totals are added up here, not by the AI.")
    for level, text in st.session_state.pop("_bud_msgs", []):
        getattr(st, level, st.info)(text)
    view = st.radio("View", ["Budget", "Subcontracts and costs"], horizontal=True, key="bud_view",
                    label_visibility="collapsed")
    if view == "Budget":
        _budget_table(proj, today)
    else:
        _assign(proj, today)
