"""Progress: what has been marked off on the drawings, added up.

The marking happens in the Plan Room (the Track tool). A receptacle is a
point, a wall or a duct is a run, a ceiling or a floor is an area; each is
tapped from one stage to the next. This module only counts. It reads the
markers saved with each sheet and answers: how far along is each kind of
thing, by sheet and by room; what moved on a given day; how fast it is
going; how that compares with the schedule; and how to say all of it in a
daily report or a one-page update.

Nothing here is estimated by AI. A percentage is what has reached a stage
over what has been marked out -- so it is only as complete as the marking
is. A pace is what was marked per day on the days something was marked, and
a projection from it says how many days it rests on.
"""
import io
import math
import time
from datetime import date, datetime, timedelta

import streamlit as st
from fpdf.enums import XPos, YPos
from PIL import Image, ImageDraw

import sp_ai as ai
import sp_compat as compat
import sp_daily as daily
import sp_firebase as firebase
import sp_photos as photos
import sp_projects as projects
import sp_rfi as pdfkit
import sp_schedule as schedule
import sp_viewer as viewer
from sp_config import COL_TRACK_PHOTOS, TRACK_LAYERS

LAYER = {L["id"]: L for L in TRACK_LAYERS}
RUNS = {L["id"] for L in TRACK_LAYERS if L.get("kind") == "run"}
AREAS = {L["id"] for L in TRACK_LAYERS if L.get("kind") == "area"}
ROOMS = {L["id"] for L in TRACK_LAYERS if L.get("role") == "room"}
PACE_DAYS = 14               # how far back a pace looks
NO_ROOM = "Not in an outlined room"


# ------------------------------------------------------------------ reading

def tracked(pid, sig, drawing_index):
    """[(page, sheet label, marker)] for everything tracked. Room outlines
    are not progress and are left out (see rooms())."""
    out = []
    for page, state in viewer._markups(pid, sig).items():
        if not isinstance(page, int):
            continue
        label = str(drawing_index.get(str(page), f"Page {page}"))
        for t in state.get("track") or []:
            if t["l"] not in ROOMS:
                out.append((page, label, t))
    return out


def rooms(pid, sig):
    """{page: [(room name, outline)]}"""
    out = {}
    for page, state in viewer._markups(pid, sig).items():
        if isinstance(page, int):
            found = [(t.get("name") or "Room", t["pts"]) for t in state.get("track") or []
                     if t["l"] in ROOMS]
            if found:
                out[page] = found
    return out


def room_of(page, t, by_page):
    """The room a tracked item belongs to. A point or an area belongs to the
    room it sits in. A wall usually IS the edge of a room, so a run also
    belongs to a room when its middle is within about 18 real inches of the
    outline -- the first such room, since a shared wall can only be counted
    once."""
    spot = viewer.anchor(t)
    found = by_page.get(page, [])
    for name, outline in found:
        if viewer.inside(spot, outline):
            return name
    if t.get("pts") and t["l"] in RUNS:
        reach = 18.0 / t["k"] if t.get("k") else 0.35
        for name, outline in found:
            for a, b in zip(outline, outline[1:] + outline[:1]):
                dx, dy = b[0] - a[0], b[1] - a[1]
                u = 0 if not (dx or dy) else max(0, min(1, ((spot[0] - a[0]) * dx + (spot[1] - a[1]) * dy) / (dx * dx + dy * dy)))
                if math.hypot(spot[0] - (a[0] + u * dx), spot[1] - (a[1] + u * dy)) <= reach:
                    return name
    return NO_ROOM


def amount(t):
    """How much one marker stands for: 1 for a point, feet for a run, square feet for an area."""
    if t["l"] in RUNS:
        return viewer.run_feet(t)
    if t["l"] in AREAS:
        return viewer.area_sf(t)
    return 1


def unit(L):
    return " ft" if L["id"] in RUNS else " SF" if L["id"] in AREAS else ""


def _n(v):
    return f"{round(v):,}"


def _short(L):
    return L["name"].split(" (")[0]


TYPED = {L["id"]: {k["id"]: k["name"] for k in L["types"]} for L in TRACK_LAYERS if L.get("types")}


