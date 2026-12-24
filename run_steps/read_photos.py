"""The photo read: one AI call per photo. Generous extraction: every plausible
reading of every possible number (incl. rotated/upside-down text and confusable
characters), plus a plain description of the physical part so later steps can
match listings against what is actually in the photo.

Output per photo (JSON): {has_any_text, part_description, item_count, candidates:[
  {text, role, legibility, alt_readings:[...], note}]}
"""
import hashlib, json, os, re, sys, threading
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import ebay_and_ai as c, model_setup

CONFIG = model_setup.active()
MODEL = CONFIG["read"]   # default setup: google/gemini-3.1-flash-lite (model_setup.py)

PROMPT = """You are reading a photo of ONE used car part taken at a breaker's yard. Car: {vehicle}.

Your job is PERCEPTION ONLY. Report what is physically printed/moulded/stamped on the part, and what the part is. A later stage verifies numbers against live eBay listings, so:
- Report EVERY candidate string that could be the manufacturer's part number (OEM number, supplier number like 39R293-1200, lamp codes like LP 1061 KFA04). Include numbers on labels, stickers, moulded plastic, stamped metal.
- Text may be rotated 90°, upside-down (180°) or mirrored. Mentally rotate the image and read it in every orientation. If a string reads plausibly in more than one orientation, report each reading.
- Read character by character. Where a character is uncertain between look-alikes (0/O/D/Q, 1/I/7/L, 2/Z, 5/S/6, 8/B/3, 6/G/C, U/V/0), give your best reading as `text` and list the other plausible full readings in `alt_readings`.
- Do NOT invent characters you cannot see. If part of a number is hidden or cut off, still report the visible part and say so in `note`.
- IGNORE: dates, date wheels, barcodes digits, voltages/ratings, E-marks/DOT/regulatory codes, recycling/material codes (>PP<, PA66), country of origin, brand names.
- `role`: "primary" = most likely the part's own OEM number; "secondary" = another number on the part (sub-component, supplier, revision); "unclear".
- OEM numbering differs by make, e.g. Hyundai/Kia 97420-3Z000 (5+5, may carry a 2-char suffix like RY), Peugeot/Citroen 96 386 698 80 (10 digits ending 80), Ford 3M51-9K546-AB (prefix-base-suffix), VW 3C0 015 404, BMW 63 21 7 160 779. Report the number exactly as printed, suffix included; do not remove anything.
- Stamped/etched/cast metal: read slowly, report every plausible reading of each unclear character in alt_readings.

Also describe the part itself as a UK car-breaker eBay seller would name it (e.g. "rear interior courtesy roof dome light", "accelerator throttle pedal", "airbag crash impact sensor"). Say how many separate items are in the photo (e.g. 2 sensors = item_count 2).

Return ONLY this JSON, no prose:
{{"has_any_text": true/false,
 "part_description": "...",
 "item_count": 1,
 "visual_features": "short: shape, colour, connectors, anything distinctive",
 "candidates": [{{"text": "...", "role": "primary|secondary|unclear", "legibility": "clear|partly clear|poor", "alt_readings": ["..."], "note": "orientation / where on part / anything cut off"}}]}}
If there is no number at all, candidates = [].
"""


def prompt_for(vehicle):
    """The built-in PROMPT (the only photo-read prompt; the experimental setup's Haiku prompt
    file was removed with that setup)."""
    return PROMPT.format(vehicle=vehicle)


def parse_json(s):
    s = s.strip()
    m = re.search(r"\{.*\}", s, re.S)
    return json.loads(m.group(0)) if m else None


class NoAnswer(RuntimeError):
    """The model replied, but with nothing that can be used: blank, prose, or cut off before any
    number. It is not the same as "there is no number on this part"."""
    cost = 0


