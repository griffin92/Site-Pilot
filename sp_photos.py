"""Jobsite photo library with AI analysis.

Photos live in Firebase Storage when it's available; otherwise they stay in
session state for the current session. Either way the analysis path is
identical.

Every tab's code runs on every click anywhere in the app, so nothing here may
touch the network on a plain rerun: the photo list is fetched once per
session and each image is downloaded once and cached.
"""
import io
import uuid
from datetime import datetime

import streamlit as st
from PIL import Image, ImageOps

import sp_ai as ai
import sp_plan as plans
import sp_firebase as firebase
import sp_projects as projects
import sp_compat as compat
import sp_suggestions as suggestions
from sp_config import COL_PHOTOS

try:                                   # iPhone photos, when the wheel is installed
    import pillow_heif
    pillow_heif.register_heif_opener()
    HEIC = True
except Exception:
    HEIC = False

MAX_EDGE = 1600      # downscale on ingest: phone photos are 4000px+ and the
                     # model gains nothing from the extra pixels
THUMB_EDGE = 520
PAGE = 12
ACCEPT = ["jpg", "jpeg", "png", "webp"] + (["heic", "heif"] if HEIC else [])


def _session_photos(pid):
    return st.session_state.setdefault("_session_photos", {}).setdefault(pid, [])


def _taken(img):
    """When the shutter fired, from EXIF -- not when it was uploaded. A photo
    log that dates Friday's pour as Monday is worse than no log."""
    try:
        exif = img.getexif()
        raw = exif.get_ifd(0x8769).get(0x9003) or exif.get(0x0132)
        if raw:
            return datetime.strptime(str(raw)[:19], "%Y:%m:%d %H:%M:%S").isoformat()
    except Exception:
        pass
    return None


def _prepare(file):
    """-> (jpeg_bytes, taken_iso_or_None). Applies the EXIF rotation so a
    portrait phone shot isn't stored (and analysed) lying on its side."""
    img = Image.open(file)
    taken = _taken(img)
    img = ImageOps.exif_transpose(img).convert("RGB")
    if max(img.size) > MAX_EDGE:
        ratio = MAX_EDGE / max(img.size)
        img = img.resize((int(img.width * ratio), int(img.height * ratio)), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=84, optimize=True)
    return buf.getvalue(), taken


def add_photos(pid, files, caption="", area=""):
    """Returns (added, problems)."""
    added, problems = 0, []
    cache = st.session_state.get("_photo_list", {}).get(pid)
    for f in files:
        try:
            data, taken = _prepare(f)
        except Exception as e:
            problems.append(f"{f.name}: couldn't be read as an image ({str(e)[:80]})")
            continue
        phid = uuid.uuid4().hex[:12]
        now = datetime.now().isoformat()
        meta = {"id": phid, "project_id": pid, "name": f.name, "caption": caption.strip(),
                "area": area.strip(), "taken": taken or now, "uploaded": now,
                "dated": bool(taken)}
        path = firebase.upload_bytes(f"projects/{pid}/photos/{phid}.jpg", data, "image/jpeg")
        if path and firebase.doc_set(COL_PHOTOS, phid, {**meta, "path": path}):
            meta["path"] = path
        else:
            if firebase.has_storage():
                problems.append(f"{f.name}: didn't reach cloud storage — kept for this "
                                f"session only")
            meta["_bytes"] = data
            _session_photos(pid).append(meta)
        if cache is not None:
            cache.append(meta)
        added += 1
    return added, problems


def list_photos(pid):
    store = st.session_state.setdefault("_photo_list", {})
    if pid not in store:
        remote = firebase.doc_list(COL_PHOTOS, where=("project_id", "==", pid), limit=1000) \
            if firebase.is_live() else []
        ids = {p.get("id") for p in remote}
        store[pid] = remote + [p for p in _session_photos(pid) if p.get("id") not in ids]
    return sorted(store[pid], key=lambda p: p.get("taken", ""), reverse=True)


@st.cache_data(show_spinner=False, max_entries=300)
def _remote_bytes(path):
    return firebase.download_bytes(path)


def photo_bytes(meta):
    if meta.get("_bytes"):
        return meta["_bytes"]
    return _remote_bytes(meta["path"]) if meta.get("path") else None


@st.cache_data(show_spinner=False, max_entries=600)
def _thumb(photo_id, _data):
    img = Image.open(io.BytesIO(_data))
    img.thumbnail((THUMB_EDGE, THUMB_EDGE))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=78)
    return buf.getvalue()


def _label(meta):
    when = str(meta.get("taken", ""))[:10]
    name = meta.get("area") or meta.get("name", "photo")
    return f"{name} — {when}" + (f" — {meta['caption']}" if meta.get("caption") else "")


