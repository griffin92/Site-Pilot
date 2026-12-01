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
from sp_config import MATCH_DPI, WALL_DPI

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


# ------------------------------------------------------------------- walls

def _bands(mask, min_len, t_min, t_max, gap=0):
    """Long thin horizontal bands in a mask: [(row centre, x0, x1, thickness)].

    Every row is cut into runs of set pixels; runs at least `min_len` long
    are kept, and runs stacked directly on top of each other with about the
    same ends are one band. A band is a wall only if its thickness is in
    range -- too thin is a line, too thick is a filled area.
    """
    H, W = mask.shape
    edge = np.diff(np.pad(mask, ((0, 0), (1, 1))).astype(np.int8), axis=1)
    r0, c0 = np.nonzero(edge == 1)
    _, c1 = np.nonzero(edge == -1)                 # same order: row by row, left to right
    if gap and len(r0) > 1:
        # Close small breaks along each row first (a line crossing the wall),
        # so every row of a wall has the same ends and they stack into one
        # band of the wall's full thickness.
        new = np.r_[True, ~((r0[1:] == r0[:-1]) & (c0[1:] - c1[:-1] <= gap))]
        at = np.nonzero(new)[0]
        ink = np.add.reduceat(c1 - c0, at)             # how much of the closed-up run is really filled
        r0, c0, c1 = r0[new], c0[new], np.maximum.reduceat(c1, at)
    else:
        ink = c1 - c0
    keep = (c1 - c0) >= min_len
    rows, x0s, x1s, inks = r0[keep], c0[keep], c1[keep], ink[keep]
    open_, done = [], []                           # a band: [first row, last row, [x0...], [x1...], filled, spanned]
    slack = max(3, int(t_max))
    for r, a, b, k in zip(rows.tolist(), x0s.tolist(), x1s.tolist(), inks.tolist()):
        still = []
        hit = None
        for band in open_:
            if band[1] < r - 1:
                done.append(band)
                continue
            still.append(band)
            if hit is None and band[1] in (r - 1, r) and abs(band[2][-1] - a) <= slack \
                    and abs(band[3][-1] - b) <= slack:
                hit = band
        open_ = still
        if hit is not None:
            hit[1] = r
            hit[2].append(a)
            hit[3].append(b)
            hit[4] += k
            hit[5] += b - a
        else:
            open_.append([r, r, [a], [b], k, b - a])
    out = []
    for first, last, xa, xb, filled, spanned in done + open_:
        thick = last - first + 1
        # A wall is SOLID. Lettering or a dot pattern in the same shade can be
        # closed up into something wall-shaped, but it is mostly gaps.
        if t_min <= thick <= t_max and filled >= 0.85 * spanned:
            out.append(((first + last + 1) / 2.0, float(np.median(xa)), float(np.median(xb)), thick))
    return out


def find_walls(file_bytes, page, point, dpi=WALL_DPI):
    """Every wall drawn like the one that was clicked.

    `point` is [x, y] in inches, inside a wall's fill. On a partition plan
    new walls are a filled band (grey or black), and existing walls are two
    lines with nothing between them -- so the fill is what tells them apart.
    The clicked wall gives the fill's shade and its thickness; every straight
    band of that shade, about that thick and several times longer than it is
    thick, comes back as a run along its centre.

    -> ([[[x0, y0], [x1, y1]], ...] in inches, note or "")

    Horizontal and vertical walls only. A wall on an angle, or one drawn with
    a hatch or with no fill, has to be drawn by hand.
    """
    w_in, _ = ai.page_inches(file_bytes, page)
    img = ai._raster(ai.doc_key(file_bytes), file_bytes, page, max(200, round(w_in * dpi)))
    try:
        g = np.asarray(img.convert("L"))
    finally:
        img.close()
    scale = g.shape[1] / w_in
    cx, cy = int(point[0] * scale), int(point[1] * scale)
    if not (2 <= cx < g.shape[1] - 2 and 2 <= cy < g.shape[0] - 2):
        return [], "Click inside a wall."
    shade = int(np.median(g[cy - 2:cy + 3, cx - 2:cx + 3]))
    if shade > 232:
        return [], "That spot is blank paper. Click inside the fill of a wall."
    # a black fill is matched as "dark"; a grey one as "about this grey", so
    # that black linework running over a grey wall is not part of the wall
    mask = (g < 96) if shade < 70 else (np.abs(g.astype(np.int16) - shade) <= 26)

    def run_through(line, i):
        a = b = i
        while a > 0 and line[a - 1]:
            a -= 1
        while b < len(line) - 1 and line[b + 1]:
            b += 1
        return b - a + 1
    if not mask[cy, cx]:
        return [], "Click inside the fill of a wall, not on a line crossing it."
    thick = min(run_through(mask[cy], cx), run_through(mask[:, cy * 0 + cx], cy))
    if thick < 3:
        return [], "That is a line, not a filled wall. Zoom in and click inside the wall's fill."
    if thick > 1.5 * scale:
        return [], "That is a filled area, not a wall. Click inside one wall."
    t_min, t_max = max(3, 0.5 * thick), 2.3 * thick + 2
    min_len = max(3 * thick, 0.2 * scale)

    # A dimension line, a door swing or the outline of a wall teeing in cuts
    # the fill for a pixel or two, which would split one wall into pieces.
    # Pieces in line with each other and closer than about a wall-and-a-half
    # are one wall. A door opening is many times wider and still splits it.
    gap = max(0.04 * scale, 1.6 * thick)

    def joined(bands):
        out = []
        for c, a, b, _ in sorted(bands, key=lambda q: (round(q[0] / max(1.0, thick)), q[1])):
            last = out[-1] if out else None
            if last and abs(last[0] - c) <= 0.6 * thick and a - last[2] <= gap:
                last[2] = max(last[2], b)
            else:
                out.append([c, a, b])
        return out

    # pieces shorter than a full wall still count if they join up, so look for shorter ones
    piece = max(1.2 * thick, 4)
    # A black fill has no breaks to close (what crosses it is black too), and
    # closing breaks in a mask of ALL dark ink would weld unrelated linework.
    close = 0 if shade < 70 else int(gap)
    runs = []
    for yc, x0, x1 in joined(_bands(mask, piece, t_min, t_max, close)):
        if x1 - x0 >= min_len:
            runs.append([[x0 / scale, yc / scale], [x1 / scale, yc / scale]])
    for xc, y0, y1 in joined(_bands(np.ascontiguousarray(mask.T), piece, t_min, t_max, close)):
        if y1 - y0 >= min_len:
            runs.append([[xc / scale, y0 / scale], [xc / scale, y1 / scale]])
    if len(runs) > 500:
        return [], "More than 500 walls matched: that fill is used for more than walls on this sheet."
    if not runs:
        return [], "No straight walls with that fill were found. Draw them by hand with Draw a run."
    runs.sort(key=lambda r: (round(r[0][1]), r[0][0]))
    return [[[round(a[0], 3), round(a[1], 3)], [round(b[0], 3), round(b[1], 3)]] for a, b in runs], ""
