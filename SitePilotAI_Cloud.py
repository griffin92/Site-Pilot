"""Site Pilot — construction field intelligence.

Layout intent: the drawing owns the main canvas; AI lives in the collapsible
sidebar. Project selection sits in a title block across the top, the way a
real sheet is identified.
"""
import hmac
import html
import importlib
import os
import sys
import threading
import time
import traceback
from datetime import datetime

import streamlit as st

st.set_page_config(page_title="Site Pilot", layout="wide",
                   page_icon="■", initial_sidebar_state="auto")   # auto: open on a laptop,
# closed on a phone, where an open sidebar covers the whole drawing


# ---------------------------------------------------------------- loading
#
# WHAT HAPPENS WHEN AN UPDATE LANDS ON A RUNNING APP. A deploy rewrites
# several files. For EACH file, Streamlit throws away every module of this
# app it has in memory and re-runs this script -- so one deploy is a burst of
# re-runs, and a re-run that is part-way through importing when the next file
# lands has a module pulled out from under it (KeyError deep inside Python's
# import machinery). That run dies before it has drawn the sidebar, which is
# the "half the screen vanished and everything is flickering" a user sees for
# the length of the burst. Three things make it calm instead:
#
#   1. One run imports at a time (a lock that outlives re-runs of this file).
#   2. An import that loses that race is simply tried again a moment later.
#   3. Every module is stamped with when it was imported. If a module's file
#      is newer than its stamp, the copy in memory is stale and all of them
#      are re-imported together -- the leftover case where the burst ends
#      with today's main file calling yesterday's module.
#
# A real mistake in a module (a typo, a missing name) still surfaces: it
# fails every attempt and is raised as itself, a few seconds late.

_MODULES = ["sp_config", "sp_compat", "sp_firebase", "sp_ai", "sp_projects", "sp_analysis",
            "sp_viewer", "sp_ai_panel", "sp_estimator", "sp_daily", "sp_photos", "sp_punch",
            "sp_rfi_panel", "sp_notes", "sp_blocking", "sp_brief", "sp_revision",
            "sp_progress", "sp_inspect", "sp_markup", "sp_submittals", "sp_closeout", "sp_directory",
            "sp_license", "sp_tutorial", "sp_schedule", "sp_schedule_import", "sp_schedcheck", "sp_schedplan", "sp_schedpace", "sp_scheddays", "sp_schedule_panel",
            "sp_find", "sp_carry", "sp_lookahead", "sp_changes", "sp_plan", "sp_sheetread", "sp_jobtype", "sp_selections", "sp_billing", "sp_users", "sp_ui",
            "sp_meetings", "sp_subpay", "sp_budget", "sp_update", "sp_favorites",
            "sp_playbook", "sp_conditions", "sp_binder", "sp_owner", "sp_site",
            "sp_tomorrow", "sp_photowalk", "sp_phone", "sp_keep", "sp_ocr", "sp_backup",
            "sp_review", "sp_logistics", "sp_precon", "sp_signs", "sp_posts", "sp_finishes", "sp_setup"]
_IMPORT_LOCK = sys.__dict__.setdefault("_sitepilot_import_lock", threading.RLock())


def _ours():
    return [n for n in list(sys.modules) if n.startswith("sp_")]


def _stale():
    for name in _ours():
        mod = sys.modules.get(name)
        try:
            if os.path.getmtime(mod.__file__) > getattr(mod, "_sp_loaded", 0):
                return True
        except (OSError, TypeError, AttributeError):
            continue
    return False


def _load_app():
    attempts, last = 6, None
    with _IMPORT_LOCK:
        for attempt in range(attempts):
            try:
                if _stale():
                    for name in _ours():
                        sys.modules.pop(name, None)
                before, started = set(_ours()), time.time()
                mods = {name: importlib.import_module(name) for name in _MODULES}
                for name in _ours():
                    if name not in before:
                        sys.modules[name]._sp_loaded = started   # when its import BEGAN
                return mods
            except Exception as e:
                # Most likely a module was removed mid-import by an update
                # landing. It shows up in several disguises -- KeyError from
                # the import machinery, ImportError, and "module is None"
                # from Streamlit when a component or cache is declared in a
                # module that has just vanished -- so every kind is retried.
                # Clear out the half-loaded set and go again.
                last = e
                for name in _ours():
                    sys.modules.pop(name, None)
                if attempt < attempts - 1:
                    time.sleep(0.25 * (attempt + 1))
    raise last


_m = _load_app()
THEME_CSS = _m["sp_config"].THEME_CSS
TIMEZONE = _m["sp_config"].TIMEZONE
compat, firebase, ai, projects = _m["sp_compat"], _m["sp_firebase"], _m["sp_ai"], _m["sp_projects"]
analysis, viewer, ai_panel = _m["sp_analysis"], _m["sp_viewer"], _m["sp_ai_panel"]
estimator, daily, photos = _m["sp_estimator"], _m["sp_daily"], _m["sp_photos"]
punch, rfi_panel, notes = _m["sp_punch"], _m["sp_rfi_panel"], _m["sp_notes"]
blocking, brief, revision = _m["sp_blocking"], _m["sp_brief"], _m["sp_revision"]
progress, inspect_ = _m["sp_progress"], _m["sp_inspect"]
markup, submittals, closeout = _m["sp_markup"], _m["sp_submittals"], _m["sp_closeout"]
directory = _m["sp_directory"]
license_, tutorial = _m["sp_license"], _m["sp_tutorial"]
schedule_panel = _m["sp_schedule_panel"]
carry = _m["sp_carry"]
changes = _m["sp_changes"]
plans, sheetread = _m["sp_plan"], _m["sp_sheetread"]
jobtype, selections = _m["sp_jobtype"], _m["sp_selections"]
users = _m["sp_users"]
ui, lookahead, billing = _m["sp_ui"], _m["sp_lookahead"], _m["sp_billing"]
meetings, subpay, budget, update = _m["sp_meetings"], _m["sp_subpay"], _m["sp_budget"], _m["sp_update"]
favorites, playbook, conditions = _m["sp_favorites"], _m["sp_playbook"], _m["sp_conditions"]
binder, owner = _m["sp_binder"], _m["sp_owner"]
site, tomorrow = _m["sp_site"], _m["sp_tomorrow"]
photowalk, phone = _m["sp_photowalk"], _m["sp_phone"]
keep = _m["sp_keep"]
ocr = _m["sp_ocr"]
backup = _m["sp_backup"]
review, logistics, precon = _m["sp_review"], _m["sp_logistics"], _m["sp_precon"]
# A pin on the drawing can be a punch item, a question or a logistics item.
punch.PIN_KINDS.update(question=review.question_form, logistics=logistics.pin_form)
punch.PIN_OPENERS.update(Q=review.question_dialog, L=logistics.pin_dialog)

st.markdown(THEME_CSS + ui.theme_css(), unsafe_allow_html=True)

# A SCANNED ROOM SIGN. This is the one way in that asks for no password, so it
# is taken here, before anything else in the program has run, and the script
# stops when its one page is drawn. Nothing below this line is reachable from
# a sign's code. See sp_signs for what that page may show.
signs = _m["sp_signs"]
if signs.arriving():
    try:
        signs.public_page()
    except Exception:
        st.error("This page could not be opened. Ask the superintendent.")
    st.stop()


# ------------------------------------------------------------------ helpers

def _flash(level, text):
    """Queue a message for the NEXT run. Anything written to the page just
    before st.rerun() is erased before it can be read."""
    st.session_state.setdefault("_flash", []).append((level, text))


def _show_flashes():
    for level, text in st.session_state.pop("_flash", []):
        getattr(st, level, st.info)(text)
    clashes = firebase.conflicts()
    if clashes:
        # Stays until they load the latest: until then this window is still
        # working from the copy that was refused.
        with st.container(border=True, key="spcard_conflict"):
            c1, c2 = st.columns([5, 1.3], vertical_alignment="center")
            c1.warning(clashes[-1] + (f" ({len(clashes)} saves were held back.)" if len(clashes) > 1 else ""))
            if c2.button("Load the latest", key="conflict_reload", type="primary", **compat.stretch()):
                _reload_saved()
                st.rerun()


def _section(name, draw, *args, **kwargs):
    """Draw one section of the screen. If it fails, the failure stays in it.

    Every section's code runs on every click, whichever tab is showing, and
    Streamlit stops the whole page at the first error -- so a fault in the
    daily report used to blank the punch list, photos, RFIs and estimator
    below it as well. Now the section that failed says so, with the detail
    needed to report it, and everything else is drawn as normal.

    Streamlit's own "stop" and "rerun" signals are not ordinary errors and
    pass straight through.
    """
    try:
        return draw(*args, **kwargs)
    except Exception as e:
        traceback.print_exc()                       # keep it in the server log too
        st.error(f"**{name} hit a problem and could not finish loading.** The rest of "
                 f"the app is unaffected. Reloading the page usually clears it; if it "
                 f"comes back, the details below say what went wrong.")
        with st.expander("Details"):
            st.code("".join(traceback.format_exception(type(e), e, e.__traceback__))[-3000:],
                    language=None)
        return None


def _title_block(proj, sheet_count, live, protected):
    e = lambda v: html.escape(str(v))
    pill = ('<span class="pill pill-live">Cloud</span>' if live
            else '<span class="pill pill-local">Session</span>')
    lic = license_.pill()
    if lic:
        who = license_.info()["licensee"]
        pill += (f'<span class="pill pill-{lic[1]}" title="Licensed to {e(who)}">{e(lic[0])}</span>')
    if not protected:
        pill += '<span class="pill pill-warn" title="Add APP_PASSWORD to your Streamlit ' \
                'secrets — anyone with the URL can open this app.">No password</span>'
    st.markdown(f"""
        <div class="title-block">
            <div class="tb-field tb-brand"><div class="tb-value">SP</div></div>
            <div class="tb-field"><div class="tb-label">Project</div>
                <div class="tb-value">{e(proj.get('name') or '—')}</div></div>
            <div class="tb-field"><div class="tb-label">Number</div>
                <div class="tb-value">{e(proj.get('number') or '—')}</div></div>
            <div class="tb-field"><div class="tb-label">Sheets</div>
                <div class="tb-value">{e(sheet_count or '—')}</div></div>
            <div class="tb-field tb-date"><div class="tb-label">Date</div>
                <div class="tb-value">{datetime.now().strftime('%m.%d.%Y')}</div></div>
            <div class="tb-field"><div class="tb-label">Status</div>
                <div class="tb-value">{pill}</div></div>
        </div>
    """, unsafe_allow_html=True)


