"""Timeline generation and Gantt template fill.

DATE MATH LIVES IN PYTHON, NOT THE PROMPT. Language models are unreliable at
business-day arithmetic -- they'll cheerfully put a task start on a Saturday
or drift a chain of dependencies by days. The AI proposes task names,
durations, and dependencies; Python computes every actual date.
"""
import io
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


def schedule_tasks(project_start, tasks, hols=None, calendar=CAL_STANDARD):
    """Computes start/end dates. Honours holidays, not just weekends --
    previously a task could start on Christmas, and a chain running through
    Thanksgiving week came out days early against the workbook's own
    WORKDAY() result."""
    if hols is None:
        hols = holiday_set(project_start.year, calendar=calendar)
    end_by_wbs = {}
    # A project whose start lands on a holiday or weekend begins the next
    # working day rather than silently counting a day nobody worked.
    project_start = next_business_day(project_start, hols)
    for t in tasks:
        preds = t.get("predecessors") or []
        pred_ends = [end_by_wbs[p] for p in preds if p in end_by_wbs]
        start = (next_business_day(max(pred_ends) + timedelta(days=1), hols)
                 if pred_ends else project_start)
        end = add_business_days(start, max(1, int(t.get("work_days", 1))), hols)
        t["start"], t["end"] = start, end
        end_by_wbs[t["wbs"]] = end
    return tasks


# ---------------------------------------------------------------- generation

def generate_timeline(file_bytes, pages, start_date, target_weeks=None, label_fn=None,
                      calendar=CAL_STANDARD):
    """target_weeks: optional deadline. The model sequences toward it, but is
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

    return ai.batched_scan(
        file_bytes, pages, prompts.SCHEDULER, user,
        batch_size=DEEP_SCAN_BATCH, label_fn=label_fn,
        progress_label="Building timeline",
    )


def duration_summary(project_start, tasks, calendar=CAL_STANDARD):
    """Actual duration of the scheduled tasks, computed in Python.

    This is the honest check on the target: the AI proposes durations and
    dependencies, but only the real date arithmetic tells you whether the
    plan lands inside the deadline.
    """
    if not tasks:
        return None
    scheduled = schedule_tasks(project_start, [dict(t) for t in tasks], calendar=calendar)
    finish = max(t["end"] for t in scheduled)
    calendar_days = (finish - project_start).days + 1
    weeks = calendar_days / 7.0
    work_days = sum(max(1, int(t.get("work_days", 1))) for t in scheduled)
    return {
        "finish": finish,
        "calendar_days": calendar_days,
        "weeks": weeks,
        "task_count": len(scheduled),
        "total_work_days": work_days,
    }


def extract_tasks(timeline_text):
    """Free text -> structured task list via JSON mode."""
    user = f"""Extract every task from this construction timeline into a JSON array.
Each item must have exactly:
- "wbs": sequential integer starting at 1
- "task": short task name
- "work_days": duration in working days (integer, min 1)
- "predecessors": array of WBS integers it depends on (empty if none)

Output ONLY the raw JSON array.

Timeline:
{timeline_text}"""
    return ai.generate_json(
        [user],
        "You are a data extraction engine converting construction schedules into structured task lists.",
        default=[],
    )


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
    wb = openpyxl.load_workbook(GANTT_TEMPLATE_PATH)
    ws = wb["GanttChart"]

    hols = holiday_set(project_start.year, calendar=calendar)
    _write_holidays(wb, project_start.year, calendar=calendar)

    project_start = next_business_day(project_start, hols)
    ws["G6"] = project_start

    scheduled = schedule_tasks(project_start, tasks, hols, calendar)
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
