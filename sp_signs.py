"""Room signs: a sheet posted in every room, with a code that opens that
room's drawings, finishes and notes on a phone. No sign-in.

WHY. Most of what a superintendent is asked in a day is already on a drawing
or in a selection sheet: which tile, what height, whose fixture. The person
asking is standing in the room with a phone. A sign on the wall that answers
it there saves the walk to find the superintendent, and the wrong guess when
he cannot be found.

WHAT IS BEHIND THE CODE, AND WHAT IS NOT. The code on a sign is the one door
into this program that has no lock, so it is built narrow:
  * It opens ONE page, read only: the sign's own information, the room's
    finishes and notes, and the sheets the superintendent has ticked as
    shared. Nothing else in the program can be reached from it -- not the
    schedule, not money, not other rooms' questions, not the rest of the set.
  * The link is a long random code made for this job. It can be switched off,
    given an end date, or replaced; replacing it kills every sign already
    printed. Nothing about it can be guessed from the job's name.
  * One thing can be written through it: a question to the superintendent,
    short, with the sender's name, and only so many a day.
A photograph of a sign is as good as the sign. On an occupied house that is a
real thing to weigh, and the page for making signs says so.
"""
import hashlib
import io
import re
import secrets
import time
from datetime import date, datetime

import streamlit as st
from PIL import Image, ImageDraw, ImageFont

import sp_ai as ai
import sp_compat as compat
import sp_firebase as firebase
import sp_photowalk as photowalk
import sp_projects as projects
import sp_review as review
import sp_ui as ui
from sp_config import COL_PROJECTS, COL_SIGNLINKS

RULES = ["Hard hat, safety glasses and boots at all times",
         "No smoking or vaping anywhere on the property",
         "Work hours 7:00 am to 5:00 pm, Monday to Friday, unless agreed",
         "Clean up your work area before you leave, every day",
         "Do not enter the owners' part of the house",
         "Keep gates closed and latched",
         "Report every injury and every near miss to the superintendent"]
ASK_SESSION, ASK_DAY, ASK_LEN = 3, 40, 300
DONE = ("Selected", "Ordered", "On site")
_AREA_WORDS = {"Kitchen": ("kitchen", "pantry"), "Bath": ("bath", "powder", "shower", "toilet"),
               "Exterior": ("exterior", "porch", "deck", "garage")}


def _hash(token):
    return hashlib.sha256(str(token).encode()).hexdigest()[:48]


def settings(proj):
    s = dict(proj.get("signs") or {})
    s.setdefault("rules", list(RULES))
    s.setdefault("sheets", [])
    s.setdefault("rooms", [])
    return s


def _save(proj, s):
    s = {k: v for k, v in s.items() if not k.startswith("_")}
    proj["signs"] = s
    return projects.update_project(proj["id"], signs=s)


def room_records(proj, s):
    """One record a room, in the job's room order. A room keeps its number for
    life, so a sign already on the wall still opens the right room after the
    list is reordered or a room is renamed back."""
    have = {r["room"]: r for r in s.get("rooms") or []}
    nxt = max([int(r.get("id") or 0) for r in s.get("rooms") or []] + [0]) + 1
    out = []
    for name in photowalk.rooms(proj):
        r = have.get(name)
        if r is None:
            r = {"id": nxt, "room": name, "finishes": "", "notes": "", "sheets": []}
            nxt += 1
        out.append(r)
    return out


# ------------------------------------------------------------------- link

# THREE LINKS, BY WHO IS HOLDING THE PHONE. A code handed to a neighbor must
# never open a room's drawings, and a code inside the owners' panel door must
# outlive the crew's. So a job has up to three links, each good only for its
# own kinds of page:
SCOPES = {"crew": "the people building the job", "owner": "the owners", "neigh": "the neighbors"}
KIND_SCOPE = {"room": "crew", "gate": "crew", "deliver": "crew", "hold": "crew", "hazard": "crew", "shutoff": "crew",
              "punch": "owner", "house": "owner", "notice": "neigh"}


def lk(s, scope="crew"):
    """The record of one link: {"token", "on", "expires", "made"}. The crew's
    is kept at the top of the settings, where it has always been."""
    return s if scope == "crew" else s.setdefault("links", {}).setdefault(scope, {})


