"""The job binder: one printed book that rides in the truck on a house job.

Everything else in the program lives on a screen. This is the part that has
to work with wet hands and no signal: who to call, where the hospital is, the
county's rules, the layout marks to put on the floor before rough-in, the
phase checklists, and a register of the documents that belong at the job
board. It is built for one project at a time from that project's own details
and printed on letter paper for a three-ring binder (the left margin is wide
enough for the holes).

Tabs
  1  The job and who to call
  2  Safety
  3  The county (local code, inspections, hours, utility locate)
  4  Layout marks and stencils
  5  Phase checklists (the Playbook, printed)
  6  Inspections
  7  Build documents and the job board

WHAT IS AND IS NOT CHECKED. The county sheets carry the date they were
looked up and where; rules change, and the county's own page is the
authority. The safety pages are the federal construction rules most often
met on a house, with the section to look up; the builder's own safety
program governs. The stencils are nominal sizes: the fixture's own cut sheet
is the real size. Nothing here is AI.
"""
from datetime import date

import streamlit as st
from fpdf import FPDF
from fpdf.enums import XPos, YPos

import sp_ui as ui

import sp_compat as compat
import sp_directory as directory
import sp_firebase as firebase
import sp_playbook as playbook
import sp_projects as projects
import sp_rfi as pdfkit

C = pdfkit._clean
IN = 25.4                                   # mm in an inch
LEFT, RIGHT, TOP = 24.0, 14.0, 20.0         # the left margin clears the binder holes
PAGE_W, PAGE_H = 215.9, 279.4
WIDE = PAGE_W - LEFT - RIGHT

TABS = [("job", "The job and who to call"), ("safety", "Safety"), ("county", "The county"),
        ("layout", "Layout marks and stencils"), ("phases", "Phase checklists"),
        ("inspect", "Inspections"), ("docs", "Build documents and the job board")]

# --------------------------------------------------------------- the county
# Looked up from the county's and the state's own pages on the date given.
# Each entry says where it came from, so it can be checked again in a minute.
JURISDICTIONS = {
    "Arlington County, VA": {
        "checked": "December 12, 2026",
        "code": [
            ("Code in force", "2021 Virginia Residential Code, part of the Virginia Uniform Statewide Building Code "
                              "(USBC). In effect since January 18, 2024; the choice of the 2018 edition ended "
                              "January 17, 2025. Virginia's amendments are in it: the model IRC numbers quoted "
                              "online are not always Virginia's."),
            ("Who enforces it", "Arlington County Inspection Services Division (Department of Community Planning, "
                                "Housing and Development). Permits and inspections run through the Permit "
                                "Arlington online portal."),
        ],
        "design": [("Ground snow load", "25 psf"), ("Wind speed", "115 mph"), ("Seismic design category", "B"),
                   ("Weathering", "Severe"), ("Frost line depth", "24 in"), ("Termite", "Moderate to severe"),
                   ("Winter design temperature", "17 F"), ("Ice barrier underlayment", "Required"),
                   ("Flood hazard maps", "FIRM 2013")],
        "design_note": "From the county's Table R301.2(1), Climatic and Geographic Design Criteria (January 2024). "
                       "Footings go to at least the frost line; the drawings may call for deeper.",
        "numbers": [
            ("Stair width", "36 in clear, minimum", "R311.7.1"),
            ("Stair riser", "8 1/4 in maximum; no more than 3/8 in difference within a flight", "R311.7.5.1"),
            ("Stair tread", "9 in minimum", "R311.7.5.2"),
            ("Handrail height", "34 to 38 in above the tread nosing, on stairs with 4 or more risers", "R311.7.8"),
            ("Guards", "36 in high minimum where the drop is more than 30 in", "R312.1"),
            ("Bedroom escape opening", "5.7 sq ft net clear (5.0 sq ft at grade floor); at least 24 in high and "
                                       "20 in wide; sill no more than 44 in above the floor", "R310.2"),
        ],
        "numbers_note": "From the 2021 Virginia Residential Code. Virginia's stair is NOT the model code's "
                        "7 3/4 in riser and 10 in tread. The approved drawings govern; these are for a quick "
                        "check with a tape, not for design.",
        "inspections": [
            ("Footing", "Building", "Before concrete is poured"),
            ("Groundwork", "Plumbing", "Before the under-slab work is covered"),
            ("Slab", "Building", "Before concrete is poured"),
            ("Foundation walls", "Building", "Before concrete walls are poured; also reinforced block walls"),
            ("Backfill", "Building", "After waterproofing, before backfilling"),
            ("Rough-in", "Electrical, mechanical, plumbing", "Before work is covered, and before the first gas test"),
            ("Framing", "Building", "After the rough-ins, or the same day. If any rough-in fails, framing fails"),
            ("Wall bracing", "Building", "Before house wrap goes on or sheathing seams are taped"),
            ("Insulation", "Building", "After insulating, before close-in"),
            ("Gas pressure test", "Plumbing", "Before gas piping is concealed"),
            ("Final", "Electrical, mechanical, plumbing", "After all work is complete"),
            ("Final", "Building", "After the trade finals, or the same day"),
            ("Certificate of occupancy", "CO", "After finals. Apply at least two weeks before move-in"),
        ],
        "inspection_rules": [
            "Schedule in the Permit Arlington portal: find the permit, then Schedule or Request an Inspection. "
            "Each inspection and each permit is scheduled separately.",
            "You pick the day, not the time. A request made before 5 p.m. is done within 24 hours; after 5 p.m., "
            "within 48 hours.",
            "Between 7 and 8 a.m. on the day, the applicant and the contacts on the permit are emailed the "
            "inspector's name and number. Make sure you are a contact on the permit.",
            "Cancelling or moving an inspection on the day costs a re-inspection fee and blocks further scheduling.",
            "Have on site: the approved plans and supporting documents (permit, plat, placards), paper or digital. "
            "The permit holder supplies ladders, scaffold and test equipment.",
            "If Zoning requires a wall check survey, it must be approved before the framing inspection. It is "
            "submitted as an amendment to the building permit in the portal.",
            "Normal inspection hours are Monday to Friday, 8 a.m. to 4:30 p.m. After-hours inspections are asked "
            "for a week ahead and carry an overtime fee.",
        ],
        "hours": [
            "Construction noise, including power equipment, is allowed 7 a.m. to 9 p.m. Monday to Friday, and "
            "10 a.m. to 9 p.m. on weekends and legal holidays (County Code chapter 15, Noise Control).",
            "That is the law's limit, not the neighborhood's. Agree working hours with the owner; a 7:00 saw on a "
            "quiet street costs more goodwill than it saves time.",
            "Noise complaints on weekdays go to County Code Enforcement, 703-228-3232; nights, weekends and "
            "holidays to the police non-emergency line, 703-558-2222.",
        ],
        "dig": [
            "Virginia 811 (VA811): call 811 or 1-800-552-7001, or va811.com, at least 3 full working days before "
            "digging. Working days leave out weekends and state and national holidays. It is free and it is the law.",
            "Do not dig until the positive response comes back for every utility on the ticket.",
            "A ticket is good for 15 working days. If the dig runs longer, ask for an update 3 working days before "
            "it runs out. Ask for a re-mark if the paint wears off; never re-mark it yourself.",
            "Hand dig within 24 inches either side of a marked line.",
            "The marks are public utilities only. Private lines (to a shed, a pool, a well, irrigation, a gas "
            "grill) are the owner's: ask what is buried, and hire a private locator if nobody knows.",
        ],
        "sources": [
            "arlingtonva.us > Building > Codes and Ordinances > Codes and Standards (USBC table, design criteria)",
            "arlingtonva.us > Building > Inspections > Building and Trade Inspections",
            "arlingtonva.us > Building > Enforcement > Code Enforcement; County Code chapter 15, Noise Control",
            "codes.iccsafe.org: 2021 Virginia Residential Code, chapter 3",
            "va811.com; State Corporation Commission, Virginia Underground Utility Damage Prevention Act",
        ],
    },
}
OTHER = "Another county (blank sheets to fill in)"

