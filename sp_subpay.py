"""Sub pay: what each subcontractor has billed, what is being held, what has
been paid, and whether a lien waiver came with it.

Billing (sp_billing) is the money coming in from the owner. This is the money
going out. One line per subcontract; one line per invoice against it. The page
adds up billed, retainage held, paid and left to bill, and says which invoices
have been approved or paid with no waiver on file -- the one that comes back
as a lien on the owner's property. Every figure is added up here, not by AI.
"""
import csv
import io
from datetime import date, datetime

import streamlit as st

import sp_ui as ui

import sp_changes as changes
import sp_compat as compat
import sp_directory as directory
import sp_firebase as firebase
import sp_projects as projects
from sp_config import COL_SUBBILLS, COL_SUBS

KINDS = ["Progress", "Final", "Retainage release"]
WAIVERS = ["Not received", "Conditional", "Unconditional", "Not required"]
STATUSES = ["Received", "Approved", "Paid", "Rejected"]
OWED = ("Approved", "Paid")              # the invoice counts: it has been accepted


def money(v):
    try:
        v = round(float(v), 2)
    except (TypeError, ValueError):
        return ""
    return f"-${abs(v):,.2f}" if v < 0 else f"${v:,.2f}"


def _num(v, default=0.0):
    try:
        return round(float(v), 2) if v not in (None, "") else default
    except (TypeError, ValueError):
        return default


def _d(value):
    try:
        return date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def _tidy(v, n):
    return " ".join(str(v or "").split())[:n]


def _say(level, text):
    st.session_state.setdefault("_sub_msgs", []).append((level, text))


def _warn(status):
    note = projects.save_note(status)
    if note:
        _say("warning", note)


# ------------------------------------------------------------------ storage

def subs(pid):
    store = st.session_state.setdefault("_subs", {})
    if pid not in store:
        store[pid] = firebase.doc_list(COL_SUBS, where=("project_id", "==", pid), limit=500) \
            if firebase.is_live() else []
    return store[pid]


def bills(pid):
    store = st.session_state.setdefault("_subbills", {})
    if pid not in store:
        store[pid] = firebase.doc_list(COL_SUBBILLS, where=("project_id", "==", pid), limit=3000) \
            if firebase.is_live() else []
    return store[pid]


def save(col, pid, rec):
    rec["updated"] = datetime.now().isoformat()
    ok = firebase.doc_set(col, f"{pid}_{rec['n']}", rec)
    return "cloud" if ok else ("lost" if firebase.is_live() else "session")


def _next(rows):
    return max([int(r.get("n") or 0) for r in rows] + [0]) + 1


def new_sub(pid, company, trade="", contract=0.0, retain_pct=10.0):
    rows = subs(pid)
    rec = {"project_id": pid, "n": _next(rows), "company": _tidy(company, 80), "trade": _tidy(trade, 60),
           "contract": _num(contract), "changes": 0.0, "retain_pct": _num(retain_pct), "budget_n": 0,
           "notes": "", "created": datetime.now().isoformat()}
    rows.append(rec)
    return rec, save(COL_SUBS, pid, rec)


def new_bill(pid, sub_n, amount, invoice="", day=None, kind="Progress", waiver="Not received"):
    rows = bills(pid)
    rec = {"project_id": pid, "n": _next(rows), "sub_n": int(sub_n), "invoice": _tidy(invoice, 40),
           "date": (day or date.today()).isoformat(), "kind": kind if kind in KINDS else "Progress",
           "amount": _num(amount), "waiver": waiver if waiver in WAIVERS else "Not received",
           "status": "Received", "paid_on": "", "notes": "", "created": datetime.now().isoformat()}
    rows.append(rec)
    return rec, save(COL_SUBBILLS, pid, rec)


# --------------------------------------------------------------- arithmetic

