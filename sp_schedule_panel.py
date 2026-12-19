"""Schedule: the job's own schedule, kept current.

A schedule drafted by the AI, or brought in from wherever the real one lives,
is only where this starts. Here it is edited like a table -- durations, what
follows what, new tasks -- and once a week it is UPDATED: what started, what
finished, how many days are left on what is under way. Every date on the page
is then worked out again (sp_schedule), and the Today page, the look-ahead
and the emails to the subs read the result.

HOW THE TABLE HOLDS ITS STATE. Streamlit's table keeps your edits as changes
on top of the rows it was given, so the rows under it must not change while
you type. They are built from the SAVED schedule and nothing else, and the
table gets a new key each time a save replaces them (`_sch_ver`). Nothing is
saved until Save is pressed: one press is one version of the schedule, and
earlier versions can be brought back.

No AI on this page.
"""
import html
import json
from datetime import date, datetime, timedelta

import os

import streamlit as st
import streamlit.components.v1 as components

import sp_ui as ui
import sp_compat as compat
import sp_jobtype as jobtype
import sp_plan as plans
import sp_lookahead as lookahead
import sp_projects as projects
import sp_schedule as schedule
import sp_schedule_import as sched_import
import sp_schedcheck as schedcheck
import sp_scheddays as scheddays
import sp_binder as binder
import sp_schedplan as schedplan
import sp_schedpace as schedpace

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
ORDER = ["#", "Task", "Standing", "Days", "After", "Start", "Finish", "Slack", "Actual start", "Actual finish",
         "Days left", "Trade", "Not before", "Phase", "Days from"]
LOCKED = ["#", "Standing", "Slack"]
_BASIS_OF = {v: k for k, v in scheddays.BASIS_LABEL.items()}

_sorter = components.declare_component(
    "sp_sorter", path=os.path.join(os.path.dirname(os.path.abspath(__file__)), "sp_sort_component"))


# ------------------------------------------------------------- the saved plan

def current_plan(pid):
    """The project's schedule as last saved (one read per session)."""
    plan = st.session_state.get("last_plan")
    if plan is None:
        plan = schedule.read_plan(projects.latest_payload(pid, "timeline"))
        st.session_state.last_plan = plan or False
    return plan or None


def store_plan(pid, plan, label):
    """Save a version of the schedule. -> "cloud", "session" or "lost"."""
    st.session_state.last_plan = plan
    st.session_state.pop("gantt_cache", None)
    st.session_state._sch_ver = st.session_state.get("_sch_ver", 0) + 1
    st.session_state._plan_sync = True          # the AI panel's start date follows (sp_ai_panel)
    return projects.save_artifact(pid, "timeline", plan, label)


def plan_label(plan, what=""):
    start = schedule.plan_start(plan)
    return ((what + " · " if what else "") + f"start {start:%m/%d/%Y}"
            + (f" · {plan['target_weeks']}wk target" if plan.get("target_weeks") else "")
            + (" · DC" if plan.get("calendar") == schedule.CAL_DC else ""))


def _say(level, text):
    st.session_state.setdefault("_sch_msgs", []).append((level, text))


def _saved(status, text):
    """Say what was done -- or, if it could not be stored (no connection, or a
    license that is now view only), say that instead of claiming it was."""
    warn = projects.save_note(status)
    if warn:
        _say("warning", warn)
    else:
        _say("success", text)


def _md(d):
    return f"{d:%a %b} {d.day}"


def _mdy(d):
    return f"{d:%b} {d.day}, {d.year}"


def _days(n):
    return f"{n} working day{'s' if abs(n) != 1 else ''}"


# -------------------------------------------------------------- the workbook

def gantt_download(proj, plan, key, label="Download Gantt (.xlsx)", primary=False, where=st):
    """The schedule workbook, built once per version of the plan and kept."""
    start = schedule.plan_start(plan)
    cal = plan.get("calendar", schedule.CAL_STANDARD)
    sig = (json.dumps(plan.get("tasks"), sort_keys=True, default=str), plan.get("start"), cal,
           plan.get("status_date"), proj.get("name"), projects.company(proj))
    cache = st.session_state.get("gantt_cache")
    if not cache or cache.get("key") != sig:
        try:
            data, _, kept = schedule.fill_gantt(start, plan["tasks"], calendar=cal,
                                                project=proj.get("name", ""),
                                                company=projects.company(proj),
                                                status=schedule.as_date(plan.get("status_date")))
            cache = {"key": sig, "data": data, "err": None}
        except Exception as e:
            cache = {"key": sig, "data": None, "err": f"{type(e).__name__}: {e}"}
        st.session_state.gantt_cache = cache
    if cache.get("err"):
        where.error(f"Gantt build failed: {cache['err']}")
        return
    where.download_button(label, cache["data"],
                          f"Schedule_{proj.get('number') or proj.get('name', 'project')}.xlsx",
                          XLSX, key=key, type="primary" if primary else "secondary", **compat.stretch())


# ------------------------------------------------------------ the bar chart

CHART_CSS = """<style>
.sch { border:1px solid rgba(128,128,128,.28); border-radius:8px; max-height:420px; overflow:auto;
       font-size:12.5px; color:var(--text-color); position:relative; }
.sch-row { display:flex; align-items:center; height:22px; border-bottom:1px solid rgba(128,128,128,.10); }
.sch-row:hover { background:rgba(128,128,128,.10); }
.sch-head { position:sticky; top:0; z-index:3; background:var(--background-color); height:24px;
            border-bottom:1px solid rgba(128,128,128,.35); font-weight:600; font-size:11px; }
.sch-name { flex:0 0 34%; min-width:120px; max-width:320px; padding:0 8px; white-space:nowrap; overflow:hidden;
            text-overflow:ellipsis; }
.sch-name b { opacity:.55; font-weight:600; margin-right:5px; }
.sch-track { flex:1 1 auto; position:relative; height:100%; min-width:260px; }
.sch-bar { position:absolute; top:5px; height:10px; border-radius:3px; background:rgba(128,128,128,.62); }
.sch-bar.done { background:#2E9E6B; } .sch-bar.started { background:var(--text-color); }
.sch-bar.due { outline:2px solid #D0021B; outline-offset:1px; }
.sch-bar.crit { box-shadow: inset 0 -3px 0 var(--text-color); }
.sch-base { position:absolute; top:17px; height:3px; border-radius:2px; background:rgba(128,128,128,.55); }
.sch-tick { position:absolute; top:0; bottom:0; border-left:1px solid rgba(128,128,128,.16); padding-left:3px;
            white-space:nowrap; opacity:.8; line-height:24px; }
.sch-today { position:absolute; top:0; bottom:0; border-left:2px solid #D0021B; z-index:2; }
.sch-stats { display:flex; flex-wrap:wrap; gap:10px 34px; margin:2px 0 8px; color:var(--text-color); }
.sch-stats div { display:flex; flex-direction:column; min-width:84px; }
.sch-stats span { font-size:12.5px; opacity:.72; }
.sch-stats b { font-size:1.55em; font-weight:500; line-height:1.25; white-space:nowrap; }
.sch-stats i { font-style:normal; } .sch-stats i.wait { color:#D0021B; }
.sch-stats em { font-style:normal; font-size:12px; border-radius:10px; padding:1px 8px; width:fit-content; }
.sch-stats em.late { background:rgba(208,2,27,.16); color:#E0495B; }
.sch-stats em.early { background:rgba(46,139,111,.2); color:#3DA886; }
.sch-key { font-size:11.5px; opacity:.75; margin:4px 2px 10px; }
.sch-key i { display:inline-block; width:14px; height:8px; border-radius:2px; margin:0 4px 0 10px; vertical-align:middle; }
</style>"""


