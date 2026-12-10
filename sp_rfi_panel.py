"""RFI generation UI.

Three deliberate steps, because this document goes to the design team under
your name:
  1. NOTES    -- say it the way you'd say it in the field
  2. REVIEW   -- the AI's formal draft, every field editable
  3. ISSUE    -- assigns the number, logs it, and produces the PDF

The number is assigned at ISSUE, not at draft. Numbering drafts meant every
abandoned draft left a hole in the log, and a gap in RFI numbers is exactly
what gets questioned at closeout.
"""
import json
import re
from datetime import datetime, timedelta

import pandas as pd
import streamlit as st

import sp_ui as ui

import sp_compat as compat
import sp_jobtype as jobtype
import sp_plan as plans
import sp_firebase as firebase
import sp_projects as projects
import sp_rfi as rfi_engine
import sp_viewer as viewer
from sp_config import COL_RFIS

DRAFT_FIELDS = ("subject", "background", "question", "impact", "suggested_resolution")


def _rfis(pid):
    """Issued RFIs, newest first. Fetched once per session."""
    store = st.session_state.setdefault("_rfi_list", {})
    if pid not in store:
        remote = firebase.doc_list(COL_RFIS, where=("project_id", "==", pid), limit=1000) \
            if firebase.is_live() else []
        seen = {r.get("number") for r in remote}
        local = [r for r in st.session_state.get("_session_rfis", {}).get(pid, [])
                 if r.get("number") not in seen]
        store[pid] = remote + local
    return sorted(store[pid], key=lambda r: int(r.get("number") or 0), reverse=True)


def _issue(pid, record):
    """Log the RFI and claim its number. Returns the save status."""
    ok = firebase.doc_set(COL_RFIS, f"{pid}_{record['number']}", record)
    if not ok:
        st.session_state.setdefault("_session_rfis", {}).setdefault(pid, []).append(record)
    _rfis(pid)                                  # make sure the list is loaded
    st.session_state["_rfi_list"][pid].append(record)
    projects.claim_rfi_number(pid, record["number"])
    return "cloud" if ok else ("lost" if firebase.is_live() else "session")


@st.cache_data(show_spinner=False, max_entries=40)
def _pdf(record_json, project_json):
    r = json.loads(record_json)
    return rfi_engine.build_pdf(r, json.loads(project_json), r.get("recipient", {}),
                                r.get("company", ""))


def _pdf_for(record, proj):
    slim = {k: proj.get(k, "") for k in ("name", "number", "location")}
    return _pdf(json.dumps(record, sort_keys=True, default=str),
                json.dumps(slim, sort_keys=True))


def _filename(record, proj):
    return f"RFI_{int(record['number']):03d}_{proj.get('number') or proj.get('name', 'project')}.pdf"


PRIORITY_FOR = {"critical": ("Urgent", 3), "high": ("High", 5)}     # severity -> (priority, days)


def rfi_for_issue(pid, issue):
    """The RFI already issued for an audit finding, if there is one."""
    for r in _rfis(pid):
        if (r.get("source") or {}).get("issue") == issue:
            return r
    return None


