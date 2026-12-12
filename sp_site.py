"""The site's comings and goings: deliveries, what is on rent, and locking up.

DELIVERIES  What is coming, the day it is due, and what actually arrived.
            Check it against the order while the driver is still there, and
            photograph anything damaged before it is moved: found at the
            truck it is the supplier's problem, found at install it is yours.
RENTALS     Anything costing money by the day: the lift, the dumpster, the
            portable toilet, the pump. When it came, when it goes back, and
            a nudge before it sits another week for nothing.
LOCK-UP     The end-of-day walk on somebody's home, ticked off, with a
            photograph and the time. It takes half a minute and it is the
            answer when a door is found open in the morning.

Nothing here is AI.
"""
import csv
import io
from datetime import date, datetime, timedelta

import streamlit as st

import sp_ui as ui

import sp_compat as compat
import sp_firebase as firebase
import sp_photos as photos
import sp_projects as projects
import sp_users as users
from sp_config import COL_DELIVERIES, COL_LOCKUPS, COL_RENTALS

D_STATUS = ["Expected", "Arrived, all good", "Arrived short or damaged", "Sorted out", "Cancelled"]
D_OPEN = ("Expected",)
D_PROBLEM = "Arrived short or damaged"
R_KINDS = ["Rental", "Service"]
R_STATUS = ["On site", "Called off", "Returned"]
R_LIVE = ("On site",)
USUAL_RENTALS = [("Service", "Dumpster"), ("Service", "Portable toilet"), ("Rental", "Temporary fence"),
                 ("Rental", "Scaffold"), ("Rental", "Lift or telehandler"), ("Rental", "Excavator or skid steer"),
                 ("Rental", "Pump or dehumidifier"), ("Rental", "Temporary heat")]
LOCKUP = ["Every exterior door and window is locked, including the ones the crew opened",
          "Openings into the house are closed or covered and weathertight for the night",
          "The dust wall is sealed and the family's side of the house is clean",
          "Power is off to tools and anything not needed; cords are up; heaters are off or safe to leave",
          "Water is off where it should be; nothing left dripping or filling",
          "Holes, trenches and stair openings are covered or fenced",
          "Ladders are down and locked up; tools are locked or off site",
          "Nails and scrap are picked up from the driveway, walks and yard",
          "The gate is closed, the lockbox is shut, and the alarm is set if there is one"]
SOON = 2                       # days: a rental due back this soon, or a delivery this close, is worth a line


def _d(value):
    try:
        return date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def _tidy(v, n):
    return " ".join(str(v or "").split())[:n]


def _num(v):
    try:
        return round(float(v), 2) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _say(level, text):
    st.session_state.setdefault("_site_msgs", []).append((level, text))


def _warn(status):
    note = projects.save_note(status)
    if note:
        _say("warning", note)


def _rows(pid, col, key):
    store = st.session_state.setdefault(key, {})
    if pid not in store:
        store[pid] = firebase.doc_list(col, where=("project_id", "==", pid), limit=2000) if firebase.is_live() else []
    return store[pid]


def deliveries(pid):
    return _rows(pid, COL_DELIVERIES, "_deliveries")


def rentals(pid):
    return _rows(pid, COL_RENTALS, "_rentals")


def lockups(pid):
    return _rows(pid, COL_LOCKUPS, "_lockups")


def _save(col, pid, rec, key=None):
    rec["updated"] = datetime.now().isoformat()
    ok = firebase.doc_set(col, f"{pid}_{key or rec['n']}", rec)
    return "cloud" if ok else ("lost" if firebase.is_live() else "session")


def _next(rows):
    return max([int(r.get("n") or 0) for r in rows] + [0]) + 1


def _me():
    return (users.current() or {}).get("name") or st.session_state.get("daily_by", "") or ""


def new_delivery(pid, what, supplier="", due=None, where=""):
    rows = deliveries(pid)
    rec = {"project_id": pid, "n": _next(rows), "what": _tidy(what, 200), "supplier": _tidy(supplier, 80),
           "due": due.isoformat() if hasattr(due, "isoformat") else str(due or ""), "status": "Expected",
           "arrived": "", "where": _tidy(where, 120), "problem": "", "checked_by": "", "photo_ids": [],
           "created": datetime.now().isoformat()}
    rows.append(rec)
    return rec, _save(COL_DELIVERIES, pid, rec)


