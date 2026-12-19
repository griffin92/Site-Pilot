"""Pacing a schedule the way a builder who runs these jobs lays one out.

WHY. A draft schedule usually has the work in the right order and still runs
ten weeks long, because every line waits for the line above it. A builder's
own schedule for the same house is shorter for three plain reasons, none of
which is working faster:

  1. Lines wait only for what physically has to be finished first. The tile
     setter needs the shower waterproofed. He does not need the countertops.
  2. Trades that can share the house start a couple of days apart, not one
     after the other: mechanical, then plumbing two days behind, then
     electrical two days behind that.
  3. Once the building is dried in, the outside, the inside and the yard are
     three jobs running at the same time, and ordering and the utility
     companies have been running since the first day.

The patterns and the usual durations here were worked out from builders'
critical-path schedules for house additions and renovations of about a
million dollars. They are a starting pace, not a promise: a sub's committed
duration always beats them, and a line marked as a sub's figure or as worked
out from quantities is never touched.

HOW. No AI. Each line is put in a class by the words in its name. stack()
takes out links that are not physical (and puts back whatever that link was
itself waiting for, so nothing loses a gate it really needs) and turns
trade-behind-trade links into staggered starts. usual_days() brings a
duration that is far beyond the usual back to the top of the usual range.
pace() does both, tries the result, and keeps it only if the sequence check
finds no new wrong order in it.

Everything it changes is listed, line by line, so the superintendent can see
it and put any of it back.
"""
import math
import re

import sp_schedcheck as schedcheck
import sp_schedule as schedule

