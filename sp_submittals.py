"""Submittals and long-lead items: one line per thing that has to be approved,
ordered and on site before the work that needs it.

Each line carries the two clocks that sink a restaurant build-out: the
submittal (sent, back, approved?) and the purchase (lead time, when it is
needed on site, ordered, expected, delivered). From the date it is needed and
the lead time the page works out the ORDER-BY date, and from the rest it
says in plain words where the line stands -- "ORDER NOW, 5 days late",
"out for review 16 days", "arrives 6 days after it is needed".

Nothing here is AI. The seed list's lead times are typical starting points
and say so; the supplier's quote replaces them.
"""
import csv
import io
from datetime import date, datetime, timedelta

import streamlit as st

import sp_ui as ui

import sp_compat as compat
import sp_jobtype as jobtype
import sp_firebase as firebase
import sp_projects as projects
from sp_config import COL_SUBMITTALS

STATUSES = ["Not submitted", "Submitted", "Approved", "Approved as noted", "Revise & resubmit",
            "Rejected", "Not required"]
APPROVED = ("Approved", "Approved as noted", "Not required")
REVIEW_DAYS = 14            # a submittal out this long is worth a call
ORDER_SOON = 7              # an order-by date this close goes on the brief
DELIVERY_SOON = 3

# (item, spec section, typical lead in weeks). Typical only: the quote governs.
USUAL = [("Walk-in cooler / freezer", "11 41 00", 8), ("Kitchen exhaust hood and fans", "23 38 13", 8),
         ("Rooftop units / HVAC equipment", "23 74 00", 10), ("Electrical panels and gear", "26 24 00", 12),
         ("Doors, frames and hardware", "08 11 00", 8), ("Millwork and casework", "06 40 00", 8),
         ("Kitchen equipment", "11 40 00", 10), ("Light fixtures", "26 51 00", 8),
         ("Storefront and glazing", "08 41 00", 8), ("Tile and specialty finishes", "09 30 00", 6),
         ("Fire alarm devices", "28 31 00", 6), ("Grease interceptor", "22 13 23", 6),
         ("Plumbing fixtures", "22 40 00", 4), ("Water heater", "22 33 00", 4),
         ("Toilet partitions and accessories", "10 21 00", 4), ("Booths and fixed seating", "12 60 00", 10),
         ("Signage", "10 14 00", 8)]


def _items(pid):
    store = st.session_state.setdefault("_submittals", {})
    if pid not in store:
        store[pid] = firebase.doc_list(COL_SUBMITTALS, where=("project_id", "==", pid), limit=1000) \
            if firebase.is_live() else []
    return store[pid]


def _save(pid, item):
    item["updated"] = datetime.now().isoformat()
    ok = firebase.doc_set(COL_SUBMITTALS, f"{pid}_{item['n']}", item)
    return "cloud" if ok else ("lost" if firebase.is_live() else "session")


def _say(level, text):
    st.session_state.setdefault("_subm_msgs", []).append((level, text))


def _new(pid, item, spec="", vendor="", lead=0, need=""):
    items = _items(pid)
    rec = {"project_id": pid, "n": max([int(i.get("n") or 0) for i in items] + [0]) + 1,
           "item": str(item).strip()[:100], "spec": str(spec).strip()[:30],
           "vendor": str(vendor).strip()[:80], "status": "Not submitted", "sent": "", "back": "",
           "lead": float(lead or 0), "need": need or "", "ordered": "", "eta": "", "delivered": "",
           "notes": "", "created": datetime.now().isoformat()}
    items.append(rec)
    return rec, _save(pid, rec)


def _d(value):
    try:
        return date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def _md(d):
    return f"{d:%b} {d.day}"


def order_by(i):
    """The last day to place the order and still have it when it is needed."""
    need, lead = _d(i.get("need")), float(i.get("lead") or 0)
    return need - timedelta(days=round(lead * 7)) if need and lead > 0 else None


