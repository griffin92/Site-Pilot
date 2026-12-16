"""Before the job starts: the checklist, who is building what, and the job on
one page.

  Checklist  the things that have to be true before the first truck arrives,
             each with whose it is and a date. Four of them are not ticked by
             hand: the program can see for itself whether the drawings have
             been reviewed, the questions answered, the logistics plan drawn
             and the existing conditions photographed.
  Buyout     every trade: what its scope is, who has it, where the contract
             stands, and what falls between it and the next trade.
  Job brief  one page put together from everything above and from the
             drawings review, to walk into the first meeting with.

The starting checklist is general practice for a house addition, not any
county's rule. What a county requires is in the Binder. Nothing here is AI;
the brief is assembled, not written.
"""
import re
from datetime import date, datetime, timedelta

import streamlit as st

import sp_compat as compat
import sp_review as review
import sp_ui as ui

VIEWS = ["Checklist", "Buyout", "Job brief"]
OWNERS = ["Superintendent", "Project manager", "Office", "Owner", "Architect", "Subcontractor"]
# (group, item, whose, counted by the program instead of ticked: key or "")
START_LIST = [
    ("Paperwork", "Building permit issued and posted on site", "Project manager", ""),
    ("Paperwork", "Approved (stamped) drawings on site, and they match the set in the Plan Room", "Superintendent", ""),
    ("Paperwork", "Land disturbance or erosion control permit, if the job needs one", "Project manager", ""),
    ("Paperwork", "Street or right-of-way permit for the dumpster and deliveries, if they sit off the lot", "Project manager", ""),
    ("Paperwork", "Insurance certificate on file from every subcontractor before they start", "Office", ""),
    ("Drawings", "Every sheet of the set reviewed", "Superintendent", "sheets"),
    ("Drawings", "Open questions answered or sent as RFIs", "Superintendent", "questions"),
    ("Drawings", "Long-lead items found and ordered (windows, trusses, steel, special-order doors)", "Project manager", ""),
    ("Drawings", "Special inspections and third-party testing arranged, where the structural notes call for them", "Project manager", ""),
    ("Utilities", "Utility locate called in, marks on the ground photographed", "Superintendent", ""),
    ("Utilities", "Water, sewer, gas and electric upgrades or relocations applied for", "Project manager", ""),
    ("Utilities", "Temporary power and water agreed (the house's own, or a temporary service)", "Superintendent", ""),
    ("Site", "Existing conditions photographed before anything is touched", "Superintendent", "existing"),
    ("Site", "Logistics plan drawn for the first phase", "Superintendent", "logistics"),
    ("Site", "Addition staked out by the surveyor", "Project manager", ""),
    ("Site", "Tree protection and erosion controls in, and inspected if an inspection is required", "Superintendent", ""),
    ("Site", "Fence and gates up; dumpster and portable toilet ordered", "Superintendent", ""),
    ("People", "Preconstruction meeting held with the owner", "Project manager", ""),
    ("People", "Owners walked through the logistics plan: where they come and go, what is off limits", "Superintendent", ""),
    ("People", "Neighbours told what is coming and who to call", "Superintendent", ""),
    ("People", "First-phase subcontractors given a start date and the site rules", "Superintendent", ""),
]
TRADES = ["Surveyor", "Demolition", "Excavation and sitework", "Concrete and foundations", "Waterproofing",
          "Framing", "Trusses and lumber supply", "Roofing", "Windows and exterior doors", "Siding and exterior trim",
          "Plumbing", "HVAC", "Electrical", "Insulation", "Drywall", "Interior trim and doors", "Cabinets and tops",
          "Tile", "Flooring", "Painting", "Gutters", "Landscaping and final grading"]
STAGES = ["Not started", "Out to bid", "Bids in", "Awarded", "Contract signed"]


def _say(level, text):
    st.session_state.setdefault("_pc_msgs", []).append((level, text))


def _d(value):
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


# --------------------------------------------------------------- checklist

def checklist(pid):
    got = review.record(pid).get("checklist")
    if got is None:
        return [{"group": g, "item": i, "who": w, "auto": a, "due": "", "done": False, "note": ""}
                for g, i, w, a in START_LIST]
    return [dict(r) for r in got]


