"""Blocking: what has to be in the wall before the board goes on.

Blocking is almost never drawn, so this does not look for the word. It finds
every item that fastens to a stud wall or hangs from a ceiling -- cabinets,
shelves, grab bars, accessories, TVs, hand sinks -- because each of those IS
a blocking item whether or not anyone said so.

Three things are kept apart on purpose:

  WHAT THE DRAWINGS SAY   The item, its room, the tag printed beside it, and
                          a mounting height ONLY if one is printed. This is
                          the AI's part (sp_analysis.blocking_scan).
  WHAT IS TYPICAL         Usual heights and what kind of backing each kind of
                          item needs. This is a table in this file (KINDS),
                          not the AI, so it says the same thing every time
                          and can be read and corrected. It is always shown
                          as typical, never as coming from the drawings.
  WHERE IT IS             Every place the item's tag is printed on its sheet,
                          found in the PDF's own text. Those become marks on
                          the drawing. If the tag isn't in the text, the item
                          is still listed -- it just has no mark.

Each item is then tracked Needed -> Installed -> Checked, so a room can be
signed off before it is closed up. A re-scan adds to the list and never
resets what has been marked off.
"""
import csv
import io
import json
from datetime import datetime

import streamlit as st
from fpdf.enums import XPos, YPos

import sp_analysis as analysis
import sp_compat as compat
import sp_firebase as firebase
import sp_projects as projects
import sp_rfi as pdfkit
import sp_viewer as viewer
from sp_config import COL_BLOCKING

STATUSES = ["Needed", "Optional", "Installed", "Checked", "Not needed"]
OPEN = ("Needed", "Installed")          # not yet signed off
# Kinds where backing is good practice rather than a must. A cabinet run can
# be fastened to studs; blocking makes it easier and stronger. These come in
# as "Optional" so they are on the list without inflating what MUST be done.
# Change one to Needed in the table and it counts like any other.
OPTIONAL_KINDS = ("base_cabinet", "upper_cabinet")
TOO_COMMON = 30                         # a "tag" printed this often isn't a tag

