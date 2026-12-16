"""The tidy layout: tabs in groups, one-line header, AI panel on a switch, Settings in pages,
add-forms folded once a list has something in it. Run with SP_CLASSIC=0 SP_TEXT_INDEX=1."""
from drive import *
import json
bad = 0
def ok(cond, text):
    global bad; bad += 0 if cond else 1; print(("ok  " if cond else "!!  ") + text)
DBF = "/tmp/sp_fake_fb/db.json"
def rows(col): return list((json.load(open(DBF)).get(col) or {}).values())
MAIN = '[data-testid="stMainBlockContainer"]'

sys.path.insert(0, ROOT)
os.environ["SP_CLASSIC"] = "0"
import sp_ui
g = dict(sp_ui.groups(["Today", "Plan Room", "Schedule", "Notes", "Photos", "Daily Report", "Punch List", "RFIs", "Directory", "Progress", "Inspections", "Revisions"]))
ok("Office" in g and g["Office"] == ["RFIs"] and "Billing" not in sp_ui.sections(["Today", "RFIs"]), "a plan without Changes has no Billing page, and groups keep only what the plan has")
ok(g["Schedule"] == ["Schedule", "Look-ahead", "Inspections"], "Look-ahead comes with the Schedule")
ok(dict(sp_ui.groups(["Today", "Something New"])).get("More") == ["Something New"], "a tab nobody placed still shows, under More")

def outer(pg): return pg.locator(f'{MAIN} [data-testid="stTabs"]').first.locator('[role="tablist"]').first.locator('[role="tab"]')
def group(pg, name):
    outer(pg).filter(has_text=name).first.click(); settle(pg, 1.5)
def panel(pg): return pg.locator(f'{MAIN} [role="tabpanel"]:visible').first
def page_(pg, grp, name):
    group(pg, grp)
    panel(pg).locator('[role="tablist"]').first.get_by_role("tab", name=name, exact=True).click(); settle(pg, 1.5)
    return panel(pg).locator('[role="tabpanel"]:visible').first
def sidebar(pg): return pg.locator('section[data-testid="stSidebar"]:visible').count()
def broken(pg): return pg.locator('[data-testid="stException"]:visible').count() + pg.get_by_text("ran into a problem", exact=False).count()

