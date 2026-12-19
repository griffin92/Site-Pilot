"""Timeline generation and the schedule workbook.

DATE MATH LIVES IN PYTHON, NOT THE PROMPT. Language models are unreliable at
business-day arithmetic -- they'll cheerfully put a task start on a Saturday
or drift a chain of dependencies by days. The AI proposes task names,
durations, and dependencies; Python computes every actual date.

THE SCHEDULE BELONGS TO THE JOB, NOT TO THE AI. A drafted (or imported)
schedule is where it starts. After that it is edited by hand and kept current
(sp_schedule_panel), and every date is worked out from three things:

  THE PLAN     each task's working days, the tasks it follows, and an optional
               "not before" date (a delivery, a permit). -> plan_start, plan_end
  WHAT HAPPENED  actual start and actual finish, typed in as the job goes, and
               for work under way how many days are left.
  THE UPDATE DATE  ("updated through", plan["status_date"]). Work that has not
               started cannot start before it, and work under way cannot have
               finished before it. This is what makes a slip push everything
               behind it -- and why nothing moves on its own between updates:
               a schedule nobody has updated still reads as it was planned.
  -> start, end: the forecast every other page reads.

A BASELINE is a copy of the dates taken at one moment, so the forecast can be
set against it ("finish has moved 4 working days").
"""
import io
import math
import os
import re
import uuid
from datetime import date, datetime, timedelta


import sp_ai as ai
import sp_prompts as prompts
from sp_config import DEEP_SCAN_BATCH, HOLIDAY_YEARS


# ----------------------------------------------------------------- holidays
# ONE source of truth, used both by the Python date math below and by the
# Holidays sheet written into the workbook. They have to agree: Python works
# out each task's dates, and the workbook's own WORKDAY() formulas work them
# out again against the Holidays sheet. If the two lists differ, the dates on
# screen and the dates in the file quietly diverge.

def _nth_weekday(year, month, weekday, n):
    """n-th `weekday` of a month; n=-1 means the last one."""
    if n > 0:
        d = date(year, month, 1)
        d += timedelta(days=(weekday - d.weekday()) % 7)
        return d + timedelta(weeks=n - 1)
    nxt = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    d = nxt - timedelta(days=1)
    return d - timedelta(days=(d.weekday() - weekday) % 7)


def _observed(d):
    """Saturday holidays are taken the Friday before, Sunday the Monday after."""
    if d.weekday() == 5:
        return d - timedelta(days=1)
    if d.weekday() == 6:
        return d + timedelta(days=1)
    return d


CAL_STANDARD = "standard"
CAL_DC = "dc"

CALENDAR_LABELS = {
    CAL_STANDARD: "Standard crew holidays",
    CAL_DC: "DC DOB — no-construction holidays",
}


def _standard_year(year):
    """Days a commercial GC crew typically does not work.

    Deliberately NOT every federal holiday -- most jobsites run on Veterans
    Day, Presidents Day and Indigenous Peoples' Day, and marking those off
    would pad every schedule. Observed-date rules apply, because a company
    that gives Christmas off still gives it when the 25th is a Saturday.
    """
    thanksgiving = _nth_weekday(year, 11, 3, 4)
    return [
        (_observed(date(year, 1, 1)), "New Year's Day"),
        (_nth_weekday(year, 5, 0, -1), "Memorial Day"),
        (_observed(date(year, 7, 4)), "Independence Day"),
        (_nth_weekday(year, 9, 0, 1), "Labor Day"),
        (thanksgiving, "Thanksgiving"),
        (thanksgiving + timedelta(days=1), "Day after Thanksgiving"),
        (_observed(date(year, 12, 25)), "Christmas Day"),
    ]


def _dc_year(year):
    """Days DC prohibits permitted construction and DOB is closed.

    Source: dob.dc.gov/no-construction-holidays. This is a LEGAL constraint,
    not a staffing preference -- work requiring a permit is illegal on these
    dates -- and it also means no inspections can be booked.

    NO observed-date shifting here, unlike the crew calendar. DOB publishes
    the actual dates (it lists Independence Day as Saturday 7/4/2026 rather
    than moving it to the Friday). Shifting a weekend holiday onto a Friday
    would wrongly delete a day the site could legally work.

    Note there is no day-after-Thanksgiving: DC works it even though many
    contractors don't. Combine the two calendars if your crews take it.
    """
    return [
        (date(year, 1, 1), "New Year's Day"),
        (_nth_weekday(year, 1, 0, 3), "Dr. Martin Luther King, Jr.'s Birthday"),
        (_nth_weekday(year, 2, 0, 3), "President's Day"),
        (date(year, 4, 16), "DC Emancipation Day"),
        (_nth_weekday(year, 5, 0, -1), "Memorial Day"),
        (date(year, 6, 19), "Juneteenth National Independence Day"),
        (date(year, 7, 4), "Independence Day"),
        (_nth_weekday(year, 9, 0, 1), "Labor Day"),
        (_nth_weekday(year, 10, 0, 2), "Indigenous Peoples' Day"),
        (date(year, 11, 11), "Veterans Day"),
        (_nth_weekday(year, 11, 3, 4), "Thanksgiving Day"),
        (date(year, 12, 25), "Christmas Day"),
    ]


_CALENDARS = {CAL_STANDARD: _standard_year, CAL_DC: _dc_year}


def holidays_for_year(year, calendar=CAL_STANDARD):
    return _CALENDARS.get(calendar, _standard_year)(year)


def holiday_calendar(first_year, years=HOLIDAY_YEARS, calendar=CAL_STANDARD):
    """[(date, name), ...] covering first_year through first_year+years-1."""
    out = []
    for y in range(first_year, first_year + years):
        out.extend(holidays_for_year(y, calendar))
    return sorted(out)


def holiday_set(first_year, years=HOLIDAY_YEARS, calendar=CAL_STANDARD):
    return {d for d, _ in holiday_calendar(first_year, years, calendar)}


# ------------------------------------------------------------- date helpers

def _is_workday(d, hols):
    return d.weekday() < 5 and d not in hols


def add_business_days(start, work_days, hols=frozenset()):
    """Mirrors the workbook's WORKDAY(start, work_days-1, holidays)."""
    if work_days <= 1:
        return start
    d, remaining = start, work_days - 1
    while remaining > 0:
        d += timedelta(days=1)
        if _is_workday(d, hols):
            remaining -= 1
    return d


def next_business_day(d, hols=frozenset()):
    while not _is_workday(d, hols):
        d += timedelta(days=1)
    return d


