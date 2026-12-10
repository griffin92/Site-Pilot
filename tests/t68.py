"""Billing: the schedule of values and applications for payment."""
from drive import *
import json
bad = 0
def ok(cond, text):
    global bad; bad += 0 if cond else 1; print(("ok  " if cond else "!!  ") + text)
DBF = "/tmp/sp_fake_fb/db.json"
def db(): return json.load(open(DBF))
def rows(col): return list((db().get(col) or {}).values())

# ---- the arithmetic, with no browser
sys.path.insert(0, ROOT)
import logging, warnings
warnings.filterwarnings("ignore"); logging.disable(logging.CRITICAL)
import sp_billing as bill
proj = {"id": "p", "contract_amount": 150000}
sov = [{"n": 1, "code": "03", "desc": "Concrete", "value": 100000}, {"n": 2, "code": "09", "desc": "Finishes", "value": 50000}]
L1 = bill.lines(proj, sov, [])
a1 = {"n": 1, "status": "Draft", "retain_pct": 10, "pct": {"s1": 50, "s2": 20}, "stored": {"s2": 5000}}
f1 = bill.figure(a1, None, L1, 150000)
ok((f1["l3"], f1["l4"], f1["l5"], f1["l6"], f1["l7"], f1["l8"], f1["l9"]) == (150000, 65000, 6500, 58500, 0, 58500, 91500),
   f"first application: 65,000 complete and stored, 6,500 held, 58,500 due, 91,500 to finish ({f1['l4']}, {f1['l5']}, {f1['l8']}, {f1['l9']})")
ok(f1["rows"][1]["this"] == 10000 and f1["rows"][1]["stored"] == 5000 and f1["rows"][1]["total"] == 15000 and f1["rows"][1]["share"] == 30.0,
   "stored materials count toward the total but not toward work this period")
ok(f1["sov_gap"] == 0, "the lines add up to the contract")
# submit it (frozen), approve a change order, then bill again
a1.update(status="Submitted", order=["s1", "s2"], frozen={l["key"]: {"code": l["code"], "desc": l["desc"], "value": l["value"]} for l in L1})
co = [{"n": 1, "title": "Added door", "price": 10000, "status": "Approved"}]
a2 = {"n": 2, "status": "Draft", "retain_pct": 10, "pct": {"s1": 80, "s2": 60, "c1": 50}, "stored": {}}
figs = bill.figure_all(proj, [a1, a2], bill.lines(proj, sov, co))
f2 = figs[2]
ok((f2["l2"], f2["l3"], f2["l4"], f2["l5"], f2["l6"], f2["l7"], f2["l8"], f2["l9"]) == (10000, 160000, 115000, 11500, 103500, 58500, 45000, 56500),
   f"second, with a 10,000 change order: 115,000 to date, 58,500 certified before, 45,000 due ({f2['l4']}, {f2['l7']}, {f2['l8']})")
ok([r["previous"] for r in f2["rows"]] == [50000, 10000, 0] and [r["this"] for r in f2["rows"]] == [30000, 20000, 5000],
   "this period is the difference from the application before, line by line")
ok(figs[1]["l8"] == 58500 and len(figs[1]["rows"]) == 2, "the first application is unchanged by the change order approved after it")
# the schedule of values is edited after the first was submitted
sov2 = [{"n": 1, "code": "03", "desc": "Concrete", "value": 120000}, {"n": 2, "code": "09", "desc": "Finishes", "value": 30000}]
figs = bill.figure_all(proj, [a1, a2], bill.lines(proj, sov2, co))
ok(figs[1]["l4"] == 65000 and figs[1]["rows"][0]["value"] == 100000, "a submitted application keeps the values it was submitted on")
ok(figs[2]["rows"][0]["previous"] == 50000 and figs[2]["rows"][0]["this"] == 46000, f"and the next one's 'previous' is what was really billed ({figs[2]['rows'][0]['previous']}, {figs[2]['rows'][0]['this']})")
f = bill.figure({"n": 1, "retain_pct": 0, "pct": {"s1": 140, "s2": -5}, "stored": {}}, None, L1, 150000)
ok(f["rows"][0]["total"] == 100000 and f["rows"][1]["total"] == 0, "a percent over 100 or under 0 is held to the line")
f = bill.figure({"n": 2, "retain_pct": 10, "pct": {"s1": 40, "s2": 20}, "stored": {}}, {**a1, "_lines": L1, "_l6": 58500}, L1, 150000)
ok(f["rows"][0]["this"] == -10000, "billing less to date than before shows as a negative this period")
ok(bill.figure(a1, None, bill.lines(proj, [sov[0]], []), 150000)["sov_gap"] == -50000, "lines that don't add up to the contract are measured")
pdf = bill.app_pdf({"id": "p", "name": "Test Job", "number": "27-01", "client": "Owner LLC", "contract_amount": 150000}, {**a2, "period_to": "2027-03-31"}, f2, "Builder Co")
ok(pdf[:4] == b"%PDF" and len(pdf) > 2500, f"the application prints as a PDF ({len(pdf)} bytes)")