def standing(i, today=None):
    """(plain words, tone) -- tone is "act", "watch", "ok" or ""."""
    today = today or date.today()
    s = i.get("status") or "Not submitted"
    need, ob = _d(i.get("need")), order_by(i)
    sent, eta, ordered = _d(i.get("sent")), _d(i.get("eta")), _d(i.get("ordered"))
    if _d(i.get("delivered")):
        return "Delivered " + _md(_d(i["delivered"])), "ok"
    if ordered:
        if eta and need and eta > need:
            return f"Arrives {_md(eta)}, {(eta - need).days} days after it is needed", "act"
        if eta and eta < today:
            return f"Was due {_md(eta)}; not marked delivered", "act"
        if eta and (eta - today).days <= DELIVERY_SOON:
            return f"Delivery due {_md(eta)}", "watch"
        return ("On order, due " + _md(eta)) if eta else "On order; no delivery date yet", \
               "ok" if eta else "watch"
    # not ordered yet
    if s in ("Revise & resubmit", "Rejected"):
        return f"{s}: needs to go back in" + (f"; order by {_md(ob)}" if ob else ""), "act"
    if ob:
        days = (ob - today).days
        if s in APPROVED:
            if days < 0:
                return f"ORDER NOW: {-days} day{'s' if days != -1 else ''} past the order-by date", "act"
            if days == 0:
                return "ORDER TODAY: it's the order-by date", "act"
            if days <= ORDER_SOON:
                return f"Order by {_md(ob)} ({days} day{'s' if days != 1 else ''})", "watch"
            return f"Approved; order by {_md(ob)}", "ok"
        if days < 0:
            return f"Not approved and {-days} days past the order-by date ({_md(ob)})", "act"
        if s == "Submitted" and sent and (today - sent).days >= REVIEW_DAYS:
            return f"Out for review {(today - sent).days} days; order by {_md(ob)}", "act"
        if days <= 21:
            return (f"Submittal not sent; order by {_md(ob)}" if s == "Not submitted"
                    else f"In review; order by {_md(ob)}"), "watch"
        return f"Order by {_md(ob)}", ""
    if s == "Submitted" and sent and (today - sent).days >= REVIEW_DAYS:
        return f"Out for review {(today - sent).days} days", "act"
    if s in APPROVED:
        return "Approved; add lead time and the date it's needed", ""
    return ("In review" if s == "Submitted" else "Not submitted"), ""


def brief(pid, today):
    """(lines needing action, lines to watch, open count) for the Today page."""
    act, watch, live = [], [], 0
    for i in sorted(_items(pid), key=lambda i: (order_by(i) or date.max, i.get("n", 0))):
        if _d(i.get("delivered")):
            continue
        live += 1
        text, tone = standing(i, today)
        if tone == "act":
            act.append(f"{i.get('item')} — {text if text.startswith('ORDER') else text[0].lower() + text[1:]}")
        elif tone == "watch":
            watch.append(f"{i.get('item')} — {text[0].lower() + text[1:]}")
    return act, watch, live


def _csv(items, today):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["No.", "Item", "Spec", "Vendor", "Submittal", "Sent", "Back", "Lead (wks)",
                "Needed on site", "Order by", "Ordered", "Expected", "Delivered", "Standing", "Notes"])
    for i in sorted(items, key=lambda i: i.get("n", 0)):
        ob = order_by(i)
        w.writerow([i.get("n"), i.get("item"), i.get("spec"), i.get("vendor"), i.get("status"),
                    i.get("sent"), i.get("back"), i.get("lead") or "", i.get("need"),
                    ob.isoformat() if ob else "", i.get("ordered"), i.get("eta"), i.get("delivered"),
                    standing(i, today)[0], i.get("notes")])
    return out.getvalue().encode("utf-8-sig")


DATES = [("Sent", "sent"), ("Back", "back"), ("Needed on site", "need"), ("Ordered", "ordered"),
         ("Expected", "eta"), ("Delivered", "delivered")]


