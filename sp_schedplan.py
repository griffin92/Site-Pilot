"""What goes into a schedule draft besides the drawings, and what is done to
the draft before anyone sees it.

A draft made from pictures of the drawings alone is a generic job. What makes
it THIS job is, in order:

  facts     what the drawings cannot say and the superintendent knows: whether
            the owners are living there, which side the trucks come in, which
            subs are already booked and for how long. Asked once, kept with
            the project, given to the AI every time.
  notes     what the drawings say in words rather than lines: the civil
            sheets' sequence of construction, the structural notes on backfill,
            underpinning and special inspections. Found by reading the sheets'
            text (their own, or what sp_ocr read off them) and handed over as
            text, because a note in 3/32" lettering on an overview image is a
            grey smudge.
  scope     the draft has to open with a list of what it found to build. That
            list is then held against the task list by the program: a thing on
            the list with no line that mentions it is reported.
  repair    the draft is run through the sequence check (sp_schedcheck) and the
            scope list; what they find goes back to the AI once or twice to be
            put right; the result is checked again, and kept only if it is
            better. The superintendent sees the repaired draft and a line
            saying what was corrected.

Everything that DECIDES here (which sheets hold notes, what is covered, whether
a repair is better) is plain Python. The AI writes and rewrites; it does not
mark its own work.
"""
import json
import re

import streamlit as st

import sp_ai as ai
import sp_schedcheck as schedcheck
import sp_schedule as schedule

# ------------------------------------------------------------------ facts

QUESTIONS = [
    ("occupied", "Is anyone living or working in the building during the job?",
     ["", "Yes, the whole time", "Yes, part of the time", "No, it is empty"], None),
    ("who", "Who is there? Children, pets, anyone who needs a safe way in and out every day?", None,
     "e.g. Two adults, two young children and a dog. They use the front door and the left side yard."),
    ("access", "Where do trucks, equipment and deliveries come in, and what is in the way?", None,
     "e.g. Right side only, along the driveway. Left side yard is fenced for the children."),
    ("hours", "Any limits on working hours or days beyond the usual?", None,
     "e.g. No work before 8 while the children leave for school. No Saturdays."),
    ("committed", "Which subs or suppliers have already given you a start date or a duration?", None,
     "e.g. Mason can start June 28 and needs 12 working days. Trusses are 5 weeks from approved shop drawings."),
    ("owner", "What dates matter to the owner?", None,
     "e.g. Wants to be in the new bedroom before the baby is due in early October."),
    ("other", "Anything else that would change the order of the work?", None,
     "e.g. The existing garage roof comes off for the second floor; the house must be weathertight every night."),
]


def facts(proj):
    return {k: str(v).strip() for k, v in (proj.get("sched_facts") or {}).items() if str(v).strip()}


def facts_text(proj):
    """The superintendent's answers as a block for the AI, or ''."""
    got = facts(proj)
    if not got and not proj.get("sched_target"):
        return ""
    lines = [f"- {q} {got[k]}" for k, q, _, _ in QUESTIONS if got.get(k)]
    if proj.get("sched_target"):
        lines.append(f"- The job has to be finished by {proj['sched_target']}. Meet it by overlapping work wherever the "
                     f"building allows: inside and outside work side by side once it is dried in, the yard as soon as "
                     f"the exterior is finished, different trades' rough-ins in the same weeks. Do NOT shorten any "
                     f"duration below what the work takes. If the date cannot be met that way, build the realistic "
                     f"schedule and let it run past the date.")
    return ("\n\nFACTS FROM THE SUPERINTENDENT. These are true of this job and the drawings do not show them. "
            "The schedule must reflect every one: add the tasks they call for (protection, separation fencing, "
            "temporary weather walls, safe access), keep to the dates and durations given, and sequence around "
            "the access and occupancy described.\n" + "\n".join(lines))


# ------------------------------------------------------------------ notes

