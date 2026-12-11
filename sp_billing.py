"""Billing: the schedule of values and the monthly application for payment.

Every job is paid the same way. The contract sum is broken into lines (the
SCHEDULE OF VALUES); each month the contractor says how far along each line
is, and the application adds that up: what has been earned, what is held back
as retainage, what was certified before, and so what is due now.

HOW IT IS KEPT
  A line of the schedule of values   code, description, scheduled value.
  An approved change order           is a line too, added by itself from the
                                     change log, the way a continuation sheet
                                     lists them under the original lines.
  An application                     holds, for every line, the percent
                                     complete TO DATE and the value of
                                     materials presently stored. To date, not
                                     "this period": this period is always
                                     worked out as the difference from the
                                     application before, so the applications
                                     can never disagree with each other.

  A submitted application is frozen: it keeps its own copy of the lines and
  values as they stood, so editing the schedule of values later cannot change
  what was billed.

ALL OF THE ARITHMETIC IS HERE, IN PYTHON, and `figure()` is the whole of it:

  1  Original contract sum
  2  Net change by change orders
  3  Contract sum to date                 1 + 2
  4  Total completed and stored to date
  5  Retainage                            percent x 4
  6  Total earned less retainage          4 - 5
  7  Less previous certificates           line 6 of the application before
  8  Current payment due                  6 - 7
  9  Balance to finish, with retainage    3 - 6

The printed application is laid out like the standard forms so an owner or
architect can read it, but it is not one of them: where the contract calls for
a particular form, use this for the numbers and that for the signature.
"""
import csv
import io
from datetime import date, datetime

import streamlit as st

import sp_changes as changes
import sp_compat as compat
import sp_firebase as firebase
import sp_projects as projects
import sp_rfi as pdfkit
from sp_config import COL_PAYAPPS, COL_SOV

STATUSES = ["Draft", "Submitted", "Paid"]
USUAL = [("01", "General conditions"), ("02", "Demolition / existing conditions"), ("03", "Concrete"),
         ("04", "Masonry"), ("05", "Metals"), ("06", "Carpentry and millwork"),
         ("07", "Roofing, insulation and waterproofing"), ("08", "Doors, frames, hardware and glazing"),
         ("09", "Finishes"), ("10", "Specialties"), ("11", "Equipment"), ("21", "Fire protection"),
         ("22", "Plumbing"), ("23", "HVAC"), ("26", "Electrical"), ("27", "Low voltage and fire alarm"),
         ("31", "Sitework"), ("", "Overhead and profit")]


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


def _say(level, text):
    st.session_state.setdefault("_bill_msgs", []).append((level, text))


# ------------------------------------------------------------------ storage

def _sov(pid):
    store = st.session_state.setdefault("_sov", {})
    if pid not in store:
        store[pid] = firebase.doc_list(COL_SOV, where=("project_id", "==", pid), limit=1000) \
            if firebase.is_live() else []
    return store[pid]


def _apps(pid):
    store = st.session_state.setdefault("_payapps", {})
    if pid not in store:
        store[pid] = firebase.doc_list(COL_PAYAPPS, where=("project_id", "==", pid), limit=500) \
            if firebase.is_live() else []
    return sorted(store[pid], key=lambda a: a.get("n", 0))


def _save(col, pid, rec):
    rec["updated"] = datetime.now().isoformat()
    ok = firebase.doc_set(col, f"{pid}_{rec['n']}", rec)
    return "cloud" if ok else ("lost" if firebase.is_live() else "session")


# --------------------------------------------------------------- arithmetic

def lines(proj, sov=None, approved=None):
    """The lines an application is made on today: the schedule of values, then
    one line per approved change order. [{"key", "code", "desc", "value"}]"""
    pid = proj["id"]
    sov = _sov(pid) if sov is None else sov
    if approved is None:
        approved = [c for c in changes._items(pid) if c.get("status") == "Approved"]
    out = [{"key": f"s{r['n']}", "code": str(r.get("code") or ""), "desc": str(r.get("desc") or ""),
            "value": _num(r.get("value"))} for r in sorted(sov, key=lambda r: r.get("n", 0))]
    out += [{"key": f"c{c['n']}", "code": f"CO {c['n']}", "desc": str(c.get("title") or "Change order"),
             "value": _num(c.get("price"))} for c in sorted(approved, key=lambda c: c.get("n", 0))]
    return out