# ---------------------------------------------------------------- classes
# First match wins, so the order matters: "Drywall Prime & Base Coat" is prime
# before it is drywall, "Siding, Exterior Trim & Porch Framing" is siding
# before it is framing.
_CLASSES = [
    ("allowance", r"weather allowance|contingenc|\bfloat\b|rain days?", r"barrier|tight|wrb"),
    ("masonry_cure", r"(brick|masonry|veneer|stucco|mortar).*(cure|curing)|(cure|curing).*(brick|masonry|veneer|stucco)", r""),
    ("establish", r"establishment|stabili[sz]ation (hold|period)|grow[- ]?in", r""),
    ("controls_off", r"(erosion|e\s?&\s?s|e&sc|silt|sediment|tree protection|\btpf\b).*(remov|take ?down|strip|demob)|"
                     r"(remov|take ?down|strip).*(erosion|e\s?&\s?s|e&sc|silt fence|sediment control|tree protection)", r""),
    ("swm_final", r"as[- ]?built.*(storm|swm)|(storm|swm).*(as[- ]?built|certif)|final (swm|stormwater|civil|site) inspect", r""),
    ("final_trades", r"final.*(trade|plumbing|mechanical|electrical|gas).*(inspect|approval)", r"building inspect.*occupancy"),
    ("final", r"final building|certificate of occupancy|\bc\.?\s?o\.?\b(?! ?2)|occupancy|final inspect|final completion", r"clean"),
    ("clean", r"final clean|construction clean|detail(ed)? clean", r""),
    ("punch", r"punch", r""),
    ("closeout", r"close[- ]?out|hand[- ]?over|turn[- ]?over|demobil", r""),
    ("owner_walk", r"walk[- ]?through|pre[- ]?drywall (walk|meeting)", r"punch"),
    ("rough_insp", r"(inspect|hold).*(rough|framing|close[- ]?in|combination)|(rough|framing|close[- ]?in).*inspect", r"under[- ]?slab|underground"),
    ("insul_insp", r"insulation inspect|inspect.*insulation", r""),
    ("inspection", r"inspect|\bhold\b(?![- ]?downs?)|sign[- ]?off|special inspection", r""),
    ("garage_door", r"garage door|overhead door|\bohd\b", r"drywall|fram"),
    ("glass", r"shower (door|glass|enclosure)|mirror|bath(room)? accessor|toilet accessor|glass (door|wall|panel)", r"tile"),
    ("plumb_trim", r"plumbing (trim|finish|fixture)|finish plumbing|set (plumbing )?fixtures|toilet fixture", r"rough"),
    ("elec_trim", r"electrical (trim|finish|fixture|device)|finish electrical|light fixture|devices and fixtures", r"rough"),
    ("mech_trim", r"(mechanical|hvac) (trim|finish|start|commission)|finish (mechanical|hvac)|grilles and registers", r"rough"),
    ("rough", r"\brough|\br/i\b", r"opening|grad|carpentry|sawn|lumber|fram"),
    ("insulation", r"insulation|air seal", r"slab|foundation|pipe|duct"),
    ("prime", r"\bprime", r"exterior|brick|masonry"),
    ("wet_proof", r"wet[- ]?area|shower (pan|waterproof)|waterproof.*(shower|wet|tile|cement board)|cement board|backer board|"
                  r"tile backer|flood test", r"foundation|dampproof"),
    ("drywall", r"drywall|gypsum|sheetrock|\bgwb\b", r""),
    ("tile", r"\btile\b", r"drain|ceiling|roof"),
    ("countertops", r"countertop|counter top", r""),
    ("cabinets", r"cabinet|casework|vanit", r""),
    ("flooring", r"hardwood|wood floor|floor(ing)? (install|finish|sand)|plank floor|carpet|\blvp\b|\blvt\b|(sand|stain|finish).*floors?|"
                 r"gym floor|resilient", r"fram|joist|sub ?floor|slab|protect"),
    ("ext_paint", r"(paint|stain|limewash|seal).*(brick|masonry|stucco|veneer|exterior|siding)|exterior.*paint", r""),
    ("trim", r"interior (trim|door|millwork)|trim carpentry|finish carpentry|casing|baseboard|stair (rail|part|tread)|guardrail|"
             r"handrail|door (hw|hardware)|pocket door", r"exterior|porch"),
    ("paint", r"paint", r""),
    ("masonry", r"brick|stone veneer|masonry (veneer|facade)|stucco|thin brick", r"demo|remov|clean|fireplace"),
    ("gutters", r"gutter|downspout", r""),
    ("siding", r"siding|exterior trim|cladding|soffit|fascia", r""),
    ("seeding", r"\bseed|\bsod\b|sodding|hydroseed|landscap|planting", r"temporary"),
    ("stormwater", r"stormwater|\bswm\b|detention|bioretention|dry ?well|infiltration|rain garden|planter box|storm (pipe|drain)", r""),
    ("retaining", r"retaining wall|site wall", r"foundation"),
    ("utility", r"(water|sewer|sanitary|gas|electric(al)?) (service|lateral|main|line|connection|tap)|sewer connection|"
                r"service (upgrade|heavy[- ]?up)|heavy[- ]?up|\bmeter\b", r"rough|trim|under[- ]?slab"),
    ("driveway", r"driveway|apron|flatwork|sidewalk|paving|asphalt", r"demo|remov|protect|excavat"),
    ("site_finish", r"soil (re-?build|profile|prep|remediat|amend|restor)|top ?soil|(final|fine|finish|finished|site|lot|yard) grad", r"rough grad"),
    ("roofing", r"\broofing|shingle|metal roof|membrane roof|\bepdm\b|\btpo\b|roof cover", r"fram|sheath|truss|demo|tear"),
    ("windows", r"window", r"well|demo|remov|treatment|protect"),
    ("wall_open", r"(exterior|bearing|rear|front|side|south|north|east|west) wall (removal|demo)|remov.*(exterior|bearing|south|"
                  r"north|east|west) wall|break[- ]?through|structural tie[- ]?in", r""),
    ("int_framing", r"(interior|partition|new wall).*(fram)|fram.*(interior|partition|new walls)", r""),
    ("sheathing", r"sheath|roof deck", r""),
    ("framing", r"fram(e|ing)|truss|joist|rafter", r"inspect|demo|porch"),
    ("backfill", r"backfill", r""),
    ("slab", r"slab", r"under[- ]?slab plumb|insulation"),
    ("underslab", r"under[- ]?slab|underground plumb", r""),
    ("waterproof", r"dampproof|waterproof|drain tile|foundation drain", r""),
    ("fnd_wall", r"foundation wall|(basement|stem) wall|form(work)? strip|wall curing", r""),
    ("footing", r"footing", r"excavat"),
    ("underpin", r"underpin", r""),
    ("excavation", r"excavat", r""),
    ("demo", r"demo(lition)?\b|structure clearing|selective demo", r""),
    ("site_setup", r"construction entrance|wash rack|silt fence|inlet protection|tree protection|temporary fenc|"
                   r"safety fenc|survey|stake ?out|layout|fenc", r"remov"),
]
_RX = [(name, re.compile(yes, re.I), re.compile(no, re.I) if no else None) for name, yes, no in _CLASSES]