_NOTE_WORDS = [
    (r"sequence of construction|construction sequence|sequence of operations|order of construction", 12),
    (r"\bphase [ivx1-9]+\s*:|\bstep [1-9]\b|commence with|upon completion of", 6),
    (r"general notes|structural notes|foundation notes|framing notes|demolition notes|site notes", 4),
    (r"backfill", 3), (r"underpin", 4), (r"shoring|shore\b", 3), (r"special inspection", 4),
    (r"prior to|before (placing|pouring|backfill|removal|removing)|shall not|do not", 1),
    (r"stabiliz|erosion|sediment|silt fence|tree protection", 1),
    (r"cure|curing|\d+ days", 1), (r"pre-?construction meeting|inspection", 1),
]
_NOTE_RX = [(re.compile(rx, re.I), w) for rx, w in _NOTE_WORDS]
MAX_NOTE_CHARS, PER_SHEET, MAX_SHEETS = 18000, 3000, 8


def lines_of(words):
    """A sheet's words -> its text in reading order. Words are put on lines,
    lines are broken where there is a wide gap (a new column or a new note),
    and the pieces are read column by column, top to bottom."""
    words = [w for w in words if w[0].strip() and w[4] <= 3.0 * max(w[3], 0.02)]     # not lettering on its side
    if not words:
        return []
    words.sort(key=lambda w: (w[2], w[1]))
    rows, cur = [], [words[0]]
    for w in words[1:]:
        # against the line's FIRST word: against the last one, each small step
        # down is allowed and two lines of a note run together
        if abs(w[2] - cur[0][2]) <= 0.5 * max(min(w[4], cur[0][4]), 0.05):
            cur.append(w)
        else:
            rows.append(cur)
            cur = [w]
    rows.append(cur)
    pieces = []
    for row in rows:
        row.sort(key=lambda w: w[1])
        seg = [row[0]]
        for w in row[1:]:
            if w[1] - (seg[-1][1] + seg[-1][3]) > max(0.45, 4 * w[4]):
                pieces.append(seg)
                seg = [w]
            else:
                seg.append(w)
        pieces.append(seg)
    pieces.sort(key=lambda s: (round(s[0][1] / 4.0), s[0][2]))        # 4-inch columns, then down the sheet
    out = []
    for seg in pieces:
        line = " ".join(w[0] for w in seg)
        letters = sum(ch.isalnum() for ch in line)
        # hatching and linework read from a picture come out as runs of I, l and |
        if len(seg) == 1 and len(line) < 6 and not line.rstrip(":.").isdigit():
            continue                                 # a scrap: lettering on its side, or a symbol
        if letters >= 0.6 * len(line.replace(" ", "")) and (len(seg) < 4 or sum(len(w[0]) >= 3 for w in seg) >= len(seg) / 3):
            out.append(line)
    return out


def score_notes(text):
    return sum(w * len(rx.findall(text)) for rx, w in _NOTE_RX)


@st.cache_data(show_spinner=False, max_entries=6)
def _notes(key, pages, _file_bytes, _labels, read=0):
    found = []
    for p in pages:
        try:
            lines = lines_of(ai.page_text(_file_bytes, p))
        except Exception:
            continue
        text = "\n".join(lines)
        if len(text) < 200:
            continue
        s = score_notes(text)
        if s >= 8:
            found.append((s, p, lines))
    found.sort(key=lambda f: -f[0])
    out, used = [], 0
    for s, p, lines in found[:MAX_SHEETS]:
        # The paragraphs that carry the weight, not the whole sheet, and the
        # heaviest first: a sequence of construction halfway down a sheet of
        # general notes must not be what the cap cuts off.
        marks = [score_notes(ln) for ln in lines]
        picked = set()
        for i, m in enumerate(marks):
            if m:
                picked.update(range(max(0, i - 1), min(len(lines), i + (14 if m >= 6 else 2))))
        runs, run = [], []
        for i in sorted(picked):
            if run and i != run[-1] + 1:
                runs.append(run)
                run = []
            run.append(i)
        if run:
            runs.append(run)
        runs.sort(key=lambda r: -max(marks[i] for i in r))
        take, size = [], 0
        for r in runs:
            n = sum(len(lines[i]) + 1 for i in r)
            if size + n > PER_SHEET and take:
                continue
            take.append(r)
            size += n
        text = "\n".join(lines[i] for r in sorted(take) for i in r)[:PER_SHEET + 600]
        if used + len(text) > MAX_NOTE_CHARS:
            break
        used += len(text)
        out.append((p, _labels.get(p) or f"Page {p}", text))
    return out