def app_lines(app, live):
    """The lines THIS application is on: its own frozen copy once submitted, else today's."""
    frozen = app.get("frozen")
    if app.get("status") in ("Submitted", "Paid") and isinstance(frozen, dict) and frozen:
        order = app.get("order") or list(frozen)
        return [{"key": k, "code": frozen[k].get("code", ""), "desc": frozen[k].get("desc", ""),
                 "value": _num(frozen[k].get("value"))} for k in order if k in frozen]
    return live


def figure(app, prev, the_lines, contract):
    """One application, added up.

    app, prev   the application and the one before it (or None)
    the_lines   the lines this application is on (app_lines)
    contract    the original contract sum
    -> {"rows": [...], "t": totals by column, 1..9 as "l1".."l9", "retain_pct"}
    """
    pct, stored = app.get("pct") or {}, app.get("stored") or {}
    ppct = (prev or {}).get("pct") or {}
    pvals = {ln["key"]: ln["value"] for ln in (prev or {}).get("_lines", [])}
    rows = []
    for ln in the_lines:
        k, value = ln["key"], ln["value"]
        to_date = round(value * min(max(_num(pct.get(k)), 0.0), 100.0) / 100.0, 2)
        # What was billed before is what the application before said, on the value it had then.
        before = round(pvals.get(k, value) * min(max(_num(ppct.get(k)), 0.0), 100.0) / 100.0, 2) if prev else 0.0
        st_ = max(_num(stored.get(k)), 0.0)
        total = round(to_date + st_, 2)
        rows.append({**ln, "pct": _num(pct.get(k)), "previous": before, "this": round(to_date - before, 2),
                     "stored": st_, "total": total,
                     "share": round(100 * total / value, 1) if value else 0.0,
                     "balance": round(value - total, 2)})
    retain_pct = min(max(_num(app.get("retain_pct"), 0.0), 0.0), 100.0)
    col = lambda f: round(sum(r[f] for r in rows), 2)
    t = {f: col(f) for f in ("value", "previous", "this", "stored", "total", "balance")}
    original = _num(contract)
    co = round(sum(r["value"] for r in rows if r["key"].startswith("c")), 2)
    l3 = round(original + co, 2)
    l4 = t["total"]
    l5 = round(l4 * retain_pct / 100.0, 2)
    l6 = round(l4 - l5, 2)
    l7 = _num((prev or {}).get("_l6"))
    return {"rows": rows, "t": t, "retain_pct": retain_pct,
            "l1": original, "l2": co, "l3": l3, "l4": l4, "l5": l5, "l6": l6, "l7": l7,
            "l8": round(l6 - l7, 2), "l9": round(l3 - l6, 2),
            "sov_gap": round(t["value"] - l3, 2)}     # 0 when the lines add up to the contract


def figure_all(proj, apps=None, live=None):
    """Every application in order, each worked out against the one before. {n: figure}"""
    apps = _apps(proj["id"]) if apps is None else sorted(apps, key=lambda a: a.get("n", 0))
    live = lines(proj) if live is None else live
    contract = _num(proj.get("contract_amount"))
    out, prev = {}, None
    for a in apps:
        mine = app_lines(a, live)
        fig = figure(a, prev, mine, contract)
        out[a["n"]] = fig
        prev = {**a, "_lines": mine, "_l6": fig["l6"]}
    return out


def brief(proj, today):
    """For the Today page: (lines to watch). A draft whose period has closed is worth a nudge."""
    watch = []
    for a in _apps(proj["id"]):
        through = _d(a.get("period_to"))
        if a.get("status", "Draft") == "Draft" and through and through < today:
            watch.append(f"Application {a['n']} (through {through:%b} {through.day}) is still a draft")
    return watch


# ------------------------------------------------------------------ on paper

