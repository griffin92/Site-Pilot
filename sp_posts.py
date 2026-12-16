"""Posted codes: the other things a code on a wall can do.

sp_signs puts a sign in every room. The same idea answers other questions
where they are asked, and takes a record where it is made:

  FOR THE CREW (the crew's link)
    gate      sign in on arrival: who, which company, how many, rules read.
              Fills the daily report's manpower on its own.
    deliver   a driver at the gate: where to drop, who to call, and a record
              of what came with a photograph.
    hold      a tag on work that must not be covered. Scanning it says
              whether it has been cleared.
    hazard    anyone can report a hazard or a near miss without giving a name.
    shutoff   a tag at the water main, the gas, the panel: what it controls.
    (check-out, at the end of the day, is on the room's own page.)
  FOR THE OWNERS (their own link)
    punch     at the walkthrough, add an item to a room's punch list.
    house     the house manual: finishes, equipment, warranties, shutoffs and
              what is inside the walls. It is meant to stay after the job.
  FOR THE NEIGHBOURS (their own link)
    notice    what is coming on the street, and who to call.

Each link opens only its own kinds of page (sp_signs.KIND_SCOPE). Everything
written through a code is short, counted per day, and lands in one log for
the superintendent to read; none of it changes the job's records by itself,
except a punch item, which is what the owners' walkthrough is for.
"""
import re
import secrets
from datetime import date, datetime, timedelta

import streamlit as st

import sp_compat as compat
import sp_firebase as firebase
import sp_photos as photos
import sp_signs as signs
from sp_config import COL_PROJECTS, COL_PUNCH, COL_SIGNLINKS, COL_SITELOG

# kind -> (most from one phone in a visit, most through the link in a day)
LIMITS = {"signin": (3, 250), "checkout": (6, 120), "delivery": (4, 40), "hazard": (4, 30), "punch": (60, 150)}
NOISY = re.compile(r"demol|excavat|concrete|\bpour|crane|truss|dumpster|paving|asphalt|roofing|deliver|saw ?cut|"
                   r"jackhammer|utility|water service|sewer|street", re.I)
VIEWS = ["Room signs", "Gate", "Hold tags", "Shutoffs", "Owners", "Neighbours", "Site log"]


def _esc(v):
    return str(v).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _clean(v, n):
    return " ".join(str(v or "").split())[:n]


def _say(level, text):
    st.session_state.setdefault("_sign_msgs", []).append((level, text))


# --------------------------------------------------------------- the log

def allow(link_id, kind, today=None):
    """May one more of this kind come through this link from this phone today? (ok, what to tell them)"""
    per_visit, per_day = LIMITS[kind]
    if st.session_state.get(f"_post_n_{kind}", 0) >= per_visit:
        return False, "That is the limit from one phone for now. Call or text the superintendent."
    today = (today or datetime.now().date()).isoformat()
    link = firebase.doc_get(COL_SIGNLINKS, link_id) or {}
    if int(((link.get("n") or {}).get(today) or {}).get(kind, 0)) >= per_day:
        return False, "Too many have come in today. Call or text the superintendent."
    return True, ""


def log(proj, link_id, kind, photo=None, **fields):
    """Keep one thing that came in through a code. -> the record, or None."""
    pid = proj["id"]
    now = datetime.now()
    eid = f"{now:%Y%m%d%H%M%S}{secrets.token_hex(3)}"
    rec = {"project_id": pid, "id": eid, "kind": kind, "at": now.isoformat(timespec="seconds"),
           "date": now.date().isoformat(), **fields}
    if photo is not None:
        try:
            data, _ = photos._prepare(photo)              # re-made as a plain JPEG: it is a picture or it is refused
            path = firebase.upload_bytes(f"projects/{pid}/sitelog/{eid}.jpg", data, "image/jpeg")
            if path:
                rec["photo"] = path
        except Exception:
            pass
    if not firebase.doc_set(COL_SITELOG, f"{pid}_{eid}", rec):
        return None
    link = firebase.doc_get(COL_SIGNLINKS, link_id) or {}
    n = int(((link.get("n") or {}).get(rec["date"]) or {}).get(kind, 0)) + 1
    firebase.doc_set(COL_SIGNLINKS, link_id, {"n": {rec["date"]: {kind: n}}})
    st.session_state[f"_post_n_{kind}"] = st.session_state.get(f"_post_n_{kind}", 0) + 1
    return rec


def entries(pid, refresh=False):
    store = st.session_state.setdefault("_sitelog", {})
    if refresh or pid not in store:
        store[pid] = (firebase.doc_list(COL_SITELOG, where=("project_id", "==", pid), limit=5000)
                      if firebase.is_live() else [])
    return store[pid]


def manpower(pid, iso):
    """The day's sign-ins as the daily report wants its crews: [{"company", "trade", "workers", "hours"}].
    One person signing in twice is counted once."""
    seen, by = set(), {}
    for e in entries(pid):
        if e.get("kind") != "signin" or e.get("date") != iso:
            continue
        key = (str(e.get("name", "")).lower(), str(e.get("company", "")).lower())
        if key in seen:
            continue
        seen.add(key)
        by[e.get("company") or "No company given"] = by.get(e.get("company") or "No company given", 0) + max(1, int(e.get("count") or 1))
    return [{"company": c, "trade": "", "workers": n, "hours": 8.0} for c, n in sorted(by.items())]


def brief(pid):
    """For the Today page: hazards reported and not yet dealt with."""
    try:
        return [f"{e.get('where') or 'On site'}: {str(e.get('text', ''))[:90]}" for e in entries(pid)
                if e.get("kind") == "hazard" and not e.get("done")]
    except Exception:
        return []


