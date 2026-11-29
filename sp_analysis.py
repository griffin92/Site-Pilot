"""Deep-scan engines: clash audit, takeoff, submittals, doc intel, indexing.

REWRITTEN to use structured JSON output instead of scraping 'ISSUE:' /
'TAKEOFF:' prefixes out of free text. The old approach failed silently: on a
multi-batch run the merge pass would re-word the findings and drop the
prefixes, the parser would match nothing, and the UI would show an empty
result as though the scan had found no problems. Structured output plus a
Python-side merge removes that whole failure class.
"""
import re

import sp_ai as ai
import sp_prompts as prompts
from sp_config import DEEP_SCAN_BATCH


# ------------------------------------------------------------------ helpers

def _norm(s):
    """Loose key for dedupe: lowercase, collapse punctuation."""
    return re.sub(r"[^a-z0-9 ]", "", str(s or "").lower())[:90].strip()


def _dedupe(records, key_fields):
    """The same finding often appears in overlapping batches. Keep the first,
    but merge the sheet citations so no reference is lost."""
    seen, out = {}, []
    for r in records:
        key = "|".join(_norm(r.get(f, "")) for f in key_fields)
        if not key.strip("|"):
            continue
        if key in seen:
            prior = seen[key]
            new_sheets = str(r.get("sheets") or r.get("sheet") or "")
            old_sheets = str(prior.get("sheets") or prior.get("sheet") or "")
            if new_sheets and new_sheets not in old_sheets:
                merged = f"{old_sheets}, {new_sheets}".strip(", ")
                if "sheets" in prior:
                    prior["sheets"] = merged
                else:
                    prior["sheet"] = merged
            continue
        seen[key] = r
        out.append(r)
    return out


SEVERITY_RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3}


# -------------------------------------------------------------- clash audit

CLASH_SCHEMA = """Return ONLY a JSON array. Each element must have exactly these fields:
- "issue": the problem, stated specifically (string)
- "category": one of "Phasing/Scope", "Equipment-MEP", "Spatial Clash", "Utility Capacity", "Code/Life Safety", "Missing Dimensions"
- "severity": one of "Critical", "High", "Medium"
- "sheets": the sheet name(s) this was found on (string)
- "impact": the practical field consequence if it isn't resolved (string)

If you find no qualifying issues on these sheets, return an empty array: []
Do not include cosmetic or drafting-quality observations."""


def clash_audit(file_bytes, pages, label_fn=None):
    """Returns (findings, warnings). findings: list of dicts."""
    user = ("Audit the attached drawing sheets. Apply the Frankenstein Rule and the other "
            "five critical failure points. Report only major, expensive, schedule-killing "
            "issues.\n\n" + CLASH_SCHEMA)

    records, failed = ai.batched_json_scan(
        file_bytes, pages, prompts.CLASH, user,
        batch_size=DEEP_SCAN_BATCH, label_fn=label_fn,
        progress_label="Auditing sheets",
    )
    findings = _dedupe(records, ["issue"])
    findings.sort(key=lambda r: SEVERITY_RANK.get(str(r.get("severity", "")).lower(), 9))

    warnings = []
    if failed:
        warnings.append(f"{len(failed)} sheet group(s) returned unreadable output: "
                        f"{'; '.join(failed)[:120]}")
    return findings, warnings


# ------------------------------------------------------------------ takeoff

TAKEOFF_SCHEMA = """Return ONLY a JSON array. Each element must have exactly these fields:
- "item": what is being counted (string)
- "quantity": numeric quantity (a number, not a string)
- "unit": unit of measure -- SF, LF, EA, CY, SY, TON, etc. (string)
- "material": material or specification (string)
- "division": CSI division name, e.g. "09 - Finishes" (string)
- "sheet": the sheet name it came from (string)
- "basis": "LABELED" if the quantity is printed or scheduled on the drawing, "DERIVED" if you calculated it from labeled dimensions (string)

Count only what is actually shown, dimensioned, or scheduled. If a quantity
cannot be determined without scaling the drawing, omit that item rather than
guessing. If nothing is quantifiable on these sheets, return an empty array: []"""


