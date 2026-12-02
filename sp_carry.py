"""A re-issued drawing set, and the work that was done on the old one.

Everything drawn on a sheet -- measurements, tracked progress, markups, punch
pins, blocking marks, pre-cover photos -- belongs to the drawing set it was
made on, by that set's fingerprint. That is what stops last month's marks
landing on a different sheet that happens to have the same page number. It
also means that when the architect re-issues the set, the new sheets come up
clean. This module brings the work across.

WHEN A SET LEAVES (switched, removed, or replaced by a different upload), a
record of it is kept (`snapshot`): which sheets had work, each sheet's number
and size, and -- while the old PDF is still in hand -- a few hundred words
from each of those sheets with where they were printed.

WHEN THE NEW SET HAS ITS SHEET NAMES, the work is offered back (`offer`):
old sheet against new sheet, matched by SHEET NUMBER, never by page number,
with the pairing on screen to be corrected before anything moves.

WHERE A MARK LANDS. Positions are paper inches, so on an unchanged sheet a
mark lands where it was. But a re-issue often shifts a plan on its sheet, or
rearranges the details. So each mark is moved by what the words near it did:
the same words are found on the new sheet (the PDF's own text, no AI), and
the mark takes the middle displacement of the ones closest to it. A mark in
a part of the sheet where the words disagree, or on a sheet with no text at
all (a scan), is brought over where it sat and counted as one to check.
A sheet re-issued at a different size has its marks scaled, and every
measurement's scale factor adjusted so its feet and inches do not change.

Nothing is taken off the old set. Bringing work over twice does not double it.
"""
import json
import re
from datetime import datetime

import streamlit as st

import sp_ai as ai
import sp_blocking as blocking
import sp_compat as compat
import sp_firebase as firebase
import sp_projects as projects
import sp_progress as progress
import sp_punch as punch
import sp_viewer as viewer
from sp_config import COL_MARKUPS, COL_SETS, COL_SET_PAGES, COL_TRACK_PHOTOS

MAX_ANCHORS = 320          # words remembered per sheet
NEAR = 8                   # a mark follows the nearest this-many words
REACH = 9.0                # ...as long as they are within this many inches
AGREE = 0.15               # inches the near words may differ and still count as agreeing
KINDS = [("track", "progress mark"), ("meas", "measurement"), ("mk", "markup"),
         ("pins", "punch pin"), ("blocking", "blocking mark"), ("photos", "photo")]


def _tag(sig):
    return re.sub(r"[^A-Za-z0-9]", "", str(sig or ""))[:14] or "legacy"


def _same_set(doc_sig, sig):
    """Work saved before sets had fingerprints belongs to whichever set is leaving."""
    return not doc_sig or doc_sig == (sig or "legacy")


def _said(counts):
    bits = [f"{counts[k]} {word}{'s' if counts[k] != 1 else ''}" for k, word in KINDS if counts.get(k)]
    return ", ".join(bits) or "scale only"


# ---------------------------------------------------------- what is on a set

def _work(pid, sig):
    """{page: {"state", "counts", "legacy"}} for everything made on a set."""
    out = {}

    def at(page):
        return out.setdefault(int(page), {"state": None, "legacy": False, "updated": "",
                                          "counts": {k: 0 for k, _ in KINDS}})
    for doc in firebase.doc_list(COL_MARKUPS, where=("project_id", "==", pid), limit=2000):
        if not _same_set(doc.get("sig"), sig):
            continue
        try:
            page = int(doc["page"])
            state = viewer._clean_state(json.loads(doc.get("state_json") or "{}"))
        except (TypeError, ValueError, KeyError):
            continue
        slot = at(page)
        slot["legacy"] = slot["legacy"] or not doc.get("sig")
        if slot["state"] is not None and str(doc.get("updated", "")) <= slot["updated"]:
            continue                            # an older copy of the same sheet
        slot.update(state=state, updated=str(doc.get("updated", "")))
        slot["counts"].update(meas=len(state["items"]), track=len(state["track"]), mk=len(state["mk"]))
    for i in punch._items(pid):
        if i.get("page") and i.get("x") is not None and _same_set(i.get("sig"), sig):
            at(i["page"])["counts"]["pins"] += 1
    for i in blocking._items(pid):
        if i.get("page") and i.get("boxes") and _same_set(i.get("sig"), sig):
            at(i["page"])["counts"]["blocking"] += len(i["boxes"])
    for p in progress._photos(pid):
        if p.get("page") and _same_set(p.get("sig"), sig):
            at(p["page"])["counts"]["photos"] += 1
    return {p: w for p, w in out.items()
            if sum(w["counts"].values()) or (w["state"] and w["state"].get("scale"))}


