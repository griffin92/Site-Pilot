"""Gemini wrapper: rendering, tiling, batching, retries, structured output.

MEMORY DISCIPLINE: every PDF page renders to a multi-MB in-memory image.
Holding a whole 100+ sheet set at once will get the process OOM-killed with
no Python traceback (a silent crash, which is miserable to debug). Every
function here processes in bounded batches, keeps only ENCODED bytes, and
frees each batch before the next one starts.

SPEED DISCIPLINE: Streamlit's cache hashes every argument on every call, and
pdf2image writes the whole PDF to a temp file on every render. With the PDF
bytes as the cache key, a 60 MB set paid both costs for each thumbnail. So
the set is fingerprinted once, written to disk once, and everything below
keys on the short fingerprint.
"""
import base64
import gc
import hashlib
import html
import io
import json
import math
import os
import re
import random
import subprocess
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED

import streamlit as st
from google import genai
from google.genai import types
from pdf2image import convert_from_path, pdfinfo_from_path
from PIL import Image

from sp_config import (MODEL_NAME, ANALYSIS_WIDTH, VIEWER_WIDTH, THUMB_WIDTH,
                       TITLE_BLOCK_DPI, MAX_RENDER_PX, TITLE_CROP_W, TITLE_CROP_H,
                       TITLE_CROP_MAX_PX, TITLE_CACHE_ENTRIES,
                       VIEWER_DPI, MAX_VIEWER_PX, VIEWER_QUALITY,
                       VIEWER_CACHE_ENTRIES, VIEWER_TILE_PX, VIEWER_OVERVIEW_PX,
                       VIEWER_OVERVIEW_QUALITY,
                       AI_OVERVIEW_PX, AI_TILE_DPI, AI_TILE_PX, AI_TILE_OVERLAP,
                       AI_TILE_MAX, AI_SMALL_PAGE_DPI, AI_JPEG_QUALITY,
                       DETAIL_BATCH, AI_WORKERS, AI_TIMEOUT_MS)

_client = None


def client():
    global _client
    # A copy whose license has ended is view only: nothing new is saved, so
    # nothing new is worked out either. Checked on every call, not only the
    # first, because the client is kept once built.
    import sp_license
    if sp_license.read_only():
        st.error((sp_license.notice() or ("", "The AI tools are off: this copy is view only."))[1])
        st.stop()
    # The screens hide the AI tools on a plan without them; this is the net
    # under that, so a tool that was missed can't run up a bill.
    import sp_plan
    if sp_plan.ai_blocked():
        st.info(f"That tool is not part of the {sp_plan.name()} plan.")
        st.stop()
    if _client is None:
        try:
            key = st.secrets["GEMINI_API_KEY"]
        except Exception:
            st.error("GEMINI_API_KEY not found. Add it to your app secrets.")
            st.stop()
        try:
            _client = genai.Client(
                api_key=key, http_options=types.HttpOptions(timeout=AI_TIMEOUT_MS))
        except TypeError:
            _client = genai.Client(api_key=key)
    return _client


def has_key():
    """Is there an AI key on this copy at all? (Asking never stops the page.)"""
    try:
        return bool(st.secrets["GEMINI_API_KEY"])
    except Exception:
        return False


# ------------------------------------------------------- the drawing on disk

_PDF_LOCK = threading.Lock()
_PDF_KEEP = 3


def doc_key(file_bytes):
    """Short fingerprint of a drawing set, computed once per session.

    Several sets can be in play at once (the project's set and a re-issue
    being compared with it), so a few fingerprints are remembered -- with
    only one, two sets used in turn would each be re-hashed, 60 MB at a
    time, on every call.
    """
    cache = st.session_state.setdefault("_doc_keys", {})
    k = (id(file_bytes), len(file_bytes))
    if k not in cache:
        while len(cache) >= 4:
            cache.pop(next(iter(cache)))
        cache[k] = hashlib.sha1(file_bytes).hexdigest()[:20]
    return cache[k]


def _pdf_path(key, file_bytes):
    """The drawing set as a file on disk, written once.

    The name comes from the set's fingerprint, not from anything held in this
    module -- so when the module is re-imported (which happens several times
    over while an update is landing) the file is found again instead of a
    60 MB set being written out afresh for every re-run.
    """
    path = os.path.join(tempfile.gettempdir(), f"sitepilot_{key}.pdf")
    try:
        if os.path.getsize(path) == len(file_bytes):
            return path
    except OSError:
        pass
    with _PDF_LOCK:
        try:
            if os.path.getsize(path) == len(file_bytes):
                return path
        except OSError:
            pass
        part = f"{path}.{os.getpid()}.{threading.get_ident()}.part"
        with open(part, "wb") as f:
            f.write(file_bytes)
        os.replace(part, path)
        # Keep only the newest few sets on disk. This also clears out what
        # earlier versions left behind: they wrote a fresh copy of the set
        # (sitepilot_<fingerprint>_<random>.pdf) every time this module was
        # re-imported and never removed it, so each update that landed on a
        # running app cost a set's worth of disk per open session.
        try:
            folder = tempfile.gettempdir()
            mine = sorted((os.path.join(folder, n) for n in os.listdir(folder)
                           if n.startswith("sitepilot_") and n.endswith(".pdf")),
                          key=os.path.getmtime, reverse=True)
            kept = 0
            for old in mine:
                leftover = "_" in os.path.basename(old)[len("sitepilot_"):]   # the old naming
                if old != path and (leftover or kept >= _PDF_KEEP - 1):
                    os.remove(old)
                elif old != path:
                    kept += 1
            for n in os.listdir(folder):               # a write that never finished
                if n.startswith("sitepilot_") and n.endswith(".part"):
                    full = os.path.join(folder, n)
                    if time.time() - os.path.getmtime(full) > 600:
                        os.remove(full)
        except OSError:
            pass
    return path