def _chart(rows, today):
    """Every task as a bar on one time line. Drawn as plain HTML: no script,
    nothing to load, and it costs nothing on a re-run."""
    first = min([t["start"] for t in rows] + [t.get("base_start") or t["start"] for t in rows])
    last = max([t["end"] for t in rows] + [t.get("base_end") or t["end"] for t in rows])
    first -= timedelta(days=first.weekday())
    span = max(7, (last - first).days + 3)
    at = lambda d: 100.0 * (d - first).days / span
    wide = lambda a, b: max(0.5, 100.0 * ((b - a).days + 1) / span)
    weeks = span // 7 + 1
    every = 1 if weeks <= 14 else 2 if weeks <= 28 else 4 if weeks <= 60 else 8
    ticks = "".join(
        f'<div class="sch-tick" style="left:{at(first + timedelta(weeks=k)):.2f}%">'
        f'{(first + timedelta(weeks=k)):%b} {(first + timedelta(weeks=k)).day}</div>'
        for k in range(0, weeks, every))
    lines = "".join(f'<div class="sch-tick" style="left:{at(first + timedelta(weeks=k)):.2f}%"></div>'
                    for k in range(0, weeks, every))
    now = (f'<div class="sch-today" style="left:{at(today):.2f}%" title="Today"></div>'
           if first <= today <= first + timedelta(days=span) else "")
    out = ['<div class="sch">',
           f'<div class="sch-row sch-head"><div class="sch-name">Task</div>'
           f'<div class="sch-track">{ticks}{now}</div></div>']
    for t in rows:
        due = (t["state"] == "todo" and t["start"] < today) or (t["state"] == "started" and t["end"] < today)
        tip = html.escape(f"{t['task']}: {_md(t['start'])} to {_md(t['end'])}"
                          + (" (finished)" if t["state"] == "done" else " (under way)" if t["state"] == "started" else ""))
        base = ""
        if t.get("base_start"):
            base = (f'<div class="sch-base" style="left:{at(t["base_start"]):.2f}%;'
                    f'width:{wide(t["base_start"], t["base_end"]):.2f}%" title="Baseline: '
                    f'{_md(t["base_start"])} to {_md(t["base_end"])}"></div>')
        out.append(
            f'<div class="sch-row"><div class="sch-name" title="{html.escape(t["task"])}"><b>{t["wbs"]}</b>'
            f'{html.escape(t["task"])}</div><div class="sch-track">{lines}{now}'
            f'<div class="sch-bar {t["state"]}{" due" if due else ""}{" crit" if t.get("slack") == 0 else ""}" style="left:{at(t["start"]):.2f}%;'
            f'width:{wide(t["start"], t["end"]):.2f}%" title="{tip}"></div>{base}</div></div>')
    out.append("</div>")
    out.append('<div class="sch-key"><i style="background:#2E9E6B;margin-left:0"></i>finished'
               '<i style="background:var(--text-color)"></i>under way<i style="background:rgba(128,128,128,.62)"></i>'
               'not started<i style="background:transparent;outline:2px solid #D0021B"></i>waiting on an update'
               '<i style="background:rgba(128,128,128,.55);height:3px"></i>baseline'
               '<i style="background:rgba(128,128,128,.62);box-shadow:inset 0 -3px 0 #1F3A5F"></i>drives the finish'
               '<i style="background:#D0021B;width:2px;height:12px"></i>today</div>')
    return "".join(out)


# -------------------------------------------------------------- the table

def _standing(t, today, hols):
    """One short line on where a task stands, and how urgent it is."""
    late = schedule.slip(t["base_end"], t["end"], hols) if t.get("base_end") else 0
    moved = f" · {late}d later" if late > 0 else f" · {-late}d earlier" if late < 0 else ""
    if t["state"] == "done":
        return "🟢 Finished" + moved
    if t["state"] == "started":
        if t["end"] < today:
            return f"🔴 Finish was due {t['end']:%b} {t['end'].day}"
        return "🔵 Under way" + moved
    if t["start"] < today:
        return f"🔴 Start was due {t['start']:%b} {t['start'].day}"
    return ("🟠 " if late > 0 else "") + moved[3:] if moved else ""


def _rows(found, today):
    out = []
    for t in found["rows"]:
        out.append({"id": t["id"], "#": t["wbs"], "Task": t["task"], "Days": int(t["work_days"]),
                    "After": schedule.after_text(t),
                    "Start": t["start"], "Finish": t["end"],
                    "Actual start": schedule.as_date(t.get("actual_start")),
                    "Actual finish": schedule.as_date(t.get("actual_finish")),
                    "Days left": t.get("remaining"), "Standing": _standing(t, today, found["hols"]),
                    "Slack": "" if t.get("slack") is None else "Drives the finish" if t["slack"] == 0
                    else f"{t['slack']} day{'s' if t['slack'] != 1 else ''}",
                    "Trade": t.get("trade", ""), "Not before": schedule.as_date(t.get("not_before")),
                    "Days from": scheddays.BASIS_LABEL.get(t.get("basis") or "", "Estimate"),
                    "Phase": t.get("phase", "")})
    return out


def _typed(rows):
    """What a person can change in the table, as plain values, to compare and to save."""
    out = []
    for r in rows:
        name = " ".join(str(r.get("Task") or "").split())
        if not name:
            continue
        try:
            days = max(1, int(float(r.get("Days") or 1)))
        except (TypeError, ValueError):
            days = 1
        try:
            left = int(float(r.get("Days left"))) if r.get("Days left") not in (None, "") else None
        except (TypeError, ValueError):
            left = None
        out.append({"id": r.get("id") or "", "wbs": r.get("#"), "task": name, "work_days": days,
                    "predecessors": " ".join(str(r.get("After") or "").split()),
                    "actual_start": schedule.iso(r.get("Actual start")),
                    "actual_finish": schedule.iso(r.get("Actual finish")),
                    "remaining": left if left and left >= 1 else None,
                    "trade": " ".join(str(r.get("Trade") or "").split()),
                    "not_before": schedule.iso(r.get("Not before")),
                    "basis": _BASIS_OF.get(str(r.get("Days from") or ""), ""),
                    "phase": " ".join(str(r.get("Phase") or "").split())})
    return out


def _hand_dates(edited, base, hols):
    """A Start or Finish typed over the worked-out one, turned into the things
    that produce it, so the date holds and the tasks after it still follow.

      Start   becomes "Not before" that date. If the date is EARLIER than the
              tasks it follows allow, those links are what was holding it, so
              they are dropped (and that is said).
      Finish  becomes Days: the working days from its start to that date.

    Work already under way has an Actual start; its start is not a plan any
    more, so a typed Start is left alone there. -> (rows, notes)"""
    was = {r["id"]: r for r in base if r.get("id")}
    out, notes = [], []
    for row in edited:
        r = dict(row)
        b = was.get(r.get("id")) or {}
        name = str(r.get("Task") or "this task")
        s_new, f_new = schedule.as_date(r.get("Start")), schedule.as_date(r.get("Finish"))
        s_old, f_old = b.get("Start"), b.get("Finish")
        s_use = s_old
        if s_new and s_new != s_old:
            if schedule.as_date(r.get("Actual start")):
                notes.append(f"“{name}” has already started, so its Start was left as it is. "
                             f"Change **Actual start** instead.")
                r["Start"] = s_old
            else:
                r["Not before"] = s_new
                s_use = s_new
                if s_old and s_new < s_old and str(r.get("After") or "").strip():
                    notes.append(f"“{name}” starts {_md(s_new)}, before the tasks it followed "
                                 f"({r['After']}) finish, so it no longer follows them.")
                    r["After"] = ""
        if f_new and f_new != f_old:
            if s_use and f_new >= s_use:
                first = s_use if schedule._is_workday(s_use, hols) else schedule.next_business_day(s_use, hols)
                r["Days"] = max(1, schedule.business_days_between(first, f_new, hols) + 1)
            elif s_use:
                notes.append(f"“{name}”: a Finish of {_md(f_new)} is before its start, so it was ignored.")
        out.append(r)
    return out, notes


def _reorder(proj, plan, found, dirty):
    """Drag the tasks into the order you want them listed."""
    pid = proj["id"]
    rows = found["rows"]
    st.caption("Drag a task by its handle, or use the arrows. This changes the order the tasks are "
               "listed and numbered in. It does not move any dates: those come from **After**, "
               "**Start** and **Days**.")
    if dirty:
        st.caption("Save or undo the changes in the table first.")
        return
    ver = st.session_state.get("_sch_ver", 0)
    got = _sorter(items=[{"id": t["id"], "label": f"{t['task']}",
                          "sub": f"{t['start']:%b} {t['start'].day} – {t['end']:%b} {t['end'].day}"} for t in rows],
                  version=ver, key=f"sch_sort_drag_{ver}", default=None)
    now = [t["id"] for t in rows]
    want = (got or {}).get("order") if isinstance(got, dict) and (got or {}).get("version") == ver else None
    if not want or want == now or sorted(want) != sorted(now):
        return
    if st.button("Save this order", key="sch_order_save", type="primary"):
        by = {t["id"]: t for t in rows}
        tasks, _ = schedule.normalize_tasks([by[i] for i in want])
        new = schedule.revise(plan, tasks=tasks, edited=True)
        _saved(store_plan(pid, new, plan_label(new, "reordered")),
               "**Order saved.** The tasks are renumbered and the links follow the new numbers.")
        st.rerun()
    st.caption("**New order not saved yet.**")