def held_on(bill, sub):
    """Retainage held back from one invoice. A release holds nothing: it pays out what was held."""
    if bill.get("kind") == "Retainage release" or bill.get("status") == "Rejected":
        return 0.0
    return round(_num(bill.get("amount")) * _num((sub or {}).get("retain_pct")) / 100.0, 2)


def net_of(bill, sub):
    """What one invoice asks to be paid now."""
    if bill.get("status") == "Rejected":
        return 0.0
    return round(_num(bill.get("amount")) - held_on(bill, sub), 2)


def figure(sub, its_bills):
    """One subcontract, added up."""
    total = round(_num(sub.get("contract")) + _num(sub.get("changes")), 2)
    live = [b for b in its_bills if b.get("status") != "Rejected"]
    work = [b for b in live if b.get("kind") != "Retainage release"]
    released = round(sum(_num(b.get("amount")) for b in live if b.get("kind") == "Retainage release"), 2)
    billed = round(sum(_num(b.get("amount")) for b in work), 2)
    held = round(sum(held_on(b, sub) for b in work) - released, 2)
    paid = round(sum(net_of(b, sub) for b in live if b.get("status") == "Paid"), 2)
    approved = round(sum(net_of(b, sub) for b in live if b.get("status") == "Approved"), 2)
    return {"total": total, "billed": billed, "held": held, "released": released, "paid": paid,
            "approved_unpaid": approved, "left": round(total - billed, 2),
            "pct": round(100.0 * billed / total, 1) if total else 0.0,
            "accepted": round(sum(_num(b.get("amount")) for b in work if b.get("status") in OWED), 2),
            "over": billed - total > 0.005, "over_released": held < -0.005}


def figure_all(pid):
    """{sub n: figure} and the totals row."""
    by_sub = {}
    for b in bills(pid):
        by_sub.setdefault(b.get("sub_n"), []).append(b)
    out = {s["n"]: figure(s, by_sub.get(s["n"], [])) for s in subs(pid)}
    keys = ("total", "billed", "held", "paid", "approved_unpaid", "left")
    return out, {k: round(sum(f[k] for f in out.values()), 2) for k in keys}


def standing(bill, sub, today):
    """(text, tone) for one invoice."""
    status, waiver = bill.get("status", "Received"), bill.get("waiver", "Not received")
    if status == "Rejected":
        return "Rejected", ""
    if waiver == "Not received" and status == "Paid":
        return "Paid with no waiver on file", "act"
    if waiver == "Not received" and status == "Approved":
        return "Get the waiver before paying", "watch"
    if status == "Paid":
        return "Paid" + (", unconditional waiver still owed" if waiver == "Conditional" else ""), \
            "watch" if waiver == "Conditional" else ""
    if status == "Approved":
        return "Approved, not paid", ""
    d = _d(bill.get("date"))
    age = (today - d).days if d else 0
    return ("Waiting on you" + (f", {age} days" if age > 1 else ""), "watch" if age >= 10 else "")


def missing_waivers(pid):
    """[(sub, bill)] accepted or paid with no waiver."""
    by_n = {s["n"]: s for s in subs(pid)}
    return [(by_n.get(b.get("sub_n")) or {}, b) for b in bills(pid)
            if b.get("status") in OWED and b.get("waiver", "Not received") == "Not received"]


def brief(pid, today):
    """(act lines, watch lines, number of subcontracts) for the Today page."""
    act, watch = [], []
    by_n = {s["n"]: s for s in subs(pid)}
    for b in sorted(bills(pid), key=lambda b: b.get("n", 0)):
        s = by_n.get(b.get("sub_n")) or {}
        text, tone = standing(b, s, today)
        line = f"{s.get('company', 'Sub')} invoice {b.get('invoice') or '#' + str(b.get('n'))} " \
               f"({money(b.get('amount'))}) — {text.lower()}"
        if tone == "act":
            act.append(line)
        elif tone == "watch":
            watch.append(line)
    figs, _ = figure_all(pid)
    for s in subs(pid):
        f = figs[s["n"]]
        if f["over"]:
            act.append(f"{s.get('company')} has billed {money(f['billed'])} against a subcontract of {money(f['total'])}")
    return act, watch, len(by_n)


