"""The look-ahead: every activity coming up, and what is in its way.

A superintendent's weekly look-ahead is the schedule's next few weeks plus a
question asked of each activity: can it really start? The answers are in the
job's other records -- the submittal log, the RFI log, the inspection list,
the blocking list, the progress marked on the drawings -- but nobody has the
hour it takes to cross-check them every week. This page does that
cross-check, from the records as they stand, each time it is opened.

HOW AN ITEM GETS ATTACHED TO AN ACTIVITY. Nothing is linked by hand first:

  THE SCHEDULE   a task it follows that has not finished; its own start date
                 gone by with nothing recorded.
  A RULE         work that closes up a wall or a ceiling waits on the in-wall
                 inspections, the blocking, and the rough-in marked on the
                 drawings. The rule goes by the activity's name ("drywall",
                 "ceiling grid"), and says so.
  THE SAME WORD  a submittal, an RFI or a note that names the same thing the
                 activity does ("hood" and "hood"). Words that say WHERE
                 (kitchen, bar) or mean nothing alone (install, rough) are
                 not counted.
  THE SAME TRADE only where there is a real problem with the dates, because
                 a trade is a loose match.

Every line says which of these put it there. A line that is wrong is taken
off with a reason-free "Not in the way", and stays off; a hold the records
don't know about is typed in. Those corrections are the only thing this page
stores (COL_HOLDS). There is no AI on this page: a look-ahead that might be
making something up is one nobody can hand to a subcontractor.
"""
import html
import re
from datetime import date, datetime, timedelta

import streamlit as st
from fpdf.enums import XPos, YPos

import sp_blocking as blocking
import sp_jobtype as jobtype
import sp_selections as selections
import sp_plan as plans
import sp_changes as changes
import sp_compat as compat
import sp_firebase as firebase
import sp_inspect as inspect_
import sp_notes as notes
import sp_projects as projects
import sp_rfi as pdfkit
import sp_rfi_panel as rfi_panel
import sp_schedule as schedule
import sp_submittals as submittals
from sp_config import COL_HOLDS

SOON = 7                      # days: an activity this close turns "watch" into "needs you now"
TONES = {"act": 0, "watch": 1}

# Words that say where, or say nothing on their own, and so can't tie two things together.
STOP = set("""install installation installs installed rough roughin final finals finish finishes start
    complete completion work works phase area areas level room rooms new existing with from that this
    into set setting trim out punch general misc items item system systems equipment material materials
    delivery deliver delivered order ordered submittal submittals shop drawings drawing inspection
    inspect inspections prep preparation layout begin continue above below wall walls
    kitchen dining bar restroom restrooms toilet patio office basement lobby corridor storage back
    front house east west north south first second third interior exterior main hang""".split())
SHORT = {"gas", "hvac", "rtu", "act", "frp", "lvt", "ada", "pos", "mep", "gwb", "led"}
SAME = {"gypsum": "drywall", "gyp": "drywall", "sheetrock": "drywall", "gwb": "drywall", "wallboard": "drywall",
        "casework": "millwork", "cabinet": "millwork", "cabinetry": "millwork", "cooler": "walkin",
        "freezer": "walkin", "walk": "walkin", "exhaust": "hood", "suppression": "hood", "ansul": "hood",
        "acoustic": "ceil", "acoustical": "ceil", "act": "ceil", "sprinkler": "sprinkler", "electric": "electrical",
        "electrician": "electrical", "plumber": "plumb", "lvt": "floor", "carpet": "floor", "framer": "fram",
        "painter": "paint", "storefront": "glaz", "glass": "glaz", "signage": "sign", "rtu": "hvac",
        "mechanical": "hvac", "ductwork": "duct"}
WALLS = re.compile(r"drywall|gyp|sheet ?rock|wall ?board|hang(ing)? board|close[- ]?(in|up)")
CEILINGS = re.compile(r"ceiling|acoustic|\bact\b")
NOT_COVER = re.compile(r"finish|tape|taping|sand|prime|paint|inspect|deliver|submittal|order|rough|above|fram|demo|layout")
BEFORE_CEILING = ["Above-ceiling / close-in", "Electrical rough-in", "Plumbing rough-in", "Mechanical rough-in",
                  "Fire sprinkler rough-in", "Fire alarm rough-in"]


# ------------------------------------------------------------ small helpers