def _save(proj, plan, typed, start, cal, through, today):
    """The table, as typed, becomes the next version of the schedule."""
    pid = proj["id"]
    for r in typed:
        for field, word in (("actual_start", "start"), ("actual_finish", "finish")):
            d = schedule.as_date(r[field])
            if d and d > today:
                _say("error", f"**Not saved.** “{r['task']}” has an actual {word} of {_mdy(d)}, which hasn't "
                              f"happened yet. Actual dates are for what has already happened.")
                return False
    tasks, notes = schedule.normalize_tasks(typed)
    if not tasks:
        _say("warning", "There's nothing to save: the table has no tasks in it.")
        return False
    happened = [d for t in tasks for d in (schedule.as_date(t["actual_start"]), schedule.as_date(t["actual_finish"])) if d]
    status = max([through] + happened).isoformat() if happened else None
    before = plan or {}
    new = schedule.revise(
        before or schedule.build_plan("", [], start, cal, source="manual"),
        tasks=tasks, start=start.isoformat(), calendar=cal, notes=notes, status_date=status, edited=True)
    said = []
    if status and not new.get("baseline"):
        # The first update fixes what "the plan" was, so there is something to measure against.
        rows = schedule.schedule_tasks(start, [dict(t) for t in tasks], calendar=cal)
        new["baseline"] = {"set": today.isoformat(), "finish": max(t["plan_end"] for t in rows).isoformat(),
                           "tasks": {t["id"]: [t["plan_start"].isoformat(), t["plan_end"].isoformat()] for t in rows}}
        said.append("This was the first update, so the planned dates were kept as the **baseline** "
                    "to measure against.")
    what = f"updated through {schedule.as_date(status):%m/%d}" if status else "edited"
    status_saved = store_plan(pid, new, plan_label(new, what))
    now = schedule.standing(new, today)
    line = f"**Saved.** {len(tasks)} tasks, finishing {_mdy(now['finish'])}"
    if now["moved"]:
        line += (f", {_days(now['moved'])} later than the baseline" if now["moved"] > 0
                 else f", {_days(-now['moved'])} ahead of the baseline")
    _saved(status_saved, line + ". " + " ".join(said))
    for n in notes:
        _say("warning", n)
    return True


def _preview(plan, typed, start, cal, through, today, found):
    """What the schedule becomes if the table is saved as it stands, worked out
    as the dates are typed. Nothing is stored: this is the answer to "what does
    that date do?" before committing to it."""
    try:
        for r in typed:
            for field in ("actual_start", "actual_finish"):
                d = schedule.as_date(r[field])
                if d and d > today:
                    return                      # Save explains this one
        tasks, _ = schedule.normalize_tasks([dict(r) for r in typed])
        if not tasks:
            return
        happened = [d for t in tasks for d in (schedule.as_date(t["actual_start"]),
                                               schedule.as_date(t["actual_finish"])) if d]
        status = max([through] + happened).isoformat() if happened else None
        import copy
        new = schedule.revise(copy.deepcopy(plan) if plan else
                              schedule.build_plan("", [], start, cal, source="manual"),
                              tasks=tasks, start=start.isoformat(), calendar=cal, notes=[],
                              status_date=status, edited=True)
        now = schedule.standing(new, today)
    except Exception:
        return
    was = {t["id"]: t for t in (found["rows"] if found else [])}
    moved = [(t, was[t["id"]]) for t in now["rows"]
             if t["id"] in was and (t["start"], t["end"]) != (was[t["id"]]["start"], was[t["id"]]["end"])]
    with st.container(border=True, key="sch_preview"):
        line = f"**If you save this:** finish {_mdy(now['finish'])}"
        if found and now["finish"] != found["finish"]:
            line += f" (now {_mdy(found['finish'])})"
        if status:
            line += f", updated through {_md(schedule.as_date(status))}"
        st.markdown(line + ".")
        if moved:
            st.markdown("\n".join(
                ["| # | Task | Start | Finish |", "|---|---|---|---|"]
                + [f"| {t['wbs']} | {t['task']} | {_md(o['start'])} → **{_md(t['start'])}** | "
                   f"{_md(o['end'])} → **{_md(t['end'])}** |" for t, o in moved[:12]]))
            if len(moved) > 12:
                st.caption(f"and {len(moved) - 12} more tasks move.")
            if status and schedule.as_date(status) == through and any(
                    o["state"] == "todo" and t["start"] > o["start"] for t, o in moved):
                st.caption(f"Work that hasn't started is scheduled from **Updated through** ({_md(through)}) "
                           f"onward. If you are entering dates from a while back, set that date to the "
                           f"day the update is good to.")
        elif found:
            st.caption("No task's dates move.")
        st.markdown(_chart(now["rows"], today), unsafe_allow_html=True)


# ------------------------------------------------------------------ import

def _import_box(proj, plan, today):
    pid = proj["id"]
    st.caption("An Excel workbook (.xlsx), a .csv, or a Microsoft Project XML file. The table needs a "
               "task name column and at least one of Start, Finish, Duration or Predecessors. "
               "From Microsoft Project: File, Save As, **XML Format**. From P6 or Smartsheet: export to Excel.")
    ver = st.session_state.get("_sch_up", 0)
    up = st.file_uploader("Schedule file", type=["xlsx", "xlsm", "csv", "xml", "txt", "tsv", "xls", "mpp", "xer"],
                          key=f"sch_file_{ver}", label_visibility="collapsed")
    if not up:
        st.session_state.pop("_sch_in", None)
        return
    data = up.getvalue()
    got = st.session_state.get("_sch_in")
    if not got or got.get("key") != (up.name, len(data)):
        cal = (plan or {}).get("calendar", schedule.CAL_STANDARD)
        try:
            got = {"key": (up.name, len(data)), "plan": sched_import.read(up.name, data, today, cal), "err": ""}
        except sched_import.NotASchedule as e:
            got = {"key": (up.name, len(data)), "plan": None, "err": str(e)}
        except Exception as e:
            got = {"key": (up.name, len(data)), "plan": None,
                   "err": f"That file couldn't be read ({type(e).__name__}: {str(e)[:120]})."}
        st.session_state._sch_in = got
    if got["err"]:
        st.error(got["err"])
        return
    new = got["plan"]
    found = schedule.standing(new, today)
    st.markdown(f"**{up.name}** — {len(new['tasks'])} tasks, {_mdy(found['start'])} to {_mdy(found['finish'])}"
                + (f" · {found['done']} finished, {found['started']} under way" if found["done"] or found["started"] else ""))
    for n in new.get("notes") or []:
        st.caption("• " + n)
    st.dataframe([{"#": t["wbs"], "Task": t["task"], "Start": t["start"], "Finish": t["end"],
                   "Days": t["work_days"], "After": schedule.after_text(t),
                   "Trade": t.get("trade", "")} for t in found["rows"]],
                 hide_index=True, height=min(300, 40 + 35 * len(found["rows"])), **compat.stretch(),
                 column_config={"Start": st.column_config.DateColumn(format="MM/DD/YYYY"),
                                "Finish": st.column_config.DateColumn(format="MM/DD/YYYY")})
    sure = True
    if plan and plan.get("tasks"):
        sure = st.checkbox("Replace the schedule this project has now", key=f"sch_in_sure_{ver}",
                           help="The current one is kept under Earlier versions and can be brought back.")
    if st.button("Use this schedule", type="primary", disabled=not sure, key=f"sch_in_go_{ver}"):
        new = dict(new, text=(plan or {}).get("text", ""))
        _saved(store_plan(pid, new, plan_label(new, f"imported {up.name[:40]}")),
               f"**{up.name} is now this project's schedule.** {len(new['tasks'])} tasks.")
        st.session_state._sch_up = ver + 1
        st.session_state.pop("_sch_in", None)
        st.rerun()


def _versions(proj, plan):
    pid = proj["id"]
    items = projects.list_artifacts(pid, "timeline")
    if len(items) < 2:
        st.caption("Every save is kept as a version. There is only the one so far.")
        return
    def name(a):
        try:
            when = datetime.fromisoformat(a.get("created", ""))
            when = f"{when:%b} {when.day}, {when:%I:%M %p}".replace(" 0", " ")
        except ValueError:
            when = "earlier"
        n = len((a.get("payload") or {}).get("tasks") or []) if isinstance(a.get("payload"), dict) else 0
        return f"{when} · {a.get('label') or 'schedule'} · {n} tasks"
    shown = items[:60]
    k = st.selectbox("Version", range(len(shown)), key=f"sch_ver_pick_{st.session_state.get('_sch_ver', 0)}",
                     format_func=lambda k: name(shown[k]) + ("" if k else "  (current)"))
    chosen = shown[k]
    if st.button("Bring this version back", key="sch_ver_go", disabled=k == 0):
        old = schedule.read_plan(chosen.get("payload"))
        if not old or not old.get("tasks"):
            st.warning("That version has no task list to bring back.")
            return
        _saved(store_plan(pid, old, plan_label(old, "brought back")),
               "**That version is the schedule again.** The one it replaced is still in the list.")
        st.rerun()