def whole_answer(reply):
    """The reply as a read when it is a proper answer, else None. A proper answer lists the possible
    numbers in the layout asked for, or an empty list (no number on the part). Naming the part without
    the list, or a list none of whose entries can be read, is not an answer."""
    try:
        d = parse_json(reply)
    except ValueError:
        return None
    cands = d.get("candidates") if isinstance(d, dict) else None
    ok = isinstance(cands, list) and (not cands or dedupe(usable(cands)))
    return d if ok else None


def read_photo(path, vehicle, model=MODEL, max_side=1600, rotate=0):
    msgs = [{"role": "user", "content": [
        {"type": "text", "text": prompt_for(vehicle)},
        {"type": "image_url", "image_url": {"url": c.img_data_uri(path, max_side, rotate)}}]}]
    cost, cut_off = 0, None
    for attempt in range(2):
        with c.log_as(why="first read" if attempt == 0 else "read again: the first answer was broken"):
            out, raw = c.chat(model, msgs, max_tokens=1200, response_format={"type": "json_object"},
                              temperature=0 if attempt == 0 else 0.3, tag=f"s1:{Path(path).name}")
        cost += (raw.get("usage") or {}).get("cost") or 0
        d = whole_answer(out)
        if d is not None:
            break
        # Measured r9: flash-lite sometimes repeats its list of possible numbers until max_tokens,
        # truncating the JSON. The readings are still there: keep them in case the second ask fails too or lists none.
        part = salvage(out)
        if part["candidates"]:
            cut_off = part
    else:
        if not cut_off:
            e = NoAnswer(f"OpenRouter: the photo read gave no proper answer: {c.short(out, 80)!r}")
            e.cost = cost
            raise e
        d = cut_off
    if cut_off and not d["candidates"]:   # the eBay and photo checks judge them like any other number
        d["candidates"] = cut_off["candidates"]
    d["candidates"] = dedupe(without_plastic_marks(usable(d.get("candidates"))))
    d["_cost"] = cost
    return d


def usable(cands):
    """The possible numbers in the shape every later step expects: a dict whose text is a string and
    whose alt_readings is a list of strings. A model now and then answers a little off (an
    all-digit number as a JSON number, one alt reading as a bare string, a stray null in the list);
    that used to crash the photo's read and cost the part. Readings themselves are never changed."""
    out = []
    for x in cands if isinstance(cands, list) else []:
        if not isinstance(x, dict):
            continue
        text = x.get("text")
        if isinstance(text, int) and not isinstance(text, bool):
            text = str(text)
        if not isinstance(text, str):
            continue
        alts = x.get("alt_readings")
        alts = [alts] if isinstance(alts, (str, int)) and not isinstance(alts, bool) else alts
        alts = [str(a) if isinstance(a, int) and not isinstance(a, bool) else a
                for a in (alts if isinstance(alts, list) else [])]
        out.append({**x, "text": text, "alt_readings": [a for a in alts if isinstance(a, str)]})
    return out


def without_plastic_marks(cands):
    """The possible numbers less the marks for the type of plastic, which the prompt says to ignore but the model
    still reports now and then, most often from a turned photo."""
    return [{**x, "alt_readings": [a for a in x["alt_readings"] if not c.is_plastic_mark(a)]}
            for x in cands if not c.is_plastic_mark(x["text"])]


def dedupe(cands):
    seen, out = set(), []
    for x in cands:
        k = c.norm(x.get("text") or "")
        if k and k not in seen:
            seen.add(k)
            out.append(x)
    return out


def salvage(text):
    """Recover possible-number objects from truncated JSON output."""
    cands = []
    for m in re.finditer(r'"text"\s*:\s*"([^"]+)"\s*,\s*"role"\s*:\s*"(\w+)"', text):
        cands.append({"text": m.group(1), "role": m.group(2), "legibility": "unknown",
                      "alt_readings": [], "note": "salvaged from truncated output"})
    desc = re.search(r'"part_description"\s*:\s*"([^"]*)"', text)
    cnt = re.search(r'"item_count"\s*:\s*(\d+)', text)
    return {"candidates": cands, "part_description": desc.group(1) if desc else None,
            "item_count": int(cnt.group(1)) if cnt else 1, "_salvaged": True}


