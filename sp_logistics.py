"""The site logistics plan: what goes where on the lot, phase by phase.

WHY. Where the dumpster sits, which gate the concrete truck uses and where
the owners' children can still play are decided in the first week and then
live in one person's head. On a tight residential lot they are also what the
neighbours, the inspector and every delivery driver ask about. This page
puts them on the site plan, by phase, as a sheet that can be printed and
handed out at the preconstruction meeting.

HOW. Nothing new is drawn by hand. In the Plan Room, the pin tool is clicked
on the site plan and the pin is called a logistics item: a gate, a dumpster,
a corner of the fence. Things that are lines (a fence, a truck route, the
limit of disturbance) are a run of pins joined in the order they were placed.
Each item says which phases it is there for. This page then draws the sheet
with the items for one phase and a legend, and makes a PDF of it.

Nothing here is AI. Sizes are not drawn to scale: a symbol marks a place.
"""
import io
import re
from datetime import datetime

import streamlit as st
from PIL import Image, ImageDraw, ImageFont

import sp_ai as ai
import sp_compat as compat
import sp_firebase as firebase
import sp_projects as projects
import sp_ui as ui
from sp_config import COL_LOGISTICS

# kind -> (code on the pin, colour on the printed plan, is it a line)
KINDS = {
    "Gate or site entrance": ("G", (20, 110, 60), False),
    "Dumpster": ("D", (120, 80, 30), False),
    "Portable toilet": ("WC", (30, 90, 160), False),
    "Material laydown": ("L", (150, 100, 0), False),
    "Soil stockpile": ("S", (120, 80, 30), False),
    "Concrete washout": ("W", (90, 90, 90), False),
    "Pump or crane setup": ("P", (170, 30, 30), False),
    "Delivery drop": ("DD", (150, 100, 0), False),
    "Parking": ("PK", (60, 60, 60), False),
    "Temporary power": ("E", (170, 30, 30), False),
    "Water source": ("H", (30, 90, 160), False),
    "Job box or office": ("O", (60, 60, 60), False),
    "Tree protection": ("T", (20, 110, 60), False),
    "First aid and extinguisher": ("FA", (170, 30, 30), False),
    "Owner's safe area": ("SA", (20, 110, 60), False),
    "Note": ("N", (60, 60, 60), False),
    "Fence line": ("F", (200, 90, 0), True),
    "Silt fence": ("SF", (120, 80, 30), True),
    "Truck route": ("R", (170, 30, 30), True),
    "Owner's path to the door": ("OP", (20, 110, 60), True),
    "Limit of disturbance": ("LD", (90, 90, 90), True),
}
PHASES = ["Site work and foundation", "Framing and dry-in", "Interior and finishes"]
# What a phase's plan is expected to show. Missing ones are named, not added.
EXPECTED = ["Gate or site entrance", "Dumpster", "Portable toilet", "Material laydown", "Fence line", "Truck route"]
_SITE = re.compile(r"\bSITE\b|\bPLOT\b|\bPLAT\b|\bCIVIL\b|\bGRADING\b|\bEROSION\b|\bSEDIMENT\b|\bLANDSCAPE\b|\bSURVEY\b", re.I)


def phases(proj):
    return [p for p in (proj.get("logistics_phases") or PHASES) if str(p).strip()]


def items(pid):
    store = st.session_state.setdefault("_logistics", {})
    if pid not in store:
        store[pid] = (firebase.doc_list(COL_LOGISTICS, where=("project_id", "==", pid), limit=2000)
                      if firebase.is_live() else [])
    return store[pid]


def _write(pid, item):
    item["updated"] = datetime.now().isoformat()
    ok = firebase.doc_set(COL_LOGISTICS, f"{pid}_{item['n']}", item)
    return "cloud" if ok else ("lost" if firebase.is_live() else "session")


def _say(level, text):
    st.session_state.setdefault("_log_msgs", []).append((level, text))


def add(pid, kind, page, x, y, sig="", note="", on=None, join=True, all_phases=None):
    """Place one item. For a line kind, `join` adds it to the run being drawn
    (the last item placed, when it is the same kind on the same sheet)."""
    if kind not in KINDS:
        return None
    have = items(pid)
    n = max([int(i.get("n") or 0) for i in have] + [0]) + 1
    run = None
    if KINDS[kind][2]:
        last = max(have, key=lambda i: int(i.get("n") or 0)) if have else None
        if join and last and last.get("kind") == kind and last.get("page") == int(page) and last.get("run"):
            run = last["run"]
        else:
            run = max([int(i.get("run") or 0) for i in have] + [0]) + 1
    item = {"project_id": pid, "n": n, "kind": kind, "page": int(page), "x": float(x), "y": float(y), "sig": sig,
            "note": " ".join(str(note or "").split())[:120], "run": run,
            "phases": [p for p in (on or []) if p in (all_phases or on or [])] or list(all_phases or on or []),
            "created": datetime.now().isoformat()}
    have.append(item)
    _write(pid, item)
    return item