def _d(value):
    try:
        return date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def _long(value):
    """'December 12, 2026' (how RFIs keep dates) or ISO -> date."""
    got = _d(value)
    if got:
        return got
    try:
        return datetime.strptime(str(value or "").strip(), "%B %d, %Y").date()
    except ValueError:
        return None


def _md(d):
    return f"{d:%a %b} {d.day}"


def stems(text):
    """The words in a name that say WHAT it is, cut back to a common form."""
    out = set()
    for w in re.findall(r"[a-z0-9]+", str(text or "").lower().replace("walk-in", "walkin").replace("walk in", "walkin")):
        if w in STOP or (len(w) < 4 and w not in SHORT) or w.isdigit():
            continue
        if w.endswith("ing") and len(w) >= 7:
            w = w[:-3]
        elif w.endswith("s") and len(w) >= 5 and not w.endswith("ss"):
            w = w[:-1]
        w = SAME.get(w, w)
        if w not in STOP:
            out.add(w)
    return out


def _trades(text):
    import sp_directory as directory            # (it reads this module too)
    low = " " + str(text or "").lower() + " "
    return {t for t, keys in directory.TRADES.items() if any(k in low for k in keys)}


# -------------------------------------------------------- the user's corrections

def _holds(pid):
    store = st.session_state.setdefault("_holds", {})
    if pid not in store:
        store[pid] = firebase.doc_list(COL_HOLDS, where=("project_id", "==", pid), limit=1000) \
            if firebase.is_live() else []
    return store[pid]


def _put(pid, rec):
    items = _holds(pid)
    rec.update(project_id=pid, n=max([int(h.get("n") or 0) for h in items] + [0]) + 1,
               created=datetime.now().isoformat(timespec="seconds"))
    items.append(rec)
    ok = firebase.doc_set(COL_HOLDS, f"{pid}_{rec['n']}", rec)
    return "cloud" if ok else ("lost" if firebase.is_live() else "session")


def _drop(pid, n):
    items = _holds(pid)
    items[:] = [h for h in items if h.get("n") != n]
    if firebase.is_live():
        firebase.doc_delete(COL_HOLDS, f"{pid}_{n}")


# ------------------------------------------------------------- the cross-check

