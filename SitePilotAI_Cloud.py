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
            "sp_license", "sp_tutorial", "sp_schedule", "sp_schedule_import", "sp_schedule_panel",
            "sp_find", "sp_carry", "sp_lookahead", "sp_changes", "sp_plan", "sp_sheetread", "sp_jobtype", "sp_selections", "sp_billing"]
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

st.markdown(THEME_CSS, unsafe_allow_html=True)


# ------------------------------------------------------------------ helpers

def _flash(level, text):
    """Queue a message for the NEXT run. Anything written to the page just
    before st.rerun() is erased before it can be read."""
    st.session_state.setdefault("_flash", []).append((level, text))


def _show_flashes():
    for level, text in st.session_state.pop("_flash", []):
        getattr(st, level, st.info)(text)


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

    existing = projects.list_projects()
    if firebase.is_live() and not existing and firebase.last_error():
        st.error(f"**Couldn't load your projects from the cloud.** They are not gone — "
                 f"the lookup failed: {firebase.last_error()}")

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


def _drawings_settings(proj, loaded):
    """In Settings: swap the drawing set for another, or take it off."""
    st.divider()
    st.markdown("**Drawings**")
    name = proj.get("pdf_name")
    if not name and not loaded:
        st.caption("No drawing set on this project yet. Load one from the main page.")
        return
    st.caption(f"On this project: {name or 'a set loaded this session'}"
               + (f" · {proj.get('sheet_count')} sheets" if proj.get("sheet_count") else ""))
    up = st.file_uploader("Switch to a different set (.pdf)", type=["pdf"], key="dwg_swap")
    if up and st.button(f"Switch to {up.name}", key="dwg_swap_go", type="primary", **compat.stretch()):
        with st.spinner("Opening the new set..."):
            _swap_drawings(proj, up.getvalue(), up.name)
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

        up = st.file_uploader("Drawing set (.pdf)", type=["pdf"], key="dwg_up")
        if up:
            with st.spinner("Opening drawing set..."):
                if _accept_drawings(proj, up.getvalue(), up.name, save=True):
                    st.rerun()


def _read_names_from_text(proj, file_bytes, total, index):
    """The first thing done to a set with unnamed sheets: read the sheet numbers
    out of the drawing's own text. No AI, a few seconds, once per set. Returns
    True when it named anything (the caller reruns so every tab sees it)."""
    pid = proj["id"]
    sig = proj.get("pdf_sig") or ai.doc_key(file_bytes)
    if not sheetread.ENABLED or (proj.get("index_read") or {}).get("sig") == sig:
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

def _require_password():
    """Password gate. Returns True when the app is protected.

    This app is deployed publicly on Streamlit Community Cloud, so without a
    gate anyone with the URL sees the full project list -- client names,
    addresses, RFIs -- and can spend the Gemini and Firestore quota.

    Deliberately fails OPEN with a visible warning rather than closed: locking
    the owner out of his own app over a missing secret would be worse than the
    exposure it prevents. Set APP_PASSWORD in Streamlit secrets to turn the
    gate on.
    """
    try:
        expected = st.secrets.get("APP_PASSWORD")
    except Exception:
        expected = None

    if not expected:
        return False
    if st.session_state.get("_authed"):
        return True

    st.markdown("""
        <div style="text-align:center;padding:70px 20px 24px;">
            <div class="hero-eyebrow">Field Intelligence System</div>
            <h1 class="hero-title">Site Pilot</h1>
        </div>
    """, unsafe_allow_html=True)

    _, mid, _ = st.columns([1, 1.1, 1])
    with mid:
        with st.form("login"):
            pw = st.text_input("Password", type="password", label_visibility="collapsed",
                               placeholder="Password")
            if st.form_submit_button("Sign in", type="primary"):
                # compare_digest avoids leaking length/prefix via timing
                if hmac.compare_digest(str(pw), str(expected)):
                    st.session_state._authed = True
                    st.rerun()
                else:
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


