"""Reading the lettering on sheets that have no text in them.

WHY. Everything that clicks through in the plan room (a 9 over S.3A bubble,
SEE DETAIL 8/S.3A) is found in the drawing's own text. Many consultants' sets
have none: the CAD program drew every letter as a shape, or the set is a scan.
Those sheets look the same on screen and gave the program nothing to read.

WHAT THIS DOES. Once per drawing set, each sheet without text is read as a
picture and the words found are kept, with where they are on the sheet, in the
same form as real text. From then on the sheet behaves like any other.

HOW, AND WHY IT IS NOT JUST "RUN OCR ON THE PAGE". A reader pointed at a whole
drawing reads the notes and misses the markers: a small number inside a circle
with a line through it is not what it expects text to look like. So:
  1. the linework is taken away first. Anything too big to be a letter (walls,
     circles, leaders, hatching) is dropped, which leaves the 9 and the S.3A
     of a bubble standing alone on white;
  2. each short piece of lettering is cut out and set down on a clean page, in
     rows, like words in a paragraph, and THAT page is read. Short pieces are
     where sheet references live, and read this way they are rarely missed;
     A line of a note is a piece too, only a longer one, so the notes are
     read the same way and the sheet is gone over once.
No AI. The same answer every time.

Read this way, an S can come back as $ and an O as 0. The words are kept as
read; the plan room matches a reference loosely on these sheets only
(see sp_viewer).
"""
import gzip
import json
import os
import re
import shutil
import subprocess

import streamlit as st

import sp_ai as ai
import sp_firebase as firebase

ENABLED = os.environ.get("SP_OCR", "1") != "0"
BATCH = 6                       # sheets read before the result is saved and the page redrawn
DPI = 200
MAX_PIXELS = 36_000_000         # an ARCH D sheet at 200 dpi; bigger sheets are read a little coarser
BIGGEST = 0.8                   # the tallest lettering kept, in inches: a title block's sheet number
FEW_WORDS = 250                 # a sheet with fewer words of its own than this is read as a picture. Not 0:
                                # many sets have a real title block on a sheet whose drawing and notes are
                                # all shapes, and 20 to 200 words on a 24x36 sheet is a title block.
ASK_ABOVE = 40                  # more sheets than this to read, and the superintendent is asked first
VERSION = 2                     # raised when which sheets get read changes, so sets read before are topped up
CELL = 40                       # height each piece is brought to before reading, in pixels
PER_ROW = 14


@st.cache_resource(show_spinner=False)
def available():
    """Can this copy read pictures? Needs the tesseract program and two libraries."""
    try:
        import cv2                # noqa: F401
        import numpy              # noqa: F401
        import pytesseract        # noqa: F401
    except Exception:
        return False
    return bool(shutil.which("tesseract"))