def drawing_notes(file_bytes, pages, label_fn=None):
    """[(page, sheet name, the notes read off it)] for the sheets that carry
    sequence and structural notes, best first."""
    labels = {p: (label_fn(p) if label_fn else f"Page {p}") for p in pages}
    try:
        return _notes(ai.doc_key(file_bytes), tuple(pages), file_bytes, labels, read=ai.read_stamp(file_bytes))
    except Exception:
        return []


def notes_text(notes):
    if not notes:
        return ""
    body = "\n\n".join(f"[{name}]\n{text}" for _, name, text in notes)
    return ("\n\nNOTES READ FROM THE DRAWINGS. This is lettering taken off the sheets named, and it governs: where a "
            "note gives a sequence of construction, follow it step for step; where a structural or civil note "
            "restricts when something may be done (backfill, underpinning, shoring, removal of controls, "
            "inspections before covering), schedule to it and show the hold. Some of it was read from pictures, "
            "so expect a wrong letter here and there.\n\n" + body)


# ------------------------------------------------------------------ scope

SCOPE_ASK = ("\n\nBEGIN your response with a section headed 'SCOPE FOUND ON THE DRAWINGS': one line for each distinct "
             "thing to be built, removed or installed that you can see on these sheets, each with the sheet it is on "
             "(for example: 'Retaining walls at driveway - C-3, S.1A'). Count what can be counted (two detention "
             "tanks, three bathrooms, two garage doors). Include site work, utilities, stormwater facilities, work "
             "inside the existing building, and equipment. Then write the timeline, and make sure every line of that "
             "list is covered by at least one task.")


def extract_scope(timeline_text):
    """The draft's own scope list -> [{"item", "sheet", "words"}]. The words are
    what a task name would have to contain to be about that item."""
    if "SCOPE FOUND" not in (timeline_text or "").upper():
        return []
    user = ("From the section headed 'SCOPE FOUND ON THE DRAWINGS' in the text below, return a JSON array. Each "
            "element: {\"item\": the scope item in a few words, \"sheet\": the sheet numbers given or \"\", "
            "\"words\": 2 to 5 lowercase single words, any ONE of which appearing in a schedule task's name would "
            "show the task is about this item (for 'Retaining walls at driveway' give [\"retaining\"]; for 'Emergency "
            "generator' give [\"generator\"]; avoid words every task has, like 'install' or 'new')}. Only items from "
            "that section. Output ONLY the JSON array.\n\n" + timeline_text[:24000])
    raw = ai.generate_json([user], "You are a data extraction engine.", default=None)
    out = []
    for r in ai.unwrap_list(raw) or []:
        if not isinstance(r, dict) or not str(r.get("item") or "").strip():
            continue
        words = [re.sub(r"[^a-z0-9]", "", str(w).lower()) for w in (r.get("words") or [])]
        words = [w for w in words if len(w) >= 4 and w not in _EVERYWHERE][:5]
        if words:
            out.append({"item": str(r["item"]).strip()[:90], "sheet": str(r.get("sheet") or "").strip()[:40],
                        "words": words})
    return out[:80]


_EVERYWHERE = {"install", "installation", "work", "existing", "construction", "building", "house", "addition",
               "level", "floor", "room", "area", "system", "systems", "general", "with", "from", "that"}


def uncovered(scope, rows):
    """Scope items no task name mentions."""
    names = " | ".join(str(t.get("task") or "").lower() for t in rows or [])
    out = []
    for s in scope or []:
        if not any(re.search(r"\b" + re.escape(w[:max(4, len(w) - 2)]), names) for w in s.get("words") or []):
            out.append(s)
    return out