def iso(value):
    """A date, a datetime, a spreadsheet's timestamp or text -> 'YYYY-MM-DD', or ''."""
    if value is None:
        return ""
    try:
        if value != value:                      # NaT / NaN: an empty date cell
            return ""
    except Exception:
        pass
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = str(value).strip()
    try:
        return date.fromisoformat(text[:10]).isoformat()
    except ValueError:
        return ""


def as_date(value):
    text = iso(value)
    return date.fromisoformat(text) if text else None


def new_id():
    return uuid.uuid4().hex[:8]


_LINK = re.compile(r"(\d+)\s*(FS|SS)?\s*([+-]\s*\d+)?")


def link_of(t, p):
    """(kind, lag) of the link from line p to task t. Plain is ("FS", 0):
    starts the working day after p finishes. "SS" starts when p starts. The lag
    is working days added to either (a negative lag on FS is an overlap)."""
    k = (t.get("links") or {}).get(str(p))
    k = k if isinstance(k, dict) else {}
    return ("SS" if k.get("type") == "SS" else "FS"), int(k.get("lag") or 0)


def after_text(t):
    """A task's links as they are typed in the After column: "12, 14SS+3, 9+2"."""
    out = []
    for p in t.get("predecessors") or []:
        kind, lag = link_of(t, p)
        out.append(f"{p}{'SS' if kind == 'SS' else ''}{f'{lag:+d}' if lag else ''}")
    return ", ".join(out)


def shift_days(d, n, hols=frozenset()):
    """d moved n working days later (or earlier, for a negative n)."""
    step = timedelta(days=1 if n > 0 else -1)
    for _ in range(abs(int(n))):
        d += step
        while not _is_workday(d, hols):
            d += step
    return d


def normalize_tasks(raw):
    """Whatever the model returned -> a clean task list. Returns (tasks, notes).

    The same door is used for a schedule edited by hand or imported, so it
    also carries what those add: a lasting id (numbers change when rows are
    added or removed; the id is what a baseline is kept against), the trade,
    a "not before" date, actual dates and days left.

    The extraction step is a model call, and its output is only USUALLY the
    shape asked for. Every one of these has shown up and previously either
    crashed the Gantt or was silently ignored:
      - the array wrapped in an object: {"tasks": [...]}
      - WBS and predecessors as strings ("3", "1, 2", "WBS 4")
      - durations as "5 days" or 5.0
      - predecessors pointing at a task that doesn't exist, or at itself
    A predecessor that is dropped changes the dates, so each one is reported.
    """
    rows = ai.unwrap_list(raw) or []
    notes, staged = [], []

    def ints(value):
        if value is None or isinstance(value, bool):
            return []
        if isinstance(value, (int, float)):
            return [int(value)]
        if isinstance(value, (list, tuple)):
            out = []
            for v in value:
                out.extend(ints(v))
            return out
        return [int(n) for n in re.findall(r"\d+", str(value))]

    def links(r):
        """[(line, kind, lag)] from whatever was given: numbers, or text such as
        "12, 14SS+3, 9+2" as typed in the After column, with any kinds and lags
        already kept on the line laid over the plain numbers."""
        value = r.get("predecessors")
        kept = r.get("links") if isinstance(r.get("links"), dict) else {}
        out = []
        if isinstance(value, str):
            for m in _LINK.finditer(value.upper()):
                lag = int(m.group(3).replace(" ", "")) if m.group(3) else 0
                out.append((int(m.group(1)), "SS" if m.group(2) == "SS" else "FS", max(-60, min(120, lag))))
            return out
        for p in ints(value):
            k = kept.get(str(p))
            k = k if isinstance(k, dict) else {}
            try:
                lag = max(-60, min(120, int(k.get("lag") or 0)))
            except (TypeError, ValueError):
                lag = 0
            out.append((p, "SS" if str(k.get("type") or "").upper() == "SS" else "FS", lag))
        return out

    for r in rows:
        if not isinstance(r, dict):
            continue
        name = str(r.get("task") or r.get("name") or "").strip()
        if not name:
            continue
        days = ints(r.get("work_days", r.get("duration", 1)))
        try:
            days = float(str(r.get("work_days", "")).strip())
        except (TypeError, ValueError):
            days = float(days[0]) if days else 1.0
        own = ints(r.get("wbs"))
        a_start, a_finish = iso(r.get("actual_start")), iso(r.get("actual_finish"))
        if a_start and a_finish and a_finish < a_start:
            notes.append(f"“{name[:50]}” had an actual finish before its actual start; "
                         f"the finish was left out.")
            a_finish = ""
        left = ints(r.get("remaining"))
        left = left[0] if left and left[0] >= 1 and a_start and not a_finish else None
        staged.append({"old": own[0] if own else None, "task": name[:120],
                       "work_days": max(1, int(math.ceil(days))),
                       "phase": str(r.get("phase") or "").strip()[:60],
                       "preds_raw": links(r),
                       "more": {"id": str(r.get("id") or "").strip()[:16],
                                "trade": str(r.get("trade") or "").strip()[:40],
                                "not_before": iso(r.get("not_before")),
                                "actual_start": a_start, "actual_finish": a_finish,
                                "remaining": left,
                                # where the duration came from: "" an estimate, "sub" a figure
                                # a subcontractor gave, "quantity" worked out (sp_scheddays)
                                "basis": str(r.get("basis") or "").strip().lower()
                                if str(r.get("basis") or "").strip().lower() in ("sub", "quantity") else ""}})

    # Renumber 1..n in list order and carry predecessors across the renumbering
    remap = {}
    for i, t in enumerate(staged, 1):
        if t["old"] is not None and t["old"] not in remap:
            remap[t["old"]] = i
    tasks, dropped, seen = [], 0, set()
    for i, t in enumerate(staged, 1):
        preds, special = [], {}
        for p, kind, lag in t["preds_raw"]:
            new = remap.get(p)
            if new is None or new == i:
                dropped += 1
            elif new not in preds:
                preds.append(new)
                if kind == "SS" or lag:
                    special[str(new)] = {"type": kind, "lag": lag}
        more = t["more"]
        if special:
            more = dict(more, links=special)
        if not more["id"] or more["id"] in seen:
            more["id"] = new_id()
        seen.add(more["id"])
        tasks.append({"wbs": i, "task": t["task"], "work_days": t["work_days"],
                      "phase": t["phase"], "predecessors": preds, **more})
    if dropped:
        notes.append(f"{dropped} predecessor link(s) pointed at a task that isn't in the "
                     f"list and were dropped — check the sequence around them.")
    return tasks, notes


