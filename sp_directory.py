"""Directory: who is on the job, and the emails that go to them.

Two halves. The CONTACTS are the subs, suppliers, the architect and the
owner, each with a trade. The DRAFTER writes the emails a superintendent
sends every week -- look-ahead, inspection reminder, punch list, submittals
and deliveries, RFI follow-up, closeout -- from what the project already
holds, for one contact at a time.

Nothing here is AI and nothing here sends mail. A draft is assembled from the
project's own records in plain words, the person ticks what goes in it and
edits the wording, and it is handed to their own mail program to send. So a
draft can't say something the records don't, and nothing leaves without
being read first.

Which records belong to which contact is a guess the page makes and the
person corrects: a record is offered ticked when it NAMES the contact (the
punch item's "responsible", the submittal's vendor) or when its words fit the
contact's trade. Everything else is one click away, unticked.
"""
import csv
import hashlib
import io
import re
from datetime import date, datetime, timedelta
from email.message import EmailMessage
from email.utils import formataddr
from urllib.parse import quote

import streamlit as st

import sp_closeout as closeout
import sp_plan as plans
import sp_compat as compat
import sp_firebase as firebase
import sp_inspect as inspect_
import sp_notes as notes
import sp_projects as projects
import sp_punch as punch
import sp_rfi_panel as rfi_panel
import sp_schedule as schedule
import sp_submittals as submittals
from sp_config import COL_CONTACTS

# Trade -> words that mark a schedule task, an inspection or an item as theirs.
# Lower case, matched anywhere in the text. Deliberately short: a wrong tick
# costs the reader one click, a missed one costs them a search.
TRADES = {
    "Electrical": ["electric", "lighting", "light fixture", "panelboard", "switchgear", "receptacle", "conduit"],
    "Plumbing": ["plumb", "water heater", "grease", "backflow", "sanitary", "gas pip", "gas pressure"],
    "Mechanical / HVAC": ["mechanical", "hvac", "duct", "rooftop unit", "rtu", "air balance", "thermostat"],
    "Fire sprinkler": ["sprinkler"],
    "Fire alarm": ["fire alarm"],
    "Hood / suppression": ["hood", "suppression", "ansul"],
    "Kitchen equipment": ["kitchen equipment", "walk-in", "walk in", "cooler", "freezer"],
    "Framing / drywall": ["framing", "framer", "drywall", "gyp", "stud", "insulation", "partition", "close-in"],
    "Ceilings": ["ceiling", "acoustic"],
    "Millwork": ["millwork", "casework", "cabinet", "countertop", "booth", "banquette"],
    "Flooring / tile": ["tile", "floor", "epoxy", "lvt", "carpet"],
    "Painting": ["paint", "wallcover"],
    "Doors / hardware": [" door", "hardware"],
    "Glazing": ["glazing", "storefront", "glass", "mirror"],
    "Concrete": ["concrete", "slab", "footing"],
    "Roofing": ["roofing", "roofer", "roof curb", "flashing"],
    "Low voltage": ["low voltage", "data cabling", "audio", "security", "camera", "point of sale"],
    "Signage": ["signage", " sign ", " signs "],
    "Demolition": [" demo"],
    "Supplier": [], "Architect": [], "Engineer": [], "Owner / client": [], "Inspector": [], "Other": [],
}
DESIGN = ("Architect", "Engineer")

KINDS = {"lookahead": "Look-ahead", "inspection": "Inspection reminder", "punch": "Punch list",
         "submittal": "Submittals and deliveries", "rfi": "RFI follow-up",
         "closeout": "Closeout documents", "notes": "Notes", "roundup": "Everything open",
         "blank": "Blank email"}
VIA = {"app": "The mail app on this device", "gmail": "Gmail in the browser",
       "outlook": "Outlook on the web"}
# Past this, a mail program handed a draft through a link may cut it short.
LINK_LIMIT = {"app": 1900, "gmail": 6000, "outlook": 6000}


# ------------------------------------------------------------------ contacts

def _contacts(pid):
    store = st.session_state.setdefault("_contacts", {})
    if pid not in store:
        store[pid] = firebase.doc_list(COL_CONTACTS, where=("project_id", "==", pid), limit=500) \
            if firebase.is_live() else []
    return store[pid]


def _save(pid, c):
    c["updated"] = datetime.now().isoformat()
    ok = firebase.doc_set(COL_CONTACTS, f"{pid}_{c['n']}", c)
    return "cloud" if ok else ("lost" if firebase.is_live() else "session")


def _say(level, text):
    st.session_state.setdefault("_dir_msgs", []).append((level, text))


def _new(pid, company, name="", email="", phone="", trade="Other", note=""):
    rows = _contacts(pid)
    rec = {"project_id": pid, "n": max([int(c.get("n") or 0) for c in rows] + [0]) + 1,
           "company": str(company).strip()[:80], "name": str(name).strip()[:80],
           "email": str(email).strip()[:120], "phone": str(phone).strip()[:40],
           "trade": trade if trade in TRADES else "Other", "notes": str(note).strip()[:300],
           "log": [], "created": datetime.now().isoformat()}
    rows.append(rec)
    return rec, _save(pid, rec)


