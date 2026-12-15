"""How long things take: durations worked out from quantities, which durations
are still a guess, and what this superintendent's own jobs say.

QUANTITIES. A schedule drafted from pictures guesses every duration. The fix is
arithmetic: so many square feet of brick, laid at so many a day, is so many
days. The quantities come from the drawings (read by the AI when it drafts, or
typed in: the cover sheet's area table has most of them) and are the
superintendent's to correct. The RATES are what a normal crew does in a day.
The ones here are starting points from general practice, not measurements of
anyone's crew, and every one can be changed for the job. Python does the
division and shows it, line by line, so a number that looks wrong can be traced
to the quantity or the rate that made it.

BASIS. Each line's duration is an estimate, a figure a sub has given, or worked
out from quantities. The page counts them, so it is plain how much of the
schedule is still assumption.

HISTORY. Once actual start and finish dates have been recorded on any job in
this copy, planned days and actual days are compared by trade. "Framing has run
1.3 times its planned days on 7 tasks" is worth more than any rate in a book.
"""
import math
import re
import statistics

import streamlit as st

import sp_ai as ai
import sp_projects as projects
import sp_schedcheck as schedcheck
import sp_schedule as schedule

ESTIMATE, SUB, QUANTITY = "", "sub", "quantity"
BASIS_LABEL = {ESTIMATE: "Estimate", SUB: "Sub confirmed", QUANTITY: "Quantities"}

# key: (what it is, unit, where to find it)
QUANTITIES = {
    "floor_sf": ("New or renovated floor area, all levels", "sq ft", "Cover sheet area table"),
    "levels": ("Levels being built", "levels", "Sections and plans"),
    "found_lf": ("New foundation and retaining wall", "lin ft", "Foundation plan"),
    "slab_sf": ("New concrete slab on grade", "sq ft", "Foundation plan"),
    "dig_cy": ("Excavation", "cu yd", "Civil sheets, or footprint x depth / 27"),
    "roof_sf": ("New roof area", "sq ft", "Roof plan"),
    "brick_sf": ("Brick or stone veneer", "sq ft", "Elevations"),
    "siding_sf": ("Siding", "sq ft", "Elevations"),
    "windows": ("New and replacement windows", "each", "Window schedule"),
    "baths": ("Bathrooms and powder rooms", "each", "Plans"),
    "kitchens": ("Kitchens, wet bars and laundries", "each", "Plans"),
    "tile_sf": ("Tile, floors and walls", "sq ft", "Finish schedule"),
    "wood_sf": ("Wood or plank flooring", "sq ft", "Finish schedule"),
    "drive_sf": ("Driveway, walks and other flatwork", "sq ft", "Site plan"),
}

# key: (what a normal crew does in a day, unit, the crew)
RATES = {
    "dig": (120.0, "cu yd a day", "One excavator and trucks"),
    "footing": (60.0, "lin ft a day", "Form, steel and pour, 3 workers"),
    "found": (35.0, "lin ft a day", "Form, pour and strip walls, 4 workers"),
    "slab": (900.0, "sq ft a day", "Place and finish, after a day of prep"),
    "floor_frame": (450.0, "sq ft a day", "Floor system and subfloor, 4 framers"),
    "wall_frame": (300.0, "sq ft of floor a day", "Walls, sheathing and bracing, 4 framers"),
    "roof_frame": (450.0, "sq ft a day", "Set trusses or frame, 4 framers and a crane day"),
    "roof_sheath": (700.0, "sq ft a day", "Sheathing and clips"),
    "roofing": (1000.0, "sq ft a day", "Shingles, 3 roofers"),
    "brick": (160.0, "sq ft a day", "3 masons and 2 tenders, with scaffold moves"),
    "siding": (350.0, "sq ft a day", "2 installers"),
    "windows": (7.0, "each a day", "2 carpenters, flashed and set"),
    "rough_plumb": (2.0, "days a bathroom or kitchen", "2 plumbers"),
    "rough_elec": (300.0, "sq ft of floor a day", "2 electricians"),
    "rough_hvac": (350.0, "sq ft of floor a day", "2 mechanics"),
    "insulation": (1200.0, "sq ft of floor a day", "Batts and attic, 3 installers"),
    "hang": (450.0, "sq ft of floor a day", "Hang board, 4 hangers"),
    "finish": (300.0, "sq ft of floor a day", "Tape, three coats and sand, with drying"),
    "tile": (55.0, "sq ft a day", "1 setter and helper, with setting time"),
    "paint": (350.0, "sq ft of floor a day", "Prime and two coats, 3 painters"),
    "wood": (250.0, "sq ft a day", "Install; add 4 days to sand and finish on site"),
    "drive": (500.0, "sq ft a day", "Form and pour, after 2 days of grade and base"),
}


def quantities(proj):
    out = {}
    for k, v in (proj.get("sched_qty") or {}).items():
        try:
            if k in QUANTITIES and float(v) > 0:
                out[k] = float(v)
        except (TypeError, ValueError):
            pass
    return out