# -------------------------------------------------------------- holds

def hold_state(pid, h):
    """("ok" | "hold", when it cleared, why). A hold clears by hand, or by itself when the inspection it waits on passes."""
    if h.get("cleared"):
        return "ok", str(h["cleared"])[:10], "Cleared by the superintendent"
    if h.get("inspection"):
        try:
            import sp_inspect as inspect_
            for i in inspect_._items(pid):
                if i.get("type") == h["inspection"] and i.get("status") == "Passed":
                    return "ok", str(i.get("scheduled") or i.get("updated") or "")[:10], f"{h['inspection']} inspection passed"
        except Exception:
            pass
    return "hold", "", ""


# ---------------------------------------------------------- public pages

def _head(proj, s, title, sub=""):
    st.markdown(f'<div class="title-line"><span class="tl-name">{_esc(s.get("company") or "")}</span>'
                f'<span class="tl-meta">{_esc(proj.get("name", ""))}</span></div>'
                f'<div class="section-title" style="font-size:2em">{_esc(title)}</div>', unsafe_allow_html=True)
    if sub:
        st.caption(sub)


def _contact(s):
    phone = re.sub(r"[^\d+]", "", str(s.get("phone") or ""))
    bits = [f"Superintendent: {_esc(s.get('super'))}" if s.get("super") else "",
            f'<a href="tel:{phone}">{_esc(s.get("phone"))}</a>' if phone else ""]
    if any(bits):
        st.markdown(f'<div class="kv">{" · ".join(b for b in bits if b)}</div>', unsafe_allow_html=True)


def _tag(text):
    st.markdown(f'<div class="module-tag" style="margin-top:18px">{_esc(text)}</div>', unsafe_allow_html=True)


def _msgs():
    for level, text in st.session_state.pop("_post_msg", []):
        getattr(st, level)(text)


def _sent(ok, said):
    st.session_state["_post_msg"] = [("success" if ok else "warning", said)]
    st.rerun()


def page_gate(proj, s, rid):
    _head(proj, s, "Sign in", "Everyone working here signs in each day. It takes ten seconds.")
    _contact(s)
    _msgs()
    rules = [r for r in s.get("rules") or [] if str(r).strip()]
    with st.form("gate_in", clear_on_submit=True, border=False):
        name = st.text_input("Your name", max_chars=50)
        company = st.text_input("Company", max_chars=60)
        count = st.number_input("How many in your crew today, counting you", min_value=1, max_value=40, value=1, step=1)
        if rules:
            st.markdown("**Site rules**")
            for k, r in enumerate(rules, 1):
                st.markdown(f"{k}. {_esc(r)}")
        agree = st.checkbox("I have read the site rules and will follow them")
        if st.form_submit_button("Sign in", type="primary"):
            if len(_clean(name, 50)) < 2 or len(_clean(company, 60)) < 2:
                _sent(False, "Put your name and your company.")
            if rules and not agree:
                _sent(False, "Tick the box to say you have read the site rules.")
            ok, why = allow(s["_link"], "signin")
            if not ok:
                _sent(False, why)
            rec = log(proj, s["_link"], "signin", name=_clean(name, 50), company=_clean(company, 60), count=int(count),
                      rules=bool(agree))
            _sent(bool(rec), f"Signed in at {datetime.now():%I:%M %p}. Work safe." if rec else "That did not go through. Tell the superintendent.")
    token = st.query_params.get("sign")
    signs.go("I am making a delivery", f"?sign={token}&k=deliver")
    signs.go("Report a hazard or a near miss", f"?sign={token}&k=hazard")


def page_deliver(proj, s, rid):
    _head(proj, s, "Deliveries")
    _contact(s)
    drop = str((s.get("gate") or {}).get("drop") or "").strip()
    _tag("Where it goes")
    if drop:
        for line in drop.split("\n"):
            if line.strip():
                st.markdown(f"- {_esc(line.strip())}")
    else:
        st.write("Call the superintendent before you unload.")
    _tag("Record the delivery")
    _msgs()
    with st.form("gate_del", clear_on_submit=True, border=False):
        company = st.text_input("Supplier or carrier", max_chars=60)
        what = st.text_input("What you are delivering", max_chars=160, placeholder="e.g. 14 trusses, 2 bundles")
        shot = st.file_uploader("Photo of the load or the ticket (optional)", type=photos.ACCEPT)
        if st.form_submit_button("Record it", type="primary"):
            if len(_clean(company, 60)) < 2 or len(_clean(what, 160)) < 3:
                _sent(False, "Put who you are and what you are delivering.")
            ok, why = allow(s["_link"], "delivery")
            if not ok:
                _sent(False, why)
            rec = log(proj, s["_link"], "delivery", photo=shot, company=_clean(company, 60), text=_clean(what, 160))
            _sent(bool(rec), "Recorded. Thank you." if rec else "That did not go through. Call the superintendent.")


def page_hold(proj, s, rid):
    h = next((x for x in s.get("holds") or [] if str(x.get("id")) == str(rid)), None)
    if h is None:
        _head(proj, s, "This tag is no longer in use")
        _contact(s)
        return
    state, when, why = hold_state(proj["id"], h)
    _head(proj, s, h.get("what", ""), h.get("where", ""))
    if state == "ok":
        st.markdown('<div class="report-box accent-verified" style="font-size:1.5em;font-weight:600">OK TO COVER</div>',
                    unsafe_allow_html=True)
        st.write(why + (f", {when}." if when else "."))
    else:
        st.markdown('<div class="report-box accent-alert" style="font-size:1.5em;font-weight:600">DO NOT COVER</div>',
                    unsafe_allow_html=True)
        st.write("Waiting on: " + (h.get("waiting") or h.get("inspection") or "the superintendent's say-so") + ".")
        st.caption("Covering work that has not been inspected means opening it again. If you are held up by this, "
                   "call the superintendent.")
    _contact(s)


