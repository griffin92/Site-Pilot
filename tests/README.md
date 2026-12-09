# Tests

These are the scripts each push is checked with. They drive the real app in a
headless browser against a fake Firebase and a fake Gemini, so they cost
nothing and touch no real project.

They are plain scripts, not a test framework: each one prints what it checked,
and a line starting `!!` is a failure. Run them one at a time.

## Running one

    pip install -r requirements.txt playwright && playwright install chromium
    cd tests
    rm -rf /tmp/sp_fake_fb /tmp/sp_timing.log
    SP_FAKE_FB=1 SP_TIMING=1 streamlit run app.py --server.port 8599 \
        --server.headless true --server.runOnSave false &
    python3 t53.py

Start a fresh server (and clear `/tmp/sp_fake_fb`) for each script: they
assume an empty database.

A few scripts need the app run from the repo folder itself, the way the host
runs it (t39 says so at the top):

    SP_REALRUN=1 SP_FAKE_FB=1 SP_TIMING=1 PYTHONPATH=tests/realrun \
        streamlit run SitePilotAI_Cloud.py --server.port 8599 \
        --server.headless true --server.runOnSave true

The scripts written before sheets were named from their own text expect the
AI to name them, so the test server runs with that reader off. `t62` tests
the reader and needs it on: start its server with `SP_TEXT_INDEX=1` in front.

## What is here

| File | What it is |
|---|---|
| `app.py` | Starts the app with the fakes swapped in |
| `fake_fb.py` | Firebase kept in a JSON file under `/tmp/sp_fake_fb` |
| `fake_genai.py` | Gemini that answers from canned replies |
| `drive.py` | Browser helpers; copies `fixtures/` into the work folder |
| `fixtures/` | Small made-up drawing sets and photos. `titleblock_*` are sets with title blocks laid out different ways, each with a `.json` of the names it should give |
| `t*.py` | The scripts, numbered in the order the features were built |
| `work/` | Output: screenshots, exported PDFs (not committed) |

Set `SP_TEST_DIR` to put the work folder somewhere else.

Older scripts were written against the app as it was then. If one fails on a
screen that has since changed on purpose, fix the script.