def schedule_tasks(project_start, tasks, hols=None, calendar=CAL_STANDARD, status=None):
    """Works out every task's dates. Each task gets:

      plan_start, plan_end   from durations, links and "not before" dates alone
      start, end             the forecast: the plan, moved by what has actually
                             happened and by the update date (`status`)
      state                  "done", "started" or "todo"

    Resolves in DEPENDENCY order, not list order. Walking the list top to
    bottom meant a task listed before its predecessor was scheduled as if it
    had none -- it started on day one, and nothing said so. A circular chain
    can't be scheduled at all; the link that closes the loop is ignored and
    flagged "_cycle" on the task so the caller can warn.

    With no actual dates and no update date the forecast IS the plan.
    """
    if hols is None:
        hols = holiday_set(project_start.year, calendar=calendar)
    # A project whose start lands on a holiday or weekend begins the next
    # working day rather than silently counting a day nobody worked.
    project_start = next_business_day(project_start, hols)
    floor = next_business_day(status, hols) if status else None
    by_wbs = {t["wbs"]: t for t in tasks}

    def run(forecast):
        key = "end" if forecast else "plan_end"
        state = {}

        def resolve(wbs):
            t = by_wbs[wbs]
            if state.get(wbs) == "done":
                return t[key]
            state[wbs] = "open"
            earliest = []
            for p in t.get("predecessors") or []:
                if p not in by_wbs or p == wbs:
                    continue
                if state.get(p) == "open":          # closes a loop
                    t["_cycle"] = True
                    continue
                p_end = resolve(p)
                kind, lag = link_of(t, p)
                if kind == "SS":                    # starts with it, or so many working days into it
                    at = next_business_day(by_wbs[p]["start" if forecast else "plan_start"], hols)
                else:                               # starts the working day after it finishes
                    at = next_business_day(p_end + timedelta(days=1), hols)
                earliest.append(max(project_start, shift_days(at, lag, hols)) if lag else at)
            start = max(earliest) if earliest else project_start
            hold = as_date(t.get("not_before"))
            if hold:
                start = max(start, next_business_day(hold, hols))
            days = max(1, int(t.get("work_days", 1)))
            if not forecast:
                t["plan_start"], t["plan_end"] = start, add_business_days(start, days, hols)
            else:
                began, ended = as_date(t.get("actual_start")), as_date(t.get("actual_finish"))
                if ended:
                    t["state"] = "done"
                    t["start"] = began if began and began <= ended else min(start, ended)
                    t["end"] = ended
                elif began:
                    t["state"] = "started"
                    t["start"] = began
                    left = t.get("remaining")
                    if left:                        # "three more days", counted from the update
                        t["end"] = add_business_days(
                            next_business_day(max(floor or began, began), hols), int(left), hols)
                    else:
                        t["end"] = add_business_days(began, days, hols)
                        if floor and t["end"] < floor:
                            t["end"] = floor        # not finished, so not finished in the past
                else:
                    t["state"] = "todo"
                    if floor:
                        start = max(start, floor)   # not started, so not started in the past
                    t["start"], t["end"] = start, add_business_days(start, days, hols)
            state[wbs] = "done"
            return t[key]

        for t in tasks:
            resolve(t["wbs"])

    run(False)
    run(True)
    return tasks


def business_days_between(a, b, hols=frozenset()):
    """Working days strictly after a, up to and including b (0 if b <= a)."""
    n, d = 0, a
    while d < b:
        d += timedelta(days=1)
        if _is_workday(d, hols):
            n += 1
    return n


def slip(planned, now, hols=frozenset()):
    """Working days `now` is later than `planned` (negative when earlier)."""
    if now >= planned:
        return business_days_between(planned, now, hols)
    return -business_days_between(now, planned, hols)


def deadline_for(project_start, target_weeks, hols=frozenset()):
    """Last working day inside the target window. 'Twelve weeks' from a
    Monday start ends on the Friday of week twelve, not the following Monday."""
    d = project_start + timedelta(weeks=int(target_weeks)) - timedelta(days=1)
    while not _is_workday(d, hols):
        d -= timedelta(days=1)
    return d


def verdict(project_start, finish, target_weeks, calendar=CAL_STANDARD):
    """Compare the computed finish to the deadline, in working days.

    Dates against dates. The old check compared calendar weeks with a
    half-week tolerance, so a schedule that ran three working days past the
    deadline was reported as 'fits'.
    """
    hols = holiday_set(project_start.year, calendar=calendar)
    deadline = deadline_for(next_business_day(project_start, hols), target_weeks, hols)
    if finish <= deadline:
        return {"fits": True, "deadline": deadline,
                "days": business_days_between(finish, deadline, hols)}
    return {"fits": False, "deadline": deadline,
            "days": business_days_between(deadline, finish, hols)}


# ---------------------------------------------------------------- generation

