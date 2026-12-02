"""Directory: contacts, the drafter's picks and wording, the link it hands over, the draft file, the log."""
from drive import *
import re, json, os, email
from datetime import date, timedelta
from urllib.parse import unquote
DBF = "/tmp/sp_fake_fb/db.json"
def exc(pg, tag):
    if pg.locator('[data-testid="stException"]').count(): print(f"!! EXCEPTION at {tag}:", pg.locator('[data-testid="stException"]').first.inner_text()[:1800])
    if pg.get_by_text("hit a problem").count(): print(f"!! SECTION PROBLEM at {tag}:", pg.locator("code").first.inner_text()[-1800:])
def nruns(): return sum(1 for l in open("/tmp/sp_timing.log") if l.startswith("TOTAL"))
T = date.today(); D = lambda n: (T + timedelta(days=n)).isoformat()
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_context(viewport={"width":1536,"height":950}, color_scheme="dark").new_page()
    open_project(pg, name="Aiko", pdf=f"{S}/testset.pdf"); pg.get_by_role("button", name=re.compile("Index 6 sheets")).click(); settle(pg,5); pg.close()
    db = json.load(open(DBF)); pid = list(db["projects"])[0]
    def put(col, n, **f): db.setdefault(col, {})[f"{pid}_{n}"] = {"project_id": pid, "n": n, **f}
    put("punch", 1, description="Missing cover plate at prep sink", location="Kitchen", trade="Bay Electric", due=D(2), status="Open", priority="Normal")
    put("punch", 2, description="Conduit strap loose above back bar", location="Bar", trade="Electrician", due=D(-2), status="Open", priority="Normal")
    put("punch", 3, description="Caulk gap at mop sink", location="Kitchen", trade="Plumber", due=D(3), status="Open", priority="Normal")
    put("punch", 4, description="Touch up paint at host stand", location="Dining", trade="Painter", due=D(3), status="Closed", priority="Normal")
    put("inspections", 1, type="Electrical rough-in", area="Kitchen", authority="Building department", status="Scheduled", scheduled=D(1), window="AM", inspector="", result="")
    put("inspections", 2, type="Plumbing rough-in", area="Restrooms", authority="Building department", status="Scheduled", scheduled=D(9), window="", inspector="", result="")
    put("submittals", 1, item="Light fixtures", spec="26 51 00", vendor="Bay Electric", status="Approved", lead=8, need=D(30), sent="", back="", ordered="", eta="", delivered="", notes="")
    put("submittals", 2, item="Water heater", spec="22 33 00", vendor="", status="Approved", lead=2, need=D(60), sent="", back="", ordered=D(-5), eta=D(6), delivered="", notes="")
    put("closeout", 1, kind="Warranty", item="Electrical warranty letter", source="Bay Electric", status="Requested", due=D(-1), notes="")
    db.setdefault("rfis", {})[f"{pid}_rfi_3"] = {"project_id": pid, "number": 3, "subject": "Beam conflicts with hood duct at grid C-4", "question": "Confirm reroute.", "date": D(-12), "due": D(-4), "status": "Open", "created": D(-12), "recipient": {"name": "Jane Doe", "company": "Studio North", "email": "jane@studionorth.com", "from_name": "Taylor"}}
    json.dump(db, open(DBF, "w"))
    ctx = b.new_context(viewport={"width":1536,"height":950}, color_scheme="dark", accept_downloads=True); pg = ctx.new_page()
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(URL); settle(pg,3); pg.get_by_role("button", name="Open project").click(); settle(pg,2)
    pg.get_by_role("button", name="Load saved drawings").click(); settle(pg,6)
    pg.get_by_role("tab", name="Directory").first.click(); settle(pg, 2); exc(pg, "directory")
    def pick(cb, text):
        cb.click(); time.sleep(.2); cb.fill(text[:18]); time.sleep(.4); pg.get_by_role("option", name=text, exact=True).click(); time.sleep(.3)
    form = pg.locator('[data-testid="stForm"]', has=pg.get_by_placeholder("Bay Electric", exact=True))
    def add(co, name, trade, mail, phone=""):
        form.get_by_placeholder("Bay Electric", exact=True).fill(co); form.get_by_placeholder("Mike Torres", exact=True).fill(name)
        form.get_by_placeholder("mike@bayelectric.com", exact=True).fill(mail); form.get_by_placeholder("410-555-0142", exact=True).fill(phone)
        pick(form.locator('[data-testid="stSelectbox"] [role="combobox"]').first, trade)
        form.get_by_role("button", name="Add", exact=True).click(); settle(pg, 3); exc(pg, "add " + co)
    add("Bay Electric", "Mike Torres", "Electrical", "mike@bayelectric.com", "410-555-0142")
    add("Chesapeake Plumbing", "Dana Reyes", "Plumbing", "")
    add("Studio North", "Jane Doe", "Architect", "jane@studionorth.com")
    cons = sorted(json.load(open(DBF))["contacts"].values(), key=lambda c: c["n"]); print("contacts:", [(c["company"], c["trade"], c["email"]) for c in cons])
    panel = pg.locator('[data-testid="stTabPanel"]:visible')
    print("worth sending now:"); [print("   ", t.inner_text().replace("\n", " ")[:120]) for t in panel.locator('[data-testid="stMarkdownContainer"] p', has_text=re.compile("inspection|punch item|need action|past due|late")).all()[:8]]
    subject = lambda: panel.get_by_label("Subject").input_value()
    body = lambda: panel.get_by_label("Message").input_value()
    href = lambda: panel.locator('[data-testid="stLinkButton"] a').first.get_attribute("href")
    pg.screenshot(path=f"{S}/dir0.png", full_page=True)
    # ---- inspection reminder, from the suggestion
    panel.locator('[data-testid="stHorizontalBlock"]', has_text="Electrical rough-in inspection").get_by_role("button", name="Draft it").first.click(); settle(pg, 3); exc(pg, "draft inspection")
    print("\nINSPECTION ->", subject()); print(body())
    h = href(); print("link:", h[:60], "... | to ok:", h.startswith("mailto:mike@bayelectric.com?"), "| body carried:", "Electrical rough-in" in unquote(h))
    # ---- punch list: two of three are his
    def choose(label_re, text):
        pick(panel.locator(f'input[role="combobox"][aria-label="{label_re}"]').first, text); settle(pg, 3)
    choose("What", "Punch list"); exc(pg, "punch")
    print("\nPUNCH ->", subject(), "|", panel.get_by_text(re.compile("look like")).first.inner_text()[:70]); print(body())
    ms = panel.locator('[data-testid="stMultiSelect"]').first
    ms.get_by_role("button", name=re.compile("^Remove #2")).click(); settle(pg, 3)
    print("after dropping #2 ->", subject(), "| #2 gone from body:", "#2" not in body(), "| #1 kept:", "#1" in body())
    panel.get_by_label("Message").fill(body().replace("Let me know as each one is done", "Call me when this is done")); panel.get_by_label("Subject").click(); settle(pg, 2)
    panel.get_by_text("Make a PDF of these punch items to attach").click(); settle(pg, 5); exc(pg, "pdf")
    print("my edit survives another click:", "Call me when this is done" in body(), "| link has it:", "Call%20me%20when%20this%20is%20done" in href())
    with pg.expect_download() as dl: panel.get_by_role("button", name=re.compile(r"Draft file \(\.eml\) with the PDF")).click()
    path = f"{S}/draft.eml"; dl.value.save_as(path); m = email.message_from_bytes(open(path, "rb").read())
    parts = [(x.get_content_type(), x.get_filename()) for x in m.walk() if not x.is_multipart()]
    print("draft file:", dl.value.suggested_filename, "| To:", m["To"], "| unsent flag:", m["X-Unsent"], "| parts:", parts, "| pdf bytes:", len([x for x in m.walk() if x.get_content_type() == "application/pdf"][0].get_payload(decode=True)))
    settle(pg, 3); a0 = nruns(); time.sleep(5); print("idle re-runs on Directory:", nruns() - a0)
    panel.get_by_role("button", name="I sent it — log it").click(); settle(pg, 3); exc(pg, "log")
    print("logged:", [m_.inner_text()[:70] for m_ in panel.locator('[data-testid="stAlert"]').all()][:2], "| stored:", json.load(open(DBF))["contacts"][f"{pid}_1"]["log"][:1])
    print("after logging, still suggested for Bay Electric:", [t.inner_text().replace("\n", " ")[:60] for t in panel.locator('[data-testid="stMarkdownContainer"] p', has_text=re.compile("^Bay Electric")).all()])
    # ---- look-ahead for the plumber: no email on file
    choose("To", "Chesapeake Plumbing — Dana Reyes (Plumbing)"); choose("What", "Look-ahead"); exc(pg, "lookahead")
    print("\nLOOK-AHEAD ->", subject()); print(body()); print("no-address warning:", panel.get_by_text(re.compile("No email address on file")).count() > 0, "| link:", href()[:40])
    choose("What", "Everything open"); print("\nEVERYTHING OPEN ->", subject()); print(body())
    # ---- settings: Gmail, name
    choose("To", "Bay Electric — Mike Torres (Electrical)"); choose("What", "Submittals and deliveries")
    panel.get_by_text("How drafts open, and your sign-off", exact=True).click(); time.sleep(.6)
    sf = panel.locator('[data-testid="stForm"]', has_text="Open drafts in"); pick(sf.locator('[data-testid="stSelectbox"] [role="combobox"]').first, "Gmail in the browser")
    sf.get_by_label("Your name, as it signs emails").fill("Taylor Griffin"); sf.get_by_label("Always CC (optional)").fill("pm@sck.com"); sf.get_by_role("button", name="Save").click(); settle(pg, 3); exc(pg, "settings")
    print("\nSUBMITTALS ->", subject()); print(body()); h = href(); print("link:", h[:70], "| cc:", "cc=pm%40sck.com" in h, "| button:", panel.locator('[data-testid="stLinkButton"]').first.inner_text())
    choose("To", "Studio North — Jane Doe (Architect)"); choose("What", "RFI follow-up"); print("\nRFI ->", subject()); print(body())
    choose("What", "Closeout documents"); print("closeout for the architect (none hers) ticked:", panel.locator('[data-baseweb="tag"]').count(), "| offered:", panel.locator('[data-testid="stMultiSelect"]').count())
    pg.screenshot(path=f"{S}/dir1.png", full_page=True)
    pg.get_by_role("tab", name="Today").first.click(); settle(pg, 2); exc(pg, "today")
    box = pg.locator('[data-testid="stTabPanel"]:visible [data-testid="stVerticalBlockBorderWrapper"]', has_text="Emails to send")
    print("\nToday:", box.last.inner_text().replace("\n", " / ")[:420] if box.count() else "NO 'Emails to send' box")
    a0 = nruns(); time.sleep(4); print("idle re-runs:", nruns() - a0, "| errors", errs[:3]); b.close()
