"""The drawing viewer -- the primary surface of the app.

Pan, zoom, scale and measure all run client-side in a custom component
(sp_viewer_component/index.html). Streamlit reruns the whole script on every
interaction, so anything interactive on the sheet has to live in the browser;
Python hands over the sheet image plus its physical size and gets the markup
back whenever it changes.

Everything stored about a measurement is in PAPER INCHES plus a scale factor,
so Python can recompute every figure itself for the log and the exports --
the numbers in a CSV never depend on what a browser displayed.
"""
import html
import json
import math
import os
import re
import time
from datetime import datetime

import streamlit as st
import streamlit.components.v1 as components

import sp_ai as ai
import sp_analysis as analysis
import sp_compat as compat
import sp_firebase as firebase
import sp_match as match
import sp_plan as plans
from sp_config import COL_MARKUPS, TRACK_LAYERS

_plan_viewer = components.declare_component(
    "sp_plan_viewer",
    path=os.path.join(os.path.dirname(os.path.abspath(__file__)), "sp_viewer_component"),
)

TYPES = {"len": ("Length", "LF"), "path": ("Run", "LF"), "area": ("Area", "SF"),
         "count": ("Count", "EA")}


# ------------------------------------------------------------ measurements

def fmt_feet_inches(inches, k=48):
    """12'-6 1/2". Rounded no finer than the drawing supports (matches the
    viewer): 1/8" on large-scale details, 1/2" on plans, 1" on site plans."""
    step = 0.125 if k <= 16 else (0.5 if k <= 64 else 1.0)
    r = round(inches / step) * step
    ft = int(math.floor(r / 12 + 1e-9))
    rem = r - ft * 12
    if rem >= 12 - 1e-9:
        ft, rem = ft + 1, 0.0
    whole = int(math.floor(rem + 1e-9))
    frac = rem - whole
    f = ""
    if frac > 1e-6:
        n, d = round(frac * 8), 8
        while n % 2 == 0 and d > 1:
            n, d = n // 2, d // 2
        f = f" {n}/{d}"
    return f"{ft}'-{whole}{f}\""


def _poly_area(pts):
    return abs(sum(pts[i][0] * pts[(i + 1) % len(pts)][1]
                   - pts[(i + 1) % len(pts)][0] * pts[i][1]
                   for i in range(len(pts)))) / 2


def quantity(item):
    """(quantity, unit, detail) for one measurement, from its stored points."""
    pts, k, kind = item.get("pts") or [], float(item.get("k") or 0), item.get("type")
    if kind == "count":
        return float(len(pts)), "EA", ""
    seg = lambda a, b: math.hypot(a[0] - b[0], a[1] - b[1])
    run = sum(seg(pts[i - 1], pts[i]) for i in range(1, len(pts)))
    if kind == "area":
        closed = run + (seg(pts[-1], pts[0]) if len(pts) > 2 else 0)
        holes = item.get("holes") or []
        net = max(0.0, _poly_area(pts) - sum(_poly_area(h) for h in holes))
        detail = f"perimeter {fmt_feet_inches(closed * k, k)}"
        if holes:
            detail += (f"; gross {_poly_area(pts) * k * k / 144.0:,.1f} SF less "
                       f"{len(holes)} cutout{'s' if len(holes) != 1 else ''}")
        return net * k * k / 144.0, "SF", detail
    return run * k / 12.0, "LF", fmt_feet_inches(run * k, k)


def wall_area(item):
    """(square feet, detail) for a length or run that has a height, else None."""
    h = float(item.get("h") or 0)
    if item.get("type") not in ("len", "path") or h <= 0:
        return None
    lf, _, _ = quantity(item)
    return lf * h / 12.0, f"{lf:,.1f} LF x {fmt_feet_inches(h, 48)} high"


def _clean_state(state):
    """Never trust what comes back from the browser with the data model."""
    state = state if isinstance(state, dict) else {}
    out = {"scale": None, "items": [], "track": [], "mk": []}
    # Markups: a cloud or an arrow is two points, a note is one. No scale, no
    # quantity -- they are never part of a takeoff.
    for m in (state.get("mk") or [])[:300]:
        try:
            kind = m.get("t")
            if kind not in ("cloud", "arrow", "text"):
                continue
            pts = [[round(float(q[0]), 3), round(float(q[1]), 3)] for q in m["pts"][:2]]
            text = " ".join(str(m.get("text") or "").split())[:90]
            if len(pts) < (1 if kind == "text" else 2) or (kind == "text" and not text):
                continue
            clean = {"id": str(m.get("id", ""))[:24], "t": kind, "pts": pts, "d": str(m.get("d") or "")[:10]}
            if text:
                clean["text"] = text
            if str(m.get("by") or "").strip():
                clean["by"] = str(m["by"])[:40]
            out["mk"].append(clean)
        except (TypeError, ValueError, KeyError, AttributeError, IndexError):
            continue
    # Tracked progress: a point, a layer, a stage, and the date each stage was
    # reached. A stage beyond the layer's last, or a date for a stage not yet
    # reached, is dropped rather than believed.
    stages = {L["id"]: len(L["stages"]) for L in TRACK_LAYERS}
    runs = {L["id"] for L in TRACK_LAYERS if L.get("kind") in ("run", "area")}
    areas = {L["id"] for L in TRACK_LAYERS if L.get("kind") == "area"}
    rooms = {L["id"] for L in TRACK_LAYERS if L.get("role") == "room"}
    typed = {L["id"]: {k["id"] for k in L["types"]} for L in TRACK_LAYERS if L.get("types")}
    for t in (state.get("track") or [])[:2000]:
        try:
            if t.get("l") not in stages:
                continue
            stage = max(0, min(int(t.get("s") or 0), stages[t["l"]]))
            dates = {str(int(k)): str(v)[:10] for k, v in (t.get("ts") or {}).items()
                     if 1 <= int(k) <= stage}
            clean = {"id": str(t.get("id", ""))[:24], "l": t["l"], "s": stage, "ts": dates}
            who = {str(int(k)): str(v)[:40] for k, v in (t.get("by") or {}).items()
                   if 1 <= int(k) <= stage and str(v).strip()}
            if who:
                clean["by"] = who                # who tapped it to each stage
            if t.get("open"):
                clean["open"] = int(t["open"])   # covered with this many things still open
            if t["l"] in runs:
                # a run or an area: its outline, and the scale it was drawn at
                # (as measurements keep theirs). A room needs no scale.
                pts = [[round(float(q[0]), 3), round(float(q[1]), 3)] for q in t["pts"][:200]]
                k = float(t.get("k") or 0)
                if len(pts) < (3 if t["l"] in areas else 2) or (k <= 0 and t["l"] not in rooms):
                    continue
                clean.update(pts=pts, k=max(0.0, k))
                if t["l"] in rooms:
                    clean["name"] = " ".join(str(t.get("name") or "Room").split())[:60]
                kinds = typed.get(t["l"])
                if kinds:
                    # which finish this outline is; an unknown one is kept as "other", named
                    f = t.get("f") if t.get("f") in kinds else "other"
                    clean["f"] = f
                    if f == "other":
                        clean["fn"] = " ".join(str(t.get("fn") or "Other").split())[:40]
                    if str(t.get("tag") or "").strip():
                        clean["tag"] = " ".join(str(t["tag"]).split())[:60]
            else:
                clean.update(x=round(float(t["x"]), 3), y=round(float(t["y"]), 3))
            out["track"].append(clean)
        except (TypeError, ValueError, KeyError, AttributeError, IndexError):
            continue
    sc = state.get("scale")
    try:
        if isinstance(sc, dict) and 0.5 <= float(sc.get("k", 0)) <= 10000:
            out["scale"] = {"k": float(sc["k"]), "label": str(sc.get("label", ""))[:40],
                            "source": str(sc.get("source", "preset"))[:12]}
    except (TypeError, ValueError):
        pass
    for it in (state.get("items") or [])[:400]:
        try:
            if it.get("type") not in TYPES:
                continue
            pts = [[round(float(p[0]), 4), round(float(p[1]), 4)] for p in it["pts"][:400]]
            k = float(it.get("k") or 0)
            if not pts or (it["type"] != "count" and k <= 0):
                continue
            clean = {"id": str(it.get("id", ""))[:24], "type": it["type"],
                     "name": str(it.get("name", ""))[:40], "pts": pts, "k": k}
            if it["type"] == "area" and it.get("holes"):
                holes = [[[round(float(p[0]), 4), round(float(p[1]), 4)] for p in h[:200]]
                         for h in it["holes"][:40] if len(h) >= 3]
                if holes:
                    clean["holes"] = holes
            if it["type"] in ("len", "path") and 0 < float(it.get("h") or 0) < 2400:
                clean["h"] = float(it["h"])
            out["items"].append(clean)
        except (TypeError, ValueError, KeyError, IndexError, AttributeError):
            continue
    return out