def owner_app_note(pid):
    """A line for the owner's pay application: waivers that should be in hand before it goes out."""
    missing = missing_waivers(pid)
    if not missing:
        return ""
    names = sorted({s.get("company") or "a sub" for s, _ in missing})
    return (f"{len(missing)} sub invoice{'s' if len(missing) != 1 else ''} accepted or paid with no lien waiver "
            f"on file ({', '.join(names[:5])}{' and others' if len(names) > 5 else ''}). Most owners want the "
            f"waivers with the application. See Sub Pay.")


def _csv(pid, today):
    by_n = {s["n"]: s for s in subs(pid)}
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["No.", "Sub", "Invoice", "Date", "Type", "Amount", "Retainage held", "Net due", "Waiver",
                "Status", "Paid on", "Standing", "Notes"])
    for b in sorted(bills(pid), key=lambda b: b.get("n", 0)):
        s = by_n.get(b.get("sub_n")) or {}
        w.writerow([b.get("n"), s.get("company", ""), b.get("invoice"), b.get("date"), b.get("kind"),
                    b.get("amount"), held_on(b, s), net_of(b, s), b.get("waiver"), b.get("status"),
                    b.get("paid_on"), standing(b, s, today)[0], b.get("notes")])
    return out.getvalue().encode("utf-8-sig")


# --------------------------------------------------------------------- pages

def _companies(pid):
    out = []
    for c in directory._contacts(pid):
        if c.get("company") and c["company"] not in out:
            out.append(c["company"])
    return out


def _trade_of(pid, company):
    for c in directory._contacts(pid):
        if c.get("company") == company:
            return c.get("trade", "")
    return ""


