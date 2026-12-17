"""Checking a schedule's sequence against how buildings actually go together.

WHY. A schedule can add up and still be wrong: the plumber trimming out after
the certificate of occupancy, a wall taken out of the house five months before
the addition behind it is weathertight, the silt fence pulled while the masons
are still on site. Someone who has run that kind of job sees these at a
glance. Someone new to it does not, and the AI that drafts a schedule makes
exactly these mistakes. So the program looks for them itself.

HOW. Every task is put into kinds by the words in its name ("Rough Plumbing"
is rough-in work; "INSPECTION HOLD -- County Insulation Inspection" is an
inspection and an insulation inspection). The rules then compare DATES the
schedule has already worked out. No AI: the same schedule gets the same
findings every time, and each finding names the lines it is about.

WHAT A FINDING IS.
  fix      the order is wrong whatever the job: finishes after the final
           inspection, drywall before the insulation inspection.
  check    right on some jobs and wrong on others, or a matter of days: a
           driveway poured before the masons arrive, brick painted the day
           after it is laid. It says what to confirm and with whom.
  missing  something a job with this work in it nearly always has, that no
           line mentions: a punch list, garage doors on a job with a garage.

It reads names, so it can be fooled by an unusual one, and it knows nothing of
quantities: it cannot say a duration is too short for the amount of brick.
"Nothing found" means none of these rules tripped. It does not mean the
schedule is right.

RULES_FOR_AI is the same knowledge in words, handed to the AI when it drafts a
schedule so fewer of these turn up in the first place.
"""
import re
from datetime import date, timedelta

import sp_schedule as schedule

FIX, CHECK, MISSING = "fix", "check", "missing"

# kind -> (words that make it that kind, words that rule it out)
_KINDS = {
    "inspection": (r"inspect|\bhold\b(?![- ]?downs?)|approval|certificat|blower door|energy code test|sign[- ]?off", r""),
    "final": (r"final\b.*(inspect|approval|building|trade|civil)|certificate of occupancy|\bc\.o\.|occupancy",
              r"final clean|final grad|final coat|final paint|final energy"),
    "closeout": (r"hand[- ]?over|turn[- ]?over|demobil|close[- ]?out|warrant|punch|final clean|as[- ]built|"
                 r"record drawing|o\s?&\s?m|owner (orientation|training)|retainage|bond release|furniture|\bff&e\b|move[- ]?in|"
                 r"stocking|training|commissioning report", r""),
    "trim_out": (r"trim[- ]?out|finish (plumbing|electrical|mechanical|hvac)|(plumbing|electrical|mechanical) (trim|finish)|"
                 r"fixture (set|install)|set fixtures|devices and fixtures", r"interior trim|exterior trim"),
    "plumbing_trim": (r"plumbing (trim|finish|fixture)|finish plumbing|set (plumbing )?fixtures", r""),
    "finish_work": (r"trim|countertop|counter top|floor(ing)? (install|finish)|finished floor|hardwood|carpet|\btile\b|"
                    r"cabinet|vanit|paint|glass|shower door|mirror|accessor|appliance|garage door|overhead door|"
                    r"hardware|millwork|stair (assembly|rail)|fixture", r"prime coat|protection|rough"),
    "drywall": (r"drywall|gypsum|sheetrock|\bgwb\b", r"prime|inspect"),
    "drywall_hang": (r"(drywall|gypsum|sheetrock|\bgwb\b).*(hang|board|install)|(hang|board).*(drywall|gypsum)", r"finish"),
    "insulation": (r"insulation", r"inspect|slab|foundation|under[- ]?slab|pipe"),
    "insul_insp": (r"insulation inspect|inspect.*insulation", r""),
    "rough": (r"\brough", r"inspect|opening|grad|carpentry|framing|sawn|lumber"),
    "rough_insp": (r"(inspect|hold).*(rough|framing|close[- ]?in|combination|above[- ]?ceiling|overhead)|"
                   r"(rough|framing|close[- ]?in|above[- ]?ceiling|overhead).*(inspect)",
                   r"under[- ]?slab|underground"),
    "roof_sheathing": (r"roof (sheath|deck)", r""),
    "roofing": (r"\broof cover|\broofing|shingle|metal roof|membrane roof|\bepdm\b|\btpo\b", r"fram|sheath|truss|underlay|demo|tear"),
    "windows": (r"window", r"well|demo|remov|infill|treatment|protect|flash"),
    "dry_in": (r"dried[- ]?in|dry[- ]?in|weather[- ]?tight|watertight", r""),
    "opens_house": (r"demo.*wall|wall.*demo|remov.*(exterior|bearing|rear|front|side|south|north|east|west) wall|"
                    r"break[- ]?through|open(ing)? (up |in |into )?(the )?existing|cut.*opening", r"exterior feature"),
    "masonry": (r"brick|stone veneer|masonry veneer|stucco|\bcmu\b veneer", r"paint|anchor|prep|demo|remov|clean|seal"),
    "paint_masonry": (r"(paint|stain|limewash|seal).*(brick|masonry|stucco|veneer)", r""),
    "driveway": (r"driveway|apron|flatwork|sidewalk|paving|asphalt|curb", r"demo|remov|protect|retaining|footing|formwork|wall"),
    "controls_off": (r"(erosion|e\s?&\s?s|e&sc|silt|sediment|tree protection|\btpf\b).*(remov|take ?down|strip|demob)", r""),
    "seeding": (r"\bseed|\bsod\b|hydroseed|landscap|planting", r"temporary seed"),
    "exterior_work": (r"brick|veneer|siding|exterior trim|gutter|downspout|exterior paint|driveway|apron|flatwork|"
                      r"sidewalk|grading|retaining wall|excavat|backfill|stucco|\broofing|\broof cover|(porch|deck)[ ,&a-z]*(fram|enclos|rail|stair)|"
                      r"soil (profile|remediat)|trench", r"inspect"),
    "footing_insp": (r"(inspect|hold).*(footing|open trench)|(footing).*inspect", r""),
    "footing_pour": (r"pour.*(footing|column pad)|footing.*pour|place.*footing", r"inspect"),
    "fnd_wall": (r"foundation wall|(pour|form|lay).*(basement|stem|foundation) wall|\bcmu\b.*foundation", r"backfill|dowel|inspect|drain|proof"),
    "backfill": (r"backfill", r"inspect|pre[- ]backfill"),
    "floor_framing": (r"(first|1st|main)[- ]?(floor|level) (fram|deck|joist)|floor (fram|joist|truss)|mud ?sill|sill plate", r"second|2nd|upper|inspect"),
    "cabinets": (r"cabinet|casework", r"shop drawing|order|submittal|approv|procure"),
    "countertops": (r"countertop|counter top", r"order|submittal|approv|procure|select"),
    "wet_proof": (r"wet[- ]?area waterproof|shower (pan|waterproof)|tile waterproof|waterproof.*(shower|wet|tile)|membrane.*shower", r""),
    "tile": (r"\btile\b", r"drain|waterproof|backer|select|order|submittal|procure|ceiling"),
    "paint": (r"paint", r"brick|masonry|stucco|exterior|touch"),
    "underpin": (r"underpin", r"inspect"),
    "bulk_dig": (r"(mass|bulk|structural|basement|foundation) excavat|excavat.*(foundation|basement|footing)", r"test pit"),
    "weather_work": (r"excavat|footing|concrete|slab|foundation wall|masonry|brick|\bcmu\b|backfill|grading|underpin|"
                     r"driveway|flatwork|paving|waterproof|dampproof", r"inspect|interior|countertop"),
    "temp_wall": (r"temporary (insulated |weather |partition )*wall|weather wall|temporary (enclosure|weather protection)|"
                  r"temp\.? wall", r"remov"),
    "allowance": (r"weather|contingenc|\bfloat\b|allowance|rain day", r"barrier|tight|wrb|wall|protect|enclos|strip"),
    "punch": (r"punch", r""),
    "gutters": (r"gutter|downspout", r""),
    "garage": (r"garage", r""),
    "garage_door": (r"garage door|overhead door|\bohd\b", r""),
    "owner_walk": (r"walk[- ]?through|owner walk|pre[- ]?drywall (walk|meeting)|client walk", r""),
    "final_clean": (r"final clean|construction clean|post[- ]construction clean", r""),
    "engineer_look": (r"(engineer|structural|special|\bpe\b).*(inspect|observ|review|approv|certif)", r"swm|stormwater|civil"),
    "stormwater": (r"stormwater|\bswm\b|detention|bioretention|dry ?well|infiltration|rain garden|planter box", r"planting"),
    "as_built": (r"as[- ]?built", r""),
    "long_lead": (r"procure|long[- ]?lead|order|deliver|lead time|release for fabrication|submittal", r""),
    "framing": (r"fram(e|ing)|truss", r"inspect|verif|demo"),
}
_COMPILED = {k: (re.compile(a, re.I), re.compile(b, re.I) if b else None) for k, (a, b) in _KINDS.items()}


