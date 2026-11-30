"""Find every look-alike of one symbol on a sheet.

The user boxes ONE receptacle (or floor sink, or diffuser). This finds the
other places on the sheet where the same ink appears, at any of the four
right-angle rotations a symbol takes when it follows a wall.

It is picture matching, done in numpy, with no AI: the boxed symbol is
reduced to its ink, and every position on the sheet is scored by how much of
that ink is present there. Positions that score well are then checked
against the full symbol, including for ink that should NOT be there, so a
dense hatch doesn't pass as a match just because it is dark everywhere.

It will miss a symbol that is partly covered by other linework and it can
flag something that only resembles one. That is why its results arrive as
"not started" markers the user can remove, never as progress.
"""
import numpy as np

import sp_ai as ai
from sp_config import MATCH_DPI

SAMPLE = 70            # template ink points used for the first pass
NEED = 0.82            # share of the symbol's ink that must be present
EXTRA = 0.30           # share of its blank area that may hold other ink
LIMIT = 400            # more matches than this and the box wasn't a symbol


def _grow(a):
    """Ink grown by a pixel, so a line drawn half a pixel over still counts."""
    d = a.copy()
    d[1:] |= a[:-1]
    d[:-1] |= a[1:]
    d[:, 1:] |= a[:, :-1]
    d[:, :-1] |= a[:, 1:]
    return d


def _trim(t):
    rows, cols = np.nonzero(t.any(axis=1))[0], np.nonzero(t.any(axis=0))[0]
    return t[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1]


def find_like(file_bytes, page, box, dpi=MATCH_DPI):
    """-> ([[x, y], ...] centres in inches, note or "").

    `box` is [x, y, w, h] in inches around one example of the symbol.
    """
    w_in, _ = ai.page_inches(file_bytes, page)
    img = ai._raster(ai.doc_key(file_bytes), file_bytes, page, max(200, round(w_in * dpi)))
    try:
        ink = np.asarray(img.convert("L")) < 150
    finally:
        img.close()
    scale = ink.shape[1] / w_in                       # true pixels per inch of this render
    x0, y0 = int(box[0] * scale), int(box[1] * scale)
    x1, y1 = int(np.ceil((box[0] + box[2]) * scale)), int(np.ceil((box[1] + box[3]) * scale))
    tmpl = ink[max(0, y0):y1, max(0, x0):x1]
    if tmpl.size == 0 or tmpl.sum() < 12:
        return [], "There is no linework inside that box. Box one symbol, tightly."
    tmpl = _trim(tmpl)
    if min(tmpl.shape) < 5:
        return [], "That is too small to tell apart from ordinary linework. Zoom in and box the whole symbol."

    near = _grow(ink).view(np.uint8)
    H, W = ink.shape
    rng = np.random.default_rng(7)                   # the same box always gives the same answer
    found = []                                       # (score, cy, cx)
    seen_shapes = []
    for rot in range(4):
        t = np.rot90(tmpl, rot)
        if any(t.shape == s.shape and (t == s).all() for s in seen_shapes):
            continue                                 # a symmetric symbol: this turn adds nothing
        seen_shapes.append(t)
        th, tw = t.shape
        pts = np.argwhere(t)
        if len(pts) > SAMPLE:
            pts = pts[rng.choice(len(pts), SAMPLE, replace=False)]
        acc = np.zeros((H, W), np.uint16)
        for dy, dx in pts:
            acc[:H - dy, :W - dx] += near[dy:, dx:]
        ys, xs = np.nonzero(acc[:H - th + 1, :W - tw + 1] >= int(np.ceil(NEED * len(pts))))
        if len(ys) > 60000:
            return [], "That matches most of the sheet. Box ONE whole symbol, not a line or a hatch."
        order = np.argsort(-acc[ys, xs].astype(np.int32), kind="stable")
        t_near, blank = _grow(t), ~_grow(t)
        n_ink, n_blank = int(t.sum()), max(1, int(blank.sum()))
        taken = np.zeros((H, W), bool)               # a match claims its own footprint
        for i in order:
            y, x = int(ys[i]), int(xs[i])
            cy, cx = y + th // 2, x + tw // 2
            if taken[cy, cx]:
                continue
            patch = ink[y:y + th, x:x + tw]
            hit = int((_grow(patch) & t).sum()) / n_ink
            if hit < NEED:
                continue
            extra = int((patch & blank).sum()) / n_blank
            missing = int((t & ~_grow(patch)).sum()) / n_ink
            if extra > EXTRA or missing > 1 - NEED:
                continue
            taken[max(0, cy - th // 2):cy + th // 2 + 1, max(0, cx - tw // 2):cx + tw // 2 + 1] = True
            found.append((hit - extra, cy, cx))
            if len(found) > LIMIT:
                return [], "More than 400 look-alikes: that box isn't distinctive enough. Box the whole symbol."
        del acc, t_near
    # the same spot can match at two rotations; keep the better one
    found.sort(reverse=True)
    keep, r2 = [], (max(tmpl.shape) * 0.6) ** 2
    for sc, cy, cx in found:
        if all((cy - ky) ** 2 + (cx - kx) ** 2 > r2 for _, ky, kx in keep):
            keep.append((sc, cy, cx))
    keep.sort(key=lambda k: (k[1] // 40, k[2]))
    return [[round(cx / scale, 3), round(cy / scale, 3)] for _, cy, cx in keep], ""
