"""Posted codes: the gate, deliveries, hold tags, hazards, shutoffs and check-out for the crew; the walkthrough and the
house manual for the owners; the notice for the neighbours. Three links, each good only for its own pages.
Start the server with APP_PASSWORD = "walnut-ridge-timber-9" in its secrets and SP_CLASSIC=0."""
from tidy import *
import re
from datetime import date, datetime, timedelta
bad = 0
def ok(cond, text):
    global bad; bad += 0 if cond else 1; print(("ok  " if cond else "!!  ") + text)
quiet()
import sp_signs as SG, sp_posts as PO
s0 = {"company": "Hartley & Sons Builders", "super": "Sam Carter", "phone": "(555) 010-0142", "rules": SG.RULES[:3], "url": "https://example.test", "token": "C" * 32,
      "links": {"owner": {"token": "O" * 32}}}
ok(SG.code_url(s0, "gate") == "https://example.test/?sign=" + "C" * 32 + "&k=gate" and SG.code_url(s0, "hold", 4).endswith("&k=hold&r=4")
   and SG.code_url(s0, "house").startswith("https://example.test/?sign=" + "O" * 32) and SG.code_url(s0, "notice") == "", "each kind of code uses its own audience's link, and has none until that link is made")
pj = {"id": "pX", "name": "Hartley Addition"}
pages = [PO.sheet(pj, s0, "gate"), PO.sheet(pj, s0, "hold", {"id": 1, "what": "Rough plumbing, sink wall", "where": "Kitchen", "waiting": "Plumbing rough-in inspection"}),
         PO.sheet(pj, s0, "shutoff", {"id": 1, "what": "Main water shutoff", "controls": "Whole house"}), PO.sheet(pj, s0, "punch"), PO.sheet(pj, s0, "house"), PO.sheet(pj, s0, "notice")]
ok(all(p.size == (1275, 1650) for p in pages) and pages[1].getpixel((20, 20)) == (170, 30, 30) and pages[0].getpixel((20, 20)) == (17, 17, 19) and SG.pdf_of(pages)[:4] == b"%PDF",
   "every kind prints as a letter-size sheet; a hold tag and a shutoff tag are red across the top")

