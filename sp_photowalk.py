"""The photo walk: every wall of every room, photographed before it is
covered, without missing one.

The pictures taken the day before insulation are the most valuable on the
job: they are how a pipe or a wire is found two years later without opening
the wall. Taken freehand, some wall always gets missed. This page leads the
walk: it names the room and the shot, takes the picture, files it with a
caption saying exactly what it is, and moves to the next. It can be stopped
and picked up again, and it shows what is still missing.

Nothing here is AI.
"""
from datetime import datetime

import streamlit as st

import sp_ui as ui

import sp_compat as compat
import sp_firebase as firebase
import sp_photos as photos
import sp_projects as projects
from sp_config import COL_WALKSHOTS

STAGES = [("insulation", "Before insulation (walls and ceilings open)"),
          ("underslab", "Before the slab (under-slab pipes and conduit)"),
          ("marks", "Layout marks on the floor"),
          ("drywall", "Before paint (finished drywall)"),
          ("final", "Finished, at turnover"),
          ("existing", "Before work starts (existing conditions)")]
SHOTS = ["Wall 1 (the wall with the door)", "Wall 2 (to its right)", "Wall 3 (opposite the door)",
         "Wall 4", "Ceiling", "Floor"]
ROOMS = ["Kitchen", "Dining room", "Living room", "Hall", "Primary bedroom", "Primary bath", "Bedroom 2",
         "Bath 2", "Laundry", "Stairs", "Basement or crawl space", "Attic"]
SKIP = "skipped"
# The walk before anything is touched goes round the lot, not room by room:
# what is there now, and what condition it is in, on the day before the job.
# It is the only answer to "your truck cracked my driveway" six months later.
EXISTING = [
    ("Street in front", ["Looking one way", "Looking the other way", "Curb, gutter and apron at the driveway"]),
    ("Driveway and walks", ["Whole driveway", "Walks and steps", "Close-up of every crack and stain already there"]),
    ("Front of the house", ["Whole elevation", "Close-up of anything already damaged"]),
    ("Left side of the house", ["Whole elevation", "Close-up of anything already damaged"]),
    ("Right side of the house", ["Whole elevation", "Close-up of anything already damaged"]),
    ("Rear of the house", ["Whole elevation", "Where the new work ties in"]),
    ("Roof and gutters", ["From the ground, each side you can see"]),
    ("Left neighbor", ["Fence or line between the lots", "Their driveway, walls and planting near the line"]),
    ("Right neighbor", ["Fence or line between the lots", "Their driveway, walls and planting near the line"]),
    ("Rear neighbor", ["Fence or line between the lots"]),
    ("Trees and planting to remain", ["Each tree to be protected", "Lawn and beds on the way in"]),
    ("Utilities", ["Meters", "Where each service enters the house", "Locate marks on the ground"]),
    ("Inside, next to the work", ["Floors on the way through", "Walls and ceilings of each room that stays",
                                  "Close-up of every crack and stain already there"]),
]


def rooms(proj):
    return [r for r in (proj.get("rooms") or ROOMS) if str(r).strip()]


def _state(pid):
    store = st.session_state.setdefault("_walkshots", {})
    if pid not in store:
        rows = firebase.doc_list(COL_WALKSHOTS, where=("project_id", "==", pid), limit=50) if firebase.is_live() else []
        store[pid] = {r.get("stage"): r for r in rows if r.get("stage")}
    return store[pid]


def _rec(pid, stage):
    rec = _state(pid).setdefault(stage, {"project_id": pid, "stage": stage, "shots": {}})
    # Shots are filed under the place's name. Four places were respelled
    # (kerb, neighbour); a shot taken under the old spelling is still that shot.
    shots = rec.get("shots") or {}
    if any("Kerb," in k or "neighbour|" in k for k in shots):
        rec["shots"] = {k.replace("Kerb,", "Curb,").replace("neighbour|", "neighbor|"): v for k, v in shots.items()}
    return rec


def _save(pid, stage):
    rec = _rec(pid, stage)
    rec["updated"] = datetime.now().isoformat()
    ok = firebase.doc_set(COL_WALKSHOTS, f"{pid}_{stage}", rec)
    return "cloud" if ok else ("lost" if firebase.is_live() else "session")


def key(room, shot):
    return f"{room}|{shot}"


def pairs(room_list, stage=None):
    """Every (place, shot) of a walk, in walking order."""
    if stage == "existing":
        return [(place, s) for place, shots in EXISTING for s in shots]
    return [(r, s) for r in room_list for s in SHOTS]


def todo(room_list, shots_done, stage=None):
    """[(room, shot)] still to take, in walking order."""
    return [(r, s) for r, s in pairs(room_list, stage) if key(r, s) not in shots_done]


def progress_for(proj, stage):
    """(taken, skipped, total) for one walk of a job."""
    return progress(rooms(proj), _rec(proj["id"], stage).get("shots") or {}, stage)


def progress(room_list, shots_done, stage=None):
    """(taken, skipped, total)."""
    want = {key(r, s) for r, s in pairs(room_list, stage)}
    taken = sum(1 for k, v in shots_done.items() if k in want and v != SKIP)
    skipped = sum(1 for k, v in shots_done.items() if k in want and v == SKIP)
    return taken, skipped, len(want)


def caption(stage, room, shot):
    return f"{dict(STAGES).get(stage, stage).split(' (')[0]}: {room}, {shot.split(' (')[0].lower()}"


