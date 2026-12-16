"""The finish schedule: every room, surface by surface, and every fixture in it.

WHY. "Which white?" is asked on a job more often than any structural question,
and the answer lives in an email thread. A finish schedule puts it in one
table: for each room, what the floor, base, walls, ceiling, trim and doors
are -- product, color, sheen, who supplies it -- and for each fixture, the
maker and model. The owner signs it; the painter, the tile setter and the
plumber build from it.

HOW IT FITS THE REST
  Selections   tracks the DECISION: by when, the allowance, what it cost.
               A row here can be tied to a selection line. When the row is
               filled in, that selection is marked Selected with the choice
               written on it; the money stays on the Selections page.
  Room signs   show each room's rows to whoever scans the sign.
  House manual gives the same rows to the owners at the end.
So a finish is typed once, here.

Nothing on this page is AI. A row with no product is a decision still to make,
and is counted as one.
"""
import io
import re
from datetime import datetime

import streamlit as st

import sp_compat as compat
import sp_photowalk as photowalk
import sp_review as review
import sp_ui as ui

SURFACES = ["Floor", "Base", "Walls", "Ceiling", "Trim and casing", "Doors", "Cabinets", "Countertop", "Tile",
            "Backsplash", "Shower", "Stair", "Other"]
EVERY_ROOM = ["Floor", "Base", "Walls", "Ceiling", "Trim and casing", "Doors"]       # the grid a room starts with
WET = ["Cabinets", "Countertop", "Tile"]                                             # added for kitchens and baths
BY = ["Contractor", "Owner", "Subcontractor"]
STATUSES = ["Needed", "Options sent", "Selected", "Ordered", "On site", "Not required"]
VIEWS = ["Finishes", "Fixtures", "The whole schedule"]
_WET = re.compile(r"kitchen|bath|powder|laundry|pantry|mud", re.I)


def _clean(v, n):
    return " ".join(str(v or "").split())[:n]


def _say(level, text):
    st.session_state.setdefault("_fin_msgs", []).append((level, text))


def finishes(pid):
    return [dict(r) for r in review.record(pid).get("finish_rows") or []]


def fixtures(pid):
    return [dict(r) for r in review.record(pid).get("fixture_rows") or []]


def starting_grid(rooms, have):
    """Blank rows for every room that has none yet: the six surfaces every room has, plus three more for a wet room."""
    seen = {r["room"] for r in have}
    out = []
    for room in rooms:
        if room in seen:
            continue
        for surface in EVERY_ROOM + (WET if _WET.search(room) else []):
            out.append({"room": room, "surface": surface, "product": "", "color": "", "sheen": "", "supplier": "",
                        "status": "Needed", "note": "", "sel": ""})
    return out


def decided(row):
    """Is this row an answer? A product, or a plain 'not required'."""
    return bool(str(row.get("product") or row.get("item_model") or "").strip()) or row.get("status") == "Not required"


def progress(fin, fix):
    """(decided, of how many) across both tables. A fixture is decided when it has a maker or a model."""
    f_done = sum(1 for r in fin if decided(r))
    x_done = sum(1 for r in fix if str(r.get("maker") or r.get("model") or "").strip() or r.get("status") == "Not required")
    return f_done + x_done, len(fin) + len(fix)


def describe(row):
    """One finish as it reads on a sign: 'White oak, 5 in., natural, matte'."""
    return ", ".join(x for x in (_clean(row.get("product"), 120), _clean(row.get("color"), 60), _clean(row.get("sheen"), 40)) if x)


def describe_fixture(row):
    bits = " ".join(x for x in (_clean(row.get("maker"), 60), _clean(row.get("model"), 60)) if x)
    fin = _clean(row.get("finish"), 40)
    qty = str(row.get("qty") or "").strip()
    return ", ".join(x for x in (bits, fin, f"qty {qty}" if qty and qty not in ("1", "1.0") else "") if x)


def for_room(pid, room):
    """What a room's sign and the house manual show for it: [(label, value)]. Only rows that are answers,
    and never a supplier, a note or a price."""
    rec = review.record(pid)
    out = [(r.get("surface", ""), describe(r)) for r in rec.get("finish_rows") or []
           if r.get("room") == room and describe(r)]
    out += [(r.get("item", ""), describe_fixture(r) + (" (by owner)" if r.get("by") == "Owner" else ""))
            for r in rec.get("fixture_rows") or [] if r.get("room") == room and describe_fixture(r)]
    return out


# ------------------------------------------------------- tied to Selections

