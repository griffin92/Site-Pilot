"""Daily report: the superintendent's log.

One report per project per day. It is the record that gets pulled months
later when a delay claim or a back-charge is argued, so the rules are the
same as everywhere else in the app, only stricter:

  - Weather is FETCHED, then shown in editable fields. What gets saved is what
    you confirmed, with its source recorded -- an airport reading is not the
    same as standing water on your slab.
  - Headcounts and man-hours are added up in Python.
  - The AI may tidy WORDING and nothing else. It never adds a fact, and its
    output lands back in the form for you to read before anything is saved.
"""
import io
import json
import re
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta

import pandas as pd
import streamlit as st

import sp_ui as ui
from fpdf.enums import XPos, YPos

import sp_ai as ai
import sp_plan as plans
import sp_compat as compat
import sp_firebase as firebase
import sp_photos as photos
import sp_projects as projects
import sp_prompts as prompts
import sp_rfi as pdfkit
import sp_schedule as schedule
import sp_users as users
from sp_config import COL_DAILY

TEXT_FIELDS = [
    ("work", "Work performed", "Framers finished kitchen walls. Plumber roughing in bar sinks. "
                               "Electrician pulling wire, east dining."),
    ("deliveries", "Deliveries / material received", "Drywall, 2 bunks. Hood arrived, stored in dining."),
    ("equipment", "Equipment on site", "Scissor lift (2), mini excavator"),
    ("visitors", "Inspections and visitors", "Above-ceiling inspection, passed. Architect walk 2pm."),
    ("delays", "Delays and issues", "Waiting on RFI 4 for hood height. Lost 2 hrs to power outage."),
    ("safety", "Safety", "Toolbox talk: ladder use. No incidents."),
    ("notes", "Other notes", ""),
]
IMPACTS = ["None", "Partial delay", "Lost day"]

WMO = {0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Overcast", 45: "Fog",
       48: "Freezing fog", 51: "Light drizzle", 53: "Drizzle", 55: "Heavy drizzle",
       56: "Freezing drizzle", 57: "Freezing drizzle", 61: "Light rain", 63: "Rain",
       65: "Heavy rain", 66: "Freezing rain", 67: "Freezing rain", 71: "Light snow",
       73: "Snow", 75: "Heavy snow", 77: "Snow grains", 80: "Rain showers",
       81: "Rain showers", 82: "Heavy rain showers", 85: "Snow showers",
       86: "Heavy snow showers", 95: "Thunderstorm", 96: "Thunderstorm with hail",
       99: "Thunderstorm with hail"}

STATES = {"AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California",
          "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia",
          "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois",
          "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana",
          "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan",
          "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana",
          "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey",
          "NM": "New Mexico", "NY": "New York", "NC": "North Carolina", "ND": "North Dakota",
          "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania",
          "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee",
          "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington",
          "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming"}


# ------------------------------------------------------------------ weather