def type_name(t):
    """Which finish an outline is ("Tile", "Paint", or the name the user gave
    one that isn't on the list). "" for a layer that has no types."""
    names = TYPED.get(t["l"])
    if not names:
        return ""
    if t.get("f") == "other" or t.get("f") not in names:
        return t.get("fn") or "Unspecified"
    return names[t["f"]]


def by_type(rows, layer_id):
    """{finish name: [amount at stage 0, 1, 2, ...]} for a layer with types."""
    out = {}
    for _, _, t in rows:
        if t["l"] == layer_id:
            slot = out.setdefault(type_name(t), [0] * (len(LAYER[layer_id]["stages"]) + 1))
            if 0 <= t["s"] < len(slot):
                slot[t["s"]] += amount(t)
    return out


def totals(rows):
    """{layer id: {"total", "by_stage": [amount at stage 0, 1, 2, ...]}}"""
    out = {L["id"]: {"total": 0, "by_stage": [0] * (len(L["stages"]) + 1)}
           for L in TRACK_LAYERS if L["id"] not in ROOMS}
    for _, _, t in rows:
        o = out.get(t["l"])
        if o and 0 <= t["s"] < len(o["by_stage"]):
            o["total"] += amount(t)
            o["by_stage"][t["s"]] += amount(t)
    return out


def in_use(rows):
    tot = totals(rows)
    return [L for L in TRACK_LAYERS if L["id"] in tot and tot[L["id"]]["total"]], tot


# ------------------------------------------------------------------- saying

def day_lines(rows, day_iso):
    """What was marked on one day, as sentences for a daily report. A marker
    tapped through two stages in a day is reported at each: both happened."""
    lines = []
    for L in TRACK_LAYERS:
        # a layer with types is reported one finish at a time: "Finishes, Tile: ..."
        kinds = sorted({type_name(t) for _, _, t in rows if t["l"] == L["id"]}) if L["id"] in TYPED else [""]
        for kind in kinds:
            for k, stage in enumerate(L["stages"], 1):
                by_sheet = {}
                for _, label, t in rows:
                    if t["l"] == L["id"] and type_name(t) == kind \
                            and (t.get("ts") or {}).get(str(k)) == day_iso:
                        num = label.split(" - ")[0]
                        by_sheet[num] = by_sheet.get(num, 0) + amount(t)
                n = round(sum(by_sheet.values()))
                if n:
                    u = L["unit"] + ("s" if n != 1 and not unit(L) else "")
                    where = ", ".join(f"{s} ({_n(c)})" for s, c in sorted(by_sheet.items()))
                    name = _short(L) + (f", {kind}" if kind else "")
                    lines.append(f"{name}: {_n(n)} {u} {stage['name'].lower()} — {where}.")
    return lines


def brief_lines(rows):
    """One line per layer in use, for the Today page."""
    out = []
    used, tot = in_use(rows)
    for L in used:
        t, u = tot[L["id"]], unit(L)
        done = t["by_stage"][-1]
        mid = " · ".join(f"{_n(t['by_stage'][k])}{u} {s['name'].lower()}"
                         for k, s in enumerate(L["stages"][:-1], 1) if round(t["by_stage"][k]))
        out.append(f"{_short(L)} — {_n(done)} of {_n(t['total'])}{u} "
                   f"{L['stages'][-1]['name'].lower()} ({round(100 * done / t['total'])}%)"
                   + (f" · {mid}" if mid else "")
                   + (f" · {_n(t['by_stage'][0])}{u} not started" if round(t["by_stage"][0]) else ""))
    return out


def _reached(rows, layer_id, k):
    """Amount of a layer that has reached stage k or gone past it."""
    return sum(amount(t) for _, _, t in rows if t["l"] == layer_id and t["s"] >= k)


