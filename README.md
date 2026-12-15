# Site Pilot

Construction field intelligence for restaurant build-outs: a plan room with
scale-and-measure, AI that reads the drawings, scheduling, estimating, photos
and RFIs. Streamlit app, Gemini API, Firebase persistence.

Live: https://site-pilot-app.streamlit.app

---

## Deploying

Streamlit Community Cloud watches `main` and redeploys automatically on push.
No settings to touch, no manual step.

- **Entry point:** `SitePilotAI_Cloud.py` (this name is locked — Streamlit
  can't change an app's main file path after deploy)
- **Secrets** live in the Streamlit dashboard, never in this repo:
  `GEMINI_API_KEY`, `FIREBASE_SERVICE_ACCOUNT`, `FIREBASE_STORAGE_BUCKET`, and
  `APP_PASSWORD` (without it the app is open to anyone with the URL, and says so)
- **House jobs:** `sp_playbook.py` (what to check at each of sixteen phases,
  tied to the lines of the house schedule; general good practice, not the
  code), `sp_conditions.py` (the existing house recorded before work, and a
  log of hidden conditions with who was told and when), and order-by dates on
  the Selections page (the schedule line's start, less the lead time, less a
  week in hand). No AI in any of them.
- **On site:** `sp_phone.py` is the program for one thumb (Menu > Phone
  mode, or `?m=1`): what needs you, then photo, note, daily-report line, what
  the owner said, what turned up, deliveries, checks, the photo walk,
  tomorrow, lock-up. `sp_tomorrow.py` (who is due, confirmations, weather
  against the work), `sp_site.py` (deliveries, rentals, lock-up),
  `sp_owner.py` (decisions, signed walkthroughs, notices) and
  `sp_photowalk.py` (every wall of every room, in order). No AI in any.
- **Job binder:** `sp_binder.py` prints a three-ring binder for one house job:
  who to call, safety, the county's own sheets, layout marks with true-size
  stencils, the Playbook, an inspection record and a document register. A
  county's rules live in `JURISDICTIONS` with the date they were looked up
  and their sources; add a county there, never from memory.
- **Meetings, Sub Pay, Budget, Client Update:** `sp_meetings.py` (minutes and
  action items that carry forward), `sp_subpay.py` (sub invoices, retainage,
  lien waivers), `sp_budget.py` (budget against committed and spent, in cost
  dollars) and `sp_update.py` (the weekly update for the owner). None of them
  uses the AI; every figure is added up in Python.
- **Security:** passwords are salted scrypt hashes; an authenticator-app code
  (TOTP) can be added per person or required of everyone; wrong tries lock an
  account, and lock the copy's own password for longer each time; a visit is
  signed out after 12 idle hours or when its account is turned off; every
  sign-in and failed try is on record for the owner (Settings -> People). If
  the accounts can't be read, nobody is let in. `APP_PASSWORD` can reset an
  owner, so it should be long, unique and known to one person.
- **Two people, one record:** a save is refused, and says who and when, if
  someone else has changed the same field of the same record since this
  window read it (`sp_firebase.guard`). Their change stays; "Load the latest"
  picks it up. A signed daily report is added to, not edited.
- **Layout:** the pages sit in six groups (Today, Drawings, Schedule, Field,
  Office, Team); `sp_ui.py` is the one place that says which page is in which.
  `SP_CLASSIC=1` brings back the single row of tabs the older test scripts
  were written against.
- **People:** until the first account is made (Settings -> People), the copy
  runs on the shared `APP_PASSWORD`. After that everyone signs in with their own
  email and password; the first account is the owner, who adds people, shares
  projects with them ("can work on it" or "can look only") and resets
  passwords. `APP_PASSWORD` stays as the owner's way back in if their own
  password is lost. Passwords are stored only as salted scrypt hashes.
- `.streamlit/config.toml` only sets the accent colour. It defines the light
  and dark variants separately on purpose — a plain `[theme]` block would stop
  the app following the viewer's dark/light setting.

---

## Architecture

The entry point calls into flat `sp_*` modules.

