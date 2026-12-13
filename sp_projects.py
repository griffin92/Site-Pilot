"""Project directory: create, list, recall.

THE POINT OF THIS MODULE: the drawing index (sheet number -> sheet name) is
expensive to build, so it's stored with the project and reloaded instantly on
recall. Same for generated artifacts (timelines, audits, Q&A history):
computed once, recalled free.

Works with or without Firebase. Without it, projects live in session state
and vanish when the session ends -- the API is identical either way.

READS ARE CACHED PER SESSION. Streamlit reruns the whole script on every
click, and every tab renders on every rerun, so uncached lookups meant eight
or more Firestore round trips per interaction -- each one a visible stall.
This is a single-user tool, so the session's own copy is authoritative: reads
hit Firestore once, writes update both.
"""
import hashlib
import uuid
from datetime import datetime

import streamlit as st

import sp_firebase as firebase
import sp_users as users
import sp_license as license_
from sp_config import COL_PROJECTS, COL_ARTIFACTS

# Session keys that must survive a project switch. Everything else is
# project-scoped and gets cleared -- an allow-list, because a deny-list of
# "keys to clear" went stale every time a feature added one, and the last
# project's results then showed up under the next one.
KEEP_ON_SWITCH = {"_authed", "_local_projects", "_local_artifacts", "_phone",
                  "_session_photos", "_session_rfis", "_local_docs",
                  # about the person and the copy, not the project: the tutorial
                  # they are part-way through, and the accepted terms
                  "_tour", "_tour_offered", "_tour_auto", "_terms_rec",
                  # who is signed in (sp_users): changing project is not signing out
                  "_user", "_users_all", "_people_msgs", "_seen_at", "_checked_at", "_copy_settings",
                  "_totp_new", "_users_unknown",
                  # this browser's pass to stay signed in through a refresh (sp_keep)
                  "_keep_token", "_keep_rec", "_keep_tried", "_keep_send", "_keep_drop", "_keep_failed"}


def close_project():
    for k in list(st.session_state.keys()):
        if k not in KEEP_ON_SWITCH:
            st.session_state.pop(k, None)


def _local_store():
    return st.session_state.setdefault("_local_projects", {})


def _local_artifacts():
    return st.session_state.setdefault("_local_artifacts", {})


def _art_cache():
    return st.session_state.setdefault("_art_cache", {})


# ----------------------------------------------------------------- projects

def create_project(name, number="", client="", location="", notes="", job_type="commercial"):
    pid = uuid.uuid4().hex[:12]
    now = datetime.now().isoformat()
    record = {
        "id": pid,
        "name": name.strip(),
        "number": number.strip(),
        "client": client.strip(),
        "location": location.strip(),
        "notes": notes.strip(),
        "job_type": job_type,              # commercial | residential (sp_jobtype)
        "owner_email": users.email(),      # who made it ('' on a copy with no accounts)
        "members": [],                     # [{"email", "access": "edit" | "view"}]  (sp_users)
        "created": now,
        "updated": now,
        "drawing_index": {},
        "pdf_path": "",
        "pdf_name": "",
        "pdf_sig": "",
        "sheet_count": 0,
        "rfi_counter": 0,
    }
    if not firebase.doc_set(COL_PROJECTS, pid, record):
        _local_store()[pid] = record
    return record


def list_projects():
    if firebase.is_live():
        items = firebase.doc_list(COL_PROJECTS)
        return sorted(items, key=lambda p: p.get("updated", ""), reverse=True)
    return sorted(_local_store().values(), key=lambda p: p.get("updated", ""), reverse=True)


def get_project(pid):
    """Fresh read. A local copy that is NEWER than the cloud one wins: that
    only happens when a cloud write failed, and re-reading the stale cloud
    copy would silently undo the work that was salvaged."""
    if not pid:
        return None
    remote = firebase.doc_get(COL_PROJECTS, pid)
    local = _local_store().get(pid)
    if remote and local:
        return local if local.get("updated", "") > remote.get("updated", "") else remote
    return remote or local


def update_project(pid, **fields):
    """Returns where it landed: "cloud", "session", or "lost".

    "lost" means Firebase is connected but the write failed, so the change
    lives only in this browser tab. Fields are REPLACED whole (see
    firebase.doc_update) so a shorter drawing index really is shorter.
    """
    fields["updated"] = datetime.now().isoformat()
    status = "cloud"
    if not firebase.doc_update(COL_PROJECTS, pid, fields):
        store = _local_store()
        base = store.get(pid) or st.session_state.get("active_project") or {"id": pid}
        store[pid] = {**base, **fields}
        status = "lost" if firebase.is_live() else "session"
    else:
        # A later successful write supersedes any salvaged copy
        _local_store().pop(pid, None)

    active = st.session_state.get("active_project")
    if isinstance(active, dict) and active.get("id") == pid:
        active.update(fields)
    return status


def company(proj):
    """Whose name goes on what this project issues: the project's own company
    if it has one, otherwise the company this copy is licensed to, otherwise
    nothing. No name is ever assumed -- a copy in another contractor's hands
    must never print the author's employer on their paperwork."""
    return (proj or {}).get("company") or st.session_state.get("rfi_company") \
        or license_.company()


def delete_project(pid):
    firebase.doc_delete(COL_PROJECTS, pid)
    _local_store().pop(pid, None)