def takeoff(file_bytes, pages, label_fn=None):
    """Returns (items, warnings). items: list of dicts."""
    user = ("Perform a material takeoff from the attached sheets.\n\n" + TAKEOFF_SCHEMA)

    records, failed = ai.batched_json_scan(
        file_bytes, pages, prompts.TAKEOFF, user,
        batch_size=DEEP_SCAN_BATCH, label_fn=label_fn,
        progress_label="Counting materials",
    )

    clean, unparsed = [], 0
    for r in records:
        try:
            r["quantity"] = float(str(r.get("quantity", "")).replace(",", ""))
        except (TypeError, ValueError):
            # Dropping these silently understated the takeoff. Count them.
            unparsed += 1
            continue
        clean.append(r)

    # CRITICAL: the dedupe key MUST include sheet and material.
    # Keying on item+unit alone kept the first row and threw away every later
    # quantity: 4 floor drains on P-101 plus 3 on P-102 reported as 4, while
    # citing both sheets -- wrong numbers that looked thorough. Batches never
    # overlap, so the only true duplicates are repeats of the same item on the
    # same sheet; those still collapse, and genuinely separate rows survive.
    items = _dedupe(clean, ["item", "material", "unit", "sheet"])
    items.sort(key=lambda r: (str(r.get("division", "zz")), str(r.get("item", ""))))

    warnings = []
    if failed:
        warnings.append(f"{len(failed)} sheet group(s) returned unreadable output: "
                        f"{'; '.join(failed)[:120]}")
    if unparsed:
        warnings.append(f"{unparsed} line(s) had an unreadable quantity and were dropped — "
                        f"this takeoff is incomplete.")
    derived = sum(1 for i in items if str(i.get("basis", "")).upper() == "DERIVED")
    if derived:
        warnings.append(f"{derived} of {len(items)} quantities were calculated rather than "
                        f"read directly off the drawings - verify before ordering.")
    return items, warnings


def takeoff_totals(items):
    """Roll up quantities across sheets, per item+unit.

    Rows stay per-sheet so nothing is lost and every number is traceable to a
    drawing; this gives the summed figure you'd actually order against. Only
    returns entries that genuinely span more than one row.
    """
    buckets = {}
    for r in items:
        key = (_norm(r.get("item")), _norm(r.get("unit")))
        b = buckets.setdefault(key, {"item": r.get("item", ""), "unit": r.get("unit", ""),
                                     "total": 0.0, "sheets": [], "rows": 0})
        try:
            b["total"] += float(r.get("quantity", 0) or 0)
        except (TypeError, ValueError):
            continue
        b["rows"] += 1
        s = str(r.get("sheet", "")).strip()
        if s and s not in b["sheets"]:
            b["sheets"].append(s)
    return {k: v for k, v in buckets.items() if v["rows"] > 1}


def group_by_division(items):
    by_div = {}
    for i in items:
        by_div.setdefault(str(i.get("division", "Unclassified")), []).append(i)
    return dict(sorted(by_div.items()))


# ----------------------------------------------------------------- the rest

def submittals(file_bytes, pages):
    schema = """Return ONLY a JSON array. Each element must have:
- "item": what must be submitted (string)
- "type": one of "Shop Drawing", "Product Data", "Sample", "Certificate", "Closeout"
- "spec_section": spec section number if identifiable, else "" (string)
Return [] if none found."""
    records, _ = ai.batched_json_scan(
        file_bytes, pages, prompts.SUBMITTAL,
        "Extract every submittal requirement from these specification pages.\n\n" + schema,
        batch_size=DEEP_SCAN_BATCH, progress_label="Scanning specifications",
    )
    return _dedupe(records, ["item"])


def doc_intel(file_bytes, pages):
    user = ("Summarize the primary purpose, key data points, financial impacts, schedule "
            "impacts, and critical risks in this document.")
    return ai.batched_scan(file_bytes, pages, prompts.DOC_INTEL, user,
                           batch_size=DEEP_SCAN_BATCH,
                           progress_label="Reading document")


INDEX_BATCH = 8   # sheets per call -- ~8x fewer round trips than one-per-page


