"""Makes the `titleblock_*` fixtures: made-up drawing sets whose title blocks
are laid out the ways real ones are, each with a .json of the names the sheet
reader (sp_sheetread) should give. Needs reportlab (pip install reportlab),
which the app itself does not use.

    python3 make_titleblocks.py          # writes into fixtures/

When a real set turns up a layout the reader gets wrong, add a set like it
here FIRST, see t62 fail on it, then change the reader.
"""
import json, random
from reportlab.pdfgen import canvas
IN = 72.0
def txt(c, x, y_top, s, size, font="Helvetica-Bold"):
    """x, y_top in inches from the page's top-left; size in inches of lettering height."""
    c.setFont(font, size * IN / 1.15)
    c.drawString(x * IN, c._pagesize[1] - (y_top + size) * IN, s)
def body(c, W, H, rnd, numbers, me, view_title=None, strip_w=0, strip_h=0):
    # notes with callouts, bubbles, room tags, a big view title near the title block
    for i in range(14):
        tgt = rnd.choice(numbers)
        txt(c, 1.0 + rnd.random() * (W - strip_w - 9), 1.0 + i * 0.35, f"{i+1}. SEE DETAIL {rnd.randint(1,9)}/{tgt} FOR FRAMING AT 16\" O.C. TYP.", 0.10, "Helvetica")
    for i in range(6):
        tgt = rnd.choice(numbers); bx = 2 + rnd.random() * (W - strip_w - 6); by = 7 + rnd.random() * (H - strip_h - 11)
        txt(c, bx, by, str(rnd.randint(1, 9)), 0.16); txt(c, bx - 0.15, by + 0.22, tgt, 0.11)
    for i in range(8):
        txt(c, 3 + i * 2.2, H - strip_h - 6.0, f"{100+i}", 0.12, "Helvetica")
    if view_title:
        vx = W - strip_w - 6.5; vy = H - strip_h - 1.6
        txt(c, vx, vy, "1", 0.3); txt(c, vx + 0.5, vy, view_title, 0.28); txt(c, vx + 0.5, vy + 0.35, "SCALE: 1/4\" = 1'-0\"", 0.10, "Helvetica")
def vertical(path, sheets, W=36, H=24, seed=1, sizes=None, side_text=True):
    rnd = random.Random(seed); numbers = [n for n, _ in sheets]; c = canvas.Canvas(path)
    for i, (num, title) in enumerate(sheets):
        w, h = (sizes[i] if sizes else (W, H)); c.setPageSize((w * IN, h * IN)); x0 = w - 3.6
        body(c, w, h, rnd, numbers, num, view_title=rnd.choice(["WALL SECTION", "ENLARGED PLAN", "STAIR DETAIL"]), strip_w=3.8)
        txt(c, x0, 1.0, "HARLOW + PRICE", 0.30); txt(c, x0, 1.4, "ARCHITECTS", 0.30)
        txt(c, x0, 1.9, "410 CANAL STREET, SUITE 200", 0.09, "Helvetica"); txt(c, x0, 2.05, "BALTIMORE, MD 21201", 0.09, "Helvetica")
        if num.startswith("S"): txt(c, x0, 3.0, "KESTREL STRUCTURAL", 0.24); txt(c, x0, 3.3, "ENGINEERS", 0.24)
        if num.startswith("M") or num.startswith("E"): txt(c, x0, 3.0, "NORTHBANK MEP GROUP", 0.24)
        txt(c, x0, h - 9.0, "PROJECT", 0.07, "Helvetica"); txt(c, x0, h - 8.85, "RIVERSIDE MEDICAL", 0.2); txt(c, x0, h - 8.6, "OFFICE BUILDING", 0.2)
        txt(c, x0, h - 7.6, "ISSUED FOR PERMIT", 0.22); txt(c, x0, h - 7.2, "PROJECT NO. P-2301", 0.09, "Helvetica")
        txt(c, x0, h - 6.6, "REVISIONS", 0.07, "Helvetica"); txt(c, x0, h - 6.45, "R1 ADDENDUM 1 03.02.26", 0.09, "Helvetica")
        txt(c, x0, h - 5.2, "DATE", 0.07, "Helvetica"); txt(c, x0, h - 5.05, "02.14.26", 0.12)
        txt(c, x0 + 1.8, h - 5.2, "SHEET SIZE", 0.07, "Helvetica"); txt(c, x0 + 1.8, h - 5.05, "A1", 0.12)
        txt(c, x0, h - 4.4, "SHEET TITLE", 0.07, "Helvetica")
        for k, line in enumerate(title.split("|")): txt(c, x0, h - 4.2 + k * 0.27, line, 0.2)
        txt(c, x0, h - 2.6, "SHEET NUMBER", 0.07, "Helvetica"); txt(c, x0, h - 2.4, num, 0.55)
        txt(c, x0, h - 1.0, f"SHEET {i+1} OF {len(sheets)}", 0.09, "Helvetica")
        if side_text:
            c.saveState(); c.translate((w - 0.3) * IN, 3 * IN); c.rotate(90); c.setFont("Helvetica", 7); c.drawString(0, 0, "COPYRIGHT 2026 HARLOW + PRICE ARCHITECTS ALL RIGHTS RESERVED"); c.restoreState()
        c.showPage()
    c.save()
