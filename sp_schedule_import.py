"""Bringing in a schedule that already exists.

Most jobs already have a schedule somewhere -- Microsoft Project, a P6
printout saved to Excel, Smartsheet, somebody's spreadsheet. Retyping it is
the reason people don't keep one here, so this reads the common forms:

  .xlsx / .csv   any table with a task-name column and at least one of start,
                 finish, duration or predecessors. The header row is found by
                 its words, wherever it sits, so a title block above the table
                 is fine. This also reads the workbook Site Pilot exports.
  .xml           Microsoft Project's XML (File > Save As > XML Format).

WHAT IS KEPT, AND HOW. This program's schedule knows one kind of link --
"starts after that one finishes" -- and one calendar, Monday to Friday less
the holidays. A real schedule can hold more than that (start-to-start links,
lags, six-day weeks). Rather than pretend, the import holds on to the DATES:

  * a link is kept only if the file's own dates agree with it (the task
    starts after the one before it finishes). A start-to-start link, a lag
    or an overlap is not kept as a link;
  * any task whose date the kept links don't explain gets that date as its
    "not before", so it lands where the file had it;
  * every count of what was dropped or held is reported, in words.

So on the day it is imported the schedule reads as the file did, and from
then on a slip pushes whatever is linked behind it.

Nothing here calls the AI.
"""
import csv
import io
import math
import re
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta

import sp_schedule as schedule

MAX_ROWS, MAX_COLS = 3000, 60

# What a column heading may be called, most trusted name first.
ALIASES = {
    "name": ["task name", "task", "name", "activity name", "activity", "activity description",
             "description", "task description", "item", "work item", "scope", "title"],
    "key": ["id", "activity id", "task id", "#", "no", "no.", "line", "item #", "item no", "row",
            "wbs", "unique id"],
    "start": ["start", "start date", "planned start", "scheduled start", "early start", "begin",
              "start_date", "current start"],
    "finish": ["finish", "finish date", "end", "end date", "planned finish", "scheduled finish",
               "early finish", "end_date", "current finish", "complete by"],
    "days": ["duration", "work days", "working days", "workdays", "days", "dur", "original duration",
             "duration (days)", "planned duration"],
    "links": ["predecessors", "predecessor", "after", "pred", "preds", "depends on", "dependencies",
              "dependency", "follows"],
    "pct": ["% complete", "percent complete", "% done", "% comp", "pct complete", "% work complete",
            "complete", "done", "progress", "pct", "%"],
    "a_start": ["actual start", "act start", "actual start date", "started"],
    "a_finish": ["actual finish", "actual end", "act finish", "actual finish date", "finished"],
    "phase": ["phase", "section", "area", "group", "stage", "wbs name", "category", "division"],
    "trade": ["trade", "resource names", "resource name", "resources", "resource", "subcontractor",
              "sub", "responsible", "assigned to", "company", "crew", "contractor", "by"],
    "summary": ["summary", "is summary"],
    "level": ["outline level", "level", "indent"],
}
_LOOKUP = {alias: field for field, names in ALIASES.items() for alias in names}
_RANK = {alias: i for names in ALIASES.values() for i, alias in enumerate(names)}


class NotASchedule(ValueError):
    """The file was read, but no schedule could be found in it. The message is for the user."""


# ------------------------------------------------------------ reading cells

def _head(value):
    return re.sub(r"\s+", " ", str(value if value is not None else "").strip().lower()).rstrip(":").strip()