def page_hazard(proj, s, rid):
    _head(proj, s, "Report a hazard or a near miss", "No name needed. It goes straight to the superintendent.")
    st.warning("If someone is hurt or in danger right now, call 911 first, then the superintendent.")
    _contact(s)
    _msgs()
    rooms = [r["room"] for r in signs.room_records(proj, s)]
    with st.form("haz", clear_on_submit=True, border=False):
        where = st.selectbox("Where", ["Outside or the whole site"] + rooms)
        text = st.text_area("What you saw, or what nearly happened", max_chars=400, height=110)
        shot = st.file_uploader("Photo (optional)", type=photos.ACCEPT)
        name = st.text_input("Your name (optional)", max_chars=50)
        if st.form_submit_button("Send it", type="primary"):
            if len(_clean(text, 400)) < 8:
                _sent(False, "Say what you saw.")
            ok, why = allow(s["_link"], "hazard")
            if not ok:
                _sent(False, why)
            rec = log(proj, s["_link"], "hazard", photo=shot, where=where, text=_clean(text, 400), name=_clean(name, 50), done=False)
            _sent(bool(rec), "Sent. Thank you for saying something." if rec else "That did not go through. Tell the superintendent.")


def _shutoff_rows(s, only=None):
    rows = [x for x in s.get("shutoffs") or [] if str(x.get("what") or "").strip()]
    for x in rows:
        if only is not None and str(x.get("id")) != str(only):
            continue
        st.markdown(f"**{_esc(x['what'])}**")
        st.markdown('<div class="sp-week">' + "".join(
            f'<div class="w-row" style="grid-template-columns:minmax(0,1fr) minmax(0,2fr)"><div style="color:var(--sp-dim)">{a}</div>'
            f'<div>{_esc(b)}</div></div>' for a, b in (("Where", x.get("where")), ("Shuts off", x.get("controls")),
                                                       ("How", x.get("how"))) if str(b or "").strip()) + "</div>",
                    unsafe_allow_html=True)
    return rows


def page_shutoff(proj, s, rid):
    x = next((i for i in s.get("shutoffs") or [] if str(i.get("id")) == str(rid)), None)
    _head(proj, s, x["what"] if x else "Shutoffs")
    st.warning("Gas smell, fire or someone hurt: get out and call 911 first.")
    if x:
        _shutoff_rows(s, only=rid)
    _contact(s)
    others = [i for i in s.get("shutoffs") or [] if x is None or i.get("id") != x.get("id")]
    if others:
        _tag("Every shutoff on this job")
        _shutoff_rows({"shutoffs": others})


def page_punch(proj, s, rid):
    rooms = signs.room_records(proj, s)
    rec = next((r for r in rooms if str(r["id"]) == str(rid)), None)
    token = st.query_params.get("sign")
    if rec is None:
        _head(proj, s, "Walkthrough", "Choose the room you are standing in.")
        for r in rooms:
            signs.go(r["room"], f"?sign={token}&k=punch&r={r['id']}")
        return
    _head(proj, s, rec["room"], "Walkthrough: add anything in this room that needs attention.")
    _msgs()
    mine = st.session_state.get("_post_punch", [])
    with st.form("walk_punch", clear_on_submit=True, border=False):
        what = st.text_area("What needs attention", max_chars=300, height=90,
                            placeholder="e.g. Paint touch-up at the window return, left side")
        shot = st.file_uploader("Photo (optional)", type=photos.ACCEPT)
        name = st.text_input("Your name", value=st.session_state.get("_post_name", ""), max_chars=50)
        if st.form_submit_button("Add it", type="primary"):
            if len(_clean(what, 300)) < 4 or len(_clean(name, 50)) < 2:
                _sent(False, "Say what needs attention, and put your name.")
            ok, why = allow(s["_link"], "punch")
            if not ok:
                _sent(False, why)
            st.session_state["_post_name"] = _clean(name, 50)
            n = add_punch(proj, rec["room"], _clean(what, 300), _clean(name, 50), shot)
            if n:
                log(proj, s["_link"], "punch", room=rec["room"], text=_clean(what, 300), name=_clean(name, 50), n=n)
                st.session_state.setdefault("_post_punch", []).append((rec["room"], _clean(what, 300)))
            _sent(bool(n), f"Added as punch item #{n}." if n else "That did not go through. Tell the superintendent.")
    if mine:
        _tag(f"Added on this walk ({len(mine)})")
        for room, text in mine:
            st.markdown(f"- {_esc(room)}: {_esc(text)}")
    others = [r for r in rooms if r["id"] != rec["id"]]
    with st.expander("Another room"):
        for r in others:
            signs.go(r["room"], f"?sign={token}&k=punch&r={r['id']}")


def add_punch(proj, room, text, who, shot=None):
    """A punch item from the owners' walkthrough. -> its number, or None."""
    pid = proj["id"]
    have = firebase.doc_list(COL_PUNCH, where=("project_id", "==", pid), limit=3000) or []
    fresh = firebase.doc_get(COL_PROJECTS, pid) or {}
    n = max([int(i.get("n") or 0) for i in have] + [int(fresh.get("punch_counter") or 0)]) + 1
    item = {"project_id": pid, "n": n, "created": datetime.now().isoformat(), "page": None, "x": None, "y": None,
            "sig": "", "status": "Open", "closed": "", "description": text, "location": room, "trade": "",
            "priority": "Normal", "due": "", "note": f"From {who}, at the walkthrough", "source": "walkthrough"}
    if shot is not None:
        try:
            data, _ = photos._prepare(shot)
            key = f"projects/{pid}/punch/{n}_open_{int(datetime.now().timestamp())}.jpg"
            if firebase.upload_bytes(key, data, "image/jpeg"):
                item["photo_open"] = key
        except Exception:
            pass
    if not firebase.doc_set(COL_PUNCH, f"{pid}_{n}", item):
        return None
    firebase.doc_set(COL_PROJECTS, pid, {"punch_counter": n})
    return n