def _title_line(proj, sheet_count, live, protected):
    """The header in one line: the job, its number, how many sheets. A pill
    shows only when something needs saying."""
    e = lambda v: html.escape(str(v))
    bits = [f'<span class="tl-name">{e(proj.get("name") or "—")}</span>']
    if proj.get("number"):
        bits.append(f'<span class="tl-meta">No. {e(proj["number"])}</span>')
    if sheet_count:
        bits.append(f'<span class="tl-meta">{e(sheet_count)} sheets</span>')
    if not live:
        bits.append('<span class="pill pill-local" title="Not connected to the cloud: work is kept '
                    'for this session only.">Session only</span>')
    lic = license_.pill()
    if lic:
        bits.append(f'<span class="pill pill-{lic[1]}" title="Licensed to '
                    f'{e(license_.info()["licensee"])}">{e(lic[0])}</span>')
    if not protected:
        bits.append('<span class="pill pill-warn" title="Add APP_PASSWORD to your Streamlit '
                    'secrets — anyone with the URL can open this app.">No password</span>')
    st.markdown(f'<div class="title-line">{"".join(bits)}</div>', unsafe_allow_html=True)


def _project_gate():
    """Landing: pick an existing project or create one."""
    st.markdown("""
        <div style="text-align:center;padding:44px 20px 26px;">
            <div class="hero-eyebrow">Field Intelligence System</div>
            <h1 class="hero-title">Site Pilot</h1>
            <div class="hero-sub">Select a project to pick up where you left off,
            or start a new one.</div>
        </div>
    """, unsafe_allow_html=True)

    if not firebase.is_live():
        st.info(f"**{firebase.status_note()}** — the app works fully, but projects "
                f"won't persist after you close it.")

    existing = users.visible(projects.list_projects())
    if firebase.is_live() and not existing and firebase.last_error():
        st.error(f"**Couldn't load your projects from the cloud.** They are not gone — "
                 f"the lookup failed: {firebase.last_error()}")

    if users.current():
        c_who, c_out = st.columns([6, 1], vertical_alignment="center")
        c_who.caption(f"Signed in as **{users.current().get('name', '')}** ({users.email()})"
                      + ("" if users.is_owner() else ". You see the projects shared with you and the ones you make."))
        if c_out.button("Sign out", key="sign_out_gate", **compat.stretch()):
            users.sign_out()
            st.rerun()
    c_left, c_right = st.columns([1, 1], gap="large")

    with c_left:
        with st.container(border=True, key="spcard_open"):
            st.markdown('<div class="module-tag">Open Project</div>', unsafe_allow_html=True)
            if existing:
                labels = [f"{p.get('name', 'Untitled')}"
                          f"{'  ·  #' + p['number'] if p.get('number') else ''}"
                          f"  ·  {p.get('sheet_count', 0)} sheets"
                          for p in existing]
                # Two projects can share a name; the dropdown must still tell
                # them apart or it opens the wrong one.
                seen = {}
                for i, l in enumerate(labels):
                    if l in seen:
                        labels[i] = f"{l}  ({i + 1})"
                    seen[labels[i]] = i
                pick = st.selectbox("Project", labels, label_visibility="collapsed")
                chosen = existing[seen[pick]]
                st.caption(f"Last updated {chosen.get('updated', '')[:10]}"
                           + (f"  ·  {chosen['location']}" if chosen.get("location") else ""))
                if st.button("Open project", key="open_proj", type="primary"):
                    projects.close_project()
                    st.session_state.active_project = chosen
                    st.rerun()
            else:
                st.caption("No saved projects yet.")

    with c_right:
        with st.container(border=True, key="spcard_new"):
            st.markdown('<div class="module-tag">New Project</div>', unsafe_allow_html=True)
            with st.form("new_proj", border=False):
                # Starts on the kind of the job made last: most people build one kind of work.
                newest = max(existing, key=lambda r: r.get("created", ""), default=None)
                kind = st.radio("Kind of job", jobtype.KINDS, horizontal=True,
                                index=jobtype.KINDS.index(jobtype.of(newest)),
                                format_func=jobtype.LABELS.get,
                                help="Sets the starting lists (inspections, long-lead items, closeout), adds the "
                                     "Selections tab on a residential job, and tells the AI what it is reading. "
                                     "It can be changed later in Settings.")
                name = st.text_input("Project name", placeholder="Riverside Commons Tenant Fit-Out", key="new_proj_name")
                cc1, cc2 = st.columns(2)
                with cc1:
                    number = st.text_input("Project number", placeholder="2026-014")
                with cc2:
                    client = st.text_input("Client", placeholder="Riverside Holdings")
                location = st.text_input("Location", placeholder="1200 Market St, Wilmington DE")
                if st.form_submit_button("Create", type="primary"):
                    if name.strip():
                        record = projects.create_project(name, number, client, location, job_type=kind)
                        projects.close_project()
                        st.session_state.active_project = record
                        st.rerun()
                    else:
                        st.warning("Give the project a name.")


def _accept_drawings(proj, data, filename, save, quiet=False):
    """Take a PDF into the session. Returns False (with an error shown) if it
    isn't a usable drawing set. quiet: the user asked for a different set, so
    don't warn them that it is one."""
    pid = proj["id"]
    try:
        pages = ai.page_count(data)
    except ValueError as e:
        st.error(str(e))
        return False

    sig = projects.pdf_signature(data, pages)
    index = proj.get("drawing_index") or {}
    old_sig = proj.get("pdf_sig") or ""
    # The sheet index belongs to ONE drawing set. Recognise a different one --
    # a re-issue, or simply the wrong file -- instead of pinning last month's
    # sheet names onto it page for page.
    different = bool(index) and ((old_sig and old_sig != sig) or
                                 (not old_sig and len(index) != pages))
    if different:
        carry.snapshot(proj)                      # what was on the set that is leaving
        projects.save_drawing_index(pid, {})
    if different and not quiet:
        _flash("warning",
               f"**This is a different drawing set from the one this project was indexed "
               f"on** ({pages} sheets). The sheet index has been reset so names can't be "
               f"attached to the wrong sheets — "
               + ("the new sheets are named from their own text, and the Sheet Indexer covers any "
                  "that can't be read that way. " if sheetread.ENABLED else "run the Sheet Indexer again. ")
               + "Work done on the previous set is kept, and is offered back once these sheets "
                 "have their names.")

    if save:
        status = projects.save_pdf(pid, data, filename, sig)
        if status == "failed":
            _flash("warning",
                   f"**The drawing set didn't upload to cloud storage**, so you'll need to "
                   f"upload it again next session. {firebase.last_error() or ''}")
    elif old_sig != sig:
        projects.update_project(pid, pdf_sig=sig)

    st.session_state.file_bytes = data
    return True


def _fresh_session(proj):
    """Forget everything this session holds about the project's drawings --
    the open sheet, cached results, lists read for the old set -- and keep the
    project open. The same sweep a project switch does, for the same reason:
    a list of "things to clear" goes stale every time a feature adds one."""
    record = dict(proj)
    projects.close_project()
    st.session_state.active_project = record
    return record


def _swap_drawings(proj, data, filename):
    """Replace the project's drawing set with another PDF."""
    try:
        pages = ai.page_count(data)
    except ValueError as e:
        st.error(str(e))
        return
    if proj.get("pdf_sig") and projects.pdf_signature(data, pages) == proj["pdf_sig"]:
        st.info("That's the set this project already has.")
        return
    old_path, old_name = proj.get("pdf_path"), proj.get("pdf_name")
    kept = carry.snapshot(proj, st.session_state.get("file_bytes"))   # while the old PDF is still in hand
    proj = _fresh_session(proj)
    if not _accept_drawings(proj, data, filename, save=True, quiet=True):
        return
    # The old file is only removed once the new one is safely stored.
    new_path = proj.get("pdf_path")
    if old_path and new_path and new_path != old_path:
        firebase.delete_blob(old_path)
    _flash("success", f"**Switched to {filename}** ({pages} sheets)"
                      + (f", replacing {old_name}. " if old_name else ". ")
                      + "Run the Sheet Indexer below to name its sheets."
                      + (" Once they are named, the work on the old set is offered back sheet for sheet."
                         if kept else ""))
    st.rerun()


def _remove_drawings(proj):
    """Take the drawing set off the project. Everything else stays."""
    pid, old_path, old_name = proj["id"], proj.get("pdf_path"), proj.get("pdf_name")
    carry.snapshot(proj, st.session_state.get("file_bytes"))
    status = projects.update_project(pid, pdf_name="", pdf_path="", pdf_sig="",
                                     drawing_index={}, sheet_count=0)
    if old_path and status == "cloud":
        firebase.delete_blob(old_path)
    _fresh_session(proj)
    note = projects.save_note(status)
    _flash("warning" if note else "success",
           note or f"**{old_name or 'The drawing set'} was removed from this project.** "
                   f"Load the new set below.")
    st.rerun()


def _files_in_order(ups, key):
    """The uploaded PDFs in the order they are to be joined. With more than one,
    the order is asked for: the first file's sheets come first in the set."""
    ups = list(ups or [])
    if len(ups) < 2:
        return ups
    names = [f.name for f in ups]
    order = st.multiselect("Order to join them in (first file first)", names, default=names, key=key)
    left = [n for n in names if n not in order]
    by = {f.name: f for f in ups}
    return [by[n] for n in order + left]


def _one_set(picked):
    """(bytes, name) for what was uploaded, joined if it is several files."""
    try:
        data = ai.join_pdfs([(f.name, f.getvalue()) for f in picked])
    except ValueError as e:
        st.error(str(e))
        return None
    return data, ai.joined_name([f.name for f in picked])


def _drawings_settings(proj, loaded):
    """In Settings: swap the drawing set for another, or take it off."""
    if ui.CLASSIC:
        st.divider()
        st.markdown("**Drawings**")
    name = proj.get("pdf_name")
    if not name and not loaded:
        st.caption("No drawing set on this project yet. Load one from the main page.")
        return
    st.caption(f"On this project: {name or 'a set loaded this session'}"
               + (f" · {proj.get('sheet_count')} sheets" if proj.get("sheet_count") else ""))
    ups = st.file_uploader("Switch to a different set (.pdf, one file or several)", type=["pdf"],
                           key="dwg_swap", accept_multiple_files=True)
    picked = _files_in_order(ups, "dwg_swap_order")
    if picked and st.button(f"Switch to {ai.joined_name([f.name for f in picked])}", key="dwg_swap_go",
                            type="primary", **compat.stretch()):
        with st.spinner("Opening the new set..."):
            got = _one_set(picked)
            if got:
                _swap_drawings(proj, *got)
    sure = st.checkbox("Remove the drawings without loading new ones", key="dwg_rm_sure")
    if sure and st.button("Remove drawings", key="dwg_rm_go", **compat.stretch()):
        _remove_drawings(proj)
    full = plans.has_tab("Submittals")
    st.caption("Notes, daily reports, RFIs, the punch list, inspections"
               + (", submittals, closeout" if full else "")
               + " and photos stay as they are. Measurements, markups, tracked progress"
               + (", pins and blocking marks" if full else " and pins")
               + " belong to the set they were made on. When a new set is loaded and "
                 "its sheets are named, they are offered back, sheet number for sheet number.")
    carry.settings(proj, proj.get("drawing_index") or {})
    _rename_sheet(proj)