def code(item):
    return KINDS.get(item.get("kind"), ("?",))[0]


def pins_for(pid, sig, page):
    """Logistics items on one sheet, for the viewer to draw beside the other pins."""
    out = []
    for i in items(pid):
        if i.get("page") == int(page) and (not i.get("sig") or not sig or i["sig"] == sig):
            out.append({"id": f"L{i['n']}", "n": code(i), "x": i["x"], "y": i["y"], "status": "Closed",
                        "solid": True, "tag": "Logistics — ",
                        "text": i["kind"] + (f": {i['note']}" if i.get("note") else "")})
    return out


def in_phase(pid, page, phase):
    return sorted([i for i in items(pid) if i.get("page") == int(page) and phase in (i.get("phases") or [])],
                  key=lambda i: int(i["n"]))


def missing(pid, page, phase):
    """Expected kinds that this phase's plan does not show yet."""
    have = {i["kind"] for i in in_phase(pid, page, phase)}
    return [k for k in EXPECTED if k not in have]


def site_sheets(drawing_index):
    return [int(k) for k, v in sorted(drawing_index.items(), key=lambda kv: int(kv[0])) if _SITE.search(str(v))]


# ------------------------------------------------------------- pin dialogs

def pin_form(proj, drawing_index, req):
    """In the pin dialog: the clicked spot becomes a logistics item."""
    pid = proj["id"]
    have = items(pid)
    last = max(have, key=lambda i: int(i.get("n") or 0)) if have else None
    names = list(KINDS)
    start = names.index(last["kind"]) if last and KINDS[last["kind"]][2] and last.get("page") == req.get("page") else 0
    kind = st.selectbox("What goes here", names, index=start, key="log_kind")
    line = KINDS[kind][2]
    going = bool(line and last and last.get("kind") == kind and last.get("page") == req.get("page"))
    join = st.checkbox(f"Carry on the {kind.lower()} from the last point", value=True, key="log_join") if going else False
    if line and not going:
        st.caption(f"A {kind.lower()} is a run of points. This is its first; click the next corner and choose "
                   f"{kind} again to carry it on.")
    note = st.text_input("Note (optional)", key="log_note", max_chars=120,
                         placeholder="e.g. 12 ft double gate, locked at night")
    ph = phases(proj)
    on = st.multiselect("There during", ph, default=(last.get("phases") if join and last else ph), key="log_on")
    if st.button("Place it", key="log_place", type="primary"):
        item = add(pid, kind, req["page"], req["x"], req["y"], sig=proj.get("pdf_sig", ""), note=note,
                   on=on or ph, join=join, all_phases=ph)
        st.session_state.punch_msg = [("success", f"{kind} placed ({code(item)}). The plan is on the Logistics page.")]
        st.rerun()


def pin_dialog(proj, drawing_index, lid):
    """A logistics item opened from its pin."""
    pid = proj["id"]
    item = next((i for i in items(pid) if f"L{i.get('n')}" == str(lid)), None)
    if item is None:
        st.warning("That item no longer exists.")
        return
    ph = phases(proj)
    st.markdown(f"**{item['kind']}** ({code(item)}) on {drawing_index.get(str(item['page']), '')}")
    note = st.text_input("Note", value=item.get("note", ""), key=f"log_e_note_{item['n']}", max_chars=120)
    on = st.multiselect("There during", ph, default=[p for p in item.get("phases") or [] if p in ph],
                        key=f"log_e_on_{item['n']}")
    c1, c2 = st.columns(2)
    if c1.button("Save", key=f"log_e_save_{item['n']}", type="primary", **compat.stretch()):
        item.update(note=" ".join(note.split())[:120], phases=on)
        _write(pid, item)
        st.rerun()
    if c2.button("Remove it", key=f"log_e_del_{item['n']}", **compat.stretch()):
        items(pid).remove(item)
        firebase.doc_delete(COL_LOGISTICS, f"{pid}_{item['n']}")
        st.rerun()


# ------------------------------------------------------------------- plan