def label(c):
    who = " — ".join(x for x in (c.get("company"), c.get("name")) if x) or "Unnamed"
    return f"{who} ({c.get('trade', 'Other')})"


def _first_name(c):
    name = str(c.get("name") or "").strip()
    return re.split(r"[\s,]+", name)[0] if name else ""


# ------------------------------------------------------- whose record is it

def _norm(text):
    return re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).strip()


def _named(c, text):
    """Does this text name the contact -- their company or their own name?"""
    t = _norm(text)
    if not t:
        return False
    for name in (c.get("company"), c.get("name")):
        k = _norm(name)
        if len(k) >= 3 and (k in t or (len(t) >= 4 and t in k)):
            return True
    return False


def _trade_fit(c, text):
    low = " " + str(text or "").lower() + " "
    return any(w in low for w in TRADES.get(c.get("trade"), []))


def _d(value):
    try:
        return date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def _day(d):
    return f"{d:%a %b} {d.day}"


def _span(a, b):
    return _day(a) if a == b else f"{a:%b} {a.day} – {b:%b} {b.day}"


def _clip(text, n=110):
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[:n - 1].rstrip() + "…"


# ----------------------------------------------- what the records have to say
# Each -> [{"id", "line", "mine", ...}]: one line of the email, and whether it
# looks like this contact's.

def _tasks(pid, c, start, end):
    try:
        rows = schedule.scheduled(schedule.read_plan(projects.latest_payload(pid, "timeline")))
    except Exception:
        rows = []
    out = []
    for k, t in enumerate(sorted(rows, key=lambda t: t["start"])):
        if t["end"] < start or t["start"] > end or t.get("state") == "done":
            continue
        under_way = "  (under way)" if t.get("state") == "started" else ""
        out.append({"id": f"t{k}", "line": f"{_span(t['start'], t['end'])}:  {_clip(t['task'], 90)}{under_way}",
                    "mine": _trade_fit(c, t["task"]) or _trade_fit(c, t.get("trade"))
                            or (bool(t.get("trade")) and _named(c, t.get("trade")))})
    return out


def _in_the_way(pid, c, today, weeks):
    """What the look-ahead found standing in front of this contact's activities."""
    import sp_lookahead as lookahead            # (it reads this module's trades)
    proj = st.session_state.get("active_project") or {}
    proj = proj if proj.get("id") == pid else {"id": pid}
    fits = lambda t: (_trade_fit(c, t["task"]) or _trade_fit(c, t.get("trade"))
                      or (bool(t.get("trade")) and _named(c, t.get("trade"))))
    return lookahead.for_trade(proj, fits, today, weeks)


def _inspections(pid, c, start, end=None):
    out = []
    for i in sorted(inspect_._items(pid), key=lambda i: str(i.get("scheduled") or "9")):
        when = _d(i.get("scheduled"))
        if i.get("status") not in inspect_.LIVE or not when or when < start or (end and when > end):
            continue
        slot = f", {i['window']}" if i.get("window") else ""
        area = f" — {i['area']}" if i.get("area") else ""
        who = f" ({i['authority']})" if i.get("authority") else ""
        out.append({"id": f"i{i['n']}", "line": f"{_day(when)}{slot}:  {i.get('type', '')}{area}{who}",
                    "mine": _trade_fit(c, i.get("type")), "when": when, "type": i.get("type", "")})
    return out


def _vendor_mine(c, vendor, item):
    return _named(c, vendor) if str(vendor or "").strip() else _trade_fit(c, item)


def _deliveries(pid, c, start, end):
    out = []
    for i in sorted(submittals._items(pid), key=lambda i: str(i.get("eta") or "9")):
        eta = _d(i.get("eta"))
        if not eta or _d(i.get("delivered")) or eta < start or eta > end:
            continue
        out.append({"id": f"d{i['n']}", "line": f"{_day(eta)}:  {i.get('item', '')}",
                    "mine": _vendor_mine(c, i.get("vendor"), i.get("item"))})
    return out


def _punch(pid, c, today):
    out = []
    for i in sorted(punch._items(pid), key=lambda i: (str(i.get("location", "")), i.get("n", 0))):
        if i.get("status") == "Closed":
            continue
        due = _d(i.get("due"))
        tail = (f" — due {_day(due)}" if due else "") + \
               (" (marked ready for review)" if i.get("status") == "Ready for review" else "")
        loc = f"{i['location']}: " if i.get("location") else ""
        out.append({"id": f"p{i.get('n')}", "line": f"#{i.get('n')}  {loc}{_clip(i.get('description'), 120)}{tail}",
                    "mine": _named(c, i.get("trade")) or _trade_fit(c, i.get("trade")),
                    "late": bool(due and due < today), "item": i})
    return out


