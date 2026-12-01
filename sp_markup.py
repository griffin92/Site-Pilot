"""Markups, sent out: one sheet with its clouds, arrows and notes, as a PDF.

The markups themselves are drawn and kept by the viewer (sp_viewer, "mk" in a
sheet's state). This module only turns a sheet plus its markups into a file
to email: the sheet is drawn at print resolution, the markups are drawn onto
it at the same paper sizes the screen uses, and a small stamp says whose
markup it is and when. Nothing is built until Export is pressed, and the
result is kept until the markups change.
"""
import io
import json
import math
import re
from datetime import date

import streamlit as st
from PIL import Image, ImageDraw, ImageFont

import sp_ai as ai
import sp_compat as compat
import sp_viewer as viewer

EXPORT_DPI = 150
MAX_PX = 7200                 # longest side; a 48" sheet still fits in memory
RED = (208, 2, 27)


def _font(size):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:                       # older Pillow: one small built-in size
        return ImageFont.load_default()


def _note(d, text, x, y, px):
    """A note with its top-left at x, y, on a white patch so it reads on linework."""
    font = _font(max(8, round(px)))
    try:
        box = d.textbbox((x, y), text, font=font)
    except Exception:
        box = (x, y, x + len(text) * px * 0.55, y + px)
    pad = px * 0.3
    d.rectangle([box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad], fill=(255, 255, 255))
    d.text((x, y), text, fill=RED, font=font)
    return box[2] - box[0]


def _cloud(d, a, b, ppi, lw):
    x0, x1 = sorted((a[0], b[0]))
    y0, y1 = sorted((a[1], b[1]))
    w, h = max(1.0, x1 - x0), max(1.0, y1 - y0)
    r0 = max(1.5, min(0.13 * ppi, min(w, h) / 4))
    nx, ny = max(2, round(w / (2 * r0))), max(2, round(h / (2 * r0)))
    rx, ry = w / nx / 2, h / ny / 2
    for i in range(nx):
        cx = x0 + rx * (2 * i + 1)
        d.arc([cx - rx, y0 - rx, cx + rx, y0 + rx], 180, 360, fill=RED, width=lw)
        d.arc([cx - rx, y1 - rx, cx + rx, y1 + rx], 0, 180, fill=RED, width=lw)
    for i in range(ny):
        cy = y0 + ry * (2 * i + 1)
        d.arc([x1 - ry, cy - ry, x1 + ry, cy + ry], 270, 90, fill=RED, width=lw)
        d.arc([x0 - ry, cy - ry, x0 + ry, cy + ry], 90, 270, fill=RED, width=lw)


def draw_markups(img, marks, w_in):
    """Draw the viewer's markups onto a PIL image of the whole sheet."""
    ppi = img.width / w_in
    d = ImageDraw.Draw(img)
    lw = max(2, round(0.022 * ppi))
    px = 0.15 * ppi
    P = lambda q: (q[0] * ppi, q[1] * ppi)
    for m in marks:
        a = P(m["pts"][0])
        b = P(m["pts"][1]) if len(m["pts"]) > 1 else None
        text = m.get("text") or ""
        if m["t"] == "cloud" and b:
            _cloud(d, a, b, ppi, lw)
            if text:
                _note(d, text, min(a[0], b[0]), min(a[1], b[1]) - px * 1.9, px)
        elif m["t"] == "arrow" and b:
            ang, hl = math.atan2(b[1] - a[1], b[0] - a[0]), max(9, 0.16 * ppi)
            d.line([a, b], fill=RED, width=lw)
            d.polygon([b, (b[0] - hl * math.cos(ang - 0.42), b[1] - hl * math.sin(ang - 0.42)),
                       (b[0] - hl * math.cos(ang + 0.42), b[1] - hl * math.sin(ang + 0.42))], fill=RED)
            if text:
                font = _font(max(8, round(px)))
                try:
                    tw = d.textlength(text, font=font)
                except Exception:
                    tw = len(text) * px * 0.55
                _note(d, text, a[0] + px * 0.4 if b[0] < a[0] else a[0] - px * 0.4 - tw, a[1] - px / 2, px)
        elif m["t"] == "text" and text:
            _note(d, text, a[0], a[1], px)
    return img


