"""Client update: the week, in plain words, for the person paying for it.

Owners do not read daily reports. They want four things once a week: what got
done, what is next, what you need from them, and what it is doing to the
money. This page drafts that from records already in the program -- the daily
reports, the schedule, the selections and the change log -- for you to read,
fix and send. Nothing is sent from here, and nothing is written by AI: the
draft is your own words from the daily reports, put in order.
"""
import io
from datetime import date, datetime, timedelta

import streamlit as st

import sp_ui as ui

import sp_changes as changes
import sp_compat as compat
import sp_daily as daily
import sp_firebase as firebase
import sp_jobtype as jobtype
import sp_photos as photos
import sp_projects as projects
import sp_rfi as pdfkit
import sp_schedule as schedule
import sp_schedule_panel as schedule_panel
import sp_selections as selections
from sp_config import COL_UPDATES

PARTS = [("done", "What got done", "Framing is complete on the addition and the roof is dried in."),
         ("next", "What's next", "Rough plumbing and electrical start Monday; inspections the week after."),
         ("need", "What we need from you", "Tile selection for the primary bath by Friday to hold the schedule."),
         ("money", "Changes and cost", "Change order 3 (added recessed lights) is with you for approval."),
         ("note", "A note from us", "")]
MAX_PHOTOS = 6


def _d(value):
    try:
        return date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def _say(level, text):
    st.session_state.setdefault("_upd_msgs", []).append((level, text))


def _updates(pid):
    store = st.session_state.setdefault("_updates", {})
    if pid not in store:
        store[pid] = firebase.doc_list(COL_UPDATES, where=("project_id", "==", pid), limit=500) \
            if firebase.is_live() else []
    return store[pid]


def _save(pid, rec):
    rec["updated"] = datetime.now().isoformat()
    ok = firebase.doc_set(COL_UPDATES, f"{pid}_{rec['n']}", rec)
    return "cloud" if ok else ("lost" if firebase.is_live() else "session")


def week_of(today):
    """Monday to Sunday of the week `today` is in."""
    start = today - timedelta(days=today.weekday())
    return start, start + timedelta(days=6)


def _day(d):
    return f"{d:%a %b} {d.day}"


def span(a, b):
    return f"{a:%B} {a.day} to {b:%B} {b.day}, {b.year}" if a.month != b.month else f"{a:%B} {a.day} to {b.day}, {b.year}"


# ------------------------------------------------------------------ drafting

def draft(proj, start, end, reports=None, plan=None, sels=None, chgs=None):
    """{part: text} for the week, from what is on record. The arguments let it be
    worked out without a screen; left out, they are read from the project."""
    pid = proj["id"]
    reports = daily._reports(pid) if reports is None else reports
    plan = schedule_panel.current_plan(pid) if plan is None else plan
    sels = (selections._items(pid) if jobtype.residential(proj) else []) if sels is None else sels
    chgs = changes._items(pid) if chgs is None else chgs
    out = {k: "" for k, _, _ in PARTS}

    days, lost = [], 0
    for iso in sorted(reports):
        d = _d(iso)
        if not d or not (start <= d <= end):
            continue
        r = reports[iso]
        lost += r.get("weather_impact") == "Lost day"
        work = " ".join(str(r.get("work", "")).split())
        if work:
            days.append(f"{_day(d)}: {work}")
    if lost:
        days.append(f"Weather cost us {lost} working day{'s' if lost != 1 else ''} this week.")
    out["done"] = "\n".join(days)

    ahead = []
    if plan and plan.get("tasks"):
        try:
            win = schedule.window_tasks(plan, end + timedelta(days=1), days=13)
            for t in sorted(win["active"], key=lambda t: (t["start"], t["end"])):
                name = str(t.get("task") or t.get("name") or "").strip()
                if not name:
                    continue
                if t["start"] <= end:
                    ahead.append(f"{name}: under way, through {_day(t['end'])}")
                elif t["start"] == t["end"]:
                    ahead.append(f"{name}: {_day(t['start'])}")
                else:
                    ahead.append(f"{name}: {_day(t['start'])} to {_day(t['end'])}")
        except Exception:
            ahead = []
    out["next"] = "\n".join(ahead[:12])

    need = []
    horizon = end + timedelta(days=21)
    for i in sorted(sels, key=lambda i: (_d(i.get("need")) or date.max, i.get("n", 0))):
        if i.get("status") not in selections.OPEN:
            continue
        when = _d(i.get("need"))
        if when and when > horizon:
            continue
        what = " — ".join(x for x in (i.get("area"), i.get("item")) if x) or "A selection"
        if not when:
            need.append(f"{what}: still to be chosen")
        elif when < end:
            need.append(f"{what}: was needed by {_day(when)}. This one is now holding work up.")
        else:
            need.append(f"{what}: needed by {_day(when)}")
    out["need"] = "\n".join(need)

    cash = []
    for c in sorted(chgs, key=lambda c: c.get("n", 0)):
        price = changes.money(changes._num(c.get("price"))) if c.get("price") not in (None, "") else "price to follow"
        title = str(c.get("title") or "Change").strip()
        if c.get("status") == "Submitted":
            cash.append(f"Change {c.get('n')}, {title} ({price}): with you for approval"
                        + (". Work is going ahead in the meantime." if c.get("proceed") else "."))
        elif c.get("status") == "Priced" and c.get("proceed"):
            cash.append(f"Change {c.get('n')}, {title} ({price}): under way; the paperwork is on its way to you.")
    out["money"] = "\n".join(cash)
    return out


