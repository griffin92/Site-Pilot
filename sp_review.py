"""Drawing review, before the job starts: where you are in the set, what you
asked, what the drawings say, and where they disagree.

WHY. A superintendent handed a set of drawings reads it over several
sittings, and the cost of that reading is that nothing is kept: which sheets
were read, what the ceiling height was and where it said so, the six things
to ask the architect. This page keeps them.

FIVE VIEWS
  Sheets     every sheet with a status, so "how far through am I" has an answer.
  Questions  asked while reading, each tied to its sheet (and a spot on it,
             when it was pinned from the Plan Room). The list is the agenda
             for the first meeting; any one can be started as an RFI.
  Facts      what the set says about the things that get looked up again and
             again, each with the sheet it came from.
  Schedules  the door, window, finish and fixture schedules as tables.
  Conflicts  sheets pointed at that are not in the set, and where sheets
             disagree with each other.

WHO DECIDES WHAT. The AI reads sheets and writes down what it sees; it is
never the one that says a thing is so. A fact arrives unconfirmed and stays
that way until the superintendent ticks it. Python checks what can be
checked: that the sheet named exists, and that the figures in a fact are
in that sheet's own text. A conflict is a lead to look at, and says so.
"""
import csv
import io
import re
import time
from datetime import datetime

import streamlit as st

import sp_ai as ai
import sp_analysis as analysis
import sp_compat as compat
import sp_firebase as firebase
import sp_notes as notes
import sp_plan as plans
import sp_ui as ui
import sp_viewer as viewer
from sp_config import COL_PRECON, COL_QUESTIONS

STATUSES = ["Not started", "In review", "Reviewed"]
ASK = ["Architect", "Structural engineer", "Civil engineer", "Project manager", "Owner", "Subcontractor",
       "Myself (look it up)"]
TOPICS = ["Foundation", "Structure", "Walls and floors", "Roof", "Heights and levels", "Doors and windows",
          "Finishes", "Plumbing", "Mechanical", "Electrical", "Site and utilities", "Existing house",
          "Codes and loads", "Inspections and testing", "Products named", "By owner or by others", "Other"]
VIEWS = ["Sheets", "Questions", "Facts", "Schedules", "Conflicts"]


def short(label):
    """The sheet number off a sheet's name: 'A-101 - FLOOR PLAN' -> 'A-101'."""
    return str(label or "").split(" - ")[0].strip()


# ------------------------------------------------------------------- store

def record(pid):
    """The job's preconstruction record (one document), fetched once a session."""
    store = st.session_state.setdefault("_precon", {})
    if pid not in store:
        got = (firebase.doc_get(COL_PRECON, pid) if firebase.is_live() else None) or {}
        store[pid] = {"project_id": pid, **got}
    return store[pid]


def save(pid, **fields):
    """Put whole fields back. Lists are written whole, so a shorter list is shorter."""
    rec = record(pid)
    rec.update(fields)
    rec["updated"] = datetime.now().isoformat()
    if not firebase.is_live():
        return "session"
    exists = firebase.doc_get(COL_PRECON, pid) is not None
    ok = (firebase.doc_update(COL_PRECON, pid, {**fields, "updated": rec["updated"]}) if exists
          else firebase.doc_set(COL_PRECON, pid, rec))
    return "cloud" if ok else "lost"


def _say(level, text):
    st.session_state.setdefault("_rev_msgs", []).append((level, text))


def questions(pid):
    store = st.session_state.setdefault("_questions", {})
    if pid not in store:
        store[pid] = (firebase.doc_list(COL_QUESTIONS, where=("project_id", "==", pid), limit=2000)
                      if firebase.is_live() else [])
    return store[pid]


def _write_q(pid, q):
    q["updated"] = datetime.now().isoformat()
    ok = firebase.doc_set(COL_QUESTIONS, f"{pid}_{q['n']}", q)
    return "cloud" if ok else ("lost" if firebase.is_live() else "session")


def add_question(pid, text, sheet="", page=None, x=None, y=None, sig="", who=ASK[0], source=""):
    text = " ".join(str(text or "").split())[:600]
    if not text:
        return None
    items = questions(pid)
    q = {"project_id": pid, "n": max([int(i.get("n") or 0) for i in items] + [0]) + 1, "text": text,
         "sheet": str(sheet or "")[:80], "page": int(page) if page else None, "x": x, "y": y, "sig": sig,
         "who": who if who in ASK else ASK[0], "status": "Open", "answer": "", "source": str(source)[:40],
         "created": datetime.now().isoformat()}
    items.append(q)
    _write_q(pid, q)
    return q


def open_questions(pid):
    return [q for q in questions(pid) if q.get("status") == "Open"]


