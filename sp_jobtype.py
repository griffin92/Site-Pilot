"""What kind of job a project is, and what that changes.

The program grew up on restaurant build-outs, and its starting lists said so:
hood inspections, health department, walk-in coolers. An office fit-out, a
new building out of the ground and a house addition each meet different
inspections, wait on different long-lead items and get missed in different
places. A project says which it is (`job_type`), set when it is made and
changeable in Settings, and everything that differs is in THIS file, so one
more kind of job is one more entry here: its lists, a schedule to start
from, its example text and a paragraph for the AI.

Nothing here deletes or converts. The type only decides what a "start from
the usual list" button adds, which examples the boxes show, whether the
Selections tab is there, and what the AI is told about the job.
"""
import streamlit as st

# "commercial" is the first kind there was and means a restaurant build-out;
# the name is kept because projects are saved with it.
COMMERCIAL, OFFICE, GROUNDUP, RESIDENTIAL = "commercial", "office", "groundup", "residential"
KINDS = [OFFICE, COMMERCIAL, GROUNDUP, RESIDENTIAL]
LABELS = {OFFICE: "Office / tenant fit-out", COMMERCIAL: "Restaurant build-out",
          GROUNDUP: "Ground-up commercial", RESIDENTIAL: "Residential"}
_WORDS = {OFFICE: "an office fit-out", COMMERCIAL: "a restaurant build-out",
          GROUNDUP: "a ground-up building", RESIDENTIAL: "a house addition or remodel"}


def of(proj):
    """Which kind a project is. One made before kinds existed is a restaurant build-out."""
    kind = (proj or {}).get("job_type")
    return kind if kind in LABELS else COMMERCIAL


def current():
    """The open project's kind (for code that isn't handed the project)."""
    return of(st.session_state.get("active_project"))


def residential(proj=None):
    return (of(proj) if proj is not None else current()) == RESIDENTIAL


def kind(proj=None):
    return of(proj) if proj is not None else current()


def words(proj=None):
    """What to call the job on a button: 'an office fit-out', 'a ground-up building'..."""
    return _WORDS[kind(proj)]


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


# ============================================================ office fit-out
OFFICE_INSPECTIONS = ["Underslab / floor trenching (if any)", "Framing / wall close-in", "Electrical rough-in",
                      "Plumbing rough-in", "Mechanical rough-in", "Fire sprinkler rough-in / hydro",
                      "Fire alarm rough-in", "Low voltage / access control rough-in", "Insulation / fire stopping",
                      "Above-ceiling", "Electrical final", "Plumbing final", "Mechanical final",
                      "Fire sprinkler final", "Fire alarm final / acceptance test", "Fire marshal final",
                      "Accessibility", "Building final / C of O"]
OFFICE_AUTHORITIES = ["Building department", "Fire marshal", "Third-party agency",
                      "Landlord / building engineer", "Other"]
OFFICE_CLOSEOUT = [("As-built drawings", "Architectural as-builts"), ("As-built drawings", "Electrical as-builts and panel schedules"),
                   ("As-built drawings", "Mechanical and plumbing as-builts"), ("As-built drawings", "Sprinkler and fire alarm as-builts"),
                   ("O&M manual", "HVAC equipment and controls O&M"), ("O&M manual", "Lighting controls O&M and programming"),
                   ("O&M manual", "Door hardware and access control O&M"), ("O&M manual", "Appliances and plumbing fixtures"),
                   ("Warranty", "General contractor warranty letter"), ("Warranty", "Subcontractor warranty letters"),
                   ("Warranty", "Flooring and furniture-system warranties"),
                   ("Attic stock", "Ceiling tile, carpet tile, paint and base"),
                   ("Training", "HVAC controls and lighting controls"),
                   ("Certificate / approval", "Certificate of occupancy"), ("Certificate / approval", "Fire alarm certificate"),
                   ("Certificate / approval", "Sprinkler test certificate"), ("Certificate / approval", "Air balance report"),
                   ("Certificate / approval", "Landlord sign-off / building rules closeout"),
                   ("Lien waiver", "Final lien waivers, all subcontractors"),
                   ("Keys / access", "Keys, key schedule, access cards and codes")]