def _rename_sheet(proj):
    """In Settings: put right a sheet name that was read wrong."""
    index = proj.get("drawing_index") or {}
    if not index:
        return
    with st.expander("Rename a sheet"):
        pages = sorted(int(k) for k in index)
        page = st.selectbox("Sheet", pages, key="rn_page",
                            format_func=lambda n: f"{n}. {index.get(str(n), '')}"[:60])
        new = st.text_input("Name", value=str(index.get(str(page), "")), key=f"rn_name_{page}",
                            help="Number first, the way it reads on the sheet: A-101 - Floor Plan. "
                                 "The click-throughs on the drawings go by that number.")
        if st.button("Save name", key="rn_go"):
            new = new.strip()[:70]
            if new and new != index.get(str(page)):
                status = projects.save_drawing_index(proj["id"], {**index, str(page): new})
                note = projects.save_note(status)
                _flash("warning" if note else "success", note or f"Sheet {page} is now named {new}.")
                st.rerun()


_PLAN_CHOICES = {"company": "Everything", "super": "Superintendent"}


def _plan_settings():
    """In Settings: which plan this copy runs as."""
    if ui.CLASSIC:
        st.divider()
        st.markdown("**Plan**")
    wrong = plans.problem()
    if wrong:
        st.warning(wrong)
    if plans.fixed():
        st.caption(f"This copy is on the {plans.name()} plan.")
        return
    keys = list(_PLAN_CHOICES)
    now = plans.current() if plans.current() in keys else "company"
    pick = st.radio("Run this copy as", keys, index=keys.index(now), key="plan_pick", horizontal=True,
                    format_func=_PLAN_CHOICES.get,
                    help="Superintendent is the plan for one person in the field: no AI tools, and "
                         "without the Submittals, Blocking, Changes, Closeout and Estimator tabs. "
                         "Switching deletes nothing. Work on a tab that is put away is there "
                         "when the tab comes back.")
    if pick != now:
        kept = plans.choose(pick)
        _flash("success" if kept else "info",
               f"Now running as {_PLAN_CHOICES[pick]}."
               + ("" if kept else " That holds for this visit only: it could not be saved."))
        st.rerun()


_AUTOLOAD = os.environ.get("SP_AUTOLOAD", "1") != "0"     # the older test scripts press the button


def _drawing_setup(proj):
    """Shown when a project has no drawings loaded this session."""
    pid = proj["id"]
    with st.container(border=True, key="spcard_load"):
        st.markdown('<div class="module-tag">Load Drawings</div>', unsafe_allow_html=True)

        stored = proj.get("pdf_name")
        if stored and proj.get("pdf_path") and firebase.has_storage():
            st.caption(f"On file: {stored}")
            # Opening a project opens its drawings. Tried once per project per
            # visit, so a file that can't be fetched leaves the button and the
            # upload box here instead of trying again on every click.
            tried = st.session_state.setdefault("_autoload_tried", set())
            auto = _AUTOLOAD and pid not in tried
            tried.add(pid)
            if auto or st.button("Load saved drawings", key="load_stored", type="primary"):
                with st.spinner("Retrieving drawing set..."):
                    data = projects.load_pdf(pid)
                if data and _accept_drawings(proj, data, stored, save=False):
                    st.rerun()
                elif not data:
                    st.error(f"Couldn't retrieve the stored file "
                             f"({firebase.last_error() or 'no detail available'}). "
                             f"Re-upload it below.")
        elif stored:
            st.caption(f"Last used: {stored} — upload it again (it isn't in cloud storage).")

        ups = st.file_uploader("Drawing set (.pdf)", type=["pdf"], key="dwg_up", accept_multiple_files=True)
        st.caption("Architectural and structural in separate files? Choose them together. They are "
                   "joined into one set, so a marker on one links to a sheet in the other.")
        picked = _files_in_order(ups, "dwg_up_order")
        # One file opens straight away. Several wait for the word, so the order can be set first.
        if len(picked) == 1 or (picked and st.button(f"Join {len(picked)} files and open", key="dwg_up_go",
                                                     type="primary")):
            with st.spinner("Opening drawing set..."):
                got = _one_set(picked)
                if got and _accept_drawings(proj, got[0], got[1], save=True):
                    st.rerun()


def _read_textless_sheets(proj, file_bytes, total):
    """Sheets with no text of their own (lettering drawn as shapes, or a scan)
    are read as pictures, once per set, so their markers link like the rest.
    Done a batch at a time with the result saved after each, so a large set
    that is interrupted picks up where it stopped."""
    if not ocr.ENABLED:
        return
    pid = proj["id"]
    key = ai.doc_key(file_bytes)
    sig = proj.get("pdf_sig") or key
    rec = proj.get("ocr") or {}
    if rec.get("sig") == sig:
        ocr.load(proj, file_bytes)
        if rec.get("done") and rec.get("v") == ocr.VERSION and (not rec.get("pages") or ai.read_pages(key)):
            return
    if st.session_state.get("_ocr_settled") == sig or not ocr.available():
        return
    try:
        todo = [p for p in ocr.textless(file_bytes, total) if p not in ai.read_pages(key)]
    except Exception:
        todo = []
    have = len(ai.read_pages(key))
    if not todo:
        st.session_state["_ocr_settled"] = sig
        if rec.get("sig") != sig or not rec.get("done") or rec.get("v") != ocr.VERSION:
            projects.update_project(pid, ocr={"sig": sig, "done": True, "pages": have, "v": ocr.VERSION,
                                              "path": rec.get("path") if rec.get("sig") == sig else None})
        return
    batch, whole = todo[:ocr.BATCH], have + len(todo)
    # If the copy ran out of memory part-way, it restarts and comes straight
    # back here. Twice at the same sheet is enough: stop, and say so, or the
    # project could never be opened again.
    tries = int(rec.get("tries") or 0) if (rec.get("sig") == sig and rec.get("tries_at") == have) else 0
    stuck = tries >= 2 and st.session_state.get("_ocr_go") != sig
    if stuck:
        with st.container(border=True):
            st.markdown(f"**Reading the sheets that have no text in them stopped twice** after {have} of {whole}. "
                        f"The usual cause is the hosted copy running out of memory on a very dense sheet. The "
                        f"{have} already read are kept and work now; the rest have no links or searchable notes.")
            c_go, c_no = st.columns(2)
            if c_go.button("Try again", key="ocr_retry", **compat.stretch()):
                st.session_state["_ocr_go"] = sig
                st.rerun()
            if c_no.button("Leave the rest", key="ocr_leave", **compat.stretch()):
                st.session_state["_ocr_settled"] = sig
                st.rerun()
        return
    # A long read is asked for, not sprung: the page is no use while it runs.
    if whole > ocr.ASK_ABOVE and st.session_state.get("_ocr_go") != sig:
        with st.container(border=True):
            st.markdown(f"**{len(todo)} sheets in this set have no text in them** (lettering drawn as shapes, or a scan). "
                        f"Until they are read, their section and detail markers are not links and their notes cannot "
                        f"be searched or used for a schedule. Reading them takes about "
                        f"**{max(1, round(len(todo) * 18 / 60))} minutes**, once, and the page is busy while it runs.")
            c_go, c_no = st.columns(2)
            if c_go.button("Read them now", type="primary", key="ocr_go", **compat.stretch()):
                st.session_state["_ocr_go"] = sig
                st.rerun()
            if c_no.button("Not now", key="ocr_no", **compat.stretch()):
                st.session_state["_ocr_settled"] = sig
                st.rerun()
        return
    projects.update_project(pid, ocr={"sig": sig, "done": False, "tries": tries + 1, "tries_at": have, "v": ocr.VERSION})
    bar = st.progress(0, text="Reading the lettering on sheets that have no text in them...")

    def cb(done, tot):
        bar.progress(min(100, int((have + done - 1) / max(1, whole) * 100)),
                     text=f"Reading the lettering on sheets that have no text in them: "
                          f"{have + done} of {whole}. This is done once for this set.")

    try:
        _, words, path = ocr.run(proj, file_bytes, batch, cb)
    except Exception:
        st.session_state["_ocr_settled"] = sig       # never in the way of opening the set
        bar.empty()
        return
    bar.empty()
    finished = len(todo) <= len(batch)
    fields = {"ocr": {"sig": sig, "done": finished, "pages": have + len(batch), "words": words, "path": path,
                      "v": ocr.VERSION}}
    if finished:
        fields["index_read"] = {"sig": ""}            # sheet numbers can now be read off these sheets too
        viewer._sheet_links.clear()
        viewer._view_titles.clear()
        # Said once the sheet names have settled too (see below): a flash here is
        # wiped by the very next step before anyone can read it.
        st.session_state["_ocr_report"] = (f"Read the lettering on {whole} sheet{'s' if whole != 1 else ''} that had no text "
                          f"in {'them' if whole != 1 else 'it'}. Their section and detail markers now link "
                          f"like the rest. Reading from a picture is not exact: a marker it could not make "
                          f"out is simply not a link.")
    projects.update_project(pid, **fields)
    st.rerun()


def _read_names_from_text(proj, file_bytes, total, index):
    """The first thing done to a set with unnamed sheets: read the sheet numbers
    out of the drawing's own text. No AI, a few seconds, once per set. Returns
    True when it named anything (the caller reruns so every tab sees it)."""
    pid = proj["id"]
    sig = proj.get("pdf_sig") or ai.doc_key(file_bytes)
    was = proj.get("index_read") or {}
    # Read again, once, when the reading itself has got better since.
    if not sheetread.ENABLED or (was.get("sig") == sig and was.get("v", 1) >= sheetread.VERSION):
        return False
    unnamed = analysis.unnamed_pages(index)
    fresh = len(unnamed) >= total
    bar = st.progress(0, text="Reading the sheet numbers from the drawings...")

    def cb(done, tot):
        bar.progress(min(100, int(done / max(1, tot) * 100)),
                     text=f"Reading the sheet numbers from the drawings: sheet {done} of {tot}")

    try:
        names, facts = sheetread.read(file_bytes, total, cb, only_pages=unnamed)
    except Exception:
        names, facts = {}, {"blank": []}          # never in the way of opening the set
    bar.empty()
    for p, name in names.items():
        index[str(p)] = name
    if names:
        st.session_state.index_save_status = projects.save_drawing_index(pid, index)
    projects.update_project(pid, index_read={"sig": sig, "named": len(names), "of": len(unnamed),
                                             "v": sheetread.VERSION,
                                             "blank": len(facts.get("blank") or [])})
    if not names:
        return False
    left = len(unnamed) - len(names)
    slow = facts.get("stopped_at") or 0
    _flash("success" if not left else "info",
           f"Read {len(names)} of {len(unnamed)} sheet numbers straight from the drawings."
           + (f" {left} could not be read that way and are listed at the top of the page." if left else "")
           + (f" This file is slow to read, so the reading stopped at sheet {slow} of {total}." if slow else ""))
    if fresh:
        st.session_state._goto_tab = "Plan Room"   # a set just named is one you are about to look at
    return True