def start_from_finding(proj, finding, drawing_index):
    """Turn one clash-audit finding into an RFI draft, ready for review.

    The audit already says what is wrong, where, and what it costs if nobody
    asks -- that is an RFI's question, references and impact. This drafts it
    and opens the review step; nothing is issued or numbered until you say so.
    """
    pid = proj["id"]
    issue, impact = str(finding.get("issue", "")).strip(), str(finding.get("impact", "")).strip()
    cited = {viewer._norm(t) for t in
             re.findall(r"[A-Za-z]{1,3}[-.]?\d[0-9A-Za-z.\-]*", str(finding.get("sheets", "")))}
    sheets = [str(name) for _, name in sorted(drawing_index.items(), key=lambda kv: int(kv[0]))
              if viewer.sheet_number(name) and viewer.sheet_number(name) in cited]
    sheet_text = ", ".join(dict.fromkeys(sheets)) or str(finding.get("sheets", ""))
    recipient = dict((_rfis(pid) or [{}])[0].get("recipient", {}))      # same architect as last time
    priority, days = PRIORITY_FOR.get(str(finding.get("severity", "")).lower(), ("Normal", 7))

    drafted = rfi_engine.draft(
        proj, recipient, "", f"Found on a coordination review of the drawings: {issue}",
        sheets=sheet_text, impact_notes=impact)
    fallback = drafted.pop("_fallback", None)
    drafted.update({"due": (datetime.now() + timedelta(days=days)).strftime("%B %d, %Y"),
                    "priority": priority, "sheets": sheet_text, "spec_section": "",
                    "recipient": recipient,
                    "source": {"kind": "clash", "issue": issue,
                               "category": finding.get("category", "")}})
    st.session_state.rfi_draft = drafted
    st.session_state.pop("rfi_issued", None)
    st.session_state._goto_tab = "RFIs"
    st.session_state.rfi_msg = ("warning", f"**AI drafting failed** — the finding itself is "
                                           f"loaded below to edit. {fallback}") if fallback else (
        "info", "Drafted from the clash audit. **Read it, add who it goes to, then issue it.** "
                "Nothing has been numbered or logged yet.")


def render(proj, drawing_index):
    pid = proj["id"]
    ui.title("Request for Information", modern="RFIs")

    msg = st.session_state.pop("rfi_msg", None)
    if msg:
        getattr(st, msg[0])(msg[1])

    issued = st.session_state.get("rfi_issued")
    draft = st.session_state.get("rfi_draft")

    if issued:
        _issued_card(issued, proj)
    elif draft:
        _review(pid, proj, draft)
    else:
        _notes_form(pid, proj, drawing_index)

    _log(pid, proj)


# ------------------------------------------------------------------ step 1

