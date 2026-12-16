"""Punch list, pinned to the drawings.

An item is a thing to fix, where it is, who owns it, and proof it's done:
description, location, trade, a photo, and -- when it was dropped from the
Plan Room -- the exact spot on the sheet. Status runs Open -> Ready for
review -> Closed, because "the sub says it's done" and "I walked it and it's
done" are different facts and the list has to hold both.

Pins are stored in PAPER INCHES on a specific sheet of a specific drawing
set, like measurements, so they stay put when the render resolution changes
and don't wander onto the wrong sheet after a re-issue.
"""
import io
import json
import time
from datetime import date, datetime, timedelta

import pandas as pd
import streamlit as st

import sp_ui as ui
from fpdf.enums import XPos, YPos

import sp_compat as compat
import sp_jobtype as jobtype
import sp_firebase as firebase
import sp_photos as photos
import sp_projects as projects
import sp_rfi as pdfkit
from sp_config import COL_PUNCH

STATUSES = ["Open", "Ready for review", "Closed"]
PRIORITIES = ["Normal", "High", "Low"]


# Other things a pin on the drawing can be. The pages that own them register
# here (SitePilotAI_Cloud does it once both are loaded), so this module does
# not have to know about them.
PIN_KINDS = {}        # "question" / "logistics" -> form(proj, drawing_index, req) for a new pin
PIN_OPENERS = {}      # id prefix ("Q", "L") -> dialog body(proj, drawing_index, id) for an existing pin

# ------------------------------------------------------------------- store

def _items(pid):
    """All punch items for the project, fetched once per session."""
    store = st.session_state.setdefault("_punch", {})
    if pid not in store:
        store[pid] = firebase.doc_list(COL_PUNCH, where=("project_id", "==", pid), limit=2000) \
            if firebase.is_live() else []
    return store[pid]


def _write(pid, item):
    item["updated"] = datetime.now().isoformat()
    ok = firebase.doc_set(COL_PUNCH, f"{pid}_{item['n']}", item)
    return "cloud" if ok else ("lost" if firebase.is_live() else "session")


def _next_number(pid):
    used = [int(i.get("n") or 0) for i in _items(pid)]
    return max(used + [int((st.session_state.get("active_project") or {}).get("punch_counter", 0) or 0)]) + 1


def _store_photo(pid, n, which, uploaded):
    """-> storage path, or a session key when cloud storage isn't available."""
    data, _ = photos._prepare(uploaded)
    key = f"projects/{pid}/punch/{n}_{which}_{int(time.time())}.jpg"
    st.session_state.setdefault("_punch_blobs", {})[key] = data     # shown at once either way
    firebase.upload_bytes(key, data, "image/jpeg")
    return key


def _photo(item, which):
    key = item.get(f"photo_{which}")
    if not key:
        return None
    return st.session_state.get("_punch_blobs", {}).get(key) or photos._remote_bytes(key)


def pins_for(pid, sig, page):
    """Pins to draw on one sheet of the current drawing set."""
    out = []
    for i in _items(pid):
        if i.get("page") == int(page) and i.get("x") is not None and \
                (not i.get("sig") or not sig or i["sig"] == sig):
            out.append({"id": str(i["n"]), "n": i["n"], "x": i["x"], "y": i["y"],
                        "status": i.get("status", "Open"), "text": i.get("description", "")})
    return out


def _overdue(item, today):
    try:
        return item.get("status") != "Closed" and item.get("due") and \
            date.fromisoformat(item["due"]) < today
    except ValueError:
        return False


# ------------------------------------------------------------------ dialog

def _show_on_drawing(item):
    st.session_state.active_sheet = int(item["page"])
    st.session_state._focus = {"page": int(item["page"]), "x": item["x"], "y": item["y"],
                               "view": "", "id": int(time.time() * 1000), "missing": False}
    st.session_state._clear_disc = True
    st.session_state._goto_tab = "Plan Room"