def wall_photos(proj):
    """{room: [photo records]} taken on the walks before the walls were closed."""
    try:
        import sp_photowalk as photowalk
        ids = {}
        for stage, _ in photowalk.STAGES[:2]:
            for key, pid_ in (photowalk._rec(proj["id"], stage).get("shots") or {}).items():
                if pid_ and pid_ != photowalk.SKIP:
                    ids[pid_] = key.split("|")[0]
        out = {}
        for m in photos.list_media(proj["id"]):
            if m.get("id") in ids:
                out.setdefault(ids[m["id"]], []).append(m)
        return out
    except Exception:
        return {}


def page_house(proj, s, rid):
    H = s.get("house") or {}
    _head(proj, s, "Your house manual", str(s.get("address") or proj.get("name", "")))
    if str(H.get("notes") or "").strip():
        st.write(H["notes"])
    rooms = signs.room_records(proj, s)
    done = [(r, signs.pairs(r.get("finishes")) + signs.chosen(proj["id"], r["room"])) for r in rooms]
    done = [(r, rows) for r, rows in done if rows]
    if done:
        _tag("Finishes and fixtures, room by room")
        for r, rows in done:
            with st.expander(r["room"]):
                st.markdown('<div class="sp-week">' + "".join(
                    f'<div class="w-row" style="grid-template-columns:minmax(0,1fr) minmax(0,1.6fr)">'
                    f'<div style="color:var(--sp-dim)">{_esc(a) or "&nbsp;"}</div><div>{_esc(b)}</div></div>' for a, b in rows)
                    + "</div>", unsafe_allow_html=True)
    for title, key in (("Equipment and appliances", "equipment"), ("Warranties and who to call", "warranty"),
                       ("Looking after it", "care")):
        rows = signs.pairs(H.get(key))
        if rows:
            _tag(title)
            st.markdown('<div class="sp-week">' + "".join(
                f'<div class="w-row" style="grid-template-columns:minmax(0,1fr) minmax(0,1.6fr)">'
                f'<div style="color:var(--sp-dim)">{_esc(a) or "&nbsp;"}</div><div>{_esc(b)}</div></div>' for a, b in rows)
                + "</div>", unsafe_allow_html=True)
    if [x for x in s.get("shutoffs") or [] if str(x.get("what") or "").strip()]:
        _tag("Shutoffs")
        _shutoff_rows(s)
    if H.get("walls", True):
        walls = wall_photos(proj)
        if walls:
            _tag("Inside the walls")
            st.caption("Photographed before the walls were closed: where the pipes, wires and blocking run.")
            room = st.selectbox("Room", sorted(walls), key="house_room")
            for m in walls.get(room, [])[:12]:
                data = photos.photo_bytes(m)
                if data:
                    st.image(data, caption=m.get("caption") or "")
    _tag("Builder")
    st.write(str(s.get("company") or ""))
    _contact({"super": H.get("contact") or "", "phone": H.get("phone") or ""})


def page_notice(proj, s, rid):
    N = s.get("notice") or {}
    _head(proj, s, "Construction next door", str(s.get("address") or ""))
    if str(N.get("intro") or "").strip():
        st.write(N["intro"])
    if str(N.get("hours") or "").strip():
        _tag("Work hours")
        st.write(N["hours"])
    today = datetime.now().date().isoformat()
    coming = sorted([i for i in N.get("items") or [] if str(i.get("date") or "9999") >= today and str(i.get("what") or "").strip()],
                    key=lambda i: str(i.get("date")))
    _tag("What is coming")
    if coming:
        st.markdown('<div class="sp-week">' + "".join(
            f'<div class="w-row" style="grid-template-columns:110px minmax(0,1fr)"><div style="color:var(--sp-dim)">'
            f'{_esc(_nice(i.get("date")))}</div><div>{_esc(i["what"])}</div></div>' for i in coming[:20]) + "</div>",
            unsafe_allow_html=True)
    else:
        st.write("Nothing out of the ordinary is planned for the next while.")
    _tag("Who to call")
    _contact({"super": N.get("contact") or s.get("super") or "", "phone": N.get("phone") or s.get("phone") or ""})
    st.caption("If something about the work is causing you a problem, call. We would rather hear it from you.")


def _nice(iso):
    try:
        d = date.fromisoformat(str(iso)[:10])
        return f"{d:%a %b} {d.day}"
    except ValueError:
        return str(iso or "")


PAGES = {"gate": page_gate, "deliver": page_deliver, "hold": page_hold, "hazard": page_hazard, "shutoff": page_shutoff,
         "punch": page_punch, "house": page_house, "notice": page_notice}


