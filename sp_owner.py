"""The owner log: what the owner decided, what they walked and signed, and
what they were told was coming.

A house job has a client on site every evening, changing their mind in the
driveway. Three records keep that from becoming an argument:

DECISIONS   What the owner (or their designer) said, the day they said it,
            and who heard it. Each can be sent back to them in one line to
            confirm in writing. A decision nobody confirmed is a rumor.
WALKTHROUGHS  The pre-drywall, pre-paint and final walks: one list, ticked
            off, and signed on the phone by the owner at the end of it.
NOTICES     The short letter that goes on the door the day before the water
            is off, the saw is loud or the driveway is blocked.

Nothing here is AI.
"""
import base64
import io
import os
from datetime import date, datetime, timedelta
from urllib.parse import quote

import streamlit as st
import streamlit.components.v1 as components

import sp_ui as ui

import sp_compat as compat
import sp_firebase as firebase
import sp_plan as plans
import sp_projects as projects
import sp_rfi as pdfkit
import sp_users as users
from sp_config import COL_DECISIONS, COL_NOTICES, COL_WALKS

_signer = components.declare_component(
    "sp_signer", path=os.path.join(os.path.dirname(os.path.abspath(__file__)), "sp_sign_component"))

HOW = ["In person", "Phone", "Text", "Email"]
TOUCHES = ["Nothing else", "Cost", "Schedule", "Cost and schedule"]
D_STATUS = ["Said, not confirmed", "Confirmed in writing", "Became a change", "Withdrawn"]
CONFIRM_WITHIN = 2            # days: a decision still unconfirmed after this shows on Today
WALKS = {
    "Pre-drywall": ["Every outlet, switch and light is where you want it", "TV, data and speaker locations",
                    "Plumbing fixture locations and shower valve heights", "Blocking for towel bars, grab bars, TVs, shelves",
                    "Door swings and closet layouts", "Windows and exterior doors are the ones chosen",
                    "Anything to add or move is written down below, to be priced before it is done"],
    "Pre-paint": ["Drywall finish accepted in every room", "Trim profiles and door hardware are as chosen",
                  "Paint colors and sheens confirmed room by room", "Cabinets and built-ins as ordered",
                  "Tile layout and grout color accepted"],
    "Final": ["Every room walked; items listed below", "Appliances and fixtures demonstrated",
              "Shutoffs shown: water, gas, electrical panel", "Manuals, warranties and paint colors handed over",
              "Keys, remotes and codes handed over", "Site clean; yard and driveway as agreed"],
    "Other": [],
}
NOTICES = {
    "Water off": ("Water will be off",
                  "The water to the house will be shut off {when} so that plumbing work can be done. Please fill "
                  "what you need beforehand. It will be back on as soon as the work is finished; run a cold tap "
                  "for a minute afterwards to clear any air."),
    "Power off": ("Power will be off",
                  "The power to {where} will be off {when} for electrical work. Refrigerators and freezers will "
                  "hold if they stay closed. Please let us know beforehand about anything that cannot lose power: "
                  "medical equipment, a home office, an aquarium."),
    "Gas off": ("Gas will be off",
                "The gas will be shut off {when}. When it is back on we will relight the appliances we can reach; "
                "please tell us if any pilot stays out."),
    "Loud work": ("Loud work",
                  "There will be loud work {when}: {what}. We will keep it inside the hours the county allows and "
                  "get it done in one stretch."),
    "Driveway or street blocked": ("Driveway access",
                                   "{what} will block {where} {when}. If you need a car out during that time, "
                                   "please move it beforehand, or call and we will hold the truck."),
    "Work inside the house": ("Work inside the house",
                              "We need to work inside the lived-in part of the house {when}: {what}. We will "
                              "cover floors and furniture on the way in, close the room off, and clean up before "
                              "we leave. Please move anything fragile or valuable out of that room, and keep pets "
                              "and children clear."),
    "Early start or weekend work": ("A change to our hours",
                                    "We plan to work {when}, outside our usual hours, to {what}. If that is a "
                                    "problem, tell us and we will find another day."),
}


def _d(value):
    try:
        return date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def _tidy(v, n):
    return " ".join(str(v or "").split())[:n]


def _say(level, text):
    st.session_state.setdefault("_own_msgs", []).append((level, text))


