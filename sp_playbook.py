"""The playbook: what to check at each phase of a house job, before it starts
and before it gets covered up.

A superintendent who has built houses for twenty years carries this list in
his head. One who came up on commercial work knows how to run a job and read
drawings, and is missing exactly this: what a framer assumes you checked, what
an inspector looks at first, and which mistakes cost a week to find after the
drywall is up. Each phase here has four parts:

  before it starts     what has to be true on the day the trade shows up
  before it's covered  what to walk and check while it can still be seen
  costly if missed     the ones that are cheap today and expensive next month
  the inspector        what is usually looked at, so you walk it first

The lists are general good practice for wood-framed houses and additions.
They are not the building code and not this job's drawings: where a line says
"per the drawings" or "per the code", that is where to look. The county's
inspector, the engineer's details and the manufacturer's instructions win
every time. Add your own checks as you learn this builder's way of doing it.

Each phase knows which lines of the usual house schedule it belongs to, so
the Today page can say "framing starts Monday: four checks still open".
Nothing here is AI.
"""
import hashlib
from datetime import date, datetime, timedelta

import streamlit as st

import sp_ui as ui

import sp_compat as compat
import sp_firebase as firebase
import sp_projects as projects
import sp_rfi as pdfkit
import sp_users as users
from sp_config import COL_PLAYBOOK

AHEAD = 10                        # days: a phase starting this soon is "up next"
SECTIONS = [("before", "Before it starts"), ("cover", "Before it's covered or called done"),
            ("inspect", "What the inspector usually looks at")]