def _submittals(pid, c, today):
    out = []
    for i in sorted(submittals._items(pid), key=lambda i: (submittals.order_by(i) or date.max, i.get("n", 0))):
        if _d(i.get("delivered")) or i.get("status") == "Not required":
            continue
        text, tone = submittals.standing(i, today)
        spec = f" ({i['spec']})" if i.get("spec") else ""
        out.append({"id": f"s{i['n']}", "line": f"{i.get('item', '')}{spec} — {text if text[:2].isupper() else text[0].lower() + text[1:]}",
                    "mine": _vendor_mine(c, i.get("vendor"), i.get("item")), "late": tone == "act"})
    return out


def _closeout(pid, c, today):
    out = []
    for i in sorted(closeout._items(pid), key=lambda i: (_d(i.get("due")) or date.max, i.get("n", 0))):
        if i.get("status") in closeout.DONE:
            continue
        due = _d(i.get("due"))
        tail = f", due {_day(due)}" if due else ""
        out.append({"id": f"c{i['n']}", "line": f"{i.get('item', '')} — {str(i.get('status', '')).lower()}{tail}",
                    "mine": _vendor_mine(c, i.get("source"), f"{i.get('item')} {i.get('kind')}"),
                    "late": bool(due and due < today)})
    return out


def _rfis(pid, c, today):
    out = []
    for r in sorted(rfi_panel._rfis(pid), key=lambda r: int(r.get("number") or 0)):
        status, days, late = rfi_panel._standing(r, today)
        if status != "Open":
            continue
        to = r.get("recipient") or {}
        mine = c.get("trade") in DESIGN or _named(c, f"{to.get('company', '')} {to.get('name', '')}") \
            or bool(c.get("email") and str(to.get("email", "")).strip().lower() == c["email"].lower())
        tail = (f" — out {days} day{'s' if days != 1 else ''}" if days is not None else "") + \
               (f", answer {late} day{'s' if late != 1 else ''} late" if late else "")
        out.append({"id": f"r{r.get('number')}", "line": f"RFI #{r.get('number')}  {_clip(r.get('subject'), 90)}{tail}",
                    "mine": mine, "late": bool(late)})
    return out


def _notes(pid, c, today):
    out = []
    for n in notes.open_notes(pid):
        due = _d(n.get("due"))
        out.append({"id": f"n{n['n']}", "line": _clip(n.get("text"), 200) + (f" (by {_day(due)})" if due else ""),
                    "mine": _named(c, n.get("text"))})
    return out


def sections(pid, c, kind, today, weeks=2):
    """-> [(key, heading, rows)] for one kind of email to one contact."""
    end = today + timedelta(days=7 * weeks)
    if kind == "lookahead":
        return [("tasks", "On the schedule", _tasks(pid, c, today, end)),
                ("holds", "In the way of that work", _in_the_way(pid, c, today, weeks)),
                ("insp", "Inspections", _inspections(pid, c, today, end)),
                ("deliv", "Deliveries expected", _deliveries(pid, c, today, end))]
    if kind == "inspection":
        return [("insp", "Inspections", _inspections(pid, c, today))]
    if kind == "punch":
        return [("punch", "Punch list", _punch(pid, c, today))]
    if kind == "submittal":
        return [("subm", "Submittals and material", _submittals(pid, c, today))]
    if kind == "rfi":
        return [("rfi", "Open RFIs", _rfis(pid, c, today))]
    if kind == "closeout":
        return [("close", "Closeout", _closeout(pid, c, today))]
    if kind == "notes":
        return [("notes", "Notes", _notes(pid, c, today))]
    if kind == "roundup":
        return [("tasks", "On the schedule, next two weeks", _tasks(pid, c, today, today + timedelta(days=14))),
                ("insp", "Inspections", _inspections(pid, c, today)),
                ("punch", "Punch list", _punch(pid, c, today)),
                ("subm", "Submittals and material", _submittals(pid, c, today)),
                ("close", "Closeout documents", _closeout(pid, c, today))]
    return []


# -------------------------------------------------------------- the wording

