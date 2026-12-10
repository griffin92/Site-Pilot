"""Firebase layer with graceful degradation.

DESIGN INTENT: the app must run fully without Firebase configured. If
credentials are absent, everything falls back to Streamlit session state --
you lose persistence between sessions, but nothing breaks and no code path
has to care which mode it's in. Add credentials later and persistence turns
on with no code changes.

Call is_live() if you need to tell the user which mode they're in.
"""
import functools
import json
import streamlit as st

_FB = {"app": None, "db": None, "bucket": None, "live": False, "error": None}


def _init():
    """Initialise once per process. Safe to call repeatedly."""
    if _FB["app"] is not None or _FB["error"] is not None:
        return

    try:
        creds_raw = st.secrets.get("FIREBASE_SERVICE_ACCOUNT")
        bucket_name = st.secrets.get("FIREBASE_STORAGE_BUCKET")
    except Exception:
        creds_raw, bucket_name = None, None

    if not creds_raw:
        _FB["error"] = "not_configured"
        return

    try:
        import firebase_admin
        from firebase_admin import credentials, firestore, storage

        # Accept either a TOML table or a pasted JSON string
        creds_dict = json.loads(creds_raw) if isinstance(creds_raw, str) else dict(creds_raw)

        if not firebase_admin._apps:
            cred = credentials.Certificate(creds_dict)
            opts = {"storageBucket": bucket_name} if bucket_name else None
            _FB["app"] = firebase_admin.initialize_app(cred, opts)
        else:
            _FB["app"] = firebase_admin.get_app()

        _FB["db"] = firestore.client()
        _FB["bucket"] = storage.bucket() if bucket_name else None
        _FB["live"] = True
    except Exception as e:
        _FB["error"] = str(e)


def is_live() -> bool:
    _init()
    return _FB["live"]


def status_note() -> str:
    _init()
    if _FB["live"]:
        return "Cloud sync active"
    if _FB["error"] == "not_configured":
        return "Session only — add Firebase credentials to save projects between sessions"
    return f"Session only — Firebase error: {_FB['error']}"


def has_storage() -> bool:
    """Storage requires the Blaze plan; Firestore alone works on Spark."""
    _init()
    return _FB["live"] and _FB["bucket"] is not None


# ---------------------------------------------------------------- Firestore

def _fail(e):
    """Every failed operation leaves its cause behind. Returning a bare
    False/None/[] made a quota-exhausted or unreachable Firestore look
    exactly like 'nothing saved here yet'."""
    _FB["last_error"] = str(e)[:300]


def doc_set(collection, doc_id, data):
    """Create or MERGE. Nested maps merge key-by-key -- right for adding
    fields, wrong for replacing a map (see doc_update)."""
    _init()
    if not _FB["live"]:
        return False
    try:
        _FB["db"].collection(collection).document(doc_id).set(data, merge=True)
        return True
    except Exception as e:
        _fail(e)
        return False


def doc_update(collection, doc_id, fields):
    """Replace the given top-level fields WHOLE.

    set(merge=True) merges maps, so saving a 40-sheet index over a 100-sheet
    one left sheets 41-100 behind forever. update() swaps the field outright.
    Falls back to a merge-set when the document doesn't exist yet.
    """
    _init()
    if not _FB["live"]:
        return False
    try:
        ref = _FB["db"].collection(collection).document(doc_id)
        try:
            ref.update(fields)
        except Exception as e:
            if "not found" not in str(e).lower() and "no document" not in str(e).lower():
                raise
            ref.set(fields, merge=True)
        return True
    except Exception as e:
        _fail(e)
        return False


def doc_get(collection, doc_id):
    _init()
    if not _FB["live"]:
        return None
    try:
        snap = _FB["db"].collection(collection).document(doc_id).get()
        return snap.to_dict() if snap.exists else None
    except Exception as e:
        _fail(e)
        return None