def _http_json(url, timeout=5):
    req = urllib.request.Request(url, headers={"User-Agent": "SitePilot/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def guess_place(location):
    """'1200 Market St, Wilmington DE 19801' -> 'Wilmington, DE'."""
    parts = [p.strip() for p in str(location or "").split(",") if p.strip()]
    parts = [p for p in parts if not re.match(r"^\d+\s", p)] or parts     # drop the street line
    text = ", ".join(parts)
    text = re.sub(r"\b\d{5}(-\d{4})?\b", "", text).strip(" ,")
    m = re.search(r"^(.*?)[,\s]+([A-Za-z]{2})$", text)
    if m and m.group(2).upper() in STATES:
        return f"{m.group(1).strip(' ,')}, {m.group(2).upper()}"
    return text


def geocode(place):
    """City (optionally ', ST') or a ZIP -> (lat, lon, label). Raises
    LookupError with a plain message when nothing matches."""
    place = str(place or "").strip()
    if not place:
        raise LookupError("Enter a city or ZIP for the jobsite.")
    m = re.search(r"^(.*?)[,\s]+([A-Za-z]{2})$", place)
    state = STATES.get(m.group(2).upper()) if m else None
    name = m.group(1).strip(" ,") if state else place
    url = ("https://geocoding-api.open-meteo.com/v1/search?count=10&language=en&format=json&name="
           + urllib.parse.quote(name))
    results = (_http_json(url) or {}).get("results") or []
    us = [r for r in results if r.get("country_code") == "US"] or results
    if state:
        us = [r for r in us if r.get("admin1") == state] or us
    if not us:
        raise LookupError(f"No place found for “{place}”. Try the city name or the ZIP.")
    r = us[0]
    label = ", ".join(x for x in (r.get("name"), r.get("admin1")) if x)
    return float(r["latitude"]), float(r["longitude"]), label


def fetch_weather(lat, lon, day):
    """Daily summary for one date, in jobsite units. Returns a dict of
    display strings. Raises on any failure -- the caller decides what to say."""
    recent = day >= date.today() - timedelta(days=85)
    host = "api.open-meteo.com/v1/forecast" if recent else "archive-api.open-meteo.com/v1/archive"
    url = (f"https://{host}?latitude={lat:.4f}&longitude={lon:.4f}"
           f"&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,"
           f"wind_speed_10m_max&temperature_unit=fahrenheit&wind_speed_unit=mph"
           f"&precipitation_unit=inch&timezone=auto&start_date={day.isoformat()}"
           f"&end_date={day.isoformat()}")
    d = (_http_json(url) or {}).get("daily") or {}
    first = lambda k: (d.get(k) or [None])[0]
    if first("temperature_2m_max") is None:
        raise LookupError("The weather service has no data for that date yet.")
    code, rain = first("weather_code"), first("precipitation_sum") or 0.0
    return {
        "conditions": WMO.get(int(code), "") if code is not None else "",
        "high": f"{round(first('temperature_2m_max'))}°F",
        "low": f"{round(first('temperature_2m_min'))}°F",
        "precip": f"{rain:.2f} in" if rain >= 0.005 else "None",
        "wind": f"{round(first('wind_speed_10m_max') or 0)} mph max",
    }


def weather_line(w):
    w = w or {}
    bits = [w.get("conditions", "")]
    if w.get("high") or w.get("low"):
        bits.append(f"high {w.get('high', '—')} / low {w.get('low', '—')}")
    if w.get("precip"):
        bits.append(f"precipitation {w['precip']}".replace("precipitation None", "no precipitation"))
    if w.get("wind"):
        bits.append(f"wind {w['wind']}")
    return ", ".join(b for b in bits if b)


# ------------------------------------------------------------------- store

def _reports(pid):
    """{iso_date: report}, fetched once per session."""
    store = st.session_state.setdefault("_daily", {})
    if pid not in store:
        docs = firebase.doc_list(COL_DAILY, where=("project_id", "==", pid), limit=1000) \
            if firebase.is_live() else []
        store[pid] = {d["date"]: d for d in docs if d.get("date")}
    return store[pid]


def is_locked(report):
    """Signed: from here on it is added to, not edited."""
    return bool((report or {}).get("locked_at"))


def _me(report=None):
    person = users.current() or {}
    return person.get("name") or person.get("email") or (report or {}).get("prepared_by") or ""


def _stamp(iso):
    try:
        return datetime.fromisoformat(iso).strftime("%b %d, %Y at %I:%M %p").replace(" 0", " ")
    except Exception:
        return str(iso)[:16]


def _save(pid, report, signed=False):
    """signed=True is for the three things that may touch a signed report:
    signing it, adding a correction to it, and reopening it."""
    if is_locked(_reports(pid).get(report["date"])) and not signed:
        return "locked"
    _reports(pid)[report["date"]] = report
    ok = firebase.doc_set(COL_DAILY, f"{pid}_{report['date']}", report)
    return "cloud" if ok else ("lost" if firebase.is_live() else "session")


def manpower_totals(rows):
    workers = hours = 0.0
    for r in rows or []:
        try:
            w, h = float(r.get("workers") or 0), float(r.get("hours") or 0)
        except (TypeError, ValueError):
            continue
        workers += w
        hours += w * h
    return int(round(workers)), round(hours, 1)


def scheduled_on(pid, day):
    """Activities that span this date -- what the schedule says should be
    happening, to set beside what actually did. Work already marked finished
    before the day is left out; work with actual dates counts on those."""
    plan = schedule.read_plan(projects.latest_payload(pid, "timeline"))
    if not plan or not plan.get("tasks"):
        return []
    return [t["task"] for t in schedule.scheduled(plan) if t["start"] <= day <= t["end"]]


def polish(fields):
    """Wording only. Returns (fields, error)."""
    given = {k: v for k, v in fields.items() if str(v).strip()}
    if not given:
        return fields, None
    user = ("Tidy the wording of these daily-report fields. Return ONLY a JSON object with "
            "exactly the same keys, each holding the rewritten text for that field.\n\n"
            + json.dumps(given, indent=1))
    got, err = ai.generate_json([user], prompts.DAILY_WRITER, temperature=0.1,
                                default=None, with_error=True)
    if err is not None or not isinstance(got, dict):
        return fields, err or ValueError("unexpected reply")
    out = dict(fields)
    for k in given:
        if isinstance(got.get(k), str) and got[k].strip():
            out[k] = got[k].strip()
    return out, None


VOICE_SCHEMA = """Return ONLY a JSON object with exactly these keys:
- "transcript": what was said, word for word
- "work": work performed today, by trade or area
- "deliveries": deliveries and material received
- "equipment": equipment on site
- "visitors": inspections and visitors, with results if stated
- "delays": delays, problems, things being waited on
- "safety": safety items -- toolbox talk, incidents, near misses
- "notes": anything else said that belongs in the record
- "manpower": an array of {"company": "", "trade": "", "workers": 0, "hours": 0} -- one per crew the speaker gave a headcount for. hours is hours each; 0 if not stated."""

MAX_AUDIO_BYTES = 18_000_000        # inline requests cap at 20 MB


def from_recording(audio_bytes, mime="audio/wav"):
    """A spoken note -> report fields. Returns (fields, error). Nothing is
    saved here: the result goes into the form for the superintendent to read."""
    if len(audio_bytes) > MAX_AUDIO_BYTES:
        return None, ValueError("That recording is too long to send in one piece. "
                                "Keep it under about eight minutes.")
    payload = ["File this end-of-day recording into the daily report.\n\n" + VOICE_SCHEMA,
               ai.types.Part.from_bytes(data=audio_bytes, mime_type=mime or "audio/wav")]
    got, err = ai.generate_json(payload, prompts.DAILY_LISTENER, temperature=0.0,
                                default=None, with_error=True)
    if err is not None:
        return None, err
    if not isinstance(got, dict):
        return None, ValueError("The recording came back in a form that couldn't be read.")
    out = {k: str(got.get(k) or "").strip() for k, _, _ in TEXT_FIELDS}
    out["transcript"] = str(got.get("transcript") or "").strip()
    crews = []
    for r in got.get("manpower") or []:
        if not isinstance(r, dict):
            continue
        try:
            workers, hours = float(r.get("workers") or 0), float(r.get("hours") or 0)
        except (TypeError, ValueError):
            workers, hours = 0.0, 0.0
        company, trade = str(r.get("company") or "").strip(), str(r.get("trade") or "").strip()
        if company or trade or workers:
            crews.append({"company": company[:60], "trade": trade[:40],
                          "workers": int(round(workers)), "hours": hours or 8.0})
    out["manpower"] = crews
    return out, None


def add_to_work(pid, iso, lines):
    """Put lines into a day's "work performed", as a draft to be read and
    saved by the user. Lines already there are not added twice. -> how many
    were added."""
    if is_locked(_reports(pid).get(iso)):
        return 0                                  # that day is signed
    base = dict(st.session_state.get("_daily_draft", {}).get(iso) or _reports(pid).get(iso) or {})
    have = str(base.get("work", ""))
    new = [l for l in lines if l not in have]
    if not new:
        return 0
    base["work"] = (have.rstrip() + "\n" if have.strip() else "") + "\n".join(new)
    st.session_state.setdefault("_daily_draft", {})[iso] = base
    st.session_state.daily_ver = st.session_state.get("daily_ver", 0) + 1
    return len(new)


def append_work(pid, iso, lines, by=""):
    """Add lines to a day's "work performed" and SAVE it, starting the report if
    there isn't one. For the phone, where a draft kept only in the visit would
    be gone by the time anyone sat down to finish it. -> (how many added, save status)"""
    on_file = _reports(pid).get(iso)
    if is_locked(on_file):
        return 0, "cloud"
    report = dict(on_file or {"project_id": pid, "date": iso, "work": "", "manpower": [],
                              "prepared_by": by, "created": datetime.now().isoformat()})
    have = str(report.get("work", ""))
    new = [l for l in lines if l and l not in have]
    if not new:
        return 0, "cloud"
    report["work"] = (have.rstrip() + "\n" if have.strip() else "") + "\n".join(new)
    report["updated"] = datetime.now().isoformat()
    status = _save(pid, report)
    st.session_state.get("_daily_draft", {}).pop(iso, None)       # the saved one is the one to show
    st.session_state.daily_ver = st.session_state.get("daily_ver", 0) + 1
    return len(new), status


def _merge_spoken(base, spoken):
    """Add what was said to what's already in the report; never replace it."""
    merged = dict(base)
    for k, _, _ in TEXT_FIELDS:
        old, new = str(base.get(k) or "").strip(), spoken.get(k, "")
        merged[k] = f"{old}\n{new}".strip() if old and new else (new or old)
    merged["manpower"] = list(base.get("manpower") or []) + spoken.get("manpower", [])
    return merged


# --------------------------------------------------------------------- PDF

def build_pdf(report, proj, photo_items=()):
    """photo_items: [(caption, jpeg_bytes)]."""
    day = date.fromisoformat(report["date"])
    C = pdfkit._clean
    pdf = pdfkit._RFIDoc(report.get("company", ""), 0, title="DAILY REPORT",
                         tag=day.strftime("%a %b %d, %Y"))
    pdf.add_page()
    workers, hours = manpower_totals(report.get("manpower"))
    pdfkit._field_grid(pdf, [
        ("Project", f"{proj.get('name', '')}"
                    f"{'  |  #' + proj['number'] if proj.get('number') else ''}"),
        ("Location", proj.get("location", "")),
        ("Date", day.strftime("%A, %B %d, %Y")),
        ("Prepared by", report.get("prepared_by", "")),
        ("Weather", weather_line(report.get("weather"))
                    + (f"  ({report['weather']['source']})"
                       if (report.get("weather") or {}).get("source") else "")),
        ("Weather impact", report.get("weather_impact", "None")),
        ("On site", f"{workers} workers, {hours:g} man-hours"),
    ])

    rows = [r for r in report.get("manpower") or [] if str(r.get("company", "")).strip()
            or float(r.get("workers") or 0)]
    if rows:
        pdf.ln(4)
        pdf.set_font("helvetica", "B", 8.5)
        pdf.set_text_color(*pdfkit.SAFETY)
        pdf.set_x(14)
        pdf.cell(188, 6, "MANPOWER", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        widths, heads = [70, 58, 20, 20, 20], ["Company", "Trade", "Workers", "Hrs each", "Man-hrs"]
        pdf.set_font("helvetica", "B", 8)
        pdf.set_text_color(255, 255, 255)
        pdf.set_fill_color(*pdfkit.NAVY)
        pdf.set_x(14)
        for w, h in zip(widths, heads):
            pdf.cell(w, 6, h, border=0, fill=True, align="L" if w > 30 else "C")
        pdf.ln(6)
        pdf.set_font("helvetica", "", 9)
        pdf.set_text_color(*pdfkit.INK)
        pdf.set_draw_color(*pdfkit.LINE)
        for r in rows:
            w_, h_ = float(r.get("workers") or 0), float(r.get("hours") or 0)
            pdf.set_x(14)
            pdf.cell(widths[0], 6, C(str(r.get("company", ""))[:44]), border="B")
            pdf.cell(widths[1], 6, C(str(r.get("trade", ""))[:36]), border="B")
            pdf.cell(widths[2], 6, f"{w_:g}", border="B", align="C")
            pdf.cell(widths[3], 6, f"{h_:g}", border="B", align="C")
            pdf.cell(widths[4], 6, f"{w_ * h_:g}", border="B", align="C")
            pdf.ln(6)
        pdf.set_font("helvetica", "B", 9)
        pdf.set_x(14)
        pdf.cell(widths[0] + widths[1], 6, "Total")
        pdf.cell(widths[2], 6, f"{workers}", align="C")
        pdf.cell(widths[3], 6, "")
        pdf.cell(widths[4], 6, f"{hours:g}", align="C")
        pdf.ln(6)

    for key, label, _ in TEXT_FIELDS:
        if str(report.get(key, "")).strip():
            pdfkit._section(pdf, label, report[key])
        if key == "work" and report.get("scheduled"):
            pdfkit._section(pdf, "Baseline schedule shows for this date",
                            "; ".join(report["scheduled"]))

    if report.get("addenda"):
        pdfkit._section(pdf, "Added after signing", "\n".join(
            f"{_stamp(a.get('at', ''))}{' - ' + C(a['by']) if a.get('by') else ''}: {a.get('text', '')}"
            for a in report["addenda"]))

    if photo_items:
        pdf.ln(4)
        if pdf.get_y() > 190:
            pdf.add_page()
        pdf.set_font("helvetica", "B", 8.5)
        pdf.set_text_color(*pdfkit.SAFETY)
        pdf.set_x(14)
        pdf.cell(188, 6, "PHOTOS", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        col, top = 0, pdf.get_y()
        for caption, data in photo_items[:8]:
            if col == 0 and top + 74 > pdfkit.PAGE_H - pdfkit.BOTTOM_MARGIN:
                pdf.add_page()
                top = pdf.get_y()
            x = 14 + col * 96
            try:
                pdf.image(io.BytesIO(data), x=x, y=top, w=92, h=62, keep_aspect_ratio=True)
            except Exception:
                pass
            pdf.set_xy(x, top + 63)
            pdf.set_font("helvetica", "", 7.5)
            pdf.set_text_color(*pdfkit.STEEL)
            pdf.cell(92, 4, C(caption)[:70])
            col += 1
            if col == 2:
                col, top = 0, top + 72
        pdf.set_y(top + (72 if col else 0))

    pdf.ln(8)
    if pdf.get_y() > pdfkit.PAGE_H - pdfkit.BOTTOM_MARGIN - 12:
        pdf.add_page()
    pdf.set_x(14)
    pdf.set_font("helvetica", "", 8)
    pdf.set_text_color(*pdfkit.STEEL)
    pdf.cell(110, 5, f"Prepared by: {C(report.get('prepared_by', ''))}"
                     f"    Signature: __________________________")
    if is_locked(report):
        pdf.ln(5)
        pdf.set_x(14)
        pdf.cell(180, 5, C(f"Signed and locked {_stamp(report['locked_at'])}"
                           + (f" by {report['locked_by']}" if report.get("locked_by") else "")
                           + (f". Reopened and signed again {len(report['reopened'])} time"
                              f"{'s' if len(report['reopened']) != 1 else ''}." if report.get("reopened") else ".")))
    return bytes(pdf.output())


@st.cache_data(show_spinner=False, max_entries=30)
def _pdf_cached(report_json, proj_json, _photo_items):
    return build_pdf(json.loads(report_json), json.loads(proj_json), _photo_items)


def _pdf_for(report, proj):
    by_id = {p["id"]: p for p in photos.list_photos(proj["id"])}
    items = []
    for phid in report.get("photo_ids") or []:
        meta = by_id.get(phid)
        data = photos.photo_bytes(meta) if meta else None
        if data:
            items.append((meta.get("caption") or meta.get("area") or meta.get("name", ""), data))
    slim = {k: proj.get(k, "") for k in ("name", "number", "location")}
    return _pdf_cached(json.dumps(report, sort_keys=True, default=str),
                       json.dumps(slim, sort_keys=True), items)


# ---------------------------------------------------------------------- UI

def _pick_date(iso):
    st.session_state.daily_date = date.fromisoformat(iso)


def render(proj):
    pid = proj["id"]
    ui.title("Daily Report")

    msg = st.session_state.pop("daily_msg", None)
    if msg:
        getattr(st, msg[0])(msg[1])

    reports = _reports(pid)
    today = datetime.now().date()
    st.session_state.setdefault("daily_date", today)

    c_d, c_p, c_b = st.columns([1.1, 2, 1], vertical_alignment="bottom")
    with c_d:
        day = st.date_input("Report date", key="daily_date", format="MM/DD/YYYY", max_value=today)
    iso = day.isoformat()
    existing = reports.get(iso)
    with c_p:
        place = st.text_input("Jobsite city or ZIP (for weather)", key="daily_place",
                              value=proj.get("weather_place") or guess_place(proj.get("location")),
                              placeholder="Annapolis, MD")
    with c_b:
        refetch = st.button("Get weather", key="daily_wx_btn", **compat.stretch(),
                            help="Looks up that day's conditions for the jobsite. You can "
                                 "correct anything it gets wrong before saving.")

    if is_locked(existing):
        _locked_panel(pid, proj, existing)
        _log(pid, proj, reports)
        return

    # ---- weather: fetched once per date into its own fields, which sit
    # OUTSIDE the form so "Get weather" can refill them without touching
    # anything you've typed below.
    wx_cache = st.session_state.setdefault("_daily_wx", {})
    wkeys = {f: f"dwx_{iso}_{f}" for f in ("conditions", "high", "low", "precip", "wind")}
    same_place = place.strip() == (proj.get("weather_place") or "").strip()
    auto = iso not in wx_cache and not existing and proj.get("weather_lat") is not None \
        and same_place
    if refetch or auto:
        try:
            if proj.get("weather_lat") is None or not same_place:
                lat, lon, label = geocode(place)
                projects.update_project(pid, weather_place=place.strip(), weather_lat=lat,
                                        weather_lon=lon, weather_label=label)
            else:
                lat, lon, label = proj["weather_lat"], proj["weather_lon"], \
                    proj.get("weather_label", place)
            wx = fetch_weather(lat, lon, day)
            wx["source"] = f"Open-Meteo, {label}"
            wx_cache[iso] = wx
            if refetch:                       # overwrite what's in the fields
                for f, k in wkeys.items():
                    st.session_state[k] = wx.get(f, "")
        except LookupError as e:
            wx_cache[iso] = {"error": str(e)}
        except Exception as e:
            wx_cache[iso] = {"error": f"Couldn't reach the weather service ({str(e)[:80]}). "
                                      f"Enter the conditions by hand."}
    fetched = wx_cache.get(iso) or {}
    draft = st.session_state.get("_daily_draft", {}).get(iso)
    base = draft or existing or {}
    seed = base.get("weather") or (fetched if not fetched.get("error") else {})
    for f, k in wkeys.items():
        st.session_state.setdefault(k, seed.get(f, ""))

    st.markdown('<div class="module-tag">Weather</div>', unsafe_allow_html=True)
    w1, w2, w3, w4, w5 = st.columns([2.2, 1, 1, 1, 1.3])
    cond = w1.text_input("Conditions", key=wkeys["conditions"], placeholder="Rain until 10am")
    high = w2.text_input("High", key=wkeys["high"])
    low = w3.text_input("Low", key=wkeys["low"])
    precip = w4.text_input("Precip.", key=wkeys["precip"])
    wind = w5.text_input("Wind", key=wkeys["wind"])
    if fetched.get("error"):
        st.caption(f"Weather: {fetched['error']}")
    elif fetched.get("source"):
        st.caption(f"Looked up from {fetched['source']}. It's the area reading, not your "
                   f"site — correct it if it rained on you and not the airport.")

    if existing:
        st.caption(f"A report for {day.strftime('%a %b %d')} is on file — you are editing it. "
                   f"Last saved {str(existing.get('updated', ''))[:16].replace('T', ' ')}.")
    planned = scheduled_on(pid, day)

    # Manpower starts from the last report's crews: the same subs are usually
    # back tomorrow, and re-typing them is the part everyone skips.
    crew = base.get("manpower")
    if crew is None:
        # Whoever signed in at the gate that day is the day's manpower, already counted.
        try:
            import sp_posts as posts
            crew = posts.manpower(pid, iso) or None
        except Exception:
            crew = None
    if crew is None:
        earlier = sorted(d for d in reports if d < iso)
        crew = [dict(r, workers=r.get("workers", 0)) for r in
                (reports[earlier[-1]].get("manpower") or [])] if earlier else []
    crew_df = pd.DataFrame(crew or [{"company": "", "trade": "", "workers": 0, "hours": 8.0}])
    for c, d in (("company", ""), ("trade", ""), ("workers", 0), ("hours", 8.0)):
        if c not in crew_df.columns:
            crew_df[c] = d
    crew_df = crew_df[["company", "trade", "workers", "hours"]]

    ver = f"{iso}_{st.session_state.get('daily_ver', 0)}"
    day_photos = [p for p in photos.list_photos(pid) if str(p.get("taken", ""))[:10] == iso]

    # ---- Talk it: a spoken note is filed into the fields below for review
    if hasattr(st, "audio_input") and plans.has_ai():
        with st.expander("Talk it instead of typing", expanded=False):
            st.caption("Record the day the way you'd tell it — who was on site, what got "
                       "done, deliveries, problems. It's filed into the fields below for you "
                       "to read and correct. Record before you type: filing a recording "
                       "refreshes the form.")
            clip = st.audio_input("Record", key=f"daily_voice_{ver}", label_visibility="collapsed")
            if clip is not None and st.button("File this recording into the report",
                                              key=f"daily_voice_go_{ver}", type="primary"):
                with st.spinner("Listening..."):
                    spoken, err = from_recording(clip.getvalue(),
                                                 getattr(clip, "type", None) or "audio/wav")
                if err is not None:
                    why = str(err) if isinstance(err, ValueError) else \
                        ai.explain_error(ai.classify_error(err), err)
                    st.session_state.daily_msg = ("error", f"**The recording was not filed.** {why}")
                else:
                    merged = _merge_spoken(base, spoken)
                    merged.setdefault("weather", base.get("weather") or {})
                    st.session_state.setdefault("_daily_draft", {})[iso] = merged
                    st.session_state.setdefault("_daily_heard", {})[iso] = spoken["transcript"]
                    crews = len(spoken.get("manpower", []))
                    st.session_state.daily_msg = (
                        "info", f"Recording filed{f' — {crews} crew(s) added to manpower' if crews else ''}. "
                                f"**Read it over, then press Save report.** Nothing has been "
                                f"saved yet.")
                st.session_state.daily_ver = st.session_state.get("daily_ver", 0) + 1
                st.rerun()
        # Outside the expander, so it is in front of you while you check the
        # fields against it -- including anything marked [unclear].
        heard = st.session_state.get("_daily_heard", {}).get(iso)
        if heard and draft:
            st.caption("What was heard, word for word — check the fields below against it:")
            st.markdown(f"> {heard}")

    with st.form(f"daily_form_{ver}"):
        impact = st.selectbox("Weather impact on work", IMPACTS,
                              index=IMPACTS.index(base.get("weather_impact", "None"))
                              if base.get("weather_impact") in IMPACTS else 0)

        st.markdown('<div class="module-tag">Manpower</div>', unsafe_allow_html=True)
        crew_out = st.data_editor(
            crew_df, key=f"daily_crew_{ver}", num_rows="dynamic", hide_index=True,
            **compat.stretch(),
            column_config={
                "company": st.column_config.TextColumn("Company", width="large"),
                "trade": st.column_config.TextColumn("Trade", width="medium"),
                "workers": st.column_config.NumberColumn("Workers", min_value=0, step=1,
                                                         format="%d"),
                "hours": st.column_config.NumberColumn("Hours each", min_value=0.0, step=0.5,
                                                       format="%.1f"),
            })

        st.markdown('<div class="module-tag">The Day</div>', unsafe_allow_html=True)
        if planned:
            st.caption("Baseline schedule shows for this date: " + "; ".join(planned[:12])
                       + (" …" if len(planned) > 12 else ""))
        values = {}
        values["work"] = st.text_area(TEXT_FIELDS[0][1], value=base.get("work", ""), height=130,
                                      placeholder=TEXT_FIELDS[0][2])
        left, right = st.columns(2)
        for i, (key, label, ph) in enumerate(TEXT_FIELDS[1:]):
            with (left if i % 2 == 0 else right):
                values[key] = st.text_area(label, value=base.get(key, ""), height=80,
                                           placeholder=ph)

        labels = {f"{(p.get('area') or p.get('name', 'photo'))[:30]} · "
                  f"{p.get('caption', '')[:30]} [{p['id'][:4]}]": p["id"] for p in day_photos}
        chosen = base.get("photo_ids")
        picked = st.multiselect(
            f"Photos taken this day ({len(day_photos)} in the library)", list(labels),
            default=[l for l, i in labels.items() if chosen is None or i in chosen][:8],
            max_selections=8, disabled=not day_photos,
            help="Photos are matched by the date they were taken. Add them in the Photos tab.")

        f1, f2 = st.columns(2)
        prepared = f1.text_input("Prepared by", value=base.get("prepared_by")
                                 or st.session_state.get("daily_by", ""))
        company = f2.text_input("Company (on the letterhead)",
                                value=base.get("company") or projects.company(proj))

        b1, b2, _ = st.columns([1.2, 1.6, 2])
        save = b1.form_submit_button("Save report", type="primary")
        tidy = plans.has_ai() and b2.form_submit_button(
            "Tidy wording with AI",
            help="Rewrites your notes as clear sentences. Adds no facts. The result comes "
                 "back here for you to read before you save.")

    if not (save or tidy):
        _saved_panel(proj, existing)
        _log(pid, proj, reports)
        return

    rows = crew_out.fillna({"workers": 0, "hours": 0}).fillna("").to_dict("records")
    rows = [r for r in rows if str(r.get("company", "")).strip() or float(r.get("workers") or 0)]
    report = {
        "project_id": pid, "date": iso, "prepared_by": prepared.strip(),
        "company": company.strip(),
        "weather": {"conditions": cond.strip(), "high": high.strip(), "low": low.strip(),
                    "precip": precip.strip(), "wind": wind.strip(),
                    # only credited to the service if you left its figures alone
                    "source": fetched.get("source", "") if fetched and not fetched.get("error")
                    and (high.strip(), low.strip()) == (fetched.get("high"), fetched.get("low"))
                    else ""},
        "weather_impact": impact, "manpower": rows, "scheduled": planned,
        "photo_ids": [labels[l] for l in picked],
        "created": (existing or {}).get("created") or datetime.now().isoformat(),
        "updated": datetime.now().isoformat(),
    }
    report.update({k: v.strip() for k, v in values.items()})

    if tidy:
        with st.spinner("Tidying wording..."):
            better, err = polish({k: report[k] for k, _, _ in TEXT_FIELDS})
        if err is not None:
            st.session_state.daily_msg = (
                "error", "**The wording was not changed** — "
                         + ai.explain_error(ai.classify_error(err), err))
        else:
            report.update(better)
            st.session_state.daily_msg = (
                "info", "Wording tidied — **read it over, then press Save report.** "
                        "Nothing has been saved yet.")
        st.session_state.setdefault("_daily_draft", {})[iso] = report
        st.session_state.daily_ver = st.session_state.get("daily_ver", 0) + 1
        st.rerun()

    if not report["work"] and not rows:
        st.warning("Add the work performed or the manpower before saving.")
        return
    try:
        _pdf_for(report, proj)                    # prove it prints before it's on file
    except Exception as e:
        st.error(f"The PDF couldn't be built, so nothing was saved: {e}")
        return
    status = _save(pid, report)
    st.session_state.daily_by = prepared.strip()
    st.session_state.get("_daily_draft", {}).pop(iso, None)
    st.session_state.daily_ver = st.session_state.get("daily_ver", 0) + 1
    workers, hours = manpower_totals(rows)
    note = projects.save_note(status)
    st.session_state.daily_msg = ("warning", note) if note else (
        "success", f"Daily report for {day.strftime('%a %b %d')} saved — {workers} workers, "
                   f"{hours:g} man-hours.")
    st.rerun()


def _saved_panel(proj, report):
    if not report:
        return
    workers, hours = manpower_totals(report.get("manpower"))
    day = date.fromisoformat(report["date"])
    with st.container(border=True, key="spcard_daily_saved"):
        c1, c2 = st.columns([3, 1.3], vertical_alignment="center")
        c1.markdown(f"**{day.strftime('%A, %B %d')}** — {workers} workers · {hours:g} man-hours"
                    f" · {weather_line(report.get('weather')) or 'no weather recorded'}")
        try:
            c2.download_button(
                "Download PDF", _pdf_for(report, proj),
                f"Daily_{report['date']}_{proj.get('number') or proj.get('name', 'project')}.pdf",
                "application/pdf", key="daily_dl", type="primary", **compat.stretch())
        except Exception as e:
            c2.caption(f"PDF failed: {e}")
        if not is_locked(report):
            c3, c4 = st.columns([3, 1.3], vertical_alignment="center")
            c3.caption("When the day is final, sign it. A signed report can't be edited afterwards: "
                       "corrections are added underneath with a name and a time, so the record of the "
                       "day reads the same next month as it does tonight.")
            if c4.button("Sign and lock", key="daily_sign", **compat.stretch()):
                report["locked_at"], report["locked_by"] = datetime.now().isoformat(), _me(report)
                note = projects.save_note(_save(report["project_id"], report, signed=True))
                if note:
                    report["locked_at"] = ""
                st.session_state.daily_msg = ("warning", note) if note else (
                    "success", f"Signed and locked. Corrections from here on are added underneath it.")
                st.rerun()


def _locked_panel(pid, proj, report):
    st.info(f"**Signed and locked** {_stamp(report['locked_at'])}"
            + (f" by {report['locked_by']}" if report.get("locked_by") else "")
            + ". It can't be edited. Anything to correct or add goes underneath and prints with the report.")
    _saved_panel(proj, report)
    for a in report.get("addenda") or []:
        st.markdown(f"**Added {_stamp(a.get('at', ''))}{' by ' + a['by'] if a.get('by') else ''}:** {a.get('text', '')}")
    with st.form("daily_addendum", clear_on_submit=True, border=True):
        text = st.text_area("Correction or addition", height=80,
                            placeholder="Electrician had 4 on site, not 3. Inspector arrived 2:15, not 1:30.")
        if st.form_submit_button("Add to the record", type="primary") and text.strip():
            report.setdefault("addenda", []).append(
                {"at": datetime.now().isoformat(), "by": _me(), "text": text.strip()})
            report["updated"] = datetime.now().isoformat()
            note = projects.save_note(_save(pid, report, signed=True))
            if note:
                report["addenda"].pop()
            st.session_state.daily_msg = ("warning", note) if note else ("success", "Added to the record.")
            st.rerun()
    if not users.on() or users.is_owner():
        with st.expander("Reopen for editing", expanded=bool(st.session_state.get("_daily_reopen_ask"))):
            st.caption("For a report signed by mistake. The reopening is recorded on the report with "
                       "your name and the time, and it prints." + (" Only the owner of this copy can do this."
                                                                   if users.on() else ""))
            if not st.session_state.get("_daily_reopen_ask"):
                if st.button("Reopen this report", key="daily_reopen"):
                    st.session_state["_daily_reopen_ask"] = True
                    st.rerun()
            else:
                c1, c2, _ = st.columns([1.4, 1, 3])
                if c1.button("Yes, reopen it", key="daily_reopen_yes", type="primary", **compat.stretch()):
                    was = report["locked_at"]
                    report.setdefault("reopened", []).append({"at": datetime.now().isoformat(), "by": _me()})
                    report["locked_at"] = ""
                    note = projects.save_note(_save(pid, report, signed=True))
                    if note:
                        report["locked_at"] = was
                        report["reopened"].pop()
                    st.session_state.pop("_daily_reopen_ask", None)
                    st.session_state.daily_msg = ("warning", note) if note else (
                        "info", "Reopened. Edit it, save, and sign it again.")
                    st.rerun()
                if c2.button("Cancel", key="daily_reopen_no", **compat.stretch()):
                    st.session_state.pop("_daily_reopen_ask", None)
                    st.rerun()


def _log(pid, proj, reports):
    if not reports:
        return
    st.divider()
    st.markdown('<div class="module-tag">Report Log</div>', unsafe_allow_html=True)
    rows, lost, total_hours = [], 0, 0.0
    for iso in sorted(reports, reverse=True):
        r = reports[iso]
        workers, hours = manpower_totals(r.get("manpower"))
        total_hours += hours
        lost += r.get("weather_impact") == "Lost day"
        rows.append({"Date": date.fromisoformat(iso).strftime("%a %m/%d/%y"),
                     "Workers": workers, "Man-hours": hours,
                     "Weather": weather_line(r.get("weather"))[:60],
                     "Impact": r.get("weather_impact", ""),
                     "Delays / issues": str(r.get("delays", ""))[:120],
                     "Signed": "Yes" if is_locked(r) else "",
                     "By": r.get("prepared_by", "")})
    st.caption(f"{len(reports)} reports · {total_hours:,.0f} man-hours logged"
               + (f" · **{lost} weather day{'s' if lost != 1 else ''} lost**" if lost else ""))
    df = pd.DataFrame(rows)
    st.dataframe(df, hide_index=True, **compat.stretch())
    c1, c2, c3 = st.columns([1.6, 1, 1], vertical_alignment="bottom")
    with c1:
        pick = st.selectbox("Open a report", sorted(reports, reverse=True), key="daily_pick",
                            format_func=lambda i: date.fromisoformat(i).strftime("%A, %B %d, %Y"),
                            label_visibility="collapsed")
    c2.button("Open this date", key="daily_open", on_click=_pick_date, args=(pick,),
              **compat.stretch())
    c3.download_button("Download log (.csv)", df.to_csv(index=False).encode("utf-8"),
                       f"Daily_Log_{proj.get('number') or proj.get('name', 'project')}.csv",
                       "text/csv", key="daily_csv", **compat.stretch())