_ORDERING = re.compile(r"^\W*(order|procure|purchase|release)\b|submittal|selection|shop drawing|long[- ]?lead|lead time", re.I)


def kinds_of(name):
    """The set of kinds a task's name puts it in.

    What is in brackets is left out first: "(after first floor deck is on)"
    explains a task, it does not make a backfill task a framing task. And a
    line about ORDERING something is only that, whatever it orders."""
    name = " ".join(str(name or "").replace("\u2014", "-").replace("\u2013", "-").split())
    bare = re.sub(r"\([^)]*\)", " ", name)
    if _ORDERING.search(bare):
        return {"long_lead"}
    found = {k for k, (yes, no) in _COMPILED.items() if yes.search(bare) and not (no and no.search(bare))}
    if re.search(r"\(\s*c\.?\s?o\.?\s*\)", name, re.I):
        found.add("final")
    return found


# (must finish first, before this starts, level[:mode], title, why)
_ORDER = [
    ("footing_insp", "footing_pour", FIX + ":any",
     "Footings are poured before the footing inspection", "The inspector has to see the open trench and the rebar. "
     "Concrete placed first has to come out or be engineered around."),
    ("footing_pour", "fnd_wall", FIX,
     "Foundation walls start before the footings are poured", "Walls sit on the footings."),
    ("fnd_wall", "backfill", FIX,
     "Backfill starts before the foundation walls are finished", "There is nothing to backfill against yet."),
    ("roof_sheathing", "roofing", FIX,
     "Roofing starts before the roof is sheathed", "Roofing goes on the sheathing."),
    ("rough", "rough_insp", FIX + ":last",
     "A rough inspection is set before the rough-ins are finished", "The inspector checks finished rough work. "
     "Anything not in is a failed inspection and a re-inspection wait."),
    ("rough_insp", "insulation", FIX + ":any",
     "Insulation starts before the rough and framing inspections", "Insulation covers the wiring, piping and framing "
     "the inspector has to see. Covered work gets uncovered."),
    ("insulation", "drywall_hang", FIX,
     "Drywall is hung before the insulation is finished", "Drywall closes the walls for good."),
    ("insul_insp", "drywall_hang", FIX + ":any",
     "Drywall is hung before the insulation inspection", "The inspector has to see the insulation. "
     "Board hung first comes back down."),
    ("roofing", "drywall_hang", FIX,
     "Drywall is hung before the roof is on", "Drywall, insulation and wood floors are ruined by one wet night."),
    ("windows", "drywall_hang", FIX,
     "Drywall is hung before the windows are in", "The building is not dry until the openings are closed."),
    ("drywall", "cabinets", FIX,
     "Cabinets go in before the drywall is finished", "Cabinets are set against finished, primed walls."),
    ("drywall_hang", "paint", FIX,
     "Painting starts before the drywall is hung", "There is nothing to paint yet."),
    ("cabinets", "countertops", FIX,
     "Countertops start before the cabinets are set", "Tops are measured off the cabinets as installed."),
    ("countertops", "plumbing_trim", FIX,
     "Plumbing trim-out starts before the countertops are in", "Sinks and faucets mount in the tops."),
    ("wet_proof", "tile", FIX,
     "Tile starts before the wet areas are waterproofed", "The membrane and its flood test come first. "
     "A leak found after tile means taking the tile out."),
]


