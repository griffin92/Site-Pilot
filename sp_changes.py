"""Changes: what the job has changed by, in dollars and days, and where each change stands.

A job makes or loses its money on changes, and loses it quietly: work done on
a nod and never signed, a notice that went out a week after the contract's
deadline, a price that sat in someone's inbox for a month. So this page keeps
one line per change, from the day it was spotted, and adds them up:

    original contract + approved changes = revised contract
    with the owner      (priced and sent, no answer yet)
    not yet sent        (spotted or priced, still on your desk)
    proceeding unsigned (work going ahead on a change nobody has approved)

A CHANGE moves Potential -> Priced -> Submitted -> Approved (or Rejected, or
Void). Each carries a price (what the owner is asked for), a cost (what it
costs you), days, where it came from, and the dates that matter -- including
the day written notice was given, because most contracts put a deadline on
that and the program counts it down.

T&M TICKETS are the field record of time-and-material work: who worked, how
many hours, what was used, who directed it and who signed. A ticket can be
tied to a change, and the tickets on a change can supply its price.

ALL OF THE ARITHMETIC IS HERE, IN PYTHON. Nothing on this page asks the AI
for a number, a status or a total.
"""
import html
from datetime import date, datetime, timedelta

import streamlit as st
from fpdf.enums import XPos, YPos

import sp_ui as ui
import sp_compat as compat
import sp_firebase as firebase
import sp_projects as projects
import sp_rfi as pdfkit
import sp_rfi_panel as rfi_panel
from sp_config import COL_CHANGES, COL_TM

STATUSES = ["Potential", "Priced", "Submitted", "Approved", "Rejected", "Void"]
OPEN = ("Potential", "Priced", "Submitted")
ORIGINS = ["Field condition", "Owner request", "RFI answer", "Design revision", "Allowance", "Other"]
UNPRICED_DAYS = 7           # a change spotted this long ago with no price is worth a nudge
OWNER_DAYS = 14             # ...and one sent this long ago with no answer is worth a call
DATES = [("Found", "found"), ("Notice given", "noticed"), ("Sent", "sent"), ("Decided", "decided")]


# ------------------------------------------------------------------ helpers

def _d(value):
    try:
        return date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def _num(value, top=1e9):
    try:
        return max(0.0, min(top, float(value or 0)))
    except (TypeError, ValueError):
        return 0.0


def money(v):
    v = float(v or 0)
    return f"${v:,.0f}" if abs(v - round(v)) < 0.005 else f"${v:,.2f}"


def _md(d):
    return f"{d:%b} {d.day}"


def _say(level, text):
    st.session_state.setdefault("_chg_msgs", []).append((level, text))


def _items(pid):
    store = st.session_state.setdefault("_changes", {})
    if pid not in store:
        store[pid] = firebase.doc_list(COL_CHANGES, where=("project_id", "==", pid), limit=1000) \
            if firebase.is_live() else []
    return store[pid]


def _tickets(pid):
    store = st.session_state.setdefault("_tm", {})
    if pid not in store:
        store[pid] = firebase.doc_list(COL_TM, where=("project_id", "==", pid), limit=1000) \
            if firebase.is_live() else []
    return store[pid]


def _save(pid, item, col=COL_CHANGES):
    item["updated"] = datetime.now().isoformat()
    ok = firebase.doc_set(col, f"{pid}_{item['n']}", item)
    return "cloud" if ok else ("lost" if firebase.is_live() else "session")


def _new(pid, title, origin="", ref="", today=None):
    items = _items(pid)
    item = {"project_id": pid, "n": max([int(i.get("n") or 0) for i in items] + [0]) + 1,
            "title": " ".join(str(title).split())[:120], "desc": "", "origin": origin if origin in ORIGINS else "Other",
            "ref": " ".join(str(ref).split())[:80], "status": "Potential", "price": 0.0, "cost": 0.0, "days": 0,
            "proceed": False, "found": (today or date.today()).isoformat(), "noticed": "", "sent": "",
            "decided": "", "notes": "", "created": datetime.now().isoformat()}
    items.append(item)
    return item, _save(pid, item)


# ------------------------------------------------------------- the arithmetic

def ticket_total(t):
    """-> {"labor", "material", "subtotal", "markup", "total"} in dollars."""
    labor = sum(_num(l.get("hrs"), 1e5) * _num(l.get("rate"), 1e5) for l in t.get("labor") or [])
    material = sum(_num(m.get("qty"), 1e6) * _num(m.get("cost"), 1e7) for m in t.get("material") or [])
    sub = labor + material
    up = sub * _num(t.get("markup"), 100) / 100
    return {"labor": round(labor, 2), "material": round(material, 2), "subtotal": round(sub, 2),
            "markup": round(up, 2), "total": round(sub + up, 2),
            "hours": sum(_num(l.get("hrs"), 1e5) for l in t.get("labor") or [])}