def compose(proj, c, kind, picked, today, weeks=2, sender=None):
    """-> (subject, body). picked: [(heading, [rows])] with only what goes in."""
    sender = sender or {}
    job = proj.get("name") or "the project"
    co = c.get("company") or "you"
    picked = [(h, rows) for h, rows in picked if rows]
    n = sum(len(rows) for _, rows in picked)
    s = "" if n == 1 else "s"
    late = sum(1 for _, rows in picked for r in rows if r.get("late"))
    end = today + timedelta(days=7 * weeks)
    span = f"{today:%b} {today.day} – {end:%b} {end.day}"
    week_word = {1: "week", 2: "two weeks", 3: "three weeks", 4: "four weeks"}.get(weeks, f"{weeks} weeks")

    if kind == "lookahead":
        subject = f"{job} — {weeks}-week look-ahead, {span}"
        intro = f"Here's what I have for your work at {job} over the next {week_word} ({span})."
        close = "If any of these dates are a problem, tell me now so I can work around it."
    elif kind == "inspection":
        first = picked[0][1][0] if n else None
        subject = (f"{job} — {first['type']} inspection {_day(first['when'])}" if n == 1
                   else f"{job} — inspections coming up")
        intro = (f"Heads up: there's an inspection coming at {job} that involves your work." if n == 1
                 else f"Heads up: these inspections at {job} involve your work.")
        close = ("Please have the work complete and ready before then, and let me know who will be "
                 "on site. If you won't be ready, call me before I lose the slot.")
    elif kind == "punch":
        subject = f"{job} — punch list: {n} open item{s}"
        intro = f"Here {'is' if n == 1 else 'are'} the open punch item{s} for {co} at {job}."
        close = ((f"{late} of these {'is' if late == 1 else 'are'} past the date. " if late else "")
                 + "Let me know as each one is done so I can walk it and close it out.")
    elif kind == "submittal":
        subject = f"{job} — submittals and deliveries"
        intro = f"Here's where I show your submittals and material for {job}. Please confirm or correct the dates."
        close = "Send me anything that's outstanding and I'll push it through."
    elif kind == "rfi":
        subject = f"{job} — open RFIs" + (f" ({late} late)" if late else "")
        intro = f"Following up on the open RFI{s} at {job}."
        close = ("It's late and it's holding up work. Can you give me a date?" if late and n == 1
                 else ("The late ones are holding up work. " if late else "")
                 + f"Can you give me a date for {'it' if n == 1 else 'each'}?")
    elif kind == "closeout":
        subject = f"{job} — closeout documents needed"
        intro = f"We're collecting closeout documents for {job}. I still need the following from {co}:"
        close = "Please send PDFs to this address. I need these in hand before turnover."
    elif kind == "notes":
        subject = f"{job} — notes"
        intro = f"A few things from {job} to pass along:"
        close = "Call me with any questions."
    elif kind == "roundup":
        subject = f"{job} — open items for {co}"
        intro = f"Here's everything I have open for {co} at {job}."
        close = "Call me if any of this doesn't match what you have."
    else:
        subject, intro, close = job, "", ""

    first = _first_name(c)
    lines = [f"Hi {first}," if first else "Hello,", ""]
    if intro:
        lines += [intro, ""]
    for heading, rows in picked:
        if len(picked) > 1:
            lines.append(heading.upper())
        lines += [("  " if len(picked) > 1 else "") + "- " + r["line"] for r in rows]
        lines.append("")
    if kind == "blank":
        lines += ["", ""]
    elif not n:
        lines += ["(Nothing is ticked to go in this email yet.)", ""]
    if close:
        lines += [close, ""]
    lines.append("Thanks,")
    lines += [x for x in (sender.get("name"), sender.get("company"), sender.get("phone")) if x]
    return _plain(subject), _plain("\n".join(lines))


def _plain(text):
    """Long dashes and curly quotes turn to garbage in some mail programs when
    a draft arrives through a link. Plain ones always survive."""
    for a, b in (("\u2014", "-"), ("\u2013", "-"), ("\u2026", "..."), ("\u2018", "'"), ("\u2019", "'"),
                 ("\u201c", '"'), ("\u201d", '"')):
        text = text.replace(a, b)
    return text


# ----------------------------------------------------- handing the draft over

def draft_link(via, to, subject, body, cc=""):
    """-> (url, whole): a link that opens the draft in the person's mail
    program. whole is False when the body was left out because the link would
    be too long for that program to take in one piece."""
    q = lambda v: quote(str(v).replace("\r\n", "\n").replace("\n", "\r\n"), safe="")

    def build(text):
        if via == "gmail":
            return ("https://mail.google.com/mail/?view=cm&fs=1&to=" + q(to) + (f"&cc={q(cc)}" if cc else "")
                    + "&su=" + q(subject) + "&body=" + q(text))
        if via == "outlook":
            return ("https://outlook.office.com/mail/deeplink/compose?to=" + q(to) + (f"&cc={q(cc)}" if cc else "")
                    + "&subject=" + q(subject) + "&body=" + q(text))
        return ("mailto:" + quote(to, safe="@,") + "?subject=" + q(subject) + (f"&cc={q(cc)}" if cc else "")
                + "&body=" + q(text))
    url = build(body)
    if len(url) <= LINK_LIMIT.get(via, 1900):
        return url, True
    return build(""), False


def eml(to_name, to, subject, body, cc="", attachment=None):
    """An unsent message as a file: Outlook and Apple Mail open it as a draft."""
    msg = EmailMessage()
    if to:
        msg["To"] = formataddr((to_name or "", to))
    if cc:
        msg["Cc"] = cc
    msg["Subject"] = subject
    msg["X-Unsent"] = "1"
    msg.set_content(body)
    if attachment:
        name, data = attachment
        msg.add_attachment(data, maintype="application", subtype="pdf", filename=name)
    return bytes(msg)