def _raster(key, file_bytes, page_num, width_px):
    """One page -> PIL image at the given pixel width. Never cached: bitmaps
    are tens of MB each, so callers encode or crop and let go.

    Rendered by resolution, not by asking for a width. Asked for a width, the
    renderer sizes the page as it lies in the file and turns it afterwards, so
    a sheet stored on its side (most sets plotted from CAD) came back half as
    wide again as asked for: six times slower, and every caller that places
    something on the picture by "inches times dots per inch" put it in the
    wrong place."""
    width_px = int(width_px)
    path = _pdf_path(key, file_bytes)
    try:
        w_in = (_doc_meta(key, file_bytes)["sizes"].get(int(page_num)) or (0,))[0]
    except Exception:
        w_in = 0
    if w_in and w_in > 1:
        img = convert_from_path(path, first_page=page_num, last_page=page_num, dpi=width_px / w_in)[0]
    else:
        img = convert_from_path(path, first_page=page_num, last_page=page_num, size=(width_px, None))[0]
    if img.width != width_px and width_px > 0:
        from PIL import Image
        img = img.resize((width_px, max(1, round(img.height * width_px / img.width))),
                         Image.BILINEAR if abs(img.width - width_px) <= 4 else Image.LANCZOS)
    return img


def _jpeg(img, quality):
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=quality, optimize=True)
    return buf.getvalue()


# ---------------------------------------------------------------- page facts

@st.cache_data(show_spinner=False, max_entries=4)
def _doc_meta(key, _file_bytes):
    """Page count and the PHYSICAL size of every page, in inches.

    Per page, not per set: a drawing set bound with a letter-size spec book
    or a tabloid cover has mixed sizes, and both the measuring tool and the
    tile maths need the real one. Rotation is applied so width is what you
    see on screen.
    """
    path = _pdf_path(key, _file_bytes)
    info = pdfinfo_from_path(path)
    pages = int(info["Pages"])
    sizes = {}
    try:
        full = pdfinfo_from_path(path, first_page=1, last_page=pages)
        for k, v in full.items():
            m = re.match(r"Page\s+(\d+)\s+size", k)
            if not m:
                continue
            n = int(m.group(1))
            dims = re.match(r"\s*([\d.]+)\s*x\s*([\d.]+)", str(v))
            if not dims:
                continue
            w, h = float(dims.group(1)) / 72.0, float(dims.group(2)) / 72.0
            rot = str(full.get(k.replace("size", "rot"), "0")).strip()
            if rot in ("90", "270"):
                w, h = h, w
            if w > 1 and h > 1:
                sizes[n] = (round(w, 3), round(h, 3))
    except Exception:
        pass
    return {"pages": pages, "sizes": sizes}


def page_count(file_bytes):
    """Raises ValueError with a plain message if this isn't a readable PDF."""
    try:
        return _doc_meta(doc_key(file_bytes), file_bytes)["pages"]
    except Exception as e:
        low = str(e).lower()
        if "password" in low or "encrypt" in low:
            raise ValueError("This PDF is password-protected. Export an unlocked copy "
                             "and upload that.") from e
        raise ValueError("This file couldn't be opened as a PDF — it may be damaged "
                         "or only partly downloaded. Re-export it and try again.") from e


def join_pdfs(parts):
    """Several PDFs made into one, in the order given, so sheets in one set can
    point at sheets in another. Raises ValueError, in plain words, naming the
    file that could not be used. parts: [(name, bytes)]."""
    if len(parts) == 1:
        return parts[0][1]
    with tempfile.TemporaryDirectory() as tmp:
        paths = []
        for i, (name, data) in enumerate(parts):
            try:
                page_count(data)
            except ValueError as e:
                raise ValueError(f"{name}: {e}") from e
            path = os.path.join(tmp, f"{i:03d}.pdf")
            with open(path, "wb") as f:
                f.write(data)
            paths.append(path)
        out = os.path.join(tmp, "joined.pdf")
        try:
            done = subprocess.run(["pdfunite", *paths, out], capture_output=True, timeout=600)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise ValueError("The files couldn't be joined here. Combine them into one PDF "
                             "and upload that.") from e
        if done.returncode != 0 or not os.path.exists(out):
            raise ValueError("The files couldn't be joined here. Combine them into one PDF "
                             "and upload that.")
        with open(out, "rb") as f:
            return f.read()


