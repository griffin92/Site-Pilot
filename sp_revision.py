"""Revision compare: what changed between two issues of the set.

A re-issued set arrives with a few clouds and a lot of changes nobody
clouded. This loads the new issue beside the project's current set, pairs
the sheets by number, and finds every place they differ.

FINDING the changes is done in Python, two ways, and never by the AI:
  - the PDFs' own text: every word with its position, old against new. A
    dimension that went from 12'-6" to 13'-0" is found exactly, as text.
  - the linework: both sheets rendered and compared pixel against pixel, so
    a wall that moved with no text change is found too.
Changed spots are grouped into numbered regions on the sheet.

DESCRIBING a change is the only thing the AI does, and only when asked: it
is shown the before and after crops of each region, with the exact text
changes, and writes one line a foreman could act on. It cannot add a change
Python did not find, and a region it can't read stays described by its text
changes alone.
"""
import csv
import hashlib
import io
import json
import re
from datetime import datetime

import numpy as np
import streamlit as st
from fpdf.enums import XPos, YPos
from PIL import Image, ImageDraw, ImageFilter, ImageFont

import sp_ai as ai
import sp_plan as plans
import sp_compat as compat
import sp_notes as notes
import sp_projects as projects
import sp_prompts as prompts
import sp_rfi as pdfkit
import sp_viewer as viewer

DIFF_DPI = 60            # resolution the linework is compared at
CELL_IN = 0.25           # changes are grouped on a grid this fine
SHOW_DPI = 90            # overlay picture
CROP_DPI = 120           # before / after crops
MAX_REGIONS = 40         # more than this and the sheet was redrawn, not revised
AI_REGIONS = 10          # regions sent to the AI per sheet
TOL = 0.06               # inches a word may sit from where it was and still be "the same"

IMPACTS = ["Rework if already built", "Cost", "Schedule", "Coordination", "None", "Unclear"]

SCHEMA = """Return ONLY a JSON array with one element per numbered change shown. Each element has exactly:
- "n": the change number (integer)
- "summary": what changed, in one plain sentence a foreman could act on (string)
- "impact": one of "Rework if already built", "Cost", "Schedule", "Coordination", "None", "Unclear"
- "trade": the trade most affected, or "" (string)"""


# ------------------------------------------------------------ pairing sheets

def _norm(text):
    return re.sub(r"[^A-Z0-9]", "", str(text).upper())


_SHEET_NO = re.compile(r"^[A-Z]{1,3}[-.]?\d{2,4}([.\-]\d{1,2})?[A-Z]?$")


def _sheet_number_on(file_bytes, page, known):
    """The sheet number printed in a page's title block: (normalised, as printed).

    Sheet numbers also appear all over a set as references, so of every word
    on the page that looks like one, the title block's is taken to be the
    LARGEST, and of those the one nearest the bottom-right corner.
    """
    words = ai.page_text(file_bytes, page)
    if not words:
        return "", ""
    w_in, h_in = ai.page_inches(file_bytes, page)
    best = None
    for w in words:
        raw = str(w[0]).strip(" ,;:()[]")
        n = _norm(raw)
        if not (n in known or _SHEET_NO.match(raw.upper())):
            continue
        score = (round(w[4], 2), n in known, w[1] / w_in + w[2] / h_in)
        if best is None or score > best[0]:
            best = (score, n, raw)
    return (best[1], best[2]) if best else ("", "")


def pair_sheets(old_bytes, new_bytes, drawing_index):
    """-> [{"label", "old_page", "new_page"}] for every sheet in either set.
    old_page is None for a sheet that is new; new_page is None for one that
    was dropped."""
    known = {}
    for k, v in drawing_index.items():
        n = viewer.sheet_number(v)
        if n:
            known.setdefault(n, int(k))
    n_new, n_old = ai.page_count(new_bytes), ai.page_count(old_bytes)
    found = [_sheet_number_on(new_bytes, p, known) for p in range(1, n_new + 1)]
    by_position = not any(n for n, _ in found) and n_new == n_old     # a scan: no text to go by
    pairs, used = [], set()
    for p in range(1, n_new + 1):
        num, raw = found[p - 1]
        old = p if by_position else known.get(num)
        if old in used:
            old = None
        if old:
            used.add(old)
            label = str(drawing_index.get(str(old), raw or f"Page {p}"))
        else:
            label = f"{raw} (new sheet)" if raw else f"New page {p}"
        pairs.append({"label": label, "old_page": old, "new_page": p})
    for k in sorted(drawing_index, key=int):
        if int(k) not in used and int(k) <= n_old:
            pairs.append({"label": str(drawing_index[k]), "old_page": int(k), "new_page": None})
    return pairs


