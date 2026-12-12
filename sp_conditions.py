"""Conditions: the house as it was before you touched it, and what turned up
once you opened it.

Two records that protect a builder working on somebody's home.

BEFORE WE STARTED is a room-by-room record, with photographs, of the existing
house and grounds on the day work began: the cracked plaster, the stained
ceiling, the chipped driveway. Printed and signed by the owner, it is the
answer to "your crew did that" six months later.

DISCOVERIES is the log of what was hidden: rot behind the siding, wiring with
no ground, a wall with no header, an old oil tank. Each one records what was
found, where, the photographs, WHO was told and WHEN -- because the argument
is never about the rot, it is about whether the owner was told before money
was spent. A discovery can be printed as a notice to the owner and turned
into a change, so the price and the days follow the same record.

Nothing here is AI.
"""
import io
from datetime import date, datetime

import streamlit as st

import sp_ui as ui

import sp_compat as compat
import sp_firebase as firebase
import sp_photos as photos
import sp_plan as plans
import sp_projects as projects
import sp_rfi as pdfkit
from sp_config import COL_DISCOVERIES, COL_SURVEY

STATES = ["Good", "Worn", "Damaged", "Not accessible"]
ROOMS = ["Front of house", "Driveway and walks", "Yard and landscaping along the access path", "Side and rear of house",
         "Roof and gutters (from the ground)", "Entry and hall", "Kitchen", "Living room", "Dining room", "Bedrooms",
         "Bathrooms", "Stairs", "Basement or crawl space", "Attic", "Garage",
         "Rooms next to the work", "Floors on the path the crew will use"]
KINDS = ["Rot or water damage", "Structure", "Electrical", "Plumbing", "Mechanical",
         "Hazard: lead, asbestos, mold", "Soil, rock or water in the ground", "Buried or abandoned item",
         "Pests", "Not built as the drawings show", "Other"]
HOW = ["In person", "Phone", "Text", "Email", "Not told yet"]
STATUSES = ["Open", "Owner told", "Priced", "Approved to proceed", "Resolved", "No action needed"]
DONE = ("Resolved", "No action needed")
TELL_WITHIN = 1               # days: a discovery the owner hasn't heard about for longer than this is late
MAX_PHOTOS = 8


def _d(value):
    try:
        return date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def _tidy(v, n):
    return " ".join(str(v or "").split())[:n]


def _say(level, text):
    st.session_state.setdefault("_cond_msgs", []).append((level, text))


def _warn(status):
    note = projects.save_note(status)
    if note:
        _say("warning", note)


def _rows(pid, col, key):
    store = st.session_state.setdefault(key, {})
    if pid not in store:
        store[pid] = firebase.doc_list(col, where=("project_id", "==", pid), limit=1000) if firebase.is_live() else []
    return store[pid]


def survey(pid):
    return _rows(pid, COL_SURVEY, "_survey")


def discoveries(pid):
    return _rows(pid, COL_DISCOVERIES, "_discoveries")


def _save(col, pid, rec):
    rec["updated"] = datetime.now().isoformat()
    ok = firebase.doc_set(col, f"{pid}_{rec['n']}", rec)
    return "cloud" if ok else ("lost" if firebase.is_live() else "session")


def _next(rows):
    return max([int(r.get("n") or 0) for r in rows] + [0]) + 1


def new_area(pid, area, state="Good", note=""):
    rows = survey(pid)
    rec = {"project_id": pid, "n": _next(rows), "area": _tidy(area, 80), "state": state if state in STATES else "Good",
           "note": str(note or "").strip()[:1200], "photo_ids": [], "created": datetime.now().isoformat()}
    rows.append(rec)
    return rec, _save(COL_SURVEY, pid, rec)


def new_discovery(pid, where, what, kind="Other", found=None):
    rows = discoveries(pid)
    rec = {"project_id": pid, "n": _next(rows), "found": (found or date.today()).isoformat(),
           "where": _tidy(where, 100), "what": str(what or "").strip()[:1500],
           "kind": kind if kind in KINDS else "Other", "stopped": False, "told_who": "", "told_on": "",
           "told_how": "Not told yet", "status": "Open", "change_n": 0, "photo_ids": [], "notes": "",
           "created": datetime.now().isoformat()}
    rows.append(rec)
    return rec, _save(COL_DISCOVERIES, pid, rec)


