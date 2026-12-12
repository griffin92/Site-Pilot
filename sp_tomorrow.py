"""Tomorrow: who is due on site, what is arriving, what is being inspected,
and what the weather has to say about it.

Most lost days on a house are a sub who didn't show and nobody knew until
eight in the morning. This page is the call made the afternoon before: every
trade the schedule has on site the next working day, with the person to
call, the message already written, and whether they have said yes.

The weather is read against the work: rain the day the roof is open, a
freeze the night after a pour, wind on the day trusses are set. It comes
from Open-Meteo's forecast for the jobsite; when that can't be reached the
page simply says nothing about weather.

Nothing here is AI.
"""
import time
from datetime import date, datetime, timedelta
from urllib.parse import quote

import streamlit as st

import sp_ui as ui

import sp_compat as compat
import sp_daily as daily
import sp_directory as directory
import sp_firebase as firebase
import sp_inspect as inspect_
import sp_projects as projects
import sp_schedule as schedule
import sp_schedule_panel as schedule_panel
import sp_users as users
from sp_config import COL_CONFIRMS

STATES = ["Not asked", "Asked", "Confirmed", "Can't make it"]
RAIN_WORDS = ("roof", "dry-in", "tie-in", "windows and exterior", "siding", "excavat", "footing", "foundation",
              "slab", "concrete", "backfill", "grade", "masonry", "waterproof", "landscap", "walks")
FREEZE_WORDS = ("concrete", "footing", "slab", "foundation walls", "masonry", "mortar", "stucco")
WIND_WORDS = ("roof framing", "truss", "sheathing", "wall framing", "roofing", "siding", "crane", "house wrap")
RAIN_PCT, RAIN_IN, GUST, HOT = 60, 0.25, 30, 95


def next_workday(today):
    """The next day the crews work: not a weekend, not a crew holiday."""
    d = today + timedelta(days=1)
    try:
        hols = schedule.holiday_set(today.year, 2)
    except Exception:
        hols = set()
    while d.weekday() >= 5 or d in hols:
        d += timedelta(days=1)
    return d


def _plan(pid):
    try:
        return schedule_panel.current_plan(pid)
    except Exception:
        return None


def tasks_on(plan, day):
    """Lines of the schedule that have work on this day and are not finished."""
    if not plan or not plan.get("tasks"):
        return []
    try:
        rows = schedule.scheduled(plan)
    except Exception:
        return []
    return [t for t in rows if t["start"] <= day <= t["end"] and t.get("state") != "done"]


def _fits(c, t):
    return (directory._trade_fit(c, t.get("task")) or directory._trade_fit(c, t.get("trade"))
            or (bool(t.get("trade")) and directory._named(c, t.get("trade"))))


def due(tasks, contacts):
    """[(contact or None, [task names])]: each contact once, with everything they are due for.
    A task nobody in the Directory fits comes back against None, so it is not silently dropped."""
    by_c, loose = {}, []
    for t in tasks:
        who = [c for c in contacts if _fits(c, t)]
        if not who:
            loose.append(t["task"])
        for c in who:
            by_c.setdefault(c.get("n"), (c, []))[1].append(t["task"])
    out = sorted(by_c.values(), key=lambda x: str(x[0].get("company") or x[0].get("name") or ""))
    return out + ([(None, loose)] if loose else [])


def message(proj, c, tasks, day, me="", start_time=""):
    first = str(c.get("name") or "").split(" ")[0] or "Hi"
    where = (proj.get("binder") or {}).get("address") or proj.get("location") or proj.get("name") or "the job"
    what = "; ".join(tasks[:3]) + (" and more" if len(tasks) > 3 else "")
    return (f"{first}, confirming {c.get('company') or 'you'} for {day:%A, %B} {day.day} at {where}"
            f"{' at ' + start_time if start_time else ''}: {what}. Please reply YES to confirm, or call me if "
            f"anything has changed." + (f" {me}" if me else ""))


# -------------------------------------------------------------- confirmations

def _confirms(pid):
    store = st.session_state.setdefault("_confirms", {})
    if pid not in store:
        rows = firebase.doc_list(COL_CONFIRMS, where=("project_id", "==", pid), limit=400) if firebase.is_live() else []
        store[pid] = {r.get("date"): r for r in rows if r.get("date")}
    return store[pid]


def state_of(pid, day, contact_n):
    return ((_confirms(pid).get(day.isoformat()) or {}).get("state") or {}).get(str(contact_n), "Not asked")


def set_state(pid, day, contact_n, state):
    rec = _confirms(pid).setdefault(day.isoformat(), {"project_id": pid, "date": day.isoformat(), "state": {}})
    rec.setdefault("state", {})[str(contact_n)] = state
    rec["updated"] = datetime.now().isoformat()
    ok = firebase.doc_set(COL_CONFIRMS, f"{pid}_{day.isoformat()}", rec)
    return "cloud" if ok else ("lost" if firebase.is_live() else "session")