def _warn(status):
    note = projects.save_note(status)
    if note:
        _say("warning", note)


def _rows(pid, col, key):
    store = st.session_state.setdefault(key, {})
    if pid not in store:
        store[pid] = firebase.doc_list(col, where=("project_id", "==", pid), limit=1000) if firebase.is_live() else []
    return store[pid]


def decisions(pid):
    return _rows(pid, COL_DECISIONS, "_decisions")


def walks(pid):
    return _rows(pid, COL_WALKS, "_walks")


def notices(pid):
    return _rows(pid, COL_NOTICES, "_notices")


def _save(col, pid, rec):
    rec["updated"] = datetime.now().isoformat()
    ok = firebase.doc_set(col, f"{pid}_{rec['n']}", rec)
    return "cloud" if ok else ("lost" if firebase.is_live() else "session")


def _next(rows):
    return max([int(r.get("n") or 0) for r in rows] + [0]) + 1


def _me():
    person = users.current() or {}
    return person.get("name") or st.session_state.get("daily_by", "") or ""


def new_decision(pid, what, who="", how="In person", touches="Nothing else", day=None, heard=""):
    rows = decisions(pid)
    rec = {"project_id": pid, "n": _next(rows), "date": (day or date.today()).isoformat(),
           "what": str(what or "").strip()[:800], "who": _tidy(who, 80), "how": how if how in HOW else "In person",
           "touches": touches if touches in TOUCHES else "Nothing else", "heard": _tidy(heard, 80),
           "status": D_STATUS[0], "confirmed_on": "", "change_n": 0, "created": datetime.now().isoformat()}
    rows.append(rec)
    return rec, _save(COL_DECISIONS, pid, rec)


def new_walk(pid, kind, day=None, present=""):
    rows = walks(pid)
    rec = {"project_id": pid, "n": _next(rows), "kind": kind if kind in WALKS else "Other",
           "date": (day or date.today()).isoformat(), "present": _tidy(present, 200),
           "checks": [{"text": t, "ok": False} for t in WALKS.get(kind, [])], "items": [], "notes": "",
           "signed_by": "", "signed_at": "", "sig": "", "created": datetime.now().isoformat()}
    rows.append(rec)
    return rec, _save(COL_WALKS, pid, rec)


# --------------------------------------------------------------- the reading

def decision_standing(d, today):
    """(text, tone) for one decision."""
    status = d.get("status", D_STATUS[0])
    if status != D_STATUS[0]:
        return status + (f" (change {d['change_n']})" if d.get("change_n") else ""), ""
    age = (today - (_d(d.get("date")) or today)).days
    money = d.get("touches", "Nothing else") != "Nothing else"
    if age > CONFIRM_WITHIN:
        return f"Not confirmed in writing, {age} days on", "act" if money else "watch"
    return "Send it back to them to confirm", "watch" if money else ""


def confirm_text(proj, d):
    """The one-paragraph note that turns something said into something written."""
    day = _d(d.get("date"))
    when = f"on {day:%A, %B} {day.day}" if day else "recently"
    how = {"In person": "when we spoke on site", "Phone": "on the phone", "Text": "by text",
           "Email": "by email"}.get(d.get("how"), "when we spoke")
    what = str(d.get("what", "")).strip().rstrip(".")
    tail = {"Cost": " This may change the price; we will send that to you before the work is done.",
            "Schedule": " This may move the schedule; we will let you know by how much.",
            "Cost and schedule": " This may change both the price and the schedule; we will send you both before "
                                 "the work is done."}.get(d.get("touches"), "")
    return (f"{proj.get('name', 'Your project')}: to confirm what we discussed {how} {when}: {what}.{tail} "
            f"Please reply to confirm that is right, or tell us what we have wrong.")


def walk_standing(w):
    items = w.get("items") or []
    left = sum(1 for i in items if not i.get("done"))
    if w.get("signed_at"):
        return f"Signed by {w.get('signed_by') or 'the owner'}" + (f"; {left} of {len(items)} items still open" if left else ""), \
            "watch" if left else ""
    return "Not signed yet", "watch"


