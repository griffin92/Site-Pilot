"""Today: the morning brief.

One page that answers "what needs me today?" from everything the project
already holds -- notes with dates, RFIs waiting on an answer, punch items
waiting on a walk, blocking still open, what the schedule says should be
happening, the weather, and whether yesterday's daily report got written.

There is no AI on this page. Every line is counted from the project's own
records, so it is instant, costs nothing, and can't be wrong in a way the
tab it points to isn't. Each section says where its numbers come from and
opens that tab.
"""
import html
from datetime import date, datetime, timedelta

import streamlit as st

import sp_ui as ui

import sp_blocking as blocking
import sp_jobtype as jobtype
import sp_selections as selections
import sp_plan as plans
import sp_closeout as closeout
import sp_compat as compat
import sp_daily as daily
import sp_directory as directory
import sp_changes as changes
import sp_inspect as inspect_
import sp_lookahead as lookahead
import sp_notes as notes
import sp_progress as progress
import sp_punch as punch
import sp_rfi_panel as rfi_panel
import sp_schedule_panel as schedule_panel
import sp_submittals as submittals

RFI_STALE_DAYS = 7          # an open RFI out this long is worth a phone call
SHOW = 5                    # lines per section before "and N more"


@st.cache_data(show_spinner=False, ttl=3600, max_entries=64)
def _weather(place, iso):
    """Today's forecast for the jobsite, or None. Looked up at most once an
    hour, and a failure is remembered for the hour too -- a weather service
    that is down must not add seconds to every click."""
    try:
        lat, lon, label = daily.geocode(place)
        w = daily.fetch_weather(lat, lon, date.fromisoformat(iso))
        return {"label": label, "line": daily.weather_line(w), "w": w}
    except Exception:
        return None


def _last_workday(today):
    d = today - timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def _day(d):
    return f"{d:%A}, {d:%B} {d.day}"


def _clip(text, n=90):
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[:n - 1].rstrip() + "…"


