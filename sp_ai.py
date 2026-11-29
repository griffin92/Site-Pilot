"""Gemini wrapper: rendering, batching, retries, structured output.

MEMORY DISCIPLINE: every PDF page renders to a multi-MB in-memory image.
Holding a whole 100+ sheet set at once will get the process OOM-killed with
no Python traceback (a silent crash, which is miserable to debug). Every
function here processes in bounded batches and frees each batch before the
next one starts.
"""
import gc
import io
import json
import re
import random
import time

import streamlit as st
from google import genai
from google.genai import types
from pdf2image import convert_from_bytes, pdfinfo_from_bytes

from sp_config import (MODEL_NAME, ANALYSIS_WIDTH, VIEWER_WIDTH, THUMB_WIDTH,
                       TITLE_BLOCK_DPI, MAX_RENDER_PX, TITLE_CROP_W, TITLE_CROP_H,
                       TITLE_CROP_MAX_PX, TITLE_CACHE_ENTRIES,
                       VIEWER_DPI, MAX_VIEWER_PX, VIEWER_QUALITY,
                       VIEWER_CACHE_ENTRIES)

_client = None


def client():
    global _client
    if _client is None:
        try:
            _client = genai.Client(api_key=st.secrets["GEMINI_API_KEY"])
        except Exception:
            st.error("GEMINI_API_KEY not found. Add it to your app secrets.")
            st.stop()
    return _client


# ---------------------------------------------------------------- rendering

@st.cache_resource(show_spinner=False)
def page_count(file_bytes):
    return pdfinfo_from_bytes(file_bytes)["Pages"]


@st.cache_data(show_spinner=False, max_entries=12)
def render_page(file_bytes, page_num, width=ANALYSIS_WIDTH):
    """Render one page. Cached, so re-viewing a sheet is instant.
    max_entries caps the cache so a big set can't balloon memory."""
    return convert_from_bytes(
        file_bytes, first_page=page_num, last_page=page_num, size=(width, None)
    )[0]


@st.cache_data(show_spinner=False, max_entries=200)
def render_thumb(file_bytes, page_num):
    return convert_from_bytes(
        file_bytes, first_page=page_num, last_page=page_num, size=(THUMB_WIDTH, None)
    )[0]


@st.cache_data(show_spinner=False, max_entries=2)
def page_inches(file_bytes):
    """Physical sheet size, so resolution can be set in DPI rather than
    pixels. A fixed pixel width means a 42" sheet is read at lower DPI than
    a 24" one -- exactly backwards, since the big sheets carry the fine print."""
    try:
        info = pdfinfo_from_bytes(file_bytes)
        m = re.match(r"\s*([\d.]+)\s*x\s*([\d.]+)", str(info.get("Page size", "")))
        if m:
            w, h = float(m.group(1)) / 72.0, float(m.group(2)) / 72.0
            if w > 1 and h > 1:
                return w, h
    except Exception:
        pass
    return 36.0, 24.0   # assume ARCH D


@st.cache_data(show_spinner=False, max_entries=TITLE_CACHE_ENTRIES)
def render_title_block(file_bytes, page_num):
    """Crop of the title block, rendered at legible resolution.

    WHY THIS EXISTS: full sheets go to the model at ANALYSIS_WIDTH, which on
    a 36x24 sheet is ~44 DPI -- 1/8" title text lands about 5 px tall and is
    genuinely unreadable, so the indexer was being asked to do the
    impossible. Title blocks sit in a known place, so this renders the page
    large, keeps only the bottom-right corner, and throws the rest away. The
    crop is a fraction of the pixels at several times the DPI.

    The big intermediate exists only inside this call and is released before
    returning, so peak memory is one page, not the batch.
    """
    w_in, h_in = page_inches(file_bytes)
    target_w = int(max(ANALYSIS_WIDTH, min(w_in * TITLE_BLOCK_DPI, MAX_RENDER_PX)))

    full = convert_from_bytes(
        file_bytes, first_page=page_num, last_page=page_num, size=(target_w, None)
    )[0]
    try:
        W, H = full.size
        crop = full.crop((int(W * (1 - TITLE_CROP_W)), int(H * (1 - TITLE_CROP_H)), W, H))
    finally:
        full.close()
        del full
        gc.collect()

    if crop.width > TITLE_CROP_MAX_PX:
        ratio = TITLE_CROP_MAX_PX / crop.width
        crop = crop.resize((TITLE_CROP_MAX_PX, max(1, int(crop.height * ratio))))
    return crop


