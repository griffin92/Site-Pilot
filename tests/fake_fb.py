"""File-backed fake of sp_firebase, so 'cloud' paths survive a browser-session change."""
import json, os
ROOT = "/tmp/sp_fake_fb"; os.makedirs(ROOT + "/blobs", exist_ok=True)
DB = ROOT + "/db.json"; MODE = ROOT + "/mode"
_err = {"e": None}
def _mode(): return open(MODE).read().strip() if os.path.exists(MODE) else "up"
def _load(): return json.load(open(DB)) if os.path.exists(DB) else {}
def _save(d): json.dump(d, open(DB, "w"))
def _check(v, depth=0):
    if isinstance(v, list):
        for x in v:
            if isinstance(x, list): raise ValueError("Nested arrays are not supported")
            _check(x)
    elif isinstance(v, dict):
        for x in v.values(): _check(x)
def _merge(a, b):
    for k, v in b.items():
        if isinstance(v, dict) and isinstance(a.get(k), dict): _merge(a[k], v)
        else: a[k] = v
def is_live(): return True
def has_storage(): return True
def status_note(): return "Cloud sync active"
def last_error(): return _err["e"]
def _w(fn):
    try:
        if _mode() == "down": raise RuntimeError("503 fake firestore unavailable")
        fn(); return True
    except Exception as e:
        _err["e"] = str(e); return False
def doc_set(c, i, data):
    def f():
        _check(data); json.dumps(data); d = _load(); _merge(d.setdefault(c, {}).setdefault(i, {}), json.loads(json.dumps(data))); _save(d)
    return _w(f)
def doc_update(c, i, fields):
    def f():
        _check(fields); d = _load(); d.setdefault(c, {}).setdefault(i, {}).update(json.loads(json.dumps(fields))); _save(d)
    return _w(f)
def doc_get(c, i):
    open(ROOT + "/reads", "a").write(f"get {c}/{i}\n")
    return _load().get(c, {}).get(i)
def doc_list(c, where=None, order_by=None, limit=200):
    open(ROOT + "/reads", "a").write(f"list {c} {where}\n")
    if _mode() == "down": _err["e"] = "503 fake firestore unavailable"; return []
    clauses = [where] if isinstance(where, tuple) else list(where or [])
    out = []
    for i, doc in _load().get(c, {}).items():
        if all(doc.get(f) == v for f, _, v in clauses): out.append({**doc, "_id": i})
    return out[:limit]
def doc_delete(c, i):
    d = _load(); d.get(c, {}).pop(i, None); _save(d); return True
def upload_bytes(path, data, content_type=""):
    if _mode() == "down": _err["e"] = "503 storage unavailable"; return None
    fp = ROOT + "/blobs/" + path.replace("/", "__"); open(fp, "wb").write(data); return path
def download_bytes(path):
    open(ROOT + "/reads", "a").write(f"blob {path}\n")
    fp = ROOT + "/blobs/" + path.replace("/", "__")
    return open(fp, "rb").read() if os.path.exists(fp) else None
def delete_blob(path):
    fp = ROOT + "/blobs/" + path.replace("/", "__")
    if os.path.exists(fp): os.remove(fp)
    return True