PW = "walnut-ridge-timber-9"
tomorrow, last_week = (date.today() + timedelta(days=1)).isoformat(), (date.today() - timedelta(days=7)).isoformat()
def body(p): return p.locator("body").inner_text()
with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(viewport={"width": 1500, "height": 1100}); pg = ctx.new_page()
    pg.goto(URL); settle(pg, 3)
    pg.get_by_placeholder("Password").fill(PW); pg.get_by_role("button", name="Sign in").click(); settle(pg, 4)
    pg.get_by_placeholder("Riverside Commons Tenant Fit-Out").fill("Hartley Addition"); pg.get_by_role("button", name="Create").click(); settle(pg)
    pg.locator('input[type="file"]').first.set_input_files(f"{S}/testset.pdf"); settle(pg, 6)
    d = db(); pr = list(d["projects"].values())[0]; pid = pr["id"]
    pr["rooms"] = ["Kitchen", "Primary bath"]
    pr["signs"] = {"company": "Hartley & Sons Builders", "permit": "B2700123", "super": "Sam Carter", "phone": "(555) 010-0142", "rules": SG.RULES[:3], "sheets": ["A-101"],
                   "token": "C" * 32, "on": True, "made": "2026-12-16", "url": URL, "links": {"owner": {"token": "O" * 32, "on": True, "made": "2026-12-16"}, "neigh": {"token": "N" * 32, "on": True, "made": "2026-12-16"}},
                   "rooms": [{"id": 1, "room": "Kitchen", "finishes": "Floor: 5 in. white oak", "notes": "", "sheets": []}, {"id": 2, "room": "Primary bath", "finishes": "", "notes": "", "sheets": []}],
                   "gate": {"drop": "Lumber on the driveway pad\nCall before unloading by boom"},
                   "holds": [{"id": 1, "what": "Rough plumbing, sink wall", "where": "Kitchen", "waiting": "Plumbing rough-in inspection", "inspection": ""}],
                   "shutoffs": [{"id": 1, "what": "Main water shutoff", "where": "Basement, north wall", "controls": "Whole house", "how": "Quarter turn"}, {"id": 2, "what": "Gas meter", "where": "Left side yard", "controls": "All gas", "how": "Wrench, quarter turn"}],
                   "house": {"notes": "Thank you for having us.", "equipment": "Furnace: Carrier 59TP6", "warranty": "Roof: 10 year workmanship", "care": "", "contact": "The office", "phone": "(555) 010-0100", "walls": True},
                   "notice": {"intro": "We are building next door.", "hours": "7 to 5, weekdays", "items": [{"date": tomorrow, "what": "Concrete trucks on the street, morning"}, {"date": last_week, "what": "Dumpster swap"}]}}
    for tok, scope in (("C", "crew"), ("O", "owner"), ("N", "neigh")):
        d.setdefault("signlinks", {})[SG._hash(tok * 32)] = {"project_id": pid, "on": True, "scope": scope, "expires": "", "opens": 0}
    json.dump(d, open(DBF, "w"))
    U = lambda tok, kind, r=None: f"{URL}/?sign={tok * 32}&k={kind}" + (f"&r={r}" if r else "")

    ph = b.new_context(**p.devices["iPhone 13"]); w = ph.new_page()
    # ---- the gate
    w.goto(U("C", "gate")); settle(w, 6)
    ok("Sign in" in body(w) and "Hard hat" in body(w) and w.get_by_placeholder("Password").count() == 0, "the gate code opens a sign-in with the site rules, and no password")
    w.get_by_label("Your name").fill("Lee Park"); w.get_by_label("Company").fill("Carter Electric")
    w.get_by_role("button", name="Sign in").click(); settle(w, 3)
    ok("Tick the box" in body(w) and not rows("sitelog"), "nobody signs in without saying they have read the rules")
    w.get_by_label("Your name").fill("Lee Park"); w.get_by_label("Company").fill("Carter Electric"); w.get_by_label("How many in your crew today, counting you").fill("3")
    w.get_by_text("I have read the site rules and will follow them").click(); w.get_by_role("button", name="Sign in").click(); settle(w, 4)
    log = rows("sitelog")
    ok(len(log) == 1 and log[0]["kind"] == "signin" and log[0]["company"] == "Carter Electric" and log[0]["count"] == 3 and log[0]["rules"] is True and "Signed in at" in body(w), "a sign-in is kept: who, which company, how many, rules read")
    # ---- a delivery
    w.goto(U("C", "deliver")); settle(w, 5)
    ok("Lumber on the driveway pad" in body(w) and "Sam Carter" in body(w), "a driver sees where it goes and who to call")
    w.get_by_label("Supplier or carrier").fill("Riverside Lumber"); w.get_by_label("What you are delivering").fill("14 trusses, 2 bundles")
    w.get_by_role("button", name="Record it").click(); settle(w, 4)
    ok(any(e["kind"] == "delivery" and e["text"] == "14 trusses, 2 bundles" for e in rows("sitelog")), "and the delivery is recorded")
    # ---- a hold tag
    w.goto(U("C", "hold", 1)); settle(w, 5)
    ok("DO NOT COVER" in body(w) and "Plumbing rough-in inspection" in body(w), "a hold tag says DO NOT COVER and what it is waiting on")
    d = db(); list(d["projects"].values())[0]["signs"]["holds"][0]["cleared"] = "2026-12-16T10:00:00"; json.dump(d, open(DBF, "w"))
    w.goto(U("C", "hold", 1)); settle(w, 5)
    ok("OK TO COVER" in body(w) and "DO NOT COVER" not in body(w), "once it is cleared, the same tag says OK TO COVER")
    # ---- a hazard
    w.goto(U("C", "hazard")); settle(w, 5)
    w.get_by_label("What you saw, or what nearly happened").fill("Open stair hole on the second floor, no guard")
    w.get_by_role("button", name="Send it").click(); settle(w, 4)
    hz = [e for e in rows("sitelog") if e["kind"] == "hazard"]
    ok(len(hz) == 1 and hz[0]["name"] == "" and hz[0]["done"] is False and "Thank you" in body(w), "a hazard can be reported with no name")
    # ---- a shutoff
    w.goto(U("C", "shutoff", 1)); settle(w, 5)
    ok("Main water shutoff" in body(w) and "Basement, north wall" in body(w) and "Gas meter" in body(w) and "911" in body(w), "a shutoff tag says what it controls, and lists the others")
    # ---- checking out of a room
    w.goto(f"{URL}/?sign={'C' * 32}&r=1"); settle(w, 6)
    w.get_by_text("End of day: check out of this room").click(); time.sleep(.8)
    w.get_by_label("Your name and company", exact=True).last.fill("Lee, Carter Electric"); w.get_by_label("What got done in this room today").fill("Boxes set and wire pulled to the island")
    w.get_by_role("button", name="Check out").click(); settle(w, 4)
    co = [e for e in rows("sitelog") if e["kind"] == "checkout"]
    ok(len(co) == 1 and co[0]["room"] == "Kitchen" and "wire pulled" in co[0]["text"] and co[0]["pct"] == "50%", "a sub checks out of a room with what got done")

    # ---- the three links do not open each other's pages
    w.goto(U("N", "room", 1)); settle(w, 5); t1 = body(w).lower()
    w.goto(f"{URL}/?sign={'N' * 32}&r=1"); settle(w, 5); t1b = body(w).lower()
    w.goto(U("C", "house")); settle(w, 5); t2 = body(w).lower()
    w.goto(U("O", "gate")); settle(w, 5); t3 = body(w).lower()
    ok(all("this code is not active" in t and "kitchen" not in t and "white oak" not in t for t in (t1, t1b, t2, t3)), "a neighbour's code opens no room, the crew's opens no house manual, the owners' opens no gate")
    # ---- the neighbours
    w.goto(U("N", "notice")); settle(w, 5)
    ok("Concrete trucks on the street" in body(w) and "Dumpster swap" not in body(w) and "7 to 5, weekdays" in body(w) and "Sam Carter" in body(w), "the neighbours' page shows what is coming, not what has passed, and who to call")
    # ---- the owners
    w.goto(U("O", "punch")); settle(w, 5)
    w.get_by_role("link", name="Kitchen").click(); settle(w, 5)
    w.get_by_label("What needs attention").fill("Paint touch-up at the window return"); w.get_by_label("Your name").fill("Dana Hartley")
    w.get_by_role("button", name="Add it").click(); settle(w, 4)
    pu = rows("punch")
    ok(len(pu) == 1 and pu[0]["location"] == "Kitchen" and pu[0]["status"] == "Open" and "Dana Hartley" in pu[0]["note"] and "punch item #1" in body(w), "at the walkthrough, an owner adds a punch item to the room they are standing in")
    w.goto(U("O", "house")); settle(w, 5)
    t = body(w)
    ok("house manual" in t.lower() and "Carrier 59TP6" in t and "10 year workmanship" in t and "Main water shutoff" in t and "Kitchen" in t and "(555) 010-0100" in t, "the house manual gathers the rooms' finishes, equipment, warranties and shutoffs")

    # ---- back in the program
    pg.goto(URL); settle(pg, 4)
    if pg.get_by_placeholder("Password").count(): pg.get_by_placeholder("Password").fill(PW); pg.get_by_role("button", name="Sign in").click(); settle(pg, 4)
    if pg.locator(".st-key-open_proj button").count(): pg.locator(".st-key-open_proj button").first.click(); settle(pg, 6)
    pn = page_(pg, "Site", "Signs"); settle(pg, 2)
    for view in PO.VIEWS[1:]:
        panel(pg).get_by_text(view, exact=True).first.click(); settle(pg, 3)
        if broken(pg): ok(False, f"the {view} view draws without a fault")
    ok(broken(pg) == 0, "every view of the Signs page draws")
    t = panel(pg).inner_text()
    tl = t.lower()
    ok("hazards not yet dealt with" in tl and "Open stair hole" in t and "signed in on" in tl and "deliveries" in tl and "checked out of rooms" in tl and "added at the walkthrough" in tl, "the site log shows the day: who signed in, the delivery, the check-out, and the hazard still open")
    panel(pg).get_by_role("button", name="Dealt with").click(); settle(pg, 3)
    ok([e for e in rows("sitelog") if e["kind"] == "hazard"][0].get("done"), "a hazard is marked dealt with")
    panel(pg).get_by_text("Gate", exact=True).first.click(); settle(pg, 3)
    ok("3 people from 1 company" in panel(pg).inner_text(), "the gate view counts who is on site today")
    panel(pg).get_by_role("button", name="Make the gate sign").click(); settle(pg, 6)
    with pg.expect_download() as dl: panel(pg).get_by_role("button", name="Download (gate-sign.pdf)").click()
    ok(open(dl.value.path(), "rb").read()[:4] == b"%PDF" and dl.value.suggested_filename == "gate-sign.pdf", "and the gate sign downloads")
    page_(pg, "Field", "Daily Report"); settle(pg, 4)
    ok("Carter Electric" in panel(pg).inner_text() or "Carter Electric" in pg.content(), "tonight's daily report starts with the companies that signed in")
    group(pg, "Today"); settle(pg, 3)
    ok(broken(pg) == 0, "Today still draws")
    b.close()
print("FAILED" if bad else "ALL PASSED", bad)