def title_block_dpi(file_bytes):
    """Effective DPI of the title-block crop -- for reporting, not logic."""
    w_in, _ = page_inches(file_bytes)
    target_w = int(max(ANALYSIS_WIDTH, min(w_in * TITLE_BLOCK_DPI, MAX_RENDER_PX)))
    crop_px = min(target_w * TITLE_CROP_W, TITLE_CROP_MAX_PX)
    crop_in = max(0.1, w_in * TITLE_CROP_W)
    return crop_px / crop_in


@st.cache_data(show_spinner=False, max_entries=VIEWER_CACHE_ENTRIES)
def page_jpeg(file_bytes, page_num, quality=VIEWER_QUALITY):
    """JPEG bytes for the HTML viewer, rendered at a real DPI.

    The viewer zooms client-side, so sharpness at 4x is set entirely by how
    much detail is in the image it was handed. At the old fixed 1500 px a
    36" sheet was ~42 DPI, and zooming in just magnified blur -- there was no
    more detail to find. Rendering by DPI instead means a big sheet gets more
    pixels, not fewer.

    Caches the ENCODED BYTES (a couple of hundred KB), never the PIL image.
    A 150 DPI render of a D-size sheet is ~58 MB as a bitmap, so caching
    those would be gigabytes on a 1 GB host -- the same trap that made the
    original app die with no traceback.
    """
    w_in, _ = page_inches(file_bytes)
    target = int(max(VIEWER_WIDTH, min(w_in * VIEWER_DPI, MAX_VIEWER_PX)))
    img = convert_from_bytes(
        file_bytes, first_page=page_num, last_page=page_num, size=(target, None)
    )[0]
    try:
        buf = io.BytesIO()
        img.convert("RGB").save(buf, format="JPEG", quality=quality, optimize=True)
        return buf.getvalue()
    finally:
        img.close()
        del img
        gc.collect()


# ------------------------------------------------------------------ calling

def classify_error(exc):
    """Sort an API failure into something we can act on and explain.

    This matters because the three cases need completely different responses:
    a rate limit wants backoff, an exhausted quota wants you to stop and wait,
    and an unreadable drawing wants a manual override. Previously all three
    surfaced identically as 'couldn't be read'.
    """
    msg = str(exc).lower()

    # Prefer the SDK's structured code over string sniffing when it exists.
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    try:
        code = int(code)
    except (TypeError, ValueError):
        code = None

    def has_status(n):
        """Match an HTTP status as a standalone token.

        Bare substring matching was badly wrong: a request id containing
        '403' classified a generic 400 as an auth failure and stopped the
        run blaming the API key, and an id containing '503' made a 500 look
        like a transient timeout.
        """
        if code == n:
            return True
        return re.search(rf"(?<!\d){n}(?!\d)", msg) is not None

    # Gemini sends BOTH per-minute throttling and daily exhaustion as
    # "429 RESOURCE_EXHAUSTED: Quota exceeded", so the wording -- not the
    # status -- is what separates them. Getting this backwards is costly in
    # both directions: treating a daily limit as transient retries until
    # midnight, and treating a per-minute limit as fatal aborts a run that
    # would have succeeded after a short backoff.
    flat = msg.replace(" ", "").replace("_", "").replace("-", "")
    per_day = "perday" in flat or "daily" in flat
    per_minute = "perminute" in flat or "permin" in flat or "persecond" in flat
    quota_words = ("quota exceeded" in msg or "resource_exhausted" in msg
                   or "billing" in msg)

    if has_status(429) or "rate limit" in msg or "too many requests" in msg:
        # Fatal only when it's a daily cap, or an unqualified quota error
        # with no per-minute hint (safer to stop than to hammer it).
        if per_day or (quota_words and not per_minute):
            return "quota"
        return "rate_limit"
    if quota_words:
        return "quota"
    if "deadline" in msg or "timeout" in msg or "timed out" in msg \
            or has_status(504) or has_status(503):
        return "timeout"
    if "api key" in msg or "unauthenticated" in msg or "permission denied" in msg \
            or has_status(401) or has_status(403):
        return "auth"
    if "is not supported" in msg or "invalid model" in msg \
            or (has_status(404) and "model" in msg):
        return "model"
    if "safety" in msg or "blocked" in msg or "recitation" in msg:
        return "blocked"
    return "other"