def selection_labels(pid):
    """{label: n} of the job's selection lines, for tying a row to one."""
    try:
        import sp_selections as selections
        return {f"{i['n']} · {str(i.get('item', ''))[:48]}": i["n"] for i in sorted(selections._items(pid), key=lambda i: int(i["n"]))}
    except Exception:
        return {}


def push_to_selections(pid, rows, say):
    """A row that is now an answer marks its selection Selected and writes the choice on it. Never moves one
    backwards, and never touches the money. -> how many were marked. `say`: row -> the choice in words."""
    try:
        import sp_selections as selections
        items = {int(i["n"]): i for i in selections._items(pid)}
    except Exception:
        return 0
    n = 0
    for r in rows:
        m = re.match(r"\s*(\d+)", str(r.get("sel") or ""))
        item = items.get(int(m.group(1))) if m else None
        text = say(r)
        if not item or not text or item.get("status") not in selections.OPEN:
            continue
        item.update(status="Selected", choice=(text if not item.get("choice") else item["choice"])[:200])
        selections._save(pid, item)
        n += 1
    return n


# ------------------------------------------------------------------ files

def _latin(v):
    return str(v or "").replace("—", "-").replace("–", "-").replace("’", "'").replace("“", '"') \
        .replace("”", '"').replace("·", "-").encode("latin-1", "replace").decode("latin-1")