def _ensure_index(proj, file_bytes, total):
    """Index once per project, then never again — this is the whole point of
    project persistence.

    The sheet numbers are read from the drawing's own text first. What is left
    after that (a scanned sheet, a title block with no number in its text) can
    be read by the AI from a picture of the title block, or typed in."""
    pid = proj["id"]
    index = dict(proj.get("drawing_index") or {})

    # Keep exactly pages 1..total: no leftovers from a longer set, no gaps.
    fixed = {str(i): index.get(str(i)) or f"Page {i}" for i in range(1, total + 1)}
    if fixed != index:
        index = fixed
        projects.save_drawing_index(pid, index)

    unnamed = analysis.unnamed_pages(index)
    named = total - len(unnamed)
    if named >= total:
        return index

    if _read_names_from_text(proj, file_bytes, total, index):
        st.rerun()

    tried_text = bool((proj.get("index_read") or {}).get("sig")) and sheetread.ENABLED
    no_text = tried_text and (proj.get("index_read") or {}).get("blank", 0) >= len(unnamed)
    ai_tools, ai_key = plans.has_ai(), ai.has_key()

    with st.container(border=True, key="spcard_index"):
        st.markdown('<div class="module-tag">Sheet Indexer</div>', unsafe_allow_html=True)

        why = ("These sheets have no text in them, which is what a scanned set looks like."
               if no_text else
               "Those sheets have no sheet number in their text: usually a scanned or rotated "
               "sheet, or a title block drawn as lines instead of lettering.")
        if tried_text and named:
            lead = (f"{named} of {total} sheets were named from the drawing's own text. "
                    f"{len(unnamed)} were not. {why}")
        elif tried_text:
            lead = f"The sheet numbers could not be read from this file. {why}"
        else:
            lead = ""

        if not ai_key:
            # No AI on this copy at all: say what is left and how to finish by hand.
            st.caption((lead or f"{len(unnamed)} of {total} sheets have no name yet.")
                       + " Type their names below. Sheets without one keep their page number and "
                         "stay fully usable; only the click-throughs to them are missing.")
            label, target = "", None
        elif tried_text:
            how = ("The AI can read them from a picture of each title block, or name them by hand below."
                   if ai_tools else
                   "They can be read from a picture of each title block, or named by hand below.")
            st.caption(f"{lead} {how}")
            label = (f"Read {len(unnamed)} sheets with the AI" if ai_tools
                     else f"Read the {len(unnamed)} remaining sheets")
            target = unnamed if named else None
        elif named == 0:
            st.caption("Reads each title block to name your sheets. Runs once per project — "
                       "after this, sheets are named everywhere and AI questions can be "
                       "routed to the right sheet automatically.")
            label, target = f"Index {total} sheets", None
        else:
            st.caption(f"{named} of {total} sheets are named. {len(unnamed)} couldn't be read "
                       f"on the last run — usually a rotated, scanned, or missing title block. "
                       f"Re-running only retries those.")
            label, target = f"Retry {len(unnamed)} unread sheets", unnamed

        def _run(only):
            bar = st.progress(0)
            note = st.empty()

            def cb(done, tot):
                bar.progress(min(100, int(done / max(1, tot) * 100)))
                note.caption(f"Read {done} of {tot} sheets")

            def _checkpoint(partial):
                projects.save_drawing_index(pid, partial)

            with plans.background_ai():         # naming sheets is plumbing on every plan
                new_index, failures, diagnosis = analysis.build_index(
                    file_bytes, total, cb, only_pages=only, existing=index,
                    save_cb=_checkpoint)
            st.session_state.index_save_status = projects.save_drawing_index(pid, new_index)
            st.session_state.index_failures = failures
            st.session_state.index_diagnosis = diagnosis
            # A set that has just been indexed is one you are about to look at.
            # (An existing project opens on Today instead.)
            st.session_state._goto_tab = "Plan Room"
            st.rerun()

        if label:
            c_run, c_all, _ = st.columns([2, 1, 3])
            with c_run:
                if st.button(label, key="run_index", type="primary"):
                    _run(target)
            with c_all:
                if target is not None and ai_tools and st.button("Re-index all", key="run_index_all"):
                    _run(None)

        if st.session_state.get("index_save_status") == "lost":
            st.error("**Indexing finished but could not be saved to the cloud.** The names "
                     "are live for this session only and will be gone when you close the "
                     "tab. Check Firestore is reachable, then re-run so the work persists.")

        fails = st.session_state.get("index_failures")
        diag = st.session_state.get("index_diagnosis")
        if fails:
            # Lead with the CAUSE. "Couldn't be read" alone is undiagnosable --
            # a rate limit and an unreadable title block need opposite responses.
            if diag:
                if diag["kind"] in ("auth", "quota", "model"):
                    st.error(f"**Indexing stopped — {diag['kind'].replace('_', ' ')}.**  \n"
                             f"{diag['message']}")
                elif diag["kind"] == "rate_limit":
                    st.warning(f"**Rate limited.** {diag['message']}")
                else:
                    st.warning(f"**{len(fails)} sheet(s) unread.** {diag['message']}")
                if diag.get("stopped_early"):
                    st.caption("Indexing stopped early to avoid burning quota on calls that "
                               "would fail the same way. Sheets already named are saved — "
                               "fix the cause above, then press the retry button.")
                # Gemini's own words, shown INLINE: the one piece of ground
                # truth that explains a stopped run should never need a click.
                if diag.get("raw"):
                    st.markdown("**Exact error from Gemini:**")
                    st.code(diag["raw"], language=None)
                    for h in analysis.quota_hints(diag["raw"]):
                        st.markdown(f"- {h}")
                elif diag["kind"] in ("auth", "quota", "model"):
                    st.caption("No raw error text was captured for this run — re-run once "
                               "so the next failure records it.")
            else:
                st.warning(f"{len(fails)} sheet(s) couldn't be read.")
            st.caption(f"Unread: {', '.join(str(p) for p in fails[:25])}"
                       f"{' …' if len(fails) > 25 else ''}. They keep their page numbers "
                       f"and stay fully usable — or name them by hand below.")

        # Manual override -- some title blocks simply aren't machine-readable
        with st.expander(f"Name sheets manually ({len(unnamed)} unnamed)", expanded=not ai_key):
            st.caption("Faster than re-running the AI if only a few are missing." if ai_tools and ai_key
                       else "Type the number first, the way it reads on the sheet: A-101 - Floor Plan.")
            edited = {}
            for p in unnamed[:25]:
                edited[p] = st.text_input(f"Sheet {p}", value="", key=f"manual_{p}",
                                          placeholder="e.g. A-101 - Floor Plan")
            if len(unnamed) > 25:
                st.caption(f"Showing the first 25 of {len(unnamed)}. Save these and the "
                           f"next batch appears.")
            if st.button("Save names", key="save_manual"):
                changed = False
                for p, val in edited.items():
                    if val.strip():
                        index[str(p)] = val.strip()[:70]
                        changed = True
                if changed:
                    st.session_state.index_save_status = projects.save_drawing_index(pid, index)
                    st.rerun()
    return index


# ------------------------------------------------------------------- access

def _hero():
    st.markdown("""
        <div style="text-align:center;padding:70px 20px 24px;">
            <div class="hero-eyebrow">Field Intelligence System</div>
            <h1 class="hero-title">Site Pilot</h1>
        </div>
    """, unsafe_allow_html=True)


def _copy_password():
    try:
        return st.secrets.get("APP_PASSWORD")
    except Exception:
        return None


def _sign_in():
    """The front door once this copy has accounts: an email and that person's own password."""
    user = users.current()
    if user:
        why = users.still_good()                   # idle too long, turned off, or password changed elsewhere
        if why:
            st.session_state["_out_why"] = why
            st.rerun()
        user = users.current()
    if user and not user.get("must_change") and not users.must_enroll(user):
        return True
    _hero()
    _, mid, _ = st.columns([1, 1.1, 1])
    with mid:
        if st.session_state.get("_out_why"):
            st.info(st.session_state.pop("_out_why"))
        if user and not user.get("must_change"):   # the owner requires the second step and they have none yet
            st.markdown(f"**One more step, {user.get('name', '')}.** This copy requires a code from an "
                        f"authenticator app as well as your password. Set it up once, now.")
            _totp_setup(user, lambda level, text: _flash(level, text))
            if st.button("Sign out", key="enroll_out"):
                users.sign_out()
                st.rerun()
            st.stop()
        pending = st.session_state.get("_totp_for")
        if pending and not user:                   # the password was right: now the code
            st.markdown("**Enter the 6-digit code** from your authenticator app.")
            with st.form("totp_login"):
                code = st.text_input("Code", max_chars=7, placeholder="123 456", autocomplete="one-time-code",
                                     label_visibility="collapsed")
                c1, c2 = st.columns(2)
                go = c1.form_submit_button("Sign in", type="primary", **compat.stretch())
                back = c2.form_submit_button("Start over", **compat.stretch())
            if back:
                st.session_state.pop("_totp_for", None)
                st.rerun()
            if go:
                got, said = users.totp_check(pending, code)
                if got:
                    st.session_state.pop("_totp_for", None)
                    users.set_current(got)
                    st.rerun()
                st.error(said)
            st.caption("Lost the phone? Whoever runs this copy can reset your second step.")
            st.stop()
        if user:                                   # in on a temporary password: choose a real one
            st.markdown(f"**Welcome, {user.get('name', '')}.** Choose a password of your own to finish signing in.")
            with st.form("new_password"):
                p1 = st.text_input("New password", type="password",
                                   help=f"At least {users.MIN_PASSWORD} characters. A few words run together is fine.")
                p2 = st.text_input("Again", type="password")
                if st.form_submit_button("Save and continue", type="primary"):
                    problem = "Those two don't match." if p1 != p2 else users.set_password(user["email"], p1)
                    if problem:
                        st.error(problem)
                    else:
                        users.set_current(users.find(user["email"]))
                        st.rerun()
            st.stop()
        with st.form("login"):
            email = st.text_input("Email", placeholder="you@company.com", autocomplete="username")
            pw = st.text_input("Password", type="password", autocomplete="current-password")
            if st.form_submit_button("Sign in", type="primary"):
                got, said = users.sign_in(email, pw)
                if got and got.get("totp_on"):
                    st.session_state["_totp_for"] = got["email"]
                    st.rerun()
                elif got:
                    users.set_current(got)
                    st.rerun()
                else:
                    st.error(said)
        st.caption("Forgot your password? Whoever runs this copy can give you a new temporary one.")
        if _copy_password():
            with st.expander("Owner locked out?"):
                st.caption("The copy's own password (the one in its Secrets) can set a new temporary "
                           "password on an owner's account.")
                with st.form("recover"):
                    r_email = st.text_input("Owner's email")
                    r_pw = st.text_input("The copy's password", type="password")
                    if st.form_submit_button("Reset that account"):
                        who = users.find(r_email)
                        wait = users.gate_wait("recover")
                        if wait:
                            st.error(f"Too many wrong tries. This is locked for another {wait} "
                                     f"minute{'s' if wait != 1 else ''}.")
                        elif (hmac.compare_digest(str(r_pw), str(_copy_password())) and who
                                and who.get("role") == users.OWNER):
                            users.gate_right("recover")
                            temp, problem = users.reset(who["email"])
                            if problem:
                                st.error(problem)
                            else:
                                users.set_active(who["email"], True)
                                users.totp_turn_off(who["email"], by="the copy's password")
                                users.log(who["email"], True, "owner reset with the copy's password")
                                st.success(f"Temporary password for {who['email']}: **{temp}**  \n"
                                           f"Sign in with it above; you'll be asked to choose a new one.")
                        else:
                            users.gate_wrong("recover")
                            st.error("That password and owner's email don't match this copy.")
    st.stop()