# (key, name, words that match lines of the schedule, {section: [checks]}, [costly if missed])
PHASES = [
    ("precon", "Before breaking ground", ("permit in hand", "site protection"), {
        "before": [
            "Permit is issued and posted where it can be seen from the street; the approved (stamped) drawings are on site",
            "Utility locate is called in (811) with the notice your state requires, and the marks are down before any digging",
            "Property lines, setbacks and the addition's corners are staked; a survey stake-out if it is close to a setback",
            "Walked the house with the owner: where crews park, enter, store material, wash out; working hours; pets and gates",
            "Existing house is photographed room by room and outside (use Conditions) before anyone starts work",
            "House built before 1978? Lead-safe rules apply to disturbing paint: confirm who holds the certification",
            "Dumpster, portable toilet and material drop spots are agreed, off the septic field and the neighbors' side",
        ],
        "cover": [
            "Tree protection and silt fence are in where the permit or the drawings call for them",
            "Driveway, walks and lawn on the access path are protected (plywood, mats) and photographed first",
            "Temporary power and water are sorted: whose, from where, and what the owner agreed to",
            "Dust wall and floor protection are up between the work and the lived-in house",
        ],
        "inspect": [
            "Permit posted and approved drawings on site",
            "Sediment and erosion controls in place, where required, before earth is disturbed",
        ]},
        ["Digging before the locate marks are down. Hitting a line stops the job and can hurt someone.",
         "No photos of the existing house. Every old crack becomes yours.",
         "Building to a setback from a fence line instead of a surveyed line."]),

    ("footings", "Excavation and footings", ("layout and excavation", "footings"), {
        "before": [
            "Addition corners and finished floor height are set from the EXISTING house floor, not from grade",
            "Excavator knows the footing depth below frost line and where spoil goes; nothing piled against the house",
            "Existing foundation is exposed carefully where the new one meets it; no undermining of the old footing",
            "Footing inspection is scheduled before concrete is ordered",
        ],
        "cover": [
            "Footings bear on undisturbed soil: no loose fill, mud or standing water in the trench",
            "Footing width, depth and steps match the drawings; rebar size, laps and clearance are right and chaired up",
            "Dowels into the existing foundation are drilled and set where the drawings show them",
            "Sleeves for water, sewer, electric and drain lines through the footing or wall are in before the pour",
            "Soft spots, old fill, a buried tank or water were reported and answered before pouring (log it in Conditions)",
        ],
        "inspect": [
            "Trench depth, width and the soil at the bottom",
            "Rebar in place and supported before concrete arrives",
            "Grounding electrode (footing rebar ground), if the electrical drawings call for one",
        ]},
        ["Floor height set wrong. A 1 inch step between old and new shows at every doorway for the life of the house.",
         "Pouring before the footing inspection. It gets dug out or cored.",
         "Forgetting a sleeve. Coring a foundation wall later costs a day and a favor."]),

    ("foundation", "Foundation walls, waterproofing and backfill",
     ("foundation walls", "waterproofing", "backfill"), {
        "before": [
            "Wall heights, beam pockets, window and door openings and anchor bolt layout are marked from the drawings",
            "Anchor bolts or straps are on site with the spacing and embedment the drawings call for",
            "Foundation drain has somewhere to go: daylight or a sump, decided before the walls go up",
        ],
        "cover": [
            "Walls are plumb, square and at height; diagonals checked before the framer arrives",
            "Anchor bolts are in at the right spacing, near each corner and each side of every opening",
            "Waterproofing or dampproofing covers the wall down over the footing joint, with no holidays",
            "Drain tile is in stone, wrapped in fabric, sloped to its outlet, and tied to nothing it shouldn't be",
            "Walls are braced or the floor is on before backfilling; backfill is clean, in lifts, no frozen lumps or debris",
            "Grade falls away from the house on every side when backfill is done",
        ],
        "inspect": [
            "Waterproofing and drain tile before any backfill",
            "Anchor bolts, wall thickness and reinforcing",
        ]},
        ["Backfilling an unbraced wall. It cracks or moves, and nobody sees it until the basement leaks.",
         "Backfilling before the waterproofing inspection.",
         "Drain tile with no outlet. It is a buried bathtub."]),

    ("slab", "Underslab and slab", ("underslab plumbing and slab",), {
        "before": [
            "Underslab plumbing is laid out from the fixture locations on the drawings and the actual fixtures chosen",
            "Radon piping, vapor barrier and stone base are per the drawings and the local code",
            "Floor drains, sump pit and any conduit under the slab are located",
        ],
        "cover": [
            "Underslab plumbing is tested and inspected before it is covered",
            "Drain locations are measured from the framing lines, not eyeballed: tub, shower and toilet centers",
            "Vapor barrier is lapped, taped and not torn up by the crew; stone is compacted",
            "Slab height and any slope to drains are set; control joints planned",
        ],
        "inspect": [
            "Underslab plumbing under test (water or air)",
            "Vapor barrier, stone and any reinforcing before the pour",
        ]},
        ["A toilet or shower drain 3 inches off. It means breaking out new concrete.",
         "Covering underslab pipe before the test and inspection."]),

    ("framing", "Framing: floors, walls and roof",
     ("floor system", "wall framing", "roof framing"), {
        "before": [
            "Lumber, engineered beams, joists, trusses and hardware on site match the drawings and the truss or joist layout sheets",
            "Sill sealer and treated sill plate are ready; foundation is checked square and level and shimmed where needed",
            "Window and door rough openings are taken from the ORDERED units' rough-opening sheet, not the drawing alone",
            "Framer has the structural sheets and knows the point loads: what posts carry down to, all the way to footing",
            "Stair opening, tub and shower sizes, and any dropped or raised floors are confirmed before layout",
        ],
        "cover": [
            "Point loads are carried: solid blocking and posts under every beam end and girder truss, floor to foundation",
            "Hangers, straps, hold-downs and hurricane ties are the ones on the drawings, with every hole nailed",
            "Engineered joists and beams have no field notches or holes outside what the maker allows",
            "Sheathing nailing pattern is right on walls and roof; shear walls and braced panels are where the drawings put them",
            "Walls are plumb and straight; ceilings and floors are flat enough for cabinets and tile (string or laser them)",
            "Blocking is in for cabinets, vanities, grab bars, handrails, TVs, shower doors, towel bars and closet shelving",
            "Fire blocking and draft stopping are in at soffits, chases, stairs and between floors",
            "Stairs: rise and run are even top to bottom, headroom is clear, per the code and drawings",
            "Attic access, crawl access and any mechanical platforms are framed",
        ],
        "inspect": [
            "Structural members against the approved drawings: beams, headers, posts, bearing",
            "Hangers and connectors, nailing, anchor bolts with washers and nuts",
            "Notches and bored holes in studs and joists, after the trades have been through",
            "Fire blocking and draft stopping",
        ]},
        ["Rough openings framed to the drawing when the ordered window is a different size.",
         "A beam bearing on subfloor with nothing under it. It shows up as a cracked ceiling a year later.",
         "No blocking. Nobody thinks about it until the cabinet installer or the glass company is standing there.",
         "A plumber notching a joist or cutting a truss after framing passed. Walk it again before the framing inspection."]),

    ("dryin", "Dry-in: roofing, windows, doors and siding",
     ("roofing:", "windows and exterior doors", "siding and exterior trim"), {
        "before": [
            "Windows and doors are checked against the order on delivery: sizes, handing, grids, tempered where required",
            "Housewrap or sheathing tape system, flashing tape and pan flashing are on site and are one compatible system",
            "Roofer has the valley, eave and wall flashing details; ice barrier at eaves where the code calls for it",
            "Siding and trim color and profile are the ones the owner signed for",
        ],
        "cover": [
            "Roof underlayment, drip edge, step and kick-out flashing are in before shingles hide them",
            "Housewrap is lapped like shingles, top over bottom, and taped; nothing reverse-lapped",
            "Windows: sill pan, then jambs, then head flashing, in that order; nailed per the maker; shimmed, square, operating",
            "Exterior doors swing clear, are sealed at the sill, and have a pan under them",
            "Every penetration is flashed or booted: vents, hose bibs, lights, meter, range hood, dryer",
            "Siding clearances above roofs, decks and grade are held; trim is back-primed and caulked where the maker says",
            "Roof and attic ventilation (soffit and ridge) is open, not buried in insulation or blocked by framing",
        ],
        "inspect": [
            "Often no separate inspection here: the inspector sees what is left showing at framing and final",
            "Window safety glazing and egress sizes; flashing where still visible",
        ]},
        ["A window flashed in the wrong order. It leaks inside the wall for years before anyone knows.",
         "No kick-out flashing where a roof dies into a wall. It rots the corner below.",
         "Hanging siding before the tie-in to the old house is weathertight."]),

    ("tiein", "Tie-in to the existing house", ("tie-in to existing house",), {
        "before": [
            "Owner has notice of the day the house is opened up: dust, noise, weather risk, and which rooms are off limits",
            "Temporary shoring is designed (by the engineer if a bearing wall or beam is involved) and on site",
            "What is in the wall being opened is known: wires, pipes, ducts, gas. Shut off and re-routed first",
            "Weather is watched: tarps, temporary wall and a plan for tonight if the opening is not closed by dark",
            "Dust wall, zipper door, floor protection and return-air vents covered on the house side",
        ],
        "cover": [
            "New header or beam is in with full bearing and posts carried to foundation before shoring comes out",
            "Old and new floors meet flush (or the step is the one on the drawings); old and new ceilings line up",
            "Roof and wall tie-ins are flashed and woven into the existing roofing and siding, not just caulked",
            "Anything found inside the old wall (rot, old wiring, no header, pests) is photographed and logged in Conditions",
            "Old and new structure are tied together per the drawings: straps, bolts, ledger fasteners",
            "House is secure and weathertight at the end of every day it is open",
        ],
        "inspect": [
            "New structure at the opening: header, bearing, connections",
            "Smoke and CO alarms: an addition often triggers bringing the whole house up to current rules. Ask early",
        ]},
        ["Opening the house before the addition is dried in.",
         "Pulling shoring before the load path is complete.",
         "Finding rot or bad wiring and fixing it without telling the owner first. Free work, and an argument."]),

    ("rough", "Rough-ins: plumbing, mechanical, electrical",
     ("plumbing rough-in", "mechanical rough-in", "electrical rough-in"), {
        "before": [
            "Fixtures are CHOSEN and their rough-in sheets are on site: tub, shower valves, wall-hung toilets, vanities, range, hood",
            "Walked the house with the owner and the electrician: switch and outlet locations, lights, fans, TV, data, exterior",
            "Order of the trades is agreed: usually plumbing and HVAC first (they are least flexible), electrical last",
            "Duct, flue, dryer vent and range hood routes and where each leaves the house are settled",
            "Each trade has pulled its own permit where the county requires it",
        ],
        "cover": [
            "Plumbing: supply and drain lines are under test; valve heights and depths suit the finished wall thickness",
            "Tub and shower are set, level, supported and protected; shower pan or liner is flood tested",
            "Nail plates on every stud and plate where a pipe or wire is close to the face",
            "Mechanical: ducts sealed and supported; returns in every closed room or a transfer path; condensate has a drain",
            "Bath fans, dryer and range hood are ducted to OUTSIDE with the shortest, straightest run, not into the attic",
            "Electrical: box heights are consistent; boxes set for the finished wall depth, including tile and cabinets",
            "Dedicated circuits where needed (kitchen, bath, laundry, mechanical, microwave); panel has the room",
            "Low voltage, doorbell, thermostat, speaker and security wire are in before insulation",
            "Fire caulk or foam at every hole through a top plate, bottom plate and between floors",
            "Photographed EVERY wall and ceiling before insulation (use Photos): the record of what is where",
        ],
        "inspect": [
            "Plumbing under pressure or water test; drain slope, venting, supports",
            "Electrical: box fill, stapling, grounding, protection plates, circuits against the code",
            "Mechanical: duct support and sealing, clearances, gas pipe test, combustion air and venting",
            "Notching and boring of framing by the trades",
        ]},
        ["Roughing in a shower valve before the trim is chosen. The valve and the trim are a matched set.",
         "No photos before insulation. The first time someone needs to find a pipe, you'll wish you had them.",
         "A bath fan dumped into the attic. It is mold in two winters.",
         "Boxes set flush to the stud where tile or a backsplash is going."]),

    ("predrywall", "Rough inspections and the pre-drywall walk", ("rough inspections",), {
        "before": [
            "Every trade's rough inspection is passed (or scheduled) BEFORE the framing inspection: most counties want it last",
            "Walked every room yourself with the drawings before calling the inspector",
            "Owner is invited to a pre-drywall walk: last chance to add an outlet or move a light cheaply",
        ],
        "cover": [
            "Trade damage to framing is repaired: over-notched studs, cut plates, drilled joists",
            "All blocking is in (walk it room by room against the cabinet and bath accessory list)",
            "Tub and shower surrounds have the right backer, not drywall, where tile goes",
            "Anything the owner asked for on the walk is written down as a change before work is done",
            "Inspection stickers or approvals are photographed and logged in Inspections",
        ],
        "inspect": [
            "Framing, with everything the trades did to it",
            "Fire blocking and fire caulk at penetrations",
            "Rough plumbing, mechanical and electrical approvals on the card before insulation goes in",
        ]},
        ["Insulating before all rough inspections are signed. It comes back out.",
         "Skipping the owner walk. Moving an outlet now is ten minutes; after paint it is a change order and a patch."]),

    ("insulation", "Insulation and air sealing", ("insulation and inspection",), {
        "before": [
            "R-values and types for walls, ceilings, floors and rim are the ones on the drawings and energy sheet",
            "Air sealing is done first: plates, rim, windows and doors, top-plate holes, tub and fireplace chases",
            "Baffles are in at the eaves so insulation does not block the soffit vents",
        ],
        "cover": [
            "Batts fill the cavity with no gaps or compression; split around wires and pipes, cut around boxes",
            "Behind tubs, showers, fireplaces and knee walls is insulated and has an air barrier",
            "Recessed lights are rated for insulation contact where they touch it",
            "Vapor retarder, where the drawings call for one, is on the correct side",
            "Attic hatch and any attic ducts are insulated and sealed",
        ],
        "inspect": [
            "Insulation installed and R-values against the approved energy documents",
            "Air sealing; some counties require a blower door test at the end, so this is where it is won or lost",
        ]},
        ["Drywall over uninspected insulation.",
         "An uninsulated wall behind a tub on an outside wall. Cold bathroom and frozen pipes."]),

    ("drywall", "Drywall and first paint", ("drywall", "prime and first coat"), {
        "before": [
            "Insulation inspection is passed; all walls photographed",
            "Right board in the right place: moisture-resistant or cement board in wet areas, fire-rated at garage and under stairs",
            "House is heated and dry enough for mud to cure; windows and floors are protected",
            "Finish level is agreed for each area (smooth walls under glossy paint and raking light need more work)",
        ],
        "cover": [
            "Screw pattern is right and screws are set, not broken through the paper",
            "Every outlet, switch, light and vent is cut out and none are buried (count them against the rough photos)",
            "After priming, walked the walls with a light held flat to the surface and marked every flaw for the finisher",
            "Corners are straight, ceilings flat, and joints are not visible through primer",
        ],
        "inspect": [
            "Some counties inspect drywall fastening, or fire-rated assemblies at the garage, before taping. Ask at permit",
        ]},
        ["A buried electrical box. Found at trim-out by an electrician with a drywall saw.",
         "Accepting the finish before primer. Primer shows what bare mud hides."]),

    ("tile", "Tile and flooring", ("tile:", "flooring"), {
        "before": [
            "Tile, grout color, layout and edge trim are chosen and signed; material is on site and all one lot",
            "Shower pan or liner has passed its flood test; waterproofing membrane is complete and cured",
            "Subfloor is flat, stiff and the right underlayment is down for the floor going on it",
            "Wood flooring has acclimated in the house with the heat or air running; moisture is checked",
            "Layout is dry-fit: where cuts land, centered on what, and how it meets the next room",
        ],
        "cover": [
            "Shower floor slopes to the drain everywhere; niches and benches slope out",
            "Tile layout matches what was agreed; cuts are balanced; edges and transitions are finished",
            "Movement joints at perimeters and changes of plane are caulked, not grouted",
            "Floor transitions between rooms and to the old house are flush or have the agreed threshold",
            "Finished floors are protected the day they go down",
        ],
        "inspect": [
            "Shower pan flood test, where the county inspects it",
        ]},
        ["Tiling a shower that was never flood tested.",
         "Hardwood installed the day it was delivered. It gaps or cups by the first season change.",
         "No layout agreed. The owner's first look is a sliver cut at the doorway."]),

    ("cabinets", "Cabinets and countertops", ("cabinets and vanities", "countertop"), {
        "before": [
            "Cabinet order is checked on delivery against the drawings: every box, panel, filler, crown and toe kick",
            "Appliance cut sheets are on site and the openings are confirmed against the ACTUAL appliances",
            "Walls are checked plumb and floors level along the cabinet runs; the high point of the floor is marked",
            "Plumbing and electrical stub-outs land inside the right cabinets",
        ],
        "cover": [
            "Cabinets are level, plumb, screwed to blocking and to each other; doors and drawers adjusted",
            "Appliance openings measured again after install: fridge, range, dishwasher, microwave, hood",
            "Countertop template is made only after cabinets are fully set, with the sink and faucet on site",
            "Owner approved the template: overhangs, seams, edge, sink position, backsplash height",
            "Tops are supported at spans, dishwasher and overhangs; seams are tight; sink is mounted and sealed",
        ],
        "inspect": [
            "Nothing separate here; clearances at the range and hood are looked at on final",
        ]},
        ["Templating tops before the sink and faucet are on site.",
         "A refrigerator opening 1/2 inch short. It is a cabinet reorder with a ten week lead.",
         "Damaged or missing cabinet parts found at install instead of at delivery."]),

    ("trim", "Interior trim and finish paint", ("interior doors and trim", "finish paint"), {
        "before": [
            "Door schedule is checked: sizes, swings, handing, hardware function (privacy, passage, dummy)",
            "Trim profiles match what was chosen and, at the tie-in, match or deliberately differ from the old house",
            "Paint colors and sheens by room are signed by the owner, with a sample on the wall",
            "Floors and cabinets are covered before painters start",
        ],
        "cover": [
            "Doors swing free, latch, and have even gaps; nothing rubs the finished floor",
            "Trim joints are tight, nail holes filled, caulk lines clean",
            "Handrails and guards are solid and at the heights the code calls for",
            "Painted surfaces checked in daylight and with a light: coverage, cut lines, no drips or holidays",
            "Closet shelving, attic stair and access panels are in",
        ],
        "inspect": [
            "Stairs, handrails and guards on final",
        ]},
        ["Painting before the punch walk on trim. Every fix after is a touch-up that shows.",
         "A door that swings into a light switch or a toilet."]),

    ("trimout", "Trim-out: plumbing, electrical, mechanical, appliances",
     ("plumbing trim-out", "electrical trim-out", "mechanical trim-out", "appliances"), {
        "before": [
            "Fixtures, lights, devices and appliances are on site, checked for damage and counted against the selections",
            "Countertops and tile are done wherever a fixture sits on them",
            "Device and plate colors, and dimmer locations, are confirmed with the owner",
        ],
        "cover": [
            "Every fixture runs: hot on the left, no leaks under sinks after an hour, drains fast, toilets solid",
            "Every outlet tested; GFCI and arc-fault protection trips and resets; every switch does what its label says",
            "Smoke and CO alarms are in every required place and all sound together",
            "Heating and cooling run in both modes; filter is in; thermostat is set up; condensate drains",
            "Bath fans, range hood and dryer actually move air to outside (check at the wall cap)",
            "Appliances are installed, leveled, anti-tip bracket on the range, and run through a cycle",
            "Panel is labeled circuit by circuit",
            "Manuals, warranties and model numbers are collected for the owner (use Closeout)",
        ],
        "inspect": [
            "Electrical final: devices, GFCI and arc-fault, alarms, panel labeling",
            "Plumbing final: fixtures, water heater, relief valve piping",
            "Mechanical final: equipment, venting, gas",
        ]},
        ["Leaving leak checks to the plumber. Open every vanity yourself the next morning.",
         "No anti-tip bracket on the range. Inspectors look for it, and it matters."]),

    ("closeout", "Finals, punch and turnover",
     ("final inspections", "punch list", "homeowner walk-through", "final grade"), {
        "before": [
            "Every trade final is passed before the building final; any county special inspections or tests are done",
            "House numbers, final grading, downspouts and splash blocks, steps, handrails and landings are complete",
            "Your own punch walk is done and worked off BEFORE the owner's walk",
            "House is professionally cleaned, including windows, inside cabinets and the ducts' filter",
        ],
        "cover": [
            "Certificate of occupancy or final approval is in hand and photographed",
            "Owner walk is done room by room, one list, signed and dated by both of you (use Punch List)",
            "Owner is shown the shutoffs: water main, gas, electrical panel, hose bibs, and how to change the filter",
            "Closeout package is handed over: warranties, manuals, paint colors, tile and flooring lot numbers, sub contacts",
            "Yard, driveway and anything damaged by access is restored; lawn repair is agreed for the right season",
            "Final payment, final change orders and lien waivers are squared away",
            "A date is set for the follow-up visit (30 days and 11 months are common)",
        ],
        "inspect": [
            "Building final: alarms, guards and handrails, egress, grading away from the house, address posted",
            "All trade finals on the card first",
        ]},
        ["Letting the owner find the punch list. Find it first.",
         "Turning over the keys before final approval.",
         "No walkthrough signature. The list never ends."]),
]
BY_KEY = {p[0]: p for p in PHASES}