def gather(proj, today=None):
    """-> [{"title", "tab", "tone", "count", "lines", "clear"}], most urgent first.

    tone: "act" (something is late or waiting on you), "watch" (coming up),
    "info" (context). A section with nothing to say reports that it is clear.
    """
    pid = proj["id"]
    today = today or date.today()
    out = []

    # ---- notes ---------------------------------------------------------------
    rows = notes.open_notes(pid)
    over, soon = [], []
    for n in rows:
        when, tone = notes._due_text(n, today)
        if tone == "over":
            over.append(f"{_clip(n.get('text'))} — {when.split(' · ')[0].lower()}")
        elif tone == "soon":
            soon.append(f"{_clip(n.get('text'))} — {when.split(' · ')[0].lower()}")
    out.append({"title": "Notes", "tab": "Notes", "tone": "act" if over else "watch" if soon else "info",
                "count": len(over) + len(soon), "lines": over + soon,
                "clear": f"{len(rows)} open, none due in the next three days." if rows
                         else "No open notes."})

    # ---- RFIs ----------------------------------------------------------------
    late, stale, n_open = [], [], 0
    for r in rfi_panel._rfis(pid):
        status, days, overdue = rfi_panel._standing(r, today)
        if status != "Open":
            continue
        n_open += 1
        who = f" ({r['to_name']})" if r.get("to_name") else ""
        name = f"RFI #{r.get('number')} {_clip(r.get('subject'), 60)}{who}"
        if overdue:
            late.append(f"{name} — answer {overdue} day{'s' if overdue != 1 else ''} late")
        elif days is not None and days >= RFI_STALE_DAYS:
            stale.append(f"{name} — out {days} days")
    out.append({"title": "RFIs", "tab": "RFIs", "tone": "act" if late else "watch" if stale else "info",
                "count": len(late) + len(stale), "lines": late + stale,
                "clear": f"{n_open} open, none late or out more than {RFI_STALE_DAYS} days."
                         if n_open else "No open RFIs."})

    # ---- inspections ---------------------------------------------------------
    i_act, i_watch, i_open = inspect_.brief(pid, proj.get("pdf_sig", ""), today)
    out.append({"title": "Inspections", "tab": "Inspections",
                "tone": "act" if i_act else "watch" if i_watch else "info",
                "count": len(i_act) + len(i_watch), "lines": i_act + i_watch,
                "clear": f"{i_open} still to do, none today or in the next three days."
                         if i_open else "No inspections on the list."})

    # ---- submittals and long lead ---------------------------------------------
    s_act, s_watch, s_open = submittals.brief(pid, today)
    out.append({"title": "Submittals and long lead", "tab": "Submittals",
                "tone": "act" if s_act else "watch" if s_watch else "info",
                "count": len(s_act) + len(s_watch), "lines": s_act + s_watch,
                "clear": f"{s_open} open, nothing late or due to order this week."
                         if s_open else "No submittal or long-lead list yet."})

    # ---- changes and T&M (only once something has been logged) -------------------
    try:
        chg = changes.brief(proj, today)
    except Exception:
        chg = None
    if chg:
        roll = chg["roll"]
        money_line = []
        if roll["going_n"]:
            money_line.append(f"{changes.money(roll['going'])} of work is going ahead on changes nobody has approved")
        out.append({"title": "Changes", "tab": "Changes",
                    "tone": "act" if chg["act"] or roll["going_n"] else "watch" if chg["watch"] else "info",
                    "count": len(chg["act"]) + len(chg["watch"]), "lines": money_line + chg["act"] + chg["watch"],
                    "clear": (f"{changes.money(roll['approved'])} approved, {changes.money(roll['sent'])} with the "
                              f"owner, {changes.money(roll['desk'])} not yet sent. Nothing needs you today.")})

    # ---- selections (a residential job's decisions, once there is a list) --------
    if jobtype.residential(proj):
        s_act, s_watch, s_open, s_all = selections.brief(pid, today)
        if s_all:
            out.append({"title": "Selections", "tab": "Selections",
                        "tone": "act" if s_act else "watch" if s_watch else "info",
                        "count": len(s_act) + len(s_watch), "lines": s_act + s_watch,
                        "clear": f"{s_open} of {s_all} still to be chosen, none past the date needed or due soon."
                                 if s_open else f"All {s_all} selections are made."})

    # ---- closeout (only once there is a list: it is noise in month one) ---------
    c_act, c_watch, c_out, c_all = closeout.brief(pid, today)
    if c_all:
        out.append({"title": "Closeout", "tab": "Closeout",
                    "tone": "act" if c_act else "watch" if c_watch else "info",
                    "count": len(c_act) + len(c_watch), "lines": c_act + c_watch,
                    "clear": f"{c_out} of {c_all} still outstanding, none past due or due this week."
                             if c_out else f"All {c_all} items are in hand."})

    # ---- the playbook: phases coming up with checks still open (house jobs) -------
    try:
        import sp_jobtype
        import sp_playbook
        if sp_jobtype.residential(proj) and plans.has_tab("Playbook"):
            p_act, p_watch, p_started = sp_playbook.brief(proj, today)
        else:
            p_act, p_watch, p_started = [], [], False
    except Exception:
        p_act, p_watch, p_started = [], [], False
    if p_act or p_watch or p_started:
        out.append({"title": "Playbook", "tab": "Playbook",
                    "tone": "act" if p_act else "watch" if p_watch else "info",
                    "count": len(p_act) + len(p_watch), "lines": p_act + p_watch,
                    "clear": "The phases under way and coming up have every check ticked."})

    # ---- hidden conditions found (only once one is logged) -------------------------
    try:
        import sp_conditions
        d_act, d_watch, d_open, d_all = sp_conditions.brief(pid, today)
    except Exception:
        d_act, d_watch, d_open, d_all = [], [], 0, 0
    if d_all:
        out.append({"title": "Discoveries", "tab": "Conditions",
                    "tone": "act" if d_act else "watch" if d_watch else "info",
                    "count": len(d_act) + len(d_watch), "lines": d_act + d_watch,
                    "clear": f"{d_open} open, and the owner has been told about each." if d_open
                    else "Every discovery is closed."})

    # ---- tomorrow: who has not confirmed, and what the weather means for the work ---
    try:
        import sp_tomorrow
        t_act, t_watch, t_any = sp_tomorrow.brief(proj, today) if plans.has_tab("Tomorrow") else ([], [], False)
    except Exception:
        t_act, t_watch, t_any = [], [], False
    if t_act or t_watch:
        out.append({"title": "Tomorrow", "tab": "Tomorrow", "tone": "act" if t_act else "watch",
                    "count": len(t_act) + len(t_watch), "lines": t_act + t_watch, "clear": ""})

    # ---- deliveries and rentals (only once there are some) -------------------------
    try:
        import sp_site
        s_act2, s_watch2, s_any2 = sp_site.brief(pid, today)
    except Exception:
        s_act2, s_watch2, s_any2 = [], [], False
    if s_any2:
        out.append({"title": "Deliveries and rentals", "tab": "Deliveries",
                    "tone": "act" if s_act2 else "watch" if s_watch2 else "info",
                    "count": len(s_act2) + len(s_watch2), "lines": s_act2 + s_watch2,
                    "clear": "Nothing due in the next two days, nothing overdue."})

    # ---- the owner: decisions not confirmed, walks not signed ----------------------
    try:
        import sp_owner
        o_act, o_watch, o_n = sp_owner.brief(pid, today)
    except Exception:
        o_act, o_watch, o_n = [], [], 0
    if o_n:
        out.append({"title": "Owner", "tab": "Owner Log",
                    "tone": "act" if o_act else "watch" if o_watch else "info",
                    "count": len(o_act) + len(o_watch), "lines": o_act + o_watch,
                    "clear": "Every decision is confirmed in writing and every walk is signed."})

    # ---- action items from meetings (only once there are some) -------------------
    try:
        import sp_meetings
        m_act, m_watch, m_open, m_all = sp_meetings.brief(pid, today)
    except Exception:
        m_act, m_watch, m_open, m_all = [], [], 0, 0
    if m_all:
        out.append({"title": "Action items", "tab": "Meetings",
                    "tone": "act" if m_act else "watch" if m_watch else "info",
                    "count": len(m_act) + len(m_watch), "lines": m_act + m_watch,
                    "clear": f"{m_open} open, none late or due this week." if m_open else "Every action item is closed."})

    # ---- sub invoices and lien waivers (only once there are subcontracts) --------
    try:
        import sp_subpay
        sp_act, sp_watch, sp_n = sp_subpay.brief(pid, today)
    except Exception:
        sp_act, sp_watch, sp_n = [], [], 0
    if sp_n:
        out.append({"title": "Sub pay", "tab": "Sub Pay",
                    "tone": "act" if sp_act else "watch" if sp_watch else "info",
                    "count": len(sp_act) + len(sp_watch), "lines": sp_act + sp_watch,
                    "clear": f"{sp_n} subcontract{'s' if sp_n != 1 else ''}; every accepted invoice has its waiver."})

    # ---- the budget (only once there is one) ------------------------------------
    try:
        import sp_budget
        b_act, b_watch, b_n = sp_budget.brief(proj, today)
    except Exception:
        b_act, b_watch, b_n = [], [], 0
    if b_n:
        out.append({"title": "Budget", "tab": "Budget",
                    "tone": "act" if b_act else "watch" if b_watch else "info",
                    "count": len(b_act) + len(b_watch), "lines": b_act + b_watch,
                    "clear": f"{b_n} lines, none forecast over budget."})

    # ---- emails worth sending (only once there is a directory) -----------------
    e_lines, e_contacts = directory.brief(pid, today)
    if e_contacts and e_lines:
        out.append({"title": "Emails to send", "tab": "Directory", "tone": "watch",
                    "count": len(e_lines), "lines": e_lines, "clear": ""})

    # ---- hazards reported through a posted code -------------------------------------
    try:
        import sp_posts as posts
        haz = posts.brief(pid)
        if haz:
            out.append({"title": "Hazards reported", "tab": "Signs", "tone": "act", "count": len(haz), "lines": haz,
                        "clear": ""})
    except Exception:
        pass

    # ---- before the job starts ---------------------------------------------------
    try:
        import sp_precon as precon
        import sp_review as review
        late, soon, started = precon.brief_lines(proj, proj.get("drawing_index") or {}, today)
        asked = review.open_questions(pid)
        if started or asked:
            lines = late + soon
            if asked and not lines:
                lines = [f"{len(asked)} question{'s' if len(asked) != 1 else ''} about the drawings still open"]
            out.append({"title": "Preconstruction", "tab": "Precon", "tone": "act" if late else "watch" if lines else "info",
                        "count": len(late) or len(lines), "lines": lines, "clear": "Nothing late on the checklist."})
    except Exception:
        pass

    # ---- punch ---------------------------------------------------------------
    items = punch._items(pid)
    review = [i for i in items if i.get("status") == "Ready for review"]
    p_over = [i for i in items if punch._overdue(i, today)]
    lines = [f"#{i.get('n')} {_clip(i.get('description'), 70)} — ready for you to walk"
             for i in review]
    lines += [f"#{i.get('n')} {_clip(i.get('description'), 70)} — past its date"
              for i in p_over if i not in review]
    n_p = sum(1 for i in items if i.get("status") != "Closed")
    out.append({"title": "Punch list", "tab": "Punch List", "tone": "act" if lines else "info",
                "count": len(lines), "lines": lines,
                "clear": f"{n_p} open, none waiting on you." if n_p else "No open punch items."})

    # ---- blocking ------------------------------------------------------------
    by_room, unchecked = {}, 0
    for i in blocking._items(pid):
        if i.get("status") == "Needed":
            by_room[blocking._room(i)] = by_room.get(blocking._room(i), 0) + 1
        unchecked += i.get("status") == "Installed"
    lines = [f"{room} — {n} to install" for room, n in sorted(by_room.items(), key=lambda kv: -kv[1])]
    if unchecked:
        lines.append(f"{unchecked} installed but not yet checked before close-up")
    out.append({"title": "Blocking", "tab": "Blocking", "tone": "watch" if lines else "info",
                "count": sum(by_room.values()) + unchecked, "lines": lines,
                "clear": "Nothing open." if blocking._items(pid) else "No blocking list yet."})

    # ---- progress marked on the drawings ----------------------------------------
    try:
        marked = progress.tracked(pid, proj.get("pdf_sig", ""), {})
    except Exception:
        marked = []
    lines = progress.brief_lines(marked)
    behind = [text for text, tone in progress.schedule_lines(pid, marked, today) if tone == "behind"]
    lines = behind + lines
    moved = sum(1 for _, _, t in marked if today.isoformat() in (t.get("ts") or {}).values())
    if moved:
        lines.append(f"{moved} marked off so far today")
    out.append({"title": "Progress on the drawings", "tab": "Progress",
                "tone": "watch" if behind else "info",
                "count": len(marked), "lines": lines,
                "clear": "Nothing is being tracked yet (Plan Room, Track tool)."})

    # ---- schedule ------------------------------------------------------------
    try:
        sched = schedule_panel.brief(pid, today)
    except Exception:
        sched = None
    if not sched:
        out.append({"title": "Schedule", "tab": "Schedule", "tone": "info", "count": 0, "lines": [],
                    "clear": "No schedule yet. Bring yours in, or have one drafted, on the Schedule tab."})
    else:
        on = [("Today: " if t["state"] == "todo" else "Under way: ") + _clip(t["task"], 70) for t in sched["on"]]
        out.append({"title": "Schedule", "tab": "Schedule", "tone": "watch" if sched["need"] else "info",
                    "count": len(sched["need"]) or len(on), "lines": sched["need"] + on,
                    "clear": "Nothing on the schedule for today.", "found": sched["found"]})
        ahead = lookahead.brief(proj, today)
        if ahead:
            found = ahead["found"]
            out.append({"title": "Look-ahead", "tab": "Schedule", "set": {"sch_view": "Look-ahead"},
                        "tone": "act" if ahead["lines"] else "info", "count": len(ahead["lines"]),
                        "lines": ahead["lines"],
                        "clear": (f"{len(found['rows'])} activities in the next three weeks, and nothing on "
                                  f"record is in the way of any of them." if found["rows"] and not found["watch"]
                                  else f"{found['watch']} of {len(found['rows'])} activities in the next three "
                                       f"weeks have something to watch; nothing needs you today.")})

    # ---- yesterday's report --------------------------------------------------
    reports = daily._reports(pid)
    prev = _last_workday(today)
    if reports and prev.isoformat() not in reports:
        out.append({"title": "Daily report", "tab": "Daily Report", "tone": "act", "count": 1,
                    "lines": [f"No report on file for {_day(prev)}."], "clear": ""})

    order = {"act": 0, "watch": 1, "info": 2}
    out = [s for s in out if plans.has_tab(s["tab"])]       # nothing about a tab this plan doesn't have
    return sorted(out, key=lambda s: order[s["tone"]])