def _require_password():
    """The front door. Returns True when the app is protected.

    With accounts on the copy (sp_users), each person signs in as themselves.
    Until the first account is made it is the one shared password it always
    was. This app is deployed publicly, so without a gate anyone with the URL
    sees the full project list and can spend the Gemini and Firestore quota.

    With NO accounts and NO password it deliberately fails OPEN with a
    visible warning rather than closed: locking the owner out of his own app
    over a missing secret would be worse than the exposure it prevents.
    """
    if users.unknown():
        _hero()
        st.error("The accounts for this copy can't be read right now, so nobody can be signed in. "
                 "Nothing is lost. Try again in a minute.")
        if st.button("Try again"):
            users.everyone(fresh=True)
            st.rerun()
        st.stop()
    if users.on():
        return _sign_in()
    expected = _copy_password()
    if not expected:
        return False
    if st.session_state.get("_authed"):
        return True
    _hero()
    _, mid, _ = st.columns([1, 1.1, 1])
    with mid:
        with st.form("login"):
            pw = st.text_input("Password", type="password", label_visibility="collapsed",
                               placeholder="Password")
            if st.form_submit_button("Sign in", type="primary"):
                wait = users.gate_wait("shared")
                if wait:
                    st.error(f"Too many wrong tries. Sign-in is locked for another {wait} "
                             f"minute{'s' if wait != 1 else ''}.")
                # compare_digest avoids leaking length/prefix via timing
                elif hmac.compare_digest(str(pw), str(expected)):
                    users.gate_right("shared")
                    st.session_state._authed = True
                    st.rerun()
                else:
                    users.gate_wrong("shared")
                    st.error("Incorrect password.")
    st.stop()


def _require_terms():
    """On a licensed copy that asks for it, the terms are accepted once, by a
    named person, before anything else opens. The record is kept with the
    copy, and changed terms are asked for again."""
    lic = license_.info()
    if not lic["terms"]:
        return
    text = license_.terms_text(lic)
    if not text:
        return
    version = license_.terms_version(text)
    rec = license_.acceptance(firebase)
    if rec and rec.get("version") == version:
        return
    st.markdown("""
        <div style="text-align:center;padding:36px 20px 8px;">
            <div class="hero-eyebrow">Before you start</div>
            <h1 class="hero-title">Site Pilot</h1>
        </div>
    """, unsafe_allow_html=True)
    _, mid, _ = st.columns([1, 3.2, 1])
    with mid:
        if rec:
            st.info("The terms have changed since they were last accepted, so they need accepting again.")
        with st.container(border=True, height=420):
            st.markdown(text)
        with st.form("terms"):
            c1, c2 = st.columns(2)
            name = c1.text_input("Your full name")
            title = c2.text_input("Your title", placeholder="Owner, Vice President, Project Manager")
            ok = st.checkbox(f"I have authority to accept these terms for {lic['licensee'] or 'my company'}, "
                             f"and I accept them.")
            if st.form_submit_button("Accept and continue", type="primary"):
                if not name.strip() or not ok:
                    st.warning("Enter your name and tick the box to continue.")
                else:
                    license_.accept(firebase, name, title, version, lic["licensee"])
                    st.rerun()
        st.caption(f"Terms version {version}. Your name and today's date are recorded with this copy.")
    st.stop()


def _people_settings(proj):
    """In Settings: accounts on this copy, and who can open this project."""
    if ui.CLASSIC:
        st.divider()
        st.markdown("**People**")
    # These stay until put away. Settings is drawn on every run whether or not it
    # is open, so a notice shown once could come and go unseen, and one of them
    # is a temporary password that exists nowhere else.
    notes = st.session_state.setdefault("_people_msgs", [])
    for kind, text in notes:
        getattr(st, kind, st.info)(text)
    if notes and st.button("Put these notes away", key="people_notes_done"):
        st.session_state["_people_msgs"] = []
        st.rerun()
    say = lambda kind, text: st.session_state.setdefault("_people_msgs", []).append((kind, text))
    me = users.current()

    if not users.on():
        st.caption("Right now everyone who has the password sees every project. Make your own account to "
                   "switch to sign-ins: from then on each person signs in as themselves, and you choose "
                   "which projects each one can open. You will be the owner of this copy.")
        with st.form("first_account", border=False):
            name = st.text_input("Your name")
            email = st.text_input("Your email")
            p1 = st.text_input("Choose a password", type="password",
                               help=f"At least {users.MIN_PASSWORD} characters.")
            p2 = st.text_input("Password again", type="password")
            if st.form_submit_button("Make my account and turn on sign-ins", type="primary"):
                if p1 != p2:
                    st.error("Those two passwords don't match.")
                else:
                    made, _, problem = users.create(email, name, users.OWNER, password=p1)
                    if problem:
                        st.error(problem)
                    else:
                        users.set_current(made)
                        _flash("success", f"Sign-ins are on. You are signed in as {made['email']}, the owner of "
                                          f"this copy. Add people under Settings → People.")
                        st.rerun()
        with st.expander("Backups of the database"):
            _backups(say)
        return

    st.caption(f"Signed in as **{me.get('name', '')}** ({me.get('email', '')})"
               + (", owner of this copy." if users.is_owner() else "."))
    if st.button("Sign out", key="sign_out"):
        users.sign_out()
        st.rerun()

    # -- who can open THIS project
    level = users.access(proj)
    if level == users.OWNER:
        others = [u for u in users.everyone() if u.get("role") != users.OWNER and u.get("active", True)
                  and users.norm(u["email"]) != users.norm(proj.get("owner_email"))]
        now = {m["email"]: m["access"] for m in users.members(proj)}
        with st.expander(f"Who can open {proj.get('name', 'this project')}", expanded=False):
            if not others:
                st.caption("Nobody else has an account yet." + (" Add people below." if users.is_owner() else ""))
            else:
                label = lambda e: next((f"{u.get('name', '')} ({e})" for u in others if users.norm(u["email"]) == e), e)
                emails = [users.norm(u["email"]) for u in others]
                with st.form("share_form", border=False):
                    can_edit = st.multiselect("Can work on it", emails, format_func=label,
                                              default=[e for e in emails if now.get(e) == users.EDIT])
                    can_view = st.multiselect("Can look only", emails, format_func=label,
                                              default=[e for e in emails if now.get(e) == users.VIEW],
                                              help="Sees everything and can download, but nothing they do is saved.")
                    if st.form_submit_button("Save who can open it", type="primary"):
                        both = set(can_edit) & set(can_view)
                        if both:
                            st.error(f"{', '.join(sorted(both))} is in both lists. Pick one.")
                        else:
                            new = ([{"email": e, "access": users.EDIT} for e in can_edit]
                                   + [{"email": e, "access": users.VIEW} for e in can_view])
                            note = projects.save_note(projects.update_project(proj["id"], members=new))
                            say("warning" if note else "success", note or "Saved who can open this project.")
                            st.rerun()
            st.caption("Owners of this copy can open every project.")
    elif level == users.VIEW:
        st.caption("You can look at this project but not change it.")

    if not users.is_owner():
        with st.expander("Change my password"):
            _own_password(me, say)
        with st.expander("Two-step sign-in" + (" (on)" if me.get("totp_on") else " (off)")):
            _two_step(me, say)
        return

    # -- accounts (owner)
    with st.expander(f"Accounts on this copy ({len(users.everyone())})", expanded=False):
        for u in sorted(users.everyone(), key=lambda u: (u.get("role") != users.OWNER, u.get("name", "").lower())):
            e = users.norm(u["email"])
            mine = e == users.email()
            c1, c2, c3 = st.columns([3.2, 1.3, 1.3], vertical_alignment="center")
            c1.markdown(f"**{u.get('name', '')}**  \n{e} · {'owner' if u.get('role') == users.OWNER else 'member'}"
                        + ("" if u.get("active", True) else " · **turned off**")
                        + (" · has a temporary password" if u.get("must_change") else "")
                        + (" · two-step on" if u.get("totp_on") else " · no second step"))
            if not mine and u.get("totp_on"):
                if c1.button("Reset their second step", key=f"totp_{e}",
                             help="For a lost or replaced phone. They set it up again when they next sign in "
                                  "(straight away, if you require it for everyone)."):
                    users.totp_turn_off(e, by=users.email())
                    say("success", f"The second step is off for {e}. Give them a new temporary password too if "
                                   f"the phone was stolen.")
                    st.rerun()
            if not mine:
                if c2.button("New password", key=f"pw_{e}", help="Makes a new temporary password to give them.",
                             **compat.stretch()):
                    temp, problem = users.reset(e)
                    say("error" if problem else "success", problem or
                        f"Temporary password for {e}: **{temp}**  \nGive it to them. They choose their own when they sign in.")
                    st.rerun()
                on_ = u.get("active", True)
                if c3.button("Turn off" if on_ else "Turn on", key=f"act_{e}", **compat.stretch(),
                             help="Turned off, they can't sign in. Their work stays."):
                    users.set_active(e, not on_)
                    st.rerun()
        st.markdown("**Add a person**")
        with st.form("add_person", clear_on_submit=True, border=False):
            n_name = st.text_input("Name")
            n_email = st.text_input("Email")
            n_role = st.radio("They are", [users.MEMBER, users.OWNER], horizontal=True,
                              format_func={users.MEMBER: "A member: sees only projects shared with them",
                                           users.OWNER: "An owner: sees and runs everything"}.get)
            if st.form_submit_button("Add them"):
                made, temp, problem = users.create(n_email, n_name, n_role)
                say("error" if problem else "success", problem or
                    f"Account made for {made['email']}. Temporary password: **{temp}**  \n"
                    f"Give them the address of this app, their email and that password. They choose their own "
                    f"password when they first sign in. Then share projects with them above.")
                st.rerun()
    with st.expander("Change my password"):
        _own_password(me, say)
    with st.expander("Two-step sign-in" + (" (on)" if me.get("totp_on") else " (off)")):
        _two_step(me, say)
    with st.expander("Security for the whole copy"):
        _security(say)