def joined_name(names):
    """What a set made of several files is called."""
    names = [re.sub(r"\.pdf$", "", n, flags=re.I) for n in names]
    if len(names) == 1:
        return names[0] + ".pdf"
    label = " + ".join(names)
    return (label if len(label) <= 90 else f"{names[0]} + {len(names) - 1} more") + ".pdf"


def page_inches(file_bytes, page_num=1):
    """(width, height) of one sheet in inches. Falls back to ARCH D."""
    try:
        sizes = _doc_meta(doc_key(file_bytes), file_bytes)["sizes"]
        return sizes.get(int(page_num)) or sizes.get(1) or (36.0, 24.0)
    except Exception:
        return 36.0, 24.0


# cache_resource, not cache_data: the result is read-only and can be ~10,000
# tuples on a busy sheet. cache_data hands back a fresh COPY on every call,
# and copying that list dozens of times per click is what made the whole app
# stutter.
# Sheets with no text of their own, read as pictures (sp_ocr): {doc key: {page: words}}.
# Held for the life of the process and shared by everyone looking at the set.
@st.cache_resource(show_spinner=False)
def _read_store():
    return {}


def read_pages(key):
    return _read_store().get(key) or {}


def was_read(file_bytes, page_num):
    """True when this sheet's words came from reading a picture, not from its text."""
    return int(page_num) in read_pages(doc_key(file_bytes))


def set_read(key, pages):
    store = _read_store()
    store[key] = dict(pages)
    while len(store) > 12:
        store.pop(next(iter(store)))
    _page_words.clear()
    _page_text.clear()


def _beside(seen, words):
    """The words read from a picture of the sheet that are not already there as
    real text. A sheet with a real title block and a drawing made of shapes has
    both, and the real text is the better reading where the two overlap."""
    if not words:
        return list(seen)
    taken = set()
    for _, x, y, w, h in words:
        for gx in range(int(x * 4), int((x + w) * 4) + 1):
            for gy in range(int(y * 4), int((y + h) * 4) + 1):
                taken.add((gx, gy))
    return [s for s in seen if (int((s[1] + s[3] / 2) * 4), int((s[2] + s[4] / 2) * 4)) not in taken]


def read_stamp(file_bytes, page_num=None):
    """A number that changes when what was read from pictures changes, for
    anything cached that depends on it."""
    seen = read_pages(doc_key(file_bytes))
    if page_num is not None:
        return len(seen.get(int(page_num)) or ())
    return sum(len(v) for v in seen.values())


def _reference_words(words):
    """Keep what a reference is built from: anything with a digit, one- and
    two-character tags, and SCALE, which marks a view's title."""
    return [w for w in words if len(w[0]) <= 18 and (re.search(r"\d", w[0]) or len(w[0]) <= 2
                                                     or w[0].upper().startswith("SCALE"))][:12000]


@st.cache_resource(show_spinner=False, max_entries=400)
def _page_words(key, page_num, _file_bytes):
    """[(text, x, y, w, h)] in inches from the sheet's top-left, for words
    that could be part of a sheet reference or a view title. Vector PDFs only -- a scanned set has no
    text layer and returns nothing, which is a fine outcome."""
    try:
        out = subprocess.run(
            ["pdftotext", "-bbox", "-f", str(page_num), "-l", str(page_num),
             _pdf_path(key, _file_bytes), "-"],
            capture_output=True, timeout=12).stdout.decode("utf-8", "replace")
    except Exception:
        return []
    words = []
    for m in re.finditer(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" '
                         r'yMax="([\d.]+)">(.*?)</word>', out):
        text = html.unescape(m.group(5)).strip()
        # Keep what a reference is built from: anything with a digit (sheet
        # numbers, view numbers), one- and two-character tags (view letters),
        # and SCALE, which marks a view's title.
        if not text or len(text) > 18:
            continue
        if not (re.search(r"\d", text) or len(text) <= 2 or text.upper().startswith("SCALE")):
            continue
        x0, y0, x1, y1 = (float(m.group(i)) / 72.0 for i in range(1, 5))
        words.append((text, round(x0, 3), round(y0, 3), round(x1 - x0, 3), round(y1 - y0, 3)))
        if len(words) >= 12000:
            break
    seen = read_pages(key).get(int(page_num))
    if seen:
        return (words + _reference_words(_beside(seen, words)))[:12000]   # plus what was read from the picture
    return words


def page_words(file_bytes, page_num):
    return _page_words(doc_key(file_bytes), page_num, file_bytes)