def _key(title):
    """A name for the rule that does not change when the dates do, so a finding
    someone has looked at and set aside stays set aside."""
    return re.sub(r"[^a-z]+", "-", re.sub(r"\(.*?\)|\d+", "", title.lower())).strip("-")[:60]


def _lines(tasks, limit=6):
    nums = [str(t["wbs"]) for t in sorted(tasks, key=lambda t: t["wbs"])]
    return ", ".join(nums[:limit]) + (f" and {len(nums) - limit} more" if len(nums) > limit else "")


def _d(d):
    return d.strftime("%b %-d") if hasattr(d, "strftime") else str(d)


def _weeks(a, b):
    return max(0, round((b - a).days / 7))


# Mean days a month with measurable rain or snow (0.01 inch or more), 1991-2020
# normals, by weather station. A wet day does not always cost the day, so each
# counts as half: that half is a judgment, stated wherever the figure is shown.
CLIMATE = {
    "Washington National (DCA)": {
        "station": "Washington National Airport",
        "wet": [9.7, 9.3, 11.0, 10.8, 11.6, 10.6, 10.5, 8.7, 8.7, 8.3, 8.4, 10.1],
        "basis": "NOAA 1991-2020 normals: days a month with measurable precipitation, each counted as half a lost day.",
        "for": ("Arlington County, VA",),
    },
}
_MONTH_DAYS = [31, 28.25, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]


def climate_for(jurisdiction):
    """The weather table for a county the binder knows, or None."""
    for c in CLIMATE.values():
        if jurisdiction in c["for"]:
            return c
    return None


def weather_days(tasks, hols, climate):
    """(working days of open-air work, how many of them to expect to lose)."""
    days = set()
    for t in tasks:
        d = t["start"]
        while d <= t["end"]:
            if d.weekday() < 5 and d not in hols:
                days.add(d)
            d += timedelta(days=1)
    if not climate:
        return len(days), 0.0
    return len(days), sum(0.5 * climate["wet"][d.month - 1] / _MONTH_DAYS[d.month - 1] for d in days)


_OCC = {
    "dust": r"dust (wall|barrier|partition|control|protection)|zip ?wall|temporary (partition|wall|enclosure)|"
            r"weather wall|temp\.? wall|plastic (wall|barrier)|containment",
    "floors": r"(floor|finish|stair|furniture|interior|surface)s? protect|protect.*(floor|finish|stair|furniture|existing)|"
              r"ram ?board|floor cover",
    "fence": r"fenc|barricad|play (yard|area)|safe (path|access|route)|site separation|construction gate",
    "outage": r"service (upgrade|change|cut[- ]?over)|panel (swap|upgrade|change|replace)|meter|cut[- ]?over|shut[- ]?(off|down)|"
              r"water service|sewer (tie|connect|lateral)|gas (service|line|meter)|tie[- ]?in|switch[- ]?over|disconnect",
    "inside": r"demo|remov|break[- ]?through|cut.*opening|open(ing)? (up |in |into )?(the )?existing|drywall|sand|"
              r"floor (refinish|sand)|refinish",
    "livable": r"kitchen|bath|hvac|furnace|air handler|condens|water heater",
}


def occupied(rows, facts):
    """What a schedule owes the people living in the house while it is built.
    facts: the superintendent's answers (sp_schedplan.facts). Nothing is said
    unless he has answered that someone is there."""
    facts = facts or {}
    if not str(facts.get("occupied") or "").lower().startswith("yes"):
        return []
    rows = [t for t in rows or [] if t.get("start") and t.get("end") and t.get("task")]
    if len(rows) < 8:
        return []
    has = lambda k: [t for t in rows if re.search(_OCC[k], re.sub(r"\[[^\]]*\]", "", t["task"]), re.I)]
    out = []

    def add(level, title, why, tasks=()):
        out.append({"level": level, "title": title, "why": why, "key": _key(title),
                    "lines": sorted(t["wbs"] for t in tasks)})

    inside = [t for t in has("inside") if not re.search(r"driveway|site|tree|shed|fence|exterior|roof", t["task"], re.I)]
    dust = has("dust")
    if inside and not dust:
        first = min(inside, key=lambda t: t["start"])
        add(MISSING, "No dust or weather separation between the work and the rooms being lived in",
            f"People are living in the house, and line {first['wbs']} ({first['task'][:50]}) is the first work that "
            f"opens or makes dust inside it. A sealed temporary partition goes up before that, and comes down only "
            f"when the dusty work behind it is done. Give it its own line so it is built, inspected daily and not forgotten.",
            [first])
    elif inside and dust:
        first, wall = min(inside, key=lambda t: t["start"]), min(dust, key=lambda t: t["start"])
        if wall["start"] > first["start"]:
            add(FIX, "The dust separation goes up after the dusty work starts",
                f"Line {wall['wbs']} ({wall['task'][:45]}) starts {_d(wall['start'])}, but line {first['wbs']} "
                f"({first['task'][:45]}) starts {_d(first['start'])}. With the house lived in, the partition comes first.",
                [wall, first])
    if inside and not has("floors"):
        add(MISSING, "No line for protecting the floors and finishes that stay",
            "Crews will be walking through rooms the owners keep. Floor protection on the path in, and covering of what "
            "stays, is a half-day task at the start that saves a claim at the end.")
    who = str(facts.get("who") or "").lower()
    if re.search(r"child|kid|toddler|baby|dog|pet|\bcat\b|elder", who) and not has("fence"):
        add(MISSING, "Children or pets on site, and no separation fence or safe path in the schedule",
            f"You said who is there: {str(facts.get('who'))[:110]}. Before excavation or demolition starts they need a "
            f"fenced line between where they live and play and where the work is, and a way in and out of the house "
            f"that does not cross it. Schedule it ahead of the first site work.")
    outs = has("outage")
    if outs:
        add(CHECK, f"{len(outs)} line{'s' if len(outs) != 1 else ''} will cut off water, power, gas or sewer to a house people are living in",
            "Each of these needs a day agreed with the owners, at least 48 hours of notice, and to be back on by evening. "
            "Keep each outage to its own line of one day where you can, mid-week, and not the day before a holiday.",
            outs)
    for word in ("kitchen", "bath"):
        mine = [t for t in rows if re.search(word, t["task"], re.I)]
        gone = [t for t in mine if re.search(r"demo|remov|gut", t["task"], re.I)]
        back = [t for t in mine if re.search(r"plumbing (trim|fixture)|fixture|appliance|countertop|final|complete", t["task"], re.I)]
        if gone and back:
            a, b = min(t["start"] for t in gone), max(t["end"] for t in back)
            weeks = round((b - a).days / 7)
            if weeks >= 3:
                add(CHECK, f"The owners are without a {word} for about {weeks} weeks ({_d(a)} to {_d(b)})",
                    f"That is from the first {word} demolition to the last line that puts it back in use. Tell them the dates "
                    f"now, and agree what they use meanwhile" + (" (a temporary sink and counter)." if word == "kitchen" else
                                                                 " (which bathroom stays working throughout)."),
                    gone + back)
    return out