# ------------------------------------------------------------- what to send

QUIET_DAYS = 3      # after "I sent it", don't suggest the same email again for this long


def _recently(c, kind, today):
    for e in c.get("log") or []:
        d = _d(e.get("d"))
        if e.get("kind") == KINDS.get(kind) and d and 0 <= (today - d).days < QUIET_DAYS:
            return True
    return False


def suggestions(pid, contacts, today):
    """Emails the records say are worth sending now -> [(rank, contact n, kind, text)].
    One that was logged as sent in the last few days is not suggested again."""
    out = []
    for c in contacts:
        who = c.get("company") or c.get("name") or "Unnamed"
        soon = [r for r in _inspections(pid, c, today, today + timedelta(days=3)) if r["mine"]]
        if soon:
            out.append((0, c["n"], "inspection", f"**{who}** — {soon[0]['type']} inspection {_day(soon[0]['when'])}"
                        + (f" and {len(soon) - 1} more" if len(soon) > 1 else "")))
        rf = [r for r in _rfis(pid, c, today) if r["mine"]]
        if any(r["late"] for r in rf):
            k = sum(1 for r in rf if r["late"])
            out.append((1, c["n"], "rfi", f"**{who}** — {k} RFI answer{'s' if k != 1 else ''} late"))
        sb = [r for r in _submittals(pid, c, today) if r["mine"] and r["late"]]
        if sb:
            out.append((1, c["n"], "submittal", f"**{who}** — {len(sb)} submittal or order line{'s need' if len(sb) != 1 else ' needs'} action"))
        pu = [r for r in _punch(pid, c, today) if r["mine"]]
        if pu:
            k = sum(1 for r in pu if r["late"])
            out.append((1 if k else 2, c["n"], "punch", f"**{who}** — {len(pu)} open punch item{'s' if len(pu) != 1 else ''}"
                        + (f", {k} past the date" if k else "")))
        cl = [r for r in _closeout(pid, c, today) if r["mine"] and r["late"]]
        if cl:
            out.append((2, c["n"], "closeout", f"**{who}** — {len(cl)} closeout item{'s' if len(cl) != 1 else ''} past due"))
    by_n = {c["n"]: c for c in contacts}
    return sorted((r for r in out if not _recently(by_n[r[1]], r[2], today)), key=lambda r: (r[0], r[1]))


def brief(pid, today):
    """Lines for the Today page: only the emails that are about something
    late or about to happen. Open punch items alone don't nag every morning."""
    rows = _contacts(pid)
    return [text.replace("**", "") for rank, _, _, text in suggestions(pid, rows, today) if rank <= 1], len(rows)


def _pick(n, kind):
    """Button callback: load a contact and a kind of email into the drafter."""
    st.session_state.dir_to = n
    st.session_state.dir_kind = kind


def _log_sent(pid, n, kind, subject):
    for c in _contacts(pid):
        if c.get("n") == n:
            c["log"] = ([{"d": date.today().isoformat(), "kind": KINDS.get(kind, kind),
                          "subject": subject[:120]}] + list(c.get("log") or []))[:25]
            warn = projects.save_note(_save(pid, c))
            _say("warning" if warn else "success",
                 warn or f"Logged: {KINDS.get(kind, kind).lower()} to {c.get('company') or c.get('name')}, today.")


def _last(c):
    log = c.get("log") or []
    if not log:
        return ""
    d = _d(log[0].get("d"))
    return f"{log[0].get('kind', '')}, {d:%b} {d.day}" if d else str(log[0].get("kind", ""))


# ------------------------------------------------------------------- the page

