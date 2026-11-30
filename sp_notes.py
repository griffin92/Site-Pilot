"""Job notes, and what the superintendent has taught the audits.

Two small stores that belong together because both are the user's own
knowledge of the job, written down so it isn't lost:

NOTES are the things that must not be forgotten -- "change the basement door
to a 2'-6\" before the American Door order ships". Most of them have a moment
after which they are too late, so a note can carry a due date, is ticked off
rather than deleted, and the open ones are listed soonest-due first.

LESSONS are corrections. When an audit raises something that isn't a problem
("the water heater isn't on the walk-in cooler, it's in the basement on the
slab"), the finding is dismissed WITH the reason, and that reason is handed
to every later audit as a fact about the job. Nothing is retrained: the model
is told, each time, what the superintendent already knows. A dismissed
finding is kept, with its reason, and can be restored -- a wrong dismissal
would otherwise hide a real clash for good.
"""
import re
import time
from datetime import date, datetime

import streamlit as st

import sp_compat as compat
import sp_firebase as firebase
import sp_projects as projects
from sp_config import COL_NOTES, COL_LESSONS

MAX_LESSONS_IN_PROMPT = 40


def key(text):
    """Loose identity for a finding or a note's origin: the same words in a
    different case or with different punctuation are the same thing."""
    return re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).strip()[:160]


def _status(ok):
    return "cloud" if ok else ("lost" if firebase.is_live() else "session")


def _say(level, text):
    st.session_state.setdefault("_notes_msgs", []).append((level, text))


def _show_msgs():
    for level, text in st.session_state.pop("_notes_msgs", []):
        getattr(st, level, st.info)(text)


# ------------------------------------------------------------------- notes

def _notes(pid):
    """All notes for the project, fetched once per session."""
    store = st.session_state.setdefault("_notes", {})
    if pid not in store:
        store[pid] = firebase.doc_list(COL_NOTES, where=("project_id", "==", pid), limit=2000) \
            if firebase.is_live() else []
    return store[pid]


def _save_note(pid, note):
    note["updated"] = datetime.now().isoformat()
    return _status(firebase.doc_set(COL_NOTES, f"{pid}_{note['n']}", note))


def add(pid, text, due="", source="", sheet="", origin=""):
    """-> (note, save status). `origin` ties a note to the finding it came
    from, so the finding can show that it is already on the list."""
    notes = _notes(pid)
    note = {"project_id": pid, "n": max([int(x.get("n") or 0) for x in notes] + [0]) + 1,
            "text": str(text).strip()[:600], "due": due or "", "done": False, "done_at": "",
            "source": source, "sheet": str(sheet or "")[:120], "origin": key(origin),
            "created": datetime.now().isoformat()}
    notes.append(note)
    return note, _save_note(pid, note)


def has_origin(pid, origin):
    k = key(origin)
    return bool(k) and any(n.get("origin") == k for n in _notes(pid))


def _due_date(note):
    try:
        return date.fromisoformat(str(note.get("due") or "")[:10])
    except ValueError:
        return None


def open_notes(pid):
    """Open notes, soonest due first; undated ones after, oldest first."""
    rows = [n for n in _notes(pid) if not n.get("done")]
    return sorted(rows, key=lambda n: (_due_date(n) is None, _due_date(n) or date.max,
                                       str(n.get("created", ""))))


def _due_text(note, today=None):
    d = _due_date(note)
    if not d:
        return "", ""
    days = (d - (today or date.today())).days
    when = f"{d:%a %b} {d.day}"
    if days < 0:
        return f"OVERDUE {-days} day{'s' if days != -1 else ''} · was due {when}", "over"
    if days == 0:
        return f"DUE TODAY · {when}", "soon"
    if days <= 3:
        return f"Due in {days} day{'s' if days != 1 else ''} · {when}", "soon"
    return f"Due {when}", ""


