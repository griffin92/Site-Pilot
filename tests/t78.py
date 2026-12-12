"""The job binder: a printed book for one house job, with the county's own sheets and true-size stencils. SP_CLASSIC=0."""
from tidy import *
from datetime import date
bad = 0
def ok(cond, text):
    global bad; bad += 0 if cond else 1; print(("ok  " if cond else "!!  ") + text)
quiet()
import sp_binder as bd, sp_playbook as pb, subprocess, re
pb._state = lambda pid: {"precon": {"done": [pb.item_id(pb.PHASES[0][3]["before"][0])], "extra": [{"id": "x1", "sec": "cover", "text": "Call Mrs. Hartley before 8am deliveries"}], "notes": "Inspector wants silt fence first."}}
A = "Arlington County, VA"
info = {"jurisdiction": A, "address": "1420 N Example St, Arlington, VA 22201", "permit": "RADD26-01234", "super": "Taylor Griffin",
        "super_phone": "410-555-0100", "company": "Example Builders", "hospital": "Virginia Hospital Center"}
contacts = [{"trade": "Electrical", "company": "Bay Electric", "name": "Sam Reyes", "phone": "703-555-0142"}]
data = bd.build({"id": "p", "name": "Hartley Addition", "client": "The Hartleys"}, info, contacts, None, "p")
txt = " ".join(pdf_text(data, "/tmp/t78.pdf").split())            # cells wrap: compare with the line breaks out
pages = int(re.search(r"Pages:\s+(\d+)", subprocess.run(["pdfinfo", "/tmp/t78.pdf"], capture_output=True, text=True).stdout).group(1))
size = re.search(r"Page size:\s+(\d+) x (\d+)", subprocess.run(["pdfinfo", "/tmp/t78.pdf"], capture_output=True, text=True).stdout).groups()
ok(size == ("612", "792") and 45 <= pages <= 60, f"the binder is letter size, {pages} pages")
ok(all(t in txt for _, t in bd.TABS) and txt.count("JOB BINDER") == 1, "all seven tabs are in it, behind a cover")
ok("1420 N Example St" in txt and "RADD26-01234" in txt and "Virginia Hospital Center" in txt and "Bay Electric" in txt and "703-555-0142" in txt and "Example Builders" in txt,
   "the job's own address, permit, hospital and contacts print")
ok(txt.count("read them this address") >= 1 or "Read them the site address" in txt, "the address is on the cover for the 911 call")
J = bd.JURISDICTIONS[A]
ok("2021 Virginia Residential Code" in txt and "January 18, 2024" in txt and "24 in" in txt and "115 mph" in txt and "25 psf" in txt, "the county tab has the code in force and the county's design numbers")
ok("8 1/4 in maximum" in txt and "9 in minimum" in txt and "5.7 sq ft" in txt and "34 to 38 in" in txt, "and Virginia's own stair and egress numbers, not the model code's")
ok(all(r[0] in txt for r in J["inspections"]) and "If any rough-in fails, framing fails" in txt and "Wall bracing" in txt, "the county's inspection list prints, with its rules")
ok("7 a.m. to 9 p.m. Monday to Friday" in txt and "10 a.m. to 9 p.m." in txt and "3 full working days" in txt and "15 working days" in txt, "working hours and the utility-locate notice print")
ok(f"Looked up on {J['checked']}" in txt and "Where this came from" in txt and "arlingtonva.us" in txt, "with the date they were looked up and where from")
ok("1926.501(b)(13)" in txt and "6 ft or more" in txt and "Toolbox talk" in txt and "Injury or near miss" in txt and "New on this site" in txt, "the safety tab has the rules with their sections, and the three forms")
ok("Marking the floor before rough-in" in txt and "One color per trade" in txt and "Heights for this job" in txt and "NOT code" in txt, "the layout tab explains the marks, the colors and the heights")
ok(txt.count("Check with a tape: this ruler is 6 inches") == 5 and "6 in can" in txt and "Single-gang box" in txt and "2x4 stud" in txt and "Toilet flange" in txt, "five stencil sheets, each with a ruler to prove the print is true size")
ok(all(p[1] in txt for p in pb.PHASES) and "Call Mrs. Hartley before 8am deliveries" in txt and "Inspector wants silt fence first." in txt, "all sixteen phases print, with this job's own checks and notes")
ok("Inspection record" in txt and "Before I call for an inspection" in txt and "The job board" in txt and "Document log" in txt and "Certificates of insurance" in txt, "the inspection record, the document register and the job board are there")
# the stencils are true size: measure the cut lines in the PDF itself
raw = subprocess.run(["pdftotext", "-bbox-layout", "/tmp/t78.pdf", "-"], capture_output=True, text=True).stdout
one = bd.Binder("x", "today"); bd._stencils(one); open("/tmp/t78s.pdf", "wb").write(bytes(one.output()))
import zlib
body = open("/tmp/t78s.pdf", "rb").read()
streams = [zlib.decompress(m) for m in re.findall(rb"stream\r?\n(.*?)\r?\nendstream", body, re.S) if m[:2] in (b"x\x9c", b"x\x01", b"x\xda")]
rects = [tuple(float(x) for x in m) for st_ in streams for m in re.findall(rb"([\d.]+) ([\d.]+) ([\d.]+) (-?[\d.]+) re", st_)]
sizes = {(round(abs(w) / 72, 2), round(abs(h) / 72, 2)) for _, _, w, h in rects}
ok({(2.25, 3.75), (4.0, 3.75), (1.5, 3.5), (3.0, 3.5), (3.5, 3.5)} <= sizes, f"the box and stud stencils measure true in the file itself ({sorted(sizes)[:8]})")
other = " ".join(pdf_text(bd.build({"id": "p", "name": "Elsewhere"}, {"jurisdiction": bd.OTHER}, [], ["county", "inspect"], "p")).split())
ok("fill this in at the permit counter" in other and "Arlington" not in other and "FROST LINE DEPTH" in other and "Inspection record" in other and "JOB BINDER" in other,
   "a county the program hasn't looked up prints blank sheets to fill in, and claims nothing")