# kind -> (name, area, what is typical and what backing it takes)
KINDS = {
    "grab_bar": ("Grab bar", "Restrooms",
                 "Typical: 33-36 in. to top of bar (ADA). Continuous backing the full length "
                 "of the bar and a stud bay past each end; it has to carry 250 lb."),
    "toilet_accessory": ("Toilet accessory", "Restrooms",
                         "Typical: operable parts between 15 and 48 in. AFF (ADA reach). Back "
                         "every mounting point; a recessed unit needs a framed opening instead."),
    "mirror": ("Mirror", "Restrooms",
               "Typical: bottom of the glass no higher than 40 in. AFF over a lavatory (ADA). "
               "Backing at the top and bottom channels or clips."),
    "changing_station": ("Changing station", "Restrooms",
                         "No typical height: use the manufacturer's template. Solid backing at "
                         "every fastener; it is a heavy point load."),
    "wall_hung_fixture": ("Wall-hung fixture", "Restrooms",
                          "Typical: lavatory rim 34 in. AFF max (ADA). Needs a carrier or solid "
                          "backing set from the fixture's rough-in sheet."),
    "toilet_partition": ("Toilet partition", "Restrooms",
                         "Backing at every wall bracket and pilaster. Ceiling-hung partitions "
                         "need structural support above the ceiling, not blocking."),
    "upper_cabinet": ("Upper cabinet", "Millwork & shelving",
                      "No typical height: take the hanging-rail heights from the elevation or "
                      "the millwork shop drawings. Continuous backing at top and bottom rails."),
    "base_cabinet": ("Base cabinet / counter", "Millwork & shelving",
                     "Continuous backing at the top rail, just under the counter. A counter "
                     "carried by the wall needs backing at each bracket."),
    "shelf": ("Shelf", "Millwork & shelving",
              "No typical height: from the elevation. Solid backing behind every bracket or "
              "cleat for the full length; floating shelves need it most."),
    "banquette": ("Banquette / built-in seat", "Millwork & shelving",
                  "No typical height: from the section or shop drawings. Continuous backing at "
                  "the cleat or top rail of the seat back."),
    "wall_panel": ("Wall panel / trim", "Millwork & shelving",
                   "Continuous backing along every attachment line; on metal studs, panels and "
                   "trim have nothing else to fasten to."),
    "display": ("TV / menu board / sign", "Specialties",
                "No typical height: centerline from the elevation. Plywood or sheet-metal "
                "backing wider than the mount, with the power and data box set inside it."),
    "kitchen_shelf": ("Kitchen wall shelf / rack", "Kitchen & bar",
                      "No typical height: from the equipment elevation or cut sheet. Continuous "
                      "backing at bracket height; a loaded shelf fastens to backing, not board."),
    "hand_sink": ("Hand sink", "Kitchen & bar",
                  "Typical: rim 34 in. AFF max where it must be accessible (ADA). Backing at "
                  "the bracket height on the cut sheet."),
    "wall_equipment": ("Wall-mounted equipment", "Kitchen & bar",
                       "No typical height: from the cut sheet. Confirm the weight; heavy units "
                       "need more than blocking."),
    "handrail": ("Handrail", "Specialties",
                 "Typical: 34-38 in. to top of rail above the nosing or ramp (ADA). Backing at "
                 "every bracket."),
    "door_hardware": ("Door stop / wall hardware", "Specialties",
                      "Backing behind wall stops, hold-opens and hooks, set from the hardware "
                      "schedule and the door swing."),
    "fire_extinguisher": ("Fire extinguisher cabinet", "Specialties",
                          "Typical: handle no higher than 48 in. AFF (ADA reach). A recessed or "
                          "semi-recessed cabinet needs a framed opening."),
    "ceiling_hung": ("Hung from the ceiling", "Ceilings & overhead",
                     "Support from structure above the ceiling: strut or blocking between "
                     "framing. A grid or a layer of board will not carry it."),
    "other": ("Other", "Specialties", "Confirm backing with whoever installs it."),
}
TYPICAL_NOTE = ("Typical figures are common practice and ADA limits, NOT from these drawings: "
                "confirm each against the elevations, shop drawings and cut sheets. In "
                "non-combustible construction, blocking is usually fire-retardant-treated wood "
                "or sheet metal.")

# Sheets worth reading for this, by what their titles say
_LIKELY = ("FLOOR PLAN", "ENLARGED", "ELEVATION", "MILLWORK", "CASEWORK", "RESTROOM", "TOILET",
           "ACCESSOR", "EQUIPMENT", "KITCHEN", "BAR ", "FINISH", "FURNITURE", "FIXTURE",
           "CEILING", "RCP", "INTERIOR", "DETAIL", "SCHEDULE", "SIGNAGE", "SEATING")
_UNLIKELY = ("STRUCTUR", "FRAMING", "FOUNDATION", "PLUMBING", "MECHANICAL", "HVAC", "POWER",
             "LIGHTING", "ELECTRICAL", "RISER", "DEMOLITION", "CIVIL", "SITE", "SPECIFICATION",
             "COVER", "CODE", "LIFE SAFETY", "ROOF")


def likely_sheets(drawing_index):
    """Pages whose titles suggest they show things that hang on walls."""
    out = []
    for k, v in drawing_index.items():
        name = str(v).upper()
        if any(w in name for w in _LIKELY) and not any(w in name for w in _UNLIKELY):
            out.append(int(k))
    return sorted(out)


# ------------------------------------------------------------------ store

def _items(pid):
    store = st.session_state.setdefault("_blocking", {})
    if pid not in store:
        store[pid] = firebase.doc_list(COL_BLOCKING, where=("project_id", "==", pid), limit=3000) \
            if firebase.is_live() else []
    return store[pid]


def _save(pid, item):
    item["updated"] = datetime.now().isoformat()
    ok = firebase.doc_set(COL_BLOCKING, f"{pid}_{item['n']}", item)
    return "cloud" if ok else ("lost" if firebase.is_live() else "session")


def _say(level, text):
    st.session_state.setdefault("_blk_msgs", []).append((level, text))


def _ident(r):
    return "|".join(" ".join(str(r.get(f, "")).lower().split()) for f in ("item", "room", "sheet"))