def coverage_findings(scope, rows):
    """The same shape as sp_schedcheck's findings, so the page shows them together."""
    return [{"level": schedcheck.MISSING, "key": "scope-" + re.sub(r"[^a-z0-9]+", "-", s["item"].lower())[:50],
             "title": f"On the drawings, not on the schedule: {s['item']}"
                      + (f" ({s['sheet']})" if s.get("sheet") else ""),
             "why": "The draft listed this as part of the job and no line mentions it. Either a line covers it under "
                    "another name, or it has been left out. Add a line, or set this aside once you have checked.",
             "lines": []} for s in uncovered(scope, rows)]


# ------------------------------------------------------------------ repair

def _problems(tasks, start, calendar, scope, residential):
    plan = schedule.build_plan("", tasks, start, calendar)
    rows = schedule.scheduled(plan)
    found = schedcheck.check(rows, residential) + coverage_findings(scope, rows)
    return rows, found


def _weight(found):
    """Smaller is better. A wrong order outweighs any number of the rest."""
    c = schedcheck.counts(found)
    return (c[schedcheck.FIX], c[schedcheck.MISSING] + c[schedcheck.CHECK])


def repair(tasks, start, calendar, scope=None, residential=True, rounds=2):
    """Check the draft, have what is wrong put right, check again.
    -> (tasks, notes for the superintendent). Never returns a worse draft."""
    if not tasks:
        return tasks, []
    try:
        rows, found = _problems(tasks, start, calendar, scope, residential)
    except Exception:
        return tasks, []
    first = _weight(found)
    best, best_found = tasks, found
    for _ in range(rounds):
        todo = [f for f in best_found if f["level"] != schedcheck.CHECK or "start together" in f["title"]
                or "masonry is painted" in f["title"] or "driveway" in f["title"].lower()
                or "countertops" in f["title"].lower() or "controls" in f["title"].lower()]
        if not todo:
            break
        listing = "\n".join(f"- [{f['level']}] {f['title']}. {f['why']}"
                            + (f" (lines {', '.join(map(str, f['lines'][:8]))})" if f["lines"] else "")
                            for f in todo[:24])
        user = ("This construction schedule was checked and the problems below were found. Return the corrected "
                "schedule as a JSON array in the SAME form: each element {\"wbs\": integer from 1 in list order, "
                "\"task\", \"phase\", \"trade\", \"work_days\": integer, \"predecessors\": [wbs integers]}.\n"
                "Rules: change only what the problems require. Fix a wrong order by changing predecessors (and "
                "moving the line in the list), not by renaming tasks. Add a task for each missing item with a "
                "sensible duration and predecessors. Keep every other task, its duration and its links. Keep "
                "independent work in parallel: link each task only to what must physically finish first. "
                "Renumber wbs 1..n and make every predecessor follow the renumbering. Output ONLY the JSON array.\n\n"
                "PROBLEMS:\n" + listing + "\n\nSCHEDULE:\n"
                + json.dumps([{k: t.get(k) for k in ("wbs", "task", "phase", "trade", "work_days", "predecessors")}
                              for t in best], separators=(",", ":")))
        raw, err = ai.generate_json([user], "You are a construction scheduler correcting a schedule. You output JSON only.",
                                    default=None, with_error=True)
        if err is not None:
            break
        new, _ = schedule.normalize_tasks(raw)
        if len(new) < 0.9 * len(best):
            break                                     # it dropped lines: not a repair
        try:
            _, new_found = _problems(new, start, calendar, scope, residential)
        except Exception:
            break
        if _weight(new_found) < _weight(best_found):
            best, best_found = new, new_found
        else:
            break
    notes = []
    last = _weight(best_found)
    if last < first:
        fixed = (first[0] - last[0]) + (first[1] - last[1])
        notes.append(f"The first draft was checked before you saw it: {fixed} problem{'s' if fixed != 1 else ''} with "
                     f"its order or its coverage of the drawings {'were' if fixed != 1 else 'was'} corrected. "
                     f"What is left is under Sequence check on the Schedule page.")
    return best, notes
