"""The AI drawer -- lives in Streamlit's native (collapsible) sidebar so the
drawing surface owns the main canvas.

Every action here follows the same contract:
  1. run the engine
  2. if the AI could not be reached, say so -- and keep the previous result
  3. otherwise save, and say plainly if the save didn't reach the cloud
Messages go through session state because each action ends in st.rerun(),
which erases anything written straight to the page.
"""
import hashlib
import math
from datetime import datetime

import pandas as pd
import streamlit as st

import sp_ai as ai
import sp_analysis as analysis
import sp_compat as compat
import sp_find as find
import sp_notes as notes
import sp_projects as projects
import sp_qa as qa
import sp_rfi_panel as rfi_panel
import sp_schedule as schedule
import sp_schedule_panel as schedule_panel
import sp_schedplan as schedplan
import sp_schedpace as schedpace
import sp_scheddays as scheddays
import sp_jobtype as jobtype
import sp_suggestions as suggestions
import sp_viewer as viewer
from sp_config import DETAIL_BATCH


def current_scope(drawing_index):
    """The sheet scope the panel is set to, readable from anywhere (the
    Estimator prices the same sheets you've been working with)."""
    pages = sorted(int(k) for k in drawing_index.keys())
    if not pages:
        return []
    mode = st.session_state.get("ai_scope", "Current sheet")
    if mode == "Entire set":
        return pages
    if mode == "Current sheet":
        cur = st.session_state.get("active_sheet", pages[0])
        return [cur if cur in pages else pages[0]]
    _, _, label_to_page = viewer.sheet_labels(drawing_index)
    return [label_to_page[l] for l in st.session_state.get("ai_sheet_pick", [])
            if l in label_to_page]


def _set_msgs(tab, msgs):
    st.session_state.setdefault("_panel_msgs", {})[tab] = list(msgs)


def _show_msgs(tab):
    for level, text in st.session_state.get("_panel_msgs", {}).get(tab, []):
        getattr(st, level, st.info)(text)


def _warn(texts):
    return [("warning", t) for t in texts]


def _saved(status):
    note = projects.save_note(status)
    return [("warning", note)] if note else []