OFFICE_LONG_LEAD = [("Doors, frames and hardware", "08 11 00", 8), ("Glass partitions and sidelights", "08 80 00", 8),
                    ("Demountable / office fronts", "10 22 00", 10), ("Millwork and casework", "06 40 00", 8),
                    ("Light fixtures and controls", "26 51 00", 10), ("Electrical panels and gear", "26 24 00", 12),
                    ("VAV boxes / HVAC equipment", "23 36 00", 10), ("Carpet tile and resilient flooring", "09 68 00", 6),
                    ("Ceiling grid and specialty ceilings", "09 51 00", 4), ("Fire alarm devices", "28 31 00", 6),
                    ("Access control and security", "28 10 00", 6), ("AV equipment", "27 41 00", 8),
                    ("Plumbing fixtures", "22 40 00", 4), ("Appliances", "11 30 00", 4),
                    ("Window treatments", "12 24 00", 6), ("Signage", "10 14 00", 6),
                    ("Owner's furniture (coordinate delivery)", "12 50 00", 10)]
OFFICE_SCHEDULE = [
    ("Permit in hand, building rules and insurance to landlord", 1, [], "", "Preconstruction"),
    ("Floor protection, temporary partitions, demolition", 4, [1], "Demolition", "Demolition"),
    ("Layout and top track", 2, [2], "Framing", "Framing"),
    ("Metal stud framing", 6, [3], "Framing", "Framing"),
    ("Door frames set", 2, [4], "Framing", "Framing"),
    ("Plumbing rough-in", 4, [4], "Plumbing", "Rough-in"),
    ("Mechanical rough-in: duct, VAVs, piping", 8, [4], "HVAC", "Rough-in"),
    ("Sprinkler relocation", 4, [4], "Sprinkler", "Rough-in"),
    ("Electrical rough-in: walls and overhead", 7, [4], "Electrical", "Rough-in"),
    ("Low voltage, data and access control rough-in", 4, [9], "Low voltage", "Rough-in"),
    ("In-wall blocking and backing", 2, [4], "Framing", "Rough-in"),
    ("Wall rough inspections", 2, [6, 9, 11], "", "Rough-in"),
    ("Insulation and fire stopping", 2, [12], "Insulation", "Close-in"),
    ("Drywall: hang, finish, sand", 10, [13], "Drywall", "Close-in"),
    ("Above-ceiling inspections", 2, [7, 8, 9, 10], "", "Close-in"),
    ("Prime and first coat", 3, [14], "Painting", "Finishes"),
    ("Ceiling grid", 4, [15, 16], "Ceilings", "Finishes"),
    ("Light fixtures, diffusers, sprinkler heads in grid", 4, [17], "Electrical", "Finishes"),
    ("Ceiling tile", 2, [18], "Ceilings", "Finishes"),
    ("Millwork and casework", 5, [16], "Millwork", "Finishes"),
    ("Glass partitions and office fronts", 5, [16], "Glazing", "Finishes"),
    ("Doors and hardware", 4, [16], "Doors", "Finishes"),
    ("Finish paint and wallcovering", 4, [20, 21, 22], "Painting", "Finishes"),
    ("Flooring and base", 6, [23], "Flooring", "Finishes"),
    ("Plumbing, electrical and mechanical trim-out", 4, [24], "", "Trim-out"),
    ("Fire alarm devices and programming", 3, [19], "Fire alarm", "Trim-out"),
    ("Access control, data and AV trim-out", 4, [24], "Low voltage", "Trim-out"),
    ("Start-up, air balance, lighting controls programming", 3, [25], "HVAC", "Closeout"),
    ("Final inspections and fire marshal", 3, [25, 26, 28], "", "Closeout"),
    ("Punch list and final clean", 5, [29], "", "Closeout"),
    ("Furniture delivery and owner's move-in", 3, [30], "", "Closeout"),
]