def explain_error(kind, exc=None):
    """Plain-language cause, for the UI."""
    return {
        "rate_limit": "Hit Gemini's per-minute rate limit. Wait a minute and retry — "
                      "sheets already read are saved.",
        "quota": "Gemini refused the request for quota. If you're on the free tier the "
                 "daily cap resets at midnight Pacific; if you've enabled billing, check "
                 "that your API KEY belongs to the project you enabled it on — they're "
                 "often different. Your limits: aistudio.google.com/rate-limit",
        "auth": "The API key was rejected. Check GEMINI_API_KEY in your Streamlit secrets.",
        "model": f"The model '{MODEL_NAME}' was rejected — it may have been retired. "
                 f"Check ai.google.dev/gemini-api/docs/deprecations.",
        "blocked": "Gemini blocked the response for this content.",
        "timeout": "The request timed out. Usually transient — retry.",
    }.get(kind, f"Unexpected API error: {str(exc)[:160]}" if exc else "Unexpected API error.")


def raw_error_text(exc, limit=600):
    """Gemini's own words, for when my paraphrase is the thing that's wrong.

    Classification is a guess over error strings; the string itself is ground
    truth and names the exact quota metric that tripped. Without it, 'quota'
    and 'per-minute throttle' are indistinguishable from the UI and the user
    is left waiting until midnight for something a 60-second pause would fix.
    """
    if exc is None:
        return ""
    try:
        parts = [str(exc)]
        for attr in ("code", "status", "status_code", "reason", "message"):
            v = getattr(exc, attr, None)
            if v is not None and str(v) not in parts[0]:
                parts.append(f"{attr}={v}")
        return " | ".join(parts)[:limit]
    except Exception:
        return str(exc)[:limit]


def generate(contents, system_prompt, temperature=0.2, json_mode=False, retries=2):
    """Single call with retry. Returns text, or raises the last exception.

    Retries now back off. The old version fired all three attempts within
    milliseconds, which meant a rate limit was guaranteed to fail all three
    and look like a permanent error.
    """
    cfg = {"system_instruction": system_prompt, "temperature": temperature}
    if json_mode:
        cfg["response_mime_type"] = "application/json"

    last = None
    for attempt in range(retries + 1):
        try:
            res = client().models.generate_content(
                model=MODEL_NAME,
                contents=contents,
                config=types.GenerateContentConfig(**cfg),
            )
            return res.text
        except Exception as e:
            last = e
            kind = classify_error(e)
            # Never burn retries on failures a retry cannot fix
            if kind in ("auth", "model", "quota"):
                break
            if attempt < retries:
                # 2s, 6s for rate limits; 1s, 3s otherwise, plus jitter
                base = 2.0 if kind == "rate_limit" else 1.0
                time.sleep(base * (3 ** attempt) + random.uniform(0, 0.6))
    raise last


def generate_json(contents, system_prompt, temperature=0.1, default=None,
                  with_error=False):
    """JSON-mode call that never raises.

    with_error=True returns (value, error) so callers can report WHY it failed
    instead of silently substituting the default — the gap that made indexing
    failures impossible to diagnose.
    """
    try:
        raw = generate(contents, system_prompt, temperature, json_mode=True)
        cleaned = raw.strip().replace("```json", "").replace("```", "").strip()
        value = json.loads(cleaned)
        return (value, None) if with_error else value
    except Exception as e:
        if with_error:
            return default, e
        return default


