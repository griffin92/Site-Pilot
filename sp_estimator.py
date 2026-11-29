"""Estimator UI.

The editable unit-cost grid is the point of this screen. The AI's numbers are
a starting point, not an answer -- you overwrite them with your real
subcontractor pricing and the totals recompute in Python instantly.

HOW THE GRID HOLDS ITS STATE (this is subtle, and getting it wrong loses
work): Streamlit's data editor stores your edits as changes ON TOP OF the
table it was given. So the base table (`est_lines`) must not change while you
are editing, and whenever the app itself replaces the rows -- generate, load,
seed, measurements sent over -- the editor gets a fresh key (`est_ver`) so
old edits aren't replayed onto new rows. The latest edited result is kept in
`est_current`, which is what any such replacement starts from.
"""
from datetime import datetime

import pandas as pd
import streamlit as st

import sp_projects as projects
import sp_compat as compat
import sp_estimate as estimate

COLS = ["division", "item", "quantity", "unit", "unit_cost", "confidence", "sheet", "basis",
        "_mid"]
NUMERIC = ("quantity", "unit_cost")


def _to_df(lines):
    df = pd.DataFrame(lines)
    for c in COLS:
        if c not in df.columns:
            df[c] = 0.0 if c in NUMERIC else ""
    for c in NUMERIC:
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0.0)
    for c in COLS:
        if c not in NUMERIC:
            df[c] = df[c].fillna("").astype(str)
    return df[COLS].reset_index(drop=True)


def _money(v):
    return f"${v:,.0f}"


def _replace_lines(lines, warnings=None, region=None, markups=None):
    """Swap the estimate's rows from code. Bumps the editor key so edits made
    against the old rows aren't applied to the new ones."""
    st.session_state.est_lines = lines
    st.session_state.est_ver = st.session_state.get("est_ver", 0) + 1
    st.session_state.pop("est_current", None)
    st.session_state.est_warnings = list(warnings or [])
    # These widgets are drawn further down the page, so their saved values
    # can still be set here.
    if region in estimate.REGIONS:
        st.session_state.est_region_sel = region
    for key, name in (("mk_gc", "general_conditions"), ("mk_oh", "overhead"),
                      ("mk_pr", "profit"), ("mk_ct", "contingency")):
        if markups and name in markups:
            try:
                st.session_state[key] = min(40.0, max(0.0, float(markups[name])))
            except (TypeError, ValueError):
                pass