# ------------------------------------------------------------------ safety
SAFETY = [
    ("Falls", [
        ("Six feet", "Anyone working 6 ft or more above a lower level on a house job is protected by guardrails, "
                     "nets or a personal fall arrest system. Virginia enforces the same rule through VOSH.",
         "29 CFR 1926.501(b)(13)"),
        ("Floor and stair openings", "Stair openings, floor holes and open-sided floors get a guardrail or a "
                                     "secured, marked cover the day they are framed, not the day someone asks.",
         "1926.501(b)(4), 1926.502"),
        ("Stairs", "Temporary or permanent stairs with four or more risers, or rising more than 30 in, have a "
                   "handrail before they are used.", "1926.1052(c)"),
        ("Ladders", "Extension ladders reach 3 ft above the landing and are tied off or held; set at 4 up to 1 out. "
                    "Nobody stands on the top step of a stepladder. Damaged ladders are tagged and leave the site.",
         "1926.1053"),
        ("Scaffold", "Fall protection on any scaffold more than 10 ft high; planked full; built and checked by a "
                     "competent person.", "1926.451"),
    ]),
    ("Digging", [
        ("Before any digging", "Utility locate ticket is in hand and every utility has answered. See tab 3.", ""),
        ("Five feet", "A trench 5 ft deep or more is sloped, benched, shored or shielded before anyone gets in. "
                      "Less than 5 ft still gets looked at by a competent person every day.", "1926.652"),
        ("Getting out", "A ladder or ramp within 25 ft of every worker in a trench 4 ft deep or more.",
         "1926.651(c)(2)"),
        ("The edge", "Spoil and equipment stay at least 2 ft back from the edge.", "1926.651(j)(2)"),
        ("Next to the house", "Never dig below an existing footing without the engineer's say-so.", ""),
    ]),
    ("Power and tools", [
        ("Temporary power", "Every cord and tool on site is on GFCI protection. Cords with cut jackets or missing "
                            "ground pins are cut up, not taped.", "1926.404(b)(1)"),
        ("Guards", "Saw guards stay on. Nail guns are on sequential trip where the builder requires it; nobody "
                   "carries one with a finger on the trigger.", "1926.300, 1926.302"),
        ("Overhead lines", "Keep ladders, scaffold and lifts at least 10 ft from overhead power lines, including "
                           "the service drop to the house.", "1926.1408, 1926.451(f)(6)"),
        ("Lock it out", "Circuits being worked on are off at the panel, tagged, and tested dead.", "1926.417"),
    ]),
    ("Health", [
        ("Eyes, ears, head, feet", "Safety glasses for cutting, nailing, grinding and demolition; hearing "
                                   "protection around saws and compressors; hard hats when work is overhead; "
                                   "boots always.", "1926.100 to .102"),
        ("Silica dust", "Cutting concrete, block, tile, stone or fiber-cement: wet saw or a vacuum on the tool, "
                        "per the table in the rule. No dry cutting indoors.", "1926.1153, Table 1"),
        ("Lead paint", "House built before 1978 and paint being disturbed: lead-safe work practices, by a "
                       "certified firm with a certified renovator. Contain it, no dry sanding, clean and verify.",
         "EPA 40 CFR 745 (RRP)"),
        ("Asbestos", "Old flooring, pipe wrap, siding, duct tape or textured ceilings you are not sure of: stop, "
                     "do not break it, and have it tested before demolition.", ""),
        ("Chemicals", "Safety data sheets for what is on site are where everyone can get them.", "1926.59"),
        ("Heat and cold", "Water on site, shade and breaks in heat; watch the new man hardest in his first week.", ""),
    ]),
    ("The house and the people in it", [
        ("Keep them out", "The work area is closed off from the family, children and pets every day: dust wall, "
                          "locked door, or a temporary fence around any open excavation.", ""),
        ("End of day", "Nails picked up with a magnet, holes covered, ladders down, tools locked, power off to "
                       "what is not needed, the house secure and weathertight.", ""),
        ("Fire", "A charged extinguisher within reach on each level. No smoking in the house. Oily rags go in a "
                 "sealed metal can. Fire watch after any torch or hot work.", "1926.150 to .152"),
        ("First aid", "A stocked kit on site, and someone who knows where it is. The address is on the cover of "
                      "this binder for the 911 call.", "1926.50"),
    ]),
]
SAFETY_NOTE = ("These are the federal construction rules most often met on a house, each with the section to "
               "look it up. Virginia runs its own program (VOSH) and enforces the same construction rules. "
               "The builder's own safety program governs: if it is stricter, it wins.")

# ------------------------------------------------------- layout marks
MARKS = [
    ("Framing, on the plates", [
        ("X", "A stud goes on this side of the line."),
        ("K", "King stud (full height, beside an opening)."),
        ("T  or  J", "Trimmer or jack stud (carries the header)."),
        ("C", "Cripple (short stud above or below an opening)."),
        ("P", "Post or built-up column: a point load. Mark how many plies."),
        ("BLK 34", "Blocking, with its height to center in inches."),
    ]),
    ("Electrical, on the floor below where it goes", [
        ("can", "Recessed light. Write the size beside it: 4 or 6."),
        ("light", "Surface or pendant light. F beside it for a fan-rated box."),
        ("recep", "Receptacle. G for GFCI, 240 for a 240-volt outlet, D for a dedicated circuit."),
        ("S   S3   S4", "Switch; 3-way; 4-way. Draw a line to what it controls."),
        ("TV   DATA", "Low-voltage outlet, with its height if not standard."),
        ("SD   CO", "Smoke alarm; carbon monoxide alarm (ceiling)."),
        ("T'STAT", "Thermostat."),
    ]),
    ("Plumbing and mechanical, on the floor", [
        ("drain", "Center of a drain. Write WC, LAV, TUB, SH, KS or FD, and the distance off the FINISHED wall."),
        ("V 48", "Shower or tub valve, with height to center."),
        ("HB", "Hose bib (mark it on the plate, outside wall)."),
        ("SA 4x10", "Supply register, with its size. RA for a return."),
        ("DV   RH   BF", "Dryer vent, range hood, bath fan: where each leaves the house."),
    ]),
    ("Cabinets and finish, on the floor and the studs", [
        ("box", "Cabinet footprint: base 24 in deep, uppers 12 in. Mark the appliance openings and widths."),
        ("CL", "Centerline: of a sink, a range, a vanity, a light over an island."),
        ("FF", "Finished floor height, marked on a stud in each room with a level line."),
        ("swing", "Door swing, so a switch never ends up behind a door."),
    ]),
]
COLORS = [("Red", "Electrical"), ("Orange", "Low voltage: data, TV, alarm, speakers"), ("Blue", "Water supply"),
          ("Green", "Drains and vents"), ("Yellow", "Gas, ducts and vents"), ("Black", "Framing and blocking"),
          ("Pink or white", "Cabinets, finish and layout lines")]
