"""Central configuration for Site Pilot.

Everything that might need to change in one place: the model name, storage
paths, and the design system. Changing MODEL_NAME here changes it everywhere.
"""

# ---- The clock ----
# A hosted copy runs on a machine set to UTC. Left alone, "today" rolls over at
# 7 or 8 in the evening Eastern: a daily report written after supper is filed
# under tomorrow, the Tomorrow page looks a day too far ahead, and a lock-up
# logged at 6:40 p.m. is stamped 11:40 p.m. So the whole program is put on the
# job's clock once, here, before anything asks what day it is. TIMEZONE in
# Secrets (or SP_TZ in the environment) names it; Eastern when neither does.
import os as _os
import time as _time


def _timezone():
    zone = _os.environ.get("SP_TZ")
    if not zone:
        try:
            import streamlit as _st
            zone = _st.secrets.get("TIMEZONE")
        except Exception:
            zone = None
    return str(zone or "America/New_York")


TIMEZONE = _timezone()
try:
    _os.environ["TZ"] = TIMEZONE
    _time.tzset()
except Exception:
    pass

# ---- AI ----
# gemini-2.5-pro is retired Oct 2026. 3.6-flash is the current fast tier --
# built for latency and multi-step work, cheaper per token than 2.5-pro.
MODEL_NAME = "gemini-3.6-flash"

# Batch sizes tuned for memory safety. Each PDF page renders to a ~2-5MB
# in-memory image; holding 100 at once is what caused the original OOM crash.
DEEP_SCAN_BATCH = 12   # overview-only scans (timeline): broad coverage
PHOTO_BATCH = 6        # photos are smaller but numerous

# ---- What the AI is shown ----
# Gemini gives every image the same fixed token budget no matter how many
# pixels it has, so a bigger picture of a whole sheet buys nothing -- a 36"
# sheet squeezed into one image leaves 3/32" notes a few pixels tall. The only
# way to hand the model legible text is to cut the sheet into tiles so each
# tile gets its own budget. Every "detail" read sends one overview (layout,
# counting) plus overlapping tiles (reading), exactly how you'd read a sheet:
# step back, then lean in.
AI_OVERVIEW_PX = 1600    # whole-sheet overview width
AI_TILE_DPI = 100        # paper DPI the tiles are cut from
AI_TILE_PX = 1300        # target tile edge
AI_TILE_OVERLAP = 0.08   # so text on a seam is whole in at least one tile
AI_TILE_MAX = 12         # ceiling per sheet (ARCH E and up)
AI_SMALL_PAGE_DPI = 150  # letter/tabloid pages go as one sharp image
AI_JPEG_QUALITY = 80
DETAIL_BATCH = 3         # sheets per call when tiled (~20 images)
AI_WORKERS = 4           # parallel calls; rendering stays on one thread
AI_TIMEOUT_MS = 240_000  # a hung call must not hang the app

# ---- Rendering ----
VIEWER_WIDTH = 1500      # px width for the on-screen drawing viewer
ANALYSIS_WIDTH = 1600    # px width for images sent to the AI
THUMB_WIDTH = 190        # px width for the sheet thumbnail rail

# ---- Title-block reads ----
# A whole 36" sheet at ANALYSIS_WIDTH is ~44 DPI, where 1/8" title text is
# about 5 px tall and no model can read it. For indexing we render the page
# at a real DPI, keep only the corner the title block lives in, and discard
# the rest, so legibility goes up while the image sent stays small.
TITLE_BLOCK_DPI = 150    # target DPI across the full sheet before cropping
MAX_RENDER_PX = 6000     # hard ceiling on the intermediate render (memory)
TITLE_CROP_W = 0.40      # keep the rightmost 40% of width
TITLE_CROP_H = 0.55      # keep the bottom 55% of height
TITLE_CROP_MAX_PX = 1800 # downscale the crop past this width
TITLE_CACHE_ENTRIES = 6  # crops are small, but don't pin the whole set