def schedule_pdf(proj, fin, fix, rooms, company=""):
    """The schedule as a document to issue: a table a room, the fixtures, and a line to sign."""
    from fpdf import FPDF
    pdf = FPDF(orientation="L", unit="mm", format="letter")
    pdf.set_auto_page_break(True, margin=14)
    pdf.set_margins(12, 12, 12)
    pdf.add_page()
    W = pdf.w - 24
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 8, _latin("FINISH SCHEDULE"), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 5, _latin(" - ".join(x for x in (company, proj.get("name", "")) if x)), new_x="LMARGIN", new_y="NEXT")
    done, total = progress(fin, fix)
    pdf.set_text_color(100, 100, 100)
    pdf.cell(0, 5, _latin(f"Issued {datetime.now():%B %d, %Y}. {done} of {total} lines decided. "
                          f"A blank line is a decision still to be made."), new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(0, 0, 0)

    def table(title, heads, widths, rows):
        if pdf.get_y() > pdf.h - 40:
            pdf.add_page()
        pdf.ln(3)
        pdf.set_font("Helvetica", "B", 11)
        pdf.cell(0, 6, _latin(title), new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "B", 8)
        pdf.set_fill_color(235, 235, 237)
        for h, w in zip(heads, widths):
            pdf.cell(w, 6, _latin(h), border=1, fill=True)
        pdf.ln()
        pdf.set_font("Helvetica", "", 8)
        for r in rows:
            cells = [_latin(c) for c in r]
            lines = max(1, max(len(pdf.multi_cell(w, 4.2, c, dry_run=True, output="LINES")) for c, w in zip(cells, widths)))
            h = 4.2 * lines + 1.4
            if pdf.get_y() + h > pdf.h - 14:
                pdf.add_page()
            x, y = pdf.get_x(), pdf.get_y()
            for c, w in zip(cells, widths):
                pdf.rect(x, y, w, h)
                pdf.set_xy(x + 0.6, y + 0.7)
                pdf.multi_cell(w - 1.2, 4.2, c)
                x += w
            pdf.set_xy(12, y + h)

    order = list(rooms) + sorted({r["room"] for r in fin + fix if r.get("room") not in rooms})
    for room in order:
        mine = [r for r in fin if r.get("room") == room]
        if mine:
            table(room, ["Surface", "Product", "Color", "Sheen or finish", "Supplied by", "Status", "Note"],
                  [W * f for f in (0.11, 0.27, 0.16, 0.12, 0.12, 0.09, 0.13)],
                  [[r.get("surface"), r.get("product"), r.get("color"), r.get("sheen"), r.get("supplier"),
                    r.get("status") if decided(r) else "TO DECIDE", r.get("note")] for r in mine])
    if fix:
        table("Fixtures, appliances and hardware", ["Room", "Item", "Maker", "Model", "Finish", "Qty", "By", "Status", "Note"],
              [W * f for f in (0.12, 0.17, 0.13, 0.15, 0.10, 0.05, 0.09, 0.08, 0.11)],
              [[r.get("room"), r.get("item"), r.get("maker"), r.get("model"), r.get("finish"), r.get("qty"), r.get("by"),
                r.get("status"), r.get("note")] for r in sorted(fix, key=lambda r: (order.index(r["room"]) if r.get("room") in order else 99))])
    if pdf.get_y() > pdf.h - 42:
        pdf.add_page()
    pdf.ln(8)
    pdf.set_font("Helvetica", "", 9)
    pdf.multi_cell(0, 4.6, _latin("Approved as the finishes to be built. A change after this date is a change to the work and may "
                                  "change the price and the schedule."), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(9)
    pdf.cell(W * 0.45, 5, "Owner: ______________________________________")
    pdf.cell(W * 0.25, 5, "Date: ________________")
    pdf.cell(0, 5, "Builder: ______________________________", new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


def schedule_xlsx(proj, fin, fix):
    import xlsxwriter
    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"in_memory": True})
    head = wb.add_format({"bold": True, "bg_color": "#EBEBED", "border": 1})
    cell = wb.add_format({"border": 1, "text_wrap": True, "valign": "top"})
    for name, heads, keys, rows, widths in (
            ("Finishes", ["Room", "Surface", "Product", "Color", "Sheen or finish", "Supplied by", "Status", "Note"],
             ["room", "surface", "product", "color", "sheen", "supplier", "status", "note"], fin, [18, 16, 34, 22, 16, 18, 13, 30]),
            ("Fixtures", ["Room", "Item", "Maker", "Model", "Finish", "Qty", "By", "Status", "Note"],
             ["room", "item", "maker", "model", "finish", "qty", "by", "status", "note"], fix, [18, 24, 18, 22, 16, 6, 14, 13, 30])):
        ws = wb.add_worksheet(name)
        for c, (h, w) in enumerate(zip(heads, widths)):
            ws.write(0, c, h, head)
            ws.set_column(c, c, w)
        for r, row in enumerate(rows, 1):
            for c, k in enumerate(keys):
                ws.write(r, c, row.get(k) if row.get(k) is not None else "", cell)
        ws.freeze_panes(1, 0)
        ws.autofilter(0, 0, max(1, len(rows)), len(heads) - 1)
    wb.close()
    return buf.getvalue()


# ------------------------------------------------------------------ page

def _finishes(proj, rooms):
    pid = proj["id"]
    rows = finishes(pid)
    fresh = starting_grid(rooms, rows)
    if fresh:
        named = sorted({r["room"] for r in fresh})
        c1, c2 = st.columns([1.5, 3], vertical_alignment="center")
        if c1.button(f"Start the grid for {len(named)} room{'s' if len(named) != 1 else ''}", key="fin_start",
                     type="primary" if not rows else "secondary", **compat.stretch()):
            review.save(pid, finish_rows=rows + fresh)
            _say("success", f"{len(fresh)} blank lines added: floor, base, walls, ceiling, trim and doors for each room, "
                            f"plus cabinets, countertop and tile for kitchens and baths.")
            st.rerun()
        c2.caption("Rooms with no lines yet: " + ", ".join(named[:10]) + ("..." if len(named) > 10 else "")
                   + ". The room list is the Photo Walk's; add or rename rooms there.")
    if not rows:
        if not rooms:
            st.info("There are no rooms on this job yet. Add them on the Photo Walk page (Field).")
        return
    labels = selection_labels(pid)
    c1, c2 = st.columns([1.4, 3], vertical_alignment="bottom")
    used = [r for r in rooms if any(x["room"] == r for x in rows)] + sorted({x["room"] for x in rows if x["room"] not in rooms})
    room = c1.selectbox("Room", ["All rooms"] + used, key="fin_room", label_visibility="collapsed")
    only = c2.checkbox("Still to decide only", key="fin_only")
    idx = [i for i, r in enumerate(rows) if (room == "All rooms" or r["room"] == room) and (not only or not decided(r))]
    table = [{"Room": rows[i]["room"], "Surface": rows[i]["surface"], "Product": rows[i].get("product", ""),
              "Color": rows[i].get("color", ""), "Sheen or finish": rows[i].get("sheen", ""),
              "Supplied by": rows[i].get("supplier", ""), "Status": rows[i].get("status", "Needed"),
              "Selection line": rows[i].get("sel", ""), "Note": rows[i].get("note", ""), "Remove": False} for i in idx]
    edited = st.data_editor(table, hide_index=True, num_rows="dynamic", **compat.stretch(), height=min(760, 80 + 35 * len(table)),
                            key=f"fin_tbl_{room}_{only}_{len(rows)}",
                            column_config={"Room": st.column_config.SelectboxColumn(options=used or rooms, required=True),
                                           "Surface": st.column_config.SelectboxColumn(options=SURFACES, required=True),
                                           "Product": st.column_config.TextColumn(width="large", max_chars=120),
                                           "Color": st.column_config.TextColumn(max_chars=60),
                                           "Sheen or finish": st.column_config.TextColumn(max_chars=40),
                                           "Supplied by": st.column_config.TextColumn(max_chars=60),
                                           "Status": st.column_config.SelectboxColumn(options=STATUSES, required=True),
                                           "Selection line": st.column_config.SelectboxColumn(options=[""] + list(labels),
                                               help="Tie this line to a decision on the Selections page. When you fill in the "
                                                    "product, that selection is marked Selected with the choice written on it."),
                                           "Note": st.column_config.TextColumn(max_chars=160),
                                           "Remove": st.column_config.CheckboxColumn(width="small")})
    if st.button("Save the finishes", key="fin_save", type="primary"):
        keep = [r for i, r in enumerate(rows) if i not in set(idx)]
        new = []
        for e in edited:
            if e.get("Remove") or not e.get("Room") or not e.get("Surface"):
                continue
            row = {"room": e["Room"], "surface": e["Surface"], "product": _clean(e.get("Product"), 120),
                   "color": _clean(e.get("Color"), 60), "sheen": _clean(e.get("Sheen or finish"), 40),
                   "supplier": _clean(e.get("Supplied by"), 60), "status": e.get("Status") if e.get("Status") in STATUSES else "Needed",
                   "sel": e.get("Selection line") or "", "note": _clean(e.get("Note"), 160)}
            if row["product"] and row["status"] == "Needed":        # an answer has been typed: it is no longer "needed"
                row["status"] = "Selected"
            new.append(row)
        order = {r: k for k, r in enumerate(rooms)}
        out = sorted(keep + new, key=lambda r: (order.get(r["room"], 999), r["room"], SURFACES.index(r["surface"]) if r["surface"] in SURFACES else 99))
        review.save(pid, finish_rows=out)
        marked = push_to_selections(pid, new, describe)
        _say("success", f"Saved {len(new)} line{'s' if len(new) != 1 else ''}."
             + (f" {marked} selection{'s' if marked != 1 else ''} marked Selected on the Selections page." if marked else ""))
        st.rerun()
    st.caption("Fill a column down the way you would in a spreadsheet: type one cell, then drag its corner. Add a line at "
               "the bottom for anything a room has that the grid does not (a backsplash, a stair).")


def _fixtures(proj, rooms):
    pid = proj["id"]
    rows = fixtures(pid)
    labels = selection_labels(pid)
    used = list(rooms) + sorted({x["room"] for x in rows if x.get("room") not in rooms})
    table = [{"Room": r.get("room", ""), "Item": r.get("item", ""), "Maker": r.get("maker", ""), "Model": r.get("model", ""),
              "Finish": r.get("finish", ""), "Qty": r.get("qty") or 1, "By": r.get("by", BY[0]), "Status": r.get("status", "Needed"),
              "Selection line": r.get("sel", ""), "Note": r.get("note", ""), "Remove": False} for r in rows] or \
            [{"Room": used[0] if used else "", "Item": "", "Maker": "", "Model": "", "Finish": "", "Qty": 1, "By": BY[0],
              "Status": "Needed", "Selection line": "", "Note": "", "Remove": False}]
    st.caption("Everything that is bought as a thing, not applied as a surface: faucets, sinks, toilets, tubs, light "
               "fixtures, fans, appliances, door hardware, mirrors, accessories. \"By\" is who supplies it: that is the "
               "question that causes the argument.")
    edited = st.data_editor(table, hide_index=True, num_rows="dynamic", **compat.stretch(), height=min(760, 80 + 35 * len(table)),
                            key=f"fix_tbl_{len(rows)}",
                            column_config={"Room": st.column_config.SelectboxColumn(options=used, required=True),
                                           "Item": st.column_config.TextColumn(required=True, max_chars=80, width="medium"),
                                           "Maker": st.column_config.TextColumn(max_chars=60), "Model": st.column_config.TextColumn(max_chars=60),
                                           "Finish": st.column_config.TextColumn(max_chars=40),
                                           "Qty": st.column_config.NumberColumn(min_value=0, max_value=999, step=1, width="small"),
                                           "By": st.column_config.SelectboxColumn(options=BY, required=True),
                                           "Status": st.column_config.SelectboxColumn(options=STATUSES, required=True),
                                           "Selection line": st.column_config.SelectboxColumn(options=[""] + list(labels)),
                                           "Note": st.column_config.TextColumn(max_chars=160),
                                           "Remove": st.column_config.CheckboxColumn(width="small")})
    if st.button("Save the fixtures", key="fix_save", type="primary"):
        new = []
        for e in edited:
            if e.get("Remove") or not _clean(e.get("Item"), 80) or not e.get("Room"):
                continue
            try:
                qty = int(float(e.get("Qty") or 1))
            except (TypeError, ValueError):
                qty = 1
            row = {"room": e["Room"], "item": _clean(e.get("Item"), 80), "maker": _clean(e.get("Maker"), 60),
                   "model": _clean(e.get("Model"), 60), "finish": _clean(e.get("Finish"), 40), "qty": qty,
                   "by": e.get("By") if e.get("By") in BY else BY[0], "status": e.get("Status") if e.get("Status") in STATUSES else "Needed",
                   "sel": e.get("Selection line") or "", "note": _clean(e.get("Note"), 160)}
            if (row["maker"] or row["model"]) and row["status"] == "Needed":
                row["status"] = "Selected"
            new.append(row)
        order = {r: k for k, r in enumerate(rooms)}
        new.sort(key=lambda r: (order.get(r["room"], 999), r["room"]))
        review.save(pid, fixture_rows=new)
        marked = push_to_selections(pid, new, describe_fixture)
        _say("success", f"Saved {len(new)} fixture{'s' if len(new) != 1 else ''}."
             + (f" {marked} selection{'s' if marked != 1 else ''} marked Selected on the Selections page." if marked else ""))
        st.rerun()


def _whole(proj, rooms):
    pid = proj["id"]
    fin, fix = finishes(pid), fixtures(pid)
    if not fin and not fix:
        st.info("Nothing on the schedule yet. Start with Finishes.")
        return
    order = list(rooms) + sorted({r["room"] for r in fin if r["room"] not in rooms})
    cols = [s for s in SURFACES if any(r["surface"] == s for r in fin)]
    grid = []
    for room in order:
        mine = {r["surface"]: r for r in fin if r["room"] == room}
        if mine:
            grid.append({"Room": room, **{c: (describe(mine[c]) or ("—" if mine[c].get("status") == "Not required" else "TO DECIDE"))
                                         if c in mine else "" for c in cols}})
    if grid:
        st.dataframe(grid, hide_index=True, **compat.stretch(), height=min(640, 42 + 35 * len(grid)))
    todo = [f"{r['room']}: {r['surface'].lower()}" for r in fin if not decided(r)] + \
           [f"{r['room']}: {r['item']}" for r in fix if not (r.get("maker") or r.get("model") or r.get("status") == "Not required")]
    if todo:
        with st.expander(f"Still to decide ({len(todo)})"):
            st.write("; ".join(todo))
    try:
        import sp_signs as signs
        company = signs.settings(proj).get("company", "")
    except Exception:
        company = ""
    c1, c2, c3 = st.columns([1, 1, 2])
    if c1.button("Make the schedule (PDF)", key="fin_pdf_go", type="primary", **compat.stretch()):
        with st.spinner("Making it..."):
            st.session_state["_fin_pdf"] = (pid, schedule_pdf(proj, fin, fix, rooms, company))
    got = st.session_state.get("_fin_pdf")
    if got and got[0] == pid:
        c3.download_button("Download the schedule (PDF)", got[1], file_name="finish-schedule.pdf", mime="application/pdf", key="fin_pdf")
    c2.download_button("Download (Excel)", schedule_xlsx(proj, fin, fix), file_name="finish-schedule.xlsx", key="fin_xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", **compat.stretch())
    st.caption("The PDF has a table for each room, the fixtures, and a line for the owner to sign. Issue it again "
               "whenever it changes; the date is on it.")


def render(proj):
    pid = proj["id"]
    ui.title("Finishes", "Every room, surface by surface, and every fixture in it: what it is, what color, who supplies "
                         "it. Typed once here, it shows on the room's sign and in the owners' house manual.",
             modern="Finish schedule")
    for level, text in st.session_state.pop("_fin_msgs", []):
        getattr(st, level, st.info)(text)
    rooms = photowalk.rooms(proj)
    done, total = progress(finishes(pid), fixtures(pid))
    if total:
        st.progress(done / total, text=f"{done} of {total} lines decided" + (f", {total - done} still to decide" if total - done else ""))
    view = st.radio("View", VIEWS, horizontal=True, key="fin_view", label_visibility="collapsed")
    if view == "Finishes":
        _finishes(proj, rooms)
    elif view == "Fixtures":
        _fixtures(proj, rooms)
    else:
        _whole(proj, rooms)