ok("Layout marks" not in other.split("What is in this binder")[1][:600], "printing two tabs prints only those two")

with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1500, "height": 1050})
    open_project(pg, name="Hartley Addition"); settle(pg, 4)
    pid = rows("projects")[0]["id"]
    put("projects", {pid: dict(rows("projects")[0], job_type="residential")}); reload_saved(pg)
    bp = page_(pg, "Field", "Binder")
    ok(broken(pg) == 0 and bp.get_by_text("Not filled in yet", exact=False).count() == 1, "a house job has the Binder page, and it says what is still blank")
    bp.get_by_role("textbox", name="Site address").fill("1420 N Example St, Arlington, VA 22201")
    bp.get_by_role("textbox", name="Nearest emergency room (name, address)").fill("Virginia Hospital Center")
    bp.get_by_role("button", name="Save these details").click(); settle(pg, 4)
    saved = rows("projects")[0].get("binder") or {}
    ok(saved.get("address", "").startswith("1420 N Example") and saved.get("jurisdiction") == A, "the job's details save with the project")
    bp = panel(pg).locator('[role="tabpanel"]:visible').first
    ok(bp.get_by_text("Not filled in yet", exact=False).count() == 0 and bp.get_by_text("were looked up on", exact=False).count() == 1, "the page says when the county's rules were looked up")
    with pg.expect_download() as dl: bp.get_by_role("button", name="Download the binder (PDF)").click()
    dl.value.save_as("/tmp/t78ui.pdf")
    t2 = subprocess.run(["pdftotext", "-layout", "/tmp/t78ui.pdf", "-"], capture_output=True, text=True).stdout
    ok("1420 N Example St" in t2 and "Virginia Hospital Center" in t2 and "Arlington County, VA" in t2 and "Hartley Addition" in t2, "the binder downloads with them in it")
    with pg.expect_download() as dl: bp.get_by_role("button", name="Stencil sheets only (for card stock)").click()
    dl.value.save_as("/tmp/t78st.pdf")
    n = int(re.search(r"Pages:\s+(\d+)", subprocess.run(["pdfinfo", "/tmp/t78st.pdf"], capture_output=True, text=True).stdout).group(1))
    ok(n == 5, f"the stencils download by themselves, five sheets ({n})")
    ok(broken(pg) == 0, "nothing faulted")
    b.close()
print("ALL OK" if not bad else f"FAILED {bad}", bad)