def as_text(proj, rec):
    a, b = _d(rec.get("from")), _d(rec.get("to"))
    lines = [f"{proj.get('name', 'Project')} — update for {span(a, b)}" if a and b else proj.get("name", "Project"), ""]
    for key, label, _ in PARTS:
        body = str((rec.get("parts") or {}).get(key, "")).strip()
        if body:
            lines += [label.upper()] + [f"- {x.strip()}" if key != "note" else x.strip()
                                        for x in body.split("\n") if x.strip()] + [""]
    if rec.get("by"):
        lines.append(rec["by"])
    return "\n".join(lines).strip()


def build_pdf(proj, rec, photo_items=(), company=""):
    """photo_items: [(caption, jpeg_bytes)]."""
    C = pdfkit._clean
    a, b = _d(rec.get("from")), _d(rec.get("to"))
    pdf = pdfkit._RFIDoc(company or projects.company(proj), rec.get("n"), title="PROJECT UPDATE",
                         tag=f"UPDATE #{rec.get('n')}")
    pdf.add_page()
    grid = [("Project", f"{proj.get('name', '')}" + (f"  ({proj['number']})" if proj.get("number") else "")),
            ("Week", span(a, b) if a and b else "")]
    if proj.get("client"):
        grid.insert(1, ("For", proj["client"]))
    if rec.get("by"):
        grid.append(("From", rec["by"]))
    pdfkit._field_grid(pdf, grid)
    for key, label, _ in PARTS:
        body = str((rec.get("parts") or {}).get(key, "")).strip()
        if not body:
            continue
        if key == "note":
            pdfkit._section(pdf, label, body)
        else:
            pdfkit._section(pdf, label, "\n".join(f"-  {x.strip()}" for x in body.split("\n") if x.strip()))
    if photo_items:
        pdf.ln(5)
        col, top = 0, pdf.get_y()
        for caption, data in photo_items[:MAX_PHOTOS]:
            if col == 0 and top + 74 > pdfkit.PAGE_H - pdfkit.BOTTOM_MARGIN:
                pdf.add_page()
                top = pdf.get_y()
            x = 14 + col * 96
            try:
                pdf.image(io.BytesIO(data), x=x, y=top, w=92, h=62, keep_aspect_ratio=True)
            except Exception:
                pass
            pdf.set_xy(x, top + 63)
            pdf.set_font("helvetica", "", 7.5)
            pdf.set_text_color(*pdfkit.STEEL)
            pdf.cell(92, 4, C(caption)[:70])
            col += 1
            if col == 2:
                col, top = 0, top + 72
        pdf.set_y(top + (72 if col else 0))
    return bytes(pdf.output())


# --------------------------------------------------------------------- pages

def _photo_items(pid, ids):
    by_id = {p.get("id"): p for p in photos.list_photos(pid)}
    out = []
    for i in ids or []:
        meta = by_id.get(i)
        data = photos.photo_bytes(meta) if meta else None
        if data:
            out.append((meta.get("caption") or meta.get("area") or str(meta.get("taken", ""))[:10], data))
    return out


