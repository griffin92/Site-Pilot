"""The tutorial on the owner's copy (no license): asked for by the button, both languages, tailored order."""
from drive import *
import re, sys
sys.path.insert(0, ROOT)
def exc(pg, tag):
    if pg.locator('[data-testid="stException"]').count(): print(f"!! EXCEPTION at {tag}:", pg.locator('[data-testid="stException"]').first.inner_text()[:1800])
    if pg.get_by_text("hit a problem").count(): print(f"!! SECTION PROBLEM at {tag}:", pg.locator("code").first.inner_text()[-1500:])
def nruns(): return sum(1 for l in open("/tmp/sp_timing.log") if l.startswith("TOTAL"))
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_context(viewport={"width":1536,"height":950}, color_scheme="dark").new_page()
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(URL); settle(pg, 4)
    print("owner's copy: pop-up by itself at start:", pg.locator('[role="dialog"]').count() > 0, "| license banner:", pg.locator('[data-testid="stAlert"]', has_text="license").count())
    pg.get_by_role("button", name="Tutorial").click(); settle(pg, 2); exc(pg, "open")
    dlg = pg.locator('[role="dialog"]'); print("dialog:", dlg.count(), "|", dlg.inner_text().replace("\n", " / ")[:330])
    pg.screenshot(path=f"{S}/tut0_welcome_en.png")
    dlg.get_by_text("Español", exact=True).click(); settle(pg, 2); print("in Spanish:", dlg.inner_text().replace("\n", " / ")[:420])
    dlg.get_by_text("Gerente de proyecto", exact=True).click(); time.sleep(.4); dlg.get_by_text("Tableta", exact=True).click(); time.sleep(.4)
    dlg.get_by_text(re.compile("^Papeleo")).click(); time.sleep(.5)
    pg.screenshot(path=f"{S}/tut1_welcome_es.png")
    dlg.get_by_role("button", name="Comenzar el tutorial").click(); settle(pg, 3); exc(pg, "start")
    card = pg.locator(".st-key-tour_card"); print("\ncard (no project yet):", card.inner_text().replace("\n", " / ")[:520])
    # order for a PM who chose paperwork
    import sp_tutorial as t
    order, n = t.plan({"role": "pm", "goals": ["paper"]}); print("PM + paperwork order:", order[:n], "| then extra:", order[n:])
    order_s, ns = t.plan({"role": "super", "goals": []}); print("Super order:", order_s[:ns])
    order_c, nc = t.plan({"role": "contractor", "goals": ["money"]}); print("Contractor + money:", order_c[:nc])
    # do lesson 1 for real, then the card follows into the app
    pg.get_by_placeholder("Riverside Commons Tenant Fit-Out").fill("Tutorial job"); pg.get_by_role("button", name="Create").click(); settle(pg, 3); exc(pg, "create")
    print("card still there on the Load Drawings page:", card.count() == 1)
    ex = card.locator('[data-testid="stExpander"]'); print("too-big section on the upload page:", ex.count(), "| closed title:", ex.first.locator("summary").inner_text())
    print("   step 2 points at it:", card.get_by_text(re.compile("abre Si el juego de planos")).count() > 0)
    ex.first.locator("summary").click(); time.sleep(.8); print("   open:", ex.first.inner_text().replace("\n", " / ")[:900])
    pg.screenshot(path=f"{S}/tut3_toobig_es.png", full_page=True)
    card.get_by_role("button", name="English", exact=True).click(); settle(pg, 2)
    ex = card.locator('[data-testid="stExpander"]'); ex.first.locator("summary").click(); time.sleep(.8); print("   EN:", ex.first.inner_text().replace("\n", " / ")[:1500])
    pg.screenshot(path=f"{S}/tut3_toobig_en.png", full_page=True)
    card.get_by_role("button", name="Español", exact=True).click(); settle(pg, 2)
    pg.locator('input[type=file]').first.set_input_files(f"{S}/testset.pdf"); settle(pg, 6)
    pg.get_by_role("button", name=re.compile("Index 6 sheets")).click(); settle(pg, 6); exc(pg, "index")
    print("in the app, card:", card.locator("h3").inner_text(), "|", card.inner_text().split("\n")[0])
    card.get_by_role("button", name="Listo, siguiente").click(); settle(pg, 2)
    print("lesson 2:", card.locator("h3").inner_text(), "| tablet tip shown:", card.get_by_text(re.compile("En tableta")).count() > 0)
    card.get_by_role("button", name=re.compile("Llévame a Plan Room")).click(); settle(pg, 3); exc(pg, "goto")
    print("   took me to:", pg.locator('[data-testid="stMain"] [role="tab"][aria-selected="true"]').first.inner_text())
    card.get_by_role("button", name="Listo, siguiente").click(); settle(pg, 2); card.get_by_role("button", name="Listo, siguiente").click(); settle(pg, 2)
    print("lesson 4:", card.locator("h3").inner_text(), "(a PM who chose paperwork gets RFIs early)")
    card.get_by_role("button", name=re.compile("Llévame a")).click(); settle(pg, 3); print("   took me to:", pg.locator('[data-testid="stMain"] [role="tab"][aria-selected="true"]').first.inner_text())
    pg.screenshot(path=f"{S}/tut2_card_es.png")
    card.get_by_role("button", name="English", exact=True).click(); settle(pg, 2); print("switched to English mid-lesson:", card.locator("h3").inner_text())
    a0 = nruns(); time.sleep(4); print("idle re-runs with the card open:", nruns() - a0)
    # jump to the last lesson and finish
    last = len(order)
    cb = card.locator('input[role="combobox"]').first; cb.click(); time.sleep(.3); cb.fill(f"{last}."); time.sleep(.4); pg.get_by_role("option").first.click(); settle(pg, 2)
    print("jumped to:", card.inner_text().split("\n")[0], "|", card.locator("h3").inner_text())
    card.get_by_role("button", name="Finish").click(); settle(pg, 2); print("end card:", card.inner_text().replace("\n", " / ")[:200])
    card.get_by_role("button", name="Close tutorial").click(); settle(pg, 2); print("closed:", card.count() == 0, "| Tutorial button still in the top bar:", pg.get_by_role("button", name="Tutorial").count())
    # every lesson renders in both languages with no missing text
    bad = [(k, lang, f) for k, L in t.LESSONS.items() for lang in ("en", "es") for f in ("title", "why") if not L[f].get(lang)]
    bad += [(k, "steps") for k, L in t.LESSONS.items() if len(L["steps"]["en"]) != len(L["steps"]["es"])]
    bad += [(k, "more", f) for k, L in t.LESSONS.items() for m in L.get("more", []) for f in ("title", "intro") if not (m[f].get("en") and m[f].get("es"))]
    bad += [(k, "more steps") for k, L in t.LESSONS.items() for m in L.get("more", []) if len(m["steps"]["en"]) != len(m["steps"]["es"])]
    print("lessons:", len(t.LESSONS), "| missing or uneven translations:", bad, "| tabs named that don't exist:", [L["tab"] for L in t.LESSONS.values() if L["tab"] and L["tab"] not in ["Today","Plan Room","Schedule","Progress","Inspections","Submittals","Revisions","Daily Report","Notes","Punch List","Blocking","Photos","RFIs","Changes","Closeout","Directory","Estimator"]])
    print("errors", errs[:3]); b.close()