def as_text(proj, sections, weather, today):
    """The brief as plain text, to read out or paste into a message."""
    lines = [f"{proj.get('name', 'Project')} — {_day(today)}"]
    if weather:
        lines.append(f"Weather ({weather['label']}): {weather['line']}")
    for s in sections:
        if s["lines"]:
            lines.append("")
            lines.append(f"{s['title'].upper()} ({s['count']})")
            lines += [f"  - {x}" for x in s["lines"]]
    quiet = [s["title"] for s in sections if not s["lines"]]
    if quiet:
        lines += ["", "Nothing needing attention: " + ", ".join(quiet) + "."]
    return "\n".join(lines)


def _tiles(sections, today):
    """The four numbers across the top of the page, and this week's work as
    bars. Counted from the same sections the cards below are made of."""
    esc = lambda s: html.escape(str(s))
    act = sum(s["count"] for s in sections if s["tone"] == "act" and s["lines"])
    watch = sum(s["count"] for s in sections if s["tone"] == "watch" and s["lines"])
    found = next((s.get("found") for s in sections if s.get("found")), None)
    tiles = [("Needs you", str(act), ("late", "late or waiting on you") if act else ("good", "nothing late")),
             ("Coming up", str(watch), ("soon", "to keep an eye on") if watch else ("", "nothing flagged"))]
    week = ""
    if found and found.get("rows"):
        rows = found["rows"]
        start, finish = found["start"], found["finish"]
        moved = found.get("moved")
        tiles.append(("Finish", f"{finish:%b} {finish.day}",
                      ("late", f"{moved} day{'s' if moved != 1 else ''} past the baseline") if moved and moved > 0
                      else ("good", "on the baseline") if moved is not None
                      else ("", f"{finish:%Y}")))
        total = max(1, -(-((finish - start).days + 1) // 7))
        now = min(total, max(1, (today - start).days // 7 + 1)) if today >= start else 0
        done = sum(1 for t in rows if t.get("state") == "done")
        tiles.append(("Week", f"{now} of {total}" if now else f"{total} weeks",
                      ("", f"{round(100 * done / len(rows))}% of lines finished" if now
                       else f"starts {start:%b} {start.day}")))
        soon = [t for t in rows if t.get("state") != "done" and t["start"] <= today + timedelta(days=7)
                and t["end"] >= today][:6]
        bars = []
        for t in soon:
            span = max(1, (t["end"] - t["start"]).days + 1)
            share = 0 if today < t["start"] else min(100, round(100 * ((today - t["start"]).days + 1) / span))
            when = (f"{t['start']:%a} {t['start'].day}" if t["start"] > today else f"to {t['end']:%a} {t['end'].day}")
            bars.append(f'<div class="w-row"><div class="w-name">{esc(_clip(t["task"], 60))}'
                        f'<span class="w-when">{when}</span></div>'
                        f'<div class="w-bar"><div style="width:{share}%"></div></div></div>')
        if bars:
            week = '<div class="module-tag">This week</div><div class="sp-week">' + "".join(bars) + "</div>"
    else:
        tiles.append(("Finish", "—", ("", "no schedule yet")))
    out = ['<div class="sp-tiles">']
    for label, value, (tone, note) in tiles:
        out.append(f'<div class="sp-tile"><div class="t-label">{esc(label)}</div><div class="t-value">{esc(value)}</div>'
                   f'<div class="t-note {tone}">{esc(note)}</div></div>')
    return "".join(out) + "</div>" + week


def render(proj):
    today = date.today()
    st.markdown(f'<div class="section-title">{_day(today)}</div>', unsafe_allow_html=True)

    place = proj.get("weather_place") or daily.guess_place(proj.get("location"))
    weather = _weather(place, today.isoformat()) if place else None
    if weather:
        st.caption(f"**{weather['label']}** — {weather['line']}")
    elif place:
        st.caption(f"Weather for {place} isn't available right now.")
    else:
        st.caption("Add the jobsite location in Settings to see the weather here.")

    sections = gather(proj, today)
    act = [s for s in sections if s["tone"] == "act" and s["lines"]]
    watch = [s for s in sections if s["tone"] == "watch" and s["lines"]]
    if act:
        n = sum(s["count"] for s in act)
        st.error(f"**{n} thing{'s' if n != 1 else ''} late or waiting on you** — "
                 + ", ".join(s["title"].lower() for s in act) + ".")
    elif watch:
        st.warning("Nothing is late. A few things are coming up.")
    else:
        st.success("Nothing is late and nothing is waiting on you.")

    st.markdown(_tiles(sections, today), unsafe_allow_html=True)

    cols = st.columns(2)
    for k, s in enumerate(sections):
        with cols[k % 2]:
            with st.container(border=True):
                mark = {"act": ":red[●]", "watch": ":orange[●]"}.get(s["tone"] if s["lines"] else "", "○")
                st.markdown(f"{mark} **{s['title']}**" + (f" · {s['count']}" if s["lines"] else ""))
                if s["lines"]:
                    for line in s["lines"][:SHOW]:
                        st.markdown(f"- {line}")
                    if len(s["lines"]) > SHOW:
                        st.caption(f"and {len(s['lines']) - SHOW} more")
                else:
                    st.caption(s["clear"] or "Nothing to report.")
                if s["tab"] and st.button(f"Open {s['title']}", key=f"brief_go_{s['title']}",
                                          **compat.stretch()):
                    st.session_state._goto_tab = (
                        "Look-ahead" if not ui.CLASSIC and (s.get("set") or {}).get("sch_view") == "Look-ahead"
                        else s["tab"])
                    for k, v in (s.get("set") or {}).items():      # which view of that tab to land on
                        st.session_state[k] = v
                    st.rerun()

    with st.expander("As text, for the morning huddle or a message"):
        st.code(as_text(proj, sections, weather, today), language=None)
    st.caption(f"Counted from this project's own records at {datetime.now():%I:%M %p}. "
               f"Nothing on this page is written by AI.")