def pins_for(pid, sig, page):
    """Question pins for one sheet of the current set, drawn by the viewer beside the punch pins."""
    out = []
    for q in questions(pid):
        if q.get("page") == int(page) and q.get("x") is not None and (not q.get("sig") or not sig or q["sig"] == sig):
            out.append({"id": f"Q{q['n']}", "n": f"Q{q['n']}", "x": q["x"], "y": q["y"],
                        "status": "Ready for review" if q.get("status") == "Open" else "Closed",
                        "tag": f"Q{q['n']} · " + ("open" if q.get("status") == "Open" else "answered") + " — ",
                        "text": q.get("text", "")})
    return out


# ------------------------------------------------------------------ sheets

def sheet_status(pid, label):
    return (record(pid).get("review") or {}).get(short(label), {}).get("status", STATUSES[0])


def set_sheet(pid, label, status=None, note=None):
    review = dict(record(pid).get("review") or {})
    row = dict(review.get(short(label)) or {})
    if status in STATUSES:
        row["status"] = status
    if note is not None:
        row["note"] = " ".join(str(note).split())[:300]
    row["at"] = datetime.now().isoformat()
    review[short(label)] = row
    return save(pid, review=review)


def progress(pid, drawing_index):
    """(reviewed, in review, sheets)."""
    review = record(pid).get("review") or {}
    names = [short(v) for v in drawing_index.values()]
    got = [review.get(n, {}).get("status") for n in names]
    return got.count("Reviewed"), got.count("In review"), len(names)


def sheet_bar(proj, page, label):
    """Under the drawing in the Plan Room: this sheet's review status, and a question about it."""
    pid = proj["id"]
    now = sheet_status(pid, label)
    asked = [q for q in open_questions(pid) if short(q.get("sheet")) == short(label)]
    c1, c2, c3 = st.columns([1.3, 3.2, 1], vertical_alignment="bottom")
    pick = c1.selectbox("Review of this sheet", STATUSES, index=STATUSES.index(now), key=f"rev_bar_{page}",
                        help="Where you are with this sheet. The Review page shows the whole set.")
    if pick != now:
        set_sheet(pid, label, status=pick)
        st.rerun()
    ver = st.session_state.get("_rev_q_ver", 0)
    text = c2.text_input("A question about this sheet", key=f"rev_q_{page}_{ver}", max_chars=600,
                         placeholder="e.g. Footing step at grid 3 is not dimensioned",
                         help="Kept on the Review page with the sheet it came from. To pin one to a spot, "
                              "use the pin tool in the toolbar and choose Question."
                              + (f" {len(asked)} open on this sheet." if asked else ""))
    if c3.button("Add question", key=f"rev_q_go_{page}", disabled=not text.strip(), **compat.stretch()):
        add_question(pid, text, sheet=label, page=page, sig=proj.get("pdf_sig", ""))
        st.session_state["_rev_q_ver"] = ver + 1
        st.toast(f"Question kept for {short(label)}.")
        st.rerun()


def _sheets(proj, drawing_index):
    pid = proj["id"]
    done, going, total = progress(pid, drawing_index)
    st.progress(done / total if total else 0.0,
                text=f"{done} of {total} sheets reviewed" + (f", {going} in review" if going else ""))
    review = record(pid).get("review") or {}
    asked = {}
    for q in open_questions(pid):
        asked[short(q.get("sheet"))] = asked.get(short(q.get("sheet")), 0) + 1
    rows = [{"Sheet": v, "Status": review.get(short(v), {}).get("status", STATUSES[0]),
             "Note": review.get(short(v), {}).get("note", ""), "Open questions": asked.get(short(v), 0)}
            for _, v in sorted(drawing_index.items(), key=lambda kv: int(kv[0]))]
    edited = st.data_editor(rows, hide_index=True, **compat.stretch(), key="rev_sheets",
                            height=min(640, 42 + 35 * len(rows)), disabled=["Sheet", "Open questions"],
                            column_config={"Status": st.column_config.SelectboxColumn(options=STATUSES, required=True),
                                           "Note": st.column_config.TextColumn(max_chars=300, width="large")})
    changed = {short(r["Sheet"]): r for r, old in zip(edited, rows)
               if r["Status"] != old["Status"] or (r["Note"] or "") != (old["Note"] or "")}
    c1, c2 = st.columns([1, 3])
    if c1.button("Save the review", key="rev_sheets_save", type="primary", disabled=not changed, **compat.stretch()):
        new = dict(review)
        for name, r in changed.items():
            new[name] = {"status": r["Status"], "note": " ".join(str(r["Note"] or "").split())[:300],
                         "at": datetime.now().isoformat()}
        save(pid, review=new)
        _say("success", f"Saved {len(changed)} sheet{'s' if len(changed) != 1 else ''}.")
        st.rerun()
    c2.caption("Each sheet's status can also be set under the drawing in the Plan Room, as you read it.")


# --------------------------------------------------------------- questions

def agenda(proj, items):
    """The open questions as a page to take into a meeting: by who is asked, then by sheet."""
    lines = [f"OPEN QUESTIONS - {proj.get('name', '')}", f"As of {datetime.now():%B %d, %Y}", ""]
    for who in ASK:
        mine = sorted([q for q in items if q.get("who") == who], key=lambda q: (q.get("sheet") or "~", q["n"]))
        if not mine:
            continue
        lines += [who.upper(), "-" * len(who)]
        for q in mine:
            lines.append(f"  Q{q['n']}  [{short(q.get('sheet')) or 'no sheet'}]  {q['text']}")
            lines.append("        Answer: ______________________________________________")
        lines.append("")
    return "\n".join(lines)


