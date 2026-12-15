"""Playwright driver helpers for the harness."""
import os, shutil, sys, time
os.environ.setdefault("SP_TZ", "UTC")           # so modules imported by a check keep this machine's clock
from playwright.sync_api import sync_playwright
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)                                    # the repo
S = os.environ.get("SP_TEST_DIR") or os.path.join(HERE, "work")  # where tests read fixtures and write output
os.makedirs(S, exist_ok=True)
for _f in os.listdir(os.path.join(HERE, "fixtures")):
    if not os.path.exists(os.path.join(S, _f)):
        shutil.copy(os.path.join(HERE, "fixtures", _f), os.path.join(S, _f))
_sec = os.path.expanduser("~/.streamlit/secrets.toml")
if not os.path.exists(os.path.join(S, "secrets.orig.toml")):   # t54 swaps secrets and puts these back
    open(os.path.join(S, "secrets.orig.toml"), "w").write(
        open(_sec).read() if os.path.exists(_sec) else 'GEMINI_API_KEY = "test-key-not-real"\n')
URL = "http://localhost:8599"

def settle(page, t=1.2):
    time.sleep(t)
    for _ in range(120):
        if page.locator('[data-testid="stStatusWidget"]').count() == 0: break
        time.sleep(0.25)
    time.sleep(0.4)
    # The plan viewer is sometimes put back on the page just as a run ends. A
    # check that takes hold of its frame in that instant finds none; wait until
    # the frame on the page and the frame that has loaded agree, twice running.
    same = 0
    for _ in range(24):
        on_page = page.locator('iframe[title*="sp_plan_viewer"]').count()
        loaded = len([f for f in page.frames if "sp_plan_viewer" in f.url])
        same = same + 1 if on_page == loaded else 0
        if same >= 2: break
        time.sleep(0.2)

def open_project(page, name="Test Bistro", pdf=f"{S}/testset.pdf"):
    page.goto(URL); settle(page, 2.5)
    page.get_by_placeholder("Riverside Commons Tenant Fit-Out").fill(name)
    page.get_by_role("button", name="Create").click(); settle(page)
    page.locator('input[type="file"]').first.set_input_files(pdf); settle(page, 3)


def first_project(page, tap=False):
    """Open the project on the list, making one (with its drawings stored) if
    the database is empty. Older checks were written to follow another check
    and found its project waiting; each now stands on its own."""
    btn = page.locator(".st-key-open_proj button")
    if not btn.count():
        open_project(page)
        page.goto(URL); settle(page, 3)
        btn = page.locator(".st-key-open_proj button")
    (btn.first.tap if tap else btn.first.click)()