def county_holds(rows, inspections):
    """The county's own inspection list (sp_binder) held against the schedule:
    an inspection the list calls for, for work this schedule has, with no hold.
    -> findings, in the same form as check()."""
    rows = [t for t in rows or [] if t.get("task")]
    if len(rows) < 8 or not inspections:
        return []
    names = [(t, kinds_of(t["task"])) for t in rows]
    holds = " | ".join(t["task"].lower() for t, k in names if "inspection" in k or "final" in k)
    has = lambda rx: any(re.search(rx, t["task"], re.I) for t, k in names if "inspection" not in k)
    # (the county's name for it, what work calls for it, what a hold for it would say)
    need = {"Footing": (r"footing", r"footing|open trench"),
            "Groundwork": (r"under[- ]?slab|below[- ]slab|groundwork", r"under[- ]?slab|groundwork|below[- ]slab"),
            "Slab": (r"slab", r"slab"),
            "Foundation walls": (r"foundation wall|basement wall", r"foundation|wall"),
            "Backfill": (r"backfill", r"backfill|waterproof|drainage"),
            "Rough-in": (r"\brough", r"rough|\bmep\b|combination|close[- ]?in"),
            "Framing": (r"fram", r"framing"),
            "Wall bracing": (r"brac|sheath", r"brac"),
            "Insulation": (r"insulat", r"insulat"),
            "Gas pressure test": (r"\bgas\b", r"gas"),
            "Final": (r"trim[- ]?out|final|fixture", r"final"),
            "Certificate of occupancy": (r"final|handover|occupan", r"occupancy|c\.o\.")}
    out, seen = [], set()
    for name, who, when in inspections:
        if name in seen or name not in need:
            continue
        seen.add(name)
        work, hold = need[name]
        if has(work) and not re.search(hold, holds):
            out.append({"level": MISSING, "key": "county-" + _key(name), "lines": [],
                        "title": f"The county's list has a {name.lower()} inspection, and the schedule has no hold for it",
                        "why": f"{who}: {when[0].lower() + when[1:]}. Add a one-day hold where it falls, so the work "
                               f"after it does not start before the inspector has been."})
    return out