def _qty(v):
    """Whole numbers stay clean; fractions keep their decimals."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return str(v)
    return f"{f:,.0f}" if abs(f - round(f)) < 0.005 else f"{f:,.2f}"


def render_find(proj, file_bytes, drawing_index):
    """The sidebar on a plan without the AI tools: Find, by itself. (Find reads
    the drawing's own text; there is no AI in it.)"""
    st.markdown("## Find")
    st.caption(proj.get("name", "")[:34])
    find.render(file_bytes, drawing_index)


def render(proj, file_bytes, drawing_index):
    pid = proj["id"]
    label_fn = lambda p: drawing_index.get(str(p), f"Page {p}")
    all_pages = sorted(int(k) for k in drawing_index.keys())

    st.markdown("## AI Engines")
    st.caption(proj.get("name", "")[:34])

    st.radio("Scope", ["Current sheet", "Choose sheets", "Entire set"],
             key="ai_scope", label_visibility="collapsed")
    if st.session_state.get("ai_scope") == "Choose sheets":
        _, labels, _ = viewer.sheet_labels(drawing_index)
        st.multiselect("Sheets", labels, key="ai_sheet_pick", label_visibility="collapsed",
                       placeholder="Choose sheets")
    scope = current_scope(drawing_index)
    if len(scope) == 1:
        st.caption(f"In scope: {label_fn(scope[0])[:40]}")
    else:
        st.caption(f"{len(scope)} sheets in scope")

    tab_ask, tab_find, tab_scan, tab_plan = st.tabs(["Ask", "Find", "Scan", "Plan"])

    # --------------------------------------------------------------- FIND
    with tab_find:
        find.render(file_bytes, drawing_index)

    # ---------------------------------------------------------------- ASK
    with tab_ask:
        indexed = qa.routing_available(drawing_index)
        smart = st.checkbox(
            "Smart routing", value=indexed, disabled=not indexed,
            help="Reads the sheet index and sends your question to the sheets most "
                 "likely to hold the answer, anywhere in the set — so you can ask about "
                 "the panel schedule while looking at the floor plan. Turn it off to "
                 "search only the sheets in scope.")
        if not indexed:
            st.caption("Run the Sheet Indexer to enable routing.")

        with st.form("qa_form", clear_on_submit=True, border=False):
            question = st.text_area("Question", height=80,
                                    placeholder="Dimensions of the walk-in cooler?",
                                    label_visibility="collapsed")
            asked = st.form_submit_button("Ask the drawings", type="primary")

        if asked and question.strip():
            q = question.strip()
            search, routed = list(scope) or all_pages, False
            if smart and indexed:
                picked = qa.select_relevant_sheets(q, drawing_index)
                if picked:
                    routed = True
                    # Keep the sheet on screen in the mix: "this wall" means it
                    cur = st.session_state.get("active_sheet")
                    search = picked + ([cur] if cur in all_pages and cur not in picked
                                       and st.session_state.get("ai_scope") == "Current sheet"
                                       else [])
            res = qa.ask(file_bytes, search, q, drawing_index,
                         st.session_state.get("qa_history", []))
            if not res["ok"]:
                _set_msgs("ask", [("error", "**No answer — the AI could not be reached.** "
                                            "Your question was not searched.")]
                          + _warn(res["warnings"]))
            else:
                sheets = ", ".join(label_fn(p) for p in search)
                evidence = viewer.locate_evidence(file_bytes, res.get("evidence"), drawing_index)
                turn = {"time": datetime.now().strftime("%b %d, %I:%M %p"), "q": q,
                        "a": res["answer"], "sheets": sheets, "routed": routed,
                        "evidence": evidence}
                _history(pid).append(turn)
                status = projects.save_artifact(pid, "qa", turn)
                _set_msgs("ask", _warn(res["warnings"]) + _saved(status))
            st.rerun()

        _show_msgs("ask")
        for text in st.session_state.pop("_del_msgs", []):
            st.error(text)
        history = _history(pid)
        for n, turn in enumerate(reversed(history[-8:])):
            del_key = f"qa_{_fid(turn['q'] + turn.get('time', ''))}"
            # Open while it is asking about this one, or the question would be folded away unseen.
            with st.expander(turn["q"][:60], expanded=(n == 0 or st.session_state.get("_del_ask") == del_key)):
                st.markdown(turn["a"])
                _evidence(turn, n)
                st.caption(f"{'Routed to' if turn.get('routed') else 'Searched'}: "
                           f"{turn.get('sheets', '')[:110]}"
                           + (f"  ·  {turn['time']}" if turn.get("time") else ""))
                same = lambda a, turn=turn: (isinstance(a.get("payload"), dict)
                                             and a["payload"].get("q") == turn["q"]
                                             and a["payload"].get("time", "") == turn.get("time", ""))
                if _delete(pid, del_key, "this question and its answer",
                           "qa", match=same):
                    history.remove(turn)
                    st.rerun()

    # --------------------------------------------------------------- SCAN
    with tab_scan:
        if not scope:
            st.caption("Choose sheets above to enable scanning.")
        else:
            calls = math.ceil(len(scope) / DETAIL_BATCH)
            st.caption(f"Each sheet is read as an overview plus enlarged sections, so fine "
                       f"print is legible. {len(scope)} sheet{'s' if len(scope) != 1 else ''} "
                       f"≈ {calls} AI call{'s' if calls != 1 else ''}.")
            if st.button("Clash Audit", key="run_clash", type="primary",
                         help="Checks each sheet, then cross-checks sheets against each "
                              "other. Include every trade you want coordinated — a hood "
                              "can only clash with a beam if both sheets are in scope."):
                known, taught = notes.guidance(pid)
                findings, warns, report = analysis.clash_audit(file_bytes, scope, label_fn, known)
                if report["ok"] == 0:
                    _set_msgs("scan", [("error", "**Clash audit did not run.** Any earlier "
                                                 "result below is unchanged.")] + _warn(warns))
                else:
                    payload = {"findings": findings, "sheets": [label_fn(p) for p in scope],
                               "complete": not report["failed"], "taught": taught}
                    status = projects.save_artifact(pid, "audit", payload, f"{len(scope)} sheets")
                    st.session_state.last_audit = payload
                    _set_msgs("scan", _warn(warns) + _saved(status))
                st.rerun()

            if st.button("Watch List", key="run_watch", type="primary",
                         help="Reads the same sheets for what gets missed rather than what "
                              "conflicts: requirements buried in the notes, things to order "
                              "early, by-owner items, work that has to be in before it is "
                              "covered, inspections, and anything that isn't standard."):
                known, taught = notes.guidance(pid)
                items, warns, report = analysis.watch_list(file_bytes, scope, label_fn, known)
                if report["ok"] == 0:
                    _set_msgs("scan", [("error", "**Watch list did not run.** Any earlier "
                                                 "result below is unchanged.")] + _warn(warns))
                else:
                    # Check each quote against the sheet's own text now, once,
                    # so the list can say which ones it can point at.
                    for it in items:
                        ev = viewer.locate_evidence(
                            file_bytes, [{"sheet": it.get("sheet", ""),
                                          "quote": it.get("quote", "")}], drawing_index)
                        it["at"] = ev[0] if ev else None
                    payload = {"items": items, "sheets": [label_fn(p) for p in scope],
                               "complete": not report["failed"], "taught": taught}
                    status = projects.save_artifact(pid, "watch", payload, f"{len(scope)} sheets")
                    st.session_state.last_watch = payload
                    _set_msgs("scan", _warn(warns) + _saved(status))
                st.rerun()

            if st.button("Material Takeoff", key="run_takeoff", type="primary"):
                items, warns, report = analysis.takeoff(file_bytes, scope, label_fn)
                if report["ok"] == 0:
                    _set_msgs("scan", [("error", "**Takeoff did not run.** Any earlier result "
                                                 "below is unchanged.")] + _warn(warns))
                else:
                    payload = {"items": items, "sheets": [label_fn(p) for p in scope],
                               "complete": not report["failed"]}
                    status = projects.save_artifact(pid, "takeoff", payload, f"{len(scope)} sheets")
                    st.session_state.last_takeoff = payload
                    _set_msgs("scan", _warn(warns) + _saved(status))
                st.rerun()

        _show_msgs("scan")

        # ---- Audit results ----
        audit = _payload(pid, "audit", "last_audit", "findings")
        if audit is not None and _delete(pid, "audit", "the saved Clash Audit", "audit", "last_audit"):
            st.rerun()
        if audit is not None:
            findings, gone = notes.split(pid, "clash", audit["findings"], "issue")
            covered = _coverage(audit)
            if not findings and not gone:
                (st.success if audit.get("complete", True) else st.warning)(
                    f"Audit {'complete' if audit.get('complete', True) else 'partly ran'} — "
                    f"no qualifying issues found{covered}.")
            else:
                sev_counts = {}
                for f in findings:
                    sv = str(f.get("severity", "—"))
                    sev_counts[sv] = sev_counts.get(sv, 0) + 1
                summary = " · ".join(f"{v} {k}" for k, v in sev_counts.items())
                with _box(f"Audit — {len(findings)} findings" + (f" ({summary})" if summary else ""),
                          "audit_box"):
                    _run_caption(audit, covered)
                    for f in findings:
                        text = str(f.get("issue", "")).strip()
                        k = _fid(text)
                        sev = str(f.get("severity", "")).lower()
                        mark = {"critical": "▲", "high": "▲", "medium": "■"}.get(sev, "·")
                        cross = " · between sheets" if f.get("cross_sheet") else ""
                        st.markdown(f"**{mark} {f.get('severity', '')} · "
                                    f"{f.get('category', '')}{cross}**")
                        st.markdown(text)
                        st.caption(f"{f.get('sheets', '')} — {f.get('impact', '')}")
                        c1, c2, c3 = st.columns(_ACTIONS, gap="small", vertical_alignment="center")
                        with c1:
                            # The finding is already an RFI's question, references
                            # and impact; one click drafts it for review.
                            done = rfi_panel.rfi_for_issue(pid, text)
                            if done:
                                st.caption(f"✓ RFI #{done.get('number')} · "
                                           f"{done.get('status') or 'Open'}")
                            elif st.button("Draft RFI", key=f"clash_rfi_{k}", **compat.stretch(),
                                           help="Drafts an RFI from this finding and opens it "
                                                "for review. Nothing is issued until you say so."):
                                with st.spinner("Drafting RFI..."):
                                    rfi_panel.start_from_finding(proj, f, drawing_index)
                                st.rerun()
                        with c2:
                            _note_button(pid, text, "Clash audit", f.get("sheets", ""), k)
                        with c3:
                            _dismiss_button(pid, "clash", f, k)
                        st.divider()
                    _dismissed(pid, "clash", gone, "issue")

        # ---- Watch list ----
        watch = _payload(pid, "watch", "last_watch", "items")
        if watch is not None and _delete(pid, "watch", "the saved Watch List", "watch", "last_watch"):
            st.rerun()
        if watch is not None:
            items, gone = notes.split(pid, "watch", watch["items"], "item")
            covered = _coverage(watch)
            if not items and not gone:
                (st.success if watch.get("complete", True) else st.warning)(
                    f"Watch list {'ran' if watch.get('complete', True) else 'partly ran'}"
                    f"{covered} — nothing stood out as easy to miss.")
            else:
                with _box(f"Watch list — {len(items)} items", "watch_box"):
                    _run_caption(watch, covered)
                    for it in items:
                        text = str(it.get("item", "")).strip()
                        k = _fid("w" + text)
                        mark = "▲" if it.get("priority") == "High" else "■"
                        st.markdown(f"**{mark} {it.get('category', '')}**")
                        st.markdown(text)
                        when = str(it.get("by_when", "")).strip()
                        st.caption(f"{it.get('sheet', '')} — {it.get('why', '')}"
                                   + (f" **Deal with it {when}.**" if when else ""))
                        at = it.get("at") or {}
                        if at.get("found"):
                            c1, c2, c3 = st.columns(_ACTIONS, gap="small", vertical_alignment="center")
                            if c1.button("◎ Show", key=f"watch_show_{k}", **compat.stretch(),
                                         help=f"Show “{at.get('quote', '')}” on {at.get('label', '')}"):
                                viewer.show_evidence(at)
                                st.rerun()
                        else:
                            quote = str(it.get("quote", "")).strip()
                            if quote:
                                st.caption(f"⚠ “{quote[:60]}” — not found in the sheet's text, "
                                           f"so it can't be pointed at. Check it by eye.")
                            _, c2, c3 = st.columns(_ACTIONS, gap="small", vertical_alignment="center")
                        with c2:
                            _note_button(pid, text + (f" — {when}" if when else ""),
                                         "Watch list", it.get("sheet", ""), k, origin=text)
                        with c3:
                            _dismiss_button(pid, "watch", it, k)
                        st.divider()
                    _dismissed(pid, "watch", gone, "item")

        _lessons_box(pid)

        # ---- Takeoff results ----
        takeoff = _payload(pid, "takeoff", "last_takeoff", "items")
        if takeoff is not None and _delete(pid, "takeoff", "the saved Material Takeoff", "takeoff", "last_takeoff",
                                           note="The Estimator prices from it, so it will have nothing to price until a takeoff is run again."):
            st.rerun()
        if takeoff is not None:
            items = takeoff["items"]
            covered = _coverage(takeoff)
            if not items:
                st.info(f"Takeoff ran{covered} — nothing quantifiable on those sheets. "
                        f"Plan and schedule sheets work better than details.")
            else:
                totals = analysis.takeoff_totals(items)
                with st.expander(f"Takeoff — {len(items)} items", expanded=False):
                    if covered:
                        st.caption(f"Run{covered}"
                                   + ("" if takeoff.get("complete", True) else " — INCOMPLETE"))
                    if totals:
                        st.markdown("**Totals across sheets**")
                        for v in totals.values():
                            st.markdown(f"- **{_qty(v['total'])} {v['unit']}** {v['item']}")
                            st.caption(f"summed from {len(v['sheets'])} sheets: "
                                       f"{', '.join(v['sheets'][:6])}")
                        st.caption("Check these aren't the same work drawn on two sheets "
                                   "before ordering. Per-sheet rows follow.")
                        st.divider()
                    for div, rows in analysis.group_by_division(items).items():
                        st.markdown(f"**{div}**")
                        for r in rows[:30]:
                            flag = "" if str(r.get("basis", "")).upper() == "LABELED" else " ⚠"
                            st.markdown(f"- {_qty(r.get('quantity'))} {r.get('unit', '')} — "
                                        f"{r.get('item', '')}{flag}")
                            st.caption(f"{r.get('material', '')} · {r.get('sheet', '')}")
                        if len(rows) > 30:
                            st.caption(f"+ {len(rows) - 30} more in {div} — all of them are "
                                       f"in the CSV.")
                    st.caption("⚠ = quantity calculated from dimensions, not read directly "
                               "off the drawing")
                    cols = ["division", "item", "quantity", "unit", "material", "sheet", "basis"]
                    df = pd.DataFrame(items)
                    for c in cols:
                        if c not in df.columns:
                            df[c] = ""
                    st.download_button("Download takeoff (.csv)",
                                       df[cols].to_csv(index=False).encode("utf-8"),
                                       f"Takeoff_{proj.get('number') or proj.get('name', 'project')}.csv",
                                       "text/csv", key="dl_takeoff")

        st.caption("Cost estimating lives in the Estimator tab on the main canvas.")

    # --------------------------------------------------------------- PLAN
    with tab_plan:
        _plan_tab(proj, file_bytes, scope, label_fn)


# ------------------------------------------------------------------ helpers

def _delete(pid, key, what, kind, session_key=None, match=None, note=""):
    """A Delete button that asks first. Returns True on the run the thing was
    deleted (the caller reruns). `what` finishes the sentence "Delete ...?"."""
    asking = st.session_state.get("_del_ask") == key
    if not asking:
        if st.button("Delete", key=f"del_{key}", help=f"Delete {what}. You'll be asked to confirm."):
            st.session_state["_del_ask"] = key
            st.rerun()
        return False
    st.warning(f"Delete {what}? This can't be undone." + (f" {note}" if note else ""))
    yes, no = st.columns(2)
    if no.button("Keep it", key=f"del_no_{key}", **compat.stretch()):
        st.session_state.pop("_del_ask", None)
        st.rerun()
    if yes.button("Yes, delete", key=f"del_yes_{key}", type="primary", **compat.stretch()):
        st.session_state.pop("_del_ask", None)
        gone, clean = projects.delete_artifacts(pid, kind, match)
        if session_key:
            st.session_state.pop(session_key, None)
        if not clean:
            st.session_state.setdefault("_del_msgs", []).append(
                "**Not fully deleted.** The saved copy could not be removed from the cloud, "
                "so it may come back. Check your connection and delete it again.")
        return True
    return False


def _history(pid):
    """Q&A history for the session, seeded from what's saved with the project
    so yesterday's answers are still there today."""
    if "qa_history" not in st.session_state:
        saved = [a.get("payload") for a in projects.list_artifacts(pid, "qa")[:8]]
        st.session_state.qa_history = [
            {"q": p.get("q", ""), "a": p.get("a", ""), "sheets": p.get("sheets", ""),
             "time": p.get("time", ""), "routed": p.get("routed", False),
             "evidence": p.get("evidence") or []}
            for p in reversed(saved) if isinstance(p, dict) and p.get("q")]
    return st.session_state.qa_history


def _evidence(turn, n):
    """The printed text an answer rests on, each a jump to that spot on the
    sheet. A quote that isn't actually on the sheet is the most useful thing
    this can show, so it is listed too -- marked as unconfirmed."""
    items = turn.get("evidence") or []
    if not items:
        return
    for i, e in enumerate(items):
        number = e["label"].split(" - ")[0][:10]
        if e.get("found"):
            if st.button(f"◎ {number} · {e['quote'][:26]}", key=f"ev_{n}_{i}",
                         help=f"Show “{e['quote']}” on {e['label']}"
                              + (f" (printed {e['matches']} times; this is the first)"
                                 if e.get("matches", 1) > 1 else ""),
                         **compat.stretch()):
                viewer.show_evidence(e)
                st.rerun()
        else:
            st.caption(f"⚠ “{e['quote'][:40]}” — not found in {number}'s text. "
                       f"Check this part of the answer by eye.")


_ACTIONS = [1.3, 0.8, 1.3]     # Draft RFI / Note / Dismiss, three across a 300px panel


def _fid(text):
    """A widget key that follows the finding, not its place in the list --
    so dismissing one doesn't hand its half-typed reason to the next."""
    return hashlib.md5(notes.key(text).encode("utf-8")).hexdigest()[:10]


def _box(label, key):
    """An expander that stays open while its label changes (the count in the
    label drops each time a finding is dismissed)."""
    try:
        return st.expander(label, expanded=False, key=key)
    except TypeError:                       # older Streamlit: no key
        return st.expander(label, expanded=False)


def _run_caption(payload, covered):
    bits = []
    if covered:
        bits.append(f"Run{covered}" + ("" if payload.get("complete", True) else " — INCOMPLETE"))
    taught = int(payload.get("taught") or 0)
    if taught:
        bits.append(f"told {taught} thing{'s' if taught != 1 else ''} you've corrected before")
    if bits:
        st.caption(" · ".join(bits))


def _note_button(pid, text, source, sheet, k, origin=None):
    if notes.has_origin(pid, origin or text):
        st.caption("✓ Noted")
    elif st.button("Note", key=f"mk_note_{k}", **compat.stretch(),
                   help="Put this on the job's Notes tab, where you can give it a due date "
                        "and tick it off."):
        _, status = notes.add(pid, text, source=source, sheet=sheet, origin=origin or text)
        _set_msgs("scan", _saved(status))
        st.rerun()


def _dismiss_button(pid, kind, finding, k):
    with st.popover("Dismiss", **compat.stretch(),
                    help="Take this off the list. Say why and later audits are told."):
        with st.form(f"dis_{k}", border=False):
            reason = st.text_area(
                "Why isn't this a problem?", height=110, key=f"dis_why_{k}",
                placeholder="The water heater goes in the basement on the slab, not on top "
                            "of the walk-in cooler.",
                help="Later audits of this job are given your words as a fact, so they "
                     "stop raising this and anything else that rests on the same mistake. "
                     "Leave it empty and the finding is only hidden.")
            everywhere = st.checkbox(
                "True on every job, not just this one", key=f"dis_all_{k}",
                help="Leave off for anything about this building. Turn on for a rule you "
                     "always work to, and audits on your other projects are told too.")
            if st.form_submit_button("Dismiss", type="primary"):
                status = notes.dismiss(pid, kind, finding, reason, everywhere)
                _set_msgs("scan", _saved(status))
                st.rerun()


def _dismissed(pid, kind, gone, field):
    """Dismissed findings stay one click away: a wrong dismissal would
    otherwise hide a real problem for good."""
    if not gone:
        return
    if not st.toggle(f"Show {len(gone)} dismissed", key=f"show_gone_{kind}"):
        return
    for f, lesson in gone:
        st.markdown(f"~~{str(f.get(field, ''))[:220]}~~")
        reason = str(lesson.get("reason", "")).strip()
        st.caption((f"You said: “{reason}”" if reason else "No reason given — hidden only.")
                   + (" · applies to every job" if lesson.get("everywhere") else ""))
        if st.button("Restore", key=f"restore_{lesson.get('id') or lesson.get('_id')}",
                     help="Put this back on the list and stop telling audits the reason."):
            if not notes.restore(pid, lesson):
                _set_msgs("scan", [("warning", "Restored here, but it could not be removed "
                                               "from the cloud and may be dismissed again "
                                               "next session.")])
            st.rerun()


def _lessons_box(pid):
    """Everything the audits are being told, in one place.

    A new audit that heeds a correction no longer lists the finding it came
    from -- so without this the correction would be invisible, and a wrong
    one could never be found and taken back.
    """
    rows = notes.lessons(pid)
    if not rows:
        return
    with _box(f"What you've taught the audits — {len(rows)}", "lessons_box"):
        st.caption("Each audit of this job is given these before it starts. Forget one "
                   "and its finding can come back.")
        for l in rows:
            reason = str(l.get("reason", "")).strip()
            st.markdown(f"“{reason}”" if reason else "*Dismissed without a reason — "
                                                     "audits are only told not to repeat it.*")
            where = "every job" if l.get("everywhere") else "this job"
            other = " · taught on another project" if l.get("project_id") != pid else ""
            st.caption(f"About: {str(l.get('issue', ''))[:150]} · {str(l.get('created', ''))[:10]}"
                       f" · applies to {where}{other}")
            if st.button("Forget", key=f"forget_{l.get('id') or l.get('_id')}",
                         help="Stop telling audits this, and put the finding back on the "
                              "list if it is in the current results."):
                if not notes.restore(pid, l):
                    _set_msgs("scan", [("warning", "Forgotten here, but it could not be removed "
                                                   "from the cloud and may be back next session.")])
                st.rerun()
            st.divider()


def _payload(pid, kind, session_key, list_key):
    """Latest result of a scan, as a dict. Older projects stored the bare
    list; wrap it so both read the same."""
    data = st.session_state.get(session_key)
    if data is None:
        data = projects.latest_payload(pid, kind)
    if data is None:
        return None
    if isinstance(data, list):
        return {list_key: data, "sheets": [], "complete": True}
    if isinstance(data, dict) and isinstance(data.get(list_key), list):
        return data
    return None


def _coverage(payload):
    sheets = payload.get("sheets") or []
    if not sheets:
        return ""
    if len(sheets) <= 3:
        return f" on {', '.join(sheets)}"
    return f" on {len(sheets)} sheets ({sheets[0]} … {sheets[-1]})"


# The schedule itself is kept by the Schedule tab (sp_schedule_panel); this
# panel only drafts one from the drawings and hands it over.
_current_plan = schedule_panel.current_plan
_store_plan = schedule_panel.store_plan


def _plan_label(plan):
    return schedule_panel.plan_label(plan, "AI draft")


def _plan_tab(proj, file_bytes, scope, label_fn):
    pid = proj["id"]
    plan = _current_plan(pid)

    st.markdown("**Timeline**")
    default_start = schedule.plan_start(plan) if plan and plan.get("start") \
        else datetime.now().date()
    if st.session_state.pop("_plan_sync", None) and plan:
        # The schedule was saved elsewhere (the Schedule tab): show ITS start
        # and calendar here, or this panel would offer to "re-date" it back.
        st.session_state.sched_start = default_start
        st.session_state.dc_calendar = plan.get("calendar") == schedule.CAL_DC
    if "sched_start" not in st.session_state:
        st.session_state.sched_start = default_start
        if plan:
            st.session_state.dc_calendar = plan.get("calendar") == schedule.CAL_DC
            if plan.get("target_weeks"):
                st.session_state.use_target = True
                st.session_state.target_weeks = int(plan["target_weeks"])
    start = st.date_input("Project start", key="sched_start", format="MM/DD/YYYY")

    dc_job = st.checkbox(
        "DC jobsite — use DOB no-construction holidays", key="dc_calendar",
        help="In DC, permitted construction is ILLEGAL on the DOB holiday list "
             "and no inspections can be booked. That list is longer than the "
             "usual crew holidays: it adds MLK, Presidents Day, Emancipation "
             "Day, Juneteenth, Indigenous Peoples' Day and Veterans Day, and "
             "drops the day after Thanksgiving.")
    cal = schedule.CAL_DC if dc_job else schedule.CAL_STANDARD
    with st.expander(f"Holidays in {start.year} · {schedule.CALENDAR_LABELS[cal]}",
                     expanded=False):
        for d, name in schedule.holidays_for_year(start.year, cal):
            weekend = " · weekend, no schedule impact" if d.weekday() >= 5 else ""
            st.caption(f"{d.strftime('%a %b %d')} — {name}{weekend}")
        if dc_job:
            st.caption("Source: dob.dc.gov/no-construction-holidays")

    use_target = st.checkbox("Work to a deadline", key="use_target",
                             help="Sequence the schedule toward a fixed duration. "
                                  "Leave off for an unconstrained timeline.")
    target_weeks = None
    if use_target:
        if "target_weeks" not in st.session_state:
            st.session_state.target_weeks = 12
        target_weeks = st.number_input(
            "Target duration (weeks)", min_value=1, max_value=260, step=1, key="target_weeks",
            help="Substantial completion within this many weeks of the start date.")
        hols = schedule.holiday_set(start.year, calendar=cal)
        finish_by = schedule.deadline_for(schedule.next_business_day(start, hols),
                                          int(target_weeks), hols)
        st.caption(f"Finish by {finish_by.strftime('%a %b %d, %Y')}")

    got = schedplan.facts(proj)
    with st.expander(f"What the drawings can't tell it · {len(got)} of {len(schedplan.QUESTIONS)} answered",
                     expanded=bool(st.session_state.get("_facts_open"))):
        st.caption("Answer what applies and leave the rest. The answers are kept with the job and given to the AI "
                   "every time it drafts a schedule, so the draft is of this job and not of a generic one.")
        with st.form(f"sched_facts_{pid}", border=False):
            new_facts = {}
            for key, question, choices, hint in schedplan.QUESTIONS:
                if choices:
                    new_facts[key] = st.selectbox(question, choices, index=choices.index(got[key]) if got.get(key) in choices else 0,
                                                  key=f"fact_{key}_{pid}")
                else:
                    new_facts[key] = st.text_area(question, value=got.get(key, ""), height=68, placeholder=hint,
                                                  key=f"fact_{key}_{pid}", max_chars=500)
            if st.form_submit_button("Save the answers"):
                projects.update_project(pid, sched_facts={k: " ".join(str(v).split()) for k, v in new_facts.items()})
                st.session_state["_facts_open"] = False
                _set_msgs("plan", [("success", "Answers saved. They go into the next draft.")])
                st.rerun()

    kept = schedule.kept_by_hand(plan)
    sure = True
    if kept:
        sure = st.checkbox("Replace the schedule this project is being run from",
                           key=f"plan_replace_{st.session_state.get('_sch_ver', 0)}",   # asked afresh each time
                           help="A new draft takes the place of the schedule you have been editing "
                                "and updating. That one stays under Schedule, Earlier versions.")
    if st.button("Generate Timeline", key="run_timeline", type="primary", disabled=not sure):
        if not scope:
            _set_msgs("plan", [("warning", "Choose sheets first.")])
        else:
            with st.spinner("Reading the notes on the drawings..."):
                read = schedplan.drawing_notes(file_bytes, scope, label_fn)
            extra = (schedplan.facts_text(proj) + schedplan.notes_text(read)
                     + scheddays.history_text(scheddays.history()) + schedplan.SCOPE_ASK + scheddays.QTY_ASK)
            text, report = schedule.generate_timeline(
                file_bytes, scope, start, target_weeks=target_weeks, label_fn=label_fn,
                calendar=cal, extra=extra)
            msgs = _warn(ai.report_messages(report))
            if not text:
                _set_msgs("plan", [("error", "**No timeline was generated.** Any earlier "
                                             "schedule below is unchanged.")] + msgs)
            else:
                with st.spinner("Computing dates..."):
                    tasks, notes, err = schedule.extract_tasks(text)
                if err is not None:
                    tasks = None
                    msgs.append(("warning",
                                 "The timeline was written, but turning it into dated tasks "
                                 "failed: " + ai.explain_error(ai.classify_error(err), err)
                                 + " Use **Build schedule from this timeline** below."))
                found_scope = []
                if tasks:
                    # Hold the draft against its own scope list and the sequence rules,
                    # and have what is wrong put right, before anyone sees it.
                    with st.spinner("Checking the draft and correcting it..."):
                        found_scope = schedplan.extract_scope(text)
                        tasks, fixed = schedplan.repair(tasks, start, cal, found_scope, jobtype.residential(proj))
                    notes = list(notes or []) + fixed
                    # Then lay it out the way a builder would: trades overlapped where
                    # the building allows, durations held to the usual. The draft as
                    # first written is saved first, so it is there under Earlier versions.
                    try:
                        paced, rep = schedpace.pace(tasks, start, cal, jobtype.residential(proj))
                    except Exception:
                        rep = {}
                    if rep.get("changes"):
                        first = schedule.build_plan(text, tasks, start, cal, target_weeks, notes)
                        first["scope"] = found_scope
                        _store_plan(pid, first, _plan_label(first) + " · as first drafted")
                        tasks = paced
                        notes = notes + [schedpace.note(rep)]
                        st.session_state["_pace_done"] = rep["changes"]
                if tasks:
                    # Quantities it could read go in beside any typed by hand, never over them.
                    try:
                        read_qty = scheddays.extract_quantities(text)
                        mine = scheddays.quantities(proj)
                        fresh = {k: v for k, v in read_qty.items() if k not in mine}
                        if fresh:
                            projects.update_project(pid, sched_qty={**mine, **fresh})
                            notes = list(notes or []) + [f"{len(fresh)} quantities were read from the drawings. Check them "
                                                         f"under Durations from quantities on the Schedule page before "
                                                         f"using the days they work out to."]
                    except Exception:
                        pass
                if read:
                    notes = list(notes or []) + ["Notes read from the drawings and followed: "
                                                 + ", ".join(name for _, name, _ in read[:6]) + "."]
                new_plan = schedule.build_plan(text, tasks, start, cal, target_weeks, notes)
                new_plan["scope"] = found_scope
                status = _store_plan(pid, new_plan, _plan_label(new_plan))
                _set_msgs("plan", msgs + _saved(status))
        st.rerun()

    _show_msgs("plan")

    if plan:
        _plan_view(proj, plan, start, cal)

    st.divider()
    st.markdown("**Two-Week Look-Ahead**")
    st.caption("What the schedule says should be happening over the next two weeks, "
               "checked against your latest photo review.")
    notes = st.text_area("Field notes (optional)", height=68, key="look_notes",
                         placeholder="Weather delay Tues-Wed, steel arriving Friday")

    if st.button("Build Look-Ahead", key="run_look", type="primary"):
        photo_review = projects.latest_payload(pid, "photo_review", "")
        if isinstance(photo_review, dict):
            photo_review = photo_review.get("text", "")
        if not (plan or photo_review):
            _set_msgs("look", [("warning", "Generate a timeline or analyze photos first.")])
        else:
            today = datetime.now().date()
            window = schedule.window_tasks(plan, today) if plan and plan.get("tasks") else None
            try:
                with st.spinner("Building look-ahead..."):
                    res = suggestions.two_week_lookahead(
                        photo_observations=photo_review, window=window,
                        schedule_text=(plan or {}).get("text", ""),
                        today_label=today.strftime("%A, %B %d, %Y"), extra_notes=notes)
                payload = {"text": res, "date": today.isoformat()}
                status = projects.save_artifact(pid, "lookahead", payload)
                st.session_state.last_lookahead = payload
                _set_msgs("look", _saved(status))
            except Exception as e:
                _set_msgs("look", [("error", "**Look-ahead failed.** "
                                    + ai.explain_error(ai.classify_error(e), e))])
        st.rerun()

    _show_msgs("look")
    look = st.session_state.get("last_lookahead") or projects.latest_payload(pid, "lookahead")
    if look:
        text = look.get("text", "") if isinstance(look, dict) else str(look)
        made = look.get("date", "") if isinstance(look, dict) else ""
        with st.expander("Look-ahead" + (f" · built {made}" if made else ""), expanded=True):
            st.markdown(text)
            st.download_button("Download (.md)", text.encode("utf-8"),
                               f"Lookahead_{made or 'latest'}.md", "text/markdown",
                               key="dl_look")
            if _delete(pid, "look", "this look-ahead", "lookahead", "last_lookahead"):
                st.rerun()


def _plan_view(proj, plan, start, cal):
    """The saved schedule: dates, verdict, Gantt. Everything here is computed
    from the plan's OWN start date and calendar -- not from the inputs above,
    which may have been changed since."""
    pid = proj["id"]
    p_start = schedule.plan_start(plan) if plan.get("start") else None
    p_cal = plan.get("calendar", schedule.CAL_STANDARD)

    if not plan.get("tasks"):
        with st.expander("Timeline", expanded=False):
            st.markdown(plan.get("text", ""))
        st.caption("This timeline has no dated tasks yet.")
        if st.button("Build schedule from this timeline", key="plan_extract"):
            with st.spinner("Computing dates..."):
                tasks, notes, err = schedule.extract_tasks(plan.get("text", ""))
            if err is not None or not tasks:
                why = ai.explain_error(ai.classify_error(err), err) if err is not None \
                    else "No tasks could be found in the timeline text."
                _set_msgs("plan", [("error", f"**Couldn't build the schedule.** {why}")])
            else:
                new_plan = schedule.build_plan(plan.get("text", ""), tasks, p_start or start,
                                               p_cal if p_start else cal,
                                               plan.get("target_weeks"), notes)
                _set_msgs("plan", _saved(_store_plan(pid, new_plan, _plan_label(new_plan))))
            st.rerun()
        return

    summary = schedule.duration_summary(p_start, plan["tasks"], p_cal,
                                        status=schedule.as_date(plan.get("status_date")))
    through = schedule.as_date(plan.get("status_date"))
    st.markdown(
        f'<div class="kv">Start <b>{summary["start"].strftime("%a %b %d, %Y")}</b><br>'
        f'Finish <b>{summary["finish"].strftime("%a %b %d, %Y")}</b><br>'
        f'{summary["work_days"]} working days · {summary["task_count"]} tasks · '
        f'{schedule.CALENDAR_LABELS[p_cal].split(" — ")[0]}'
        + (f'<br>Updated through <b>{through.strftime("%a %b %d")}</b>' if through else "")
        + '</div>', unsafe_allow_html=True)
    st.caption("To change tasks, record what actually started and finished, or bring in your own "
               "schedule, open the **Schedule** tab.")

    tgt = plan.get("target_weeks")
    if tgt:
        v = schedule.verdict(p_start, summary["finish"], tgt, p_cal)
        by = v["deadline"].strftime("%b %d")
        if v["fits"]:
            st.success(f"Meets the {tgt}-week target ({by}) with {v['days']} working "
                       f"day{'s' if v['days'] != 1 else ''} of float.")
        else:
            st.error(f"Runs **{v['days']} working day{'s' if v['days'] != 1 else ''} past** "
                     f"the {tgt}-week target ({by}). Check the timeline for a SCHEDULE "
                     f"FEASIBILITY note.")

    if str(plan.get("source") or "ai") == "ai":       # an import's notes are shown where it was imported
        for n in plan.get("notes") or []:
            st.warning(n)
    if summary["cycles"]:
        st.warning(f"{summary['cycles']} task(s) depend on each other in a loop; the link "
                   f"that closes each loop was ignored. Check those dates.")
    if summary["unlinked"] >= max(3, summary["task_count"] // 4):
        st.warning(f"{summary['unlinked']} tasks have no predecessor, so they all start on "
                   f"day one. If that isn't the intent, the finish date is optimistic.")

    # Start date or calendar changed above? Re-date without another AI call.
    if (start != p_start or cal != p_cal):
        st.caption("The start date or calendar above differs from this schedule's.")
        if st.button(f"Re-date to start {start.strftime('%b %d, %Y')}", key="plan_redate",
                     help="Keeps every task, duration and link; recalculates the dates for "
                          "the start date and holiday calendar set above. No AI call."):
            new_plan = schedule.revise(plan, start=start.isoformat(), calendar=cal)
            _set_msgs("plan", [("success", "Schedule re-dated.")]
                      + _saved(_store_plan(pid, new_plan, _plan_label(new_plan))))
            st.rerun()

    rows = schedule.scheduled(plan)
    with st.expander(f"Schedule — {len(rows)} tasks", expanded=False):
        st.dataframe(pd.DataFrame([{
            "#": t["wbs"], "Task": t["task"],
            "Start": t["start"].strftime("%m/%d/%y"), "Finish": t["end"].strftime("%m/%d/%y"),
            "Days": t["work_days"],
            "After": schedule.after_text(t),
        } for t in rows]), hide_index=True, **compat.stretch())
    if str(plan.get("text") or "").strip():
        with st.expander("Narrative", expanded=False):
            st.markdown(plan.get("text", ""))

    schedule_panel.gantt_download(proj, plan, "dl_gantt", primary=True)
