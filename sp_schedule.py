"""Timeline generation and Gantt template fill.

DATE MATH LIVES IN PYTHON, NOT THE PROMPT. Language models are unreliable at
business-day arithmetic -- they'll cheerfully put a task start on a Saturday
or drift a chain of dependencies by days. The AI proposes task names,
durations, and dependencies; Python computes every actual date.
"""
import io
import math
import os
import re
from datetime import date, timedelta

import openpyxl

import sp_ai as ai
import sp_prompts as prompts
from sp_config import (GANTT_TEMPLATE_PATH, GANTT_TASK_START_ROW,
                    GANTT_MAX_TASK_ROWS, DEEP_SCAN_BATCH, HOLIDAY_YEARS)


# ----------------------------------------------------------------- holidays
# ONE source of truth, used both by the Python date math below and by the
# Holidays sheet written into the workbook. They have to agree: Python writes
# each task's Start, and the template's WORKDAY() computes End from it against
# the `holidays` named range. If the two lists differ, the dates on screen and
# the dates in the file quietly diverge.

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
    """Mirrors the template's WORKDAY(start, work_days-1, holidays)."""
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


def normalize_tasks(raw):
    """Whatever the model returned -> a clean task list. Returns (tasks, notes).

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
        staged.append({"old": own[0] if own else None, "task": name[:120],
                       "work_days": max(1, int(math.ceil(days))),
                       "phase": str(r.get("phase") or "").strip()[:60],
                       "preds_raw": ints(r.get("predecessors"))})

    # Renumber 1..n in list order and carry predecessors across the renumbering
    remap = {}
    for i, t in enumerate(staged, 1):
        if t["old"] is not None and t["old"] not in remap:
            remap[t["old"]] = i
    tasks, dropped = [], 0
    for i, t in enumerate(staged, 1):
        preds = []
        for p in t["preds_raw"]:
            new = remap.get(p)
            if new is None or new == i:
                dropped += 1
            elif new not in preds:
                preds.append(new)
        tasks.append({"wbs": i, "task": t["task"], "work_days": t["work_days"],
                      "phase": t["phase"], "predecessors": preds})
    if dropped:
        notes.append(f"{dropped} predecessor link(s) pointed at a task that isn't in the "
                     f"list and were dropped — check the sequence around them.")
    return tasks, notes


def schedule_tasks(project_start, tasks, hols=None, calendar=CAL_STANDARD):
    """Computes start/end for every task from durations and predecessors.

    Resolves in DEPENDENCY order, not list order. Walking the list top to
    bottom meant a task listed before its predecessor was scheduled as if it
    had none -- it started on day one, and nothing said so. A circular chain
    can't be scheduled at all; the link that closes the loop is ignored and
    counted in the returned tasks' "_cycle" flag so the caller can warn.
    """
    if hols is None:
        hols = holiday_set(project_start.year, calendar=calendar)
    # A project whose start lands on a holiday or weekend begins the next
    # working day rather than silently counting a day nobody worked.
    project_start = next_business_day(project_start, hols)

    by_wbs = {t["wbs"]: t for t in tasks}
    end, state = {}, {}

    def resolve(wbs):
        if wbs in end:
            return end[wbs]
        t = by_wbs[wbs]
        state[wbs] = "open"
        pred_ends = []
        for p in t.get("predecessors") or []:
            if p not in by_wbs or p == wbs:
                continue
            if state.get(p) == "open":          # closes a loop
                t["_cycle"] = True
                continue
            pred_ends.append(resolve(p))
        start = (next_business_day(max(pred_ends) + timedelta(days=1), hols)
                 if pred_ends else project_start)
        t["start"] = start
        t["end"] = add_business_days(start, max(1, int(t.get("work_days", 1))), hols)
        state[wbs] = "done"
        end[wbs] = t["end"]
        return t["end"]

    for t in tasks:
        resolve(t["wbs"])
    return tasks


def business_days_between(a, b, hols=frozenset()):
    """Working days strictly after a, up to and including b (0 if b <= a)."""
    n, d = 0, a
    while d < b:
        d += timedelta(days=1)
        if _is_workday(d, hols):
            n += 1
    return n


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
                      calendar=CAL_STANDARD):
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
        "and its prerequisites. Remove duplicated tasks; never drop a unique one.")
    return text, report


def extract_tasks(timeline_text):
    """Free text -> structured task list. Returns (tasks, notes, error).

    error is the exception when the extraction call itself failed, so the UI
    can tell 'the AI call failed' from 'the timeline had no tasks in it'.
    """
    user = f"""Extract every task from this construction timeline into a JSON array.
Each item must have exactly:
- "wbs": sequential integer starting at 1
- "task": short task name
- "phase": the phase heading the task sits under, or ""
- "work_days": duration in working days (integer, min 1)
- "predecessors": array of WBS integers it depends on (empty if none)