def render(pid):
    st.markdown('<div class="section-title">Photo Library</div>', unsafe_allow_html=True)

    if not firebase.has_storage():
        st.caption("Photos are held for this session only. Connect Firebase Storage "
                   "to keep them with the project.")

    with st.expander("Add photos", expanded=False):
        with st.form("photo_form", clear_on_submit=True, border=False):
            files = st.file_uploader("Jobsite photos", type=ACCEPT,
                                     accept_multiple_files=True, key="photo_up")
            c1, c2 = st.columns(2)
            with c1:
                area = st.text_input("Area / location", placeholder="e.g. Kitchen, Level 2 East")
            with c2:
                caption = st.text_input("Caption", placeholder="e.g. MEP rough-in above ceiling")
            go = st.form_submit_button("Upload", type="primary")
        if not HEIC:
            st.caption("iPhone HEIC files aren't supported here — the iPhone converts to "
                       "JPEG automatically when you pick photos from the browser.")
        if go and files:
            with st.spinner(f"Adding {len(files)} photo{'s' if len(files) != 1 else ''}..."):
                n, problems = add_photos(pid, files, caption, area)
            st.session_state.photo_msg = (n, problems)
            st.rerun()

    msg = st.session_state.pop("photo_msg", None)
    if msg:
        if msg[0]:
            st.success(f"Added {msg[0]} photo{'s' if msg[0] != 1 else ''}.")
        for p in msg[1]:
            st.warning(p)

    photos = list_photos(pid)
    if not photos:
        st.info("No photos yet. Add jobsite photos to enable photo analysis and to check "
                "the two-week look-ahead against the field." if plans.has_ai() else
                "No photos yet. Add jobsite photos here, filed by area and date.")
        return

    areas = sorted({p.get("area") for p in photos if p.get("area")})
    c_f, c_n = st.columns([2, 3], vertical_alignment="bottom")
    with c_f:
        pick = st.selectbox("Area", ["All areas"] + areas, key="photo_area",
                            label_visibility="collapsed") if areas else "All areas"
    shown = [p for p in photos if pick == "All areas" or p.get("area") == pick]
    limit = st.session_state.get("photo_shown", PAGE)
    with c_n:
        st.caption(f"{len(shown)} photo{'s' if len(shown) != 1 else ''}"
                   f"{'' if pick == 'All areas' else ' in ' + pick} · newest first")

    visible = shown[:limit]
    for row_start in range(0, len(visible), 4):
        cols = st.columns(4)
        for col, meta in zip(cols, visible[row_start:row_start + 4]):
            with col:
                data = photo_bytes(meta)
                if data:
                    st.image(_thumb(meta["id"], data), **compat.stretch())
                else:
                    st.caption("image unavailable")
                when = str(meta.get("taken", ""))[:10]
                st.caption(f"**{(meta.get('area') or meta.get('name', ''))[:26]}** · {when}"
                           + ("" if meta.get("dated", True) else " (upload date)")
                           + (f"  \n{meta['caption'][:60]}" if meta.get("caption") else ""))
    if len(shown) > limit:
        if st.button(f"Show {min(PAGE, len(shown) - limit)} more", key="photo_more"):
            st.session_state.photo_shown = limit + PAGE
            st.rerun()

    if not plans.has_ai():
        return
    st.divider()
    st.markdown('<div class="module-tag">Photo Analysis</div>', unsafe_allow_html=True)
    focus = st.text_input("Focus the review (optional)",
                          placeholder="e.g. check fire caulking at rated walls",
                          key="photo_focus")
    top = min(24, len(shown))
    count = st.slider("Photos to analyze (newest first)", 1, top, min(6, top),
                      key="photo_limit") if top > 1 else 1

    if st.button("Analyze Photos", key="photo_analyze", type="primary"):
        with st.spinner("Reviewing photos..."):
            loaded = []
            for meta in shown[:count]:
                data = photo_bytes(meta)
                if data:
                    loaded.append((_label(meta), Image.open(io.BytesIO(data))))
            if not loaded:
                st.session_state.photo_review_msg = ("error", "Couldn't load the photos "
                                                              "for analysis.")
            else:
                try:
                    text, failed = suggestions.analyze_photos(loaded, focus)
                    payload = {"text": text, "count": len(loaded) - failed,
                               "date": datetime.now().strftime("%b %d, %Y"),
                               "newest": str(shown[0].get("taken", ""))[:10]}
                    status = projects.save_artifact(pid, "photo_review", payload,
                                                    label=f"{len(loaded)} photos")
                    st.session_state.last_photo_review = payload
                    note = projects.save_note(status)
                    if failed:
                        st.session_state.photo_review_msg = (
                            "warning", f"{failed} photo(s) could not be analyzed and are "
                                       f"not covered below.")
                    elif note:
                        st.session_state.photo_review_msg = ("warning", note)
                except Exception as e:
                    st.session_state.photo_review_msg = (
                        "error", "**Photo analysis failed** — the earlier review below is "
                                 "unchanged. " + ai.explain_error(ai.classify_error(e), e))
        st.rerun()

    msg = st.session_state.pop("photo_review_msg", None)
    if msg:
        getattr(st, msg[0])(msg[1])

    latest = st.session_state.get("last_photo_review") or \
        projects.latest_payload(pid, "photo_review")
    if latest:
        text = latest.get("text", "") if isinstance(latest, dict) else str(latest)
        with st.container(border=True, key="spcard_photo_review"):
            if isinstance(latest, dict) and latest.get("date"):
                st.caption(f"Review of {latest.get('count', '?')} photos · {latest['date']}")
            st.markdown(text)