# ------------------------------------------------------------------ weather

def forecast(lat, lon, days=5):
    """[{"day", "rain_pct", "rain_in", "low", "high", "gust"}] from today on. Raises on any failure."""
    url = (f"https://api.open-meteo.com/v1/forecast?latitude={lat:.4f}&longitude={lon:.4f}"
           f"&daily=precipitation_probability_max,precipitation_sum,temperature_2m_min,temperature_2m_max,"
           f"wind_gusts_10m_max&temperature_unit=fahrenheit&wind_speed_unit=mph&precipitation_unit=inch"
           f"&timezone=auto&forecast_days={int(days)}")
    d = (daily._http_json(url, timeout=4) or {}).get("daily") or {}
    out = []
    for k, iso in enumerate(d.get("time") or []):
        g = lambda name: (d.get(name) or [None] * (k + 1))[k]
        out.append({"day": date.fromisoformat(iso), "rain_pct": g("precipitation_probability_max") or 0,
                    "rain_in": g("precipitation_sum") or 0.0, "low": g("temperature_2m_min"),
                    "high": g("temperature_2m_max"), "gust": g("wind_gusts_10m_max") or 0})
    return out


def cached_forecast(proj):
    """The forecast for the jobsite, fetched at most every half hour per visit. [] when
    the site has no location yet or the service can't be reached: never an error."""
    lat, lon = proj.get("weather_lat"), proj.get("weather_lon")
    if lat is None or lon is None:
        return []
    cache = st.session_state.setdefault("_forecast", {})
    got = cache.get(proj["id"])
    if got and time.time() - got[0] < 1800 and got[1] == (lat, lon):
        return got[2]
    try:
        rows = forecast(float(lat), float(lon))
    except Exception:
        rows = []
    cache[proj["id"]] = (time.time(), (lat, lon), rows)
    return rows


def weather_risks(plan, days, today):
    """[(day, line, tone)]: what the forecast means for the work scheduled on each day.
    A freeze counts against the day of a pour and the night after it."""
    out = []
    has = lambda t, words: any(w in str(t.get("task", "")).lower() for w in words)
    name = lambda ts: "; ".join(str(t["task"]) for t in ts[:2]) + (" and more" if len(ts) > 2 else "")
    by_day = {f["day"]: f for f in days}
    for f in days:
        day = f["day"]
        if day < today:
            continue
        on = tasks_on(plan, day)
        when = "today" if day == today else f"{day:%a %b} {day.day}"
        wet = [t for t in on if has(t, RAIN_WORDS)]
        if wet and (f["rain_pct"] >= RAIN_PCT or f["rain_in"] >= RAIN_IN):
            out.append((day, f"Rain {when} ({round(f['rain_pct'])}% chance, {f['rain_in']:.2f} in) with {name(wet)} "
                             f"on the schedule: cover what is open, or move it", "act" if (day - today).days <= 1 else "watch"))
        cold = [t for t in on if has(t, FREEZE_WORDS)]
        nxt = by_day.get(day + timedelta(days=1))
        lows = [x for x in (f["low"], nxt["low"] if nxt else None) if x is not None]
        if cold and lows and min(lows) <= 32:
            out.append((day, f"Freezing {when} or the night after (low {round(min(lows))}F) with {name(cold)} on the "
                             f"schedule: blankets and heat, or move the pour", "act" if (day - today).days <= 1 else "watch"))
        up = [t for t in on if has(t, WIND_WORDS)]
        if up and f["gust"] >= GUST:
            out.append((day, f"Wind {when} (gusts to {round(f['gust'])} mph) with {name(up)} on the schedule: no "
                             f"sheet goods or trusses in the air", "act" if (day - today).days <= 1 else "watch"))
        if on and f["high"] is not None and f["high"] >= HOT:
            out.append((day, f"Heat {when} (high {round(f['high'])}F): water, shade, and an early start", "watch"))
    return out


# -------------------------------------------------------------------- the page

def summary(proj, today):
    """What tomorrow looks like, worked out once: used by the page, Today and the phone screen."""
    pid = proj["id"]
    day = next_workday(today)
    plan = _plan(pid)
    tasks = tasks_on(plan, day)
    people = due(tasks, directory._contacts(pid))
    try:
        import sp_site
        arriving = sp_site.due_on(pid, day)
    except Exception:
        arriving = []
    insp = [i for i in inspect_._items(pid) if inspect_._when(i) == day and i.get("status") not in ("Passed", "Failed", "Cancelled")]
    return {"day": day, "plan": plan, "tasks": tasks, "people": people, "deliveries": arriving, "inspections": insp}