def doc_list(collection, where=None, order_by=None, limit=200):
    """where: a (field, op, value) tuple, or a list of them.

    Several equality filters are fine without a composite index -- Firestore
    merges single-field indexes for those. An order_by alongside a filter is
    NOT, so ordering is deliberately left to the caller in Python; adding it
    here would throw on a missing index and, because failures return [], would
    look exactly like "you have no saved timeline".
    """
    _init()
    if not _FB["live"]:
        return []
    try:
        q = _FB["db"].collection(collection)
        clauses = []
        if where:
            clauses = [where] if isinstance(where, tuple) else list(where)
        for c in clauses:
            # Positional .where(field, op, value) is deprecated in current
            # firebase-admin and warns loudly; FieldFilter is the supported
            # form. Fall back for older installs.
            try:
                from google.cloud.firestore_v1.base_query import FieldFilter
                q = q.where(filter=FieldFilter(c[0], c[1], c[2]))
            except ImportError:
                q = q.where(c[0], c[1], c[2])
        if order_by:
            q = q.order_by(order_by)
        docs = q.limit(limit).stream()
        out = []
        for d in docs:
            item = d.to_dict() or {}
            item["_id"] = d.id
            out.append(item)
        return out
    except Exception as e:
        _fail(e)
        return []


def last_error():
    return _FB.get("last_error")


def doc_delete(collection, doc_id):
    _init()
    if not _FB["live"]:
        return False
    try:
        _FB["db"].collection(collection).document(doc_id).delete()
        return True
    except Exception as e:
        _fail(e)
        return False


# ------------------------------------------------------------------ Storage

def upload_bytes(path, data, content_type="application/octet-stream"):
    """Returns the storage path on success, None otherwise."""
    _init()
    if not has_storage():
        return None
    try:
        blob = _FB["bucket"].blob(path)
        # Default timeout is 60s, which a 60 MB drawing set on jobsite
        # internet will not make.
        blob.upload_from_string(data, content_type=content_type, timeout=900)
        return path
    except Exception as e:
        _fail(e)
        return None


def download_bytes(path):
    _init()
    if not has_storage():
        return None
    try:
        blob = _FB["bucket"].blob(path)
        if not blob.exists():
            _fail("file not found in storage")
            return None
        return blob.download_as_bytes(timeout=900)
    except Exception as e:
        _fail(e)
        return None


def delete_blob(path):
    _init()
    if not has_storage():
        return False
    try:
        _FB["bucket"].blob(path).delete()
        return True
    except Exception as e:
        _fail(e)
        return False


# ------------------------------------------------------------ view-only copies
# When a copy's license has ended (sp_license), it can still be read, exported
# and printed, but nothing new is saved. That is enforced here, at the one
# place every save passes through, rather than by greying out a hundred
# buttons: a button somebody forgets to grey out would still write.

VIEW_ONLY = "This copy is view only because its license has ended; the change was not saved."


def _view_only():
    try:
        import sp_license
        return sp_license.read_only()
    except Exception:
        return False


def guard(fn, refused=False):
    """Wrap a function that writes so it refuses on a view-only copy."""
    @functools.wraps(fn)
    def inner(*args, **kwargs):
        if _view_only():
            _fail(VIEW_ONLY)
            return refused
        # People (sp_users): someone given a project to VIEW saves nothing on it,
        # and whoever does save leaves their name on the record. A person's own
        # account (a new password, the time they signed in) is not project work.
        own = bool(args) and args[0] == "users"
        if not own:
            try:
                import sp_users
                if sp_users.view_only():
                    _fail(sp_users.VIEW_ONLY)
                    return refused
                if fn.__name__ in ("doc_set", "doc_update") and len(args) >= 3 and isinstance(args[2], dict):
                    args = (args[0], args[1], {**args[2], **sp_users.stamp()}) + tuple(args[3:])
            except Exception:
                pass                    # never in the way of a save
        return fn(*args, **kwargs)
    inner._guarded = True
    return inner


doc_set, doc_update, doc_delete = guard(doc_set), guard(doc_update), guard(doc_delete)
upload_bytes, delete_blob = guard(upload_bytes, None), guard(delete_blob)
