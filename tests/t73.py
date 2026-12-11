"""Sub pay (invoices, retainage, lien waivers) and the budget (committed, spent, forecast). SP_CLASSIC=0."""
from tidy import *
from datetime import date, timedelta
bad = 0
def ok(cond, text):
    global bad; bad += 0 if cond else 1; print(("ok  " if cond else "!!  ") + text)
quiet()
import sp_subpay as sp, sp_budget as bd
T = date(2027, 2, 1)
sub = {"n": 1, "company": "Bay Electric", "contract": 40000, "changes": 2000, "retain_pct": 10}
b1 = {"n": 1, "sub_n": 1, "kind": "Progress", "amount": 10000, "status": "Paid", "waiver": "Unconditional", "date": "2027-01-05"}
b2 = {"n": 2, "sub_n": 1, "kind": "Progress", "amount": 15000, "status": "Approved", "waiver": "Not received", "date": "2027-01-20"}
b3 = {"n": 3, "sub_n": 1, "kind": "Progress", "amount": 5000, "status": "Received", "waiver": "Not received", "date": "2027-01-30"}
b4 = {"n": 4, "sub_n": 1, "kind": "Progress", "amount": 999, "status": "Rejected", "waiver": "Not received", "date": "2027-01-30"}
f = sp.figure(sub, [b1, b2, b3, b4])
ok((f["total"], f["billed"], f["held"], f["paid"], f["approved_unpaid"], f["left"], f["accepted"]) == (42000, 30000, 3000, 9000, 13500, 12000, 25000),
   f"a subcontract adds up: 42,000 with changes, 30,000 billed, 3,000 held, 9,000 paid, 13,500 approved and owed, 12,000 left ({f})")
ok(sp.held_on(b1, sub) == 1000 and sp.net_of(b1, sub) == 9000 and sp.net_of(b4, sub) == 0, "retainage comes off each invoice; a rejected one counts for nothing")
rel = {"n": 5, "sub_n": 1, "kind": "Retainage release", "amount": 3000, "status": "Paid", "waiver": "Unconditional"}
f2 = sp.figure(sub, [b1, b2, b3, rel])
ok(f2["held"] == 0 and f2["billed"] == 30000 and f2["paid"] == 12000 and sp.held_on(rel, sub) == 0, "a retainage release pays out what was held and is not new work")
ok(sp.figure(sub, [dict(b1, amount=50000)])["over"] and not f["over"], "billing past the subcontract is flagged")
ok(sp.standing(b2, sub, T) == ("Get the waiver before paying", "watch") and sp.standing(dict(b2, status="Paid"), sub, T) == ("Paid with no waiver on file", "act")
   and sp.standing(b1, sub, T) == ("Paid", "") and sp.standing(dict(b1, waiver="Conditional"), sub, T)[1] == "watch"
   and sp.standing(b3, sub, T)[0].startswith("Waiting on you"), "each invoice says where it stands, and a payment with no waiver is red")
# the budget
figs = {1: f}
line = {"n": 1, "code": "26", "desc": "Electrical", "budget": 40000, "to_go": ""}
po = {"n": 1, "budget_n": 1, "kind": bd.KINDS[0], "amount": 1500}
bill = {"n": 2, "budget_n": 1, "kind": bd.KINDS[1], "amount": 700}
g = bd.figure(line, [sub], figs, [po, bill])
ok((g["committed"], g["spent"], g["to_go"], g["forecast"], g["var"]) == (43500, 25700, 0, 44200, -4200),
   f"a line: 43,500 committed, 25,700 spent, forecast 44,200, 4,200 over a 40,000 budget ({g})")
g = bd.figure(dict(line, budget=60000), [sub], figs, [po, bill])
ok(g["to_go"] == 15800 and g["forecast"] == 60000 and g["var"] == 0 and not g["to_go_said"], "with nothing said, the rest of the budget is assumed still to be spent")
g = bd.figure(dict(line, budget=60000, to_go=0), [sub], figs, [po, bill])
ok(g["forecast"] == 44200 and g["var"] == 15800 and g["to_go_said"], "marking a line bought out shows the saving")
g = bd.figure({"n": 2, "budget": 5000, "to_go": ""}, [], figs, [])
ok(g["forecast"] == 5000 and g["committed"] == 0 and g["var"] == 0, "an untouched line forecasts at its budget")