def _worse(a, b):
    order = ["cloud", "session", "lost"]
    return a if order.index(a) >= order.index(b) else b


def _boxes(file_bytes, page, tag):
    """Every place the tag is printed, or nothing if it is too common to be one."""
    if not page or not str(tag).strip():
        return []
    try:
        hits = viewer.find_all(file_bytes, page, tag, limit=TOO_COMMON)
    except Exception:
        return []
    if len(hits) >= TOO_COMMON:
        return []
    return [{"x": b[0], "y": b[1], "w": b[2], "h": b[3]} for b in hits]


def merge(pid, sig, found, file_bytes, drawing_index):
    """Add scan results to the list. -> (new, already listed, save status).

    An item already on the list keeps its status and anything typed against
    it; only what the drawings say about it is refreshed.
    """
    items = _items(pid)
    by = {_ident(i): i for i in items}
    new = same = 0
    status = "cloud"
    for r in found:
        page = viewer.page_for(r.get("sheet"), drawing_index)
        seen = {"kind": r.get("kind", "other"), "tag": r.get("tag", "")[:80],
                "called_out": bool(r.get("called_out")), "note": r.get("note", "")[:400],
                "page": page, "sig": sig, "boxes": _boxes(file_bytes, page, r.get("tag", ""))}
        cur = by.get(_ident(r))
        if cur:
            same += 1
            cur.update(seen)
            if r.get("height") and not cur.get("height_yours"):
                cur["height"] = r["height"][:80]
        else:
            new += 1
            cur = {"project_id": pid, "n": max([int(i.get("n") or 0) for i in items] + [0]) + 1,
                   "item": r.get("item", "")[:200], "room": r.get("room", "")[:80],
                   "sheet": str(drawing_index.get(str(page), r.get("sheet", "")))[:120],
                   "height": r.get("height", "")[:80], "height_yours": False,
                   "status": "Optional" if seen["kind"] in OPTIONAL_KINDS else "Needed",
                   "remark": "", "source": "scan",
                   "created": datetime.now().isoformat(), **seen}
            items.append(cur)
            by[_ident(r)] = cur
        status = _worse(status, _save(pid, cur))
    return new, same, status


def marks_for(pid, sig, page):
    """Blocking marks to draw on one sheet of the current drawing set."""
    if not st.session_state.get("blk_marks", True):
        return []
    out = []
    for i in _items(pid):
        if i.get("page") != int(page) or i.get("status") == "Not needed":
            continue
        if i.get("sig") and sig and i["sig"] != sig:
            continue
        for b in i.get("boxes") or []:
            out.append({"n": i["n"], "x": b["x"], "y": b["y"], "w": b["w"], "h": b["h"],
                        "status": i.get("status", "Needed"), "text": i.get("item", "")})
    return out


def _height_text(i):
    return i.get("height") or "Not shown"


def _room(i):
    return i.get("room") or "Room not stated"


# -------------------------------------------------------------------- exports