with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1440, "height": 950})
    open_project(pg, name="Tidy Job"); settle(pg, 4)
    names = [t.inner_text().strip() for t in outer(pg).all()]
    ok(names == ["Today", "Drawings", "Schedule", "Field", "Site", "Office", "Team"], f"seven groups along the top ({names})")
    ok(pg.locator(".title-line").count() == 1 and pg.locator(".title-block").count() == 0 and pg.locator(".title-line").inner_text().upper().startswith("TIDY JOB"), "the header is one line with the job's name")
    ok(pg.get_by_role("button", name="2nd screen").count() == 0 and pg.get_by_role("button", name="Tutorial").count() == 0, "second screen and tutorial are off the header")
    sel = [t.inner_text().strip() for t in pg.locator(f'{MAIN} [role="tab"][aria-selected="true"]:visible').all()]
    ok(sel[:2] == ["Drawings", "Plan Room"], f"a set just named opens on the plan room ({sel})")
    group(pg, "Today"); ok(sidebar(pg) == 0, "the AI panel is closed on Today")
    seen = {}
    for gi, gname in enumerate(names):
        outer(pg).nth(gi).click(); settle(pg, 1.5)
        pn = panel(pg)
        inner = pn.locator('[role="tablist"]').first.locator('[role="tab"]') if pn.locator('[data-testid="stTabs"]').count() else None
        subs = [t.inner_text().strip() for t in inner.all()] if inner else []
        seen[gname] = subs
        for si in range(len(subs)):
            inner.nth(si).click(); settle(pg, 1.2)
            if broken(pg): ok(False, f"{gname} > {subs[si]} draws without a fault")
    ok(seen["Drawings"] == ["Plan Room", "Review", "Revisions", "Progress", "Blocking"] and seen["Schedule"] == ["Schedule", "Look-ahead", "Inspections"]
       and seen["Field"] == ["Daily Report", "Conditions", "Notes", "Photos", "Photo Walk", "Punch List"]
       and seen["Office"] == ["Precon", "RFIs", "Submittals", "Changes", "Billing", "Sub Pay", "Budget", "Finishes", "Closeout", "Estimator"] and seen["Today"] == [] and seen["Site"] == ["Tomorrow", "Logistics", "Signs", "Deliveries", "Rentals", "Lock-up"]
       and seen["Team"] == ["Directory", "Meetings", "Owner Log", "Client Update"],
       f"each group holds its pages ({seen})")
    ok(broken(pg) == 0, "every page draws without a fault")
    fit = pg.evaluate("""() => [...document.querySelectorAll('.st-key-main_group > div > [role=tablist] > [role=tab]')].map(t => {
        const m = t.querySelector('[data-testid=stMarkdownContainer]'), p = m.querySelector('p');
        return [p.textContent, m.getBoundingClientRect().width >= p.scrollWidth + 12]; })""")
    ok(len(fit) == 7 and all(f[1] for f in fit), f"each icon's name fits in its label, none cut short ({[f[0] for f in fit if not f[1]]})")

    # the AI panel follows the page until its switch is pressed
    group(pg, "Drawings"); ok(sidebar(pg) == 1, "the AI panel opens by itself on the drawings")
    group(pg, "Field"); ok(sidebar(pg) == 0, "and closes on the daily report")
    pg.get_by_role("button", name="AI panel", exact=True).click(); settle(pg, 1.5)
    ok(sidebar(pg) == 1 and pg.get_by_role("button", name="Close AI").count() == 1, "the switch opens it anywhere")
    group(pg, "Office"); ok(sidebar(pg) == 1, "and it stays as they left it")
    pg.get_by_role("button", name="Close AI").click(); settle(pg, 1.5)
    group(pg, "Drawings"); ok(sidebar(pg) == 0, "closed by hand, it stays closed on the drawings too")

    # an add-form is open on an empty list and folds once there is something
    insp = page_(pg, "Schedule", "Inspections")
    ok(insp.locator('[data-testid="stCaptionContainer"]:visible').filter(has_text="Every inspection from").count() == 0, "the explanation is no longer spread across the page")
    ok(insp.get_by_role("button", name="Add", exact=True).is_visible(), "with no inspections the add-form is open")
    insp.get_by_role("button", name="Add", exact=True).click(); settle(pg, 2.5)
    ok(len(rows("inspections")) == 1, "an inspection is added from it")
    insp = panel(pg).locator('[role="tabpanel"]:visible').first
    ok(not insp.get_by_role("button", name="Add", exact=True).is_visible(), "with one on the list the form is folded away")
    insp.get_by_text("Add an inspection", exact=True).click(); time.sleep(.8)
    insp.get_by_role("button", name="Add", exact=True).click(); settle(pg, 2.5)
    ok(len(rows("inspections")) == 2, "and one more tap brings it back to add another")

    # Billing and Look-ahead are pages of their own
    bill = page_(pg, "Office", "Billing")
    ok(bill.get_by_text("Schedule of values", exact=False).count() >= 1, "Billing is a page of its own")
    chg = page_(pg, "Office", "Changes")
    ok(chg.locator('[class*="st-key-chg_view"]').get_by_text("Billing", exact=True).count() == 0 and chg.locator('[class*="st-key-chg_view"]').get_by_text("T&M tickets", exact=True).count() == 1, "and no longer a switch inside Changes")
    sch = page_(pg, "Schedule", "Schedule")
    ok(sch.locator('[class*="st-key-sch_view"]').count() == 0, "the Schedule page has no view switch")
    page_(pg, "Schedule", "Look-ahead"); ok(broken(pg) == 0, "Look-ahead opens as its own page")

    # a button on Today lands on the right page inside the right group
    group(pg, "Today")
    pg.get_by_role("button", name="Open Inspections").click(); settle(pg, 2.5)
    sel = [t.inner_text().strip() for t in pg.locator(f'{MAIN} [role="tab"][aria-selected="true"]:visible').all()]
    ok(sel[:2] == ["Schedule", "Inspections"], f"'Open Inspections' on Today lands on Schedule > Inspections ({sel})")

    # Settings: one page at a time
    pg.get_by_role("button", name="Settings").click(); time.sleep(1)
    body = pg.locator('[data-testid="stPopoverBody"]')
    ok(body.get_by_text("Project name").count() == 1 and body.get_by_text("Run this copy as").count() == 0, "Settings opens on the project, nothing else")
    body.get_by_text("Plan", exact=True).click(); settle(pg, 1.5)
    body = pg.locator('[data-testid="stPopoverBody"]')
    ok(body.get_by_text("Run this copy as").count() == 1 and body.get_by_text("Project name").count() == 0, "the Plan page shows the plan alone")
    body.get_by_text("People", exact=True).click(); settle(pg, 1.5)
    ok(pg.locator('[data-testid="stPopoverBody"]').get_by_text("turn on sign-ins", exact=False).count() >= 1, "the People page offers sign-ins")
    pg.keyboard.press("Escape"); time.sleep(.5)

    # the menu: projects, tutorial, second screen
    pg.locator('[data-testid="stPopover"]').filter(has_text="Menu").locator("button").first.click(); time.sleep(1)
    body = pg.locator('[data-testid="stPopoverBody"]')
    links = [a.inner_text().strip() for a in body.locator("a").all()]
    ok("Billing" in links and "Look-ahead" in links and "Plan Room" in links, f"the menu lists every page for a second screen ({len(links)})")
    href = body.locator("a").filter(has_text="Billing").first.get_attribute("href")
    ok(body.get_by_role("button", name="Projects").count() == 1 and body.get_by_role("button", name="Tutorial").count() == 1, "with Projects and Tutorial")
    pg2 = b.new_page(viewport={"width": 1300, "height": 900}); pg2.goto(URL + "/" + href.lstrip("/")); settle(pg2, 5)
    pg2.screenshot(path="/tmp/audit2/pop_billing.png"); print("HREF", href)
    ok(pg2.get_by_text("in its own window", exact=False).count() == 1 and pg2.get_by_text("Schedule of values", exact=False).count() >= 1 and broken(pg2) == 0, "Billing opens in a window of its own")
    pg2.close()
    body.get_by_role("button", name="Projects").click(); settle(pg, 2.5)
    ok(pg.get_by_placeholder("Riverside Commons Tenant Fit-Out").count() == 1, "Projects in the menu goes back to the list")
    b.close()
print("ALL OK" if not bad else f"FAILED {bad}", bad)