def checkout_form(proj, s, room):
    """On a room's own page: what got done here today."""
    with st.expander("End of day: check out of this room"):
        with st.form("room_out", clear_on_submit=True, border=False):
            who = st.text_input("Your name and company", max_chars=60, key="out_who")
            did = st.text_area("What got done in this room today", max_chars=300, height=80)
            pct = st.select_slider("Your work in this room is about", ["Just started", "25%", "50%", "75%", "Done"], value="50%")
            block = st.text_input("Anything holding you up", max_chars=200, placeholder="Leave empty if nothing")
            shot = st.file_uploader("Photo (optional)", type=photos.ACCEPT)
            if st.form_submit_button("Check out"):
                if len(_clean(who, 60)) < 2 or len(_clean(did, 300)) < 4:
                    st.session_state["_sign_msg"] = [("warning", "Put your name and what got done.")]
                    st.rerun()
                ok, why = allow(s["_link"], "checkout")
                rec = log(proj, s["_link"], "checkout", photo=shot, room=room, name=_clean(who, 60), text=_clean(did, 300),
                          pct=pct, block=_clean(block, 200)) if ok else None
                st.session_state["_sign_msg"] = [("success", "Checked out. Thank you.") if rec else ("warning", why or "That did not go through.")]
                st.rerun()


# ----------------------------------------------------------- printed sheets

def sheet(proj, s, kind, item=None, dpi=150):
    co, job = str(s.get("company") or "").strip() or "Company name", proj.get("name", "")
    who = [("Superintendent", s.get("super")), ("Call or text", s.get("phone"))]
    if kind == "gate":
        return signs.poster(co, job, "Everyone, every day", "Sign in here", [("Permit", s.get("permit"))] + who + [("Address", s.get("address"))],
                            "Site rules", s.get("rules"), signs.code_url(s, "gate"),
                            "Scan to sign in, record a delivery, or report a hazard",
                            "Signing in is how we know who is on site if something goes wrong.", dpi=dpi)
    if kind == "hold":
        return signs.poster("DO NOT COVER", job, "Hold", item.get("what", ""), [("Where", item.get("where")),
                            ("Waiting on", item.get("waiting") or item.get("inspection"))] + who, "", [],
                            signs.code_url(s, "hold", item["id"]), "Scan to see whether this is cleared to cover",
                            "Covering work that has not been inspected means opening it again.", band_fill=(170, 30, 30), dpi=dpi)
    if kind == "shutoff":
        return signs.poster("SHUTOFF", job, "This is the", item.get("what", ""), [("Shuts off", item.get("controls")), ("How", item.get("how"))] + who,
                            "", [], signs.code_url(s, "shutoff", item["id"]), "Scan for every shutoff on this job",
                            "Gas smell, fire or someone hurt: get out and call 911 first.", band_fill=(170, 30, 30), dpi=dpi)
    if kind == "punch":
        return signs.poster(co, job, "Walkthrough", "Scan to add to the punch list", who, "How it works",
                            ["Scan the code and choose the room you are in", "Say what needs attention, add a photo if it helps",
                             "It goes straight onto the punch list with your name"], signs.code_url(s, "punch"),
                            "Scan to start", "For the owners and the architect at the walkthrough.", dpi=dpi)
    if kind == "house":
        H = s.get("house") or {}
        return signs.poster(co, str(s.get("address") or job), "Keep this", "House manual", [("Built by", co), ("Call", H.get("phone") or s.get("phone"))],
                            "Inside", ["Finishes and fixtures, room by room", "Equipment, appliances and warranties",
                                       "Every shutoff and what it controls", "Photographs of what is inside the walls"],
                            signs.code_url(s, "house"), "Scan to open your house manual",
                            "Post inside the electrical panel door or the mechanical room.", numbered=False, dpi=dpi)
    N = s.get("notice") or {}
    return signs.poster(co, str(s.get("address") or job), "To our neighbours", "Construction next door",
                        [("Work hours", N.get("hours")), ("Who to call", N.get("contact") or s.get("super")),
                         ("Phone", N.get("phone") or s.get("phone"))], "", [], signs.code_url(s, "notice"),
                        "Scan to see what is coming on the street and when",
                        "If something about the work is causing you a problem, call. We would rather hear it from you.", dpi=dpi)


def _print(proj, s, kind, items, key, label, name):
    """A 'make it, then download it' pair for one kind of sheet."""
    c1, c2 = st.columns([1, 3])
    if c1.button(label, key=f"post_mk_{key}", **compat.stretch()):
        with st.spinner("Making it..."):
            pages = [sheet(proj, s, kind, i) for i in (items or [None])]
            st.session_state[f"_post_pdf_{key}"] = signs.pdf_of(pages)
    got = st.session_state.get(f"_post_pdf_{key}")
    if got:
        c2.download_button(f"Download ({name})", got, file_name=name, mime="application/pdf", key=f"post_dl_{key}")


def link_controls(proj, s, scope, noun, warn=""):
    """Make, switch off, date or replace one of the three links. -> has it been made?"""
    L = signs.lk(s, scope)
    if warn:
        st.caption(warn)
    if not L.get("token"):
        if st.button(f"Make the {noun} link", key=f"post_mklink_{scope}", type="primary", disabled=not firebase.is_live()):
            s.setdefault("url", signs.base_url(s))
            signs._save(proj, signs.make_link(proj, s, scope))
            _say("success", f"The {noun} link is made.")
            st.rerun()
        return False
    link = (firebase.doc_get(COL_SIGNLINKS, signs._hash(L["token"])) if firebase.is_live() else None) or {}
    opens = int(link.get("opens") or 0)
    st.caption(f"The {noun} link is **{'on' if L.get('on') else 'switched off'}**, made {str(L.get('made', ''))[:10]}"
               + (f", ends {L['expires']}" if L.get("expires") else ", with no end date")
               + f". Opened {opens} time{'s' if opens != 1 else ''}.")
    c1, c2, c3 = st.columns(3, vertical_alignment="bottom")
    on = c1.toggle("It works", value=bool(L.get("on")), key=f"post_on_{scope}")
    try:
        was = date.fromisoformat(str(L.get("expires"))[:10]) if L.get("expires") else None
    except ValueError:
        was = None
    ends = c2.date_input("Stops working after", value=was, key=f"post_ends_{scope}", format="MM/DD/YYYY")
    if (on != bool(L.get("on")) or (ends.isoformat() if ends else "") != (L.get("expires") or "")) and \
            c3.button("Save", key=f"post_lsave_{scope}", type="primary", **compat.stretch()):
        L.update(on=on, expires=ends.isoformat() if ends else "")
        signs._save(proj, s)
        signs.sync_link(proj, s, scope)
        _say("success", "Saved.")
        st.rerun()
    with st.popover("Replace this link"):
        st.write("Everything already printed with this link stops working at once.")
        if st.button("Replace it", key=f"post_repl_{scope}"):
            signs._save(proj, signs.make_link(proj, s, scope))
            _say("warning", f"The {noun} link is replaced. Print again.")
            st.rerun()
    return True