def standing(i, today, notice_days=0):
    """-> (what to do about this change, "act" | "watch" | "ok" | "")."""
    status = i.get("status", "Potential")
    found = _d(i.get("found")) or today
    age = (today - found).days
    if status == "Approved":
        return f"Approved{' ' + _md(_d(i['decided'])) if _d(i.get('decided')) else ''}", "ok"
    if status in ("Rejected", "Void"):
        return status, ""
    said, tone = "", ""
    if notice_days and not _d(i.get("noticed")):
        due = found + timedelta(days=int(notice_days))
        left = (due - today).days
        if left < 0:
            said, tone = f"Written notice was due {_md(due)}, {-left} day{'s' if left != -1 else ''} ago", "act"
        else:
            said = f"Give written notice by {_md(due)}" + (" (today)" if left == 0 else f" ({left} day{'s' if left != 1 else ''})")
            tone = "act" if left <= 2 else "watch"
    if i.get("proceed"):
        return ("Work is going ahead and this isn't approved" + (". " + said if said else "")), "act"
    if said:
        return said, tone
    if status == "Potential":
        return (f"Not priced yet, {age} day{'s' if age != 1 else ''} since it was found" if age else "Not priced yet",
                "watch" if age >= UNPRICED_DAYS else "")
    if status == "Priced":
        return "Priced, not sent", "watch"
    sent = _d(i.get("sent")) or found
    out = (today - sent).days
    return f"With the owner {out} day{'s' if out != 1 else ''}", "watch" if out >= OWNER_DAYS else ""


def rollup(proj):
    """The money log, added up."""
    pid = proj["id"]
    items = [i for i in _items(pid) if i.get("status") != "Void"]
    by = lambda *s: [i for i in items if i.get("status") in s]
    total = lambda rows, f="price": round(sum(_num(i.get(f)) for i in rows), 2)
    contract = _num(proj.get("contract_amount"), 1e10)
    approved, sent, desk = by("Approved"), by("Submitted"), by("Potential", "Priced")
    going = [i for i in by(*OPEN) if i.get("proceed")]
    tickets = _tickets(pid)
    loose = [t for t in tickets if not t.get("change")]
    return {
        "contract": contract, "approved": total(approved), "approved_n": len(approved),
        "revised": round(contract + total(approved), 2),
        "sent": total(sent), "sent_n": len(sent), "desk": total(desk), "desk_n": len(desk),
        "unpriced_n": sum(1 for i in desk if not _num(i.get("price"))),
        "going": total(going), "going_n": len(going), "rejected": total(by("Rejected")),
        "days": sum(int(_num(i.get("days"), 999)) for i in approved),
        "days_pending": sum(int(_num(i.get("days"), 999)) for i in sent + desk),
        "margin": round(total(approved) - total(approved, "cost"), 2), "approved_cost": total(approved, "cost"),
        "tm_n": len(tickets), "tm_total": round(sum(ticket_total(t)["total"] for t in tickets), 2),
        "tm_unsigned": sum(1 for t in tickets if not str(t.get("signed_by") or "").strip()),
        "tm_loose": round(sum(ticket_total(t)["total"] for t in loose), 2), "tm_loose_n": len(loose),
    }


def open_changes(pid):
    """For the look-ahead: changes not yet approved, with where each stands."""
    return [i for i in _items(pid) if i.get("status") in OPEN]


def brief(proj, today):
    """For the Today page: (lines that need action, lines to watch)."""
    pid = proj["id"]
    items = _items(pid)
    if not items and not _tickets(pid):
        return None
    days = int(_num(proj.get("change_notice_days"), 365))
    act, watch = [], []
    for i in sorted(items, key=lambda i: i.get("n", 0)):
        said, tone = standing(i, today, days)
        line = f"Change {i['n']} ({str(i.get('title', ''))[:44]}): {said}"
        (act if tone == "act" else watch if tone == "watch" else []).append(line)
    r = rollup(proj)
    if r["tm_unsigned"]:
        watch.append(f"{r['tm_unsigned']} T&M ticket{'s' if r['tm_unsigned'] != 1 else ''} not signed")
    if r["tm_loose_n"]:
        watch.append(f"{money(r['tm_loose'])} of T&M on {r['tm_loose_n']} ticket"
                     f"{'s' if r['tm_loose_n'] != 1 else ''} not yet on a change")
    return {"act": act, "watch": watch, "roll": r}


# ------------------------------------------------------------------ on paper

def _table(pdf, heads, rows, widths, aligns):
    C = pdfkit._clean
    pdf.set_font("helvetica", "B", 7.5)
    pdf.set_text_color(*pdfkit.STEEL)
    pdf.set_x(14)
    for h, w, a in zip(heads, widths, aligns):
        pdf.cell(w, 6, C(h).upper(), border="B", align=a)
    pdf.ln(6)
    pdf.set_font("helvetica", "", 9)
    pdf.set_text_color(*pdfkit.INK)
    pdf.set_draw_color(*pdfkit.LINE)
    for row in rows:
        if pdf.get_y() > 262:
            pdf.add_page()
        pdf.set_x(14)
        for v, w, a in zip(row, widths, aligns):
            pdf.cell(w, 6.2, C(str(v))[:int(w / 1.75)], border="B", align=a)
        pdf.ln(6.2)