def add_photos(pid, rec, files, caption):
    """Put uploaded pictures in the photo library and tie them to this record. -> (added, problems)"""
    before = {p.get("id") for p in photos.list_photos(pid)}
    added, problems = photos.add_photos(pid, files, caption=caption, area=rec.get("area") or rec.get("where") or "")
    new = [p["id"] for p in photos.list_photos(pid) if p.get("id") not in before]
    rec["photo_ids"] = (list(rec.get("photo_ids") or []) + new)[:60]
    return added, problems


def _pics(pid, ids, limit=MAX_PHOTOS):
    by_id = {p.get("id"): p for p in photos.list_photos(pid)}
    out = []
    for i in (ids or [])[:limit]:
        meta = by_id.get(i)
        data = photos.photo_bytes(meta) if meta else None
        if data:
            out.append((meta, data))
    return out


# --------------------------------------------------------------- the reading

def standing(d, today):
    """(text, tone) for one discovery."""
    status = d.get("status", "Open")
    if status in DONE:
        return status, ""
    found = _d(d.get("found")) or today
    age = (today - found).days
    told = d.get("told_how") not in (None, "", "Not told yet") and bool(d.get("told_on"))
    if not told:
        if age > TELL_WITHIN:
            return f"Owner not told, {age} days on", "act"
        return "Tell the owner today, before any work on it", "act" if d.get("stopped") else "watch"
    if status in ("Open", "Owner told"):
        return "Owner told; needs a price and a decision", "watch" if age > 3 else ""
    if status == "Priced":
        return "Priced; waiting on the owner's go-ahead", "watch"
    return "Approved; work it and close it", ""


def brief(pid, today):
    """(act lines, watch lines, how many still open, total) for the Today page."""
    act, watch, rows = [], [], discoveries(pid)
    for d in sorted(rows, key=lambda d: (d.get("found", ""), d.get("n", 0))):
        text, tone = standing(d, today)
        line = f"{_tidy(d.get('what'), 70)} ({d.get('where') or 'no location'}) — {text[0].lower() + text[1:]}"
        if tone == "act":
            act.append(line)
        elif tone == "watch":
            watch.append(line)
    return act, watch, sum(1 for d in rows if d.get("status") not in DONE), len(rows)


# ------------------------------------------------------------------ printing

def _photo_grid(pdf, pics, cap):
    C = pdfkit._clean
    col, top = 0, pdf.get_y() + 2
    for meta, data in pics:
        if col == 0 and top + 70 > pdfkit.PAGE_H - pdfkit.BOTTOM_MARGIN:
            pdf.add_page()
            top = pdf.get_y()
        x = 14 + col * 96
        try:
            pdf.image(io.BytesIO(data), x=x, y=top, w=92, h=58, keep_aspect_ratio=True)
        except Exception:
            pass
        pdf.set_xy(x, top + 59)
        pdf.set_font("helvetica", "", 7)
        pdf.set_text_color(*pdfkit.STEEL)
        pdf.cell(92, 4, C(cap(meta))[:80])
        col += 1
        if col == 2:
            col, top = 0, top + 67
    pdf.set_y(top + (67 if col else 0))


def _taken(meta):
    t = str(meta.get("taken") or meta.get("uploaded") or "")[:16].replace("T", " ")
    return f"Photo taken {t}" if meta.get("dated") else f"Photo added {t}"


def _sign(pdf, left, right):
    if pdf.get_y() > pdfkit.PAGE_H - pdfkit.BOTTOM_MARGIN - 30:
        pdf.add_page()
    pdf.ln(12)
    y = pdf.get_y()
    pdf.set_draw_color(*pdfkit.INK)
    pdf.line(14, y, 100, y)
    pdf.line(112, y, 198, y)
    pdf.set_font("helvetica", "", 8)
    pdf.set_text_color(*pdfkit.STEEL)
    pdf.set_xy(14, y + 1)
    pdf.cell(86, 4, left)
    pdf.set_xy(112, y + 1)
    pdf.cell(86, 4, right)
    pdf.ln(8)