| File | Role |
|---|---|
| `SitePilotAI_Cloud.py` | Entry point, login, project gate, drawing intake, sheet indexer UI, tabs |
| `sp_config.py` | Model name, tile and batch sizes, render settings, theme CSS |
| `sp_ai.py` | PDF rendering, sheet tiling (for the AI and for the viewer), Gemini calls, parallel scans, error classification |
| `sp_firebase.py` | Firestore/Storage, degrades to session-only if absent |
| `sp_projects.py` | Project directory, drawing-set identity, artifacts, per-session read cache |
| `sp_prompts.py` | Every system prompt, in one place |
| `sp_analysis.py` | Sheet indexer, two-pass clash audit, watch list, takeoff, scale reader |
| `sp_qa.py` | Ask-the-drawings, with smart sheet routing |
| `sp_changes.py` | The change log in dollars and days, the notice clock, T&M tickets, the change order request and ticket PDFs |
| `sp_carry.py` | A re-issued set: records the set that leaves, matches old sheets to new by number, moves the work across |
| `sp_find.py` | Word search across the whole set, from the PDF's own text |
| `sp_plan.py` | Which plan this copy is on and what that plan includes: the one place tabs and the AI tools are switched |
| `sp_sheetread.py` | Sheet numbers and titles read from the drawing's own text, with no AI |
| `sp_lookahead.py` | The look-ahead: each activity coming up, cross-checked against submittals, RFIs, inspections, blocking and progress |
| `sp_schedule.py` | The schedule's date maths: plan, actual dates, the update date, baseline; holiday calendars; the AI's first draft; the Gantt workbook |
| `sp_schedule_import.py` | Reads a schedule that already exists: Excel, CSV, Microsoft Project XML |
| `sp_schedule_panel.py` | The Schedule tab: edit, update, import, baseline, earlier versions |
| `sp_estimate.py` | Cost math and xlsx export |
| `sp_rfi.py` | RFI drafting and PDF generation |
| `sp_suggestions.py` | Photo analysis, two-week look-ahead |
| `sp_viewer.py` | Plan viewer host, measurement maths and log, sheet navigation |
| `sp_viewer_component/index.html` | The viewer itself: tiled sheet display, pan, zoom, scale, calibrate, measure (browser-side) |
| `sp_ai_panel.py` | AI sidebar: Ask / Scan / Plan tabs |
| `sp_daily.py` | Daily report: weather lookup, manpower, wording tidy, PDF, log |
| `sp_punch.py` | Punch list: items, pins on sheets, status, PDF by trade |
| `sp_notes.py` | Job notes with due dates; dismissed audit findings and the reasons, fed back to later audits |
| `sp_blocking.py` | Blocking: items that need backing, typical heights table, marks on sheets, install tracking, schedule PDF |
| `sp_brief.py` | Today: the morning brief, counted from the project's own records (no AI) |
| `sp_progress.py` | Progress: adds up what has been marked off on the sheets, by layer, sheet and day |
| `sp_inspect.py` | Inspections: requested, scheduled, passed, failed; readiness read from the progress markers |
| `sp_match.py` | Finds every look-alike of one boxed symbol, and every wall filled like one clicked wall (numpy, no AI) |
| `sp_revision.py` | Revision compare: pairs two issues of the set, finds every difference in text and linework, AI describes them on request |
| `sp_estimator.py`, `sp_photos.py`, `sp_rfi_panel.py` | Their respective screens |
| `sp_compat.py` | Streamlit version shim (`width="stretch"` vs `use_container_width`) |
| `tests/` | The scripts each push is checked with (see `tests/README.md`) |

---

## Design rules that matter

These were learned the hard way. Breaking them reintroduces real bugs.

**Python does the arithmetic, not the model.** Schedule dates, cost totals and
measured quantities are computed in Python. The AI proposes durations,
quantities and starting rates; Python computes every date, dollar and foot.

**A measurement is paper inches plus a scale factor.** The viewer stores every
point in inches from the sheet's top-left corner — never pixels — and each
measurement keeps the scale it was taken at. Real length = paper inches ×
factor, the same arithmetic a scale ruler does. So figures survive a change of
render resolution, a sheet can carry several scales, and `sp_viewer.quantity()`
recomputes everything for the log and exports independently of the browser.
Preset scales are only right when the PDF is at full sheet size; half-size and
fit-to-page sets must be calibrated against a printed dimension.

**Snapping reads the drawing, not a guess.** A point snaps to the centre of
the nearest drawn stroke, or to the centre of a junction where a horizontal
and a vertical stroke meet, by reading pixels around the cursor from the sheet
image. Alt places a point freely. It works on orthogonal linework; diagonal
lines get nearest-ink only.

**Sheet references are found in the PDF's text layer** (`pdftotext -bbox`) and
matched against the sheet index, so callouts and the cover sheet's drawing
list become click-throughs. A marker is two things — which view, which sheet —
and both are read: `3/A-501` in a note, a bubble with 3 stacked over A-501, or
an interior-elevation marker with view numbers around the sheet number
(`sp_viewer.sheet_links`). A scanned set has no text layer and gets no links.

**A view is found by its title, or not at all.** On the target sheet,
`sp_viewer.find_view` accepts a view number only where it has what a title
has: the sheet's own number under it, a SCALE note beside it, or lettering
larger than the notes. A bare number is a dimension or a keynote. If no title
qualifies the viewer shows the whole sheet and says so — landing confidently
on the wrong view would be worse.

**The AI never scales a drawing.** Unlabelled dimensions are reported as not
shown, with a pointer to the Measure tool. Measuring is a human decision
against a calibrated scale.

**Show the model tiles, not a bigger picture.** Gemini gives each image a fixed
token budget regardless of pixel count, so one image of a 36" sheet leaves
3/32" notes illegible however large it is. Every detail read sends an overview
plus overlapping tiles (`sp_ai.sheet_parts`). Tile settings are in
`sp_config.py`.

