"""The hard-read retry: another go at hard reads (etched/cast metal, faded labels) and guard weak matches.

Triggered only when no directly-read number has a strong eBay presence (>= STRONG listings).
1. Confusable-character variants of each directly-read possible (<= 2 swaps), e.g.
   0165-18 -> D165-1B (Bosch vacuum pump, IMG_3931), 9643895780 -> 9643695780 (IMG_3935).
2. Revision-suffix drop for suffixed formats (Ford 3M51-6030-BA -> 3M51-6030 family).
Every reading must pass a component gate before it can be used (owner, 28 Nov 2026; it used
to be only rescued or weak ones): a better vision model looks at the photo and decides whether
the reading's listings sell that same kind of component. A number that merely exists on eBay is not enough (a misread 0165-18
matched a gold watch before the category filter).
"""
import base64, io, itertools, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import ebay_and_ai as c
import check_on_ebay as s2
import jev_client as j

STRONG = 3
MAX_VARIANTS = 60
CONF = {"0": "OD8", "O": "0D", "D": "0O", "Q": "0O", "8": "B36", "B": "8", "3": "8",
        "6": "85G", "5": "6S", "S": "5", "G": "6C", "C": "G", "1": "I7L", "I": "1", "7": "1",
        "L": "1", "2": "Z", "Z": "2", "U": "V0", "V": "U"}
DESC_MODEL = "google/gemini-3.5-flash"


def variants(text):
    chars = list(text)
    pos = [i for i, ch in enumerate(chars) if ch.upper() in CONF]
    out = []
    for k in (1, 2):
        for combo in itertools.combinations(pos, k):
            for subs in itertools.product(*[CONF[chars[i].upper()] for i in combo]):
                v = chars[:]
                for i, ch in zip(combo, subs):
                    v[i] = ch
                out.append("".join(v))
    return list(dict.fromkeys(out))


def suffix_base(text):
    m = re.fullmatch(r"([A-Z0-9]{3,5}[- ][A-Z0-9]{3,6})[- ]([A-Z]{1,2})", text.strip().upper())
    return m.group(1) if m else None


def rescue_candidates(s1):
    cands = [x for x in (s1.get("candidates") or []) if x.get("role") in ("primary", "unclear")
             and len(c.norm(x.get("text") or "")) >= 6 and not s2.is_brand(x.get("text"))]
    out = []
    for x in cands:
        for t in [x["text"]] + list(x.get("alt_readings") or []):
            if s2.is_brand(t):
                continue
            base = suffix_base(t)
            if base:
                out.append((base, {**x, "rescue": "suffix-family", "read_as": t}))
            for v in variants(t)[:MAX_VARIANTS]:
                out.append((v, {**x, "rescue": "confusable", "read_as": t}))
    seen, res = set(), []
    for t, cand in out:
        if c.norm(t) not in seen:
            seen.add(c.norm(t))
            res.append((t, cand))
    return res[:120]   # hard cap on eBay calls per photo (free tier 5,000/day)


def rescue(s1, make, errors=None):
    """Rescued readings that eBay lists. An eBay search that failed (after its retries) is added
    to `errors` instead of being taken as "no listing", so the row can say eBay was unavailable."""
    found = []
    for t, cand in rescue_candidates(s1):
        items, err = s2.ebay_for(t, quick=True)
        if err and errors is not None:
            errors.append(f"{t}: {err}")
        if items:
            found.append({"text": t, "cand": cand, "listings": items,
                          "make_hits": sum(1 for it in items if make.upper() in (it.get("title") or "").upper())})
    return found


GATE_MODEL = "google/gemini-3.5-flash"       # final photo check when the two fast checks disagree or aren't sure
GATE_FAST_MODEL = "google/gemini-3.1-flash-lite"  # fast vision check paired with Jev before calling GATE_MODEL
GATE_JEV_YES = 0.60                          # Jev yes-probability needed before Flash Lite confirms YES
GATE_JEV_NO = 0.20                           # Jev yes-probability at or below which Flash Lite confirms NO


def _stops_run(err):
    """Errors that apply to the whole run (spend cap, out of credit, bad key): never swallow on fallback."""
    return any(t in str(err) for t in ("spend cap reached", "OpenRouter HTTP 402", "OpenRouter HTTP 401"))