def build_index(file_bytes, total_pages, progress_cb=None, only_pages=None,
                existing=None, save_cb=None):
    """Extract sheet numbers/titles from title blocks.

    REWRITTEN. The original made one API call per sheet and wrapped it in a
    bare `except`, so a rate-limit burst (very likely at ~100 rapid calls)
    turned every sheet into "Page N" while still reporting success -- the same
    silent-failure shape that made clash/takeoff look broken.

    Now: sheets are read in batches via structured JSON, failures are counted
    and returned rather than swallowed, and a failed batch retries page-by-page
    so one unreadable title block doesn't cost the other seven.

    only_pages lets you re-run just the ones that failed instead of all of them.
    Returns (index, failures, diagnosis) -- diagnosis is None on success, or a
    dict {"kind", "message"} explaining WHY sheets couldn't be read. Previously
    the reason was swallowed, so a rate limit and an unreadable title block were
    indistinguishable from the UI.
    """
    index = dict(existing or {})
    pages = list(only_pages) if only_pages else list(range(1, total_pages + 1))
    failures = []
    done = 0
    last_error = None
    fatal_kind = None

    def record(page, text):
        cleaned = str(text or "").strip().replace("\n", " ")
        cleaned = cleaned.replace("```", "").strip(" -\t")
        cleaned = re.sub(r"\s{2,}", " ", cleaned)
        if not cleaned or len(cleaned) < 3:
            return False
        # Reject non-answers. The old check accepted anything >= 2 chars, so
        # "N/A", "unknown", or a refusal sentence became a permanent sheet
        # name that no retry would ever revisit.
        low = cleaned.lower().strip(" .-")
        if low in {"not visible", "no title block"}:
            return False
        # Strip every junk token and see whether anything substantive is left.
        # Exact-match alone let composites like "N/A - N/A" through, and they
        # then stuck as permanent sheet names that no retry would revisit.
        residue = re.sub(
            r"\b(n\s*/?\s*a|none|unknown|unreadable|illegible|null|page|sheet|"
            r"untitled|blank|nil|tbd|not\s+available|not\s+visible)\b", " ", low)
        if not re.sub(r"[^a-z0-9]", "", residue):
            return False
        if low.startswith(("i cannot", "i can't", "i'm unable", "unable to",
                           "sorry", "there is no", "no sheet", "not legible",
                           "the image", "cannot determine")):
            return False
        if not re.search(r"[A-Za-z0-9]", cleaned):
            return False
        index[str(page)] = cleaned[:70]
        return True

    batches = [pages[i:i + INDEX_BATCH] for i in range(0, len(pages), INDEX_BATCH)]

    for batch in batches:
        prompt = (
            f"The {len(batch)} attached images are TITLE BLOCK CROPS from consecutive "
            f"construction drawing sheets — the bottom-right corner of each sheet, "
            f"where the sheet number and sheet title are printed.\n\n"
            f"For EACH image, read the sheet number (e.g. A-101, S-201, M-601, E-1.2) "
            f"and the sheet title (e.g. FLOOR PLAN, ENLARGED KITCHEN PLAN, "
            f"PANEL SCHEDULES).\n\n"
            f'Return ONLY a JSON array with one entry per image, in the same order:\n'
            f'[{{"n": 1, "sheet": "A-101 - FLOOR PLAN"}}, {{"n": 2, "sheet": "..."}}]\n\n'
            f'"n" is the image position (1 to {len(batch)}). "sheet" is the number and '
            f'title joined by " - ".\n'
            f'If you cannot read a title block, return "" for that entry. Do NOT guess, '
            f'and do NOT write explanations like "N/A" or "unreadable" — use "".'
        )
        payload = [prompt]
        try:
            for pnum in batch:
                # Title-block CROP, not the full sheet. A whole sheet at
                # analysis width puts the title text at ~5 px tall, which is
                # why indexing failed regardless of model or quota.
                payload.append(ai.render_title_block(file_bytes, pnum))
        except Exception as e:
            last_error = e
            failures.extend(batch)
            done += len(batch)
            if progress_cb:
                progress_cb(done, len(pages))
            continue

        got, err = ai.generate_json(
            payload,
            "You are a meticulous document archivist. Output only the requested JSON.",
            temperature=0.1, default=None, with_error=True,
        )
        if err is not None:
            last_error = err
            kind = ai.classify_error(err)
            # Firing 8 more individual calls into an auth/quota/model wall just
            # burns quota and guarantees the same failure. Stop immediately.
            if kind in ("auth", "quota", "model"):
                fatal_kind = kind
                failures.extend(p for p in batch if p not in failures)
                break
        if isinstance(got, dict):
            for v in got.values():
                if isinstance(v, list):
                    got = v
                    break

        resolved = set()
        if isinstance(got, list):
            for entry in got:
                if not isinstance(entry, dict):
                    continue
                try:
                    pos = int(entry.get("n", 0))
                except (TypeError, ValueError):
                    continue
                if 1 <= pos <= len(batch):
                    page = batch[pos - 1]
                    if record(page, entry.get("sheet")):
                        resolved.add(page)

        # Anything the batch missed gets individual attempts, so one bad title
        # block doesn't take the whole group down with it. Skip this entirely
        # when the batch died of an API error -- firing N more calls into a
        # throttle just deepens it, and the result would be identical.
        batch_api_failed = err is not None
        for page in batch:
            if page in resolved or batch_api_failed:
                if batch_api_failed and page not in failures:
                    failures.append(page)
                continue
            got_it = False
            # Pass 1: the crop. Pass 2: the whole sheet, for the minority of
            # sets whose title block isn't in the bottom-right corner.
            for attempt, (img_fn, hint) in enumerate((
                (ai.render_title_block, "This is the bottom-right corner of a construction "
                                        "drawing, where the title block normally sits."),
                (ai.render_page, "This is a full construction drawing sheet. Find the title "
                                 "block — it may be along the right edge or across the "
                                 "bottom."),
            )):
                try:
                    res = ai.generate(
                        [f"{hint} Read the sheet number and sheet title. Output ONLY "
                         f"'SheetNumber - SheetTitle' and nothing else. If you cannot "
                         f"read it, output exactly: UNREADABLE",
                         img_fn(file_bytes, page)],
                        "You are a meticulous document archivist. Output strictly the "
                        "requested format with no other text.",
                        temperature=0.1, retries=1,
                    )
                    if record(page, res):
                        got_it = True
                        break
                except Exception as e:
                    last_error = e
                    kind = ai.classify_error(e)
                    if kind in ("auth", "quota", "model"):
                        fatal_kind = kind
                        break
            if fatal_kind:
                if page not in failures:
                    failures.append(page)
                break
            if not got_it:
                failures.append(page)

        if fatal_kind:
            failures.extend(p for p in batch if p not in failures and p not in resolved)
            break

        # Persist after every batch. Indexing a full set takes minutes, and
        # any Streamlit rerun -- a stray click, a browser hiccup -- restarts
        # the script and used to discard every name read so far, while the
        # error text claimed "the work already done is saved".
        if save_cb and resolved:
            try:
                save_cb(dict(index))
            except Exception:
                pass

        done += len(batch)
        if progress_cb:
            progress_cb(done, len(pages))

    # Any page still unnamed keeps a stable placeholder
    for page in pages:
        index.setdefault(str(page), f"Page {page}")

    diagnosis = None
    if failures:
        if fatal_kind:
            diagnosis = {"kind": fatal_kind,
                         "message": ai.explain_error(fatal_kind, last_error),
                         "raw": ai.raw_error_text(last_error),
                         "stopped_early": True}
        elif last_error is not None:
            kind = ai.classify_error(last_error)
            diagnosis = {"kind": kind,
                         "message": ai.explain_error(kind, last_error),
                         "raw": ai.raw_error_text(last_error),
                         "stopped_early": False}
        else:
            # No API error at all -- the model read the sheets and found no
            # legible title block. A genuinely different problem.
            diagnosis = {"kind": "unreadable",
                         "message": "The API worked, but no sheet number/title could be "
                                    "read on these pages. Common on scanned sets, "
                                    "rotated sheets, or non-drawing pages (covers, "
                                    "photos, specs). Name them manually below.",
                         "stopped_early": False}

    return index, failures, diagnosis