def item_id(text):
    return hashlib.sha1(" ".join(str(text).split()).lower().encode()).hexdigest()[:10]


def checks(phase, extra=()):
    """[(id, section, text)] for one phase, built-in checks first, then the job's own."""
    key, _, _, parts, _ = phase
    out = [(item_id(t), sec, t) for sec, _ in SECTIONS for t in parts.get(sec, [])]
    out += [(e["id"], e.get("sec", "cover"), e["text"]) for e in extra if e.get("id") and e.get("text")]
    return out


# ------------------------------------------------------------------ storage

def _state(pid):
    """{phase key: {"done": [ids], "when": {id: "iso by"}, "extra": [...], "notes": ""}}"""
    store = st.session_state.setdefault("_playbook", {})
    if pid not in store:
        rows = firebase.doc_list(COL_PLAYBOOK, where=("project_id", "==", pid), limit=200) \
            if firebase.is_live() else []
        store[pid] = {r.get("phase"): r for r in rows if r.get("phase")}
    return store[pid]


def _rec(pid, key):
    return _state(pid).setdefault(key, {"project_id": pid, "phase": key, "done": [], "when": {}, "extra": [],
                                        "notes": ""})


def _save(pid, key):
    rec = _rec(pid, key)
    rec["updated"] = datetime.now().isoformat()
    ok = firebase.doc_set(COL_PLAYBOOK, f"{pid}_{key}", rec)
    return "cloud" if ok else ("lost" if firebase.is_live() else "session")