def _font(size):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def draw(img, w_in, placed):
    """Draw one phase's items onto a picture of the sheet (in place). Lines
    first, so the points sit on top of them."""
    ppi = img.width / w_in
    d = ImageDraw.Draw(img)
    # Sized to the picture, not to the paper: on a 36-inch sheet a mark drawn
    # at its true size is too small to read on a letter-size print.
    r = max(12, round(img.width / 95))
    font = _font(max(10, round(r * 1.05)))
    P = lambda i: (i["x"] * ppi, i["y"] * ppi)
    runs = {}
    for i in placed:
        if i.get("run"):
            runs.setdefault(i["run"], []).append(i)
    for run in runs.values():
        col = KINDS[run[0]["kind"]][1]
        pts = [P(i) for i in run]
        if len(pts) > 1:
            d.line(pts, fill=col, width=max(4, round(r / 3)), joint="curve")
    for i in placed:
        c, col, line = KINDS.get(i["kind"], ("?", (60, 60, 60), False))
        x, y = P(i)
        if line:
            first = runs[i["run"]][0] is i
            rr = r * (0.8 if first else 0.32)
            d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=col, outline=(255, 255, 255), width=max(2, round(r / 6)))
            if not first:
                continue
        else:
            d.rounded_rectangle([x - r * 1.25, y - r, x + r * 1.25, y + r], radius=r * 0.35, fill=col,
                                outline=(255, 255, 255), width=max(2, round(r / 6)))
        try:
            d.text((x, y), c, fill=(255, 255, 255), font=font, anchor="mm")
        except Exception:
            d.text((x - r * 0.6, y - r * 0.6), c, fill=(255, 255, 255), font=font)
    return img


def legend_lines(placed):
    """[(code, colour, text)] for the legend: one line a kind, with its notes."""
    out, seen = [], {}
    for i in placed:
        seen.setdefault(i["kind"], []).append(i.get("note") or "")
    for kind, notes in seen.items():
        c, col, line = KINDS.get(kind, ("?", (60, 60, 60), False))
        said = "; ".join(dict.fromkeys(n for n in notes if n))
        count = "" if line or len(notes) == 1 else f" ({len(notes)})"
        out.append((c, col, kind + count + (f": {said}" if said else "")))
    return out


def sheet_picture(file_bytes, page, placed, title_lines, width=2600):
    """The sheet with the items on it and a legend strip down the right side. -> (PIL image, sheet width in inches)."""
    w_in, _ = ai.page_inches(file_bytes, page)
    base = ai._raster(ai.doc_key(file_bytes), file_bytes, page, width).convert("RGB")
    draw(base, w_in, placed)
    ppi = base.width / w_in
    strip = round(base.width * 0.24)
    u = strip / 100.0                                   # everything in the legend is sized off its own width
    out = Image.new("RGB", (base.width + strip, base.height), (255, 255, 255))
    out.paste(base, (0, 0))
    base.close()
    d = ImageDraw.Draw(out)
    d.line([(out.width - strip, 0), (out.width - strip, out.height)], fill=(0, 0, 0), width=3)
    x0, y = out.width - strip + round(5 * u), round(6 * u)
    big, body = _font(round(6.4 * u)), _font(round(3.9 * u))
    for k, text in enumerate(title_lines):
        d.text((x0, y), text, fill=(0, 0, 0), font=big if k == 0 else body)
        y += round((9.5 if k == 0 else 5.6) * u)
    y += round(4 * u)
    box, gap = round(7.5 * u), round(5.2 * u)
    wrap = 30
    for c, col, text in legend_lines(placed):
        d.rounded_rectangle([x0, y, x0 + box * 1.5, y + box], radius=box * 0.2, fill=col)
        try:
            d.text((x0 + box * 0.75, y + box / 2), c, fill=(255, 255, 255), font=body, anchor="mm")
        except Exception:
            d.text((x0 + 4, y + 4), c, fill=(255, 255, 255), font=body)
        words, row, rows = text.split(), "", []
        for w in words:
            if len(row) + len(w) + 1 > wrap:
                rows.append(row)
                row = w
            else:
                row = (row + " " + w).strip()
        rows.append(row)
        for j2, rtext in enumerate(rows[:4]):
            d.text((x0 + box * 1.5 + round(3 * u), y + round(1.2 * u) + j2 * gap), rtext, fill=(0, 0, 0), font=body)
        y += max(box, len(rows[:4]) * gap) + round(3.5 * u)
        if y > out.height - box:
            break
    return out, w_in + strip / ppi


@st.cache_data(show_spinner=False, max_entries=6)
def _plan(key, page, placed_json, title_lines, as_pdf, _file_bytes, _placed):
    img, w_in = sheet_picture(_file_bytes, page, _placed, list(title_lines), width=3000 if as_pdf else 1800)
    buf = io.BytesIO()
    if as_pdf:
        img.save(buf, format="PDF", resolution=img.width / w_in)
    else:
        img.save(buf, format="JPEG", quality=80)
    img.close()
    return buf.getvalue()