def generate_timeline(file_bytes, pages, start_date, target_weeks=None, label_fn=None,
                      calendar=CAL_STANDARD, extra=""):
    """Returns (timeline_text, report). Text is "" when nothing could be read.

    target_weeks: optional deadline. The model sequences toward it, but is
    told to flag infeasibility rather than silently shrink task durations --
    a schedule that only fits because the AI shaved every duration is worse
    than no schedule at all."""
    user = (f"Analyze these drawings. Project start date is {start_date.strftime('%b %d, %Y')}. "
            f"Produce a chronological construction timeline broken into discrete sequential "
            f"tasks, grouped by phase, with a working-day duration and prerequisites for each.")

    hols = [d for d, _ in holidays_for_year(start_date.year, calendar)
            if d >= start_date and d.weekday() < 5]
    if hols:
        names = ", ".join(f"{d.strftime('%b %d')}" for d in hols[:8])
        user += (f"\n\nNON-WORKING DAYS: the site is shut on {names}"
                 f"{' and further dates in later years' if len(hols) > 8 else ''}. "
                 f"Account for these when sequencing; durations are in WORKING days.")
        if calendar == CAL_DC:
            user += (" This is a Washington DC jobsite, where permitted construction is "
                     "prohibited on those dates and no inspections can be scheduled.")

    if target_weeks:
        work_days = int(target_weeks) * 5
        user += (
            f"\n\nTARGET DURATION: the project must reach substantial completion within "
            f"{int(target_weeks)} weeks ({work_days} working days) of the start date.\n"
            f"Sequence and overlap trades to hit this target where it is safe and realistic "
            f"to do so -- run independent trades in parallel, and note where crew size or "
            f"shift work is what makes the date achievable.\n"
            f"CRITICAL: do NOT shorten individual task durations below what the work actually "
            f"takes just to make the arithmetic fit. If this scope cannot responsibly be built "
            f"in {int(target_weeks)} weeks, begin your response with a section headed "
            f"'SCHEDULE FEASIBILITY' stating that plainly, give your realistic minimum "
            f"duration in weeks, and name the specific constraints driving it (long-lead "
            f"items, inspection holds, cure times, trade dependencies). Then give the best "
            f"achievable schedule."
        )

    import sp_schedcheck                              # it imports this module
    import sp_schedpace                               # so does this one
    user += "\n" + sp_schedcheck.RULES_FOR_AI + sp_schedpace.PACE_FOR_AI
    # What the superintendent told it, what the sheets say in words, and the
    # scope list the draft must open with (sp_schedplan).
    user += extra or ""

    # Overview images only: a schedule is built from scope, not fine print,
    # and this keeps a 100-sheet set to a handful of calls.
    parts, report = ai.scan(
        file_bytes, pages, prompts.SCHEDULER, user, label_fn=label_fn,
        detail=False, as_json=False, batch_size=DEEP_SCAN_BATCH, temperature=0.2,
        progress_label="Building timeline",
    )
    if not parts:
        return "", report
    text, _ = ai.merge_text(
        parts, prompts.SCHEDULER,
        "These are partial construction timelines built from separate groups of sheets "
        "of ONE project. Merge them into a single chronological timeline in the same "
        "format: one sequence, grouped by phase, each task with a working-day duration "
        "and its prerequisites. Remove duplicated tasks; never drop a unique one. Where the parts "
        "begin with a section headed 'SCOPE FOUND ON THE DRAWINGS', merge those lists into one such "
        "section at the top, each item once, and keep every item."
        + "\n" + sp_schedcheck.RULES_FOR_AI + sp_schedpace.PACE_FOR_AI + (extra or ""))
    return text, report


def extract_tasks(timeline_text):
    """Free text -> structured task list. Returns (tasks, notes, error).

    error is the exception when the extraction call itself failed, so the UI
    can tell 'the AI call failed' from 'the timeline had no tasks in it'.
    """
    user = f"""Extract every task from this construction timeline into a JSON array.
Each item must have:
- "wbs": sequential integer starting at 1
- "task": short task name
- "phase": the phase heading the task sits under, or ""
- "trade": who does it, in one or two words (Framing, Plumbing, Electrical, HVAC, Masonry, Concrete, Excavation, Roofing, Drywall, Painting, Tile, Carpentry, Sitework, Inspection, General), or ""
- "work_days": duration in working days (integer, min 1)
- "predecessors": array of WBS integers it depends on (empty if none)
And, only where needed:
- "links": for a predecessor that is NOT a plain "starts after it finishes". An object keyed by that predecessor's WBS: {{"7": {{"type": "SS", "lag": 5}}}} means it starts 5 working days after task 7 STARTS (the timeline says it starts partway through, or alongside: lag 0). {{"7": {{"type": "FS", "lag": 3}}}} means it waits 3 working days after task 7 finishes (cure or drying time). Leave "links" out for every plain link.

Keep the timeline's order. Where the timeline says a task follows another, or
runs concurrently with one, encode that in predecessors -- a task with an empty
predecessors array starts on day one of the project. Two tasks that run at the
same time both list the task they follow; neither lists the other. Do not chain
a task to the one above it merely because it is next in the list. The section
headed SCOPE FOUND ON THE DRAWINGS is a list of scope, not tasks: skip it.

Output ONLY the raw JSON array.

Timeline:
{timeline_text}"""
    raw, err = ai.generate_json(
        [user],
        "You are a data extraction engine converting construction schedules into "
        "structured task lists.",
        default=None, with_error=True,
    )
    if err is not None:
        return [], [], err
    tasks, notes = normalize_tasks(raw)
    return tasks, notes, None


def build_plan(text, tasks, start_date, calendar=CAL_STANDARD, target_weeks=None,
               notes=None, source="ai"):
    """The stored form of a schedule: narrative + tasks + the inputs the dates
    were computed from. Saving the inputs is what lets a recalled schedule
    rebuild its Gantt on the SAME start date instead of whatever today is.

    source: "ai" (drafted from the drawings), "import: <file>" or "manual".
    """
    return {"text": text, "tasks": tasks, "start": start_date.isoformat(),
            "calendar": calendar, "target_weeks": int(target_weeks) if target_weeks else None,
            "notes": list(notes or []), "source": source, "status_date": None, "baseline": None}


def insert_task(tasks, line, follows=(), then=(), list_after=None):
    """Put one new line into a schedule -> (tasks renumbered, the new line's number).

    follows     numbers of the lines it comes after (its "After")
    then        numbers of the lines that now wait for it. Each has the new
                line added to what it follows, and stops following directly any
                line the new one follows: that is what "between 14 and 15"
                means. Leaving the old link as well would change nothing, but
                it would hide that the new line is in the chain.
    list_after  the number it is listed under; None lists it under the last
                line it follows, or at the end when it follows nothing.

    Every later line is renumbered and every link follows the new numbers, by
    the same door a hand edit uses (normalize_tasks)."""
    tasks = [dict(t) for t in tasks or []]
    have = {t["wbs"] for t in tasks}
    follows = [n for n in dict.fromkeys(int(n) for n in follows or ()) if n in have]
    then = [n for n in dict.fromkeys(int(n) for n in then or ()) if n in have and n not in follows]
    temp = max(have or {0}) + 1
    for t in tasks:
        if t["wbs"] in then:
            t["predecessors"] = [p for p in t.get("predecessors") or [] if p not in follows] + [temp]
    new = {"wbs": temp, "task": str(line.get("task") or "").strip(), "work_days": line.get("work_days") or 1,
           "predecessors": follows, "phase": line.get("phase") or "", "trade": line.get("trade") or "",
           "not_before": line.get("not_before") or ""}
    if list_after is None:
        list_after = max(follows) if follows else (max(have) if have else 0)
    at = next((i + 1 for i, t in enumerate(tasks) if t["wbs"] == list_after), 0 if list_after == 0 else len(tasks))
    tasks.insert(at, new)
    out, _ = normalize_tasks(tasks)
    return out, at + 1