def brief(pid, today):
    """(act lines, watch lines, how many records) for the Today page."""
    act, watch = [], []
    for d in sorted(decisions(pid), key=lambda d: (d.get("date", ""), d.get("n", 0))):
        text, tone = decision_standing(d, today)
        line = f"{_tidy(d.get('what'), 70)} ({d.get('who') or 'owner'}) — {text[0].lower() + text[1:]}"
        if tone == "act":
            act.append(line)
        elif tone == "watch":
            watch.append(line)
    for w in walks(pid):
        text, tone = walk_standing(w)
        day = _d(w.get("date"))
        if tone == "watch" and day and day <= today:
            watch.append(f"{w.get('kind')} walk of {day:%b} {day.day} — {text[0].lower() + text[1:]}")
    return act, watch, len(decisions(pid)) + len(walks(pid))


# ------------------------------------------------------------------ printing

def walk_pdf(proj, w, company=""):
    C = pdfkit._clean
    day = _d(w.get("date"))
    pdf = pdfkit._RFIDoc(company or projects.company(proj), w.get("n"), title=f"{w.get('kind', 'WALK').upper()} WALKTHROUGH",
                         tag=f"WALK #{w.get('n')}")
    pdf.add_page()
    grid = [("Project", proj.get("name", "")), ("Walk", w.get("kind", "")),
            ("Date", f"{day:%A, %B} {day.day}, {day.year}" if day else ""), ("Present", w.get("present") or "-")]
    pdfkit._field_grid(pdf, grid)
    checks = w.get("checks") or []
    if checks:
        pdfkit._section(pdf, "What we looked at", "\n".join(f"[{'x' if c.get('ok') else '  '}]  {c.get('text', '')}"
                                                           for c in checks))
    items = w.get("items") or []
    pdfkit._section(pdf, "Items to be done", "\n".join(
        f"[{'x' if i.get('done') else '  '}]  {(i.get('room') + ': ') if i.get('room') else ''}{i.get('text', '')}"
        for i in items) if items else "None.")
    if str(w.get("notes", "")).strip():
        pdfkit._section(pdf, "Notes", w["notes"])
    pdfkit._section(pdf, "What signing this means", "The owner has walked the work listed above with the builder. "
                    "The items to be done are the complete list from this walk. Anything asked for that is "
                    "outside the contract is priced and agreed as a change before it is done.")
    if pdf.get_y() > pdfkit.PAGE_H - pdfkit.BOTTOM_MARGIN - 44:
        pdf.add_page()
    pdf.ln(6)
    y = pdf.get_y()
    if w.get("sig"):
        try:
            raw = base64.b64decode(str(w["sig"]).split(",", 1)[-1])
            pdf.image(io.BytesIO(raw), x=14, y=y, w=70, h=22, keep_aspect_ratio=True)
        except Exception:
            pass
    pdf.set_draw_color(*pdfkit.INK)
    pdf.line(14, y + 24, 100, y + 24)
    pdf.line(112, y + 24, 198, y + 24)
    pdf.set_font("helvetica", "", 8)
    pdf.set_text_color(*pdfkit.STEEL)
    pdf.set_xy(14, y + 25)
    signed = ""
    if w.get("signed_at"):
        try:
            signed = datetime.fromisoformat(w["signed_at"]).strftime("%b %d, %Y %I:%M %p")
        except ValueError:
            signed = str(w["signed_at"])[:16]
    pdf.cell(86, 4, C(f"Owner: {w.get('signed_by', '')}  {signed}".strip()))
    pdf.set_xy(112, y + 25)
    pdf.cell(86, 4, "Builder, and date")
    return bytes(pdf.output())


def notice_words(proj, n):
    """(heading, body) of one notice, in plain words."""
    head, body = NOTICES.get(n.get("kind"), ("Notice", "{what} {when}."))
    day = _d(n.get("date"))
    when = (f"on {day:%A, %B} {day.day}" if day else "soon") + (f", {n['time']}" if n.get("time") else "")
    text = body.format(when=when, where=n.get("where") or "the house", what=n.get("what") or "the work")
    if str(n.get("extra", "")).strip():
        text += " " + n["extra"].strip()
    return head, text