def counted(proj, drawing_index):
    """What the program can see for itself: {key: (is it done, how it stands)}."""
    pid = proj["id"]
    out = {}
    done, going, total = review.progress(pid, drawing_index or {})
    out["sheets"] = (bool(total) and done == total, f"{done} of {total} reviewed" if total else "no drawings loaded")
    qs = review.questions(pid)
    still = sum(1 for q in qs if q.get("status") == "Open" and not q.get("rfi"))
    out["questions"] = (bool(qs) and still == 0, f"{still} still open" if qs else "none asked yet")
    try:
        import sp_logistics as logistics
        n = len(logistics.items(pid))
        first = logistics.phases(proj)[0] if logistics.phases(proj) else ""
        on_first = sum(1 for i in logistics.items(pid) if first in (i.get("phases") or []))
        out["logistics"] = (on_first >= 4, f"{on_first} item{'s' if on_first != 1 else ''} placed for {first.lower()}"
                            if n else "nothing placed yet")
    except Exception:
        out["logistics"] = (False, "")
    try:
        import sp_photowalk as photowalk
        taken, skipped, tot = photowalk.progress_for(proj, "existing")
        out["existing"] = (bool(tot) and taken + skipped >= tot and taken > 0,
                           f"{taken} of {tot} photographed" if taken or skipped else "walk not started")
    except Exception:
        out["existing"] = (False, "")
    return out


def standing(rows, auto, today):
    """Each row with how it stands: (row, done?, late?, soon?)."""
    out = []
    for r in rows:
        done = auto.get(r.get("auto"), (False, ""))[0] if r.get("auto") else bool(r.get("done"))
        due = _d(r.get("due"))
        out.append((r, done, bool(due and not done and due < today),
                    bool(due and not done and today <= due <= today + timedelta(days=7))))
    return out


def brief_lines(proj, drawing_index, today):
    """For the Today page: (lines that are late, lines coming due, anything started?)."""
    rows = review.record(proj["id"]).get("checklist")
    if rows is None:
        return [], [], False
    st_ = standing(rows, counted(proj, drawing_index), today)
    late = [f"{r['item'][:70]} — was due {_d(r['due']):%b} {_d(r['due']).day} ({r.get('who', '')})" for r, d, l, s in st_ if l]
    soon = [f"{r['item'][:70]} — due {_d(r['due']):%a} {_d(r['due']).day}" for r, d, l, s in st_ if s]
    return late, soon, True


def _checklist(proj, drawing_index):
    pid = proj["id"]
    today = datetime.now().date()
    rows = checklist(pid)
    started = review.record(pid).get("checklist") is not None
    auto = counted(proj, drawing_index)
    st_ = standing(rows, auto, today)
    n_done = sum(1 for _, d, _, _ in st_ if d)
    late = sum(1 for _, _, l, _ in st_ if l)
    st.progress(n_done / len(rows) if rows else 0.0,
                text=f"{n_done} of {len(rows)} done" + (f", {late} past its date" if late else ""))
    if not started:
        st.caption("A starting list for a house addition. Change it to match the job: reword, delete, add rows at "
                   "the bottom, give each a date. It is yours once you save it.")
    table = [{"Done": d, "Group": r.get("group", ""), "Item": r.get("item", ""), "Whose": r.get("who", OWNERS[0]),
              "Due": _d(r.get("due")), "Standing": (auto.get(r["auto"], (0, ""))[1] if r.get("auto") else
                                                     ("late" if l else "this week" if s else "")),
              "Note": r.get("note", "")} for r, d, l, s in st_]
    edited = st.data_editor(table, hide_index=True, num_rows="dynamic", **compat.stretch(), key="pc_list",
                            height=min(820, 80 + 35 * len(table)), disabled=["Standing"],
                            column_config={"Done": st.column_config.CheckboxColumn(width="small"),
                                           "Group": st.column_config.TextColumn(width="small", max_chars=30),
                                           "Item": st.column_config.TextColumn(width="large", max_chars=200, required=True),
                                           "Whose": st.column_config.SelectboxColumn(options=OWNERS),
                                           "Due": st.column_config.DateColumn(format="MMM D"),
                                           "Note": st.column_config.TextColumn(max_chars=200)})
    c1, c2 = st.columns([1, 3])
    if c1.button("Save the checklist", key="pc_list_save", type="primary", **compat.stretch()):
        by_item = {r.get("item"): r for r in rows}
        new = []
        for e in edited:
            item = " ".join(str(e.get("Item") or "").split())[:200]
            if not item:
                continue
            old = by_item.get(item, {})
            due = e.get("Due")
            new.append({"group": " ".join(str(e.get("Group") or "").split())[:30] or "Other", "item": item,
                        "who": e.get("Whose") if e.get("Whose") in OWNERS else OWNERS[0], "auto": old.get("auto", ""),
                        "due": due.isoformat() if hasattr(due, "isoformat") else (str(due)[:10] if due else ""),
                        "done": bool(e.get("Done")) and not old.get("auto"),
                        "note": " ".join(str(e.get("Note") or "").split())[:200]})
        review.save(pid, checklist=new)
        _say("success", f"Checklist saved: {len(new)} items.")
        st.rerun()
    c2.caption("Four rows are counted by the program and cannot be ticked by hand: sheets reviewed, questions "
               "answered, the logistics plan and the existing-conditions photographs. Items with a date show on "
               "Today when they are late or due this week.")