def build(proj, today=None, weeks=3):
    """-> {"rows": [{"task", "lines", "tone"}], "loose": [...], "end", ...} or
    None when there is no schedule to look ahead in.

    A line: {"key", "tone" ("act" | "watch"), "text", "why", "tab"}.
    """
    pid, sig = proj["id"], proj.get("pdf_sig", "")
    today = today or date.today()
    plan = schedule.read_plan(projects.latest_payload(pid, "timeline"))
    tasks = schedule.scheduled(plan) if plan and plan.get("tasks") else []
    if not tasks:
        return None
    end = today + timedelta(days=7 * weeks)
    by_wbs = {t["wbs"]: t for t in tasks}
    coming = sorted((t for t in tasks if t["state"] != "done" and t["start"] <= end),
                    key=lambda t: (t["start"], t["wbs"]))
    held = _holds(pid)
    off = {h.get("key") for h in held if h.get("state") == "dismissed"}

    # A tab this plan doesn't have puts nothing in the way: its records can't be
    # seen or cleared from here, so they are left out of the list.
    subs = [i for i in submittals._items(pid) if not _d(i.get("delivered")) and i.get("status") != "Not required"] \
        if plans.has_tab("Submittals") else []
    rfis = [r for r in rfi_panel._rfis(pid) if (r.get("status") or "Open") == "Open"]
    insp = {}
    for i in inspect_._items(pid):
        base = i["type"][len(inspect_.REDO):] if str(i.get("type", "")).startswith(inspect_.REDO) else i.get("type", "")
        if i.get("status") != "Cancelled":
            insp.setdefault(base, []).append(i)
    open_notes = [n for n in notes.open_notes(pid) if _d(n.get("due"))]
    block = [i for i in blocking._items(pid) if i.get("status") in ("Needed", "Installed", "Checked")] \
        if plans.has_tab("Blocking") else []
    unsigned = [c for c in changes.open_changes(pid) if not c.get("proceed")] if plans.has_tab("Changes") else []
    notice_days = int(float(proj.get("change_notice_days") or 0))
    used = set()

    def when_here(i):
        """(date it can be on site, is that a promise or only the best case)"""
        eta, ordered, lead = _d(i.get("eta")), _d(i.get("ordered")), float(i.get("lead") or 0)
        if eta:
            return eta, True
        if ordered and lead:
            return ordered + timedelta(days=round(lead * 7)), True
        if lead:
            return today + timedelta(days=round(lead * 7)), False
        return None, False

    def inspection_line(base, t, why):
        got = insp.get(base) or []
        if any(i.get("status") == "Passed" for i in got):
            return None
        soon = (t["start"] - today).days <= SOON
        if not got:
            return None
        last = sorted(got, key=lambda i: i.get("n", 0))[-1]
        status, booked = last.get("status", "Not requested"), _d(last.get("scheduled"))
        area = f" ({last['area']})" if last.get("area") else ""
        if status == "Failed":
            text, tone = f"{base}{area} inspection failed and has not been re-inspected", "act"
        elif status == "Scheduled" and booked:
            late = booked >= t["start"]
            text = f"{base}{area} inspection is booked for {_md(booked)}" + (", which is not before this starts" if late else "")
            tone = "act" if late else "watch"
        elif status == "Requested":
            text, tone = f"{base}{area} inspection is requested, with no date yet", "act" if soon else "watch"
        else:
            text, tone = f"{base}{area} inspection has not been requested", "act" if soon else "watch"
        used.add(("insp", base))
        return {"key": f"insp:{base}", "tone": tone, "text": text, "why": why, "tab": "Inspections"}

    rows = []
    for t in coming:
        name = str(t["task"])
        low = name.lower()
        mine, t_trades = stems(name), _trades(name + " " + str(t.get("trade") or ""))
        soon = (t["start"] - today).days <= SOON
        lines = []

        def add(line):
            if line and f"{t['id']}|{line['key']}" not in off and line["key"] not in {x["key"] for x in lines}:
                lines.append(line)

        # ---- the schedule itself
        if t["state"] == "todo" and t["start"] < today:
            add({"key": "late-start", "tone": "act", "tab": "Schedule", "why": "the schedule",
                 "text": f"Was due to start {_md(t['start'])} and isn't marked started"})
        if t["state"] == "started" and t["end"] < today:
            add({"key": "late-finish", "tone": "act", "tab": "Schedule", "why": "the schedule",
                 "text": f"Was due to finish {_md(t['end'])} and isn't marked finished"})
        if t["state"] == "todo":
            for p in t.get("predecessors") or []:
                before = by_wbs.get(p)
                if not before or before["state"] == "done":
                    continue
                stuck = (before["state"] == "todo" and before["start"] < today) or \
                        (before["state"] == "started" and before["end"] < today)
                if stuck or soon:
                    said = ("under way, forecast to finish " + _md(before["end"]) if before["state"] == "started"
                            else "not started, due to start " + _md(before["start"]))
                    add({"key": f"pred:{before['id']}", "tone": "act" if stuck else "watch", "tab": "Schedule",
                         "why": "the schedule", "who": before.get("trade", ""),
                         "text": f"Follows {before['wbs']} {before['task']}: {said}"
                                 + (" (waiting on an update)" if stuck else "")})

        # ---- closing up a wall or a ceiling
        walls = bool(WALLS.search(low)) and not NOT_COVER.search(low)
        ceilings = not walls and bool(CEILINGS.search(low)) and not NOT_COVER.search(low)
        if walls or ceilings:
            why = "this closes up " + ("walls" if walls else "the ceiling")
            needed = list(inspect_.IN_WALL) if walls else BEFORE_CEILING
            for base in needed:
                add(inspection_line(base, t, why))
            if not any(insp.get(b) for b in needed):
                add({"key": "insp:none", "tone": "watch", "tab": "Inspections", "why": why,
                     "text": "None of the inspections that come before close-up are on the Inspections list"})
            for kind in ("Electrical rough-in", "Plumbing rough-in"):
                try:
                    ready = inspect_.readiness(pid, sig, kind)
                except Exception:
                    ready = None
                if ready and ready["waiting"]:
                    add({"key": f"rough:{kind}", "tone": "act" if soon else "watch", "tab": "Progress", "why": why,
                         "text": f"{kind}: {ready['waiting']} of {ready['total']} marked on the drawings "
                                 f"{'is' if ready['waiting'] == 1 else 'are'} not roughed in yet"})
            if walls and block:
                out = sum(1 for i in block if i.get("status") == "Needed")
                unchecked = sum(1 for i in block if i.get("status") == "Installed")
                if out:
                    add({"key": "blocking", "tone": "act" if soon else "watch", "tab": "Blocking", "why": why,
                         "text": f"Blocking: {out} of {len(block)} not in"})
                elif unchecked:
                    add({"key": "blocking-check", "tone": "watch", "tab": "Blocking", "why": why,
                         "text": f"Blocking: all in, {unchecked} not yet checked"})

        # ---- an inspection that is itself on the schedule
        if "inspect" in low:
            hit = [b for b in insp if stems(b) & mine]
            for base in hit:
                add(inspection_line(base, t, "same inspection"))
            if not hit:
                add({"key": "insp:missing", "tone": "act" if soon else "watch", "tab": "Inspections",
                     "why": "the schedule", "text": "This inspection isn't on the Inspections list yet"})

        # ---- submittals and material
        for i in subs:
            words = stems(i.get("item")) & mine
            trade = not words and bool(_trades(i.get("item")) & t_trades)
            if not words and not trade:
                continue
            said, tone = submittals.standing(i, today)
            here, firm = when_here(i)
            late = bool(here and here > t["start"])
            if trade and not (late or tone == "act"):
                continue                        # a loose match is only worth a line when the dates are a problem
            text = f"{i.get('item', 'Item')}: {said}" if said else f"{i.get('item', 'Item')}: not on site yet"
            if late:
                text += (f". Expected {_md(here)}, after this starts" if firm
                         else f". Ordered today it would arrive about {_md(here)}, after this starts")
            used.add(("subm", i.get("n")))
            add({"key": f"subm:{i.get('n')}", "tab": "Submittals", "who": i.get("vendor", ""),
                 "tone": "act" if late or tone == "act" else "watch", "text": text,
                 "why": "same word: " + ", ".join(sorted(words)) if words else "same trade"})

        # ---- RFIs
        for r in rfis:
            words = stems(f"{r.get('subject', '')} {str(r.get('question', ''))[:240]}") & mine
            _, days, late = rfi_panel._standing(r, today)
            trade = not words and late and bool(_trades(f"{r.get('subject', '')} {r.get('question', '')}") & t_trades)
            if not words and not trade:
                continue
            due = _long(r.get("due"))
            text = f"RFI {r.get('number')}: {str(r.get('subject', ''))[:70]} — unanswered"
            text += f", {late} day{'s' if late != 1 else ''} overdue" if late else \
                    (f", answer due {_md(due)}" if due else "")
            used.add(("rfi", r.get("number")))
            add({"key": f"rfi:{r.get('number')}", "tab": "RFIs", "who": (r.get("recipient") or {}).get("company", ""),
                 "tone": "act" if late or soon or (due and due >= t["start"]) else "watch", "text": text,
                 "why": "same word: " + ", ".join(sorted(words)) if words else "same trade, and overdue"})

        # ---- a change that covers this work and isn't approved
        for c in unsigned:
            words = stems(c.get("title")) & mine
            if words:
                said, _ = changes.standing(c, today, notice_days)
                price = f", {changes.money(c.get('price'))}" if float(c.get("price") or 0) else ""
                add({"key": f"chg:{c.get('n')}", "tab": "Changes", "tone": "act" if soon else "watch",
                     "text": f"Change {c.get('n')} ({str(c.get('title', ''))[:50]}{price}) is not approved. {said}",
                     "why": "same word: " + ", ".join(sorted(words))})

        # ---- notes with a date
        for n in open_notes:
            words = stems(n.get("text")) & mine
            due = _d(n.get("due"))
            if words and due <= t["end"]:
                used.add(("note", n.get("n")))
                add({"key": f"note:{n.get('n')}", "tab": "Notes", "tone": "act" if due <= today or soon else "watch",
                     "text": f"Note due {_md(due)}: {str(n.get('text', ''))[:90]}",
                     "why": "same word: " + ", ".join(sorted(words))})

        # ---- what the superintendent added
        for h in held:
            if h.get("state") == "added" and h.get("task_id") == t["id"]:
                lines.append({"key": f"hold:{h['n']}", "tone": "act", "tab": "", "why": "added by hand",
                              "text": str(h.get("text", "")), "who": h.get("who", ""), "n": h["n"]})
        lines.sort(key=lambda x: TONES[x["tone"]])
        rows.append({"task": t, "lines": lines, "tone": lines[0]["tone"] if lines else "clear"})

    # ---- needing action, and not tied to anything coming up
    loose = []
    for i in subs:
        said, tone = submittals.standing(i, today)
        if tone == "act" and ("subm", i.get("n")) not in used:
            loose.append({"tone": "act", "tab": "Submittals", "text": f"{i.get('item', 'Item')}: {said}"})
    if jobtype.residential(proj) and plans.has_tab("Selections"):
        # A choice the owner hasn't made, needed inside these weeks, holds whatever waits on it.
        for i in selections.due_within(pid, today, end):
            said, tone = selections.standing(i, today)
            loose.append({"tone": "act" if tone == "act" else "watch", "tab": "Selections",
                          "text": f"Owner's selection, {i.get('item', 'item')}: {said[0].lower() + said[1:]}"})
    for r in rfis:
        _, days, late = rfi_panel._standing(r, today)
        if late and ("rfi", r.get("number")) not in used:
            loose.append({"tone": "act", "tab": "RFIs",
                          "text": f"RFI {r.get('number')}: {str(r.get('subject', ''))[:70]} — {late} days overdue"})
    for base, got in insp.items():
        last = sorted(got, key=lambda i: i.get("n", 0))[-1]
        booked = _d(last.get("scheduled"))
        if last.get("status") == "Scheduled" and booked and today <= booked <= end and ("insp", base) not in used:
            loose.append({"tone": "watch", "tab": "Inspections", "text": f"{base} inspection booked for {_md(booked)}"})
    return {"rows": rows, "loose": loose, "today": today, "end": end, "weeks": weeks,
            "clear": sum(1 for r in rows if r["tone"] == "clear"),
            "act": sum(1 for r in rows if r["tone"] == "act"),
            "watch": sum(1 for r in rows if r["tone"] == "watch")}