def app_pdf(proj, app, fig, company=""):
    """The application: a summary page, then the continuation sheet."""
    C = pdfkit._clean
    through = _d(app.get("period_to"))
    pdf = pdfkit._RFIDoc(company, 0, title=f"APPLICATION FOR PAYMENT {app['n']}",
                         tag=f"Through {through:%b} {through.day}, {through.year}" if through else "")
    pdf.add_page()
    pdfkit._field_grid(pdf, [
        ("Project", f"{proj.get('name', '')}{'  |  #' + proj['number'] if proj.get('number') else ''}"),
        ("Owner", proj.get("client", "")),
        ("From (contractor)", company),
        ("Period to", f"{through:%B} {through.day}, {through.year}" if through else ""),
    ])
    pdf.ln(4)
    for label, value, bold in (
            ("1.  Original contract sum", fig["l1"], False),
            ("2.  Net change by change orders", fig["l2"], False),
            ("3.  Contract sum to date (1 + 2)", fig["l3"], True),
            ("4.  Total completed and stored to date", fig["l4"], False),
            (f"5.  Retainage ({fig['retain_pct']:g}% of line 4)", fig["l5"], False),
            ("6.  Total earned less retainage (4 - 5)", fig["l6"], False),
            ("7.  Less previous certificates for payment", fig["l7"], False),
            ("8.  CURRENT PAYMENT DUE (6 - 7)", fig["l8"], True),
            ("9.  Balance to finish, including retainage (3 - 6)", fig["l9"], False)):
        pdf.set_x(14)
        pdf.set_font("helvetica", "B" if bold else "", 10 if bold else 9.5)
        pdf.set_text_color(*pdfkit.INK)
        pdf.cell(140, 7, C(label), border="B")
        pdf.cell(48, 7, C(money(value)), border="B", align="R")
        pdf.ln(7)
    pdf.ln(4)
    pdf.set_font("helvetica", "", 8.5)
    pdf.set_x(14)
    pdf.multi_cell(188, 4.2, C(
        "The contractor certifies that, to the best of its knowledge, the work covered by this application has "
        "been completed in accordance with the contract documents, that all amounts previously paid have been "
        "applied to the work, and that the current payment shown is now due."))
    changes._sign(pdf, "Contractor                                              Date",
                  "Owner / architect                                   Date")
    pdf.ln(5)
    pdf.set_font("helvetica", "I", 7.5)
    pdf.set_text_color(*pdfkit.STEEL)
    pdf.set_x(14)
    pdf.multi_cell(188, 3.6, C("Laid out like the standard application and continuation sheet so it reads the "
                               "same way, but it is not one of those forms. Where the contract calls for a "
                               "particular form, carry these figures onto it."))

    # ---- the continuation sheet
    pdf.add_page()
    heads = ["Item", "Description of work", "Scheduled value", "Previous", "This period", "Stored", "Total to date", "%", "Balance"]
    widths = [14, 50, 23, 21, 21, 17, 23, 9, 22]
    aligns = ["L", "L", "R", "R", "R", "R", "R", "R", "R"]

    def head():
        pdf.set_font("helvetica", "B", 6.5)
        pdf.set_text_color(*pdfkit.STEEL)
        pdf.set_x(10)
        for h, w, a in zip(heads, widths, aligns):
            pdf.cell(w, 6, C(h).upper(), border="B", align=a)
        pdf.ln(6)
        pdf.set_font("helvetica", "", 7.5)
        pdf.set_text_color(*pdfkit.INK)

    head()
    m = lambda v: f"{v:,.2f}"
    for r in fig["rows"]:
        if pdf.get_y() > 262:
            pdf.add_page()
            head()
        pdf.set_x(10)
        cells = [r["code"], r["desc"][:36], m(r["value"]), m(r["previous"]), m(r["this"]), m(r["stored"]),
                 m(r["total"]), f"{r['share']:g}", m(r["balance"])]
        for v, w, a in zip(cells, widths, aligns):
            pdf.cell(w, 5.6, C(str(v)), border="B", align=a)
        pdf.ln(5.6)
    t = fig["t"]
    pdf.set_font("helvetica", "B", 7.5)
    pdf.set_x(10)
    share = round(100 * t["total"] / t["value"], 1) if t["value"] else 0
    for v, w, a in zip(["", "TOTAL", m(t["value"]), m(t["previous"]), m(t["this"]), m(t["stored"]), m(t["total"]),
                        f"{share:g}", m(t["balance"])], widths, aligns):
        pdf.cell(w, 6.4, C(v), align=a)
    return bytes(pdf.output())