def set_done(pid, key, iid, done):
    rec = _rec(pid, key)
    have = [x for x in rec.get("done") or [] if x != iid]
    if done:
        have.append(iid)
        who = (users.current() or {}).get("name") or ""
        rec.setdefault("when", {})[iid] = f"{datetime.now().isoformat(timespec='minutes')} {who}".strip()
    rec["done"] = have
    return _save(pid, key)


def progress(pid, phase, section=None):
    """(done, total) for a phase, or for one of its sections."""
    rec = _state(pid).get(phase[0]) or {}
    done = set(rec.get("done") or [])
    rows = [c for c in checks(phase, rec.get("extra") or []) if section in (None, c[1])]
    return sum(1 for c in rows if c[0] in done), len(rows)


# ------------------------------------------------------------- the schedule

def timing(plan, today):
    """{phase key: (start, end, state)} from the job's schedule: the earliest
    start and latest finish of the schedule lines that belong to each phase.
    state is 'done', 'active' or 'ahead'. Phases with no line are left out."""
    if not plan or not plan.get("tasks"):
        return {}
    import sp_schedule as schedule
    try:
        rows = schedule.scheduled(plan)
    except Exception:
        return {}
    out = {}
    for key, _, words, _, _ in PHASES:
        mine = [t for t in rows if any(w in str(t.get("task", "")).lower() for w in words)]
        if not mine:
            continue
        start, end = min(t["start"] for t in mine), max(t["end"] for t in mine)
        states = {t.get("state") for t in mine}
        state = "done" if states == {"done"} else ("active" if (start <= today or "active" in states) else "ahead")
        out[key] = (start, end, state)
    return out