# ------------------------------------------------------------------ buyout

def buyout(pid):
    got = review.record(pid).get("buyout")
    if got is None:
        return [{"trade": t, "scope": "", "who": "", "stage": STAGES[0], "budget": None, "amount": None,
                 "need": "", "cert": False, "gaps": ""} for t in TRADES]
    return [dict(r) for r in got]


def need_dates(rows, tasks, lead_days=21):
    """A 'needed by' date for each trade that has none: three weeks before the
    first line of the schedule that names it. -> {trade: date}. Matching is by
    the trade's own words, so it is offered, not applied."""
    out = {}
    for r in rows:
        if r.get("need"):
            continue
        words = [w for w in re.findall(r"[a-z]{4,}", r["trade"].lower()) if w not in ("exterior", "interior", "final", "supply")]
        hits = [t for t in tasks if any(w[:6] in (str(t.get("trade", "")) + " " + str(t.get("task", ""))).lower() for w in words)]
        if hits:
            out[r["trade"]] = min(t["start"] for t in hits) - timedelta(days=lead_days)
    return out


def buyout_standing(rows, today):
    """(awarded count, of how many with a scope, budget total, awarded total, trades needed within 4 weeks and not awarded)."""
    live = [r for r in rows if r.get("stage") != STAGES[0] or r.get("who") or r.get("budget") or r.get("need")]
    won = [r for r in rows if r.get("stage") in STAGES[3:]]
    money = lambda rs, k: sum(float(r.get(k) or 0) for r in rs)
    urgent = [r for r in rows if r.get("stage") not in STAGES[3:] and _d(r.get("need"))
              and _d(r["need"]) <= today + timedelta(days=28)]
    return len(won), len(live), money(rows, "budget"), money(won, "amount"), urgent