def _notes_form(pid, proj, drawing_index):
    ui.about("Enter it the way you'd say it in the field. The draft comes back in formal "
             "RFI language for you to review before anything is issued.")
    last = (_rfis(pid) or [{}])[0].get("recipient", {})      # same architect as last time
    seed = st.session_state.get("_rfi_seed") or {}           # started from a markup in the Plan Room
    if seed:
        c1, c2 = st.columns([6, 1], vertical_alignment="center")
        c1.info(f"Started from a markup on **{seed.get('sheet', '')}**. The note and the sheet are "
                f"filled in below. To send the marked-up sheet with it, use Export PDF in the Plan "
                f"Room's Markup tool.")
        if c2.button("Clear", key="rfi_seed_clear", **compat.stretch()):
            st.session_state.pop("_rfi_seed", None)
            st.rerun()

    with ui.adder("Write a new RFI", empty=not _rfis(pid) or bool(seed)):
        with st.form("rfi_form"):
            st.markdown('<div class="module-tag">Recipient</div>', unsafe_allow_html=True)
            c1, c2, c3 = st.columns(3)
            with c1:
                to_name = st.text_input("To (name)", value=last.get("name", ""),
                                        placeholder="Jane Doe, AIA")
            with c2:
                to_company = st.text_input("Company", value=last.get("company", ""),
                                           placeholder="Doe Architecture")
            with c3:
                to_email = st.text_input("Email", value=last.get("email", ""),
                                         placeholder="jane@doearch.com")

            c4, c5, c6 = st.columns(3)
            with c4:
                from_name = st.text_input("From (you)", value=last.get("from_name", ""),
                                          placeholder="Your name")
            with c5:
                priority = st.selectbox("Priority", ["Normal", "High", "Urgent"])
            with c6:
                due = st.date_input("Response needed by", format="MM/DD/YYYY",
                                    value=(datetime.now() + timedelta(days=7)).date())

            st.markdown('<div class="module-tag">The Question</div>', unsafe_allow_html=True)
            subject = st.text_input("Subject (optional — AI will refine)" if plans.has_ai() else "Subject",
                                    placeholder=jobtype.example("rfi_subject"))
            notes = st.text_area(
                "What's the issue? Write it however you'd say it out loud.", height=120,
                value=seed.get("notes", ""),
                placeholder=jobtype.example("rfi_notes"))

            sheet_opts = [str(drawing_index[k]) for k in sorted(drawing_index, key=lambda x: int(x))]
            sheet_opts = list(dict.fromkeys(sheet_opts))
            c7, c8 = st.columns(2)
            with c7:
                sheets = st.multiselect("Drawing references", sheet_opts,
                                        default=[s for s in [seed.get("sheet")] if s in sheet_opts])
            with c8:
                spec = st.text_input("Spec section (optional)", placeholder="11 40 00")

            c9, c10 = st.columns(2)
            with c9:
                impact = st.text_area("Schedule/cost impact (optional)", height=68,
                                      placeholder=jobtype.example("rfi_impact"))
            with c10:
                suggested = st.text_area("Your suggested fix (optional)", height=68,
                                         placeholder=jobtype.example("rfi_fix"))

            submitted = st.form_submit_button("Draft RFI" if plans.has_ai() else "Review RFI",
                                              type="primary")

    if submitted:
        if not notes.strip():
            st.warning("Describe the issue before drafting.")
            return
        st.session_state.pop("_rfi_seed", None)
        recipient = {"name": to_name.strip(), "company": to_company.strip(),
                     "email": to_email.strip(), "from_name": from_name.strip()}
        with st.spinner("Drafting..."):
            drafted = rfi_engine.draft(proj, recipient, subject, notes.strip(),
                                       sheets=", ".join(sheets), spec_section=spec,
                                       impact_notes=impact, suggested=suggested)
        fallback = drafted.pop("_fallback", None)
        drafted.update({"due": due.strftime("%B %d, %Y"), "priority": priority,
                        "sheets": ", ".join(sheets), "spec_section": spec.strip(),
                        "recipient": recipient})
        st.session_state.rfi_draft = drafted
        if fallback:
            st.session_state.rfi_msg = ("warning", f"**AI drafting failed** — your own notes "
                                                   f"are loaded below to edit. {fallback}")
        st.rerun()


# ------------------------------------------------------------------ step 2