def unnamed_pages(index):
    """Pages still sitting on a placeholder -- the re-run candidates."""
    out = []
    for k, v in (index or {}).items():
        if str(v).strip().lower().startswith("page "):
            try:
                out.append(int(k))
            except ValueError:
                pass
    return sorted(out)


def quota_hints(raw):
    """Read Gemini's raw error and say what it actually means.

    The quota metric name is the ground truth that separates three very
    different situations which otherwise look identical to the user: the key
    is on a free-tier project, the daily cap is genuinely spent, or it's a
    per-minute throttle that a short pause clears.
    """
    low = str(raw or "").lower()
    out = []
    if "free_tier" in low or "freetier" in low:
        out.append("**This key is still billing as FREE TIER.** Enabling billing on a "
                   "Firebase project does not upgrade a key that lives in a different "
                   "Google Cloud project. Create a NEW API key inside the project you "
                   "enabled billing on (aistudio.google.com/apikey → the project "
                   "selector), and replace GEMINI_API_KEY in your Streamlit secrets.")
    if "per minute" in low or "perminute" in low or "per_minute" in low:
        out.append("This names a **per-minute** limit, not a daily one — wait about a "
                   "minute and press retry. Nothing is lost.")
    if "per day" in low or "perday" in low or "per_day" in low:
        out.append("This names a **per-day** limit. It resets at midnight Pacific "
                   "(3:00 AM Eastern).")
    if "input_token" in low or "input tokens" in low or "tpm" in low:
        out.append("This is a **token** limit rather than a request-count limit — the "
                   "images per call are too large for the window. Lowering INDEX_BATCH "
                   "in sp_config.py would fix it.")
    if "billing" in low and "enable" in low:
        out.append("Gemini is reporting that billing is **not enabled on this key's "
                   "project**. That's the project to enable it on.")
    if not out:
        out.append("No recognizable quota metric in the text above — paste it to Claude "
                   "and it can be read directly.")
    return out