def check(rows, residential=True, climate=None):
    """Scheduled tasks (each with wbs, task, start, end) -> findings, worst first.
    Each finding: {"level", "title", "why", "lines": [wbs, ...]}."""
    rows = [t for t in rows or [] if t.get("start") and t.get("end") and t.get("task")]
    if len(rows) < 8:
        return []                                   # too little here to say anything about its order
    hols = schedule.holiday_set(min(t["start"] for t in rows).year)
    gap = lambda a, b: schedule.business_days_between(a, b, hols)
    for t in rows:
        t["_k"] = kinds_of(t["task"])
    of = lambda k: [t for t in rows if k in t["_k"]]
    out = []

    def add(level, title, why, tasks):
        if tasks and all(t.get("state") == "done" for t in tasks):
            return                                  # all of it has happened: nothing left to change
        out.append({"level": level, "title": title, "why": why, "key": _key(title),
                    "lines": [t["wbs"] for t in sorted(tasks, key=lambda t: t["wbs"])]})

    # ---- nothing but paperwork after the finals
    finals = of("final")
    if finals:
        # a final for the site alone (civil, stormwater) can come before the inside is finished
        inside = [t for t in finals if re.search(r"trade|building|occupancy|c\.o\.", t["task"], re.I)
                  or not re.search(r"civil|storm|\bswm\b|site|erosion", t["task"], re.I)] or finals
        bar = min(t["start"] for t in inside)
        last = max(t["end"] for t in finals)
        late = [t for t in rows if t["end"] >= bar and "inspection" not in t["_k"] and "closeout" not in t["_k"]
                and "final" not in t["_k"] and ({"finish_work", "trim_out", "plumbing_trim"} & t["_k"])]
        if late:
            add(FIX, f"Finish work is still going when the final inspections start ({_d(bar)})",
                f"Lines {_lines(late)} are not finished before the finals. An inspector fails a final with fixtures "
                f"missing, and nobody moves in on a certificate that was not issued. Move the finals after the last "
                f"of these, or move these up.", late + [min(inside, key=lambda t: t['start'])])
        after = [t for t in rows if t["start"] > last and "closeout" not in t["_k"] and "final" not in t["_k"]
                 and t not in late]
        if after:
            add(FIX, f"Work is scheduled after the last final inspection ({_d(last)})",
                f"Lines {_lines(after)} start after the building has been finalled. Only handover, punch list and "
                f"paperwork belong there.", after)

    # ---- one thing before another
    # A job in stages (walls then ceilings, one floor then the next) has several
    # of each. ":last" holds the first kind to the LAST of the second (all the
    # rough-ins in before the last rough inspection); ":any" is satisfied by one
    # of the first kind being done (an inspection before the cover-up starts).
    for a, b, level, title, why in _ORDER:
        level, _, mode = level.partition(":")
        firsts, thens = of(a), of(b)
        if not firsts or not thens:
            continue
        then = max(thens, key=lambda t: t["start"]) if mode == "last" else min(thens, key=lambda t: t["start"])
        early = [t for t in firsts if t["end"] >= then["start"] and t is not then]
        if mode == "any" and len(early) < len(firsts):
            early = []
        if early:
            add(level, title, f"{why} (Line {_lines(early)} is not finished when line {then['wbs']} starts on "
                              f"{_d(then['start'])}.)", early + [then])

    # ---- the house open to the weather
    opens = of("opens_house")
    dry = of("dry_in") or (of("roofing") + of("windows"))
    if opens and dry and of("fnd_wall"):
        gone = min(t["end"] for t in opens)
        tight = max(t["end"] for t in dry)
        covered = [t for t in of("temp_wall") if t["end"] <= gone]      # a temporary wall built first
        if gap(gone, tight) > 10 and not covered:
            add(CHECK, f"The existing house may be open to the weather for about {_weeks(gone, tight)} weeks",
                f"Line {_lines(opens)} takes out wall on {_d(gone)}, and the new work is not weathertight until "
                f"{_d(tight)}. If that is an outside wall of the house, leave it in place (or build an insulated "
                f"temporary wall at the shoring) and open it up after the addition is dried in. If people are living "
                f"there, this decides whether they can stay.", opens)

    # ---- site controls and outside work
    off = of("controls_off")
    if off:
        pulled = min(t["start"] for t in off)
        still = [t for t in of("exterior_work") if t["end"] >= pulled and t not in off]
        if still:
            add(FIX, f"Erosion controls and tree protection come down ({_d(pulled)}) while outside work is still going",
                f"Lines {_lines(still)} run past that date. The controls stay until the ground is stabilized and the "
                f"county inspector releases them; pulling them early is a violation and a stop-work risk.", off + still)
        seeds = [t for t in of("seeding") if t["end"] < pulled]
        if seeds and not still and gap(max(t["end"] for t in seeds), pulled) < 10:
            add(CHECK, "Erosion controls come down within days of seeding",
                "Seed is not stabilization until it has grown in. Expect the inspector to want established cover, "
                "which is weeks, before the silt fence comes out.", off + seeds)
    for t in of("seeding"):
        m, day = t["start"].month, t["start"].day
        if (m == 6 and day >= 15) or m == 7 or (m == 8 and day < 15) or m in (12, 1, 2):
            add(CHECK, f"Seeding or planting is set for {t['start'].strftime('%B')}",
                "Seed sown in high summer or in winter rarely takes in this region. Plan on temporary cover (mulch or "
                "matting) and a return visit in the fall or spring window, and tell the owner now.", [t])
            break
    drive = of("driveway")
    heavy = of("masonry") + [t for t in rows if re.search(r"siding|\broof cover|\broofing", t["task"], re.I)
                             and "inspection" not in t["_k"]]
    if drive and heavy:
        poured = min(t["end"] for t in drive)
        later = [t for t in heavy if t["end"] > poured]
        if later:
            add(CHECK, f"The driveway is finished ({_d(poured)}) before the heavy outside trades are done",
                f"Lines {_lines(later)} come after it. Brick and roofing deliveries, scaffolding and dumpsters will be "
                f"on new concrete. Driveways and walks normally go in near the end, after the last heavy delivery.",
                drive + later)
    laid, painted = of("masonry"), of("paint_masonry")
    if laid and painted:
        done, coat = max(t["end"] for t in laid), min(t["start"] for t in painted)
        if gap(done, coat) < 20:
            add(CHECK, f"New masonry is painted {max(0, gap(done, coat))} working days after it is laid",
                "Fresh mortar and brick hold water and are alkaline; most paint makers want about four weeks of cure "
                "before coating. Confirm against the product data sheet, and move the painting if it says so.",
                laid + painted)

    # ---- concrete and cure
    walls, fill = of("fnd_wall"), of("backfill")
    if walls and fill:
        done, start = max(t["end"] for t in walls), min(t["start"] for t in fill)
        if 0 <= (start - done).days < 7:
            add(CHECK, f"Backfill starts {(start - done).days} days after the foundation walls are poured",
                "Green walls crack under backfill. Seven days is a common minimum; the structural notes govern.",
                walls + fill)
    floor = [t for t in of("floor_framing") if t not in fill]
    if fill and floor and min(t["start"] for t in fill) < max(t["end"] for t in floor):
        add(CHECK, "The foundation is backfilled before the first floor is framed",
            "A wall holding back soil is braced by the floor on top of it. Many structural notes forbid backfilling "
            "until the floor framing and subfloor are on, or call for temporary bracing. Read the general structural "
            "notes and ask the engineer if they are silent.", fill + floor)
    pins, dig = of("underpin"), of("bulk_dig")
    if pins and dig and min(t["end"] for t in dig) < min(t["start"] for t in pins):
        add(CHECK, "Excavation is finished before the existing footing is underpinned",
            "Digging beside or below an existing footing before it is supported is how a house settles or cracks. "
            "The usual order is to dig only as far as the pits need, underpin in the engineer's sequence, then take "
            "the rest out. Confirm the sequence with the structural engineer in writing.", dig + pins)

    # ---- trades on top of each other
    roughs = [t for t in of("rough") if re.search(r"plumb|electr|hvac|mechanical|\bmep\b", t["task"], re.I)]
    if len(roughs) >= 3:
        first = min(t["start"] for t in roughs)
        if all(gap(first, t["start"]) <= 1 for t in roughs):
            add(CHECK, "Rough plumbing, HVAC and electrical all start together",
                "Three trades in the same joist bays in the same week get in each other's way, and the last one in "
                "works around the others. The usual order is HVAC (the biggest runs), then plumbing, then electrical, "
                "each starting a few days after the one before.", roughs)
    cabs, tops = of("cabinets"), of("countertops")
    if cabs and tops:
        if gap(max(t["end"] for t in cabs), max(t["end"] for t in tops)) < 7:
            add(CHECK, "Countertops are installed within a week of the cabinets",
                "Stone tops are measured after the cabinets are set, then fabricated: 7 to 10 working days from "
                "template to install is usual. Confirm the fabricator's turnaround.", cabs + tops)

    # ---- weather
    exposed, lost = weather_days(of("weather_work"), hols, climate)
    carried = sum(int(t.get("work_days") or 0) for t in of("allowance"))
    if climate and lost - carried >= 3:
        add(CHECK, f"About {round(lost)} weather days to expect, and the schedule carries {carried}",
            f"{exposed} working days of excavation, concrete, masonry and other open-air work fall in months when, "
            f"in an average year at {climate['station']}, rain or snow costs about {round(lost)} of them. "
            f"({climate['basis']}) Add a weather allowance after the exposed stretch, or tell the owner the finish "
            f"date assumes a dry year.", [t for t in of("weather_work")][:8])
    cold = 0 if not climate else -99
    for t in of("weather_work"):
        d = t["start"]
        while d <= t["end"]:
            if d.weekday() < 5 and d not in hols and (d.month in (12, 1, 2) or (d.month == 3 and d.day <= 15)):
                cold += 1
            d += timedelta(days=1)
    if not climate and cold >= 10 and not of("allowance"):
        add(CHECK, f"About {cold} working days of excavation, concrete and masonry fall in winter, with no weather days",
            "Frozen ground, rain and cold-weather concrete rules will take days out of this stretch. Carry an "
            "allowance (one day in five is a common starting point for winter earthwork and concrete) or tell the "
            "owner the finish date assumes none.", [t for t in of("weather_work") if t["start"].month in (12, 1, 2, 3)][:8])

    # ---- things nearly every job with this work has
    def missing(title, why, about=()):
        add(MISSING, title, why, list(about))

    if finals and not of("punch"):
        missing("No punch list", "Allow a week or two between substantial completion and handover for the owner's "
                                 "walk and the corrections. Without it the handover date is the day the list starts.")
    if of("roofing") and not of("gutters"):
        missing("No gutters and downspouts", "They follow the roofing and exterior trim, and on a job with stormwater "
                                             "planters or tanks they have to be piped to them before the final.",
                of("roofing"))
    if of("garage") and not of("garage_door"):
        missing("A garage, but no garage doors", "Overhead doors are a long-lead order and their own installer. They "
                                                 "go in after the slab and exterior finish, before the final.",
                of("garage")[:3])
    if of("underpin") and not of("engineer_look"):
        missing("No engineer's inspection of the underpinning", "The structural engineer normally has to see each pit "
                                                                "before it is poured, and the county may want a "
                                                                "letter. Book it with the engineer and show the hold.",
                of("underpin"))
    if of("stormwater") and not of("as_built"):
        missing("No stormwater as-built or certification", "The county usually needs the tanks, planters and dry wells "
                                                           "inspected before they are buried, and an as-built "
                                                           "certified by the civil engineer before the final. It "
                                                           "often trails the house by weeks.", of("stormwater")[:4])
    if of("footing_pour") and not of("footing_insp"):
        missing("No footing inspection", "Footings are inspected before concrete.", of("footing_pour"))
    if of("drywall_hang") and of("rough") and not of("rough_insp"):
        missing("No rough or framing inspection", "The rough-ins and framing are inspected before insulation.")
    if of("drywall_hang") and of("insulation") and not of("insul_insp"):
        missing("No insulation inspection", "Insulation is inspected before drywall.", of("insulation"))
    if of("framing") and not of("long_lead"):
        missing("No ordering or delivery of long-lead materials", "Trusses, steel, windows, exterior doors and cabinets "
                                                                  "each need ordering weeks ahead of the work that "
                                                                  "uses them. Show the order dates so a late one is seen.")
    if residential:
        if of("drywall_hang") and not of("owner_walk"):
            missing("No owner walkthrough before drywall", "Walk the owner through the framed rooms to confirm outlet, "
                                                           "switch and light locations and blocking before the walls "
                                                           "close. It is the cheapest change they will ever make.")
        if finals and not of("final_clean"):
            missing("No final cleaning", "A professional clean before the owner's walk, not after.")

    order = {FIX: 0, CHECK: 1, MISSING: 2}
    out.sort(key=lambda f: (order[f["level"]], min(f["lines"]) if f["lines"] else 9999))
    for t in rows:
        t.pop("_k", None)
    return out