def survey_pdf(proj, rows, pics_for, company=""):
    """pics_for(rec) -> [(meta, bytes)]."""
    C = pdfkit._clean
    today = date.today()
    pdf = pdfkit._RFIDoc(company or projects.company(proj), "", title="EXISTING CONDITIONS", tag="BEFORE WORK BEGAN")
    pdf.add_page()
    grid = [("Project", proj.get("name", "")), ("Recorded", f"{today:%B} {today.day}, {today.year}")]
    if proj.get("address"):
        grid.insert(1, ("Address", proj["address"]))
    if proj.get("client"):
        grid.insert(1, ("Owner", proj["client"]))
    pdfkit._field_grid(pdf, grid)
    pdfkit._section(pdf, "What this is", "A record of the condition of the existing house and grounds before "
                    "construction began, made so that both the owner and the builder can tell later what was "
                    "already there. It is not an inspection of the house and makes no statement about anything "
                    "that could not be seen.")
    for r in sorted(rows, key=lambda r: r.get("n", 0)):
        body = f"Condition: {r.get('state', 'Good')}" + (f"\n{r['note']}" if str(r.get("note", "")).strip() else "")
        pdfkit._section(pdf, r.get("area") or f"Area {r.get('n')}", body)
        pics = pics_for(r)
        if pics:
            _photo_grid(pdf, pics, _taken)
    _sign(pdf, "Owner, and date", "Builder, and date")
    return bytes(pdf.output())


def notice_pdf(proj, d, pics, company=""):
    found = _d(d.get("found"))
    pdf = pdfkit._RFIDoc(company or projects.company(proj), d.get("n"), title="NOTICE OF CONCEALED CONDITION",
                         tag=f"DISCOVERY #{d.get('n')}")
    pdf.add_page()
    grid = [("Project", proj.get("name", "")), ("Found", f"{found:%A, %B} {found.day}, {found.year}" if found else ""),
            ("Where", d.get("where", "")), ("Kind", d.get("kind", ""))]
    if proj.get("client"):
        grid.insert(1, ("To", proj["client"]))
    pdfkit._field_grid(pdf, grid)
    pdfkit._section(pdf, "What was found", d.get("what", ""))
    pdfkit._section(pdf, "What this means", (
        "This condition was hidden until the work exposed it and is not part of the contract work as priced. "
        + ("Work in this area has stopped until we hear from you. " if d.get("stopped") else
           "Work elsewhere is continuing; nothing will be done to this condition without your go-ahead. ")
        + "We will follow with the cost and any effect on the schedule" +
        (f" (change {d['change_n']})." if d.get("change_n") else ".")))
    if d.get("told_on") and d.get("told_how") not in ("", "Not told yet"):
        told = _d(d.get("told_on"))
        pdfkit._section(pdf, "First told", f"{d.get('told_who') or 'The owner'} was told "
                        f"{d['told_how'].lower()} on {told:%B} {told.day}, {told.year}." if told else "")
    if pics:
        _photo_grid(pdf, pics, _taken)
    _sign(pdf, "Received by owner, and date", "Builder, and date")
    return bytes(pdf.output())


# --------------------------------------------------------------------- pages