# ---- Drawing viewer ----
# The viewer zooms in the browser, so detail at 4x comes entirely from how
# much was in the image it was given. VIEWER_WIDTH alone meant a 36" sheet
# arrived at ~42 DPI and zooming only magnified blur. Rendering by DPI makes
# the big sheets -- the ones carrying the fine print -- get more pixels.
# Payload stays modest: ~190 KB at 150 DPI for line work, and only the
# encoded bytes are cached, never the (very large) bitmap.
VIEWER_DPI = 150
MAX_VIEWER_PX = 5600
VIEWER_QUALITY = 88
VIEWER_CACHE_ENTRIES = 16
# The viewer is handed a sheet in PIECES, never as one picture. A 42" sheet at
# 150 DPI is 22 million pixels: as a single image the browser has to hold all
# of it decoded (about 90 MB) and, at fit-to-window, draw every pixel of it
# just to show it at a tenth of the size. On a laptop's built-in graphics that
# starved the rest of the page -- the side panel and top bar went unpainted
# and flickered. So the browser gets a small overview of the whole sheet plus
# full-resolution tiles, and only puts up the tiles the current view needs.
VIEWER_TILE_PX = 1024        # edge of one full-resolution tile
VIEWER_OVERVIEW_PX = 2000    # width of the whole-sheet overview
VIEWER_OVERVIEW_QUALITY = 82


# ---- Firestore collections ----
COL_PROJECTS = "projects"
COL_ARTIFACTS = "artifacts"   # timelines, audits, takeoffs, Q&A
COL_RFIS = "rfis"
COL_PHOTOS = "photos"
COL_MARKUPS = "markups"       # per-sheet scale + measurements
COL_DAILY = "daily_reports"   # one per project per day
COL_PUNCH = "punch"           # punch items, pinned to sheets
COL_NOTES = "notes"           # job notes, with optional due dates
COL_LESSONS = "lessons"       # dismissed audit findings and the reasons given
COL_BLOCKING = "blocking"     # items that need in-wall or overhead backing
COL_CONTACTS = "contacts"      # the job directory: subs, suppliers, architect, owner
COL_USERS = "users"              # accounts: who can sign in to this copy
COL_WALKSHOTS = "photo_walks"      # which walls of which rooms have been photographed, per walk
COL_DELIVERIES = "deliveries"      # what is coming to site, and what arrived
COL_RENTALS = "rentals"            # equipment on rent and services on a cycle
COL_LOCKUPS = "lockups"            # the end-of-day walk, one record a day
COL_CONFIRMS = "confirmations"     # who has said yes to being on site, by day
COL_DECISIONS = "decisions"        # what the owner said, when, and whether it was confirmed in writing
COL_WALKS = "walkthroughs"         # walks with the owner: the list, and their signature
COL_NOTICES = "notices"            # notices written for the owner or the neighbors
COL_PRECON = "precon"                # one record a job: sheets reviewed, job facts, schedules, findings, checklist, buyout
COL_QUESTIONS = "questions"          # questions raised while reviewing the drawings, pinned to sheets
COL_LOGISTICS = "logistics"          # what goes where on site, by phase, pinned to the site plan
COL_SIGNLINKS = "signlinks"          # the link behind a job's room signs: which job, whether it is on, when it ends
COL_SITELOG = "sitelog"              # what comes in through a posted code: sign-ins, check-outs, deliveries, hazards
COL_PLAYBOOK = "playbook"          # ticks, own checks and notes for each phase of a house job
COL_SURVEY = "condition_survey"   # the existing house, room by room, before work began
COL_DISCOVERIES = "discoveries"   # hidden conditions found once the house was opened
COL_FAVS = "favorites"            # each person's favorite sheets on a project
COL_MEETINGS = "meetings"        # meeting minutes: who was there, what was discussed
COL_ACTIONS = "actions"          # action items, carried from meeting to meeting until closed
COL_SUBS = "subcontracts"        # one per subcontractor: amount, approved changes, retainage held
COL_SUBBILLS = "sub_bills"       # sub invoices against a subcontract, and the lien waiver that came with each
COL_BUDGET = "budget_lines"      # the job's cost budget, line by line
COL_COSTS = "costs"              # orders and bills that are not on a subcontract
COL_UPDATES = "client_updates"   # the weekly update written for the owner
COL_SOV = "sov_lines"            # schedule of values, one doc per line
COL_PAYAPPS = "pay_apps"         # applications for payment
COL_SELECTIONS = "selections"  # residential: owner's choices and their allowances
COL_CLOSEOUT = "closeout"      # closeout documents and stock owed to the owner
COL_SUBMITTALS = "submittals"  # submittals and long-lead items: approved, ordered, delivered
COL_INSPECT = "inspections"   # inspections: requested, scheduled, passed or failed
COL_CHANGES = "changes"         # the change log: one line per change, with its price, cost and days
COL_TM = "tm_tickets"           # time-and-material tickets
COL_HOLDS = "holds"             # corrections to the look-ahead: holds added by hand, lines taken off
COL_SETS = "past_sets"          # a drawing set that left the project with work on it
COL_SET_PAGES = "past_set_pages"  # where the words sat on each of its sheets, to line the work up again
COL_TRACK_PHOTOS = "track_photos"   # photos attached to tracked items (pre-cover records)