def question_form(proj, drawing_index, req):
    """In the pin dialog: a question pinned to the spot that was clicked."""
    pid = proj["id"]
    sheet = str(drawing_index.get(str(req.get("page")), "")) if req.get("page") else ""
    with st.form("q_pin_form", border=False):
        text = st.text_area("The question", max_chars=600, height=110,
                            placeholder="e.g. Beam pocket elevation here doesn't match 4/S.3A")
        who = st.selectbox("Who is it for", ASK)
        if st.form_submit_button("Keep the question", type="primary"):
            if not text.strip():
                st.warning("Write the question first.")
            else:
                q = add_question(pid, text, sheet=sheet, page=req.get("page"), x=req.get("x"), y=req.get("y"),
                                 sig=proj.get("pdf_sig", ""), who=who)
                st.session_state.punch_msg = [("success", f"Question Q{q['n']} pinned on {short(sheet)}. "
                                                          f"It is on the Review page.")]
                st.rerun()


def question_dialog(proj, drawing_index, qid):
    """A question opened from its pin on the drawing."""
    pid = proj["id"]
    q = next((i for i in questions(pid) if f"Q{i.get('n')}" == str(qid)), None)
    if q is None:
        st.warning("That question no longer exists.")
        return
    _question_body(proj, q, where="dlg")


def _question_body(proj, q, where):
    pid = proj["id"]
    st.markdown(f"**Q{q['n']}** · {short(q.get('sheet')) or 'no sheet'} · for {q.get('who', ASK[0]).lower()}"
                f" · asked {str(q.get('created', ''))[:10]}")
    st.write(q["text"])
    k = f"{where}_{q['n']}"
    answer = st.text_area("Answer", value=q.get("answer", ""), key=f"q_ans_{k}", max_chars=1200, height=80,
                          placeholder="What was said, and by whom")
    c1, c2, c3, c4 = st.columns(4)
    if c1.button("Answered" if q.get("status") == "Open" else "Save the answer", key=f"q_done_{k}",
                 type="primary", **compat.stretch()):
        q.update(answer=" ".join(answer.split()), status="Answered", answered=datetime.now().isoformat())
        _write_q(pid, q)
        _say("success", f"Q{q['n']} marked answered.")
        st.rerun()
    if q.get("status") != "Open" and c2.button("Reopen", key=f"q_open_{k}", **compat.stretch()):
        q["status"] = "Open"
        _write_q(pid, q)
        st.rerun()
    if c3.button("Start an RFI", key=f"q_rfi_{k}", **compat.stretch(),
                 help="Opens the RFI page with this question and its sheet filled in. Nothing is issued "
                      "until you say so."):
        st.session_state._rfi_seed = {"sheet": q.get("sheet") or "", "notes": q["text"]}
        q["rfi"] = True
        _write_q(pid, q)
        st.session_state._goto_tab = "RFIs"
        st.rerun()
    if q.get("status") == "Open" and q.get("page") and \
            c2.button("Show on drawing" if q.get("x") is not None else "Open the sheet", key=f"q_show_{k}",
                      **compat.stretch()):
        st.session_state.active_sheet = int(q["page"])
        if q.get("x") is not None:
            st.session_state._focus = {"page": int(q["page"]), "x": q["x"], "y": q["y"], "view": "",
                                       "id": int(time.time() * 1000), "missing": False}
        st.session_state._goto_tab = "Plan Room"
        st.rerun()
    with c4.popover("Delete", **compat.stretch()):
        if st.button(f"Delete Q{q['n']}", key=f"q_del_{k}"):
            questions(pid).remove(q)
            firebase.doc_delete(COL_QUESTIONS, f"{pid}_{q['n']}")
            _say("success", f"Q{q['n']} deleted.")
            st.rerun()