def _subcontracts(proj, today):
    pid = proj["id"]
    rows = subs(pid)
    figs, totals = figure_all(pid)
    known = [c for c in _companies(pid) if c not in {s.get("company") for s in rows}]
    with ui.adder("Add a subcontract", empty=not rows):
        with st.form("sub_add", clear_on_submit=True, border=ui.CLASSIC):
            c1, c2, c3, c4, c5 = st.columns([2.2, 2.0, 1.4, 1.0, 0.8], vertical_alignment="bottom")
            pick = c1.selectbox("From the Directory", ["—"] + known)
            typed = c2.text_input("Or type the company", placeholder="Bay Electric")
            amount = c3.number_input("Subcontract ($)", min_value=0.0, step=1000.0, format="%.2f")
            pct = c4.number_input("Retainage %", min_value=0.0, max_value=100.0, value=10.0, step=1.0)
            add = c5.form_submit_button("Add", type="primary", **compat.stretch())
    if add:
        company = typed.strip() or (pick if pick != "—" else "")
        if company:
            _, status = new_sub(pid, company, _trade_of(pid, company), amount, pct)
            _warn(status)
            st.rerun()
        else:
            st.warning("Pick the company or type its name.")
    if not rows:
        st.info("No subcontracts yet. Add each sub with the amount of their subcontract and the retainage "
                "you hold; their invoices go under **Invoices and waivers**.")
        return
    view = [{"No.": s["n"], "Sub": s.get("company", ""), "Trade": s.get("trade", ""),
             "Subcontract": _num(s.get("contract")), "Approved changes": _num(s.get("changes")),
             "Retainage %": _num(s.get("retain_pct")), "Billed": figs[s["n"]]["billed"],
             "% billed": figs[s["n"]]["pct"], "Held": figs[s["n"]]["held"], "Paid": figs[s["n"]]["paid"],
             "Left to bill": figs[s["n"]]["left"], "Notes": s.get("notes", "")}
            for s in sorted(rows, key=lambda s: s.get("n", 0))]
    ver = st.session_state.get("_sub_ver", 0)
    cash = lambda: st.column_config.NumberColumn(format="dollar", width=120)
    edited = st.data_editor(
        view, key=f"sub_tbl_{ver}", hide_index=True, **compat.stretch(),
        height=min(560, 74 + 35 * len(view)), disabled=["No.", "Billed", "% billed", "Held", "Paid", "Left to bill"],
        column_config={
            "No.": st.column_config.NumberColumn(width=50),
            "Sub": st.column_config.TextColumn(width="medium", required=True),
            "Trade": st.column_config.TextColumn(width="small"),
            "Subcontract": st.column_config.NumberColumn(format="dollar", min_value=0.0, width=125),
            "Approved changes": st.column_config.NumberColumn(format="dollar", width=125),
            "Retainage %": st.column_config.NumberColumn(min_value=0.0, max_value=100.0, format="%.1f", width=95),
            "Billed": cash(), "% billed": st.column_config.NumberColumn(format="%.1f%%", width=80),
            "Held": cash(), "Paid": cash(), "Left to bill": cash(),
            "Notes": st.column_config.TextColumn(width="medium"),
        })
    by_n = {s["n"]: s for s in rows}
    changed, status = 0, "cloud"
    for row in edited:
        s = by_n.get(row.get("No."))
        if not s:
            continue
        new = {"company": _tidy(row.get("Sub"), 80) or s.get("company", ""), "trade": _tidy(row.get("Trade"), 60),
               "contract": _num(row.get("Subcontract")), "changes": _num(row.get("Approved changes")),
               "retain_pct": min(100.0, max(0.0, _num(row.get("Retainage %")))), "notes": _tidy(row.get("Notes"), 300)}
        old = {"company": _tidy(s.get("company"), 80), "trade": _tidy(s.get("trade"), 60),
               "contract": _num(s.get("contract")), "changes": _num(s.get("changes")),
               "retain_pct": _num(s.get("retain_pct")), "notes": _tidy(s.get("notes"), 300)}
        if new != old:
            s.update(new)
            got = save(COL_SUBS, pid, s)
            status = got if got != "cloud" else status
            changed += 1
    if changed:
        _warn(status)
        st.session_state._sub_ver = ver + 1
        st.rerun()
    for s in rows:
        f = figs[s["n"]]
        if f["over"]:
            st.warning(f"**{s.get('company')}** has billed {money(f['billed'])} against {money(f['total'])}. "
                       f"Either a change is missing from **Approved changes** or an invoice is too high.")
        if f["over_released"]:
            st.warning(f"**{s.get('company')}**: more retainage has been released than was held.")
    with st.popover("Delete a subcontract"):
        pick = st.selectbox("Which one", [f"{s['n']} — {s.get('company', '')}" for s in
                                          sorted(rows, key=lambda s: s.get("n", 0))], key="sub_del_pick")
        n = int(pick.split(" — ")[0])
        has = sum(1 for b in bills(pid) if b.get("sub_n") == n)
        if has:
            st.caption(f"It has {has} invoice{'s' if has != 1 else ''} against it. Delete those first.")
        elif st.button("Delete it", key="sub_del_go"):
            rows[:] = [s for s in rows if s.get("n") != n]
            if firebase.is_live() and not firebase.doc_delete(COL_SUBS, f"{pid}_{n}"):
                _say("warning", "That line could not be removed from the cloud and will come back next session.")
            st.rerun()