def needs_dates(proj, found):
    """Submittal items that name an activity coming up and have no 'needed on
    site' date: [(item, task)]. The schedule can supply it."""
    out = []
    items = {i.get("n"): i for i in submittals._items(proj["id"])}
    for row in found["rows"]:
        for line in row["lines"]:
            if line["key"].startswith("subm:") and line["why"].startswith("same word"):
                i = items.get(int(line["key"][5:]))
                if i and not _d(i.get("need")) and all(i is not x for x, _ in out):
                    out.append((i, row["task"]))
    return out


# -------------------------------------------------------------- other pages

def brief(proj, today):
    """For the Today page: lines that need the superintendent now, soonest first."""
    try:
        found = build(proj, today, 3)
    except Exception:
        return None
    if not found:
        return None
    lines = []
    for row in found["rows"]:
        t = row["task"]
        for line in row["lines"]:
            if line["tone"] == "act" and line["key"] not in ("late-start", "late-finish"):
                lines.append(f"{t['task'][:40]} ({_md(t['start'])}): {line['text'][:110]}")
    return {"lines": lines, "found": found}


def for_trade(proj, fits, today, weeks=2):
    """For an email to one sub: what stands in the way of THEIR activities.
    fits(task) says whether a task is theirs. -> [{"id", "line", "mine"}]"""
    try:
        found = build(proj, today, weeks)
    except Exception:
        found = None
    out = []
    for row in (found or {}).get("rows", []):
        t = row["task"]
        if not row["lines"]:
            continue
        said = "; ".join(l["text"] for l in row["lines"][:4])
        out.append({"id": f"h{t['id']}", "mine": bool(fits(t)),
                    "line": f"{t['task'][:60]} (starts {_md(t['start'])}):  {said[:300]}"})
    return out