def _to_date(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not text or text.lower() in ("na", "n/a", "nat", "none", "-", "tbd"):
        return None
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}.*", text):
        try:
            return date.fromisoformat(text[:10])
        except ValueError:
            return None
    text = re.sub(r"^(mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)[a-z]*[,.]?\s+", "", text, flags=re.I)
    text = re.sub(r"\s+\d{1,2}:\d{2}(:\d{2})?\s*([ap]m)?$", "", text, flags=re.I)      # a time of day
    for fmt in ("%m/%d/%Y", "%m/%d/%y", "%m-%d-%Y", "%m-%d-%y", "%B %d, %Y", "%b %d, %Y", "%d %B %Y",
                "%d %b %Y", "%d-%b-%y", "%d-%b-%Y", "%b %d %Y", "%B %d %Y", "%Y/%m/%d", "%m.%d.%Y", "%m.%d.%y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _to_days(value):
    """-> (working days or None, was it a zero-length milestone)."""
    if value is None or isinstance(value, bool):
        return None, False
    if isinstance(value, (int, float)):
        if value != value:
            return None, False
        return max(1, int(math.ceil(float(value)))), float(value) == 0
    text = str(value).strip().lower().replace("?", "")
    m = re.match(r"^(\d+(?:\.\d+)?)\s*([a-z]*)", text)
    if not m:
        return None, False
    n, unit = float(m.group(1)), m.group(2).lstrip("e")          # "edays" = elapsed days
    if unit.startswith("w"):
        n *= 5
    elif unit.startswith("mo"):
        n *= 20
    elif unit.startswith("h"):
        n /= 8
    elif unit.startswith("mi"):
        n /= 480
    return max(1, int(math.ceil(n))), n == 0


def _key(value):
    if value is None:
        return ""
    if isinstance(value, float) and value == int(value):
        value = int(value)
    return str(value).strip()


def _to_links(value):
    """'3, 5FS+2d; 7SS' -> [(key, kind, has_lag)]"""
    out = []
    for token in re.split(r"[,;]", _key(value)):
        token = token.strip()
        if not token:
            continue
        m = re.match(r"^(.+?)\s*(FS|SS|FF|SF)?\s*([+-]\s*\d+(?:\.\d+)?\s*[a-z%]*)?$", token, flags=re.I)
        key, kind, lag = (m.group(1).strip(), (m.group(2) or "FS").upper(), m.group(3)) if m else (token, "FS", None)
        if re.fullmatch(r"\d+\.0", key):
            key = key[:-2]
        lagged = bool(lag) and bool(re.search(r"[1-9]", lag))
        out.append((key, kind, lagged))
    return out


def _to_share(value):
    """A 'percent complete' cell -> 0..1, or None."""
    if value is None or isinstance(value, bool):
        return 1.0 if value is True else None
    if isinstance(value, (int, float)):
        if value != value:
            return None
        v = float(value)
        return max(0.0, min(1.0, v if v <= 1 else v / 100))
    text = str(value).strip().lower()
    if text in ("yes", "y", "done", "complete", "completed", "x", "✓"):
        return 1.0
    m = re.match(r"^(\d+(?:\.\d+)?)\s*(%?)", text)
    if not m:
        return None
    v = float(m.group(1))
    return max(0.0, min(1.0, v / 100 if (m.group(2) or v > 1) else v))


# ----------------------------------------------------------- finding the table

def _columns(row):
    """{field: column index} for one row read as a header, best-named column winning."""
    found = {}
    for c, cell in enumerate(row[:MAX_COLS]):
        alias = _head(cell)
        field = _LOOKUP.get(alias)
        if field and (field not in found or _RANK[alias] < found[field][1]):
            found[field] = (c, _RANK[alias])
    return {f: c for f, (c, _) in found.items()}


def _find_header(rows):
    best = None
    for r, row in enumerate(rows[:40]):
        cols = _columns(row)
        if "name" not in cols or len(cols) < 2:
            continue
        if not ({"start", "finish", "days", "links"} & set(cols)):
            continue
        if best is None or len(cols) > len(best[1]):
            best = (r, cols)
    return best


def _table_rows(rows):
    found = _find_header(rows)
    if not found:
        return None
    at, cols = found
    get = lambda row, f: row[cols[f]] if f in cols and cols[f] < len(row) else None
    out = []
    for row in rows[at + 1: at + 1 + MAX_ROWS]:
        name = str(get(row, "name") or "").strip()
        if not name:
            continue
        n = len(out) + 1                        # with no ID column, links count the task rows
        days, milestone = _to_days(get(row, "days"))
        try:
            level = int(float(get(row, "level"))) if get(row, "level") not in (None, "") else None
        except (TypeError, ValueError):
            level = None
        out.append({"key": _key(get(row, "key")) or str(n), "name": name,
                    "start": _to_date(get(row, "start")), "finish": _to_date(get(row, "finish")),
                    "days": days, "milestone": milestone, "links": _to_links(get(row, "links")),
                    "pct": _to_share(get(row, "pct")),
                    "a_start": _to_date(get(row, "a_start")), "a_finish": _to_date(get(row, "a_finish")),
                    "phase": str(get(row, "phase") or "").strip(), "trade": str(get(row, "trade") or "").strip(),
                    "summary": _head(get(row, "summary")) in ("yes", "y", "true", "1"), "level": level})
    # An outline with no "summary" column: a row is a heading if the next one sits deeper.
    for a, b in zip(out, out[1:]):
        if a["level"] is not None and b["level"] is not None and b["level"] > a["level"]:
            a["summary"] = True
    # Headings become the phase of what sits under them.
    phase = ""
    for row in out:
        if row["summary"]:
            phase = row["name"]
        elif not row["phase"]:
            row["phase"] = phase if any(r["summary"] for r in out) else ""
    return out


def _read_xlsx(data):
    import openpyxl
    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True)
    except Exception as e:
        raise NotASchedule(f"That workbook couldn't be opened ({type(e).__name__}). "
                           f"If it's an older .xls file, save it as .xlsx or .csv first.")
    try:
        for ws in wb.worksheets:
            rows = []
            for row in ws.iter_rows(max_row=MAX_ROWS + 40, max_col=MAX_COLS, values_only=True):
                rows.append(list(row))
            found = _table_rows(rows)
            if found:
                return found
    finally:
        wb.close()
    return None