def read_photo_robust(path, vehicle, model=MODEL):
    """First pass upright. If it finds no possible number, re-read the photo rotated
    90/180/270 degrees and merge. An upright read with no proper answer raises NoAnswer, with no
    turned reads. So does a turned read with none when no other view finds a number, as the number may
    be the one that view would have shown. Measured: flash-lite returned [] for a 90-degree-rotated
    wiring-loom label (r4rot, IMG_4866) that it reads fine upright. A no-number part
    (fuel cap) costs 3 extra cheap calls, ~$0.002."""
    d = read_photo(path, vehicle, model)
    if d.get("candidates"):
        return d
    extra, cost = [], d.get("_cost") or 0
    def turned(rot):
        with c.log_as(why=f"turned {rot}°: nothing read upright"):
            try:
                return rot, read_photo(path, vehicle, model, rotate=rot)
            except NoAnswer as e:
                return rot, e
    failed = None
    for rot, r in c.all_at_once(turned, (90, 180, 270), workers=3):
        if isinstance(r, NoAnswer):
            failed, cost = r, cost + r.cost
            continue
        cost += r.get("_cost") or 0
        for cand in r.get("candidates") or []:
            cand["note"] = f"(read after rotating {rot}deg) " + (cand.get("note") or "")
            extra.append(cand)
        if not d.get("part_description") and r.get("part_description"):
            d["part_description"] = r["part_description"]
    if failed and not extra:
        failed.cost = cost
        raise failed
    d["candidates"], d["_cost"], d["_rotation_retry"] = extra, cost, True
    return d


READS = c.CACHE / "reads"   # saved reads, reused for a byte-identical photo (read_photo_cached)
READ_VERSION = "3"          # change when read_photo_robust's own logic changes, so old reads aren't reused


def read_key(path, vehicle, model):
    """The saved read's key: the photo's bytes, the model, the prompt text and the vehicle text, so a
    change to any of them reads the photo again."""
    h = hashlib.sha256()
    h.update(Path(path).read_bytes())
    for part in (model, prompt_for(vehicle), vehicle, READ_VERSION):
        h.update(b"\0" + part.encode())
    return h.hexdigest()


def read_photo_cached(path, vehicle, model=MODEL):
    """read_photo_robust, but a photo read before (same bytes, model, prompt and vehicle) reuses that
    read at no cost. Only reads that found a number are reused: a photo where
    nothing was read is read again, so /run again still gives it a fresh try."""
    key = read_key(path, vehicle, model)
    saved = READS / f"{key}.json"
    try:
        d = json.loads(saved.read_text())
    except (OSError, ValueError):
        d = None
    if d and d.get("candidates"):
        c.log_spend("chat", model, 0, {"tag": f"s1:{Path(path).name}", "reused": key[:16], "why": "saved read reused",
                                       "found": c.short(", ".join(x.get("text") or "" for x in d["candidates"]))})
        return {**d, "_cost": 0, "_reused": True}
    d = read_photo_robust(path, vehicle, model)
    if d.get("candidates"):
        READS.mkdir(parents=True, exist_ok=True)
        tmp = saved.with_name(f"{saved.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(d))
        os.replace(tmp, saved)   # two runs at once never read a half-written file
    return d


if __name__ == "__main__":
    import concurrent.futures as cf
    folder, vehicle = Path(sys.argv[1]), sys.argv[2]
    model = sys.argv[3] if len(sys.argv) > 3 else MODEL
    out = Path(sys.argv[4]) if len(sys.argv) > 4 else Path("stage1.json")
    photos = sorted(p for p in folder.iterdir() if p.suffix.lower() in c.PHOTO_EXT)
    with cf.ThreadPoolExecutor(6) as ex:
        res = dict(zip([p.name for p in photos], ex.map(lambda p: read_photo(p, vehicle, model), photos)))
    out.write_text(json.dumps(res, indent=1))
    print("wrote", out, "spend so far $%.4f" % c.total_spend())