def _invoices(proj, today):
    pid = proj["id"]
    the_subs, rows = sorted(subs(pid), key=lambda s: s.get("n", 0)), bills(pid)
    if not the_subs:
        st.info("Add the subcontract first, under **Subcontracts**. Invoices are entered against it.")
        return
    by_n = {s["n"]: s for s in the_subs}
    label = lambda s: f"{s['n']} — {s.get('company', '')}"
    with ui.adder("Enter an invoice", empty=not rows):
        with st.form("bill_add", clear_on_submit=True, border=ui.CLASSIC):
            c1, c2, c3, c4, c5, c6, c7 = st.columns([2.0, 1.1, 1.2, 1.3, 1.3, 1.4, 0.8], vertical_alignment="bottom")
            who = c1.selectbox("Sub", [label(s) for s in the_subs])
            inv = c2.text_input("Invoice no.")
            day = c3.date_input("Dated", value=today, format="MM/DD/YYYY")
            kind = c4.selectbox("Type", KINDS)
            amount = c5.number_input("Amount ($)", min_value=0.0, step=500.0, format="%.2f",
                                     help="The gross amount billed, before retainage. For a retainage release, "
                                          "the amount being released.")
            waiver = c6.selectbox("Lien waiver", WAIVERS)
            add = c7.form_submit_button("Add", type="primary", **compat.stretch())
    if add:
        if amount > 0:
            _, status = new_bill(pid, int(who.split(" — ")[0]), amount, inv, day, kind, waiver)
            _warn(status)
            st.rerun()
        else:
            st.warning("Enter the amount of the invoice.")
    if not rows:
        st.info("No invoices yet. Enter each one as it comes in, with the waiver that came with it.")
        return
    shown = sorted(rows, key=lambda b: (b.get("date", ""), b.get("n", 0)), reverse=True)
    view = [{"No.": b["n"], "Sub": (by_n.get(b.get("sub_n")) or {}).get("company", "?"),
             "Invoice": b.get("invoice", ""), "Dated": _d(b.get("date")), "Type": b.get("kind", "Progress"),
             "Amount": _num(b.get("amount")), "Held": held_on(b, by_n.get(b.get("sub_n"))),
             "Net due": net_of(b, by_n.get(b.get("sub_n"))), "Waiver": b.get("waiver", "Not received"),
             "Status": b.get("status", "Received"), "Paid on": _d(b.get("paid_on")),
             "Standing": standing(b, by_n.get(b.get("sub_n")), today)[0], "Notes": b.get("notes", "")}
            for b in shown]
    ver = st.session_state.get("_bill_ver", 0)
    edited = st.data_editor(
        view, key=f"bill_tbl_{ver}", hide_index=True, **compat.stretch(),
        height=min(600, 74 + 35 * len(view)), disabled=["No.", "Sub", "Held", "Net due", "Standing"],
        column_config={
            "No.": st.column_config.NumberColumn(width=50),
            "Sub": st.column_config.TextColumn(width=150),
            "Invoice": st.column_config.TextColumn(width=80),
            "Dated": st.column_config.DateColumn(format="MM/DD/YYYY", width=110),
            "Type": st.column_config.SelectboxColumn(options=KINDS, required=True, width=135),
            "Amount": st.column_config.NumberColumn(format="dollar", min_value=0.0, width=115),
            "Held": st.column_config.NumberColumn(format="dollar", width=100),
            "Net due": st.column_config.NumberColumn(format="dollar", width=115),
            "Waiver": st.column_config.SelectboxColumn(options=WAIVERS, required=True, width=130),
            "Status": st.column_config.SelectboxColumn(options=STATUSES, required=True, width=105),
            "Paid on": st.column_config.DateColumn(format="MM/DD/YYYY", width=110),
            "Standing": st.column_config.TextColumn(width=200),
            "Notes": st.column_config.TextColumn(width="medium"),
        })
    by_b = {b["n"]: b for b in rows}
    iso = lambda d: d.isoformat()[:10] if hasattr(d, "isoformat") else _tidy(d, 10)
    changed, status = 0, "cloud"
    for row in edited:
        b = by_b.get(row.get("No."))
        if not b:
            continue
        new = {"invoice": _tidy(row.get("Invoice"), 40), "date": iso(row.get("Dated")) or b.get("date", ""),
               "kind": row.get("Type") if row.get("Type") in KINDS else "Progress",
               "amount": _num(row.get("Amount")),
               "waiver": row.get("Waiver") if row.get("Waiver") in WAIVERS else "Not received",
               "status": row.get("Status") if row.get("Status") in STATUSES else "Received",
               "paid_on": iso(row.get("Paid on")), "notes": _tidy(row.get("Notes"), 300)}
        old = {"invoice": _tidy(b.get("invoice"), 40), "date": _tidy(b.get("date"), 10),
               "kind": b.get("kind", "Progress"), "amount": _num(b.get("amount")),
               "waiver": b.get("waiver", "Not received"), "status": b.get("status", "Received"),
               "paid_on": _tidy(b.get("paid_on"), 10), "notes": _tidy(b.get("notes"), 300)}
        if new != old:
            if new["status"] == "Paid" and not new["paid_on"]:
                new["paid_on"] = today.isoformat()             # marked paid today unless they say otherwise
            if new["status"] != "Paid" and old["status"] == "Paid" and new["paid_on"] == old["paid_on"]:
                new["paid_on"] = ""
            b.update(new)
            got = save(COL_SUBBILLS, pid, b)
            status = got if got != "cloud" else status
            changed += 1
    if changed:
        _warn(status)
        st.session_state._bill_ver = ver + 1
        st.rerun()
    c1, c2, _ = st.columns([1.5, 2.0, 4], vertical_alignment="bottom")
    c1.download_button("Download as CSV", _csv(pid, today), key="bill_csv",
                       file_name=f"sub_invoices_{today:%Y-%m-%d}.csv", mime="text/csv", **compat.stretch())
    with c2.popover("Delete an invoice", **compat.stretch()):
        pick = st.selectbox("Which one", [f"{b['n']} — {(by_n.get(b.get('sub_n')) or {}).get('company', '?')} "
                                          f"{b.get('invoice', '')} {money(b.get('amount'))}" for b in
                                          sorted(rows, key=lambda b: b.get("n", 0))], key="bill_del_pick")
        if st.button("Delete it", key="bill_del_go"):
            n = int(pick.split(" — ")[0])
            rows[:] = [b for b in rows if b.get("n") != n]
            if firebase.is_live() and not firebase.doc_delete(COL_SUBBILLS, f"{pid}_{n}"):
                _say("warning", "That invoice could not be removed from the cloud and will come back next session.")
            st.rerun()