def _drafter(proj, drawing_index, rows, today):
    pid = proj["id"]
    by_n = {c["n"]: c for c in rows}
    sug = suggestions(pid, rows, today)
    if sug:
        with st.container(border=True):
            st.markdown("**Worth sending now**")
            for k, (_, n, kind, text) in enumerate(sug[:8]):
                c1, c2 = st.columns([6, 1.3], vertical_alignment="center")
                c1.markdown(text + ("" if by_n[n].get("email") else "  ·  :orange[no email on file]"))
                c2.button("Draft it", key=f"dir_sug_{k}_{n}_{kind}", on_click=_pick, args=(n, kind),
                          **compat.stretch())
            if len(sug) > 8:
                st.caption(f"and {len(sug) - 8} more")

    order = sorted(by_n, key=lambda n: label(by_n[n]).lower())
    if st.session_state.get("dir_to") not in by_n:
        st.session_state.dir_to = order[0]
    # An email about a tab this plan doesn't have is not offered.
    kinds = [k for k in KINDS if plans.has_tab({"submittal": "Submittals", "closeout": "Closeout"}.get(k, "Directory"))]
    if st.session_state.get("dir_kind") not in kinds:
        st.session_state.dir_kind = "lookahead"
    c1, c2, c3 = st.columns([3, 2, 1], vertical_alignment="bottom")
    n = c1.selectbox("To", order, format_func=lambda n: label(by_n[n]), key="dir_to")
    kind = c2.selectbox("What", kinds, format_func=KINDS.get, key="dir_kind")
    weeks = 2
    if kind == "lookahead":
        weeks = int(c3.number_input("Weeks ahead", min_value=1, max_value=6, value=2, step=1, key="dir_weeks"))
    c = by_n[n]

    secs = sections(pid, c, kind, today, weeks)
    picked = []
    if kind != "blank":
        found = sum(len(r) for _, _, r in secs)
        mine = sum(1 for _, _, r in secs for x in r if x["mine"])
        if not found:
            st.info({"lookahead": "Nothing is on the schedule, the inspection list or the delivery dates in that window.",
                     "inspection": "No inspection has a date from today on. Give one a date on the Inspections tab.",
                     "punch": "There are no open punch items.", "submittal": "The submittal log has nothing open.",
                     "rfi": "There are no open RFIs.", "closeout": "Nothing is outstanding on the closeout list.",
                     "notes": "There are no open notes."}.get(kind, "There is nothing open in the records."))
        else:
            st.caption(f"{mine} of {found} line{'s' if found != 1 else ''} look like {c.get('company') or 'this contact'}'s "
                       f"and are ticked. Add or drop lines here first, then edit the wording below.")
        for key, heading, r in secs:
            if not r:
                continue
            by_line = {x["line"]: x for x in r}
            chosen = st.multiselect(f"{heading} ({len(r)})", list(by_line),
                                    default=[x["line"] for x in r if x["mine"]],
                                    key=f"dir_pick_{n}_{kind}_{key}_{weeks}_{len(r)}")
            picked.append((heading, [by_line[x] for x in r_order(r, chosen)]))

    sender = {"name": proj.get("mail_from", ""), "company": projects.company(proj),
              "phone": proj.get("mail_phone", "")}
    subject0, body0 = compose(proj, c, kind, picked, today, weeks, sender)
    # The boxes are keyed by what the draft is built from: change what goes
    # in and the wording is rebuilt; otherwise the person's edits stay put.
    h = hashlib.md5(repr((n, kind, weeks, subject0, body0)).encode()).hexdigest()[:10]
    subject = st.text_input("Subject", value=subject0, key=f"dir_subj_{h}")
    body = st.text_area("Message", value=body0, height=330, key=f"dir_body_{h}")

    via = proj.get("mail_via") if proj.get("mail_via") in VIA else "app"
    cc = str(proj.get("mail_cc") or "").strip()
    to = str(c.get("email") or "").strip()
    url, whole = draft_link(via, to, subject, body, cc)
    attach = None
    if kind == "punch" and picked and picked[0][1]:
        if st.checkbox("Make a PDF of these punch items to attach", key=f"dir_pdf_{n}"):
            pk = hashlib.md5(repr([x["id"] for x in picked[0][1]]).encode()).hexdigest()
            made = st.session_state.get("_dir_pdf")
            if not made or made["key"] != pk:
                try:
                    with st.spinner("Building the PDF..."):
                        data = punch.build_pdf([x["item"] for x in picked[0][1]], proj, drawing_index,
                                               company=projects.company(proj))
                    made = {"key": pk, "pdf": bytes(data)}
                except Exception as e:
                    st.warning(f"The PDF couldn't be built ({type(e).__name__}). The email is unaffected.")
                    made = None
                st.session_state._dir_pdf = made
            if made:
                stem = re.sub(r"[^A-Za-z0-9]+", "_", c.get("company") or "sub").strip("_")
                attach = (f"Punch_list_{stem}_{today:%Y-%m-%d}.pdf", made["pdf"])

    if not sender["name"]:
        st.caption("Emails aren't signed with your name yet. Add it under \"How drafts open, and your "
                   "sign-off\" below.")
    if not to:
        st.warning("No email address on file for this contact. The draft will open with the To line empty; "
                   "add the address in the table below.")
    b1, b2, b3, b4 = st.columns([2.2, 2, 1.6, 2.2], vertical_alignment="center")
    b1.link_button({"app": "Open in my mail app", "gmail": "Open in Gmail", "outlook": "Open in Outlook"}[via],
                   url, type="primary", **compat.stretch())
    b2.download_button("Draft file (.eml)" + (" with the PDF" if attach else ""),
                       eml(c.get("name"), to, subject, body, cc, attach), key=f"dir_eml_{h}_{bool(attach)}",
                       file_name=re.sub(r"[^A-Za-z0-9]+", "_", subject).strip("_")[:60] + ".eml",
                       mime="message/rfc822", **compat.stretch(),
                       help="Opens in Outlook or Apple Mail as an unsent message. The only way to carry an attachment.")
    if attach:
        b3.download_button("The PDF alone", attach[1], file_name=attach[0], mime="application/pdf",
                           key=f"dir_pdfdl_{h}", **compat.stretch())
    if b4.button("I sent it — log it", key=f"dir_log_{h}", **compat.stretch(),
                 help="Keeps a line on this contact: what you sent and when."):
        _log_sent(pid, n, kind, subject)
        st.rerun()
    if not whole:
        st.warning("This message is too long to hand to the mail program through a link, so the draft will "
                   "open with the address and subject only. Copy the text from the box below and paste it "
                   "in, or use the draft file.")
    with st.expander("The text, to copy", expanded=not whole):
        st.code(f"Subject: {subject}\n\n{body}", language=None)
    if _last(c):
        st.caption(f"Last logged to {c.get('company') or c.get('name')}: {_last(c)}.")