def _review(pid, proj, draft):
    number = projects.peek_rfi_number(pid)
    st.markdown(f'<div class="ref-header">Review draft — will be issued as RFI #{number}</div>',
                unsafe_allow_html=True)
    recip = draft.get("recipient", {})
    st.caption(f"{draft.get('priority', 'Normal')} priority · response by {draft.get('due', '')}"
               + (f" · {draft['sheets']}" if draft.get("sheets") else "")
               + (" · from the clash audit" if draft.get("source") else ""))

    # A form, so the text you issue is exactly the text on screen. Without it
    # a last edit could still be in flight when the button was pressed.
    with st.form("rfi_review"):
        r1, r2, r3, r4 = st.columns(4)
        to_name = r1.text_input("To (name)", value=recip.get("name", ""), placeholder="Jane Doe, AIA")
        to_company = r2.text_input("Company", value=recip.get("company", ""))
        to_email = r3.text_input("Email", value=recip.get("email", ""))
        from_name = r4.text_input("From (you)", value=recip.get("from_name", ""))
        subject = st.text_input("Subject", value=draft.get("subject", ""))
        background = st.text_area("Background", value=draft.get("background", ""), height=70)
        question = st.text_area("Information requested", value=draft.get("question", ""),
                                height=150)
        impact = st.text_area("Schedule / cost impact", value=draft.get("impact", ""), height=70)
        resolution = st.text_area("Suggested resolution",
                                  value=draft.get("suggested_resolution", ""), height=70)
        company = st.text_input("Your company (on the letterhead)",
                                value=projects.company(proj))
        c_a, c_b, _ = st.columns([1.3, 1, 2.2])
        go = c_a.form_submit_button(f"Issue RFI #{number}", type="primary")
        drop = c_b.form_submit_button("Discard draft")

    if drop:
        st.session_state.pop("rfi_draft", None)
        st.rerun()
    if go:
        if not question.strip():
            st.warning("The RFI needs a question before it can be issued.")
            return
        if not to_name.strip():
            st.warning("Add who the RFI goes to before issuing it.")
            return
        recip = {"name": to_name.strip(), "company": to_company.strip(),
                 "email": to_email.strip(), "from_name": from_name.strip()}
        record = {
            "project_id": pid, "number": number,
            "subject": subject.strip(), "background": background.strip(),
            "question": question.strip(), "impact": impact.strip(),
            "suggested_resolution": resolution.strip(),
            "date": datetime.now().strftime("%B %d, %Y"),
            "due": draft.get("due", ""), "priority": draft.get("priority", "Normal"),
            "sheets": draft.get("sheets", ""), "spec_section": draft.get("spec_section", ""),
            "recipient": recip, "company": company.strip(), "source": draft.get("source"),
            "to_name": recip.get("name", ""), "to_company": recip.get("company", ""),
            "created": datetime.now().isoformat(),
        }
        try:
            _pdf_for(record, proj)              # prove the PDF builds BEFORE numbering it
        except Exception as e:
            st.error(f"The PDF couldn't be built, so nothing was issued: {e}")
            return
        status = _issue(pid, record)
        st.session_state.rfi_company = company.strip()
        if company.strip() and company.strip() != proj.get("company"):
            projects.update_project(pid, company=company.strip())
        st.session_state.rfi_issued = record
        st.session_state.pop("rfi_draft", None)
        note = projects.save_note(status)
        if note:
            st.session_state.rfi_msg = ("warning", note)
        st.rerun()


# ------------------------------------------------------------------ step 3

def _issued_card(record, proj):
    with st.container(border=True, key="spcard_rfi_issued"):
        st.success(f"**RFI #{record['number']} issued and logged** — {record.get('subject', '')}")
        c1, c2, _ = st.columns([1.4, 1, 2.2])
        with c1:
            st.download_button(f"Download RFI #{record['number']} (PDF)",
                               _pdf_for(record, proj), _filename(record, proj),
                               "application/pdf", key="rfi_dl_new", type="primary",
                               **compat.stretch())
        with c2:
            if st.button("Start another", key="rfi_another", **compat.stretch()):
                st.session_state.pop("rfi_issued", None)
                st.rerun()


# --------------------------------------------------------------------- log

STATUSES = ["Open", "Answered", "Closed"]