# ---- progress tracking -------------------------------------------------------
# What can be tracked on the sheets, and the stages each kind of thing goes
# through. A marker is tapped from one stage to the next. To track something
# new (a layer for fire alarm devices, say), add an entry: nothing else in
# the app needs to change. Colours are the same for every layer on purpose --
# yellow is always "in but not finished", green is always "done".
_YELLOW, _ORANGE, _BLUE, _GREEN = "#FAB005", "#F76707", "#1C7ED6", "#2F9E44"
# What a finish outline can be. "code" is the short mark drawn on the sheet
# (and usually how the finish schedule tags it); "color" is the outline's.
# Add a line to add a finish. A one-off needs no entry: pick "Other" in the
# viewer and name it.
FINISH_TYPES = [
    {"id": "paint", "name": "Paint", "code": "PT", "color": "#4C6EF5"},
    {"id": "tile", "name": "Tile", "code": "T", "color": "#0CA678"},
    {"id": "wallcover", "name": "Wallcovering", "code": "WC", "color": "#AE3EC9"},
    {"id": "frp", "name": "FRP / sanitary panel", "code": "FRP", "color": "#1098AD"},
    {"id": "millwork", "name": "Millwork / casework", "code": "MW", "color": "#A0522D"},
    {"id": "wood", "name": "Wood panel / slats", "code": "WD", "color": "#D9480F"},
    {"id": "stone", "name": "Stone / solid surface", "code": "ST", "color": "#5C7080"},
    {"id": "brick", "name": "Brick / masonry veneer", "code": "BR", "color": "#C92A2A"},
    {"id": "metal", "name": "Metal panel / stainless", "code": "MT", "color": "#495057"},
    {"id": "glass", "name": "Glass / mirror", "code": "GL", "color": "#22B8CF"},
    {"id": "mural", "name": "Mural / graphic", "code": "GR", "color": "#E64980"},
    {"id": "plaster", "name": "Plaster / specialty coating", "code": "PL", "color": "#B08D57"},
    {"id": "acoustic", "name": "Acoustic / fabric panel", "code": "AP", "color": "#7048E8"},
    {"id": "base", "name": "Base / trim", "code": "B", "color": "#2B8A3E"},
    {"id": "signage", "name": "Signage", "code": "SG", "color": "#F08C00"},
    {"id": "other", "name": "Other (name it)", "code": "", "color": "#868E96"},
]
TRACK_LAYERS = [
    # "inspection" names the inspection that settles the stage called
    # "Inspected": when it passes, the roughed-in markers can be moved on together.
    {"id": "elec", "name": "Electrical devices", "unit": "device", "shape": "circle",
     "inspection": "Electrical rough-in", "schedule": {1: ["electrical rough", "elec rough"], 3: ["electrical trim", "electrical finish", "devices"]},
     "stages": [{"name": "Roughed in", "color": _YELLOW}, {"name": "Inspected", "color": _BLUE},
                {"name": "Trimmed out", "color": _GREEN}]},
    {"id": "plumb", "name": "Plumbing fixtures", "unit": "fixture", "shape": "square",
     "inspection": "Plumbing rough-in", "schedule": {1: ["plumbing rough"], 3: ["plumbing trim", "plumbing fixture", "set fixtures"]},
     "stages": [{"name": "Roughed in", "color": _YELLOW}, {"name": "Inspected", "color": _BLUE},
                {"name": "Set and trimmed", "color": _GREEN}]},
    {"id": "equip", "name": "Equipment (water heater, mechanical units)", "unit": "unit",
     "shape": "square",
     "stages": [{"name": "Set in place", "color": _YELLOW}, {"name": "Connected", "color": _BLUE},
                {"name": "Started up", "color": _GREEN}]},
    # A RUN is tracked by its length, not counted: drawn along the duct,
    # then tapped through its stages the same way.
    {"id": "duct", "name": "Ductwork", "unit": "ft", "shape": "circle", "kind": "run",
     "schedule": {1: ["duct", "mechanical rough", "hvac rough"]},
     "stages": [{"name": "Installed", "color": _YELLOW}, {"name": "Sealed and insulated", "color": _BLUE},
                {"name": "Tested", "color": _GREEN}]},
    # Walls are runs too. "find": "fill" means they can be found from the
    # drawing: on a partition plan, new walls are drawn as a filled band, so
    # one click on a wall finds every band filled the same way.
    # "cover" is the stage that hides what is in the wall. Tapping a wall to
    # that stage runs the pre-cover check. "schedule" lists words that pick
    # out this layer's task in the project schedule, stage by stage.
    {"id": "wall", "name": "Walls (new partitions)", "unit": "ft", "shape": "circle", "kind": "run",
     "find": "fill", "cover": 3,
     "schedule": {1: ["fram"], 3: ["drywall", "gyp", "board", "close"], 4: ["finish", "tape", "paint"]},
     "stages": [{"name": "Framed", "color": _YELLOW},
                {"name": "Roughed in, ready for inspection", "color": _ORANGE},
                {"name": "Closed in", "color": _BLUE}, {"name": "Finished", "color": _GREEN}]},
    # An AREA is an outline counted in square feet.
    {"id": "ceil", "name": "Ceilings", "unit": "SF", "shape": "circle", "kind": "area",
     "inspection": "Above-ceiling / close-in", "schedule": {1: ["ceiling", "grid"], 3: ["ceiling", "acoustic", "tile"]},
     "stages": [{"name": "Framed or grid hung", "color": _YELLOW}, {"name": "Inspected", "color": _BLUE},
                {"name": "Closed or tiled", "color": _GREEN}]},
    {"id": "floor", "name": "Flooring", "unit": "SF", "shape": "circle", "kind": "area",
     "schedule": {2: ["floor"]},
     "stages": [{"name": "Prepped", "color": _YELLOW}, {"name": "Installed", "color": _BLUE},
                {"name": "Protected and done", "color": _GREEN}]},
    # Finishes are outlined on ELEVATIONS (or plans) one material at a time.
    # "types" is what each outline can be: the outline is drawn in its type's
    # colour and labelled, the fill shows its stage. FINISH_TYPES is the list
    # to add to; anything not on it can be named on the spot ("Other").
    {"id": "paint", "name": "Finishes (tile, paint, millwork, wallcovering...)", "unit": "SF",
     "shape": "circle", "kind": "area", "types": FINISH_TYPES,
     "schedule": {2: ["paint", "tile", "wallcover", "millwork", "finish"]},
     "stages": [{"name": "Substrate ready", "color": _YELLOW}, {"name": "In progress", "color": _BLUE},
                {"name": "Complete", "color": _GREEN}]},
    # A ROOM is an outline with a name and no stages. It is not progress: it
    # says which room everything inside it belongs to.
    {"id": "room", "name": "Rooms (outline them once)", "unit": "room", "shape": "circle", "kind": "area",
     "role": "room", "stages": []},
]
WALL_DPI = 100               # resolution filled walls are searched at
MATCH_DPI = 130              # resolution look-alike symbols are searched at (100 confused a
                             # one-bar symbol with a two-bar one; 130 told them apart)