**Cross-sheet checks need two passes.** No single call can hold a set at
legible resolution, and the expensive clashes are between sheets. The clash
audit extracts coordination facts sheet by sheet, then cross-checks the facts
in one text-only call.

**An empty result must mean "nothing found."** Every scan returns a report;
`sp_ai.report_messages()` is the one place a failed call becomes words on
screen. If the AI couldn't be reached, the engine says so, keeps the previous
result, and saves nothing.

**Fatal errors stop the run.** On auth/quota/model failures a scan halts
instead of firing more doomed calls.

**Results are structured JSON merged in Python.** Never a model "merge pass"
for records — it drops and rewords them.

**An answer has to quote the drawing, and the quote is checked.** Q&A returns
the printed text each answer rests on. `sp_viewer.find_quote` looks for that
exact text in the sheet's text layer: found, it becomes a jump that boxes the
spot; not found, it is shown as unconfirmed. The model's claim about where
something is never decides where the box goes -- the PDF's own text does.
(Scanned sets have no text layer, so every quote shows as unconfirmed there.)

**A clash finding is already an RFI's question, references and impact,** so
one click drafts it (`sp_rfi_panel.start_from_finding`). It opens in review;
nothing is numbered until issued, and the finding then shows its RFI number.

**The audits are told what the superintendent already knows; nothing is
retrained.** Dismissing a finding with a reason stores the reason
(`sp_notes.dismiss`), and `sp_notes.guidance` hands every stored reason to
each later audit as a fact about the job -- to BOTH passes of the clash
audit, since a wrong assumption can produce a finding on one sheet or a
"conflict" between two. Three things keep that honest. A dismissed finding is
hidden by matching its own words, so it stays hidden across reloads without
trusting the model. Everything being told to the audits is listed in one
place with a Forget button, because an audit that heeds a correction no
longer shows the finding it came from, and a wrong correction would
otherwise be invisible and permanent. And a dismissal with no reason is only
a "don't repeat this" -- the model learns what to drop, not why.

**The watch list is a different question from the clash audit, so it is a
different pass.** Clashes are between sheets; an overlooked requirement is
printed in one place. Every item must quote the printed words it rests on,
and the quote is checked against the PDF's text exactly as Q&A evidence is:
found, it jumps to the spot; not found, the item says so.

**Blocking is found by what hangs on the wall, not by the word.** Blocking is
rarely drawn, so `sp_analysis.blocking_scan` lists every item that fastens to
a stud wall or hangs from a ceiling; each is a blocking item whether or not
the drawings say so, and "not called out" is counted separately because those
are the ones that get missed. Three sources are kept apart. What the drawings
say (the item, its room, its tag, and a height ONLY if printed) is the AI's
part. What is typical (usual heights, kind of backing) is a table in
`sp_blocking.KINDS`, not the AI, so it says the same thing every time and is
always labeled typical. Where it is comes from the PDF's own text: every
exact occurrence of the item's tag on its sheet becomes a mark
(`sp_viewer.find_all`); a tag printed 30+ times is treated as not a tag, and
an item whose tag isn't found is listed without a mark rather than marked in
the wrong place. A re-scan adds to the list and never resets a status.

**An editable table's key must change when the rows under it change.**
`st.data_editor` remembers edits by row position. Keep its key across a
filter change and the last edit lands on whichever item now sits in that row.
And when comparing the table to what is stored, tidy both sides the same way
first, or a stray space reads as an edit on every run and the page saves and
reloads itself forever.

**Revision compare: Python finds the changes, the AI only describes them.**
`sp_revision.diff_sheet` compares two issues of a sheet two ways -- the PDFs'
own words by position, and the rendered linework pixel against pixel -- and
groups what differs into numbered regions. Three details make that
trustworthy. A re-plot is often nudged a hair, so the whole-sheet shift is
measured first (from words that occur once in each issue) and removed;
without that every word reads as changed. Ink within a pixel of ink on the
other issue doesn't count, so anti-aliasing isn't a change. And changes in
the title-block strip are kept apart, because the date changes on every
sheet of every issue. Sheets are paired by the sheet number in the title
block, taken to be the LARGEST sheet-number-shaped text on the page. The AI
is shown before/after crops of regions Python found, with the exact text
changes, and writes one line each; it cannot add a change, and a region it
can't read keeps its text changes as its description.

**The brief has no AI in it.** `sp_brief.gather` counts from records the
project already holds, so it is instant, free, and can't disagree with the
tab it points to. An existing project opens on it; a set that has just been
indexed opens on the Plan Room.

**Heavy pictures are only handed to Streamlit while their tab is in front.**
Every tab's code runs on every click, and Streamlit re-hashes each image it
is given each time. The entry point knows which tab is showing
(`_showing`), and the revision pictures are skipped otherwise.

**Several drawing sets can be in play at once.** `sp_ai.doc_key` remembers a
few fingerprints, not one: with one, the project's set and a re-issue being
compared with it would each be re-hashed, 60 MB at a time, on every call.