def classify(name):
    """The class a line's name puts it in, or None. What is in brackets is
    left out first, and a line about ordering something is only that."""
    bare = re.sub(r"\([^)]*\)", " ", " ".join(str(name or "").replace("\u2014", "-").replace("\u2013", "-").split()))
    if schedcheck._ORDERING.search(bare):
        return "long_lead"
    for cls, yes, no in _RX:
        if yes.search(bare) and not (no and no.search(bare)):
            return cls
    return None


INSIDE = {"rough", "rough_insp", "insulation", "insul_insp", "drywall", "prime", "wet_proof", "tile", "cabinets", "countertops",
          "flooring", "trim", "paint", "plumb_trim", "elec_trim", "mech_trim", "glass", "owner_walk", "int_framing"}
OUTSIDE = {"masonry", "masonry_cure", "ext_paint", "siding", "gutters"}
YARD = {"stormwater", "retaining", "site_finish", "seeding", "establish"}
_FINISHES = INSIDE - {"rough", "rough_insp", "insulation", "insul_insp", "drywall", "int_framing", "owner_walk"}

# A line of this class does not physically need a line of these classes
# finished first. Anything not listed is left alone: this only ever removes a
# link it is sure about.
NEEDLESS = {
    "tile": {"countertops", "cabinets", "flooring", "trim", "paint", "prime", "plumb_trim", "elec_trim", "mech_trim"},
    "wet_proof": {"prime", "paint", "cabinets", "countertops", "flooring", "trim"},
    "flooring": {"countertops", "tile", "plumb_trim", "glass", "wet_proof"},
    "trim": {"tile", "countertops", "plumb_trim", "glass", "wet_proof"},
    "cabinets": {"tile", "wet_proof", "glass"},
    "paint": {"tile", "countertops", "plumb_trim", "glass", "wet_proof"},
    "elec_trim": {"tile", "countertops", "flooring", "plumb_trim", "glass", "garage_door", "wet_proof"},
    "mech_trim": {"tile", "countertops", "flooring", "plumb_trim", "glass", "garage_door", "wet_proof"},
    "plumb_trim": {"flooring", "trim", "elec_trim", "mech_trim", "glass"},
    "glass": {"plumb_trim", "elec_trim", "mech_trim", "paint", "trim", "flooring", "countertops", "cabinets"},
    "garage_door": INSIDE | {"ext_paint", "masonry_cure"} | YARD,
    "driveway": (_FINISHES | {"ext_paint", "masonry_cure", "garage_door"}),
    "swm_final": INSIDE | {"final_trades", "garage_door"},
    "controls_off": INSIDE | {"final_trades", "garage_door"},
    "utility": _FINISHES | OUTSIDE,
}
for _c in OUTSIDE:
    NEEDLESS[_c] = NEEDLESS.get(_c, set()) | INSIDE | {"garage_door"}
for _c in YARD:
    NEEDLESS[_c] = NEEDLESS.get(_c, set()) | INSIDE | {"garage_door", "final_trades"}
for _c in INSIDE:
    NEEDLESS[_c] = NEEDLESS.get(_c, set()) | OUTSIDE | YARD | {"driveway"}