HEIGHTS = [
    ("Receptacles, general", "16 in to center", ""), ("Switches", "48 in to center", ""),
    ("Kitchen counter receptacles", "44 in to center (above a 36 in counter and 4 in splash)", ""),
    ("Bath vanity receptacle", "42 in to center", ""), ("Laundry: washer box", "42 in to center", ""),
    ("Exterior receptacles", "18 in above finished grade or deck", ""),
    ("Thermostat", "60 in to center", ""), ("Wall-mount TV box", "60 in to center", ""),
    ("Vanity light box", "78 in to center", ""), ("Shower valve", "48 in to center", ""),
    ("Shower head", "80 in to center", ""), ("Tub spout", "4 in above the tub rim", ""),
    ("Toilet: center off finished wall", "12 in (check the toilet's rough-in sheet)", ""),
    ("Vanity drain", "18 to 20 in above finished floor", ""),
    ("Kitchen sink drain", "16 to 18 in above finished floor", ""),
    ("Blocking: towel bar / grab bar / upper cabinets", "48 / 33 to 36 / 54 and 84 in", ""),
]
HEIGHTS_NOTE = ("Typical trade practice, NOT code and not this builder's standard. Fill in the right-hand column "
                "with what this builder, this electrician and these drawings call for, then mark every room the "
                "same way. Accessible or aging-in-place work uses different heights.")

DOCS = [
    ("Permits and approvals", ["Building permit (the placard is posted, the permit is here)",
                               "Trade permits: electrical, mechanical, plumbing, gas",
                               "Approved, stamped drawings: the county's set",
                               "Plat or survey; wall check, if Zoning required one",
                               "Land disturbance or erosion control approval, if required",
                               "Homeowners' association or historic approval, if any"]),
    ("Structure and products", ["Engineer's letters and sealed details",
                                "Truss and engineered joist layout sheets",
                                "Soil or footing report, if one was done",
                                "Window and door order, with rough-opening sheet",
                                "Installation instructions: windows, house wrap and flashing, roofing, siding",
                                "Energy compliance sheet: insulation R-values, window ratings"]),
    ("The job", ["Scope of work summary (no prices)", "Schedule and current look-ahead",
                 "Selections signed by the owner", "Signed change orders", "Subcontractor list with phone numbers",
                 "Certificates of insurance for each sub"]),
    ("Records", ["Utility locate ticket number and the date it runs out",
                 "Inspection results and stickers", "Existing-conditions record, signed by the owner",
                 "Notices of concealed conditions", "Lead-safe paperwork, if the house is pre-1978",
                 "Safety data sheets; toolbox talk sign-in sheets", "Delivery tickets and concrete tickets",
                 "Daily reports"]),
]
BOARD = ["Building permit placard, facing the street, where the inspector can see it",
         "Site address in large numbers (it is what gets read to 911)",
         "Emergency numbers: 911, the superintendent, the office, the nearest emergency room",
         "Site rules and working hours", "Utility locate ticket number and expiry",
         "This week's look-ahead", "Approved drawings in a weatherproof tube or box",
         "Inspection record", "The job-safety notice your company is required to post (ask the office which)",
         "First aid kit and fire extinguisher: at the board, or a sign saying where"]


# ---------------------------------------------------------------- the PDF