def build_pdf(items, proj, company=""):
    """The sheet the framer walks with: by room, a box to tick per item."""
    C = pdfkit._clean
    pdf = pdfkit._RFIDoc(company, 0, title="BLOCKING SCHEDULE",
                         tag=datetime.now().strftime("%b %d, %Y"))
    pdf.add_page()
    live = [i for i in items if i.get("status") != "Not needed"]
    pdfkit._field_grid(pdf, [
        ("Project", f"{proj.get('name', '')}"
                    f"{'  |  #' + proj['number'] if proj.get('number') else ''}"),
        ("Location", proj.get("location", "")),
        ("Items", f"{len(live)} needing backing, "
                  f"{sum(1 for i in live if not i.get('called_out'))} not called out on the drawings"),
    ])
    groups = {}
    for i in live:
        groups.setdefault(_room(i), []).append(i)
    for room in sorted(groups):
        rows = sorted(groups[room], key=lambda i: (KINDS.get(i.get("kind"), KINDS["other"])[1],
                                                   i.get("n", 0)))
        pdf.ln(5)
        if pdf.get_y() > 240:
            pdf.add_page()
        pdf.set_fill_color(*pdfkit.NAVY)
        pdf.set_text_color(255, 255, 255)
        pdf.set_font("helvetica", "B", 10)
        pdf.set_x(14)
        pdf.cell(188, 7, C(f"  {room.upper()}  -  {len(rows)} item{'s' if len(rows) != 1 else ''}"),
                 fill=True, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        for i in rows:
            if pdf.get_y() > 250:
                pdf.add_page()
            y = pdf.get_y() + 2
            pdf.set_draw_color(*pdfkit.STEEL)
            pdf.rect(15, y + 0.6, 4, 4)
            if i.get("status") in ("Installed", "Checked"):
                pdf.line(15, y + 0.6, 19, y + 4.6)
                if i.get("status") == "Checked":
                    pdf.line(19, y + 0.6, 15, y + 4.6)
            pdf.set_xy(22, y)
            pdf.set_font("helvetica", "B", 9.5)
            pdf.set_text_color(*pdfkit.INK)
            pdf.cell(12, 5, f"B{i.get('n')}")
            pdf.set_font("helvetica", "", 9.5)
            pdf.multi_cell(168, 5, C(str(i.get("item", ""))))
            sheet = str(i.get("sheet", "")).split(" - ")[0]
            meta = " | ".join(x for x in (
                f"Height on drawings: {i['height']}" if i.get("height") else "Height not shown",
                f"Sheet {sheet}" if sheet else "",
                "" if i.get("called_out") else "NOT called out on the drawings",
                {"Optional": "OPTIONAL: good practice, not required"}.get(
                    i.get("status"), i.get("status")) if i.get("status") != "Needed" else "",
                i.get("remark", "")) if x)
            pdf.set_x(34)
            pdf.set_font("helvetica", "", 7.8)
            pdf.set_text_color(*pdfkit.STEEL)
            pdf.multi_cell(168, 3.8, C(meta))
            pdf.set_x(34)
            pdf.set_font("helvetica", "I", 7.5)
            pdf.multi_cell(168, 3.6, C(KINDS.get(i.get("kind"), KINDS["other"])[2]))
            pdf.set_draw_color(*pdfkit.LINE)
            pdf.line(14, pdf.get_y() + 1.2, 202, pdf.get_y() + 1.2)
            pdf.set_y(pdf.get_y() + 1.5)
    pdf.ln(5)
    if pdf.get_y() > 255:
        pdf.add_page()
    pdf.set_x(14)
    pdf.set_font("helvetica", "I", 7.5)
    pdf.set_text_color(*pdfkit.STEEL)
    pdf.multi_cell(188, 3.8, C("One line through the box = installed. A cross = checked before "
                               "close-up. " + TYPICAL_NOTE))
    return bytes(pdf.output())


@st.cache_data(show_spinner=False, max_entries=8)
def _pdf_cached(items_json, proj_json, company):
    return build_pdf(json.loads(items_json), json.loads(proj_json), company)


def _csv(items):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["No.", "Status", "Room", "Item", "Kind", "Sheet", "Height on drawings",
                "Called out on drawings", "Typical / backing", "Marks on sheet", "Your note"])
    for i in sorted(items, key=lambda i: (_room(i), i.get("n", 0))):
        w.writerow([f"B{i.get('n')}", i.get("status", ""), _room(i), i.get("item", ""),
                    KINDS.get(i.get("kind"), KINDS["other"])[0], i.get("sheet", ""),
                    i.get("height", ""), "Yes" if i.get("called_out") else "No",
                    KINDS.get(i.get("kind"), KINDS["other"])[2], len(i.get("boxes") or []),
                    i.get("remark", "")])
    return out.getvalue().encode("utf-8-sig")


# ------------------------------------------------------------------------ UI