def rates(proj):
    out = {k: v[0] for k, v in RATES.items()}
    for k, v in (proj.get("sched_rates") or {}).items():
        try:
            if k in out and float(v) > 0:
                out[k] = float(v)
        except (TypeError, ValueError):
            pass
    return out


# (a name for the row, which lines it is about, quantity, rate, days added, least days, how the basis reads)
def _per(q, r):
    return lambda Q, R: Q[q] / R[r] if Q.get(q) else None


_RULES = [
    ("dig", lambda k, n: "bulk_dig" in k, _per("dig_cy", "dig"), 0, 2),
    ("footing", lambda k, n: bool(re.search(r"footing (form|rebar|excav)|form.*footing", n, re.I)), _per("found_lf", "footing"), 0, 2),
    ("found", lambda k, n: "fnd_wall" in k, _per("found_lf", "found"), 0, 3),
    ("slab", lambda k, n: bool(re.search(r"pour.*slab|slab.*pour", n, re.I)), _per("slab_sf", "slab"), 1, 2),
    ("floor_frame", lambda k, n: bool(re.search(r"floor (fram|deck|joist|truss)", n, re.I)) and "inspection" not in k,
     lambda Q, R: Q["floor_sf"] / R["floor_frame"] if Q.get("floor_sf") else None, 0, 2),
    ("wall_frame", lambda k, n: bool(re.search(r"wall fram", n, re.I)) and "inspection" not in k,
     lambda Q, R: Q["floor_sf"] / R["wall_frame"] if Q.get("floor_sf") else None, 0, 2),
    ("roof_frame", lambda k, n: bool(re.search(r"truss|roof fram|rafter", n, re.I)) and not re.search(r"tie-?down|sheath|order|verif", n, re.I),
     _per("roof_sf", "roof_frame"), 1, 2),
    ("roof_sheath", lambda k, n: "roof_sheathing" in k, _per("roof_sf", "roof_sheath"), 0, 1),
    ("roofing", lambda k, n: "roofing" in k, _per("roof_sf", "roofing"), 0, 2),
    ("brick", lambda k, n: "masonry" in k, _per("brick_sf", "brick"), 0, 3),
    ("siding", lambda k, n: bool(re.search(r"\bsiding", n, re.I)) and "long_lead" not in k, _per("siding_sf", "siding"), 0, 2),
    ("windows", lambda k, n: "windows" in k and "long_lead" not in k, _per("windows", "windows"), 0, 1),
    ("rough_plumb", lambda k, n: "rough" in k and bool(re.search(r"plumb", n, re.I)),
     lambda Q, R: (Q.get("baths", 0) + Q.get("kitchens", 0)) * R["rough_plumb"] if (Q.get("baths") or Q.get("kitchens")) else None, 1, 2),
    ("rough_elec", lambda k, n: "rough" in k and bool(re.search(r"electr", n, re.I)), _per("floor_sf", "rough_elec"), 0, 2),
    ("rough_hvac", lambda k, n: "rough" in k and bool(re.search(r"hvac|mechanical|duct", n, re.I)), _per("floor_sf", "rough_hvac"), 0, 2),
    ("insulation", lambda k, n: "insulation" in k, _per("floor_sf", "insulation"), 0, 1),
    ("hang", lambda k, n: "drywall_hang" in k, _per("floor_sf", "hang"), 0, 2),
    ("finish", lambda k, n: "drywall" in k and bool(re.search(r"finish|tap(e|ing)", n, re.I)), _per("floor_sf", "finish"), 0, 5),
    ("tile", lambda k, n: "tile" in k, _per("tile_sf", "tile"), 0, 2),
    ("paint", lambda k, n: "paint" in k, _per("floor_sf", "paint"), 0, 3),
    ("wood", lambda k, n: bool(re.search(r"(hardwood|wood|finished) floor|flooring", n, re.I)) and "long_lead" not in k,
     _per("wood_sf", "wood"), 4, 3),
    ("drive", lambda k, n: "driveway" in k, _per("drive_sf", "drive"), 2, 3),
]


def from_quantities(rows, Q, R):
    """Durations the quantities and rates work out to, for the lines they cover.
    -> [{"wbs", "task", "now", "days", "basis", "rule"}]

    Where several lines share the work (first floor framing, second floor
    framing) it is divided among them evenly. Finished and started lines are
    left alone."""
    groups = {}
    for t in rows or []:
        if t.get("state") in ("done", "started") or not t.get("task"):
            continue
        kinds = schedcheck.kinds_of(t["task"])
        if kinds & {"inspection", "final", "closeout", "allowance"} and "rough_insp" not in kinds:
            continue
        bare = re.sub(r"\([^)]*\)", " ", t["task"])      # what is in brackets explains the task; it is not the task
        for name, match, _, _, _ in _RULES:
            if match(kinds, bare):
                groups.setdefault(name, []).append(t)
                break
    out = []
    for name, match, work, plus, least in _RULES:
        lines = groups.get(name)
        if not lines:
            continue
        try:
            total = work(Q, R)
        except Exception:
            total = None
        if not total:
            continue
        each = max(least, int(math.ceil(total / len(lines) + plus)))
        what, unit, _ = RATES[name]
        split = f", shared by {len(lines)} lines" if len(lines) > 1 else ""
        basis = f"{total:,.1f} crew-days at {R[name]:,.0f} {RATES[name][1]}{split}" + (f", plus {plus}" if plus else "")
        for t in lines:
            out.append({"wbs": t["wbs"], "task": t["task"], "now": int(t["work_days"]), "days": each,
                        "basis": basis, "rule": name})
    return sorted(out, key=lambda r: r["wbs"])