def render(proj):
    pid = proj["id"]
    today = date.today()
    ui.title("Sub Pay", "What each sub has billed, what you are holding, what has been paid, and whether a lien "
                        "waiver came with it. Enter the subcontract once, then each invoice as it arrives. "
                        "The totals are added up here, not by the AI.")
    for level, text in st.session_state.pop("_sub_msgs", []):
        getattr(st, level, st.info)(text)
    if subs(pid):
        _, t = figure_all(pid)
        missing = len(missing_waivers(pid))
        st.markdown(changes._stats([
            ("Subcontracts", money(t["total"]), f"{len(subs(pid))} subs", ""),
            ("Billed to date", money(t["billed"]), f"{money(t['left'])} left to bill", ""),
            ("Retainage held", money(t["held"]), "", ""),
            ("Paid", money(t["paid"]), "", ""),
            ("Approved, not paid", money(t["approved_unpaid"]), "", "key" if t["approved_unpaid"] else ""),
            ("Waivers missing", str(missing), "accepted or paid without one", "act" if missing else ""),
        ]), unsafe_allow_html=True)
    view = st.radio("View", ["Subcontracts", "Invoices and waivers"], horizontal=True, key="sub_view",
                    label_visibility="collapsed")
    if view == "Subcontracts":
        _subcontracts(proj, today)
    else:
        _invoices(proj, today)