@st.cache_resource(show_spinner=False, max_entries=40)
def _page_text(key, page_num, _file_bytes):
    """EVERY word on the sheet with its position, in reading order. Used to
    find a quoted phrase on the drawing, so nothing is filtered out. Only
    fetched for sheets an answer actually cites."""
    try:
        out = subprocess.run(
            ["pdftotext", "-bbox", "-f", str(page_num), "-l", str(page_num),
             _pdf_path(key, _file_bytes), "-"],
            capture_output=True, timeout=12).stdout.decode("utf-8", "replace")
    except Exception:
        return []
    words = []
    for m in re.finditer(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" '
                         r'yMax="([\d.]+)">(.*?)</word>', out):
        text = html.unescape(m.group(5)).strip()
        if not text:
            continue
        x0, y0, x1, y1 = (float(m.group(i)) / 72.0 for i in range(1, 5))
        words.append((text, round(x0, 3), round(y0, 3), round(x1 - x0, 3), round(y1 - y0, 3)))
        if len(words) >= 60000:
            break
    seen = read_pages(key).get(int(page_num))
    if seen:
        return words + _beside(seen, words)
    return words


def page_text(file_bytes, page_num):
    return _page_text(doc_key(file_bytes), page_num, file_bytes)


# ---------------------------------------------------------------- rendering

@st.cache_data(show_spinner=False, max_entries=12)
def _render_page(key, page_num, width, _file_bytes):
    return _raster(key, _file_bytes, page_num, width)


def render_page(file_bytes, page_num, width=ANALYSIS_WIDTH):
    """Whole sheet at a pixel width. Fine for layout; too coarse to read
    notes on a large sheet -- use sheet_parts() for anything the AI reads."""
    return _render_page(doc_key(file_bytes), page_num, width, file_bytes)


@st.cache_data(show_spinner=False, max_entries=240)
def _render_thumb(key, page_num, _file_bytes):
    img = _raster(key, _file_bytes, page_num, THUMB_WIDTH)
    try:
        return _jpeg(img, 70)
    finally:
        img.close()


def render_thumb(file_bytes, page_num):
    """JPEG bytes -- a few KB each, so the whole set can stay cached."""
    return _render_thumb(doc_key(file_bytes), page_num, file_bytes)


def _title_target_w(w_in):
    return int(max(ANALYSIS_WIDTH, min(w_in * TITLE_BLOCK_DPI, MAX_RENDER_PX)))


@st.cache_data(show_spinner=False, max_entries=TITLE_CACHE_ENTRIES)
def _render_title_block(key, page_num, w_in, _file_bytes):
    full = _raster(key, _file_bytes, page_num, _title_target_w(w_in))
    try:
        W, H = full.size
        crop = full.crop((int(W * (1 - TITLE_CROP_W)), int(H * (1 - TITLE_CROP_H)), W, H))
    finally:
        full.close()
        del full
        gc.collect()
    if crop.width > TITLE_CROP_MAX_PX:
        ratio = TITLE_CROP_MAX_PX / crop.width
        crop = crop.resize((TITLE_CROP_MAX_PX, max(1, int(crop.height * ratio))))
    return crop


def render_title_block(file_bytes, page_num):
    """Crop of the title block (bottom-right corner) at legible resolution.

    Title blocks sit in a known place, so this renders the page large, keeps
    only the corner, and throws the rest away: a fraction of the pixels at
    several times the DPI.
    """
    w_in, _ = page_inches(file_bytes, page_num)
    return _render_title_block(doc_key(file_bytes), page_num, w_in, file_bytes)


def title_block_dpi(file_bytes, page_num=1):
    """Effective DPI of the title-block crop -- for reporting, not logic."""
    w_in, _ = page_inches(file_bytes, page_num)
    crop_px = min(_title_target_w(w_in) * TITLE_CROP_W, TITLE_CROP_MAX_PX)
    return crop_px / max(0.1, w_in * TITLE_CROP_W)


def _data_url(jpeg):
    return "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")


