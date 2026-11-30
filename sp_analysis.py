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

ISSUE_FIELDS = """- "issue": the problem, stated specifically (string)
- "category": one of "Phasing/Scope", "Equipment-MEP", "Spatial Clash", "Utility Capacity", "Code/Life Safety", "Missing Dimensions"
- "severity": one of "Critical", "High", "Medium"
- "sheets": the sheet name(s) this was found on (string)
- "impact": the practical field consequence if it isn't resolved (string)"""

CLASH_SCHEMA = """Return ONLY a JSON array. It holds two kinds of element.

1. ISSUES you can already see on these sheets. Each has "type": "issue" and:
""" + ISSUE_FIELDS + """

2. COORDINATION FACTS -- what another trade would need to check against this
sheet. Each has "type": "fact", "sheet" (the sheet name) and "fact" (one
specific sentence). Record, with tags, sizes, ratings and locations (room
name or gridline) wherever they are printed:
   - equipment and what it needs: voltage/phase/amps, gas load, water, drain, exhaust, weight
   - what is actually provided: circuits and breakers, panel capacity, pipe and duct sizes, structural supports
   - structure that work must avoid or bear on: beams, footings, shear walls, slab depressions, rated assemblies
   - ceiling heights, plenum depths, clearances shown, door swings at egress
   - demolition and existing-to-remain notes
Skip anything not printed on the sheet. 10-25 facts per sheet is typical.

If a sheet has neither, contribute nothing for it. Do not include cosmetic or
drafting-quality observations."""

CROSS_SCHEMA = """Return ONLY a JSON array of conflicts BETWEEN sheets. Each element has exactly:
""" + ISSUE_FIELDS + """

Report a conflict only when two or more of the facts above, from different
sheets, cannot both be true or leave something unbuildable -- and name those
sheets. Do not repeat the issues already listed. If the facts reveal no
cross-sheet conflict, return []."""


def clash_audit(file_bytes, pages, label_fn=None, known=""):
    """Returns (findings, warnings, report). findings: list of dicts.

    TWO PASSES, because the expensive clashes are BETWEEN sheets -- the hood
    is on the kitchen plan, the beam is on the framing plan, the circuit is
    on the panel schedule -- and no single call can hold a whole set at a
    resolution where any of it is legible.
      1. Read every sheet at full detail. Report what's wrong on its face,
         and write down the facts another trade would need to check.
      2. One text-only call cross-checks all the facts against each other.

    `known` is what the superintendent has already corrected (sp_notes.guidance).
    It goes to BOTH passes: a wrong assumption can produce a finding on one
    sheet or a "conflict" between two.
    """
    user = ("Audit the attached drawing sheets. Apply the Frankenstein Rule and the other "
            "five critical failure points. Report only major, expensive, schedule-killing "
            "issues.\n\n" + CLASH_SCHEMA + known)

    records, report = ai.scan(
        file_bytes, pages, prompts.CLASH, user, label_fn=label_fn,
        progress_label="Auditing sheets",
    )
    issues = [r for r in records
              if str(r.get("type", "issue")).lower() != "fact" and str(r.get("issue", "")).strip()]
    facts = [r for r in records
             if str(r.get("type", "")).lower() == "fact" and str(r.get("fact", "")).strip()]
    warnings = ai.report_messages(report)

    sheets_with_facts = {str(f.get("sheet", "")) for f in facts}
    if len(sheets_with_facts) > 1:
        fact_text = "\n".join(f"[{f.get('sheet', '?')}] {f['fact']}" for f in facts)[:160000]
        found = "\n".join(f"- {i['issue']} ({i.get('sheets', '')})" for i in issues) or "- none"
        cross, err = ai.generate_json(
            [f"COORDINATION FACTS, extracted sheet by sheet from one drawing set:\n\n"
             f"{fact_text}\n\nISSUES ALREADY FOUND WITHIN SINGLE SHEETS:\n{found}\n\n"
             + CROSS_SCHEMA + known],
            prompts.CLASH, temperature=0.1, default=None, with_error=True)
        rows = ai.unwrap_list(cross)
        if err is not None or rows is None:
            kind = ai.classify_error(err) if err is not None else "unparseable"
            warnings.append("**The cross-sheet check did not run** — only problems visible "
                            "within a single sheet are listed. "
                            + ai.explain_error(kind, err))
        else:
            for r in rows:
                if isinstance(r, dict) and str(r.get("issue", "")).strip():
                    r["cross_sheet"] = True
                    issues.append(r)

    for i in issues:
        i.pop("type", None)
    findings = _dedupe(issues, ["issue"])
    findings.sort(key=lambda r: SEVERITY_RANK.get(str(r.get("severity", "")).lower(), 9))
    report["facts"] = len(facts)
    return findings, warnings, report