def _questions(proj, drawing_index):
    pid = proj["id"]
    items = questions(pid)
    still = [q for q in items if q.get("status") == "Open"]
    with ui.adder("Add a question", empty=not items):
        with st.form("q_add", clear_on_submit=True, border=False):
            text = st.text_area("The question", max_chars=600, height=90,
                                placeholder="e.g. Who carries the temporary shoring at the rear wall opening?")
            c1, c2 = st.columns(2)
            names = [""] + [v for _, v in sorted(drawing_index.items(), key=lambda kv: int(kv[0]))]
            sheet = c1.selectbox("Sheet (if it is about one)", names, format_func=lambda v: v or "No sheet")
            who = c2.selectbox("Who is it for", ASK)
            if st.form_submit_button("Add the question", type="primary"):
                if not text.strip():
                    _say("warning", "Write the question first.")
                else:
                    page = next((int(k) for k, v in drawing_index.items() if v == sheet), None) if sheet else None
                    q = add_question(pid, text, sheet=sheet, page=page, sig=proj.get("pdf_sig", ""), who=who)
                    _say("success", f"Q{q['n']} added.")
                st.rerun()
    if not items:
        st.info("No questions yet. Add one here, type one under the drawing in the Plan Room, or use the pin tool "
                "in the Plan Room toolbar and choose Question to pin it to the spot.")
        return
    c1, c2, c3 = st.columns([1.2, 1.4, 1.4], vertical_alignment="bottom")
    show = c1.radio("Show", ["Open", "Answered", "All"], horizontal=True, key="q_show", label_visibility="collapsed")
    who = c2.selectbox("For", ["Everyone"] + ASK, key="q_who", label_visibility="collapsed")
    c3.download_button(f"Meeting agenda ({len(still)} open)", agenda(proj, still).encode("utf-8"),
                       file_name="open-questions.txt", mime="text/plain", key="q_agenda", disabled=not still,
                       **compat.stretch(), help="The open questions by who they are for, with room to write the answer.")
    listed = [q for q in items if (show == "All" or (q.get("status") == "Open") == (show == "Open"))
              and (who == "Everyone" or q.get("who") == who)]
    listed.sort(key=lambda q: (q.get("status") != "Open", q.get("page") or 9999, q["n"]))
    st.caption(f"{len(still)} open, {len(items) - len(still)} answered.")
    for q in listed:
        mark = "" if q.get("status") == "Open" else "✓ "
        with st.expander(f"{mark}Q{q['n']} · {short(q.get('sheet')) or 'no sheet'} · {q['text'][:90]}"):
            _question_body(proj, q, where="list")


# ------------------------------------------------------------------- facts

FACT_SYSTEM = ("You read construction drawings for a superintendent who will build from them. You write down "
               "only what is printed on the sheets in front of you. You never estimate, infer or fill in.")
FACT_ASK = """From the attached sheets, write down the facts a superintendent looks up again and again while building.
Return ONLY a JSON array. Each element has exactly:
- "topic": one of: """ + "; ".join(TOPICS) + """
- "fact": one specific sentence, with the figure, size, product or requirement exactly as printed
- "sheet": the sheet number it is printed on, as given in the sheet labels
- "where": where on that sheet (a note number, a detail number, a schedule name), or ""
Record, where printed: footing and foundation wall sizes and concrete strength; bearing capacity assumed; framing
members, spacing and lumber grades; beam and post sizes; floor, wall and roof assemblies layer by layer; sheathing
and nailing; insulation values; ceiling heights and floor elevations; window and door rough openings and counts;
finishes named by room; plumbing, mechanical and electrical service sizes and equipment; utility sizes and where they
connect; what is existing to remain and what is removed; design loads, wind speed, snow load, frost depth, code
edition; special inspections and tests required; products named by manufacturer; anything marked by owner, by
others, or not in contract.
Do not record general boilerplate, drafting notes, or anything you cannot read clearly. 8 to 25 facts a sheet is typical."""
_NUM = re.compile(r"\d+(?:[./-]\d+)*")


def sheet_text(file_bytes, page):
    """A sheet's words as one string. (ai.page_text gives the words one by one,
    each with where it sits; the checks here only need what they say.)"""
    try:
        return " ".join(str(w[0]) for w in ai.page_text(file_bytes, int(page)) or [])
    except Exception:
        return ""


def figures_found(fact, sheet_text):
    """Are the figures in a fact in the sheet's own text? True, False, or None
    when there are no figures to check or no text to check them in."""
    nums = [n for n in _NUM.findall(str(fact)) if len(n.replace(".", "").replace("/", "").replace("-", "")) >= 1]
    if not isinstance(sheet_text, str):                 # words, not a string: say what they say
        sheet_text = " ".join(str(w[0] if isinstance(w, (list, tuple)) else w) for w in sheet_text or [])
    if not nums or not sheet_text or len(sheet_text) < 200:
        return None
    flat = re.sub(r"\s+", " ", sheet_text)
    return all(re.search(rf"(?<![\d.]){re.escape(n)}(?![\d])", flat) for n in nums)


def clean_facts(records, drawing_index, text_of):
    """What comes back from the reading, made safe to keep: the sheet must be
    one in the set, the topic one of ours, and each fact is checked against
    its sheet's text. Returns (facts, how many were thrown out)."""
    by_short = {short(v).upper(): (int(k), v) for k, v in drawing_index.items()}
    out, seen, dropped = [], set(), 0
    for r in records or []:
        if not isinstance(r, dict):
            dropped += 1
            continue
        fact = " ".join(str(r.get("fact") or "").split())[:400]
        hit = by_short.get(short(str(r.get("sheet") or "")).upper())
        if len(fact) < 8 or not hit:
            dropped += 1
            continue
        key = re.sub(r"[^a-z0-9]", "", fact.lower())
        if key in seen:
            continue
        seen.add(key)
        page, label = hit
        topic = next((t for t in TOPICS if t.lower() == str(r.get("topic") or "").strip().lower()), "Other")
        try:                                            # a check that cannot be made is not a reason to lose the fact
            found = figures_found(fact, text_of(page))
        except Exception:
            found = None
        out.append({"topic": topic, "fact": fact, "sheet": label, "page": page,
                    "where": " ".join(str(r.get("where") or "").split())[:80],
                    "check": "figures on sheet" if found else ("check the sheet" if found is False else ""),
                    "ok": False, "by": "AI"})
    return out, dropped