def _editor(proj, drawing_index, req):
    """The body of the punch dialog: a new item, or an existing one."""
    pid, sig = proj["id"], proj.get("pdf_sig", "")
    today = datetime.now().date()
    items = _items(pid)
    item = None if req.get("new") else next((i for i in items if str(i.get("n")) == str(req.get("id"))), None)
    if not req.get("new") and item is None:
        st.warning("That punch item no longer exists.")
        return
    new = item is None
    base = item or {}
    page = req.get("page") if new else base.get("page")
    sheet = str(drawing_index.get(str(page), "")) if page else ""

    # A pin dropped on the drawing is not always a punch item. Before the job
    # starts it is far more often a question about the sheet, or where the
    # dumpster goes. The same click serves all three.
    if new and page and req.get("x") is not None and not ui.CLASSIC:
        kinds = ["Punch item", "Question about the drawings"] + (["Site logistics"] if PIN_KINDS.get("logistics") else [])
        kind = st.radio("What is this pin", kinds, horizontal=True, key="pin_kind", label_visibility="collapsed")
        if kind == kinds[1]:
            st.caption(f"Pinned on {sheet}")
            PIN_KINDS["question"](proj, drawing_index, req)
            return
        if kind == "Site logistics":
            st.caption(f"Pinned on {sheet}")
            PIN_KINDS["logistics"](proj, drawing_index, req)
            return

    if new:
        st.caption(f"Pinned on {sheet}" if page else "Not pinned to a drawing. To pin one, use "
                   "Pin in the Plan Room toolbar and click the spot.")
    else:
        opened = str(base.get("created", ""))[:10]
        st.caption(f"#{base['n']} · opened {opened}" + (f" · {sheet}" if sheet else " · not pinned"))

    before, after = (None, None) if new else (_photo(base, "open"), _photo(base, "closed"))
    if before or after:
        cols = st.columns(2)
        if before:
            cols[0].image(before, caption="As found", **compat.stretch())
        if after:
            cols[1].image(after, caption="As corrected", **compat.stretch())

    desc = st.text_area("What needs fixing", value=base.get("description", ""), height=90,
                        placeholder="Outlet cover plate missing, north wall by pass-through")
    c1, c2 = st.columns(2)
    location = c1.text_input("Location", value=base.get("location", ""), placeholder=jobtype.example("punch_location"))
    trades = sorted({i.get("trade") for i in items if i.get("trade")})
    trade = c2.text_input("Responsible trade / sub", value=base.get("trade", ""),
                          placeholder="Electrical",
                          help=("Used so far: " + ", ".join(trades)) if trades else None)
    c3, c4, c5 = st.columns(3)
    priority = c3.selectbox("Priority", PRIORITIES,
                            index=PRIORITIES.index(base.get("priority", "Normal"))
                            if base.get("priority") in PRIORITIES else 0)
    try:
        due_default = date.fromisoformat(base["due"]) if base.get("due") else today + timedelta(days=7)
    except ValueError:
        due_default = today + timedelta(days=7)
    due = c4.date_input("Due", value=due_default, format="MM/DD/YYYY")
    status = c5.selectbox("Status", STATUSES,
                          index=STATUSES.index(base.get("status", "Open"))
                          if base.get("status") in STATUSES else 0, disabled=new)

    shot = st.file_uploader("Photo — as found" if new or not before else "Replace the as-found photo",
                            type=photos.ACCEPT, key=f"punch_up_open_{req.get('id', 'new')}")
    note, shot_closed = base.get("note", ""), None
    if not new:
        note = st.text_input("Closing note", value=note, placeholder="Cover plate installed 12/04")
        shot_closed = st.file_uploader("Photo — as corrected", type=photos.ACCEPT,
                                       key=f"punch_up_closed_{req.get('id')}")

    b1, b2, b3 = st.columns([1.3, 1.3, 1])
    if b1.button("Add to punch list" if new else "Save", type="primary", **compat.stretch()):
        if not desc.strip():
            st.warning("Describe what needs fixing.")
            return
        if new:
            item = {"project_id": pid, "n": _next_number(pid), "created": datetime.now().isoformat(),
                    "page": int(page) if page else None, "x": req.get("x"), "y": req.get("y"),
                    "sig": sig if page else "", "status": "Open", "closed": ""}
            items.append(item)
            projects.update_project(pid, punch_counter=item["n"])
        item.update({"description": desc.strip(), "location": location.strip(),
                     "trade": trade.strip(), "priority": priority, "due": due.isoformat(),
                     "note": note.strip()})
        if not new:
            if status == "Closed" and item.get("status") != "Closed":
                item["closed"] = datetime.now().isoformat()
            elif status != "Closed":
                item["closed"] = ""
            item["status"] = status
        problems = []
        for which, up in (("open", shot), ("closed", shot_closed)):
            if up is not None:
                try:
                    item[f"photo_{which}"] = _store_photo(pid, item["n"], which, up)
                except Exception as e:
                    problems.append(f"The {which} photo couldn't be read ({str(e)[:60]}).")
        note_ = projects.save_note(_write(pid, item))
        msgs = [("warning", m) for m in problems + ([note_] if note_ else [])]
        st.session_state.punch_msg = msgs or [
            ("success", f"Punch item #{item['n']} {'added' if new else 'saved'}"
                        + (f" — pinned on {sheet}." if page and new else "."))]
        st.rerun()
    if not new and base.get("page") and base.get("x") is not None:
        if b2.button("Show on drawing", **compat.stretch()):
            _show_on_drawing(base)
            st.rerun()
    if not new:
        with st.popover("Delete"):
            st.caption("Removes this item from the list for good.")
            if st.button(f"Delete #{base['n']}", key=f"punch_del_{base['n']}"):
                items.remove(base)
                firebase.doc_delete(COL_PUNCH, f"{pid}_{base['n']}")
                st.session_state.punch_msg = [("success", f"Punch item #{base['n']} deleted.")]
                st.rerun()