def _delete(proj, plan):
    """Throw the schedule away, every version of it, after asking."""
    pid = proj["id"]
    n = len(projects.list_artifacts(pid, "timeline"))
    st.caption("For a schedule that is wrong from the start. To undo one bad save, open the "
               "list of versions just above and bring back the one before it.")
    if not st.session_state.get("_sch_del_ask"):
        if st.button("Delete this schedule", key="sch_del"):
            st.session_state["_sch_del_ask"] = True
            st.rerun()
        return
    st.warning(f"Delete the whole schedule: {len(plan.get('tasks') or [])} tasks, the baseline and "
               f"all {n} saved version{'s' if n != 1 else ''}? This can't be undone. The look-ahead, "
               f"Today and the emails to subs will have no dates until a new schedule is brought in.")
    yes, no, _ = st.columns([1.2, 1, 3])
    if no.button("Keep it", key="sch_del_no", **compat.stretch()):
        st.session_state.pop("_sch_del_ask", None)
        st.rerun()
    if yes.button("Yes, delete it", key="sch_del_yes", type="primary", **compat.stretch()):
        st.session_state.pop("_sch_del_ask", None)
        gone, clean = projects.delete_artifacts(pid, "timeline")
        st.session_state.last_plan = False
        st.session_state.pop("gantt_cache", None)
        st.session_state._sch_ver = st.session_state.get("_sch_ver", 0) + 1
        if clean:
            _say("success", "**Schedule deleted.** Bring one in or type one below to start again.")
        else:
            _say("error", "**Not fully deleted.** A saved copy could not be removed from the cloud, so it "
                          "may come back. Check your connection and delete it again.")
        st.rerun()


# ------------------------------------------------------------------ the page

def _quantities(proj, plan, found, dirty, today):
    """Quantities in, days out (sp_scheddays). The quantities and the rates are
    the superintendent's to correct; the division is shown line by line."""
    pid = proj["id"]
    ver = st.session_state.get("_sch_ver", 0)
    Q, R = scheddays.quantities(proj), scheddays.rates(proj)
    st.caption("A duration is a quantity divided by what a crew does in a day. Fill in what you know (the cover "
               "sheet's area table has most of it; the AI fills in what it could read when it drafts). The rates "
               "are starting points from general practice, not your crews: change any of them.")
    qrows = [{"Quantity": v[0], "Amount": Q.get(k), "Unit": v[1], "Where to find it": v[2], "_k": k}
             for k, v in scheddays.QUANTITIES.items()]
    got = st.data_editor(qrows, key=f"sch_qty_{ver}", hide_index=True, column_order=["Quantity", "Amount", "Unit", "Where to find it"],
                         disabled=["Quantity", "Unit", "Where to find it"], **compat.stretch(),
                         column_config={"Amount": st.column_config.NumberColumn(min_value=0, step=1, format="%d")})
    newQ = {}
    for row, base in zip(got, qrows):
        try:
            if row.get("Amount") not in (None, "") and float(row["Amount"]) > 0:
                newQ[base["_k"]] = float(row["Amount"])
        except (TypeError, ValueError):
            pass
    newR = dict(R)
    if st.toggle("Show the rates", key=f"sch_rates_on_{ver}"):
        rrows = [{"Work": k.replace("_", " ").capitalize(), "A day": R[k], "Unit": v[1], "Crew": v[2], "_k": k}
                 for k, v in scheddays.RATES.items()]
        rg = st.data_editor(rrows, key=f"sch_rates_{ver}", hide_index=True, column_order=["Work", "A day", "Unit", "Crew"],
                            disabled=["Work", "Unit", "Crew"], **compat.stretch(),
                            column_config={"A day": st.column_config.NumberColumn(min_value=0.1, format="%.1f")})
        for row, base in zip(rg, rrows):
            try:
                if float(row.get("A day") or 0) > 0:
                    newR[base["_k"]] = float(row["A day"])
            except (TypeError, ValueError):
                pass
    if newQ != Q or newR != R:
        if st.button("Save the quantities and rates", key=f"sch_qty_save_{ver}", type="primary"):
            changed = {k: v for k, v in newR.items() if v != scheddays.RATES[k][0]}
            projects.update_project(pid, sched_qty=newQ, sched_rates=changed)
            st.session_state["_sch_qty_open"] = True
            st.rerun()
        st.caption("**Not saved yet.** The days below use what is saved.")
    if not Q:
        st.caption("No quantities yet, so there is nothing to work out.")
    else:
        worked = scheddays.from_quantities(found["rows"], Q, R)
        by = {t["wbs"]: t for t in found["rows"]}
        differ = [w for w in worked if w["days"] != w["now"] and (by[w["wbs"]].get("basis") or "") != scheddays.SUB]
        held = [w for w in worked if w["days"] != w["now"] and (by[w["wbs"]].get("basis") or "") == scheddays.SUB]
        st.dataframe([{"#": w["wbs"], "Task": w["task"], "Days now": w["now"], "From quantities": w["days"],
                       "How": w["basis"]} for w in worked], hide_index=True, **compat.stretch(),
                     height=min(460, 38 + 35 * max(1, len(worked))))
        st.caption(f"{len(worked)} lines are covered by a quantity. {len(differ)} would change."
                   + (f" {len(held)} differ but a sub has confirmed them, so they are left alone." if held else "")
                   + " Lines with no quantity behind them (inspections, cure times, orders) are not touched.")
        if differ and not dirty:
            tasks = scheddays.apply_days(plan["tasks"], {w["wbs"]: w["days"] for w in differ})
            new = schedule.revise(plan, tasks=tasks, edited=True)
            after = schedule.standing(new, today)
            moved = (after["finish"] - found["finish"]).days
            st.markdown(f"**Using these {len(differ)} durations, the finish "
                        + ("does not move." if not moved else f"moves from {_mdy(found['finish'])} to "
                           f"{_mdy(after['finish'])}, {_days(abs(moved))} {'later' if moved > 0 else 'earlier'}.") + "**")
            if st.button(f"Use these {len(differ)} durations", key=f"sch_qty_go_{ver}"):
                _saved(store_plan(pid, new, plan_label(new, f"{len(differ)} durations from quantities")),
                       f"**{len(differ)} durations set from quantities.** The finish is {_mdy(after['finish'])}.")
                st.session_state["_sch_qty_open"] = True
                st.rerun()
        elif dirty:
            st.caption("Save or undo the changes in the table first.")
    hist = {k: v for k, v in scheddays.history().items() if v["n"] >= 3}
    if hist:
        st.markdown("**Your own jobs**")
        st.caption("From actual start and finish dates recorded on the jobs in this copy: how long work took against "
                   "how long it was planned to. A ratio of 1.3 means it ran 30% over.")
        st.dataframe([{"Trade": k, "Tasks": v["n"], "Planned days": v["planned"], "Actual days": v["actual"],
                       "Actual / planned": v["ratio"]} for k, v in sorted(hist.items())], hide_index=True)