# ---------------------------------------------------------- finding changes

def _words(file_bytes, page):
    out = []
    for w in ai.page_text(file_bytes, page):
        t = viewer._token(w[0])
        if t:
            out.append((t, float(w[1]), float(w[2]), float(w[3]), float(w[4]), str(w[0])))
    return out


def _shift(old, new):
    """How far the whole sheet moved between issues (inches), judged from
    words that appear exactly once in each. A re-plot is often nudged a hair;
    without this every word on the sheet would read as changed."""
    def once(ws):
        seen = {}
        for w in ws:
            seen.setdefault(w[0], []).append(w)
        return {t: v[0] for t, v in seen.items() if len(v) == 1 and len(t) >= 3}
    a, b = once(old), once(new)
    both = [t for t in a if t in b]
    if len(both) < 6:
        return 0.0, 0.0
    dx = float(np.median([b[t][1] - a[t][1] for t in both]))
    dy = float(np.median([b[t][2] - a[t][2] for t in both]))
    return (dx if abs(dx) >= 0.01 else 0.0), (dy if abs(dy) >= 0.01 else 0.0)


def _text_changes(old, new, dx, dy):
    """-> (added words, removed words). A word is unchanged when the same
    word sits in the same place."""
    spots = {}
    for i, w in enumerate(old):
        spots.setdefault(w[0], []).append(i)
    used, added = set(), []
    for w in new:
        hit = None
        for i in spots.get(w[0], ()):
            o = old[i]
            if i not in used and abs(o[1] + dx - w[1]) <= TOL and abs(o[2] + dy - w[2]) <= TOL:
                hit = i
                break
        if hit is None:
            added.append(w)
        else:
            used.add(hit)
    removed = [(o[0], o[1] + dx, o[2] + dy, o[3], o[4], o[5]) for i, o in enumerate(old)
               if i not in used]
    return added, removed


def _gray(file_bytes, page, dpi):
    w_in, _ = ai.page_inches(file_bytes, page)
    img = ai._raster(ai.doc_key(file_bytes), file_bytes, page, max(200, round(w_in * dpi)))
    try:
        return img.convert("L")
    finally:
        img.close()


def _moved(img, dx_px, dy_px):
    """The old sheet slid to sit under the new one."""
    if not dx_px and not dy_px:
        return img
    out = Image.new("L", img.size, 255)
    out.paste(img, (dx_px, dy_px))
    return out


def _ink_cells(old_img, new_img, cell):
    """Grid cells where one sheet has ink the other doesn't. Ink within a
    pixel of ink on the other sheet doesn't count, so a re-plot that renders
    a line half a pixel over isn't reported as a change."""
    w, h = min(old_img.width, new_img.width), min(old_img.height, new_img.height)
    a, b = old_img.crop((0, 0, w, h)), new_img.crop((0, 0, w, h))
    a_ink, b_ink = np.asarray(a) < 128, np.asarray(b) < 128
    a_near = np.asarray(a.filter(ImageFilter.MinFilter(3))) < 170
    b_near = np.asarray(b.filter(ImageFilter.MinFilter(3))) < 170
    changed = (b_ink & ~a_near) | (a_ink & ~b_near)
    rows, cols = h // cell, w // cell
    counts = changed[:rows * cell, :cols * cell].reshape(rows, cell, cols, cell).sum(axis=(1, 3))
    return {(int(r), int(c)) for r, c in zip(*np.nonzero(counts >= 4))}, rows, cols