def _doc_id(pid, sig, page):
    """One document per sheet PER DRAWING SET. The set is part of the name so
    that marking up page 3 of a new set can't overwrite page 3 of the old one
    (it used to: the name was only project + page)."""
    tag = re.sub(r"[^A-Za-z0-9]", "", str(sig or ""))[:14]
    return f"{pid}_{tag}_{int(page)}" if tag else f"{pid}_{int(page)}"


def _markups(pid, sig):
    """{page: state} for the project, loaded once per session."""
    cache = st.session_state.setdefault("_markups", {})
    if cache.get("_for") != (pid, sig):
        cache.clear()
        cache["_for"] = (pid, sig)
        newest = {}
        for doc in firebase.doc_list(COL_MARKUPS, where=("project_id", "==", pid), limit=2000):
            # Markups belong to a specific drawing set. After a re-issue the
            # same page number is a different sheet, so old ones stay behind.
            if doc.get("sig") and sig and doc["sig"] != sig:
                continue
            try:
                page = int(doc["page"])
            except (TypeError, ValueError, KeyError):
                continue
            # A sheet saved under the old naming may still have its old
            # document beside the new one; the later save is the truth.
            if page not in newest or str(doc.get("updated", "")) > str(newest[page].get("updated", "")):
                newest[page] = doc
        for page, doc in newest.items():
            try:
                cache[page] = _clean_state(json.loads(doc.get("state_json") or "{}"))
            except (TypeError, ValueError):
                continue
    return cache


def _save_markup(pid, sig, page, state):
    state = _clean_state(state)
    _markups(pid, sig)[int(page)] = state
    # One JSON string: Firestore rejects arrays of arrays, which is what a
    # list of points is.
    ok = firebase.doc_set(COL_MARKUPS, _doc_id(pid, sig, page), {
        "project_id": pid, "page": int(page), "sig": sig,
        "state_json": json.dumps(state, separators=(",", ":")),
        "updated": datetime.now().isoformat(),
    })
    return "cloud" if ok else ("lost" if firebase.is_live() else "session")


def run_feet(t):
    """Length of a tracked run in feet: paper inches along it, times its scale."""
    pts = t.get("pts") or []
    inches = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:]))
    return inches * float(t.get("k") or 0) / 12.0


def area_sf(t):
    """Size of a tracked area in square feet (shoelace, then the scale squared)."""
    pts = t.get("pts") or []
    twice = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1]))
    return abs(twice) / 2.0 * float(t.get("k") or 0) ** 2 / 144.0