def render(proj):
    pid = proj["id"]
    today = date.today()
    ui.title("Submittals and long lead", "One line per thing that has to be approved, ordered and on site. Give a line its "
               "lead time and the date it's needed, and the page works out the order-by date "
               "and tells you where it stands. Late ones show on the Today page.", modern="Submittals")
    for level, text in st.session_state.pop("_subm_msgs", []):
        getattr(st, level, st.info)(text)
    items = _items(pid)

    with ui.adder("Add a submittal or long-lead item", empty=not items):
        with st.form("subm_add", clear_on_submit=True, border=ui.CLASSIC):
            c1, c2, c3, c4, c5, c6 = st.columns([2.6, 1.1, 1.8, 1, 1.4, 0.9], vertical_alignment="bottom")
            item = c1.text_input("Item", placeholder=jobtype.example("submittal_item"))
            spec = c2.text_input("Spec section", placeholder="11 41 00")
            vendor = c3.text_input("Sub or vendor", placeholder="American Door")
            lead = c4.number_input("Lead (weeks)", min_value=0.0, max_value=104.0, value=0.0, step=1.0)
            need = c5.date_input("Needed on site", value=None, format="MM/DD/YYYY")
            add = c6.form_submit_button("Add", type="primary", **compat.stretch())
    if add:
        if item.strip():
            _, status = _new(pid, item, spec, vendor, lead, need.isoformat() if need else "")
            warn = projects.save_note(status)
            if warn:
                _say("warning", warn)
            st.rerun()
        else:
            st.warning("Name the item first.")
    if not items:
        st.info("Nothing here yet. Add items one at a time above, or start from the usual list "
                "and delete what this job doesn't have.")
        if st.button(f"Add the usual long-lead items for {jobtype.words()}", key="subm_seed"):
            status = "cloud"
            for name, spec, weeks in jobtype.usual("long_lead", USUAL):
                rec, got = _new(pid, name, spec, "", weeks)
                rec["notes"] = "Lead time is typical; replace with the supplier's quote."
                got = _save(pid, rec)
                status = got if got != "cloud" else status
            warn = projects.save_note(status)
            if warn:
                _say("warning", warn)
            st.rerun()
        return

    stand = {i["n"]: standing(i, today) for i in items}
    live = [i for i in items if not _d(i.get("delivered"))]
    m = st.columns(5)
    m[0].metric("Open", len(live))
    m[1].metric("Need action", sum(1 for i in live if stand[i["n"]][1] == "act"))
    m[2].metric("Awaiting approval", sum(1 for i in live if i.get("status") == "Submitted"))
    m[3].metric("On order", sum(1 for i in live if _d(i.get("ordered"))))
    m[4].metric("Delivered", len(items) - len(live))

    show = st.radio("Show", ["Open", "Needs action", "Everything"], horizontal=True, key="subm_show",
                    label_visibility="collapsed")
    shown = [i for i in sorted(items, key=lambda i: (order_by(i) or date.max, i.get("n", 0)))
             if show == "Everything" or (show == "Open" and i in live)
             or (show == "Needs action" and i in live and stand[i["n"]][1] == "act")]
    mark = {"act": "🔴 ", "watch": "🟠 ", "ok": "🟢 ", "": ""}
    rows = []
    for i in shown:
        row = {"No.": i["n"], "Item": i.get("item", ""), "Standing": mark[stand[i["n"]][1]] + stand[i["n"]][0],
               "Submittal": i.get("status", "Not submitted"), "Lead (wks)": float(i.get("lead") or 0) or None,
               "Order by": order_by(i), "Vendor": i.get("vendor", ""), "Spec": i.get("spec", "")}
        for col, field in DATES:
            row[col] = _d(i.get(field))
        row["Notes"] = i.get("notes", "")
        rows.append(row)
    order = ["No.", "Item", "Standing", "Submittal", "Lead (wks)", "Needed on site", "Order by",
             "Ordered", "Expected", "Delivered", "Sent", "Back", "Vendor", "Spec", "Notes"]
    ver = st.session_state.get("_subm_ver", 0)
    dcol = lambda **kw: st.column_config.DateColumn(format="MM/DD/YYYY", width=108, **kw)
    # The key changes with what is under the table; see README on editable tables.
    edited = st.data_editor(
        rows, key=f"subm_tbl_{ver}_{show}", hide_index=True, column_order=order, **compat.stretch(),
        height=min(640, 74 + 35 * max(1, len(rows))), disabled=["No.", "Standing", "Order by"],
        column_config={
            "No.": st.column_config.NumberColumn(width=50),
            "Item": st.column_config.TextColumn(width="medium", required=True),
            "Standing": st.column_config.TextColumn(width=330, help="Worked out from the rest of the line."),
            "Submittal": st.column_config.SelectboxColumn(options=STATUSES, required=True, width=150),
            "Lead (wks)": st.column_config.NumberColumn(min_value=0, max_value=104, step=0.5, width=85,
                                                        help="Weeks from order to delivery."),
            "Order by": dcol(help="Needed on site, less the lead time."),
            "Sent": dcol(), "Back": dcol(), "Needed on site": dcol(), "Ordered": dcol(),
            "Expected": dcol(help="The delivery date the supplier gave."), "Delivered": dcol(),
            "Notes": st.column_config.TextColumn(width="large"),
        })
    by_n = {i["n"]: i for i in shown}
    tidy = lambda v, n: " ".join(str(v or "").split())[:n]
    iso = lambda v: v.isoformat()[:10] if hasattr(v, "isoformat") else tidy(v, 10)

    def num(v):
        try:
            return max(0.0, min(104.0, float(v or 0)))
        except (TypeError, ValueError):
            return 0.0
    changed, status = 0, "cloud"
    for row in edited:
        i = by_n.get(row.get("No."))
        if not i:
            continue
        new = {"item": tidy(row.get("Item"), 100) or i.get("item", ""),
               "status": row.get("Submittal") if row.get("Submittal") in STATUSES else "Not submitted",
               "lead": num(row.get("Lead (wks)")), "vendor": tidy(row.get("Vendor"), 80),
               "spec": tidy(row.get("Spec"), 30), "notes": tidy(row.get("Notes"), 400)}
        old = {"item": tidy(i.get("item"), 100), "status": i.get("status", "Not submitted"),
               "lead": num(i.get("lead")), "vendor": tidy(i.get("vendor"), 80),
               "spec": tidy(i.get("spec"), 30), "notes": tidy(i.get("notes"), 400)}
        for col, field in DATES:
            new[field], old[field] = iso(row.get(col)), tidy(i.get(field), 10)
        if new != old:
            # A date implies the step: sent means submitted, back with no verdict stays as it was
            if new["sent"] and not old["sent"] and new["status"] == "Not submitted":
                new["status"] = "Submitted"
            i.update(new)
            got = _save(pid, i)
            status = got if got != "cloud" else status
            changed += 1
    if changed:
        warn = projects.save_note(status)
        if warn:
            _say("warning", warn)
        st.session_state._subm_ver = ver + 1
        st.rerun()

    c1, c2, c3 = st.columns([1.5, 2.2, 4], vertical_alignment="bottom")
    c1.download_button("Download as CSV", _csv(items, today), key="subm_csv",
                       file_name=f"submittals_{today:%Y-%m-%d}.csv", mime="text/csv", **compat.stretch())
    with c2.popover("Delete a line", **compat.stretch()):
        pick = st.selectbox("Which one", [f"{i['n']} — {i.get('item', '')}" for i in
                                          sorted(items, key=lambda i: i.get("n", 0))], key="subm_del_pick")
        if st.button("Delete it", key="subm_del_go"):
            n = int(pick.split(" — ")[0])
            items[:] = [i for i in items if i.get("n") != n]
            if firebase.is_live() and not firebase.doc_delete(COL_SUBMITTALS, f"{pid}_{n}"):
                _say("warning", "That line could not be removed from the cloud and will come back next session.")
            st.session_state._subm_ver = ver + 1
            st.rerun()
    st.caption("🔴 needs you now · 🟠 coming up · 🟢 on track. Order by = needed on site, less the lead time.")