# ---- Design system ----
# Jobsite/blueprint vernacular rather than generic SaaS: structural navy,
# steel gray-blue, safety orange. Drawing surface stays neutral so sheets
# read true.
THEME_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&display=swap');

/* THE LOOK. Greyscale: ink on white by day, white on near-black by night, and
   nothing else. Colour is kept for one job only -- saying how something
   stands (late, coming up, done) -- so that when red does appear it is read.
   Light and dark follow the device (or Streamlit's own Settings), and every
   rule below is written against the theme's own variables so it holds in both. */
/* Streamlit does not hand its theme to a stylesheet, so the two inks are named
   here: by the device's setting first, and then (sp_ui.theme_css) by whichever
   theme the page is really showing, which a person can change in Settings. */
:root { --text-color: #111113; --background-color: #FFFFFF; --secondary-background-color: #F4F4F5; }
@media (prefers-color-scheme: dark) {
    :root { --text-color: #EDEDEE; --background-color: #0A0A0B; --secondary-background-color: #161618; }
}
:root {
    --sp-line: color-mix(in srgb, var(--text-color) 14%, transparent);
    --sp-line-2: color-mix(in srgb, var(--text-color) 26%, transparent);
    --sp-dim: color-mix(in srgb, var(--text-color) 58%, transparent);
    --sp-wash: color-mix(in srgb, var(--text-color) 5%, transparent);
    --sp-wash-2: color-mix(in srgb, var(--text-color) 10%, transparent);
    --sp-late: #D64545;
    --sp-soon: #C98A1B;
    --sp-good: #2E9E6B;
    /* names kept from the old sheet, for the pages that still use them */
    --sp-steel: var(--sp-dim); --sp-border: var(--sp-line); --sp-safety: var(--text-color);
    --sp-verified: var(--sp-good); --sp-alert: var(--sp-late); --sp-navy: var(--text-color); --sp-ink: #111113;
}

html, body, [class*="css"], .stApp { font-family: 'Inter', -apple-system, 'Segoe UI', sans-serif; font-feature-settings: 'tnum' 1, 'cv11' 1; }
h1, h2, h3, h4 { font-family: 'Inter', sans-serif; font-weight: 500 !important; letter-spacing: -0.02em; }

.block-container { padding-top: 2.4rem; padding-bottom: 5rem; max-width: 100%; }
iframe[title="sp_viewer.sp_plan_viewer"] { display: block; }

/* ---- Buttons: one solid (the thing the page is for), the rest hairline ---- */
.stButton button, .stDownloadButton button, .stFormSubmitButton button,
button[data-testid^="stBaseButton-primary"], button[data-testid^="stBaseButton-secondary"] {
    border-radius: 8px; font-family: 'Inter', sans-serif; font-weight: 500; font-size: 0.86em;
    letter-spacing: 0; text-transform: none; min-height: 2.5em; white-space: nowrap;
    transition: background-color 0.12s ease, border-color 0.12s ease, opacity 0.12s ease;
}
.stButton>button[kind="primary"], .stDownloadButton>button[kind="primary"],
.stFormSubmitButton>button[kind="primaryFormSubmit"],
button[data-testid="stBaseButton-primary"], button[data-testid="stBaseButton-primaryFormSubmit"] {
    background-color: var(--text-color); color: var(--background-color); border: 1px solid var(--text-color);
}
.stButton>button[kind="primary"]:hover, .stDownloadButton>button[kind="primary"]:hover,
button[data-testid="stBaseButton-primary"]:hover, button[data-testid="stBaseButton-primaryFormSubmit"]:hover {
    opacity: 0.84; color: var(--background-color); border-color: var(--text-color);
}
.stButton>button[kind="secondary"], .stDownloadButton>button[kind="secondary"],
.stFormSubmitButton>button[kind="secondaryFormSubmit"],
button[data-testid="stBaseButton-secondary"], button[data-testid="stBaseButton-secondaryFormSubmit"] {
    background-color: transparent; color: var(--text-color); border: 1px solid var(--sp-line-2);
}
.stButton>button[kind="secondary"]:hover, .stDownloadButton>button[kind="secondary"]:hover,
button[data-testid="stBaseButton-secondary"]:hover, button[data-testid="stBaseButton-secondaryFormSubmit"]:hover {
    background-color: var(--sp-wash-2); color: var(--text-color); border-color: var(--sp-dim);
}
.stButton button:disabled, .stDownloadButton button:disabled { opacity: .38; }
.stButton button p, .stDownloadButton button p, .stFormSubmitButton button p { font-size: inherit; font-weight: inherit; letter-spacing: inherit; }

/* ---- Fields: quiet until used ---- */
[data-baseweb="input"], [data-baseweb="textarea"], [data-baseweb="select"] > div, [data-testid="stNumberInputContainer"] {
    border-radius: 8px !important; border-color: var(--sp-line) !important; background-color: var(--sp-wash) !important;
}
[data-baseweb="input"]:focus-within, [data-baseweb="textarea"]:focus-within, [data-baseweb="select"] > div:focus-within {
    border-color: var(--text-color) !important;
}
[data-baseweb="input"] > div, [data-baseweb="textarea"] > div, [data-baseweb="base-input"] { background-color: transparent !important; }
input::placeholder, textarea::placeholder { color: var(--sp-dim) !important; opacity: 0.75 !important; }
[data-testid="stWidgetLabel"] p { font-size: 0.8em; color: var(--sp-dim); }
[data-testid="stFileUploaderDropzone"] { border-radius: 10px; border: 1px dashed var(--sp-line-2); background-color: var(--sp-wash); }

/* ---- Tables, expanders, boxes: hairlines, no grey slabs ---- */
[data-testid="stDataFrame"], [data-testid="stDataEditor"], [data-testid="stTable"] { border: 1px solid var(--sp-line); border-radius: 10px; overflow: hidden; }
[data-testid="stExpander"] details { border: 1px solid var(--sp-line) !important; border-radius: 10px !important; background: transparent; }
[data-testid="stExpander"] summary { font-weight: 500; }
[data-testid="stExpander"] summary:hover { color: var(--text-color); background: var(--sp-wash); border-radius: 10px; }
[data-testid="stVerticalBlockBorderWrapper"], [data-testid="stForm"] { border-color: var(--sp-line) !important; border-radius: 12px !important; }
[data-testid="stPopoverBody"] { border-radius: 14px; border: 1px solid var(--sp-line); }
hr { border-color: var(--sp-line) !important; }
/* Notices keep their colour as a thin edge, not a slab */
[data-testid="stAlertContainer"] { border-radius: 10px; background: var(--sp-wash) !important; border: 1px solid var(--sp-line); border-left-width: 3px; color: var(--text-color) !important; }
[data-testid="stAlertContainer"] p, [data-testid="stAlertContainer"] li { color: var(--text-color) !important; }
[data-testid="stAlertContentError"] { } 
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentError"]) { border-left-color: var(--sp-late); }
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentWarning"]) { border-left-color: var(--sp-soon); }
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentSuccess"]) { border-left-color: var(--sp-good); }
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentInfo"]) { border-left-color: var(--sp-dim); }

/* ---- The AI panel (Streamlit's sidebar): the same surface, a step back ---- */
section[data-testid="stSidebar"] { background-color: var(--secondary-background-color); border-right: 1px solid var(--sp-line); }
section[data-testid="stSidebar"] [data-testid="stHorizontalBlock"] { gap: 6px; }
section[data-testid="stSidebar"] [data-testid="stHorizontalBlock"] button {
    font-size: 0.74em; padding: 0 6px; min-height: 2.5em; min-width: 0; gap: 2px;
}
section[data-testid="stSidebar"] [data-testid="stHorizontalBlock"] button p { font-size: inherit; }
section[data-testid="stSidebar"] [data-testid="stHorizontalBlock"] button svg { width: 12px; height: 12px; flex: none; }
section[data-testid="stSidebar"] [data-testid="stHorizontalBlock"] [data-testid="stCaptionContainer"] p { font-size: 0.86em; line-height: 1.3; margin: 0; }

/* ---- Tabs: the pages inside a group. Plain words, a thin line under the one you are on ---- */
div[data-testid="stTabs"] [role="tab"] {
    font-family: 'Inter', sans-serif; font-weight: 500; font-size: 0.88em; letter-spacing: 0; text-transform: none;
    color: var(--sp-dim);
}
div[data-testid="stTabs"] [role="tab"][aria-selected="true"] { color: var(--text-color); }
div[data-testid="stTabs"] [role="tablist"] { border-bottom-color: var(--sp-line) !important; }

/* ---- THE RAIL. The groups (Today, Drawings, Schedule...) are a column of
   icons down the left on a computer or tablet and a bar along the bottom on a
   phone. It is still Streamlit's own row of tabs underneath -- only drawn
   differently -- so everything that worked with the tabs still does. The
   icon for each place in the row is set where the tabs are made (sp_ui.rail_css). */
.st-key-main_group > div { display: grid; grid-template-columns: 52px minmax(0, 1fr); column-gap: 22px; align-items: start; }
.st-key-main_group > div > [role="tablist"] {
    grid-column: 1; grid-row: 1 / span 40; position: sticky; top: 3.4rem; z-index: 50;
    display: flex; flex-direction: column; gap: 6px; overflow: visible !important;
    border: none !important; border-right: 1px solid var(--sp-line) !important; padding: 2px 9px 10px 0; min-height: calc(100vh - 7rem);
}
.st-key-main_group > div > [data-testid="stTabPanel"] { grid-column: 2; padding-top: 0; min-width: 0; }
.st-key-main_group > div > [role="tablist"] > [role="tab"] {
    position: relative; width: 42px; height: 42px; min-width: 42px; padding: 0; margin: 0; border-radius: 10px;
    display: flex; align-items: center; justify-content: center; overflow: visible; opacity: 1;
}
.st-key-main_group > div > [role="tablist"] > [role="tab"]::before {
    content: ""; width: 22px; height: 22px; background-color: var(--sp-dim);
    -webkit-mask: var(--sp-ico) center / contain no-repeat; mask: var(--sp-ico) center / contain no-repeat;
}
.st-key-main_group > div > [role="tablist"] > [role="tab"]:hover { background: var(--sp-wash-2); }
.st-key-main_group > div > [role="tablist"] > [role="tab"][aria-selected="true"] { background: var(--text-color); }
.st-key-main_group > div > [role="tablist"] > [role="tab"][aria-selected="true"]::before { background-color: var(--background-color); }
.st-key-main_group > div > [role="tablist"] > [role="tab"] .react-aria-SelectionIndicator { display: none !important; }
/* The name of the place, shown beside the icon while the pointer is on it */
.st-key-main_group > div > [role="tablist"] > [role="tab"] > [data-testid="stMarkdownContainer"] {
    position: absolute; left: 50px; top: 50%; transform: translateY(-50%); white-space: nowrap; pointer-events: none;
    background: var(--text-color); padding: 4px 10px; border-radius: 6px; opacity: 0; z-index: 60;
    width: max-content; max-width: none; overflow: visible;      /* as wide as its word, not as wide as the icon */
}
.st-key-main_group > div > [role="tablist"] > [role="tab"] > [data-testid="stMarkdownContainer"] p { color: var(--background-color); font-size: 12px; font-weight: 500; margin: 0; overflow: visible; text-overflow: clip; white-space: nowrap; max-width: none; }
.st-key-main_group > div > [role="tablist"] > [role="tab"]:hover > [data-testid="stMarkdownContainer"] { opacity: 1; }
/* A finger has no hover: on a touch screen the name would stay up over the page after a tap.
   There it shows only while the icon is being pressed. */
@media (hover: none) {
    .st-key-main_group > div > [role="tablist"] > [role="tab"]:hover > [data-testid="stMarkdownContainer"] { opacity: 0; }
    .st-key-main_group > div > [role="tablist"] > [role="tab"]:active > [data-testid="stMarkdownContainer"] { opacity: 1; }
}
@media (max-width: 640px) {
    .st-key-main_group > div { display: block; }
    .st-key-main_group > div > [role="tablist"] {
        position: fixed; left: 0; right: 0; bottom: 0; top: auto; min-height: 0; flex-direction: row; justify-content: space-around; gap: 0;
        padding: 6px 6px calc(6px + env(safe-area-inset-bottom)); background: var(--background-color);
        border-right: none !important; border-top: 1px solid var(--sp-line) !important; z-index: 900;
    }
    .st-key-main_group > div > [role="tablist"] > [role="tab"] > [data-testid="stMarkdownContainer"] { display: none; }
    .st-key-active_sheet_prev, .st-key-active_sheet_next, .st-key-active_sheet_star, .sheet-count { display: none !important; }
    .block-container { padding-left: 0.8rem; padding-right: 0.8rem; padding-bottom: 6rem; }
    .tb-field { min-width: 0; padding: 6px 10px; }
}

/* ---- Small pieces the pages share ---- */
[class*="st-key-spcard_"] { border-radius: 12px !important; border: 1px solid var(--sp-line) !important; background-color: transparent; padding: 16px 18px 18px !important; }
.sheet-count { font-size: 0.78em; font-weight: 500; color: var(--sp-dim); text-align: right; white-space: nowrap; }
.kv { font-size: 0.8em; line-height: 1.7; color: inherit; opacity: .86; }
.kv b { font-weight: 600; opacity: 1; }
.module-tag { font-size: 0.68em; letter-spacing: 0.12em; text-transform: uppercase; color: var(--sp-dim); margin-bottom: 9px; padding-bottom: 7px; border-bottom: 1px solid var(--sp-line); }
.section-title { font-size: 1.5em; font-weight: 500; letter-spacing: -0.025em; color: var(--text-color); margin-bottom: 8px; padding-bottom: 0; border: none; }
.report-box { padding: 16px 18px; border-radius: 10px; background-color: var(--sp-wash); border: 1px solid var(--sp-line); border-left: 3px solid var(--sp-dim); color: var(--text-color); margin-top: 12px; font-size: 0.93em; overflow-x: auto; }
.report-box.accent-safety { border-left-color: var(--text-color); }
.report-box.accent-verified { border-left-color: var(--sp-good); }
.report-box.accent-alert { border-left-color: var(--sp-late); }
.ref-header { background-color: var(--text-color); color: var(--background-color) !important; padding: 7px 13px; border-radius: 8px 8px 0 0; font-weight: 500; font-size: 0.74em; letter-spacing: 0.1em; text-transform: uppercase; }

/* ---- The job's name across the top ---- */
.phone-top { justify-content: space-between; padding-top: 8px; }
[class*="st-key-phone_"] button { min-height: 58px; font-size: 1.04rem; border-radius: 14px; }
.title-line { display: flex; align-items: baseline; flex-wrap: wrap; gap: 4px 14px; padding: 4px 0 6px; }
.title-line .tl-name { font-size: 0.78em; font-weight: 500; letter-spacing: 0.16em; text-transform: uppercase; color: var(--text-color); line-height: 1.5; }
.title-line .tl-meta { font-size: 0.8em; color: var(--sp-dim); }
.title-line .pill { margin-right: 0; align-self: center; }
.title-block { display: flex; border: 1px solid var(--sp-line-2); border-radius: 10px; overflow: hidden; margin-bottom: 16px; background-color: transparent; flex-wrap: wrap; }
.tb-field { padding: 8px 15px; border-right: 1px solid var(--sp-line); display: flex; flex-direction: column; justify-content: center; min-width: 92px; }
@media (max-width: 1320px) { .tb-date { display: none !important; } }
.tb-field:last-child { border-right: none; flex: 1; }
.tb-label { font-size: 0.6em; letter-spacing: 0.12em; text-transform: uppercase; color: var(--sp-dim); margin-bottom: 2px; }
.tb-value { font-size: 0.9em; font-weight: 500; color: var(--text-color); }
.tb-brand { background-color: var(--text-color); justify-content: center; align-items: center; min-width: 58px; border-right: 1px solid var(--sp-line-2); }
.tb-brand .tb-value { color: var(--background-color); font-size: 1em; letter-spacing: 0.08em; }

/* ---- How something stands: the only colour on the page ---- */
.pill { display: inline-block; font-size: 0.64em; font-weight: 500; letter-spacing: 0.1em; text-transform: uppercase; padding: 3px 9px; border-radius: 999px; margin-right: 6px; border: 1px solid var(--sp-line-2); color: var(--sp-dim); }
.pill::before { content: ""; display: inline-block; width: 6px; height: 6px; border-radius: 50%; margin-right: 6px; vertical-align: 1px; background: var(--sp-dim); }
.pill-live::before { background: var(--sp-good); }
.pill-local::before { background: var(--sp-soon); }
.pill-warn::before { background: var(--sp-late); }

/* ---- Today: the four numbers across the top ---- */
.sp-tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; margin: 6px 0 14px; }
.sp-tile { border: 1px solid var(--sp-line); border-radius: 12px; padding: 14px 16px 13px; min-width: 0; }
.sp-tile .t-label { font-size: 0.66em; letter-spacing: 0.14em; text-transform: uppercase; color: var(--sp-dim); }
.sp-tile .t-value { font-size: 1.9em; font-weight: 500; letter-spacing: -0.03em; line-height: 1.25; color: var(--text-color); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.sp-tile .t-note { font-size: 0.78em; color: var(--sp-dim); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.sp-tile .t-note.late::before, .sp-tile .t-note.soon::before, .sp-tile .t-note.good::before { content: ""; display: inline-block; width: 7px; height: 7px; border-radius: 50%; margin-right: 6px; vertical-align: 1px; }
.sp-tile .t-note.late::before { background: var(--sp-late); }
.sp-tile .t-note.soon::before { background: var(--sp-soon); }
.sp-tile .t-note.good::before { background: var(--sp-good); }
.sp-week { margin: 2px 0 4px; }
.sp-week .w-row { display: grid; grid-template-columns: minmax(0, 1fr) 96px; gap: 14px; align-items: center; padding: 7px 0; border-bottom: 1px solid var(--sp-line); font-size: 0.86em; }
.sp-week .w-row:last-child { border-bottom: none; }
.sp-week .w-name { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.sp-week .w-when { color: var(--sp-dim); font-size: 0.9em; margin-left: 8px; }
.sp-week .w-bar { height: 5px; border-radius: 3px; background: var(--sp-wash-2); overflow: hidden; }
.sp-week .w-bar > div { height: 5px; border-radius: 3px; background: var(--text-color); }

/* ---- The door ---- */
.hero-eyebrow { font-size: 0.72em; letter-spacing: 0.3em; text-transform: uppercase; color: var(--sp-dim); margin-bottom: 14px; }
.hero-title { font-size: 2.7em; font-weight: 500; color: var(--text-color); margin-bottom: 6px; letter-spacing: 0.02em; text-transform: uppercase; }
.hero-sub { font-size: 1.02em; color: var(--sp-dim); margin: 0 auto 8px; max-width: 520px; text-align: center; }
</style>
"""

# ---- Schedule holidays ----
# How many years of holidays to write into the schedule workbook, starting
# from the project's start year, so WORKDAY() has dates to skip for the whole job.
HOLIDAY_YEARS = 8