# ------------------------------------------------------------- the views

def _need_crew(s):
    if s.get("token"):
        return True
    st.info("Make the crew's link first: open **Room signs** above and press **Make the link**. The gate sign, hold "
            "tags and shutoff tags all use it.")
    return False


def view_gate(proj, s, drawing_index):
    st.caption("One sign at the entrance. A worker scans it to sign in; a driver scans it to see where to drop and to "
               "record the delivery; anyone can report a hazard from it. Sign-ins fill the daily report's manpower.")
    G = dict(s.get("gate") or {})
    with st.form("post_gate", border=False):
        drop = st.text_area("Where deliveries go, one instruction to a line", value=G.get("drop", ""), height=110,
                            placeholder="Back in from 24th Street; do not block the neighbour's drive\nLumber on the "
                                        "driveway pad, off the grass\nCall before you unload anything by crane or boom")
        if st.form_submit_button("Save"):
            G["drop"] = "\n".join(x.strip()[:160] for x in drop.split("\n") if x.strip())[:1200]
            s["gate"] = G
            signs._save(proj, s)
            _say("success", "Saved.")
            st.rerun()
    if _need_crew(s):
        _print(proj, s, "gate", None, "gate", "Make the gate sign", "gate-sign.pdf")
        st.caption(f"What it opens: {signs.code_url(s, 'gate')}")
    today = datetime.now().date().isoformat()
    crew = manpower(proj["id"], today)
    st.markdown('<div class="module-tag" style="margin-top:22px">On site today</div>', unsafe_allow_html=True)
    if crew:
        st.dataframe([{"Company": c["company"], "People": c["workers"]} for c in crew], hide_index=True, **compat.stretch())
        st.caption(f"{sum(c['workers'] for c in crew)} people from {len(crew)} compan{'ies' if len(crew) != 1 else 'y'}. "
                   f"Tonight's daily report starts from these.")
    else:
        st.caption("Nobody has signed in today.")


def _list_editor(proj, s, key, fields, label, placeholder_row):
    """A small table kept on the settings: rows with a number for life."""
    rows = [dict(r) for r in s.get(key) or []]
    table = [{f: r.get(k, "") for f, k in fields} | {"Remove": False} for r in rows] or [placeholder_row | {"Remove": False}]
    edited = st.data_editor(table, hide_index=True, num_rows="dynamic", **compat.stretch(), key=f"post_tbl_{key}_{len(rows)}",
                            column_config={fields[0][0]: st.column_config.TextColumn(required=True, max_chars=80, width="medium")})
    if st.button(label, key=f"post_save_{key}", type="primary"):
        nxt = max([int(r.get("id") or 0) for r in rows] + [0]) + 1
        out = []
        for k, e in enumerate(edited):
            if e.get("Remove") or not _clean(e.get(fields[0][0]), 80):
                continue
            base = dict(rows[k]) if k < len(rows) else {"id": nxt}
            if k >= len(rows):
                nxt += 1
            for f, kk in fields:
                base[kk] = _clean(e.get(f), 160)
            out.append(base)
        s[key] = out
        signs._save(proj, s)
        _say("success", "Saved.")
        st.rerun()
    return rows


def view_holds(proj, s, drawing_index):
    pid = proj["id"]
    st.caption("A tag for anything that must not be covered until it is inspected or you have looked at it. Tape it "
               "on the work. Scanning it shows DO NOT COVER or OK TO COVER, live.")
    try:
        import sp_inspect as inspect_
        kinds = sorted({i.get("type") for i in inspect_._items(pid) if i.get("type")})
    except Exception:
        kinds = []
    rows = _list_editor(proj, s, "holds", [("What must not be covered", "what"), ("Where", "where"), ("Waiting on", "waiting"),
                                           ("Inspection that clears it", "inspection")], "Save the holds",
                        {"What must not be covered": "", "Where": "", "Waiting on": "", "Inspection that clears it": ""})
    if kinds:
        st.caption("To have a hold clear by itself, type the inspection's name exactly as it is on the Inspections "
                   "page: " + ", ".join(kinds[:12]) + ".")
    if not rows:
        return
    st.markdown('<div class="module-tag" style="margin-top:22px">How they stand</div>', unsafe_allow_html=True)
    for h in rows:
        state, when, why = hold_state(pid, h)
        c1, c2 = st.columns([3, 1], vertical_alignment="center")
        c1.markdown(("✓ **OK to cover**" if state == "ok" else "● **Hold**") + f" · {h.get('what', '')} · {h.get('where', '')}"
                    + (f" · {why} {when}" if state == "ok" else ""))
        if state == "hold":
            if c2.button("Clear it", key=f"post_clear_{h['id']}", **compat.stretch()):
                for x in s["holds"]:
                    if x.get("id") == h["id"]:
                        x["cleared"] = datetime.now().isoformat()
                signs._save(proj, s)
                st.rerun()
        elif h.get("cleared") and c2.button("Put it back on hold", key=f"post_unclear_{h['id']}", **compat.stretch()):
            for x in s["holds"]:
                if x.get("id") == h["id"]:
                    x["cleared"] = ""
            signs._save(proj, s)
            st.rerun()
    if _need_crew(s):
        live = [h for h in rows if hold_state(pid, h)[0] == "hold"]
        _print(proj, s, "hold", live, "hold", f"Make {len(live)} hold tag{'s' if len(live) != 1 else ''}", "hold-tags.pdf")