def line_from_sentence(sentence, rows):
    """'Add two days of driveway demo after the water service' -> the pieces of
    a new line: {"task", "work_days", "follows": [line numbers], "then": [line
    numbers], "trade"}. The AI only reads the sentence against the list of
    lines; nothing is added until the superintendent has seen where it lands.
    Returns (line, error text). Line numbers that are not in the schedule are
    thrown out here, not trusted."""
    sentence = " ".join(str(sentence or "").split())[:400]
    if len(sentence) < 6:
        return None, "Say what the task is and where it goes."
    listing = "\n".join(f"{t['wbs']}. {t['task']}" + (f" [{t.get('trade')}]" if t.get("trade") else "")
                        for t in rows)[:14000]
    user = f"""A superintendent wants to add one line to a construction schedule. His words:
"{sentence}"

The schedule's lines, by number:
{listing}

Return one JSON object:
- "task": a short name for the new task, in schedule wording (e.g. "Demolish existing driveway")
- "work_days": working days it takes, an integer (1 if he did not say)
- "follows": numbers of the lines that must FINISH before it starts. Use the lines he named ("after the water service"). If he named none, the one or two lines a builder would put it after. [] only if it can start on day one.
- "then": numbers of lines he said must WAIT for the new one ("before seeding", "ahead of drywall"). [] if he named none. Never a line that is also in "follows".
- "trade": who does it, one or two words, or ""
Use only line numbers from the list. Output only the JSON object."""
    got, err = ai.generate_json([user], "You place one new task into an existing construction schedule.",
                                default=None, with_error=True)
    if err is not None or not isinstance(got, dict):
        return None, f"The AI could not be reached ({str(err)[:120] if err else 'no usable answer'}). Fill the line in by hand below."
    have = {t["wbs"] for t in rows}

    def nums(value):
        out = []
        for v in value if isinstance(value, (list, tuple)) else [value]:
            for n in re.findall(r"\d+", str(v)):
                if int(n) in have and int(n) not in out:
                    out.append(int(n))
        return out

    name = " ".join(str(got.get("task") or "").split())[:120]
    if not name:
        return None, "That did not come back as a task. Fill the line in by hand below."
    try:
        days = max(1, min(400, int(float(got.get("work_days") or 1))))
    except (TypeError, ValueError):
        days = 1
    follows = nums(got.get("follows"))
    then = [n for n in nums(got.get("then")) if n not in follows]
    return {"task": name, "work_days": days, "follows": follows, "then": then,
            "trade": " ".join(str(got.get("trade") or "").split())[:40]}, ""


def revise(plan, **changes):
    """A copy of the plan with some things changed and everything else kept --
    the update date, the baseline, where it came from."""
    out = dict(plan)
    out.update(changes)
    return out


def kept_by_hand(plan):
    """Has someone worked on this schedule? Then replacing it wholesale (a new
    AI draft, an import) needs a deliberate yes."""
    if not plan or not plan.get("tasks"):
        return False
    return bool(plan.get("status_date") or plan.get("edited")
                or str(plan.get("source") or "ai") != "ai"
                or any(t.get("actual_start") or t.get("actual_finish") for t in plan["tasks"]))


def read_plan(payload):
    """Accepts today's dict payload or a legacy bare-text timeline."""
    if not payload:
        return None
    if isinstance(payload, str):
        return {"text": payload, "tasks": None, "start": None,
                "calendar": CAL_STANDARD, "target_weeks": None, "notes": []}
    plan = dict(payload)
    plan.setdefault("calendar", CAL_STANDARD)
    plan.setdefault("notes", [])
    if plan.get("tasks") and any(not t.get("id") for t in plan["tasks"]):
        # Saved before tasks had ids. The number is as lasting as anything
        # such a schedule has, and it gives the same id on every read.
        plan["tasks"] = [dict(t, id=t.get("id") or f"t{t.get('wbs', i)}")
                         for i, t in enumerate(plan["tasks"], 1)]
    return plan


def plan_start(plan, fallback=None):
    try:
        return date.fromisoformat(plan["start"])
    except Exception:
        return fallback or date.today()


def scheduled(plan):
    """The plan's tasks with their dates worked out: the forecast in start/end,
    the plan in plan_start/plan_end, and the baseline's dates where one was
    taken (base_start/base_end)."""
    if not plan or not plan.get("tasks"):
        return []
    rows = schedule_tasks(plan_start(plan), [dict(t) for t in plan["tasks"]],
                          calendar=plan.get("calendar", CAL_STANDARD),
                          status=as_date(plan.get("status_date")))
    base = (plan.get("baseline") or {}).get("tasks") or {}
    for t in rows:
        was = base.get(t.get("id"))
        if was and as_date(was[0]) and as_date(was[1]):
            t["base_start"], t["base_end"] = as_date(was[0]), as_date(was[1])
    return rows


def take_baseline(plan, today=None):
    """The plan with today's forecast copied as its baseline."""
    rows = scheduled(plan)
    if not rows:
        return plan
    return revise(plan, baseline={
        "set": (today or date.today()).isoformat(),
        "finish": max(t["end"] for t in rows).isoformat(),
        "tasks": {t["id"]: [t["start"].isoformat(), t["end"].isoformat()] for t in rows}})


def slack(rows, hols=frozenset()):
    """{line number: working days it can slip before the finish date moves}.
    0 means the line drives the finish. Finished lines are left out.

    Worked backwards from the finish: a line may end as late as the day before
    the earliest of the lines waiting on it must start, and a line nothing
    waits on may end on the last day of the job."""
    by = {t["wbs"]: t for t in rows}
    after = {}
    for t in rows:
        for p in t.get("predecessors") or []:
            if p in by and p != t["wbs"]:
                after.setdefault(p, []).append(t["wbs"])
    if not rows:
        return {}
    finish = max(t["end"] for t in rows)

    def back(d, n):
        while n > 0:
            d -= timedelta(days=1)
            if _is_workday(d, hols):
                n -= 1
        return d

    late_start, out = {}, {}
    # A line that waits on another starts after it, so going through the lines
    # latest start first meets every waiting line before the one it waits on.
    for t in sorted(rows, key=lambda t: (t["start"], t["end"]), reverse=True):
        late_finish = finish
        length = business_days_between(t["start"], t["end"], hols)
        for s in after.get(t["wbs"], []):
            if s not in late_start:
                continue
            kind, lag = link_of(by[s], t["wbs"])
            if kind == "SS":                        # it must have STARTED in time, wherever it ends
                late_finish = min(late_finish, shift_days(shift_days(late_start[s], -lag, hols), length, hols))
            else:
                late_finish = min(late_finish, shift_days(late_start[s], -(1 + lag), hols))
        late_finish = max(late_finish, t["end"])
        late_start[t["wbs"]] = back(late_finish, business_days_between(t["start"], t["end"], hols))
        if t.get("state") != "done":
            out[t["wbs"]] = business_days_between(t["end"], late_finish, hols)
    return out