def horizontal(path, sheets, W=42, H=30, seed=2):
    rnd = random.Random(seed); numbers = [n for n, _ in sheets]; c = canvas.Canvas(path, pagesize=(W * IN, H * IN))
    for i, (num, title) in enumerate(sheets):
        body(c, W, H, rnd, numbers, num, view_title=rnd.choice(["BUILDING SECTION", "ROOF PLAN"]), strip_h=2.6)
        y = H - 2.3
        txt(c, 1.0, y, "MERIDIAN DESIGN STUDIO", 0.3); txt(c, 1.0, y + 0.45, "1200 HARBOR WAY, ANNAPOLIS MD", 0.09, "Helvetica")
        txt(c, 14, y - 0.05, "PROJECT", 0.07, "Helvetica"); txt(c, 14, y + 0.1, "LAKESIDE ELEMENTARY ADDITION", 0.24)
        txt(c, 14, y + 0.6, "BID SET  11.20.26", 0.12)
        txt(c, W - 13, y - 0.05, "DRAWING TITLE", 0.07, "Helvetica")
        for k, line in enumerate(title.split("|")): txt(c, W - 13, y + 0.1 + k * 0.3, line, 0.22)
        txt(c, W - 4.2, y - 0.05, "DWG NO.", 0.07, "Helvetica"); txt(c, W - 4.2, y + 0.15, num, 0.6)
        txt(c, W - 4.2, y + 1.2, f"{i+1} OF {len(sheets)}", 0.09, "Helvetica")
        c.showPage()
    c.save()
A = [("G-001","COVER SHEET"),("G-002","GENERAL NOTES|AND ABBREVIATIONS"),("A-101","FIRST FLOOR PLAN"),("A-102","SECOND FLOOR PLAN"),("A-103","ROOF PLAN"),
     ("A-201","EXTERIOR ELEVATIONS"),("A-202","EXTERIOR ELEVATIONS"),("A-301","BUILDING SECTIONS"),("A-401","ENLARGED PLANS|AND INTERIOR ELEVATIONS"),("A-501","DETAILS"),
     ("A-502","DETAILS"),("A-503","DETAILS"),("A-504","DETAILS"),("A-601","DOOR AND WINDOW SCHEDULES"),("S-001","STRUCTURAL NOTES"),("S-101","FOUNDATION PLAN"),
     ("S-201","FRAMING PLAN"),("S-501","STRUCTURAL DETAILS"),("M-101","MECHANICAL PLAN"),("M-501","MECHANICAL DETAILS"),("E-101","POWER PLAN"),("E-201","LIGHTING PLAN"),
     ("P-101","PLUMBING PLAN"),("FP-101","FIRE PROTECTION PLAN")]