# ====================================================== ground-up commercial
GROUNDUP_INSPECTIONS = ["Erosion and sediment control", "Footing / foundation reinforcing", "Foundation walls",
                        "Underslab plumbing", "Underslab electrical", "Slab on grade / vapor barrier",
                        "Special inspection: soils and compaction", "Special inspection: concrete",
                        "Special inspection: structural steel, bolting and welding", "Special inspection: masonry",
                        "Framing / structural", "Roof deck and roofing", "Exterior sheathing / air barrier",
                        "Electrical rough-in", "Plumbing rough-in", "Mechanical rough-in", "Gas pressure test",
                        "Fire sprinkler underground / rough-in / hydro", "Fire alarm rough-in",
                        "Insulation / fire stopping", "Above-ceiling / close-in", "Elevator",
                        "Electrical service / utility release", "Site utilities: water, sewer, storm",
                        "Paving, curb and sidewalk", "Electrical final", "Plumbing final", "Mechanical final",
                        "Fire sprinkler final", "Fire alarm final / acceptance test", "Fire marshal final",
                        "Accessibility / site final", "Building final / C of O"]
GROUNDUP_AUTHORITIES = ["Building department", "Fire marshal", "Special inspector / testing agency",
                        "Public works / site inspector", "Utility", "Health department", "Elevator inspector",
                        "Third-party agency", "Other"]
GROUNDUP_CLOSEOUT = [("As-built drawings", "Civil as-builts and survey"), ("As-built drawings", "Architectural and structural as-builts"),
                     ("As-built drawings", "MEP, sprinkler and fire alarm as-builts"),
                     ("O&M manual", "Roofing O&M"), ("O&M manual", "HVAC equipment and controls O&M"),
                     ("O&M manual", "Electrical gear, generator and lighting controls O&M"),
                     ("O&M manual", "Elevator O&M"), ("O&M manual", "Doors, hardware and storefront O&M"),
                     ("O&M manual", "Plumbing equipment O&M"),
                     ("Warranty", "General contractor warranty letter"), ("Warranty", "Roofing manufacturer's warranty"),
                     ("Warranty", "Waterproofing and sealant warranties"), ("Warranty", "Subcontractor warranty letters"),
                     ("Warranty", "Equipment warranties and start-up reports"),
                     ("Attic stock", "Roofing, ceiling tile, flooring, paint"),
                     ("Training", "HVAC and controls"), ("Training", "Fire alarm and sprinkler"), ("Training", "Elevator and generator"),
                     ("Certificate / approval", "Certificate of occupancy"), ("Certificate / approval", "Special inspections final report"),
                     ("Certificate / approval", "Fire alarm and sprinkler certificates"),
                     ("Certificate / approval", "Elevator certificate"), ("Certificate / approval", "Backflow preventer test"),
                     ("Certificate / approval", "Air and water balance report"),
                     ("Certificate / approval", "Stormwater / site bond release"),
                     ("Certificate / approval", "Utility acceptance letters"),
                     ("Lien waiver", "Final lien waivers, all subcontractors and suppliers"),
                     ("Keys / access", "Keys, key schedule, access cards and codes")]