def _plan(pid):
    try:
        import sp_schedule_panel
        return sp_schedule_panel.current_plan(pid)
    except Exception:
        return None


def up_next(pid, today, plan=None):
    """[(phase, start, end, state)] under way now or starting within AHEAD days, soonest first."""
    when = timing(plan if plan is not None else _plan(pid), today)
    out = []
    for p in PHASES:
        if p[0] not in when:
            continue
        start, end, state = when[p[0]]
        if state == "active" or (state == "ahead" and (start - today).days <= AHEAD):
            out.append((p, start, end, state))
    return sorted(out, key=lambda x: (x[3] != "active", x[1]))


def brief(proj, today, plan=None):
    """(act lines, watch lines, anything started) for the Today page."""
    pid = proj["id"]
    act, watch = [], []
    day = lambda d: f"{d:%a %b} {d.day}"
    for p, start, end, state in up_next(pid, today, plan):
        b_done, b_all = progress(pid, p, "before")
        c_done, c_all = progress(pid, p, "cover")
        if state == "ahead" and b_done < b_all:
            line = f"{p[1]} starts {day(start)}: {b_all - b_done} of {b_all} checks before it starts are still open"
            (act if (start - today).days <= 2 else watch).append(line)
        elif state == "active":
            if b_done < b_all:
                watch.append(f"{p[1]} is under way with {b_all - b_done} 'before it starts' checks never ticked")
            if c_done < c_all:
                left = (end - today).days
                line = f"{p[1]}: {c_all - c_done} of {c_all} checks before it's covered are still open" \
                       + (f" (it finishes {day(end)})" if left >= 0 else "")
                (act if 0 <= left <= 2 else watch).append(line)
    started = any((r.get("done") or r.get("extra")) for r in _state(pid).values())
    return act, watch, started