# A line of this class waits for EVERY line of these classes, whatever the
# draft linked it to: the driveway for the last heavy deliveries, the erosion
# controls for all the outside work, the stormwater sign-off for what it certifies.
NEEDS = {
    "driveway": {"masonry", "siding", "roofing", "drywall", "stormwater", "retaining", "utility"},
    "controls_off": OUTSIDE | YARD | {"driveway", "utility"},
    "swm_final": {"stormwater", "gutters", "site_finish", "seeding"},
    "site_finish": {"siding", "masonry", "gutters", "stormwater", "retaining"},
}

_TRADES = [("mechanical", r"hvac|mechanic|duct"), ("plumbing", r"plumb|gas pip"), ("electrical", r"electric|wiring|low[- ]?volt"),
           ("sprinkler", r"sprinkler|fire suppress"), ("cabling", r"coax|data|cabling|audio|security")]
STAGGER = 2                 # working days between the starts of two trades roughing in the same house


def _trade(name):
    return next((t for t, rx in _TRADES if re.search(rx, str(name), re.I)), None)


def _fixed(t):
    """A line the pace is not allowed to touch: work under way or done, or a
    link the superintendent has locked."""
    return t.get("actual_start") or t.get("actual_finish") or t.get("locked")


def stack(tasks):
    """-> (tasks re-linked, changes). changes: [{"wbs","task","what"}].

    Three things, in this order:
      - a link that is not physical comes out, and the line picks up whatever
        that link was itself waiting for, so it never starts ahead of a gate
        it really needs;
      - one trade's rough-in behind another's becomes "starts 2 working days
        after it starts";
      - wet-area waterproofing starts once the board is hung, partway through
        a drywall line that covers hanging and finishing both; rough-ins start
        partway through a long interior framing line; ordering starts on the
        first day."""
    tasks = [dict(t, predecessors=list(t.get("predecessors") or []), links=dict(t.get("links") or {})) for t in tasks or []]
    by = {t["wbs"]: t for t in tasks}
    cls = {t["wbs"]: classify(t["task"]) for t in tasks}
    changes = []

    def say(t, what):
        changes.append({"wbs": t["wbs"], "task": t["task"][:60], "what": what})

    def label(p):
        return f"{p} {by[p]['task'][:34]}"

    # 1. links that are not physical
    dropped = {}
    for t in tasks:
        mine = cls[t["wbs"]]
        if _fixed(t) or mine not in NEEDLESS:
            continue
        block = NEEDLESS[mine]
        drop = [p for p in t["predecessors"] if p in by and cls[p] in block]
        must = [x["wbs"] for x in tasks if cls[x["wbs"]] in NEEDS.get(mine, ()) and x["wbs"] != t["wbs"]
                and x["wbs"] not in t["predecessors"]] if (drop or mine == "controls_off") else []
        if not drop and not must:
            continue
        keep = [p for p in t["predecessors"] if p not in drop]
        add, seen = list(must), set(drop)

        def waited_for(p):
            for q in by[p].get("predecessors") or []:
                if q not in by or q in seen or q == t["wbs"]:
                    continue
                seen.add(q)
                if cls[q] in block:
                    waited_for(q)
                elif q not in keep and q not in add:
                    add.append(q)
        if not keep and not must:                      # nothing left to hold it: what was the dropped line waiting for?
            for p in drop:
                waited_for(p)
        t["predecessors"] = keep + add
        for p in drop:
            t["links"].pop(str(p), None)
        dropped[t["wbs"]] = (drop, list(keep))

    # 2. rough-ins of different trades: staggered starts
    for t in tasks:
        if _fixed(t) or cls[t["wbs"]] != "rough":
            continue
        mine = _trade(t["task"])
        for p in t["predecessors"]:
            if p in by and cls[p] == "rough" and _trade(by[p]["task"]) != mine and schedule.link_of(t, p)[0] == "FS":
                t["links"][str(p)] = {"type": "SS", "lag": STAGGER}
                say(t, f"starts {STAGGER} working days after {label(p)} starts, in place of after it finishes")

    # doors and casings go up while the floor goes down; the base follows the floor
    for t in tasks:
        if _fixed(t) or cls[t["wbs"]] != "trim":
            continue
        for p in t["predecessors"]:
            if p in by and cls[p] == "flooring" and schedule.link_of(t, p) == ("FS", 0) \
                    and int(t.get("work_days") or 1) >= int(by[p].get("work_days") or 1) - 1:
                t["links"][str(p)] = {"type": "SS", "lag": STAGGER}
                say(t, f"starts {STAGGER} working days after {label(p)} starts: doors and casings go up while the floor "
                       f"goes down, and the base follows the floor")

    # 3. starts partway through a long line
    def partway(t, p, share, why):
        d = int(by[p].get("work_days") or 1)
        if d < 5 or schedule.link_of(t, p)[0] != "FS" or schedule.link_of(t, p)[1]:
            return False
        lag = max(1, int(math.ceil(d * share)))
        t["links"][str(p)] = {"type": "SS", "lag": lag}
        say(t, f"starts {lag} working days after {label(p)} starts ({why})")
        return True

    hang_and_finish = re.compile(r"hang.*(tap|finish|mud)|(tap|finish|mud).*hang|drywall$|drywall (install|complete)", re.I)
    for t in tasks:
        if _fixed(t):
            continue
        mine = cls[t["wbs"]]
        for p in list(t["predecessors"]):
            if p not in by:
                continue
            if mine == "wet_proof" and cls[p] == "drywall" and hang_and_finish.search(by[p]["task"]):
                partway(t, p, 0.45, "the board is hung by then; the finishers do not hold up the wet areas")
            elif mine == "rough" and cls[p] == "int_framing":
                if partway(t, p, 0.5, "the trades follow the framers through the house"):
                    for x in tasks:                    # the inspection still needs the framing finished
                        if cls[x["wbs"]] == "rough_insp" and p not in x["predecessors"] and not _fixed(x):
                            x["predecessors"].append(p)
    for t in tasks:
        if _fixed(t) or cls[t["wbs"]] != "long_lead" or not t["predecessors"]:
            continue
        field = [p for p in t["predecessors"] if p in by and cls[p] not in ("long_lead", None, "inspection")]
        if field and len(field) == len(t["predecessors"]):
            t["predecessors"] = []
            t["links"] = {}
            say(t, "starts on the first day: ordering does not wait for field work")

    # a link to something an earlier link already waits for only clutters the After column
    def before(w, seen):
        for q in by[w]["predecessors"]:
            if q in by and q not in seen:
                seen.add(q)
                before(q, seen)
        return seen
    for t in tasks:
        if t["wbs"] not in dropped or len(t["predecessors"]) < 2:
            continue
        for p in list(t["predecessors"]):
            others = [q for q in t["predecessors"] if q != p and q in by]
            if str(p) not in t["links"] and any(p in before(q, set()) for q in others):
                t["predecessors"].remove(p)
    first = []
    for t in tasks:
        if t["wbs"] not in dropped:
            continue
        drop, keep = dropped[t["wbs"]]
        new = [p for p in t["predecessors"] if p not in keep]
        if not drop and not new:
            continue
        first.append({"wbs": t["wbs"], "task": t["task"][:60], "what":
                      (f"no longer waits for {', '.join(label(p) for p in drop[:3])}" if drop else "")
                      + ("; " if drop and new else "") + (f"follows {', '.join(label(p) for p in new[:4])}" if new else "")
                      + ("" if new or not t["predecessors"] else
                         f"; still follows {', '.join(str(p) for p in t['predecessors'][:4])}")})
    changes[:0] = first
    for t in tasks:
        t["links"] = {k: v for k, v in t["links"].items() if int(k) in t["predecessors"]}
        if not t["links"]:
            t.pop("links")
    return tasks, changes