def _total_line(pdf, label, value, bold=False):
    pdf.set_x(112)
    pdf.set_font("helvetica", "B" if bold else "", 9.5 if bold else 9)
    pdf.set_text_color(*pdfkit.INK)
    pdf.cell(55, 6.4, pdfkit._clean(label), align="R")
    pdf.cell(35, 6.4, pdfkit._clean(value), align="R", new_x=XPos.LMARGIN, new_y=YPos.NEXT)


def _sign(pdf, left, right):
    if pdf.get_y() > 232:
        pdf.add_page()
    pdf.ln(16)
    y = pdf.get_y()
    pdf.set_draw_color(*pdfkit.INK)
    pdf.line(14, y, 98, y)
    pdf.line(116, y, 202, y)
    pdf.set_font("helvetica", "", 7.5)
    pdf.set_text_color(*pdfkit.STEEL)
    pdf.set_xy(14, y + 1)
    pdf.cell(100, 4, pdfkit._clean(left))
    pdf.set_xy(116, y + 1)
    pdf.cell(86, 4, pdfkit._clean(right), new_x=XPos.LMARGIN, new_y=YPos.NEXT)


def ticket_pdf(proj, t, company=""):
    """One T&M ticket, to be signed the day the work is done."""
    tot = ticket_total(t)
    when = _d(t.get("date")) or date.today()
    pdf = pdfkit._RFIDoc(company, 0, title=f"T&M TICKET {t['n']}", tag=f"{when:%b} {when.day}, {when.year}")
    pdf.add_page()
    pdfkit._field_grid(pdf, [
        ("Project", f"{proj.get('name', '')}{'  |  #' + proj['number'] if proj.get('number') else ''}"),
        ("Date of work", f"{when:%A, %B} {when.day}, {when.year}"),
        ("Location", t.get("where", "")), ("Directed by", t.get("directed_by", "")),
        ("Change", f"Change {t['change']}" if t.get("change") else "Not yet on a change"),
    ])
    pdfkit._section(pdf, "Work performed", t.get("work", ""))
    if t.get("labor"):
        pdf.ln(4)
        _table(pdf, ["Labor", "Hours", "Rate", "Amount"],
               [[l.get("who", ""), f"{_num(l.get('hrs')):g}", money(l.get("rate")),
                 money(_num(l.get("hrs")) * _num(l.get("rate")))] for l in t["labor"]],
               [98, 25, 30, 35], ["L", "R", "R", "R"])
    if t.get("material"):
        pdf.ln(4)
        _table(pdf, ["Material and equipment", "Qty", "Unit cost", "Amount"],
               [[m.get("what", ""), f"{_num(m.get('qty')):g}", money(m.get("cost")),
                 money(_num(m.get("qty")) * _num(m.get("cost")))] for m in t["material"]],
               [98, 25, 30, 35], ["L", "R", "R", "R"])
    pdf.ln(3)
    _total_line(pdf, "Labor", money(tot["labor"]))
    _total_line(pdf, "Material and equipment", money(tot["material"]))
    if tot["markup"]:
        _total_line(pdf, f"Markup {_num(t.get('markup')):g}%", money(tot["markup"]))
    _total_line(pdf, "Ticket total", money(tot["total"]), bold=True)
    signed = str(t.get("signed_by") or "").strip()
    if signed:
        pdf.ln(4)
        pdf.set_font("helvetica", "I", 8.5)
        pdf.set_text_color(*pdfkit.STEEL)
        pdf.set_x(14)
        on = _d(t.get("signed_on"))
        pdf.multi_cell(188, 4.6, pdfkit._clean(f"Recorded as signed by {signed}" + (f" on {on:%B} {on.day}, {on.year}" if on else "") + "."))
    _sign(pdf, "Contractor                                             Date",
          "Owner's representative                         Date")
    pdf.ln(4)
    pdf.set_font("helvetica", "I", 7.5)
    pdf.set_text_color(*pdfkit.STEEL)
    pdf.set_x(14)
    pdf.multi_cell(188, 3.6, pdfkit._clean("Signature confirms the hours and materials shown were used for the work "
                                           "described. It is not agreement on price or on who pays."))
    return bytes(pdf.output())