def _add_line(proj, plan, found, dirty, today):
    """Insert one line where it belongs: what it follows, what now waits for
    it, and what that does to the finish, shown before anything is saved."""
    pid = proj["id"]
    if dirty:
        st.caption("Save or undo the changes in the table first.")
        return
    rows = found["rows"]
    by = {t["wbs"]: t for t in rows}
    ver = st.session_state.get("_sch_ver", 0)
    k = lambda name: f"sch_add_{name}_{ver}"
    show = lambda n: f"{n} · {by[n]['task'][:70]}"
    # Said in a sentence, the AI fills in the boxes below. They are still his to
    # change, and nothing is added until he presses the button under them.
    c1, c2 = st.columns([4, 1], vertical_alignment="bottom")
    said = c1.text_input("Or say it in a sentence", key=k("said"), max_chars=400,
                         placeholder="e.g. Add two days of driveway demolition after the water service, before seeding")
    if c2.button("Fill in", key=k("fill"), disabled=not said.strip(), **compat.stretch()):
        with st.spinner("Placing it..."):
            line, why = schedule.line_from_sentence(said, rows)
        st.session_state["_sch_add_open"] = True
        if line:
            st.session_state[k("name")], st.session_state[k("days")] = line["task"], line["work_days"]
            st.session_state[k("follows")], st.session_state[k("then")] = line["follows"], line["then"]
            st.session_state[k("trade")] = line["trade"]
            st.session_state[k("note")] = "Filled in from your sentence. Check what it follows and what waits for it, then add it."
        else:
            st.session_state[k("note")] = why
    if st.session_state.get(k("note")):
        st.caption(st.session_state[k("note")])
    st.session_state.setdefault(k("days"), 1)
    c1, c2 = st.columns([4, 1])
    name = c1.text_input("Task", key=k("name"), max_chars=120, placeholder="e.g. Temporary work-zone fencing and play yard")
    days = c2.number_input("Working days", min_value=1, max_value=400, step=1, key=k("days"))
    follows = st.multiselect("It follows", list(by), format_func=show, key=k("follows"),
                             help="The lines that have to be finished before this one starts. Leave empty for "
                                  "something that can start on day one, or use Not before.")
    after_them = sorted({t["wbs"] for t in rows if set(t.get("predecessors") or []) & set(follows)})
    then = st.multiselect("These now wait for it", [n for n in by if n not in follows], format_func=show, key=k("then"),
                          help="Lines that cannot start until the new one is done. Each is re-linked to follow the "
                               "new line in place of the lines chosen above. Leave empty to add the line without "
                               "holding anything up.")
    if follows and after_them:
        st.caption("Following " + ("line " if len(follows) == 1 else "lines ") + ", ".join(map(str, follows))
                   + " today: " + ", ".join(f"**{n}** {by[n]['task'][:38]}" for n in after_them[:6])
                   + (f" and {len(after_them) - 6} more" if len(after_them) > 6 else "")
                   + ". Choose any of these above to put the new line between them.")
    c1, c2, c3 = st.columns(3)
    trade = c1.text_input("Trade", key=k("trade"), max_chars=40, placeholder="Who does it")
    phases = list(dict.fromkeys(t.get("phase") or "" for t in rows))
    guess = by[max(follows)].get("phase") or "" if follows else ""
    phase = c2.selectbox("Phase", phases, index=phases.index(guess) if guess in phases else 0, key=k("phase") + str(max(follows) if follows else 0))
    hold = c3.date_input("Not before (optional)", value=None, key=k("hold"), format="MM/DD/YYYY",
                         help="A date it cannot start ahead of, whatever it follows: a delivery, a permit, the owner's date.")
    if not name.strip():
        st.caption("Name the task to see where it lands.")
        return
    tasks, number = schedule.insert_task(plan["tasks"], {"task": name, "work_days": int(days), "trade": trade,
                                                        "phase": phase, "not_before": hold.isoformat() if hold else ""},
                                         follows=follows, then=then)
    new = schedule.revise(plan, tasks=tasks, edited=True)
    after = schedule.standing(new, today)
    line = next((t for t in after["rows"] if t["wbs"] == number), None)
    if not line:
        return
    loop = after["cycles"] > found["cycles"]
    moved = (after["finish"] - found["finish"]).days
    st.markdown(f"**Line {number}: {_md(line['start'])} to {_md(line['end'])}.** "
                + ("The finish does not move." if not moved else
                   f"The finish moves from {_mdy(found['finish'])} to **{_mdy(after['finish'])}**, "
                   f"{_days(abs(moved))} {'later' if moved > 0 else 'earlier'}.")
                + (f" Lines {number + 1} on are renumbered." if number <= len(rows) else ""))
    if loop:
        st.warning("That makes a loop: one of the lines that would wait for it is also one it follows, directly or "
                   "down the chain. Take it out of one of the two lists.")
    was = {f["key"] for f in schedcheck.check(found["rows"], jobtype.residential(proj))}
    fresh = [f for f in schedcheck.check(after["rows"], jobtype.residential(proj)) if f["key"] not in was]
    for f in fresh[:3]:
        st.caption(f"Sequence check, new with this line: {_LEVEL[f['level']]} {f['title']}")
    if st.button("Add the line", type="primary", key=k("go"), disabled=loop):
        _saved(store_plan(pid, new, plan_label(new, f"added line {number}")),
               f"**Line {number} added:** {name.strip()[:80]}, {_md(line['start'])} to {_md(line['end'])}.")
        st.rerun()


def _try(plan, moves, today):
    """The schedule as it would stand with some lines re-linked: (plan, standing)."""
    tasks = [dict(t) for t in plan["tasks"]]
    for s in moves:
        for t in tasks:
            if t["wbs"] == s["wbs"]:
                t["predecessors"] = [q for q in t.get("predecessors") or [] if q not in s["drop"]] + \
                                    [q for q in s["add"] if q not in (t.get("predecessors") or [])]
    new = schedule.revise(plan, tasks=tasks, edited=True)
    return new, schedule.standing(new, today)


def _target(proj, plan, found, today, after_relink, n_moves, aside):
    """The date the job has to hit, how far off the schedule is, and what
    would bring it in. The program does not shorten anything to make a date:
    it shows where the time is and what each real option buys."""
    pid = proj["id"]
    try:
        target = date.fromisoformat(str(proj.get("sched_target") or "")[:10])
    except ValueError:
        target = None
    c1, c2 = st.columns([4, 1.2], vertical_alignment="center")
    with c2.popover("Target finish" if not target else f"Target: {_md(target)}", **compat.stretch()):
        pick = st.date_input("The date the job has to be finished by", value=target, key="sch_target", format="MM/DD/YYYY")
        b1, b2 = st.columns(2)
        if b1.button("Save", key="sch_target_save", type="primary", **compat.stretch()):
            proj["sched_target"] = pick.isoformat() if pick else ""
            projects.update_project(pid, sched_target=proj["sched_target"])
            st.rerun()
        if target and b2.button("Clear", key="sch_target_clear", **compat.stretch()):
            proj["sched_target"] = ""
            projects.update_project(pid, sched_target="")
            st.rerun()
        st.caption("The AI is told this date when it drafts. It overlaps work to meet it; it does not shorten "
                   "durations to fit.")
    if not target:
        c1.caption("No target finish set. Set one to see how far the schedule is from it and what would close the gap.")
        return
    finish = found["finish"]
    over = schedule.business_days_between(target, finish, found["hols"]) if finish > target else 0
    if not over:
        early = schedule.business_days_between(finish, target, found["hols"]) if target > finish else 0
        c1.markdown(f":green[**On target.**] The schedule finishes {_mdy(finish)}"
                    + (f", {_days(early)} ahead of {_mdy(target)}." if early else ", the target date."))
        return
    lines = [f":red[**{_days(over)} past the target.**] The schedule finishes **{_mdy(finish)}**; the target is "
             f"**{_mdy(target)}** (about {round((finish - target).days / 7)} weeks)."]
    best = finish
    if after_relink:
        got = schedule.business_days_between(after_relink["finish"], finish, found["hols"]) if after_relink["finish"] < finish else 0
        lines.append(f"• **Re-link the {n_moves} line{'s' if n_moves != 1 else ''} that could start sooner** (in the Sequence check, below): "
                     + (f"finish {_mdy(after_relink['finish'])}, {_days(got)} sooner." if got else
                        "the finish does not move; other lines drive it."))
        best = min(best, after_relink["finish"])
    together = [s for s in schedcheck.roughs_together(found["rows"]) if s["key"] not in aside]
    t_plan = t_after = None
    if together:
        t_plan, t_after = _try(plan, together, today)
        if t_after and t_after["cycles"] <= found["cycles"] and t_after["finish"] < finish:
            got = schedule.business_days_between(t_after["finish"], finish, found["hols"])
            lines.append(f"• **Run the rough-ins of different trades in the same weeks** (lines "
                         f"{', '.join(str(s['wbs']) for s in together)}): on its own, finish {_mdy(t_after['finish'])}, "
                         f"{_days(got)} sooner. That is a choice about crowding the house, not a correction.")
        else:
            t_plan = None
    drivers = sorted([t for t in found["rows"] if t.get("slack") == 0 and t.get("state") != "done"],
                     key=lambda t: -int(t.get("work_days") or 0))
    if drivers:
        days = sum(int(t.get("work_days") or 0) for t in drivers)
        soft = sum(1 for t in drivers if (t.get("basis") or "estimate") == "estimate")
        lines.append(f"• **Where the time is:** {len(drivers)} lines drive the finish, {days} working days between them. "
                     f"The longest: " + "; ".join(f"line {t['wbs']} {t['task'][:38]} ({t['work_days']} d)" for t in drivers[:5])
                     + f". {soft} of the {len(drivers)} are estimates, not a sub's committed duration.")
    still = schedule.business_days_between(target, best, found["hols"]) if best > target else 0
    if after_relink and not still:
        lines.append("**Re-linking alone brings it inside the target.** Nothing has to be shortened.")
    else:
        lines.append((f"**Re-linking alone still leaves {_days(still)}.** " if after_relink else "")
                     + "What is left has to come from the driving lines: a sub committing to fewer days, a second crew, "
                       "two trades sharing the space, or moving the target. Shortening a line on paper does not build it faster.")
    c1.markdown("  \n".join(lines))
    if t_plan and c1.button(f"Run the {len(together)} rough-in{'s' if len(together) != 1 else ''} together", key="sch_together_go",
                            help="Each of these lines stops waiting for another trade's rough-in and follows what that "
                                 "trade was waiting for. The schedule as it is now is kept under Earlier versions."):
        _saved(store_plan(pid, t_plan, plan_label(t_plan, f"{len(together)} rough-ins run together")),
               f"**{len(together)} rough-in{'s' if len(together) != 1 else ''} now run together.** The finish is {_mdy(t_after['finish'])}.")
        st.session_state["_sch_chk_open"] = True
        st.rerun()


