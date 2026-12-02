from drive import *
import re, subprocess, os
def exc(pg, tag):
    e = pg.locator('[data-testid="stException"]')
    if e.count(): print(f"!! EXCEPTION at {tag}:", e.first.inner_text()[:1800])
def alerts(pg, pat): return [x[:170].replace("\n"," ") for x in pg.locator('[data-testid="stAlertContainer"]').all_inner_texts() if re.search(pat, x)]
sel = lambda pg, name: pg.get_by_role("tab", name=name).first.get_attribute("aria-selected")
with sync_playwright() as p:
    b = p.chromium.launch(args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"])
    ctx = b.new_context(viewport={"width":1500,"height":950}, color_scheme="dark", permissions=["microphone"]); pg = ctx.new_page()
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    open_project(pg, name="Showcase", pdf=f"{S}/testset2.pdf")
    pg.get_by_role("button", name="Index 8 sheets").click(); settle(pg,5); exc(pg,"index")
    sb = pg.locator('section[data-testid="stSidebar"]'); fr = pg.frame_locator('iframe[title="sp_viewer.sp_plan_viewer"]')
    # ---------- settings: company on the letterhead
    pg.get_by_role("button", name="Settings").click(); time.sleep(.6)
    pg.get_by_role("textbox", name="Your company", exact=True).fill("Griffin Construction"); pg.get_by_role("button", name="Save").click(); settle(pg,3); exc(pg,"settings")
    print("settings:", alerts(pg, "settings"))
    # ---------- answers that point at the drawing
    sb.get_by_placeholder("Dimensions of the walk-in cooler?").fill("How wide is the dining room?")
    sb.get_by_role("button", name="Ask the drawings").click(); settle(pg,6); exc(pg,"ask")
    first = sb.locator('[data-testid="stExpander"]').first
    print("answer:", first.inner_text()[:90].replace("\n"," | "))
    print("evidence buttons:", [t for t in first.get_by_role("button").all_inner_texts() if "◎" in t], "| unconfirmed:", [t[:70] for t in first.locator('[data-testid="stCaptionContainer"]').all_inner_texts() if "⚠" in t])
    pg.get_by_role("tab", name="Punch List").click(); settle(pg,1.5)          # prove it switches tabs
    first.get_by_role("button", name=re.compile("◎")).first.click(); settle(pg,4); exc(pg,"evidence jump")
    print("evidence jump -> Plan Room selected:", sel(pg,"Plan Room"), "| zoom", fr.locator("#pct").inner_text())
    time.sleep(.4); pg.screenshot(path=f"{S}/e1_evidence.png")
    # ---------- RFI from a clash finding
    sb.get_by_text("Entire set").click(); settle(pg,2)
    sb.get_by_role("tab", name="Scan").click(); settle(pg,1)
    sb.get_by_role("button", name="Clash Audit").click(); settle(pg,7); exc(pg,"clash")
    sb.locator('[data-testid="stExpander"] summary').filter(has_text="Audit").click(); settle(pg,1)
    sb.get_by_role("button", name="Draft RFI").first.click(); settle(pg,5); exc(pg,"draft from clash")
    print("clash -> RFIs selected:", sel(pg,"RFIs"), "|", alerts(pg, "clash audit"))
    print("review caption:", [t[:110] for t in pg.locator('[data-testid="stCaptionContainer"]').all_inner_texts() if "priority" in t])
    print("letterhead default:", pg.get_by_role("textbox", name="Your company (on the letterhead)").input_value())
    pg.get_by_role("button", name=re.compile("Issue RFI")).click(); settle(pg,3)
    print("issue without a recipient:", alerts(pg, "who the RFI"))
    pg.get_by_role("textbox", name="To (name)").fill("Jane Doe, AIA"); pg.get_by_role("button", name=re.compile("Issue RFI")).click(); settle(pg,4); exc(pg,"issue")
    print("issued:", alerts(pg, "issued and logged"))
    with pg.expect_download() as dl: pg.get_by_role("button", name=re.compile("Download RFI #1")).click()
    dl.value.save_as(f"{S}/rfi_clash.pdf"); print("pdf head:", subprocess.run(["pdftotext", f"{S}/rfi_clash.pdf", "-"], capture_output=True).stdout.decode()[:70].replace("\n"," | "))
    print("finding now shows:", [t for t in sb.locator('[data-testid="stCaptionContainer"]').all_inner_texts() if "RFI #" in t], "| draft buttons left:", sb.get_by_role("button", name="Draft RFI").count())
    # ---------- talk the daily report
    pg.get_by_role("tab", name="Daily Report").click(); settle(pg,2)
    pg.get_by_text("Talk it instead of typing").click(); settle(pg,1.5)
    rec = pg.locator('[data-testid="stAudioInput"]'); print("recorder present:", rec.count())
    rec.get_by_role("button").first.click(); time.sleep(3); rec.get_by_role("button").first.click(); settle(pg,3)
    go = pg.get_by_role("button", name="File this recording into the report"); print("clip captured:", go.count())
    if go.count():
        go.click(); settle(pg,5); exc(pg,"voice")
        print("filed:", alerts(pg, "Recording filed|not filed"))
        print("work:", pg.get_by_label("Work performed").input_value(), "| delays:", pg.get_by_label("Delays and issues").input_value())
        print("heard:", [t[:60] for t in pg.locator("blockquote").all_inner_texts()])
        pg.get_by_role("button", name="Save report").click(); settle(pg,3); print("saved:", alerts(pg, "Daily report"))
    pg.screenshot(path=f"{S}/e2_daily.png")
    print("errors", errs[:5])
    if os.path.exists("/tmp/sp_timing.log"):
        open("/tmp/sp_timing.log","w").close(); sb.get_by_text("Current sheet").click(); settle(pg,3)
        rows = [l.split() for l in open("/tmp/sp_timing.log").read().strip().split("\n") if l.strip()]
        print("one click costs:", {n: int(ms) for n, ms in rows if int(ms) >= 5 or n == "TOTAL"})
    b.close()