# ---------------------------------------------------------------- stacking

_INSIDE = {"rough", "rough_insp", "insulation", "insul_insp", "drywall", "drywall_hang", "tile", "cabinets",
           "countertops", "paint", "trim_out", "plumbing_trim", "wet_proof"}
_OUTSIDE = {"masonry", "paint_masonry", "gutters", "stormwater"}
_OUTSIDE_RX = re.compile(r"siding|exterior trim|rough grad|soil (profile|prep|remediat)|retaining wall", re.I)
_ENDS = {"final", "closeout", "inspection", "controls_off", "seeding", "driveway", "long_lead", "allowance"}


def _track(t):
    """'inside', 'outside' or None for work that belongs to neither (or that
    properly waits on both: finals, the driveway, seeding)."""
    k = t["_k"]
    if k & _ENDS and not k & {"rough_insp", "insul_insp"}:
        return None
    if k & _OUTSIDE or _OUTSIDE_RX.search(t["task"]):
        return "outside"
    if k & _INSIDE:
        return "inside"
    return None


def sooner(rows):
    """Lines that are waiting on work in the other half of the job.

    After the building is dried in, the outside (masonry, siding, gutters,
    stormwater structures, rough grading) and the inside (rough-ins through
    finishes) do not depend on each other. A draft often chains them anyway,
    one line after the next, and the job comes out weeks longer than it has
    to. Each suggestion says which link to drop and what the line really
    waits for. Whether it is worth doing is for the page to work out, by
    trying it, and for the superintendent to decide.

    -> [{"wbs", "key", "title", "why", "drop": [numbers], "add": [numbers]}]"""
    rows = [t for t in rows or [] if t.get("start") and t.get("end") and t.get("task")]
    if len(rows) < 8:
        return []
    for t in rows:
        t["_k"] = kinds_of(t["task"])
    by = {t["wbs"]: t for t in rows}
    of = lambda k: [t for t in rows if k in t["_k"]]
    dry = of("dry_in") or of("roofing") + of("windows")
    gate = max(dry, key=lambda t: t["end"]) if dry else None
    fill = max(of("backfill"), key=lambda t: t["end"]) if of("backfill") else None
    out = []
    for t in rows:
        mine = _track(t)
        if not mine or t.get("state") in ("done", "started"):
            continue
        preds = [p for p in t.get("predecessors") or [] if p in by]
        other = [p for p in preds if _track(by[p]) and _track(by[p]) != mine]
        if not other:
            continue
        # What it really waits for: the last line of its own half of the job
        # listed above it, or failing that the point the building is dried in
        # (for stormwater structures, the backfill).
        own = [x for x in rows if x["wbs"] < t["wbs"] and _track(x) == mine and x["end"] < t["start"]]
        g = (max(own, key=lambda x: x["wbs"]) if own else
             fill if (mine == "outside" and "stormwater" in t["_k"] and fill) else gate)
        rest = [p for p in preds if p not in other]
        add = [g["wbs"]] if g and not rest and g["wbs"] != t["wbs"] and g["end"] < t["start"] else []
        if not rest and not add:
            continue
        names = ", ".join(f"{p} {by[p]['task'][:40]}" for p in other[:3])
        out.append({"wbs": t["wbs"], "task": t["task"][:60], "key": "sooner-" + _key(t["task"]), "drop": other, "add": add,
                    "title": f"Line {t['wbs']} {t['task'][:60]} is waiting on {mine == 'outside' and 'inside' or 'outside'} work",
                    "why": f"It follows line {names}. {mine.capitalize()} work and "
                           f"{'inside' if mine == 'outside' else 'outside'} work do not depend on each other once the "
                           f"building is dried in"
                           + (f"; what it needs is line {g['wbs']} {g['task'][:40]}." if add else
                              f"; its other link{'s' if len(rest) != 1 else ''} ({', '.join(map(str, rest))}) "
                              f"{'are' if len(rest) != 1 else 'is'} enough.")})
    for t in rows:
        t.pop("_k", None)
    return out