def _totp_setup(me, say):
    """Set up the second step: scan the square (or type the key), then prove it with one code."""
    secret = st.session_state.setdefault("_totp_new", users.totp_new())
    uri = users.totp_uri(me["email"], secret)
    st.caption("1. Open an authenticator app on your phone (Google Authenticator, Microsoft Authenticator, "
               "1Password, Authy) and add an account.  \n2. Scan this square, or type the key in by hand.  \n"
               "3. Enter the 6-digit code the app shows.")
    png = users.totp_qr(uri)
    c1, c2 = st.columns([1, 1.5], vertical_alignment="center")
    if png:
        c1.image(png, width=190)
    c2.markdown("Key, if you can't scan:")
    c2.code(" ".join(secret[i:i + 4] for i in range(0, len(secret), 4)), language=None)
    with st.form("totp_setup", clear_on_submit=True, border=False):
        code = st.text_input("Code from the app", max_chars=7, placeholder="123 456")
        if st.form_submit_button("Turn it on", type="primary"):
            problem = users.totp_turn_on(me["email"], secret, code)
            if problem:
                st.error(problem)
            else:
                st.session_state.pop("_totp_new", None)
                users.set_current(users.find(me["email"]))
                say("success", "Two-step sign-in is on. From now on you'll be asked for a code after your password.")
                st.rerun()


def _two_step(me, say):
    """In Settings: a person's own second step."""
    required = bool(users.copy_setting("require_totp"))
    if not me.get("totp_on"):
        st.caption("A password alone can be guessed, phished, or reused from a site that was broken into. "
                   "With this on, signing in also takes a code from your phone.")
        _totp_setup(me, say)
        return
    st.success("On. You are asked for a code from your authenticator app each time you sign in.")
    if required:
        st.caption("The owner of this copy requires it, so it can't be turned off here.")
        return
    with st.form("totp_off", clear_on_submit=True, border=False):
        code = st.text_input("To turn it off, enter a current code", max_chars=7)
        if st.form_submit_button("Turn it off"):
            if users.totp_step(code, me.get("totp_secret")):
                users.totp_turn_off(me["email"], by="themselves")
                users.set_current(users.find(me["email"]))
                say("info", "Two-step sign-in is off.")
                st.rerun()
            else:
                st.error("That code isn't right.")


def _backups(say):
    """In Settings, for the owner: the weekly copies of the database, and one on request."""
    rec = backup.record()
    files = rec.get("files") or []
    st.markdown("**Backups of the database:** " + (
        f"made weekly, the last on {str(files[0].get('at', ''))[:10]} ({files[0].get('docs', 0):,} records). "
        f"The latest {backup.KEEP} are kept." if files else
        "made weekly once there is something to keep. None yet."))
    st.caption("Records only: the schedule and its versions, reports, RFIs, lists and measurements. Drawing sets, "
               "photographs and video are files and stay in storage. Accounts and passwords are left out on purpose. "
               "Download one now and then and keep it somewhere that is not this Google account.")
    c1, c2 = st.columns(2)
    if c1.button("Make a backup now", key="backup_now", **compat.stretch()):
        with st.spinner("Copying the database..."):
            made, problem = backup.make()
        say("error" if problem else "success", problem or
            f"Backup made: {made['docs']:,} records, {made['size'] / 1024:,.0f} KB. It is listed here to download.")
        st.rerun()
    if files:
        pick = c2.selectbox("Backup", range(len(files)), key="backup_pick", label_visibility="collapsed",
                            format_func=lambda i: f"{str(files[i].get('at', ''))[:16].replace('T', ' ')} · "
                                                  f"{files[i].get('docs', 0):,} records")
        if st.button("Get it ready to download", key="backup_get"):
            st.session_state["_backup_file"] = (files[pick]["path"], backup.fetch(files[pick]["path"]))
        got = st.session_state.get("_backup_file")
        if got and got[0] == files[pick]["path"]:
            if got[1]:
                st.download_button("Download " + got[0].split("/")[-1], got[1], file_name=got[0].split("/")[-1],
                                   mime="application/gzip", key="backup_dl")
            else:
                st.error("That backup could not be read from storage.")


def _security(say):
    """In Settings, for the owner: the copy's own password, the rule for everyone, and the record."""
    weak = users.weak(_copy_password() or "") if _copy_password() else "There is none."
    if weak or len(str(_copy_password() or "")) < 16:
        st.warning("**The copy's own password (APP_PASSWORD in Secrets) is weaker than it should be.** It is the "
                   "way back in if an owner is locked out, so it can reset an owner's account. Make it at least "
                   "16 characters that are used nowhere else, keep it in a password manager, and give it to nobody.")
    st.caption(f"**Clock:** dates and times on this copy follow **{TIMEZONE}**. To change it, set TIMEZONE in "
               f"Secrets to the job's zone (for example America/Chicago).")
    required = bool(users.copy_setting("require_totp"))
    st.markdown("**Authenticator app:** " + ("required of everyone on this copy." if required
                                             else "each person's own choice."))
    if st.button("Make it optional again" if required else "Require it of everyone", key="require_totp_btn",
                 help="Anyone who hasn't set one up is walked through it the next time they sign in."):
        if not required and not (users.current() or {}).get("totp_on"):
            st.error("Set up your own first (under **Two-step sign-in**), so you aren't the one locked out.")
        else:
            users.set_copy_setting("require_totp", not required)
            users.log(users.email(), True, f"two-step sign-in {'made optional' if required else 'required for everyone'}")
            say("success", "The second step is now each person's choice." if required
                else "Everyone will be asked to set up an authenticator app the next time they sign in.")
            st.rerun()
    _backups(say)
    if st.checkbox("Show the sign-in record", key="show_signins"):
        rows = users.recent(80)
        if not rows:
            st.caption("Nothing recorded yet.")
        else:
            bad = sum(1 for r in rows if not r.get("ok"))
            st.caption(f"The latest {len(rows)} entries, newest first; {bad} of them failed tries. A run of failed "
                       f"tries on one account, or on the copy's password, is somebody guessing.")
            st.dataframe([{"When": str(r.get("at", "")).replace("T", " "), "Who": r.get("email", ""),
                           "What": r.get("what", ""), "": "" if r.get("ok") else "FAILED"} for r in rows],
                         hide_index=True, height=260, **compat.stretch())


def _own_password(me, say):
    with st.form("my_password", clear_on_submit=True, border=False):
        old = st.text_input("Current password", type="password")
        p1 = st.text_input("New password", type="password")
        p2 = st.text_input("New password again", type="password")
        if st.form_submit_button("Change it"):
            got, _ = users.sign_in(me["email"], old)
            if not got:
                st.error("The current password isn't right.")
            elif p1 != p2:
                st.error("The two new passwords don't match.")
            else:
                problem = users.set_password(me["email"], p1)
                if problem:
                    st.error(problem)
                else:
                    users.set_current(users.find(me["email"]))
                    say("success", "Password changed.")
                    st.rerun()


def _license_settings():
    """In Settings: what this copy is licensed for, in plain words."""
    lic = license_.info()
    if lic["state"] == "unset":
        return
    if ui.CLASSIC:
        st.divider()
        st.markdown("**License**")
    until = (f"through {lic['expires']:%B} {lic['expires'].day}, {lic['expires'].year}" if lic["expires"]
             else "with no end date")
    st.caption(f"Licensed to {lic['licensee'] or 'this company'}, {until}."
               + (f" To renew: {lic['contact']}." if lic["contact"] else ""))
    rec = license_.acceptance(firebase) if lic["terms"] else None
    if rec:
        st.caption(f"Terms accepted by {rec.get('name', '')}"
                   + (f", {rec['title']}" if rec.get("title") else "")
                   + f" on {str(rec.get('accepted_at', ''))[:10]} (version {rec.get('version', '')}).")


def _tutorial_auto_off():
    """'Don't show this when the program opens', for everyone on this copy."""
    st.session_state._tour_auto = False
    if firebase.is_live():
        firebase.doc_set("license", "tutorial", {"auto": False})


def _tutorial_auto():
    """Offer the tutorial by itself only on a licensed copy (a customer's),
    and only until someone there says not to."""
    if license_.info()["state"] == "unset":
        return False
    if "_tour_auto" not in st.session_state:
        rec = firebase.doc_get("license", "tutorial") if firebase.is_live() else None
        st.session_state._tour_auto = (rec or {}).get("auto", True) is not False
    return st.session_state._tour_auto


# ------------------------------------------------------- a second screen
#
# Any tab can be opened in a browser window of its own, to sit on another
# monitor: the address carries which tab and which project. A new window is a
# new visit as far as Streamlit is concerned, so the link also carries a pass
# that stands in for typing the password again. The pass is made from the
# password itself, names the project, and stops working after eight hours.
# Each window keeps its own copy of what it has read; "Reload saved" in either
# one picks up what the other has saved since.

_POP_HOURS = 8


def _pop_pass(pid, expires, who=""):
    """Made from things only this copy knows: its password and, with accounts
    on, that person's own password hash (so it dies when they change it)."""
    try:
        secret = str(st.secrets.get("APP_PASSWORD") or "")
    except Exception:
        secret = ""
    person = users.find(who) if who else None
    secret += "|" + str((person or {}).get("hash") or "")
    return hmac.new(("pop|" + secret).encode(), f"{pid}|{expires}|{who}".encode(), "sha256").hexdigest()[:32]


def _pop_url(pid, tab):
    from urllib.parse import quote
    expires = int(time.time()) + _POP_HOURS * 3600
    who = users.email()
    return f"?pop={quote(tab)}&p={pid}&x={expires}&k={_pop_pass(pid, expires, who)}" + (f"&u={quote(who)}" if who else "")


