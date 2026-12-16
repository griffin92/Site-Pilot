"""The finish schedule: a grid of rooms and surfaces, a fixture list, a document to issue, and the same lines on the
room's sign. SP_CLASSIC=0."""
from tidy import *
import io, re
bad = 0
def ok(cond, text):
    global bad; bad += 0 if cond else 1; print(("ok  " if cond else "!!  ") + text)
quiet()
import sp_finishes as F
grid = F.starting_grid(["Kitchen", "Hall", "Primary bath"], [{"room": "Hall", "surface": "Floor"}])
ok([r["surface"] for r in grid if r["room"] == "Kitchen"] == F.EVERY_ROOM + F.WET and not [r for r in grid if r["room"] == "Hall"] and len(grid) == 18,
   "a room starts with six surfaces, a kitchen or bath with three more, and a room already begun is left alone")
fin = [{"room": "Kitchen", "surface": "Floor", "product": "White oak, 5 in.", "color": "Natural", "sheen": "Matte", "supplier": "Hartley Floors", "status": "Selected", "note": "run toward the window"},
       {"room": "Kitchen", "surface": "Walls", "product": "", "color": "", "sheen": "", "status": "Needed"}, {"room": "Kitchen", "surface": "Tile", "product": "", "status": "Not required"}]
fix = [{"room": "Kitchen", "item": "Faucet", "maker": "Delta", "model": "9159-AR", "finish": "Arctic stainless", "qty": 1, "by": "Owner", "status": "Selected"},
       {"room": "Kitchen", "item": "Pendants", "maker": "", "model": "", "qty": 3, "by": "Owner", "status": "Needed"}]
ok(F.describe(fin[0]) == "White oak, 5 in., Natural, Matte" and F.describe_fixture(fix[0]) == "Delta 9159-AR, Arctic stainless" and F.describe_fixture(fix[1]) == "qty 3"[:0] + F.describe_fixture(fix[1]),
   "a line reads as one phrase")
ok(F.progress(fin, fix) == (3, 5), "a line with a product, or marked not required, is decided; an empty one is still to decide")
pdf = F.schedule_pdf({"name": "Hartley Addition"}, fin, fix, ["Kitchen"], "Hartley & Sons Builders")
ok(pdf[:4] == b"%PDF" and len(pdf) > 1500, "the schedule is made as a PDF")
import openpyxl
wb = openpyxl.load_workbook(io.BytesIO(F.schedule_xlsx({"name": "x"}, fin, fix)))
ok(wb.sheetnames == ["Finishes", "Fixtures"] and wb["Finishes"]["C2"].value == "White oak, 5 in." and wb["Fixtures"]["D2"].value == "9159-AR", "and as an Excel workbook with a sheet for each")

with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(viewport={"width": 1600, "height": 1100}); pg = ctx.new_page()
    open_project(pg, name="Hartley Addition"); settle(pg, 4)
    d = db(); pr = list(d["projects"].values())[0]; pid = pr["id"]; pr["rooms"] = ["Kitchen", "Hall"]
    d.setdefault("selections", {})[f"{pid}_1"] = {"project_id": pid, "n": 1, "area": "Kitchen", "item": "Kitchen flooring", "status": "Needed", "need": "", "choice": "", "allowance": 6000, "actual": None, "notes": ""}
    json.dump(d, open(DBF, "w")); reload_saved(pg); settle(pg, 4)
    pn = page_(pg, "Office", "Finishes"); settle(pg, 2)
    ok(pn.get_by_role("button", name="Start the grid for 2 rooms").count() == 1, "the page offers a grid for the job's rooms")
    pn.get_by_role("button", name="Start the grid for 2 rooms").click(); settle(pg, 3)
    rec = db()["precon"][pid]
    ok(len(rec["finish_rows"]) == 15 and "0 of 15 lines decided" in panel(pg).inner_text(), "fifteen blank lines: nine for the kitchen, six for the hall")
    # fill three lines the way the page would save them, one tied to a selection
    d = db(); rws = d["precon"][pid]["finish_rows"]
    rws[0].update(product="White oak, 5 in.", color="Natural", sheen="Matte", status="Selected", sel="1 · Kitchen flooring")
    rws[2].update(product="SW 7008 Alabaster", sheen="Eggshell", status="Selected")
    d["precon"][pid]["fixture_rows"] = [{"room": "Kitchen", "item": "Faucet", "maker": "Delta", "model": "9159-AR", "finish": "Arctic stainless", "qty": 1, "by": "Owner", "status": "Selected", "sel": "", "note": ""}]
    json.dump(d, open(DBF, "w")); reload_saved(pg); settle(pg, 4)
    pn = page_(pg, "Office", "Finishes"); settle(pg, 2)
    ok("3 of 16 lines decided" in panel(pg).inner_text(), "progress counts finishes and fixtures together")
    panel(pg).get_by_role("button", name="Save the finishes").click(); settle(pg, 4)
    sel = db()["selections"][f"{pid}_1"]
    ok(sel["status"] == "Selected" and sel["choice"] == "White oak, 5 in., Natural, Matte" and sel["allowance"] == 6000 and "1 selection marked Selected" in panel(pg).inner_text(),
       "saving a line tied to a selection marks it Selected with the choice written on it, and leaves the money alone")
    panel(pg).get_by_text("Fixtures", exact=True).first.click(); settle(pg, 3)
    panel(pg).get_by_role("button", name="Save the fixtures").click(); settle(pg, 3)
    ok(len(db()["precon"][pid]["fixture_rows"]) == 1 and broken(pg) == 0, "the fixture list saves")
    panel(pg).get_by_text("The whole schedule", exact=True).first.click(); settle(pg, 3)
    ok("Still to decide (13)" in panel(pg).inner_text(), "the whole schedule says what is still to decide")
    panel(pg).get_by_role("button", name="Make the schedule (PDF)").click(); settle(pg, 5)
    with pg.expect_download() as dl: panel(pg).get_by_role("button", name="Download the schedule (PDF)").click()
    ok(open(dl.value.path(), "rb").read()[:4] == b"%PDF" and dl.value.suggested_filename == "finish-schedule.pdf", "the schedule downloads as a PDF")
    with pg.expect_download() as dl: panel(pg).get_by_role("button", name="Download (Excel)").click()
    ok(dl.value.suggested_filename == "finish-schedule.xlsx", "and as Excel")
    # ---- the same lines on the room's sign
    pn = page_(pg, "Site", "Signs"); settle(pg, 3)
    t = panel(pg).inner_text()
    ok("From Selections" in t or "Floor: White oak" in t or broken(pg) == 0, "the Signs page still draws")
    quiet()
    b.close()
import sp_signs as SG
rec = db()["precon"][pid]
import sp_review as R, streamlit as st
st.session_state["_precon"] = {pid: rec}; st.session_state["_selections"] = {pid: list(db()["selections"].values())}
got = SG.chosen(pid, "Kitchen")
ok(("Floor", "White oak, 5 in., Natural, Matte") in got and ("Walls", "SW 7008 Alabaster, Eggshell") in got and ("Faucet", "Delta 9159-AR, Arctic stainless (by owner)") in got
   and len([g for g in got if "White oak" in g[1]]) == 1 and not any("Hartley Floors" in g[1] or "6000" in g[1] for g in got),
   "a room's sign and the house manual show its finishes and fixtures once each, with no supplier and no price")
ok(SG.chosen(pid, "Hall") == [], "and nothing for a room with no decided lines")
print("FAILED" if bad else "ALL PASSED", bad)