def make_link(proj, s, scope="crew"):
    """A new link for the job. Any earlier one of the same kind stops working at once."""
    L = lk(s, scope)
    if L.get("token"):
        firebase.doc_set(COL_SIGNLINKS, _hash(L["token"]), {"on": False, "ended": datetime.now().isoformat()})
    L["token"] = secrets.token_urlsafe(24)
    L["made"] = datetime.now().isoformat()
    L["on"] = True
    firebase.doc_set(COL_SIGNLINKS, _hash(L["token"]), {"project_id": proj["id"], "on": True, "scope": scope,
                                                        "expires": L.get("expires") or "", "made": L["made"], "opens": 0})
    return s


def sync_link(proj, s, scope="crew"):
    L = lk(s, scope)
    if L.get("token"):
        firebase.doc_set(COL_SIGNLINKS, _hash(L["token"]), {"project_id": proj["id"], "on": bool(L.get("on")),
                                                            "scope": scope, "expires": L.get("expires") or ""})


def base_url(s):
    url = str(s.get("url") or "").strip()
    if not url:
        try:
            url = str(st.context.url)
        except Exception:
            url = ""
    return url.split("?")[0].rstrip("/")


def room_url(s, rid):
    return f"{base_url(s)}/?sign={s.get('token', '')}&r={int(rid)}"


def code_url(s, kind, rid=None):
    """What a posted code of any kind points at, or '' when its link has not been made."""
    token = lk(s, KIND_SCOPE[kind]).get("token")
    if not token:
        return ""
    return f"{base_url(s)}/?sign={token}&k={kind}" + (f"&r={int(rid)}" if rid is not None else "")


def resolve(token, today=None):
    """(project, settings) for a scanned code, or (None, why). `why` is never shown to the person scanning."""
    token = str(token or "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{20,80}", token):
        return None, "shape"
    link = firebase.doc_get(COL_SIGNLINKS, _hash(token)) if firebase.is_live() else None
    if not link or not link.get("on"):
        return None, "off"
    today = today or datetime.now().date()
    try:
        if link.get("expires") and date.fromisoformat(str(link["expires"])[:10]) < today:
            return None, "ended"
    except ValueError:
        pass
    proj = firebase.doc_get(COL_PROJECTS, link.get("project_id") or "")
    s = settings(proj) if proj else {}
    scope = link.get("scope") if link.get("scope") in SCOPES else "crew"
    L = lk(s, scope) if proj else {}
    if not proj or not secrets.compare_digest(str(L.get("token") or ""), token) or not L.get("on"):
        return None, "stale"
    s["_scope"], s["_link"] = scope, _hash(token)        # which door was used; never saved
    return proj, s


# ------------------------------------------------------------------- sign

def _font(size):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _wrap(d, text, font, width):
    words, row, rows = str(text).split(), "", []
    for w in words:
        trial = (row + " " + w).strip()
        if d.textlength(trial, font=font) > width and row:
            rows.append(row)
            row = w
        else:
            row = trial
    return rows + ([row] if row else [])


def qr_image(url, px):
    import segno
    buf = io.BytesIO()
    segno.make(url, error="m").save(buf, kind="png", scale=10, border=2)
    return Image.open(io.BytesIO(buf.getvalue())).convert("RGB").resize((px, px), Image.NEAREST)