# ---------------------------------------------------------------- durations
# class -> (the usual working days for one line of it on a house addition or
# renovation, the most before it is called long). A line past the second
# figure is brought back to it. Holds that are waiting on something to cure or
# grow are not here: those take what they take.
USUAL = {
    "site_setup": (3, 5), "demo": (5, 8), "excavation": (3, 6), "footing": (3, 5), "fnd_wall": (6, 10), "waterproof": (2, 4),
    "underslab": (2, 4), "slab": (2, 4), "backfill": (2, 3), "framing": (8, 15), "int_framing": (4, 8), "sheathing": (3, 5),
    "roofing": (5, 7), "windows": (3, 5), "wall_open": (3, 5), "rough": (5, 7), "rough_insp": (2, 3), "insulation": (2, 4),
    "insul_insp": (1, 1), "inspection": (1, 2), "owner_walk": (1, 1), "drywall": (10, 15), "prime": (2, 4), "wet_proof": (2, 4),
    "tile": (6, 8), "cabinets": (4, 6), "countertops": (7, 10), "flooring": (6, 8), "trim": (8, 10), "paint": (5, 7),
    "plumb_trim": (3, 5), "elec_trim": (4, 5), "mech_trim": (2, 4), "garage_door": (2, 3), "masonry": (15, 25),
    "siding": (8, 12), "gutters": (2, 3), "ext_paint": (4, 6), "stormwater": (5, 8), "retaining": (5, 8), "utility": (4, 6),
    "driveway": (3, 5), "site_finish": (3, 5), "seeding": (2, 4), "final_trades": (2, 3), "swm_final": (2, 3),
    "controls_off": (1, 2), "final": (1, 3), "clean": (2, 3), "punch": (5, 7), "closeout": (1, 3),
}


