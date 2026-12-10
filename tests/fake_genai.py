"""Fake Gemini for the local harness. Routes on prompt text; logs every call."""
import json, os, io, time
LOG = os.environ.get("SP_FAKE_LOG", "/tmp/sp_fake_calls.jsonl")
MODE = lambda: (open(os.environ.get("SP_FAKE_MODE_FILE", "/tmp/sp_fake_mode")).read().strip()
                if os.path.exists(os.environ.get("SP_FAKE_MODE_FILE", "/tmp/sp_fake_mode")) else "ok")

class _Res:
    def __init__(self, text): self.text = text; self.candidates = []

class FakeErr(Exception):
    def __init__(self, code, msg): super().__init__(f"{code} {msg}"); self.code = code

def _describe(contents):
    imgs = []
    text = ""
    for c in contents:
        if isinstance(c, str): text += c
        elif hasattr(c, "size") and hasattr(c, "mode"): imgs.append(list(c.size))
        else:
            ib = getattr(c, "inline_data", None)
            if ib is not None and str(getattr(ib, "mime_type", "")).startswith("audio"):
                imgs.append(["audio", len(ib.data)])
            elif ib is not None:
                from PIL import Image
                im = Image.open(io.BytesIO(ib.data)); imgs.append(list(im.size))
            elif getattr(c, "text", None): text += c.text
    return text, imgs