def merge_facts(old, new):
    """Add newly read facts to the kept ones without disturbing what was confirmed or typed by hand."""
    key = lambda f: re.sub(r"[^a-z0-9]", "", str(f.get("fact", "")).lower())
    have = {key(f) for f in old}
    added = [f for f in new if key(f) not in have]
    return list(old) + added, len(added)


def _facts(proj, drawing_index, file_bytes):
    pid = proj["id"]
    facts = list(record(pid).get("facts") or [])
    label_fn = lambda p: drawing_index.get(str(p), f"Page {p}")
    pages = sorted(int(k) for k in drawing_index)
    if plans.has_ai() and file_bytes:
        unread = [p for p in pages if short(label_fn(p)) not in set(record(pid).get("facts_read") or [])]
        c1, c2 = st.columns([1.3, 3], vertical_alignment="center")
        which = unread or pages
        if c1.button(f"Read {len(which)} sheet{'s' if len(which) != 1 else ''} for facts", key="facts_go",
                     type="primary" if not facts else "secondary", **compat.stretch()):
            records, report = ai.scan(file_bytes, which, FACT_SYSTEM, FACT_ASK, label_fn=label_fn,
                                      progress_label="Reading sheets for facts")
            for w in ai.report_messages(report):
                _say("warning", w)
            if report["ok"] == 0:
                _say("error", "**The sheets could not be read.** The facts below are unchanged.")
            else:
                new, dropped = clean_facts(records, drawing_index, lambda p: sheet_text(file_bytes, p))
                facts, added = merge_facts(facts, new)
                save(pid, facts=facts, facts_read=sorted(set(record(pid).get("facts_read") or [])
                                                         | {short(label_fn(p)) for p in which}))
                _say("success", f"{added} fact{'s' if added != 1 else ''} added, each waiting for you to confirm it."
                     + (f" {dropped} thrown out for naming no sheet in this set." if dropped else ""))
            st.rerun()
        c2.caption("The AI reads each sheet and writes down what is printed. Nothing it finds counts until you tick "
                   "it. " + (f"{len(unread)} sheets not read yet." if unread and facts else ""))
    elif not facts:
        st.info("Type the facts you want kept, one to a line in the table below, with the sheet each is on."
                + ("" if plans.has_ai() else " (Reading them off the sheets is part of the AI tools.)"))
    with ui.adder("Add a fact by hand", empty=False):
        with st.form("fact_add", clear_on_submit=True, border=False):
            c1, c2 = st.columns([1, 1])
            topic = c1.selectbox("Topic", TOPICS)
            names = [""] + [label_fn(p) for p in pages]
            sheet = c2.selectbox("Sheet", names, format_func=lambda v: v or "No sheet")
            fact = st.text_input("The fact", max_chars=400, placeholder="e.g. Footings 24 in. wide x 12 in. deep, 3000 psi")
            if st.form_submit_button("Add the fact"):
                if fact.strip():
                    page = next((int(k) for k, v in drawing_index.items() if v == sheet), None) if sheet else None
                    facts.append({"topic": topic, "fact": " ".join(fact.split()), "sheet": sheet, "page": page,
                                  "where": "", "check": "", "ok": True, "by": "you"})
                    save(pid, facts=facts)
                    _say("success", "Fact added.")
                st.rerun()
    if not facts:
        return
    c1, c2, c3 = st.columns([1.4, 1.4, 1.2], vertical_alignment="bottom")
    topic = c1.selectbox("Topic", ["All topics"] + [t for t in TOPICS if any(f["topic"] == t for f in facts)],
                         key="facts_topic", label_visibility="collapsed")
    find = c2.text_input("Find", key="facts_find", placeholder="Find a word", label_visibility="collapsed")
    only = c3.checkbox("Unconfirmed only", key="facts_only")
    idx = [i for i, f in enumerate(facts) if (topic == "All topics" or f["topic"] == topic)
           and (not find.strip() or find.strip().lower() in (f["fact"] + " " + f.get("sheet", "")).lower())
           and (not only or not f.get("ok"))]
    conf = sum(1 for f in facts if f.get("ok"))
    st.caption(f"{len(facts)} facts, {conf} confirmed. \"Check the sheet\" means a figure in the fact was not found "
               f"in that sheet's own text; on a sheet read from a picture that is common and not proof of an error.")
    rows = [{"Confirmed": bool(facts[i].get("ok")), "Topic": facts[i]["topic"], "Fact": facts[i]["fact"],
             "Sheet": short(facts[i].get("sheet")), "Where": facts[i].get("where", ""),
             "Checked": facts[i].get("check", ""), "Remove": False} for i in idx]
    edited = st.data_editor(rows, hide_index=True, **compat.stretch(), key=f"facts_tbl_{topic}_{only}_{len(facts)}",
                            height=min(720, 42 + 35 * len(rows)), disabled=["Sheet", "Checked"],
                            column_config={"Confirmed": st.column_config.CheckboxColumn(width="small"),
                                           "Topic": st.column_config.SelectboxColumn(options=TOPICS, required=True),
                                           "Fact": st.column_config.TextColumn(width="large", max_chars=400),
                                           "Remove": st.column_config.CheckboxColumn(width="small")})
    dirty = [k for k, (r, o) in enumerate(zip(edited, rows)) if r != o]
    c1, c2, c3 = st.columns([1, 1, 2])
    if c1.button("Save the facts", key="facts_save", type="primary", disabled=not dirty, **compat.stretch()):
        gone = set()
        for k in dirty:
            r, i = edited[k], idx[k]
            if r["Remove"]:
                gone.add(i)
                continue
            facts[i].update(ok=bool(r["Confirmed"]), topic=r["Topic"], fact=" ".join(str(r["Fact"] or "").split())[:400],
                            where=" ".join(str(r["Where"] or "").split())[:80])
        facts = [f for i, f in enumerate(facts) if i not in gone]
        save(pid, facts=facts)
        _say("success", "Saved." + (f" {len(gone)} removed." if gone else ""))
        st.rerun()
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Topic", "Fact", "Sheet", "Where", "Confirmed"])
    for f in sorted(facts, key=lambda f: (TOPICS.index(f["topic"]), f.get("page") or 0)):
        w.writerow([f["topic"], f["fact"], short(f.get("sheet")), f.get("where", ""), "yes" if f.get("ok") else ""])
    c2.download_button("Download (CSV)", out.getvalue().encode("utf-8"), file_name="job-facts.csv", mime="text/csv",
                       key="facts_csv", **compat.stretch())
    pinned = [f for f in facts if f.get("page")]
    if pinned and idx:
        with c3.popover("Open a fact's sheet", **compat.stretch()):
            pick = st.selectbox("Fact", [i for i in idx if facts[i].get("page")],
                                format_func=lambda i: f"{short(facts[i]['sheet'])}: {facts[i]['fact'][:70]}", key="facts_open")
            if pick is not None and st.button("Open the sheet", key="facts_open_go"):
                st.session_state.active_sheet = int(facts[pick]["page"])
                st.session_state._goto_tab = "Plan Room"
                st.rerun()


