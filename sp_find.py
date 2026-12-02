"""Find a word anywhere in the drawing set.

The set's text is read once per session, straight from the PDF (no AI), and
kept as one plain string per sheet. A search is then a look through those
strings: which sheets print the word, and how many times. Opening a result
boxes every place it is printed on that sheet, using the same word positions
the sheet links and the answer checks use.

A scanned set has no text to search, and the page says so rather than
returning nothing.
"""
import re
import subprocess

import streamlit as st

import sp_ai as ai
import sp_compat as compat
import sp_viewer as viewer

MAX_SHEETS = 80


@st.cache_resource(show_spinner=False, max_entries=3)
def _set_text(key, _file_bytes):
    """{page: " WORD WORD ... "} for the whole set, in the form words are compared in."""
    try:
        out = subprocess.run(["pdftotext", "-q", ai._pdf_path(key, _file_bytes), "-"],
                             capture_output=True, timeout=300).stdout.decode("utf-8", "replace")
    except Exception:
        return None
    pages = {}
    for n, text in enumerate(out.split("\f"), 1):
        toks = [t for t in (viewer._token(w) for w in text.split()) if t]
        if toks:
            pages[n] = " " + " ".join(toks) + " "
    return pages


def _want(query):
    return [t for t in (viewer._token(w) for w in str(query).split()) if t]


def search(file_bytes, query):
    """-> ([(page, count)], readable) -- readable is False when the set has no text."""
    pages = _set_text(ai.doc_key(file_bytes), file_bytes)
    if not pages:
        return [], False
    want = _want(query)
    if not want:
        return [], True
    needle = " ".join(want)
    hits = [(p, text.count(needle)) for p, text in pages.items() if needle in text]
    return sorted(hits), True


def boxes(file_bytes, page, query, limit=200):
    """Every place the words are printed on one sheet: [[x, y, w, h], ...] in inches."""
    want = _want(query)
    words = ai.page_text(file_bytes, page)
    if not want or not words:
        return []
    have = [viewer._token(w[0]) for w in words]
    n, out = len(want), []
    for i in range(len(have) - n + 1):
        if n == 1:
            ok = want[0] in have[i]
        else:
            ok = (have[i].endswith(want[0]) and have[i + n - 1].startswith(want[-1])
                  and have[i + 1:i + n - 1] == want[1:-1])
        if ok:
            out.append(list(viewer._span_box(words, i, n)))
            if len(out) >= limit:
                break
    return out


def _open(file_bytes, page, query, label):
    """Go to the sheet and box every hit; pressing the same result again moves to the next one."""
    found = boxes(file_bytes, page, query)
    step = st.session_state.setdefault("_find_step", {})
    k = (step.get(page, -1) + 1) % len(found) if found else 0
    step.clear()
    step[page] = k
    if not found:                                 # counted in the text, but not placed: open the sheet anyway
        st.session_state.active_sheet = int(page)
        st.session_state._goto_tab = "Plan Room"
        return
    b = found[k]
    viewer.show_evidence({"page": page, "x": b[0], "y": b[1], "w": b[2], "h": b[3],
                          "quote": f"{query.strip()[:40]} · {k + 1} of {len(found)} on this sheet"},
                         label="FOUND", more=[x for j, x in enumerate(found) if j != k])


def render(file_bytes, drawing_index):
    st.caption("Find a word, a tag or a note anywhere in the set. It looks at what is printed on the "
               "sheets, letter for letter; no AI.")
    with st.form("find_form", border=False):
        c1, c2 = st.columns([3.2, 1], vertical_alignment="bottom")
        query = c1.text_input("Find", key="find_q", label_visibility="collapsed",
                              placeholder="WIC-1, GFCI, fire caulk")
        c2.form_submit_button("Find", type="primary", **compat.stretch())
    query = " ".join(str(query or "").split())
    if len(re.sub(r"\W", "", query)) < 2:
        if query:
            st.caption("Type at least two letters or numbers.")
        return
    key = ai.doc_key(file_bytes)
    if st.session_state.get("_find_read") != key:
        with st.spinner("Reading the set's text (once per session)..."):
            _set_text(key, file_bytes)
        st.session_state._find_read = key
    hits, readable = search(file_bytes, query)
    if not readable:
        st.info("This set has no text to search. It was probably scanned or exported as pictures; "
                "a set printed to PDF from the design software can be searched.")
        return
    if not hits:
        st.caption(f"“{query}” isn't printed anywhere in the set. Check the spelling, or try part of it.")
        return
    total = sum(n for _, n in hits)
    st.caption(f"**{total}** place{'s' if total != 1 else ''} on **{len(hits)}** "
               f"sheet{'s' if len(hits) != 1 else ''}. Open one to see them boxed; press it again for the next.")
    for page, n in hits[:MAX_SHEETS]:
        label = str(drawing_index.get(str(page), f"Page {page}"))
        if st.button(f"{label[:34]} · {n}", key=f"find_go_{page}", **compat.stretch(), help=label):
            _open(file_bytes, page, query, label)
            st.rerun()
    if len(hits) > MAX_SHEETS:
        st.caption(f"and {len(hits) - MAX_SHEETS} more sheets. Add a word to narrow it down.")