def _buyout(proj):
    pid = proj["id"]
    today = datetime.now().date()
    rows = buyout(pid)
    started = review.record(pid).get("buyout") is not None
    won, live, budget, awarded, urgent = buyout_standing(rows, today)
    if started:
        c = st.columns(4)
        c[0].metric("Awarded", f"{won} of {live}")
        c[1].metric("Budget", f"${budget:,.0f}" if budget else "—")
        c[2].metric("Awarded so far", f"${awarded:,.0f}" if awarded else "—")
        c[3].metric("Needed within 4 weeks", len(urgent))
        if urgent:
            st.warning("**Not awarded and needed soon:** " + "; ".join(
                f"{r['trade']} (by {_d(r['need']):%b} {_d(r['need']).day})" for r in urgent))
    else:
        st.caption("A starting list of trades for a house addition. Delete the ones this job doesn't have and add "
                   "what it does. \"Falls between\" is for what neither this trade nor the next one has priced: "
                   "who patches the roof at the tie-in, who backfills the plumber's trench.")
    table = [{"Trade": r["trade"], "Scope": r.get("scope", ""), "Who": r.get("who", ""), "Stage": r.get("stage", STAGES[0]),
              "Budget": r.get("budget"), "Amount": r.get("amount"), "Needed by": _d(r.get("need")),
              "Insurance": bool(r.get("cert")), "Falls between": r.get("gaps", "")} for r in rows]
    edited = st.data_editor(table, hide_index=True, num_rows="dynamic", **compat.stretch(), key="pc_buy",
                            height=min(860, 80 + 35 * len(table)),
                            column_config={"Trade": st.column_config.TextColumn(required=True, max_chars=60),
                                           "Scope": st.column_config.TextColumn(width="medium", max_chars=300),
                                           "Who": st.column_config.TextColumn(max_chars=80),
                                           "Stage": st.column_config.SelectboxColumn(options=STAGES, required=True),
                                           "Budget": st.column_config.NumberColumn(format="$%d", min_value=0),
                                           "Amount": st.column_config.NumberColumn(format="$%d", min_value=0),
                                           "Needed by": st.column_config.DateColumn(format="MMM D"),
                                           "Insurance": st.column_config.CheckboxColumn(width="small"),
                                           "Falls between": st.column_config.TextColumn(width="medium", max_chars=300)})
    c1, c2, c3 = st.columns([1, 1.4, 2])
    if c1.button("Save the buyout", key="pc_buy_save", type="primary", **compat.stretch()):
        new = []
        for e in edited:
            trade = " ".join(str(e.get("Trade") or "").split())[:60]
            if not trade:
                continue
            need = e.get("Needed by")
            num = lambda v: (float(v) if v not in (None, "") and float(v) == float(v) else None)
            new.append({"trade": trade, "scope": " ".join(str(e.get("Scope") or "").split())[:300],
                        "who": " ".join(str(e.get("Who") or "").split())[:80],
                        "stage": e.get("Stage") if e.get("Stage") in STAGES else STAGES[0],
                        "budget": num(e.get("Budget")), "amount": num(e.get("Amount")),
                        "need": need.isoformat() if hasattr(need, "isoformat") else (str(need)[:10] if need else ""),
                        "cert": bool(e.get("Insurance")), "gaps": " ".join(str(e.get("Falls between") or "").split())[:300]})
        review.save(pid, buyout=new)
        _say("success", f"Buyout saved: {len(new)} trades.")
        st.rerun()
    tasks = _schedule_rows(pid, today)
    offer = need_dates(rows, tasks) if tasks else {}
    if offer and c2.button(f"Fill {len(offer)} \"needed by\" dates from the schedule", key="pc_buy_need", **compat.stretch(),
                           help="Three weeks before the first schedule line that names the trade. Only trades "
                                "with no date are filled; check them, the match is by the trade's name."):
        for r in rows:
            if r["trade"] in offer:
                r["need"] = offer[r["trade"]].isoformat()
        review.save(pid, buyout=rows)
        _say("success", f"Filled {len(offer)} dates from the schedule: " + ", ".join(sorted(offer)) + ". Check them.")
        st.rerun()


def _schedule_rows(pid, today):
    try:
        import sp_schedule_panel as schedule_panel
        found = (schedule_panel.brief(pid, today) or {}).get("found")
        return (found or {}).get("rows") or []
    except Exception:
        return []


# --------------------------------------------------------------- job brief