# ------------------------------------------------------------------ printing

def phase_pdf(proj, phase, rec, company=""):
    C = pdfkit._clean
    key, name, _, _, costly = phase
    done = set((rec or {}).get("done") or [])
    pdf = pdfkit._RFIDoc(company or projects.company(proj), "", title="PHASE CHECKLIST", tag=C(name).upper()[:40])
    pdf.add_page()
    pdfkit._field_grid(pdf, [("Project", proj.get("name", "")), ("Phase", name),
                             ("Printed", f"{date.today():%B} {date.today().day}, {date.today().year}")])
    rows = checks(phase, (rec or {}).get("extra") or [])
    for sec, label in SECTIONS:
        mine = [c for c in rows if c[1] == sec]
        if not mine:
            continue
        pdfkit._section(pdf, label, "\n".join(f"[{'x' if i in done else '  '}]  {t}" for i, _, t in mine))
    if costly:
        pdfkit._section(pdf, "Costly if missed", "\n".join(f"-  {t}" for t in costly))
    if str((rec or {}).get("notes", "")).strip():
        pdfkit._section(pdf, "Notes", rec["notes"])
    pdf.ln(4)
    pdf.set_x(14)
    pdf.set_font("helvetica", "", 7.5)
    pdf.set_text_color(*pdfkit.STEEL)
    pdf.multi_cell(188, 4, "General good practice for wood-framed houses. Not the building code and not this job's "
                           "drawings: the approved drawings, the engineer, the manufacturer and the inspector govern.")
    return bytes(pdf.output())