def maybe_dialog(proj, drawing_index):
    """Open the punch dialog if something asked for it this run. The request
    is consumed here, so closing the dialog with its X doesn't reopen it."""
    req = st.session_state.pop("_punch_req", None)
    if not req:
        return
    other = next((fn for prefix, fn in PIN_OPENERS.items() if str(req.get("id") or "").startswith(prefix)), None)
    if other and hasattr(st, "dialog"):                # a question's or a logistics item's pin, not a punch item's
        @st.dialog("On the drawing", width="large")
        def _other():
            other(proj, drawing_index, str(req.get("id")))
        _other()
        return
    if hasattr(st, "dialog"):
        title = ("New pin" if req.get("page") and not ui.CLASSIC else "New punch item") if req.get("new") \
            else f"Punch item #{req.get('id')}"

        @st.dialog(title, width="large")
        def _dlg():
            _editor(proj, drawing_index, req)
        _dlg()
    else:
        st.session_state._punch_inline = req


# --------------------------------------------------------------------- PDF

def build_pdf(items, proj, drawing_index, company="", include_photos=False, blobs=None):
    """The list a sub is handed: grouped by trade, a box to tick per item."""
    C = pdfkit._clean
    pdf = pdfkit._RFIDoc(company, 0, title="PUNCH LIST", tag=datetime.now().strftime("%b %d, %Y"))
    pdf.add_page()
    pdfkit._field_grid(pdf, [
        ("Project", f"{proj.get('name', '')}"
                    f"{'  |  #' + proj['number'] if proj.get('number') else ''}"),
        ("Location", proj.get("location", "")),
        ("Items", f"{len(items)} on this list"),
    ])
    groups = {}
    for i in items:
        groups.setdefault(i.get("trade") or "Unassigned", []).append(i)
    for trade in sorted(groups):
        rows = sorted(groups[trade], key=lambda i: (i.get("location", ""), i.get("n", 0)))
        pdf.ln(5)
        if pdf.get_y() > 245:
            pdf.add_page()
        pdf.set_fill_color(*pdfkit.NAVY)
        pdf.set_text_color(255, 255, 255)
        pdf.set_font("helvetica", "B", 10)
        pdf.set_x(14)
        pdf.cell(188, 7, C(f"  {trade.upper()}  -  {len(rows)} item{'s' if len(rows) != 1 else ''}"),
                 fill=True, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        for i in rows:
            if pdf.get_y() > 255:
                pdf.add_page()
            y = pdf.get_y() + 2
            pdf.set_draw_color(*pdfkit.STEEL)
            pdf.rect(15, y + 0.6, 4, 4)
            if i.get("status") == "Closed":
                pdf.line(15, y + 0.6, 19, y + 4.6)
                pdf.line(19, y + 0.6, 15, y + 4.6)
            pdf.set_xy(22, y)
            pdf.set_font("helvetica", "B", 9.5)
            pdf.set_text_color(*pdfkit.INK)
            pdf.cell(12, 5, f"#{i.get('n')}")
            pdf.set_font("helvetica", "", 9.5)
            pdf.multi_cell(168, 5, C((f"{i['location']}: " if i.get("location") else "")
                                     + str(i.get("description", ""))))
            sheet = str(drawing_index.get(str(i.get("page")), "")) if i.get("page") else ""
            meta = " | ".join(x for x in (
                i.get("status", "Open") if i.get("status") != "Open" else "",
                f"Sheet {sheet.split(' - ')[0]}" if sheet else "",
                f"Due {date.fromisoformat(i['due']).strftime('%b %d')}" if i.get("due") else "",
                f"{i['priority']} priority" if i.get("priority") in ("High", "Low") else "",
                i.get("note", "")) if x)
            if meta:
                pdf.set_x(34)
                pdf.set_font("helvetica", "", 7.5)
                pdf.set_text_color(*pdfkit.STEEL)
                pdf.multi_cell(168, 4, C(meta))
            data = (blobs or {}).get(i.get("n")) if include_photos else None
            if data:
                if pdf.get_y() > 220:
                    pdf.add_page()
                try:
                    pdf.image(io.BytesIO(data), x=34, y=pdf.get_y() + 1, w=50, h=36,
                              keep_aspect_ratio=True)
                    pdf.set_y(pdf.get_y() + 38)
                except Exception:
                    pass
            pdf.set_draw_color(*pdfkit.LINE)
            pdf.line(14, pdf.get_y() + 1.2, 202, pdf.get_y() + 1.2)
            pdf.set_y(pdf.get_y() + 1.5)
    return bytes(pdf.output())


@st.cache_data(show_spinner=False, max_entries=12)
def _pdf_cached(items_json, proj_json, index_json, company, include_photos, _blobs):
    return build_pdf(json.loads(items_json), json.loads(proj_json), json.loads(index_json),
                     company, include_photos, _blobs)


# ---------------------------------------------------------------------- UI

def render(proj, drawing_index):
    pid = proj["id"]
    ui.title("Punch List")
    for level, text in st.session_state.pop("punch_msg", []):
        getattr(st, level)(text)

    inline = st.session_state.pop("_punch_inline", None)      # older Streamlit: no dialogs
    if inline:
        with st.container(border=True, key="spcard_punch_inline"):
            _editor(proj, drawing_index, inline)

    items = _items(pid)
    today = datetime.now().date()
    n_open = sum(1 for i in items if i.get("status", "Open") == "Open")
    n_ready = sum(1 for i in items if i.get("status") == "Ready for review")
    n_closed = sum(1 for i in items if i.get("status") == "Closed")
    n_late = sum(1 for i in items if _overdue(i, today))

    c_head, c_add = st.columns([4, 1.2], vertical_alignment="center")
    with c_head:
        if items:
            line = f"**{n_open} open** · {n_ready} ready for review · {n_closed} closed"
            (st.warning if n_late else st.caption)(
                line + (f" · **{n_late} past due**" if n_late else ""))
        else:
            st.caption("Nothing on the list yet.")
    with c_add:
        if st.button("Add item", key="punch_add", type="primary", **compat.stretch(),
                     help="Adds an item without a pin. To pin one to a drawing, use Punch in "
                          "the Plan Room toolbar and click the spot."):
            st.session_state._punch_req = {"new": True}
            st.rerun()

    if not items:
        st.info("Two ways to add an item: **Pin** in the Plan Room toolbar, then click the "
                "spot on the drawing — or **Add item** here for something that isn't tied "
                "to a location on a sheet.")
        return

    f1, f2 = st.columns([2, 1.4])
    with f1:
        show = st.radio("Show", ["To do", "Open", "Ready for review", "Closed", "All"],
                        horizontal=True, key="punch_show", label_visibility="collapsed")
    trades = sorted({i.get("trade") or "Unassigned" for i in items})
    with f2:
        trade = st.selectbox("Trade", ["All trades"] + trades, key="punch_trade",
                             label_visibility="collapsed")

    def keep(i):
        s = i.get("status", "Open")
        if show == "To do" and s == "Closed":
            return False
        if show in STATUSES and s != show:
            return False
        return trade == "All trades" or (i.get("trade") or "Unassigned") == trade
    shown = sorted((i for i in items if keep(i)), key=lambda i: int(i.get("n") or 0))

    if not shown:
        st.caption("No items match that filter.")
        return

    rows = []
    for i in shown:
        try:
            age = (today - date.fromisoformat(str(i.get("created", ""))[:10])).days
        except ValueError:
            age = None
        rows.append({
            "#": i.get("n"),
            "Status": "PAST DUE" if _overdue(i, today) else i.get("status", "Open"),
            "Description": i.get("description", ""), "Location": i.get("location", ""),
            "Trade": i.get("trade", ""), "Priority": i.get("priority", ""),
            "Due": date.fromisoformat(i["due"]).strftime("%m/%d/%y") if i.get("due") else "",
            "Sheet": str(drawing_index.get(str(i.get("page")), "")).split(" - ")[0]
            if i.get("page") else "", "Days open": age,
            "Photo": "yes" if i.get("photo_open") else "",
        })
    df = pd.DataFrame(rows)
    st.dataframe(df, hide_index=True, **compat.stretch(),
                 column_config={"Description": st.column_config.TextColumn(width="large")})

    labels = {f"#{i.get('n')} — {str(i.get('description', ''))[:56]}": i for i in shown}
    c1, c2, c3, c4 = st.columns([2.4, 1, 1.2, 1], vertical_alignment="bottom")
    with c1:
        pick = st.selectbox("Item", list(labels), key="punch_pick", label_visibility="collapsed")
    with c2:
        if st.button("Open item", key="punch_open", **compat.stretch()):
            st.session_state._punch_req = {"id": str(labels[pick]["n"])}
            st.rerun()
    with c3:
        with_photos = st.session_state.get("punch_pdf_photos", False)
        blobs = {i["n"]: _photo(i, "open") for i in shown if i.get("photo_open")} \
            if with_photos else {}
        slim = {k: proj.get(k, "") for k in ("name", "number", "location")}
        try:
            st.download_button(
                "List by trade (PDF)",
                _pdf_cached(json.dumps(shown, sort_keys=True, default=str),
                            json.dumps(slim, sort_keys=True), json.dumps(drawing_index),
                            projects.company(proj),
                            with_photos, blobs),
                f"Punch_{proj.get('number') or proj.get('name', 'project')}_"
                f"{today.strftime('%Y%m%d')}.pdf", "application/pdf", key="punch_pdf",
                type="primary", **compat.stretch())
        except Exception as e:
            st.caption(f"PDF failed: {e}")
    with c4:
        st.download_button("CSV", df.to_csv(index=False).encode("utf-8"),
                           f"Punch_{proj.get('number') or proj.get('name', 'project')}.csv",
                           "text/csv", key="punch_csv", **compat.stretch())
    st.checkbox("Include the as-found photos in the PDF", key="punch_pdf_photos")
    st.caption("The PDF and CSV contain what's listed above — set the filter to one trade to "
               "make that sub's list.")