def _read_csv(data):
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    sample = text[:4000]
    delim = max(",;\t|", key=sample.count)
    rows = [row for row in csv.reader(io.StringIO(text), delimiter=delim)]
    return _table_rows([[c if c.strip() else None for c in row] for row in rows])


def _read_project_xml(data):
    try:
        root = ET.fromstring(data)
    except ET.ParseError as e:
        raise NotASchedule(f"That XML file couldn't be read ({e}).")
    ns = root.tag.split("}")[0] + "}" if root.tag.startswith("{") else ""
    tasks = root.find(f"{ns}Tasks")
    if tasks is None:
        raise NotASchedule("That XML file isn't a Microsoft Project schedule (it has no task list). "
                           "In Project use File > Save As and choose XML Format.")
    people = {}
    for r in root.findall(f"{ns}Resources/{ns}Resource"):
        if (r.findtext(f"{ns}Name") or "").strip():
            people[(r.findtext(f"{ns}UID") or "").strip()] = r.findtext(f"{ns}Name").strip()
    crew = {}
    for a in root.findall(f"{ns}Assignments/{ns}Assignment"):
        who = people.get((a.findtext(f"{ns}ResourceUID") or "").strip())
        if who:
            crew.setdefault((a.findtext(f"{ns}TaskUID") or "").strip(), []).append(who)
    out, heads = [], {}
    kinds = {"0": "FF", "1": "FS", "2": "SF", "3": "SS"}
    for t in tasks.findall(f"{ns}Task"):
        get = lambda tag: (t.findtext(f"{ns}{tag}") or "").strip()
        uid, name = get("UID"), get("Name")
        if not name or uid == "0" or get("IsNull") == "1":
            continue
        try:
            level = int(get("OutlineLevel") or 1)
        except ValueError:
            level = 1
        summary = get("Summary") == "1"
        if summary:
            heads[level] = name
            for deeper in [k for k in heads if k > level]:
                del heads[deeper]
        links = []
        for link in t.findall(f"{ns}PredecessorLink"):
            lag = (link.findtext(f"{ns}LinkLag") or "0").strip()
            links.append(((link.findtext(f"{ns}PredecessorUID") or "").strip(),
                          kinds.get((link.findtext(f"{ns}Type") or "1").strip(), "FS"),
                          lag not in ("", "0")))
        try:
            pct = float(get("PercentComplete")) / 100 if get("PercentComplete") else None
        except ValueError:
            pct = None
        out.append({"key": uid, "name": name, "start": _to_date(get("Start")), "finish": _to_date(get("Finish")),
                    "days": None, "milestone": get("Milestone") == "1", "links": links, "pct": pct,
                    "a_start": _to_date(get("ActualStart")), "a_finish": _to_date(get("ActualFinish")),
                    "phase": heads.get(level - 1, "") if not summary else "",
                    "trade": ", ".join(dict.fromkeys(crew.get(uid, []))), "summary": summary, "level": level})
    return out