def _edit(pid, note):
    with st.popover("Edit", **compat.stretch()):
        with st.form(f"note_edit_{note['n']}", border=False):
            text = st.text_area("Note", value=note.get("text", ""), height=110)
            due = st.date_input("Due", value=_due_date(note), format="MM/DD/YYYY",
                                help="Leave empty for a note with no deadline.")
            c1, c2 = st.columns(2)
            save = c1.form_submit_button("Save", type="primary", **compat.stretch())
            drop = c2.form_submit_button("Delete note", **compat.stretch())
        if save and text.strip():
            note.update(text=text.strip()[:600], due=due.isoformat() if due else "")
            warn = projects.save_note(_save_note(pid, note))
            if warn:
                _say("warning", warn)
            st.rerun()
        if drop:
            _notes(pid).remove(note)
            if firebase.is_live() and not firebase.doc_delete(COL_NOTES, f"{pid}_{note['n']}"):
                _say("warning", "That note could not be removed from the cloud and will "
                                "come back next session.")
            st.rerun()


def _tick(pid, n):
    """Checkbox callback: the tick IS the save."""
    for note in _notes(pid):
        if note.get("n") == n:
            note["done"] = bool(st.session_state.get(f"note_done_{n}"))
            note["done_at"] = datetime.now().isoformat() if note["done"] else ""
            warn = projects.save_note(_save_note(pid, note))
            if warn:
                _say("warning", warn)


def render(proj):
    pid = proj["id"]
    _show_msgs()

    with st.form("note_new", clear_on_submit=True, border=True):
        c1, c2, c3 = st.columns([5, 1.6, 1.2], vertical_alignment="bottom")
        text = c1.text_input("New note", placeholder="Change basement door to 2'-6\" before "
                                                     "the American Door order ships")
        due = c2.date_input("Due (optional)", value=None, format="MM/DD/YYYY")
        go = c3.form_submit_button("Add note", type="primary", **compat.stretch())
    if go:
        if text.strip():
            _, status = add(pid, text, due=due.isoformat() if due else "")
            warn = projects.save_note(status)
            if warn:
                _say("warning", warn)
            st.rerun()
        else:
            st.warning("Type the note first.")

    rows = open_notes(pid)
    done = sorted([n for n in _notes(pid) if n.get("done")],
                  key=lambda n: str(n.get("done_at", "")), reverse=True)
    over = sum(1 for n in rows if _due_text(n)[1] == "over")
    st.caption(f"{len(rows)} open" + (f" · {over} overdue" if over else "")
               + f" · {len(done)} done")
    if not rows and not done:
        st.info("Nothing here yet. Notes are for the things that only live in your head — "
                "a change to make before an order ships, something the owner said on a "
                "walk, a detail to check before a wall closes. Findings from the clash "
                "audit and the watch list can be sent here with one click.")

    for note in rows:
        c1, c2, c3 = st.columns([0.45, 8, 1.1], vertical_alignment="top")
        c1.checkbox("Done", key=f"note_done_{note['n']}", value=False,
                    label_visibility="collapsed", on_change=_tick, args=(pid, note["n"]))
        with c2:
            st.markdown(note.get("text", ""))
            when, tone = _due_text(note)
            origin = " · ".join(x for x in (note.get("source"), note.get("sheet")) if x)
            bits = []
            if when:
                bits.append(f":red[**{when}**]" if tone == "over"
                            else f":orange[**{when}**]" if tone == "soon" else when)
            if origin:
                bits.append(f"from {origin}")
            if bits:
                st.caption(" · ".join(bits))
        with c3:
            _edit(pid, note)

    if done and st.toggle(f"Show {len(done)} done", key="notes_show_done"):
        for note in done:
            c1, c2 = st.columns([0.45, 9.1], vertical_alignment="top")
            c1.checkbox("Done", key=f"note_done_{note['n']}", value=True,
                        label_visibility="collapsed", on_change=_tick, args=(pid, note["n"]))
            stamp = str(note.get("done_at", ""))[:10]
            c2.markdown(f"~~{note.get('text', '')}~~")
            c2.caption(f"Done {stamp}" if stamp else "Done")


