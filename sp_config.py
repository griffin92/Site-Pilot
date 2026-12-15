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
@import url('https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@500;600;700&family=IBM+Plex+Sans:wght@400;500;600&family=IBM+Plex+Mono:wght@400;500;600&display=swap');

:root {
    --sp-navy: #0E1B2E;
    --sp-navy-2: #1B2A42;
    --sp-steel: #52627A;
    --sp-ink: #10151C;
    --sp-safety: #E8590C;
    --sp-verified: #1F7A4D;
    --sp-alert: #C0392B;
    --sp-border: rgba(130, 145, 165, 0.30);
    --sp-surface: #F3F5F7;
}

html, body, [class*="css"] { font-family: 'IBM Plex Sans', sans-serif; }
h1, h2, h3 { font-family: 'Space Grotesk', sans-serif; letter-spacing: -0.02em; }

/* Tighten the default Streamlit padding -- the viewer needs the room */
.block-container { padding-top: 2.6rem; padding-bottom: 2rem; max-width: 100%; }
/* The component iframe is the drawing: no stray gap under it */
iframe[title="sp_viewer.sp_plan_viewer"] { display: block; }

/* ---- Buttons ----
   Two weights, used deliberately: PRIMARY (solid safety orange) is the one
   thing a panel is for -- run, generate, download. Everything else is
   SECONDARY, an outline that takes its colour from the theme. When every
   button was orange, nothing was. */
.stButton button, .stDownloadButton button, .stFormSubmitButton button,
button[data-testid^="stBaseButton-primary"], button[data-testid^="stBaseButton-secondary"] {
    border-radius: 3px;
    font-family: 'IBM Plex Mono', monospace;
    font-weight: 600;
    font-size: 0.76em;
    letter-spacing: 0.04em;
    text-transform: uppercase;
    min-height: 2.6em;
    white-space: nowrap;
    transition: filter 0.15s ease, box-shadow 0.15s ease, background-color 0.15s ease;
}
.stButton>button[kind="primary"], .stDownloadButton>button[kind="primary"],
.stFormSubmitButton>button[kind="primaryFormSubmit"],
button[data-testid="stBaseButton-primary"], button[data-testid="stBaseButton-primaryFormSubmit"] {
    background-color: var(--sp-safety); color: #ffffff; border: 1px solid var(--sp-safety);
}
.stButton>button[kind="primary"]:hover, .stDownloadButton>button[kind="primary"]:hover,
button[data-testid="stBaseButton-primary"]:hover, button[data-testid="stBaseButton-primaryFormSubmit"]:hover {
    filter: brightness(1.08); box-shadow: 0 2px 10px rgba(232, 89, 12, 0.28); color: #ffffff; border-color: var(--sp-safety);
}
.stButton>button[kind="secondary"], .stDownloadButton>button[kind="secondary"],
.stFormSubmitButton>button[kind="secondaryFormSubmit"],
button[data-testid="stBaseButton-secondary"], button[data-testid="stBaseButton-secondaryFormSubmit"] {
    background-color: transparent; color: var(--text-color); border: 1px solid var(--sp-border);
}
.stButton>button[kind="secondary"]:hover, .stDownloadButton>button[kind="secondary"]:hover,
button[data-testid="stBaseButton-secondary"]:hover, button[data-testid="stBaseButton-secondaryFormSubmit"]:hover {
    background-color: rgba(130, 145, 165, 0.14); color: var(--text-color); border-color: var(--sp-steel);
}
.stButton button:disabled, .stDownloadButton button:disabled { opacity: .38; }
.stButton button p, .stDownloadButton button p, .stFormSubmitButton button p { font-size: inherit; font-weight: inherit; letter-spacing: inherit; }

/* ---- Sidebar: the AI drawer ----
   CONTRAST RULE, learned the hard way: never set a text colour on an element
   whose background you don't also control. The earlier version forced light
   text on everything in the sidebar (killing the uploader's Browse button),
   then forced dark text on native buttons (which broke under a dark theme).
   Both were half-fixes. Here every native widget gets BOTH a background and a
   text colour, so contrast holds regardless of the viewer's theme. */
section[data-testid="stSidebar"] { background-color: var(--sp-navy); border-right: 1px solid rgba(255,255,255,0.06); }