# ------------------------------------------------------------ making the plan

def _build(found, today, calendar):
    """Rows read from a file -> (tasks, project start, notes, any actual dates)."""
    rows = [r for r in found if not r["summary"]]
    headings = len(found) - len(rows)
    if not rows:
        raise NotASchedule("The file has a task table, but every row in it is a heading with nothing under it.")
    notes = []
    dated = [r["start"] for r in rows if r["start"]]
    start = min(dated) if dated else today
    hols = schedule.holiday_set(start.year, calendar=calendar)
    start = schedule.next_business_day(start, hols)
    off_calendar = 0

    for r in rows:
        s, f = r["start"], r["finish"]
        if s and not schedule._is_workday(s, hols) or f and not schedule._is_workday(f, hols):
            off_calendar += 1
        r["s"] = schedule.next_business_day(s, hols) if s else None
        if r["s"] and f:
            r["n"] = schedule.business_days_between(r["s"], max(f, r["s"]), hols) + 1
        else:
            r["n"] = r["days"] or 1
        r["f"] = schedule.add_business_days(r["s"], r["n"], hols) if r["s"] else None

    # Links the file's own dates agree with
    where = {}
    for i, r in enumerate(rows):
        where.setdefault(r["key"], i)
    missing = other_kind = overlap = 0
    for i, r in enumerate(rows):
        r["after"] = []
        for key, kind, lagged in r["links"]:
            j = where.get(key)
            if j is None or j == i:
                missing += j is None
                continue
            p = rows[j]
            if kind != "FS" or lagged:
                other_kind += 1
                if not (r["s"] and p["f"]):
                    continue                    # no dates to fall back on, and not a link we can model
                if r["s"] > p["f"]:
                    r["after"].append(j)        # the dates still say "after", so keep that much
                continue
            if r["s"] and p["f"] and r["s"] <= p["f"]:
                overlap += 1
                continue
            r["after"].append(j)

    # Any date the kept links don't explain is held as "not before"
    held, state = 0, {}

    def settle(i):
        r = rows[i]
        if state.get(i) == "done":
            return r["end"]
        state[i] = "open"
        ends = [settle(j) for j in r["after"] if state.get(j) != "open"]
        r["after"] = [j for j in r["after"] if state.get(j) == "done"]
        begin = (schedule.next_business_day(max(ends) + timedelta(days=1), hols) if ends else start)
        r["hold"] = ""
        if r["s"] and r["s"] > begin:
            r["hold"], begin = r["s"].isoformat(), r["s"]
        r["end"] = schedule.add_business_days(begin, r["n"], hols)
        state[i] = "done"
        return r["end"]

    for i in range(len(rows)):
        settle(i)
    held = sum(1 for r in rows if r["hold"] and r["after"])

    # What has already happened
    actuals = False
    raw = []
    for i, r in enumerate(rows):
        began, ended, left = r["a_start"], r["a_finish"], None
        share = r["pct"]
        if not began and not ended and share is not None and r["s"]:
            if share >= 1:
                began, ended = r["s"], max(r["f"], r["s"])
            elif share > 0 and r["s"] <= today:
                began, left = r["s"], max(1, int(round(r["n"] * (1 - share))))
        if ended and not began and r["s"] and r["s"] <= ended:
            began = r["s"]
        if began and began > today:
            began = ended = None                # an "actual" date in the future is a planned one
        if ended and ended > today:
            ended = None
        if began and not ended:
            # Days left: what gets the task to the file's own finish date. Failing
            # that (no finish, or one already gone by), the share still to do.
            floor = schedule.next_business_day(today, hols)
            if r["f"] and r["f"] >= floor:
                left = schedule.business_days_between(floor, r["f"], hols) + 1
            elif left is None and share and 0 < share < 1:
                left = max(1, int(round(r["n"] * (1 - share))))
        actuals = actuals or bool(began or ended)
        raw.append({"wbs": i + 1, "task": r["name"], "work_days": r["n"], "phase": r["phase"],
                    "trade": r["trade"], "predecessors": [j + 1 for j in r["after"]],
                    "not_before": r["hold"], "actual_start": began, "actual_finish": ended,
                    "remaining": left})
    tasks, more = schedule.normalize_tasks(raw)

    def say(n, one, many):
        if n:
            notes.append((one if n == 1 else many).format(n=n))

    say(headings, "{n} heading row was left out; its name became the phase of the tasks under it.",
        "{n} heading rows were left out; their names became the phase of the tasks under them.")
    say(sum(1 for r in rows if r["milestone"]), "{n} milestone was brought in as a one-day task.",
        "{n} milestones were brought in as one-day tasks.")
    say(other_kind, "{n} link wasn't a plain “starts after that finishes” (it was start-to-start, "
                    "finish-to-finish or had a lag). Its task keeps the date from the file instead.",
        "{n} links weren't plain “starts after that finishes” (start-to-start, finish-to-finish or "
        "with a lag). Those tasks keep the dates from the file instead.")
    say(overlap, "{n} link was left out because the file's own dates overlap it: the task starts "
                 "before the one it follows has finished.",
        "{n} links were left out because the file's own dates overlap them: the task starts before "
        "the one it follows has finished.")
    say(missing, "{n} link pointed at a task that isn't in the file and was dropped.",
        "{n} links pointed at tasks that aren't in the file and were dropped.")
    say(held, "{n} linked task starts later than its link alone would put it, so its date from the "
              "file is held as “Not before”.",
        "{n} linked tasks start later than their links alone would put them, so their dates from "
        "the file are held as “Not before”.")
    say(off_calendar, "{n} task had a date on a weekend or holiday. This schedule works Monday to "
                      "Friday, so it was moved to the next working day.",
        "{n} tasks had dates on a weekend or holiday. This schedule works Monday to Friday, so "
        "those were moved to the next working day.")
    if len(rows) > 1 and not any(r["after"] for r in rows):
        notes.append("Nothing in the file links one task to another, so every task is held at its own "
                     "date and a slip won't move anything behind it. Add links under **After** for "
                     "the tasks that really do wait on each other.")
    if not dated:
        notes.append("The file had no start dates, so the schedule starts today and runs from "
                     "the durations and links. Set the real start under Project start.")
    return tasks, start, notes + more, actuals