def _scan_controls(proj, file_bytes, drawing_index, scope_pages):
    pid = proj["id"]
    label_fn = lambda p: drawing_index.get(str(p), f"Page {p}")
    likely = likely_sheets(drawing_index)
    # Options are plain words and the counts are only how they are shown, so a
    # change in the counts never changes which one is picked. The key carries
    # whether there ARE likely sheets: before the set is indexed there are
    # none, and the choice made then must not stick once there are.
    names = {"likely": f"Sheets likely to show it ({len(likely)})",
             "scope": f"Sheets picked in the side panel ({len(scope_pages)})"}
    c1, c2 = st.columns([3, 1.2], vertical_alignment="bottom")
    pick = c1.radio("Sheets to read", ["likely", "scope"] if likely else ["scope"],
                    format_func=names.get, horizontal=True, key=f"blk_scope_{bool(likely)}",
                    help="'Likely' means plans, enlarged plans, interior elevations, millwork, "
                         "restroom, equipment, finish and ceiling sheets, going by their "
                         "titles. Structural and MEP sheets are left out.")
    pages = likely if pick == "likely" else list(scope_pages)
    go = c2.button(f"Scan {len(pages)} sheet{'s' if len(pages) != 1 else ''}", key="blk_scan",
                   type="primary", disabled=not pages, **compat.stretch())
    if pages:
        names = [label_fn(p).split(" - ")[0] for p in pages]
        st.caption("Reads: " + ", ".join(names[:14]) + (f" and {len(names) - 14} more"
                                                         if len(names) > 14 else ""))
    if go:
        found, warns, report = analysis.blocking_scan(file_bytes, pages, label_fn)
        for w in warns:
            _say("warning", w)
        if report["ok"] == 0:
            _say("error", "**The blocking scan did not run.** The list below is unchanged.")
        else:
            new, same, status = merge(pid, proj.get("pdf_sig", ""), found, file_bytes,
                                      drawing_index)
            _say("success", f"Found {new} new item{'s' if new != 1 else ''}"
                            + (f"; {same} were already on the list and kept their status"
                               if same else "") + ".")
            warn = projects.save_note(status)
            if warn:
                _say("warning", warn)
        st.rerun()


def _add_form(proj, file_bytes, drawing_index):
    pid = proj["id"]
    with st.expander("Add an item yourself", expanded=False):
        st.caption("For what the drawings don't show: something off a shop drawing or a cut "
                   "sheet, or a thing the owner asked for on a walk.")
        with st.form("blk_add", clear_on_submit=True, border=False):
            c1, c2 = st.columns([3, 1.6])
            item = c1.text_input("Item", placeholder="Floating shelves, 3 high, behind the bar")
            room = c2.text_input("Room", placeholder="BAR 105")
            c3, c4, c5 = st.columns([1.6, 1.6, 1.4])
            names = {v[0]: k for k, v in KINDS.items()}
            kind = c3.selectbox("Kind", list(names), index=list(names).index("Other"))
            sheets = ["(none)"] + [drawing_index[k] for k in sorted(drawing_index, key=int)]
            sheet = c4.selectbox("Sheet", sheets)
            height = c5.text_input("Height", placeholder='48" AFF to bottom')
            tag = st.text_input("Tag printed on that sheet (optional)", placeholder="MW-4",
                                help="If the item has a tag on the sheet, every place it is "
                                     "printed gets a mark on the drawing.")
            if st.form_submit_button("Add to the list", type="primary"):
                if not item.strip():
                    _say("warning", "Say what the item is first.")
                else:
                    page = viewer.page_for(sheet, drawing_index) if sheet != "(none)" else None
                    items = _items(pid)
                    rec = {"project_id": pid, "n": max([int(i.get("n") or 0) for i in items] + [0]) + 1,
                           "item": item.strip()[:200], "room": room.strip()[:80],
                           "sheet": sheet if page else "", "page": page,
                           "sig": proj.get("pdf_sig", ""), "kind": names[kind],
                           "tag": tag.strip()[:80], "called_out": False, "note": "",
                           "height": height.strip()[:80], "height_yours": bool(height.strip()),
                           "status": "Needed", "remark": "", "source": "you",
                           "boxes": _boxes(file_bytes, page, tag),
                           "created": datetime.now().isoformat()}
                    items.append(rec)
                    warn = projects.save_note(_save(pid, rec))
                    if warn:
                        _say("warning", warn)
                st.rerun()