class Binder(FPDF):
    def __init__(self, project, printed):
        super().__init__(orientation="P", unit="mm", format="Letter")
        self.project, self.printed, self.section, self.plain = C(project), printed, "", False
        self.set_margins(LEFT, TOP, RIGHT)
        self.set_auto_page_break(True, 17)

    def header(self):
        if self.plain:
            return
        self.set_font("helvetica", "", 7.5)
        self.set_text_color(*pdfkit.STEEL)
        self.set_xy(LEFT, 9)
        self.cell(WIDE / 2, 4, self.project)
        self.cell(WIDE / 2, 4, C(self.section), align="R")
        self.set_draw_color(*pdfkit.LINE)
        self.line(LEFT, 14.5, PAGE_W - RIGHT, 14.5)
        self.set_y(TOP)

    def footer(self):
        if self.plain:
            return
        self.set_y(-12)
        self.set_font("helvetica", "", 7)
        self.set_text_color(*pdfkit.STEEL)
        self.cell(WIDE / 2, 4, f"Printed {self.printed}")
        self.cell(WIDE / 2, 4, f"{self.page_no()}", align="R")

    # ---- pieces
    def room(self, need):
        if self.get_y() + need > PAGE_H - 17:
            self.add_page()

    def divider(self, n, title, blurb):
        self.plain = True
        self.add_page()
        self.set_fill_color(*pdfkit.NAVY)
        self.rect(0, 0, PAGE_W, 86, "F")
        self.set_text_color(255, 255, 255)
        self.set_xy(LEFT, 30)
        self.set_font("helvetica", "B", 54)
        self.cell(WIDE, 22, str(n), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_font("helvetica", "B", 24)
        self.multi_cell(WIDE, 11, C(title))
        self.set_xy(LEFT, 100)
        self.set_text_color(*pdfkit.INK)
        self.set_font("helvetica", "", 11.5)
        self.multi_cell(WIDE - 20, 6.2, C(blurb))
        self.plain = False
        self.section = f"{n}  {title}"

    def h1(self, text):
        self.room(22)
        self.ln(2)
        self.set_font("helvetica", "B", 14)
        self.set_text_color(*pdfkit.NAVY)
        self.multi_cell(WIDE, 7, C(text), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_draw_color(*pdfkit.SAFETY)
        self.set_line_width(0.6)
        self.line(LEFT, self.get_y() + 0.5, LEFT + 22, self.get_y() + 0.5)
        self.set_line_width(0.2)
        self.ln(3.5)

    def h2(self, text):
        self.room(16)
        self.ln(1.5)
        self.set_font("helvetica", "B", 10.5)
        self.set_text_color(*pdfkit.INK)
        self.multi_cell(WIDE, 5.5, C(text), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.ln(0.8)

    def para(self, text, size=9.5, color=None, gap=1.5):
        self.set_font("helvetica", "", size)
        self.set_text_color(*(color or pdfkit.INK))
        self.multi_cell(WIDE, size * 0.5, C(text), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.ln(gap)

    def note(self, text):
        self.para(text, size=8, color=pdfkit.STEEL, gap=2)

    def bullets(self, items, box=False, size=9.5):
        for t in items:
            self.set_font("helvetica", "", size)
            lines = self.multi_cell(WIDE - 7, size * 0.5, C(t), dry_run=True, output="LINES")
            self.room(len(lines) * size * 0.5 + 2)
            y = self.get_y()
            self.set_draw_color(*pdfkit.INK)
            if box:
                self.rect(LEFT + 0.6, y + 0.7, 3.2, 3.2)
            else:
                self.set_fill_color(*pdfkit.INK)
                self.ellipse(LEFT + 1.6, y + 1.8, 1.1, 1.1, "F")
            self.set_xy(LEFT + 7, y)
            self.set_text_color(*pdfkit.INK)
            self.multi_cell(WIDE - 7, size * 0.5, C(t), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            self.ln(1.3)

    def pairs(self, rows, label_w=52):
        """Label on the left, value (or a line to write on) on the right."""
        for label, value in rows:
            self.set_font("helvetica", "", 9.5)
            lines = self.multi_cell(WIDE - label_w, 4.8, C(value or " "), dry_run=True, output="LINES") if value else [""]
            h = max(7.5, len(lines) * 4.8 + 2.7)
            self.room(h)
            y = self.get_y()
            self.set_font("helvetica", "B", 8)
            self.set_text_color(*pdfkit.STEEL)
            self.set_xy(LEFT, y + 1.4)
            self.cell(label_w, 4.8, C(label).upper())
            self.set_font("helvetica", "", 9.5)
            self.set_text_color(*pdfkit.INK)
            self.set_xy(LEFT + label_w, y + 1.4)
            if value:
                self.multi_cell(WIDE - label_w, 4.8, C(value))
            self.set_draw_color(*pdfkit.LINE)
            self.line(LEFT + label_w if not value else LEFT, y + h, PAGE_W - RIGHT, y + h)
            self.set_y(y + h)
        self.ln(2)

    def table(self, heads, widths, rows, row_h=7.5, size=8.5, blank=0):
        """A ruled table. Text wraps in its cell. blank: that many empty rows to write in."""
        def head():
            self.set_font("helvetica", "B", 7.5)
            self.set_text_color(255, 255, 255)
            self.set_fill_color(*pdfkit.NAVY)
            self.set_x(LEFT)
            for w, h in zip(widths, heads):
                self.cell(w, 6, C(h).upper(), fill=True)
            self.ln(6)
        self.room(6 + row_h * 2)
        head()
        self.set_draw_color(*pdfkit.LINE)
        for r in list(rows) + [[""] * len(heads)] * blank:
            self.set_font("helvetica", "", size)
            n = max([len(self.multi_cell(w - 2, size * 0.5, C(str(v) or " "), dry_run=True, output="LINES"))
                     for w, v in zip(widths, r)] + [1])
            h = max(row_h, n * size * 0.5 + 2.4)
            if self.get_y() + h > PAGE_H - 17:
                self.add_page()
                head()
            y, x = self.get_y(), LEFT
            self.set_text_color(*pdfkit.INK)
            for w, v in zip(widths, r):
                self.rect(x, y, w, h)
                self.set_xy(x + 1, y + 1.2)
                self.set_font("helvetica", "", size)
                self.multi_cell(w - 2, size * 0.5, C(str(v)))
                x += w
            self.set_y(y + h)
        self.ln(3)

    def lines(self, n, gap=8.5):
        self.set_draw_color(*pdfkit.LINE)
        for _ in range(n):
            self.room(gap)
            self.set_y(self.get_y() + gap)
            self.line(LEFT, self.get_y(), PAGE_W - RIGHT, self.get_y())
        self.ln(3)


def _symbol(pdf, kind, x, y):
    """Draw one layout mark in a 16 mm box whose top-left is (x, y)."""
    pdf.set_draw_color(*pdfkit.INK)
    pdf.set_line_width(0.45)
    cx, cy = x + 8, y + 5
    if kind == "can":
        pdf.ellipse(cx - 4, cy - 4, 8, 8)
        pdf.line(cx - 1.6, cy, cx + 1.6, cy)
        pdf.line(cx, cy - 1.6, cx, cy + 1.6)
    elif kind == "light":
        pdf.ellipse(cx - 4, cy - 4, 8, 8)
        pdf.line(cx - 2.8, cy - 2.8, cx + 2.8, cy + 2.8)
        pdf.line(cx - 2.8, cy + 2.8, cx + 2.8, cy - 2.8)
    elif kind == "recep":
        pdf.ellipse(cx - 4, cy - 4, 8, 8)
        pdf.line(cx - 1.4, cy - 5.5, cx - 1.4, cy + 5.5)
        pdf.line(cx + 1.4, cy - 5.5, cx + 1.4, cy + 5.5)
    elif kind == "drain":
        pdf.ellipse(cx - 4, cy - 4, 8, 8)
        pdf.line(cx - 5.5, cy, cx + 5.5, cy)
        pdf.line(cx, cy - 5.5, cx, cy + 5.5)
    elif kind == "box":
        pdf.rect(cx - 6, cy - 3.5, 12, 7)
        pdf.line(cx - 6, cy - 3.5, cx + 6, cy + 3.5)
    elif kind == "swing":
        import math
        hx, hy, r = cx - 5, cy + 4, 8.0                 # hinge, and the door's width
        pdf.line(hx, hy, hx, hy - r)                    # the door, standing open
        pts = [(hx + r * math.sin(math.radians(a)), hy - r * math.cos(math.radians(a))) for a in range(0, 91, 10)]
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):    # the path its edge sweeps
            pdf.line(x1, y1, x2, y2)
    pdf.set_line_width(0.2)


def _legend(pdf):
    for title, rows in MARKS:
        pdf.h2(title)
        for mark, meaning in rows:
            pdf.set_font("helvetica", "", 9.5)
            n = len(pdf.multi_cell(WIDE - 40, 4.8, C(meaning), dry_run=True, output="LINES"))
            h = max(11.5, n * 4.8 + 3)
            pdf.room(h)
            y = pdf.get_y()
            if mark in ("can", "light", "recep", "drain", "box", "swing"):
                _symbol(pdf, mark, LEFT + 8, y + 0.6)
            else:
                pdf.set_font("helvetica", "B", 12)
                pdf.set_text_color(*pdfkit.INK)
                pdf.set_xy(LEFT, y + 2.2)
                pdf.cell(36, 6, C(mark), align="C")
            pdf.set_font("helvetica", "", 9.5)
            pdf.set_text_color(*pdfkit.INK)
            pdf.set_xy(LEFT + 40, y + 2.6)
            pdf.multi_cell(WIDE - 40, 4.8, C(meaning))
            pdf.set_draw_color(*pdfkit.LINE)
            pdf.line(LEFT, y + h, PAGE_W - RIGHT, y + h)
            pdf.set_y(y + h)
        pdf.ln(2)


def _ruler(pdf, x, y, inches=6):
    """A ruler to hold a tape against: if it doesn't measure true, the page was scaled when printed."""
    pdf.set_draw_color(*pdfkit.INK)
    pdf.set_line_width(0.3)
    pdf.line(x, y, x + inches * IN, y)
    for i in range(inches * 4 + 1):
        tall = 4.5 if i % 4 == 0 else (3 if i % 2 == 0 else 1.8)
        pdf.line(x + i * IN / 4, y, x + i * IN / 4, y - tall)
    pdf.set_font("helvetica", "", 7)
    pdf.set_text_color(*pdfkit.INK)
    for i in range(inches + 1):
        pdf.set_xy(x + i * IN - 3, y + 0.6)
        pdf.cell(6, 3, str(i), align="C")
    pdf.set_xy(x, y + 4.5)
    pdf.set_font("helvetica", "", 7.5)
    pdf.set_text_color(*pdfkit.STEEL)
    pdf.cell(WIDE, 3.6, C(f"Check with a tape: this ruler is {inches} inches. If it is not, print again at 100% "
                          f"('actual size'), not 'fit to page'."))
    pdf.set_line_width(0.2)


def _stencil_page(pdf, title, how, draw):
    pdf.add_page()
    pdf.set_auto_page_break(False)                      # a stencil is one page, drawn where it is put
    pdf.set_font("helvetica", "B", 12)
    pdf.set_text_color(*pdfkit.NAVY)
    pdf.set_xy(LEFT, TOP)
    pdf.cell(WIDE, 6, C(title), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font("helvetica", "", 8.5)
    pdf.set_text_color(*pdfkit.STEEL)
    pdf.multi_cell(WIDE, 4.2, C(how))
    draw(pdf)
    _ruler(pdf, LEFT, PAGE_H - 28)
    pdf.set_auto_page_break(True, 17)


def _cut(pdf, dashed=True):
    pdf.set_draw_color(*pdfkit.INK)
    pdf.set_line_width(0.5)
    if dashed:
        pdf.set_dash_pattern(dash=2.2, gap=1.4)


def _uncut(pdf):
    pdf.set_dash_pattern()
    pdf.set_line_width(0.2)


def _label(pdf, x, y, text, w=60):
    pdf.set_font("helvetica", "B", 9)
    pdf.set_text_color(*pdfkit.INK)
    pdf.set_xy(x, y)
    pdf.multi_cell(w, 4.2, C(text), align="C")


def _circle(pdf, cx, cy, d_in, label):
    r = d_in * IN / 2
    _cut(pdf)
    pdf.ellipse(cx - r, cy - r, 2 * r, 2 * r)
    _uncut(pdf)
    pdf.set_draw_color(*pdfkit.STEEL)
    pdf.line(cx - r - 3, cy, cx + r + 3, cy)
    pdf.line(cx, cy - r - 3, cx, cy + r + 3)
    _label(pdf, cx - 30, cy + r + 4.5, label)


def _box(pdf, x, y, w_in, h_in, label, cross=False):
    w, h = w_in * IN, h_in * IN
    _cut(pdf)
    pdf.rect(x, y, w, h)
    _uncut(pdf)
    pdf.set_draw_color(*pdfkit.STEEL)
    pdf.line(x + w / 2, y - 3, x + w / 2, y + h + 3)
    pdf.line(x - 3, y + h / 2, x + w + 3, y + h / 2)
    if cross:
        pdf.set_draw_color(*pdfkit.INK)
        pdf.line(x + 3, y + 3, x + w - 3, y + h - 3)
        pdf.line(x + 3, y + h - 3, x + w - 3, y + 3)
    _label(pdf, x + w / 2 - 35, y + h + 4, label, 70)


def _stencils(pdf):
    how = ("Print on card stock at 100% (actual size), cut on the dashed line, and trace it on the subfloor with "
           "the right color. The cross lines are the center. Sizes are nominal: the fixture's own cut sheet is "
           "the real opening.")
    cx = LEFT + WIDE / 2
    _stencil_page(pdf, "Stencil: 6 inch recessed light", how,
                  lambda p: _circle(p, cx, 120, 6, "6 in can\n(center it on the cross)"))
    _stencil_page(pdf, "Stencil: 4 inch recessed light, or a 4 inch round ceiling box", how,
                  lambda p: _circle(p, cx, 118, 4, "4 in can, or a 4 in round box\n(surface light or fan)"))
    def boxes(p):
        _box(p, LEFT + 6, 46, 2.25, 3.75, "Single-gang box\n2 1/4 x 3 3/4 in")
        _box(p, LEFT + 78, 46, 4.0, 3.75, "Two-gang box\n4 x 3 3/4 in")
        _box(p, LEFT + 30, 160, 4.0, 2.125, "4 in square box: half\n(trace twice, edge to edge)")
    _stencil_page(pdf, "Stencils: device boxes", how, boxes)

    def studs(p):
        _box(p, LEFT + 6, 40, 1.5, 3.5, "2x4 stud\n1 1/2 x 3 1/2 in", cross=True)
        _box(p, LEFT + 66, 40, 3.0, 3.5, "Double 2x4\n3 x 3 1/2 in", cross=True)
        _box(p, LEFT + 6, 144, 3.5, 3.5, "4x4 post\n3 1/2 x 3 1/2 in", cross=True)
        _box(p, LEFT + 106, 144, 2.25, 3.5, "Half of a triple 2x4\n(4 1/2 wide: trace twice)", cross=False)
    _stencil_page(pdf, "Stencils: stud and post footprints", how + " An X means a stud stands here.", studs)

    def drains(p):
        _circle(p, LEFT + 52, 100, 4, "Toilet flange, 4 in\n(center 12 in off the\nFINISHED wall, typ.)")
        _circle(p, LEFT + 136, 78, 2, "2 in drain\n(shower, floor drain)")
        _circle(p, LEFT + 136, 142, 1.5, "1 1/2 in drain\n(lav, tub)")
        _box(p, LEFT + 26, 178, 4.0, 2.0, "4 x 10 register: part\n(4 in wide; trace it 10 in long)")
    _stencil_page(pdf, "Stencils: drains and registers", how, drains)


def _phases(pdf, pid):
    try:
        state = playbook._state(pid)
    except Exception:
        state = {}
    for n, phase in enumerate(playbook.PHASES, 1):
        key, name, _, parts, costly = phase
        rec = state.get(key) or {}
        done = set(rec.get("done") or [])
        pdf.add_page()
        pdf.h1(f"{n}. {name}")
        rows = playbook.checks(phase, rec.get("extra") or [])
        for sec, label in playbook.SECTIONS:
            mine = [c for c in rows if c[1] == sec]
            if not mine:
                continue
            pdf.h2(label)
            for iid, _, text in mine:
                pdf.set_font("helvetica", "", 9)
                lines = pdf.multi_cell(WIDE - 7, 4.5, C(text), dry_run=True, output="LINES")
                pdf.room(len(lines) * 4.5 + 2)
                y = pdf.get_y()
                pdf.set_draw_color(*pdfkit.INK)
                pdf.rect(LEFT + 0.6, y + 0.6, 3.2, 3.2)
                if iid in done:
                    pdf.line(LEFT + 0.6, y + 0.6, LEFT + 3.8, y + 3.8)
                    pdf.line(LEFT + 0.6, y + 3.8, LEFT + 3.8, y + 0.6)
                pdf.set_xy(LEFT + 7, y)
                pdf.set_text_color(*pdfkit.INK)
                pdf.multi_cell(WIDE - 7, 4.5, C(text), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
                pdf.ln(1.1)
        pdf.h2("Costly if missed")
        pdf.bullets(costly, size=9)
        if str(rec.get("notes", "")).strip():
            pdf.h2("My notes")
            pdf.para(rec["notes"], size=9)
    pdf.note("General good practice for wood-framed houses. Not the building code and not this job's drawings: "
             "the approved drawings, the engineer, the manufacturer and the inspector govern.")


def build(proj, info, contacts=(), sections=None, pid=None):
    """The whole binder as PDF bytes.

    info      the binder's own details for this job (address, permit, hospital, ...)
    contacts  [{"name","company","trade","phone"}] from the Directory
    sections  which tabs to print (keys of TABS); None for all
    """
    want = [k for k, _ in TABS if sections is None or k in sections]
    today = date.today()
    printed = f"{today:%B} {today.day}, {today.year}"
    company = info.get("company") or ""
    name = proj.get("name") or "Project"
    place = info.get("jurisdiction") or OTHER
    J = JURISDICTIONS.get(place)
    pdf = Binder(name, printed)
    g = lambda k: str(info.get(k) or "").strip()

    # ---- cover
    pdf.plain = True
    pdf.add_page()
    pdf.set_fill_color(*pdfkit.NAVY)
    pdf.rect(0, 0, PAGE_W, PAGE_H, "F")
    pdf.set_fill_color(*pdfkit.SAFETY)
    pdf.rect(LEFT, 62, 30, 2.2, "F")
    pdf.set_text_color(255, 255, 255)
    pdf.set_xy(LEFT, 40)
    pdf.set_font("helvetica", "B", 13)
    pdf.cell(WIDE, 8, "JOB BINDER")
    pdf.set_xy(LEFT, 72)
    pdf.set_font("helvetica", "B", 32)
    pdf.multi_cell(WIDE, 14, C(name))
    pdf.set_font("helvetica", "", 14)
    pdf.set_x(LEFT)
    pdf.multi_cell(WIDE, 7.5, C("\n".join(x for x in (g("address"), place if J else "") if x)))
    pdf.set_xy(LEFT, 200)
    pdf.set_font("helvetica", "", 11)
    rows = [("Permit", g("permit")), ("Superintendent", " ".join(x for x in (g("super"), g("super_phone")) if x)),
            ("Builder", company), ("Printed", printed)]
    pdf.multi_cell(WIDE, 6.5, C("\n".join(f"{a}:  {b}" for a, b in rows if b)))
    pdf.set_xy(LEFT, 250)
    pdf.set_font("helvetica", "B", 11)
    pdf.multi_cell(WIDE, 6, C("In an emergency call 911 and read them this address:\n" + (g("address") or
                              "________________________________________________")))

    # ---- contents
    pdf.add_page()
    pdf.plain = False
    pdf.section = "Contents"
    pdf.set_y(TOP + 4)
    pdf.h1("What is in this binder")
    blurbs = dict(_BLURBS)
    for n, (k, title) in enumerate([t for t in TABS if t[0] in want], 1):
        pdf.set_font("helvetica", "B", 12)
        pdf.set_text_color(*pdfkit.NAVY)
        pdf.cell(12, 7, str(n))
        pdf.cell(WIDE - 12, 7, C(title), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.set_x(LEFT + 12)
        pdf.set_font("helvetica", "", 9)
        pdf.set_text_color(*pdfkit.STEEL)
        pdf.multi_cell(WIDE - 12, 4.4, C(blurbs[k]), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(2.5)
    pdf.ln(2)
    pdf.note("Each tab starts with a dark page: put a tabbed divider in front of it. Put the forms and the "
             "documents in tab 7 in sheet protectors. Reprint a tab from Site Pilot whenever the job changes.")

    tab = 0
    for key, title in TABS:
        if key not in want:
            continue
        tab += 1
        pdf.divider(tab, title, blurbs[key])
        if key == "job":
            pdf.add_page()
            pdf.h1("The job")
            pdf.pairs([("Project", name), ("Site address", g("address")), ("Owner", proj.get("client") or ""),
                       ("Building permit no.", g("permit")), ("Trade permit nos.", g("trade_permits")),
                       ("Builder", company), ("Superintendent", " ".join(x for x in (g("super"), g("super_phone")) if x)),
                       ("Office", g("office")), ("Lockbox / gate / alarm", ""), ("Working hours agreed with owner", g("hours")),
                       ("Parking and deliveries", g("parking"))])
            pdf.h1("In an emergency")
            pdf.pairs([("Call", "911. Read them the site address above."),
                       ("Nearest emergency room", g("hospital")), ("Nearest urgent care", g("urgent")),
                       ("Gas leak", g("gas") or "Leave the house, then call 911 and the gas company:"),
                       ("Power line down", g("power") or "Stay 30 ft back; call 911 and the power company:"),
                       ("Water main / shutoff", g("water")), ("Poison control", "1-800-222-1222"),
                       ("Utility locate", "811")])
            pdf.note("After any injury: first aid, then the office, the same hour. Write down what happened on the "
                     "incident form in tab 2 while it is fresh.")
            pdf.add_page()
            pdf.h1("Who to call")
            rows = [[c.get("trade") or "", c.get("company") or "", c.get("name") or "", c.get("phone") or ""]
                    for c in sorted(contacts, key=lambda c: (str(c.get("trade") or "zz"), str(c.get("company") or "")))]
            pdf.table(["Trade or role", "Company", "Person", "Phone"], [40, 52, 46, WIDE - 138], rows,
                      blank=max(6, 22 - len(rows)))
        elif key == "safety":
            pdf.add_page()
            pdf.h1("Site safety: the short list")
            pdf.note(SAFETY_NOTE)
            for group, rules in SAFETY:
                pdf.h2(group)
                for head, text, ref in rules:
                    pdf.set_font("helvetica", "", 9)
                    n = len(pdf.multi_cell(WIDE - 34, 4.5, C(text + (f"  [{ref}]" if ref else "")), dry_run=True,
                                           output="LINES"))
                    pdf.room(n * 4.5 + 2.5)
                    y = pdf.get_y()
                    pdf.set_font("helvetica", "B", 8.5)
                    pdf.set_text_color(*pdfkit.NAVY)
                    pdf.set_xy(LEFT, y)
                    pdf.multi_cell(32, 4.5, C(head))
                    y2 = pdf.get_y()
                    pdf.set_font("helvetica", "", 9)
                    pdf.set_text_color(*pdfkit.INK)
                    pdf.set_xy(LEFT + 34, y)
                    pdf.multi_cell(WIDE - 34, 4.5, C(text + (f"  [{ref}]" if ref else "")))
                    pdf.set_y(max(pdf.get_y(), y2) + 1.6)
            pdf.add_page()
            pdf.h1("New on this site: sign before you start")
            pdf.para("I have been shown: the site address and where the first aid kit and extinguisher are; where "
                     "the family's part of the house begins; the working hours; where to park; and the rules in "
                     "this tab. I will not work 6 ft or more above a lower level without fall protection.")
            pdf.table(["Date", "Name (print)", "Company", "Signature"], [24, 52, 46, WIDE - 122], [], blank=18,
                      row_h=9.5)
            pdf.add_page()
            pdf.h1("Toolbox talk")
            pdf.pairs([("Date", ""), ("Topic", ""), ("Given by", "")], label_w=30)
            pdf.h2("What was covered")
            pdf.lines(5)
            pdf.table(["Name (print)", "Company", "Signature"], [58, 50, WIDE - 108], [], blank=13, row_h=9.5)
            pdf.note("Copy this page: one a week, on what the job is doing that week (the trench, the roof, the saw).")
            pdf.add_page()
            pdf.h1("Injury or near miss")
            pdf.pairs([("Date and time", ""), ("Who", ""), ("Their company", ""), ("Where on site", ""),
                       ("Witnesses", ""), ("Reported to (name, time)", "")], label_w=50)
            pdf.h2("What happened, in order")
            pdf.lines(7)
            pdf.h2("What was done about it; what stops it happening again")
            pdf.lines(5)
            pdf.pairs([("Filled in by, and date", "")], label_w=50)
        elif key == "county":
            pdf.add_page()
            if J:
                pdf.h1(place)
                pdf.note(f"Looked up on {J['checked']} from the county's and the state's own pages, listed at the "
                         f"end of this tab. Rules change: when it matters, check the county's page or call.")
                pdf.pairs(J["code"], label_w=40)
                pdf.h1("Design numbers for this county")
                pdf.table(["", ""], [70, WIDE - 70], [list(r) for r in J["design"]], row_h=6.5, size=9)
                pdf.note(J["design_note"])
                pdf.h1("Numbers to check with a tape")
                pdf.table(["What", "The number", "Section"], [42, WIDE - 66, 24], [list(r) for r in J["numbers"]],
                          size=8.8)
                pdf.note(J["numbers_note"])
                pdf.add_page()
                pdf.h1("Inspections")
                pdf.bullets(J["inspection_rules"], size=9.2)
                pdf.h2("The usual minimum on a house job")
                pdf.table(["Inspection", "Permit", "When"], [40, 46, WIDE - 86], [list(r) for r in J["inspections"]],
                          size=8.8, row_h=6.8)
                pdf.note("The county calls these the typical minimum. The permit lists the ones this job needs; "
                         "other approvals (zoning, land disturbance) can add their own.")
                pdf.add_page()
                pdf.h1("Working hours and noise")
                pdf.bullets(J["hours"], size=9.2)
                pdf.h1("Before you dig")
                pdf.bullets(J["dig"], size=9.2)
                pdf.pairs([("Locate ticket no.", ""), ("Called on", ""), ("Good until", ""),
                           ("Utilities that answered", "")], label_w=48)
                pdf.h2("Where this came from")
                pdf.bullets(J["sources"], size=8.2)
            else:
                pdf.h1("The county: fill this in at the permit counter")
                pdf.note("This job is not in a county the program has looked up. Fill these in from the permit "
                         "and the building department's page, once, and they are right for the whole job.")
                pdf.pairs([(x, "") for x in ("County or city", "Building department phone", "Code edition in force",
                                             "How inspections are scheduled", "Cut-off time for next-day inspection",
                                             "Frost line depth", "Ground snow load", "Wind speed",
                                             "Working hours allowed, weekdays", "Working hours allowed, weekends",
                                             "Utility locate: number and notice", "Stair riser maximum / tread minimum",
                                             "Guard height / handrail height", "Bedroom escape opening")], label_w=70)
            pdf.add_page()
            pdf.h1("What the inspector told me")
            pdf.note("The inspector's own preferences are worth as much as the code. Write them down the day you "
                     "hear them: what he wants to see, in what order, and what he failed last time.")
            pdf.table(["Date", "Inspector", "What he wants"], [24, 40, WIDE - 64], [], blank=16, row_h=11)
        elif key == "layout":
            pdf.add_page()
            pdf.h1("Marking the floor before rough-in")
            pdf.para("Before the trades start, walk every room with the drawings and mark on the subfloor and the "
                     "plates where everything goes. It takes a morning. It is how the owner sees their house for "
                     "the first time, how the electrician and plumber stop guessing, and how you find the vanity "
                     "light that lands on a stud while it is still a pencil mark.")
            pdf.h2("How")
            pdf.bullets([
                "Snap the finished wall lines and cabinet faces first; everything else is measured off them.",
                "Mark on the FLOOR directly below a ceiling item, and on the plate or stud for a wall item, with "
                "its height written beside it.",
                "One color per trade, the same on every job (below). Use lumber crayon or marking paint that will "
                "not bleed through the finished floor; keep paint off anything that stays exposed.",
                "Write sizes and heights, not just symbols: '6' beside a can, '48' beside a valve.",
                "Walk it with the owner and the electrician together before any wire is pulled. Changes now are free.",
                "Photograph every room's marks (Site Pilot, Photos). The floor gets covered; the pictures don't.",
            ], size=9.2)
            pdf.h2("One color per trade")
            pdf.table(["Color", "Used for"], [44, WIDE - 44], [list(c) for c in COLORS], row_h=6.3, size=9)
            pdf.note("These follow the colors already used for utility marks in the street, so nobody has to "
                     "learn a second set. If this builder has its own, use theirs and cross these out.")
            pdf.add_page()
            pdf.h1("The marks")
            _legend(pdf)
            pdf.add_page()
            pdf.h1("Heights for this job")
            pdf.note(HEIGHTS_NOTE)
            pdf.table(["Item", "Typical", "This job"], [62, 68, WIDE - 130], [list(h) for h in HEIGHTS], row_h=8.2,
                      size=8.8, blank=4)
            _stencils(pdf)
        elif key == "phases":
            _phases(pdf, pid or proj.get("id"))
        elif key == "inspect":
            pdf.add_page()
            pdf.h1("Inspection record")
            rows = [[r[0] + (f" ({r[1]})" if r[1] not in ("Building", "CO") else ""), "", "", "", ""]
                    for r in (J["inspections"] if J else [])]
            pdf.table(["Inspection", "Asked for", "Done", "Inspector", "Result, and what to fix"],
                      [50, 21, 21, 28, WIDE - 120], rows, row_h=11, size=8.5, blank=6 if J else 18)
            pdf.note("Staple the stickers and printed results behind this page. A failed inspection goes in Site "
                     "Pilot the same day, with what has to be fixed and who is fixing it.")
            pdf.add_page()
            pdf.h1("Before I call for an inspection")
            pdf.bullets(["The work is actually finished, and I have walked it myself with the drawings",
                         "Every trade rough-in is passed before I ask for framing",
                         "Approved plans, the permit and any engineer's letters are on site",
                         "There is safe access: ladder set, lights on, a path cleared",
                         "I am a contact on the permit, so the inspector's email reaches me",
                         "Someone who can answer questions will be here all day",
                         "Nothing that needs to be seen has been covered"], box=True)
        elif key == "docs":
            pdf.add_page()
            pdf.h1("What belongs in this binder and at the job board")
            pdf.note("Tick each as it goes in. 'Board' means a copy is posted or kept at the job board.")
            for group, items in DOCS:
                pdf.h2(group)
                pdf.table(["Document", "In binder", "Board", "Date", "Notes"], [84, 17, 14, 20, WIDE - 135],
                          [[i, "", "", "", ""] for i in items], row_h=7, size=8.6)
            pdf.add_page()
            pdf.h1("The job board")
            pdf.para("Set it up the day you break ground, under cover, where it is the first thing anyone "
                     "arriving sees. A sheet of plywood on two posts with a small roof is enough.")
            pdf.bullets(BOARD, box=True)
            pdf.h2("Where the originals live")
            pdf.pairs([("Approved drawings", ""), ("Permit and inspection record", ""), ("Keys and lockbox code", ""),
                       ("This binder, overnight", "")], label_w=60)
            pdf.add_page()
            pdf.h1("Document log")
            pdf.note("Anything issued after the permit set: revised sheets, sketches, engineer's letters. One line "
                     "each, so nobody builds from the old one.")
            pdf.table(["Date", "Document", "From", "Replaces", "Given to"], [22, 62, 30, 30, WIDE - 144], [],
                      blank=20, row_h=9.5)
    return bytes(pdf.output())


_BLURBS = [
    ("job", "The address, the permit, the people and their numbers, and what to do in the first five minutes of "
            "an emergency."),
    ("safety", "The short list of rules that matter on a house, and the three forms: new on site, toolbox talk, "
               "injury or near miss."),
    ("county", "The code in force, the county's design numbers, how inspections are scheduled and what they "
               "look at, the hours you may work, and the utility locate."),
    ("layout", "How to mark the floor before rough-in, what each mark means, the heights for this job, and "
               "cut-out stencils at true size."),
    ("phases", "The Playbook, printed: what to check before each phase starts, before it is covered, and what "
               "the inspector looks at."),
    ("inspect", "The record of every inspection, and the list to run through before calling for one."),
    ("docs", "A register of every document that belongs here or at the job board, how to set the board up, "
             "and a log of anything issued after the permit set."),
]

FIELDS = [("address", "Site address", "1420 N Example St, Arlington, VA 22201"),
          ("permit", "Building permit no.", ""), ("trade_permits", "Trade permit nos.", ""),
          ("super", "Superintendent", ""), ("super_phone", "Superintendent's phone", ""),
          ("office", "Office (name and phone)", ""), ("hours", "Working hours agreed with the owner", "7:30 to 4:30, no Sundays"),
          ("parking", "Parking and deliveries", "Street only; deliveries by the side gate"),
          ("hospital", "Nearest emergency room (name, address)", ""), ("urgent", "Nearest urgent care", ""),
          ("gas", "Gas company emergency line", ""), ("power", "Power company emergency line", ""),
          ("water", "Water shutoff: where, and the utility's number", "")]


# -------------------------------------------------------------------- page

def render(proj):
    pid = proj["id"]
    ui.title("Binder", "A printed job binder for the truck: who to call, safety, the county's rules, layout "
                       "marks and stencils, the phase checklists, and a register of the documents that belong "
                       "at the job board. Fill in the job's details once, then print the whole thing or one tab.")
    for level, text in st.session_state.pop("_binder_msgs", []):
        getattr(st, level, st.info)(text)
    info = dict(proj.get("binder") or {})
    places = list(JURISDICTIONS) + [OTHER]
    with st.form("binder_info"):
        st.markdown("**This job**")
        place = st.selectbox("County", places, index=places.index(info.get("jurisdiction"))
                             if info.get("jurisdiction") in places else 0,
                             help="Counties the program has looked up print with their own code, inspection "
                                  "and hours sheets. Any other prints blank sheets to fill in by hand.")
        vals = {}
        cols = st.columns(2)
        for n, (key, label, hint) in enumerate(FIELDS):
            vals[key] = cols[n % 2].text_input(label, value=info.get(key, ""), placeholder=hint)
        if st.form_submit_button("Save these details", type="primary"):
            new = {"jurisdiction": place, **{k: " ".join(v.split())[:200] for k, v in vals.items()}}
            proj["binder"] = new
            note = projects.save_note(projects.update_project(pid, binder=new))
            st.session_state.setdefault("_binder_msgs", []).append(
                ("warning", note) if note else ("success", "Saved. The binder below prints with these."))
            st.rerun()
    J = JURISDICTIONS.get(info.get("jurisdiction") or places[0])
    if J:
        st.caption(f"**{info.get('jurisdiction') or places[0]}**: code, inspections, working hours and utility "
                   f"locate were looked up on {J['checked']} from the county's and the state's own pages. They "
                   f"print with their sources. Rules change; the county's page is the authority.")
    missing = [label for key, label, _ in FIELDS[:1] + FIELDS[8:9] if not info.get(key)]
    if missing:
        st.warning("Not filled in yet: " + " and ".join(m.lower() for m in missing) + ". They print as blank "
                   "lines, and they are the two things somebody will need in a hurry.")

    st.markdown("**Print**")
    keys = [k for k, _ in TABS]
    pick = st.multiselect("Tabs to print", keys, default=keys, format_func=dict(TABS).get, key="binder_tabs")
    contacts = directory._contacts(pid)
    full = dict(info, jurisdiction=info.get("jurisdiction") or places[0], company=projects.company(proj) or "")
    c1, c2, _ = st.columns([1.7, 1.9, 3])
    try:
        c1.download_button("Download the binder (PDF)", build(proj, full, contacts, pick or keys, pid),
                           f"Job_binder_{proj.get('number') or proj.get('name', 'project')}.pdf".replace(" ", "_"),
                           "application/pdf", key="binder_pdf", type="primary", **compat.stretch())
    except Exception as e:
        c1.error(f"The binder could not be built: {e}")
    try:
        only = Binder(proj.get("name") or "Project", f"{date.today():%B} {date.today().day}, {date.today().year}")
        only.section = "Stencils"
        _stencils(only)
        c2.download_button("Stencil sheets only (for card stock)", bytes(only.output()), "Layout_stencils.pdf",
                           "application/pdf", key="binder_stencils", **compat.stretch())
    except Exception as e:
        c2.caption(f"The stencils could not be built: {e}")
    st.caption("Print single-sided on letter paper at 100% (actual size), three-hole punch, and put a tabbed "
               "divider in front of each dark page. The stencil sheets have a ruler on them: if it does not "
               "measure 6 inches, the printer scaled the page.")