def _license_settings():
    """In Settings: what this copy is licensed for, in plain words."""
    lic = license_.info()
    if lic["state"] == "unset":
        return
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


def _pop_pass(pid, expires):
    try:
        secret = str(st.secrets.get("APP_PASSWORD") or "")
    except Exception:
        secret = ""
    return hmac.new(("pop|" + secret).encode(), f"{pid}|{expires}".encode(), "sha256").hexdigest()[:32]


def _pop_url(pid, tab):
    from urllib.parse import quote
    expires = int(time.time()) + _POP_HOURS * 3600
    return f"?pop={quote(tab)}&p={pid}&x={expires}&k={_pop_pass(pid, expires)}"


def _pop_arrive():
    """A window opened from such a link: let it in and note which tab it is for."""
    try:
        q = st.query_params
        tab, pid, expires, key = q.get("pop"), q.get("p"), q.get("x"), q.get("k")
    except Exception:
        return
    if not (tab and pid):
        return
    st.session_state["_pop"] = (tab, pid)
    try:
        good = int(expires) > time.time() and hmac.compare_digest(str(key), _pop_pass(pid, int(expires)))
    except Exception:
        good = False
    if good:
        st.session_state["_authed"] = True      # otherwise the password is asked for, as usual


def _reload_saved():
    """Forget what this window has read and read it again, keeping the project
    open: how one window picks up what another has saved."""
    pid = (st.session_state.get("active_project") or {}).get("id")
    keep = set(projects.KEEP_ON_SWITCH) | {"file_bytes", "main_tab", "_tabs_tracked", "_pop",
                                           "_autoload_tried", "sch_view", "chg_view"}
    for k in list(st.session_state.keys()):
        if k not in keep:
            st.session_state.pop(k, None)
    fresh = projects.get_project(pid) if pid else None
    if fresh:
        st.session_state.active_project = fresh


# --------------------------------------------------------------------- main

_pop_arrive()
POP = st.session_state.get("_pop")
protected = _require_password()
_require_terms()
_notice = license_.notice()
if _notice:
    getattr(st, _notice[0])(_notice[1])
if not POP:
    tutorial.welcome(auto=_tutorial_auto(), on_no_auto=_tutorial_auto_off)
proj = st.session_state.get("active_project")
if POP and (not proj or proj.get("id") != POP[1]):
    proj = projects.get_project(POP[1])           # the window was opened for this project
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

# Top bar
c_tb, c_two, c_tut, c_set, c_sw = st.columns([5.3, 1.25, 1.0, 1.15, 1.15], vertical_alignment="center")
with c_two:
    # Kept up here, off the tabs, so the drawings lose no room to it.
    with st.popover("2nd screen", **compat.stretch()):
        st.caption("Open a tab in a browser tab of its own and drag it to your other monitor. "
                   "No password is asked for the next eight hours.")
        if not POP:
            for _t in [t for t in plans.tabs() if t != "Selections" or jobtype.residential(proj)]:
                st.link_button(_t, _pop_url(proj["id"], _t), **compat.stretch())
        st.caption("Each window keeps its own copy of the job. After saving in one, press this "
                   "in the other to pick it up.")
        if st.button("Reload saved", key="reload_saved", **compat.stretch()):
            _reload_saved()
            st.rerun()
c_tut.button("Tutorial", key="tour_btn", on_click=tutorial.open_welcome, **compat.stretch(),
             help="A guided walk through the program, in English or Spanish.")
with c_tb:
    _title_block(proj, proj.get("sheet_count", 0), firebase.is_live(), protected)
with c_set:
    with st.popover("Settings", **compat.stretch()):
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
        _drawings_settings(proj, bool(file_bytes))
        _plan_settings()
        _license_settings()
with c_sw:
    if st.button("Projects", key="switch", help="Close this project and open another",
                 **compat.stretch()):
        projects.close_project()
        st.rerun()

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