Keep the timeline's order. Where the timeline says a task follows another, or
runs concurrently with one, encode that in predecessors -- a task with an empty
predecessors array starts on day one of the project.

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
               notes=None):
    """The stored form of a timeline: narrative + tasks + the inputs the dates
    were computed from. Saving the inputs is what lets a recalled schedule
    rebuild its Gantt on the SAME start date instead of whatever today is."""
    return {"text": text, "tasks": tasks, "start": start_date.isoformat(),
            "calendar": calendar, "target_weeks": int(target_weeks) if target_weeks else None,
            "notes": list(notes or [])}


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
    return plan


def plan_start(plan, fallback=None):
    try:
        return date.fromisoformat(plan["start"])
    except Exception:
        return fallback or date.today()


def scheduled(plan):
    """Tasks with start/end dates computed for the plan's own start/calendar."""
    if not plan or not plan.get("tasks"):
        return []
    return schedule_tasks(plan_start(plan), [dict(t) for t in plan["tasks"]],
                          calendar=plan.get("calendar", CAL_STANDARD))


def duration_summary(project_start, tasks, calendar=CAL_STANDARD):
    """Actual duration of the scheduled tasks, computed in Python.

    This is the honest check on the target: the AI proposes durations and
    dependencies, but only the real date arithmetic tells you whether the
    plan lands inside the deadline.
    """
    if not tasks:
        return None
    hols = holiday_set(project_start.year, calendar=calendar)
    rows = schedule_tasks(project_start, [dict(t) for t in tasks], hols, calendar)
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
    active = [t for t in rows if t["start"] <= horizon and t["end"] >= today]
    done_by_now = [t for t in rows if t["end"] < today]
    upcoming = [t for t in rows if horizon < t["start"] <= horizon + timedelta(days=14)]
    return {"active": active, "should_be_complete": done_by_now, "next": upcoming,
            "total": len(rows)}


def _write_holidays(wb, first_year, years=HOLIDAY_YEARS, calendar=CAL_STANDARD):
    """Rewrite the workbook's Holidays sheet for the project's own years.

    The shipped template listed 2012-2022 -- every date in the past, so
    WORKDAY() excluded nothing and the exported schedule treated Christmas
    and July 4th as ordinary work days. The `holidays` named range is an
    OFFSET that runs from A11 down to the last populated cell, so old rows
    below the new ones would still be picked up; they are cleared.
    """
    ws = wb["Holidays"]
    for row in range(11, max(ws.max_row, 11) + 1):
        ws.cell(row=row, column=1).value = None
        ws.cell(row=row, column=2).value = None

    for i, (d, name) in enumerate(holiday_calendar(first_year, years, calendar)):
        cell = ws.cell(row=11 + i, column=1)
        cell.value = d
        cell.number_format = "mm/dd/yyyy"
        ws.cell(row=11 + i, column=2).value = name


def fill_gantt(project_start, tasks, calendar=CAL_STANDARD):
    """Writes only the plain input cells of the Vertex42 template; every
    locked formula (End, Cal Days, Days Done/Left) is left untouched so the
    workbook behaves exactly as the original does.

    Returns (xlsx_bytes, truncated_flag, rows_written) -- the caller needs
    the count so it can say how many tasks were left out, and so the duration
    summary describes the file rather than the full task list.
    """
    # Resolve beside this file, not the working directory
    template = GANTT_TEMPLATE_PATH if os.path.isabs(GANTT_TEMPLATE_PATH) else \
        os.path.join(os.path.dirname(os.path.abspath(__file__)), GANTT_TEMPLATE_PATH)
    wb = openpyxl.load_workbook(template)
    ws = wb["GanttChart"]

    hols = holiday_set(project_start.year, calendar=calendar)
    _write_holidays(wb, project_start.year, calendar=calendar)

    project_start = next_business_day(project_start, hols)
    ws["G6"] = project_start

    scheduled = schedule_tasks(project_start, [dict(t) for t in tasks], hols, calendar)
    truncated = len(scheduled) > GANTT_MAX_TASK_ROWS
    scheduled = scheduled[:GANTT_MAX_TASK_ROWS]

    for i in range(GANTT_MAX_TASK_ROWS):
        row = GANTT_TASK_START_ROW + i
        if i < len(scheduled):
            t = scheduled[i]
            ws.cell(row=row, column=1).value = t["wbs"]
            ws.cell(row=row, column=2).value = t["task"]
            ws.cell(row=row, column=4).value = ",".join(str(p) for p in t.get("predecessors", [])) or None
            ws.cell(row=row, column=7).value = t["start"]
            ws.cell(row=row, column=9).value = max(1, int(t.get("work_days", 1)))
            ws.cell(row=row, column=10).value = 0
        else:
            # openpyxl treats .cell(value=None) as a no-op, so clear via .value
            for col in (1, 2, 4, 7, 9, 10):
                ws.cell(row=row, column=col).value = None

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue(), truncated, len(scheduled)