# --------------------------------------------------------------- watch list

WATCH_CATEGORIES = ["Buried in the notes", "Order early", "By owner / by others",
                    "Before it gets covered", "Inspection / approval", "Not standard"]

WATCH_SCHEMA = """Return ONLY a JSON array. Each element has exactly:
- "item": what must not be missed, written as an instruction a foreman could act on (string)
- "category": one of "Buried in the notes", "Order early", "By owner / by others", "Before it gets covered", "Inspection / approval", "Not standard"
- "priority": "High" or "Medium"
- "sheet": the sheet name it is printed on (string)
- "quote": the exact words printed on the sheet that this rests on, copied character for character, 3 to 12 words (string)
- "why": what goes wrong, and roughly what it costs, if it is missed (string)
- "by_when": the point in the job by which it has to be dealt with, e.g. "before the slab pour", "when doors are ordered" (string)

If a sheet has nothing that qualifies, contribute nothing for it."""


def watch_list(file_bytes, pages, label_fn=None, known=""):
    """Returns (items, warnings, report): the things on these sheets that are
    easy to read past and expensive to find late.

    One pass, sheet by sheet -- unlike a clash, an overlooked requirement is
    printed in one place. Each item carries the printed words it rests on, so
    the caller can check them against the PDF's own text and jump to the spot.
    """
    user = ("Read the attached drawing sheets and list what is most likely to be "
            "overlooked.\n\n" + WATCH_SCHEMA + known)
    records, report = ai.scan(
        file_bytes, pages, prompts.WATCH, user, label_fn=label_fn,
        progress_label="Reading for what gets missed",
    )
    items = [r for r in records if str(r.get("item", "")).strip()]
    for r in items:
        if r.get("category") not in WATCH_CATEGORIES:
            r["category"] = "Not standard"
        r["priority"] = "High" if str(r.get("priority", "")).strip().lower() == "high" else "Medium"
    items = _dedupe(items, ["item"])
    items.sort(key=lambda r: (r["priority"] != "High",
                              WATCH_CATEGORIES.index(r["category"])))
    return items, ai.report_messages(report), report


# ----------------------------------------------------------------- blocking

BLOCKING_KINDS = ["grab_bar", "toilet_accessory", "mirror", "changing_station", "wall_hung_fixture",
                  "toilet_partition", "upper_cabinet", "base_cabinet", "shelf", "banquette",
                  "wall_panel", "display", "kitchen_shelf", "hand_sink", "wall_equipment",
                  "handrail", "door_hardware", "fire_extinguisher", "ceiling_hung", "other"]

BLOCKING_SCHEMA = """Return ONLY a JSON array. Each element has exactly:
- "item": what it is, with its tag or mark if it has one, e.g. "Grab bar GB-2, 42 in., side wall" (string)
- "kind": one of """ + ", ".join(f'"{k}"' for k in BLOCKING_KINDS) + """
- "room": the room name and number it is in, as printed, or "" if the sheet does not say (string)
- "sheet": the sheet name it is drawn on (string)
- "tag": the shortest text printed on the sheet AT the item that identifies it -- its tag, keynote or label -- copied character for character, 1 to 5 words (string)
- "called_out": true only if the drawings call for blocking, backing or reinforcement for this item (boolean)
- "height": the mounting height exactly as printed, e.g. "34\" AFF TO TOP OF BAR", or "" if no height is printed (string)
- "note": one sentence on what the drawing shows that the framer needs to know (string)

If a sheet shows nothing that needs backing, contribute nothing for it."""