def standing(plan, today=None):
    """Where the schedule stands, counted: the dates, how far the finish has
    moved from the baseline, and what is waiting to be updated.

    to_start   not started, and its start date has gone by
    to_finish  under way, and its finish date has gone by
    Both lists are what the weekly update is for: the program cannot know a
    task started unless it is told.
    """
    rows = scheduled(plan)
    if not rows:
        return None
    today = today or date.today()
    hols = holiday_set(plan_start(plan).year, calendar=plan.get("calendar", CAL_STANDARD))
    spare = slack(rows, hols)
    for t in rows:
        t["slack"] = spare.get(t["wbs"])
    finish = max(t["end"] for t in rows)
    base = plan.get("baseline") or {}
    base_finish = as_date(base.get("finish"))
    status = as_date(plan.get("status_date"))
    return {
        "rows": rows, "hols": hols,
        "start": min(t["start"] for t in rows), "finish": finish,
        "plan_finish": max(t["plan_end"] for t in rows),
        "base_finish": base_finish, "base_set": as_date(base.get("set")),
        "moved": slip(base_finish, finish, hols) if base_finish else None,
        "status": status,
        "stale": business_days_between(status, today, hols) if status and today > status else 0,
        "done": sum(1 for t in rows if t["state"] == "done"),
        "started": sum(1 for t in rows if t["state"] == "started"),
        "todo": sum(1 for t in rows if t["state"] == "todo"),
        "to_start": [t for t in rows if t["state"] == "todo" and t["start"] < today],
        "to_finish": [t for t in rows if t["state"] == "started" and t["end"] < today],
        "cycles": sum(1 for t in rows if t.get("_cycle")),
        "driving": sum(1 for t in rows if t.get("slack") == 0),
        "unlinked": sum(1 for t in rows[1:] if not t.get("predecessors") and not t.get("not_before")
                        and t["state"] == "todo"),
    }


def duration_summary(project_start, tasks, calendar=CAL_STANDARD, status=None):
    """Actual duration of the scheduled tasks, computed in Python.

    This is the honest check on the target: the AI proposes durations and
    dependencies, but only the real date arithmetic tells you whether the
    plan lands inside the deadline.
    """
    if not tasks:
        return None
    hols = holiday_set(project_start.year, calendar=calendar)
    rows = schedule_tasks(project_start, [dict(t) for t in tasks], hols, calendar, status=status)
    first = min(t["start"] for t in rows)
    finish = max(t["end"] for t in rows)
    return {
        "start": first,
        "finish": finish,
        "calendar_days": (finish - first).days + 1,
        "work_days": business_days_between(first, finish, hols) + 1,
        "task_count": len(rows),
        "cycles": sum(1 for t in rows if t.get("_cycle")),
        "unlinked": sum(1 for t in rows[1:] if not t.get("predecessors")),
    }


def window_tasks(plan, today, days=14):
    """Tasks whose dates touch [today, today+days], plus anything that should
    already be finished. This is what the look-ahead reasons over -- real
    dates from the schedule, not the first 4,000 characters of its text."""
    rows = scheduled(plan)
    horizon = today + timedelta(days=days)
    live = [t for t in rows if t["state"] != "done"]
    active = [t for t in live if t["start"] <= horizon and t["end"] >= today]
    done_by_now = [t for t in live if t["end"] < today]        # due by now, and not marked finished
    upcoming = [t for t in live if horizon < t["start"] <= horizon + timedelta(days=14)]
    finished = sorted((t for t in rows if t["state"] == "done"), key=lambda t: t["end"])
    return {"active": active, "should_be_complete": done_by_now, "next": upcoming,
            "finished": finished, "total": len(rows)}


def _serial(d):
    """A date as the number a spreadsheet stores for it."""
    return (d - date(1899, 12, 30)).days


def done_share(t, status=None, hols=frozenset()):
    """How much of a task is done, 0 to 1, from what the schedule holds: all
    of a finished one, none of one not started, and for work under way the
    days left against the days it takes (or, with no days left given, the
    working days gone by since it started, never more than 95%)."""
    if t.get("state") == "done":
        return 1.0
    if t.get("state") != "started":
        return 0.0
    days = max(1, int(t.get("work_days", 1)))
    if t.get("remaining"):
        return round(max(0.0, min(0.95, 1 - int(t["remaining"]) / days)), 2)
    upto = status or date.today()
    gone = business_days_between(t["start"], upto, hols) + (1 if upto >= t["start"] else 0)
    return round(max(0.05, min(0.95, gone / days)), 2)


TIMELINE_MAX_DAYS = 420          # past this the chart is drawn a week to a column