def _anchors(file_bytes, page):
    """Words printed once on the sheet, with where: [[word, x, y], ...]."""
    try:
        words = ai.page_text(file_bytes, page)
    except Exception:
        return []
    seen = {}
    for text, x, y, w, h in words:
        tok = viewer._token(text)
        if len(tok) >= 3 and re.search(r"[A-Z0-9]", tok):
            seen.setdefault(tok, []).append((round(x + w / 2, 2), round(y + h / 2, 2)))
    once = [[tok, c[0][0], c[0][1]] for tok, c in seen.items() if len(c) == 1]
    if len(once) > MAX_ANCHORS:                 # thin them evenly, in reading order
        step = len(once) / MAX_ANCHORS
        once = [once[int(k * step)] for k in range(MAX_ANCHORS)]
    return once


# ------------------------------------------------------------ when a set leaves

def snapshot(proj, file_bytes=None):
    """Keep a record of the set that is about to leave the project, if any work
    was done on it. Safe to call more than once for the same set."""
    if not firebase.is_live():
        return None
    pid, sig = proj["id"], proj.get("pdf_sig") or ""
    index = proj.get("drawing_index") or {}
    note = proj.get("carry_from") or {}
    if not index or (not file_bytes and note.get("sig") == (sig or "legacy") and note.get("state") == "pending"):
        return None                             # nothing to go by, or already recorded with the PDF in hand
    work = _work(pid, sig)
    if not work:
        return None
    try:
        last = ai.page_count(file_bytes) if file_bytes else 0
    except ValueError:
        last = 0
    pages = {}
    for page, w in sorted(work.items()):
        label = str(index.get(str(page)) or f"Page {page}")
        info = {"label": label, "num": viewer.sheet_number(label), "counts": w["counts"], "anchors": 0}
        if 1 <= page <= last:
            info["w"], info["h"] = [round(v, 3) for v in ai.page_inches(file_bytes, page)]
            words = _anchors(file_bytes, page)
            if words and firebase.doc_set(COL_SET_PAGES, f"{pid}_{_tag(sig)}_{page}", {
                    "project_id": pid, "sig": sig or "legacy", "page": page,
                    "words_json": json.dumps(words, separators=(",", ":"))}):
                info["anchors"] = len(words)
        if w["legacy"]:
            # Saved before sets had fingerprints: say whose it was, so it stops
            # turning up on every set this project is ever given.
            firebase.doc_update(COL_MARKUPS, viewer._doc_id(pid, "", page), {"sig": sig or "legacy"})
        pages[str(page)] = info
    marks = sum(sum(i["counts"].values()) for i in pages.values())
    meta = {"project_id": pid, "sig": sig or "legacy", "name": proj.get("pdf_name") or "the previous set",
            "left": datetime.now().isoformat(timespec="seconds"), "pages": pages, "state": "pending"}
    if not firebase.doc_set(COL_SETS, f"{pid}_{_tag(sig)}", meta):
        return None
    projects.update_project(pid, carry_from={"sig": sig or "legacy", "name": meta["name"], "state": "pending",
                                             "left": meta["left"][:10], "sheets": len(pages), "marks": marks})
    return meta


def _meta(pid, sig):
    cache = st.session_state.setdefault("_carry_meta", {})
    if (pid, sig) not in cache:
        cache[(pid, sig)] = firebase.doc_get(COL_SETS, f"{pid}_{_tag(sig)}") if firebase.is_live() else None
    return cache[(pid, sig)]


# --------------------------------------------------------------- old to new

def match(meta, drawing_index):
    """{old page: (new page or None, why)} -- by sheet number; by name only
    where the old sheet never had a number."""
    by_num, by_name = {}, {}
    for k, v in drawing_index.items():
        num = viewer.sheet_number(v)
        if num:
            by_num.setdefault(num, []).append(int(k))
        by_name.setdefault(str(v).strip().upper(), []).append(int(k))
    out = {}
    for page, info in meta["pages"].items():
        hits = by_num.get(info.get("num")) if info.get("num") else by_name.get(str(info["label"]).strip().upper())
        if hits and len(hits) == 1:
            out[int(page)] = (hits[0], "number" if info.get("num") else "name")
        else:
            out[int(page)] = (None, "twice" if hits else "missing")
    return out


