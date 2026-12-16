"""A copy of the database, kept weekly and on request.

WHY. Everything the program knows about a job -- the schedule and its
versions, daily reports, RFIs, the punch list, inspections, measurements --
lives in one database. A mistaken delete, a bad import or a lost Google
account takes all of it. A backup that somebody has to remember to make is
not made; this one makes itself.

WHAT. Every record in every collection of project data, written as one
compressed JSON file to the copy's own storage under backups/, once a week,
the first time an owner opens the program that week. The last eight are kept.
An owner can also make one on the spot and download any of them (Settings,
Security for the whole copy).

WHAT IT IS NOT. It holds records, not files: drawing sets, photographs and
video stay where they are in storage. It leaves out accounts, sign-in records
and browser passes on purpose -- a backup that can be downloaded should not
carry password hashes. And there is no "restore" button: putting a backup
back over a live database is not something to do by accident. The file is
plain JSON, collection by collection, and can be put back by hand or by script.
"""
import gzip
import json
import os
import sys
from datetime import datetime, timedelta

import sp_firebase as firebase

ENABLED = os.environ.get("SP_BACKUP", "1") != "0"     # the weekly one; on request always works
EVERY_DAYS = 7
KEEP = 8
PER_COLLECTION = 20000
_LEFT_OUT = {"users", "signins", "keeps", "license", "signlinks"}     # who can get in, by any door
_WHERE = ("license", "backups")           # the record of what has been kept


def collections():
    """Every collection of project data the program writes to: each module's
    COL_ names, less the ones about who can sign in."""
    found = set()
    for name, mod in list(sys.modules.items()):
        if not name.startswith("sp_") or mod is None:
            continue
        for attr, value in vars(mod).items():
            if attr.startswith("COL_") and isinstance(value, str) and value:
                found.add(value)
    return sorted(found - _LEFT_OUT)


def _plain(value):
    """Database values as JSON can carry them."""
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_plain(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def snapshot(now=None):
    """(bytes, facts): the whole of the project data, compressed.
    facts: {"at", "docs", "collections": {name: count}, "short": [names cut off]}."""
    now = now or datetime.now()
    data, counts, short = {}, {}, []
    for col in collections():
        rows = firebase.doc_list(col, limit=PER_COLLECTION) or []
        if len(rows) >= PER_COLLECTION:
            short.append(col)
        if rows:
            data[col] = [_plain(r) for r in rows]
            counts[col] = len(rows)
    facts = {"at": now.isoformat(timespec="seconds"), "docs": sum(counts.values()),
             "collections": counts, "short": short}
    body = json.dumps({"made": facts["at"], "what": "Site Pilot database backup", "facts": facts, "data": data},
                      ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return gzip.compress(body, 6), facts


def record():
    """What has been kept: {"at": last time, "files": [{"path", "at", "docs", "size"}], newest first}."""
    if not firebase.is_live():
        return {}
    got = firebase.doc_get(*_WHERE) or {}
    got["files"] = sorted(got.get("files") or [], key=lambda f: f.get("at", ""), reverse=True)
    return got


def due(rec, now=None):
    now = now or datetime.now()
    try:
        last = datetime.fromisoformat(str(rec.get("at") or ""))
    except ValueError:
        return True
    return now - last >= timedelta(days=EVERY_DAYS)


def make(now=None):
    """Make one now and keep it. Returns (file record, problem text)."""
    if not (firebase.is_live() and firebase.has_storage()):
        return None, "There is no cloud storage on this copy to keep a backup in."
    now = now or datetime.now()
    blob, facts = snapshot(now)
    if not facts["docs"]:
        return None, "There is nothing in the database to back up yet."
    path = f"backups/sitepilot-{now:%Y-%m-%d-%H%M%S}.json.gz"
    if not firebase.upload_bytes(path, blob, "application/gzip"):
        return None, f"The backup could not be saved ({firebase.last_error() or 'no detail available'})."
    mine = {"path": path, "at": facts["at"], "docs": facts["docs"], "size": len(blob),
            "short": facts["short"]}
    files = [mine] + [f for f in record().get("files") or [] if f.get("path") != path]
    for old in files[KEEP:]:
        firebase.delete_blob(old.get("path"))
    firebase.doc_set(_WHERE[0], _WHERE[1], {"at": facts["at"], "files": files[:KEEP]})
    return mine, ""


def weekly(now=None):
    """Called when an owner opens the program: makes the week's backup if it is
    due. Never raises and never says anything -- a backup must not be able to
    stop anyone from opening a job. Returns the file record when one was made."""
    try:
        if not (ENABLED and firebase.is_live() and firebase.has_storage()):
            return None
        rec = record()
        if not due(rec, now):
            return None
        # Marked as tried first: if this is slow or fails, it is not tried again on every click.
        firebase.doc_set(_WHERE[0], _WHERE[1], {"tried": (now or datetime.now()).isoformat(timespec="seconds")})
        try:
            tried = datetime.fromisoformat(str(rec.get("tried") or ""))
            if (now or datetime.now()) - tried < timedelta(hours=6):
                return None
        except ValueError:
            pass
        return make(now)[0]
    except Exception:
        return None


def fetch(path):
    return firebase.download_bytes(path) if str(path or "").startswith("backups/") else None
