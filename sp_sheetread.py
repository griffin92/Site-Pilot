"""Sheet numbers and titles, read from the drawing's own text. No AI.

WHY. Every click-through in the plan room (3/A-501, a section bubble, SEE
S-201) needs to know which page is sheet A-501. That used to be learned only
by showing the AI a picture of each title block. A drawing set exported from
CAD already carries its lettering as text, so the same answer can be read
straight out of the file: free, the same every time, and done in the time it
takes to open the set.

HOW THE SHEET NUMBER IS TOLD APART from every other A-501 on the page. A title
block is a template: it sits in the same place on every sheet. The sheet
number is the one thing in it shaped like a sheet number that is DIFFERENT on
every sheet. So across the whole set we look for a spot on the page where a
sheet-shaped word appears on most sheets and hardly ever repeats. Callouts in
the drawings fail that test (they are never in the same place twice); the
project number, the paper size and the revision fail it too (same place, but
the same word every time).

MORE THAN ONE TITLE BLOCK IN A SET is normal: the structural and MEP sheets
usually come on their consultants' own borders. So there can be several such
spots, each covering its own group of sheets, and each group's title block is
worked out by itself. A small group has to sit at the right or bottom edge of
the sheet to count, where title blocks live.

A set too short for that test (one to three sheets) is read the simple way:
the largest sheet-shaped lettering in the bottom-right corner, and only when
nothing else there is close to it in size.

THE TITLE is the largest lettering next to the number that is not part of the
template (the template being the words that sit in the same place on many
sheets: firm name, address, the labels on the boxes). When that can't be told
with confidence the sheet is named by its number alone. A sheet named "A-501"
is right; a sheet named with the wrong title is not.

NEVER A GUESS. A page with no text (a scan), or with no word in the number's
spot, is left unnamed and reported back, so it can be read another way or
named by hand.

read(file_bytes, total_pages) -> (names, facts)
    names  {page: "A-101 - FLOOR PLAN"}  only the pages it is sure of
    facts  {"pages", "named", "titled", "blank": [pages with no text], "seconds",
            "stopped_at": the last page reached when the file was too slow to finish, else 0}
"""
import html
import math
import re
import statistics
import subprocess
import time

import os

import sp_ai as ai

# On unless the host says otherwise. (The test scripts that were written around
# the AI naming the sheets switch it off.)
ENABLED = os.environ.get("SP_TEXT_INDEX", "1") != "0"
VERSION = 2          # raised when the reading improves, so a set already read is read once more

# What a sheet number looks like: A-101, A101, A1.01, S-201A, FP-1, E0.1, A2-01
SHAPE = re.compile(r"[A-Z]{1,3}[-.]?\d{1,3}(?:[.\-]\d{1,3})?[A-Z]?")