**Progress is marked on the drawing, and a marker is a claim someone made.**
The Track tool puts a marker on each receptacle, fixture or unit; a tap moves
it to its next stage and stamps the date (`S.track` in the viewer, saved with
the sheet's measurements). What can be tracked, and each layer's stages, is
one list in `sp_config.TRACK_LAYERS` -- adding a layer is adding an entry.
Markers get onto a sheet by hand or by boxing ONE symbol and letting
`sp_match.find_like` find the look-alikes. That is picture matching in numpy,
not AI: the AI is unreliable about exactly where things are, and a marker in
the wrong place is worse than none. Matching at 100 DPI confused a one-bar
symbol with a two-bar one; 130 DPI tells them apart. What it finds arrives as
"not started" markers to be checked and pruned -- never as progress. The
Progress tab and the Today page only count markers, and the daily report
gets the day's lines as a draft the user reads and saves.

**A run is tracked by its length.** Ductwork is a layer of kind "run": drawn
along the duct like a multi-point length, it keeps the scale it was drawn at
and counts in feet wherever a point marker counts as one
(`sp_progress.amount`). A run can't be drawn until the sheet has a scale.

**New walls are found by their fill.** On a partition plan a new wall is a
filled band (grey or black) and an existing wall is two lines with nothing
between them, so the fill is what tells them apart. One click inside a wall
gives its shade and thickness; `sp_match.find_walls` returns every straight
band of that shade, about that thick, as a run along its centre. Four things
were needed to make that hold up: small breaks along a row are closed first
(a dimension line or a teeing wall's outline crossing the fill would
otherwise split one wall into pieces), but only up to about a wall-and-a-half
so a door opening still splits it; a band must be at least 85% actually
filled, or lettering in the same grey gets closed up into something
wall-shaped; too thick is a filled area and too thin is a line; and for a
BLACK fill no breaks are closed at all, since the mask is then every dark
line on the sheet. Horizontal and vertical walls only -- angled, hatched or
unfilled walls are drawn by hand. Checked against the user's own partition
plan screenshot: the four new walls, nothing else.

**Three kinds of tracked thing, one way of tracking.** A point (a device) is
one; a run (a wall, a duct) is its length in feet; an area (a ceiling, a
floor) is its size in square feet (`sp_progress.amount`). All are tapped
through a layer's stages and all live in `S.track` with the sheet. A ROOM is
an area with a name and no stages: it is not progress, it says which room
what is inside it belongs to (`sp_progress.room_of`). A wall is usually the
EDGE of a room, so a run also belongs to a room when its middle is within
about 18 real inches of the outline.

**A finish is an outline with a type.** Finishes are outlined on elevations
one material at a time. Rather than a layer per material, the Finishes layer
has `types` (`sp_config.FINISH_TYPES`: tile, paint, wallcovering, millwork,
mural...), and each outline carries which one it is, an optional label (the
finish tag, or where it is), and its stage. The outline is drawn in its
type's colour and the fill shows the stage, so what it is and how far along
it is can both be read at a glance. A finish that isn't on the list is named
on the spot and offered from then on; adding one permanently is one line in
`FINISH_TYPES`. Of two outlines that both contain a tap (a mural on a painted
wall), the smaller is the one meant. Outlines that overlap are each counted
in full: outline the paint AROUND the mural if the square feet matter.

**The pre-cover check warns; it does not block.** A layer's `cover` stage is
the one that hides what is in the wall. Tapping a wall to it lists what on or
within about 18 real inches of that wall isn't done -- in-wall inspections on
the project's list that haven't passed, devices not roughed in or not
inspected, blocking not installed or not checked -- and asks. The user can
close it in anyway, and the wall records that it was covered with things
open. A missing photo is added to the list but never raises the question by
itself, or every wall on a job that doesn't take photos would stop the tap.
An inspection nobody put on the list is not assumed to be required.

**Questions are asked inside the viewer, never with a browser dialog.**
`ask()` in the component draws its own panel (room names, the user's name,
the pre-cover check). A browser `confirm` or `prompt` freezes the page.

**A pace is honest about what it rests on.** `sp_progress.pace` divides what
reached a stage by the number of days something was marked, over two weeks.
Days with nothing marked are not counted as zero-production days -- they may
only be days nobody opened the app -- and every projection says how many
days of marking it comes from. The schedule comparison matches a layer's
stage to a schedule task by words in the task's name (`"schedule"` in
`TRACK_LAYERS`) and expects a straight line from the task's start to finish.

**An inspection is tied to the markers that wait on it, and never moves them
by itself.** A layer names the inspection that settles its "Inspected" stage
(`"inspection"` in `TRACK_LAYERS`). The Inspections tab then says whether the
work is ready to call in -- every marker roughed in -- and when the
inspection passes it OFFERS to move those markers on together
(`sp_viewer.advance_markers`). It offers because an inspector passing one
room is not passing the building.

**When Python changes a sheet's saved state, the viewer must be told.** The
viewer loads a sheet's state once and treats its own copy as the truth, so a
change made server-side to the sheet that is open would be overwritten by
the viewer's next save. `_state_rev` is bumped on such a change; the viewer
drops any pending save and takes the new state.