def _survey(proj, today):
    pid = proj["id"]
    rows = survey(pid)
    st.caption("Walk the house and grounds with the owner before the first day of work. One line per room or "
               "area, a few photographs of each, and anything already cracked, stained, chipped or worn written "
               "down. Then print it and both sign.")
    with ui.adder("Add a room or area", empty=not rows):
        with st.form("surv_add", clear_on_submit=True, border=ui.CLASSIC):
            c1, c2 = st.columns([2.4, 1.2])
            area = c1.text_input("Room or area", placeholder="Kitchen")
            state = c2.selectbox("Condition", STATES)
            note = st.text_area("What is already there", height=70,
                                placeholder="Hairline crack in ceiling at window wall. Scratch on floor by fridge.")
            files = st.file_uploader("Photographs", type=["jpg", "jpeg", "png", "heic", "webp"],
                                     accept_multiple_files=True, key=f"surv_up_{st.session_state.get('_surv_up', 0)}")
            add = st.form_submit_button("Add", type="primary")
    if add:
        if area.strip():
            rec, status = new_area(pid, area, state, note)
            if files:
                _, problems = add_photos(pid, rec, files, f"Before work: {rec['area']}")
                status = _save(COL_SURVEY, pid, rec)
                for p in problems:
                    _say("warning", p)
            _warn(status)
            st.session_state["_surv_up"] = st.session_state.get("_surv_up", 0) + 1
            st.rerun()
        else:
            st.warning("Name the room or area.")
    if not rows:
        st.info("Nothing recorded yet. Add areas one at a time above, or start from the usual list and fill "
                "each in as you walk.")
        if st.button("Start from the usual rooms and areas", key="surv_seed"):
            status = "cloud"
            for name in ROOMS:
                _, got = new_area(pid, name)
                status = got if got != "cloud" else status
            _warn(status)
            st.rerun()
        return

    with_pics = sum(1 for r in rows if r.get("photo_ids"))
    m = st.columns(4)
    m[0].metric("Areas recorded", len(rows))
    m[1].metric("With photographs", with_pics)
    m[2].metric("Photographs", sum(len(r.get("photo_ids") or []) for r in rows))
    m[3].metric("Already worn or damaged", sum(1 for r in rows if r.get("state") in ("Worn", "Damaged")))
    if with_pics < len(rows):
        st.warning(f"{len(rows) - with_pics} area{'s have' if len(rows) - with_pics != 1 else ' has'} no "
                   f"photograph. A line without a picture is your word against theirs.")

    order = sorted(rows, key=lambda r: r.get("n", 0))
    n = st.selectbox("Area", [r["n"] for r in order], key="surv_pick",
                     format_func=lambda k: (lambda r: f"{r['n']}. {r.get('area', '')} — {r.get('state', 'Good')}"
                                            f" · {len(r.get('photo_ids') or [])} photos")(
                         next(r for r in order if r["n"] == k)))
    rec = next(r for r in order if r["n"] == n)
    with st.form(f"surv_edit_{n}", border=True):
        c1, c2 = st.columns([2.4, 1.2])
        area = c1.text_input("Room or area", value=rec.get("area", ""))
        state = c2.selectbox("Condition", STATES, index=STATES.index(rec.get("state")) if rec.get("state") in STATES else 0)
        note = st.text_area("What is already there", value=rec.get("note", ""), height=80)
        files = st.file_uploader("Add photographs", type=["jpg", "jpeg", "png", "heic", "webp"],
                                 accept_multiple_files=True, key=f"surv_more_{n}_{st.session_state.get('_surv_up', 0)}")
        c3, c4, _ = st.columns([1, 1.2, 3])
        save = c3.form_submit_button("Save", type="primary", **compat.stretch())
        drop = c4.form_submit_button("Delete this area", **compat.stretch())
    if save:
        rec.update(area=_tidy(area, 80) or rec.get("area", ""), state=state, note=note.strip()[:1200])
        if files:
            _, problems = add_photos(pid, rec, files, f"Before work: {rec['area']}")
            for p in problems:
                _say("warning", p)
        _warn(_save(COL_SURVEY, pid, rec))
        st.session_state["_surv_up"] = st.session_state.get("_surv_up", 0) + 1
        st.rerun()
    if drop:
        rows[:] = [r for r in rows if r.get("n") != n]
        if firebase.is_live() and not firebase.doc_delete(COL_SURVEY, f"{pid}_{n}"):
            _say("warning", "That line could not be removed from the cloud and will come back next session.")
        st.session_state.pop("surv_pick", None)
        _say("info", "Area removed. Its photographs are still in the photo library.")
        st.rerun()
    pics = _pics(pid, rec.get("photo_ids"), 12)
    if pics:
        cols = st.columns(4)
        for k, (meta, data) in enumerate(pics):
            cols[k % 4].image(data, caption=_taken(meta), **compat.stretch())
    try:
        st.download_button("Download the record to sign (PDF)",
                           survey_pdf(proj, rows, lambda r: _pics(pid, r.get("photo_ids"), 6)),
                           f"Existing_conditions_{proj.get('number') or proj.get('name', 'project')}.pdf",
                           "application/pdf", key="surv_pdf", type="primary")
    except Exception as e:
        st.caption(f"The PDF could not be built: {e}")


