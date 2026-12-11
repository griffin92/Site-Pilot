"""Favorite sheets: a star by the sheet selector, and the favorites in a row above it. SP_CLASSIC=0."""
from tidy import *
bad = 0
def ok(cond, text):
    global bad; bad += 0 if cond else 1; print(("ok  " if cond else "!!  ") + text)
def favs(): return (rows("favorites") or [{}])[0]
PILL = '[class*="st-key-active_sheet_fav"] [data-testid="stButtonGroup"] button:not([aria-label^="Help"])'
def row(pg): return [t.strip() for t in pg.locator(PILL).all_inner_texts()]
def sheet(pg): return pg.locator('.sheet-count:visible').first.inner_text().strip()
def star(pg): return pg.locator('[class*="st-key-active_sheet_star"] button').first

with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1500, "height": 1000})
    open_project(pg, name="Fav Job"); settle(pg, 4)
    pid = rows("projects")[0]["id"]; sig = rows("projects")[0].get("pdf_sig", "")
    page_(pg, "Drawings", "Plan Room")
    first = sheet(pg)
    label1 = str((rows("projects")[0].get("drawing_index") or {}).get("1"))
    ok(star(pg).inner_text().strip() == "☆" and row(pg) == [], f"a sheet starts unstarred, with no favorites row ({first})")
    star(pg).click(); settle(pg, 3)
    ok(favs().get("pages") == [1] and favs().get("sig") == sig and star(pg).inner_text().strip() == "★", "starring it saves it for this set")
    ok(len(row(pg)) == 1 and row(pg)[0].startswith("★ " + label1[:10]), f"and it appears in the row at the top ({row(pg)})")
    pg.locator('[class*="st-key-active_sheet_next"] button').first.click(); settle(pg, 3)
    pg.locator('[class*="st-key-active_sheet_next"] button').first.click(); settle(pg, 3)
    third = sheet(pg)
    ok(third != first and star(pg).inner_text().strip() == "☆", f"another sheet is not a favorite ({third!r}, {star(pg).inner_text()!r})")
    star(pg).click(); settle(pg, 3)
    ok(favs().get("pages") == [1, 3] and len(row(pg)) == 2, "a second favorite is added after the first")
    pg.locator(PILL).first.click(); settle(pg, 3.5)
    ok(sheet(pg) == first, f"tapping a favorite opens that sheet ({sheet(pg)})")
    ok(pg.locator('[class*="st-key-active_sheet_fav"] button[aria-pressed="true"], [class*="st-key-active_sheet_fav"] button[kind="pillsActive"]').count() == 0, "and the row is left with nothing held down, so it can be tapped again")
    pg.locator(PILL).nth(1).click(); settle(pg, 3.5)
    ok(sheet(pg) == third, "the other favorite opens the other sheet")
    star(pg).click(); settle(pg, 3)
    ok(favs().get("pages") == [1] and len(row(pg)) == 1, "unstarring takes it off")
    ok(broken(pg) == 0, "nothing faulted")

    # a re-issued set: the favorite follows its sheet number to a new page
    number = label1.split(" - ")[0]
    idx = rows("projects")[0].get("drawing_index") or {}
    other = next(k for k, v in idx.items() if not str(v).startswith(number))
    put("favorites", {list(db()["favorites"])[0]: dict(favs(), sig="an-older-set", pages=[int(other)], numbers={other: number})})
    reload_saved(pg); page_(pg, "Drawings", "Plan Room")
    ok(len(row(pg)) == 1 and row(pg)[0].startswith("★ " + number), f"after the set changes, a favorite is found again by its sheet number ({row(pg)})")
    ok(favs().get("pages") == [1] and favs().get("sig") == sig, "and is saved against the new set")
    b.close()
print("ALL OK" if not bad else f"FAILED {bad}", bad)