def pace(rows, today=None):
    """How fast each stage is going, and how long is left at that rate.

    -> [{"layer", "stage", "rate", "days_marked", "left", "days_left", "unit"}]
    A rate is what reached the stage per day ON THE DAYS SOMETHING WAS
    MARKED, over the last two weeks. Days nobody marked anything are not
    counted as zero-production days, because they may only be days nobody
    opened the app.
    """
    today = today or date.today()
    since = (today - timedelta(days=PACE_DAYS)).isoformat()
    out = []
    used, tot = in_use(rows)
    for L in used:
        for k, stage in enumerate(L["stages"], 1):
            per_day = {}
            for _, _, t in rows:
                d = (t.get("ts") or {}).get(str(k))
                if t["l"] == L["id"] and d and d >= since:
                    per_day[d] = per_day.get(d, 0) + amount(t)
            if not per_day:
                continue
            rate = sum(per_day.values()) / len(per_day)
            left = tot[L["id"]]["total"] - _reached(rows, L["id"], k)
            out.append({"layer": L, "stage": stage["name"], "rate": rate, "days_marked": len(per_day),
                        "left": left, "days_left": math.ceil(left / rate) if rate > 0 and left > 0.5 else 0,
                        "unit": unit(L) or f" {L['unit']}s"})
    return out


def pace_lines(rows, today=None):
    out = []
    for p in pace(rows, today):
        basis = f"{p['days_marked']} day{'s' if p['days_marked'] != 1 else ''} of marking"
        if p["left"] <= 0.5:
            out.append(f"{_short(p['layer'])}, {p['stage'].lower()}: all of it is there.")
        else:
            out.append(f"{_short(p['layer'])}, {p['stage'].lower()}: about {_n(p['rate'])}{p['unit']} a day "
                       f"(from {basis}); {_n(p['left'])}{p['unit']} to go, about {p['days_left']} more "
                       f"working day{'s' if p['days_left'] != 1 else ''} at that rate.")
    return out


def schedule_lines(pid, rows, today=None):
    """Progress set against the schedule: [(line, tone)] with tone "behind",
    "ok" or "ahead". A layer's stage is matched to a schedule task by words
    in the task's name (sp_config: "schedule"); the expected share by today
    is a straight line from the task's start to its finish."""
    today = today or date.today()
    try:
        plan = schedule.read_plan(projects.latest_payload(pid, "timeline"))
        tasks = schedule.scheduled(plan) if plan and plan.get("tasks") else []
    except Exception:
        tasks = []
    if not tasks:
        return []
    out = []
    used, tot = in_use(rows)
    for L in used:
        for k, words in sorted((L.get("schedule") or {}).items()):
            k = int(k)
            task = next((t for t in tasks if any(w in str(t["task"]).lower() for w in words)), None)
            if not task or k > len(L["stages"]):
                continue
            # Against the PLAN's dates (the baseline's, once one is taken): the
            # forecast moves to suit what has happened, so being measured against
            # it would always read "on track".
            p0 = task.get("base_start") or task.get("plan_start") or task["start"]
            p1 = task.get("base_end") or task.get("plan_end") or task["end"]
            span = max(1, (p1 - p0).days + 1)
            want = min(1.0, max(0.0, ((today - p0).days + 1) / span))
            have = _reached(rows, L["id"], k) / tot[L["id"]]["total"]
            gap = round(100 * (have - want))
            tone = "behind" if gap <= -10 else "ahead" if gap >= 10 else "ok"
            verdict = (f"behind by {-gap} points" if tone == "behind"
                       else f"ahead by {gap} points" if tone == "ahead" else "on track")
            out.append((f"{_short(L)}, {L['stages'][k - 1]['name'].lower()}: the schedule's "
                        f"“{task['task']}” ({p0:%b} {p0.day} to "
                        f"{p1:%b} {p1.day}) calls for {round(100 * want)}% by today; "
                        f"{round(100 * have)}% is marked — {verdict}.", tone))
    return out


def by_room(rows, by_page):
    """{room: {layer id: [amount at each stage]}}"""
    out = {}
    for page, _, t in rows:
        room = room_of(page, t, by_page)
        slot = out.setdefault(room, {}).setdefault(t["l"], [0] * (len(LAYER[t["l"]]["stages"]) + 1))
        if 0 <= t["s"] < len(slot):
            slot[t["s"]] += amount(t)
    return out


# ------------------------------------------------------------------- photos

def _photos(pid):
    store = st.session_state.setdefault("_track_photos", {})
    if pid not in store:
        store[pid] = firebase.doc_list(COL_TRACK_PHOTOS, where=("project_id", "==", pid), limit=3000) \
            if firebase.is_live() else []
    return store[pid]