def usual_days(tasks):
    """-> (tasks, changes). A duration far past the usual comes back to the top
    of the usual range. A sub's figure, a duration worked out from quantities,
    and work already started are left as they are."""
    tasks = [dict(t) for t in tasks or []]
    changes = []
    for t in tasks:
        cls = classify(t["task"])
        if cls not in USUAL or _fixed(t) or (t.get("basis") or "") in ("sub", "quantity") \
                or re.search(r"\bcur(e|ing)\b|establish|lead time", t["task"], re.I):
            continue
        usual, most = USUAL[cls]
        d = int(t.get("work_days") or 1)
        if d > most * 1.25:
            t["work_days"] = most
            changes.append({"wbs": t["wbs"], "task": t["task"][:60],
                            "what": f"{d} working days brought to {most} (the usual is about {usual})"})
    return tasks, changes


# ---------------------------------------------------------------- both, tried

def _standing(tasks, start, calendar):
    plan = schedule.build_plan("", tasks, start, calendar)
    found = schedule.standing(plan, start)
    return found


def _fixes(found, residential):
    return {f["key"]: f for f in schedcheck.check(found["rows"], residential) if f["level"] == schedcheck.FIX}


def pace(tasks, start, calendar=schedule.CAL_STANDARD, residential=True, durations=True):
    """Stack the trades (and, if asked, hold durations to the usual), try it,
    and keep it only if it is no worse.

    -> (tasks, report). report: {"changes": [...], "before": date, "after": date,
    "saved": working days, "held_back": [line numbers whose change was undone
    because it would have put work in a wrong order]}. With nothing worth
    doing, the tasks come back as they were and changes is empty."""
    report = {"changes": [], "before": None, "after": None, "saved": 0, "held_back": []}
    if not tasks or len(tasks) < 8:
        return tasks, report
    try:
        was = _standing(tasks, start, calendar)
    except Exception:
        return tasks, report
    if not was or not was.get("finish"):
        return tasks, report
    report["before"] = report["after"] = was["finish"]
    bad_before = _fixes(was, residential)
    orig = {t["wbs"]: t for t in tasks}

    new, changes = stack(tasks)
    if durations:
        new, more = usual_days(new)
        changes += more
    if not changes:
        return tasks, report
    for _ in range(4):
        try:
            now = _standing(new, start, calendar)
        except Exception:
            return tasks, report
        if not now or now.get("cycles", 0) > was.get("cycles", 0):
            return tasks, report
        fresh = [f for k, f in _fixes(now, residential).items() if k not in bad_before]
        if not fresh:
            break
        undo = {w for f in fresh for w in f.get("lines") or []} & {c["wbs"] for c in changes}
        if not undo:
            return tasks, report
        new = [dict(orig[t["wbs"]]) if t["wbs"] in undo else t for t in new]
        changes = [c for c in changes if c["wbs"] not in undo]
        report["held_back"] += sorted(undo)
    else:
        return tasks, report
    if not changes or now["finish"] > was["finish"]:
        return tasks, dict(report, held_back=[])
    report.update(changes=changes, after=now["finish"],
                  saved=schedule.business_days_between(now["finish"], was["finish"], was.get("hols") or frozenset())
                  if now["finish"] < was["finish"] else 0)
    return new, report