def render(proj, drawing_index, file_bytes):
    pid = proj["id"]
    ui.title("Logistics", "What goes where on the lot, phase by phase: gates, fence, truck route, dumpster, laydown, "
                          "the owners' safe way in. Place items with the pin tool on the site plan in the Plan Room; "
                          "this page draws the plan for each phase and prints it.")
    for level, text in st.session_state.pop("_log_msgs", []):
        getattr(st, level, st.info)(text)
    if not drawing_index or not file_bytes:
        st.info("Load a drawing set first. The plan is drawn on its site plan.")
        return
    have = items(pid)
    ph = phases(proj)
    used = sorted({int(i["page"]) for i in have if str(i.get("page")) in drawing_index})
    likely = site_sheets(drawing_index)
    choices = used + [p for p in likely if p not in used] or sorted(int(k) for k in drawing_index)
    c1, c2 = st.columns([2, 1.4], vertical_alignment="bottom")
    page = c1.selectbox("Sheet", choices, format_func=lambda p: drawing_index.get(str(p), f"Page {p}"), key="log_sheet")
    phase = c2.selectbox("Phase", ph, key="log_phase")
    placed = in_phase(pid, page, phase)
    if not [i for i in have if i.get("page") == page]:
        st.info("Nothing placed on this sheet yet. To place the first item:\n\n"
                "1. Press **Open this sheet in the Plan Room** below.\n"
                "2. Choose the pin tool in the toolbar and click the spot on the plan.\n"
                "3. In the box that opens, choose **Site logistics**, then what goes there.\n\n"
                "A fence or a truck route is placed corner by corner; each new point carries on the line.")
    if st.button("Open this sheet in the Plan Room", key="log_open"):
        st.session_state.active_sheet = int(page)
        st.session_state._goto_tab = "Plan Room"
        st.rerun()
    if placed:
        lack = missing(pid, page, phase)
        if lack:
            st.caption("Not on this phase's plan yet: " + ", ".join(k.lower() for k in lack) + ".")
        title = ("SITE LOGISTICS PLAN", str(proj.get("name", ""))[:44], phase, f"As of {datetime.now():%B %d, %Y}",
                 "Symbols mark places; they are not to scale.")
        sig = repr([(i["n"], i["kind"], i["x"], i["y"], i.get("note"), i.get("run")) for i in placed])
        key = ai.doc_key(file_bytes)
        with st.spinner("Drawing the plan..."):
            st.image(_plan(key, int(page), sig, title, False, file_bytes, placed))
        c1, c2 = st.columns([1, 3])
        if c1.button("Make the PDF", key="log_pdf_go", **compat.stretch()):
            st.session_state["_log_pdf"] = (sig, phase, _plan(key, int(page), sig, title, True, file_bytes, placed))
        got = st.session_state.get("_log_pdf")
        if got and got[0] == sig and got[1] == phase:
            c2.download_button("Download the plan (PDF)", got[2], mime="application/pdf", key="log_pdf",
                               file_name="logistics-" + re.sub(r"[^a-z0-9]+", "-", phase.lower()).strip("-") + ".pdf")
    mine = sorted([i for i in have if i.get("page") == page], key=lambda i: int(i["n"]))
    if mine:
        st.markdown('<div class="module-tag">Everything placed on this sheet</div>', unsafe_allow_html=True)
        rows = [{"Mark": code(i), "What": i["kind"], "Note": i.get("note", ""),
                 **{p: p in (i.get("phases") or []) for p in ph}, "Remove": False} for i in mine]
        edited = st.data_editor(rows, hide_index=True, **compat.stretch(), key=f"log_tbl_{page}_{len(mine)}",
                                disabled=["Mark", "What"], height=min(520, 42 + 35 * len(rows)),
                                column_config={"Note": st.column_config.TextColumn(max_chars=120, width="large")})
        dirty = [k for k, (r, o) in enumerate(zip(edited, rows)) if r != o]
        if st.button("Save the changes", key="log_save", type="primary", disabled=not dirty):
            gone = 0
            for k in dirty:
                r, i = edited[k], mine[k]
                if r["Remove"]:
                    have.remove(i)
                    firebase.doc_delete(COL_LOGISTICS, f"{pid}_{i['n']}")
                    gone += 1
                    continue
                i.update(note=" ".join(str(r["Note"] or "").split())[:120], phases=[p for p in ph if r.get(p)])
                _write(pid, i)
            _say("success", "Saved." + (f" {gone} removed." if gone else ""))
            st.rerun()
    with st.expander("The phases on this job"):
        with st.form("log_phases", border=False):
            text = st.text_area("One phase to a line, in order", value="\n".join(ph), height=120)
            if st.form_submit_button("Save the phases"):
                new = [" ".join(x.split())[:50] for x in text.split("\n") if x.strip()][:8]
                if new:
                    proj["logistics_phases"] = new
                    projects.update_project(pid, logistics_phases=new)
                    _say("success", "Phases saved. Items keep the phases they already had by name.")
                st.rerun()