def notice_pdf(proj, n, company=""):
    C = pdfkit._clean
    head, text = notice_words(proj, n)
    day = _d(n.get("date"))
    pdf = pdfkit._RFIDoc(company or projects.company(proj), "", title="NOTICE", tag=C(head).upper()[:40])
    pdf.add_page()
    pdf.set_xy(14, pdf.get_y() + 6)
    pdf.set_font("helvetica", "B", 26)
    pdf.set_text_color(*pdfkit.NAVY)
    pdf.multi_cell(188, 12, C(head))
    pdf.set_x(14)
    pdf.set_font("helvetica", "B", 15)
    pdf.set_text_color(*pdfkit.SAFETY)
    pdf.multi_cell(188, 8, C((f"{day:%A, %B} {day.day}" if day else "") + (f"  ·  {n['time']}" if n.get("time") else "")))
    pdf.ln(4)
    pdf.set_x(14)
    pdf.set_font("helvetica", "", 13)
    pdf.set_text_color(*pdfkit.INK)
    pdf.multi_cell(188, 7.2, C(("To our neighbors: " if n.get("to") == "Neighbors" else "") + text))
    pdf.ln(6)
    pdf.set_x(14)
    pdf.set_font("helvetica", "", 12)
    who = " ".join(x for x in (n.get("from") or "", n.get("phone") or "") if x)
    pdf.multi_cell(188, 6.5, C("Questions, or a problem with the timing? Call " + (who or "us") + ".\nThank you for your patience."))
    return bytes(pdf.output())


# --------------------------------------------------------------------- pages

def _mail(to, subject, body):
    return "mailto:" + quote(to or "", safe="@,") + "?subject=" + quote(subject) + "&body=" + quote(body)


def _decisions(proj, today):
    pid = proj["id"]
    rows = decisions(pid)
    st.caption("Anything the owner tells you that changes what gets built: write it down the same day, then send "
               "it back to them to confirm. Thirty seconds now, instead of 'I never said that' in March.")
    with ui.adder("Write down a decision", empty=not rows):
        with st.form("dec_add", clear_on_submit=True, border=ui.CLASSIC):
            what = st.text_area("What was decided or asked for", height=70,
                                placeholder="Move the pantry door 12 in toward the fridge. Keep the existing window.")
            c1, c2, c3, c4 = st.columns([1.6, 1.2, 1.5, 1.2], vertical_alignment="bottom")
            who = c1.text_input("Who said it", placeholder="Mrs. Hartley")
            how = c2.selectbox("How", HOW)
            touches = c3.selectbox("It touches", TOUCHES)
            day = c4.date_input("When", value=today, format="MM/DD/YYYY")
            add = st.form_submit_button("Write it down", type="primary")
    if add:
        if what.strip():
            rec, status = new_decision(pid, what, who, how, touches, day, _me())
            _warn(status)
            st.session_state["dec_pick"] = rec["n"]
            st.rerun()
        else:
            st.warning("Say what was decided.")
    if not rows:
        st.info("Nothing written down yet.")
        return
    live = [d for d in rows if d.get("status") == D_STATUS[0]]
    m = st.columns(3)
    m[0].metric("Decisions on record", len(rows))
    m[1].metric("Not confirmed in writing", len(live))
    m[2].metric("Touching cost or schedule, unconfirmed", sum(1 for d in live if d.get("touches") != "Nothing else"))
    mark = {"act": "🔴 ", "watch": "🟠 ", "": ""}
    order = sorted(rows, key=lambda d: (d.get("status") != D_STATUS[0], -(d.get("n") or 0)))

    def label(k):
        d = next(x for x in order if x["n"] == k)
        text, tone = decision_standing(d, today)
        day = _d(d.get("date"))
        return f"{mark[tone]}#{d['n']} · {day:%b} {day.day} · {_tidy(d.get('what'), 46)} · {text}" if day else f"#{d['n']}"

    if st.session_state.get("dec_pick") not in [d["n"] for d in order]:
        st.session_state["dec_pick"] = order[0]["n"]
    n = st.selectbox("Decision", [d["n"] for d in order], key="dec_pick", format_func=label)
    d = next(x for x in order if x["n"] == n)
    with st.form(f"dec_edit_{n}", border=True):
        what = st.text_area("What was decided or asked for", value=d.get("what", ""), height=80)
        c1, c2, c3, c4 = st.columns([1.6, 1.2, 1.5, 1.2], vertical_alignment="bottom")
        who = c1.text_input("Who said it", value=d.get("who", ""))
        how = c2.selectbox("How", HOW, index=HOW.index(d.get("how")) if d.get("how") in HOW else 0)
        touches = c3.selectbox("It touches", TOUCHES, index=TOUCHES.index(d.get("touches")) if d.get("touches") in TOUCHES else 0)
        day = c4.date_input("When", value=_d(d.get("date")) or today, format="MM/DD/YYYY")
        c5, c6 = st.columns([1.6, 1.6], vertical_alignment="bottom")
        status = c5.selectbox("Where it stands", D_STATUS, index=D_STATUS.index(d.get("status")) if d.get("status") in D_STATUS else 0)
        conf = c6.date_input("Confirmed on", value=_d(d.get("confirmed_on")), format="MM/DD/YYYY")
        save = st.form_submit_button("Save", type="primary")
    if save:
        d.update(what=what.strip()[:800], who=_tidy(who, 80), how=how, touches=touches, date=day.isoformat(), status=status,
                 confirmed_on=(conf or today).isoformat() if status == D_STATUS[1] else (conf.isoformat() if conf else ""))
        _warn(_save(COL_DECISIONS, pid, d))
        st.rerun()
    text = confirm_text(proj, d)
    with st.container(border=True):
        st.markdown("**Send this back to them**")
        st.code(text, language=None)
        c1, c2, c3, _ = st.columns([1.2, 1.2, 1.8, 2])
        c1.link_button("As a text", "sms:?&body=" + quote(text), **compat.stretch())
        c2.link_button("As an email", _mail("", f"{proj.get('name', 'Project')}: confirming our conversation", text),
                       **compat.stretch())
        if plans.has_tab("Changes") and not d.get("change_n") and d.get("touches") != "Nothing else":
            if c3.button("Make this a change", key=f"dec_chg_{n}", **compat.stretch()):
                import sp_changes
                item, _ = sp_changes._new(pid, _tidy(d.get("what"), 110), "Owner request", f"Decision {d['n']}", _d(d.get("date")))
                item["desc"] = d.get("what", "")
                sp_changes._save(pid, item)
                d.update(change_n=item["n"], status=D_STATUS[2])
                _warn(_save(COL_DECISIONS, pid, d))
                _say("success", f"Change {item['n']} started in the change log. Price it there.")
                st.rerun()
    with st.popover("Delete this decision"):
        st.caption("For one written down by mistake. One the owner took back should be marked **Withdrawn**.")
        if st.button("Delete it", key=f"dec_del_{n}"):
            rows[:] = [x for x in rows if x.get("n") != n]
            if firebase.is_live() and not firebase.doc_delete(COL_DECISIONS, f"{pid}_{n}"):
                _say("warning", "It could not be removed from the cloud and will come back next session.")
            st.session_state.pop("dec_pick", None)
            st.rerun()