# --------------------------------------------------------------------- page

def render(proj):
    pid = proj["id"]
    today = date.today()
    ui.title("Playbook", "What to check at each phase of a house job: before the trade starts, before the work "
                         "is covered, and what the inspector looks at. General good practice, not the code and "
                         "not your drawings. Tick things off as you walk them, and add your own as you learn "
                         "how this builder does it.")
    for level, text in st.session_state.pop("_pb_msgs", []):
        getattr(st, level, st.info)(text)
    when = timing(_plan(pid), today)
    nxt = up_next(pid, today)
    day = lambda d: f"{d:%a %b} {d.day}"

    if nxt:
        st.markdown('<div class="module-tag">Up next on the schedule</div>', unsafe_allow_html=True)
        cols = st.columns(min(4, len(nxt)))
        for col, (p, start, end, state) in zip(cols, nxt[:4]):
            d, a = progress(pid, p)
            with col.container(border=True):
                st.markdown(f"**{p[1]}**")
                st.caption(("Under way, through " + day(end)) if state == "active" else ("Starts " + day(start)))
                st.progress(d / a if a else 0.0, text=f"{d} of {a} checked")
                if st.button("Open", key=f"pb_go_{p[0]}", **compat.stretch()):
                    st.session_state["pb_phase"] = p[0]
                    st.rerun()
    elif not when:
        st.caption("With a schedule on the Schedule page, the phases coming up show here and on Today. "
                   "Without one, pick a phase below.")

    keys = [p[0] for p in PHASES]
    if st.session_state.get("pb_phase") not in keys:
        st.session_state["pb_phase"] = nxt[0][0][0] if nxt else keys[0]

    def label(k):
        p = BY_KEY[k]
        tail = ""
        if k in when:
            tail = {"done": " · done", "active": " · under way", "ahead": f" · starts {day(when[k][0])}"}[when[k][2]]
        return f"{keys.index(k) + 1}. {p[1]}{tail}"

    key = st.selectbox("Phase", keys, key="pb_phase", format_func=label)
    phase = BY_KEY[key]
    rec = _rec(pid, key)
    done = set(rec.get("done") or [])
    rows = checks(phase, rec.get("extra") or [])
    can_edit = not users.view_only()

    left, right = st.columns([2.3, 1])
    with left:
        for sec, name in SECTIONS:
            mine = [c for c in rows if c[1] == sec]
            if not mine:
                continue
            d = sum(1 for c in mine if c[0] in done)
            st.markdown(f"**{name}**  ·  {d} of {len(mine)}")
            for iid, _, text in mine:
                was = iid in done
                now = st.checkbox(text, value=was, key=f"pb_{pid}_{key}_{iid}", disabled=not can_edit)
                if now != was:
                    note = projects.save_note(set_done(pid, key, iid, now))
                    if note:
                        st.session_state.setdefault("_pb_msgs", []).append(("warning", note))
                    st.rerun()
    with right:
        with st.container(border=True):
            st.markdown("**Costly if missed**")
            for t in phase[4]:
                st.markdown(f"- {t}")
        if can_edit:
            with st.form(f"pb_add_{key}", clear_on_submit=True, border=True):
                st.markdown("**Add your own check**")
                text = st.text_input("Check", label_visibility="collapsed",
                                     placeholder="Something this builder or this county always wants")
                sec = st.selectbox("Where", [s for s, _ in SECTIONS], format_func=dict(SECTIONS).get,
                                   label_visibility="collapsed")
                if st.form_submit_button("Add") and text.strip():
                    rec.setdefault("extra", []).append({"id": "x" + item_id(text + str(datetime.now())),
                                                        "sec": sec, "text": " ".join(text.split())[:220]})
                    note = projects.save_note(_save(pid, key))
                    if note:
                        st.session_state.setdefault("_pb_msgs", []).append(("warning", note))
                    st.rerun()
            with st.form(f"pb_notes_{key}", border=True):
                notes = st.text_area("What I learned on this phase", value=rec.get("notes", ""), height=110,
                                     placeholder="What caught you out, what the inspector asked for, "
                                                 "what you'd do first next time.")
                if st.form_submit_button("Save notes"):
                    rec["notes"] = notes.strip()[:3000]
                    note = projects.save_note(_save(pid, key))
                    st.session_state.setdefault("_pb_msgs", []).append(
                        ("warning", note) if note else ("success", "Notes saved."))
                    st.rerun()
        try:
            st.download_button("Print this phase (PDF)", phase_pdf(proj, phase, rec),
                               f"Checklist_{key}.pdf", "application/pdf", key=f"pb_pdf_{key}", **compat.stretch())
        except Exception as e:
            st.caption(f"The PDF could not be built: {e}")
        mine = [e for e in rec.get("extra") or []]
        if mine and can_edit:
            with st.popover("Remove one of my own checks", **compat.stretch()):
                pick = st.selectbox("Which", [e["id"] for e in mine], key=f"pb_rm_{key}",
                                    format_func=lambda i: next(e["text"] for e in mine if e["id"] == i)[:70])
                if st.button("Remove it", key=f"pb_rm_go_{key}"):
                    rec["extra"] = [e for e in mine if e["id"] != pick]
                    rec["done"] = [x for x in rec.get("done") or [] if x != pick]
                    _save(pid, key)
                    st.rerun()