def render(proj, file_bytes, drawing_index, scope_pages):
    pid = proj["id"]
    st.markdown('<div class="section-title">Blocking</div>', unsafe_allow_html=True)
    st.caption("Finds everything on the drawings that fastens to a wall or hangs from a "
               "ceiling, because each of those needs backing whether or not the drawings "
               "say so. Heights are quoted only where they are printed; anything typical is "
               "labeled typical.")
    for level, text in st.session_state.pop("_blk_msgs", []):
        getattr(st, level, st.info)(text)

    _scan_controls(proj, file_bytes, drawing_index, scope_pages)
    items = _items(pid)
    if not items:
        st.info("Nothing on the list yet. Run a scan, or add items yourself below.")
        _add_form(proj, file_bytes, drawing_index)
        return

    live = [i for i in items if i.get("status") != "Not needed"]
    counts = {s: sum(1 for i in items if i.get("status") == s) for s in STATUSES}
    silent = sum(1 for i in live if not i.get("called_out") and i.get("status") != "Optional")
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Needed", counts["Needed"])
    m2.metric("Installed, not checked", counts["Installed"])
    m3.metric("Checked", counts["Checked"])
    m4.metric("Not called out on drawings", silent,
              help="Items the drawings show but never ask for backing on. These are the "
                   "ones that get missed.")
    if counts["Optional"]:
        st.caption(f"Plus {counts['Optional']} optional (cabinet runs, where backing is good "
                   f"practice rather than a must). Change one to Needed and it counts.")

    open_by_room = {}
    for i in live:
        if i.get("status") in OPEN:
            open_by_room[_room(i)] = open_by_room.get(_room(i), 0) + 1
    if open_by_room:
        st.caption("Still open before close-up: "
                   + " · ".join(f"{r} {n}" for r, n in sorted(open_by_room.items(),
                                                              key=lambda kv: -kv[1])[:12]))
    else:
        st.success("Every item is checked. Nothing is waiting on blocking.")

    # ---- filters ----------------------------------------------------------
    rooms = sorted({_room(i) for i in items})
    f1, f2, f3 = st.columns([2, 2, 2.2], vertical_alignment="bottom")
    room = f1.selectbox("Room", ["All rooms"] + rooms, key="blk_room")
    show = f2.selectbox("Show", ["Open items", "Open and optional", "Everything",
                                 "Not called out on drawings", "Marked not needed"],
                        key="blk_show")
    f3.toggle("Show blocking marks on the drawings", value=True, key="blk_marks",
              help="In the Plan Room, each place an item's tag is printed gets a dashed box: "
                   "amber needed, grey optional, blue installed, green checked.")

    def keep(i):
        if room != "All rooms" and _room(i) != room:
            return False
        if show == "Open items":
            return i.get("status") in OPEN
        if show == "Open and optional":
            return i.get("status") in OPEN or i.get("status") == "Optional"
        if show == "Not called out on drawings":
            return i.get("status") != "Not needed" and not i.get("called_out")
        if show == "Marked not needed":
            return i.get("status") == "Not needed"
        return True

    shown = sorted([i for i in items if keep(i)],
                   key=lambda i: (_room(i), KINDS.get(i.get("kind"), KINDS["other"])[1],
                                  i.get("n", 0)))
    rows = [{"No.": f"B{i['n']}", "Status": i.get("status", "Needed"), "Room": _room(i),
             "Item": i.get("item", ""), "Height on drawings": i.get("height", ""),
             "On drawings": "Called out" if i.get("called_out") else "Not called out",
             "Typical / backing": KINDS.get(i.get("kind"), KINDS["other"])[2],
             "Sheet": str(i.get("sheet", "")).split(" - ")[0],
             "Marks": len(i.get("boxes") or []), "Your note": i.get("remark", "")}
            for i in shown]

    # The table's key changes whenever what is under it changes. Its edits are
    # remembered by row position, so a table that kept its key across a
    # filter change would apply the last edit to whichever item now sat in
    # that row.
    ver = st.session_state.get("_blk_ver", 0)
    edited = st.data_editor(
        rows, key=f"blk_tbl_{ver}_{room}_{show}", hide_index=True, **compat.stretch(),
        height=min(560, 74 + 35 * max(1, len(rows))),
        disabled=["No.", "Room", "Item", "On drawings", "Typical / backing", "Sheet", "Marks"],
        column_config={
            "No.": st.column_config.TextColumn(width=60),
            "Status": st.column_config.SelectboxColumn(options=STATUSES, required=True, width=120),
            "Item": st.column_config.TextColumn(width="large"),
            "Height on drawings": st.column_config.TextColumn(
                width=150, help="Only what is printed on the sheet. Empty means the drawings "
                                "give no height. Type one in once you have it."),
            "Typical / backing": st.column_config.TextColumn(
                width="large", help="Common practice and ADA limits. Not from these drawings."),
            "Marks": st.column_config.NumberColumn(
                width=70, help="How many places this item's tag was found on its sheet."),
            "Your note": st.column_config.TextColumn(width="medium"),
        })
    by_no = {f"B{i['n']}": i for i in shown}
    changed, status = 0, "cloud"
    for row in edited:
        i = by_no.get(row.get("No."))
        if not i:
            continue
        # Both sides are tidied the same way before comparing. If they weren't,
        # a stored value with a stray space would look "edited" on every run
        # and the page would save and reload itself forever.
        tidy = lambda v, n: " ".join(str(v or "").split())[:n]
        new_s = row.get("Status") if row.get("Status") in STATUSES else "Needed"
        new_h, new_r = tidy(row.get("Height on drawings"), 80), tidy(row.get("Your note"), 300)
        old_h, old_r = tidy(i.get("height"), 80), tidy(i.get("remark"), 300)
        if new_s != i.get("status", "Needed") or new_h != old_h or new_r != old_r:
            if new_h != old_h:
                i["height_yours"] = bool(new_h)
            i.update(status=new_s, height=new_h, remark=new_r)
            status = _worse(status, _save(pid, i))
            changed += 1
    if changed:
        warn = projects.save_note(status)
        if warn:
            _say("warning", warn)
        st.session_state._blk_ver = ver + 1
        st.rerun()
    st.caption(TYPICAL_NOTE)

    # ---- jump to an item on its sheet ---------------------------------------
    placed = [i for i in shown if i.get("boxes") and i.get("page")]
    j1, j2 = st.columns([4, 1], vertical_alignment="bottom")
    if placed:
        pick = j1.selectbox(
            "Show on the drawing", placed, key=f"blk_jump_{room}_{show}",
            format_func=lambda i: f"B{i['n']}  {i.get('item', '')[:70]}  ·  "
                                  f"{str(i.get('sheet', '')).split(' - ')[0]}  ·  "
                                  f"{len(i['boxes'])} mark{'s' if len(i['boxes']) != 1 else ''}")
        if j2.button("Show", key="blk_show_btn", **compat.stretch()):
            b = pick["boxes"][0]
            viewer.show_evidence({"page": pick["page"], "x": b["x"], "y": b["y"], "w": b["w"],
                                  "h": b["h"], "quote": pick.get("tag", "")},
                                 label=f"BLOCKING B{pick['n']}")
            st.rerun()
    unplaced = sum(1 for i in shown if not i.get("boxes"))
    if unplaced:
        st.caption(f"{unplaced} of these {len(shown)} have no mark on a sheet: their tag wasn't "
                   f"found in the sheet's text (or the set is a scan). They are on the list "
                   f"and in the schedule all the same.")

    _add_form(proj, file_bytes, drawing_index)

    # ---- hand-offs ----------------------------------------------------------
    d1, d2, _ = st.columns([1.3, 1.3, 3])
    slim = [{k: v for k, v in i.items() if k != "boxes"} for i in items]
    d1.download_button(
        "Blocking schedule (PDF)", key="blk_pdf", type="primary", **compat.stretch(),
        data=_pdf_cached(json.dumps(slim, sort_keys=True, default=str),
                         json.dumps({k: proj.get(k, "") for k in ("name", "number", "location")}),
                         projects.company(proj)),
        file_name=f"Blocking_{str(proj.get('name', 'project')).replace(' ', '_')}.pdf",
        mime="application/pdf")
    d2.download_button("Spreadsheet (CSV)", key="blk_csv", data=_csv(items), **compat.stretch(),
                       file_name=f"Blocking_{str(proj.get('name', 'project')).replace(' ', '_')}.csv",
                       mime="text/csv")