class _Models:
    def generate_content(self, model, contents, config=None):
        text, imgs = _describe(contents)
        sysi = str(getattr(config, "system_instruction", "") or "")
        with open(LOG, "a") as f:
            k = text.find("FIELD KNOWLEDGE")
            f.write(json.dumps({"t": time.time(), "prompt": text[:300], "sys": sysi[:60], "res": "ABOUT THIS JOB: it is RESIDENTIAL" in sysi, "job": ("OFFICE" if "it is an OFFICE" in sysi else "GROUND-UP" if "it is GROUND-UP" in sysi else "RESIDENTIAL" if "it is RESIDENTIAL" in sysi else ""), "imgs": imgs,
                                "known": text[k:][:900] if k >= 0 else ""}) + "\n")
        mode = MODE()
        if mode == "quota": raise FakeErr(429, "RESOURCE_EXHAUSTED: Quota exceeded for metric generate_content_free_tier_requests per day")
        if mode == "none": return _Res(None)
        if mode == "garbage": return _Res("I could not do that.")
        low = text.lower()
        if "title block crops" in low:
            n = len(imgs)
            names = ["A-101 - FLOOR PLAN", "A-201 - REFLECTED CEILING PLAN", "A-501 - DETAILS",
                     "K-101 - KITCHEN EQUIPMENT PLAN", "S-201 - FRAMING PLAN", "M-101 - MECHANICAL PLAN",
                     "E-101 - POWER PLAN", "P-101 - PLUMBING PLAN"]
            if os.path.exists("/tmp/sp_fake_names"): names = open("/tmp/sp_fake_names").read().strip().split("|")
            return _Res(json.dumps([{"n": i + 1, "sheet": names[i % len(names)]} for i in range(n)]))
        if "pick the sheets most likely" in low:
            return _Res("[1, 3]")
        if "end-of-day recording" in low:
            return _Res(json.dumps({"transcript": "four framers from ABC all day, finished the kitchen walls. hood showed up. waiting on [unclear] for the hood height.",
                "work": "Framers finished the kitchen walls.", "deliveries": "Hood arrived.", "equipment": "", "visitors": "",
                "delays": "Waiting on [unclear] for the hood height.", "safety": "", "notes": "",
                "manpower": [{"company": "ABC", "trade": "Framing", "workers": 4, "hours": 8}]}))
        if "question from the field" in low:
            if os.path.exists("/tmp/sp_fake_qa"): return _Res(open("/tmp/sp_fake_qa").read())
            return _Res(json.dumps({"found": True, "answer": "**40'-0\"** wide (LABELED), per A-101.",
                                    "evidence": [{"sheet": "A-101 - FLOOR PLAN", "quote": "40'-0\""}, {"sheet": "A-101 - FLOOR PLAN", "quote": "WIC-99 COOLER"}]}))
        if "numbered changes between two" in low:
            import re as _re
            ns = [int(x) for x in _re.findall(r"CHANGE (\d+)\.", text)]
            return _Res(json.dumps([{"n": n, "summary": f"Described change {n} from its crops.", "impact": "Rework if already built" if n == 1 else "Cost", "trade": "Framing" if n == 1 else ""} for n in ns]))
        if "in-wall blocking or overhead backing" in low:
            return _Res(json.dumps([
                {"item": "Grab bar GB-1, 36 in.", "kind": "grab_bar", "room": "WOMEN 104", "sheet": "A-101 - FLOOR PLAN", "tag": "GB-1", "called_out": False, "height": "", "note": "Two bars at the accessible stall, no backing noted."},
                {"item": "Floating shelves MW-4, 3 high", "kind": "shelf", "room": "BAR 105", "sheet": "A-401 - INTERIOR ELEVATIONS", "tag": "MW-4", "called_out": True, "height": "48\" AFF TO BOTTOM", "note": "Elevation calls for blocking."},
                {"item": "Television behind the bar", "kind": "tv_thing", "room": "BAR 105", "sheet": "A-101 - FLOOR PLAN", "tag": "TV-9", "called_out": False, "height": "", "note": "Shown on plan only."},
                {"item": "Base cabinets at back bar", "kind": "base_cabinet", "room": "BAR 105", "sheet": "A-401 - INTERIOR ELEVATIONS", "tag": "FLOATING SHELVES", "called_out": False, "height": "", "note": "Untagged run."},
                {"item": "Paper towel dispenser TA-3", "kind": "toilet_accessory", "room": "WOMEN 104", "sheet": "A-101 - FLOOR PLAN", "tag": "TA-3", "called_out": False, "height": "", "note": "Surface mounted."}]))
        if "likely to be overlooked" in low:
            return _Res(json.dumps([
                {"item": "Confirm the panel schedule on E-101 before releasing the gear order", "category": "Order early", "priority": "High",
                 "sheet": "A-101 - FLOOR PLAN", "quote": "PANEL SCHEDULE ON E-101", "why": "Wrong gear is a 14-week reorder.", "by_when": "before switchgear is released"},
                {"item": "Owner furnishes the POS conduit stub-ups", "category": "By owner / by others", "priority": "Medium",
                 "sheet": "A-101 - FLOOR PLAN", "quote": "POS BY OWNER STUB-UPS", "why": "Slab gets cut later.", "by_when": "before the slab pour"}]))
        if "audit the attached" in low:
            out = [{"issue": "Hood EH-1 conflicts with W12 beam", "category": "Spatial Clash",
                    "severity": "Critical", "sheets": "K-101, S-201", "impact": "Hood cannot hang as drawn"}]
            # A model that listens: told the heater is in the basement, it stops raising it.
            if not ("FIELD KNOWLEDGE" in text and "basement" in text[text.find("FIELD KNOWLEDGE"):].lower()):
                out.append({"issue": "1,000 lb water heater WH-1 shown on top of walk-in cooler", "category": "Equipment-MEP",
                            "severity": "High", "sheets": "P-101, K-101", "impact": "Cooler roof cannot carry the load"})
            return _Res(json.dumps(out))
        if "material takeoff" in low:
            return _Res(json.dumps([{"item": "Floor drain", "quantity": 4, "unit": "EA", "material": "Cast iron",
                                     "division": "22 - Plumbing", "sheet": "P-101", "basis": "LABELED"},
                                    {"item": "Quarry tile", "quantity": 850.5, "unit": "SF", "material": "6x6 quarry",
                                     "division": "09 - Finishes", "sheet": "A-101", "basis": "DERIVED"}]))
        if "rom estimate basis" in low:
            return _Res(json.dumps({"items": [{"division": "09 - Finishes", "item": "Quarry tile floor", "quantity": 850,
                                     "unit": "SF", "unit_cost": 18.456, "confidence": "Medium", "basis": "Area from plan", "sheet": "A-101"},
                                    {"division": "22 - Plumbing", "item": "Floor drains", "quantity": 4, "unit": "EA",
                                     "unit_cost": 950, "confidence": "High", "basis": "Counted", "sheet": "P-101"}]}))
        if "extract every task" in low:
            return _Res(json.dumps({"tasks": [
                {"wbs": "1", "task": "Mobilize & demo", "work_days": "5", "predecessors": []},
                {"wbs": 2, "task": "Underground plumbing", "work_days": 6.0, "predecessors": "1"},
                {"wbs": 3, "task": "Slab patch", "work_days": 3, "predecessors": ["2"]},
                {"wbs": 4, "task": "Framing", "work_days": 8, "predecessors": [3, 6]},
                {"wbs": 5, "task": "MEP rough-in", "work_days": 10, "predecessors": [4]},
                {"wbs": 6, "task": "Layout", "work_days": 1, "predecessors": [1]},
                {"wbs": 7, "task": "Finishes", "work_days": 15, "predecessors": [5]}]}))
        if "chronological construction timeline" in low:
            return _Res("## Phase 1 — Mobilization\n1. Mobilize & demo — 5 days\n2. Underground plumbing — 6 days (after 1)\n"
                        "## Phase 2 — Build\n3. Slab patch — 3 days\n4. Framing — 8 days\n5. MEP rough-in — 10 days\n6. Layout — 1 day\n7. Finishes — 15 days\n")
        if "daily-report fields" in low:
            import re as _re
            body = json.loads(text[text.index("{"):])
            return _Res(json.dumps({k: "Tidied: " + v for k, v in body.items()}))
        if "draft a formal rfi" in low:
            return _Res(json.dumps({"subject": "Kitchen Hood / Structural Beam Conflict", "background": "Hood EH-1 on K-101.",
                                    "question": "Please confirm whether hood EH-1 may be lowered 6 inches.", "impact": "Holds hood rough-in.",
                                    "suggested_resolution": "Lower hood 6 inches."}))
        if "scale" in low and "drawing title" in low:
            return _Res(json.dumps([{"title": "FLOOR PLAN", "scale": "1/4\" = 1'-0\""}, {"title": "DETAIL 3", "scale": "1 1/2\" = 1'-0\""}]))
        if "look-ahead" in low:
            return _Res("### Week 1\n- Framing\n### Week 2\n- MEP rough-in")
        if "jobsite photos" in low:
            return _Res("WORK OBSERVED: framing in progress.")
        return _Res("OK")

class Client:
    def __init__(self, *a, **k): self.models = _Models()