def r_order(rows, chosen):
    """The ticked lines, in the order the records list them (not click order)."""
    keep = set(chosen)
    return [x["line"] for x in rows if x["line"] in keep]


def _settings(proj):
    with st.expander("How drafts open, and your sign-off"):
        with st.form("dir_settings", border=False):
            c1, c2 = st.columns(2)
            via = c1.selectbox("Open drafts in", list(VIA), format_func=VIA.get,
                               index=list(VIA).index(proj.get("mail_via")) if proj.get("mail_via") in VIA else 0)
            cc = c2.text_input("Always CC (optional)", value=proj.get("mail_cc", ""),
                               placeholder="pm@yourcompany.com")
            c3, c4 = st.columns(2)
            name = c3.text_input("Your name, as it signs emails", value=proj.get("mail_from", ""))
            phone = c4.text_input("Your phone (optional)", value=proj.get("mail_phone", ""))
            if st.form_submit_button("Save", type="primary"):
                warn = projects.save_note(projects.update_project(
                    proj["id"], mail_via=via, mail_cc=cc.strip()[:120], mail_from=name.strip()[:80],
                    mail_phone=phone.strip()[:40]))
                _say("warning" if warn else "success", warn or "Saved.")
                st.rerun()
        st.caption(f"Emails are signed with your name, then {projects.company(proj)} (set in the project's "
                   f"Settings). Site Pilot never sends mail: it opens a draft for you to read and send.")


def _csv(rows):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Company", "Contact", "Trade", "Email", "Phone", "Notes", "Last email logged"])
    for c in sorted(rows, key=lambda c: label(c).lower()):
        w.writerow([c.get("company"), c.get("name"), c.get("trade"), c.get("email"), c.get("phone"),
                    c.get("notes"), _last(c)])
    return out.getvalue().encode("utf-8-sig")


def _copy_from(pid, rows):
    """Subs repeat from job to job: bring another project's contacts across."""
    # This runs on every click (a popover's contents always do), so the list
    # of projects is read once a session, not once a click.
    if "_dir_projects" not in st.session_state:
        st.session_state._dir_projects = [{"id": p.get("id"), "name": p.get("name", "")}
                                          for p in projects.list_projects()]
    others = [p for p in st.session_state._dir_projects if p.get("id") != pid]
    if not others:
        st.caption("No other project to copy from yet.")
        return
    src = st.selectbox("Copy contacts from", [p["id"] for p in others],
                       format_func=lambda i: next(p.get("name", i) for p in others if p["id"] == i),
                       key="dir_copy_src")
    if st.button("Copy them here", key="dir_copy_go"):
        theirs = firebase.doc_list(COL_CONTACTS, where=("project_id", "==", src), limit=500) \
            if firebase.is_live() else st.session_state.get("_contacts", {}).get(src, [])
        have = {(_norm(c.get("company")), _norm(c.get("name")), _norm(c.get("email"))) for c in rows}
        added, status = 0, "cloud"
        for t in theirs:
            if (_norm(t.get("company")), _norm(t.get("name")), _norm(t.get("email"))) in have:
                continue
            _, got = _new(pid, t.get("company", ""), t.get("name", ""), t.get("email", ""),
                          t.get("phone", ""), t.get("trade", "Other"), t.get("notes", ""))
            status = got if got != "cloud" else status
            added += 1
        warn = projects.save_note(status)
        _say("warning" if warn else "success",
             warn or (f"Copied {added} contact{'s' if added != 1 else ''}." if added
                      else "Nothing to copy: they are all here already."))
        st.rerun()


