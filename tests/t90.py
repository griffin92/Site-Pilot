"""Audit fixes: a sheet stored on its side renders at the size asked for; the program keeps the job's clock;
reading sheets as pictures stays small in memory and gives the same words."""
from drive import *
import subprocess, resource
bad = 0
def ok(cond, text):
    global bad; bad += 0 if cond else 1; print(("ok  " if cond else "!!  ") + text)
import logging, warnings; warnings.filterwarnings("ignore"); logging.disable(logging.CRITICAL)
sys.path.insert(0, ROOT)
src = f"{ROOT}/tests/fixtures/textless_structural.pdf"
import sp_ai as ai, sp_ocr as ocr, sp_config as cfg
up = open(src, "rb").read()
side = open(f"{ROOT}/tests/fixtures/sideways.pdf", "rb").read()      # two of its sheets, stored turned 270 degrees; up = open(src, "rb").read()
w_in, h_in = ai.page_inches(side, 1)
ok((round(w_in), round(h_in)) == (24, 36), f"a sheet stored on its side is known by the size it shows at ({w_in} x {h_in})")
for want in (900, 1800, 2401):
    im = ai._raster(ai.doc_key(side), side, 1, want)
    ok(im.width == want and abs(im.height - want * h_in / w_in) <= 2, f"asked for {want} wide, it comes {im.width} x {im.height}, not half as wide again")
im = ai._raster(ai.doc_key(up), up, 6, 1800)
ok(im.size == (1800, 1200), "an upright sheet is unchanged")

r = subprocess.run([sys.executable, "-c", "import os,sys; os.environ.pop('SP_TZ', None); os.environ.pop('TZ', None); sys.path.insert(0, sys.argv[1]); import sp_config, time, datetime; print(sp_config.TIMEZONE, time.tzname[0], datetime.datetime.now().utcoffset())", ROOT],
                   capture_output=True, text=True, env={k: v for k, v in os.environ.items() if k not in ("SP_TZ", "TZ")})
ok(r.stdout.split()[:2] == ["America/New_York", "EST"], f"with nothing set, the program is on Eastern time, not the host's UTC ({r.stdout.strip()})")
r = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); import sp_config, time; print(sp_config.TIMEZONE, time.tzname[0])", ROOT],
                   capture_output=True, text=True, env=dict(os.environ, SP_TZ="America/Chicago"))
ok(r.stdout.split() == ["America/Chicago", "CST"], f"and on the zone it is given ({r.stdout.strip()})")
ok(cfg.TIMEZONE == "UTC", "the checks themselves stay on this machine's clock")

base = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
words = ocr.read_page(up, 14)
peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
got = {w[0].upper().replace("$", "S") for w in words}
ok({"S.3A", "S.3F", "S.3C", "8/S.3A", "4/S.3A", "9", "6", "1", "8"} <= got, "read in bands, the markers on a sheet are all still read")
ok(peak - base < 330, f"and reading a 24x36 sheet takes {peak - base:.0f} MB, not most of a gigabyte")
g = ocr._grey(up, 14, 200)
c1, p1 = ocr._clean_and_pieces(g, 200)
ok((c1 == ocr._clean(g, 200)).mean() > 0.9995 and abs(len(p1) - len(ocr._pieces(ocr._clean(g, 200), 200))) <= 2, "the bands give the same cleaned sheet and the same pieces as doing it whole")
print("FAILED" if bad else "ALL PASSED", bad)