def render(proj):
    pid = proj["id"]
    today = date.today()
    ui.title("Client Update", "A weekly update for the owner: what got done, what's next, what you need from "
                              "them, and where the changes stand. Drafted from your daily reports, schedule, "
                              "selections and change log. Read it, fix it, download it, send it yourself.")
    for level, text in st.session_state.pop("_upd_msgs", []):
        getattr(st, level, st.info)(text)
    past = _updates(pid)

    mon, sun = week_of(today)
    c1, c2, c3 = st.columns([1.2, 1.2, 3], vertical_alignment="bottom")
    start = c1.date_input("Week from", value=mon, format="MM/DD/YYYY", key="upd_from")
    end = c2.date_input("to", value=sun, format="MM/DD/YYYY", key="upd_to")
    if end < start:
        st.warning("The week ends before it starts.")
        return
    key = f"{start.isoformat()}_{end.isoformat()}"
    on_file = next((u for u in past if u.get("from") == start.isoformat() and u.get("to") == end.isoformat()), None)
    drafts = st.session_state.setdefault("_upd_drafts", {})
    if c3.button("Draft it again from the records" if (on_file or key in drafts) else "Draft this week's update",
                 key="upd_draft", type="secondary" if (on_file or key in drafts) else "primary"):
        drafts[key] = draft(proj, start, end)
        st.session_state["_upd_ver"] = st.session_state.get("_upd_ver", 0) + 1
        if not any(drafts[key].values()):
            _say("info", "Nothing on record for that week yet: no daily reports in it, no schedule ahead of it, "
                         "nothing open with the owner. Write it by hand below, or pick another week.")
        st.rerun()
    base = drafts.get(key) or (on_file or {}).get("parts")
    if base is None:
        st.info("Pick the week and press **Draft this week's update**. It fills in from what is already on record; "
                "you edit it before anything is saved.")
        _log(proj, past)
        return

    ver = st.session_state.get("_upd_ver", 0)
    library = [p for p in photos.list_photos(pid) if p.get("id")]
    in_week = [p for p in library if _d(p.get("taken")) and start <= _d(p["taken"]) <= end]
    choices = {photos._label(p): p["id"] for p in (in_week + [p for p in library if p not in in_week])}
    kept = [l for l, i in choices.items() if i in ((on_file or {}).get("photo_ids") or [])]
    with st.form(f"upd_form_{key}_{ver}"):
        parts = {}
        for k, label, example in PARTS:
            parts[k] = st.text_area(label, value=base.get(k, ""), height=150 if k in ("done", "next") else 100,
                                    placeholder=example,
                                    help=None if k == "note" else "One point per line. Each line prints as its own bullet.")
        picked = st.multiselect(f"Photos (up to {MAX_PHOTOS}; this week's are listed first)", list(choices),
                                default=kept[:MAX_PHOTOS], max_selections=MAX_PHOTOS) if choices else []
        by = st.text_input("From", value=(on_file or {}).get("by") or st.session_state.get("daily_by", ""),
                           placeholder="Your name and phone number")
        save = st.form_submit_button("Save and build the PDF", type="primary")
    if save:
        if not any(v.strip() for v in parts.values()):
            st.warning("There is nothing in it yet.")
            return
        rec = on_file or {"project_id": pid, "n": max([int(u.get("n") or 0) for u in past] + [0]) + 1,
                          "from": start.isoformat(), "to": end.isoformat(), "created": datetime.now().isoformat()}
        rec.update(parts={k: v.strip()[:4000] for k, v in parts.items()}, by=by.strip()[:120],
                   photo_ids=[choices[l] for l in picked])
        if rec not in past:
            past.append(rec)
        note = projects.save_note(_save(pid, rec))
        drafts.pop(key, None)
        _say("warning", note) if note else _say("success", f"Update {rec['n']} saved. Download it below and send it.")
        st.rerun()
    if on_file:
        _download(proj, on_file, f"upd_now_{on_file['n']}")
    _log(proj, past)


def _download(proj, rec, key):
    pid = proj["id"]
    c1, c2 = st.columns([1.6, 4.4], vertical_alignment="top")
    try:
        c1.download_button(f"Download update {rec['n']} (PDF)",
                           build_pdf(proj, rec, _photo_items(pid, rec.get("photo_ids"))),
                           f"Update_{rec.get('to', '')}_{proj.get('number') or proj.get('name', 'project')}.pdf",
                           "application/pdf", key=key, type="primary", **compat.stretch())
    except Exception as e:
        c1.caption(f"The PDF could not be built: {e}")
    with c2.expander("As text, to paste into an email"):
        st.code(as_text(proj, rec), language=None)


def _log(proj, past):
    if not past:
        return
    st.divider()
    st.markdown('<div class="module-tag">Updates on file</div>', unsafe_allow_html=True)
    order = sorted(past, key=lambda u: (u.get("to", ""), u.get("n", 0)), reverse=True)
    label = lambda u: f"Update {u['n']} · {span(_d(u['from']), _d(u['to']))}" if _d(u.get("from")) and _d(u.get("to")) \
        else f"Update {u['n']}"
    n = st.selectbox("Open", [u["n"] for u in order], key="upd_pick", label_visibility="collapsed",
                     format_func=lambda k: label(next(u for u in order if u["n"] == k)))
    rec = next(u for u in order if u["n"] == n)
    _download(proj, rec, f"upd_log_{rec['n']}")