def render(proj, compact=False):
    pid = proj["id"]
    if not compact:
        ui.title("Photo Walk", "Every wall, ceiling and floor of every room, photographed in order so none is "
                               "missed. Do it the day before insulation: those pictures are how a pipe or a wire "
                               "is found later without opening the wall.")
        for level, text in st.session_state.pop("_pw_msgs", []):
            getattr(st, level, st.info)(text)
    keys = [k for k, _ in STAGES]
    stage = st.selectbox("Which walk", keys, format_func=dict(STAGES).get, key="pw_stage")
    room_list = rooms(proj)
    rec = _rec(pid, stage)
    shots = rec.setdefault("shots", {})
    taken, skipped, total = progress(room_list, shots, stage)
    left = todo(room_list, shots, stage)
    walk = pairs(room_list, stage)
    st.progress((taken + skipped) / total if total else 0.0,
                text=f"{taken} of {total} taken" + (f", {skipped} skipped" if skipped else ""))

    if left:
        room, shot = left[0]
        with st.container(border=True):
            st.markdown(f"**Next: {room}**")
            st.markdown(f"### {shot}")
            st.caption("Wide enough to show where it is, then close enough to show its condition. Anything already "
                       "cracked, stained, leaning or broken gets its own close-up, with something for scale."
                       if stage == "existing" else
                       "Stand back far enough to get the whole surface, floor to ceiling. Then one close-up of "
                       "anything worth finding later: a valve, a junction box, a splice.")
            ver = st.session_state.get("_pw_up", 0)
            files = st.file_uploader("Take or choose the photograph", type=["jpg", "jpeg", "png", "heic", "webp"],
                                     accept_multiple_files=True, key=f"pw_up_{stage}_{ver}",
                                     label_visibility="collapsed")
            c1, c2 = st.columns(2)
            if files:
                before = {p.get("id") for p in photos.list_photos(pid)}
                added, problems = photos.add_photos(pid, files, caption=caption(stage, room, shot), area=room)
                new = [p["id"] for p in photos.list_photos(pid) if p.get("id") not in before]
                for p in problems:
                    st.session_state.setdefault("_pw_msgs", []).append(("warning", p))
                if added:
                    shots[key(room, shot)] = new[0] if new else "taken"
                    note = projects.save_note(_save(pid, stage))
                    if note:
                        st.session_state.setdefault("_pw_msgs", []).append(("warning", note))
                st.session_state["_pw_up"] = ver + 1
                st.rerun()
            if c1.button("Skip this one", key=f"pw_skip_{stage}", **compat.stretch(),
                         help="For a shot that doesn't apply: a room with three walls, a floor already covered."):
                shots[key(room, shot)] = SKIP
                _save(pid, stage)
                st.rerun()
            if c2.button(f"Skip the rest of {room}", key=f"pw_skiproom_{stage}", **compat.stretch()):
                for r, s in walk:
                    if r == room:
                        shots.setdefault(key(r, s), SKIP)
                _save(pid, stage)
                st.rerun()
    elif total:
        st.success(f"The walk is complete: {taken} photographs, filed in Photos by room"
                   + (f" ({skipped} skipped)." if skipped else "."))

    if compact:
        return
    st.markdown('<div class="module-tag">Where it stands</div>', unsafe_allow_html=True)
    mark = lambda v: "—" if v == SKIP else ("✓" if v else "")
    if stage == "existing":
        st.dataframe([{"Where": r, "Shot": s, "": mark(shots.get(key(r, s)))} for r, s in walk],
                     hide_index=True, **compat.stretch(), height=min(520, 40 + 35 * len(walk)))
    else:
        st.dataframe([{"Room": r, **{s.split(" (")[0]: mark(shots.get(key(r, s))) for s in SHOTS}} for r in room_list],
                     hide_index=True, **compat.stretch(), height=min(520, 40 + 35 * len(room_list)))
    c1, c2 = st.columns(2)
    with c1.expander("The rooms on this job"):
        with st.form("pw_rooms", border=False):
            text = st.text_area("One room to a line, in the order you walk them", value="\n".join(room_list), height=220)
            if st.form_submit_button("Save the rooms"):
                new = [" ".join(x.split())[:60] for x in text.split("\n") if x.strip()][:60]
                proj["rooms"] = new
                note = projects.save_note(projects.update_project(pid, rooms=new))
                st.session_state.setdefault("_pw_msgs", []).append(("warning", note) if note else ("success", "Rooms saved."))
                st.rerun()
    with c2.expander("Take one again, or start this walk over"):
        done = [k for k, v in shots.items() if k in {key(r, s) for r, s in walk}]
        if done:
            pick = st.selectbox("Shot", done, format_func=lambda k: k.replace("|", ", "), key=f"pw_redo_{stage}")
            if st.button("Take this one again", key=f"pw_redo_go_{stage}"):
                shots.pop(pick, None)
                # a merge can't take a key out of a map: write the whole map in its place
                firebase.doc_update(COL_WALKSHOTS, f"{pid}_{stage}", {"shots": shots}) if firebase.is_live() else None
                st.rerun()
            if st.button("Start this walk over", key=f"pw_reset_{stage}"):
                shots.clear()
                firebase.doc_update(COL_WALKSHOTS, f"{pid}_{stage}", {"shots": {}}) if firebase.is_live() else None
                st.session_state.setdefault("_pw_msgs", []).append(
                    ("info", "Started over. The photographs already taken are still in Photos."))
                st.rerun()
        else:
            st.caption("Nothing taken yet.")