def cor_pdf(proj, i, tickets, company=""):
    """A change order request: what changed, what it costs, how long it adds."""
    today = date.today()
    pdf = pdfkit._RFIDoc(company, 0, title=f"CHANGE ORDER REQUEST {i['n']}", tag=f"{today:%b} {today.day}, {today.year}")
    pdf.add_page()
    found = _d(i.get("found"))
    pdfkit._field_grid(pdf, [
        ("Project", f"{proj.get('name', '')}{'  |  #' + proj['number'] if proj.get('number') else ''}"),
        ("Change", i.get("title", "")),
        ("Arises from", f"{i.get('origin', '')}{' - ' + i['ref'] if i.get('ref') else ''}"),
        ("Identified", f"{found:%B} {found.day}, {found.year}" if found else ""),
    ])
    pdfkit._section(pdf, "Description of the change", i.get("desc") or i.get("title", ""))
    mine = [t for t in tickets if t.get("change") == i["n"]]
    if mine:
        pdf.ln(4)
        _table(pdf, ["T&M ticket", "Date", "Work", "Amount"],
               [[f"Ticket {t['n']}", f"{_d(t.get('date')):%m/%d/%y}" if _d(t.get("date")) else "",
                 str(t.get("work", ""))[:60], money(ticket_total(t)["total"])] for t in mine],
               [24, 22, 107, 35], ["L", "L", "L", "R"])
    pdf.ln(4)
    _total_line(pdf, "Amount of this change", money(i.get("price")), bold=True)
    days = int(_num(i.get("days"), 999))
    _total_line(pdf, "Change to the contract time", f"{days} day{'s' if days != 1 else ''}" if days else "None")
    contract = _num(proj.get("contract_amount"), 1e10)
    if contract:
        prior = sum(_num(x.get("price")) for x in _items(proj["id"]) if x.get("status") == "Approved" and x["n"] != i["n"])
        pdf.ln(2)
        _total_line(pdf, "Original contract", money(contract))
        _total_line(pdf, "Changes approved to date", money(prior))
        _total_line(pdf, "Contract if this is approved", money(contract + prior + _num(i.get("price"))), bold=True)
    _sign(pdf, "Submitted by (contractor)                      Date", "Approved by (owner)                             Date")
    pdf.ln(4)
    pdf.set_font("helvetica", "I", 7.5)
    pdf.set_text_color(*pdfkit.STEEL)
    pdf.set_x(14)
    pdf.multi_cell(188, 3.6, pdfkit._clean("This is a request, not a change order. It changes the contract only when "
                                           "signed by the owner or made part of a change order under the contract."))
    return bytes(pdf.output())


# ------------------------------------------------------------------ the pages

CSS = """<style>
.chg-stats { display:flex; flex-wrap:wrap; gap:10px 30px; margin:2px 0 12px; color:var(--text-color); }
.chg-stats div { display:flex; flex-direction:column; min-width:96px; }
.chg-stats span { font-size:12.5px; opacity:.72; }
.chg-stats b { font-size:1.45em; font-weight:500; line-height:1.25; white-space:nowrap; }
.chg-stats small { font-size:11.5px; opacity:.62; }
.chg-stats div.act b { color:#E0495B; } .chg-stats div.key b { font-weight:700; }
</style>"""


def _stats(cells):
    e = html.escape
    return CSS + '<div class="chg-stats">' + "".join(
        f'<div class="{cls}"><span>{e(label)}</span><b>{e(str(value))}</b><small>{e(sub)}</small></div>'
        for label, value, sub, cls in cells) + "</div>"