def _csv(fig):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Item", "Description", "Scheduled value", "Previous applications", "This period", "Materials stored",
                "Total completed and stored", "%", "Balance to finish"])
    for r in fig["rows"]:
        w.writerow([r["code"], r["desc"], r["value"], r["previous"], r["this"], r["stored"], r["total"], r["share"], r["balance"]])
    t = fig["t"]
    w.writerow(["", "TOTAL", t["value"], t["previous"], t["this"], t["stored"], t["total"], "", t["balance"]])
    w.writerow([])
    for label, key in (("1 Original contract sum", "l1"), ("2 Net change by change orders", "l2"),
                       ("3 Contract sum to date", "l3"), ("4 Total completed and stored", "l4"),
                       ("5 Retainage", "l5"), ("6 Total earned less retainage", "l6"),
                       ("7 Less previous certificates", "l7"), ("8 Current payment due", "l8"),
                       ("9 Balance to finish including retainage", "l9")):
        w.writerow([label, fig[key]])
    return out.getvalue().encode("utf-8-sig")


# ------------------------------------------------------------------ screens

def _sov_editor(proj, locked):
    pid = proj["id"]
    sov = sorted(_sov(pid), key=lambda r: r.get("n", 0))
    contract = _num(proj.get("contract_amount"))
    total = round(sum(_num(r.get("value")) for r in sov), 2)
    if not sov:
        st.info("**No schedule of values yet.** Break the contract sum into the lines you will bill against: "
                "type them below, or start from the usual divisions and put a value on each.")
        if st.button("Start from the usual divisions", key="sov_seed"):
            status = "cloud"
            for n, (code, desc) in enumerate(USUAL, 1):
                rec = {"project_id": pid, "n": n, "code": code, "desc": desc, "value": 0.0}
                _sov(pid).append(rec)
                got = _save(COL_SOV, pid, rec)
                status = got if got != "cloud" else status
            warn = projects.save_note(status)
            if warn:
                _say("warning", warn)
            st.rerun()
    ver = st.session_state.get("_sov_ver", 0)
    rows = [{"n": r["n"], "Code": r.get("code", ""), "Description": r.get("desc", ""), "Scheduled value": _num(r.get("value"))}
            for r in sov]
    edited = st.data_editor(
        rows, key=f"sov_tbl_{ver}", hide_index=True, num_rows="dynamic", **compat.stretch(),
        height=min(600, 110 + 35 * max(2, len(rows))), column_order=["Code", "Description", "Scheduled value"],
        column_config={"Code": st.column_config.TextColumn(width=90, help="Cost code or division. Optional."),
                       "Description": st.column_config.TextColumn(width="large", required=True),
                       "Scheduled value": st.column_config.NumberColumn(format="dollar", min_value=0, step=0.01, width=150)})
    tidy = lambda v, n: " ".join(str(v or "").split())[:n]
    want = [{"n": r.get("n"), "code": tidy(r.get("Code"), 20), "desc": tidy(r.get("Description"), 120),
             "value": _num(r.get("Scheduled value"))} for r in edited if tidy(r.get("Description"), 120)]
    have = [{"n": r["n"], "code": tidy(r.get("code"), 20), "desc": tidy(r.get("desc"), 120), "value": _num(r.get("value"))}
            for r in sov]
    typed = round(sum(r["value"] for r in want), 2)
    gap = round(typed - contract, 2)
    c1, c2 = st.columns([1.2, 5], vertical_alignment="center")
    if want != have:
        if c1.button("Save the schedule of values", key="sov_save", type="primary", **compat.stretch()):
            status, keep, nxt = "cloud", set(), max([r["n"] for r in sov] + [0])
            for r in want:
                if not r["n"]:
                    nxt += 1
                    r["n"] = nxt
                keep.add(r["n"])
                rec = next((x for x in _sov(pid) if x["n"] == r["n"]), None)
                if rec is None:
                    rec = {"project_id": pid, "n": r["n"]}
                    _sov(pid).append(rec)
                rec.update(code=r["code"], desc=r["desc"], value=r["value"])
                got = _save(COL_SOV, pid, rec)
                status = got if got != "cloud" else status
            for r in [x for x in _sov(pid) if x["n"] not in keep]:
                if firebase.is_live():
                    firebase.doc_delete(COL_SOV, f"{pid}_{r['n']}")
                _sov(pid).remove(r)
            warn = projects.save_note(status)
            _say("warning" if warn else "success", warn or "Schedule of values saved.")
            st.session_state._sov_ver = ver + 1
            st.rerun()
        c2.caption("**Unsaved changes.**")
    if not contract:
        st.caption(f"Lines add up to **{money(typed)}**. Set the original contract amount under **Change log** "
                   f"so this can be checked against it.")
    elif abs(gap) >= 0.005:
        st.warning(f"The lines add up to **{money(typed)}**, which is {money(abs(gap))} "
                   f"{'more' if gap > 0 else 'less'} than the original contract sum of {money(contract)}. "
                   f"An application on these lines will not add up to the contract.")
    else:
        st.caption(f"The lines add up to the original contract sum, **{money(contract)}**. ✔")
    if locked:
        st.caption("Applications already submitted keep the lines and values they were submitted on. "
                   "Changes here apply to the open draft and to applications after it.")


