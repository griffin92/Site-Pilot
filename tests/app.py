import os, sys, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT); sys.path.insert(0, os.path.dirname(__file__))
os.chdir(ROOT)
# The scripts written before sheets were named from their own text expect the AI to name them
# (and press the Index button). Start the server with SP_TEXT_INDEX=1 to test the text reader.
os.environ.setdefault("SP_TEXT_INDEX", "0")
os.environ.setdefault("SP_CLASSIC", "1")        # and the layout from before the tidy-up (see sp_ui)
os.environ.setdefault("SP_TZ", "UTC")           # the checks compare against this machine's own clock
os.environ.setdefault("SP_OCR", "0")            # older checks: no reading of sheets as pictures
os.environ.setdefault("SP_BACKUP", "0")         # older checks count reads: no weekly backup at start-up
os.environ.setdefault("SP_AUTOLOAD", "0")       # they press "Load saved drawings"
import fake_genai
from google import genai
genai.Client = fake_genai.Client
if os.environ.get("SP_FAKE_FB"):
    import fake_fb, sp_firebase
    for name in ("is_live","has_storage","status_note","last_error","doc_set","doc_update","doc_get","doc_list","doc_delete","upload_bytes","download_bytes","delete_blob"):
        fn = getattr(fake_fb, name)
        if name in ("doc_set", "doc_update", "doc_delete", "upload_bytes", "delete_blob") and hasattr(sp_firebase, "guard"):
            fn = sp_firebase.guard(fn, None if name == "upload_bytes" else False)     # as the real module does
        if name in ("doc_get", "doc_list") and hasattr(sp_firebase, "watch"):
            fn = sp_firebase.watch(fn)                                                # as the real module does
        setattr(sp_firebase, name, fn)
if os.environ.get("SP_TIMING"):
    import sp_viewer, sp_ai_panel, sp_estimator, sp_photos, sp_rfi_panel, sp_daily, sp_punch
    def _wrap(mod, fn):
        orig = getattr(mod, fn)
        if getattr(orig, "_timed", False): return
        def timed(*a, **k):
            t = time.perf_counter()
            try: return orig(*a, **k)
            finally: open("/tmp/sp_timing.log", "a").write(f"{mod.__name__}.{fn} {1000*(time.perf_counter()-t):.0f}\n")
        timed._timed = True; setattr(mod, fn, timed)
    for mod, fns in ((sp_viewer, ["sheet_picker","render","measurement_log","thumbnail_rail","sheet_links"]), (sp_ai_panel, ["render"]), (sp_estimator, ["render"]), (sp_photos, ["render"]), (sp_rfi_panel, ["render"]), (sp_daily, ["render"]), (sp_punch, ["render", "pins_for", "maybe_dialog"])):
        for fn in fns: _wrap(mod, fn)
    _t0 = time.perf_counter()
import sp_daily as _d
def _fake_http(url, timeout=5):
    if os.path.exists("/tmp/sp_wx_down"): raise OSError("network unreachable")
    if "geocoding" in url:
        return {"results": [{"name": "Annapolis", "admin1": "Maryland", "country_code": "US", "latitude": 38.9784, "longitude": -76.4922},
                            {"name": "Annapolis", "admin1": "Missouri", "country_code": "US", "latitude": 37.36, "longitude": -90.69}]}
    return {"daily": {"weather_code": [63], "temperature_2m_max": [51.6], "temperature_2m_min": [40.9], "precipitation_sum": [0.35], "wind_speed_10m_max": [13.7]}}
_d._http_json = _fake_http
if os.path.exists("/tmp/sp_break"):                 # force one section to fail
    import importlib as _il
    _bm = _il.import_module(open("/tmp/sp_break").read().strip())
    if not getattr(_bm.render, "_broken", False):
        def _boom(*a, **k): raise RuntimeError("forced failure for the test")
        _boom._broken = True; _boom._orig = _bm.render; _bm.render = _boom
else:
    for _n in ("sp_daily", "sp_ai_panel", "sp_punch"):
        _bm = sys.modules.get(_n)
        if _bm and getattr(_bm.render, "_broken", False): _bm.render = _bm.render._orig
for _n, _mod in list(sys.modules.items()):          # so the app's own loader doesn't take these for stale and drop the fakes
    if _n.startswith("sp_") and not hasattr(_mod, "_sp_loaded"): _mod._sp_loaded = time.time()
exec(compile(open(os.path.join(ROOT, "SitePilotAI_Cloud.py")).read(), "SitePilotAI_Cloud.py", "exec"))
if os.environ.get("SP_TIMING"):
    open("/tmp/sp_timing.log", "a").write(f"TOTAL {1000*(time.perf_counter()-_t0):.0f}\n")