def _log(proj):
    pid = proj["id"]
    today = date.today()
    items = _items(pid)
    notice_days = int(_num(proj.get("change_notice_days"), 365))
    r = rollup(proj)

    with st.expander("Contract terms" + ("" if r["contract"] and notice_days else " — fill these in first"),
                     expanded=not (r["contract"] or items)):
        with st.form("chg_terms", border=False):
            c1, c2, c3 = st.columns([1.4, 1.4, 1], vertical_alignment="bottom")
            amount = c1.number_input("Original contract ($)", min_value=0.0, step=1000.0, format="%.2f",
                                     value=float(r["contract"]))
            days = c2.number_input("Days the contract gives to send written notice of a change", min_value=0,
                                   max_value=365, step=1, value=notice_days,
                                   help="Look for the notice or claims clause. Leave at 0 if there isn't one.")
            if c3.form_submit_button("Save", **compat.stretch()):
                warn = projects.save_note(projects.update_project(pid, contract_amount=float(amount),
                                                                  change_notice_days=int(days)))
                _say("warning", warn) if warn else _say("success", "Contract terms saved.")
                st.rerun()
        st.caption("With the notice days filled in, every change gets a deadline counted from the day it was found.")

    st.markdown(_stats([
        ("Original contract", money(r["contract"]) if r["contract"] else "not set", "", ""),
        ("Approved changes", money(r["approved"]), f"{r['approved_n']} change{'s' if r['approved_n'] != 1 else ''}"
         + (f", {r['days']} day{'s' if r['days'] != 1 else ''}" if r["days"] else "")
         + (f", {money(r['margin'])} over cost" if r["approved_cost"] else ""), ""),
        ("Revised contract", money(r["revised"]) if r["contract"] else "—", "", "key"),
        ("With the owner", money(r["sent"]), f"{r['sent_n']} waiting on an answer", ""),
        ("Not yet sent", money(r["desk"]), f"{r['desk_n']} on your desk"
         + (f", {r['unpriced_n']} with no price" if r["unpriced_n"] else ""), ""),
        ("Proceeding unsigned", money(r["going"]), f"{r['going_n']} change{'s' if r['going_n'] != 1 else ''}",
         "act" if r["going_n"] else ""),
    ]), unsafe_allow_html=True)

    with ui.adder("Add a change", empty=not items):
        with st.form("chg_add", clear_on_submit=True, border=ui.CLASSIC):
            if ui.CLASSIC:
                st.markdown("**Add a change**")
            rfis = rfi_panel._rfis(pid)
            c1, c2, c3, c4 = st.columns([3, 1.5, 1.6, 0.8], vertical_alignment="bottom")
            title = c1.text_input("What changed", placeholder="Relocate floor sink at the dish area")
            origin = c2.selectbox("Came from", ORIGINS)
            picks = ["—"] + [f"RFI {x.get('number')}: {str(x.get('subject', ''))[:40]}" for x in rfis]
            from_rfi = c3.selectbox("Or start from an RFI", picks)
            if c4.form_submit_button("Add", type="primary", **compat.stretch()):
                ref = ""
                if from_rfi != "—":
                    chosen = rfis[picks.index(from_rfi) - 1]
                    title = title.strip() or str(chosen.get("subject", ""))
                    origin, ref = "RFI answer", f"RFI {chosen.get('number')}"
                if not title.strip():
                    _say("warning", "Give the change a name, or pick the RFI it comes from.")
                else:
                    item, status = _new(pid, title, origin, ref, today)
                    warn = projects.save_note(status)
                    _say("warning", warn) if warn else _say("success", f"**Change {item['n']} added.** Price it in the table when you can.")
                    st.session_state._chg_ver = st.session_state.get("_chg_ver", 0) + 1
                st.rerun()
    if not items:
        st.info("No changes logged yet. Add one the day it is spotted, even before it has a price: "
                "the date it was found is what a notice deadline is counted from.")
        return

    stand = {i["n"]: standing(i, today, notice_days) for i in items}
    show = st.radio("Show", ["Open", "Everything"], horizontal=True, key="chg_show", label_visibility="collapsed")
    shown = [i for i in sorted(items, key=lambda i: i.get("n", 0)) if show == "Everything" or i.get("status") in OPEN]
    mark = {"act": "🔴 ", "watch": "🟠 ", "ok": "🟢 ", "": ""}
    rows = []
    for i in shown:
        row = {"No.": i["n"], "Change": i.get("title", ""), "Standing": mark[stand[i["n"]][1]] + stand[i["n"]][0],
               "Status": i.get("status", "Potential"), "Price": _num(i.get("price")) or None,
               "Cost": _num(i.get("cost")) or None, "Days": int(_num(i.get("days"), 999)) or None,
               "Going ahead": bool(i.get("proceed")), "From": i.get("origin", "Other"), "Ref": i.get("ref", "")}
        for col, field in DATES:
            row[col] = _d(i.get(field))
        row["Notes"] = i.get("notes", "")
        rows.append(row)
    order = ["No.", "Change", "Standing", "Status", "Price", "Cost", "Days", "Going ahead", "Found",
             "Notice given", "Sent", "Decided", "From", "Ref", "Notes"]
    ver = st.session_state.get("_chg_ver", 0)
    dcol = lambda **kw: st.column_config.DateColumn(format="MM/DD/YYYY", width=104, **kw)
    # (step is also the precision a cell accepts: 0.01 or cents can't be typed)
    cash = lambda **kw: st.column_config.NumberColumn(format="dollar", min_value=0, step=0.01, width=104, **kw)
    # The key changes with what is under the table; see README on editable tables.
    edited = st.data_editor(
        rows, key=f"chg_tbl_{ver}_{show}", hide_index=True, column_order=order, **compat.stretch(),
        height=min(640, 74 + 35 * max(1, len(rows))), disabled=["No.", "Standing"],
        column_config={
            "No.": st.column_config.NumberColumn(width=50),
            "Change": st.column_config.TextColumn(width="medium", required=True),
            "Standing": st.column_config.TextColumn(width=300, help="Worked out from the rest of the line."),
            "Status": st.column_config.SelectboxColumn(options=STATUSES, required=True, width=112),
            "Price": cash(help="What the owner is asked to pay for it."),
            "Cost": cash(help="What it costs you: sub quotes, labor, material."),
            "Days": st.column_config.NumberColumn(min_value=0, max_value=999, step=1, width=62,
                                                  help="Days asked for, or approved."),
            "Going ahead": st.column_config.CheckboxColumn(width=96, help="Tick when the work is being done "
                                                                          "before the change is approved."),
            "Found": dcol(help="The day the change was spotted. A notice deadline counts from here."),
            "Notice given": dcol(help="The day written notice went to the owner."),
            "Sent": dcol(help="The day the priced request went to the owner."),
            "Decided": dcol(help="The day it was approved or rejected."),
            "From": st.column_config.SelectboxColumn(options=ORIGINS, width=140),
            "Ref": st.column_config.TextColumn(width=110, help="RFI number, sheet, letter."),
            "Notes": st.column_config.TextColumn(width="large"),
        })
    by_n = {i["n"]: i for i in shown}
    tidy = lambda v, n: " ".join(str(v or "").split())[:n]
    iso = lambda v: v.isoformat()[:10] if hasattr(v, "isoformat") else tidy(v, 10)
    changed, status = 0, "cloud"
    for row in edited:
        i = by_n.get(row.get("No."))
        if not i:
            continue
        new = {"title": tidy(row.get("Change"), 120) or i.get("title", ""),
               "status": row.get("Status") if row.get("Status") in STATUSES else "Potential",
               "price": round(_num(row.get("Price")), 2), "cost": round(_num(row.get("Cost")), 2),
               "days": int(_num(row.get("Days"), 999)), "proceed": bool(row.get("Going ahead")),
               "origin": row.get("From") if row.get("From") in ORIGINS else "Other",
               "ref": tidy(row.get("Ref"), 80), "notes": tidy(row.get("Notes"), 400)}
        old = {"title": tidy(i.get("title"), 120), "status": i.get("status", "Potential"),
               "price": round(_num(i.get("price")), 2), "cost": round(_num(i.get("cost")), 2),
               "days": int(_num(i.get("days"), 999)), "proceed": bool(i.get("proceed")),
               "origin": i.get("origin") if i.get("origin") in ORIGINS else "Other",
               "ref": tidy(i.get("ref"), 80), "notes": tidy(i.get("notes"), 400)}
        for col, field in DATES:
            new[field], old[field] = iso(row.get(col)), tidy(i.get(field), 10)
        if new != old:
            # A step implies its date, and a date implies its step.
            if new["status"] != old["status"]:
                if new["status"] == "Submitted" and not new["sent"]:
                    new["sent"] = today.isoformat()
                if new["status"] in ("Approved", "Rejected") and not new["decided"]:
                    new["decided"] = today.isoformat()
            elif new["sent"] and not old["sent"] and new["status"] in ("Potential", "Priced"):
                new["status"] = "Submitted"
            elif new["price"] and not old["price"] and new["status"] == "Potential":
                new["status"] = "Priced"
            i.update(new)
            got = _save(pid, i)
            status = got if got != "cloud" else status
            changed += 1
    if changed:
        warn = projects.save_note(status)
        if warn:
            _say("warning", warn)
        st.session_state._chg_ver = ver + 1
        st.rerun()

    with st.expander("Details and paperwork"):
        ordered = sorted(items, key=lambda i: i.get("n", 0))
        k = st.selectbox("Change", range(len(ordered)), key=f"chg_pick_{ver}",
                         format_func=lambda k: f"{ordered[k]['n']} — {ordered[k].get('title', '')[:70]}")
        i = ordered[k]
        tickets = _tickets(pid)
        mine = [t for t in tickets if t.get("change") == i["n"]]
        with st.form(f"chg_desc_{i['n']}", border=False):
            desc = st.text_area("Description, as it should read on the request", value=i.get("desc", ""), height=120,
                                placeholder="What changed, why, and what the price covers.")
            if st.form_submit_button("Save the description"):
                i["desc"] = desc.strip()[:3000]
                warn = projects.save_note(_save(pid, i))
                _say("warning", warn) if warn else _say("success", f"Change {i['n']}: description saved.")
                st.rerun()
        if mine:
            total = round(sum(ticket_total(t)["total"] for t in mine), 2)
            st.markdown(f"**T&M tickets on this change:** " + ", ".join(
                f"Ticket {t['n']} ({money(ticket_total(t)['total'])})" for t in mine) + f" — **{money(total)}** in all.")
            if abs(total - _num(i.get("price"))) > 0.005 and st.button(
                    f"Use {money(total)} as the price", key=f"chg_use_{i['n']}"):
                i["price"] = total
                if i.get("status") == "Potential":
                    i["status"] = "Priced"
                warn = projects.save_note(_save(pid, i))
                _say("warning", warn) if warn else _say("success", f"Change {i['n']} priced at {money(total)} from its tickets.")
                st.session_state._chg_ver = ver + 1
                st.rerun()
        c1, c2, c3 = st.columns([1.8, 1.4, 3], vertical_alignment="bottom")
        try:
            c1.download_button("Change order request (PDF)", cor_pdf(proj, i, tickets, projects.company(proj)),
                               file_name=f"COR_{i['n']:03d}_{proj.get('number') or proj.get('name', 'project')}.pdf",
                               mime="application/pdf", key=f"chg_pdf_{i['n']}", type="primary", **compat.stretch())
        except Exception as e:
            c1.caption(f"The request couldn't be built ({type(e).__name__}).")
        with c2.popover("Delete this change", **compat.stretch()):
            st.caption("Removes it from the log. A change that was dropped is better marked **Void**, "
                       "so the record shows it was looked at.")
            if st.button("Delete it", key=f"chg_del_{i['n']}"):
                items[:] = [x for x in items if x["n"] != i["n"]]
                if firebase.is_live():
                    firebase.doc_delete(COL_CHANGES, f"{pid}_{i['n']}")
                for t in mine:
                    t["change"] = None
                    _save(pid, t, COL_TM)
                st.session_state._chg_ver = ver + 1
                st.rerun()