_WORD = re.compile(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</word>')
_PAGE = re.compile(r'<page width="([\d.]+)" height="([\d.]+)"')

_CELL_X, _CELL_Y = 1.2, 0.35      # inches: how far the number may drift from sheet to sheet
_KEEP_SHAPED, _KEEP_NEAR = 400, 2500

# Words that label the boxes of a title block rather than fill them in.
_LABELS = {"SHEET", "TITLE", "DRAWING", "DWG", "NO", "NO.", "NUMBER", "NUM", "DATE", "SCALE",
           "DRAWN", "CHECKED", "BY", "PROJECT", "JOB", "REVISION", "REVISIONS", "REV", "ISSUE",
           "ISSUED", "COPYRIGHT", "SEAL", "OF", "APPROVED", "DESCRIPTION", "FILE", "PLOT",
           "PLOTTED", "NAME", "KEY", "NORTH", "AS", "NOTED", "SHOWN", "NTS", "N.T.S", "NONE",
           "PAGE", "SIZE", "PHASE", "STATUS"}
# Real titles made only of words from that list.
_WHOLE_TITLES = {"TITLE SHEET", "SHEET INDEX", "DRAWING INDEX", "PROJECT DATA", "KEY PLAN"}


def _norm(text):
    return re.sub(r"[^A-Z0-9]", "", str(text).upper())


def _shaped(text):
    """The sheet number in this word, or '' if it isn't one."""
    t = text.upper().strip(".,;:()[]")
    return t if 2 <= len(_norm(t)) <= 9 and SHAPE.fullmatch(t) else ""


class _Sheet:
    __slots__ = ("n", "W", "H", "shaped", "near", "words")

    def __init__(self, n, W, H):
        self.n, self.W, self.H = n, W, H
        self.shaped = []      # (number, x, y, w, h): every sheet-shaped word on the page
        self.near = []        # (text, x, y, w, h): every word toward the bottom-right
        self.words = 0


def _unsmudge(text):
    """A word read from a picture: the slips that only ever go one way."""
    return text.replace("$", "S").replace("\u00a7", "S").replace("\u2014", "-").replace("\u2013", "-")


def _take(cur, text, x0, y0, w, h):
    """One word of a sheet: count it, and keep it if the sheet number or the
    title could be made of it."""
    cur.words += 1
    if len(text) >= 3 and h > 1.6 * w:
        return                                         # lettering turned on its side
    num = _shaped(text) if len(text) <= 12 else ""
    if num and len(cur.shaped) < _KEEP_SHAPED:
        cur.shaped.append((num, x0, y0, w, h))
    if (cur.W - x0 <= max(11.0, 0.40 * cur.W) and cur.H - y0 <= max(6.5, 0.45 * cur.H)
            and len(cur.near) < _KEEP_NEAR):
        cur.near.append((text, x0, y0, w, h))


def _scan(file_bytes, first, last, progress_cb=None, limit=None):
    """One pass of pdftotext over the pages, keeping only what is needed."""
    key = ai.doc_key(file_bytes)
    path = ai._pdf_path(key, file_bytes)
    sheets, cur, n = [], None, first - 1
    limit = limit or max(120, min(1200, 6 * (last - first + 1)))
    started = time.time()
    try:
        proc = subprocess.Popen(["pdftotext", "-bbox", "-f", str(first), "-l", str(last), path, "-"],
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except Exception:
        return sheets
    try:
        for raw in proc.stdout:
            line = raw.decode("utf-8", "replace")
            if "<word" in line:
                if cur is None:
                    continue
                m = _WORD.search(line)
                if not m:
                    continue
                text = html.unescape(m.group(5)).strip()
                if not text:
                    continue
                x0, y0, x1, y1 = (float(m.group(i)) / 72.0 for i in range(1, 5))
                _take(cur, text, x0, y0, x1 - x0, y1 - y0)
            elif "<page" in line:
                m = _PAGE.search(line)
                n += 1
                cur = _Sheet(n, float(m.group(1)) / 72.0, float(m.group(2)) / 72.0) if m else None
                if cur:
                    sheets.append(cur)
                if progress_cb:
                    progress_cb(n - first + 1, last - first + 1)
                if time.time() - started > limit:
                    break                                      # keep what was read so far
    finally:
        try:
            proc.kill()
        except Exception:
            pass
    # A sheet with no text of its own may have been read as a picture (sp_ocr):
    # its title block is then read the same way as any other.
    seen = ai.read_pages(key)
    for s in sheets:
        if s.words < 6 and seen.get(s.n):
            s.words, s.shaped, s.near = 0, [], []
            for (text, x0, y0, w, h) in seen[s.n]:
                _take(s, _unsmudge(text), x0, y0, w, h)
    return sheets


# ------------------------------------------------------------ the number

def _slots(sheets, total):
    """{page: (group, word)}: the sheet number on each page, and which title
    block (group) it was read from. A set can have several title blocks, each
    with its number in a different spot."""
    whole = max(3, math.ceil(0.6 * total))          # a spot nearly every sheet has: taken anywhere
    part = max(3, math.ceil(0.08 * total))          # one consultant's sheets: only at an edge
    chosen = {}
    for sx in (0.0, 0.5):
        for sy in (0.0, 0.5):
            buckets = {}
            for s in sheets:
                for word in s.shaped:
                    _, x, y, w, h = word
                    rx, ry = s.W - (x + w / 2), s.H - (y + h / 2)     # from the bottom-right corner
                    slot = buckets.setdefault((int(rx / _CELL_X + sx), int(ry / _CELL_Y + sy)), {})
                    if s.n not in slot or h > slot[s.n][0][4]:
                        slot[s.n] = (word, rx <= max(11.0, 0.35 * s.W) or ry <= max(5.5, 0.30 * s.H))
            for key, slot in buckets.items():
                n = len(slot)
                if n < part:
                    continue
                if n < whole and not all(edge for _, edge in slot.values()):
                    continue
                distinct = len({_norm(w[0]) for w, _ in slot.values()})
                if distinct < n - max(1, n // 20):
                    continue                      # the same word on many sheets: not the sheet number
                height = statistics.median(w[4] for w, _ in slot.values())
                score = (n, round(height, 2))
                group = (sx, sy) + key
                for page, (word, _) in slot.items():
                    if page not in chosen or score > chosen[page][0]:
                        chosen[page] = (score, group, word)
    # The same spot turns up in more than one grid, so sheets from one title
    # block can carry different labels. Put together the ones whose numbers
    # sit in the same place.
    by_page = {s.n: s for s in sheets}
    where = {}
    for page, (_, group, word) in chosen.items():
        s = by_page[page]
        where.setdefault(group, []).append((s.W - (word[1] + word[3] / 2), s.H - (word[2] + word[4] / 2)))
    spot = {g: (statistics.median(x for x, _ in pts), statistics.median(y for _, y in pts))
            for g, pts in where.items()}
    same = {}
    for g in sorted(spot, key=lambda g: -len(where[g])):
        same[g] = next((k for k in same if same[k] == k and abs(spot[k][0] - spot[g][0]) <= _CELL_X
                        and abs(spot[k][1] - spot[g][1]) <= _CELL_Y), g)
    return {page: (same[group], word) for page, (_, group, word) in chosen.items()}


def _lone(s):
    """The sheet number on one sheet judged by itself, or None when it can't be told."""
    zone = [w for w in s.shaped
            if s.W - w[1] <= max(10.0, 0.35 * s.W) and s.H - w[2] <= max(5.0, 0.30 * s.H)]
    if not zone:
        return None
    zone.sort(key=lambda w: -w[4])
    top = zone[0]
    if top[4] < 0.14:
        return None                               # note-sized lettering: a callout, not a title block
    rival = next((w for w in zone[1:] if _norm(w[0]) != _norm(top[0])), None)
    if rival and rival[4] >= 0.85 * top[4]:
        return None
    return top


# -------------------------------------------------------------- the title

def _keys(s):
    """Every word toward the bottom-right of a sheet, with where it sits."""
    return {(text.upper(), round(s.W - x, 1), round(s.H - y, 1)) for text, x, y, w, h in s.near}


def _templates(sheets):
    """{page: the words of that sheet's title block}.

    The title block is whatever sits in the same place on many sheets. Sheets
    whose numbers happen to sit in the same spot can still be on different
    borders (the architect's and an engineer's both put the number bottom
    right), so the sheets are first sorted into borders by which repeated
    words they share, and each border's template is worked out from its own
    sheets. A border with fewer than three sheets has no template."""
    keys = {s.n: _keys(s) for s in sheets}
    count = {}
    for ks in keys.values():
        for k in ks:
            count[k] = count.get(k, 0) + 1
    repeated = {n: {k for k in ks if count[k] >= 3} for n, ks in keys.items()}
    out, left = {}, sorted(repeated, key=lambda n: -len(repeated[n]))
    while left:
        seed = left[0]
        family = [n for n in left
                  if n == seed or (len(repeated[n] & repeated[seed]) >= 5 and
                                   len(repeated[n] & repeated[seed]) >= 0.5 * min(len(repeated[n]), len(repeated[seed])))]
        left = [n for n in left if n not in family]
        template = set()
        if len(family) >= 3:
            need = max(3, math.ceil(0.4 * len(family)))
            tally = {}
            for n in family:
                for k in keys[n]:
                    tally[k] = tally.get(k, 0) + 1
            template = {k for k, c in tally.items() if c >= need}
        for n in family:
            out[n] = template
    return out


def _trim_low(values, gap):
    """Smallest value, after dropping strays that sit by themselves below the rest."""
    values = sorted(values)
    while len(values) > 3 and values[1] - values[0] > gap:
        values.pop(0)
    return values[0]


def _block(s, number, template):
    """(left, top, right, bottom) of the part of the title block the title can
    be in, worked out from where the block's own words are. None when there
    are too few of them to say what shape the block is."""
    _, nx, ny, nw, nh = number
    marks = [(x, y) for text, x, y, w, h in s.near
             if (text.upper(), round(s.W - x, 1), round(s.H - y, 1)) in template]
    if len(marks) < 6:
        return None
    # A strip down the right edge: its words stack up in the number's column.
    column = [(x, y) for x, y in marks if x >= nx - 2.5]
    if len(column) >= 6 and max(y for _, y in column) - min(y for _, y in column) >= 5.0:
        return (_trim_low([x for x, _ in column], 1.0) - 0.12, ny - 4.5, s.W, ny + nh + 1.5)
    # A strip along the bottom: its words run out to the left at the number's level.
    band = [(x, y) for x, y in marks if y >= ny - 1.6]
    if len(band) >= 6 and max(x for x, _ in band) - min(x for x, _ in band) >= 8.0:
        return (nx - 14.0, _trim_low([y for _, y in band], 0.8) - 0.12, s.W, s.H)
    # A box in the corner.
    box = [(x, y) for x, y in marks if x >= nx - 8.0 and y >= ny - 4.5]
    if len(box) >= 6:
        return (_trim_low([x for x, _ in box], 1.5) - 0.12, _trim_low([y for _, y in box], 1.0) - 0.12,
                s.W, s.H)
    return None


def _lines(words):
    """Words joined into the lines they were lettered as."""
    rows = []
    for word in sorted(words, key=lambda w: w[1]):
        text, x, y, w, h = word
        for row in rows:
            _, lx, ly, lw, lh = row[-1]
            level = abs((y + h / 2) - (ly + lh / 2)) <= 0.45 * max(h, lh)
            alike = 0.6 <= h / max(lh, 1e-6) <= 1.6
            gap = x - (lx + lw)
            if level and alike and -0.05 <= gap <= 1.6 * max(h, lh):
                row.append(word)
                break
        else:
            rows.append([word])
    out = []
    for row in rows:
        x0 = min(w[1] for w in row)
        y0 = min(w[2] for w in row)
        x1 = max(w[1] + w[3] for w in row)
        y1 = max(w[2] + w[4] for w in row)
        out.append((" ".join(w[0] for w in row), x0, y0, x1 - x0, y1 - y0,
                    statistics.median(w[4] for w in row)))
    return out


def _is_title(text):
    letters = sum(ch.isalpha() for ch in text)
    solid = sum(not ch.isspace() for ch in text)
    if letters < 3 or len(text) > 60 or letters < 0.6 * max(1, solid):
        return False
    words = [w.strip(".:,#").upper() for w in text.split()]
    if len(words) > 8 or words[0] in ("SCALE", "SCALE:"):
        return False
    if " ".join(words) in _WHOLE_TITLES:
        return True
    # "SHEET 3 OF 24", "AS NOTED": labels and numbers, with no word of its own
    return any(w not in _LABELS and sum(ch.isalpha() for ch in w) >= 3 for w in words)


def _candidates(s, number, template):
    """Lines near the number that could be the sheet's title."""
    _, nx, ny, nw, nh = number
    block = _block(s, number, template) if template else None
    if block:
        left, top, right, bottom = block
    else:
        # Nothing to say where the title block ends, so stay close: the same
        # line as the number, or directly over or under it.
        left, top, right, bottom = nx - 1.5, ny - 2.0, nx + nw + 5.0, ny + nh + 2.0
    words = []
    for word in s.near:
        text, x, y, w, h = word
        if not (left <= x and x + w <= right + 0.01 and top <= y and y + h <= bottom + 0.01):
            continue
        if word[1:] == number[1:]:
            continue
        if (text.upper(), round(s.W - x, 1), round(s.H - y, 1)) in template:
            continue
        words.append(word)
    floor = max(0.09, 0.3 * nh)
    return [ln for ln in _lines(words) if ln[5] >= floor and _is_title(ln[0])]


def _spots(s, ln):
    """Where a line sits, by its left end and by its middle (a centered title
    keeps its middle from sheet to sheet, a left-set one keeps its left end)."""
    text, x, y, w, h, _ = ln
    return (("L", round(s.W - x, 1), round(s.H - y, 1)),
            ("C", round(s.W - (x + w / 2), 1), round(s.H - y, 1)))


def _title(number, lines):
    """The title among these lines, or '' when it can't be told with confidence."""
    if not lines:
        return ""
    _, nx, ny, nw, nh = number
    tallest = max(ln[5] for ln in lines)
    lines = sorted((ln for ln in lines if ln[5] >= 0.8 * tallest), key=lambda ln: (ln[2], ln[1]))
    # Lines lettered one under the other are one title. Of several separate
    # groups, the one nearest the number is the title.
    groups = [[lines[0]]]
    for ln in lines[1:]:
        prev = groups[-1][-1]
        if ln[2] - (prev[2] + prev[4]) <= 1.8 * ln[5] and abs(ln[1] - prev[1]) <= 2.5:
            groups[-1].append(ln)
        else:
            groups.append([ln])

    def distance(group):
        gx = min(ln[1] for ln in group)
        gy = sum(ln[2] + ln[4] / 2 for ln in group) / len(group)
        return abs(gy - (ny + nh / 2)) + 0.3 * abs(gx - nx)

    group = min(groups, key=distance)
    if len(group) > 3:
        return ""
    title = re.sub(r"\s+", " ", " ".join(ln[0] for ln in group)).strip(" -:")
    return title[:60] if _norm(title) != _norm(number[0]) else ""


# ------------------------------------------------------------------ whole

_TITLE_WORD = re.compile(r"[A-Z][A-Z&'.,/\-]*|[A-Z]?[a-z][a-z&'.,/\-]*|\(?[A-Z]+\)?|\d[\d'\"./\-]*[A-Z]?|[&\-/]")


def _sound_title(title):
    """False for what a picture-read title block sometimes gives instead of a
    title: scraps like '- oO faa)'. A sheet number alone is better than that."""
    if not title:
        return False
    if title.count("(") != title.count(")"):
        return False
    toks = title.split()
    good = [t for t in toks if _TITLE_WORD.fullmatch(t)]
    real = [t for t in good if sum(ch.isalpha() for ch in t) >= 3]
    return bool(real) and len(good) >= 0.6 * len(toks)


_PREFIXED = re.compile(r"([A-Z]{1,3})([-.])(\d{2,3})")
_BARE = re.compile(r"[-.\u2013\u2014]?(\d{2,3})")


def _fill_gaps(file_bytes, total, numbers):
    """A sheet between two named ones whose own number lost its letters when
    read from a picture ('-102' between A-101 and A-103): give the letters back.
    Only when the digits sit where the neighbour's number sits and the result
    is a number no other sheet has. Adds to numbers in place; a filled entry
    carries a sixth field so it can be told from one that was read whole."""
    if not ai.read_pages(ai.doc_key(file_bytes)):
        return
    used = {_norm(w[0]) for w in numbers.values()}
    gaps = [p for p in range(1, total + 1) if p not in numbers
            and (p - 1 in numbers or p + 1 in numbers)][:40]
    for p in gaps:
        for q in (p - 1, p + 1):
            near = numbers.get(q)
            m = _PREFIXED.fullmatch(near[0].upper()) if near else None
            if not m or len(near) > 5:
                continue
            _, nx, ny, nw, nh = near[:5]
            try:
                words = ai.page_words(file_bytes, p)
            except Exception:
                break
            best = None
            for (text, x, y, w, h) in words:
                b = _BARE.fullmatch(text.strip())
                if not b or len(b.group(1)) != len(m.group(3)):
                    continue
                if abs(y - ny) > 0.6 or abs((x + w) - (nx + nw)) > 0.9 or not 0.6 <= h / max(nh, 1e-6) <= 1.6:
                    continue
                best = b.group(1)
                break
            if not best:
                continue
            made = f"{m.group(1)}{m.group(2)}{best}"
            if _norm(made) in used:
                continue
            numbers[p] = (made, nx, ny, nw, nh, "filled")
            used.add(_norm(made))
            break


def read(file_bytes, total_pages, progress_cb=None, only_pages=None):
    """Names for the sheets whose number can be read from the text.

    only_pages narrows which pages are NAMED; the whole set is still looked
    at, because the test for the sheet number needs every sheet.
    """
    started = time.time()
    total = int(total_pages)
    facts = {"pages": total, "named": 0, "titled": 0, "blank": [], "seconds": 0.0}
    if total < 1:
        return {}, facts
    sheets = _scan(file_bytes, 1, total, progress_cb)
    by_page = {s.n: s for s in sheets}
    facts["blank"] = [p for p in by_page if not by_page[p].words]     # reached, and nothing to read

    numbers, group_of = {}, {}
    if total >= 4:
        for page, (group, word) in _slots(sheets, total).items():
            numbers[page], group_of[page] = word, group
    if not numbers:
        for s in sheets:
            word = _lone(s)
            if word:
                numbers[s.n] = word
        # Read one at a time, the answers still have to look like a set.
        if len(numbers) > 1:
            distinct = len({_norm(w[0]) for w in numbers.values()})
            if distinct < len(numbers) - max(1, len(numbers) // 20):
                numbers = {}

    # Each title block is its own template: work it out from its own sheets.
    members = {}
    for page, group in group_of.items():
        members.setdefault(group, []).append(by_page[page])
    template = {}
    for group_sheets in members.values():
        template.update(_templates(group_sheets))
    found = {p: _candidates(by_page[p], word, template.get(p, set())) for p, word in numbers.items()}
    # Lettering that sits in one spot on several sheets and never changes is a
    # consultant's name or a stamp, not a title. A title's spot holds different
    # words on different sheets (even if DETAILS turns up on four of them).
    said = {}
    for p, lines in found.items():
        for ln in lines:
            for spot in _spots(by_page[p], ln):
                said.setdefault(spot, {}).setdefault(ln[0].upper(), set()).add(p)

    def fixed(p, ln):
        for spot in _spots(by_page[p], ln):
            texts = said.get(spot, {})
            if len(texts) != 1 or len(next(iter(texts.values()))) < 3:
                return False
        return True

    titles = {p: _title(numbers[p], [ln for ln in lines if not fixed(p, ln)])
              for p, lines in found.items()}
    # A "title" that is the same on most sheets is part of the title block that
    # got through. Better no titles than that one.
    given = [t for t in titles.values() if t]
    if len(given) >= 4:
        common = max(set(given), key=given.count)
        if given.count(common) > 0.5 * len(given):
            titles = {p: "" for p in titles}

    titles = {p: (t if _sound_title(t) else "") for p, t in titles.items()}
    _fill_gaps(file_bytes, total, numbers)

    wanted = set(int(p) for p in only_pages) if only_pages else None
    names = {}
    for p, word in numbers.items():
        if wanted is not None and p not in wanted:
            continue
        names[p] = f"{word[0]} - {titles[p]}"[:70] if titles.get(p) else word[0]
    facts["filled"] = sorted(p for p, w in numbers.items() if len(w) > 5)
    facts.update(named=len(names), titled=sum(1 for p in names if titles.get(p)),
                 seconds=round(time.time() - started, 1),
                 stopped_at=len(sheets) if len(sheets) < total else 0)   # a file too slow to finish
    return names, facts