def _groups(cells):
    """Flagged cells -> clusters. Cells within one cell of each other join,
    so the two ends of one changed dimension string are one region."""
    left, out = set(cells), []
    while left:
        stack, box = [left.pop()], []
        while stack:
            r, c = stack.pop()
            box.append((r, c))
            for rr in range(r - 2, r + 3):
                for cc in range(c - 2, c + 3):
                    if (rr, cc) in left:
                        left.discard((rr, cc))
                        stack.append((rr, cc))
        out.append(box)
    return out


def _phrases(words):
    """Words -> the lines they were printed as, in reading order."""
    rows = []
    for w in sorted(words, key=lambda w: (round(w[2] / 0.06), w[1])):
        if rows and abs(rows[-1][0] - w[2]) <= 0.06 and w[1] - rows[-1][1] <= 1.2:
            rows[-1][2].append(w[5])
            rows[-1][1] = w[1] + w[3]
        else:
            rows.append([w[2], w[1] + w[3], [w[5]]])
    return [" ".join(r[2]) for r in rows]


def text_summary(added, removed):
    """What the text says changed, with no interpretation."""
    a, r = _phrases(added), _phrases(removed)
    if len(a) == 1 and len(r) == 1:
        return f"“{r[0]}” is now “{a[0]}”"
    bits = []
    if r:
        bits.append("Removed: " + "; ".join(f"“{x}”" for x in r[:4]) + (" …" if len(r) > 4 else ""))
    if a:
        bits.append("Added: " + "; ".join(f"“{x}”" for x in a[:4]) + (" …" if len(a) > 4 else ""))
    return ". ".join(bits) if bits else "Linework changed; no text changed."


def diff_sheet(old_bytes, old_page, new_bytes, new_page):
    """Everything that differs between two issues of one sheet.

    -> {"regions": [{n, x, y, w, h, text, added, removed, title_block}],
        "shift": [dx, dy], "resized": bool, "redrawn": bool}
    Positions are inches on the NEW sheet.
    """
    w_new, h_new = ai.page_inches(new_bytes, new_page)
    w_old, h_old = ai.page_inches(old_bytes, old_page)
    old, new = _words(old_bytes, old_page), _words(new_bytes, new_page)
    dx, dy = _shift(old, new)
    added, removed = _text_changes(old, new, dx, dy)

    cell = max(4, round(CELL_IN * DIFF_DPI))
    old_img = _moved(_gray(old_bytes, old_page, DIFF_DPI), round(dx * DIFF_DPI), round(dy * DIFF_DPI))
    new_img = _gray(new_bytes, new_page, DIFF_DPI)
    cells, rows, cols = _ink_cells(old_img, new_img, cell)
    old_img.close()
    new_img.close()
    for w in added + removed:                       # a text change is a change even if tiny
        r, c = int((w[2] + w[4] / 2) / CELL_IN), int((w[1] + w[3] / 2) / CELL_IN)
        if 0 <= r < rows and 0 <= c < cols:
            cells.add((r, c))

    regions = []
    for box in _groups(cells):
        r0, r1 = min(r for r, _ in box), max(r for r, _ in box) + 1
        c0, c1 = min(c for _, c in box), max(c for _, c in box) + 1
        x, y = max(0.0, c0 * CELL_IN - 0.15), max(0.0, r0 * CELL_IN - 0.15)
        w, h = min(w_new, c1 * CELL_IN + 0.15) - x, min(h_new, r1 * CELL_IN + 0.15) - y
        inside = lambda q: x <= q[1] + q[3] / 2 <= x + w and y <= q[2] + q[4] / 2 <= y + h
        a, r = [q for q in added if inside(q)], [q for q in removed if inside(q)]
        regions.append({"x": round(x, 2), "y": round(y, 2), "w": round(w, 2), "h": round(h, 2),
                        "text": text_summary(a, r), "added": len(a), "removed": len(r),
                        "title_block": (x + w / 2) > 0.86 * w_new})
    # Redrawn rather than revised: either a great many separate changes, or
    # so much of the sheet differs that the changes have run together into a
    # few huge regions (which a count alone would read as "3 changes").
    redrawn = len(regions) > MAX_REGIONS or len(cells) > 0.2 * rows * cols
    regions.sort(key=lambda g: (g["title_block"], round(g["y"] / 2), g["x"]))
    regions = regions[:MAX_REGIONS]
    for n, g in enumerate(regions, 1):
        g["n"] = n
    return {"regions": regions, "shift": [round(dx, 3), round(dy, 3)],
            "resized": abs(w_new - w_old) > 0.2 or abs(h_new - h_old) > 0.2, "redrawn": redrawn}


