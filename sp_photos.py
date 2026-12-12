"""Jobsite photographs and video, filed by room, with AI analysis of the
photographs.

A batch from the camera roll (a phone, or glasses that import to it) goes in
at once: each photograph is dated by when it was taken, and the whole batch is
filed under one room. A star marks the files worth finding again.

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

import sp_ui as ui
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
VIDEO = {"mp4": "video/mp4", "mov": "video/quicktime", "m4v": "video/mp4", "webm": "video/webm"}
VIDEO_MAX = 300 * 1024 * 1024        # matches server.maxUploadSize in .streamlit/config.toml
VIDEO_SESSION_MAX = 40 * 1024 * 1024  # with no cloud storage a video is held in memory
NO_ROOM = "(no room)"


def is_video(meta):
    return meta.get("kind") == "video"


def _ext(name):
    return str(name or "").rsplit(".", 1)[-1].lower() if "." in str(name or "") else ""


def _mb(n):
    return f"{n / 1048576:.0f} MB" if n >= 1048576 else f"{max(1, round(n / 1024))} KB"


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


def add_media(pid, files, caption="", area="", fav=False):
    """Photographs and videos in one batch -> (added, problems, new_ids)."""
    added, problems, ids = 0, [], []
    cache = st.session_state.get("_photo_list", {}).get(pid)
    for f in files:
        ext = _ext(f.name)
        phid = uuid.uuid4().hex[:12]
        now = datetime.now().isoformat()
        meta = {"id": phid, "project_id": pid, "name": f.name, "caption": caption.strip(),
                "area": area.strip(), "uploaded": now}
        if fav:
            meta["fav"] = True
        if ext in VIDEO:
            size = getattr(f, "size", None) or len(f.getvalue())
            if size > VIDEO_MAX:
                problems.append(f"{f.name}: {_mb(size)} is over the {_mb(VIDEO_MAX)} limit for one video")
                continue
            if not firebase.has_storage() and size > VIDEO_SESSION_MAX:
                problems.append(f"{f.name}: without cloud storage a video over {_mb(VIDEO_SESSION_MAX)} "
                                f"can't be held")
                continue
            data, mime = f.getvalue(), VIDEO[ext]
            # a video carries its time in UTC and the job's time zone isn't known
            # here, so it is filed by the day it was uploaded and says so
            meta.update(kind="video", mime=mime, size=size, taken=now, dated=False)
            where = f"projects/{pid}/videos/{phid}.{ext}"
        else:
            try:
                data, taken = _prepare(f)
            except Exception as e:
                problems.append(f"{f.name}: couldn't be read as an image ({str(e)[:80]})")
                continue
            mime = "image/jpeg"
            meta.update(taken=taken or now, dated=bool(taken))
            where = f"projects/{pid}/photos/{phid}.jpg"
        path = firebase.upload_bytes(where, data, mime)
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
        ids.append(phid)
    return added, problems, ids


def add_photos(pid, files, caption="", area=""):
    """Returns (added, problems)."""
    return add_media(pid, files, caption, area)[:2]


def list_media(pid):
    """Every photograph and video on the job, newest first."""
    store = st.session_state.setdefault("_photo_list", {})
    if pid not in store:
        remote = firebase.doc_list(COL_PHOTOS, where=("project_id", "==", pid), limit=1000) \
            if firebase.is_live() else []
        ids = {p.get("id") for p in remote}
        store[pid] = remote + [p for p in _session_photos(pid) if p.get("id") not in ids]
    return sorted(store[pid], key=lambda p: p.get("taken", ""), reverse=True)


def list_photos(pid):
    """Photographs only: what the daily report, the records and the AI use."""
    return [p for p in list_media(pid) if not is_video(p)]


def _write(meta, fields):
    """Change a few fields of one file -> '' or why it wasn't saved."""
    meta.update(fields)
    if not meta.get("path"):
        return ""
    if firebase.doc_set(COL_PHOTOS, meta["id"], fields):
        return ""
    return "That change wasn't saved to the cloud: " + (firebase.last_error() or "the save was refused") + "."


def set_fav(meta, on):
    return _write(meta, {"fav": bool(on)})


def refile(meta, area, caption):
    return _write(meta, {"area": area.strip(), "caption": caption.strip()})