def peek_rfi_number(pid):
    proj = st.session_state.get("active_project") or get_project(pid) or {}
    return int(proj.get("rfi_counter", 0) or 0) + 1


def claim_rfi_number(pid, number):
    """Called when an RFI is actually issued, so discarded drafts don't leave
    gaps in the log -- a gap in RFI numbering gets questioned at closeout."""
    return update_project(pid, rfi_counter=int(number))


# ---------------------------------------------------------------- drawings

def pdf_signature(file_bytes, pages):
    """Identity of a drawing set: content hash + page count."""
    return f"{hashlib.sha1(file_bytes).hexdigest()[:16]}:{int(pages)}"


def save_drawing_index(pid, index):
    return update_project(pid, drawing_index=index, sheet_count=len(index))


def save_pdf(pid, file_bytes, filename, signature=""):
    """Stores the drawing PDF. Returns "cloud", "session" (no Storage
    configured) or "failed" (Storage configured but the upload didn't land)."""
    fields = {"pdf_name": filename, "pdf_sig": signature}
    path = firebase.upload_bytes(f"projects/{pid}/drawings/{filename}", file_bytes,
                                 "application/pdf")
    if path:
        fields["pdf_path"] = path
        update_project(pid, **fields)
        return "cloud"
    update_project(pid, **fields)
    return "failed" if firebase.has_storage() else "session"


def load_pdf(pid):
    proj = st.session_state.get("active_project") or get_project(pid) or {}
    path = proj.get("pdf_path")
    return firebase.download_bytes(path) if path else None


# --------------------------------------------------------------- artifacts

def save_artifact(pid, kind, payload, label=""):
    """kind: timeline | audit | takeoff | estimate | qa | lookahead | photo_review

    Returns "cloud", "session" or "lost" -- same meaning as update_project.
    The session copy is always kept, so the result stays on screen either way.
    """
    aid = uuid.uuid4().hex[:12]
    record = {
        "id": aid,
        "project_id": pid,
        "kind": kind,
        "label": label,
        "payload": payload,
        "created": datetime.now().isoformat(),
    }
    status = "cloud"
    if not firebase.doc_set(COL_ARTIFACTS, aid, record):
        _local_artifacts().setdefault(pid, []).append(record)
        status = "lost" if firebase.is_live() else "session"
    cache = _art_cache()
    if (pid, kind) in cache:
        cache[(pid, kind)].insert(0, record)
    else:
        cache[(pid, kind)] = [record] + _fetch_artifacts(pid, kind, skip_id=aid)
    return status


def _fetch_artifacts(pid, kind, skip_id=None):
    if firebase.is_live():
        items = firebase.doc_list(COL_ARTIFACTS, where=[("project_id", "==", pid),
                                                        ("kind", "==", kind)])
        # plus anything that failed to upload this session
        items += [a for a in _local_artifacts().get(pid, []) if a.get("kind") == kind]
    else:
        items = [a for a in _local_artifacts().get(pid, []) if a.get("kind") == kind]
    seen, out = set(), []
    for a in items:
        if a.get("id") in seen or a.get("id") == skip_id:
            continue
        seen.add(a.get("id"))
        out.append(a)
    return sorted(out, key=lambda a: a.get("created", ""), reverse=True)


def delete_artifacts(pid, kind, match=None):
    """Delete a project's saved results of one kind: all of them, or only those
    `match(record)` picks. Every saved copy goes (older runs too), so the one
    before does not come back in its place. Returns (how many went, True if
    none were left behind in the cloud)."""
    gone, clean = 0, True
    for a in list(_fetch_artifacts(pid, kind)):
        if match and not match(a):
            continue
        if firebase.is_live() and not firebase.doc_delete(COL_ARTIFACTS, a.get("id")):
            if a not in _local_artifacts().get(pid, []):
                clean = False
                continue
        local = _local_artifacts().get(pid, [])
        local[:] = [x for x in local if x.get("id") != a.get("id")]
        gone += 1
    _art_cache().pop((pid, kind), None)
    return gone, clean


def list_artifacts(pid, kind):
    """Artifacts of one kind for a project, newest first. The kind goes INTO
    the query so each stays well inside Firestore's result cap."""
    cache = _art_cache()
    if (pid, kind) not in cache:
        cache[(pid, kind)] = _fetch_artifacts(pid, kind)
    return cache[(pid, kind)]


def latest_artifact(pid, kind):
    items = list_artifacts(pid, kind)
    return items[0] if items else None


def latest_payload(pid, kind, default=None):
    item = latest_artifact(pid, kind)
    return item.get("payload", default) if item else default


SAVE_NOTES = {
    "session": "Kept for this session only — cloud storage isn't connected.",
    "lost": "**Could not save to the cloud.** This result is on screen for this "
            "session only. Check your connection and run it again to keep it.",
}


def save_note(status):
    """Warning text for a save status, or None when it landed in the cloud."""
    if status == "lost" and license_.read_only():
        return firebase.VIEW_ONLY
    if status == "lost" and users.view_only():
        return users.VIEW_ONLY
    if status == "lost" and str(firebase.last_error() or "").startswith(firebase.CONFLICT):
        return firebase.last_error()
    if status == "lost":
        err = firebase.last_error()
        return SAVE_NOTES["lost"] + (f" ({err[:140]})" if err else "")
    return None