def _pop_arrive():
    """A window opened from such a link: let it in and note which tab it is for."""
    try:
        q = st.query_params
        tab, pid, expires, key = q.get("pop"), q.get("p"), q.get("x"), q.get("k")
        who = users.norm(q.get("u"))
    except Exception:
        return
    if not (tab and pid):
        return
    st.session_state["_pop"] = (tab, pid)
    try:
        good = int(expires) > time.time() and hmac.compare_digest(str(key), _pop_pass(pid, int(expires), who))
    except Exception:
        good = False
    if good and users.on():
        person = users.find(who)
        if person and person.get("active", True) and not person.get("must_change") and not users.current():
            users.set_current(person)           # the same person, in their other window
    elif good:
        st.session_state["_authed"] = True      # otherwise the front door asks, as usual


def _reload_saved():
    """Forget what this window has read and read it again, keeping the project
    open: how one window picks up what another has saved."""
    pid = (st.session_state.get("active_project") or {}).get("id")
    keep = set(projects.KEEP_ON_SWITCH) | {"file_bytes", "main_tab", "_tabs_tracked", "_pop", "_user", "_authed",
                                           "_autoload_tried", "sch_view", "chg_view", "main_group", "_ai_open",
                                           # the drawing viewer's last message has been dealt with: forgetting that
                                           # replays it, and a pin dropped earlier opens its box again
                                           "_viewer_seq", "plan_viewer"}
    for k in list(st.session_state.keys()):
        if k not in keep and not k.startswith("sub_"):
            st.session_state.pop(k, None)
    fresh = projects.get_project(pid) if pid else None
    if fresh:
        st.session_state.active_project = fresh


# --------------------------------------------------------------------- main

_pop_arrive()
POP = st.session_state.get("_pop")
keep.arrive(_copy_password())                 # a refresh is not a sign-out
keep.emit()                                   # ...and a sign-out takes the browser's pass back
protected = _require_password()
_require_terms()
_notice = license_.notice()
if _notice:
    getattr(st, _notice[0])(_notice[1])
if not POP:
    tutorial.welcome(auto=_tutorial_auto(), on_no_auto=_tutorial_auto_off)
proj = st.session_state.get("active_project")
_back_to = keep.take_pid()
if not proj and not POP and _back_to:             # a refresh: back to the project that was open
    proj = projects.get_project(_back_to)
    if proj and not users.access(proj):
        proj = None
    if proj:
        st.session_state.active_project = proj
if protected:
    keep.hold((proj or {}).get("id") or "", _copy_password())
    keep.emit()
if (users.is_owner() or (protected and not users.on())) and not POP and not st.session_state.get("_backup_checked"):
    st.session_state["_backup_checked"] = True    # once a visit is enough to ask whether the week's is due
    backup.weekly()
if POP and (not proj or proj.get("id") != POP[1]):
    proj = projects.get_project(POP[1])           # the window was opened for this project
    if proj and not users.access(proj):
        proj = None                               # not one of theirs
    if proj:
        st.session_state.active_project = proj

if not proj:
    if not protected:
        st.warning(
            "**This app has no password and is publicly reachable.** Anyone with the "
            "URL can read your projects and spend your API quota. Add `APP_PASSWORD` "
            "to your Streamlit secrets to switch on the login.", icon="⚠️")
    tutorial.panel(False)
    _project_gate()
    _, _c_tut, _ = st.columns([3, 1, 3])
    _c_tut.button("Tutorial", key="tour_btn_gate", on_click=tutorial.open_welcome, **compat.stretch())
    st.stop()

file_bytes = st.session_state.get("file_bytes")
jobtype.seen(proj)

# The phone screen stands in for everything below: no drawings are loaded and
# no tabs are drawn, so it opens fast on a weak signal.
if not POP and phone.on():
    _section("The phone screen", phone.render, proj)
    st.stop()

# Top bar
def _settings_project():
    with st.form("proj_settings", border=False):
        s_name = st.text_input("Project name", value=proj.get("name", ""))
        s_num = st.text_input("Project number", value=proj.get("number", ""))
        s_client = st.text_input("Client", value=proj.get("client", ""))
        s_loc = st.text_input("Location", value=proj.get("location", ""))
        s_kind = st.radio("Kind of job", jobtype.KINDS, index=jobtype.KINDS.index(jobtype.of(proj)),
                          format_func=jobtype.LABELS.get,
                          help="Changing this deletes nothing. It changes what the 'usual list' buttons "
                               "add from here on, and shows or hides the Selections tab.")
        s_co = st.text_input("Your company", value=projects.company(proj),
                             help="Printed on the letterhead of every RFI, daily report "
                                  "and punch list this project issues.")
        if st.form_submit_button("Save", type="primary"):
            if s_name.strip():
                status = projects.update_project(
                    proj["id"], name=s_name.strip(), number=s_num.strip(),
                    client=s_client.strip(), location=s_loc.strip(), company=s_co.strip(),
                    job_type=s_kind)
                note = projects.save_note(status)
                _flash("warning" if note else "success", note or "Project settings saved.")
                st.rerun()
            else:
                st.warning("The project needs a name.")


def _second_screen_links():
    st.caption("Open a page in a browser tab of its own and drag it to your other monitor. "
               "No password is asked for the next eight hours.")
    if not POP:
        _tabs = [t for t in plans.tabs() if (t not in ui.HOUSE_ONLY or jobtype.residential(proj))
                 and not (ui.CLASSIC and t in ui.TIDY_ONLY)]
        for _t in (_tabs if ui.CLASSIC else ui.sections(_tabs)):
            st.link_button(_t, _pop_url(proj["id"], _t), **compat.stretch())
    st.caption("Each window keeps its own copy of the job. After saving in one, press this "
               "in the other to pick it up.")
    if st.button("Reload saved", key="reload_saved", **compat.stretch()):
        _reload_saved()
        st.rerun()


def _switch_project():
    projects.close_project()
    st.rerun()


_owner_here = not users.on() or users.is_owner()       # how the copy runs is the owner's to set

if ui.CLASSIC:
    c_tb, c_two, c_tut, c_set, c_sw = st.columns([5.3, 1.25, 1.0, 1.15, 1.15], vertical_alignment="center")
    with c_two:
        # Kept up here, off the tabs, so the drawings lose no room to it.
        with st.popover("2nd screen", **compat.stretch()):
            _second_screen_links()
    c_tut.button("Tutorial", key="tour_btn", on_click=tutorial.open_welcome, **compat.stretch(),
                 help="A guided walk through the program, in English or Spanish.")
    with c_tb:
        _title_block(proj, proj.get("sheet_count", 0), firebase.is_live(), protected)
    with c_set:
        with st.popover("Settings", **compat.stretch()):
            _settings_project()
            _drawings_settings(proj, bool(file_bytes))
            _people_settings(proj)
            if _owner_here:
                _plan_settings()
                _license_settings()
    with c_sw:
        if st.button("Projects", key="switch", help="Close this project and open another",
                     **compat.stretch()):
            _switch_project()
else:
    # One line: the job on the left; the AI panel's switch, Settings and a menu on the right.
    st.markdown('<div style="height:10px"></div>', unsafe_allow_html=True)    # clear of Streamlit's own top strip
    c_tb, c_ai, c_set, c_menu = st.columns([5.6, 1.35, 1.25, 1.1], vertical_alignment="center")
    with c_tb:
        _title_line(proj, proj.get("sheet_count", 0), firebase.is_live(), protected)
    with c_set:
        with st.popover("Settings", **compat.stretch()):
            _pages = ["Project", "Drawings", "People"] + (["Plan", "License"] if _owner_here else [])
            _page = st.radio("Settings for", _pages, horizontal=True, key="set_page",
                             label_visibility="collapsed")
            if _page == "Drawings":
                _drawings_settings(proj, bool(file_bytes))
            elif _page == "People":
                _people_settings(proj)
            elif _page == "Plan":
                _plan_settings()
            elif _page == "License":
                _license_settings()
            else:
                _settings_project()
                if proj.get("setup_hidden") and st.button("Show the job setup list on Today again", key="setup_show"):
                    proj["setup_hidden"] = False
                    projects.update_project(proj["id"], setup_hidden=False)
                    st.rerun()
    with c_menu:
        with st.popover("Menu", **compat.stretch()):
            if st.button("Projects", key="switch", help="Close this project and open another",
                         **compat.stretch()):
                _switch_project()
            st.button("Tutorial", key="tour_btn", on_click=tutorial.open_welcome, **compat.stretch(),
                      help="A guided walk through the program, in English or Spanish.")
            if st.button("Phone mode", key="phone_on", **compat.stretch(),
                         help="A stripped-down screen for the site: photo, note, what the owner said, what turned "
                              "up, deliveries, lock-up. Add ?m=1 to the app's address and save it to your "
                              "phone's home screen to open straight into it."):
                phone.turn(True)
                st.rerun()
            if users.current():
                if st.button("Sign out", key="sign_out_menu", **compat.stretch()):
                    users.sign_out()
                    st.rerun()
            st.markdown("**Second screen**")
            _second_screen_links()

_show_flashes()

if not file_bytes:
    tutorial.panel(False)
    _drawing_setup(proj)
    st.stop()

try:
    total_pages = ai.page_count(file_bytes)
except ValueError as e:
    st.error(str(e))
    st.session_state.pop("file_bytes", None)
    st.stop()

_read_textless_sheets(proj, file_bytes, total_pages)
drawing_index = _ensure_index(proj, file_bytes, total_pages)
_said_slot = st.empty()                 # always on the page, so saying something moves nothing below
_said = st.session_state.pop("_ocr_report", None)
if _said:
    _said_slot.success(_said)

# The drawer in the collapsible sidebar; drawings own the canvas. On a plan
# without the AI tools it holds Find and nothing else. A second-screen window
# is one tab by itself and has no drawer.
TABS = plans.tabs()          # what this copy's plan includes (sp_plan is the one place that says)
if jobtype.residential(proj):
    # The owner's choices drive a house job; they sit next to the schedule they hold up.
    TABS = [t for t in TABS if t != "Selections"]
    TABS.insert(TABS.index("Schedule") + 1 if "Schedule" in TABS else len(TABS), "Selections")
else:
    TABS = [t for t in TABS if t not in ui.HOUSE_ONLY]
if ui.CLASSIC:
    TABS = [t for t in TABS if t not in ui.TIDY_ONLY]

# The tidy layout: the tabs in groups, each with a short second row.
GROUPS = ui.groups(TABS)
WHERE = {s_: g for g, names in GROUPS for s_ in names}
PAGES = TABS if ui.CLASSIC else list(WHERE)        # every page there is a way to reach