def fill_gantt(project_start, tasks, calendar=CAL_STANDARD, project="", company="", status=None):
    """The schedule as a workbook, built from nothing: a task table whose
    dates are live formulas, and a bar chart drawn by conditional formatting.

    This replaces a third-party template the program used to fill in. That
    template's own terms allow private use only -- it may not be distributed
    or built into something sold -- so a copy of Site Pilot licensed to
    another contractor cannot ship it. Nothing here is taken from it.

    Start and Finish are formulas (WORKDAY over the Holidays sheet, and each
    task's Start hangs off the Finish of the tasks it follows), so changing a
    duration or the project start in the sheet moves everything after it.
    Every formula is also written with the value Python worked out, so the
    dates show in viewers that don't calculate, like a phone's mail preview.

    What has actually happened is written as plain dates, not formulas: a
    task that started on the 3rd started on the 3rd whatever the tasks before
    it say. Work not yet started still hangs off its links, and off the
    "Updated through" date when there is one, exactly as the program's own
    dates do.

    Returns (xlsx_bytes, truncated, rows_written); truncated is always False
    now -- there is no template to run out of rows.
    """
    import xlsxwriter

    hols = holiday_set(project_start.year, calendar=calendar)
    project_start = next_business_day(project_start, hols)
    rows = schedule_tasks(project_start, [dict(t) for t in tasks], hols, calendar, status=status)
    hol_rows = holiday_calendar(project_start.year, HOLIDAY_YEARS, calendar)
    hol_ref = f"Holidays!$A$2:$A${len(hol_rows) + 1}"

    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"in_memory": True})
    wb.set_properties({"title": f"{project} schedule".strip(), "company": company or "",
                       "comments": "Prepared with Site Pilot"})
    ws, hs, how = wb.add_worksheet("Schedule"), wb.add_worksheet("Holidays"), wb.add_worksheet("How to use")

    NAVY, ORANGE, INK = "#0E1B2E", "#E8590C", "#1F2937"
    f = lambda **kw: wb.add_format({"font_name": "Calibri", "font_size": 10, "valign": "vcenter", **kw})
    title = f(bold=True, font_size=16, font_color=NAVY)
    sub = f(font_size=10, font_color="#4B5563")
    label = f(bold=True, align="right", font_color="#4B5563")
    head = f(bold=True, font_color="#FFFFFF", bg_color=NAVY, border=1, border_color=NAVY, align="center", text_wrap=True)
    head_l = f(bold=True, font_color="#FFFFFF", bg_color=NAVY, border=1, border_color=NAVY)
    cell = f(border=1, border_color="#D1D5DB", font_color=INK)
    cell_c = f(border=1, border_color="#D1D5DB", font_color=INK, align="center")
    dt = f(border=1, border_color="#D1D5DB", font_color=INK, align="center", num_format="mm/dd/yy")
    yours = f(border=1, border_color="#D1D5DB", font_color=INK, align="center", bg_color="#FFF7D6")
    yours_d = f(border=1, border_color="#D1D5DB", font_color=INK, align="center", bg_color="#FFF7D6", num_format="mm/dd/yyyy")
    yours_p = f(border=1, border_color="#D1D5DB", font_color=INK, align="center", bg_color="#FFF7D6", num_format="0%")
    yours_dt = f(border=1, border_color="#D1D5DB", font_color=INK, align="center", bg_color="#FFF7D6", num_format="mm/dd/yy")
    big_d = f(bold=True, font_color=NAVY, align="center", num_format="mm/dd/yyyy")
    wk = f(bold=True, font_size=8, font_color=NAVY, num_format="mmm d")
    dy = f(font_size=7, font_color="#6B7280", align="center", num_format="d", bottom=1, bottom_color="#9CA3AF")
    grid = f(left=4, left_color="#E5E7EB")

    # ---- holidays
    hs.write_row(0, 0, ["Date", "Holiday"], head_l)
    for i, (d, name) in enumerate(hol_rows):
        hs.write_datetime(i + 1, 0, datetime(d.year, d.month, d.day), f(num_format="mm/dd/yyyy", align="left"))
        hs.write(i + 1, 1, name, f())
    hs.set_column(0, 0, 13)
    hs.set_column(1, 1, 34)

    # ---- title block
    C_WBS, C_TASK, C_AFTER, C_START, C_FIN, C_DAYS, C_CAL, C_PCT, C_GAP, C_T0 = range(10)
    R_HEAD, R0 = 5, 6                              # header row and first task row (0-based)
    last = R0 + max(1, len(rows)) - 1
    ws.merge_range(0, 0, 0, C_PCT, project or "Project schedule", title)
    ws.merge_range(1, 0, 1, C_PCT, " | ".join(x for x in (company, "Construction schedule",
                                                           CALENDAR_LABELS.get(calendar, "")) if x), sub)
    ws.write(2, C_TASK, "Project start", label)
    ws.write_datetime(2, C_START, datetime(project_start.year, project_start.month, project_start.day), yours_d)
    ws.write(3, C_TASK, "Projected finish", label)
    finish = max((t["end"] for t in rows), default=project_start)
    ws.write_formula(3, C_START, f"=MAX($E${R0 + 1}:$E${last + 1})", big_d, _serial(finish))
    ws.write(2, C_DAYS, "Yellow cells are yours to change.", sub)
    if status:
        ws.write(4, C_TASK, "Updated through", label)
        ws.write_datetime(4, C_START, datetime(status.year, status.month, status.day), yours_d)
        ws.write(4, C_DAYS, "Work not yet started is scheduled from here.", sub)
    ws.set_row(0, 24)
    after_update = f"WORKDAY($D$5-1,1,{hol_ref})"       # the first working day on or after the update
    as_dt = lambda d: datetime(d.year, d.month, d.day)

    # ---- task table
    for c, text in ((C_WBS, "#"), (C_AFTER, "After"), (C_START, "Start"), (C_FIN, "Finish"),
                    (C_DAYS, "Work days"), (C_CAL, "Cal. days"), (C_PCT, "Done")):
        ws.write(R_HEAD, c, text, head)
    ws.write(R_HEAD, C_TASK, "Task", head_l)
    ws.set_row(R_HEAD, 26)
    row_of = {t["wbs"]: R0 + i for i, t in enumerate(rows)}
    for i, t in enumerate(rows):
        r, x = R0 + i, R0 + i + 1                  # 0-based row, and the row number a formula uses
        # Only links the schedule actually honoured (a loop's closing link is not one of them)
        by_no = {q["wbs"]: q for q in rows}
        preds = [p for p in (t.get("predecessors") or [])
                 if p in row_of and p != t["wbs"]
                 and (by_no[p]["end"] < t["start"] if link_of(t, p) == ("FS", 0) else by_no[p]["start"] <= t["start"])]
        ws.write(r, C_WBS, t["wbs"], cell_c)
        ws.write(r, C_TASK, t["task"], cell)
        ws.write(r, C_AFTER, after_text(t), cell_c)
        days = max(1, int(t.get("work_days", 1)))
        share = 0
        if t["state"] == "todo":
            plain = [p for p in preds if link_of(t, p) == ("FS", 0)]
            terms = []
            if plain:
                terms.append(f"WORKDAY(MAX({','.join(f'E{row_of[p] + 1}' for p in plain)}),1,{hol_ref})")
            for p in preds:
                kind, lag = link_of(t, p)
                if (kind, lag) == ("FS", 0):
                    continue
                if kind == "SS":                    # column D is that line's start, E its finish
                    terms.append(f"WORKDAY(D{row_of[p] + 1},{lag},{hol_ref})" if lag else f"D{row_of[p] + 1}")
                elif 1 + lag:
                    terms.append(f"WORKDAY(E{row_of[p] + 1},{1 + lag},{hol_ref})")
                else:
                    terms.append(f"E{row_of[p] + 1}")
            if not terms:
                terms = [f"WORKDAY($D$3-1,1,{hol_ref})"]
            hold = as_date(t.get("not_before"))
            if hold:
                terms.append(f"WORKDAY(DATE({hold.year},{hold.month},{hold.day})-1,1,{hol_ref})")
            if status:
                terms.append(after_update)
            ws.write_formula(r, C_START, "=" + (terms[0] if len(terms) == 1 else f"MAX({','.join(terms)})"),
                             dt, _serial(t["start"]))
            ws.write_formula(r, C_FIN, f"=WORKDAY(D{x},F{x}-1,{hol_ref})", dt, _serial(t["end"]))
        else:
            ws.write_datetime(r, C_START, as_dt(t["start"]), yours_dt)
            if t["state"] == "done":
                ws.write_datetime(r, C_FIN, as_dt(t["end"]), yours_dt)
                share = 1
            else:
                left = t.get("remaining")
                if left and status:
                    ws.write_formula(r, C_FIN, f"=WORKDAY({after_update},{int(left) - 1},{hol_ref})",
                                     dt, _serial(t["end"]))
                elif left:
                    ws.write_datetime(r, C_FIN, as_dt(t["end"]), dt)
                elif status:
                    ws.write_formula(r, C_FIN, f"=MAX(WORKDAY(D{x},F{x}-1,{hol_ref}),{after_update})",
                                     dt, _serial(t["end"]))
                else:
                    ws.write_formula(r, C_FIN, f"=WORKDAY(D{x},F{x}-1,{hol_ref})", dt, _serial(t["end"]))
                share = done_share(t, status, hols)
        ws.write_number(r, C_DAYS, days, yours)
        ws.write_formula(r, C_CAL, f"=E{x}-D{x}+1", cell_c, (t["end"] - t["start"]).days + 1)
        ws.write_number(r, C_PCT, share, yours_p)

    # ---- the chart: a date across the top, bars by conditional formatting
    monday = project_start - timedelta(days=project_start.weekday())
    span = (finish - monday).days + 15
    step = 1 if span <= TIMELINE_MAX_DAYS else 7
    weeks = -(-span // 7)                           # whole weeks, rounded up
    cols = min(weeks * 7 if step == 1 else weeks, 520)
    col = lambda k: xlsxwriter.utility.xl_col_to_name(C_T0 + k)
    for k in range(cols):
        d = monday + timedelta(days=k * step)
        formula = f"=$D$3-WEEKDAY($D$3,2)+1" if k == 0 else f"={col(k - 1)}{R_HEAD + 1}+{step}"
        ws.write_formula(R_HEAD, C_T0 + k, formula, wk if step == 7 else dy, _serial(d))
        if step == 1 and d.weekday() == 0:
            # as text, so the label can run over the narrow day columns beside it
            ws.write_formula(R_HEAD - 1, C_T0 + k, f'=TEXT({col(k)}{R_HEAD + 1},"mmm d")', wk, f"{d:%b} {d.day}")
    ws.set_column(C_T0, C_T0 + cols - 1, 2.3 if step == 1 else 6.5)
    if step == 1:                                   # a faint line at the start of each week
        for k in range(0, cols, 7):
            for r in range(R0, last + 1):
                ws.write_blank(r, C_T0 + k, None, grid)
    area = f"{col(0)}{R0 + 1}:{col(cols - 1)}{last + 1}"
    c0, top, reach = col(0), R_HEAD + 1, (f"+{step - 1}" if step > 1 else "")
    x0 = R0 + 1
    ws.conditional_format(area, {"type": "formula", "format": wb.add_format({"bg_color": NAVY}),
                                 "criteria": f"=AND($H{x0}>0,{c0}${top}{reach}>=$D{x0},"
                                             f"{c0}${top}<=$D{x0}+ROUND(($E{x0}-$D{x0}+1)*$H{x0},0)-1)"})
    ws.conditional_format(area, {"type": "formula", "format": wb.add_format({"bg_color": ORANGE}),
                                 "criteria": f"=AND({c0}${top}{reach}>=$D{x0},{c0}${top}<=$E{x0})"})
    if step == 1:
        ws.conditional_format(area, {"type": "formula", "format": wb.add_format({"bg_color": "#EEF0F3"}),
                                     "criteria": f"=OR(WEEKDAY({c0}${top},2)>5,COUNTIF({hol_ref},{c0}${top})>0)"})
    ws.conditional_format(f"{col(0)}{top}:{col(cols - 1)}{last + 1}",
                          {"type": "formula", "format": wb.add_format({"left": 2, "left_color": "#C1121F"}),
                           "criteria": (f"={c0}${top}=TODAY()" if step == 1
                                        else f"=AND(TODAY()>={c0}${top},TODAY()<{c0}${top}+7)")})

    ws.set_column(C_WBS, C_WBS, 5)
    ws.set_column(C_TASK, C_TASK, 44)
    ws.set_column(C_AFTER, C_AFTER, 8)
    ws.set_column(C_START, C_FIN, 11)
    ws.set_column(C_DAYS, C_PCT, 8)
    ws.set_column(C_GAP, C_GAP, 1.2)
    ws.freeze_panes(R0, C_T0)
    ws.set_landscape()
    ws.fit_to_pages(1, 0)
    ws.repeat_rows(R_HEAD - 1, R_HEAD)
    ws.set_margins(left=0.4, right=0.4, top=0.5, bottom=0.6)
    ws.set_footer(f"&L&8{(company or '').replace('&', '&&')}&C&8Page &P of &N&R&8Prepared with Site Pilot")

    # ---- how to use it
    how.set_column(0, 0, 110)
    for i, line in enumerate([
            "How this schedule works",
            "",
            "Yellow cells are the ones to change: the project start, each task's work days, and how much of it is done.",
            "Start and Finish are worked out. A task that follows others starts the next working day after the last of them finishes.",
            "A task that has started shows the date it really started, as a plain yellow date, and a finished one its real finish. Those no longer move.",
            "If there is an Updated through date, work that has not started is scheduled from that date on.",
            "Working days skip weekends and the dates on the Holidays sheet. Add a date there and the schedule moves around it.",
            "The After column shows which tasks each one follows. It is a label: to change what a task follows, change the row numbers inside its Start formula.",
            "The bars: orange is the task, dark blue is the part marked done, grey is a weekend or holiday, the red line is today.",
            "To add a task, copy a whole row and insert it, then check its Start formula points at the right rows."]):
        how.write(i, 0, line, title if i == 0 else f(text_wrap=True))

    wb.close()
    return buf.getvalue(), False, len(rows)