B = [("A0.0","TITLE SHEET"),("A1.1","SITE PLAN"),("A2.1","FLOOR PLAN - LEVEL 1"),("A2.2","FLOOR PLAN - LEVEL 2"),("A3.1","ELEVATIONS"),("A4.1","SECTIONS"),
     ("A5.1","WALL SECTIONS"),("A8.1","DETAILS"),("S1.1","FOUNDATION PLAN"),("S2.1","ROOF FRAMING PLAN"),("M1.1","HVAC PLAN"),("E1.1","ELECTRICAL PLAN")]


def mixed(path, sheets, blank_at=3):
    """A strip down the right edge, with one sheet that is a scan (lines, no lettering)."""
    rnd = random.Random(9); numbers = [n for n, _ in sheets]; c = canvas.Canvas(path); W, H = 36, 24
    for i, (num, title) in enumerate(sheets, 1):
        c.setPageSize((W * IN, H * IN))
        if i == blank_at:
            c.rect(72, 72, 900, 500); c.showPage(); continue
        x0 = W - 3.6
        body(c, W, H, rnd, numbers, num, view_title="WALL SECTION", strip_w=3.8)
        txt(c, x0, 1.0, "HARLOW + PRICE", 0.30); txt(c, x0, 1.4, "ARCHITECTS", 0.30)
        txt(c, x0, H - 8.85, "RIVERSIDE MEDICAL", 0.2); txt(c, x0, H - 8.6, "OFFICE BUILDING", 0.2)
        txt(c, x0, H - 4.4, "SHEET TITLE", 0.07, "Helvetica"); txt(c, x0, H - 4.2, title, 0.2)
        txt(c, x0, H - 2.6, "SHEET NUMBER", 0.07, "Helvetica"); txt(c, x0, H - 2.4, num, 0.55)
        c.showPage()
    c.save()