_SITE_FINISH = re.compile(r"soil (re-?build|profile|prep|remediat|amend|restor)|top ?soil|(final|fine|finish|finished|exterior|"
                          r"site|lot|yard) grad|re-?grad|grading|\bseed|\bsod\b|hydroseed|landscap|planting|"
                          r"lawn|site restor|restor.*(yard|lawn|site)", re.I)
_NOT_SITE_FINISH = re.compile(r"rough grad|excavat|temporary|inspect|permit|plan\b|erosion|sediment|silt|protect|"
                              r"under[- ]?slab|sub[- ]?grade|subgrade|backfill|order|procure|submittal", re.I)
_ENVELOPE = re.compile(r"siding|exterior (trim|paint|stain|door|finish|clad)|clad|brick|veneer|stucco|masonry|gutter|"
                       r"downspout|\broofing|shingle|window|scaffold|soffit|fascia|(porch|deck|stoop)[ ,&a-z]*(fram|rail|"
                       r"stair|finish|floor)|stormwater|\bswm\b|dry ?well|planter box|retaining wall|garage door|"
                       r"overhead door|exterior (light|electrical)|condens|house ?wrap|weather barrier|flashing", re.I)
_TRADE = [("plumbing", r"plumb|gas pip|water (pip|line|supply)|drain|waste|vent pip"), ("hvac", r"hvac|mechanic|duct|air handl|heat pump"),
          ("electrical", r"electric|wiring|low[- ]?volt|data|security|audio"), ("sprinkler", r"sprinkler|fire suppress")]


def _is_site_finish(name):
    bare = re.sub(r"\([^)]*\)", " ", str(name or ""))
    return bool(_SITE_FINISH.search(bare)) and not _NOT_SITE_FINISH.search(bare)


def site_sooner(rows):
    """The yard waiting on the inside of the house.

    Rebuilding the soil, final grading and seeding need the OUTSIDE of the
    building finished: siding and masonry done, gutters on, scaffold down.
    They do not need paint, cabinets or the punch list. A draft puts them
    last because they are last on every list, and the job runs weeks longer
    than it has to. This finds site work that follows anything later than the
    last exterior line, and says what it really waits for.

    Same shape as sooner(): [{"wbs", "task", "key", "title", "why", "drop", "add"}].
    Removing the erosion controls and the final site inspection are left at the
    end, where they belong: they need the ground stabilised."""
    rows = [t for t in rows or [] if t.get("start") and t.get("end") and t.get("task")]
    if len(rows) < 8:
        return []
    by = {t["wbs"]: t for t in rows}
    kinds = {t["wbs"]: kinds_of(t["task"]) for t in rows}
    dry = [t for t in rows if kinds[t["wbs"]] & {"dry_in", "roofing", "windows"}]
    if not dry:
        return []
    dried = max(t["end"] for t in dry)
    site = {t["wbs"] for t in rows if _is_site_finish(t["task"]) and t["start"] > dried
            and not kinds[t["wbs"]] & {"controls_off", "final", "inspection", "long_lead"}}
    if not site:
        return []
    first_site = min(by[w]["start"] for w in site)
    shell = [t for t in rows if t["wbs"] not in site and _ENVELOPE.search(re.sub(r"\([^)]*\)", " ", t["task"]))
             and not kinds[t["wbs"]] & {"inspection", "long_lead", "final"} and t["end"] < first_site]
    if not shell:
        return []
    gate = max(shell, key=lambda t: (t["end"], t["wbs"]))
    ok = site | {t["wbs"] for t in shell}
    out = []
    for w in sorted(site):
        t = by[w]
        if t.get("state") in ("done", "started"):
            continue
        preds = [p for p in t.get("predecessors") or [] if p in by]
        bad = [p for p in preds if p not in ok and by[p]["end"] > gate["end"]]
        if not bad:
            continue
        rest = [p for p in preds if p not in bad]
        add = [] if rest else [gate["wbs"]]
        names = ", ".join(f"{p} {by[p]['task'][:36]}" for p in bad[:3])
        out.append({"wbs": w, "task": t["task"][:60], "key": "site-" + _key(t["task"]), "drop": bad, "add": add,
                    "title": f"Line {w} {t['task'][:60]} is waiting on work inside the house",
                    "why": f"It follows line {names}. Site work needs the outside of the building finished, which is "
                           f"line {gate['wbs']} {gate['task'][:40]} ({_d(gate['end'])}); it does not need the inside. "
                           f"Keep the delivery path and the dumpster pad out of the finished grade until the last "
                           f"load is in, and seed that strip last."})
    return out