drawing_index = _ensure_index(proj, file_bytes, total_pages)

# The drawer in the collapsible sidebar; drawings own the canvas. On a plan
# without the AI tools it holds Find and nothing else. A second-screen window
# is one tab by itself and has no drawer.
if not POP:
    with st.sidebar:
        if plans.has_ai():
            _section("The AI panel", ai_panel.render, proj, file_bytes, drawing_index)
        else:
            _section("Find", ai_panel.render_find, proj, file_bytes, drawing_index)

TABS = plans.tabs()          # what this copy's plan includes (sp_plan is the one place that says)
if jobtype.residential(proj):
    # The owner's choices drive a house job; they sit next to the schedule they hold up.
    TABS = [t for t in TABS if t != "Selections"]
    TABS.insert(TABS.index("Schedule") + 1 if "Schedule" in TABS else len(TABS), "Selections")
else:
    TABS = [t for t in TABS if t != "Selections"]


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
    return (st.session_state.get("main_tab") or TABS[0]) == name


def _plan_room():
    active = viewer.sheet_picker(drawing_index)
    if active:
        viewer.render(proj, file_bytes, active,
                      drawing_index.get(str(active), f"Page {active}"), drawing_index,
                      pins=punch.pins_for(proj["id"], proj.get("pdf_sig", ""), active),
                      marks=(blocking.marks_for(proj["id"], proj.get("pdf_sig", ""), active)
                             if "Blocking" in TABS else None),
                      track={"gate": inspect_.cover_gate(proj["id"]),
                             "photo_ids": progress.photo_ids(proj["id"], proj.get("pdf_sig", ""), active)})
        progress.photo_panel(proj, active)
        markup.panel(proj, file_bytes, active, drawing_index.get(str(active), f"Page {active}"))
        carry.sheet_note(proj, active)
        viewer.measurement_log(proj, drawing_index, active)
        with st.expander("Sheet thumbnails", expanded=False):
            viewer.thumbnail_rail(file_bytes, drawing_index, active)


# Every tab: what to call it when it fails, and what draws it.
SECTIONS = {
    "Today": ("Today's brief", lambda: brief.render(proj)),
    "Plan Room": ("The plan room", _plan_room),
    "Schedule": ("The schedule", lambda: schedule_panel.render(proj)),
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
    "Photos": ("Photos", lambda: photos.render(proj["id"])),
    "RFIs": ("The RFI log", lambda: rfi_panel.render(proj, drawing_index)),
    "Estimator": ("The estimator", lambda: estimator.render(
        proj, file_bytes, drawing_index, ai_panel.current_scope(drawing_index))),
}


if POP:
    # One tab by itself, for a second monitor.
    if POP[0] not in TABS:
        st.warning(f"“{POP[0]}” is not a tab on this copy's plan.")
        st.stop()
    st.caption(f"**{POP[0]}** in its own window. Changes saved here show in the main window after "
               f"**2nd screen → Reload saved** there, and the other way round.")
    _section(SECTIONS[POP[0]][0], SECTIONS[POP[0]][1])
    _section("The punch item", punch.maybe_dialog, proj, drawing_index)
    st.stop()

# The tutorial's lesson card sits above the tabs; its "Take me to" button
# picks the tab the same way "Show on drawing" does.
_tour_go = tutorial.panel(True, TABS)
if _tour_go:
    st.session_state._goto_tab = _tour_go
# Work left on a previous issue of the drawings, offered once the new sheets are named.
_section("The work from the previous set", carry.offer, proj, file_bytes, drawing_index)

for _name, _tab in zip(TABS, _main_tabs()):
    with _tab:
        _section(SECTIONS[_name][0], SECTIONS[_name][1])

# Last, so it can react to a pin dropped or clicked in the viewer this run
_section("The punch item", punch.maybe_dialog, proj, drawing_index)