GROUNDUP_LONG_LEAD = [("Electrical switchgear and panels", "26 24 00", 30), ("Generator and transfer switch", "26 32 00", 30),
                      ("Utility transformer (order with the utility)", "26 12 00", 40), ("Structural steel and joists", "05 12 00", 14),
                      ("Metal deck", "05 31 00", 10), ("Precast / tilt-up panels", "03 40 00", 12),
                      ("Rooftop units / HVAC equipment", "23 74 00", 20), ("Elevator", "14 20 00", 24),
                      ("Storefront, curtain wall and glazing", "08 41 00", 12), ("Roofing system", "07 50 00", 8),
                      ("Doors, frames and hardware", "08 11 00", 10), ("Masonry and stone", "04 20 00", 8),
                      ("Metal wall panels", "07 42 00", 12), ("Fire pump and sprinkler material", "21 30 00", 12),
                      ("Fire alarm devices", "28 31 00", 8), ("Light fixtures and site lighting", "26 51 00", 10),
                      ("Plumbing fixtures and water heaters", "22 40 00", 6), ("Millwork and casework", "06 40 00", 8),
                      ("Overhead doors and dock equipment", "08 36 00", 10), ("Storm structures and site precast", "33 40 00", 6)]
GROUNDUP_SCHEDULE = [
    ("Permits in hand, preconstruction meeting, utilities marked", 1, [], "", "Preconstruction"),
    ("Erosion control, construction entrance, clearing", 4, [1], "Sitework", "Sitework"),
    ("Mass grading and building pad", 10, [2], "Sitework", "Sitework"),
    ("Site utilities: storm, sewer, water, fire line", 15, [3], "Site utilities", "Sitework"),
    ("Footings and foundations", 12, [3], "Concrete", "Foundation"),
    ("Underslab plumbing and electrical", 6, [5], "Plumbing", "Foundation"),
    ("Slab on grade", 6, [6], "Concrete", "Foundation"),
    ("Structural steel / bearing walls erected", 15, [7], "Steel", "Structure"),
    ("Joists and metal deck", 6, [8], "Steel", "Structure"),
    ("Elevated slabs (if any)", 8, [9], "Concrete", "Structure"),
    ("Exterior framing and sheathing", 12, [9], "Framing", "Envelope"),
    ("Roofing: dry-in", 10, [9], "Roofing", "Envelope"),
    ("Air barrier, masonry and exterior cladding", 25, [11], "Masonry", "Envelope"),
    ("Storefront, windows and exterior doors: weathertight", 10, [11], "Glazing", "Envelope"),
    ("Rooftop equipment set", 3, [12], "HVAC", "Envelope"),
    ("Interior framing", 12, [12, 14], "Framing", "Interiors"),
    ("Plumbing rough-in", 10, [16], "Plumbing", "Rough-in"),
    ("Mechanical rough-in", 15, [16], "HVAC", "Rough-in"),
    ("Sprinkler rough-in", 10, [16], "Sprinkler", "Rough-in"),
    ("Electrical rough-in and gear set", 15, [16], "Electrical", "Rough-in"),
    ("Low voltage and fire alarm rough-in", 8, [20], "Low voltage", "Rough-in"),
    ("Permanent power energized", 2, [20], "Electrical", "Rough-in"),
    ("Rough and above-ceiling inspections", 3, [17, 18, 19, 21], "", "Rough-in"),
    ("Insulation and fire stopping", 4, [23], "Insulation", "Close-in"),
    ("Drywall: hang, finish, sand", 18, [24], "Drywall", "Close-in"),
    ("Elevator installation", 25, [22], "Elevator", "Interiors"),
    ("Prime, paint and wallcovering", 10, [25], "Painting", "Finishes"),
    ("Ceilings: grid, fixtures, tile", 10, [27], "Ceilings", "Finishes"),
    ("Millwork, doors and hardware", 10, [27], "Millwork", "Finishes"),
    ("Tile and flooring", 12, [29], "Flooring", "Finishes"),
    ("MEP trim-out", 8, [30], "", "Trim-out"),
    ("Fire alarm devices, programming and pre-test", 5, [28], "Fire alarm", "Trim-out"),
    ("Curb, gutter, paving and striping", 12, [13], "Paving", "Sitework"),
    ("Sidewalks, site lighting, landscaping", 10, [33], "Landscaping", "Sitework"),
    ("Start-up, balancing and commissioning", 8, [31], "HVAC", "Closeout"),
    ("Final inspections, fire marshal, site final", 5, [32, 34, 35, 26], "", "Closeout"),
    ("Punch list and final clean", 8, [36], "", "Closeout"),
    ("Certificate of occupancy and turnover", 1, [37], "", "Closeout"),
]