def _go(page):
    """Bring a page to the front (only before the tabs are drawn)."""
    if page not in WHERE:
        return
    g = WHERE[page]
    st.session_state["main_group"] = g
    if len(dict(GROUPS)[g]) > 1:
        st.session_state["sub_" + g] = page


def _front():
    """The page in front, as far as it can be known."""
    names = dict(GROUPS)
    g = st.session_state.get("main_group")
    if g not in names:
        g = GROUPS[0][0]
    sub_ = st.session_state.get("sub_" + g)
    return sub_ if sub_ in names[g] else names[g][0]


def _ai_panel_open():
    """Open where it has drawings to work on, closed elsewhere, until the
    switch in the header is pressed; after that it is as they left it."""
    chosen = st.session_state.get("_ai_open")
    if chosen is not None:
        return chosen
    return _front() in ui.AI_SCREENS


if not ui.CLASSIC and not POP:
    _want = st.session_state.get("_goto_tab")
    if _want in WHERE:
        _go(st.session_state.pop("_goto_tab"))
    # What the panel was set to outlives its being closed (Blocking and the
    # Estimator read its sheet scope).
    for _k in ("ai_scope", "ai_sheet_pick"):
        if _k in st.session_state:
            st.session_state[_k] = st.session_state[_k]
    _open = _ai_panel_open()
    _what = "AI panel" if plans.has_ai() else "Find"
    if c_ai.button(("Close " + _what.split()[0]) if _open else _what, key="ai_toggle", **compat.stretch(),
                   help="Ask, find, scan and plan from the drawings." if plans.has_ai()
                   else "Find a word on the drawings."):
        st.session_state["_ai_open"] = not _open
        st.rerun()

if not POP and (ui.CLASSIC or _ai_panel_open()):
    with st.sidebar:
        if plans.has_ai():
            _section("The AI panel", ai_panel.render, proj, file_bytes, drawing_index)
        else:
            _section("Find", ai_panel.render_find, proj, file_bytes, drawing_index)


def _main_tabs():
    """The main tabs, with a way to switch from code ("Show on drawing" in the
    punch list). Streamlit only lets code move the selection when the tabs
    track their state, which is what on_change="rerun" turns on. Every tab's
    content is still drawn on every run, so the viewer stays loaded while you
    are on another tab. Older Streamlit has none of this; there the tabs
    still work and the user clicks across themselves."""
    want = st.session_state.pop("_goto_tab", None)
    if st.session_state.get("main_tab") not in TABS:
        st.session_state.pop("main_tab", None)       # the plan changed and that tab went away
    try:
        if want in TABS:
            st.session_state["main_tab"] = want
        tabs = st.tabs(TABS, key="main_tab", on_change="rerun")
        st.session_state["_tabs_tracked"] = True
        return tabs
    except TypeError:
        if want in TABS:
            _flash("info", f"Open the **{want}** tab — it's ready for you there.")
        return st.tabs(TABS)


def _showing(name):
    """Is this tab the one in front? True when that can't be known."""
    if POP or not st.session_state.get("_tabs_tracked"):
        return True
    if not ui.CLASSIC:
        return _front() == name
    return (st.session_state.get("main_tab") or TABS[0]) == name


def _draw_grouped():
    """The groups along the top; inside each, its pages. Everything is still
    drawn on every run, so the viewer stays loaded while another page is up."""
    want = st.session_state.pop("_goto_tab", None)
    if want in WHERE:
        _go(want)
    names = dict(GROUPS)
    if st.session_state.get("main_group") not in names:
        st.session_state.pop("main_group", None)
    for g, pages in GROUPS:
        if st.session_state.get("sub_" + g) not in pages:
            st.session_state.pop("sub_" + g, None)      # the plan or kind of job changed
    st.markdown(ui.rail_css([g for g, _ in GROUPS]), unsafe_allow_html=True)
    try:
        outer = st.tabs([g for g, _ in GROUPS], key="main_group", on_change="rerun")
        tracked = True
    except TypeError:                                   # older Streamlit: they click across themselves
        outer, tracked = st.tabs([g for g, _ in GROUPS]), False
        if want in WHERE:
            _flash("info", f"Open **{WHERE[want]} → {want}** — it's ready for you there.")
    st.session_state["_tabs_tracked"] = tracked
    for (g, pages), tab in zip(GROUPS, outer):
        with tab:
            if len(pages) == 1:
                _section(SECTIONS[pages[0]][0], SECTIONS[pages[0]][1])
                continue
            inner = (st.tabs(pages, key="sub_" + g, on_change="rerun") if tracked else st.tabs(pages))
            for page, sub_tab in zip(pages, inner):
                with sub_tab:
                    _section(SECTIONS[page][0], SECTIONS[page][1])


def _today():
    if not ui.CLASSIC:
        _section("The job setup list", _m["sp_setup"].render, proj, drawing_index, TABS)
    brief.render(proj)


def _plan_room():
    active = viewer.sheet_picker(
        drawing_index, favorites=favorites.pages(proj, drawing_index),
        on_favorite=None if users.view_only() else (lambda page: favorites.toggle(proj, drawing_index, page)))
    if active:
        viewer.render(proj, file_bytes, active,
                      drawing_index.get(str(active), f"Page {active}"), drawing_index,
                      pins=punch.pins_for(proj["id"], proj.get("pdf_sig", ""), active) + (
                          [] if ui.CLASSIC else review.pins_for(proj["id"], proj.get("pdf_sig", ""), active)
                          + logistics.pins_for(proj["id"], proj.get("pdf_sig", ""), active)),
                      marks=(blocking.marks_for(proj["id"], proj.get("pdf_sig", ""), active)
                             if "Blocking" in TABS else None),
                      track={"gate": inspect_.cover_gate(proj["id"]),
                             "photo_ids": progress.photo_ids(proj["id"], proj.get("pdf_sig", ""), active)})
        if "Review" in TABS and not ui.CLASSIC:
            _section("The review bar", review.sheet_bar, proj, active, drawing_index.get(str(active), f"Page {active}"))
        progress.photo_panel(proj, active)
        markup.panel(proj, file_bytes, active, drawing_index.get(str(active), f"Page {active}"))
        carry.sheet_note(proj, active)
        viewer.measurement_log(proj, drawing_index, active)
        with st.expander("Sheet thumbnails", expanded=False):
            viewer.thumbnail_rail(file_bytes, drawing_index, active)


# Every tab: what to call it when it fails, and what draws it.
SECTIONS = {
    "Today": ("Today's brief", lambda: _today()),
    "Plan Room": ("The plan room", _plan_room),
    "Schedule": ("The schedule", lambda: schedule_panel.render(proj)),
    "Look-ahead": ("The look-ahead", lambda: schedule_panel.render(proj, view="Look-ahead")),
    "Billing": ("Billing", lambda: changes.render(proj, view="Billing")),
    "Playbook": ("The playbook", lambda: playbook.render(proj)),
    "Conditions": ("Conditions", lambda: conditions.render(proj)),
    "Binder": ("The binder", lambda: binder.render(proj)),
    "Photo Walk": ("The photo walk", lambda: photowalk.render(proj)),
    "Review": ("The drawing review", lambda: review.render(proj, drawing_index, file_bytes)),
    "Logistics": ("The logistics plan", lambda: logistics.render(proj, drawing_index, file_bytes)),
    "Precon": ("Preconstruction", lambda: precon.render(proj, drawing_index)),
    "Signs": ("The room signs", lambda: signs.render(proj, drawing_index)),
    "Finishes": ("The finish schedule", lambda: _m["sp_finishes"].render(proj)),
    "Tomorrow": ("Tomorrow's call list", lambda: tomorrow.render(proj)),
    "Deliveries": ("Deliveries", lambda: site.render_deliveries(proj)),
    "Rentals": ("Rentals", lambda: site.render_rentals(proj)),
    "Lock-up": ("Lock-up", lambda: site.render_lockup(proj)),
    "Meetings": ("Meetings", lambda: meetings.render(proj)),
    "Owner Log": ("The owner log", lambda: owner.render(proj)),
    "Sub Pay": ("Sub pay", lambda: subpay.render(proj)),
    "Budget": ("The budget", lambda: budget.render(proj)),
    "Client Update": ("The client update", lambda: update.render(proj)),
    "Progress": ("Progress", lambda: progress.render(proj, drawing_index, file_bytes)),
    "Inspections": ("Inspections", lambda: inspect_.render(proj)),
    "Submittals": ("Submittals", lambda: submittals.render(proj)),
    "Changes": ("Changes", lambda: changes.render(proj)),
    "Selections": ("Selections", lambda: selections.render(proj)),
    "Closeout": ("Closeout", lambda: closeout.render(proj)),
    "Directory": ("Directory", lambda: directory.render(proj, drawing_index)),
    "Revisions": ("Revision compare", lambda: revision.render(
        proj, file_bytes, drawing_index, showing=_showing("Revisions"))),
    "Daily Report": ("The daily report", lambda: daily.render(proj)),
    "Notes": ("Notes", lambda: notes.render(proj)),
    "Punch List": ("The punch list", lambda: punch.render(proj, drawing_index)),
    "Blocking": ("Blocking", lambda: blocking.render(
        proj, file_bytes, drawing_index, ai_panel.current_scope(drawing_index))),
    "Photos": ("Photos", lambda: photos.render(proj)),
    "RFIs": ("The RFI log", lambda: rfi_panel.render(proj, drawing_index)),
    "Estimator": ("The estimator", lambda: estimator.render(
        proj, file_bytes, drawing_index, ai_panel.current_scope(drawing_index))),
}


if POP:
    # One tab by itself, for a second monitor.
    if POP[0] not in PAGES:
        st.warning(f"“{POP[0]}” is not a tab on this copy's plan.")
        st.stop()
    st.caption(f"**{POP[0]}** in its own window. Changes saved here show in the main window after "
               f"**{'2nd screen' if ui.CLASSIC else 'Menu'} → Reload saved** there, and the other way round.")
    _section(SECTIONS[POP[0]][0], SECTIONS[POP[0]][1])
    _section("The punch item", punch.maybe_dialog, proj, drawing_index)
    st.stop()

# The tutorial's lesson card sits above the tabs; its "Take me to" button
# picks the tab the same way "Show on drawing" does.
_tour_go = tutorial.panel(True, PAGES)
if _tour_go:
    st.session_state._goto_tab = _tour_go
# Work left on a previous issue of the drawings, offered once the new sheets are named.
_section("The work from the previous set", carry.offer, proj, file_bytes, drawing_index)

if ui.CLASSIC:
    for _name, _tab in zip(TABS, _main_tabs()):
        with _tab:
            _section(SECTIONS[_name][0], SECTIONS[_name][1])
else:
    _draw_grouped()

# Last, so it can react to a pin dropped or clicked in the viewer this run
_section("The punch item", punch.maybe_dialog, proj, drawing_index)