def _walks(proj, today):
    pid = proj["id"]
    rows = walks(pid)
    st.caption("Walk the work with the owner at the three points where changing something is about to get "
               "expensive. One list, made together, signed on your phone before you both leave.")
    with ui.adder("Start a walkthrough", empty=not rows):
        with st.form("walk_add", clear_on_submit=True, border=ui.CLASSIC):
            c1, c2, c3, c4 = st.columns([1.4, 1.2, 2.6, 0.9], vertical_alignment="bottom")
            kind = c1.selectbox("Which walk", list(WALKS))
            day = c2.date_input("Date", value=today, format="MM/DD/YYYY")
            present = c3.text_input("Who is walking", placeholder="Mr. and Mrs. Hartley; T. Griffin")
            start = c4.form_submit_button("Start", type="primary", **compat.stretch())
    if start:
        rec, status = new_walk(pid, kind, day, present)
        _warn(status)
        st.session_state["walk_pick"] = rec["n"]
        st.rerun()
    if not rows:
        st.info("No walkthroughs yet. Pre-drywall is the one not to skip: it is the last day an outlet moves "
                "for free.")
        return
    order = sorted(rows, key=lambda w: (w.get("date", ""), w.get("n", 0)), reverse=True)
    if st.session_state.get("walk_pick") not in [w["n"] for w in order]:
        st.session_state["walk_pick"] = order[0]["n"]

    def label(k):
        w = next(x for x in order if x["n"] == k)
        day = _d(w.get("date"))
        return f"#{w['n']} · {w.get('kind')} · {day:%b} {day.day}, {day.year} · {walk_standing(w)[0]}" if day else f"#{w['n']}"

    n = st.selectbox("Walkthrough", [w["n"] for w in order], key="walk_pick", format_func=label)
    w = next(x for x in order if x["n"] == n)
    locked = bool(w.get("signed_at"))
    if locked:
        st.success(f"Signed by {w.get('signed_by') or 'the owner'} on "
                   f"{datetime.fromisoformat(w['signed_at']):%b %d, %Y at %I:%M %p}. The list is closed; items can "
                   f"still be ticked off as they are done.")
    if w.get("checks"):
        st.markdown("**What we looked at**")
        for k, c in enumerate(w["checks"]):
            now = st.checkbox(c.get("text", ""), value=bool(c.get("ok")), key=f"walk_c_{pid}_{n}_{k}", disabled=locked)
            if now != bool(c.get("ok")):
                c["ok"] = now
                _warn(_save(COL_WALKS, pid, w))
                st.rerun()
    st.markdown(f"**Items to be done** ({sum(1 for i in w.get('items') or [] if not i.get('done'))} open)")
    for k, i in enumerate(w.get("items") or []):
        text = (f"{i['room']}: " if i.get("room") else "") + i.get("text", "")
        now = st.checkbox(text, value=bool(i.get("done")), key=f"walk_i_{pid}_{n}_{k}")
        if now != bool(i.get("done")):
            i["done"] = now
            _warn(_save(COL_WALKS, pid, w))
            st.rerun()
    if not locked:
        with st.form(f"walk_item_{n}", clear_on_submit=True, border=True):
            c1, c2, c3 = st.columns([1.3, 3.6, 0.8], vertical_alignment="bottom")
            room = c1.text_input("Room", placeholder="Kitchen")
            text = c2.text_input("Item", placeholder="Add an outlet at the end of the island")
            if c3.form_submit_button("Add", type="primary", **compat.stretch()) and text.strip():
                w.setdefault("items", []).append({"room": _tidy(room, 40), "text": _tidy(text, 240), "done": False})
                _warn(_save(COL_WALKS, pid, w))
                st.rerun()
        with st.form(f"walk_notes_{n}", border=False):
            notes = st.text_area("Notes", value=w.get("notes", ""), height=70)
            present = st.text_input("Who is walking", value=w.get("present", ""))
            if st.form_submit_button("Save notes"):
                w.update(notes=notes.strip()[:2000], present=_tidy(present, 200))
                _warn(_save(COL_WALKS, pid, w))
                st.rerun()
        st.markdown("**Owner signs here**")
        st.caption("Hand them the phone. Signing closes the list: anything after this is a new item, or a change.")
        name = st.text_input("Owner's name", key=f"walk_name_{n}", placeholder="Their name, printed")
        ver = f"{pid}_{n}_{len(w.get('items') or [])}"
        got = _signer(version=ver, light=True, key=f"walk_sig_{ver}", default=None)
        if isinstance(got, dict) and got.get("version") == ver and str(got.get("png", "")).startswith("data:image/png"):
            if not name.strip():
                st.warning("Type the owner's name above, then press **Use this signature** again.")
            elif len(got["png"]) > 400_000:
                st.warning("That signature came through too large. Clear it and sign again.")
            else:
                w.update(sig=got["png"], signed_by=_tidy(name, 80), signed_at=datetime.now().isoformat())
                _warn(_save(COL_WALKS, pid, w))
                _say("success", "Signed. Download the record and send them a copy.")
                st.rerun()
    c1, c2, _ = st.columns([1.8, 1.6, 3])
    try:
        c1.download_button("Download the walkthrough (PDF)", walk_pdf(proj, w), f"Walkthrough_{w.get('kind')}_{w.get('date')}.pdf",
                           "application/pdf", key=f"walk_pdf_{n}", type="primary", **compat.stretch())
    except Exception as e:
        c1.caption(f"The PDF could not be built: {e}")
    with c2.popover("Delete this walkthrough", **compat.stretch()):
        st.caption("A signed walkthrough is a record. Delete it only if it was started by mistake.")
        if st.button("Delete it", key=f"walk_del_{n}"):
            rows[:] = [x for x in rows if x.get("n") != n]
            if firebase.is_live() and not firebase.doc_delete(COL_WALKS, f"{pid}_{n}"):
                _say("warning", "It could not be removed from the cloud and will come back next session.")
            st.session_state.pop("walk_pick", None)
            st.rerun()