# ------------------------------------------------------------------ on paper

def as_text(proj, found):
    out = [f"{proj.get('name', 'Project')} — look-ahead, {_md(found['today'])} to {_md(found['end'])}", ""]
    for row in found["rows"]:
        t = row["task"]
        out.append(f"{t['wbs']}. {t['task']} — {_md(t['start'])} to {_md(t['end'])}"
                   + (f" — {t['trade']}" if t.get("trade") else "")
                   + ("  [under way]" if t["state"] == "started" else ""))
        out += [f"     {'!!' if l['tone'] == 'act' else ' -'} {l['text']}" for l in row["lines"]] or ["      clear to go"]
    if found["loose"]:
        out += ["", "Also needing action:"] + [f"   - {l['text']}" for l in found["loose"]]
    return "\n".join(out)


def build_pdf(proj, found, company=""):
    """The sheet for the weekly meeting: each activity, and what has to happen first."""
    C = pdfkit._clean
    pdf = pdfkit._RFIDoc(company, 0, title=f"{found['weeks']}-WEEK LOOK-AHEAD",
                         tag=f"{found['today']:%b} {found['today'].day}, {found['today'].year}")
    pdf.add_page()
    pdfkit._field_grid(pdf, [
        ("Project", f"{proj.get('name', '')}{'  |  #' + proj['number'] if proj.get('number') else ''}"),
        ("Period", f"{_md(found['today'])} to {_md(found['end'])}"),
        ("Activities", f"{len(found['rows'])} coming up: {found['clear']} clear to go, "
                       f"{found['act'] + found['watch']} with something in the way"),
    ])
    pdf.ln(3)
    for row in found["rows"]:
        t = row["task"]
        if pdf.get_y() > 245:
            pdf.add_page()
        pdf.set_fill_color(*pdfkit.NAVY)
        pdf.set_text_color(255, 255, 255)
        pdf.set_font("helvetica", "B", 9.5)
        pdf.set_x(14)
        head = f"  {t['wbs']}  {t['task']}"[:78]
        pdf.cell(128, 6.5, C(head), fill=True)
        pdf.set_font("helvetica", "", 8.5)
        pdf.cell(60, 6.5, C(f"{t['start']:%b} {t['start'].day} - {t['end']:%b} {t['end'].day}"
                            + (f"  |  {t['trade']}"[:22] if t.get("trade") else "") + "  "),
                 fill=True, align="R", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.set_text_color(*pdfkit.INK)
        if not row["lines"]:
            pdf.set_x(18)
            pdf.set_font("helvetica", "I", 8.5)
            pdf.set_text_color(*pdfkit.STEEL)
            pdf.cell(180, 5.5, "Clear to go: nothing on record stands in its way.", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        for line in row["lines"]:
            if pdf.get_y() > 265:
                pdf.add_page()
            y = pdf.get_y() + 1.4
            pdf.set_draw_color(*pdfkit.STEEL)
            pdf.set_fill_color(*pdfkit.INK)
            pdf.rect(18, y, 3, 3, style="DF" if line["tone"] == "act" else "D")
            pdf.set_xy(24, y - 1)
            pdf.set_font("helvetica", "B" if line["tone"] == "act" else "", 8.8)
            pdf.set_text_color(*pdfkit.INK)
            who = f"  [{line['who']}]" if line.get("who") else ""
            pdf.multi_cell(176, 4.4, C(line["text"] + who), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(1.8)
    if found["loose"]:
        if pdf.get_y() > 240:
            pdf.add_page()
        pdf.ln(2)
        pdf.set_font("helvetica", "B", 9.5)
        pdf.set_text_color(*pdfkit.INK)
        pdf.set_x(14)
        pdf.cell(188, 6, "Also needing action", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.set_font("helvetica", "", 8.8)
        for line in found["loose"]:
            pdf.set_x(18)
            pdf.multi_cell(182, 4.4, C("-  " + line["text"]), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(3)
    pdf.set_font("helvetica", "I", 7.5)
    pdf.set_text_color(*pdfkit.STEEL)
    pdf.set_x(14)
    pdf.multi_cell(188, 3.6, C("Filled square: needs action now. Open square: coming up. Worked out from the job's "
                               "schedule, submittal log, RFI log, inspection list and blocking list as they stood "
                               "on the date above."))
    return bytes(pdf.output())


# ------------------------------------------------------------------ the page

CSS = """<style>
.la { color:var(--text-color); }
.la-task { border:1px solid rgba(128,128,128,.28); border-radius:8px; margin:0 0 9px; overflow:hidden; }
.la-head { display:flex; flex-wrap:wrap; align-items:baseline; gap:4px 14px; padding:7px 12px; background:rgba(128,128,128,.10); }
.la-head b { font-size:14.5px; } .la-head b i { font-style:normal; opacity:.55; margin-right:7px; }
.la-head span { font-size:12.5px; opacity:.78; }
.la-head em { font-style:normal; font-size:11.5px; border-radius:10px; padding:1px 9px; margin-left:auto; white-space:nowrap; }
.la-head em.clear { background:rgba(46,139,111,.2); color:#3DA886; }
.la-head em.watch { background:rgba(201,138,27,.18); color:#C98A1B; }
.la-head em.act { background:rgba(208,2,27,.16); color:#E0495B; }
.la-task ul { list-style:none; margin:0; padding:5px 12px 7px; }
.la-task li { font-size:13px; padding:3px 0 3px 18px; position:relative; line-height:1.4; }
.la-task li:before { content:""; position:absolute; left:2px; top:9px; width:8px; height:8px; border-radius:50%; background:var(--text-color); }
.la-task li.act:before { background:#D0021B; }
.la-task li small { opacity:.6; font-size:11.5px; margin-left:6px; white-space:nowrap; }
.la-task p { margin:0; padding:6px 12px 8px; font-size:12.5px; opacity:.62; }
</style>"""


def _html(found):
    e = html.escape
    out = [CSS, '<div class="la">']
    for row in found["rows"]:
        t = row["task"]
        n = len(row["lines"])
        chip = {"clear": "Clear to go", "watch": f"{n} to watch", "act": f"{n} in the way"}[row["tone"]]
        state = " · under way" if t["state"] == "started" else ""
        out.append(f'<div class="la-task"><div class="la-head"><b><i>{t["wbs"]}</i>{e(t["task"])}</b>'
                   f'<span>{_md(t["start"])} to {_md(t["end"])}{state}'
                   f'{" · " + e(t["trade"]) if t.get("trade") else ""}</span>'
                   f'<em class="{row["tone"]}">{chip}</em></div>')
        if row["lines"]:
            out.append("<ul>" + "".join(
                f'<li class="{l["tone"]}">{e(l["text"])}{" — " + e(l["who"]) if l.get("who") else ""}'
                f'<small>{e(l["why"])}{" · " + l["tab"] if l["tab"] else ""}</small></li>'
                for l in row["lines"]) + "</ul>")
        else:
            out.append("<p>Nothing on record stands in its way.</p>")
        out.append("</div>")
    out.append("</div>")
    return "".join(out)


def render(proj):
    pid = proj["id"]
    today = date.today()
    for level, text in st.session_state.pop("_la_msgs", []):
        getattr(st, level, st.info)(text)
    c1, c2 = st.columns([1.3, 4], vertical_alignment="center")
    weeks = c1.radio("Weeks ahead", [2, 3, 4], index=1, horizontal=True, key="la_weeks",
                     format_func=lambda w: f"{w} weeks")
    found = build(proj, today, weeks)
    if not found:
        st.info("The look-ahead reads the schedule, and there isn't one yet. Bring yours in, or have one "
                "drafted, under **Schedule**.")
        return
    c2.caption(f"{_md(today)} to {_md(found['end'])}: **{len(found['rows'])}** activities coming up. "
               f"**{found['clear']}** clear to go, **{found['watch']}** to watch, "
               f"**{found['act']}** with something in the way now. Worked out from the schedule, submittals, "
               f"RFIs, inspections, blocking and the progress marked on the drawings. No AI.")
    if not found["rows"]:
        st.caption("Nothing on the schedule starts in this window.")
    st.markdown(_html(found), unsafe_allow_html=True)
    if found["loose"]:
        st.markdown("**Also needing action** (not tied to an activity coming up)\n\n"
                    + "\n".join(f"- {l['text']}  ·  *{l['tab']}*" for l in found["loose"][:20]))

    c1, c2, c3 = st.columns([1.5, 1.5, 3], vertical_alignment="bottom")
    key = (pid, weeks, as_text(proj, found), projects.company(proj))
    made = st.session_state.get("_la_pdf")
    if not made or made["key"] != key:
        try:
            made = {"key": key, "pdf": build_pdf(proj, found, projects.company(proj))}
        except Exception as e:
            made = {"key": key, "pdf": None, "err": f"{type(e).__name__}: {e}"}
        st.session_state._la_pdf = made
    if made.get("pdf"):
        c1.download_button("Download look-ahead (PDF)", made["pdf"], mime="application/pdf", key="la_pdf",
                           file_name=f"Lookahead_{proj.get('number') or proj.get('name', 'project')}_{today:%Y-%m-%d}.pdf",
                           type="primary", **compat.stretch())
    else:
        c1.caption(f"PDF couldn't be built ({made.get('err', '')[:80]}).")
    with st.expander("As text, to paste into a message"):
        st.code(as_text(proj, found), language=None)

    # ---- order-by dates from the schedule
    lacking = needs_dates(proj, found)
    if lacking:
        with st.expander(f"Set “needed on site” from the schedule ({len(lacking)} submittal "
                         f"item{'s' if len(lacking) != 1 else ''} with no date)"):
            st.caption("These items name an activity coming up but have no date they are needed by, so the "
                       "submittal log can't work out when to order them. The activity's start date can stand in.")
            for i, t in lacking:
                st.markdown(f"- **{i.get('item', '')}** → needed {_md(t['start'])} (start of {t['wbs']} {t['task']})")
            if st.button("Use these dates", key="la_need", type="primary"):
                status = "cloud"
                for i, t in lacking:
                    i["need"] = t["start"].isoformat()
                    got = submittals._save(pid, i)
                    status = got if got != "cloud" else status
                warn = projects.save_note(status)
                st.session_state.setdefault("_la_msgs", []).append(
                    ("warning", warn) if warn else ("success", f"**{len(lacking)} “needed on site” "
                     f"date{'s' if len(lacking) != 1 else ''} set.** The Submittals tab now shows when to order."))
                st.session_state["_subm_ver"] = st.session_state.get("_subm_ver", 0) + 1
                st.rerun()

    # ---- corrections
    held = _holds(pid)
    auto = [(row["task"], l) for row in found["rows"] for l in row["lines"] if not l["key"].startswith("hold:")
            and l["key"] not in ("late-start", "late-finish")]
    added = [h for h in held if h.get("state") == "added"]
    dismissed = [h for h in held if h.get("state") == "dismissed"]
    with st.expander("Correct this list" + (f" ({len(added)} added, {len(dismissed)} taken off)"
                                            if added or dismissed else "")):
        st.caption("The list is worked out from the records each time. Take off a line that isn't really in "
                   "the way and it stays off; add a hold the records don't know about.")
        a, b = st.columns(2)
        with a:
            st.markdown("**Take a line off**")
            if auto:
                k = st.selectbox("Line", range(len(auto)), key="la_off_pick", label_visibility="collapsed",
                                 format_func=lambda k: f"{auto[k][0]['wbs']} {auto[k][0]['task'][:28]}: {auto[k][1]['text'][:70]}")
                if st.button("Not in the way", key="la_off"):
                    t, line = auto[k]
                    _put(pid, {"state": "dismissed", "key": f"{t['id']}|{line['key']}", "task_id": t["id"],
                               "task": t["task"], "text": line["text"][:200]})
                    st.rerun()
            else:
                st.caption("Nothing worked out to take off.")
        with b:
            st.markdown("**Add a hold**")
            tasks = [row["task"] for row in found["rows"]]
            if tasks:
                with st.form("la_add", clear_on_submit=True, border=False):
                    k = st.selectbox("Activity", range(len(tasks)), label_visibility="collapsed",
                                     format_func=lambda k: f"{tasks[k]['wbs']} {tasks[k]['task'][:60]}")
                    text = st.text_input("What is in the way", placeholder="Owner hasn't picked the tile")
                    who = st.text_input("Who it is waiting on", placeholder="Owner")
                    if st.form_submit_button("Add") and text.strip():
                        _put(pid, {"state": "added", "task_id": tasks[k]["id"], "task": tasks[k]["task"],
                                   "text": " ".join(text.split())[:200], "who": " ".join(who.split())[:60]})
                        st.rerun()
        if added or dismissed:
            st.markdown("**Your corrections**")
            k = st.selectbox("Correction", range(len(added + dismissed)), key="la_undo_pick",
                             label_visibility="collapsed",
                             format_func=lambda k: (("Added: " if (added + dismissed)[k]["state"] == "added" else "Taken off: ")
                                                    + f"{str((added + dismissed)[k].get('task', ''))[:28]}: "
                                                    + str((added + dismissed)[k].get("text", ""))[:70]))
            if st.button("Undo this correction", key="la_undo"):
                _drop(pid, (added + dismissed)[k]["n"])
                st.rerun()