# ----------------------------------------------------------------- lessons

def _lessons(pid):
    """This project's dismissed findings, plus any marked for every project."""
    store = st.session_state.setdefault("_lessons", {})
    if pid not in store:
        rows = []
        if firebase.is_live():
            rows = firebase.doc_list(COL_LESSONS, where=("project_id", "==", pid), limit=1000)
            have = {r.get("_id") or r.get("id") for r in rows}
            for r in firebase.doc_list(COL_LESSONS, where=("everywhere", "==", True), limit=500):
                if (r.get("_id") or r.get("id")) not in have:
                    rows.append(r)
        store[pid] = rows
    return store[pid]


def lessons(pid):
    """Everything the audits are being told for this project, newest first."""
    return sorted(_lessons(pid), key=lambda l: str(l.get("created", "")), reverse=True)


def dismiss(pid, kind, finding, reason="", everywhere=False):
    """Take a finding off the list and remember why. -> save status."""
    text = str(finding.get("issue") or finding.get("item") or "").strip()
    rec = {"id": f"{pid}_{int(time.time() * 1000)}", "project_id": pid, "kind": kind,
           "issue": text[:700], "key": key(text),
           "sheets": str(finding.get("sheets") or finding.get("sheet") or "")[:160],
           "category": str(finding.get("category", ""))[:60],
           "reason": str(reason or "").strip()[:600], "everywhere": bool(everywhere),
           "created": datetime.now().isoformat()}
    _lessons(pid).append(rec)
    return _status(firebase.doc_set(COL_LESSONS, rec["id"], rec))


def restore(pid, lesson):
    """Bring a dismissed finding back, and stop telling the audits its reason."""
    rows = _lessons(pid)
    if lesson in rows:
        rows.remove(lesson)
    doc_id = lesson.get("id") or lesson.get("_id")
    if firebase.is_live() and doc_id:
        return firebase.doc_delete(COL_LESSONS, doc_id)
    return True


def split(pid, kind, findings, field):
    """-> (still listed, [(finding, lesson)] dismissed). Matching is on the
    finding's own words, so a dismissal survives a reload but a re-worded
    finding from a new audit is the model's job to hold back (see guidance)."""
    by_key = {l.get("key"): l for l in _lessons(pid) if l.get("kind") == kind}
    kept, gone = [], []
    for f in findings:
        lesson = by_key.get(key(f.get(field, "")))
        if lesson:
            gone.append((f, lesson))
        else:
            kept.append(f)
    return kept, gone


def guidance(pid):
    """(text for an audit prompt, how many corrections it carries).

    Corrections with a reason are stated as facts. A dismissal with no reason
    can only be passed along as 'don't raise this again', which is weaker --
    the model knows what to drop but not what was wrong with its thinking.
    """
    rows = sorted(_lessons(pid), key=lambda l: str(l.get("created", "")), reverse=True)
    rows = rows[:MAX_LESSONS_IN_PROMPT]
    if not rows:
        return "", 0
    lines = []
    for l in rows:
        issue = " ".join(str(l.get("issue", "")).split())[:220]
        if l.get("reason"):
            lines.append(f"- FACT: {l['reason']}  (He said this when dismissing: \"{issue}\")")
        else:
            lines.append(f"- ALREADY REVIEWED AND DISMISSED, do not raise again: \"{issue}\"")
    text = ("\n\nFIELD KNOWLEDGE FROM THE SUPERINTENDENT RUNNING THIS JOB. Each line below is "
            "a correction he made after reading an earlier audit of these drawings. Treat "
            "every FACT as true, even where a drawing appears to say otherwise. Do not report "
            "anything that depends on a FACT being false, and do not repeat anything he has "
            "already dismissed, in the same words or different ones. Everything else is "
            "still to be reported as normal.\n" + "\n".join(lines))
    return text, len(rows)