def _application(proj, app, fig, latest):
    pid = proj["id"]
    locked = app.get("status", "Draft") != "Draft"
    through = _d(app.get("period_to"))
    st.markdown(f"**Application {app['n']}**"
                + (f", for work through {through:%B} {through.day}, {through.year}" if through else "")
                + f" · {app.get('status', 'Draft')}")

    cells = [("Contract sum to date", fig["l3"]), ("Completed and stored", fig["l4"]),
             (f"Retainage ({fig['retain_pct']:g}%)", fig["l5"]), ("Previously certified", fig["l7"]),
             ("Current payment due", fig["l8"])]
    st.markdown(changes._stats([(label, money(v), "", "") for label, v in cells]), unsafe_allow_html=True)
    if not locked:
        try:
            import sp_subpay                     # it reads nothing from here
            owed = sp_subpay.owner_app_note(pid)
        except Exception:
            owed = ""
        if owed:
            st.warning(owed)
    if abs(fig["sov_gap"]) >= 0.005:
        st.warning(f"The lines on this application add up to {money(fig['t']['value'])}, but the contract sum to date "
                   f"is {money(fig['l3'])}. Fix the schedule of values before this goes out.")

    rows = [{"key": r["key"], "Item": r["code"], "Description": r["desc"], "Scheduled value": r["value"],
             "Previous": r["previous"], "% complete to date": r["pct"], "This period": r["this"],
             "Stored materials": r["stored"], "Total to date": r["total"], "Balance": r["balance"]} for r in fig["rows"]]
    ver = st.session_state.get("_app_ver", 0)
    edited = st.data_editor(
        rows, key=f"app_tbl_{app['n']}_{ver}", hide_index=True, **compat.stretch(),
        height=min(640, 74 + 35 * max(1, len(rows))),
        column_order=["Item", "Description", "Scheduled value", "Previous", "% complete to date", "This period",
                      "Stored materials", "Total to date", "Balance"],
        disabled=True if locked else ["Item", "Description", "Scheduled value", "Previous", "This period",
                                      "Total to date", "Balance"],
        column_config={
            "Item": st.column_config.TextColumn(width=70),
            "Description": st.column_config.TextColumn(width="large"),
            "Scheduled value": st.column_config.NumberColumn(format="dollar", width=125),
            "Previous": st.column_config.NumberColumn(format="dollar", width=115,
                                                      help="Work billed on the applications before this one."),
            "% complete to date": st.column_config.NumberColumn(
                min_value=0, max_value=100, step=0.01, format="%.1f%%", width=120,
                help="How far along this line is in all, not just this month. This period is worked out from it."),
            "This period": st.column_config.NumberColumn(format="dollar", width=115, help="Worked out."),
            "Stored materials": st.column_config.NumberColumn(
                format="dollar", min_value=0, step=0.01, width=120,
                help="Materials on site or stored for this line that are not yet built in, and so not in the percent."),
            "Total to date": st.column_config.NumberColumn(format="dollar", width=125, help="Worked out."),
            "Balance": st.column_config.NumberColumn(format="dollar", width=115, help="Worked out."),
        })
    if not locked:
        pct = {r["key"]: _num(r.get("% complete to date")) for r in edited}
        stored = {r["key"]: _num(r.get("Stored materials")) for r in edited}
        was_p = {r["key"]: r["pct"] for r in fig["rows"]}
        was_s = {r["key"]: r["stored"] for r in fig["rows"]}
        if pct != was_p or stored != was_s:
            app["pct"] = {**(app.get("pct") or {}), **pct}
            app["stored"] = {**(app.get("stored") or {}), **stored}
            warn = projects.save_note(_save(COL_PAYAPPS, pid, app))
            if warn:
                _say("warning", warn)
            st.session_state._app_ver = ver + 1
            st.rerun()
    back = [r for r in fig["rows"] if r["this"] < -0.005]
    if back:
        st.warning("Billed LESS to date than the application before on: "
                   + ", ".join(f"{r['desc'] or r['code']} ({money(r['this'])})" for r in back[:6])
                   + ". That is a credit back to the owner; make sure it is meant.")

    c = st.columns([1.5, 1.5, 1.5, 1.4, 2.4], vertical_alignment="bottom")
    name = f"PayApp_{app['n']}_{proj.get('name', 'project').replace(' ', '_')[:30]}"
    c[0].download_button("Application (PDF)", app_pdf(proj, app, fig, projects.company(proj)),
                         f"{name}.pdf", "application/pdf", key=f"app_pdf_{app['n']}", **compat.stretch())
    c[1].download_button("Continuation sheet (CSV)", _csv(fig), f"{name}.csv", "text/csv",
                         key=f"app_csv_{app['n']}", **compat.stretch())
    status = app.get("status", "Draft")
    if status == "Draft":
        if c[2].button("Mark as submitted", key=f"app_send_{app['n']}", type="primary", **compat.stretch(),
                       help="Freezes this application: its lines, values and percentages can no longer change, "
                            "and the next application starts from it."):
            the = fig["rows"]
            app.update(status="Submitted", submitted=date.today().isoformat(), order=[r["key"] for r in the],
                       frozen={r["key"]: {"code": r["code"], "desc": r["desc"], "value": r["value"]} for r in the})
            warn = projects.save_note(_save(COL_PAYAPPS, pid, app))
            _say("warning" if warn else "success", warn or f"Application {app['n']} marked as submitted and frozen.")
            st.rerun()
    else:
        if status == "Submitted" and c[2].button("Mark as paid", key=f"app_paid_{app['n']}", **compat.stretch()):
            app.update(status="Paid", paid=date.today().isoformat())
            warn = projects.save_note(_save(COL_PAYAPPS, pid, app))
            _say("warning" if warn else "success", warn or f"Application {app['n']} marked as paid.")
            st.rerun()
        if latest and c[3].button("Reopen", key=f"app_open_{app['n']}", **compat.stretch(),
                                  help="Back to a draft, to correct it. Only the latest application can be reopened."):
            # Saving merges, so the frozen copy can't be taken away; the status is
            # what says whether it is used, and `order` is rewritten at the next submit.
            app.update(status="Draft")
            warn = projects.save_note(_save(COL_PAYAPPS, pid, app))
            _say("warning" if warn else "info", warn or f"Application {app['n']} is a draft again.")
            st.rerun()
    if status == "Draft" and latest:
        ask = f"_app_del_{app['n']}"
        if not st.session_state.get(ask):
            if c[3].button("Delete draft", key=f"app_del_{app['n']}", **compat.stretch()):
                st.session_state[ask] = True
                st.rerun()
        else:
            st.warning(f"Delete application {app['n']}? Its percentages are lost. This can't be undone.")
            y, n_, _ = st.columns([1.2, 1, 4])
            if n_.button("Keep it", key=f"app_del_no_{app['n']}", **compat.stretch()):
                st.session_state.pop(ask, None)
                st.rerun()
            if y.button("Yes, delete it", key=f"app_del_yes_{app['n']}", type="primary", **compat.stretch()):
                st.session_state.pop(ask, None)
                if firebase.is_live():
                    firebase.doc_delete(COL_PAYAPPS, f"{pid}_{app['n']}")
                store = st.session_state.get("_payapps", {}).get(pid, [])
                store[:] = [a for a in store if a.get("n") != app["n"]]
                st.session_state.pop("bill_app", None)
                _say("info", f"Application {app['n']} deleted.")
                st.rerun()