def blocking_scan(file_bytes, pages, label_fn=None):
    """Returns (items, warnings, report): everything on these sheets that
    fastens to a stud wall or hangs from a ceiling.

    The model names the item, its kind, and the tag printed beside it. It is
    asked for a height only if one is printed. Everything else a framer
    needs -- typical heights, what kind of backing -- comes from a table in
    Python (sp_blocking.KINDS), where it can be read and corrected, and
    where each occurrence of the tag is found in the PDF's own text.
    """
    user = ("List every item on the attached sheets that will need in-wall blocking or "
            "overhead backing.\n\n" + BLOCKING_SCHEMA)
    records, report = ai.scan(
        file_bytes, pages, prompts.BLOCKING, user, label_fn=label_fn,
        progress_label="Finding what needs backing",
    )
    items = [r for r in records if str(r.get("item", "")).strip()]
    for r in items:
        if r.get("kind") not in BLOCKING_KINDS:
            r["kind"] = "other"
        r["called_out"] = r.get("called_out") is True
        for f in ("room", "sheet", "tag", "height", "note"):
            r[f] = str(r.get(f) or "").strip()
    return _dedupe(items, ["item", "room", "sheet"]), ai.report_messages(report), report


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
    """Returns (items, warnings, report). items: list of dicts."""
    user = ("Perform a material takeoff from the attached sheets.\n\n" + TAKEOFF_SCHEMA)

    records, report = ai.scan(
        file_bytes, pages, prompts.TAKEOFF, user, label_fn=label_fn,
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

    warnings = ai.report_messages(report)
    if unparsed:
        warnings.append(f"{unparsed} line(s) had an unreadable quantity and were dropped — "
                        f"this takeoff is incomplete.")
    derived = sum(1 for i in items if str(i.get("basis", "")).upper() == "DERIVED")
    if derived:
        warnings.append(f"{derived} of {len(items)} quantities were calculated rather than "
                        f"read directly off the drawings - verify before ordering.")
    return items, warnings, report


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

def submittals(file_bytes, pages, label_fn=None):
    """Returns (items, warnings, report)."""
    schema = """Return ONLY a JSON array. Each element must have:
- "item": what must be submitted (string)
- "type": one of "Shop Drawing", "Product Data", "Sample", "Certificate", "Closeout"
- "spec_section": spec section number if identifiable, else "" (string)
Return [] if none found."""
    records, report = ai.scan(
        file_bytes, pages, prompts.SUBMITTAL,
        "Extract every submittal requirement from these specification pages.\n\n" + schema,
        label_fn=label_fn, progress_label="Scanning specifications",
    )
    return _dedupe(records, ["item"]), ai.report_messages(report), report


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
        got = ai.unwrap_list(got)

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


# -------------------------------------------------------------- sheet scales

def find_scales(file_bytes, page, label):
    """Read the scale notations printed on one sheet.

    Returns (scales, error): scales is [{"title", "scale"}], error is the
    exception if the call failed. The user picks from these -- nothing is
    applied automatically, because a sheet can carry several scales and the
    model cannot know which drawing is about to be measured.
    """
    user = ("List every drawing title and its printed scale on this sheet, including "
            "any sheet-wide scale in the title block.\n\n"
            'Return ONLY a JSON array: [{"title": "FLOOR PLAN", "scale": "1/4\\" = 1\'-0\\""}]\n'
            'Copy each scale exactly as printed. Skip anything marked NTS, NOT TO SCALE or '
            'AS NOTED. If no scale is legible return [].\n\n' + ai.TILE_NOTE)
    payload = [user] + ai.sheet_parts(file_bytes, page, label, detail=True)
    got, err = ai.generate_json(payload, prompts.SCALE_READER, temperature=0.0,
                                default=None, with_error=True)
    if err is not None:
        return [], err
    out, seen = [], set()
    for r in ai.unwrap_list(got) or []:
        if not isinstance(r, dict):
            continue
        scale = str(r.get("scale") or "").strip()
        title = str(r.get("title") or "").strip()[:60]
        if not scale or scale.lower() in seen:
            continue
        seen.add(scale.lower())
        out.append({"title": title, "scale": scale[:40]})
    return out, None
