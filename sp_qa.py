"""Ask-the-drawings: targeted lookup, as opposed to the deep-scan engines.

Two-stage design. A cheap text-only routing call reads the sheet index and
picks which sheets likely hold the answer; only those are read, at full
detail. On a 100-sheet set that's the difference between seconds and minutes
per question, and accuracy improves because the model isn't wading through
90 irrelevant sheets.
"""
import sp_ai as ai
import sp_prompts as prompts


def routing_available(drawing_index):
    """Routing only works if sheets have real names. An un-indexed set
    ("Page 12") carries no signal."""
    pages = list(drawing_index.keys())
    named = [p for p in pages
             if not str(drawing_index.get(p, "")).strip().lower().startswith("page ")]
    return len(pages) >= 2 and len(named) >= max(2, len(pages) * 0.5)


def select_relevant_sheets(question, drawing_index, max_sheets=8):
    """Returns a list of page numbers, or None if routing couldn't decide."""
    if not routing_available(drawing_index):
        return None
    pages = sorted(int(k) for k in drawing_index.keys())
    catalog = "\n".join(f"{p} = {drawing_index.get(str(p), f'Page {p}')}" for p in pages)
    user = f"""A field question needs answering from a drawing set. Below is the sheet index.

Pick the sheets most likely to contain the answer. Consider which discipline and sheet type carries this information. Include schedule sheets when the question involves equipment, finishes, doors, or power.

Return ONLY a JSON array of page numbers, most relevant first, max {max_sheets}. Example: [12, 45, 46]

QUESTION: {question}

SHEET INDEX (page = name):
{catalog}"""

    picked = ai.unwrap_list(ai.generate_json(
        [user],
        "You route construction questions to the correct drawing sheets. Output only JSON.",
        default=None,
    ))
    if not picked:
        return None
    valid = []
    for p in picked:
        try:
            n = int(p)
        except (TypeError, ValueError):
            continue
        if n in pages and n not in valid:
            valid.append(n)
    return valid[:max_sheets] or None


ANSWER_SCHEMA = """Return ONLY a JSON object with exactly these keys:
- "found": true if the answer is on these sheets, false if it is not
- "answer": your answer, as you would brief another superintendent (markdown allowed). "" when found is false.
- "evidence": an array of 1 to 4 items, each {"sheet": "<sheet name exactly as given>", "quote": "<text copied from that sheet>"}. [] when found is false.

EVIDENCE RULES -- these quotes are checked against the drawing by machine:
- Each quote is the specific printed text your answer rests on: an equipment tag, a dimension string, a schedule entry, a keynote, a phrase from a note.
- Copy it CHARACTER FOR CHARACTER as printed. Never paraphrase, never tidy, never join text from two places.
- Keep it short: one to eight words. The most specific text wins -- "WIC-1" beats "WALK-IN COOLER".
- If you cannot point to printed text for a claim, do not make the claim."""


def _read_reply(text):
    """One group's reply -> (found, answer, evidence). A reply that isn't the
    JSON asked for is kept as a plain answer rather than thrown away."""
    try:
        got = ai.parse_json(text)
    except Exception:
        got = None
    if not isinstance(got, dict):
        plain = str(text).strip()
        return ("NOT_ON_THESE_SHEETS" not in plain.upper() and bool(plain)), plain, []
    evidence = []
    for e in got.get("evidence") or []:
        if isinstance(e, dict) and str(e.get("quote", "")).strip():
            evidence.append({"sheet": str(e.get("sheet", "")).strip()[:90],
                             "quote": str(e["quote"]).strip()[:90]})
    answer = str(got.get("answer") or "").strip()
    return bool(got.get("found")) and bool(answer), answer, evidence[:4]


def ask(file_bytes, pages, question, drawing_index, prior_turns=None):
    """Answer a question against the given sheets.

    Returns {"answer", "ok", "warnings", "evidence"}. ok=False means the AI
    could not be reached at all -- which is NOT the same as 'the answer isn't
    on these sheets', and used to be reported as exactly that. evidence is
    [{"sheet", "quote"}]: the printed text the answer rests on, for the
    caller to find on the drawing.
    """
    label_fn = lambda p: drawing_index.get(str(p), f"Page {p}")

    context = ""
    if prior_turns:
        context = "\n\nEARLIER IN THIS CONVERSATION (context for follow-ups):\n" + "\n".join(
            f"Q: {t['q']}\nA: {t['a'][:350]}" for t in prior_turns[-3:])

    user = (f"QUESTION FROM THE FIELD: {question}{context}\n\n"
            f"Answer from the attached sheets.\n\n" + ANSWER_SCHEMA)

    parts, report = ai.scan(
        file_bytes, pages, prompts.QA, user, label_fn=label_fn,
        detail=True, as_json=False, temperature=0.1, progress_label="Reading",
        json_text=True,
    )
    warnings = ai.report_messages(report)
    if report["ok"] == 0:
        return {"answer": "", "ok": False, "warnings": warnings, "evidence": []}

    findings, evidence = [], []
    for names, text in parts:
        found, answer, ev = _read_reply(text)
        if found:
            findings.append((names, answer))
            evidence.extend(ev)
    if not findings:
        return {"answer": "Not found on the sheets searched. Widen the sheet selection, or "
                          "turn on Smart routing so the question goes to the right sheets.",
                "ok": True, "warnings": warnings, "evidence": []}

    text, _ = ai.merge_text(
        findings, prompts.QA,
        f"QUESTION: {question}\n\nPartial answers read from different sheets follow. "
        f"Combine them into one direct answer. Keep every sheet citation. If the partials "
        f"conflict, say so and flag it as a coordination issue.")
    return {"answer": text, "ok": True, "warnings": warnings, "evidence": evidence[:6]}
