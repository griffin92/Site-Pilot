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
  3. the sheet is also read whole, for the notes and titles.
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
BATCH = 12                      # sheets read before the result is saved and the page redrawn
DPI = 200
MAX_PIXELS = 36_000_000         # an ARCH D sheet at 200 dpi; bigger sheets are read a little coarser
BIGGEST = 0.8                   # the tallest lettering kept, in inches: a title block's sheet number
FEW_WORDS = 6                   # a sheet with fewer words than this in its text is read as a picture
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
        m, _, st_, _ = cv2.connectedComponentsWithStats(joined, connectivity=8)
        for i in range(1, m):
            x, y, w, h = (int(v) for v in st_[i][:4])
            if h < 0.035 * dpi or w > 9 * h or w < 0.25 * h:
                continue
            out.append((x, y, w, h))
    return out[:6000]


def _read_pieces(clean, pieces):
    """{piece index: [token, ...]} -- every piece set down in rows and read at once."""
    import cv2
    import numpy as np
    import pytesseract
    found = {}
    for start in range(0, len(pieces), PER_ROW * 40):
        chunk = pieces[start:start + PER_ROW * 40]
        tiles = []
        for (x, y, w, h) in chunk:
            k = CELL / h
            tiles.append(cv2.resize(clean[y:y + h, x:x + w], (max(1, int(w * k)), CELL),
                                    interpolation=cv2.INTER_CUBIC if k > 1 else cv2.INTER_AREA))
        cell_w = max(t.shape[1] for t in tiles) + 90
        rows = (len(tiles) + PER_ROW - 1) // PER_ROW
        page = np.full((rows * CELL * 3 + 60, PER_ROW * cell_w + 60), 255, np.uint8)
        for i, t in enumerate(tiles):
            r, col = divmod(i, PER_ROW)
            top = 30 + r * CELL * 3 + CELL
            page[top:top + CELL, 30 + col * cell_w:30 + col * cell_w + t.shape[1]] = t
        d = pytesseract.image_to_data(page, config="--psm 6", output_type=pytesseract.Output.DICT)
        for i, text in enumerate(d["text"]):
            text = text.strip()
            if not text:
                continue
            cx, cy = d["left"][i] + d["width"][i] / 2, d["top"][i] + d["height"][i] / 2
            col, r = int((cx - 30) // cell_w), int((cy - 30) // (CELL * 3))
            idx = start + r * PER_ROW + col
            if 0 <= col < PER_ROW and 0 <= r and idx < len(pieces):
                found.setdefault(idx, []).append((d["left"][i], text))
    return {i: [t for _, t in sorted(v)] for i, v in found.items()}


def read_image(gray, dpi):
    """[(text, x, y, w, h)] in inches for one sheet, given as a grey picture."""
    import numpy as np
    import pytesseract
    clean = _clean(gray, dpi)
    pieces = _pieces(clean, dpi)
    words, taken = [], np.zeros((clean.shape[0] // 8 + 2, clean.shape[1] // 8 + 2), bool)
    for i, tokens in _read_pieces(clean, pieces).items() if pieces else ():
        x, y, w, h = pieces[i]
        taken[y // 8:(y + h) // 8 + 1, x // 8:(x + w) // 8 + 1] = True
        whole = "".join(tokens)
        if len(tokens) > 1 and _SHEETLIKE.fullmatch(whole.upper().replace("$", "S")):
            tokens = [whole]                          # S. and 1 read apart are one sheet number
        total = sum(len(t) for t in tokens) + max(0, len(tokens) - 1)
        at = 0
        for t in tokens:                              # one box per token, shared out along the piece
            ww = w * len(t) / max(1, total)
            words.append((t, (x + w * at / max(1, total)) / dpi, y / dpi, ww / dpi, h / dpi))
            at += len(t) + 1
    # the whole sheet, for the notes and titles the pieces left out
    d = pytesseract.image_to_data(clean, config="--psm 11", output_type=pytesseract.Output.DICT)
    for i, text in enumerate(d["text"]):
        text = text.strip()
        if not text or float(d["conf"][i]) < 30:
            continue
        x, y, w, h = d["left"][i], d["top"][i], d["width"][i], d["height"][i]
        if taken[min(taken.shape[0] - 1, (y + h // 2) // 8), min(taken.shape[1] - 1, (x + w // 2) // 8)]:
            continue
        words.append((text, x / dpi, y / dpi, w / dpi, h / dpi))
    words.sort(key=lambda w: (round(w[2] * 4), w[1]))
    return [(t, round(x, 3), round(y, 3), round(w, 3), round(h, 3)) for t, x, y, w, h in words[:20000]]


def read_page(file_bytes, page_num):
    import numpy as np
    w_in, h_in = ai.page_inches(file_bytes, page_num)
    dpi = min(DPI, (MAX_PIXELS / max(1.0, w_in * h_in)) ** 0.5)
    img = ai._raster(ai.doc_key(file_bytes), file_bytes, int(page_num), int(w_in * dpi))
    try:
        gray = np.array(img.convert("L"))
    finally:
        img.close()
    return read_image(gray, gray.shape[1] / w_in)


# ------------------------------------------------------------- the whole set

def _path(pid, sig):
    return f"projects/{pid}/ocr/{sig}.json.gz"


def _pack(pages):
    return gzip.compress(json.dumps({str(p): [list(w) for w in ws] for p, ws in pages.items()}).encode())


def _unpack(data):
    return {int(p): [tuple(w) for w in ws] for p, ws in json.loads(gzip.decompress(data).decode()).items()}


def load(proj, file_bytes):
    """Hand this set's saved reading to the plan room. Once per visit."""
    key = ai.doc_key(file_bytes)
    done = st.session_state.setdefault("_ocr_loaded", set())
    if key in done:
        return
    done.add(key)
    if ai.read_pages(key):
        return                                        # read earlier in this visit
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
