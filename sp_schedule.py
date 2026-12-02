"""Timeline generation and the schedule workbook.

DATE MATH LIVES IN PYTHON, NOT THE PROMPT. Language models are unreliable at
business-day arithmetic -- they'll cheerfully put a task start on a Saturday
or drift a chain of dependencies by days. The AI proposes task names,
durations, and dependencies; Python computes every actual date.
"""
import io
import math
import os
import re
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


def _serial(d):
    """A date as the number a spreadsheet stores for it."""
    return (d - date(1899, 12, 30)).days


TIMELINE_MAX_DAYS = 420          # past this the chart is drawn a week to a column


def fill_gantt(project_start, tasks, calendar=CAL_STANDARD, project="", company=""):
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

    Returns (xlsx_bytes, truncated, rows_written); truncated is always False
    now -- there is no template to run out of rows.
    """
    import xlsxwriter

    hols = holiday_set(project_start.year, calendar=calendar)
    project_start = next_business_day(project_start, hols)
    rows = schedule_tasks(project_start, [dict(t) for t in tasks], hols, calendar)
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
    ws.set_row(0, 24)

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
        preds = [p for p in (t.get("predecessors") or [])
                 if p in row_of and p != t["wbs"] and next(q for q in rows if q["wbs"] == p)["end"] < t["start"]]
        ws.write(r, C_WBS, t["wbs"], cell_c)
        ws.write(r, C_TASK, t["task"], cell)
        ws.write(r, C_AFTER, ", ".join(str(p) for p in t.get("predecessors") or []), cell_c)
        if preds:
            ends = ",".join(f"E{row_of[p] + 1}" for p in preds)
            ws.write_formula(r, C_START, f"=WORKDAY(MAX({ends}),1,{hol_ref})", dt, _serial(t["start"]))
        else:
            ws.write_formula(r, C_START, f"=WORKDAY($D$3-1,1,{hol_ref})", dt, _serial(t["start"]))
        ws.write_formula(r, C_FIN, f"=WORKDAY(D{x},F{x}-1,{hol_ref})", dt, _serial(t["end"]))
        ws.write_number(r, C_DAYS, max(1, int(t.get("work_days", 1))), yours)
        ws.write_formula(r, C_CAL, f"=E{x}-D{x}+1", cell_c, (t["end"] - t["start"]).days + 1)
        ws.write_number(r, C_PCT, 0, yours_p)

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
            "Working days skip weekends and the dates on the Holidays sheet. Add a date there and the schedule moves around it.",
            "The After column shows which tasks each one follows. It is a label: to change what a task follows, change the row numbers inside its Start formula.",
            "The bars: orange is the task, dark blue is the part marked done, grey is a weekend or holiday, the red line is today.",
            "To add a task, copy a whole row and insert it, then check its Start formula points at the right rows."]):
        how.write(i, 0, line, title if i == 0 else f(text_wrap=True))

    wb.close()
    return buf.getvalue(), False, len(rows)