# --------------------------------------------------------------- schedules

SCHED_ASK = """Some of the attached sheets carry SCHEDULES: tables such as a door schedule, window schedule, room finish
schedule, plumbing fixture schedule, lighting fixture schedule, equipment or appliance schedule, beam, header, post
or footing schedule. Copy each one out as a table.
Return ONLY a JSON array. Each element has exactly:
- "schedule": its title as printed (e.g. "DOOR SCHEDULE")
- "sheet": the sheet number it is printed on, as given in the sheet labels
- "columns": the column headings, left to right (array of strings)
- "rows": every row of the table, each an array of strings in the same order as "columns". Use "" for an empty cell.
Copy cell text exactly as printed. Do not add, merge, total or correct rows. A sheet with no schedule contributes
nothing. A table you cannot read clearly is left out rather than guessed."""
_SCHED_WORD = re.compile(r"\bSCHEDULE\b", re.I)


def schedule_sheets(file_bytes, drawing_index):
    """Pages likely to carry a schedule: the word is in the sheet's name or its text."""
    out = []
    for k, v in sorted(drawing_index.items(), key=lambda kv: int(kv[0])):
        try:
            if _SCHED_WORD.search(v) or _SCHED_WORD.search(sheet_text(file_bytes, int(k))):
                out.append(int(k))
        except Exception:
            continue
    return out


def clean_tables(records, drawing_index):
    """Tables made square and tied to a real sheet. Returns (tables, thrown out)."""
    by_short = {short(v).upper(): v for v in drawing_index.values()}
    out, dropped, seen = [], 0, set()
    for r in records or []:
        cols = [" ".join(str(c).split())[:40] for c in (r.get("columns") or [])] if isinstance(r, dict) else []
        label = by_short.get(short(str((r or {}).get("sheet") or "")).upper()) if isinstance(r, dict) else None
        raw = [x for x in (r.get("rows") or []) if isinstance(x, (list, tuple))] if isinstance(r, dict) else []
        if not label or len(cols) < 2 or not raw:
            dropped += 1
            continue
        rows = [([" ".join(str(c).split())[:120] for c in x] + [""] * len(cols))[:len(cols)] for x in raw[:400]]
        rows = [x for x in rows if any(x)]
        name = " ".join(str(r.get("schedule") or "Schedule").split())[:60].title()
        if (name, label) in seen or not rows:
            continue
        seen.add((name, label))
        out.append({"name": name, "sheet": label, "columns": cols, "rows": [{"c": x} for x in rows],
                    "ragged": sum(1 for x in raw if len(x) != len(cols))})
    return out, dropped