**A note is a thing with a moment after which it is too late.** Notes carry
an optional due date, are ticked off rather than deleted, and list soonest
due first with overdue ones flagged. A finding from either audit can be sent
to notes and then shows that it has been.

**A spoken daily note is filed, not interpreted.** `sp_daily.from_recording`
sends the audio with instructions to file only what was said and write
[unclear] rather than guess. The word-for-word transcript is shown beside the
fields, which are added to (never replaced) and saved only by the user.

**A daily report is a record, so the AI only touches wording.** Weather is
looked up, then shown in editable fields; the source is credited only if the
figures were left as fetched. Headcounts and man-hours are summed in Python.
"Tidy wording" may rephrase and nothing else, and its output comes back into
the form to be read before anything is saved.

**Punch pins are paper inches on a sheet of a drawing set,** like
measurements, so they hold their place across resolutions and don't appear
on the wrong sheet after a re-issue.

**The viewer may be asked to fit or zoom while its tab is hidden.** A hidden
tab is laid out at some other width, so the viewer remembers what it was last
asked to show and re-applies it when its size settles, unless the person has
panned or zoomed since.

**Messages go through session state.** Every action ends in `st.rerun()`, which
erases anything written to the page just before it.

**One fingerprint, one file on disk.** The PDF is hashed once, and written to
the temp folder under a name taken from that hash (`sp_ai._pdf_path`). The
name must not depend on anything a module holds in memory: an earlier version
kept the path in a module-level dict, so every re-import of the module wrote
the whole set out again and left the old copy behind. Cache keys use the
short fingerprint -- keying on the bytes re-hashed the set for every thumbnail.