def new_rental(pid, item, kind="Rental", vendor="", phone="", start=None, back=None, rate=None, per="week"):
    rows = rentals(pid)
    rec = {"project_id": pid, "n": _next(rows), "kind": kind if kind in R_KINDS else "Rental",
           "item": _tidy(item, 120), "vendor": _tidy(vendor, 80), "phone": _tidy(phone, 40),
           "start": (start or date.today()).isoformat(), "back": back.isoformat() if hasattr(back, "isoformat") else "",
           "rate": _num(rate), "per": per if per in ("day", "week", "month") else "week", "status": "On site",
           "ended": "", "notes": "", "created": datetime.now().isoformat()}
    rows.append(rec)
    return rec, _save(COL_RENTALS, pid, rec)


# --------------------------------------------------------------- the reading

def delivery_standing(d, today):
    """(text, tone) for one delivery."""
    status, due = d.get("status", "Expected"), _d(d.get("due"))
    if status == D_PROBLEM:
        return "Short or damaged: " + (_tidy(d.get("problem"), 60) or "say what, and call the supplier"), "act"
    if status != "Expected":
        return status, ""
    if not due:
        return "Expected; no date", "watch"
    days = (due - today).days
    if days < 0:
        return f"Was due {due:%b} {due.day}, {-days} day{'s' if days != -1 else ''} ago", "act"
    if days == 0:
        return "Due today", "watch"
    if days <= SOON:
        return f"Due {due:%a %b} {due.day}", "watch"
    return f"Due {due:%b} {due.day}", ""