# ---- in the app
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1600, "height": 1050})
    open_project(pg, name="Billing Job"); pg.get_by_role("button", name="Index 6 sheets").click(); settle(pg, 5)
    main = pg.locator('[data-testid="stMain"]')
    pid = rows("projects")[0]["id"]
    # put the contract and a schedule of values straight into the database, then read it again
    d = db(); d["projects"][pid]["contract_amount"] = 150000
    d.setdefault("sov_lines", {}).update({f"{pid}_1": {"project_id": pid, "n": 1, "code": "03", "desc": "Concrete", "value": 100000},
                                          f"{pid}_2": {"project_id": pid, "n": 2, "code": "09", "desc": "Finishes", "value": 50000}})
    json.dump(d, open(DBF, "w"))
    pg.get_by_role("button", name="2nd screen").click(); time.sleep(.8)
    pg.locator('[class*="st-key-reload_saved"] button').first.click(); settle(pg, 8)
    pg.keyboard.press("Escape"); time.sleep(.4)
    main.get_by_role("tab", name="Changes", exact=True).click(); settle(pg, 2)
    main.locator('[class*="st-key-chg_view"]').get_by_text("Billing", exact=True).click(); settle(pg, 3)
    ok(main.get_by_text("The lines add up to the original contract sum", exact=False).count() == 1, "Billing shows the schedule of values checked against the contract")
    main.get_by_role("button", name="Start application 1").click(); settle(pg, 4)
    apps = rows("pay_apps")
    ok(len(apps) == 1 and apps[0]["status"] == "Draft" and apps[0]["retain_pct"] == 10.0, "application 1 starts as a draft at 10% retainage")
    # 50% on the first line
    for off in (770, 700, 840, 630, 910):
        grid = main.locator('[class*="st-key-app_tbl_1_"] [data-testid="stDataFrame"]').first
        grid.scroll_into_view_if_needed(); time.sleep(.7); bb = grid.bounding_box()
        x = bb["x"] + off; y = bb["y"] + 36 + 17
        pg.mouse.move(x - 8, y - 3); time.sleep(.15); pg.mouse.move(x, y); time.sleep(.15); pg.mouse.click(x, y); time.sleep(.4)
        pg.keyboard.press("Enter"); time.sleep(.4); pg.keyboard.type("50", delay=40); pg.keyboard.press("Enter"); settle(pg, 4)
        if any(v for v in (rows("pay_apps")[0].get("pct") or {}).values()):
            print("    (percent column found at", off, "px)"); break
    app = rows("pay_apps")[0]
    got = {k: v for k, v in (app.get("pct") or {}).items() if v}
    ok(len(got) == 1 and list(got.values())[0] == 50, f"a percent typed in the table is saved ({got})")
    if got == {"s1": 50.0}:
        ok(main.get_by_text("$45,000.00").count() >= 1, "and the payment due is worked out: 50,000 less 10% is 45,000")
    main.get_by_role("button", name="Mark as submitted").click(); settle(pg, 4)
    app = rows("pay_apps")[0]
    ok(app["status"] == "Submitted" and set(app.get("frozen") or {}) == {"s1", "s2"}, "submitting freezes the lines it was made on")
    ok(main.get_by_role("button", name="Start application 2").count() == 1 and main.locator('button:has-text("Application (PDF)")').count() >= 1,
       "the next application can be started, and this one can be downloaded")
    main.get_by_role("button", name="Start application 2").click(); settle(pg, 4)
    two = next(a for a in rows("pay_apps") if a["n"] == 2)
    ok({k: v for k, v in two["pct"].items() if v} == got, "application 2 carries forward where the first left off")
    ok(pg.locator('[data-testid="stException"]').count() == 0 and pg.get_by_text("hit a problem").count() == 0, "no errors on the page")
    print("exceptions:", pg.locator('[data-testid="stException"]').count())
    print("FAILED" if bad else "ALL OK", bad); b.close()