with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1600, "height": 1050})
    open_project(pg, name="Money Job"); settle(pg, 4)
    pid = rows("projects")[0]["id"]
    today = date.today()
    s = page_(pg, "Office", "Sub Pay")
    ok(broken(pg) == 0 and s.get_by_text("No subcontracts yet", exact=False).count() == 1, "Sub Pay is a page under Office")
    s.get_by_label("Or type the company").fill("Bay Electric")
    s.get_by_role("spinbutton", name="Subcontract ($)").fill("40000"); s.get_by_role("button", name="Add", exact=True).click(); settle(pg, 3.5)
    subs = rows("subcontracts")
    ok(len(subs) == 1 and subs[0]["company"] == "Bay Electric" and subs[0]["contract"] == 40000 and subs[0]["retain_pct"] == 10, "a subcontract is added at 10% retainage")
    s = panel(pg).locator('[role="tabpanel"]:visible').first
    s.get_by_text("Invoices and waivers", exact=True).click(); settle(pg, 2.5)
    s = panel(pg).locator('[role="tabpanel"]:visible').first
    s.get_by_label("Invoice no.").fill("1001"); s.get_by_role("spinbutton", name="Amount ($)").fill("10000")
    s.get_by_role("button", name="Add", exact=True).click(); settle(pg, 3.5)
    bills = rows("sub_bills")
    ok(len(bills) == 1 and bills[0]["amount"] == 10000 and bills[0]["status"] == "Received" and bills[0]["waiver"] == "Not received", "an invoice is entered against it")
    # the rest goes straight into the database: approved with no waiver, and one paid with one
    put("subcontracts", {f"{pid}_1": dict(subs[0], changes=2000)})
    put("sub_bills", {f"{pid}_1": dict(bills[0], status="Paid", waiver="Unconditional", paid_on=today.isoformat()),
                      f"{pid}_2": dict(bills[0], n=2, invoice="1002", amount=15000, status="Approved", waiver="Not received")})
    reload_saved(pg)
    s = page_(pg, "Office", "Sub Pay")
    st_ = " | ".join(stats(s))
    ok("$42,000.00" in st_ and "$25,000.00" in st_ and "$2,500.00" in st_ and "$9,000.00" in st_ and "$13,500.00" in st_ and "Waivers missing 1" in st_,
       f"the page adds it up: 42,000 in subcontracts, 25,000 billed, 2,500 held, 9,000 paid, 13,500 owed, one waiver missing ({st_})")
    group(pg, "Today")
    ok(pg.get_by_text("get the waiver before paying", exact=False).count() >= 1, "the missing waiver is on the Today page")

    # the owner's application says so too
    put("projects", {pid: dict(rows("projects")[0], contract_amount=150000)})
    put("sov_lines", {f"{pid}_1": {"project_id": pid, "n": 1, "code": "26", "desc": "Electrical", "value": 150000}})
    reload_saved(pg)
    bl = page_(pg, "Office", "Billing")
    bl.get_by_role("button", name="Start application 1").click(); settle(pg, 4)
    bl = panel(pg).locator('[role="tabpanel"]:visible').first
    ok(bl.get_by_text("no lien waiver on file", exact=False).count() == 1 and bl.get_by_text("Bay Electric", exact=False).count() >= 1, "the owner's pay application names the sub whose waiver is missing")

    # budget
    bu = page_(pg, "Office", "Budget")
    ok(broken(pg) == 0 and bu.get_by_text("No budget yet", exact=False).count() == 1, "Budget is a page under Office")
    bu.get_by_role("button", name="Start from the usual cost codes").click(); settle(pg, 6)
    lines = sorted(rows("budget_lines"), key=lambda l: l["n"])
    ok(len(lines) == 17 and all(l["desc"] != "Overhead and profit" for l in lines), f"the usual cost codes make {len(lines)} lines, without overhead and profit")
    elec = next(l for l in lines if l["code"] == "26")
    fin = next(l for l in lines if l["code"] == "09")
    put("budget_lines", {f"{pid}_{elec['n']}": dict(elec, budget=40000), f"{pid}_{fin['n']}": dict(fin, budget=20000)})
    put("subcontracts", {f"{pid}_1": dict(rows("subcontracts")[0], budget_n=elec["n"])})
    put("costs", {f"{pid}_1": {"project_id": pid, "n": 1, "budget_n": fin["n"], "vendor": "Tile Shop", "desc": "Floor tile", "amount": 6000, "kind": bd.KINDS[1], "date": today.isoformat()}})
    reload_saved(pg)
    bu = page_(pg, "Office", "Budget")
    st_ = " | ".join(stats(bu))
    ok("Budget $60,000.00" in st_ and "Committed $42,000.00" in st_ and "Spent $31,000.00" in st_ and "$62,000.00" in st_ and "-$2,000.00" in st_,
       f"the budget adds up: 60,000 budget, 42,000 committed, 31,000 spent, forecast 62,000, 2,000 over ({st_})")
    ok("Projected margin $88,000.00" in st_, "with the contract set (150,000 + 0 changes) it shows the projected margin")
    ok(bu.get_by_text("Forecast over budget", exact=False).count() == 1 and bu.get_by_text("Electrical by $2,000.00", exact=False).count() == 1, "and names the line that is over")
    bu.get_by_text("Subcontracts and costs", exact=True).click(); settle(pg, 2.5)
    bu = panel(pg).locator('[role="tabpanel"]:visible').first
    bu.get_by_text("Enter a cost", exact=True).click(); time.sleep(.8)
    bu.get_by_label("Vendor").fill("ABC Supply"); bu.get_by_role("spinbutton", name="Amount ($)").fill("1250")
    bu.get_by_role("button", name="Add", exact=True).click(); settle(pg, 3.5)
    ok(len(rows("costs")) == 2 and sorted(rows("costs"), key=lambda c: c["n"])[1]["amount"] == 1250, "a cost is entered from the page")
    group(pg, "Today")
    ok(pg.get_by_text("over its budget", exact=False).count() >= 1, "the line over budget is on the Today page")
    ok(broken(pg) == 0, "nothing faulted")

    # a superintendent's plan has neither page
    b.close()
import sp_ui, sp_plan
sup = sp_plan.PLANS["super"]["tabs"]
ok("Sub Pay" not in sup and "Budget" not in sup and "Meetings" in sup and "Client Update" in sup, "the superintendent plan has Meetings and Client Update but not Sub Pay or Budget")
ok(dict(sp_ui.groups(sp_plan.ALL_TABS))["Office"] == ["RFIs", "Submittals", "Changes", "Billing", "Sub Pay", "Budget", "Selections", "Closeout", "Estimator"], "Sub Pay and Budget sit after Billing")
print("ALL OK" if not bad else f"FAILED {bad}", bad)