# cache_resource, not cache_data: the result is several MB of text that is
# only ever read, and cache_data would copy all of it on every click.
@st.cache_resource(show_spinner=False, max_entries=VIEWER_CACHE_ENTRIES)
def _page_pieces(key, page_num, w_in, quality, _file_bytes):
    target = int(max(VIEWER_WIDTH, min(w_in * VIEWER_DPI, MAX_VIEWER_PX)))
    img = _raster(key, _file_bytes, page_num, target)
    try:
        w, h = img.size
        t = VIEWER_TILE_PX
        cols, rows = -(-w // t), -(-h // t)
        tiles = []
        for r in range(rows):
            for c in range(cols):
                piece = img.crop((c * t, r * t, min(w, (c + 1) * t), min(h, (r + 1) * t)))
                tiles.append(_data_url(_jpeg(piece, quality)))
                piece.close()
        ow = min(w, VIEWER_OVERVIEW_PX)
        small = img if ow == w else img.resize((ow, max(1, round(h * ow / w))), Image.LANCZOS)
        overview = _data_url(_jpeg(small, VIEWER_OVERVIEW_QUALITY))
        return {"w": w, "h": h, "tile": t, "cols": cols, "rows": rows,
                "ow": ow, "overview": overview, "tiles": tiles}
    finally:
        img.close()
        del img
        gc.collect()


def page_pieces(file_bytes, page_num, quality=VIEWER_QUALITY):
    """One sheet for the viewer, rendered at real DPI and cut up for the browser.

    Returns {"w", "h"} (full size in pixels), a low-resolution "overview" of
    the whole sheet, and "tiles": full-resolution pieces in reading order,
    "cols" x "rows" of them, each "tile" pixels square except at the right and
    bottom edges. All images are data URLs.

    The viewer zooms in the browser, so sharpness at 4x is set entirely by the
    detail in the tiles. They are cut from one render so they meet exactly.
    The result is shared between sessions: READ ONLY, never modify it.
    """
    w_in, _ = page_inches(file_bytes, page_num)
    return _page_pieces(doc_key(file_bytes), page_num, w_in, quality, file_bytes)


# ------------------------------------------------------ what the AI is shown

def tile_grid(w_in, h_in):
    """(render_width_px, cols, rows) for one sheet, or (px, 1, 1) when the
    page is small enough to go as a single sharp image."""
    small_w = w_in * AI_SMALL_PAGE_DPI
    small_h = h_in * AI_SMALL_PAGE_DPI
    if max(small_w, small_h) <= AI_TILE_PX * 1.6:
        return int(small_w), 1, 1
    dpi = AI_TILE_DPI
    while True:
        W, H = w_in * dpi, h_in * dpi
        cols = max(1, math.ceil(W / AI_TILE_PX - 0.15))
        rows = max(1, math.ceil(H / AI_TILE_PX - 0.15))
        if cols * rows <= AI_TILE_MAX or dpi <= 60:
            return int(W), cols, rows
        dpi -= 10


@st.cache_data(show_spinner=False, max_entries=24)
def _sheet_images(key, page_num, w_in, h_in, detail, _file_bytes):
    """[(caption, jpeg_bytes), ...] -- overview first, then tiles."""
    width, cols, rows = tile_grid(w_in, h_in) if detail else (AI_OVERVIEW_PX, 1, 1)
    out = []
    full = _raster(key, _file_bytes, page_num, max(width, AI_OVERVIEW_PX if not detail else width))
    try:
        W, H = full.size
        if cols * rows == 1:
            out.append(("whole sheet", _jpeg(full, AI_JPEG_QUALITY)))
            return out
        ov = full.resize((AI_OVERVIEW_PX, max(1, int(H * AI_OVERVIEW_PX / W))))
        out.append(("overview of the whole sheet", _jpeg(ov, AI_JPEG_QUALITY)))
        ov.close()
        tw, th = W / cols, H / rows
        ox, oy = tw * AI_TILE_OVERLAP, th * AI_TILE_OVERLAP
        for r in range(rows):
            for c in range(cols):
                box = (int(max(0, c * tw - ox)), int(max(0, r * th - oy)),
                       int(min(W, (c + 1) * tw + ox)), int(min(H, (r + 1) * th + oy)))
                tile = full.crop(box)
                vert = "top" if r == 0 else ("bottom" if r == rows - 1 else "middle")
                horiz = "left" if c == 0 else ("right" if c == cols - 1 else "centre")
                out.append((f"enlarged {vert}-{horiz} portion (row {r + 1} of {rows}, "
                            f"column {c + 1} of {cols})", _jpeg(tile, AI_JPEG_QUALITY)))
                tile.close()
        return out
    finally:
        full.close()
        del full
        gc.collect()


TILE_NOTE = ("HOW THE SHEETS ARE PROVIDED: each sheet is one overview image followed by "
             "enlarged, slightly overlapping portions of THAT SAME sheet. The enlargements "
             "are not additional drawings. Use the overview for layout and for counting; "
             "use the enlargements to read text, tags, schedules and dimension strings. "
             "Never count an item twice because it appears in both an overview and an "
             "enlargement, or in two overlapping enlargements.")


def sheet_parts(file_bytes, page_num, label, detail=True):
    """Content parts for one sheet: captions interleaved with images, so the
    model always knows which sheet and which part of it it is looking at."""
    w_in, h_in = page_inches(file_bytes, page_num)
    images = _sheet_images(doc_key(file_bytes), page_num, w_in, h_in, bool(detail), file_bytes)
    parts = []
    for caption, data in images:
        parts.append(f"[SHEET: {label} — {caption}]")
        parts.append(types.Part.from_bytes(data=data, mime_type="image/jpeg"))
    return parts


def images_per_sheet(file_bytes, page_num, detail=True):
    if not detail:
        return 1
    _, cols, rows = tile_grid(*page_inches(file_bytes, page_num))
    return 1 if cols * rows == 1 else cols * rows + 1


# ------------------------------------------------------------------ calling

def classify_error(exc):
    """Sort an API failure into something we can act on and explain.

    This matters because the three cases need completely different responses:
    a rate limit wants backoff, an exhausted quota wants you to stop and wait,
    and an unreadable drawing wants a manual override. Previously all three
    surfaced identically as 'couldn't be read'.
    """
    msg = str(exc).lower()

    # Prefer the SDK's structured code over string sniffing when it exists.
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    try:
        code = int(code)
    except (TypeError, ValueError):
        code = None

    def has_status(n):
        """Match an HTTP status as a standalone token.

        Bare substring matching was badly wrong: a request id containing
        '403' classified a generic 400 as an auth failure and stopped the
        run blaming the API key, and an id containing '503' made a 500 look
        like a transient timeout.
        """
        if code == n:
            return True
        return re.search(rf"(?<!\d){n}(?!\d)", msg) is not None

    # Gemini sends BOTH per-minute throttling and daily exhaustion as
    # "429 RESOURCE_EXHAUSTED: Quota exceeded", so the wording -- not the
    # status -- is what separates them. Getting this backwards is costly in
    # both directions: treating a daily limit as transient retries until
    # midnight, and treating a per-minute limit as fatal aborts a run that
    # would have succeeded after a short backoff.
    flat = msg.replace(" ", "").replace("_", "").replace("-", "")
    per_day = "perday" in flat or "daily" in flat
    per_minute = "perminute" in flat or "permin" in flat or "persecond" in flat
    quota_words = ("quota exceeded" in msg or "resource_exhausted" in msg
                   or "billing" in msg)

    if has_status(429) or "rate limit" in msg or "too many requests" in msg:
        # Fatal only when it's a daily cap, or an unqualified quota error
        # with no per-minute hint (safer to stop than to hammer it).
        if per_day or (quota_words and not per_minute):
            return "quota"
        return "rate_limit"
    if quota_words:
        return "quota"
    if "deadline" in msg or "timeout" in msg or "timed out" in msg \
            or has_status(504) or has_status(503):
        return "timeout"
    if "api key" in msg or "unauthenticated" in msg or "permission denied" in msg \
            or has_status(401) or has_status(403):
        return "auth"
    if "is not supported" in msg or "invalid model" in msg \
            or (has_status(404) and "model" in msg):
        return "model"
    if "safety" in msg or "blocked" in msg or "recitation" in msg:
        return "blocked"
    if isinstance(exc, EmptyResponse):
        return "empty"
    if isinstance(exc, (json.JSONDecodeError, ValueError)) and "json" in type(exc).__name__.lower():
        return "unparseable"
    return "other"


def explain_error(kind, exc=None):
    """Plain-language cause, for the UI."""
    return {
        "rate_limit": "Hit Gemini's per-minute rate limit. Wait a minute and retry — "
                      "sheets already read are saved.",
        "quota": "Gemini refused the request for quota. If you're on the free tier the "
                 "daily cap resets at midnight Pacific; if you've enabled billing, check "
                 "that your API KEY belongs to the project you enabled it on — they're "
                 "often different. Your limits: aistudio.google.com/rate-limit",
        "auth": "The API key was rejected. Check GEMINI_API_KEY in your Streamlit secrets.",
        "model": f"The model '{MODEL_NAME}' was rejected — it may have been retired. "
                 f"Check ai.google.dev/gemini-api/docs/deprecations.",
        "blocked": "Gemini blocked the response for this content.",
        "timeout": "The request timed out. Usually transient — retry.",
        "empty": "Gemini answered with no text — usually a cut-off or filtered reply. "
                 "Retry, or narrow the sheet selection.",
        "unparseable": "The model answered, but not in a form that could be read. "
                       "Re-running usually clears it.",
    }.get(kind, f"Unexpected API error: {str(exc)[:160]}" if exc else "Unexpected API error.")


def raw_error_text(exc, limit=600):
    """Gemini's own words, for when my paraphrase is the thing that's wrong.

    Classification is a guess over error strings; the string itself is ground
    truth and names the exact quota metric that tripped. Without it, 'quota'
    and 'per-minute throttle' are indistinguishable from the UI and the user
    is left waiting until midnight for something a 60-second pause would fix.
    """
    if exc is None:
        return ""
    try:
        parts = [str(exc)]
        for attr in ("code", "status", "status_code", "reason", "message"):
            v = getattr(exc, attr, None)
            if v is not None and str(v) not in parts[0]:
                parts.append(f"{attr}={v}")
        return " | ".join(parts)[:limit]
    except Exception:
        return str(exc)[:limit]


class EmptyResponse(Exception):
    """The API answered, but with no text -- a safety block, a token cut-off,
    or an empty candidate. Has to be an error: `None` used to flow onward and
    surface as a crash somewhere unrelated, or as a blank 'result'."""


def _response_text(res):
    text = getattr(res, "text", None)
    if text is not None and str(text).strip():
        return text
    reason = ""
    try:
        cand = (getattr(res, "candidates", None) or [None])[0]
        reason = str(getattr(cand, "finish_reason", "") or "")
        if not reason:
            reason = str(getattr(getattr(res, "prompt_feedback", None), "block_reason", "") or "")
    except Exception:
        pass
    raise EmptyResponse(f"Gemini returned no text"
                        f"{' (finish reason: ' + reason + ')' if reason else ''}.")


def generate(contents, system_prompt, temperature=0.2, json_mode=False, retries=2):
    """Single call with backoff. Returns text, or raises the last exception."""
    import sp_jobtype                      # every instruction is told what kind of job this is
    cfg = {"system_instruction": system_prompt + sp_jobtype.ai_note(), "temperature": temperature}
    if json_mode:
        cfg["response_mime_type"] = "application/json"

    last = None
    for attempt in range(retries + 1):
        try:
            res = client().models.generate_content(
                model=MODEL_NAME,
                contents=contents,
                config=types.GenerateContentConfig(**cfg),
            )
            return _response_text(res)
        except Exception as e:
            last = e
            kind = classify_error(e)
            # Never burn retries on failures a retry cannot fix
            if kind in ("auth", "model", "quota"):
                break
            if attempt < retries:
                # 2s, 6s for rate limits; 1s, 3s otherwise, plus jitter
                base = 2.0 if kind == "rate_limit" else 1.0
                time.sleep(base * (3 ** attempt) + random.uniform(0, 0.6))
    raise last


def parse_json(raw):
    cleaned = str(raw).strip().replace("```json", "").replace("```", "").strip()
    return json.loads(cleaned)


def generate_json(contents, system_prompt, temperature=0.1, default=None,
                  with_error=False):
    """JSON-mode call that never raises.

    with_error=True returns (value, error) so callers can report WHY it failed
    instead of silently substituting the default.
    """
    try:
        value = parse_json(generate(contents, system_prompt, temperature, json_mode=True))
        return (value, None) if with_error else value
    except Exception as e:
        if with_error:
            return default, e
        return default


def unwrap_list(value):
    """Models sometimes wrap the array in a single-key object:
    {"items": [...]}. Returns the list, or None if there isn't one."""
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        for v in value.values():
            if isinstance(v, list):
                return v
    return None


# ------------------------------------------------------------ batched scans

FATAL = ("auth", "quota", "model")


def new_report():
    return {"batches": 0, "ok": 0, "failed": [], "error": None, "stopped_early": False}


def report_messages(report, noun="sheet group"):
    """Plain-language warnings for a scan report. Empty list == clean run.

    This is the single place a failed AI call becomes words on screen, so no
    engine can show an empty result and call it 'nothing found'.
    """
    if not report or not report.get("failed"):
        return []
    err = report.get("error") or {}
    n, total = len(report["failed"]), report.get("batches", 0)
    if report.get("ok", 0) == 0:
        head = f"**Nothing could be read — every {noun} failed.**"
    else:
        head = (f"**{n} of {total} {noun}s could not be read**, so this result is "
                f"incomplete: {'; '.join(report['failed'])[:160]}.")
    out = [f"{head} {err.get('message', '')}".strip()]
    if report.get("stopped_early"):
        out.append("Stopped early rather than spend calls that would fail the same way.")
    if err.get("raw"):
        out.append(f"Exact error from Gemini: `{err['raw'][:300]}`")
    return out


def _note_failure(report, names, exc):
    report["failed"].append(names)
    if exc is not None:
        kind = classify_error(exc)
        # Keep the most actionable cause, not merely the last one
        if report["error"] is None or kind in FATAL:
            report["error"] = {"kind": kind, "message": explain_error(kind, exc),
                               "raw": raw_error_text(exc)}
        if kind in FATAL:
            report["stopped_early"] = True
    elif report["error"] is None:
        report["error"] = {"kind": "unparseable", "raw": "",
                           "message": "The model answered, but not in a form that "
                                      "could be read. Re-running usually clears it."}


MAX_PAYLOAD_BYTES = 12_000_000   # inline requests cap at 20 MB once base64'd


def _part_bytes(parts):
    total = 0
    for part in parts:
        data = getattr(getattr(part, "inline_data", None), "data", None)
        if data:
            total += len(data)
    return total


def scan(file_bytes, pages, system_prompt, user_prompt, label_fn=None,
         detail=True, as_json=True, batch_size=None, temperature=0.15,
         progress_label="Analyzing sheets", json_text=False):
    """Run one prompt across many sheets, in bounded groups, in parallel.

    Returns (outputs, report). With as_json=True, outputs is a flat list of
    record dicts merged in PYTHON (no model 'merge pass' to drop or reword
    them). With as_json=False it is a list of (sheet_names, text) per group.

    Rendering stays on this thread -- it's CPU-bound and uses Streamlit's
    cache -- while the API calls, which are all waiting, run AI_WORKERS at a
    time. At most AI_WORKERS payloads exist at once, so memory stays flat no
    matter how long the set is. Groups are closed by sheet count OR by size,
    so a run of dense scanned sheets can't push a request over the API's
    inline limit.
    """
    label_fn = label_fn or (lambda p: f"Page {p}")
    size = batch_size or (DETAIL_BATCH if detail else 12)
    multi = len(pages) > size
    report = new_report()
    results = []

    client()                      # build on this thread: needs st.secrets
    bar = st.progress(0)
    status = st.empty()
    seen = 0

    def call(payload):
        if as_json:
            return generate_json(payload, system_prompt, temperature, default=None,
                                 with_error=True)
        try:
            # json_text: one JSON OBJECT per group, returned as text for the
            # caller to parse (as_json flattens arrays of records instead)
            return generate(payload, system_prompt, temperature, json_mode=json_text), None
        except Exception as e:
            return None, e

    def settle(fut, idx, names):
        got, err = fut.result()
        if as_json:
            rows = unwrap_list(got) if err is None else None
            if rows is None:
                _note_failure(report, names, err)
            else:
                results[idx] = [r for r in rows if isinstance(r, dict)]
                report["ok"] += 1
        elif err is not None or not got:
            _note_failure(report, names, err)
        else:
            results[idx] = (names, got)
            report["ok"] += 1

    def drain(pool_full_only):
        while pending and (not pool_full_only or len(pending) >= AI_WORKERS):
            finished, _ = wait(list(pending), return_when=FIRST_COMPLETED)
            for fut in finished:
                settle(fut, *pending.pop(fut))

    pending = {}
    group_pages, group_parts, group_bytes = [], [], 0

    def flush(pool):
        nonlocal group_pages, group_parts, group_bytes
        if not group_pages:
            return
        names = ", ".join(label_fn(p) for p in group_pages)
        report["batches"] += 1
        results.append(None)
        if report["stopped_early"]:
            report["failed"].append(names)
        else:
            prompt = (f"{user_prompt}\n\nThe sheets attached to this message are: {names}. "
                      f"Cite sheets by exactly these names.")
            if multi:
                prompt += (" They are one group from a larger set that is being read in "
                           "groups; report only what is on these sheets.")
            if detail:
                prompt += "\n\n" + TILE_NOTE
            pending[pool.submit(call, [prompt] + group_parts)] = (len(results) - 1, names)
        group_pages, group_parts, group_bytes = [], [], 0
        drain(pool_full_only=True)
        gc.collect()

    with ThreadPoolExecutor(max_workers=AI_WORKERS) as pool:
        for p in pages:
            seen += 1
            status.caption(f"{progress_label} — sheet {seen} of {len(pages)}: "
                           f"{label_fn(p)[:60]}")
            bar.progress(min(95, int(seen / len(pages) * 95)))
            if report["stopped_early"]:
                group_pages.append(p)
                continue
            try:
                parts = sheet_parts(file_bytes, p, label_fn(p), detail)
            except Exception as e:
                report["batches"] += 1
                results.append(None)
                _note_failure(report, label_fn(p), e)
                continue
            weight = _part_bytes(parts)
            if group_pages and (len(group_pages) >= size
                                or group_bytes + weight > MAX_PAYLOAD_BYTES):
                flush(pool)
            group_pages.append(p)
            group_parts.extend(parts)
            group_bytes += weight
        flush(pool)
        status.caption(f"{progress_label} — waiting on the last replies")
        drain(pool_full_only=False)

    bar.empty()
    status.empty()

    if as_json:
        records = []
        for rows in results:
            if rows:
                records.extend(rows)
        return records, report
    return [r for r in results if r], report


def merge_text(parts, system_prompt, instruction):
    """Text-only consolidation of per-group outputs. Returns (text, merged_ok)."""
    if len(parts) == 1:
        return parts[0][1], True
    combined = "\n\n---\n\n".join(f"[From sheets: {names}]\n{text}" for names, text in parts)
    try:
        return generate([f"{instruction}\n\n{combined}"], system_prompt, 0.1), True
    except Exception:
        return combined, False


def analyze_images(labeled_images, system_prompt, prompt_fn, batch_size=6, temperature=0.2):
    """Photos (PIL images already in memory), batched.

    prompt_fn(labels) builds the prompt for ONE batch, so every batch is told
    which photos it is actually holding. Returns (text, failed_count).
    """
    batches = [labeled_images[i:i + batch_size]
               for i in range(0, len(labeled_images), batch_size)]
    outputs, failed, last = [], 0, None
    for batch in batches:
        labels = [lbl for lbl, _ in batch]
        payload = [prompt_fn(labels)]
        for n, (lbl, img) in enumerate(batch, 1):
            payload.append(f"[PHOTO {n}: {lbl}]")
            payload.append(img)
        try:
            outputs.append(generate(payload, system_prompt, temperature))
        except Exception as e:
            failed += len(batch)
            last = e
        gc.collect()
    if not outputs:
        raise last or EmptyResponse("No photo batch returned a result.")
    if len(outputs) == 1:
        return outputs[0], failed
    combined = "\n\n---\n\n".join(outputs)
    try:
        return generate([f"Consolidate these photo observations into one report. Keep every "
                         f"photo reference.\n\n{combined}"], system_prompt, 0.1), failed
    except Exception:
        return combined, failed
