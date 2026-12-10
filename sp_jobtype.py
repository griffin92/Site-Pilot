"""What kind of job a project is, and what that changes.

The program grew up on restaurant build-outs, and its starting lists said so:
hood inspections, health department, walk-in coolers. A house addition meets
none of those and has its own (footing, framing, insulation, the homeowner's
selections). A project says which it is (`job_type`), set when it is made and
changeable in Settings, and everything that differs is in THIS file, so a
third kind of job is one more entry here.

Nothing here deletes or converts. The type only decides what a "start from
the usual list" button adds, which examples the boxes show, whether the
Selections tab is there, and what the AI is told about the job.
"""
import streamlit as st

COMMERCIAL, RESIDENTIAL = "commercial", "residential"
LABELS = {COMMERCIAL: "Commercial", RESIDENTIAL: "Residential"}


def of(proj):
    """'commercial' or 'residential'. A project made before this existed is commercial."""
    return RESIDENTIAL if (proj or {}).get("job_type") == RESIDENTIAL else COMMERCIAL


def current():
    """The open project's kind (for code that isn't handed the project)."""
    return of(st.session_state.get("active_project"))


def residential(proj=None):
    return (of(proj) if proj is not None else current()) == RESIDENTIAL


def words(proj=None):
    """What to call the job on a button: 'a restaurant build-out' / 'a house addition or remodel'."""
    return "a house addition or remodel" if residential(proj) else "a restaurant build-out"


# ------------------------------------------------------------ inspections
# In the order an addition usually meets them.
RES_INSPECTIONS = ["Footing", "Foundation wall / waterproofing", "Underslab plumbing", "Slab / vapor barrier",
                   "Framing", "Sheathing / wall bracing", "Electrical rough-in", "Plumbing rough-in",
                   "Mechanical rough-in", "Gas pressure test", "Fire blocking / draft stopping", "Insulation",
                   "Drywall screw / close-in", "Electrical final", "Plumbing final", "Mechanical final",
                   "Building final / U&O"]
RES_AUTHORITIES = ["Building department", "Third-party agency", "Health department (well / septic)",
                   "HOA / architectural review", "Utility", "Other"]

# ---------------------------------------------------------------- closeout
RES_CLOSEOUT = [("Certificate / approval", "Final inspection approvals / use and occupancy"),
                ("Certificate / approval", "Electrical final certificate"),
                ("Certificate / approval", "Termite treatment certificate"),
                ("Certificate / approval", "Blower door / duct leakage test report"),
                ("O&M manual", "HVAC equipment manuals"), ("O&M manual", "Water heater manual"),
                ("O&M manual", "Appliance manuals"), ("O&M manual", "Window and door care and warranty"),
                ("Warranty", "Builder's warranty letter"), ("Warranty", "Roofing warranty"),
                ("Warranty", "Subcontractor warranty letters"), ("Warranty", "Appliance and equipment registrations"),
                ("Attic stock", "Paint: colors, sheens and leftover cans labelled by room"),
                ("Attic stock", "Spare tile, flooring and grout"),
                ("As-built drawings", "Marked-up set: buried utilities, shut-offs, cleanouts"),
                ("Training", "Homeowner walk-through: shut-offs, panel, filters, thermostats"),
                ("Lien waiver", "Final lien waivers, all subcontractors and suppliers"),
                ("Keys / access", "Keys, garage remotes, codes")]

# ---------------------------------------------------- submittals / long lead
RES_LONG_LEAD = [("Windows and exterior doors", "08 50 00", 10), ("Roof and floor trusses", "06 17 00", 6),
                 ("Engineered lumber and steel beams", "06 18 00", 4), ("Cabinets and vanities", "12 32 00", 10),
                 ("Countertops (template after cabinets set)", "12 36 00", 3), ("Interior doors and trim package", "08 14 00", 5),
                 ("Garage doors", "08 36 00", 6), ("HVAC equipment", "23 81 00", 4),
                 ("Electrical panel / service gear", "26 24 00", 8), ("Plumbing fixtures and trim", "22 40 00", 4),
                 ("Appliances", "11 30 00", 8), ("Tile and stone", "09 30 00", 4), ("Flooring", "09 60 00", 4),
                 ("Light fixtures", "26 51 00", 4), ("Shower glass (measure after tile)", "08 80 00", 3),
                 ("Stair parts and railings", "06 43 00", 5), ("Siding and exterior trim", "07 46 00", 4),
                 ("Roofing", "07 31 00", 3)]