def read(name, data, today=None, calendar=schedule.CAL_STANDARD):
    """A schedule file -> a plan (see sp_schedule.build_plan), or NotASchedule."""
    today = today or date.today()
    ext = str(name or "").lower().rsplit(".", 1)[-1]
    if ext in ("xlsx", "xlsm"):
        found = _read_xlsx(data)
    elif ext in ("csv", "txt", "tsv"):
        found = _read_csv(data)
    elif ext == "xml":
        found = _read_project_xml(data)
    elif ext == "mpp":
        raise NotASchedule("A .mpp file can only be opened by Microsoft Project. In Project use "
                           "File > Save As and choose **XML Format** (or Excel Workbook), then bring that in.")
    elif ext == "xer":
        raise NotASchedule("A P6 .xer file can't be read here. In P6 export the activities to "
                           "Excel (with start, finish and predecessors), then bring that in.")
    elif ext == "xls":
        raise NotASchedule("Older .xls workbooks can't be read here. Open it and save it as .xlsx or .csv.")
    else:
        raise NotASchedule("Bring in an Excel workbook (.xlsx), a .csv, or a Microsoft Project XML file.")
    if not found:
        raise NotASchedule("No task table was found in that file. It needs a heading row with a "
                           "task name column (Task, Activity or Name) and at least one of Start, "
                           "Finish, Duration or Predecessors.")
    tasks, start, notes, actuals = _build(found, today, calendar)
    plan = schedule.build_plan("", tasks, start, calendar, None, notes, source=f"import: {str(name)[:60]}")
    if actuals:
        plan["status_date"] = today.isoformat()
    return plan