def _tm(proj):
    pid = proj["id"]
    today = date.today()
    tickets = sorted(_tickets(pid), key=lambda t: t.get("n", 0))
    r = rollup(proj)
    st.markdown(_stats([
        ("Tickets", r["tm_n"], "", ""), ("Total", money(r["tm_total"]), "labor, material and markup", ""),
        ("Not signed", r["tm_unsigned"], "", "act" if r["tm_unsigned"] else ""),
        ("Not on a change", money(r["tm_loose"]), f"{r['tm_loose_n']} ticket{'s' if r['tm_loose_n'] != 1 else ''}", ""),
    ]), unsafe_allow_html=True)
    ver = st.session_state.get("_tm_ver", 0)
    k = st.selectbox("Ticket", range(len(tickets) + 1), key=f"tm_pick_{ver}",
                     index=min(st.session_state.pop("_tm_open", 0), len(tickets)),
                     format_func=lambda k: "New ticket" if k == 0 else
                     f"Ticket {tickets[k - 1]['n']} — {str(tickets[k - 1].get('date', ''))[:10]} — "
                     f"{str(tickets[k - 1].get('work', ''))[:50]}")
    t = tickets[k - 1] if k else None
    changes = sorted(_items(pid), key=lambda i: i.get("n", 0))
    with st.form(f"tm_form_{ver}_{t['n'] if t else 0}", border=True):
        c1, c2, c3 = st.columns([1, 1.6, 1.6])
        when = c1.date_input("Date of work", value=_d((t or {}).get("date")) or today, format="MM/DD/YYYY", max_value=today)
        where = c2.text_input("Location", value=(t or {}).get("where", ""), placeholder="Dish area, col. line C")
        directed = c3.text_input("Who directed the work", value=(t or {}).get("directed_by", ""),
                                 placeholder="Name and company")
        work = st.text_area("Work performed", value=(t or {}).get("work", ""), height=80,
                            placeholder="Saw-cut and remove slab, relocate floor sink 4 ft east, patch back.")
        a, b = st.columns(2)
        a.markdown("**Labor**")
        labor = a.data_editor(
            [{"Who": l.get("who", ""), "Hours": _num(l.get("hrs")) or None, "Rate": _num(l.get("rate")) or None}
             for l in (t or {}).get("labor") or []] or [{"Who": "", "Hours": None, "Rate": None}],
            key=f"tm_labor_{ver}_{t['n'] if t else 0}", num_rows="dynamic", hide_index=True, **compat.stretch(),
            column_config={"Who": st.column_config.TextColumn(help="Name or trade: Carpenter, J. Smith.", width="medium"),
                           "Hours": st.column_config.NumberColumn(min_value=0, max_value=999, step=0.25),
                           "Rate": st.column_config.NumberColumn(format="dollar", min_value=0, step=0.01,
                                                                 help="Billing rate per hour.")})
        b.markdown("**Material and equipment**")
        material = b.data_editor(
            [{"What": m.get("what", ""), "Qty": _num(m.get("qty")) or None, "Unit cost": _num(m.get("cost")) or None}
             for m in (t or {}).get("material") or []] or [{"What": "", "Qty": None, "Unit cost": None}],
            key=f"tm_mat_{ver}_{t['n'] if t else 0}", num_rows="dynamic", hide_index=True, **compat.stretch(),
            column_config={"What": st.column_config.TextColumn(width="medium"),
                           "Qty": st.column_config.NumberColumn(min_value=0, step=0.01),
                           "Unit cost": st.column_config.NumberColumn(format="dollar", min_value=0, step=0.01)})
        c1, c2, c3, c4 = st.columns([0.9, 1.5, 1, 1.9])
        markup = c1.number_input("Markup %", min_value=0.0, max_value=100.0, step=1.0,
                                 value=float(_num((t or {}).get("markup", proj.get("tm_markup", 0)), 100)))
        signed_by = c2.text_input("Signed by", value=(t or {}).get("signed_by", ""),
                                  placeholder="Owner's rep who signed the ticket")
        signed_on = c3.date_input("Signed on", value=_d((t or {}).get("signed_on")), format="MM/DD/YYYY", max_value=today)
        opts = [None] + [i["n"] for i in changes if i.get("status") in OPEN or (t and t.get("change") == i["n"])]
        on = c4.selectbox("On change", opts, index=opts.index(t.get("change")) if t and t.get("change") in opts else 0,
                          format_func=lambda n: "Not on a change yet" if n is None else
                          f"{n} — {next((i.get('title', '') for i in changes if i['n'] == n), '')[:36]}")
        if st.form_submit_button("Save ticket", type="primary"):
            tidy = lambda v, n: " ".join(str(v or "").split())[:n]
            rec = {"date": when.isoformat(), "where": tidy(where, 80), "directed_by": tidy(directed, 80),
                   "work": str(work).strip()[:1500], "markup": float(markup), "signed_by": tidy(signed_by, 80),
                   "signed_on": signed_on.isoformat() if signed_on and tidy(signed_by, 80) else "", "change": on,
                   "labor": [{"who": tidy(l.get("Who"), 60), "hrs": _num(l.get("Hours"), 1e5), "rate": _num(l.get("Rate"), 1e5)}
                             for l in labor if tidy(l.get("Who"), 60) or _num(l.get("Hours"))][:40],
                   "material": [{"what": tidy(m.get("What"), 80), "qty": _num(m.get("Qty"), 1e6) or 1.0,
                                 "cost": _num(m.get("Unit cost"), 1e7)}
                                for m in material if tidy(m.get("What"), 80) or _num(m.get("Unit cost"))][:40]}
            if not rec["work"] and not rec["labor"] and not rec["material"]:
                _say("warning", "There's nothing on the ticket yet: say what was done, or add a labor or material line.")
            else:
                if t:
                    t.update(rec)
                else:
                    store = _tickets(pid)
                    t = {"project_id": pid, "n": max([int(x.get("n") or 0) for x in store] + [0]) + 1,
                         "created": datetime.now().isoformat(), **rec}
                    store.append(t)
                warn = projects.save_note(_save(pid, t, COL_TM))
                if float(markup) != _num(proj.get("tm_markup"), 100):
                    projects.update_project(pid, tm_markup=float(markup))      # the next ticket starts from it
                tot = ticket_total(t)
                _say("warning", warn) if warn else _say(
                    "success", f"**Ticket {t['n']} saved: {money(tot['total'])}** ({tot['hours']:g} hours, "
                               f"{money(tot['labor'])} labor, {money(tot['material'])} material"
                               + (f", {money(tot['markup'])} markup" if tot["markup"] else "") + ").")
                st.session_state._tm_ver = ver + 1
                st.session_state._tm_open = sorted(x["n"] for x in _tickets(pid)).index(t["n"]) + 1
            st.rerun()
    if t:
        c1, c2, c3 = st.columns([1.6, 1.4, 3], vertical_alignment="bottom")
        try:
            c1.download_button("Ticket to sign (PDF)", ticket_pdf(proj, t, projects.company(proj)),
                               file_name=f"TM_{t['n']:03d}_{proj.get('number') or proj.get('name', 'project')}.pdf",
                               mime="application/pdf", key=f"tm_pdf_{t['n']}_{ver}", type="primary", **compat.stretch())
        except Exception as e:
            c1.caption(f"The ticket couldn't be built ({type(e).__name__}).")
        with c2.popover("Delete this ticket", **compat.stretch()):
            if st.button("Delete it", key=f"tm_del_{t['n']}"):
                store = _tickets(pid)
                store[:] = [x for x in store if x["n"] != t["n"]]
                if firebase.is_live():
                    firebase.doc_delete(COL_TM, f"{pid}_{t['n']}")
                st.session_state._tm_ver = ver + 1
                st.rerun()
    if tickets:
        st.dataframe(
            [{"No.": x["n"], "Date": _d(x.get("date")), "Work": str(x.get("work", ""))[:80],
              "Hours": ticket_total(x)["hours"], "Total": ticket_total(x)["total"],
              "Signed by": x.get("signed_by", "") or "not signed",
              "Change": f"Change {x['change']}" if x.get("change") else ""} for x in reversed(tickets)],
            hide_index=True, **compat.stretch(), height=min(420, 40 + 35 * len(tickets)),
            column_config={"Date": st.column_config.DateColumn(format="MM/DD/YYYY"),
                           "Total": st.column_config.NumberColumn(format="dollar"),
                           "Work": st.column_config.TextColumn(width="large")})
    else:
        st.caption("No tickets yet. Write one the day the work is done and get it signed that day: a ticket "
                   "signed a month later is an argument, not a record.")


def render(proj, view=None):
    """view="Billing": in the grouped layout billing is a page of its own."""
    if view == "Billing":
        ui.title("Billing", "The schedule of values and each month's application for payment. Approved "
                            "changes come across from the change log. The totals are added up here, not by the AI.")
        for level, text in st.session_state.pop("_chg_msgs", []):
            getattr(st, level, st.info)(text)
        import sp_billing
        sp_billing.render(proj)
        return
    ui.title("Changes", "Every change to the job, in dollars and days, from the day it is spotted to the day it is "
                        "signed, the T&M tickets behind them, and the monthly billing. The totals are added up here, "
                        "not by the AI.")
    for level, text in st.session_state.pop("_chg_msgs", []):
        getattr(st, level, st.info)(text)
    view = st.radio("View", ["Change log", "T&M tickets"] + (["Billing"] if ui.CLASSIC else []),
                    horizontal=True, key="chg_view", label_visibility="collapsed")
    if view == "T&M tickets":
        _tm(proj)
    elif view == "Billing":
        import sp_billing                    # it reads the approved changes from here
        sp_billing.render(proj)
    else:
        _log(proj)