# ------------------------------------------------------- a schedule to start from
# (task, working days, follows which task numbers, trade, phase). A starting
# point for an addition tied into an occupied house: every job's is different.
RES_SCHEDULE = [
    ("Permit in hand, utilities marked", 1, [], "", "Preconstruction"),
    ("Site protection, tree and house protection, temporary fence", 2, [1], "", "Sitework"),
    ("Layout and excavation", 3, [2], "Excavation", "Sitework"),
    ("Footings (form, inspect, pour)", 3, [3], "Concrete", "Foundation"),
    ("Foundation walls", 5, [4], "Concrete", "Foundation"),
    ("Waterproofing, drain tile, foundation inspection", 2, [5], "Waterproofing", "Foundation"),
    ("Backfill and rough grade", 2, [6], "Excavation", "Foundation"),
    ("Underslab plumbing and slab", 4, [7], "Concrete", "Foundation"),
    ("Floor system and subfloor", 4, [8], "Framing", "Framing"),
    ("Wall framing and sheathing", 8, [9], "Framing", "Framing"),
    ("Roof framing and sheathing", 6, [10], "Framing", "Framing"),
    ("Roofing: dry-in", 3, [11], "Roofing", "Envelope"),
    ("Windows and exterior doors", 3, [11], "Framing", "Envelope"),
    ("Tie-in to existing house: openings, structure, weather seal", 4, [12, 13], "Framing", "Envelope"),
    ("Siding and exterior trim", 10, [13], "Siding", "Envelope"),
    ("Plumbing rough-in", 5, [14], "Plumbing", "Rough-in"),
    ("Mechanical rough-in", 5, [14], "HVAC", "Rough-in"),
    ("Electrical rough-in", 6, [16, 17], "Electrical", "Rough-in"),
    ("Rough inspections and framing inspection", 2, [18], "", "Rough-in"),
    ("Insulation and inspection", 3, [19], "Insulation", "Close-in"),
    ("Drywall: hang, finish, sand", 12, [20], "Drywall", "Close-in"),
    ("Prime and first coat", 3, [21], "Painting", "Finishes"),
    ("Tile: floors, showers, backsplash prep", 8, [22], "Tile", "Finishes"),
    ("Flooring", 5, [22], "Flooring", "Finishes"),
    ("Cabinets and vanities", 4, [24], "Cabinets", "Finishes"),
    ("Countertop template, fabricate, install", 10, [25], "Countertops", "Finishes"),
    ("Interior doors and trim", 8, [24], "Trim", "Finishes"),
    ("Finish paint", 5, [27], "Painting", "Finishes"),
    ("Plumbing trim-out", 3, [26], "Plumbing", "Trim-out"),
    ("Electrical trim-out and fixtures", 4, [28], "Electrical", "Trim-out"),
    ("Mechanical trim-out and start-up", 2, [28], "HVAC", "Trim-out"),
    ("Appliances, shower glass, hardware, mirrors", 3, [29, 30], "", "Trim-out"),
    ("Final grade, walks, landscaping repair", 5, [15], "Landscaping", "Sitework"),
    ("Final inspections", 2, [31, 32], "", "Closeout"),
    ("Punch list and final clean", 5, [34], "", "Closeout"),
    ("Homeowner walk-through and turnover", 1, [35], "", "Closeout"),
]


def schedule_tasks():
    return [{"wbs": n, "task": name, "work_days": days, "predecessors": list(after), "trade": trade, "phase": phase}
            for n, (name, days, after, trade, phase) in enumerate(RES_SCHEDULE, 1)]


# ------------------------------------------------------------ the examples
# The grey example text in a box. Keyed by where it is used.
_EXAMPLES = {
    "project_name": ("Riverside Commons Tenant Fit-Out", "Hartley Residence Addition"),
    "client": ("Riverside Holdings", "The Hartleys"),
    "closeout_item": ("Walk-in cooler warranty", "Roofing warranty"),
    "closeout_from": ("Mechanical sub", "Roofer"),
    "submittal_item": ("Walk-in cooler", "Windows"),
    "inspection_area": ("Kitchen, or the name if Other", "Addition, or the name if Other"),
    "punch_location": ("Kitchen", "Primary bath"),
    "rfi_subject": ("Conflict between kitchen hood and structural beam", "New beam pocket lands on existing window header"),
    "rfi_notes": ("The hood on A-401 sits right where the W12 beam runs on S-201. No way to hang it as drawn. "
                  "Need to know if we can drop the hood or if structural needs to move the beam.",
                  "The new LVL on S-2 bears where the existing kitchen window header is on A-3. Nothing "
                  "shows how it's carried down. Need a post and footing detail or a different bearing point."),
    "rfi_impact": ("Holds hood rough-in, 3 day float left", "Holds framing at the tie-in, 2 days of float left"),
    "rfi_fix": ("Drop hood 6in, still meets 6'-6\" clearance", "Add a post in the wall with a pad footing below"),
}


def example(key, proj=None):
    pair = _EXAMPLES.get(key)
    return (pair[1] if residential(proj) else pair[0]) if pair else ""


# ------------------------------------------------------------- for the AI
RES_NOTE = (
    "\n\nABOUT THIS JOB: it is RESIDENTIAL work (a house addition or remodel, usually tied into a house "
    "people are living in), built under the residential code (IRC) by a general contractor for a homeowner, "
    "from an architect's drawings. Read and answer for that, not for a restaurant or tenant build-out: there "
    "is no commercial kitchen, hood, health department or landlord unless the drawings show one. What gets "
    "missed on this kind of job: the tie-in to the existing structure and roof (bearing, headers, flashing, "
    "matching floor heights), foundation and footing steps against existing, egress and tempered glazing, "
    "stair geometry and guards, smoke and CO alarms, fire blocking, energy code items (insulation values, air "
    "sealing, blower door), existing utilities and service size, protecting finished parts of the house, and "
    "anything the homeowner still has to select (cabinets, tile, fixtures, appliances) that a rough-in "
    "dimension depends on.")


_last = COMMERCIAL        # the kind of the project most recently drawn (see ai_note)


def seen(proj):
    """Called by the main file each run, with the open project."""
    global _last
    _last = of(proj)


def ai_note():
    """Extra words for every AI instruction on a residential job, else ''.

    Scans send their calls from worker threads, which cannot see the session,
    so there the answer is the kind of the project last drawn. With two people
    on different kinds of job at the same moment that could be the other one's;
    the cost is a paragraph of context that doesn't apply, and it goes away
    when calls carry their project with them."""
    try:
        proj = st.session_state.get("active_project")
        if proj:
            return RES_NOTE if of(proj) == RESIDENTIAL else ""
    except Exception:
        pass
    return RES_NOTE if _last == RESIDENTIAL else ""