def _photo_b64(photo_path):
    from PIL import Image, ImageOps
    im = ImageOps.exif_transpose(Image.open(photo_path)).convert("RGB")
    im.thumbnail((1024, 1024))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode()


def _yes_or_no(out):
    """True for YES, False for NO, None if the answer isn't clearly either."""
    words = (out or "").strip().upper().split()
    if not words:
        return None
    token = words[0].strip(".,:;!?*")
    if token == "YES":
        return True
    if token == "NO":
        return False
    return None


def gate_titles(reading):
    return [(it.get("title") or "")[:100] for it in reading["listings"][:10]]


def gate_question(reading):
    titles = gate_titles(reading)
    return ("A vision model read a part number off this photo and eBay listings with that number are below. "
            "Look at the PHOTO. Is the part in the photo the same kind of component these listings sell? "
            "Judge by the physical part (shape, connector, ports, mounting), not by the number.",
            "\n".join(titles))


def visual_gate_jev(photo_path, reading, *, photo_b64=None):
    """First fast photo check: Jev (with the photo) gives a yes-probability."""
    instructions, _ = gate_question(reading)
    b64 = photo_b64 if photo_b64 is not None else _photo_b64(photo_path)
    state = {"photo_of_the_part": "@part", "listings_with_this_number": gate_titles(reading)}
    assets = {"@part": {"type": "image", "format": "jpeg", "data_base64": b64}}
    q = {"same_component": {"type": "noul", "instructions": instructions}}
    r = c.jev(state, q, tag="visual_gate_jev", assets=assets)
    return float(j.get_value(r, "same_component"))


def visual_gate_fast(photo_path, reading, *, photo_b64=None):
    """Second fast photo check: Flash Lite (low reasoning, 1024px) confirms Jev's answer.
    Returns True, False, or None if the reply isn't clearly YES or NO."""
    instructions, titles = gate_question(reading)
    uri = ("data:image/jpeg;base64," + photo_b64) if photo_b64 is not None else c.img_data_uri(photo_path, 1024)
    out, _ = c.chat(GATE_FAST_MODEL, [{"role": "user", "content": [
        {"type": "text", "text": instructions + " Reply with exactly one word: YES or NO.\nListings:\n" + titles},
        {"type": "image_url", "image_url": {"url": uri}}]}],
        max_tokens=1500, extra={"reasoning": {"effort": "low", "exclude": True}}, tag="visual_gate_lite")
    return _yes_or_no(out)


def visual_gate(photo_path, reading):
    """Photo + the reading's eBay titles -> does the photo show that kind of component?
    Runs on every number before it is used. Jev checks the photo first; when Jev is clear
    (>= GATE_JEV_YES or <= GATE_JEV_NO), Flash Lite checks independently and their agreed
    answer is used. Whenever Jev is unsure, the two disagree, either reply is unclear, or
    either fast check hits a transient error, Gemini 3.5 Flash decides."""
    try:
        b64 = _photo_b64(photo_path)
        prob = visual_gate_jev(photo_path, reading, photo_b64=b64)
    except Exception as e:
        if _stops_run(e):
            raise
        return visual_gate_chat(photo_path, reading)
    if not (0.0 <= prob <= 1.0) or GATE_JEV_NO < prob < GATE_JEV_YES:
        return visual_gate_chat(photo_path, reading)
    want = prob >= GATE_JEV_YES
    try:
        fast = visual_gate_fast(photo_path, reading, photo_b64=b64)
    except Exception as e:
        if _stops_run(e):
            raise
        return visual_gate_chat(photo_path, reading)
    if fast is want:
        return want
    return visual_gate_chat(photo_path, reading)


def visual_gate_chat(photo_path, reading):
    """The fallback photo check: gemini-3.5-flash answers YES/NO after seeing the photo and the listings."""
    instructions, titles = gate_question(reading)
    out, _ = c.chat(GATE_MODEL, [{"role": "user", "content": [
        {"type": "text", "text": instructions + " Reply with exactly one word: YES or NO.\nListings:\n" + titles},
        {"type": "image_url", "image_url": {"url": c.img_data_uri(photo_path, 1600)}}]}],
        max_tokens=1500, extra={"reasoning": {"effort": "low", "exclude": True}}, tag="visual_gate")
    return out.strip().upper().startswith("YES")
