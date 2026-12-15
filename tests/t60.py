"""Changes: the money log, the notice clock, T&M tickets, the two PDFs, and where they show up elsewhere."""
from drive import *
import re, json, subprocess, warnings, logging
from datetime import date, timedelta
warnings.filterwarnings("ignore"); logging.disable(logging.WARNING)
sys.path.insert(0, ROOT)
DBF = "/tmp/sp_fake_fb/db.json"
def exc(pg, tag):
    if pg.locator('[data-testid="stException"]').count(): print(f"!! EXCEPTION at {tag}:", pg.locator('[data-testid="stException"]').first.inner_text()[:1800])
    if pg.get_by_text("hit a problem").count(): print(f"!! SECTION PROBLEM at {tag}:", pg.locator("code").first.inner_text()[-1800:])
def nruns(): return sum(1 for l in open("/tmp/sp_timing.log") if l.startswith("TOTAL"))
ok = lambda name, cond, extra="": print(("ok  " if cond else "!!  ") + name, "" if cond else extra)
today = date.today()
import sp_changes as ch
D = date.fromisoformat
t = {"labor": [{"who": "Carpenter", "hrs": 6, "rate": 85}, {"who": "Laborer", "hrs": 2.5, "rate": 60}], "material": [{"what": "Patch", "qty": 4, "cost": 22.5}], "markup": 15}
ok("ticket arithmetic", ch.ticket_total(t) == {"labor": 660.0, "material": 90.0, "subtotal": 750.0, "markup": 112.5, "total": 862.5, "hours": 8.5}, ch.ticket_total(t))
c = {"status": "Potential", "found": "2026-12-01"}
ok("notice clock: counts down from the day it was found", ch.standing(c, D("2026-12-04"), 7) == ("Give written notice by Dec 8 (4 days)", "watch") and ch.standing(c, D("2026-12-07"), 7)[1] == "act" and "was due Dec 8, 2 days ago" in ch.standing(c, D("2026-12-10"), 7)[0])
ok("   notice given stops the clock; no clause, no clock", ch.standing(dict(c, noticed="2026-12-02"), D("2026-12-10"), 7) == ("Not priced yet, 9 days since it was found", "watch") and ch.standing(c, D("2026-12-02"), 0) == ("Not priced yet, 1 day since it was found", ""))
ok("   going ahead unsigned is always red", ch.standing(dict(c, proceed=True, status="Submitted", noticed="2026-12-02"), D("2026-12-03"), 7) == ("Work is going ahead and this isn't approved", "act"))
ok("money reads like money", [ch.money(v) for v in (0, 4200, 1234567.5, 690.0)] == ["$0", "$4,200", "$1,234,567.50", "$690"])