def _notices(proj, today):
    pid = proj["id"]
    rows = notices(pid)
    st.caption("A short notice for the owner's door or the neighbors' mailboxes, the day before something that "
               "will affect them. People forgive almost anything they were told about.")
    with st.form("not_add", border=True):
        c1, c2, c3, c4 = st.columns([1.9, 1.2, 1.4, 1.2], vertical_alignment="bottom")
        kind = c1.selectbox("What is happening", list(NOTICES))
        day = c2.date_input("On", value=today + timedelta(days=1), format="MM/DD/YYYY")
        time_ = c3.text_input("Time", placeholder="9 a.m. to about noon")
        to = c4.selectbox("For", ["Owner", "Neighbors"])
        c5, c6 = st.columns(2)
        what = c5.text_input("What (the work, or the truck)", placeholder="saw-cutting the patio slab")
        where = c6.text_input("Where", placeholder="the driveway")
        extra = st.text_input("Anything to add", placeholder="We will knock before we start.")
        c7, c8 = st.columns(2)
        frm = c7.text_input("From", value=_me(), placeholder="Your name")
        phone = c8.text_input("Phone", value=(proj.get("binder") or {}).get("super_phone", ""))
        make = st.form_submit_button("Write the notice", type="primary")
    if make:
        rec = {"project_id": pid, "n": _next(rows), "kind": kind, "date": day.isoformat(), "time": _tidy(time_, 60),
               "to": to, "what": _tidy(what, 160), "where": _tidy(where, 100), "extra": _tidy(extra, 300),
               "from": _tidy(frm, 80), "phone": _tidy(phone, 40), "created": datetime.now().isoformat()}
        rows.append(rec)
        _warn(_save(COL_NOTICES, pid, rec))
        st.session_state["not_pick"] = rec["n"]
        st.rerun()
    if not rows:
        return
    order = sorted(rows, key=lambda r: -(r.get("n") or 0))
    if st.session_state.get("not_pick") not in [r["n"] for r in order]:
        st.session_state["not_pick"] = order[0]["n"]
    n = st.selectbox("Notice", [r["n"] for r in order], key="not_pick",
                     format_func=lambda k: (lambda r: f"#{r['n']} · {r.get('kind')} · {r.get('date')} · for {str(r.get('to', '')).lower()}")(
                         next(r for r in order if r["n"] == k)))
    rec = next(r for r in order if r["n"] == n)
    head, text = notice_words(proj, rec)
    with st.container(border=True):
        st.markdown(f"**{head}**")
        st.write(text)
    c1, c2, c3, c4 = st.columns([1.5, 1.1, 1.1, 1.3])
    try:
        c1.download_button("Print it (PDF)", notice_pdf(proj, rec), f"Notice_{rec.get('kind', '').replace(' ', '_')}_{rec.get('date')}.pdf",
                           "application/pdf", key=f"not_pdf_{n}", type="primary", **compat.stretch())
    except Exception as e:
        c1.caption(f"The PDF could not be built: {e}")
    c2.link_button("As a text", "sms:?&body=" + quote(f"{head}. {text}"), **compat.stretch())
    c3.link_button("As an email", _mail("", f"{proj.get('name', 'Project')}: {head.lower()}", text), **compat.stretch())
    if c4.button("Delete", key=f"not_del_{n}", **compat.stretch()):
        rows[:] = [x for x in rows if x.get("n") != n]
        if firebase.is_live():
            firebase.doc_delete(COL_NOTICES, f"{pid}_{n}")
        st.session_state.pop("not_pick", None)
        st.rerun()


def render(proj):
    today = date.today()
    ui.title("Owner Log", "What the owner decided and when, the walkthroughs they signed, and the notices they "
                          "were given. The record of the conversation, kept as it happens.")
    for level, text in st.session_state.pop("_own_msgs", []):
        getattr(st, level, st.info)(text)
    view = st.radio("View", ["Decisions", "Walkthroughs", "Notices"], horizontal=True, key="own_view",
                    label_visibility="collapsed")
    if view == "Decisions":
        _decisions(proj, today)
    elif view == "Walkthroughs":
        _walks(proj, today)
    else:
        _notices(proj, today)