def _stamp(img, lines, w_in):
    """Bottom-left: what this is, whose, and when."""
    ppi = img.width / w_in
    d = ImageDraw.Draw(img)
    px = max(10, round(0.13 * ppi))
    font = _font(px)
    try:
        width = max(d.textlength(t, font=font) for t in lines)
    except Exception:
        width = max(len(t) for t in lines) * px * 0.55
    pad, gap = px * 0.6, px * 1.35
    x0, y1 = 0.35 * ppi, img.height - 0.35 * ppi
    y0 = y1 - gap * len(lines) - pad * 2 + (gap - px)
    d.rectangle([x0, y0, x0 + width + 2 * pad, y1], fill=(255, 255, 255), outline=RED, width=max(2, round(0.02 * ppi)))
    for k, t in enumerate(lines):
        d.text((x0 + pad, y0 + pad + k * gap), t, fill=RED, font=font)


def build_pdf(file_bytes, page, marks, stamp_lines, dpi=EXPORT_DPI):
    """-> PDF bytes: the sheet at print resolution with its markups on it."""
    w_in, h_in = ai.page_inches(file_bytes, page)
    width = int(min(w_in * dpi, MAX_PX, MAX_PX * w_in / max(w_in, h_in)))
    img = ai._raster(ai.doc_key(file_bytes), file_bytes, page, max(600, width)).convert("RGB")
    draw_markups(img, marks, w_in)
    if stamp_lines:
        _stamp(img, stamp_lines, w_in)
    buf = io.BytesIO()
    img.save(buf, format="PDF", resolution=img.width / w_in)     # so it prints at the sheet's own size
    img.close()
    return buf.getvalue()


def _file_name(label):
    stem = re.sub(r"[^A-Za-z0-9.\-]+", "_", str(label).split(" - ")[0]).strip("_") or "sheet"
    return f"{stem}_markup_{date.today():%Y-%m-%d}.pdf"


def panel(proj, file_bytes, page, label):
    """Under the viewer, after Export PDF is pressed in the markup palette."""
    pick = st.session_state.get("_mk_export")
    if not pick or pick.get("page") != int(page):
        return
    pid, sig = proj["id"], proj.get("pdf_sig", "")
    marks = (viewer._markups(pid, sig).get(int(page)) or {}).get("mk") or []
    with st.container(border=True):
        c1, c2, c3 = st.columns([4, 1.6, 1], vertical_alignment="center")
        if not marks:
            c1.markdown("**Export** — nothing is marked up on this sheet.")
        else:
            key = (sig, int(page), json.dumps(marks, sort_keys=True))
            made = st.session_state.get("_mk_pdf")
            if not made or made["key"] != key:
                who = sorted({m["by"] for m in marks if m.get("by")})
                lines = ["MARKED UP — NOT A CONTRACT DOCUMENT",
                         f"{proj.get('name', 'Project')}  |  {label}",
                         f"{date.today():%b} {date.today().day}, {date.today().year}"
                         + (f"  |  {', '.join(who)}" if who else "")]
                try:
                    with st.spinner("Drawing the sheet at print quality..."):
                        made = {"key": key, "pdf": build_pdf(file_bytes, int(page), marks, lines)}
                except Exception as e:
                    c1.error(f"That sheet couldn't be exported ({type(e).__name__}).")
                    made = None
                st.session_state._mk_pdf = made
            if made:
                n = len(marks)
                c1.markdown(f"**{label}** with {n} markup{'s' if n != 1 else ''}, as a PDF at the "
                            f"sheet's own size · {len(made['pdf']) / 1e6:.1f} MB")
                c2.download_button("Download PDF", made["pdf"], file_name=_file_name(label),
                                   mime="application/pdf", type="primary", key="mk_dl",
                                   **compat.stretch())
        if c3.button("Done", key="mk_done", **compat.stretch()):
            st.session_state.pop("_mk_export", None)
            st.session_state.pop("_mk_pdf", None)
            st.rerun()