with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_context(viewport={"width":1536,"height":1100}, color_scheme="dark", accept_downloads=True).new_page()
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    open_project(pg, name="Money job", pdf=f"{S}/testset.pdf"); pg.get_by_role("button", name=re.compile("Index 6 sheets")).click(); settle(pg,5); exc(pg, "open")
    db = json.load(open(DBF)); pid = next(iter(db["projects"]))
    db.setdefault("rfis", {})[f"{pid}_3"] = {"project_id": pid, "number": 3, "subject": "Relocate floor sink at dish area", "question": "?", "status": "Answered", "date": "November 20, 2026", "due": "November 27, 2026", "priority": "Normal", "recipient": {"name": "Dana", "company": "Studio R"}, "created": "2026-11-20T08:00:00"}
    json.dump(db, open(DBF, "w"))
    pg.reload(); settle(pg, 4); pg.get_by_role("button", name="Open project").click(); settle(pg,2); pg.get_by_role("button", name="Load saved drawings").click(); settle(pg,6); exc(pg, "reopen")
    main = pg.locator('[data-testid="stMain"]'); tab = lambda name: (main.get_by_role("tab", name=name, exact=True).click(), settle(pg, 2))
    panel = lambda: main.locator('[data-testid="stTabPanel"]:visible')
    stats = lambda: [" ".join(x.split()) for x in panel().locator(".chg-stats > div").all_inner_texts()]
    tab("Changes"); exc(pg, "tab")
    terms = panel().locator('[data-testid="stExpander"]', has_text="Contract terms")
    ok("a new job is asked for the contract terms first", terms.locator("details").first.get_attribute("open") is not None and "fill these in first" in terms.inner_text())
    terms.locator("input[type=number]").first.fill("850000"); terms.locator("input[type=number]").nth(1).fill("7"); terms.get_by_role("button", name="Save").click(); settle(pg, 3); exc(pg, "terms")
    print("terms saved:", stats()[:3])
    add = panel().locator('[data-testid="stForm"]', has_text="Add a change")
    cb = add.locator('input[role="combobox"]').nth(1); cb.click(); time.sleep(.4); cb.fill("RFI 3"); time.sleep(.5); pg.get_by_role("option").first.click(); time.sleep(.4)
    add.get_by_role("button", name="Add").click(); settle(pg, 3); exc(pg, "add1")
    add = panel().locator('[data-testid="stForm"]', has_text="Add a change"); add.get_by_placeholder("Relocate floor sink at the dish area").fill("Owner-added banquette seating")
    cb = add.locator('input[role="combobox"]').first; cb.click(); time.sleep(.4); cb.fill("Owner"); time.sleep(.5); pg.get_by_role("option").first.click(); time.sleep(.4)
    add.get_by_role("button", name="Add").click(); settle(pg, 3); exc(pg, "add2")
    db = json.load(open(DBF)); c1, c2 = db["changes"][f"{pid}_1"], db["changes"][f"{pid}_2"]
    ok("a change started from an RFI takes its name and reference", c1["title"] == "Relocate floor sink at dish area" and c1["ref"] == "RFI 3" and c1["origin"] == "RFI answer" and c1["found"] == today.isoformat(), c1)
    ok("a typed change", c2["title"] == "Owner-added banquette seating" and c2["origin"] == "Owner request" and c2["status"] == "Potential", c2)
    X = {"Status": 606, "Price": 714, "Cost": 818, "Days": 900, "Going": 980}
    def cell(row, col, text=None, key=None, grid='[class*="st-key-chg_tbl_"]', xs=None, head=36):
        g = panel().locator(f'{grid} [data-testid="stDataFrame"]').first; g.scroll_into_view_if_needed(); time.sleep(.7); gb = g.bounding_box()
        x, y = gb["x"] + (xs or X)[col], gb["y"] + head + 35 * row + 17
        pg.mouse.move(x - 9, y - 4); time.sleep(.15); pg.mouse.move(x, y); time.sleep(.15); pg.mouse.click(x, y); time.sleep(.4)
        if key: pg.keyboard.press(key); time.sleep(.5); return
        pg.keyboard.press("Enter"); time.sleep(.5); pg.keyboard.type(text, delay=40); time.sleep(.3); pg.keyboard.press("Enter"); time.sleep(.6)
    row = lambda n: json.load(open(DBF))["changes"][f"{pid}_{n}"]
    cell(0, "Price", "4200"); settle(pg, 2.5); exc(pg, "price1")
    ok("a first price moves Potential to Priced", row(1)["price"] == 4200 and row(1)["status"] == "Priced", row(1))
    cell(0, "Status", "Submitted"); settle(pg, 2.5); exc(pg, "status1")
    ok("marking it Submitted stamps the day it was sent", row(1)["status"] == "Submitted" and row(1)["sent"] == today.isoformat(), row(1))
    cell(1, "Price", "12500"); settle(pg, 2.5); cell(1, "Cost", "9800"); settle(pg, 2.5); cell(1, "Days", "3"); settle(pg, 2.5); cell(1, "Going", key=" "); settle(pg, 2.5); exc(pg, "row2")
    ok("price, cost, days and 'going ahead' on the second", row(2)["price"] == 12500 and row(2)["cost"] == 9800 and row(2)["days"] == 3 and row(2)["proceed"] is True, row(2))
    print("roll-up:", stats())
    st_ = " | ".join(stats())
    ok("the four numbers are kept apart", "With the owner $4,200 1 waiting" in st_ and "Not yet sent $12,500 1 on your desk" in st_ and "Proceeding unsigned $12,500 1 change" in st_ and "Revised contract $850,000" in st_, st_)
    pg.screenshot(path=f"{S}/chg1.png")
    a0 = nruns(); time.sleep(4); print("idle re-runs on Changes:", nruns() - a0)
    # ---- a T&M ticket
    panel().locator(".st-key-chg_view").get_by_text("T&M tickets", exact=True).click(); settle(pg, 2.5); exc(pg, "tm")
    form = panel().locator('[data-testid="stForm"]').first
    form.get_by_placeholder(re.compile("Saw-cut")).fill("Saw-cut slab, relocate floor sink 4 ft east, patch back."); form.get_by_placeholder("Dish area, col. line C").fill("Dish area"); form.get_by_placeholder("Name and company").fill("Dana Reyes, Studio R")
    LX, MX = {"Who": 150, "Hours": 338, "Rate": 455}, {"What": 150, "Qty": 320, "Cost": 440}
    def tm_cell(which, row, col, text):
        g = panel().locator('[data-testid="stForm"]').first.locator('[data-testid="stDataFrame"]').nth(which); g.scroll_into_view_if_needed(); time.sleep(.5); gb = g.bounding_box()
        x, y = gb["x"] + (LX if which == 0 else MX)[col], gb["y"] + 36 + 35 * row + 17
        pg.mouse.move(x - 9, y - 4); time.sleep(.15); pg.mouse.move(x, y); time.sleep(.15); pg.mouse.click(x, y); time.sleep(.4)
        pg.keyboard.press("Enter"); time.sleep(.5); pg.keyboard.type(text, delay=40); time.sleep(.3); pg.keyboard.press("Enter"); time.sleep(.6)
    for r, (who, hrs, rate) in enumerate([("Carpenter", "6", "85"), ("Laborer", "2.5", "60")]):
        tm_cell(0, r, "Who", who); tm_cell(0, r, "Hours", hrs); tm_cell(0, r, "Rate", rate); tm_cell(0, r, "Who", who)
    tm_cell(1, 0, "What", "Concrete patch"); tm_cell(1, 0, "Qty", "4"); tm_cell(1, 0, "Cost", "22.5")
    form = panel().locator('[data-testid="stForm"]').first
    form.locator("input[type=number]").first.fill("15")
    cb = form.locator('input[role="combobox"]').last; cb.click(); time.sleep(.4); cb.fill("2"); time.sleep(.5); pg.get_by_role("option").first.click(); time.sleep(.4)
    pg.screenshot(path=f"{S}/tm1.png")
    form.get_by_role("button", name="Save ticket").click(); settle(pg, 5); exc(pg, "tm-save")
    print("ticket:", panel().locator('[data-testid="stAlert"]').first.inner_text()[:170])
    tk = json.load(open(DBF))["tm_tickets"][f"{pid}_1"]
    ok("the ticket is stored as typed and totals $862.50", ch.ticket_total(tk)["total"] == 862.5 and len(tk["labor"]) == 2 and tk["labor"][1] == {"who": "Laborer", "hrs": 2.5, "rate": 60.0} and tk["material"][0]["what"] == "Concrete patch" and tk["change"] == 2 and tk["directed_by"].startswith("Dana"), tk)
    ok("it stays open for the signature and the PDF", panel().get_by_role("button", name="Ticket to sign (PDF)").count() == 1)
    print("ticket stats:", stats())
    with pg.expect_download() as dl: panel().get_by_role("button", name="Ticket to sign (PDF)").click()
    path = f"{S}/t60_ticket.pdf"; dl.value.save_as(path); text = subprocess.run(["pdftotext", "-layout", path, "-"], capture_output=True).stdout.decode()
    ok("ticket PDF: the lines, the total, and what a signature means", all(w in text for w in ("T&M TICKET 1", "Carpenter", "Concrete patch", "$862.50", "Markup 15%", "not agreement on price")), text[:500])
    subprocess.run(["pdftoppm", "-r", "70", "-png", "-f", "1", "-l", "1", path, f"{S}/t60_ticket"])
    form = panel().locator('[data-testid="stForm"]').first; form.get_by_placeholder("Owner's rep who signed the ticket").fill("Dana Reyes"); time.sleep(.8); form.get_by_role("button", name="Save ticket").click(); settle(pg, 5)
    ok("recorded as signed", json.load(open(DBF))["tm_tickets"][f"{pid}_1"]["signed_by"] == "Dana Reyes" and "Not signed 0" in " | ".join(stats()), stats())
    # ---- back on the log: price the change from its ticket, and the request
    panel().locator(".st-key-chg_view").get_by_text("Change log", exact=True).click(); settle(pg, 2.5)
    ex = panel().locator('[data-testid="stExpander"]', has_text="Details and paperwork"); ex.locator("summary").click(); time.sleep(.9)
    cb = ex.locator('input[role="combobox"]').first; cb.click(); time.sleep(.4); cb.fill("banquette"); time.sleep(.5); pg.get_by_role("option").first.click(); settle(pg, 2.5)
    ex = panel().locator('[data-testid="stExpander"]', has_text="Details and paperwork")
    if ex.locator("details").first.get_attribute("open") is None: ex.locator("summary").click(); time.sleep(.9)
    print("details:", ex.get_by_text(re.compile("T&M tickets on this change")).first.inner_text()[:120])
    ex.get_by_placeholder(re.compile("What changed, why")).fill("Owner asked for a 12 ft banquette along the north wall, not on the drawings."); ex.get_by_role("button", name="Save the description").click(); settle(pg, 3)
    ex = panel().locator('[data-testid="stExpander"]', has_text="Details and paperwork")
    if ex.locator("details").first.get_attribute("open") is None: ex.locator("summary").click(); time.sleep(.9)
    cb = ex.locator('input[role="combobox"]').first; cb.click(); time.sleep(.4); cb.fill("banquette"); time.sleep(.5); pg.get_by_role("option").first.click(); settle(pg, 2.5)
    ex = panel().locator('[data-testid="stExpander"]', has_text="Details and paperwork")
    if ex.locator("details").first.get_attribute("open") is None: ex.locator("summary").click(); time.sleep(.9)
    with pg.expect_download() as dl: ex.get_by_role("button", name="Change order request (PDF)").click()
    path = f"{S}/t60_cor.pdf"; dl.value.save_as(path); text = subprocess.run(["pdftotext", "-layout", path, "-"], capture_output=True).stdout.decode()
    ok("request PDF: description, the ticket behind it, the price, the days, and the contract if approved",
       all(w in text for w in ("CHANGE ORDER REQUEST 2", "12 ft banquette", "Ticket 1", "$12,500", "3 days", "$850,000", "$862,500", "not a change order")), text[:700])
    subprocess.run(["pdftoppm", "-r", "70", "-png", "-f", "1", "-l", "1", path, f"{S}/t60_cor"])
    settle(pg, 2); ex = panel().locator('[data-testid="stExpander"]', has_text="Details and paperwork")
    if ex.locator("details").first.get_attribute("open") is None: ex.locator("summary").click(); time.sleep(.9)
    ex.get_by_role("button", name=re.compile(r"Use \$862.50 as the price")).click(); settle(pg, 3); exc(pg, "use")
    ok("the tickets' total can become the price", row(2)["price"] == 862.5, row(2))
    cell(0, "Status", "Approved"); settle(pg, 2.5)
    st_ = " | ".join(stats()); print("after approval:", stats())
    ok("approving moves the money into the contract and stamps the date", row(1)["status"] == "Approved" and row(1)["decided"] == today.isoformat() and "Approved changes $4,200 1 change" in st_ and "Revised contract $854,200" in st_ and "With the owner $0" in st_, st_)
    # ---- elsewhere
    tab("Today"); exc(pg, "today"); txt = panel().inner_text().replace("\n", " / ")
    print("Today:", txt[txt.index("Changes ·") - 2: txt.upper().index("OPEN CHANGES") + 12][:420] if "Changes ·" in txt else "!! no Changes box")
    ok("Today leads with the money that is going ahead unsigned", "of work is going ahead on changes nobody has approved" in txt and "Give written notice by" in txt, txt[:300])
    a0 = nruns(); time.sleep(4); print("idle re-runs on Today:", nruns() - a0)
    print("errors", errs[:3]); b.close()