def remove(pid, meta):
    """Take a file off the job for good -> '' or why not."""
    if meta.get("path"):
        if not firebase.doc_delete(COL_PHOTOS, meta["id"]):
            return "It wasn't removed: " + (firebase.last_error() or "the change was refused") + "."
        firebase.delete_blob(meta["path"])
    for held in (st.session_state.get("_photo_list", {}).get(pid, []), _session_photos(pid)):
        held[:] = [p for p in held if p.get("id") != meta.get("id")]
    return ""


def places(proj, media):
    """The rooms to file under: the job's room list, then any other place
    already used on this job."""
    import sp_photowalk as photowalk       # it imports this module
    listed = photowalk.rooms(proj)
    seen = {r.lower() for r in listed}
    extra = sorted({p.get("area") for p in media if p.get("area") and p["area"].lower() not in seen})
    return listed + extra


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


def _play(meta):
    """Stream from storage when a link can be made; otherwise hand over the bytes."""
    src = firebase.signed_url(meta["path"]) if meta.get("path") else None
    if not src:
        src = photo_bytes(meta)
    if src:
        st.video(src, format=meta.get("mime") or "video/mp4")
    else:
        st.caption("video unavailable")


def render(proj):
    pid = proj["id"]
    ui.title("Photo Library", "Photographs and video, filed by room. Pick a whole batch from the camera roll "
                              "at once; a star marks the ones worth finding again.", modern="Photos")

    if not firebase.has_storage():
        st.caption("Photos are held for this session only. Connect Firebase Storage "
                   "to keep them with the project.")

    media = list_media(pid)
    rooms = places(proj, media)
    last = st.session_state.get("photo_last_room")
    with st.expander("Add photos and videos", expanded=False):
        with st.form("photo_form", clear_on_submit=True, border=False):
            files = st.file_uploader("Photographs and videos", type=ACCEPT + list(VIDEO),
                                     accept_multiple_files=True, key="photo_up")
            c1, c2 = st.columns(2)
            with c1:
                room = st.selectbox("File under", [NO_ROOM] + rooms,
                                    index=(rooms.index(last) + 1) if last in rooms else 0)
                other = st.text_input("Or a place not on the list", placeholder="e.g. Front porch")
            with c2:
                caption = st.text_input("Caption", placeholder="e.g. Rough plumbing before insulation")
                star = st.checkbox("Star these as important")
            go = st.form_submit_button("Upload", type="primary")
        st.caption(f"Choose as many as you like; the whole batch is filed under the one room. "
                   f"One video can be up to {_mb(VIDEO_MAX)}."
                   + ("" if HEIC else " iPhone HEIC files aren't supported here — the iPhone converts to "
                                      "JPEG automatically when you pick photos from the browser."))
        if go and files:
            area = " ".join(other.split())[:60] or ("" if room == NO_ROOM else room)
            with st.spinner(f"Adding {len(files)} file{'s' if len(files) != 1 else ''}..."):
                n, problems, _ = add_media(pid, files, caption, area, fav=star)
            st.session_state.photo_last_room = area
            st.session_state.photo_msg = (n, problems, area)
            st.rerun()

    msg = st.session_state.pop("photo_msg", None)
    if msg:
        if msg[0]:
            st.success(f"Added {msg[0]} file{'s' if msg[0] != 1 else ''}"
                       + (f" to {msg[2]}." if len(msg) > 2 and msg[2] else "."))
        for p in msg[1]:
            st.warning(p)
    note = st.session_state.pop("photo_note", None)
    if note:
        st.warning(note)

    if not media:
        st.info("No photos yet. Add jobsite photos to enable photo analysis and to check "
                "the two-week look-ahead against the field." if plans.has_ai() else
                "No photos or videos yet. Add them here, filed by room and date.")
        return

    count = {}
    for p in media:
        count[p.get("area") or NO_ROOM] = count.get(p.get("area") or NO_ROOM, 0) + 1
    used = [r for r in rooms if r in count] + ([NO_ROOM] if NO_ROOM in count else [])
    stars = sum(1 for p in media if p.get("fav"))
    vids = sum(1 for p in media if is_video(p))
    # The counts are part of each label, and a widget whose labels change can
    # start over, so the choice is also held here and handed back as the default.
    opts, kinds = ["All rooms"] + used, ["Everything", "Starred", "Videos"]
    held_room = st.session_state.get("photo_room")
    held_show = st.session_state.get("photo_kind")
    c_f, c_s = st.columns([2, 3], vertical_alignment="bottom")
    with c_f:
        pick = st.selectbox("Room", opts, key="photo_area", index=opts.index(held_room) if held_room in opts else 0,
                            format_func=lambda r: r if r == "All rooms" else f"{r} ({count[r]})")
    with c_s:
        show = st.radio("Show", kinds, horizontal=True, key="photo_show",
                        index=kinds.index(held_show) if held_show in kinds else 0,
                        format_func=lambda v: {"Starred": f"★ Starred ({stars})",
                                               "Videos": f"Videos ({vids})"}.get(v, v),
                        label_visibility="collapsed")
    st.session_state.photo_room, st.session_state.photo_kind = pick, show
    in_room = [p for p in media if pick == "All rooms" or (p.get("area") or NO_ROOM) == pick]
    shown = [p for p in in_room if show == "Everything" or (show == "Starred" and p.get("fav"))
             or (show == "Videos" and is_video(p))]
    limit = st.session_state.get("photo_shown", PAGE)
    st.caption(f"{len(shown)} file{'s' if len(shown) != 1 else ''}"
               f"{'' if pick == 'All rooms' else ' in ' + pick} · newest first")
    if not shown:
        st.info("Nothing starred here yet. The star under a file marks it." if show == "Starred"
                else "No videos here yet." if show == "Videos" else "Nothing filed here yet.")

    visible = shown[:limit]
    playing = st.session_state.get("photo_playing")
    for row_start in range(0, len(visible), 4):
        cols = st.columns(4)
        for col, meta in zip(cols, visible[row_start:row_start + 4]):
            with col:
                if is_video(meta):
                    if playing == meta["id"]:
                        _play(meta)
                    else:
                        with st.container(border=True):
                            st.markdown(f"**▶ Video**  \n{_mb(meta.get('size') or 0)}")
                            if st.button("Play", key=f"ph_play_{meta['id']}", **compat.stretch()):
                                st.session_state.photo_playing = meta["id"]
                                st.rerun()
                else:
                    data = photo_bytes(meta)
                    if data:
                        st.image(_thumb(meta["id"], data), **compat.stretch())
                    else:
                        st.caption("image unavailable")
                when = str(meta.get("taken", ""))[:10]
                st.caption(f"**{(meta.get('area') or meta.get('name', ''))[:26]}** · {when}"
                           + ("" if meta.get("dated", True) else " (upload date)")
                           + (f"  \n{meta['caption'][:60]}" if meta.get("caption") else ""))
                on = bool(meta.get("fav"))
                if st.button("★ Starred" if on else "☆ Star", key=f"ph_star_{meta['id']}",
                             help="Starred files are the ones to find again: one tap on "
                                  "Starred above shows only these."):
                    why = set_fav(meta, not on)
                    if why:
                        st.session_state.photo_note = why
                    st.rerun()
    if len(shown) > limit:
        if st.button(f"Show {min(PAGE, len(shown) - limit)} more", key="photo_more"):
            st.session_state.photo_shown = limit + PAGE
            st.rerun()

    if shown:
        with st.expander("Move a file to another room, or remove it"):
            by_id = {p["id"]: p for p in shown}
            fid = st.selectbox("File", list(by_id), key="photo_fix",
                               format_func=lambda i: ("Video: " if is_video(by_id[i]) else "")
                               + _label(by_id[i]) + f" ({by_id[i].get('name', '')[:30]})")
            meta = by_id[fid]
            with st.form(f"photo_fix_{fid}", border=False):
                c1, c2 = st.columns(2)
                now_in = meta.get("area") or NO_ROOM
                opts = [NO_ROOM] + rooms + ([now_in] if now_in not in [NO_ROOM] + rooms else [])
                to = c1.selectbox("Move to", opts, index=opts.index(now_in))
                cap = c2.text_input("Its caption", value=meta.get("caption", ""))
                gone = st.checkbox("Remove this file from the job for good")
                if st.form_submit_button("Save"):
                    why = remove(pid, meta) if gone else refile(meta, "" if to == NO_ROOM else to, cap)
                    if why:
                        st.session_state.photo_note = why
                    st.rerun()

    shown = [p for p in shown if not is_video(p)]       # the review below reads photographs
    if not shown:
        return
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