def on_rent(r, today):
    """Days it has been on site, and what that has cost so far (or None with no rate)."""
    start, end = _d(r.get("start")), _d(r.get("ended")) if r.get("status") != "On site" else today
    if not start:
        return 0, None
    days = max(0, ((end or today) - start).days) + 1
    rate = _num(r.get("rate"))
    if rate is None:
        return days, None
    per = {"day": 1, "week": 7, "month": 30}.get(r.get("per"), 7)
    periods = -(-days // per)                      # billed by the started period, as rental yards do
    return days, round(periods * rate, 2)


def rental_standing(r, today):
    """(text, tone) for one rental or service."""
    if r.get("status") != "On site":
        return r.get("status", ""), ""
    back, service = _d(r.get("back")), r.get("kind") == "Service"
    days, _ = on_rent(r, today)
    if not back:
        return f"On site {days} day{'s' if days != 1 else ''}; no {'next service' if service else 'return'} date", "watch"
    left = (back - today).days
    word = "Service due" if service else "Due back"
    if left < 0:
        return f"{word} {back:%b} {back.day}, {-left} day{'s' if left != -1 else ''} ago" + \
            ("" if service else ": still costing money"), "act"
    if left <= SOON:
        return f"{word} {'today' if left == 0 else back.strftime('%a %b ') + str(back.day)}" + \
            ("" if service else ": call it off"), "watch"
    return f"{word} {back:%b} {back.day}", ""


def last_lockup(pid):
    rows = [r for r in lockups(pid) if r.get("at")]
    return max(rows, key=lambda r: r["at"]) if rows else None


def brief(pid, today):
    """(act lines, watch lines, anything on record) for the Today page."""
    act, watch = [], []
    for d in sorted(deliveries(pid), key=lambda d: (d.get("due") or "9", d.get("n", 0))):
        text, tone = delivery_standing(d, today)
        line = f"Delivery: {_tidy(d.get('what'), 60)}" + (f" ({d['supplier']})" if d.get("supplier") else "") + \
               f" — {text[0].lower() + text[1:]}"
        (act if tone == "act" else watch if tone == "watch" else []).append(line)
    for r in sorted(rentals(pid), key=lambda r: (r.get("back") or "9", r.get("n", 0))):
        text, tone = rental_standing(r, today)
        line = f"{r.get('item')}" + (f" ({r['vendor']})" if r.get("vendor") else "") + f" — {text[0].lower() + text[1:]}"
        (act if tone == "act" else watch if tone == "watch" else []).append(line)
    return act, watch, bool(deliveries(pid) or rentals(pid))


def due_on(pid, day):
    """Deliveries still expected on this day (for tomorrow's call list)."""
    return [d for d in deliveries(pid) if d.get("status") == "Expected" and _d(d.get("due")) == day]


# --------------------------------------------------------------------- pages

def _msgs():
    for level, text in st.session_state.pop("_site_msgs", []):
        getattr(st, level, st.info)(text)


def render_deliveries(proj):
    pid, today = proj["id"], date.today()
    ui.title("Deliveries", "What is coming and when, and what actually arrived. Check each one against the order "
                           "while the driver is there, and photograph damage before anything is moved.")
    _msgs()
    rows = deliveries(pid)
    with ui.adder("Add a delivery", empty=not rows):
        with st.form("del_add", clear_on_submit=True, border=ui.CLASSIC):
            c1, c2, c3, c4, c5 = st.columns([2.6, 1.6, 1.2, 1.8, 0.8], vertical_alignment="bottom")
            what = c1.text_input("What", placeholder="Windows, 14 units")
            supplier = c2.text_input("From", placeholder="ABC Supply")
            due = c3.date_input("Due", value=None, format="MM/DD/YYYY")
            where = c4.text_input("Where it goes", placeholder="Garage, off the floor")
            add = c5.form_submit_button("Add", type="primary", **compat.stretch())
    if add:
        if what.strip():
            _, status = new_delivery(pid, what, supplier, due, where)
            _warn(status)
            st.rerun()
        else:
            st.warning("Say what is being delivered.")
    if not rows:
        st.info("Nothing expected. Add each delivery when the order is placed; it shows on Today the day before "
                "it is due, and on tomorrow's call list.")
        return
    live = [d for d in rows if d.get("status") == "Expected"]
    m = st.columns(4)
    m[0].metric("Expected", len(live))
    m[1].metric("Due in the next 2 days", sum(1 for d in live if _d(d.get("due")) and 0 <= (_d(d["due"]) - today).days <= SOON))
    m[2].metric("Overdue", sum(1 for d in live if _d(d.get("due")) and _d(d["due"]) < today))
    m[3].metric("Short or damaged, open", sum(1 for d in rows if d.get("status") == D_PROBLEM))
    mark = {"act": "🔴 ", "watch": "🟠 ", "": ""}
    order = sorted(rows, key=lambda d: (d.get("status") not in ("Expected", D_PROBLEM), d.get("due") or "9", d.get("n", 0)))

    def label(k):
        d = next(x for x in order if x["n"] == k)
        text, tone = delivery_standing(d, today)
        return f"{mark[tone]}#{d['n']} · {_tidy(d.get('what'), 44)} · {text}"

    if st.session_state.get("del_pick") not in [d["n"] for d in order]:
        st.session_state["del_pick"] = order[0]["n"]
    n = st.selectbox("Delivery", [d["n"] for d in order], key="del_pick", format_func=label)
    d = next(x for x in order if x["n"] == n)
    with st.form(f"del_edit_{n}", border=True):
        c1, c2, c3 = st.columns([2.6, 1.6, 1.2])
        what = c1.text_input("What", value=d.get("what", ""))
        supplier = c2.text_input("From", value=d.get("supplier", ""))
        due = c3.date_input("Due", value=_d(d.get("due")), format="MM/DD/YYYY")
        c4, c5, c6 = st.columns([1.8, 1.2, 2.4])
        status = c4.selectbox("Status", D_STATUS, index=D_STATUS.index(d.get("status")) if d.get("status") in D_STATUS else 0)
        arrived = c5.date_input("Arrived", value=_d(d.get("arrived")), format="MM/DD/YYYY")
        where = c6.text_input("Where it was put", value=d.get("where", ""))
        problem = st.text_input("What was short or damaged", value=d.get("problem", ""),
                                placeholder="2 of 14 windows have cracked glass; one screen missing")
        files = st.file_uploader("Photographs (the load, the packing slip, any damage)",
                                 type=["jpg", "jpeg", "png", "heic", "webp"], accept_multiple_files=True,
                                 key=f"del_up_{n}_{st.session_state.get('_del_up', 0)}")
        save = st.form_submit_button("Save", type="primary")
    if save:
        came = status != "Expected" and status != "Cancelled"
        d.update(what=_tidy(what, 200) or d.get("what", ""), supplier=_tidy(supplier, 80),
                 due=due.isoformat() if due else "", status=status, where=_tidy(where, 120),
                 arrived=(arrived or today).isoformat() if came else "", problem=_tidy(problem, 300),
                 checked_by=_me() if came else d.get("checked_by", ""))
        if files:
            before = {p.get("id") for p in photos.list_photos(pid)}
            _, problems = photos.add_photos(pid, files, caption=f"Delivery {d['n']}: {_tidy(d['what'], 60)}", area="Deliveries")
            d["photo_ids"] = (list(d.get("photo_ids") or []) + [p["id"] for p in photos.list_photos(pid)
                                                                 if p.get("id") not in before])[:40]
            for p in problems:
                _say("warning", p)
        _warn(_save(COL_DELIVERIES, pid, d))
        if status == D_PROBLEM and not (d.get("photo_ids") and d.get("problem")):
            _say("warning", "Short or damaged: write down exactly what, photograph it, and note it on the driver's "
                            "copy before signing. Then call the supplier today.")
        st.session_state["_del_up"] = st.session_state.get("_del_up", 0) + 1
        st.rerun()
    by_id = {p.get("id"): p for p in photos.list_photos(pid)}
    pics = [(by_id[i], photos.photo_bytes(by_id[i])) for i in (d.get("photo_ids") or [])[:8] if i in by_id]
    pics = [(m_, b) for m_, b in pics if b]
    if pics:
        cols = st.columns(4)
        for k, (meta, data) in enumerate(pics):
            cols[k % 4].image(data, **compat.stretch())
    with st.popover("Delete this delivery"):
        if st.button("Delete it", key=f"del_del_{n}"):
            rows[:] = [x for x in rows if x.get("n") != n]
            if firebase.is_live() and not firebase.doc_delete(COL_DELIVERIES, f"{pid}_{n}"):
                _say("warning", "It could not be removed from the cloud and will come back next session.")
            st.session_state.pop("del_pick", None)
            st.rerun()


def render_rentals(proj):
    pid, today = proj["id"], date.today()
    ui.title("Rentals", "Anything costing money by the day or needing regular service: lifts, scaffold, the "
                        "dumpster, the portable toilet. When each came, when it goes back, and what it has cost.")
    _msgs()
    rows = rentals(pid)
    with ui.adder("Add a rental or a service", empty=not rows):
        with st.form("rent_add", clear_on_submit=True, border=ui.CLASSIC):
            c1, c2, c3, c4 = st.columns([1.1, 2.2, 1.7, 1.3], vertical_alignment="bottom")
            kind = c1.selectbox("Kind", R_KINDS)
            item = c2.text_input("What", placeholder="19 ft scissor lift")
            vendor = c3.text_input("From", placeholder="Sunbelt")
            phone = c4.text_input("Their phone")
            c5, c6, c7, c8, c9 = st.columns([1.2, 1.4, 1.1, 1.0, 0.8], vertical_alignment="bottom")
            start = c5.date_input("Came on", value=today, format="MM/DD/YYYY")
            back = c6.date_input("Due back / next service", value=None, format="MM/DD/YYYY")
            rate = c7.number_input("Rate ($)", value=None, min_value=0.0, step=25.0, format="%.2f")
            per = c8.selectbox("Per", ["week", "day", "month"])
            add = c9.form_submit_button("Add", type="primary", **compat.stretch())
    if add:
        if item.strip():
            _, status = new_rental(pid, item, kind, vendor, phone, start, back, rate, per)
            _warn(status)
            st.rerun()
        else:
            st.warning("Say what it is.")
    if not rows:
        st.info("Nothing on rent. Add each item the day it lands; the day it should go back shows on Today.")
        return
    live = [r for r in rows if r.get("status") == "On site"]
    spent = sum(on_rent(r, today)[1] or 0 for r in rows)
    m = st.columns(4)
    m[0].metric("On site now", len(live))
    m[1].metric("Due back or for service in 2 days", sum(1 for r in live if rental_standing(r, today)[1] == "watch" and _d(r.get("back"))))
    m[2].metric("Overdue", sum(1 for r in live if rental_standing(r, today)[1] == "act"))
    m[3].metric("Cost so far", f"${spent:,.0f}", help="For the items with a rate, billed by each started day, week or month.")
    mark = {"act": "🔴 ", "watch": "🟠 ", "": ""}
    view = []
    for r in sorted(rows, key=lambda r: (r.get("status") != "On site", r.get("back") or "9", r.get("n", 0))):
        text, tone = rental_standing(r, today)
        days, cost = on_rent(r, today)
        view.append({"No.": r["n"], "Kind": r.get("kind", "Rental"), "What": r.get("item", ""), "From": r.get("vendor", ""),
                     "Phone": r.get("phone", ""), "Standing": mark[tone] + text, "Came on": _d(r.get("start")),
                     "Due back / service": _d(r.get("back")), "Status": r.get("status", "On site"),
                     "Days": days, "Rate": _num(r.get("rate")), "Per": r.get("per", "week"), "Cost so far": cost,
                     "Notes": r.get("notes", "")})
    ver = st.session_state.get("_rent_ver", 0)
    edited = st.data_editor(
        view, key=f"rent_tbl_{ver}", hide_index=True, **compat.stretch(), height=min(560, 74 + 35 * len(view)),
        disabled=["No.", "Standing", "Days", "Cost so far"],
        column_config={
            "No.": st.column_config.NumberColumn(width=50),
            "Kind": st.column_config.SelectboxColumn(options=R_KINDS, required=True, width=90),
            "What": st.column_config.TextColumn(width="medium", required=True),
            "From": st.column_config.TextColumn(width=120), "Phone": st.column_config.TextColumn(width=115),
            "Standing": st.column_config.TextColumn(width=250),
            "Came on": st.column_config.DateColumn(format="MM/DD/YYYY", width=105),
            "Due back / service": st.column_config.DateColumn(format="MM/DD/YYYY", width=125),
            "Status": st.column_config.SelectboxColumn(options=R_STATUS, required=True, width=105),
            "Days": st.column_config.NumberColumn(width=60),
            "Rate": st.column_config.NumberColumn(format="dollar", min_value=0.0, width=90),
            "Per": st.column_config.SelectboxColumn(options=["day", "week", "month"], required=True, width=80),
            "Cost so far": st.column_config.NumberColumn(format="dollar", width=105),
            "Notes": st.column_config.TextColumn(width="medium"),
        })
    by_n = {r["n"]: r for r in rows}
    iso = lambda d: d.isoformat()[:10] if hasattr(d, "isoformat") else _tidy(d, 10)
    changed, status = 0, "cloud"
    for row in edited:
        r = by_n.get(row.get("No."))
        if not r:
            continue
        new = {"kind": row.get("Kind") if row.get("Kind") in R_KINDS else "Rental", "item": _tidy(row.get("What"), 120) or r.get("item", ""),
               "vendor": _tidy(row.get("From"), 80), "phone": _tidy(row.get("Phone"), 40), "start": iso(row.get("Came on")) or r.get("start", ""),
               "back": iso(row.get("Due back / service")), "status": row.get("Status") if row.get("Status") in R_STATUS else "On site",
               "rate": _num(row.get("Rate")), "per": row.get("Per") if row.get("Per") in ("day", "week", "month") else "week",
               "notes": _tidy(row.get("Notes"), 300)}
        old = {"kind": r.get("kind", "Rental"), "item": _tidy(r.get("item"), 120), "vendor": _tidy(r.get("vendor"), 80),
               "phone": _tidy(r.get("phone"), 40), "start": _tidy(r.get("start"), 10), "back": _tidy(r.get("back"), 10),
               "status": r.get("status", "On site"), "rate": _num(r.get("rate")), "per": r.get("per", "week"),
               "notes": _tidy(r.get("notes"), 300)}
        if new != old:
            if new["status"] != "On site" and old["status"] == "On site":
                new["ended"] = today.isoformat()          # the meter stops the day it is called off
            elif new["status"] == "On site":
                new["ended"] = ""
            r.update(new)
            got = _save(COL_RENTALS, pid, r)
            status = got if got != "cloud" else status
            changed += 1
    if changed:
        _warn(status)
        st.session_state._rent_ver = ver + 1
        st.rerun()
    with st.popover("Delete a line"):
        pick = st.selectbox("Which", [f"{r['n']} — {r.get('item', '')}" for r in sorted(rows, key=lambda r: r.get("n", 0))],
                            key="rent_del_pick")
        if st.button("Delete it", key="rent_del_go"):
            n = int(pick.split(" — ")[0])
            rows[:] = [r for r in rows if r.get("n") != n]
            if firebase.is_live() and not firebase.doc_delete(COL_RENTALS, f"{pid}_{n}"):
                _say("warning", "It could not be removed from the cloud and will come back next session.")
            st.rerun()


def lockup_checks(proj):
    return LOCKUP + [c for c in (proj.get("lockup_extra") or []) if c]


def render_lockup(proj, compact=False):
    """compact: for the phone screen: no heading, no history."""
    pid, today = proj["id"], date.today()
    if not compact:
        ui.title("Lock-up", "The end-of-day walk, ticked off, with a photograph and the time. Half a minute, and "
                            "it is the record when someone asks whether the house was left secure.")
        _msgs()
    checks = lockup_checks(proj)
    rec = next((r for r in lockups(pid) if r.get("date") == today.isoformat()), None)
    if rec and rec.get("at"):
        at = datetime.fromisoformat(rec["at"])
        st.success(f"Locked up today at {at:%I:%M %p}".replace(" 0", " ") + (f" by {rec['by']}" if rec.get("by") else "")
                   + (f". {len(rec.get('photo_ids') or [])} photograph(s) on file." if rec.get("photo_ids") else "."))
        missed = [c for c in checks if c not in (rec.get("done") or [])]
        if missed:
            st.warning("Left unticked: " + "; ".join(missed))
        if st.button("Do it again (something changed)", key="lock_again"):
            rec["at"] = ""
            _save(COL_LOCKUPS, pid, rec, key=today.isoformat())
            st.rerun()
    else:
        with st.form("lock_form", border=True):
            done = [c for k, c in enumerate(checks) if st.checkbox(c, key=f"lock_{today.isoformat()}_{k}")]
            note = st.text_input("Anything left as it is, and why", placeholder="Side gate left unlocked for the 6 a.m. concrete truck")
            files = st.file_uploader("A photograph of the house as you leave it", type=["jpg", "jpeg", "png", "heic", "webp"],
                                     accept_multiple_files=True, key=f"lock_up_{st.session_state.get('_lock_up', 0)}")
            go = st.form_submit_button("Locked up", type="primary")
        if go:
            rec = rec or {"project_id": pid, "date": today.isoformat(), "photo_ids": []}
            if rec not in lockups(pid):
                lockups(pid).append(rec)
            rec.update(done=done, note=_tidy(note, 300), at=datetime.now().isoformat(timespec="seconds"), by=_me())
            if files:
                before = {p.get("id") for p in photos.list_photos(pid)}
                _, problems = photos.add_photos(pid, files, caption=f"Lock-up {today:%b} {today.day}", area="Lock-up")
                rec["photo_ids"] = list(rec.get("photo_ids") or []) + [p["id"] for p in photos.list_photos(pid)
                                                                      if p.get("id") not in before]
                for p in problems:
                    _say("warning", p)
            _warn(_save(COL_LOCKUPS, pid, rec, key=today.isoformat()))
            if len(done) < len(checks):
                _say("warning", f"Recorded, with {len(checks) - len(done)} of {len(checks)} left unticked.")
            st.session_state["_lock_up"] = st.session_state.get("_lock_up", 0) + 1
            st.rerun()
    if compact:
        return
    if not users.view_only():
        with st.expander("Add a check of your own for this job"):
            with st.form("lock_extra", clear_on_submit=True, border=False):
                text = st.text_input("Check", placeholder="Pool gate latched")
                if st.form_submit_button("Add") and text.strip():
                    extra = list(proj.get("lockup_extra") or []) + [_tidy(text, 160)]
                    proj["lockup_extra"] = extra
                    _warn(projects.update_project(pid, lockup_extra=extra))
                    st.rerun()
            for k, c in enumerate(proj.get("lockup_extra") or []):
                a, b = st.columns([5, 1])
                a.write(c)
                if b.button("Remove", key=f"lock_rm_{k}"):
                    extra = [x for j, x in enumerate(proj.get("lockup_extra") or []) if j != k]
                    proj["lockup_extra"] = extra
                    _warn(projects.update_project(pid, lockup_extra=extra))
                    st.rerun()
    past = sorted([r for r in lockups(pid) if r.get("at")], key=lambda r: r["at"], reverse=True)
    if past:
        st.markdown('<div class="module-tag">On record</div>', unsafe_allow_html=True)
        st.dataframe([{"Date": r.get("date"), "Time": datetime.fromisoformat(r["at"]).strftime("%I:%M %p"),
                       "By": r.get("by", ""), "Ticked": f"{len(r.get('done') or [])} of {len(checks)}",
                       "Photos": len(r.get("photo_ids") or []), "Note": r.get("note", "")} for r in past[:60]],
                     hide_index=True, **compat.stretch(), height=min(400, 40 + 35 * len(past[:60])))