def batched_scan(file_bytes, pages, system_prompt, user_prompt,
                 batch_size=12, label_fn=None, merge_prompt=None,
                 progress_label="Analyzing sheets"):
    """Run a prompt across many sheets in memory-safe batches, then merge.

    label_fn(page_num) -> str lets callers pass real sheet names so the model
    cites "A-201 Kitchen Plan" instead of "page 34".
    """
    batches = [pages[i:i + batch_size] for i in range(0, len(pages), batch_size)]
    total = len(batches)
    outputs = []

    bar = st.progress(0)
    status = st.empty()

    for idx, batch in enumerate(batches):
        names = ", ".join(label_fn(p) for p in batch) if label_fn else \
            f"pages {batch[0]}-{batch[-1]}"
        status.caption(f"{progress_label} — group {idx + 1} of {total}: {names[:80]}")

        prompt = user_prompt
        if total > 1:
            prompt += (
                f"\n\n[This is group {idx + 1} of {total}, covering: {names}. "
                f"Report findings ONLY from these sheets; the rest are handled separately.]"
            )

        payload = [prompt]
        for p in batch:
            payload.append(render_page(file_bytes, p, ANALYSIS_WIDTH))

        try:
            outputs.append(generate(payload, system_prompt, 0.2))
        except Exception as e:
            status.warning(f"Group {idx + 1} failed: {e}")
            outputs.append(f"[Group {idx + 1} ({names}) could not be processed: {e}]")

        del payload
        gc.collect()
        bar.progress(int(((idx + 1) / total) * 90))

    bar.progress(100)
    status.empty()

    if total == 1:
        return outputs[0]

    # Merge pass is text-only, so it's cheap regardless of set size
    combined = "\n\n---\n\n".join(outputs)
    merge_sys = merge_prompt or (
        system_prompt
        + "\n\nYou are merging findings extracted from separate groups of the same "
          "drawing set. Combine into ONE result in the same output format. Remove "
          "duplicates across groups; never drop a unique finding."
    )
    try:
        return generate([f"Merge these into one consolidated result:\n\n{combined}"],
                        merge_sys, 0.1)
    except Exception:
        return combined


def batched_json_scan(file_bytes, pages, system_prompt, user_prompt,
                      batch_size=12, label_fn=None,
                      progress_label="Analyzing sheets"):
    """Like batched_scan, but each batch returns a JSON array and the results
    are concatenated in PYTHON.

    WHY THIS EXISTS: the text version asks the model to re-emit findings during
    a merge pass, and models routinely drop the 'ISSUE:'/'TAKEOFF:' prefixes
    when they do -- which made downstream prefix-parsing return an empty list
    and look like the engine had silently failed. Structured output plus a
    Python-side merge removes both failure modes.

    Returns (records, failed_batches).
    """
    batches = [pages[i:i + batch_size] for i in range(0, len(pages), batch_size)]
    total = len(batches)
    records, failed = [], []

    bar = st.progress(0)
    status = st.empty()

    for idx, batch in enumerate(batches):
        names = ", ".join(label_fn(p) for p in batch) if label_fn else \
            f"pages {batch[0]}-{batch[-1]}"
        status.caption(f"{progress_label} — group {idx + 1} of {total}: {names[:80]}")

        prompt = (user_prompt +
                  f"\n\nThe attached sheets are, in order: {names}. "
                  f"Use these exact sheet names when citing.")

        payload = [prompt]
        for p in batch:
            payload.append(render_page(file_bytes, p, ANALYSIS_WIDTH))

        got = generate_json(payload, system_prompt, temperature=0.15, default=None)
        if isinstance(got, dict):
            # Model sometimes wraps the array in a single-key object
            for v in got.values():
                if isinstance(v, list):
                    got = v
                    break
        if isinstance(got, list):
            records.extend([r for r in got if isinstance(r, dict)])
        else:
            failed.append(names)

        del payload
        gc.collect()
        bar.progress(int(((idx + 1) / total) * 100))

    bar.empty()
    status.empty()
    return records, failed


def analyze_images(images, system_prompt, user_prompt, batch_size=6, temperature=0.2):
    """Same batching discipline for photos (PIL images already in memory)."""
    batches = [images[i:i + batch_size] for i in range(0, len(images), batch_size)]
    outputs = []
    for batch in batches:
        payload = [user_prompt] + [img for _, img in batch]
        try:
            outputs.append(generate(payload, system_prompt, temperature))
        except Exception as e:
            outputs.append(f"[Batch could not be processed: {e}]")
        gc.collect()
    if len(outputs) == 1:
        return outputs[0]
    combined = "\n\n---\n\n".join(outputs)
    try:
        return generate([f"Consolidate these photo observations:\n\n{combined}"],
                        system_prompt, 0.1)
    except Exception:
        return combined