# ---------------------------------------------- what every screen asks for
_LISTS = {
    OFFICE: {"inspections": OFFICE_INSPECTIONS, "authorities": OFFICE_AUTHORITIES, "closeout": OFFICE_CLOSEOUT,
             "long_lead": OFFICE_LONG_LEAD, "schedule": OFFICE_SCHEDULE, "schedule_name": "typical office fit-out"},
    GROUNDUP: {"inspections": GROUNDUP_INSPECTIONS, "authorities": GROUNDUP_AUTHORITIES, "closeout": GROUNDUP_CLOSEOUT,
               "long_lead": GROUNDUP_LONG_LEAD, "schedule": GROUNDUP_SCHEDULE, "schedule_name": "typical ground-up building"},
    RESIDENTIAL: {"inspections": RES_INSPECTIONS, "authorities": RES_AUTHORITIES, "closeout": RES_CLOSEOUT,
                  "long_lead": RES_LONG_LEAD, "schedule": RES_SCHEDULE, "schedule_name": "typical addition"},
    COMMERCIAL: {},          # the restaurant lists live in the screens that grew up with them
}


def usual(what, default, proj=None):
    """This kind of job's usual list of `what` ('inspections', 'authorities',
    'closeout', 'long_lead'), or `default` (the restaurant one) when it has none."""
    return _LISTS[kind(proj)].get(what) or default


def authority_for(inspection, proj=None):
    """Who usually makes this inspection, as a starting guess."""
    name, k = inspection.lower(), kind(proj)
    if k == RESIDENTIAL:
        return "Building department"
    if "health" in name:
        return "Health department"
    if "special inspection" in name and k == GROUNDUP:
        return "Special inspector / testing agency"
    if k == GROUNDUP and any(w in name for w in ("erosion", "site utilities", "paving", "site final")):
        return "Public works / site inspector"
    if k == GROUNDUP and "elevator" in name:
        return "Elevator inspector"
    if k == GROUNDUP and "utility release" in name:
        return "Utility"
    if "fire" in name or "hood" in name:
        return "Fire marshal"
    return "Building department"


def schedule_name(proj=None):
    """'typical addition', or '' when this kind of job has no schedule to start from."""
    return _LISTS[kind(proj)].get("schedule_name", "")


def schedule_tasks(proj=None):
    rows = _LISTS[kind(proj)].get("schedule") or RES_SCHEDULE
    return [{"wbs": n, "task": name, "work_days": days, "predecessors": list(after), "trade": trade, "phase": phase}
            for n, (name, days, after, trade, phase) in enumerate(rows, 1)]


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


_EXAMPLES_MORE = {
    OFFICE: {"project_name": "Harbor Point Suite 400 Fit-Out", "client": "Harbor Point Partners",
             "closeout_item": "Lighting controls O&M", "closeout_from": "Electrical sub",
             "submittal_item": "Glass office fronts", "inspection_area": "Suite 400, or the name if Other",
             "punch_location": "Conference room 412",
             "rfi_subject": "Supply duct main conflicts with existing beam at corridor",
             "rfi_notes": "The 24x12 supply main on M-201 runs through the bottom of the existing beam at grid C-4. "
                          "Ceiling is 9'-0\" there on A-301. Need to know if the duct can be split or the ceiling dropped.",
             "rfi_impact": "Holds duct rough-in at the corridor, grid follows in 5 days",
             "rfi_fix": "Split to two 14x10 ducts either side of the beam"},
    GROUNDUP: {"project_name": "Bay Ridge Medical Office Building", "client": "Bay Ridge Development",
               "closeout_item": "Roofing manufacturer's warranty", "closeout_from": "Roofer",
               "submittal_item": "Switchgear", "inspection_area": "Grid A-D / 1-4, or the name if Other",
               "punch_location": "Level 2 corridor",
               "rfi_subject": "Footing elevation conflicts with storm line at grid A-3",
               "rfi_notes": "Bottom of footing F3 at A-3 is 96.5 on S-101. The 15in storm line on C-4 crosses there "
                            "at invert 97.2. One of them has to move. Need a stepped footing detail or a reroute.",
               "rfi_impact": "Holds footings on the A line, concrete is booked for Thursday",
               "rfi_fix": "Step the footing down 2 ft for 8 ft either side of the pipe and sleeve it"},
}