def compare(old_bytes, new_bytes, drawing_index, progress=None):
    """Pair the two sets and diff every pair. -> [sheet records]."""
    pairs = pair_sheets(old_bytes, new_bytes, drawing_index)
    out = []
    for k, p in enumerate(pairs):
        if progress:
            progress(k / max(1, len(pairs)), p["label"])
        rec = dict(p, regions=[], status="same")
        if p["old_page"] is None:
            rec["status"] = "new"
        elif p["new_page"] is None:
            rec["status"] = "removed"
        else:
            try:
                d = diff_sheet(old_bytes, p["old_page"], new_bytes, p["new_page"])
                rec.update(d)
                real = [g for g in d["regions"] if not g["title_block"]]
                rec["status"] = "changed" if real else ("title block only" if d["regions"] else "same")
            except Exception as e:
                rec.update(status="could not compare", error=f"{type(e).__name__}: {e}"[:200])
        out.append(rec)
    if progress:
        progress(1.0, "Done")
    return out


# ------------------------------------------------------------------ pictures

def _pair_images(old_bytes, old_page, new_bytes, new_page, shift, dpi):
    old = _moved(_gray(old_bytes, old_page, dpi), round(shift[0] * dpi), round(shift[1] * dpi))
    new = _gray(new_bytes, new_page, dpi)
    if old.size != new.size:
        fit = Image.new("L", new.size, 255)
        fit.paste(old, (0, 0))
        old = fit
    return old, new


def _font(size):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:                       # older Pillow: one small built-in size
        return ImageFont.load_default()


@st.cache_data(show_spinner=False, max_entries=6)
def _overlay(old_key, old_page, new_key, new_page, shift, regions_json, _old, _new):
    """Old and new laid over each other: what was removed in red, what was
    added in blue, what didn't change in grey. Regions boxed and numbered."""
    old, new = _pair_images(_old, old_page, _new, new_page, shift, SHOW_DPI)
    a, b = np.asarray(old), np.asarray(new)
    # Ink counts as "only on one issue" when the other has none within a
    # pixel -- the same test the comparison uses -- so a line that merely
    # rendered half a pixel over stays grey instead of growing a coloured edge.
    a_near = np.asarray(old.filter(ImageFilter.MinFilter(3))) < 170
    b_near = np.asarray(new.filter(ImageFilter.MinFilter(3))) < 170
    gone, came = (a < 128) & ~b_near, (b < 128) & ~a_near
    both = np.minimum(a, b).astype(np.float32)
    grey = (255 - (255 - both) * 0.5).astype(np.uint8)
    rgb = np.stack([grey, grey, grey], axis=-1)
    rgb[gone] = (215, 40, 40)
    rgb[came] = (30, 100, 235)
    img = Image.fromarray(rgb)
    old.close()
    new.close()
    d = ImageDraw.Draw(img)
    for g in json.loads(regions_json):
        x0, y0 = g["x"] * SHOW_DPI, g["y"] * SHOW_DPI
        x1, y1 = (g["x"] + g["w"]) * SHOW_DPI, (g["y"] + g["h"]) * SHOW_DPI
        col = (120, 120, 120) if g.get("title_block") else (232, 89, 12)
        d.rectangle([x0, y0, x1, y1], outline=col, width=4)
        tag = str(g["n"])
        tw, th = 22 + 20 * len(tag), 44
        top = y0 - th if y0 >= th else y1                 # above the box, or below at the top edge
        d.rectangle([x0, top, x0 + tw, top + th], fill=col)
        d.text((x0 + 11, top + 4), tag, fill=(255, 255, 255), font=_font(34))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=82)
    return buf.getvalue()