def three(path, arch, struct, mep):
    """Three borders in one set: the architect's, the structural engineer's, the MEP engineer's."""
    rnd = random.Random(11); allnums = [n for n, _ in arch + struct + mep]; c = canvas.Canvas(path); W, H = 36, 24
    for num, title in arch:                                       # strip down the right
        c.setPageSize((W * IN, H * IN)); x0 = W - 3.6
        body(c, W, H, rnd, allnums, num, view_title=rnd.choice(["WALL SECTION", "ENLARGED PLAN"]), strip_w=3.8)
        txt(c, x0, 1.0, "HARLOW + PRICE", 0.30); txt(c, x0, 1.4, "ARCHITECTS", 0.30)
        txt(c, x0, 1.9, "410 CANAL STREET, SUITE 200", 0.09, "Helvetica")
        txt(c, x0, H - 8.85, "RIVERSIDE MEDICAL", 0.2); txt(c, x0, H - 8.6, "OFFICE BUILDING", 0.2)
        txt(c, x0, H - 7.6, "ISSUED FOR PERMIT", 0.22); txt(c, x0, H - 5.2, "DATE", 0.07, "Helvetica"); txt(c, x0, H - 5.05, "02.14.26", 0.12)
        txt(c, x0, H - 4.4, "SHEET TITLE", 0.07, "Helvetica")
        for k, line in enumerate(title.split("|")): txt(c, x0, H - 4.2 + k * 0.27, line, 0.2)
        txt(c, x0, H - 2.6, "SHEET NUMBER", 0.07, "Helvetica"); txt(c, x0, H - 2.4, num, 0.55)
        c.showPage()
    for num, title in struct:                                     # strip along the bottom
        c.setPageSize((W * IN, H * IN)); y = H - 2.3
        body(c, W, H, rnd, allnums, num, view_title="TYPICAL FOOTING DETAIL", strip_h=2.6)
        txt(c, 1.0, y, "KESTREL STRUCTURAL ENGINEERS", 0.3); txt(c, 1.0, y + 0.45, "88 FOUNDRY ROW, BALTIMORE MD", 0.09, "Helvetica")
        txt(c, 13, y - 0.05, "PROJECT", 0.07, "Helvetica"); txt(c, 13, y + 0.1, "RIVERSIDE MEDICAL OFFICE BUILDING", 0.22)
        txt(c, W - 12, y - 0.05, "DRAWING TITLE", 0.07, "Helvetica"); txt(c, W - 12, y + 0.1, title, 0.22)
        txt(c, W - 4.0, y - 0.05, "DWG NO.", 0.07, "Helvetica"); txt(c, W - 4.0, y + 0.15, num, 0.6)
        c.showPage()
    for num, title in mep:                                        # a wider strip, the number higher up
        c.setPageSize((W * IN, H * IN)); x0 = W - 5.0
        body(c, W, H, rnd, allnums, num, view_title="RISER DIAGRAM", strip_w=5.2)
        txt(c, x0, 0.8, "NORTHBANK MEP GROUP", 0.26); txt(c, x0, 1.15, "CONSULTING ENGINEERS", 0.14)
        txt(c, x0, H - 6.0, "RIVERSIDE MEDICAL OFFICE BUILDING", 0.14)
        txt(c, x0, H - 5.0, "TITLE", 0.07, "Helvetica"); txt(c, x0, H - 4.8, title, 0.18)
        txt(c, x0, H - 3.9, "SHEET", 0.07, "Helvetica"); txt(c, x0 + 1.0, H - 3.8, num, 0.45)
        txt(c, x0, H - 1.0, "PERMIT SET 02.14.26", 0.1, "Helvetica")
        c.showPage()
    c.save()


if __name__ == "__main__":
    import os
    F = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
    def save(name, want): json.dump(want, open(f"{F}/{name}.json", "w"))
    vertical(f"{F}/titleblock_right.pdf", A); save("titleblock_right", A)
    horizontal(f"{F}/titleblock_bottom.pdf", B); save("titleblock_bottom", B)
    vertical(f"{F}/titleblock_sizes.pdf", B, seed=5, sizes=[(36, 24)] * 6 + [(42, 30)] * 3 + [(36, 24)] * 3); save("titleblock_sizes", B)
    vertical(f"{F}/titleblock_digits.pdf", [(str(i + 1), t) for i, (_, t) in enumerate(B)], seed=7)
    c = canvas.Canvas(f"{F}/titleblock_none.pdf", pagesize=(36 * IN, 24 * IN))
    for _ in range(5): c.rect(72, 72, 500, 300); c.showPage()
    c.save()
    M = [("A-101", "FIRST FLOOR PLAN"), ("A-201", "EXTERIOR ELEVATIONS"), ("A-301", "BUILDING SECTIONS"), ("A-501", "DETAILS"), ("S-201", "FRAMING PLAN")]
    mixed(f"{F}/titleblock_mixed.pdf", M); save("titleblock_mixed", [[n if i != 3 else "", t if i != 3 else ""] for i, (n, t) in enumerate(M, 1)])
    struct = [("S-001", "STRUCTURAL NOTES"), ("S-101", "FOUNDATION PLAN"), ("S-201", "FRAMING PLAN"), ("S-301", "ROOF FRAMING PLAN"), ("S-501", "STRUCTURAL DETAILS")]
    mep = [("M-101", "MECHANICAL PLAN"), ("M-501", "MECHANICAL DETAILS"), ("E-101", "POWER PLAN"), ("P-101", "PLUMBING PLAN")]
    three(f"{F}/titleblock_three.pdf", A[:14], struct, mep); save("titleblock_three", A[:14] + struct + mep)
    print("fixtures written to", F)