**An update landing on a running app must be a non-event.** A push rewrites
several files; for EACH one Streamlit discards every module of the app and
re-runs the script, in every open session. Three devices and a ten-file push
is thirty re-runs in about two seconds, and a run that is half-way through
its imports when the next file lands has a module pulled out from under it
(`KeyError` inside importlib, or Streamlit's "module is None"). That run used
to die before drawing anything -- no side panel, the page flickering -- and a
push could also end with today's main file calling yesterday's module. So the
entry point loads the modules itself (`_load_app`): one run at a time behind
a lock that outlives re-runs, any failed import retried, and every module
stamped so a stale copy is detected and the whole set re-imported together.
Don't replace it with plain `import` lines. The same reason is why pushes are
batched: each one interrupts whoever has the app open.

**A failure in one section stays in that section.** Every tab's code runs on
every click and Streamlit stops the page at the first error, so a fault in
the daily report used to blank everything drawn after it. Each section is
drawn through `_section()`, which shows the problem (with the traceback) in
place and lets the rest of the screen draw.

**Anything in the viewer's path runs on every click, so it must cost nothing
after the first time.** Streamlit reruns the whole script on each interaction.
Link-finding once took 0.75 s per click on a busy sheet -- on every click,
anywhere -- and the app stuttered, with the old screen left up under the new
one. It is now computed once per sheet (`_sheet_links`, `_view_titles`), looks
only at neighbouring words through a position grid, and the word list is
held with `cache_resource` because `cache_data` copies its result on every
call. Before adding to the viewer's path, time a click on a 10,000-word sheet.

**The browser gets a sheet in pieces, and never holds more than the window
needs.** A 42" sheet at 150 DPI is 22 million pixels. Sent as one image inside
an element marked `will-change: transform`, the browser kept the whole sheet
painted at FULL size (that is what the hint asks for: paint once, then only
scale) even while showing it fitted to the window at a tenth of that. Its own
memory report put that at ~235 MB of painted tiles on first load, against
~25 MB for the rest of the app. On a laptop's built-in graphics that starved
the page around the viewer: the side panel and top bar went unpainted and
flickered whenever the mouse moved. It cleared after switching tabs and back,
because the viewer was then re-created already scaled down -- which is what
made it look random. Now `sp_ai.page_pieces` cuts each sheet into a
low-resolution overview plus full-resolution tiles, and the viewer
(`makeSheet` in the component) puts a tile on the page only while the view is
zoomed in far enough to need it AND the tile is in or near the view. The
magnifier and the snap read pixels from the same tiles (`blit`), so they
still see full resolution at any zoom. Do not put `will-change` back on the
stage, and do not go back to one image per sheet. Headless Chromium shows
none of this on screen; measure it (see Testing).

**Only encoded bytes are cached, never bitmaps.** A 150 DPI D-size sheet is
~58 MB decoded.

**Reads are cached per session; writes say where they landed.** Every tab's
code runs on every click, so an uncached lookup is a network round trip per
interaction. Saves return `cloud`, `session` or `lost`, and `lost` is shown.

**Project fields are replaced, not merged.** `firebase.doc_update` swaps a
field whole; a merge left sheets 41–100 behind when a 40-sheet index was saved.

**The sheet index belongs to one drawing set.** Projects store the set's
signature (content hash + page count). A different PDF resets the index, and
measurements stay with the set they were taken on.

**The side pane shows any sheet, the open one included; popped out, it is a
window the viewer writes itself.** Split opens the pane on the current sheet,
so one sheet can be seen at two zooms; its own list picks any other
(`ref_pick`), and blue references still open in it. Pop out turns the pane
into a second browser window for another screen. That window is a page made
by the viewer from pictures it already holds (`popHtml`, `popMain`), so it
opens, pans and zooms with no server at all. Only choosing a different sheet
in it comes back through the viewer to Python, which sends that sheet's
pictures once (`_pop_send`, `args.pop`) and drops them when the viewer
acknowledges -- they are too heavy to ride along on every rerun. It is a
reference window: no measuring, no markups.

**Full screen is the viewer laid over the page, not a second viewer.** The
button sets an attribute on the viewer's own frame, and a rule the viewer
adds to the page's stylesheet makes that frame fixed and edge to edge. Nothing
is remounted, so the sheet, the zoom and a half-drawn line all carry over, and
Python is not involved (no rerun). With a mouse the PAGE is also put in the
browser's full screen -- the page, not the frame, so the punch dialog can
still come up on top. Touch screens get the overlay only: a tablet's browser
full screen fights the on-screen keyboard. The browser keeps Esc for itself
in its full screen, so Esc is layered: with something half drawn it drops
only the browser's layer; with nothing half drawn it leaves altogether.
Anything that needs the page under the drawing (the photo panel) leaves full
screen first. The toolbar carries its own sheet list while full, fed the same
filtered list the page's picker shows (`_sheet_nav`).

**What is drawn on a sheet belongs to that drawing set, by name.** A sheet's
saved state lives in a document named for the project, the SET and the page
(`sp_viewer._doc_id`). It used to be project and page only, so marking up
page 3 of a new set overwrote page 3 of the old one. Older documents are
still read; where both exist the later save wins. And a message from the
viewer is only saved if it names the document that is open: the viewer's last
message outlives a change of set, and would otherwise be written onto the
new one.

**Switching or removing a drawing set sweeps the session like a project
switch does** (`_fresh_session`), then loads the new set. The old stored
file is deleted only after the new one is safely stored.

**Markups are not measurements.** Clouds, arrows and notes live in their own
list on a sheet's state (`mk`), never in `items`, so nothing drawn to make a
point can turn up in a takeoff total. Their sizes (scallops, lettering, line
weight) are in paper inches, and `sp_markup.py` draws them with the same
numbers onto the sheet at print resolution, so the exported PDF is the screen.
The PDF is only built when Export is pressed, and kept until the markups
change.

**One copy per customer; the license lives in that copy's Secrets.**
(`sp_license.py`, `LICENSING.md`.) A lapsed license makes a copy view-only, it
does not lock it: a contractor's records are theirs. View-only is enforced
where every save passes (`sp_firebase.guard`), not by disabling buttons, so a
forgotten button cannot write. No company name is built in: outputs carry the
project's company, else the license's, else none.

**The schedule workbook is built from nothing** (`sp_schedule.fill_gantt`,
xlsxwriter). It used to fill in a third-party template whose terms allow
private use only; a licensed product cannot ship that. Dates are live
formulas written together with the values Python worked out, so they show in
viewers that do not calculate.

**Work follows the sheet NUMBER to a re-issued set, and moves with the drawing**
(`sp_carry.py`). What is drawn on a sheet belongs to one drawing set, so a
new issue comes up clean; the work is then offered back, old sheet against new
sheet by number, with the pairing on screen to correct first. A record of the
old set is taken at the moment it leaves, while its PDF is still in hand:
which sheets had work, their sizes, and a few hundred words from each with
where they were printed. On the new sheet each mark is moved by the middle
displacement of the words nearest it -- text positions from the PDF, no AI --
so a plan that shifted on its sheet, or one detail that moved among others,
takes its marks along. Where the nearby words disagree, or there is no text
(a scan), the mark comes over where it sat and is COUNTED as one to check;
the sheet says so until someone presses "Looks right". A resized sheet scales
the marks and divides each scale factor, so feet and inches do not change.
Nothing is removed from the old set, and carrying twice does not double it.
Records that Firestore stores must not hold a list inside a list.

**Find reads the set's text once and searches plain strings** (`sp_find.py`).
One `pdftotext` pass per session gives a string of words per sheet; a search
is a substring count over those. Opening a result boxes every hit on that
sheet with the same word positions the sheet links use. A scanned set is
reported as unsearchable, not as "no results".

**The money on the Changes page is added up in Python, from one line per
change** (`sp_changes.py`). A change is logged the day it is spotted, before
it has a price, because the date it was FOUND is what a contract's notice
deadline counts from; with the notice days entered once per project, every
open change with no notice date shows its deadline and goes on Today as it
nears. The roll-up keeps four numbers apart that are easy to blur: approved
(in the contract), with the owner (asked for, not answered), not yet sent
(still on the contractor's desk), and proceeding unsigned (work under way on
a change nobody has approved -- the one that gets people hurt). A step
implies its date and a date implies its step: marking Submitted stamps the
sent date, typing a first price moves Potential to Priced. A dropped change
is marked Void, not deleted, so the log shows it was looked at. A T&M ticket
records hours and materials only; its signature line says it confirms
quantities, not price or who pays. Nothing here calls the AI.

**The look-ahead is worked out, not kept** (`sp_lookahead.py`). Each time it
is opened, every activity in the next few weeks is set against the other
records, and a line is attached for one of four stated reasons: the schedule
(an unfinished task it follows), a rule (closing a wall or ceiling waits on
the in-wall inspections, the blocking and the rough-in marked on the
drawings -- decided by the activity's name), the same word in both names
("hood" and "hood"; words that say where, like "kitchen", don't count), or
the same trade, and that last one only when the dates are a real problem.
Every line shows its reason. The only thing stored is the superintendent's
corrections -- a line taken off, a hold added by hand -- so the list can
never drift from the logs it is read from. There is no AI in it: a
look-ahead that might be inventing a hold cannot be handed to a sub.

**The schedule is the job's, and it only moves when it is told something.**
The AI's draft, or an imported file, is where it starts; after that it is
edited and updated on the Schedule tab (`sp_schedule_panel.py`). Each task has
its PLAN dates (durations, links, "not before" dates) and its FORECAST, which
is the plan moved by what actually happened and by the "updated through"
date: work not started cannot start before that date, and work under way
cannot have finished before it. That rule is what makes a slip push the work
behind it, and it is applied only from the date a person saved -- a schedule
nobody updates still reads as planned, and the page says what is waiting on
an answer instead of guessing. Every other page reads the forecast
(`sp_schedule.scheduled`); progress against the schedule is measured against
the plan or the baseline, never the forecast, which would always agree.

**A task keeps an id; its number is only its place in the list.** Rows get
added, removed and re-sorted, and the links are remapped each time
(`sp_schedule.normalize_tasks`). The baseline is kept against ids, so it
follows its task through any renumbering.

**Each save of the schedule is a version, and nothing is saved until Save is
pressed.** The table's rows are built from the saved schedule and nothing
else, and the table gets a new key after each save (see the note on editable
tables). Versions are the `timeline` artifacts; an earlier one is brought
back by saving it again as the newest, so nothing is ever overwritten.

**An import keeps the file's dates, and only the links those dates agree
with** (`sp_schedule_import.py`). A link the file's own dates contradict (a
start-to-start, a lag, an overlap) is not kept as a link; the task's date is
held as "not before" instead, and every such case is counted and said.
Reading a file never calls the AI.

**The tutorial is text and buttons, in two languages, fitted to the person**
(`sp_tutorial.py`). Lessons name buttons exactly as they appear on screen, in
English, in both languages. Change a button's label and its lesson must
change with it. Nothing about the person is stored.

**The Directory drafts email; it never sends it, and it never invents.**
(`sp_directory.py`.) A draft is assembled in plain words from the project's
own records, for one contact. A record is offered ticked when it names the
contact or its words fit the contact's trade (`TRADES`); everything else is
there, unticked. The person ticks, edits, and the draft is handed to their
own mail program through a link, or as an unsent `.eml` when it needs an
attachment or is too long for a link. Generated wording uses plain dashes
and quotes: long ones arrive as garbage in some mail programs. "I sent it"
is a log line on the contact, and it quiets that suggestion for a few days.

**A markup can start an RFI, but it does not write one.** "To RFI" hands the
RFI form the markup's words and the sheet's name (`_rfi_seed`); the person
still describes the issue and presses Draft.

**Closeout is the submittal log's shape, on purpose** (`sp_closeout.py`): one
line per thing owed to the owner, a status, who it comes from, a due date.
It stays off the Today page until a list exists.

**The submittal log says where each line stands; it doesn't make you work it
out.** `sp_submittals.standing()` turns the dates on a line into one plain
sentence and a tone, and the table, the counts and the Today page all read
that one function. Order-by is always needed-on-site less lead time; the seed
list's lead times are typical and say so.

**A plan is one table, and every screen asks it** (`sp_plan.py`). `PLANS`
says which tabs a plan has and whether it has the AI tools; the main file
builds its tabs from it, and every AI button asks `plans.has_ai()` before it
is drawn. Moving a feature between plans is an edit to that table. Three
things follow from "a plan hides, it never deletes":
  - Work on a tab that is put away stays in the database and is there when
    the tab comes back.
  - A screen that is in the plan says nothing about one that is not: Today
    drops those boxes, the look-ahead leaves those records out of what is "in
    the way" (they could not be seen or cleared from there), the directory
    does not offer those emails, the tutorial skips those lessons.
  - Where a tool had an AI step in the middle, the screen still works
    without it. An RFI goes to review with the notes as written; a revision
    is still compared, just not put into sentences.
`sp_ai.client()` refuses a call on a plan without the AI tools, as a net
under the screens. The plan comes from Secrets (`plan` in the `[license]`
block, or `PLAN`); a copy whose Secrets name none can be switched in
Settings, which is the owner trying a plan out. A plan name that is not
recognised runs as Superintendent and says so: a typo must not quietly
switch everything on.

**Sheet names come from the drawing's own text first** (`sp_sheetread.py`).
Every click-through in the plan room depends on knowing which page is sheet
A-501. A CAD export carries its lettering as text, so that is read straight
from the file as the set opens: no AI, the same every time, a few seconds.
  - *Telling the sheet number from every other A-501 on the page.* A title
    block is a template, so the sheet number is the sheet-shaped word that
    sits in the same spot on most sheets and is different on every one.
    Callouts fail that (never in the same place twice); the project number
    and the paper size fail it too (same place, same word). One to three
    sheets is too few for that test and is read the plain way: the largest
    sheet-shaped lettering in the bottom-right corner, and only when nothing
    else there is close to it in size.
  - *The title* is the largest lettering by the number that is not part of
    the template. When that can't be told the sheet is named by its number
    alone: "A-501" is right, a wrong title is not.
  - *Never a guess.* A page with no text, or nothing in the number's spot,
    is left unnamed and listed in the Sheet Indexer box, where the AI can
    read its title block from a picture (on any plan, where the copy has a
    key: naming sheets is plumbing, not an AI tool) or the name can be typed.
    Settings has "Rename a sheet" for one that was read wrong.
  - *More than one border in a set.* Consultants' sheets come on their own
    title blocks, so there can be several number spots, and sheets whose
    numbers share a spot can still be on different borders. Sheets are sorted
    into borders by the repeated words they share, and each border's template
    is worked out from its own sheets.
It has been checked against made-up sets only (`tests/fixtures/titleblock_*`:
title block down the right edge, along the bottom, mixed sheet sizes, three
borders in one set, a scan, digits-only numbering). Real sets will find layouts those did not think of;
when one does, add it to the fixtures before changing the reader.

**Contrast: never set a text colour on a background the stylesheet doesn't
control.** The app follows the viewer's dark/light setting; anything on a
Streamlit surface uses `var(--text-color)`.

---

## Testing locally

There is no API key in the test loop. A fake Gemini client and a file-backed
fake Firestore are swapped in, the real app is run with `streamlit run`, and
Playwright drives it in headless Chromium — indexing, measuring, every engine,
recall in a fresh session, AI failures, a cloud outage, and a re-issued set.

Two things only show up when the app is run the way the Cloud runs it --
`streamlit run SitePilotAI_Cloud.py` from this folder with
`--server.runOnSave true` -- because Streamlit only watches modules that sit
beside the main script: what happens when files change under a live session
(simulate a push by touching several files, with several browser sessions
open), and whether the app goes quiet after each action (count script runs
while idle; anything above zero is a refresh loop).

What the browser has to hold is measured, not eyeballed: start a trace with
the `disabled-by-default-memory-infra` category, send
`Tracing.requestMemoryDump` over CDP, and read `cc/tile_memory` and
`gpu/shared_images` from the dump, with Chromium launched on its GPU path
(`--use-angle=swiftshader --enable-gpu-rasterization`), a 42" x 30" test
sheet and a 125 % display. Take it on the FIRST load of the Plan Room -- that
is where the old viewer went wrong, and a screenshot never showed it.

---

## Known limits

- Measuring is on a 150 DPI raster: a pixel is about 1/3" at 1/4" scale. Good
  for takeoff and field checks; not a substitute for a dimension the architect
  should have printed — that's an RFI.
- Tile sizing for AI reads is a judgement about how Gemini samples images, not
  something measured against the live API.
- The schedule knows one kind of link (starts after that one finishes) and
  one working week (Monday to Friday, less the holidays). An imported
  schedule's start-to-start links, lags and six-day weeks are held as dates,
  not as logic, and the import says how many.
- Sheet names are read from text, so a scanned set, a title block drawn as
  linework, lettering turned on its side, or sheets numbered with digits only
  are not named that way and fall to the AI or to typing.
- Estimator output is ROM planning only. No live cost database behind it.
- Streamlit Community Cloud has about 1 GB of memory. Reading a sheet that has
  no text in it (`sp_ocr`) is the heaviest thing the program does: about 250 MB
  for a few seconds a sheet, taken in bands so it stays there. If a copy still
  runs out twice at the same sheet, the reading stops and says so instead of
  restarting into the same wall.
- Sheets read from pictures are read, not known: most markers link, some do
  not, and lettering in an outlined or hatched face, or turned on its side, is
  often missed. Architectural plan markers on the first real set tried were not
  read at all; structural ones were.
- The clock is one zone for the whole copy (`TIMEZONE` in Secrets, Eastern by
  default), set once at startup. A copy shared across time zones shows
  everyone the same day.
- The sequence check, the could-start-sooner finder and durations from
  quantities read task NAMES. An unusual name is not recognised, and nothing
  here knows whether a duration is long enough unless a quantity is given.
  Crew rates in `sp_scheddays.RATES` are general practice, not measurements.