@st.cache_data(show_spinner=False, max_entries=6)
def _crops(old_key, old_page, new_key, new_page, shift, regions_json, _old, _new):
    """[(before jpeg, after jpeg)] for each region, in order."""
    old, new = _pair_images(_old, old_page, _new, new_page, shift, CROP_DPI)
    out = []
    for g in json.loads(regions_json):
        # Some room around the change, then widened or deepened to a shape
        # that shows well side by side: a tall thin strip (a wall that moved)
        # would otherwise be drawn several screens high.
        bw, bh = g["w"] + 1.2, g["h"] + 1.2
        if bw < bh * 1.4:
            bw = bh * 1.4
        elif bw > bh * 2.6:
            bh = bw / 2.6
        cx, cy = g["x"] + g["w"] / 2, g["y"] + g["h"] / 2
        box = (max(0, round((cx - bw / 2) * CROP_DPI)), max(0, round((cy - bh / 2) * CROP_DPI)),
               min(new.width, round((cx + bw / 2) * CROP_DPI)),
               min(new.height, round((cy + bh / 2) * CROP_DPI)))
        pair = []
        for im in (old, new):
            c = im.crop(box)
            c.thumbnail((1100, 1100))
            pair.append(ai._jpeg(c, 85))
        out.append(tuple(pair))
    old.close()
    new.close()
    return out


def _pictures(old_bytes, new_bytes, sheet, which):
    args = (ai.doc_key(old_bytes), sheet["old_page"], ai.doc_key(new_bytes), sheet["new_page"],
            tuple(sheet.get("shift") or (0, 0)),
            json.dumps([{k: g[k] for k in ("n", "x", "y", "w", "h", "title_block")}
                        for g in sheet["regions"]]), old_bytes, new_bytes)
    return (_overlay if which == "overlay" else _crops)(*args)


# ------------------------------------------------------------ describing them

def describe(old_bytes, new_bytes, sheet):
    """Ask the AI to put each change on one sheet into a sentence.
    -> (how many it described, error or None). Regions are updated in place."""
    todo = [g for g in sheet["regions"] if not g["title_block"]][:AI_REGIONS]
    if not todo:
        return 0, None
    crops = _pictures(old_bytes, new_bytes, sheet, "crops")
    parts = [f"Sheet: {sheet['label']}. Below are {len(todo)} numbered changes between two "
             f"issues of this sheet. For each: a BEFORE crop, an AFTER crop, and the exact "
             f"text the computer found added or removed.\n\n{SCHEMA}"]
    for g in todo:
        before, after = crops[g["n"] - 1]
        parts.append(f"CHANGE {g['n']}. Text: {g['text']}\nBEFORE:")
        parts.append(ai.types.Part.from_bytes(data=before, mime_type="image/jpeg"))
        parts.append("AFTER:")
        parts.append(ai.types.Part.from_bytes(data=after, mime_type="image/jpeg"))
    rows, err = ai.generate_json(parts, prompts.REVISION, default=[], with_error=True)
    if err:
        return 0, ai.explain_error(ai.classify_error(err), err)
    by_n = {g["n"]: g for g in todo}
    done = 0
    for r in ai.unwrap_list(rows):
        try:
            g = by_n.get(int(r.get("n")))
        except (TypeError, ValueError, AttributeError):
            continue
        if g and str(r.get("summary", "")).strip():
            g["summary"] = str(r["summary"]).strip()[:400]
            g["impact"] = r.get("impact") if r.get("impact") in IMPACTS else "Unclear"
            g["trade"] = str(r.get("trade") or "")[:40]
            done += 1
    return done, None


# -------------------------------------------------------------------- exports

def _rows(result):
    for s in result["sheets"]:
        if s["status"] in ("new", "removed"):
            yield s, None
        for g in s.get("regions", []):
            yield s, g


def _csv(result):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Sheet", "Change", "What changed", "Text changes", "Impact", "Trade", "Where (in from left, down from top)"])
    for s, g in _rows(result):
        if g is None:
            w.writerow([s["label"], "", "Sheet added to the set" if s["status"] == "new"
                        else "Sheet no longer in the set", "", "", "", ""])
        else:
            w.writerow([s["label"], g["n"], g.get("summary") or ("Title block" if g["title_block"] else ""),
                        g["text"], g.get("impact", ""), g.get("trade", ""),
                        f"{g['x'] + g['w'] / 2:.1f} in, {g['y'] + g['h'] / 2:.1f} in"])
    return out.getvalue().encode("utf-8-sig")


