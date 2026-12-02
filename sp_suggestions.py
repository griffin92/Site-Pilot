"""Photo analysis and the two-week look-ahead engine.

The look-ahead reconciles what the SCHEDULE says should be happening in the
next two weeks against what the photos show IS happening, and turns the gap
into an action plan. The schedule side is real dates computed in Python --
the model is handed the tasks that fall in the window, not asked to find
them in a wall of text.
"""
import sp_ai as ai
import sp_prompts as prompts
from sp_config import PHOTO_BATCH


def analyze_photos(photos, focus=""):
    """photos: list of (label, PIL.Image). Returns (text, failed_count).
    Raises if no batch could be analyzed."""
    def prompt_fn(labels):
        listing = "\n".join(f"  PHOTO {n}: {lbl}" for n, lbl in enumerate(labels, 1))
        return (f"Review these {len(labels)} jobsite photos and report your field "
                f"observations. They are, in order:\n{listing}\n"
                + (f"\nSPECIFIC FOCUS REQUESTED: {focus}\n" if focus else "")
                + "\nRefer to each photo by its label. Report only what is actually visible.")
    return ai.analyze_images(photos, prompts.PHOTO_ANALYST, prompt_fn, batch_size=PHOTO_BATCH)


def _task_lines(rows, limit=60):
    out = []
    for t in rows[:limit]:
        state = {"done": " | FINISHED (actual dates)", "started": " | UNDER WAY (actual start)"}.get(
            t.get("state"), "")
        out.append(f"- {t['task']} | {t['start'].strftime('%a %b %d')} to "
                   f"{t['end'].strftime('%a %b %d')} | {t['work_days']} working days{state}"
                   + (f" | phase: {t['phase']}" if t.get("phase") else ""))
    if len(rows) > limit:
        out.append(f"- ...and {len(rows) - limit} more")
    return "\n".join(out) or "- none"


def two_week_lookahead(photo_observations="", window=None, schedule_text="",
                       today_label="", extra_notes=""):
    """window: output of schedule.window_tasks(), preferred. schedule_text is
    the fallback for timelines saved before tasks were stored with them."""
    parts = [f"TODAY'S DATE: {today_label}"] if today_label else []

    if window and window.get("total"):
        parts.append("THE JOB'S SCHEDULE — dates are computed and fixed, do not recalculate. "
                     "Tasks marked FINISHED or UNDER WAY carry dates the superintendent recorded:")
        parts.append("ACTIVE IN THE NEXT TWO WEEKS:\n" + _task_lines(window["active"]))
        parts.append("DUE BY NOW AND NOT RECORDED AS FINISHED (most recent last):\n"
                     + _task_lines(window["should_be_complete"][-25:]))
        if window.get("finished"):
            parts.append("RECORDED AS FINISHED (most recent last):\n"
                         + _task_lines(window["finished"][-15:]))
        parts.append("STARTING IN THE TWO WEEKS AFTER THAT (prepare now):\n"
                     + _task_lines(window["next"]))
    elif schedule_text:
        parts.append("PLANNED SCHEDULE (narrative):\n" + schedule_text[:12000])

    if photo_observations:
        parts.append("FIELD OBSERVATIONS (from recent jobsite photos):\n"
                     + photo_observations[:6000])
    else:
        parts.append("FIELD OBSERVATIONS: none on file.")
    if extra_notes:
        parts.append("SUPERINTENDENT NOTES:\n" + extra_notes)

    parts.append("Produce the two-week look-ahead and action plan per your instructions. "
                 "Where the photos and the schedule disagree, say so explicitly.")
    return ai.generate(["\n\n".join(parts)], prompts.SUGGESTION, 0.3)