def _pace(proj, plan, found, today):
    """Pace the schedule the way a builder lays one out (sp_schedpace): what it
    would change, what that does to the finish, and one button. -> True when
    there is something on offer, so the smaller re-link offers below stand down."""
    done = st.session_state.pop("_pace_done", None)
    if done:
        with st.expander(f"Pace: the {len(done)} changes just made", expanded=False):
            st.markdown("  \n".join(f"• Line {c['wbs']} {c['task']}: {c['what']}" for c in done))
    aside = set(proj.get("sched_checked") or [])
    try:
        start = schedule.plan_start(plan)
        with_days, rep_days = schedpace.pace(plan["tasks"], start, plan.get("calendar") or schedule.CAL_STANDARD,
                                             jobtype.residential(proj), durations=True)
        links_only, rep_links = schedpace.pace(plan["tasks"], start, plan.get("calendar") or schedule.CAL_STANDARD,
                                               jobtype.residential(proj), durations=False)
    except Exception:
        return False
    if not rep_days.get("changes") or "pace" in aside:
        return False
    both = st.session_state.get("sch_pace_days", True)
    tasks, rep = (with_days, rep_days) if both or not rep_links.get("changes") else (links_only, rep_links)
    new = schedule.revise(plan, tasks=tasks, edited=True)
    after = schedule.standing(new, today)
    if not after or after["cycles"] > found["cycles"]:
        return False
    got = schedule.business_days_between(after["finish"], found["finish"], found["hols"]) if after["finish"] < found["finish"] else 0
    n = len({c["wbs"] for c in rep["changes"]})
    weeks = lambda f: f"{(f - start).days / 7:.0f} weeks"
    c_t, c_b = st.columns([6, 1.3], vertical_alignment="center")
    c_t.markdown(":green[**Pace**] · **Laid out the way a builder runs it, this schedule finishes "
                 + (f"{_mdy(after['finish'])}, {_days(got)} sooner** ({weeks(found['finish'])} down to {weeks(after['finish'])})."
                    if got else f"the same day**, with {n} line{'s' if n != 1 else ''} free to start sooner.")
                 + f"  \n{n} line{'s' if n != 1 else ''} would change. Each waits only for what physically has to be "
                   "finished first, trades that can share the house start two days apart, and the outside, the inside "
                   "and the yard run side by side. Nothing is shortened below the usual for the work.")
    if rep_links.get("changes") and len(rep_days["changes"]) > len(rep_links["changes"]):
        c_t.checkbox(f"Also bring {len(rep_days['changes']) - len(rep_links['changes'])} long duration"
                     f"{'s' if len(rep_days['changes']) - len(rep_links['changes']) != 1 else ''} back to the usual",
                     value=True, key="sch_pace_days",
                     help="A line running well past the usual for that work on a job this size is brought to the top of "
                          "the usual range. A sub's figure and days worked out from quantities are never touched.")
    if c_b.button("Pace it", key="sch_pace_go", type="primary",
                  help="Makes the changes listed. The schedule as it is now is kept under Earlier versions."):
        _saved(store_plan(proj["id"], new, plan_label(new, f"paced, {n} lines")),
               f"**Paced: {n} line{'s' if n != 1 else ''} changed.** The finish is now {_mdy(after['finish'])}.")
        st.session_state["_pace_done"] = rep["changes"]
        st.rerun()
    if c_b.button("Leave it", key="sch_pace_no"):
        projects.update_project(proj["id"], sched_checked=sorted(aside | {"pace"}))
        st.rerun()
    with st.expander(f"What pacing would change ({len(rep['changes'])})", expanded=False):
        st.markdown("  \n".join(f"• Line {c['wbs']} {c['task']}: {c['what']}" for c in rep["changes"]))
        if rep.get("held_back"):
            st.caption("Left alone because the change would have put work in a wrong order: line"
                       f"{'s' if len(rep['held_back']) != 1 else ''} {', '.join(map(str, rep['held_back']))}.")
    return True


_LEVEL = {schedcheck.FIX: ":red[**Fix**]", schedcheck.CHECK: ":orange[**Check**]", schedcheck.MISSING: ":blue[**Missing**]"}


def _sequence_check(proj, plan, found, today):
    """What the order and timing of the lines get wrong, in words (sp_schedcheck);
    what the draft found on the drawings that no line covers (sp_schedplan); and
    which lines are waiting on work they do not depend on. A check or a missing
    item the superintendent has looked into can be set aside; a wrong order
    cannot, only corrected."""
    rows = found["rows"]
    county = (proj.get("binder") or {}).get("jurisdiction")
    findings = (schedcheck.check(rows, jobtype.residential(proj), schedcheck.climate_for(county))
                + schedcheck.county_holds(rows, (binder.JURISDICTIONS.get(county) or {}).get("inspections"))
                + schedplan.coverage_findings(plan.get("scope"), rows)
                + schedcheck.occupied(rows, schedplan.facts(proj)))
    aside = set(proj.get("sched_checked") or [])
    shown = [f for f in findings if f["level"] == schedcheck.FIX or f["key"] not in aside]
    # Lines waiting on the other half of the job are untangled TOGETHER. A
    # chain that runs inside-outside-inside carries real order in its wrong
    # links (paint behind grading behind brick behind drywall): move the brick
    # alone and the paint would follow it ahead of the drywall. So every such
    # link is replaced at once, the result is tried, and it is offered only if
    # something really starts sooner.
    moves, relinked, after_all = [], None, None
    cross, taken = [], set()
    for s in schedcheck.sooner(rows) + schedcheck.site_sooner(rows):
        if s["key"] not in aside and s["wbs"] not in taken:
            cross.append(s)
            taken.add(s["wbs"])
    if cross:
        tasks = [dict(t) for t in plan["tasks"]]
        for s in cross:
            for t in tasks:
                if t["wbs"] == s["wbs"]:
                    t["predecessors"] = [q for q in t.get("predecessors") or [] if q not in s["drop"]] + s["add"]
        relinked = schedule.revise(plan, tasks=tasks, edited=True)
        after_all = schedule.standing(relinked, today)
        if after_all and after_all["cycles"] <= found["cycles"]:
            for s in cross:
                was = next(t for t in rows if t["wbs"] == s["wbs"])
                now = next(t for t in after_all["rows"] if t["wbs"] == s["wbs"])
                gain = (schedule.business_days_between(now["start"], was["start"], found["hols"])
                        or -schedule.business_days_between(was["start"], now["start"], found["hols"]))
                moves.append((s, gain, now))
        if not any(g >= 3 for _, g, _ in moves):
            moves = []
    _target(proj, plan, found, today, after_all if moves else None, len(moves), aside)
    hidden = len(findings) - len(shown)
    if not findings and not moves:
        return
    label = ", ".join(x for x in (schedcheck.headline(shown), f"{len(moves)} could start sooner" if moves else "") if x)
    with st.expander(f"Sequence check: {label or 'nothing left to look at'}",
                     expanded=bool(st.session_state.get("_sch_chk_open"))):
        st.caption("The order and timing of the lines, checked against how the work goes together. No AI: it reads "
                   "the task names and compares the dates, so the same schedule always gets the same answer. It "
                   "knows nothing of quantities, so it cannot say whether a duration is long enough.")
        if moves:
            sooner_by = (found["finish"] - after_all["finish"]).days
            was_bad = {f["key"] for f in findings if f["level"] == schedcheck.FIX}
            new_bad = [f for f in schedcheck.check(after_all["rows"], jobtype.residential(proj))
                       if f["level"] == schedcheck.FIX and f["key"] not in was_bad]
            c_t, c_b = st.columns([6, 1.3], vertical_alignment="center")
            c_t.markdown(":green[**Sooner**] · **" + (f"{len(moves)} lines are" if len(moves) != 1 else "1 line is")
                         + " waiting on work that does not hold it up**  \nOnce the building is dried in, the "
                         "outside (masonry, siding, gutters, stormwater, rough grading) and the inside (rough-ins "
                         "through finishes) do not depend on each other, and the yard (soil, final grading, seeding) "
                         "follows the outside of the building, not the inside. Re-linked so each waits only for "
                         "what it needs:"
                         + "".join(f"  \n• Line {s['wbs']} {s['task'] if 'task' in s else ''}".rstrip()
                                   + f" starts **{_md(now['start'])}**, "
                                   + (f"{_days(gain)} sooner" if gain > 0 else f"{_days(-gain)} later, behind the work it "
                                      f"really follows" if gain < 0 else "the same day")
                                   + f" (follows {', '.join(map(str, s['add'])) or 'its other links'} in place of "
                                     f"{', '.join(map(str, s['drop']))})." for s, gain, now in moves)
                         + "  \n" + (f"**The finish comes in by {_days(sooner_by)}, to {_mdy(after_all['finish'])}.**"
                                     if sooner_by > 0 else "The finish does not move: other lines still drive it.")
                         + "".join(f"  \n:red[It would also cause:] {f['title']}" for f in new_bad[:3]))
            if c_b.button("Re-link them", key="sch_soon_go", help="Changes what these lines follow, as listed. The "
                                                               "schedule as it is now is kept under Earlier versions."):
                _saved(store_plan(proj["id"], relinked, plan_label(relinked, f"{len(moves)} lines re-linked")),
                       f"**{len(moves)} line{'s' if len(moves) != 1 else ''} re-linked.** "
                       + (f"The finish is now {_mdy(after_all['finish'])}." if sooner_by else ""))
                st.session_state["_sch_chk_open"] = True
                st.rerun()
            if c_b.button("Leave them", key="sch_soon_no"):
                projects.update_project(proj["id"], sched_checked=sorted(aside | {s["key"] for s, _, _ in moves}))
                st.session_state["_sch_chk_open"] = True
                st.rerun()
        for f in shown:
            lines = ", ".join(str(n) for n in f["lines"][:10]) + (" ..." if len(f["lines"]) > 10 else "")
            c_t, c_b = st.columns([6, 1.3], vertical_alignment="center")
            c_t.markdown(f"{_LEVEL[f['level']]} · **{f['title']}**  \n{f['why']}"
                         + (f"  \n*Lines {lines}*" if lines else ""))
            if f["level"] != schedcheck.FIX and c_b.button("Looked into it", key=f"sch_chk_{f['key']}",
                                                            help="Sets this one aside for this job. It can be brought back."):
                projects.update_project(proj["id"], sched_checked=sorted(aside | {f["key"]}))
                st.session_state["_sch_chk_open"] = True
                st.rerun()
        if hidden or aside:
            c_t, c_b = st.columns([6, 1.3], vertical_alignment="center")
            c_t.caption(f"{len(aside)} set aside as looked into.")
            if c_b.button("Show them again", key="sch_chk_back"):
                projects.update_project(proj["id"], sched_checked=[])
                st.session_state["_sch_chk_open"] = True
                st.rerun()