def roughs_together(rows):
    """Rough-ins of different trades chained one behind the other.

    The plumber, the HVAC installer and the electrician can rough the same
    house in the same weeks if the space is managed. A draft that runs them
    end to end is safe and slow. This is a way to buy time, not a mistake to
    fix, so it is offered only when the job is trying to make a date.
    -> the same shape as sooner()."""
    rows = [t for t in rows or [] if t.get("start") and t.get("end") and t.get("task")]
    by = {t["wbs"]: t for t in rows}

    def trade(t):
        k = kinds_of(t["task"])
        if "rough" not in k or k & {"inspection", "rough_insp", "long_lead"}:
            return None
        return next((name for name, rx in _TRADE if re.search(rx, t["task"], re.I)), None)

    out = []
    for t in rows:
        mine = trade(t)
        if not mine or t.get("state") in ("done", "started"):
            continue
        preds = [p for p in t.get("predecessors") or [] if p in by]
        behind = [p for p in preds if trade(by[p]) and trade(by[p]) != mine]
        if not behind:
            continue
        rest = [p for p in preds if p not in behind]
        add, seen = [], set()

        def waited_for(p):                               # what the trades ahead of it were themselves waiting for
            for q in by[p].get("predecessors") or []:
                if q not in by or q in seen:
                    continue
                seen.add(q)
                if trade(by[q]):
                    waited_for(q)
                elif q not in rest and q not in add:
                    add.append(q)
        for p in behind:
            waited_for(p)
        if not rest and not add:
            continue
        out.append({"wbs": t["wbs"], "task": t["task"][:60], "key": "together-" + _key(t["task"]), "drop": behind, "add": add,
                    "title": f"Line {t['wbs']} {t['task'][:60]} waits for another trade's rough-in to finish",
                    "why": "It follows line " + ", ".join(f"{p} {by[p]['task'][:36]}" for p in behind[:2]) + ". "
                           f"Different trades can rough in the same weeks if you manage the space and the order "
                           f"they take the walls in."})
    return out


def counts(findings):
    return {lv: sum(1 for f in findings if f["level"] == lv) for lv in (FIX, CHECK, MISSING)}


def headline(findings):
    """'3 to fix, 8 to check, 5 missing', or '' when there is nothing."""
    c = counts(findings)
    parts = [f"{c[FIX]} to fix" if c[FIX] else "", f"{c[CHECK]} to check" if c[CHECK] else "",
             f"{c[MISSING]} missing" if c[MISSING] else ""]
    return ", ".join(p for p in parts if p)


RULES_FOR_AI = """
SEQUENCE RULES. The schedule you write is checked against these and each breach is reported to the superintendent, so obey them:
- Nothing but punch list, cleaning, handover and paperwork after the final inspections. Every trim-out (plumbing, electrical, mechanical), countertops, flooring, tile, glass, accessories and garage doors finish BEFORE the final trade inspections, and those before the final building inspection and certificate of occupancy.
- Inspection holds in order: footing inspection before footings are poured; under-slab inspection before the slab; rough plumbing, mechanical, electrical and framing inspections after ALL rough-ins and before insulation; insulation inspection before drywall is hung.
- Do not open the existing house to the weather early. On an addition, an exterior wall of the house comes out only after the new work is framed, roofed and has its windows in, or a temporary insulated wall is listed as its own task before the wall is removed.
- Erosion and sediment controls and tree protection stay up until ALL outside work is finished and the ground is stabilized. Removing them is one of the last site tasks.
- Driveways, walks and other flatwork go in after the last heavy deliveries (masonry, roofing, drywall), not before.
- New brick or stucco is not painted until it has cured (allow about 20 working days unless the product says otherwise).
- Seeding and planting go in spring or fall. If the work reaches that point in high summer or winter, show temporary stabilization and a later planting task.
- Stagger the rough-ins: HVAC first, then plumbing, then electrical, each a few days behind the last. Do not start all three on the same day.
- Cabinets after drywall is finished and primed; countertops 7 to 10 working days after cabinets are set (template, fabricate, install); plumbing trim-out after countertops; wet-area waterproofing and its flood test before tile.
- Underpinning: excavate only to the pits, underpin in the engineer's alternating sequence with an engineer's inspection hold, then finish the excavation.
- Backfill foundation walls only after they have cured and, where they retain soil, after the first floor framing is on or bracing is in.
- PARALLEL TRACKS. A job is not one line of tasks. Once the foundation is in, site and stormwater work can run beside the framing. Once the building is dried in (roof on, windows in) three tracks run AT THE SAME TIME: the exterior shell (masonry, siding, exterior trim, gutters), the interior (rough-ins through finishes), and site work that the heavy trades will not undo (stormwater structures, rough grading and soil preparation away from the access route). Give each task as its prerequisites ONLY the tasks that must physically be finished before it can start, and say "can run alongside" for the rest. Never make exterior or site work wait for interior work, or the reverse, unless one truly blocks the other.
- Split grading: rough grading and soil preparation can follow backfill and dry-in; FINAL grading, seeding and planting wait for the masonry, exterior trim, gutters, driveway and the last heavy deliveries.
- Include, wherever the drawings call for the work: ordering and delivery of long-lead items (trusses, steel, windows, exterior doors, garage doors, cabinets) with realistic lead times; gutters and downspouts; garage doors; retaining walls and site drains; every stormwater facility shown and its as-built certification; replacement of existing windows and alterations inside the existing house; an owner walkthrough before drywall; a punch list period; final cleaning.
- Overlaps and waits, said in so many words: where a trade can start before the one ahead of it is finished (rough-ins once the framing of that floor is up, siding once the first elevation is wrapped), write "starts N working days after <task> starts". Where work must wait on cure or drying (slab before framing loads it, mud before paint), write "N working days after <task> finishes". Otherwise a task starts when its predecessor finishes.
- The yard follows the OUTSIDE of the building, not the inside. Rebuilding the soil, final grading, topsoil and seeding start as soon as the last exterior work is done (siding and masonry finished, gutters on, scaffold down). They do not wait for paint, cabinets, trim or the punch list. Only removing the erosion controls and the final site inspection wait for the end.
- Where excavation, concrete or masonry falls between December and mid-March, add a line named "Weather allowance" after that stretch rather than assuming none.
"""