def render(proj, file_bytes, drawing_index, scope_pages):
    pid = proj["id"]
    label_fn = lambda p: drawing_index.get(str(p), f"Page {p}")

    st.markdown('<div class="section-title">Cost Estimator</div>', unsafe_allow_html=True)
    st.caption("The AI proposes quantities and starting unit costs. Edit any rate below — "
               "all totals are calculated in Python from what you enter, never by the model.")

    # ---- Build or seed the line items -------------------------------------
    c1, c2, c3 = st.columns([1, 1, 1])
    with c1:
        n = len(scope_pages)
        if st.button("Generate from Drawings", key="est_gen", type="primary",
                     help=f"Prices the {n} sheet{'s' if n != 1 else ''} in scope in the AI "
                          f"panel. This replaces the rows below."):
            if not scope_pages:
                st.session_state.est_msg = ("warning", "Choose sheets in the AI panel first.")
            else:
                lines, warns, report = estimate.generate_line_items(
                    file_bytes, scope_pages, label_fn)
                if report["ok"] == 0:
                    st.session_state.est_msg = (
                        "error", "**The estimate did not run** — your current rows are "
                                 "unchanged.  \n" + "  \n".join(warns))
                elif not lines:
                    st.session_state.est_msg = (
                        "warning", "No priceable scope came back. Try plan and schedule "
                                   "sheets rather than details or general notes.  \n"
                                   + "  \n".join(warns))
                else:
                    _replace_lines(lines, warns)
                    st.session_state.pop("est_msg", None)
            st.rerun()
    with c2:
        takeoff = st.session_state.get("last_takeoff") or projects.latest_payload(pid, "takeoff")
        items = takeoff.get("items") if isinstance(takeoff, dict) else takeoff
        if st.button("Seed from Takeoff", key="est_seed", disabled=not items,
                     help="Uses the last takeoff's quantities so the two can't disagree. "
                          "Unit costs start at $0. This replaces the rows below."):
            _replace_lines(estimate.from_takeoff(items),
                           ["Seeded from takeoff — unit costs start at $0, enter your own rates."])
            st.rerun()
        if not items:
            st.caption("Run a takeoff to enable")
    with c3:
        saved = projects.latest_artifact(pid, "estimate")
        if st.button("Load Last Saved", key="est_load", disabled=not saved,
                     help="Restores the rows, region and markups from the last estimate "
                          "saved to this project."):
            payload = saved.get("payload") or {}
            _replace_lines(payload.get("lines", []), None,
                           payload.get("region"), payload.get("markups"))
            st.rerun()
        if saved:
            st.caption(f"Saved {saved.get('created', '')[:10]} · {saved.get('label', '')}")

    msg = st.session_state.pop("est_msg", None)
    if msg:
        getattr(st, msg[0])(msg[1])

    lines = st.session_state.get("est_lines")
    if not lines:
        st.info("Generate from drawings, seed from a completed takeoff, or send "
                "measurements over from the Plan Room to start pricing.")
        return

    for w in st.session_state.get("est_warnings", []):
        st.warning(w)

    # ---- Assumptions -------------------------------------------------------
    st.divider()
    st.session_state.setdefault("est_region_sel", "DMV (DC/MD/VA)")
    for key, name in (("mk_gc", "general_conditions"), ("mk_oh", "overhead"),
                      ("mk_pr", "profit"), ("mk_ct", "contingency")):
        st.session_state.setdefault(key, estimate.DEFAULT_MARKUPS[name])
    ca, cb = st.columns([1, 2])
    with ca:
        region = st.selectbox("Pricing region", list(estimate.REGIONS.keys()),
                              key="est_region_sel")
        st.caption(f"Factor: ×{estimate.REGIONS[region]:.2f} on national-average rates")
    with cb:
        st.markdown("**Markups (%)**")
        m1, m2, m3, m4 = st.columns(4)
        markups = {
            "general_conditions": m1.number_input("Gen. Cond.", 0.0, 40.0, step=0.5, key="mk_gc"),
            "overhead": m2.number_input("Overhead", 0.0, 40.0, step=0.5, key="mk_oh"),
            "profit": m3.number_input("Profit", 0.0, 40.0, step=0.5, key="mk_pr"),
            "contingency": m4.number_input("Contingency", 0.0, 40.0, step=0.5, key="mk_ct"),
        }

    # ---- The editable grid -------------------------------------------------
    st.markdown("**Line items** — edit any cell; add or delete rows as needed.")
    edited = st.data_editor(
        _to_df(lines),
        key=f"est_editor_{st.session_state.get('est_ver', 0)}",
        **compat.stretch(),
        num_rows="dynamic",
        hide_index=True,
        column_config={
            "division": st.column_config.TextColumn("Division", width="medium"),
            "item": st.column_config.TextColumn("Item", width="large"),
            "quantity": st.column_config.NumberColumn("Qty", format="%.2f", min_value=0.0),
            "unit": st.column_config.TextColumn("Unit", width="small"),
            "unit_cost": st.column_config.NumberColumn("Unit Cost", format="$%.2f",
                                                       min_value=0.0),
            "confidence": st.column_config.SelectboxColumn(
                "Conf.", options=["High", "Medium", "Low"], width="small"),
            "sheet": st.column_config.TextColumn("Sheet", width="small"),
            "basis": st.column_config.TextColumn("Basis", width="medium"),
            "_mid": None,
        },
    )

    current = edited.fillna({"quantity": 0, "unit_cost": 0}).fillna("").to_dict("records")
    current = [r for r in current if str(r.get("item", "")).strip() or r.get("quantity")]
    st.session_state.est_current = current
    result = estimate.compute(current, region=region, markups=markups)

    unpriced = sum(1 for l in result["lines"] if l["quantity"] > 0 and l["unit_cost"] <= 0)
    if unpriced:
        st.warning(f"**{unpriced} line item(s) have no unit cost** and add $0 to the total. "
                   f"The total below is low until they are priced.")

    # ---- Rollup ------------------------------------------------------------
    st.divider()
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Direct cost", _money(result["direct"]))
    k2.metric("Markups", _money(result["gc_amt"] + result["oh_amt"] + result["profit_amt"]))
    k3.metric("Contingency", _money(result["contingency_amt"]))
    k4.metric("TOTAL", _money(result["total"]))

    with st.expander("Cost breakdown", expanded=False):
        st.markdown(
            f"| | Amount |\n|---|---:|\n"
            f"| Direct cost (regional ×{result['region_factor']:.2f}) | {_money(result['direct'])} |\n"
            f"| General conditions ({markups['general_conditions']}%) | {_money(result['gc_amt'])} |\n"
            f"| Overhead ({markups['overhead']}%) | {_money(result['oh_amt'])} |\n"
            f"| Profit ({markups['profit']}%) | {_money(result['profit_amt'])} |\n"
            f"| Contingency ({markups['contingency']}%) | {_money(result['contingency_amt'])} |\n"
            f"| **Total** | **{_money(result['total'])}** |"
        )
        st.caption("Markups compound in sequence: overhead applies to direct + general "
                   "conditions, profit to that subtotal, contingency to everything.")

    if result["by_division"]:
        st.markdown("**By division**")
        st.bar_chart(pd.DataFrame(
            {"Cost": list(result["by_division"].values())},
            index=list(result["by_division"].keys()),
        ), color="#52627A")

    low = [l for l in result["lines"] if str(l.get("confidence", "")).lower() == "low"]
    if low:
        st.warning(f"{len(low)} low-confidence line item(s) — scope implied but not "
                   f"quantified on the drawings. Verify before relying on this number.")

    st.caption("**ROM planning estimate.** Unit costs are model-proposed starting points "
               "unless you replaced them. Validate against current subcontractor pricing "
               "before giving any number to a client.")

    # ---- Export ------------------------------------------------------------
    e1, e2, _ = st.columns([1, 1, 2])
    with e1:
        st.download_button(
            "Download Estimate (.xlsx)",
            estimate.to_xlsx(result, proj),
            f"Estimate_{proj.get('number') or proj.get('name', 'project')}_"
            f"{datetime.now().strftime('%Y%m%d')}.xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            key="est_dl", type="primary", **compat.stretch(),
        )
    with e2:
        if st.button("Save to project", key="est_save", **compat.stretch()):
            status = projects.save_artifact(
                pid, "estimate",
                {"lines": current, "region": region, "markups": markups,
                 "total": result["total"]},
                label=f"{region} · {_money(result['total'])}")
            note = projects.save_note(status)
            st.session_state.est_msg = ("warning", note) if note else (
                "success", f"Estimate saved — {_money(result['total'])}"
                           + (" (this session only)." if status == "session" else "."))
            st.rerun()