def photo_ids(pid, sig, page):
    """Ids of the tracked items on a sheet that have a photo."""
    return sorted({p["marker"] for p in _photos(pid)
                   if p.get("page") == int(page) and (not p.get("sig") or p["sig"] == sig)})


def _photo_bytes(p):
    return st.session_state.get("_track_blobs", {}).get(p["key"]) or photos._remote_bytes(p["key"])


def photo_panel(proj, page):
    """Under the viewer: add a photo to the tracked item that was picked with
    the Photo mode, and see the ones it has."""
    pick = st.session_state.get("_track_photo")
    if not pick or pick.get("page") != int(page):
        return
    pid, sig = proj["id"], proj.get("pdf_sig", "")
    mine = [p for p in _photos(pid) if p.get("marker") == pick["id"] and p.get("page") == int(page)]
    with st.container(border=True):
        c1, c2 = st.columns([5, 1], vertical_alignment="center")
        c1.markdown(f"**Photos — {pick.get('label') or 'tracked item'}** · {len(mine)} on file")
        if c2.button("Done", key="tp_done", **compat.stretch()):
            st.session_state.pop("_track_photo", None)
            st.rerun()
        if mine:
            cols = st.columns(4)
            for k, p in enumerate(sorted(mine, key=lambda p: p.get("at", ""), reverse=True)[:8]):
                data = _photo_bytes(p)
                if data:
                    cols[k % 4].image(data, caption=str(p.get("at", ""))[:16].replace("T", " "),
                                      **compat.stretch())
        up = st.file_uploader("Add a photo (before it gets covered is the one that matters)",
                              type=["jpg", "jpeg", "png", "heic", "heif", "webp"],
                              key=f"tp_up_{pick['id']}_{len(mine)}")
        if up is not None and st.button("Save photo", type="primary", key="tp_save"):
            try:
                data, _ = photos._prepare(up)
            except Exception as e:
                st.error(f"That photo could not be read ({type(e).__name__}).")
                return
            key = f"projects/{pid}/track/{pick['id']}_{int(time.time())}.jpg"
            st.session_state.setdefault("_track_blobs", {})[key] = data
            firebase.upload_bytes(key, data, "image/jpeg")
            rec = {"id": f"{pid}_{pick['id']}_{int(time.time())}", "project_id": pid, "sig": sig,
                   "page": int(page), "marker": pick["id"], "label": pick.get("label", ""),
                   "key": key, "at": datetime.now().isoformat()}
            _photos(pid).append(rec)
            ok = firebase.doc_set(COL_TRACK_PHOTOS, rec["id"], rec)
            warn = projects.save_note("cloud" if ok else ("lost" if firebase.is_live() else "session"))
            if warn:
                st.session_state["_prog_msg"] = ("warning", warn)
            st.rerun()


# ------------------------------------------------------------------- report

def _rgb(hex_):
    return tuple(int(hex_[i:i + 2], 16) for i in (1, 3, 5))


