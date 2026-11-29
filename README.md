# Site Pilot

Construction field intelligence for restaurant build-outs. Streamlit app, Gemini
API, Firestore persistence.

Live: https://site-pilot-app.streamlit.app

---

## Deploying

Streamlit Community Cloud watches `main` and redeploys automatically on push.
No settings to touch, no manual step.

- **Entry point:** `SitePilotAI_Cloud.py` (this name is locked — Streamlit
  can't change an app's main file path after deploy)
- **Secrets** live in the Streamlit dashboard, never in this repo:
  `GEMINI_API_KEY` and `FIREBASE_SERVICE_ACCOUNT`
- Files are flat at the repo root on purpose. Folder uploads through the GitHub
  web UI silently drop directories.

---

## Architecture

Entry point calls into flat `sp_*` modules.

| File | Role |
|---|---|
| `SitePilotAI_Cloud.py` | Entry point, project gate, sheet indexer UI, tab layout |
| `sp_config.py` | Model name, batch sizes, render widths, theme CSS |
| `sp_ai.py` | Gemini calls, PDF rendering, batching, retry + error classification |
| `sp_firebase.py` | Firestore/Storage, degrades to session-only if absent |
| `sp_projects.py` | Project directory, drawing-index persistence, artifacts |
| `sp_prompts.py` | Every system prompt, in one place |
| `sp_analysis.py` | Sheet indexer, clash audit, takeoff, submittals |
| `sp_qa.py` | Ask-the-drawings, with smart sheet routing |
| `sp_schedule.py` | Timeline generation, business-day math, Gantt fill |
| `sp_estimate.py` | Cost math and xlsx export |
| `sp_rfi.py` | RFI drafting and PDF generation |
| `sp_suggestions.py` | Photo analysis, two-week look-ahead |
| `sp_viewer.py` | Drawing viewer (client-side pan/zoom) |
| `sp_ai_panel.py` | AI sidebar: Ask / Scan / Plan tabs |
| `sp_estimator.py`, `sp_photos.py`, `sp_rfi_panel.py` | Their respective screens |
| `sp_compat.py` | Streamlit version shim (`width="stretch"` vs `use_container_width`) |
| `gantt_template.xlsx` | SCK Contractors Vertex42 template, extended to 50 task rows |

---

## Design rules that matter

These were learned the hard way. Breaking them reintroduces real bugs.

**Python does the arithmetic, not the model.** Schedule dates and cost totals
are computed in `sp_schedule.py` and `sp_estimate.py`. Language models are
unreliable at business-day math and have no live pricing data. The AI proposes
durations, quantities and starting rates; Python computes every date and dollar.

**Structured JSON, not prefix scraping.** Engines request JSON arrays and merge
in Python. Scraping `ISSUE:` / `TAKEOFF:` prefixes out of free text failed
silently whenever a merge pass reworded the output — an empty result that looked
identical to "found no problems."

**Never swallow an API error.** `sp_ai.classify_error()` sorts failures into
rate_limit / quota / auth / model / blocked / timeout, and callers surface the
cause. A rate limit and an unreadable title block need opposite responses.

**Fatal errors stop the run.** On auth/quota/model failures the indexer halts
instead of firing ~100 more doomed calls and burning quota.

**Batch everything.** Each PDF page renders to a multi-MB image. Holding a full
100+ sheet set in memory gets the process OOM-killed with no traceback. Batch
sizes live in `sp_config.py` — lower them if blank crashes return.

**Quantities carry a basis.** Takeoff and estimate rows are marked `LABELED`
(read off the drawing) or `DERIVED` (calculated). Never scale off a drawing to
invent a dimension.

---

## Known gaps

- Firebase **Storage** is not enabled (needs the paid Blaze plan), so drawing
  PDFs and photos are re-uploaded each session. Firestore persistence —
  projects, drawing indexes, artifacts — does work.
- The Gantt template holds 50 task rows; longer schedules are truncated with a
  warning.
- Estimator output is ROM planning only. No live cost database behind it.