def apply_days(tasks, changes):
    """{line number: days} onto a task list -> the new list, each changed line marked as from quantities."""
    out = []
    for t in tasks:
        t = dict(t)
        if t["wbs"] in changes and int(changes[t["wbs"]]) >= 1:
            t["work_days"] = int(changes[t["wbs"]])
            t["basis"] = QUANTITY
        out.append(t)
    return out


def basis_counts(rows):
    todo = [t for t in rows or [] if t.get("state") != "done"]
    return {b: sum(1 for t in todo if (t.get("basis") or ESTIMATE) == b) for b in (ESTIMATE, SUB, QUANTITY)}


# ---------------------------------------------------------- quantities from the AI

QTY_ASK = ("\n\nAfter the scope list and before the timeline, add a section headed 'QUANTITIES READ FROM THE DRAWINGS' "
           "with one line each, a number and its unit, for those you can read or work out from dimensions on these "
           "sheets, and say which sheet: " + "; ".join(f"{v[0]} ({v[1]})" for v in QUANTITIES.values())
           + ". Give a figure only where the drawings support it; write 'not shown' otherwise. Do not guess.")


def extract_quantities(timeline_text):
    """The draft's quantities section -> {key: number}. Only keys this module knows, only numbers."""
    if "QUANTITIES READ" not in (timeline_text or "").upper():
        return {}
    keys = "\n".join(f'- "{k}": {v[0]}, in {v[1]}' for k, v in QUANTITIES.items())
    user = ("From the section headed 'QUANTITIES READ FROM THE DRAWINGS' in the text below, return one JSON object "
            "with these keys, each a number, or null where the section says not shown or gives no figure:\n" + keys
            + "\nOutput ONLY the JSON object.\n\n" + timeline_text[:24000])
    raw = ai.generate_json([user], "You are a data extraction engine.", default=None)
    out = {}
    if isinstance(raw, dict):
        for k in QUANTITIES:
            try:
                v = float(str(raw.get(k)).replace(",", ""))
                if 0 < v < 5_000_000:
                    out[k] = v
            except (TypeError, ValueError):
                pass
    return out


# ---------------------------------------------------------- history

def _trade_of(t):
    return " ".join(str(t.get("trade") or "").split()).title() or "No trade given"


def history_from(plans):
    """Plans with recorded actual dates -> {trade: {"n", "ratio", "planned", "actual"}}.
    ratio is the median of actual working days over planned working days."""
    by = {}
    for plan in plans:
        if not plan or not plan.get("tasks"):
            continue
        try:
            hols = schedule.holiday_set(schedule.plan_start(plan).year, calendar=plan.get("calendar") or schedule.CAL_STANDARD)
        except Exception:
            hols = frozenset()
        for t in plan["tasks"]:
            a, f = schedule.as_date(t.get("actual_start")), schedule.as_date(t.get("actual_finish"))
            if not a or not f or f < a:
                continue
            took = schedule.business_days_between(a, f, hols) + 1
            planned = max(1, int(t.get("work_days") or 1))
            by.setdefault(_trade_of(t), []).append((planned, took))
    out = {}
    for trade, pairs in by.items():
        out[trade] = {"n": len(pairs), "planned": sum(p for p, _ in pairs), "actual": sum(a for _, a in pairs),
                      "ratio": round(statistics.median(a / p for p, a in pairs), 2)}
    return out


@st.cache_data(show_spinner=False, ttl=900, max_entries=4)
def _history(_stamp):
    plans = []
    import sp_users as users
    for p in projects.list_projects() or []:
        try:
            if not users.access(p):
                continue                              # only jobs this person can open
            plans.append(schedule.read_plan(projects.latest_payload(p["id"], "timeline")))
        except Exception:
            pass
    return history_from(plans)


def history():
    try:
        import sp_users as users
        who = (users.current() or {}).get("email", "")
        return _history(f"{who}|{st.session_state.get('_sch_ver', 0)}")
    except Exception:
        return {}


def history_text(hist, least=3):
    """For the AI: what this superintendent's own jobs have shown."""
    lines = [f"- {trade}: actual durations have run {h['ratio']:.2f} times the planned days over {h['n']} tasks."
             for trade, h in sorted(hist.items()) if h["n"] >= least and trade != "No trade given"
             and abs(h["ratio"] - 1) >= 0.15]
    if not lines:
        return ""
    return ("\n\nTHIS SUPERINTENDENT'S OWN JOBS. Recorded actual dates against planned durations, by trade. Size the "
            "durations for these trades accordingly:\n" + "\n".join(lines))