def brief(proj, today):
    """(act lines, watch lines, anything to show) for the Today page."""
    pid = proj["id"]
    s = summary(proj, today)
    day = s["day"]
    act, watch = [], []
    asked = [(c, ts) for c, ts in s["people"] if c is not None]
    states = [state_of(pid, day, c.get("n")) for c, _ in asked]
    no = [c for (c, _), st_ in zip(asked, states) if st_ == "Can't make it"]
    if no:
        act.append(f"{day:%A}: " + ", ".join(c.get("company") or c.get("name") or "a sub" for c in no) + " can't make it")
    open_ = sum(1 for st_ in states if st_ in ("Not asked", "Asked"))
    if open_:
        watch.append(f"{day:%A}: {open_} of {len(asked)} trades due on site have not confirmed")
    for c, ts in s["people"]:
        if c is None:
            watch.append(f"{day:%A}: nobody in the Directory for {'; '.join(ts[:2])}{' and more' if len(ts) > 2 else ''}")
    for line_day, line, tone in weather_risks(s["plan"], cached_forecast(proj), today):
        (act if tone == "act" else watch).append(line)
    return act, watch, bool(s["tasks"] or act or watch)


def render(proj, compact=False):
    pid, today = proj["id"], date.today()
    if not compact:
        ui.title("Tomorrow", "Who the schedule has on site the next working day, what is arriving, what is being "
                             "inspected, and what the forecast means for it. Send each confirmation with one tap "
                             "and mark who has said yes.")
        for level, text in st.session_state.pop("_tom_msgs", []):
            getattr(st, level, st.info)(text)
    s = summary(proj, today)
    day = s["day"]
    st.markdown(f"**{day:%A, %B} {day.day}**" + ("" if day == today + timedelta(days=1) else " (the next working day)"))

    risks = weather_risks(s["plan"], cached_forecast(proj), today)
    for _, line, tone in risks:
        (st.error if tone == "act" else st.warning)(line)
    if not compact and proj.get("weather_lat") is None:
        st.caption("For weather warnings, set the jobsite's city or ZIP once on the Daily Report page.")

    if not s["plan"]:
        st.info("There is no schedule yet, so the page can't tell who is due. Build one on the Schedule page.")
    elif not s["tasks"]:
        st.info("The schedule has nothing on site that day.")
    me = (users.current() or {}).get("name") or (proj.get("binder") or {}).get("super", "") or st.session_state.get("daily_by", "")
    start_time = "" if compact else st.text_input("Start time to put in the messages", key="tom_time", placeholder="7:30 a.m.")
    for c, ts in s["people"]:
        with st.container(border=True):
            if c is None:
                st.markdown("**Nobody in the Directory for:** " + "; ".join(ts))
                st.caption("Add the sub under Team → Directory with the right trade, and they will show here.")
                continue
            now = state_of(pid, day, c.get("n"))
            mark = {"Confirmed": "🟢", "Can't make it": "🔴", "Asked": "🟠"}.get(now, "⚪")
            st.markdown(f"{mark} **{c.get('company') or c.get('name')}**"
                        + (f" · {c['name']}" if c.get("company") and c.get("name") else "")
                        + (f" · {c['phone']}" if c.get("phone") else ""))
            st.caption("; ".join(ts))
            text = message(proj, c, ts, day, me, start_time)
            cols = st.columns([1, 1, 1, 2.6] if not compact else [1, 1, 1])
            phone = "".join(ch for ch in str(c.get("phone") or "") if ch.isdigit() or ch == "+")
            if phone:
                cols[0].link_button("Text", f"sms:{phone}?&body=" + quote(text), **compat.stretch())
                cols[1].link_button("Call", f"tel:{phone}", **compat.stretch())
            if c.get("email"):
                cols[2].link_button("Email", "mailto:" + quote(c["email"], safe="@") + "?subject="
                                    + quote(f"{proj.get('name', 'Job')}: confirming {day:%A %b} {day.day}")
                                    + "&body=" + quote(text), **compat.stretch())
            if not phone and not c.get("email"):
                st.caption("No phone or email on file for them in the Directory.")
            pick = (cols[3] if not compact else st).radio(
                "Where it stands", STATES, index=STATES.index(now), horizontal=True, label_visibility="collapsed",
                key=f"tom_{day.isoformat()}_{c.get('n')}")
            if pick != now:
                note = projects.save_note(set_state(pid, day, c.get("n"), pick))
                if note:
                    st.session_state.setdefault("_tom_msgs", []).append(("warning", note))
                st.rerun()
    if s["deliveries"]:
        st.markdown("**Arriving**")
        for d in s["deliveries"]:
            st.markdown(f"- {d.get('what')}" + (f" from {d['supplier']}" if d.get("supplier") else "")
                        + (f" → {d['where']}" if d.get("where") else ""))
    if s["inspections"]:
        st.markdown("**Inspections**")
        for i in s["inspections"]:
            st.markdown(f"- {i.get('type') or 'Inspection'}" + (f" ({i['area']})" if i.get("area") else "")
                        + (f", {i['window']}" if i.get("window") else "") + f" — {str(i.get('status', '')).lower()}")