def example(key, proj=None):
    k = kind(proj)
    if k in _EXAMPLES_MORE:
        return _EXAMPLES_MORE[k].get(key, "")
    pair = _EXAMPLES.get(key)
    return (pair[1] if k == RESIDENTIAL else pair[0]) if pair else ""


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


OFFICE_NOTE = (
    "\n\nABOUT THIS JOB: it is an OFFICE / TENANT FIT-OUT inside an existing commercial building, built by a "
    "general contractor for a tenant or owner, usually under a landlord's building rules. Read and answer for "
    "that, not for a restaurant: there is no commercial kitchen, hood or health department unless the drawings "
    "show one. What gets missed on this kind of job: existing conditions that differ from the drawings (slab "
    "elevations, deck height, existing duct, beams and sprinkler mains in the way of new ceilings), ceiling "
    "heights against ductwork and light fixtures, demising and rated walls carried to the deck with fire "
    "stopping, door hardware and access control power and rough-in, floor boxes and cores (and scanning before "
    "coring), sprinkler head and fire alarm device relocation to suit the new layout, HVAC zoning and "
    "thermostat locations against the new rooms, glass partition and millwork lead times and field dimensions, "
    "furniture power and data feeds, after-hours or noisy-work rules, freight elevator and loading dock limits, "
    "and work that reaches into occupied floors above or below.")

GROUNDUP_NOTE = (
    "\n\nABOUT THIS JOB: it is GROUND-UP COMMERCIAL construction: a new building on an open site, from "
    "sitework and foundations through structure, envelope, interiors and site finishes. Read and answer for "
    "that, not for an interior build-out. What gets missed on this kind of job: civil against architectural "
    "and structural (finished floor and footing elevations, utility crossings under footings, storm and "
    "sanitary inverts, door thresholds against exterior grades and accessible routes), embeds, anchor bolts "
    "and sleeves that must go in before concrete, underslab plumbing and electrical before the pour, steel "
    "and joist details against rooftop unit openings, curbs and loads, special inspections and testing the "
    "structural notes call for, the weather barrier at every transition (roof to wall, window and door "
    "openings, parapets), roof drainage and overflow, long-lead electrical gear, transformer and generator, "
    "utility company coordination and permanent power dates, elevator pit, shaft and machine room "
    "requirements, fire department access, fire line and hydrants, erosion control and stormwater management, "
    "and site work that weather or season can stop (paving, landscaping).")

_NOTES = {COMMERCIAL: "", OFFICE: OFFICE_NOTE, GROUNDUP: GROUNDUP_NOTE, RESIDENTIAL: RES_NOTE}

_last = COMMERCIAL        # the kind of the project most recently drawn (see ai_note)


def seen(proj):
    """Called by the main file each run, with the open project."""
    global _last
    _last = of(proj)


def ai_note():
    """Extra words for every AI instruction, saying what kind of job this is
    ('' for a restaurant build-out, which is what the instructions assume).

    Scans send their calls from worker threads, which cannot see the session,
    so there the answer is the kind of the project last drawn. With two people
    on different kinds of job at the same moment that could be the other one's;
    the cost is a paragraph of context that doesn't apply, and it goes away
    when calls carry their project with them."""
    try:
        proj = st.session_state.get("active_project")
        if proj:
            return _NOTES[of(proj)]
    except Exception:
        pass
    return _NOTES[_last]
