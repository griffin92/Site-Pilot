# Loaded at interpreter start when this folder is on PYTHONPATH: swaps in the fake Gemini and
# counts script runs, so the REAL entry point can be run from the REAL repo folder (which is
# the only layout where Streamlit's file watcher treats the sp_* modules the way Cloud does).
import os, sys, time
if os.environ.get("SP_REALRUN"):
    os.environ.setdefault("SP_TEXT_INDEX", "0")
    os.environ.setdefault("SP_CLASSIC", "1")        # and the layout from before the tidy-up (see sp_ui)
    os.environ.setdefault("SP_TZ", "UTC")           # the checks compare against this machine's own clock
    os.environ.setdefault("SP_OCR", "0")            # older checks: no reading of sheets as pictures
    os.environ.setdefault("SP_AUTOLOAD", "0")       # they press "Load saved drawings"     # see tests/app.py
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
    try:
        import fake_genai
        from google import genai
        genai.Client = fake_genai.Client
        from streamlit.runtime.scriptrunner import script_runner as _sr
        _orig = _sr.ScriptRunner._run_script
        def _timed(self, rerun_data):
            t = time.perf_counter()
            try: return _orig(self, rerun_data)
            finally: open("/tmp/sp_timing.log", "a").write(f"TOTAL {1000*(time.perf_counter()-t):.0f}\n")
        _sr.ScriptRunner._run_script = _timed
    except Exception as e:
        open("/tmp/sp_realrun_err", "w").write(repr(e))