def _schedules(proj, drawing_index, file_bytes):
    pid = proj["id"]
    tables = list(record(pid).get("tables") or [])
    label_fn = lambda p: drawing_index.get(str(p), f"Page {p}")
    if plans.has_ai() and file_bytes:
        likely = schedule_sheets(file_bytes, drawing_index)
        c1, c2 = st.columns([1.3, 3], vertical_alignment="center")
        if c1.button(f"Lift schedules off {len(likely)} sheet{'s' if len(likely) != 1 else ''}", key="tbl_go",
                     disabled=not likely, type="primary" if not tables else "secondary", **compat.stretch()):
            records, report = ai.scan(file_bytes, likely, FACT_SYSTEM, SCHED_ASK, label_fn=label_fn, batch_size=3,
                                      progress_label="Lifting schedules")
            for w in ai.report_messages(report):
                _say("warning", w)
            if report["ok"] == 0:
                _say("error", "**The sheets could not be read.** Nothing below has changed.")
            else:
                new, dropped = clean_tables(records, drawing_index)
                keep = [t for t in tables if (t["name"], t["sheet"]) not in {(n["name"], n["sheet"]) for n in new}]
                save(pid, tables=keep + new)
                _say("success" if new else "warning",
                     f"{len(new)} schedule{'s' if len(new) != 1 else ''} lifted: " + ", ".join(t["name"] for t in new)
                     if new else "No schedule could be read off those sheets.")
            st.rerun()
        c2.caption(("Sheets with the word SCHEDULE: " + ", ".join(short(label_fn(p)) for p in likely[:12]) + ". ") if likely
                   else "No sheet in this set carries the word SCHEDULE in its name or text. ")
    if not tables:
        st.info("No schedules yet." + ("" if plans.has_ai() else " Lifting them off the sheets is part of the AI tools."))
        return
    st.caption("Copied off the sheets by the AI, cell for cell. Check a table against its sheet before ordering "
               "from it: a schedule read from a picture can drop or shift a cell.")
    for k, t in enumerate(tables):
        with st.expander(f"{t['name']} · {short(t['sheet'])} · {len(t['rows'])} rows", expanded=len(tables) == 1):
            cols = t["columns"]
            heads = [c or f"Column {i + 1}" for i, c in enumerate(cols)]
            heads = [h if heads.index(h) == i else f"{h} ({i + 1})" for i, h in enumerate(heads)]
            st.dataframe([dict(zip(heads, r["c"])) for r in t["rows"]], hide_index=True, **compat.stretch())
            if t.get("ragged"):
                st.caption(f"{t['ragged']} row(s) came back with a different number of cells than the headings and "
                           f"were padded or trimmed. Check those against the sheet.")
            out = io.StringIO()
            w = csv.writer(out)
            w.writerow(cols)
            w.writerows(r["c"] for r in t["rows"])
            c1, c2, c3 = st.columns(3)
            c1.download_button("Download (CSV)", out.getvalue().encode("utf-8"), key=f"tbl_csv_{k}", mime="text/csv",
                               file_name=re.sub(r"[^a-z0-9]+", "-", t["name"].lower()).strip("-") + ".csv",
                               **compat.stretch())
            if c2.button("Open the sheet", key=f"tbl_open_{k}", **compat.stretch()):
                page = next((int(p) for p, v in drawing_index.items() if v == t["sheet"]), None)
                if page:
                    st.session_state.active_sheet = page
                    st.session_state._goto_tab = "Plan Room"
                    st.rerun()
            if c3.button("Remove", key=f"tbl_rm_{k}", **compat.stretch()):
                save(pid, tables=[x for j, x in enumerate(tables) if j != k])
                st.rerun()


# --------------------------------------------------------------- conflicts

def missing_references(file_bytes, drawing_index):
    """Sheets that the set points at and does not contain: [(pointed-at, [sheets that point at it])].
    Counted by Python from the drawings' own text; nothing here is a guess."""
    found = {}
    for k, v in sorted(drawing_index.items(), key=lambda kv: int(kv[0])):
        try:
            _, orphans = viewer.sheet_links(file_bytes, int(k), drawing_index)
        except Exception:
            continue
        for o in orphans or []:
            name = o[0] if isinstance(o, (list, tuple)) else str(o)
            found.setdefault(str(name), []).append(short(v))
    return sorted((name, sorted(set(frm))) for name, frm in found.items())