def view_shutoffs(proj, s, drawing_index):
    st.caption("A tag at each shutoff: the water main, the gas, the electrical panel, the well or sump. Whoever finds "
               "the leak at 6 am knows which valve and who to call. They also go in the owners' house manual.")
    rows = _list_editor(proj, s, "shutoffs", [("What it is", "what"), ("Where", "where"), ("Shuts off", "controls"), ("How", "how")],
                        "Save the shutoffs", {"What it is": "Main water shutoff", "Where": "", "Shuts off": "Whole house", "How": "Quarter turn clockwise"})
    if rows and _need_crew(s):
        _print(proj, s, "shutoff", rows, "shut", f"Make {len(rows)} shutoff tag{'s' if len(rows) != 1 else ''}", "shutoff-tags.pdf")


def view_owners(proj, s, drawing_index):
    st.caption("Two things for the owners, on a link of their own that the crew's signs do not share: the walkthrough "
               "(add punch items room by room) and the house manual, which is meant to stay after the job.")
    made = link_controls(proj, s, "owner", "owners'", "Leave the end date empty if the house manual should keep working "
                                                     "after the job. Switch the link off to end both.")
    H = dict(s.get("house") or {})
    st.markdown('<div class="module-tag" style="margin-top:22px">The house manual</div>', unsafe_allow_html=True)
    st.caption("Finishes and fixtures come from each room's sign, and shutoffs from the Shutoffs view, so they are "
               "typed once. Photographs from the two photo walks before the walls were closed are added by themselves.")
    with st.form("post_house", border=False):
        notes = st.text_area("A word to the owners (optional)", value=H.get("notes", ""), height=70, max_chars=600)
        equip = st.text_area("Equipment and appliances, one to a line", value=H.get("equipment", ""), height=110,
                             placeholder="Furnace: Carrier 59TP6, serial on the unit, filter 16x25x4\nWater heater: 50 gal, set to 120 F")
        warr = st.text_area("Warranties and who to call, one to a line", value=H.get("warranty", ""), height=110,
                            placeholder="Roof: 10 year workmanship, ABC Roofing (555) 010-0100\nPlumbing: 1 year, call the builder first")
        care = st.text_area("Looking after it, one to a line", value=H.get("care", ""), height=90,
                            placeholder="Gutters: clear spring and fall\nSump pump: test before the wet season")
        c1, c2 = st.columns(2)
        contact = c1.text_input("Who the owners call after the job", value=H.get("contact", ""), max_chars=60)
        phone = c2.text_input("Phone", value=H.get("phone", ""), max_chars=24)
        walls = st.checkbox("Include photographs of what is inside the walls", value=H.get("walls", True))
        if st.form_submit_button("Save the house manual", type="primary"):
            s["house"] = {"notes": _clean(notes, 600), "contact": _clean(contact, 60), "phone": _clean(phone, 24), "walls": bool(walls),
                          **{k: "\n".join(x.strip()[:200] for x in v.split("\n") if x.strip())[:3000]
                             for k, v in (("equipment", equip), ("warranty", warr), ("care", care))}}
            signs._save(proj, s)
            _say("success", "House manual saved.")
            st.rerun()
    if made:
        _print(proj, s, "house", None, "house", "Make the house manual card", "house-manual-card.pdf")
        _print(proj, s, "punch", None, "walk", "Make the walkthrough sign", "walkthrough-sign.pdf")
        st.caption(f"House manual: {signs.code_url(s, 'house')}")


def suggest_notices(pid, today):
    """Lines from the schedule a neighbour would want warning of, in the next eight weeks: [{"date", "what"}]."""
    try:
        import sp_schedule_panel as schedule_panel
        rows = ((schedule_panel.brief(pid, today) or {}).get("found") or {}).get("rows") or []
    except Exception:
        return []
    return [{"date": t["start"].isoformat(), "what": t["task"][:120]} for t in rows
            if today <= t["start"] <= today + timedelta(days=56) and NOISY.search(t.get("task", ""))][:15]