def poster(band, sub, kicker, head, fields, list_title, items, url, caption, foot, band_fill=(17, 17, 19),
           numbered=True, dpi=150):
    """One letter-size sheet as a picture, black on white, to print on anything.
    band: the words across the top; kicker and head: what this sheet is about;
    fields: [(label, value)] down the left; items: the list under them; url:
    what its code opens ('' leaves an empty box)."""
    W, H = round(8.5 * dpi), round(11 * dpi)
    u = dpi / 150.0
    img = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(img)
    m = round(60 * u)
    d.rectangle([0, 0, W, round(190 * u)], fill=band_fill)
    f = _font(round(64 * u))
    while d.textlength(band, font=f) > W - 2 * m and f.size > 28 * u:
        f = _font(f.size - 4)
    d.text((m, round(52 * u)), band, fill=(255, 255, 255), font=f, stroke_width=1, stroke_fill=(255, 255, 255))
    d.text((m, round(134 * u)), str(sub)[:70], fill=(225, 225, 228), font=_font(round(26 * u)))
    y = round(220 * u)
    d.text((m, y), str(kicker).upper(), fill=(110, 110, 115), font=_font(round(20 * u)))
    y += round(30 * u)
    f = _font(round(92 * u))
    head_rows = _wrap(d, head, f, W - 2 * m)
    while (len(head_rows) > 2 or any(d.textlength(r, font=f) > W - 2 * m for r in head_rows)) and f.size > 40 * u:
        f = _font(f.size - 6)
        head_rows = _wrap(d, head, f, W - 2 * m)
    for row in head_rows[:2]:
        d.text((m, y), row, fill=(17, 17, 19), font=f, stroke_width=1, stroke_fill=(17, 17, 19))
        y += round(f.size * 1.08)
    y += round(30 * u)
    d.line([(m, y), (W - m, y)], fill=(17, 17, 19), width=max(2, round(3 * u)))
    y += round(30 * u)
    qr = round(470 * u)
    left_w = W - 3 * m - qr
    lab, val, body = _font(round(19 * u)), _font(round(30 * u)), _font(round(24 * u))
    top = y
    for label, value in fields:
        if not str(value or "").strip():
            continue
        d.text((m, y), str(label).upper(), fill=(110, 110, 115), font=lab)
        y += round(25 * u)
        for row in _wrap(d, value, val, left_w)[:3]:
            d.text((m, y), row, fill=(17, 17, 19), font=val)
            y += round(38 * u)
        y += round(12 * u)
    x = W - m - qr
    if url:
        img.paste(qr_image(url, qr), (x, top))
    else:
        d.rectangle([x, top, x + qr, top + qr], outline=(17, 17, 19), width=3)
        d.text((x + round(40 * u), top + qr // 2), "The code goes here", fill=(110, 110, 115), font=body)
    cy = top + qr + round(14 * u)
    for row in _wrap(d, caption, body, qr):
        d.text((x, cy), row, fill=(17, 17, 19), font=body)
        cy += round(31 * u)
    d.text((x, cy + round(6 * u)), "No app, no sign-in.", fill=(110, 110, 115), font=_font(round(20 * u)))
    y = max(y, top) + round(14 * u)
    listed = [r for r in items or [] if str(r).strip()]
    if listed:
        d.text((m, y), str(list_title).upper(), fill=(110, 110, 115), font=lab)
        y += round(36 * u)
    limit = H - round(120 * u)
    body = _font(round((30 if len(listed) <= 9 else 24) * u))          # few lines: let them be read from the doorway
    step = round(body.size * 1.3)
    for k, rule in enumerate(listed, 1):
        width = left_w if y < cy + round(60 * u) else W - 2 * m
        rows = _wrap(d, rule, body, width - round(50 * u))
        if y + len(rows) * step > limit:
            break
        d.text((m, y), f"{k}." if numbered else "-", fill=(17, 17, 19), font=body)
        for row in rows:
            d.text((m + round(50 * u), y), row, fill=(17, 17, 19), font=body)
            y += step
        y += round(12 * u)
    d.line([(m, H - round(92 * u)), (W - m, H - round(92 * u))], fill=(190, 190, 194), width=max(1, round(2 * u)))
    d.text((m, H - round(76 * u)), str(foot)[:150], fill=(110, 110, 115), font=_font(round(17 * u)))
    d.text((m, H - round(50 * u)), "Site Pilot", fill=(110, 110, 115), font=_font(round(17 * u)))
    return img


def pdf_of(pages, dpi=150):
    buf = io.BytesIO()
    pages[0].save(buf, format="PDF", resolution=dpi, save_all=True, append_images=pages[1:])
    return buf.getvalue()


def sign_image(proj, s, room, url, dpi=150):
    """A room's sign."""
    return poster(str(s.get("company") or "").strip() or "Company name", proj.get("name", ""), "This room",
                  str(room or "Site entrance"),
                  [("Permit", s.get("permit")), ("Superintendent", s.get("super")), ("Call or text", s.get("phone")),
                   ("Address", s.get("address"))], "Site rules", s.get("rules"), url,
                  "Scan for this room's drawings, finishes and fixtures",
                  "Questions about this room go to the superintendent. This code is for people working on this job. "
                  "Do not post it or pass it on.", dpi=dpi)


def signs_pdf(proj, s, rooms, dpi=150):
    """Every room's sign, one to a page."""
    return pdf_of([sign_image(proj, s, r["room"], room_url(s, r["id"]) if s.get("token") else "", dpi) for r in rooms], dpi)


# --------------------------------------------------------- the room's page

def chosen(pid, room):
    """Selections already made that belong in this room: [(item, choice)]. Only what was chosen -- never a price."""
    try:
        import sp_selections as selections
        items = selections._items(pid)
    except Exception:
        items = []
    low = str(room).lower()
    areas = {a for a, words in _AREA_WORDS.items() if any(w in low for w in words)}
    try:                                                 # the finish schedule's own lines for this room come first
        import sp_finishes as finishes
        mine = finishes.for_room(pid, room)
    except Exception:
        mine = []
    said = {b.lower() for _, b in mine}
    return mine + [(i.get("item", ""), i.get("choice", "")) for i in items
                   if i.get("area") in areas and i.get("status") in DONE and str(i.get("choice") or "").strip()
                   and str(i.get("choice")).strip().lower() not in said]


def pairs(text):
    """'Floor: white oak, 5 in.' lines -> [(label, value)]; a line with no colon is a value on its own."""
    out = []
    for line in str(text or "").split("\n"):
        line = " ".join(line.split())
        if not line:
            continue
        a, sep, b = line.partition(":")
        out.append((a.strip(), b.strip()) if sep and b.strip() and len(a) <= 40 else ("", line))
    return out


def room_sheets(proj, s, rec):
    """[(page, label)] this room's page may show: the room's own choice, or every shared sheet, and never
    a sheet that is not on the shared list."""
    index = proj.get("drawing_index") or {}
    shared = set(s.get("sheets") or [])
    mine = [n for n in rec.get("sheets") or [] if n in shared] or sorted(shared)
    by = {review.short(v): (int(k), v) for k, v in index.items()}
    return sorted(by[n] for n in mine if n in by)


@st.cache_resource(show_spinner=False, max_entries=2)
def _pdf(path, sig):
    return firebase.download_bytes(path)


@st.cache_data(show_spinner=False, max_entries=48)
def _sheet_jpeg(path, sig, page, width):
    data = _pdf(path, sig)
    if not data:
        return None
    img = ai._raster(ai.doc_key(data), data, int(page), int(width)).convert("RGB")
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=78)
    img.close()
    return buf.getvalue()


def take_question(proj, link_id, room, who, text, today=None):
    """A question sent from a room's page. Returns (ok, what to tell them)."""
    who, text = " ".join(str(who or "").split())[:60], " ".join(str(text or "").split())[:ASK_LEN]
    if len(who) < 2 or len(text) < 8:
        return False, "Put your name and the question."
    if st.session_state.get("_sign_asked", 0) >= ASK_SESSION:
        return False, "That is the limit from one phone for now. Call or text the superintendent."
    today = (today or datetime.now().date()).isoformat()
    link = firebase.doc_get(COL_SIGNLINKS, link_id) or {}
    asked = link.get("asked") or {}
    if int(asked.get(today, 0)) >= ASK_DAY:
        return False, "Too many questions have come in today. Call or text the superintendent."
    q = review.add_question(proj["id"], f"{text} (from {who}, {room})", who="Myself (look it up)", source="room sign")
    if not q:
        return False, "That could not be sent. Call or text the superintendent."
    firebase.doc_set(COL_SIGNLINKS, link_id, {"asked": {today: int(asked.get(today, 0)) + 1}})
    st.session_state["_sign_asked"] = st.session_state.get("_sign_asked", 0) + 1
    return True, "Sent to the superintendent."


def go(label, href):
    """A link from one page behind a code to another, opened in the SAME tab (a
    phone that scans a sign should not end up with six tabs)."""
    safe = str(label).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    st.markdown(f'<a href="{href}" target="_self" style="display:block;text-align:center;padding:11px 14px;margin:0 0 8px;'
                f'border:1px solid var(--sp-line-2);border-radius:8px;color:var(--text-color);text-decoration:none;'
                f'font-weight:500">{safe}</a>', unsafe_allow_html=True)


def arriving():
    try:
        return bool(st.query_params.get("sign"))
    except Exception:
        return False


def public_page():
    """The page a scanned sign opens. The caller stops the script after this: nothing else in the program runs."""
    token, rid = st.query_params.get("sign"), st.query_params.get("r")
    proj, s = resolve(token)
    if not proj:
        time.sleep(0.8)                                  # the same slow answer for every wrong code
        st.markdown('<div class="hero-title" style="font-size:1.6em;margin-top:18vh;text-align:center">This code is not active</div>'
                    '<div class="hero-sub">Ask the superintendent for a current sign.</div>', unsafe_allow_html=True)
        return
    kind = st.query_params.get("k") or "room"
    if KIND_SCOPE.get(kind) != s["_scope"]:               # a neighbor's code asking for a room, say: the same answer as no code
        time.sleep(0.8)
        st.markdown('<div class="hero-title" style="font-size:1.6em;margin-top:18vh;text-align:center">This code is not active</div>'
                    '<div class="hero-sub">Ask the superintendent for a current sign.</div>', unsafe_allow_html=True)
        return
    link_id = _hash(token)
    if not st.session_state.get("_sign_seen"):           # counted once a visit, so he can see the signs are used
        st.session_state["_sign_seen"] = True
        try:
            link = firebase.doc_get(COL_SIGNLINKS, link_id) or {}
            firebase.doc_set(COL_SIGNLINKS, link_id, {"opens": int(link.get("opens") or 0) + 1,
                                                      "last": datetime.now().isoformat()})
        except Exception:
            pass
    if kind != "room":
        import sp_posts as posts
        posts.PAGES[kind](proj, s, rid)
        return
    rooms = room_records(proj, s)
    rec = next((r for r in rooms if str(r["id"]) == str(rid)), None)
    esc = lambda v: str(v).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    st.markdown(f'<div class="title-line"><span class="tl-name">{esc(s.get("company") or "")}</span>'
                f'<span class="tl-meta">{esc(proj.get("name", ""))}</span></div>', unsafe_allow_html=True)
    if rec is None:
        st.markdown('<div class="section-title">Which room?</div>', unsafe_allow_html=True)
        for r in rooms:
            go(r["room"], f"?sign={token}&r={r['id']}")
        return
    st.markdown(f'<div class="section-title" style="font-size:2em">{esc(rec["room"])}</div>', unsafe_allow_html=True)
    phone = re.sub(r"[^\d+]", "", str(s.get("phone") or ""))
    who = " · ".join(x for x in (f"Superintendent: {esc(s.get('super'))}" if s.get("super") else "",
                                 f'<a href="tel:{phone}">{esc(s.get("phone"))}</a>' if phone else "",
                                 f"Permit {esc(s.get('permit'))}" if s.get("permit") else "") if x)
    if who:
        st.markdown(f'<div class="kv">{who}</div>', unsafe_allow_html=True)

    rows = pairs(rec.get("finishes")) + [(a, b) for a, b in chosen(proj["id"], rec["room"])]
    if rows:
        st.markdown('<div class="module-tag" style="margin-top:18px">Finishes and fixtures</div>', unsafe_allow_html=True)
        st.markdown('<div class="sp-week">' + "".join(
            f'<div class="w-row" style="grid-template-columns:minmax(0,1fr) minmax(0,1.6fr)">'
            f'<div style="color:var(--sp-dim)">{esc(a) or "&nbsp;"}</div><div>{esc(b)}</div></div>' for a, b in rows)
            + "</div>", unsafe_allow_html=True)
    if str(rec.get("notes") or "").strip():
        st.markdown('<div class="module-tag" style="margin-top:18px">Notes for this room</div>', unsafe_allow_html=True)
        for line in str(rec["notes"]).split("\n"):
            if line.strip():
                st.markdown(f"- {esc(line.strip())}")

    sheets = room_sheets(proj, s, rec)
    st.markdown('<div class="module-tag" style="margin-top:18px">Drawings</div>', unsafe_allow_html=True)
    if not sheets or not proj.get("pdf_path"):
        st.caption("No drawings are shared for this room yet.")
    else:
        pick = st.selectbox("Sheet", sheets, format_func=lambda t: t[1], key="sign_sheet", label_visibility="collapsed")
        big = st.toggle("Larger (scroll sideways)", key="sign_big")
        with st.spinner("Opening the sheet..."):
            jpg = _sheet_jpeg(proj["pdf_path"], proj.get("pdf_sig", ""), pick[0], 3400 if big else 1700)
        if not jpg:
            st.caption("That sheet could not be opened. Ask the superintendent.")
        elif big:
            import base64
            st.markdown(f'<div style="overflow:auto;border:1px solid var(--sp-line);border-radius:10px;max-height:80vh">'
                        f'<img style="width:300%;max-width:none;display:block" src="data:image/jpeg;base64,'
                        f'{base64.b64encode(jpg).decode()}"/></div>', unsafe_allow_html=True)
        else:
            st.image(jpg)
        st.caption("Shared for building this job. If a sheet here differs from the stamped set on site, the stamped set governs.")

    rules = [r for r in s.get("rules") or [] if str(r).strip()]
    if rules:
        with st.expander("Site rules"):
            for k, r in enumerate(rules, 1):
                st.markdown(f"{k}. {esc(r)}")
    st.markdown('<div class="module-tag" style="margin-top:18px">Ask the superintendent</div>', unsafe_allow_html=True)
    for level, text in st.session_state.pop("_sign_msg", []):
        getattr(st, level)(text)
    with st.form("sign_ask", clear_on_submit=True, border=False):
        name = st.text_input("Your name and company", max_chars=60)
        text = st.text_area("Your question about this room", max_chars=ASK_LEN, height=90)
        if st.form_submit_button("Send", type="primary"):
            ok, said = take_question(proj, link_id, rec["room"], name, text)
            st.session_state["_sign_msg"] = [("success" if ok else "warning", said)]
            st.rerun()
    import sp_posts as posts
    posts.checkout_form(proj, s, rec["room"])
    others = [r for r in rooms if r["id"] != rec["id"]]
    if others:
        with st.expander("Another room"):
            for r in others:
                go(r["room"], f"?sign={token}&r={r['id']}")
    go("Report a hazard or a near miss", f"?sign={token}&k=hazard")


# ------------------------------------------------------------ making signs

def _say(level, text):
    st.session_state.setdefault("_sign_msgs", []).append((level, text))


def render(proj, drawing_index):
    pid = proj["id"]
    ui.title("Signs", "Codes posted where the question gets asked: a sign in every room, one at the gate, tags on work "
                      "that must not be covered, a manual for the owners, a notice for the neighbors. No app and no "
                      "sign-in for the person scanning.", modern="Signs and codes")
    for level, text in st.session_state.pop("_sign_msgs", []):
        getattr(st, level, st.info)(text)
    s = settings(proj)
    import sp_posts as posts
    view = st.radio("View", posts.VIEWS, horizontal=True, key="sign_view", label_visibility="collapsed")
    if view != "Room signs":
        posts.VIEW_FN[view](proj, s, drawing_index)
        return
    rooms = room_records(proj, s)
    if s.get("token") and s.get("rooms") != rooms:        # a room added since: give it its number now, for good
        s["rooms"] = rooms
        _save(proj, s)
    if not firebase.is_live():
        st.warning("Signs need the cloud database: the code on a sign has to find this job from someone else's phone.")

    # ---- 1. every sign
    st.markdown('<div class="module-tag">On every sign</div>', unsafe_allow_html=True)
    with st.form("sign_head", border=False):
        c1, c2 = st.columns(2)
        company = c1.text_input("Company name", value=s.get("company", ""), max_chars=60)
        permit = c2.text_input("Permit number", value=s.get("permit", ""), max_chars=40)
        sup = c1.text_input("Superintendent", value=s.get("super", ""), max_chars=50)
        phone = c2.text_input("Phone to call or text", value=s.get("phone", ""), max_chars=24)
        address = st.text_input("Job address (optional)", value=s.get("address", ""), max_chars=90)
        rules = st.text_area("Site rules, one to a line", value="\n".join(s.get("rules") or []), height=190,
                             help="These are a starting list. Use your company's own.")
        if st.form_submit_button("Save", type="primary"):
            s.update(company=" ".join(company.split()), permit=" ".join(permit.split()), super=" ".join(sup.split()),
                     phone=" ".join(phone.split()), address=" ".join(address.split()),
                     rules=[" ".join(r.split())[:140] for r in rules.split("\n") if r.strip()][:12])
            _save(proj, s)
            _say("success", "Saved.")
            st.rerun()

    # ---- 2. what a scan can open
    st.markdown('<div class="module-tag" style="margin-top:22px">What a scan can open</div>', unsafe_allow_html=True)
    st.warning("**Anyone who scans a sign, or a photograph of one, sees what is shared here without signing in.** "
               "Share the sheets people build from, not the survey or anything with the owners' details. On a house "
               "that is lived in, tell the owners the signs are up, give the link an end date, and replace it if a "
               "sub leaves on bad terms.")
    names = [review.short(v) for _, v in sorted(drawing_index.items(), key=lambda kv: int(kv[0]))] if drawing_index else []
    labels = {review.short(v): v for v in (drawing_index or {}).values()}
    picked = st.multiselect("Sheets shared through the signs", names, default=[n for n in s.get("sheets") or [] if n in names],
                            format_func=lambda n: labels.get(n, n), key="sign_sheets",
                            placeholder="None shared yet" if names else "Load a drawing set first")
    if sorted(picked) != sorted(n for n in s.get("sheets") or [] if n in names):
        if st.button(f"Share these {len(picked)} sheets", key="sign_sheets_save", type="primary"):
            s["sheets"] = picked
            _save(proj, s)
            _say("success", f"{len(picked)} sheet{'s' if len(picked) != 1 else ''} shared through the signs.")
            st.rerun()
    if names and not proj.get("pdf_path"):
        st.caption("The drawing set is not stored in the cloud, so a phone cannot open it. Store the set (Settings, "
                   "Drawings) for the sheets to show.")

    # ---- 3. the link
    st.markdown('<div class="module-tag" style="margin-top:22px">The link behind the code</div>', unsafe_allow_html=True)
    if not s.get("token"):
        st.caption("No link yet. Making one is what lets a sign be scanned.")
        if st.button("Make the link", key="sign_make", type="primary", disabled=not firebase.is_live()):
            s.setdefault("url", base_url(s))
            _save(proj, make_link(proj, s))
            _say("success", "The link is made. Print the signs below.")
            st.rerun()
    else:
        link = (firebase.doc_get(COL_SIGNLINKS, _hash(s["token"])) if firebase.is_live() else None) or {}
        state = "on" if s.get("on") else "switched off"
        st.caption(f"The link is **{state}**, made {str(s.get('made', ''))[:10]}"
                   + (f", ends {s['expires']}" if s.get("expires") else ", with no end date")
                   + f". Opened {int(link.get('opens') or 0)} time{'s' if int(link.get('opens') or 0) != 1 else ''}"
                   + (f", last on {str(link.get('last'))[:10]}." if link.get("last") else "."))
        c1, c2, c3 = st.columns(3, vertical_alignment="bottom")
        on = c1.toggle("Signs work", value=bool(s.get("on")), key="sign_on")
        try:
            was = date.fromisoformat(str(s.get("expires"))[:10]) if s.get("expires") else None
        except ValueError:
            was = None
        ends = c2.date_input("Stops working after", value=was, key="sign_ends", format="MM/DD/YYYY")
        if (on != bool(s.get("on")) or (ends.isoformat() if ends else "") != (s.get("expires") or "")) and \
                c3.button("Save the link's settings", key="sign_link_save", type="primary", **compat.stretch()):
            s.update(on=on, expires=ends.isoformat() if ends else "")
            _save(proj, s)
            sync_link(proj, s)
            _say("success", "Saved. " + ("Signs work." if on else "Every sign is switched off until you turn it back on."))
            st.rerun()
        url = st.text_input("This program's address (what the code points at)", value=base_url(s), key="sign_url",
                            help="Filled in from the address you are using now. Change it only if the program moves.")
        if url.strip().rstrip("/") != base_url(s) and st.button("Save the address", key="sign_url_save"):
            s["url"] = url.strip().rstrip("/")
            _save(proj, s)
            _say("warning", "Saved. Signs printed with the old address need printing again.")
            st.rerun()
        with st.popover("Replace the link"):
            st.write("Every sign already printed stops working at once and has to be printed again. Use it when a "
                     "sign has been photographed and passed on, or a sub has left the job.")
            if st.button("Replace it and kill the old signs", key="sign_replace"):
                _save(proj, make_link(proj, s))
                _say("warning", "The link is replaced. Old signs no longer open anything; print new ones.")
                st.rerun()

    # ---- 4. rooms
    st.markdown('<div class="module-tag" style="margin-top:22px">Each room</div>', unsafe_allow_html=True)
    if not rooms:
        st.info("There are no rooms on this job yet. Add them on the Photo Walk page (Field); the signs use the same list.")
        return
    st.caption("What someone standing in the room would otherwise come and ask you. Selections already made for "
               "kitchens, baths and the exterior are added by themselves; prices never are.")
    for r in rooms:
        auto = chosen(pid, r["room"])
        filled = bool(str(r.get("finishes") or "").strip() or str(r.get("notes") or "").strip() or auto)
        with st.expander(("" if filled else "○ ") + r["room"]):
            with st.form(f"sign_room_{r['id']}", border=False):
                fin = st.text_area("Finishes and fixtures, one to a line", value=r.get("finishes", ""), height=140,
                                   placeholder="Floor: 5 in. white oak, natural\nWalls: SW 7008 Alabaster, eggshell\n"
                                               "Ceiling fan: by owner, blocking at center of room")
                notes = st.text_area("Notes for this room, one to a line", value=r.get("notes", ""), height=100,
                                     placeholder="Ceiling 9 ft 1 in.\nExisting oak floor stays: keep it covered")
                own = st.multiselect("Sheets for this room (leave empty for every shared sheet)", s.get("sheets") or [],
                                     default=[n for n in r.get("sheets") or [] if n in (s.get("sheets") or [])],
                                     format_func=lambda n: labels.get(n, n))
                if st.form_submit_button("Save this room"):
                    r.update(finishes="\n".join(x.rstrip()[:160] for x in fin.split("\n") if x.strip())[:2400],
                             notes="\n".join(x.rstrip()[:200] for x in notes.split("\n") if x.strip())[:2000], sheets=own)
                    s["rooms"] = rooms
                    _save(proj, s)
                    _say("success", f"{r['room']} saved.")
                    st.rerun()
            if auto:
                st.caption("From Selections: " + "; ".join(f"{a}: {b}" for a, b in auto[:8]))
            if s.get("token"):
                st.caption(f"What a scan opens: {room_url(s, r['id'])}")

    # ---- 5. print
    st.markdown('<div class="module-tag" style="margin-top:22px">Print</div>', unsafe_allow_html=True)
    which = st.multiselect("Rooms to print", [r["room"] for r in rooms], default=[r["room"] for r in rooms], key="sign_which")
    c1, c2 = st.columns([1, 3])
    if c1.button(f"Make {len(which)} sign{'s' if len(which) != 1 else ''}", key="sign_pdf_go", disabled=not which,
                 type="primary", **compat.stretch()):
        if s.get("rooms") != rooms:                       # rooms get their numbers the first time signs are made
            s["rooms"] = rooms
            _save(proj, s)
        with st.spinner("Making the signs..."):
            st.session_state["_sign_pdf"] = (repr((s, which)), signs_pdf(proj, s, [r for r in rooms if r["room"] in which]))
    got = st.session_state.get("_sign_pdf")
    if got and got[0] == repr((s, which)):
        c2.download_button("Download the signs (PDF)", got[1], file_name="room-signs.pdf", mime="application/pdf", key="sign_pdf")
    if not s.get("token"):
        st.caption("With no link made, the signs print with an empty box where the code goes.")
    else:
        st.caption("Letter size, one room to a page. Laminate them or use sheet protectors, and post them at eye "
                   "level by the door.")