def _factor(info, new_w, new_h):
    """How much bigger the new sheet is (1.0 = same size), or None if its
    shape changed and a plain scaling would be wrong."""
    w, h = info.get("w"), info.get("h")
    if not w or not h:
        return 1.0
    fx, fy = new_w / w, new_h / h
    if abs(fx - fy) > 0.02 * max(fx, fy):
        return None
    f = (fx + fy) / 2
    return 1.0 if abs(f - 1) < 0.01 else f


def _mid(values):
    values = sorted(values)
    n = len(values)
    return values[n // 2] if n % 2 else (values[n // 2 - 1] + values[n // 2]) / 2


def aligner(old_words, new_words, f=1.0):
    """-> at(x, y) giving (dx, dy, how) for a point on the NEW sheet's scale:
    how is "ok" (the words nearby agree), "unsure" (they don't) or "blind"
    (nothing to go by)."""
    new_at = {}
    for text, x, y, w, h in new_words or []:
        new_at.setdefault(viewer._token(text), []).append((x + w / 2, y + h / 2))
    pairs = []
    for tok, ox, oy in old_words or []:
        hit = new_at.get(tok)
        if hit and len(hit) == 1:
            pairs.append((ox * f, oy * f, hit[0][0] - ox * f, hit[0][1] - oy * f))
    if len(pairs) < 4:
        return (lambda x, y: (0.0, 0.0, "blind")), pairs
    gx, gy = _mid([p[2] for p in pairs]), _mid([p[3] for p in pairs])

    def at(x, y):
        near = sorted(pairs, key=lambda p: (p[0] - x) ** 2 + (p[1] - y) ** 2)[:NEAR]
        near = [p for p in near if (p[0] - x) ** 2 + (p[1] - y) ** 2 <= REACH ** 2]
        if len(near) < 3:
            return gx, gy, "unsure"             # nothing close: the sheet's general shift, flagged
        dx, dy = _mid([p[2] for p in near]), _mid([p[3] for p in near])
        agree = sum(1 for p in near if abs(p[2] - dx) <= AGREE and abs(p[3] - dy) <= AGREE)
        return dx, dy, "ok" if agree * 2 > len(near) else "unsure"
    return at, pairs


class _Mover:
    """Moves one sheet's marks, and keeps count of what it did."""

    def __init__(self, at, f):
        self.at, self.f = at, f
        self.n = self.moved = self.unsure = 0
        self.far = 0.0
        self.blind = False

    def shift(self, pts):
        """Scaled points, moved together by what the words near their middle did."""
        pts = [[p[0] * self.f, p[1] * self.f] for p in pts]
        cx, cy = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
        dx, dy, how = self.at(cx, cy)
        if abs(dx) < 0.03 and abs(dy) < 0.03:
            dx = dy = 0.0
        self.n += 1
        self.blind = self.blind or how == "blind"
        self.unsure += how == "unsure"
        if dx or dy:
            self.moved += 1
            self.far = max(self.far, (dx * dx + dy * dy) ** 0.5)
        return [[round(p[0] + dx, 4), round(p[1] + dy, 4)] for p in pts], dx, dy

    def state(self, old, into):
        """Old sheet's state -> merged into the new sheet's. Ids already there are left alone."""
        f = self.f
        for key in ("items", "track", "mk"):
            have = {x.get("id") for x in into.get(key) or []}
            for item in old.get(key) or []:
                if item.get("id") in have:
                    continue
                new = dict(item)
                if "pts" in item:
                    new["pts"], dx, dy = self.shift(item["pts"])
                    if item.get("holes"):
                        new["holes"] = [[[round(p[0] * f + dx, 4), round(p[1] * f + dy, 4)] for p in hole]
                                        for hole in item["holes"]]
                else:
                    (xy,), _, _ = self.shift([[item["x"], item["y"]]])
                    new["x"], new["y"] = xy
                if item.get("k") and f != 1.0:
                    new["k"] = item["k"] / f     # same feet and inches off a resized sheet
                into.setdefault(key, []).append(new)
        if old.get("scale") and not into.get("scale"):
            sc = dict(old["scale"])
            if f != 1.0:
                sc.update(k=sc["k"] / f, source="calibrated", label=(sc.get("label", "") + " (resized sheet)")[:40])
            into["scale"] = sc
        return into


def carry(proj, meta, file_bytes, mapping):
    """Bring the old set's work onto the current one. mapping: {old page: new page or None}.
    -> a summary: {"sheets", "marks", "left": [...], "pages": {new page: {...}}}"""
    pid, new_sig, old_sig = proj["id"], proj.get("pdf_sig", ""), meta["sig"]
    work = _work(pid, old_sig)
    now = viewer._markups(pid, new_sig)
    pages, left, status = {}, [], "cloud"
    movers = {}

    def worse(a):
        nonlocal status
        order = ["cloud", "session", "lost"]
        status = a if order.index(a) > order.index(status) else status

    for old_page in sorted(int(p) for p in meta["pages"]):
        info, new_page = meta["pages"][str(old_page)], mapping.get(old_page)
        if not new_page:
            left.append({"label": info["label"], "n": sum(info["counts"].values())})   # (no lists in lists: Firestore refuses them)
            continue
        new_w, new_h = ai.page_inches(file_bytes, new_page)
        f = _factor(info, new_w, new_h)
        old_words = []
        if info.get("anchors") and f is not None:
            rec = firebase.doc_get(COL_SET_PAGES, f"{pid}_{_tag(old_sig)}_{old_page}") or {}
            try:
                old_words = json.loads(rec.get("words_json") or "[]")
            except ValueError:
                old_words = []
        at, pairs = aligner(old_words, ai.page_text(file_bytes, new_page) if old_words else [], f or 1.0)
        mover = movers[old_page] = _Mover(at, f or 1.0)
        mover.reshaped = f is None
        w = work.get(old_page)
        if w and w["state"]:
            merged = mover.state(w["state"], dict(now.get(int(new_page)) or
                                                   {"scale": None, "items": [], "track": [], "mk": []}))
            worse(viewer._save_markup(pid, new_sig, int(new_page), merged))

    def moved_to(old_page):
        return (mapping.get(int(old_page)), movers.get(int(old_page)))

    for i in punch._items(pid):
        new_page, mover = moved_to(i["page"]) if i.get("page") else (None, None)
        if not mover or i.get("x") is None or not _same_set(i.get("sig"), old_sig):
            continue
        (xy,), _, _ = mover.shift([[i["x"], i["y"]]])
        i.update(carried_from={"sig": old_sig, "page": i["page"], "x": i["x"], "y": i["y"]},
                 page=int(new_page), x=round(xy[0], 3), y=round(xy[1], 3), sig=new_sig)
        worse(punch._write(pid, i))
    for i in blocking._items(pid):
        new_page, mover = moved_to(i["page"]) if i.get("page") else (None, None)
        if not mover or not _same_set(i.get("sig"), old_sig):
            continue
        # A tagged item is found again where its tag is now printed; one marked
        # by hand moves with the drawing around it.
        fresh = blocking._boxes(file_bytes, new_page, i.get("tag", "")) if i.get("tag") else []
        boxes = []
        for b in i.get("boxes") or []:
            (xy,), _, _ = mover.shift([[b["x"], b["y"]]])
            boxes.append({"x": round(xy[0], 3), "y": round(xy[1], 3),
                          "w": round(b["w"] * mover.f, 3), "h": round(b["h"] * mover.f, 3)})
        i.update(page=int(new_page), sig=new_sig, boxes=fresh or boxes)
        worse(blocking._save(pid, i))
    for p in progress._photos(pid):
        new_page, mover = moved_to(p["page"]) if p.get("page") else (None, None)
        if mover and _same_set(p.get("sig"), old_sig):
            p.update(page=int(new_page), sig=new_sig)
            if not firebase.doc_set(COL_TRACK_PHOTOS, p["id"], {k: v for k, v in p.items() if k != "_id"}):
                worse("lost")
    for old_page, m in movers.items():
        if m.n:
            pages[str(mapping[old_page])] = {
                "n": m.n, "moved": m.moved, "unsure": m.unsure, "far": round(m.far, 2),
                "blind": bool(m.blind), "reshaped": bool(m.reshaped), "from": meta["pages"][str(old_page)]["label"]}
    result = {"on": datetime.now().isoformat(timespec="seconds"), "to": new_sig, "pages": pages,
              "left": left, "marks": sum(p["n"] for p in pages.values()), "ok": []}
    meta.update(state="carried", result=result)
    if not firebase.doc_set(COL_SETS, f"{pid}_{_tag(old_sig)}", meta):
        worse("lost")
    projects.update_project(pid, carry_from=dict(proj.get("carry_from") or {}, state="carried"))
    st.session_state["_state_rev"] = st.session_state.get("_state_rev", 0) + 1   # the open sheet reloads
    st.session_state.pop("_carry_meta", None)
    return result, status


# ---------------------------------------------------------------- on screen

def _waiting(proj, drawing_index):
    note = proj.get("carry_from") or {}
    if note.get("state") != "pending" or note.get("sig") == (proj.get("pdf_sig") or "legacy"):
        return None
    meta = _meta(proj["id"], note["sig"])
    if not meta or meta.get("state") != "pending":
        return None
    # Until the new sheets have names there is nothing to match numbers against.
    had_numbers = any(i.get("num") for i in meta["pages"].values())
    if had_numbers and not any(viewer.sheet_number(v) for v in drawing_index.values()):
        return None
    return meta


def offer(proj, file_bytes, drawing_index):
    """Above the tabs, once the new set has its sheet names: the old set's work,
    matched sheet for sheet, to bring over or leave."""
    for level, text in st.session_state.pop("_carry_msgs", []):
        getattr(st, level, st.info)(text)
    if st.session_state.get("_carry_later"):
        return
    meta = _waiting(proj, drawing_index)
    if not meta:
        return
    pid = proj["id"]
    total = sum(sum(i["counts"].values()) for i in meta["pages"].values())
    with st.container(border=True, key="carry_card"):
        st.markdown(f"**The work on the previous issue can come over to this one.** {meta['name']} had "
                    f"{total} mark{'s' if total != 1 else ''} on {len(meta['pages'])} "
                    f"sheet{'s' if len(meta['pages']) != 1 else ''}: measurements, progress, markups, "
                    f"pins and blocking. Each goes to the sheet with the same number.")
        found = match(meta, drawing_index)
        labels = {int(k): str(v) for k, v in drawing_index.items()}
        leave = "— leave behind —"
        options = [leave] + [labels[p] for p in sorted(labels)]
        back = {v: k for k, v in labels.items()}
        rows = [{"Old sheet": meta["pages"][str(p)]["label"], "On it": _said(meta["pages"][str(p)]["counts"]),
                 "Goes to": labels[found[p][0]] if found[p][0] else leave,
                 "Note": {"missing": "Not in the new set", "twice": "Number is on two sheets: pick one",
                          "name": "Matched by name"}.get(found[p][1], ""),
                 "_page": p} for p in sorted(found)]
        edited = st.data_editor(
            rows, key="carry_tbl", hide_index=True, disabled=["Old sheet", "On it", "Note"],
            column_order=["Old sheet", "On it", "Goes to", "Note"], **compat.stretch(),
            height=min(420, 40 + 35 * len(rows)),
            column_config={"Goes to": st.column_config.SelectboxColumn(options=options, required=True, width="medium"),
                           "Old sheet": st.column_config.TextColumn(width="medium"),
                           "On it": st.column_config.TextColumn(width="large")})
        mapping = {r["_page"]: back.get(r["Goes to"]) for r in edited}
        going = sum(1 for v in mapping.values() if v)
        dup = len({v for v in mapping.values() if v}) != going
        if dup:
            st.warning("Two old sheets are set to go to the same new sheet. Change one of them.")
        c1, c2, c3 = st.columns([1.6, 1, 1.4], vertical_alignment="center")
        if c1.button(f"Bring it over ({going} sheet{'s' if going != 1 else ''})", type="primary",
                     disabled=not going or dup, key="carry_go", **compat.stretch()):
            with st.spinner("Lining the old marks up with the new sheets..."):
                result, status = carry(proj, meta, file_bytes, mapping)
            _report(result, projects.save_note(status))
            st.rerun()
        if c2.button("Not now", key="carry_later", **compat.stretch(),
                     help="Ask again next time the project is opened."):
            st.session_state._carry_later = True
            st.rerun()
        if c3.button("Leave it all behind", key="carry_no", **compat.stretch(),
                     help="Start this set clean. The old marks stay with the old set and "
                          "come back if it is loaded again."):
            meta["state"] = "dismissed"
            firebase.doc_set(COL_SETS, f"{pid}_{_tag(meta['sig'])}", meta)
            projects.update_project(pid, carry_from=dict(proj.get("carry_from") or {}, state="dismissed"))
            st.session_state.pop("_carry_meta", None)
            st.rerun()
        st.caption("A mark lands where it was on the sheet. Where the sheet has text, the program checks "
                   "whether the drawing moved on the page and moves the marks with it; anything it "
                   "couldn't check is counted for you to look at. Nothing is removed from the old set.")


def _report(result, warn):
    msgs = st.session_state.setdefault("_carry_msgs", [])
    pages = result["pages"]
    moved = sum(1 for p in pages.values() if p["moved"])
    check = sum(p["unsure"] + (p["n"] if p["blind"] else 0) for p in pages.values())
    line = (f"**{result['marks']} mark{'s' if result['marks'] != 1 else ''} came over onto "
            f"{len(pages)} sheet{'s' if len(pages) != 1 else ''}.**")
    if moved:
        line += (f" On {moved} sheet{'s' if moved != 1 else ''} the drawing had moved on the page and the "
                 f"marks were moved with it.")
    if check:
        line += f" {check} couldn't be checked against the new sheet: each sheet says which when you open it."
    msgs.append(("success", line))
    if result["left"]:
        msgs.append(("info", "Left with the old set (no matching sheet): "
                     + ", ".join(f"{x['label']} ({x['n']})" for x in result["left"][:12])))
    if warn:
        msgs.append(("warning", warn))


def sheet_note(proj, page):
    """Under the viewer: what came over onto this sheet, until it is looked at."""
    note = proj.get("carry_from") or {}
    if note.get("state") != "carried":
        return
    meta = _meta(proj["id"], note.get("sig"))
    result = (meta or {}).get("result") or {}
    if result.get("to") != proj.get("pdf_sig", ""):
        return
    here = (result.get("pages") or {}).get(str(int(page)))
    if not here or int(page) in (result.get("ok") or []):
        return
    n = here["n"]
    said = f"**{n} mark{'s' if n != 1 else ''} on this sheet came over from {here['from']} in {meta['name']}.** "
    if here["blind"]:
        said += ("This sheet has no text to line them up against (or the old one wasn't recorded), so they "
                 "sit exactly where they sat on the old sheet. Look them over.")
    else:
        if here["moved"]:
            said += (f"The drawing sits up to {here['far']:.2f} in. from where it was on the page, and "
                     f"{here['moved']} of them {'was' if here['moved'] == 1 else 'were'} moved with it. ")
        else:
            said += "The drawing hasn't moved on the page, so they are where they were. "
        if here["unsure"]:
            said += (f"{here['unsure']} {'is' if here['unsure'] == 1 else 'are'} in a part of the sheet where "
                     f"the old and new text don't agree on where things went: check "
                     f"{'that one' if here['unsure'] == 1 else 'those'}.")
    if here.get("reshaped"):
        said += " The new sheet is a different shape from the old one, so check positions and scale."
    with st.container(border=True):
        c1, c2 = st.columns([6, 1.2], vertical_alignment="center")
        c1.markdown(said)
        if c2.button("Looks right", key=f"carry_ok_{page}", **compat.stretch()):
            result.setdefault("ok", []).append(int(page))
            firebase.doc_set(COL_SETS, f"{proj['id']}_{_tag(meta['sig'])}", meta)
            st.rerun()


def settings(proj, drawing_index):
    """In Settings, under Drawings: a way back to work that was left behind."""
    note = proj.get("carry_from") or {}
    if note.get("state") not in ("dismissed", "pending") or note.get("sig") == (proj.get("pdf_sig") or "legacy"):
        return
    st.caption(f"{note.get('name', 'The previous set')} had {note.get('marks', 0)} marks on "
               f"{note.get('sheets', 0)} sheets that have not been brought over.")
    if st.button("Bring work over from the previous set", key="carry_again", **compat.stretch()):
        meta = _meta(proj["id"], note["sig"])
        if meta:
            meta["state"] = "pending"
            firebase.doc_set(COL_SETS, f"{proj['id']}_{_tag(note['sig'])}", meta)
        projects.update_project(proj["id"], carry_from=dict(note, state="pending"))
        st.session_state.pop("_carry_later", None)
        st.session_state.pop("_carry_meta", None)
        st.rerun()