def sheet_picture(file_bytes, page, state, dpi=70):
    """One sheet with its markers drawn on it, as JPEG bytes."""
    w_in, _ = ai.page_inches(file_bytes, page)
    base = ai._raster(ai.doc_key(file_bytes), file_bytes, page, max(300, round(w_in * dpi))).convert("RGBA")
    px = base.width / w_in
    over = Image.new("RGBA", base.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    P = lambda q: (q[0] * px, q[1] * px)
    items = sorted(state.get("track") or [], key=lambda t: (t["l"] not in AREAS, "pts" not in t))
    for t in items:
        L = LAYER.get(t["l"])
        if not L:
            continue
        col = _rgb(L["stages"][t["s"] - 1]["color"]) if t["s"] > 0 else (134, 142, 150)
        if t["l"] in ROOMS:
            pts = [P(q) for q in t["pts"]]
            d.line(pts + pts[:1], fill=(54, 79, 199, 255), width=2)
            cx, cy = P(viewer.anchor(t))
            d.text((cx - 3 * len(t.get("name", "")), cy - 5), t.get("name", ""), fill=(54, 79, 199, 255))
        elif t["l"] in AREAS:
            pts = [P(q) for q in t["pts"]]
            d.polygon(pts, fill=col + (80 if t["s"] > 0 else 30,), outline=col + (255,))
        elif t.get("pts"):
            d.line([P(q) for q in t["pts"]], fill=col + (235,), width=max(4, round(px * 0.07)))
        else:
            x, y = P([t["x"], t["y"]])
            r = max(4, round(px * 0.06))
            d.ellipse([x - r, y - r, x + r, y + r], fill=col + (235,) if t["s"] > 0 else (255, 255, 255, 200),
                      outline=(40, 40, 40, 255), width=1)
    out = Image.alpha_composite(base, over).convert("RGB")
    buf = io.BytesIO()
    out.save(buf, format="JPEG", quality=80)
    base.close()
    return buf.getvalue(), out.width, out.height


def build_report(proj, company, rows, by_page, file_bytes, drawing_index, today=None):
    """The one-page update, plus the sheets with their markers on."""
    today = today or date.today()
    C = pdfkit._clean
    pdf = pdfkit._RFIDoc(company, 0, title="PROGRESS REPORT", tag=f"{today:%b} {today.day}, {today.year}")
    pdf.add_page()
    pdfkit._field_grid(pdf, [
        ("Project", f"{proj.get('name', '')}{'  |  #' + proj['number'] if proj.get('number') else ''}"),
        ("Location", proj.get("location", "")),
        ("As of", f"{today:%A, %B} {today.day}, {today.year}"),
    ])

    def head(text):
        pdf.ln(4)
        if pdf.get_y() > 250:
            pdf.add_page()
        pdf.set_fill_color(*pdfkit.NAVY)
        pdf.set_text_color(255, 255, 255)
        pdf.set_font("helvetica", "B", 10)
        pdf.set_x(14)
        pdf.cell(188, 7, C(f"  {text.upper()}"), fill=True, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.set_text_color(*pdfkit.INK)

    def line(text, size=9.2, bold=False, color=None):
        if pdf.get_y() > 265:
            pdf.add_page()
        pdf.set_x(16)
        pdf.set_font("helvetica", "B" if bold else "", size)
        pdf.set_text_color(*(color or pdfkit.INK))
        pdf.multi_cell(184, 4.8, C(text))

    used, tot = in_use(rows)
    head("Where things stand")
    for L in used:
        t, u = tot[L["id"]], unit(L)
        done = t["by_stage"][-1]
        pdf.ln(1.5)
        line(f"{L['name']}: {_n(done)} of {_n(t['total'])}{u} {L['stages'][-1]['name'].lower()} "
             f"({round(100 * done / t['total'])}%)", bold=True)
        # a bar: each stage's share, in its colour
        x, y, w = 16, pdf.get_y() + 0.8, 184
        pdf.set_fill_color(225, 228, 232)
        pdf.rect(x, y, w, 3.2, style="F")
        for k in range(1, len(L["stages"]) + 1):
            share = t["by_stage"][k] / t["total"]
            pdf.set_fill_color(*_rgb(L["stages"][k - 1]["color"]))
            pdf.rect(x, y, w * share, 3.2, style="F")
            x += w * share
        pdf.set_y(y + 4.6)
        line(" | ".join([f"Not started {_n(t['by_stage'][0])}{u}"] +
                        [f"{s['name']} {_n(t['by_stage'][k])}{u}" for k, s in enumerate(L["stages"], 1)]),
             size=8, color=pdfkit.STEEL)
        if L["id"] in TYPED:
            for kind, c in sorted(by_type(rows, L["id"]).items()):
                line(f"   {kind}: {round(100 * c[-1] / sum(c)) if sum(c) else 0}% "
                     f"{L['stages'][-1]['name'].lower()} of {_n(sum(c))}{u}"
                     + "".join(f", {_n(c[k])}{u} {s['name'].lower()}"
                               for k, s in enumerate(L["stages"][:-1], 1) if round(c[k])), size=8.4)

    sched = schedule_lines(proj["id"], rows, today)
    if sched:
        head("Against the schedule")
        for text, tone in sched:
            line(text, color=(190, 40, 40) if tone == "behind" else None)
    pl = pace_lines(rows, today)
    if pl:
        head("Pace")
        for text in pl:
            line(text)
    rooms_ = by_room(rows, by_page)
    if len(rooms_) > 1 or NO_ROOM not in rooms_:
        head("By room")
        for room in sorted(rooms_, key=lambda r: (r == NO_ROOM, r)):
            bits = []
            for L in used:
                c = rooms_[room].get(L["id"])
                if c and sum(c):
                    bits.append(f"{_short(L)} {round(100 * c[-1] / sum(c))}% {L['stages'][-1]['name'].lower()}"
                                f" ({_n(sum(c))}{unit(L)})")
            if bits:
                line(f"{room}: " + "; ".join(bits))
    today_lines = day_lines(rows, today.isoformat())
    if today_lines:
        head("Marked today")
        for text in today_lines:
            line(text)

    pages = sorted({page for page, _, _ in rows})[:6]
    for page in pages:
        state = viewer._markups(proj["id"], proj.get("pdf_sig", "")).get(page) or {}
        try:
            jpeg, w, h = sheet_picture(file_bytes, page, state)
        except Exception:
            continue
        pdf.add_page()
        head(str(drawing_index.get(str(page), f"Page {page}")))
        width = 188
        height = width * h / w
        if height > 215:
            height, width = 215, 215 * w / h
        pdf.image(io.BytesIO(jpeg), x=14, y=pdf.get_y() + 2, w=width, h=height)
        pdf.set_y(pdf.get_y() + height + 5)
        line("Grey: not started.  Yellow: first stage.  Orange / blue: in between.  Green: finished.  "
             "Blue dashed outline: a room.", size=7.8, color=pdfkit.STEEL)
    pdf.ln(4)
    line("Counted from what has been marked on the drawings. If the marking is behind, so is this "
         "report. Pace is what was marked per day on days something was marked.", size=7.5,
         color=pdfkit.STEEL)
    return bytes(pdf.output())


# ------------------------------------------------------------------------ UI

def render(proj, drawing_index, file_bytes=None):
    pid, sig = proj["id"], proj.get("pdf_sig", "")
    st.markdown('<div class="section-title">Progress</div>', unsafe_allow_html=True)
    st.caption("What has been marked off on the drawings, added up. Mark items in the Plan "
               "Room with the **Track** tool: place markers, find walls, draw runs and areas, "
               "then tap each one as it moves through its stages.")
    msg = st.session_state.pop("_prog_msg", None)
    if msg:
        getattr(st, msg[0], st.info)(msg[1])
    rows = tracked(pid, sig, drawing_index)
    if not rows:
        st.info("Nothing is being tracked yet. Open a plan in the Plan Room, choose Track in "
                "the toolbar, and place the first markers.")
        return
    by_page = rooms(pid, sig)
    used, tot = in_use(rows)

    for L in used:
        t, u = tot[L["id"]], unit(L)
        with st.container(border=True):
            done = t["by_stage"][-1]
            st.markdown(f"**{L['name']}** · {_n(t['total'])}{u} tracked · "
                        f"{round(100 * done / t['total'])}% {L['stages'][-1]['name'].lower()}")
            cols = st.columns(len(L["stages"]) + 1)
            cols[0].metric("Not started", _n(t["by_stage"][0]) + u)
            for k, s in enumerate(L["stages"], 1):
                reached = sum(t["by_stage"][k:])
                cols[k].metric(s["name"], _n(t["by_stage"][k]) + u,
                               help=f"{_n(reached)}{u} of {_n(t['total'])}{u} have reached this "
                                    f"stage or beyond.")
            st.progress(min(1.0, done / t["total"]))
            if L["id"] in TYPED:
                kinds = [dict({"Finish": kind, "Not started": round(c[0])},
                              **{s["name"]: round(c[k]) for k, s in enumerate(L["stages"], 1)},
                              **{"Total (SF)": round(sum(c)),
                                 "% at last stage": f"{round(100 * c[-1] / sum(c)) if sum(c) else 0}%"})
                         for kind, c in sorted(by_type(rows, L["id"]).items())]
                st.dataframe(kinds, hide_index=True, **compat.stretch(),
                             height=min(360, 40 + 35 * len(kinds)))
            sheets = {}
            for _, label, m in rows:
                if m["l"] == L["id"]:
                    sheets.setdefault(label, [0] * (len(L["stages"]) + 1))[m["s"]] += amount(m)
            table = [dict({"Sheet": label, "Not started": round(c[0])},
                          **{s["name"]: round(c[k]) for k, s in enumerate(L["stages"], 1)},
                          **{"Total" + (f" ({u.strip()})" if u else ""): round(sum(c))})
                     for label, c in sorted(sheets.items())]
            st.dataframe(table, hide_index=True, **compat.stretch(),
                         height=min(320, 40 + 35 * len(table)))

    # ---- by room -----------------------------------------------------------
    st.markdown('<div class="module-tag">By room</div>', unsafe_allow_html=True)
    if not by_page:
        st.caption("No rooms are outlined yet. In the Track tool choose **Rooms**, outline each "
                   "room once and name it; everything inside is then counted for that room.")
    else:
        rooms_ = by_room(rows, by_page)
        table = []
        for room in sorted(rooms_, key=lambda r: (r == NO_ROOM, r)):
            row = {"Room": room}
            for L in used:
                c = rooms_[room].get(L["id"])
                row[_short(L)] = (f"{round(100 * c[-1] / sum(c))}% · {_n(sum(c))}{unit(L)}"
                                  if c and sum(c) else "")
            table.append(row)
        st.dataframe(table, hide_index=True, **compat.stretch(), height=min(360, 40 + 35 * len(table)))
        st.caption("Each cell: share at the last stage, and how much is tracked there.")

    # ---- pace and schedule -------------------------------------------------
    sched = schedule_lines(pid, rows)
    if sched:
        st.markdown('<div class="module-tag">Against the schedule</div>', unsafe_allow_html=True)
        for text, tone in sched:
            st.markdown(f"- {':red[●]' if tone == 'behind' else ':green[●]'} {text}")
    pl = pace_lines(rows)
    if pl:
        st.markdown('<div class="module-tag">Pace</div>', unsafe_allow_html=True)
        for text in pl:
            st.markdown(f"- {text}")
        st.caption("A rate counts only days something was marked, over the last two weeks. One "
                   "or two days of marking is a thin basis; it firms up as you go.")

    # ---- by day ------------------------------------------------------------
    st.markdown('<div class="module-tag">By day</div>', unsafe_allow_html=True)
    c1, c2 = st.columns([1.2, 4], vertical_alignment="bottom")
    day = c1.date_input("Day", value=date.today(), format="MM/DD/YYYY", key="prog_day")
    lines = day_lines(rows, day.isoformat())
    if not lines:
        st.caption(f"Nothing was marked on {day:%A, %B} {day.day}.")
    else:
        for line in lines:
            st.markdown(f"- {line}")
        if c2.button("Add these lines to that day's daily report", key="prog_to_daily",
                     help="They go into Work performed as a draft. Nothing is saved until you "
                          "read the report and save it."):
            n = daily.add_to_work(pid, day.isoformat(), lines)
            st.session_state["_prog_msg"] = (
                ("success", f"Added {n} line{'s' if n != 1 else ''} to the {day:%b} {day.day} report "
                            f"as a draft. Open the Daily Report tab, check it, and save.")
                if n else ("info", "Those lines are already in that day's report."))
            st.rerun()

    # ---- the report --------------------------------------------------------
    st.markdown('<div class="module-tag">Progress report</div>', unsafe_allow_html=True)
    r1, r2, _ = st.columns([1.6, 1.6, 3])
    if file_bytes is not None and r1.button("Build the report", key="prog_build", **compat.stretch(),
                                            help="One page of where things stand, then each "
                                                 "sheet with its markers drawn on."):
        with st.spinner("Drawing the sheets..."):
            st.session_state["_prog_report"] = build_report(
                proj, projects.company(proj), rows, by_page, file_bytes, drawing_index)
        st.rerun()
    if st.session_state.get("_prog_report"):
        r2.download_button("Download (PDF)", key="prog_pdf", type="primary", **compat.stretch(),
                           data=st.session_state["_prog_report"],
                           file_name=f"Progress_{str(proj.get('name', 'project')).replace(' ', '_')}"
                                     f"_{date.today().isoformat()}.pdf", mime="application/pdf")
    st.caption("A count is only what has been marked. If the marking is behind, so is this.")