def _contacts_table(pid, rows):
    st.markdown('<div class="section-title">Contacts</div>', unsafe_allow_html=True)
    with st.form("dir_add", clear_on_submit=True, border=True):
        c1, c2, c3, c4, c5, c6 = st.columns([2, 1.7, 1.6, 2.2, 1.4, 0.8], vertical_alignment="bottom")
        company = c1.text_input("Company", placeholder="Bay Electric")
        name = c2.text_input("Contact", placeholder="Mike Torres")
        trade = c3.selectbox("Trade", list(TRADES))
        email = c4.text_input("Email", placeholder="mike@bayelectric.com")
        phone = c5.text_input("Phone", placeholder="410-555-0142")
        add = c6.form_submit_button("Add", type="primary", **compat.stretch())
    if add:
        if not (company.strip() or name.strip()):
            st.warning("Give the contact a company or a name.")
        elif email.strip() and "@" not in email:
            st.warning("That email address doesn't look right.")
        else:
            _, status = _new(pid, company, name, email, phone, trade)
            warn = projects.save_note(status)
            if warn:
                _say("warning", warn)
            st.rerun()
    if not rows:
        st.info("No contacts yet. Add the subs, suppliers, the architect and the owner here; the trade "
                "you give each one is how the page knows which inspections, schedule lines and punch "
                "items are theirs.")
        with st.popover("Copy contacts from another project"):
            _copy_from(pid, rows)
        return

    shown = sorted(rows, key=lambda c: label(c).lower())
    data = [{"No.": c["n"], "Company": c.get("company", ""), "Contact": c.get("name", ""),
             "Trade": c.get("trade", "Other"), "Email": c.get("email", ""), "Phone": c.get("phone", ""),
             "Notes": c.get("notes", ""), "Last email": _last(c)} for c in shown]
    ver = st.session_state.get("_dir_ver", 0)
    # The key changes with what is under the table; see README on editable tables.
    edited = st.data_editor(
        data, key=f"dir_tbl_{ver}_{len(rows)}", hide_index=True, **compat.stretch(),
        height=min(560, 74 + 35 * len(data)), disabled=["No.", "Last email"],
        column_config={"No.": st.column_config.NumberColumn(width=50),
                       "Company": st.column_config.TextColumn(width="medium"),
                       "Contact": st.column_config.TextColumn(width="medium"),
                       "Trade": st.column_config.SelectboxColumn(options=list(TRADES), required=True, width=160),
                       "Email": st.column_config.TextColumn(width="medium"),
                       "Phone": st.column_config.TextColumn(width=130),
                       "Notes": st.column_config.TextColumn(width="medium"),
                       "Last email": st.column_config.TextColumn(width=170, help="From 'I sent it — log it'.")})
    by_n = {c["n"]: c for c in shown}
    tidy = lambda v, k: " ".join(str(v or "").split())[:k]
    changed, status = 0, "cloud"
    for row in edited:
        c = by_n.get(row.get("No."))
        if not c:
            continue
        new = {"company": tidy(row.get("Company"), 80), "name": tidy(row.get("Contact"), 80),
               "trade": row.get("Trade") if row.get("Trade") in TRADES else "Other",
               "email": tidy(row.get("Email"), 120), "phone": tidy(row.get("Phone"), 40),
               "notes": tidy(row.get("Notes"), 300)}
        old = {"company": tidy(c.get("company"), 80), "name": tidy(c.get("name"), 80),
               "trade": c.get("trade") if c.get("trade") in TRADES else "Other",
               "email": tidy(c.get("email"), 120), "phone": tidy(c.get("phone"), 40),
               "notes": tidy(c.get("notes"), 300)}
        if new != old:
            c.update(new)
            got = _save(pid, c)
            status = got if got != "cloud" else status
            changed += 1
    if changed:
        warn = projects.save_note(status)
        if warn:
            _say("warning", warn)
        st.session_state._dir_ver = ver + 1
        st.rerun()

    c1, c2, c3, _ = st.columns([1.5, 1.8, 2.6, 2.5], vertical_alignment="bottom")
    c1.download_button("Download as CSV", _csv(rows), key="dir_csv",
                       file_name=f"directory_{date.today():%Y-%m-%d}.csv", mime="text/csv", **compat.stretch())
    with c2.popover("Delete a contact", **compat.stretch()):
        pick = st.selectbox("Which one", [f"{c['n']} — {label(c)}" for c in shown], key="dir_del_pick")
        if st.button("Delete", key="dir_del_go"):
            n = int(pick.split(" — ")[0])
            rows[:] = [c for c in rows if c.get("n") != n]
            if firebase.is_live() and not firebase.doc_delete(COL_CONTACTS, f"{pid}_{n}"):
                _say("warning", "That contact could not be removed from the cloud and will come back next session.")
            st.session_state._dir_ver = ver + 1
            st.rerun()
    with c3.popover("Copy contacts from another project", **compat.stretch()):
        _copy_from(pid, rows)


def render(proj, drawing_index=None):
    pid = proj["id"]
    today = date.today()
    st.markdown('<div class="section-title">Draft an email</div>', unsafe_allow_html=True)
    st.caption("Pick who it's to and what it's about. The draft is written from this project's own "
               "records, you tick what goes in and fix the wording, and it opens in your mail program "
               "to send. Nothing is sent from here.")
    for level, text in st.session_state.pop("_dir_msgs", []):
        getattr(st, level, st.info)(text)
    rows = _contacts(pid)
    if rows:
        _drafter(proj, drawing_index or {}, rows, today)
        _settings(proj)
    else:
        st.info("Add your first contact below and the drafter appears here.")
    _contacts_table(pid, rows)