def _date(text):
    """RFI dates are stored the way they print ('December 06, 2026')."""
    for fmt in ("%B %d, %Y", "%Y-%m-%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(str(text).strip()[:20], fmt).date()
        except (TypeError, ValueError):
            continue
    return None


def _standing(r, today):
    """Status plus the two numbers a log is read for: how long it has been
    out, and whether the answer is late. The clock stops when it's answered."""
    status = r.get("status") if r.get("status") in STATUSES else "Open"
    issued = _date(r.get("date")) or _date(str(r.get("created", ""))[:10])
    due = _date(r.get("due"))
    end = (_date(r.get("answered")) or today) if status != "Open" else today
    days = max(0, (end - issued).days) if issued else None
    late = 0
    if status == "Open" and due and today > due:
        late = (today - due).days
    return status, days, late


def _log(pid, proj):
    past = _rfis(pid)
    if not past:
        return
    today = datetime.now().date()
    st.divider()
    st.markdown('<div class="module-tag">RFI Log</div>', unsafe_allow_html=True)

    table, n_open, n_late, turnaround = [], 0, 0, []
    for r in past:
        status, days, late = _standing(r, today)
        n_open += status == "Open"
        n_late += bool(late)
        if status != "Open" and days is not None:
            turnaround.append(days)
        table.append({
            "#": r.get("number"), "Status": f"OVERDUE {late}d" if late else status,
            "Subject": r.get("subject", ""), "To": r.get("to_name", ""),
            "Issued": r.get("date", ""), "Response by": r.get("due", ""),
            "Days out": days, "Priority": r.get("priority", ""),
            "Sheets": r.get("sheets", ""),
            "Response": str(r.get("response") or "")[:300],
        })
    bits = [f"**{n_open} open**"]
    if n_late:
        bits.append(f"**{n_late} overdue**")
    bits.append(f"{len(past) - n_open} answered or closed")
    if turnaround:
        bits.append(f"average {sum(turnaround) / len(turnaround):.0f} days to answer")
    (st.warning if n_late else st.caption)(" · ".join(bits))

    df = pd.DataFrame(table)
    st.dataframe(df, hide_index=True, **compat.stretch(),
                 column_config={"Response": st.column_config.TextColumn(width="medium")})

    labels = {f"RFI #{r.get('number')} — {str(r.get('subject', ''))[:48]}": r for r in past}
    c1, c2, c3 = st.columns([2, 1, 1], vertical_alignment="bottom")
    with c1:
        pick = st.selectbox("RFI", list(labels), label_visibility="collapsed", key="rfi_pick")
    chosen = labels[pick]
    with c2:
        if chosen.get("question") is None or "recipient" not in chosen:
            st.caption("Issued before full copies were kept — no PDF.")
        else:
            try:
                st.download_button("Download PDF", _pdf_for(chosen, proj),
                                   _filename(chosen, proj), "application/pdf",
                                   key="rfi_dl_old", **compat.stretch())
            except Exception as e:
                st.caption(f"Couldn't rebuild this PDF: {e}")
    with c3:
        st.download_button(
            "Download log (.csv)", df.to_csv(index=False).encode("utf-8"),
            f"RFI_Log_{proj.get('number') or proj.get('name', 'project')}.csv", "text/csv",
            key="rfi_log_csv", **compat.stretch())

    status, days, late = _standing(chosen, today)
    num = chosen.get("number")
    with st.expander(f"Update RFI #{num} — {status}"
                     + (f", {late} days overdue" if late else ""), expanded=False):
        with st.form(f"rfi_update_{num}", border=False):
            u1, u2, u3 = st.columns(3)
            new_status = u1.selectbox("Status", STATUSES, index=STATUSES.index(status))
            answered = u2.date_input("Date answered", format="MM/DD/YYYY",
                                     value=_date(chosen.get("answered")) or today)
            by = u3.text_input("Responded by", value=chosen.get("responded_by", "")
                               or chosen.get("to_name", ""))
            response = st.text_area("Response received", height=110,
                                    value=chosen.get("response", ""),
                                    placeholder="Paste or summarise the design team's answer. "
                                                "It prints on the RFI's PDF.")
            if st.form_submit_button("Save", type="primary"):
                if new_status != "Open" and not response.strip():
                    st.warning("Record the response before marking it answered — an RFI "
                               "closed with no answer on file is no use at closeout.")
                else:
                    fields = {"status": new_status, "response": response.strip(),
                              "responded_by": by.strip() if new_status != "Open" else "",
                              "answered": answered.strftime("%B %d, %Y")
                              if new_status != "Open" else ""}
                    chosen.update(fields)             # the session's copy
                    ok = firebase.doc_set(COL_RFIS, f"{pid}_{num}", fields)
                    if not ok and firebase.is_live():
                        st.session_state.rfi_msg = ("warning", projects.save_note("lost"))
                    else:
                        st.session_state.rfi_msg = ("success", f"RFI #{num} updated — "
                                                               f"{new_status}.")
                    st.rerun()