def textless(file_bytes, total):
    """The pages with next to no text of their own, from one pass over the file."""
    path = ai._pdf_path(ai.doc_key(file_bytes), file_bytes)
    counts, page = {}, 0
    try:
        proc = subprocess.Popen(["pdftotext", "-bbox", "-f", "1", "-l", str(int(total)), path, "-"],
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        for raw in proc.stdout:
            if b"<page" in raw:
                page += 1
                counts[page] = 0
            elif b"<word" in raw and page:
                counts[page] += 1
        proc.wait(timeout=5)
    except Exception:
        return []
    return [p for p in range(1, page + 1) if counts.get(p, 0) < FEW_WORDS]


# ------------------------------------------------------------- one sheet

def _clean(gray, dpi):
    """Keep ink the size of lettering; drop everything bigger."""
    import cv2
    import numpy as np
    ink = (gray < 150).astype(np.uint8)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    w, h, area = stats[:, cv2.CC_STAT_WIDTH], stats[:, cv2.CC_STAT_HEIGHT], stats[:, cv2.CC_STAT_AREA]
    keep = (h <= int(BIGGEST * dpi)) & (w <= int(1.1 * BIGGEST * dpi)) & (area >= 3)
    # A marker's circle, hexagon or box is as tall as large lettering but is
    # all outline: nearly square, and hardly any of its box is ink.
    big = h > 0.3 * dpi
    square = (w > 0.75 * h) & (w < 1.35 * h)
    keep &= ~(big & square & (area < 0.14 * w * h))
    keep[0] = False
    return np.where(keep[lab], 0, 255).astype(np.uint8)


_SHEETLIKE = re.compile(r"[A-Z]{1,3}[-.]?\d{1,3}(?:[.\-]\d{1,3})?[A-Z]?")

# Letters are joined into pieces by closing the gap between them, and the gap
# grows with the lettering: (tallest letter in inches, gap closed in inches).
_SIZES = ((0.13, 0.045), (0.28, 0.10), (0.45, 0.28), (BIGGEST, 0.62))


def _pieces(clean, dpi):
    """Short runs of lettering: (x, y, w, h) in pixels. Worked out one size of
    lettering at a time, so a title block's large sheet number comes out as
    one piece and a note's small text is not run together with its neighbour."""
    import cv2
    import numpy as np
    ink = (clean < 128).astype(np.uint8)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    heights = stats[:, cv2.CC_STAT_HEIGHT] / float(dpi)
    out, low = [], 0.0
    for top, gap in _SIZES:
        pick = (heights > low) & (heights <= top)
        if low == 0.0:
            pick |= heights <= top                      # dots and dashes belong with the small lettering
        pick[0] = False
        low = top
        if not pick.any():
            continue
        layer = pick[lab].astype(np.uint8)
        joined = cv2.dilate(layer, cv2.getStructuringElement(cv2.MORPH_RECT, (max(3, int(gap * dpi)), 1)))
        m, lab2, st_, _ = cv2.connectedComponentsWithStats(joined, connectivity=8)
        del layer, joined, lab2                        # each is the size of the picture, or four times it
        for i in range(1, m):
            x, y, w, h = (int(v) for v in st_[i][:4])
            if h < 0.035 * dpi or w < 0.25 * h:
                continue
            out.append((x, y, w, h))
    return out[:9000]


LONG = 9                        # a piece wider than this many times its height is a line of a note


def _read_grid(clean, pieces):
    """The short pieces, where sheet references live: each alone in its own
    wide cell of a grid, because set close together the reader runs
    neighbours into each other (S.2 beside S.3A comes back S22)."""
    import cv2
    import numpy as np
    import pytesseract
    found = {}
    short = [i for i in range(len(pieces)) if pieces[i][2] <= LONG * pieces[i][3]]
    for start in range(0, len(short), PER_ROW * 40):
        chunk = short[start:start + PER_ROW * 40]
        tiles = []
        for i in chunk:
            x, y, w, h = pieces[i]
            k = CELL / h
            tiles.append(cv2.resize(clean[y:y + h, x:x + w], (max(1, int(w * k)), CELL),
                                    interpolation=cv2.INTER_CUBIC if k > 1 else cv2.INTER_AREA))
        cell_w = max(t.shape[1] for t in tiles) + 90
        rows = (len(tiles) + PER_ROW - 1) // PER_ROW
        page = np.full((rows * CELL * 3 + 60, PER_ROW * cell_w + 60), 255, np.uint8)
        for n, t in enumerate(tiles):
            r, col = divmod(n, PER_ROW)
            top = 30 + r * CELL * 3 + CELL
            page[top:top + CELL, 30 + col * cell_w:30 + col * cell_w + t.shape[1]] = t
        d = pytesseract.image_to_data(page, config="--psm 6", output_type=pytesseract.Output.DICT)
        for j, text in enumerate(d["text"]):
            text = text.strip()
            if not text:
                continue
            cx, cy = d["left"][j] + d["width"][j] / 2, d["top"][j] + d["height"][j] / 2
            col, r = int((cx - 30) // cell_w), int((cy - 30) // (CELL * 3))
            n = r * PER_ROW + col
            if 0 <= col < PER_ROW and 0 <= r and n < len(chunk):
                i = chunk[n]
                k = CELL / pieces[i][3]
                found.setdefault(i, []).append((text, pieces[i][0] + max(0, d["left"][j] - 30 - col * cell_w) / k,
                                                d["width"][j] / k))
    return found


ROW_WIDTH = 6400                # pixels of lettering set on one row of the clean page
ROWS = 60                       # rows to a clean page


def _read_pieces(clean, pieces):
    """{piece index: [(token, x, w), ...]} with x and w in the sheet's own pixels.

    Every piece is brought to one height and set down in rows on a clean page,
    like words in a paragraph, and the page is read once. Each word found is
    traced back to the piece it sits in and to where in that piece it is."""
    import cv2
    import numpy as np
    import pytesseract
    found = _read_grid(clean, pieces)
    order = sorted((i for i in range(len(pieces)) if pieces[i][2] > LONG * pieces[i][3]),
                   key=lambda i: (pieces[i][1] // 40, pieces[i][0]))
    rows, row, x = [], [], 30
    for i in order:
        px, py, w, h = pieces[i]
        k = CELL / h
        tw = max(1, int(w * k))
        if row and x + tw > ROW_WIDTH:
            rows.append(row)
            row, x = [], 30
        row.append((x, x + tw, i, k))
        x += tw + 70
    if row:
        rows.append(row)
    for start in range(0, len(rows), ROWS):
        chunk = rows[start:start + ROWS]
        width = max(r[-1][1] for r in chunk) + 30
        page = np.full((len(chunk) * CELL * 3 + 60, width), 255, np.uint8)
        for r, cells in enumerate(chunk):
            top = 30 + r * CELL * 3 + CELL
            for x0, x1, i, k in cells:
                px, py, w, h = pieces[i]
                page[top:top + CELL, x0:x1] = cv2.resize(clean[py:py + h, px:px + w], (x1 - x0, CELL),
                                                         interpolation=cv2.INTER_CUBIC if k > 1 else cv2.INTER_AREA)
        d = pytesseract.image_to_data(page, config="--psm 6", output_type=pytesseract.Output.DICT)
        for j, text in enumerate(d["text"]):
            text = text.strip()
            if not text:
                continue
            cx, cy = d["left"][j] + d["width"][j] / 2, d["top"][j] + d["height"][j] / 2
            r = int((cy - 30) // (CELL * 3))
            if not 0 <= r < len(chunk):
                continue
            cell = next((c for c in chunk[r] if c[0] - 25 <= cx <= c[1] + 25), None)
            if cell is None:
                continue
            x0, x1, i, k = cell
            found.setdefault(i, []).append((text, pieces[i][0] + max(0, d["left"][j] - x0) / k, d["width"][j] / k))
    return {i: sorted(v, key=lambda t: t[1]) for i, v in found.items()}


STRIP_IN, LAP_IN = 3.0, 1.0     # the sheet is gone over in bands this tall, lapped by this much


def _clean_and_pieces(gray, dpi):
    """The cleaned sheet and its pieces of lettering, worked out a band at a time.

    Sorting ink into lettering and linework needs a map four times the size of
    the picture; for a whole 24x36 sheet that is 140 MB, twice over, on a
    hosted copy with about 1 GB to its name. So the sheet is taken in
    full-width bands. Lettering runs across the sheet, so a band never cuts a
    line of it short; bands overlap by more than the tallest lettering kept,
    and a piece belongs to the band its middle is in, so nothing is read
    twice and nothing at a seam is lost. A line of the drawing cut by a seam
    is still far longer than any letter in both bands, and still goes."""
    import numpy as np
    H = gray.shape[0]
    band, lap = max(200, int(STRIP_IN * dpi)), int(LAP_IN * dpi)
    clean = np.full_like(gray, 255)
    pieces = []
    for y0 in range(0, H, band):
        ya, yb, y1 = max(0, y0 - lap), min(H, y0 + band + lap), min(H, y0 + band)
        part = _clean(gray[ya:yb], dpi)
        clean[y0:y1] = part[y0 - ya:y1 - ya]
        for (px, py, pw, ph) in _pieces(part, dpi):
            if y0 <= py + ya + ph / 2 < y1:
                pieces.append((px, py + ya, pw, ph))
        del part
    return clean, pieces[:9000]


def read_image(gray, dpi):
    """[(text, x, y, w, h)] in inches for one sheet, given as a grey picture."""
    clean, pieces = _clean_and_pieces(gray, dpi)
    words = []
    for i, tokens in (_read_pieces(clean, pieces).items() if pieces else ()):
        x, y, w, h = pieces[i]
        whole = "".join(t for t, _, _ in tokens)
        if 1 < len(tokens) <= 3 and _SHEETLIKE.fullmatch(whole.upper().replace("$", "S")):
            tokens = [(whole, x, w)]                  # S. and 1 read apart are one sheet number
        for t, tx, tw in tokens:
            m = _RUN_ON.fullmatch(t)
            if m:                                     # DETAIL8/S.3A: the space before a reference was lost
                cut = tw * len(m.group(1)) / len(t)
                words.append((m.group(1), tx / dpi, y / dpi, max(cut, 1) / dpi, h / dpi))
                t, tx, tw = m.group(2), tx + cut, tw - cut
            words.append((t, tx / dpi, y / dpi, max(tw, 1) / dpi, h / dpi))
    words = _with_faint_number(gray, dpi, words)
    words.sort(key=lambda w: (round(w[2] * 4), w[1]))
    return [(t, round(x, 3), round(y, 3), round(w, 3), round(h, 3)) for t, x, y, w, h in words[:20000]]


_RUN_ON = re.compile(r"([A-Za-z]{3,})(\d{1,2}[A-Za-z]?/[A-Za-z$]{1,3}[-.]?\d.*)")
_LEFT = re.compile(r"[A-Z]{1,3}\W?")
_RIGHT = re.compile(r"\W?(\d{1,3}(?:\.\d{1,2})?[A-Z]?)")


def _with_faint_number(gray, dpi, words):
    """A title block's sheet number is often set in an outlined or hatch-filled
    face: large, and too faint to survive the black-and-white cut the rest of
    the sheet is read at, so A-101 comes back as scraps. The title block corner
    is gone over once more, softened first so the letters fill in, and only a
    sheet number found there is taken, in place of the scraps."""
    import cv2
    import numpy as np
    H, W = gray.shape
    y0, x0 = max(0, H - int(6 * dpi)), max(0, W - int(7 * dpi))
    soft = cv2.GaussianBlur(gray[y0:, x0:], (0, 0), 2.0 * dpi / 200.0)
    clean = _clean(np.where(soft < 215, 0, 255).astype(np.uint8), dpi)
    pieces = [p for p in _pieces(clean, dpi) if p[3] > 0.16 * dpi and p[2] <= LONG * p[3]]
    if not pieces:
        return words
    got = []
    for i, tokens in _read_grid(clean, pieces).items():
        px, py, pw, ph = pieces[i]
        got.append(("".join(t for t, _, _ in sorted(tokens, key=lambda t: t[1])).upper().replace("$", "S"),
                    px + x0, py + y0, pw, ph))
    got.sort(key=lambda g: (round(g[2] / (0.2 * dpi)), g[1]))
    found = []
    for a, b in zip(got, got[1:] + [None]):
        whole = None
        if b and _LEFT.fullmatch(a[0]) and abs(a[2] - b[2]) < 0.5 * a[4] and b[1] - (a[1] + a[3]) < 1.5 * a[4]:
            m = _RIGHT.fullmatch(b[0].replace("O", "0"))
            if m:                                     # A- and -101: one number read as two pieces
                whole = (a[0][:-1] + "-" + m.group(1), a[1], min(a[2], b[2]), b[1] + b[3] - a[1], max(a[4], b[4]))
        if whole is None and _SHEETLIKE.fullmatch(a[0]) and re.search(r"[A-Z]", a[0]):
            whole = a
        if whole:
            found.append(whole)
    if not found:
        return words
    inside = lambda w, f: f[1] - 0.05 * dpi <= (w[1] + w[3] / 2) * dpi <= f[1] + f[3] + 0.05 * dpi and \
        f[2] - 0.05 * dpi <= (w[2] + w[4] / 2) * dpi <= f[2] + f[4] + 0.05 * dpi
    # Only where the ordinary reading has no sheet number of its own: this is a rescue, not a second opinion.
    found = [f for f in found if not any(inside(w, f) and _SHEETLIKE.fullmatch(w[0].upper().replace("$", "S"))
                                         for w in words)]
    words = [w for w in words if not any(inside(w, f) for f in found)]
    return words + [(t, x / dpi, y / dpi, w / dpi, h / dpi) for t, x, y, w, h in found]


def _grey(file_bytes, page_num, dpi):
    """The sheet as a grey picture, straight from the renderer's file into one
    array. Going by way of a colour picture, or of the renderer's output held
    in memory and then copied twice, costs three to six times the room."""
    import cv2
    import glob
    import tempfile
    path = ai._pdf_path(ai.doc_key(file_bytes), file_bytes)
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["pdftoppm", "-r", f"{dpi:.2f}", "-gray", "-f", str(int(page_num)), "-l", str(int(page_num)),
                        path, f"{tmp}/p"], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=180)
        made = glob.glob(f"{tmp}/p*.pgm")
        if not made:
            raise RuntimeError("the sheet could not be rendered")
        return cv2.imread(made[0], cv2.IMREAD_GRAYSCALE)


def read_page(file_bytes, page_num):
    import gc
    w_in, h_in = ai.page_inches(file_bytes, page_num)
    dpi = min(DPI, (MAX_PIXELS / max(1.0, w_in * h_in)) ** 0.5)
    gray = _grey(file_bytes, page_num, dpi)
    try:
        return read_image(gray, gray.shape[1] / w_in)
    finally:
        del gray
        gc.collect()


# ------------------------------------------------------------- the whole set

def _path(pid, sig):
    return f"projects/{pid}/ocr/{sig}.json.gz"


def _pack(pages):
    return gzip.compress(json.dumps({str(p): [list(w) for w in ws] for p, ws in pages.items()}).encode())


def _unpack(data):
    return {int(p): [tuple(w) for w in ws] for p, ws in json.loads(gzip.decompress(data).decode()).items()}


def load(proj, file_bytes):
    """Hand this set's saved reading to the plan room.

    The reading is held for the life of the process and shared; a busy copy
    with many sets open lets the oldest go. So "already loaded in this visit"
    is not trusted on its own: if the reading is no longer there it is fetched
    again, at most once a minute so a missing file is not asked for on every
    redraw."""
    key = ai.doc_key(file_bytes)
    if ai.read_pages(key):
        return
    tried = st.session_state.setdefault("_ocr_loaded", {})
    if not isinstance(tried, dict):
        tried = st.session_state["_ocr_loaded"] = {}
    import time
    if time.time() - tried.get(key, 0) < 60:
        return
    tried[key] = time.time()
    rec = proj.get("ocr") or {}
    if rec.get("path") and firebase.has_storage():
        try:
            data = firebase.download_bytes(rec["path"])
            if data:
                ai.set_read(key, _unpack(data))
        except Exception:
            pass


def run(proj, file_bytes, pages, progress_cb=None):
    """Read these pages and keep the result -> (pages read, words found)."""
    key, pid = ai.doc_key(file_bytes), proj["id"]
    got = dict(ai.read_pages(key))
    for i, p in enumerate(pages, 1):
        if progress_cb:
            progress_cb(i, len(pages))
        try:
            got[int(p)] = read_page(file_bytes, p)
        except Exception:
            got[int(p)] = []
    ai.set_read(key, got)
    path = None
    if firebase.has_storage():
        path = firebase.upload_bytes(_path(pid, proj.get("pdf_sig") or key), _pack(got), "application/gzip")
    return len(pages), sum(len(v) for v in got.values()), path