/* Our own text, sitting directly on the navy */
section[data-testid="stSidebar"] h1,
section[data-testid="stSidebar"] h2,
section[data-testid="stSidebar"] h3,
section[data-testid="stSidebar"] label,
section[data-testid="stSidebar"] small,
section[data-testid="stSidebar"] div[data-testid="stMarkdownContainer"],
section[data-testid="stSidebar"] div[data-testid="stCaptionContainer"] { color: #E8ECF1; }
section[data-testid="stSidebar"] hr { border-color: rgba(255,255,255,0.1); }
/* A row of actions under a finding (Draft RFI / Note / Dismiss) has to fit
   three across a panel that is 300px wide by default. */
section[data-testid="stSidebar"] [data-testid="stHorizontalBlock"] { gap: 6px; }
section[data-testid="stSidebar"] [data-testid="stHorizontalBlock"] button {
    font-size: 0.64em; letter-spacing: 0; padding: 0 5px; min-height: 2.7em; min-width: 0; gap: 2px;
}
section[data-testid="stSidebar"] [data-testid="stHorizontalBlock"] button p { font-size: inherit; }
section[data-testid="stSidebar"] [data-testid="stHorizontalBlock"] button svg { width: 12px; height: 12px; flex: none; }
section[data-testid="stSidebar"] [data-testid="stHorizontalBlock"] [data-testid="stCaptionContainer"] p {
    font-size: 0.86em; line-height: 1.3; margin: 0;
}

/* File uploader: own both surfaces */
section[data-testid="stSidebar"] [data-testid="stFileUploaderDropzone"] {
    background-color: rgba(255,255,255,0.055);
    border: 1px dashed rgba(232,236,241,0.32);
}
section[data-testid="stSidebar"] [data-testid="stFileUploaderDropzone"] div,
section[data-testid="stSidebar"] [data-testid="stFileUploaderDropzone"] span,
section[data-testid="stSidebar"] [data-testid="stFileUploaderDropzone"] small { color: #C9D2DC; }
section[data-testid="stSidebar"] [data-testid="stFileUploaderDropzone"] button {
    background-color: rgba(232,236,241,0.14);
    color: #FFFFFF;
    border: 1px solid rgba(232,236,241,0.42);
}
section[data-testid="stSidebar"] [data-testid="stFileUploaderDropzone"] button:hover {
    background-color: rgba(232,236,241,0.24);
}
/* Uploaded-file chips */
section[data-testid="stSidebar"] [data-testid="stFileUploaderFile"] * { color: #C9D2DC; }

/* Inputs, selects, textareas: light field, dark text -- both specified */
section[data-testid="stSidebar"] [data-baseweb="input"],
section[data-testid="stSidebar"] [data-baseweb="select"] > div,
section[data-testid="stSidebar"] [data-baseweb="textarea"] {
    background-color: #FFFFFF;
    border-color: rgba(232,236,241,0.28);
}
section[data-testid="stSidebar"] [data-baseweb="input"] input,
section[data-testid="stSidebar"] [data-baseweb="textarea"] textarea,
section[data-testid="stSidebar"] [data-baseweb="select"] > div { color: var(--sp-ink); }
section[data-testid="stSidebar"] [data-baseweb="input"] input::placeholder,
section[data-testid="stSidebar"] [data-baseweb="textarea"] textarea::placeholder { color: #8A94A3; }

/* Radio / checkbox labels sit on the navy, so keep them light */
section[data-testid="stSidebar"] [data-testid="stRadio"] label p,
section[data-testid="stSidebar"] [data-testid="stCheckbox"] label p { color: #E8ECF1; }

/* Sidebar tabs */
section[data-testid="stSidebar"] div[data-testid="stTabs"] button[data-baseweb="tab"] { color: #94A3B4; }
section[data-testid="stSidebar"] div[data-testid="stTabs"] button[aria-selected="true"] {
    color: #FFFFFF; border-bottom-color: var(--sp-safety) !important;
}

/* Expanders in the sidebar */
section[data-testid="stSidebar"] [data-testid="stExpander"] { border-color: rgba(232,236,241,0.18); }
section[data-testid="stSidebar"] [data-testid="stExpander"] summary { color: #E8ECF1; }
section[data-testid="stSidebar"] [data-testid="stExpander"] [data-testid="stMarkdownContainer"] { color: #D5DCE4; }

/* Secondary buttons inside the sidebar sit on navy, not on the page
   background, so they get the light treatment whatever the theme. */
section[data-testid="stSidebar"] button[kind="secondary"],
section[data-testid="stSidebar"] button[kind="secondaryFormSubmit"],
section[data-testid="stSidebar"] button[data-testid="stBaseButton-secondary"],
section[data-testid="stSidebar"] button[data-testid="stBaseButton-secondaryFormSubmit"] {
    color: #E8ECF1; border-color: rgba(232,236,241,0.34); background-color: transparent;
}
section[data-testid="stSidebar"] button[kind="secondary"]:hover,
section[data-testid="stSidebar"] button[kind="secondaryFormSubmit"]:hover,
section[data-testid="stSidebar"] button[data-testid="stBaseButton-secondary"]:hover,
section[data-testid="stSidebar"] button[data-testid="stBaseButton-secondaryFormSubmit"]:hover {
    color: #FFFFFF; background-color: rgba(232,236,241,0.12); border-color: rgba(232,236,241,0.6);
}
/* Forms and bordered containers in the sidebar: visible edge on navy */
section[data-testid="stSidebar"] [data-testid="stForm"] { border-color: rgba(232,236,241,0.16); }
section[data-testid="stSidebar"] [data-testid="stAlertContainer"] p { color: inherit; }

/* ---- Tabs ---- */
div[data-testid="stTabs"] button[data-baseweb="tab"] {
    font-family: 'IBM Plex Mono', monospace;
    font-weight: 600; font-size: 0.76em;
    letter-spacing: 0.03em; text-transform: uppercase;
    color: var(--sp-steel);
}
div[data-testid="stTabs"] button[aria-selected="true"] { color: var(--text-color); border-bottom-color: var(--sp-safety) !important; }

/* ---- Cards & panels ---- */
/* Real cards: st.container(border=True, key="spcard_...") puts the class on
   the element that actually wraps the widgets. The old approach opened a
   <div> in one markdown call and closed it in another, which Streamlit
   renders as an empty box ABOVE the content it was meant to hold. */
[class*="st-key-spcard_"] { border-radius: 4px !important; border: 1px solid var(--sp-border) !important; border-top: 3px solid var(--sp-steel) !important; background-color: var(--secondary-background-color); padding: 16px 18px 18px !important; }
/* Phones: Streamlit stacks columns, which would turn the sheet bar into four
   full-width rows. Keep the dropdown (and Back), drop the arrows and counter. */
@media (max-width: 640px) {
    .st-key-active_sheet_prev, .st-key-active_sheet_next, .st-key-active_sheet_star, .sheet-count { display: none !important; }
    .block-container { padding-left: 0.8rem; padding-right: 0.8rem; }
    .tb-field { min-width: 0; padding: 6px 10px; }
}
.sheet-count { font-family: 'IBM Plex Mono', monospace; font-size: 0.74em; font-weight: 600; letter-spacing: 0.04em; color: var(--text-color); opacity: .62; text-align: right; white-space: nowrap; }
.kv { font-family: 'IBM Plex Mono', monospace; font-size: 0.74em; line-height: 1.7; color: inherit; opacity: .86; }
.kv b { font-weight: 600; opacity: 1; }
.module-tag { font-family: 'IBM Plex Mono', monospace; font-size: 0.66em; letter-spacing: 0.08em; text-transform: uppercase; color: var(--sp-steel); margin-bottom: 9px; padding-bottom: 7px; border-bottom: 1px dashed var(--sp-border); }
.section-title { font-size: 1.18em; font-weight: 600; color: var(--text-color); margin-bottom: 5px; border-bottom: 2px solid var(--sp-border); padding-bottom: 7px; }
.report-box { padding: 16px 18px; border-radius: 3px; background-color: rgba(82, 98, 122, 0.07); border-left: 3px solid var(--sp-steel); color: var(--text-color); margin-top: 12px; font-size: 0.93em; overflow-x: auto; }
.report-box.accent-safety { border-left-color: var(--sp-safety); }
.report-box.accent-verified { border-left-color: var(--sp-verified); }
.report-box.accent-alert { border-left-color: var(--sp-alert); }
.ref-header { background-color: var(--sp-navy); color: #ffffff !important; padding: 7px 13px; border-radius: 3px 3px 0 0; font-weight: 600; font-family: 'IBM Plex Mono', monospace; font-size: 0.73em; letter-spacing: 0.06em; text-transform: uppercase; }

/* ---- Project bar: drawing title block ---- */
.phone-top { justify-content: space-between; padding-top: 8px; }
[class*="st-key-phone_"] button { min-height: 58px; font-size: 1.04rem; }
.title-line { display: flex; align-items: baseline; flex-wrap: wrap; gap: 4px 14px; padding: 4px 0 6px; }
.title-line .tl-name { font-size: 1.32em; font-weight: 600; color: var(--text-color); line-height: 1.2; }
.title-line .tl-meta { font-size: 0.86em; opacity: 0.66; }
.title-line .pill { margin-right: 0; align-self: center; }
/* The second row of tabs, inside a group: quieter than the row above it. */
div[data-testid="stTabs"] div[data-testid="stTabs"] [role="tab"] { font-size: 0.92em; opacity: 0.8; }
div[data-testid="stTabs"] div[data-testid="stTabs"] [role="tab"][aria-selected="true"] { opacity: 1; }
.title-block { display: flex; border: 1.5px solid var(--sp-steel); border-radius: 2px; overflow: hidden; margin-bottom: 16px; background-color: var(--secondary-background-color); flex-wrap: wrap; }
.tb-field { padding: 8px 15px; border-right: 1px solid var(--sp-border); display: flex; flex-direction: column; justify-content: center; min-width: 92px; }
@media (max-width: 1320px) { .tb-date { display: none !important; } }
.tb-field:last-child { border-right: none; flex: 1; }
.tb-label { font-family: 'IBM Plex Mono', monospace; font-size: 0.6em; letter-spacing: 0.08em; text-transform: uppercase; color: var(--text-color); opacity: .62; margin-bottom: 2px; }
.tb-value { font-family: 'IBM Plex Mono', monospace; font-size: 0.88em; font-weight: 600; color: var(--text-color); }
.tb-brand { background-color: var(--sp-navy); justify-content: center; align-items: center; min-width: 58px; border-right: 1.5px solid var(--sp-steel); }
.tb-brand .tb-value { color: #ffffff; font-family: 'Space Grotesk', sans-serif; font-size: 1em; }

/* ---- Status pills ---- */
.pill { display: inline-block; font-family: 'IBM Plex Mono', monospace; font-size: 0.64em; letter-spacing: 0.06em; text-transform: uppercase; padding: 3px 9px; border-radius: 2px; margin-right: 6px; }
.pill-live { background: rgba(31,122,77,0.14); color: var(--sp-verified); border: 1px solid rgba(31,122,77,0.3); }
.pill-local { background: rgba(232,89,12,0.12); color: var(--sp-safety); border: 1px solid rgba(232,89,12,0.3); }
.pill-warn { background: rgba(192,57,43,0.12); color: var(--sp-alert); border: 1px solid rgba(192,57,43,0.34); }

/* CONTRAST RULE -- learned three times the hard way:
   never set a text colour on an element whose background you do not also
   control. Anything sitting on a Streamlit surface must use var(--text-color),
   because the app follows the viewer's OS dark/light setting. Hardcoded
   --sp-ink is only valid on backgrounds this stylesheet sets itself (the navy
   sidebar's white input fields, the navy brand tile).
   The status pills are brand colours chosen for white; lift them on dark. */
@media (prefers-color-scheme: dark) {
    .pill-live { background: rgba(74,222,128,0.16); color: #4ADE80; border-color: rgba(74,222,128,0.42); }
    .pill-local { background: rgba(255,157,92,0.16); color: #FF9D5C; border-color: rgba(255,157,92,0.45); }
    .pill-warn { background: rgba(255,120,105,0.16); color: #FF8A7A; border-color: rgba(255,120,105,0.45); }
    .report-box { background-color: rgba(255,255,255,0.045); }
    .module-tag, .tb-label { opacity: .72; }
}

/* ---- Hero ---- */
.hero-eyebrow { font-family: 'IBM Plex Mono', monospace; font-size: 0.76em; letter-spacing: 0.14em; text-transform: uppercase; color: var(--sp-safety); margin-bottom: 12px; }
.hero-title { font-family: 'Space Grotesk', sans-serif; font-size: 2.9em; font-weight: 700; color: var(--text-color); margin-bottom: 6px; letter-spacing: -0.03em; }
.hero-sub { font-size: 1.08em; opacity: 0.75; color: var(--text-color); margin: 0 auto 8px; max-width: 520px; text-align: center; }
</style>
"""

# ---- Schedule holidays ----
# How many years of holidays to write into the schedule workbook, starting
# from the project's start year, so WORKDAY() has dates to skip for the whole job.
HOLIDAY_YEARS = 8