def build_pdf(result, proj, company=""):
    C = pdfkit._clean
    pdf = pdfkit._RFIDoc(company, 0, title="REVISION CHANGE LIST",
                         tag=datetime.now().strftime("%b %d, %Y"))
    pdf.add_page()
    changed = [s for s in result["sheets"] if s["status"] == "changed"]
    pdfkit._field_grid(pdf, [
        ("Project", f"{proj.get('name', '')}"
                    f"{'  |  #' + proj['number'] if proj.get('number') else ''}"),
        ("New issue", result.get("new_name", "")),
        ("Result", f"{len(changed)} sheets changed, "
                   f"{sum(1 for s in result['sheets'] if s['status'] == 'new')} added, "
                   f"{sum(1 for s in result['sheets'] if s['status'] == 'removed')} dropped, "
                   f"{sum(1 for s in result['sheets'] if s['status'] in ('same', 'title block only'))} unchanged"),
    ])
    for s in result["sheets"]:
        if s["status"] in ("same", "title block only"):
            continue
        pdf.ln(5)
        if pdf.get_y() > 245:
            pdf.add_page()
        pdf.set_fill_color(*pdfkit.NAVY)
        pdf.set_text_color(255, 255, 255)
        pdf.set_font("helvetica", "B", 10)
        pdf.set_x(14)
        head = {"new": "ADDED TO THE SET", "removed": "NO LONGER IN THE SET",
                "could not compare": "COULD NOT BE COMPARED"}.get(
            s["status"], f"{sum(1 for g in s['regions'] if not g['title_block'])} changes")
        pdf.cell(188, 7, C(f"  {s['label'].upper()}  -  {head}"), fill=True,
                 new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        for g in s.get("regions", []):
            if g["title_block"]:
                continue
            if pdf.get_y() > 258:
                pdf.add_page()
            pdf.set_xy(16, pdf.get_y() + 2)
            pdf.set_font("helvetica", "B", 9.5)
            pdf.set_text_color(*pdfkit.INK)
            pdf.cell(9, 5, str(g["n"]))
            pdf.set_font("helvetica", "", 9.5)
            pdf.multi_cell(176, 5, C(g.get("summary") or g["text"]))
            meta = " | ".join(x for x in (g["text"] if g.get("summary") else "",
                                          g.get("impact", ""), g.get("trade", "")) if x)
            if meta:
                pdf.set_x(25)
                pdf.set_font("helvetica", "", 7.8)
                pdf.set_text_color(*pdfkit.STEEL)
                pdf.multi_cell(176, 3.8, C(meta))
    pdf.ln(5)
    pdf.set_x(14)
    pdf.set_font("helvetica", "I", 7.5)
    pdf.set_text_color(*pdfkit.STEEL)
    pdf.multi_cell(188, 3.8, C("Changes were found by comparing the two PDFs' text and linework. "
                               + ("Sentences describing a change are AI-written from the before "
                                  "and after crops; the quoted text changes are exact. "
                                  if plans.has_ai() else "The quoted text changes are exact. ")
                               + "Check anything that matters against the sheets."))
    return bytes(pdf.output())


# ------------------------------------------------------------------------ UI

def _say(level, text):
    st.session_state.setdefault("_rev_msgs", []).append((level, text))


@st.cache_data(show_spinner=False, max_entries=4)
def _pdf_cached(result_json, proj_json, company):
    return build_pdf(json.loads(result_json), json.loads(proj_json), company)


def _slim(result):
    """The change list without anything too big to store."""
    return {"new_name": result["new_name"], "at": result["at"], "sheets": result["sheets"]}


def render(proj, file_bytes, drawing_index, showing=True):
    """`showing` is False while another tab is in front. Every tab's code runs
    on every click, and the before/after pictures are megabytes that
    Streamlit re-hashes each time it is handed them -- so they are only
    handed over while this tab is the one on screen."""
    pid = proj["id"]
    st.markdown('<div class="section-title">Revisions</div>', unsafe_allow_html=True)
    st.caption("Load a re-issued set and see every place it differs from the set this project "
               "is built on, clouded or not. Finding the changes is exact (the PDFs' own text "
               "and linework)"
               + ("; AI is only used, when you ask, to put each one into a sentence."
                  if plans.has_ai() else "."))
    for level, text in st.session_state.pop("_rev_msgs", []):
        getattr(st, level, st.info)(text)

    up = st.file_uploader("The re-issued set (PDF)", type=["pdf"], key="rev_upload")
    st.caption("Comparing doesn't change the project's drawings. To work from the new issue, switch to "
               "it under **Settings**, **Drawings**: your measurements, progress, markups and pins are "
               "then offered across, sheet number for sheet number.")
    # Keep ONE copy of the upload. getvalue() hands back a fresh copy of the
    # whole file each time it is called, which would be every click.
    stash = st.session_state.get("_rev_new")
    if up is None:
        st.session_state.pop("_rev_new", None)
        stash = None
    elif not stash or stash["id"] != up.file_id:
        data = up.getvalue()
        stash = st.session_state["_rev_new"] = {
            "id": up.file_id, "name": up.name, "bytes": data,
            "key": hashlib.sha1(data).hexdigest()[:20]}
    new_bytes = stash["bytes"] if stash else None
    result = st.session_state.get("_rev_result")
    if result is None:
        saved = projects.latest_payload(pid, "revision")
        if isinstance(saved, dict) and saved.get("sheets"):
            result = st.session_state["_rev_result"] = saved
    have_new = bool(stash and result and result.get("new_key") == stash["key"])

    if new_bytes:
        same_set = stash["key"] == ai.doc_key(file_bytes)
        if same_set:
            st.warning("That is the same file the project is already using.")
        elif st.button(f"Compare {up.name} with the current set", type="primary", key="rev_go"):
            bar = st.progress(0.0, text="Pairing sheets...")
            try:
                sheets = compare(file_bytes, new_bytes, drawing_index,
                                 lambda f, label: bar.progress(min(1.0, f), text=f"Comparing {label}"))
            except Exception as e:
                bar.empty()
                _say("error", f"**The comparison could not run.** {type(e).__name__}: {e}")
                st.rerun()
            bar.empty()
            result = {"new_name": up.name, "new_key": stash["key"],
                      "at": datetime.now().isoformat(), "sheets": sheets}
            st.session_state["_rev_result"] = result
            warn = projects.save_note(projects.save_artifact(
                pid, "revision", dict(_slim(result), new_key=result["new_key"]),
                f"{len(sheets)} sheets"))
            if warn:
                _say("warning", warn)
            st.rerun()

    if not result:
        return

    sheets = result["sheets"]
    count = lambda *st_: sum(1 for s in sheets if s["status"] in st_)
    changed = [s for s in sheets if s["status"] == "changed"]
    n_changes = sum(1 for s in changed for g in s["regions"] if not g["title_block"])
    st.divider()
    st.markdown(f"**{result.get('new_name', 'New issue')}** against the current set "
                f"· compared {str(result.get('at', ''))[:16].replace('T', ' ')}")
    m = st.columns(5)
    m[0].metric("Sheets changed", len(changed))
    m[1].metric("Changes found", n_changes)
    m[2].metric("Sheets added", count("new"))
    m[3].metric("Sheets dropped", count("removed"))
    m[4].metric("Unchanged", count("same", "title block only"))
    for s in sheets:
        if s["status"] == "could not compare":
            st.warning(f"{s['label']} could not be compared: {s.get('error', '')}")
    extra = [f"added: {s['label']}" for s in sheets if s["status"] == "new"] + \
            [f"dropped: {s['label']}" for s in sheets if s["status"] == "removed"]
    if extra:
        st.caption("Sheets " + " · ".join(extra))
    if not changed:
        st.success("No sheet differs outside its title block.")
        return

    # ---- put it into words ---------------------------------------------------
    undone = [s for s in changed if any(not g["title_block"] and not g.get("summary")
                                        for g in s["regions"][:AI_REGIONS])]
    c1, c2, c3 = st.columns([2.2, 1.3, 1.3])
    if have_new and undone and plans.has_ai():
        if c1.button(f"Write the change list ({len(undone)} AI call{'s' if len(undone) != 1 else ''})",
                     type="primary", key="rev_ai", **compat.stretch(),
                     help="One call per changed sheet. Each change's before and after crops "
                          "are shown to the AI with the exact text changes, and it writes one "
                          "line per change."):
            bar, wrote, errs = st.progress(0.0), 0, []
            for k, s in enumerate(undone):
                bar.progress(k / len(undone), text=f"Describing {s['label']}")
                n, err = describe(file_bytes, new_bytes, s)
                wrote += n
                if err:
                    errs.append(f"{s['label']}: {err}")
            bar.empty()
            projects.save_artifact(pid, "revision", dict(_slim(result), new_key=result["new_key"]),
                                   f"{len(sheets)} sheets")
            if errs:
                _say("warning", "Some sheets were not described and still show their text "
                                "changes only: " + " | ".join(errs[:3]))
            if wrote:
                _say("success", f"Described {wrote} change{'s' if wrote != 1 else ''}.")
            st.rerun()
    elif not have_new and undone:
        c1.caption(("Load the re-issued set above again to have the changes described or to "
                    "see the pictures. " if plans.has_ai() else
                    "Load the re-issued set above again to see the pictures. ")
                   + "The list below is what was found last time.")
    c2.download_button("Change list (PDF)", key="rev_pdf", **compat.stretch(),
                       data=_pdf_cached(json.dumps(_slim(result), sort_keys=True, default=str),
                                        json.dumps({k: proj.get(k, "") for k in ("name", "number")}),
                                        projects.company(proj)),
                       file_name=f"Revision_changes_{str(proj.get('name', 'project')).replace(' ', '_')}.pdf",
                       mime="application/pdf")
    c3.download_button("Spreadsheet (CSV)", key="rev_csv", data=_csv(result), **compat.stretch(),
                       file_name=f"Revision_changes_{str(proj.get('name', 'project')).replace(' ', '_')}.csv",
                       mime="text/csv")

    # ---- one sheet at a time -------------------------------------------------
    pick = st.selectbox(
        "Changed sheet", changed, key="rev_sheet",
        format_func=lambda s: f"{s['label']}  ·  "
                              f"{sum(1 for g in s['regions'] if not g['title_block'])} changes")
    if pick.get("redrawn"):
        st.warning("Most of this sheet differs between the two issues. It looks redrawn rather "
                   "than revised (or a different sheet now carries this number), so read the "
                   "whole sheet rather than relying on the list below.")
    if pick.get("resized"):
        st.warning("The sheet size is different in the new issue, so positions may not line up.")
    if have_new and not showing:
        st.caption("Pictures load when this tab is open.")
        return
    if have_new:
        st.image(_pictures(file_bytes, new_bytes, pick, "overlay"), **compat.stretch(),
                 caption="Red: on the old issue only. Blue: on the new issue only. "
                         "Grey: unchanged. Orange boxes are the numbered changes below.")
        crops = _pictures(file_bytes, new_bytes, pick, "crops")
    else:
        crops = None
    for g in pick["regions"]:
        if g["title_block"]:
            continue
        with st.container(border=True):
            head = g.get("summary") or g["text"]
            tags = " · ".join(x for x in (g.get("impact") if g.get("impact") not in (None, "None") else "",
                                          g.get("trade", "")) if x)
            st.markdown(f"**{g['n']}.** {head}" + (f"  \n:orange[{tags}]" if tags else ""))
            if g.get("summary"):
                st.caption(g["text"])
            if crops:
                a, b = st.columns(2)
                a.image(crops[g["n"] - 1][0], caption="Before", **compat.stretch())
                b.image(crops[g["n"] - 1][1], caption="After", **compat.stretch())
            origin = f"rev {result.get('at', '')} {pick['label']} {g['n']}"
            if notes.has_origin(pid, origin):
                st.caption("✓ Noted")
            elif st.button("Send to notes", key=f"rev_note_{pick['label']}_{g['n']}"):
                notes.add(pid, f"{pick['label'].split(' - ')[0]} revision: {head}",
                          source="Revision compare", sheet=pick["label"], origin=origin)
                st.rerun()
    tb = sum(1 for g in pick["regions"] if g["title_block"])
    if tb:
        st.caption(f"Plus {tb} change{'s' if tb != 1 else ''} in the title block (date, "
                   f"revision mark), boxed in grey and left off the list.")