def inside(point, pts):
    """Is a point (paper inches) inside an outline?"""
    x, y, hit = point[0], point[1], False
    for a, b in zip(pts, pts[1:] + pts[:1]):
        if (a[1] > y) != (b[1] > y) and x < (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + a[0]:
            hit = not hit
    return hit


def anchor(t):
    """One point that stands for a tracked item: where it is, for deciding which room it is in."""
    pts = t.get("pts")
    if not pts:
        return [t["x"], t["y"]]
    if len(pts) == 2:
        return [(pts[0][0] + pts[1][0]) / 2, (pts[0][1] + pts[1][1]) / 2]
    return [sum(q[0] for q in pts) / len(pts), sum(q[1] for q in pts) / len(pts)]


def advance_markers(pid, sig, layer, from_stage, day_iso, pages=None, only_ids=None):
    """Move every marker of a layer that sits at one stage on to the next,
    on the given sheets (all sheets if None). -> (how many, save status).

    Used when something off the drawing settles a stage for a whole area at
    once -- an inspection passing. The viewer is told its copy of the open
    sheet is stale (_state_rev), or its next save would put the old stages
    straight back.
    """
    moved, status = 0, "cloud"
    order = ["cloud", "session", "lost"]
    for page, state in list(_markups(pid, sig).items()):
        if not isinstance(page, int) or (pages and page not in pages):
            continue
        hit = [t for t in state.get("track") or [] if t["l"] == layer and t["s"] == from_stage
               and (only_ids is None or t.get("id") in only_ids)]
        if not hit:
            continue
        for t in hit:
            t["s"] = from_stage + 1
            t.setdefault("ts", {})[str(from_stage + 1)] = day_iso
        moved += len(hit)
        got = _save_markup(pid, sig, page, state)
        status = got if order.index(got) > order.index(status) else status
    if moved:
        st.session_state["_state_rev"] = st.session_state.get("_state_rev", 0) + 1
    return moved, status


def measurement_rows(pid, sig, drawing_index):
    rows = []
    for page, state in sorted((k, v) for k, v in _markups(pid, sig).items() if k != "_for"):
        sheet = drawing_index.get(str(page), f"Page {page}")
        for it in state.get("items", []):
            qty, unit, detail = quantity(it)
            scale = ""
            if it["type"] != "count":
                sc = state.get("scale") or {}
                scale = sc.get("label", "") if abs(float(sc.get("k", 0)) - it["k"]) < 1e-6 \
                    else f"1\" = {fmt_feet_inches(it['k'], 8)}"
            rows.append({"page": page, "id": it["id"], "Sheet": sheet, "Name": it["name"],
                         "Type": TYPES[it["type"]][0], "Qty": round(qty, 2), "Unit": unit,
                         "Detail": detail, "Scale": scale})
            wall = wall_area(it)
            if wall:
                rows.append({"page": page, "id": it["id"] + ":wall", "Sheet": sheet,
                             "Name": f"{it['name']} wall", "Type": "Wall area",
                             "Qty": round(wall[0], 2), "Unit": "SF", "Detail": wall[1],
                             "Scale": scale})
    return rows


# ------------------------------------------------------------------ viewer

def sheet_number(name):
    """'A-101 - FLOOR PLAN' -> 'A101'. '' when there's no number to speak of."""
    m = re.match(r"\s*([A-Za-z]{1,3}[\s\-.]?\d[0-9A-Za-z.\-]*)", str(name or ""))
    norm = re.sub(r"[^A-Z0-9]", "", m.group(1).upper()) if m else ""
    ok = 2 <= len(norm) <= 9
    return norm if ok else ""


_VIEW_ID = re.compile(r"[A-Z]?\d{1,2}[A-Z]?|[A-Z]")


def _norm(text):
    return re.sub(r"[^A-Z0-9]", "", str(text).upper())


def _stacked(upper, lower, reach=1.3):
    """True when `upper` sits directly on top of `lower` -- the two halves of
    a marker bubble. Words are (text, x, y, w, h), y measured downward.
    `reach` is the largest gap allowed, in text heights."""
    _, ux, uy, uw, uh = upper
    _, lx, ly, lw, lh = lower
    gap = ly - (uy + uh)
    aligned = abs((ux + uw / 2) - (lx + lw / 2)) <= max(max(lw, uw) * 0.6, 0.14)
    return aligned and -0.35 * lh <= gap <= reach * lh + 0.07


def _beside(a, b):
    """True when `a` is immediately left of `b` on the same line."""
    _, ax, ay, aw, ah = a
    _, bx, by, bw, bh = b
    gap = bx - (ax + aw)
    level = abs((ay + ah / 2) - (by + bh / 2)) <= 0.6 * max(ah, bh)
    return level and -0.2 * bh <= gap <= 2.5 * bh + 0.08 and 0.6 <= ah / max(bh, 1e-6) <= 1.7


def _token(text):
    """A word as it is compared: upper case, typographic quotes straightened,
    punctuation trimmed from the ends (but not the feet and inch marks)."""
    t = str(text).upper().translate(str.maketrans({"\u2019": "'", "\u2032": "'", "\u2018": "'",
                                                   "\u201d": '"', "\u2033": '"', "\u201c": '"',
                                                   "\u2013": "-", "\u2014": "-", "\u00d7": "X"}))
    return re.sub(r"^[^\w'\"]+|[^\w'\"]+$", "", t)


def _quote_hits(file_bytes, page_num, quote, exact_only=False):
    """(words, [(index, length)]) for a quoted phrase in a sheet's text."""
    want = [t for t in (_token(w) for w in str(quote).split()) if t]
    if not want:
        return [], []
    words = ai.page_text(file_bytes, page_num)
    if not words:
        return [], []
    have = [_token(w[0]) for w in words]

    def runs(seq):
        n, first, hits = len(seq), seq[0], []
        for i in range(len(have) - n + 1):
            if have[i] == first and have[i:i + n] == seq:
                hits.append((i, n))
        return hits

    hits = runs(want)
    if not hits and not exact_only and len(want) > 4:
        hits = runs(want[:4])                      # the quote ran on past a line break
    if not hits and not exact_only:
        # Fall back to the single most specific token -- a tag or a dimension
        distinct = sorted((t for t in want if any(c.isdigit() for c in t) and len(t) >= 3),
                          key=len, reverse=True)
        if distinct:
            hits = runs([distinct[0]])
    return words, hits


def _span_box(words, i, n):
    span = words[i:i + n]
    x0, y0 = min(w[1] for w in span), min(w[2] for w in span)
    x1, y1 = max(w[1] + w[3] for w in span), max(w[2] + w[4] for w in span)
    return round(x0, 3), round(y0, 3), round(x1 - x0, 3), round(y1 - y0, 3)


def find_quote(file_bytes, page_num, quote):
    """Where a quoted phrase is printed on a sheet: (x, y, w, h, matches) in
    inches, or None when the sheet's text doesn't contain it.

    This is the check on the AI. An answer that quotes "WIC-1" either has
    that text on the sheet or it doesn't; when it doesn't, the answer is
    shown as unverified instead of being trusted.
    """
    words, hits = _quote_hits(file_bytes, page_num, quote)
    if not hits:
        return None
    return _span_box(words, *hits[0]) + (len(hits),)


def find_all(file_bytes, page_num, quote, limit=40):
    """Every place a tag is printed on a sheet: [[x, y, w, h], ...] in inches.

    Exact matches only. A tag like GB-1 is drawn once per grab bar, so each
    occurrence is a place on the wall -- but a loose match would scatter
    marks over unrelated text, which is worse than no mark.
    """
    words, hits = _quote_hits(file_bytes, page_num, quote, exact_only=True)
    return [list(_span_box(words, i, n)) for i, n in hits[:limit]]


def page_for(sheet_name, drawing_index):
    """The page a sheet name refers to, by full name or by sheet number."""
    name = str(sheet_name or "").strip()
    for k, v in drawing_index.items():
        if str(v).strip().upper() == name.upper():
            return int(k)
    want = sheet_number(name)
    if want:
        for k, v in drawing_index.items():
            if sheet_number(v) == want:
                return int(k)
    return None


def locate_evidence(file_bytes, evidence, drawing_index):
    """[{sheet, quote}] -> [{page, label, quote, found, x, y, w, h, matches}].
    An item whose sheet can't be identified is dropped; one whose quote
    isn't on its sheet is kept with found=False so it can be flagged."""
    by_name = {str(v).strip().upper(): int(k) for k, v in drawing_index.items()}
    by_number = {}
    for k, v in drawing_index.items():
        n = sheet_number(v)
        if n:
            by_number.setdefault(n, int(k))
    out = []
    for e in evidence or []:
        name = str(e.get("sheet", "")).strip()
        page = by_name.get(name.upper()) or by_number.get(sheet_number(name))
        if not page:
            continue
        item = {"page": page, "label": str(drawing_index.get(str(page), name)),
                "quote": str(e.get("quote", ""))[:90], "found": False}
        try:
            hit = find_quote(file_bytes, page, item["quote"])
        except Exception:
            hit = None
        if hit:
            item.update(found=True, x=hit[0], y=hit[1], w=hit[2], h=hit[3], matches=hit[4])
        out.append(item)
    return out


def show_evidence(item, label=None, more=None):
    """Open the sheet at the quoted text and box it. `label` is what the box
    is captioned with (default: "FROM THE ANSWER"). `more`: other boxes to
    draw on the same sheet (every other place a searched word is printed)."""
    cur = st.session_state.get("active_sheet")
    if cur and cur != item["page"]:
        trail = st.session_state.setdefault("sheet_trail", [])
        trail.append(int(cur))
        del trail[:-12]
    st.session_state.active_sheet = int(item["page"])
    st.session_state._focus = {
        "page": int(item["page"]), "view": "", "missing": False, "id": int(time.time() * 1000),
        "x": item["x"] + item["w"] / 2, "y": item["y"] + item["h"] / 2,
        "box": [item["x"], item["y"], item["w"], item["h"]], "span": 9.0, "center": True,
        "note": item["quote"], "tag": label or "", "more": [list(b) for b in (more or [])[:200]]}
    st.session_state._clear_disc = True
    st.session_state._goto_tab = "Plan Room"


_CELL = 0.6     # inches; a marker's parts are always closer together than this


def _grid(words):
    """Bucket words by position so 'what is next to this word' looks at a
    handful of neighbours instead of every word on the sheet. A busy sheet
    has ten thousand words; comparing each marker against all of them on
    every click is what this replaces."""
    g = {}
    for w in words:
        g.setdefault((int((w[1] + w[3] / 2) // _CELL), int((w[2] + w[4] / 2) // _CELL)), []).append(w)
    return g


def _around(grid, word):
    cx, cy = int((word[1] + word[3] / 2) // _CELL), int((word[2] + word[4] / 2) // _CELL)
    for i in (cx - 1, cx, cx + 1):
        for j in (cy - 1, cy, cy + 1):
            yield from grid.get((i, j), ())


@st.cache_data(show_spinner=False, max_entries=400)
def _view_titles(key, page_num, own, _file_bytes):
    """{view: (x, y, score, has_scale)} -- every view title on a sheet,
    worked out ONCE per sheet and kept."""
    words = ai.page_words(_file_bytes, page_num)
    if not words:
        return {}
    heights = sorted(w[4] for w in words)
    median = heights[len(heights) // 2] or 0.1
    # Scales, banded by height on the sheet, so each candidate checks only
    # the few printed near its own line.
    bands = {}
    for w in words:
        if w[0] == "=" or w[0].upper().startswith("SCALE"):
            bands.setdefault(int(w[2]), []).append(w)
    own_grid = _grid([w for w in words if own and _norm(w[0].split("/")[-1]) == own])

    def scale_near(x, y):
        for band in range(int(y - 0.4), int(y + 1.4) + 1):
            for sc in bands.get(band, ()):
                if -0.5 <= sc[1] - x <= 9.0 and -0.4 <= sc[2] - y <= 1.4:
                    return True
        return False

    best = {}
    for cand in words:
        text, x, y, w, h = cand
        up = text.upper()
        view, score = None, 0.0
        if _VIEW_ID.fullmatch(up.strip(".:")):
            view = up.strip(".:")
        elif own and "/" in up:                         # a title written "3/A-501"
            left, _, right = up.partition("/")
            if _norm(right) == own and _VIEW_ID.fullmatch(left.strip(" .:")):
                view, score = left.strip(" .:"), 3.0
        if not view:
            continue
        if any(_stacked(cand, o) for o in _around(own_grid, cand)):
            score += 3.0
        has_scale = scale_near(x, y)
        if has_scale:
            score += 2.0
        score += min(2.0, max(0.0, h / median - 1.0))
        # Two tables: the best title outright, and the best that has a scale
        for slot, ok in ((view, True), (view + "|scale", has_scale)):
            if ok and score > best.get(slot, (0, 0, 0.0))[2]:
                best[slot] = (round(x + w / 2, 3), round(y + h / 2, 3), score)
    return best


def find_view(file_bytes, page_num, view, drawing_index, need_scale=False):
    """Where view `view` is drawn on a sheet: (x, y) of its title, in inches.

    A view's title is the one place its number appears alongside the things a
    title has -- the sheet's own number under it (the title bubble), a scale
    beside it, lettering larger than the notes. A bare number with none of
    those is a dimension or a keynote, and is not accepted: landing
    confidently on the wrong view is worse than landing on the sheet.

    A scale counts whether it is labelled (SCALE: 1/4" = 1'-0") or, as Revit
    prints it, bare (1/4" = 1'-0") -- the "=" is the tell either way.
    need_scale=True accepts only a title with a scale beside it: the one thing
    a title has that a marker pointing at it does not.
    """
    view = str(view or "").upper().strip(" .:")
    if not view:
        return None
    own = sheet_number(drawing_index.get(str(page_num)))
    titles = _view_titles(ai.doc_key(file_bytes), int(page_num), own, file_bytes)
    hit = titles.get(view + "|scale" if need_scale else view)
    if not hit or hit[2] < 2.0:
        return None
    return hit[0], hit[1]


_ALIKE = str.maketrans({"O": "0", "Q": "0", "D": "0", "I": "1", "L": "1", "Z": "2", "B": "8", "G": "6"})


def _canon(text):
    """A sheet number with the letters and digits that get mistaken for each
    other when read from a picture made the same."""
    return _norm(str(text).upper().replace("$", "S").replace("\u00a7", "S")).translate(_ALIKE)


def _loose(numbers):
    """{loose form: page}, leaving out any loose form two sheets share."""
    out, clash = {}, set()
    for n, page in numbers.items():
        c = _canon(n)
        if c in out and out[c] != page:
            clash.add(c)
        out[c] = page
    return {c: p for c, p in out.items() if c not in clash and len(c) >= 2}


_HEAD = re.compile(r"[A-Z$]{1,3}[-.\u2013\u2014]")
_TAIL = re.compile(r"\d{2,3}[A-Z]?")


def _rejoined(words):
    """Sheet numbers that a picture-read sheet gave back in two pieces
    ('A-' then '100'), put back together as one word each."""
    heads = [w for w in words if _HEAD.fullmatch(w[0].upper())]
    if not heads:
        return []
    tails = [w for w in words if _TAIL.fullmatch(w[0].upper())]
    out = []
    for a in heads:
        for b in tails:
            gap = b[1] - (a[1] + a[3])
            if -0.02 <= gap <= 1.2 * a[4] and abs(b[2] - a[2]) <= 0.5 * a[4] \
                    and 0.6 <= b[4] / max(a[4], 1e-6) <= 1.6:
                out.append((a[0].replace("\u2013", "-").replace("\u2014", "-") + b[0], a[1], min(a[2], b[2]),
                            b[1] + b[3] - a[1], max(a[4], b[4])))
                break
    return out


@st.cache_data(show_spinner=False, max_entries=400)
def _sheet_links(key, page_num, index_key, _file_bytes, _drawing_index, _numbers, read=0):
    drawing_index, numbers = _drawing_index, _numbers
    words = ai.page_words(_file_bytes, page_num)
    here = int(page_num)
    ids = _grid([w for w in words if _VIEW_ID.fullmatch(w[0].upper().strip(".:"))])
    links, seen, orphans = [], set(), {}

    def add(x, y, w, h, target, view):
        spot = (round(x, 1), round(y, 1), target, view)
        if spot in seen or len(links) >= 500:
            return
        seen.add(spot)
        name = str(drawing_index.get(str(target), ""))[:40]
        links.append({"x": round(x, 3), "y": round(y, 3), "w": round(w, 3), "h": round(h, 3),
                      "page": target, "view": view,
                      "label": f"{view} / {name}" if view else name})

    # A sheet read from a picture (sp_ocr) can have an S come back as $ or an O
    # as 0, so on those sheets only a reference is also matched loosely -- and
    # only when the loose form points at exactly one sheet.
    loose = _loose(numbers) if ai.was_read(_file_bytes, page_num) else {}

    def which(part):
        n = _norm(part)
        if n in numbers:
            return numbers[n]
        return loose.get(_canon(part)) if loose else None

    if loose:
        words = list(words) + _rejoined(words)

    for word in words:
        text, x, y, w, h = word
        up = text.upper()
        if loose:
            up = up.replace("$", "S").replace("\u00a7", "S")
        if not any(ch.isdigit() for ch in up) or len(up) < 2:
            continue                                    # can't be a sheet number
        parts = re.split(r"[/\\,;()]", up)
        hit = next((i for i in range(len(parts) - 1, -1, -1) if which(parts[i]) is not None), None)
        if hit is None:
            # Looks like a sheet number, sits under a view number like a
            # marker does, and matches no sheet we know: say so.
            # (Not on a sheet read from a picture: a misread there looks just like one.)
            if not loose and _SHEET_SHAPE.fullmatch(up) and \
                    any(v is not word and _stacked(v, word) for v in _around(ids, word)):
                orphans[up] = orphans.get(up, 0) + 1
            continue
        target = which(parts[hit])

        view = ""
        if hit > 0 and _VIEW_ID.fullmatch(parts[hit - 1].strip(" .:")):
            view = parts[hit - 1].strip(" .:")                    # "3/A-501"
        box = [x, y, x + w, y + h]
        nearby = list(_around(ids, word))
        used = None
        if not view:
            top = next((v for v in nearby if v is not word and _stacked(v, word)), None)
            if top:                                               # bubble: 3 over A-501
                view = top[0].upper().strip(".:")
                used = top
                box = [min(box[0], top[1]), min(box[1], top[2]),
                       max(box[2], top[1] + top[3]), max(box[3], top[2] + top[4])]
        if target == here:
            # A view on this same sheet: link only to a title we can tell is
            # a title, and never from that title to itself.
            spot = find_view(_file_bytes, here, view, drawing_index, need_scale=True) \
                if view else None
            pad = 0.45
            if not spot or (box[0] - pad <= spot[0] <= box[2] + pad
                            and box[1] - pad <= spot[1] <= box[3] + pad):
                continue
            add(box[0], box[1], box[2] - box[0], box[3] - box[1], target, view)
            continue
        add(box[0], box[1], box[2] - box[0], box[3] - box[1], target, view)

        # Interior-elevation marker: more view numbers around the sheet number.
        # They sit in the points around the circle, a little further out than
        # the halves of a bubble, lettered at about the sheet number's size.
        for v in nearby:
            if v is word or v is used:
                continue
            similar = 0.6 <= v[4] / max(h, 1e-6) <= 1.7
            if _beside(v, word) or _beside(word, v) or \
                    (similar and (_stacked(word, v, 2.5) or _stacked(v, word, 2.5))):
                # padded: a single digit is a very small thing to click
                add(v[1] - 0.04, v[2] - 0.03, v[3] + 0.08, v[4] + 0.06, target,
                    v[0].upper().strip(".:"))
    return links, sorted(orphans.items(), key=lambda kv: -kv[1])[:6]


_SHEET_SHAPE = re.compile(r"[A-Z]{1,3}[-.]?\d{1,3}(?:\.\d{1,2})?[A-Z]?")


def sheet_links(file_bytes, page_num, drawing_index):
    """Every place on this sheet that points at another sheet, as click-throughs.

    A section, elevation or detail marker is two things: WHICH VIEW (the
    number or letter on top) and WHICH SHEET (the number underneath). Both are
    read, so a link carries the view as well as the sheet:
      - "3/A-501" written in a note
      - a bubble with 3 stacked over A-501
      - an interior-elevation marker: A-401 in the middle with view numbers
        left, right and below it -- each number is its own link
    A bare "SEE A-501" still links to the sheet. Vector PDFs only.

    SAME-SHEET VIEWS: an enlarged plan and the sections cut through it are
    very often on one sheet, so a marker reading 2 over A131 on sheet A131 is
    a real link -- to another part of the page. The catch is that the
    section's own TITLE is drawn the same way (2 over A131), and so is the
    marker at the other end of the cut line. So a same-sheet link is only
    made when that view's title can be told apart by the scale printed with
    it, and never from the title to itself.

    Returns (links, orphans): orphans are sheet numbers that markers point at
    but that aren't in the sheet index, which is worth knowing about.
    """
    numbers = {}
    for k, name in drawing_index.items():
        n = sheet_number(name)
        if n:
            numbers.setdefault(n, int(k))
    if len(numbers) < 2:
        return [], []
    # Worked out once per sheet and kept. This runs on every click anywhere in
    # the app, so it has to cost nothing after the first time.
    index_key = hash(tuple(sorted(drawing_index.items())))     # a rename re-links the sheet
    return _sheet_links(ai.doc_key(file_bytes), int(page_num), index_key,
                        file_bytes, drawing_index, numbers, read=ai.read_stamp(file_bytes, page_num))


def render(proj, file_bytes, page_num, sheet_label, drawing_index=None, pins=None, marks=None,
           track=None, height=760):
    """Draw the viewer for one sheet and persist whatever it sends back."""
    pid, sig = proj["id"], proj.get("pdf_sig", "")
    try:
        sheet = ai.page_pieces(file_bytes, page_num)
        w_in, h_in = ai.page_inches(file_bytes, page_num)
    except Exception as e:
        st.error(f"Couldn't render this sheet: {e}")
        return

    index = drawing_index or {}
    sheet_key = f"{ai.doc_key(file_bytes)}:{page_num}"
    found = st.session_state.get("_scales", {}).get(sheet_key)

    # Where to land on this sheet, if a marker brought us here
    focus = st.session_state.get("_focus")
    focus = focus if focus and focus.get("page") == int(page_num) else None

    # The sheet open alongside, if any
    ref_args, ref = None, st.session_state.get("_ref")
    if ref and str(ref.get("page")) in index:
        try:
            r_w, r_h = ai.page_inches(file_bytes, ref["page"])
            ref_args = {"sheet": ai.page_pieces(file_bytes, ref["page"]),
                        "label": str(index.get(str(ref["page"]), "")), "page": ref["page"],
                        "page_w_in": r_w, "page_h_in": r_h, "focus": ref.get("focus"),
                        "id": ref.get("id")}
        except Exception:
            ref_args = None

    # A sheet asked for by the second window (see "the pane as a window of its
    # own" in the viewer). Its pictures are heavy, so they ride along only
    # until the viewer says it has passed them on.
    pop_args, pop = None, st.session_state.get("_pop_send")
    if pop and str(pop.get("page")) in index:
        try:
            pop_args = {"sheet": ai.page_pieces(file_bytes, pop["page"]), "page": pop["page"],
                        "label": str(index.get(str(pop["page"]), "")), "id": pop.get("id")}
        except Exception:
            st.session_state.pop("_pop_send", None)

    links, orphans = sheet_links(file_bytes, page_num, index)
    st.session_state._link_orphans = orphans

    event = _plan_viewer(
        sheet=sheet,
        sheet_key=sheet_key, page=int(page_num), label=sheet_label,
        page_w_in=w_in, page_h_in=h_in, height=height,
        state=_markups(pid, sig).get(int(page_num)) or {"scale": None, "items": [], "track": []},
        track_layers=TRACK_LAYERS, found=st.session_state.get("_track_found"),
        state_rev=st.session_state.get("_state_rev", 0),
        cover_gate=(track or {}).get("gate") or [], photo_ids=(track or {}).get("photo_ids") or [],
        scales_found=(found or {}).get("scales"), scales_note=(found or {}).get("note", ""),
        scales_for=sheet_key if found else None, can_read_scales=plans.has_ai(),
        links=links, nav=st.session_state.get("_sheet_nav") or [],
        all_sheets=st.session_state.get("_sheet_all") or [], pop=pop_args,
        focus=focus, ref=ref_args, pins=pins or [], marks=marks or [],
        chrome=st.session_state.get("_viewer_chrome", 262),
        key="plan_viewer", default=None,
    )

    if not isinstance(event, dict) or event.get("seq") == st.session_state.get("_viewer_seq"):
        return
    st.session_state._viewer_seq = event.get("seq")
    try:
        ev_page = int(event.get("page"))
    except (TypeError, ValueError):
        return
    # The viewer's last message outlives a change of drawing set (Streamlit
    # keeps it, and switching sets clears the record of having handled it).
    # A message about another document must never be saved onto this one.
    if str(event.get("sheet_key") or "").rsplit(":", 1)[0] != ai.doc_key(file_bytes):
        return
    status = _save_markup(pid, sig, ev_page, event.get("state"))
    st.session_state._markup_save = status

    # Punch pins: hand off to the punch list's dialog, opened later this run
    if event.get("type") == "punch_new" and event.get("sheet_key") == sheet_key:
        try:
            st.session_state._punch_req = {"new": True, "page": ev_page,
                                           "x": float(event["x"]), "y": float(event["y"])}
        except (KeyError, TypeError, ValueError):
            pass
        return
    if event.get("type") == "punch_open":
        st.session_state._punch_req = {"id": str(event.get("id"))}
        return

    if event.get("type") in ("ref_pick", "pop_pick") and event.get("sheet_key") == sheet_key:
        # A sheet chosen from the pane's own list (any sheet, this one
        # included), or from the list in the second window.
        try:
            target = int(event.get("to"))
        except (TypeError, ValueError):
            return
        if str(target) not in index:
            return
        if event["type"] == "ref_pick":
            st.session_state._ref = {"page": target, "focus": None, "id": event.get("seq")}
        else:
            st.session_state._pop_send = {"page": target, "id": event.get("seq")}
        st.rerun()

    if event.get("type") == "pop_ack":
        if (st.session_state.get("_pop_send") or {}).get("id") == event.get("id"):
            st.session_state.pop("_pop_send", None)
            st.rerun()          # so the next runs stop carrying that sheet
        return

    if event.get("type") == "ref_close":
        st.session_state.pop("_ref", None)
        st.rerun()

    if event.get("type") == "goto" and event.get("sheet_key") == sheet_key:
        try:
            target = int(event.get("to"))
        except (TypeError, ValueError):
            return
        if str(target) not in index:
            return
        view = str(event.get("view") or "")[:6]
        spot = find_view(file_bytes, target, view, index) if view else None
        landing = {"page": target, "view": view, "id": event.get("seq"),
                   "missing": bool(view) and spot is None}
        if spot:
            landing.update(x=spot[0], y=spot[1])
        if event.get("split"):
            st.session_state._ref = {"page": target, "focus": landing, "id": event.get("seq")}
        else:
            if target != int(page_num):
                trail = st.session_state.setdefault("sheet_trail", [])
                trail.append(int(page_num))
                del trail[:-12]
            st.session_state.active_sheet = target
            st.session_state._focus = landing
            if (st.session_state.get("_ref") or {}).get("page") == target:
                st.session_state.pop("_ref", None)     # it's the main sheet now
            # The target may be another trade. The filter is a widget, so it
            # can only be changed before it is drawn -- on the next run.
            st.session_state._clear_disc = True
        st.rerun()

    if event.get("type") == "nav" and event.get("sheet_key") == sheet_key:
        # Previous / next / pick a sheet from the viewer's own toolbar (full screen).
        try:
            target = int(event.get("to"))
        except (TypeError, ValueError):
            return
        if str(target) not in index or target == int(page_num):
            return
        if target not in [p for p, _ in st.session_state.get("_sheet_nav") or []]:
            st.session_state._clear_disc = True
        st.session_state.active_sheet = target
        st.rerun()

    if event.get("type") == "track_match" and event.get("sheet_key") == sheet_key:
        # The user boxed one symbol; find the rest. The result goes back to
        # the viewer, which adds them as "not started" markers to be checked.
        try:
            box = [float(v) for v in event.get("box")][:4]
            with st.spinner("Looking for look-alikes on this sheet..."):
                points, note = match.find_like(file_bytes, ev_page, box)
        except Exception as e:
            points, note = [], f"Couldn't search this sheet ({type(e).__name__})."
        st.session_state._track_found = {"id": event.get("seq"), "sheet_key": sheet_key,
                                         "layer": str(event.get("layer"))[:12],
                                         "points": points, "note": note}
        st.rerun()

    if event.get("type") == "mk_export" and event.get("sheet_key") == sheet_key:
        # "Export PDF" in the markup palette; the panel under the viewer builds it.
        st.session_state._mk_export = {"page": ev_page}
        st.rerun()

    if event.get("type") == "mk_rfi" and event.get("sheet_key") == sheet_key:
        # "To RFI" on a markup: the RFI form opens with the note and this sheet filled in.
        text = " ".join(str(event.get("text") or "").split())[:90]
        where = {"cloud": "the clouded area", "arrow": "where the arrow points",
                 "text": "the note"}.get(event.get("kind"), "the markup")
        st.session_state._rfi_seed = {
            "sheet": sheet_label,
            "notes": (text.rstrip(".") + ". " if text else "") + f"See {where} marked on {sheet_label}."}
        st.session_state._goto_tab = "RFIs"
        st.rerun()

    if event.get("type") == "track_photo" and event.get("sheet_key") == sheet_key:
        # The user picked a tracked item to photograph; the panel under the viewer takes it from here.
        st.session_state._track_photo = {"page": ev_page, "id": str(event.get("id"))[:24],
                                         "label": str(event.get("label") or "")[:80]}
        st.rerun()

    if event.get("type") == "track_walls" and event.get("sheet_key") == sheet_key:
        # The user clicked inside one wall; find every wall filled the same way.
        try:
            point = [float(v) for v in event.get("point")][:2]
            with st.spinner("Looking for walls drawn like that one..."):
                runs, note = match.find_walls(file_bytes, ev_page, point)
        except Exception as e:
            runs, note = [], f"Couldn't search this sheet ({type(e).__name__})."
        st.session_state._track_found = {"id": event.get("seq"), "sheet_key": sheet_key,
                                         "layer": str(event.get("layer"))[:12],
                                         "runs": runs, "note": note}
        st.rerun()

    if event.get("type") == "detect_scale" and event.get("sheet_key") == sheet_key and plans.has_ai():
        with st.spinner("Reading the scales printed on this sheet..."):
            scales, err = analysis.find_scales(file_bytes, ev_page, sheet_label)
        note = ""
        if err is not None:
            note = "Couldn't read the sheet: " + ai.explain_error(ai.classify_error(err), err)
        st.session_state.setdefault("_scales", {})[sheet_key] = {"scales": scales, "note": note}
        st.rerun()


def measurement_log(proj, drawing_index, active_page):
    """Project-wide list of what's been measured, with exports."""
    pid, sig = proj["id"], proj.get("pdf_sig", "")
    rows = measurement_rows(pid, sig, drawing_index)
    here = sum(1 for r in rows if r["page"] == active_page)

    orphans = st.session_state.get("_link_orphans") or []
    if orphans:
        listed = ", ".join(f"{n} ({c}×)" if c > 1 else n for n, c in orphans)
        st.caption(f"Markers on this sheet point to **{listed}**, which isn't in the sheet "
                   f"index, so they can't be linked. If that sheet is in the set, its name "
                   f"was probably misread — check it in the sheet dropdown.")

    if st.session_state.get("_markup_save") == "lost":
        st.warning("**Measurements aren't reaching the cloud.** They're held for this "
                   "session only — check your connection.")

    # The label must not change as measurements are added: Streamlit treats a
    # relabelled expander as a new one and snaps it shut.
    with st.expander("Measurement log", expanded=False):
        st.caption(f"{here} on this sheet · {len(rows)} in the project")
        if not rows:
            st.caption("Set a sheet's scale in the viewer toolbar, then use Length, Run, "
                       "Area or Count. Everything you measure is saved with the project "
                       "and listed here.")
            return
        import pandas as pd
        df = pd.DataFrame(rows)[["Sheet", "Name", "Type", "Qty", "Unit", "Detail", "Scale"]]
        st.dataframe(df, hide_index=True, **compat.stretch())

        c1, c2, _ = st.columns([1, 1, 2])
        with c1:
            st.download_button(
                "Download CSV", df.to_csv(index=False).encode("utf-8"),
                f"Measurements_{proj.get('number') or proj.get('name', 'project')}.csv",
                "text/csv", key="meas_csv", **compat.stretch())
        with c2:
            if plans.has_tab("Estimator") and st.button("Send to Estimator", key="meas_to_est", **compat.stretch(),
                         help="Adds each measurement as a line item with its quantity. "
                              "Re-sending updates quantities rather than duplicating."):
                added, updated = _send_to_estimate(rows)
                st.session_state.meas_msg = (f"Estimator: {added} line(s) added, {updated} "
                                             f"updated. Unit costs start at $0.")
                st.rerun()
        msg = st.session_state.pop("meas_msg", None)
        if msg:
            st.success(msg)
        st.caption("Quantities are computed from the points you clicked and the scale each "
                   "was taken at. They are as good as the calibration — check one known "
                   "dimension per sheet.")


def _send_to_estimate(rows):
    base = list(st.session_state.get("est_current") or st.session_state.get("est_lines") or [])
    by_mid = {l.get("_mid"): l for l in base if l.get("_mid")}
    added = updated = 0
    for r in rows:
        mid = f"{r['page']}:{r['id']}"
        line = {"division": "Measured", "item": f"{r['Name']} ({r['Type'].lower()})",
                "quantity": r["Qty"], "unit": r["Unit"], "unit_cost": 0.0,
                "confidence": "Medium", "sheet": r["Sheet"],
                "basis": "Measured in Plan Room"
                         + (f" at {r['Scale']}" if r["Scale"] else "")
                         + (f" — {r['Detail']}" if r["Type"] == "Wall area" else ""),
                "_mid": mid}
        if mid in by_mid:
            if by_mid[mid].get("quantity") != line["quantity"]:
                by_mid[mid]["quantity"] = line["quantity"]
                updated += 1
        else:
            base.append(line)
            added += 1
    st.session_state.est_lines = base
    st.session_state.est_ver = st.session_state.get("est_ver", 0) + 1
    return added, updated


# -------------------------------------------------------------- navigation

def sheet_labels(drawing_index):
    """Return (pages, labels, label_to_page) with GUARANTEED-UNIQUE labels.

    Sheet titles are not unique in practice -- a bad index run can emit the
    same title for several pages. Any labels.index(pick) lookup then silently
    resolves to the FIRST match, so selecting sheet 47 quietly opens sheet 12.
    """
    pages = sorted(int(k) for k in drawing_index.keys())
    counts = {}
    for p in pages:
        base = str(drawing_index.get(str(p)) or "").strip() or f"Page {p}"
        counts[base] = counts.get(base, 0) + 1

    labels, mapping = [], {}
    for p in pages:
        base = str(drawing_index.get(str(p)) or "").strip() or f"Page {p}"
        label = f"{base}  ·  p{p}" if counts[base] > 1 else base
        while label in mapping:          # belt and braces
            label += " "
        labels.append(label)
        mapping[label] = p
    return pages, labels, mapping


DISCIPLINES = {
    "G": "General", "T": "Title", "C": "Civil", "L": "Landscape", "D": "Demolition",
    "A": "Architectural", "AD": "Demolition", "I": "Interiors", "ID": "Interiors",
    "S": "Structural", "M": "Mechanical", "H": "HVAC", "E": "Electrical", "P": "Plumbing",
    "FP": "Fire Protection", "FA": "Fire Alarm", "F": "Fire Protection",
    "K": "Kitchen", "FS": "Food Service", "QF": "Food Service", "Q": "Equipment",
    "LV": "Low Voltage", "TC": "Telecom", "SE": "Security",
}


def discipline(name):
    """'M-201 - HVAC PLAN' -> 'M'. '' for unnamed sheets."""
    m = re.match(r"\s*([A-Za-z]{1,3})[\s\-.]?\d", str(name or ""))
    return m.group(1).upper() if m else ""


def _goto(key, page):
    st.session_state[key] = page


def _picked(key, mapping):
    page = mapping.get(st.session_state.get(f"{key}_sel"))
    if page is not None:
        st.session_state[key] = page


def _fav_picked(key):
    """A favorite was tapped: go to it, and leave the row with nothing held down."""
    page = st.session_state.get(f"{key}_fav")
    if page is not None:
        st.session_state[key] = page
        st.session_state.sheet_disc = None        # it may not be in the trade being shown
    st.session_state[f"{key}_fav"] = None


def _fav_toggle(key, on_favorite, page):
    st.session_state["_fav_said"] = on_favorite(page)


def _back(key):
    trail = st.session_state.get("sheet_trail") or []
    if trail:
        st.session_state[key] = trail.pop()
        st.session_state.sheet_disc = None


def sheet_picker(drawing_index, key="active_sheet", favorites=None, on_favorite=None):
    """Discipline filter, sheet selector, prev/next, back. Returns the page.

    ONE source of truth: st.session_state[key]. The dropdown is re-pointed at
    it before it is drawn on every run. The earlier version let the dropdown
    keep its own state, so pressing Next moved the sheet and the dropdown
    immediately moved it back.
    """
    all_pages, all_labels, label_to_page = sheet_labels(drawing_index)
    if not all_pages:
        return None
    if st.session_state.get(key) not in all_pages:
        st.session_state[key] = all_pages[0]

    # Disciplines, in the order they appear in the set
    groups = {}
    for p in all_pages:
        d = discipline(drawing_index.get(str(p)))
        if d:
            groups.setdefault(d, []).append(p)
    pages, labels = all_pages, all_labels
    # Page height taken up above the drawing, so the viewer can size itself
    # to end exactly at the bottom of the window.
    st.session_state._viewer_chrome = 262
    favorites = [p for p in (favorites or []) if p in all_pages]
    said = st.session_state.pop("_fav_said", None)
    if said == "full":
        st.warning("That is as many favorites as fit across the top. Take one off to add another.")
    elif said == "lost":
        st.warning("That favorite could not be saved. Check the connection and try again.")
    if favorites and hasattr(st, "pills"):
        short = lambda p: str(drawing_index.get(str(p)) or f"Page {p}")
        st.pills("Favorites", favorites, key=f"{key}_fav", label_visibility="collapsed",
                 format_func=lambda p: "★ " + (short(p) if len(short(p)) <= 26 else short(p)[:25].rstrip() + "…"),
                 on_change=_fav_picked, args=(key,), help="Your favorite sheets. Tap one to open it.")
        st.session_state._viewer_chrome += 54
    row_extra = st.session_state._viewer_chrome - 262
    if len(groups) >= 2 and len(all_pages) >= 8 and hasattr(st, "pills"):
        st.session_state._viewer_chrome = 316 + row_extra
        if st.session_state.pop("_clear_disc", False) or \
                st.session_state.get("sheet_disc") not in groups:
            st.session_state.sheet_disc = None
        pick = st.pills(
            "Discipline", list(groups), key="sheet_disc", label_visibility="collapsed",
            format_func=lambda d: f"{d} · {len(groups[d])}",
            help="Show one trade's sheets. Click it again to show the whole set. "
                 + ", ".join(f"{d} = {DISCIPLINES[d]}" for d in groups if d in DISCIPLINES))
        if pick:
            pages = groups[pick]
            labels = [l for l in all_labels if label_to_page[l] in pages]
            if st.session_state[key] not in pages:
                st.session_state[key] = pages[0]

    pos = pages.index(st.session_state[key])
    st.session_state[f"{key}_sel"] = labels[pos]
    # The same list, for the viewer's own toolbar: in full screen it covers this one.
    st.session_state._sheet_nav = [[label_to_page[l], l] for l in labels]
    st.session_state._sheet_all = [[label_to_page[l], l] for l in all_labels]
    trail = st.session_state.get("sheet_trail") or []

    star = on_favorite is not None
    widths = [0.6, 7, 0.6] + ([0.6] if star else []) + [1.1] + ([1.6] if trail else [])
    cols = st.columns(widths, vertical_alignment="center")
    if star:
        is_fav = st.session_state[key] in favorites
        with cols[3]:
            st.button("★" if is_fav else "☆", key=f"{key}_star", on_click=_fav_toggle,
                      args=(key, on_favorite, st.session_state[key]), **compat.stretch(),
                      help="Take this sheet off your favorites." if is_fav
                      else "Add this sheet to your favorites, for one-tap access from the top of the plan room.")
        cols = cols[:3] + cols[4:]
    with cols[0]:
        st.button("◀", key=f"{key}_prev", disabled=(pos == 0), help="Previous sheet",
                  on_click=_goto, args=(key, pages[max(0, pos - 1)]), **compat.stretch())
    with cols[1]:
        st.selectbox("Sheet", labels, label_visibility="collapsed", key=f"{key}_sel",
                     on_change=_picked, args=(key, label_to_page),
                     help="Type any part of a sheet number or title to search.")
    with cols[2]:
        st.button("▶", key=f"{key}_next", disabled=(pos == len(pages) - 1), help="Next sheet",
                  on_click=_goto, args=(key, pages[min(len(pages) - 1, pos + 1)]),
                  **compat.stretch())
    with cols[3]:
        st.markdown(f'<div class="sheet-count">{pos + 1} / {len(pages)}</div>',
                    unsafe_allow_html=True)
    if trail:
        with cols[4]:
            back_to = str(drawing_index.get(str(trail[-1]), f"Page {trail[-1]}"))
            st.button(f"↩ {back_to.split(' - ')[0][:10]}", key=f"{key}_back",
                      help=f"Back to {back_to}", on_click=_back, args=(key,),
                      **compat.stretch())
    return st.session_state[key]


def thumbnail_rail(file_bytes, drawing_index, active_page, key="active_sheet", per_row=6):
    """Contact-sheet strip for fast visual navigation, paged around the
    active sheet so a 100-sheet set never renders 100 thumbnails at once."""
    pages = sorted(int(k) for k in drawing_index.keys())
    if not pages:
        return
    page_size = per_row * 2
    chunk = pages.index(active_page) // page_size if active_page in pages else 0
    subset = pages[chunk * page_size:(chunk + 1) * page_size]
    st.caption(f"Sheets {subset[0]}–{subset[-1]} of {len(pages)}")

    for row_start in range(0, len(subset), per_row):
        row = subset[row_start:row_start + per_row]
        cols = st.columns(per_row)
        for col, p in zip(cols, row):
            with col:
                try:
                    st.image(ai.render_thumb(file_bytes, p), **compat.stretch())
                except Exception:
                    st.caption("—")
                name = str(drawing_index.get(str(p), f"Page {p}"))
                st.button(name[:18] or f"P{p}", key=f"{key}_thumb_{p}",
                          type="primary" if p == active_page else "secondary",
                          on_click=_goto, args=(key, p), help=html.escape(name),
                          **compat.stretch())