def note(report):
    """One paragraph for the schedule's notes, or ''."""
    if not report.get("changes"):
        return ""
    n = len(report["changes"])
    return (f"The draft was paced the way a builder lays one out: {n} line{'s' if n != 1 else ''} re-linked or brought to a "
            f"usual duration, so trades overlap where the building allows. "
            + (f"That took {report['saved']} working days out of it. " if report["saved"] else "")
            + "Each change is listed under Pace on the Schedule page, and the draft as first written is kept under "
              "Earlier versions.")


PACE_FOR_AI = """
PACE. Lay this out the way a builder's own critical-path schedule reads, not as one line after another. A house addition and renovation of about a million dollars is built in 6 to 7 months. A draft that runs past 32 weeks is wrong: look for the chains below before you answer.
- From the first day, beside the field work: ordering windows, exterior doors, trusses, steel, garage doors and cabinets, each with its lead time; and the utility companies (pole or service relocation, water and sewer upgrades), which take 10 to 15 weeks of other people's time. None of these waits for anything on site.
- Dried-in: as soon as the framing is up, roofing and windows and exterior doors start the same day.
- Rough-ins start the day the roof is on. Mechanical first, plumbing starts 2 working days after mechanical STARTS, electrical 2 working days after plumbing STARTS. Three trades take about 9 working days together, not 20.
- The exterior (masonry, siding, exterior trim, gutters) starts when the roof is on and runs beside the rough-ins and everything after. It never waits for interior work.
- Site and stormwater work starts once the foundation is backfilled and runs beside the framing.
- Wet areas run beside the drywall finishers: backer board and waterproofing start when the board is hung, tile follows the waterproofing, vanities and plumbing fixtures follow the tile. Tile does not wait for countertops, flooring, trim or paint.
- After the drywall is finished: prime, then interior doors and trim, then paint. Door hardware, electrical fixtures and wood flooring all start the day after paint, together. Cabinets follow prime; countertops follow cabinets; plumbing trim follows countertops and tile.
- Garage doors go in during the rough-ins. They do not wait for paint.
- Work inside an existing house (selective demolition, new partitions, its own rough-ins, drywall and finishes) is a second, smaller run of the same sequence that starts once the addition is dried in and runs beside the addition's finishes.
- The yard follows the outside of the building. The as-built stormwater certification and removing the erosion controls follow the site work, not the trades' final inspections.
USUAL DURATIONS in working days, for one crew on a job this size. Use them unless the drawings show unusually much or little of something, and say so when they do: site entrance, tree protection, silt fence 2 to 5 each; demolition of an existing addition 5; excavation 3; footings 5; foundation walls 8; slab 2; framing 20 to 25 in all; roofing 5; windows and exterior doors 3; masonry facade 20; each rough-in 5; close-in inspections 3; insulation 2; hang drywall 5; tape and finish 10; prime 2; interior doors 5; interior trim 10; paint 5; wood flooring 8; tile 5 to 7 a bathroom; cabinets 5; countertops 8 from template to install; each trim-out 3 to 5; garage doors 3; punch list 5; final inspections 5. An inspection hold is 1 day.
"""