def render(proj):
    """The Billing view of the Changes tab."""
    pid = proj["id"]
    today = date.today()
    for level, text in st.session_state.pop("_bill_msgs", []):
        getattr(st, level, st.info)(text)
    st.caption("The schedule of values and the monthly application for payment. Approved change orders from the "
               "change log are added as lines by themselves. Every total is added up here, not by the AI.")
    apps = _apps(pid)
    figs = figure_all(proj, apps)
    live = lines(proj)

    with st.expander("Schedule of values" + (f" ({len(_sov(pid))} lines)" if _sov(pid) else ""), expanded=not apps):
        _sov_editor(proj, any(a.get("status") != "Draft" for a in apps))

    if not _sov(pid):
        return
    st.markdown("##### Applications for payment")
    draft_open = bool(apps) and apps[-1].get("status", "Draft") == "Draft"
    c1, c2, c3, c4 = st.columns([1.6, 1.5, 1.3, 2.6], vertical_alignment="bottom")
    if apps:
        st.session_state.setdefault("bill_app", apps[-1]["n"])
        if st.session_state["bill_app"] not in [a["n"] for a in apps]:
            st.session_state["bill_app"] = apps[-1]["n"]
        c1.selectbox("Application", [a["n"] for a in apps], key="bill_app",
                     format_func=lambda n: next(f"No. {a['n']} · {a.get('status', 'Draft')}"
                                                + (f" · {money(figs[a['n']]['l8'])}" if a['n'] in figs else "")
                                                for a in apps if a["n"] == n))
    if draft_open:
        c4.caption(f"Application {apps[-1]['n']} is still a draft. Submit it before starting the next.")
    else:
        through = c2.date_input("Work through", value=today, format="MM/DD/YYYY", key="bill_through")
        retain = c3.number_input("Retainage %", min_value=0.0, max_value=100.0, step=0.5,
                                 value=float(_num(proj.get("retainage_pct"), 10.0)), key="bill_retain",
                                 help="Held back from each payment. Carried to the next application until changed.")
        n = (apps[-1]["n"] + 1) if apps else 1
        if c4.button(f"Start application {n}", key="bill_new", type="primary"):
            last = apps[-1] if apps else {}
            rec = {"project_id": pid, "n": n, "period_to": through.isoformat(), "status": "Draft",
                   "retain_pct": float(retain), "pct": dict(last.get("pct") or {}),
                   "stored": dict(last.get("stored") or {}), "created": datetime.now().isoformat()}
            st.session_state.setdefault("_payapps", {}).setdefault(pid, []).append(rec)
            status = _save(COL_PAYAPPS, pid, rec)
            if _num(proj.get("retainage_pct"), 10.0) != float(retain):
                projects.update_project(pid, retainage_pct=float(retain))
            warn = projects.save_note(status)
            _say("warning" if warn else "success",
                 warn or f"Application {n} started" + (", carrying forward where the last one left off." if last else "."))
            st.session_state.pop("bill_app", None)
            st.rerun()
    if not apps:
        st.caption("No applications yet. Pick the date the work is billed through and start the first one.")
        return
    app = next(a for a in apps if a["n"] == st.session_state["bill_app"])
    _application(proj, app, figs[app["n"]], latest=app["n"] == apps[-1]["n"])