def job_brief(proj, drawing_index, today):
    """The job on one page, as plain text. Assembled from what is on record; nothing is written by AI."""
    pid = proj["id"]
    rec = review.record(pid)
    L = [f"JOB BRIEF - {proj.get('name', '')}", f"As of {today:%B %d, %Y}", ""]
    for label, key in (("Location", "location"), ("Client", "client"), ("Project number", "number")):
        if proj.get(key):
            L.append(f"{label}: {proj[key]}")
    done, going, total = review.progress(pid, drawing_index or {})
    L += ["", "DRAWINGS", f"  {total} sheets. {done} reviewed, {going} in review, {total - done - going} not started."]
    rows = _schedule_rows(pid, today)
    if rows:
        start, finish = min(t["start"] for t in rows), max(t["end"] for t in rows)
        L += ["", "SCHEDULE", f"  {start:%b %d, %Y} to {finish:%b %d, %Y}: about {max(1, round((finish - start).days / 7))} weeks, "
                              f"{len(rows)} lines."]
        first = [t for t in rows if t["start"] <= max(start, today) + timedelta(days=30) and t["end"] >= today][:14]
        if first:
            L.append("  The next 30 days:")
            L += [f"    {t['start']:%b %d} - {t['end']:%b %d}  {t['task'][:70]}" for t in first]
    facts = [f for f in rec.get("facts") or [] if f.get("ok")]
    if facts:
        L += ["", f"WHAT THE DRAWINGS SAY ({len(facts)} confirmed facts)"]
        for topic in review.TOPICS:
            mine = [f for f in facts if f.get("topic") == topic]
            if mine:
                L.append(f"  {topic}")
                L += [f"    - {f['fact']} [{review.short(f.get('sheet')) or 'no sheet'}]" for f in mine[:8]]
                if len(mine) > 8:
                    L.append(f"    ... and {len(mine) - 8} more")
    qs = [q for q in review.questions(pid) if q.get("status") == "Open"]
    if qs:
        L += ["", f"OPEN QUESTIONS ({len(qs)})"]
        for who in review.ASK:
            mine = [q for q in qs if q.get("who") == who]
            if mine:
                L.append(f"  For the {who.lower()}:" if not who.startswith("Myself") else "  To look up:")
                L += [f"    Q{q['n']} [{review.short(q.get('sheet')) or '-'}] {q['text'][:150]}" for q in mine[:12]]
    found = [f for f in rec.get("findings") or [] if f.get("state") == "open"]
    risks = []
    if found:
        miss = sum(1 for f in found if f.get("kind") == "missing")
        risks.append(f"{len(found)} thing{'s' if len(found) != 1 else ''} in the drawings still to look at"
                     + (f", {miss} of them sheets referred to and not in the set" if miss else "") + ".")
    try:
        import sp_schedplan as schedplan
        f = schedplan.facts(proj) or {}
        if str(f.get("occupied") or "").lower().startswith("yes"):
            risks.append("The house is lived in during the work" + (f" ({f.get('who')})" if f.get("who") else "") + ".")
    except Exception:
        pass
    b_rows = rec.get("buyout")
    if b_rows is not None:
        won, live, budget, awarded, urgent = buyout_standing(b_rows, today)
        if urgent:
            risks.append("Not awarded and needed within four weeks: " + ", ".join(r["trade"] for r in urgent) + ".")
    c_rows = rec.get("checklist")
    if c_rows is not None:
        st_ = standing(c_rows, counted(proj, drawing_index), today)
        late = [r["item"] for r, d, l, s in st_ if l]
        if late:
            risks.append(f"{len(late)} preconstruction item{'s' if len(late) != 1 else ''} past its date: "
                         + "; ".join(i[:60] for i in late[:4]) + ".")
    if risks:
        L += ["", "WHAT COULD HURT"] + [f"  - {r}" for r in risks]
    if c_rows is not None:
        todo = [(r, l) for r, d, l, s in st_ if not d]
        L += ["", f"BEFORE THE JOB STARTS ({sum(1 for _, d, _, _ in st_ if d)} of {len(st_)} done)"]
        L += [f"  [ ] {r['item'][:90]}" + (f"  (due {_d(r['due']):%b %d})" if _d(r.get("due")) else "")
              + ("  LATE" if l else "") for r, l in todo[:24]]
    if b_rows is not None and live:
        L += ["", f"BUYOUT ({won} of {live} awarded)"]
        L += [f"  {r['trade']}: {r.get('stage')}" + (f", {r['who']}" if r.get("who") else "")
              + (f". Falls between: {r['gaps']}" if r.get("gaps") else "")
              for r in b_rows if r.get("stage") != STAGES[0] or r.get("who") or r.get("gaps")]
    return "\n".join(L)


def _brief(proj, drawing_index):
    text = job_brief(proj, drawing_index, datetime.now().date())
    c1, c2 = st.columns([1, 3])
    c1.download_button("Download (text)", text.encode("utf-8"), file_name="job-brief.txt", mime="text/plain",
                       key="pc_brief_dl", **compat.stretch())
    c2.caption("Put together from what is on record: confirmed facts, open questions, the schedule, the checklist "
               "and the buyout. A section with nothing on record is left out, so it fills in as the review goes.")
    st.text(text)


def render(proj, drawing_index):
    ui.title("Precon", "What has to be true before the first truck arrives, who is building what, and the job on "
                       "one page.", modern="Preconstruction")
    for level, text in st.session_state.pop("_pc_msgs", []):
        getattr(st, level, st.info)(text)
    view = st.radio("View", VIEWS, horizontal=True, key="pc_view", label_visibility="collapsed")
    if view == "Checklist":
        _checklist(proj, drawing_index)
    elif view == "Buyout":
        _buyout(proj)
    else:
        _brief(proj, drawing_index)