def render(proj, view=None):
    """view: in the grouped layout each of the two views is a page of its own
    and says which it is; without it, a switch at the top chooses."""
    pid = proj["id"]
    today = date.today()
    plan = current_plan(pid)
    if view == "Look-ahead":
        ui.title("Look-ahead", "The next few weeks of the schedule, set against everything else the job "
                               "knows: inspections, submittals, open RFIs and holds.")
        lookahead.render(proj)
        return
    ui.title("Schedule", "The job's schedule, kept by you. Change the table and save. Once a week, fill in what "
                         "actually started and finished: everything not yet started moves to suit, and the "
                         "Today page, the look-ahead and the emails to subs follow it.")
    for level, text in st.session_state.pop("_sch_msgs", []):
        getattr(st, level, st.info)(text)
    # Two views of one schedule: the whole of it to keep, and the next few
    # weeks set against everything else the job knows.
    if ui.CLASSIC and st.radio("View", ["Schedule", "Look-ahead"], horizontal=True, key="sch_view",
                               label_visibility="collapsed") == "Look-ahead":
        lookahead.render(proj)
        return

    has = bool(plan and plan.get("tasks"))
    found = schedule.standing(plan, today) if has else None
    ver = st.session_state.get("_sch_ver", 0)

    if not has:
        if plans.has_ai():
            st.info("**No schedule yet.** Three ways to start one:\n\n"
                    "1. **Bring in the one you have** — open *Import a schedule* below.\n"
                    "2. **Have the AI draft one from the drawings** — side panel, **Plan**, **Generate Timeline**. "
                    "It lands here to be corrected.\n"
                    "3. **Type it in** — add rows to the table below and save.")
        else:
            st.info("**No schedule yet.** Two ways to start one:\n\n"
                    "1. **Bring in the one you have** — open *Import a schedule* below.\n"
                    "2. **Type it in** — add rows to the table below and save.")
        if jobtype.schedule_name(proj):
            st.caption(f"Or start from a {jobtype.schedule_name(proj)}: {len(jobtype.schedule_tasks(proj))} tasks, "
                       f"linked in building order, to cut down to this job.")
            c_a, c_b, _ = st.columns([1.4, 2.2, 3], vertical_alignment="bottom")
            t_start = c_a.date_input("Start", value=today, format="MM/DD/YYYY", key="sch_tpl_start")
            if c_b.button(f"Start from a {jobtype.schedule_name(proj)} schedule", key="sch_tpl"):
                tasks, _n = schedule.normalize_tasks(jobtype.schedule_tasks(proj))
                new = schedule.build_plan("", tasks, t_start, schedule.CAL_STANDARD, source="manual")
                _saved(store_plan(pid, new, plan_label(new, jobtype.schedule_name(proj))),
                       f"**Schedule started from the {jobtype.schedule_name(proj)}: {len(tasks)} tasks.** The durations are "
                       f"placeholders. Change them, delete what this job doesn't have, and add what it does.")
                st.rerun()
        if plan and plan.get("text") and plans.has_ai():
            st.caption("There is a written timeline from the AI with no dated tasks yet. In the side panel, "
                       "**Plan**, use **Build schedule from this timeline**.")
    else:
        waiting = found["to_start"] + found["to_finish"]
        moved = found["moved"]
        delta = ""
        if moved:
            delta = (f'<em class="{"late" if moved > 0 else "early"}">{_days(abs(moved))} '
                     f'{"later" if moved > 0 else "earlier"} than baseline</em>')
        stat = lambda label, value, extra="": f'<div><span>{label}</span><b>{value}</b>{extra}</div>'
        st.markdown(
            CHART_CSS + '<div class="sch-stats">'
            + stat("Start", f"{found['start']:%b} {found['start'].day}")
            + stat("Finish", _mdy(found["finish"]), delta)
            + stat("Finished", f"{found['done']} of {len(found['rows'])}")
            + stat("Under way", found["started"])
            + stat("Waiting on an update", f'<i class="{"wait" if waiting else ""}">{len(waiting)}</i>')
            + "</div>", unsafe_allow_html=True)
        if found["status"]:
            line = f"Updated through **{_md(found['status'])}**."
            if found["stale"] >= 5:
                line += f" That was {_days(found['stale'])} ago."
        else:
            line = "Not updated yet: these are the planned dates. Nothing moves until actual dates are saved."
        if found["base_finish"]:
            line += f" Baseline finish {_mdy(found['base_finish'])}."
        st.caption(line)
        if waiting:
            bits = []
            if found["to_start"]:
                bits.append("due to have started: " + ", ".join(f"**{t['wbs']} {t['task']}**" for t in found["to_start"][:6])
                            + (f" and {len(found['to_start']) - 6} more" if len(found["to_start"]) > 6 else ""))
            if found["to_finish"]:
                bits.append("due to have finished: " + ", ".join(f"**{t['wbs']} {t['task']}**" for t in found["to_finish"][:6])
                            + (f" and {len(found['to_finish']) - 6} more" if len(found["to_finish"]) > 6 else ""))
            st.warning("Waiting on an update — " + "; ".join(bits) + ". Fill in their **Actual start** and "
                       "**Actual finish** (or **Days left**) and save. Whatever is left blank is pushed out "
                       "from the date you update through.")
        for n in (plan.get("notes") or [])[:6]:
            st.caption("• " + n)
        if found.get("driving"):
            st.caption(f"**{found['driving']} of {len(found['rows']) - found['done']} lines still to do drive the finish** "
                       f"(the bars underlined in the chart). A day lost on one of those is a day lost at the end. "
                       f"The **Slack** column shows how far each of the others can slip.")
        how = scheddays.basis_counts(found["rows"])
        st.caption(f"Durations still to do: **{how['sub']}** confirmed by a sub, **{how['quantity']}** worked out "
                   f"from quantities, **{how['']}** estimates. Set **Days from** on a line when a sub commits to it.")
        _pace(proj, plan, found, today)
        _sequence_check(proj, plan, found, today)
        if found["cycles"]:
            st.warning(f"{found['cycles']} task(s) follow each other in a loop; the link that closes each "
                       f"loop was ignored. Check their **After** numbers.")
        if found["unlinked"] >= max(3, len(found["rows"]) // 4):
            st.caption(f"{found['unlinked']} tasks that haven't started follow nothing and have no "
                       f"“Not before” date, so they all start on day one. If that isn't the intent, the finish is optimistic.")
        st.markdown(_chart(found["rows"], today), unsafe_allow_html=True)

    base = _rows(found, today) if has else []
    dcol = lambda **kw: st.column_config.DateColumn(format="MM/DD/YYYY", width=100, **kw)
    edited = st.data_editor(
        base, key=f"sch_tbl_{ver}", hide_index=True, column_order=ORDER, num_rows="dynamic",
        height=min(720, 110 + 35 * max(3, len(base))), disabled=LOCKED, **compat.stretch(),
        column_config={
            "#": st.column_config.NumberColumn(width=46, help="A new row gets its number when you save."),
            "Task": st.column_config.TextColumn(width="medium", required=True),
            "Days": st.column_config.NumberColumn(min_value=1, max_value=400, step=1, width=62, default=1,
                                                  help="Working days: Monday to Friday, less the holidays."),
            "After": st.column_config.TextColumn(width=74, help="The numbers of the tasks this one follows, "
                                                                 "like 3, 5. It starts the working day after the last of them finishes. "
                                                                 "To run alongside a task instead: 12SS starts when line 12 starts, "
                                                                 "12SS+3 three working days into it. 12+2 waits two working days after "
                                                                 "12 finishes (cure time); 12-2 starts two days before it finishes."),
            "Start": dcol(help="Worked out from what it follows. Type a date to fix it: that sets "
                               "“Not before”, and if the date is earlier than the tasks it follows allow, "
                               "it stops following them."),
            "Finish": dcol(help="Worked out from Start and Days. Type a date and Days is changed to suit."),
            "Actual start": dcol(help="The day it really started."),
            "Actual finish": dcol(help="The day it was really done."),
            "Days left": st.column_config.NumberColumn(min_value=1, max_value=400, step=1, width=82,
                                                       help="For work under way: working days still to go, "
                                                            "counted from the date you update through."),
            "Days from": st.column_config.SelectboxColumn(width=120, options=list(scheddays.BASIS_LABEL.values()),
                                                          required=True, default="Estimate",
                                                          help="Where this line's days came from: an estimate, a figure "
                                                               "the sub gave you, or worked out from quantities. Set it "
                                                               "to Sub confirmed when a sub commits to a duration."),
            "Slack": st.column_config.TextColumn(width=118, help="Working days this line can slip before the finish "
                                                 "date moves, worked out from the links. “Drives the finish” "
                                                 "means none: a day lost here is a day lost at the end. A line "
                                                 "with slack is one you can start later, or stack other work beside."),
            "Standing": st.column_config.TextColumn(width=170, help="Worked out from the rest of the line. "
                                                    "“Later” and “earlier” are against the baseline. "
                                                    "Red is waiting on you: it was due and nobody has said whether it happened."),
            "Trade": st.column_config.TextColumn(width=120, help="Who does it. Used to pick the right "
                                                                  "lines for each sub's email."),
            "Not before": dcol(help="Can't start before this date whatever it follows: a delivery, a permit, "
                                    "an owner's date."),
            "Phase": st.column_config.TextColumn(width=130),
        })

    hols = found["hols"] if has else schedule.holiday_set(today.year, calendar=(plan or {}).get("calendar", schedule.CAL_STANDARD))
    edited, date_notes = _hand_dates(edited, base, hols)
    typed, was = _typed(edited), _typed(base)
    p_start = schedule.plan_start(plan) if has else today
    p_cal = (plan or {}).get("calendar", schedule.CAL_STANDARD)
    c1, c2, c3, c4 = st.columns([1.25, 1.25, 1.6, 1.4], vertical_alignment="bottom")
    start = c1.date_input("Project start", value=p_start, format="MM/DD/YYYY", key=f"sch_start_{ver}")
    through = c2.date_input("Updated through", value=today, max_value=today, format="MM/DD/YYYY",
                            key=f"sch_thru_{ver}",
                            help="The day this update is good to. Used once any actual date is in the "
                                 "table: work not started by then is scheduled from then on.")
    cal = c3.selectbox("Working calendar", [schedule.CAL_STANDARD, schedule.CAL_DC],
                       index=[schedule.CAL_STANDARD, schedule.CAL_DC].index(p_cal),
                       format_func=lambda c: schedule.CALENDAR_LABELS[c].split(" — ")[0], key=f"sch_cal_{ver}")
    dirty = typed != was or (has and (start != p_start or cal != p_cal))
    stale = has and bool(found["status"]) and through > found["status"] and bool(found["to_start"] or found["to_finish"])
    if c4.button("Save changes" if dirty or not stale else "Save the update", type="primary" if dirty or stale else "secondary",
                 disabled=not (dirty or stale) or not typed, key="sch_save", **compat.stretch()):
        _save(proj, plan, typed, start, cal, through, today)
        st.rerun()
    if dirty:
        st.caption("**Unsaved changes.** Nothing above moves until you save.")
        for n in date_notes:
            st.caption("• " + n)
        if typed:
            _preview(plan, typed, start, cal, through, today, found)
    elif not has:
        st.caption("To add a task, click the empty row at the bottom of the table. **After** takes the "
                   "numbers of the tasks it follows, once those have been saved and numbered.")

    if has:
        c1, c2, c3 = st.columns([1.5, 1.5, 3], vertical_alignment="bottom")
        gantt_download(proj, plan, "sch_gantt", where=c1)
        if c2.button("Put in date order", key="sch_sort", disabled=dirty, **compat.stretch(),
                     help="Re-lists the tasks by start date and renumbers them. The links follow the new numbers."):
            rows = sorted(found["rows"], key=lambda t: (t["start"], t["wbs"]))
            tasks, _ = schedule.normalize_tasks(rows)
            new = schedule.revise(plan, tasks=tasks, edited=True)
            _saved(store_plan(pid, new, plan_label(new, "put in date order")),
                   "Tasks are now listed in date order.")
            st.rerun()

    if has:
        with st.expander("Durations from quantities", expanded=bool(st.session_state.get("_sch_qty_open"))):
            _quantities(proj, plan, found, dirty, today)
        # Open while it is being filled in: each entry redraws the page, and a
        # form that folded shut at the first keystroke would be no use.
        _v = st.session_state.get("_sch_ver", 0)
        with st.expander("Add a line", expanded=any(st.session_state.get(f"sch_add_{n}_{_v}")
                                                    for n in ("name", "follows", "then", "trade", "said", "note"))):
            _add_line(proj, plan, found, dirty, today)
    with st.expander("Import a schedule", expanded=not has):
        _import_box(proj, plan, today)
    if has:
        with st.expander("Baseline"):
            if found["base_finish"]:
                st.markdown(f"Baseline taken **{_mdy(found['base_set'])}**, finishing **{_mdy(found['base_finish'])}**. "
                            f"The forecast finish is {_mdy(found['finish'])}"
                            + (f", {_days(abs(found['moved']))} {'later' if found['moved'] > 0 else 'earlier'}."
                               if found["moved"] else ", the same day."))
            else:
                st.markdown("No baseline yet. A baseline is a copy of the dates at one moment, so later "
                            "changes can be measured against it. One is taken by itself the first time "
                            "you save actual dates.")
            if st.button("Take a new baseline from today's dates", key="sch_base", disabled=dirty):
                new = schedule.take_baseline(plan, today)
                _saved(store_plan(pid, new, plan_label(new, "new baseline")),
                       "**Baseline taken.** From here on the page measures against today's dates.")
                st.rerun()
        # Open once something has been moved, or the Save button would be folded away unseen.
        with st.expander("Reorder tasks", expanded=bool(
                st.session_state.get(f"sch_sort_drag_{st.session_state.get('_sch_ver', 0)}"))):
            _reorder(proj, plan, found, dirty)
        with st.expander("Earlier versions"):
            _versions(proj, plan)
        # Open while it is asking, or the question would be folded away unseen.
        with st.expander("Delete this schedule", expanded=bool(st.session_state.get("_sch_del_ask"))):
            _delete(proj, plan)


# ------------------------------------------------------------ for other pages

def brief(pid, today):
    """For the Today page: (lines for what is on today, lines that need the superintendent)."""
    plan = schedule.read_plan(projects.latest_payload(pid, "timeline"))
    found = schedule.standing(plan, today) if plan and plan.get("tasks") else None
    if not found:
        return None
    on = [t for t in found["rows"] if t["state"] != "done" and t["start"] <= today <= t["end"]]
    need = []
    if found["to_start"]:
        names = ", ".join(t["task"] for t in found["to_start"][:3])
        more = len(found["to_start"]) - 3
        need.append(f"{len(found['to_start'])} due to have started with no actual start: {names}"
                    + (f" and {more} more" if more > 0 else ""))
    if found["to_finish"]:
        names = ", ".join(t["task"] for t in found["to_finish"][:3])
        more = len(found["to_finish"]) - 3
        need.append(f"{len(found['to_finish'])} under way and past the finish date: {names}"
                    + (f" and {more} more" if more > 0 else ""))
    if found["status"] and found["stale"] >= 5 and found["done"] < len(found["rows"]):
        need.append(f"Last updated {_md(found['status'])}, {_days(found['stale'])} ago.")
    if found["moved"] and found["moved"] > 0:
        need.append(f"Finish is now {_mdy(found['finish'])}, {_days(found['moved'])} later than the baseline.")
    wrong = [f for f in schedcheck.check(found["rows"]) if f["level"] == schedcheck.FIX]
    if wrong:
        need.append(f"The schedule has {len(wrong)} thing{'s' if len(wrong) != 1 else ''} in the wrong order: "
                    f"{wrong[0]['title'][0].lower() + wrong[0]['title'][1:]}"
                    + (f", and {len(wrong) - 1} more" if len(wrong) > 1 else "") + ". See the sequence check on the Schedule page.")
    return {"on": on, "need": need, "found": found}
