"""The schedule workbook from the app: the project's company on it, nothing of the old template in it, live dates."""
from drive import *
import re, subprocess, openpyxl, zipfile
def exc(pg, tag):
    if pg.locator('[data-testid="stException"]').count(): print(f"!! EXCEPTION at {tag}:", pg.locator('[data-testid="stException"]').first.inner_text()[:1500])
    if pg.get_by_text("hit a problem").count(): print(f"!! SECTION PROBLEM at {tag}:", pg.locator("code").first.inner_text()[-1500:])
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_context(viewport={"width":1536,"height":950}, color_scheme="dark", accept_downloads=True).new_page()
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    open_project(pg, name="Sched job", pdf=f"{S}/testset.pdf"); pg.get_by_role("button", name=re.compile("Index 6 sheets")).click(); settle(pg,5)
    pg.get_by_role("button", name="Settings").click(); time.sleep(.8); pop = pg.locator('[data-testid="stPopoverBody"]')
    print("no license, new project: 'Your company' starts as", repr(pop.get_by_role("textbox", name="Your company").input_value()))
    pop.get_by_role("textbox", name="Your company").fill("Harbor Builders"); pop.get_by_role("button", name="Save").click(); settle(pg, 3)
    sb = pg.locator('section[data-testid="stSidebar"]'); sb.get_by_text("Entire set").click(); settle(pg,1.5)
    sb.get_by_role("tab", name="Plan").click(); settle(pg,1); sb.get_by_role("button", name="Generate Timeline").click(); settle(pg,8); exc(pg,"timeline")
    if sb.get_by_role("button", name="Build schedule from this timeline").count(): sb.get_by_role("button", name="Build schedule from this timeline").click(); settle(pg,5); exc(pg,"build")
    print("gantt button:", sb.get_by_role("button", name="Download Gantt (.xlsx)").count(), "| gantt error:", sb.get_by_text(re.compile("Gantt build failed")).count())
    with pg.expect_download() as dl: sb.get_by_role("button", name="Download Gantt (.xlsx)").click()
    path = f"{S}/gantt_app.xlsx"; dl.value.save_as(path); print("file:", dl.value.suggested_filename)
    wb = openpyxl.load_workbook(path); ws = wb["Schedule"]; print("sheets:", wb.sheetnames, "|", ws["A1"].value, "|", ws["A2"].value)
    wv = openpyxl.load_workbook(path, data_only=True)["Schedule"]
    rows = [(wv.cell(r, 1).value, wv.cell(r, 2).value, wv.cell(r, 3).value, str(wv.cell(r, 4).value)[:10], str(wv.cell(r, 5).value)[:10], wv.cell(r, 6).value) for r in range(7, 7 + 40) if wv.cell(r, 2).value]
    print("tasks:", len(rows), "| first three:", rows[:3]); print("   a start formula:", ws.cell(8, 4).value, "| finish:", ws.cell(8, 5).value)
    blob = b"".join(zipfile.ZipFile(path).read(n) for n in zipfile.ZipFile(path).namelist()).lower()
    print("mentions of the old template or SCK anywhere in the file:", blob.count(b"vertex"), blob.count(b"sck"))
    subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", f"{S}/gantt_out", path], capture_output=True, timeout=120)
    subprocess.run(["pdftoppm", "-r", "110", "-png", "-f", "1", "-l", "1", f"{S}/gantt_out/gantt_app.pdf", f"{S}/gantt_out/app"])
    print("errors", errs[:3]); b.close()