def _discoveries(proj, today):
    pid = proj["id"]
    rows = discoveries(pid)
    st.caption("Anything hidden that the work exposed. Log it the moment it is found, photograph it before "
               "anyone touches it, and tell the owner before any money is spent on it. The record of who was "
               "told and when is what settles the argument later.")
    with ui.adder("Log a discovery", empty=not rows):
        with st.form("disc_add", clear_on_submit=True, border=ui.CLASSIC):
            c1, c2, c3 = st.columns([2.2, 2.0, 1.2])
            where = c1.text_input("Where", placeholder="North wall of kitchen, behind the old cabinets")
            kind = c2.selectbox("Kind", KINDS)
            found = c3.date_input("Found", value=today, format="MM/DD/YYYY")
            what = st.text_area("What was found", height=80,
                                placeholder="Sill plate and bottom 2 ft of three studs are rotted through. "
                                            "Old leak from the window above; no flashing.")
            c4, c5, c6, c7 = st.columns([1.5, 1.6, 1.3, 1.4], vertical_alignment="bottom")
            stopped = c4.checkbox("Work stopped in this area")
            who = c5.text_input("Who was told", placeholder="Mrs. Hartley")
            how = c6.selectbox("How", HOW, index=len(HOW) - 1)
            told = c7.date_input("Told on", value=None, format="MM/DD/YYYY")
            files = st.file_uploader("Photographs (before anything is touched)",
                                     type=["jpg", "jpeg", "png", "heic", "webp"], accept_multiple_files=True,
                                     key=f"disc_up_{st.session_state.get('_disc_up', 0)}")
            add = st.form_submit_button("Log it", type="primary")
    if add:
        if what.strip():
            rec, status = new_discovery(pid, where, what, kind, found)
            is_told = how != "Not told yet"
            rec.update(stopped=bool(stopped), told_who=_tidy(who, 80), told_how=how,
                       told_on=(told or today).isoformat() if is_told else "",
                       status="Owner told" if is_told else "Open")
            if files:
                _, problems = add_photos(pid, rec, files, f"Discovery {rec['n']}: {_tidy(what, 60)}")
                for p in problems:
                    _say("warning", p)
            _warn(_save(COL_DISCOVERIES, pid, rec))
            st.session_state["_disc_up"] = st.session_state.get("_disc_up", 0) + 1
            st.session_state["disc_pick"] = rec["n"]
            if not is_told:
                _say("warning", "Logged. The owner has not been told yet: do that today, before any work on it.")
            st.rerun()
        else:
            st.warning("Say what was found.")
    if not rows:
        st.info("Nothing logged. With luck it stays that way; on an addition it rarely does.")
        return

    live = [d for d in rows if d.get("status") not in DONE]
    m = st.columns(4)
    m[0].metric("Open", len(live))
    m[1].metric("Owner not told", sum(1 for d in live if d.get("told_how") in ("", "Not told yet")))
    m[2].metric("Waiting on a decision", sum(1 for d in live if d.get("status") in ("Owner told", "Priced")))
    m[3].metric("Closed", len(rows) - len(live))

    mark = {"act": "🔴 ", "watch": "🟠 ", "": ""}
    order = sorted(rows, key=lambda d: (d.get("status") in DONE, -(d.get("n") or 0)))

    def label(k):
        d = next(x for x in order if x["n"] == k)
        text, tone = standing(d, today)
        return f"{mark[tone]}#{d['n']} · {_tidy(d.get('what'), 50)} · {text}"

    if st.session_state.get("disc_pick") not in [d["n"] for d in order]:
        st.session_state["disc_pick"] = order[0]["n"]
    n = st.selectbox("Discovery", [d["n"] for d in order], key="disc_pick", format_func=label)
    d = next(x for x in order if x["n"] == n)
    with st.form(f"disc_edit_{n}", border=True):
        c1, c2, c3 = st.columns([2.2, 2.0, 1.2])
        where = c1.text_input("Where", value=d.get("where", ""))
        kind = c2.selectbox("Kind", KINDS, index=KINDS.index(d.get("kind")) if d.get("kind") in KINDS else len(KINDS) - 1)
        found = c3.date_input("Found", value=_d(d.get("found")) or today, format="MM/DD/YYYY")
        what = st.text_area("What was found", value=d.get("what", ""), height=90)
        c4, c5, c6, c7 = st.columns([1.5, 1.6, 1.3, 1.4], vertical_alignment="bottom")
        stopped = c4.checkbox("Work stopped in this area", value=bool(d.get("stopped")))
        who = c5.text_input("Who was told", value=d.get("told_who", ""))
        how = c6.selectbox("How", HOW, index=HOW.index(d.get("told_how")) if d.get("told_how") in HOW else len(HOW) - 1)
        told = c7.date_input("Told on", value=_d(d.get("told_on")), format="MM/DD/YYYY")
        c8, c9 = st.columns([1.4, 3])
        status = c8.selectbox("Status", STATUSES, index=STATUSES.index(d.get("status")) if d.get("status") in STATUSES else 0)
        notes = c9.text_input("Notes", value=d.get("notes", ""), placeholder="What the owner said; what the engineer wants")
        files = st.file_uploader("Add photographs", type=["jpg", "jpeg", "png", "heic", "webp"],
                                 accept_multiple_files=True, key=f"disc_more_{n}_{st.session_state.get('_disc_up', 0)}")
        save = st.form_submit_button("Save", type="primary")
    if save:
        is_told = how != "Not told yet"
        if status == "Open" and is_told:
            status = "Owner told"
        d.update(where=_tidy(where, 100), kind=kind, found=found.isoformat(), what=what.strip()[:1500],
                 stopped=bool(stopped), told_who=_tidy(who, 80), told_how=how,
                 told_on=(told or today).isoformat() if is_told else "", status=status, notes=_tidy(notes, 400))
        if files:
            _, problems = add_photos(pid, d, files, f"Discovery {d['n']}: {_tidy(what, 60)}")
            for p in problems:
                _say("warning", p)
        _warn(_save(COL_DISCOVERIES, pid, d))
        st.session_state["_disc_up"] = st.session_state.get("_disc_up", 0) + 1
        st.rerun()

    pics = _pics(pid, d.get("photo_ids"), 12)
    if pics:
        cols = st.columns(4)
        for k, (meta, data) in enumerate(pics):
            cols[k % 4].image(data, caption=_taken(meta), **compat.stretch())
    elif d.get("status") not in DONE:
        st.warning("No photograph on this one. Take it before anything is repaired or covered.")

    c1, c2, c3 = st.columns([1.7, 1.9, 2.4], vertical_alignment="center")
    try:
        c1.download_button("Notice to the owner (PDF)", notice_pdf(proj, d, _pics(pid, d.get("photo_ids"), 6)),
                           f"Notice_discovery_{d['n']}.pdf", "application/pdf", key=f"disc_pdf_{n}",
                           type="primary", **compat.stretch())
    except Exception as e:
        c1.caption(f"The PDF could not be built: {e}")
    if plans.has_tab("Changes"):
        if d.get("change_n"):
            c2.caption(f"Being priced as change {d['change_n']} (Office → Changes).")
        elif c2.button("Make this a change", key=f"disc_chg_{n}", **compat.stretch(),
                       help="Starts a line in the change log for this discovery, so its price and days are tracked."):
            import sp_changes
            item, status = sp_changes._new(pid, _tidy(d.get("what"), 110), "Field condition",
                                           f"Discovery {d['n']}", _d(d.get("found")))
            item["desc"] = f"{d.get('where', '')}: {d.get('what', '')}"[:1500]
            sp_changes._save(pid, item)
            d["change_n"] = item["n"]
            _warn(_save(COL_DISCOVERIES, pid, d))
            _say("success", f"Change {item['n']} started in the change log. Price it there.")
            st.rerun()
    ask = f"_disc_del_{n}"
    if not st.session_state.get(ask):
        if c3.button("Delete this discovery", key=f"disc_del_{n}"):
            st.session_state[ask] = True
            st.rerun()
    else:
        st.warning(f"Delete discovery #{n}? One that turned out to be nothing should be marked "
                   f"**No action needed** instead, so the record shows it was looked at.")
        d1, d2, _ = st.columns([1.2, 1, 4])
        if d1.button("Yes, delete it", key=f"disc_del_yes_{n}", type="primary", **compat.stretch()):
            rows[:] = [x for x in rows if x.get("n") != n]
            if firebase.is_live() and not firebase.doc_delete(COL_DISCOVERIES, f"{pid}_{n}"):
                _say("warning", "It could not be removed from the cloud and will come back next session.")
            st.session_state.pop(ask, None)
            st.session_state.pop("disc_pick", None)
            st.rerun()
        if d2.button("Cancel", key=f"disc_del_no_{n}", **compat.stretch()):
            st.session_state.pop(ask, None)
            st.rerun()


def render(proj):
    today = date.today()
    ui.title("Conditions", "The existing house as it was before work began, photographed and signed; and a log "
                           "of anything hidden that turned up once it was opened, with who was told and when.")
    for level, text in st.session_state.pop("_cond_msgs", []):
        getattr(st, level, st.info)(text)
    view = st.radio("View", ["Before we started", "Discoveries"], horizontal=True, key="cond_view",
                    label_visibility="collapsed")
    if view == "Before we started":
        _survey(proj, today)
    else:
        _discoveries(proj, today)