def _conflicts(proj, drawing_index, file_bytes):
    pid = proj["id"]
    found = list(record(pid).get("findings") or [])
    label_fn = lambda p: drawing_index.get(str(p), f"Page {p}")
    pages = sorted(int(k) for k in drawing_index)
    c1, c2 = st.columns([1.3, 3], vertical_alignment="center")
    if c1.button("Check the set", key="conf_go", disabled=not file_bytes,
                 type="primary" if not found else "secondary", **compat.stretch()):
        new = []
        with st.spinner("Looking for sheets that are pointed at and missing..."):
            for name, frm in missing_references(file_bytes, drawing_index):
                new.append({"kind": "missing", "text": f"{name} is referred to on {', '.join(frm[:6])}"
                                                       f"{' and others' if len(frm) > 6 else ''}, and is not in this set.",
                            "sheets": ", ".join(frm[:6]), "severity": "", "state": "open"})
        if plans.has_ai():
            known, _ = notes.guidance(pid)
            issues, warns, report = analysis.clash_audit(file_bytes, pages, label_fn, known=known)
            for w in warns:
                _say("warning", w)
            if report["ok"] == 0:
                _say("error", "**The sheets could not be compared by the AI.** Only missing sheets are listed.")
            for i in issues:
                text = " ".join(str(i.get("issue") or "").split())[:500]
                if text:
                    new.append({"kind": "between sheets" if i.get("cross_sheet") else "on one sheet", "text": text,
                                "sheets": " ".join(str(i.get("sheets") or "").split())[:120],
                                "severity": str(i.get("severity") or "").lower()[:10],
                                "why": " ".join(str(i.get("impact") or i.get("why") or "").split())[:300], "state": "open"})
        key = lambda f: re.sub(r"[^a-z0-9]", "", f["text"].lower())[:120]
        was = {key(f): f for f in found}
        for f in new:                                   # what was already asked or set aside stays that way
            if key(f) in was:
                f["state"] = was[key(f)].get("state", "open")
        save(pid, findings=new, findings_at=datetime.now().isoformat())
        _say("success", f"{len(new)} thing{'s' if len(new) != 1 else ''} to look at.")
        st.rerun()
    c2.caption("Finds sheets the set points at and does not contain"
               + (", then has the AI compare the sheets against each other. " if plans.has_ai() else ". ")
               + (f"Last checked {str(record(pid).get('findings_at'))[:10]}." if record(pid).get("findings_at") else ""))
    if not found:
        st.info("Nothing checked yet." if not record(pid).get("findings_at") else "Nothing found.")
        return
    st.caption("These are leads, not findings. A missing sheet is counted from the drawings and is certain. "
               "Everything else is the AI's reading of the sheets: open the sheets named and look before you ask.")
    live = [f for f in found if f.get("state") == "open"]
    rest = [f for f in found if f.get("state") != "open"]
    for k, f in enumerate(live + rest):
        tag = {"missing": "Missing sheet", "between sheets": "Between sheets", "on one sheet": "On one sheet"}.get(f["kind"], "")
        state = "" if f.get("state") == "open" else ("Asked · " if f.get("state") == "asked" else "Set aside · ")
        with st.container(border=True):
            st.markdown(f"**{state}{tag}**" + (f" · {f['severity']}" if f.get("severity") else "")
                        + (f" · {f['sheets']}" if f.get("sheets") and f["kind"] != "missing" else ""))
            st.write(f["text"])
            if f.get("why"):
                st.caption(f["why"])
            if f.get("state") == "open":
                c1, c2, _ = st.columns([1, 1, 2])
                if c1.button("Make it a question", key=f"conf_q_{k}", **compat.stretch()):
                    first = short(f.get("sheets", "").split(",")[0])
                    label = next((v for v in drawing_index.values() if short(v) == first), "")
                    page = next((int(p) for p, v in drawing_index.items() if v == label), None)
                    add_question(pid, f["text"], sheet=label, page=page, sig=proj.get("pdf_sig", ""), source="conflict check")
                    f["state"] = "asked"
                    save(pid, findings=found)
                    st.rerun()
                if c2.button("Set aside", key=f"conf_x_{k}", **compat.stretch(), help="Looked at, and not a problem."):
                    f["state"] = "aside"
                    save(pid, findings=found)
                    st.rerun()


# ------------------------------------------------------------------ render

def render(proj, drawing_index, file_bytes):
    pid = proj["id"]
    ui.title("Review", "Where you are in the set, what you have asked, what the drawings say and where they "
                       "disagree. Everything the AI reads off a sheet waits here for you to confirm it.")
    for level, text in st.session_state.pop("_rev_msgs", []):
        getattr(st, level, st.info)(text)
    if not drawing_index:
        st.info("Load a drawing set first. The review is kept against its sheets.")
        return
    still = len(open_questions(pid))
    names = {"Questions": f"Questions ({still})" if still else "Questions"}
    view = st.radio("View", VIEWS, horizontal=True, key="rev_view", label_visibility="collapsed",
                    format_func=lambda v: names.get(v, v))
    if view == "Sheets":
        _sheets(proj, drawing_index)
    elif view == "Questions":
        _questions(proj, drawing_index)
    elif view == "Facts":
        _facts(proj, drawing_index, file_bytes)
    elif view == "Schedules":
        _schedules(proj, drawing_index, file_bytes)
    else:
        _conflicts(proj, drawing_index, file_bytes)