def view_neighbours(proj, s, drawing_index):
    st.caption("A letter for the houses either side and across the street, with a code that shows what is coming and "
               "who to call. It has its own link: a neighbour's code opens this page and nothing else.")
    made = link_controls(proj, s, "neigh", "neighbours'")
    N = dict(s.get("notice") or {})
    with st.form("post_notice", border=False):
        intro = st.text_area("A word to the neighbours", value=N.get("intro", "") or "We are building an addition next door and "
                             "will do our best to keep the disruption down. This page shows what is coming.", height=80, max_chars=500)
        c1, c2, c3 = st.columns(3)
        hours = c1.text_input("Work hours", value=N.get("hours", "") or "7:00 am to 5:00 pm, Monday to Friday", max_chars=80)
        contact = c2.text_input("Who to call", value=N.get("contact", "") or s.get("super", ""), max_chars=60)
        phone = c3.text_input("Phone", value=N.get("phone", "") or s.get("phone", ""), max_chars=24)
        if st.form_submit_button("Save"):
            N.update(intro=_clean(intro, 500), hours=_clean(hours, 80), contact=_clean(contact, 60), phone=_clean(phone, 24))
            s["notice"] = N
            signs._save(proj, s)
            _say("success", "Saved.")
            st.rerun()
    st.markdown('<div class="module-tag" style="margin-top:14px">What is coming</div>', unsafe_allow_html=True)
    items = [dict(i) for i in N.get("items") or []]
    table = [{"Date": _d(i.get("date")), "What": i.get("what", "")} for i in items] or [{"Date": None, "What": ""}]
    edited = st.data_editor(table, hide_index=True, num_rows="dynamic", **compat.stretch(), key=f"post_notice_tbl_{len(items)}",
                            column_config={"Date": st.column_config.DateColumn(format="MMM D"),
                                           "What": st.column_config.TextColumn(width="large", max_chars=140)})
    c1, c2 = st.columns([1, 2])
    if c1.button("Save what is coming", key="post_notice_save", type="primary", **compat.stretch()):
        N["items"] = [{"date": e["Date"].isoformat() if hasattr(e.get("Date"), "isoformat") else str(e.get("Date") or "")[:10],
                       "what": _clean(e.get("What"), 140)} for e in edited if _clean(e.get("What"), 140)]
        s["notice"] = N
        signs._save(proj, s)
        _say("success", "Saved. Dates that have passed drop off the neighbours' page by themselves.")
        st.rerun()
    offer = [o for o in suggest_notices(proj["id"], datetime.now().date()) if o["what"] not in {i.get("what") for i in items}]
    if offer and c2.button(f"Add {len(offer)} from the schedule", key="post_notice_sugg", **compat.stretch(),
                           help="Lines in the next eight weeks a neighbour would notice: concrete, cranes, demolition, "
                                "street work. Reword them for a neighbour before you save."):
        N["items"] = items + offer
        s["notice"] = N
        signs._save(proj, s)
        _say("success", f"Added {len(offer)} lines from the schedule. Reword them in plain terms.")
        st.rerun()
    if made:
        _print(proj, s, "notice", None, "notice", "Make the neighbours' letter", "neighbour-notice.pdf")


def _d(value):
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def view_log(proj, s, drawing_index):
    pid = proj["id"]
    c1, c2 = st.columns([1, 3], vertical_alignment="bottom")
    day = c1.date_input("Day", value=datetime.now().date(), key="post_log_day", format="MM/DD/YYYY")
    if c2.button("Refresh", key="post_log_refresh"):
        entries(pid, refresh=True)
        st.rerun()
    iso = day.isoformat()
    mine = sorted([e for e in entries(pid) if e.get("date") == iso], key=lambda e: e.get("at", ""))
    open_haz = [e for e in entries(pid) if e.get("kind") == "hazard" and not e.get("done")]
    if open_haz:
        st.markdown('<div class="module-tag">Hazards not yet dealt with</div>', unsafe_allow_html=True)
        for e in open_haz:
            with st.container(border=True):
                st.markdown(f"**{e.get('where', '')}** · {str(e.get('at', ''))[:16].replace('T', ' ')}"
                            + (f" · from {e['name']}" if e.get("name") else " · no name given"))
                st.write(e.get("text", ""))
                if e.get("photo"):
                    data = firebase.download_bytes(e["photo"])
                    if data:
                        st.image(data, width=360)
                if st.button("Dealt with", key=f"post_haz_{e['id']}"):
                    e["done"] = datetime.now().isoformat()
                    firebase.doc_set(COL_SITELOG, f"{pid}_{e['id']}", {"done": e["done"]})
                    st.rerun()
    ins = [e for e in mine if e.get("kind") == "signin"]
    st.markdown(f'<div class="module-tag" style="margin-top:18px">Signed in on {_nice(iso)}</div>', unsafe_allow_html=True)
    if ins:
        st.dataframe([{"Time": str(e.get("at", ""))[11:16], "Name": e.get("name", ""), "Company": e.get("company", ""),
                       "Crew": e.get("count", 1), "Rules read": "yes" if e.get("rules") else ""} for e in ins],
                     hide_index=True, **compat.stretch())
    else:
        st.caption("Nobody signed in.")
    for kind, title, cols in (("checkout", "Checked out of rooms", [("Room", "room"), ("Who", "name"), ("Done", "text"), ("Stands at", "pct"), ("Held up by", "block")]),
                              ("delivery", "Deliveries", [("From", "company"), ("What", "text")]),
                              ("punch", "Added at the walkthrough", [("Room", "room"), ("Item", "text"), ("By", "name")])):
        got = [e for e in mine if e.get("kind") == kind]
        if not got:
            continue
        st.markdown(f'<div class="module-tag" style="margin-top:18px">{title}</div>', unsafe_allow_html=True)
        st.dataframe([{"Time": str(e.get("at", ""))[11:16], **{c: e.get(k, "") for c, k in cols}, "Photo": "yes" if e.get("photo") else ""}
                      for e in got], hide_index=True, **compat.stretch())
        shots = [e for e in got if e.get("photo")]
        if shots:
            pick = st.selectbox("See a photo", shots, format_func=lambda e: f"{str(e.get('at', ''))[11:16]} {e.get('room') or e.get('company') or ''}",
                                key=f"post_log_ph_{kind}", index=None, placeholder="Choose one")
            if pick:
                data = firebase.download_bytes(pick["photo"])
                if data:
                    st.image(data, width=520)


VIEW_FN = {"Gate": view_gate, "Hold tags": view_holds, "Shutoffs": view_shutoffs, "Owners": view_owners,
           "Neighbours": view_neighbours, "Site log": view_log}
