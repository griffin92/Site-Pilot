"""The weekly backup of the database. Start the server with APP_PASSWORD = "walnut-ridge-timber-9" in its
secrets, SP_CLASSIC=0 and SP_BACKUP=1."""
from tidy import *
import gzip
from datetime import datetime, timedelta
bad = 0
def ok(cond, text):
    global bad; bad += 0 if cond else 1; print(("ok  " if cond else "!!  ") + text)
quiet()
import sp_backup as B, sp_firebase as fb, sp_config, sp_users, sp_keep
BL = "/tmp/sp_fake_fb/blobs"
def blobs(): return sorted(f for f in os.listdir(BL) if f.startswith("backups__")) if os.path.isdir(BL) else []
cols = B.collections()
ok("projects" in cols and "rfis" in cols and not {"users", "signins", "keeps", "license"} & set(cols), f"every collection of project data is covered ({len(cols)}), and nothing about who can sign in")
ok(B.due({}) and B.due({"at": (datetime.now() - timedelta(days=8)).isoformat()}) and not B.due({"at": (datetime.now() - timedelta(days=2)).isoformat()}), "one is due when there is none, or the last is a week old")

with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(viewport={"width": 1500, "height": 1000}); pg = ctx.new_page()
    pg.goto(URL); settle(pg, 3)
    pg.get_by_placeholder("Password").fill("walnut-ridge-timber-9"); pg.get_by_role("button", name="Sign in").click(); settle(pg, 4)
    ok(blobs() == [], "an empty database is not backed up")
    pg.get_by_placeholder("Riverside Commons Tenant Fit-Out").fill("Hartley Addition")
    pg.get_by_role("button", name="Create").click(); settle(pg, 5)
    d = db(); d.setdefault("rfis", {})["r1"] = {"id": "r1", "project_id": rows("projects")[0]["id"], "subject": "Beam pocket at grid 3"}
    d.setdefault("license", {})["backups"] = {}; json.dump(d, open(DBF, "w"))      # as if the week has come round
    ctx2 = b.new_context(viewport={"width": 1500, "height": 1000}); p2 = ctx2.new_page(); p2.goto(URL); settle(p2, 3)
    p2.get_by_placeholder("Password").fill("walnut-ridge-timber-9"); p2.get_by_role("button", name="Sign in").click(); settle(p2, 6)
    got = blobs()
    ok(len(got) == 1, "the next time the program is opened, the week's backup makes itself")
    data = json.loads(gzip.decompress(open(f"{BL}/{got[0]}", "rb").read())) if got else {"data": {}}
    ok([r.get("name") for r in data["data"].get("projects", [])] == ["Hartley Addition"] and data["data"].get("rfis", [{}])[0].get("subject") == "Beam pocket at grid 3", "it holds the projects and their records")
    ok(not {"users", "keeps", "signins", "license"} & set(data["data"]) and "walnut" not in json.dumps(data), "and no accounts, passes or passwords")
    rec = db()["license"]["backups"]
    ok(len(rec.get("files") or []) == 1 and rec["files"][0]["docs"] >= 2, "what was kept is on record")
    p2.reload(); settle(p2, 5)
    ok(len(blobs()) == 1, "it is not made again on the next visit")
    pg.reload(); settle(pg, 6)
    pg.get_by_role("button", name="Settings").click(); time.sleep(1.2)
    pg.locator('[data-testid="stPopoverBody"]').get_by_text("People", exact=True).first.click(); settle(pg, 2)
    pg.get_by_text("Backups of the database", exact=True).first.click(); settle(pg, 1.5)
    ok(pg.get_by_text("made weekly, the last on", exact=False).count() >= 1, "Settings shows when the last one was made")
    pg.get_by_role("button", name="Make a backup now").click(); settle(pg, 5)
    ok(len(blobs()) == 2 and broken(pg) == 0, "and one can be made on the spot")
    b.close()
# only the latest eight are kept
import fake_fb
for name in ("is_live", "has_storage", "doc_set", "doc_get", "doc_list", "upload_bytes", "download_bytes", "delete_blob", "last_error"):
    setattr(fb, name, getattr(fake_fb, name))
t0 = datetime(2027, 1, 4, 9, 0, 0)
for i in range(10):
    B.make(t0 + timedelta(days=7 * i))
rec = B.record()
ok(len(rec["files"]) == B.KEEP and len(blobs()) == B.KEEP and rec["files"][0]["at"].startswith("2027-03-08"), f"only the latest {B.KEEP} are kept, newest first")
ok(B.fetch(rec["files"][0]["path"])[:2] == b"\x1f\x8b" and B.fetch("projects/x.pdf") is None, "a backup can be fetched to download; nothing else can be fetched this way")
print("FAILED" if bad else "ALL PASSED", bad)
