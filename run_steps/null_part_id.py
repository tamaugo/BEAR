"""Null part ID: prices a null part (a part photo where the number steps ended with no usable part
number: none read, or every reading rejected) without checking it by hand.

Controlled by one setting, BEAR_NULL_PART_ID:
  off   today's system only (default until proven)
  test  today's system fills the main tab; null part ID also runs and fills a second tab,
        "Null part ID test", comparing both answers and their costs side by side
  on    null part ID fills the main tab (light blue lines when sure, fallback look-alikes when
        not sure), and today's no-number pricing and possible matches do not run

To start with, this runs the same checked ladder as today's no-number pricing:
  1. what the part is (the photo read's description, or BEAR_NO_NUMBER_NAMER if set) and yard side
  2. eBay UK text search for the channel's car plus the part, dropping listings for other models,
     generations, years, fuels or engine sizes
  3. Jev, looking at the photo, keeps only single-item listings of this kind of part
  4. the photo check: Gemini 3.5 Flash looks at the photo and the kept titles and keeps only those
     that sell exactly this part as one item (not a trim or bracket of it, nor a bigger assembly)
  5. if fewer than MIN_KEPT listings are left, eBay's search by photo adds listings for this car
     that Jev and the photo check say are the same kind of part
  6. BEAR's usual price rule picks one listing and price

For each null part, identify() returns one of three outcomes recorded in the run notes:
  priced    one line plus the listing it came from
  fallback  not sure, with the reason and up to 3 look-alike listings from search by photo
  error     a service was down (never silently turned into a fallback)

Every model call is written to the cost log under a null_part_id_* tag, and the folder's spend cap
still applies. Kept in its own file among the /run steps; #part-id stays separate.
"""
import base64, io, json, os, re, subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import ebay_and_ai as c, pick_and_price as s3, jev_client as j, possible_matches

MODES = ("off", "test", "on")

MIN_KEPT = 3        # listings Jev must keep from text search before skipping search by photo
KEEP_FROM = 0.5     # Jev's yes-probability for a listing to count as this kind of part
CAP = 60            # listings sent to Jev in one call
SEARCH_LIMIT = 100  # eBay results per text search
PER_PHOTO = 3       # look-alike listings kept for a fallback

LOOK_ALIKE = "\u21b3 "
NONE_FOUND = "\u21b3 POSSIBLE MATCH - none found by image search"

SIDES = {"NSF": "Near Side Front", "OSF": "Off Side Front", "NSR": "Near Side Rear", "OSR": "Off Side Rear",
         "NS": "Near Side", "OS": "Off Side"}
MARKER = re.compile(r"^(N|O)S?(F|R)?$")   # NF, NSF, OR, OSR, NS, OS as the yard writes them
TWO_WORD_MAKES = {"LAND", "ALFA", "ASTON", "ROLLS"}
STOP_WORDS = re.compile(r"^(MK\d*|\d{4}|\d\.\d|\d{2,4}CC|SALOON|SEDAN|HATCHBACK|ESTATE|DIESEL|PETROL)$")
FILLER = {"a", "an", "the", "of", "car", "used", "assembly", "unit", "complete", "genuine", "oem", "part"}

ROMAN = {"I": "1", "II": "2", "III": "3", "IV": "4", "V": "5", "VI": "6", "VII": "7", "VIII": "8"}
MARK = re.compile(r"\bMK\s?([1-9]|VIII|VII|VI|IV|V|III|II|I)\b")
YEARS = re.compile(r"(?<![\w.])((?:19|20)?\d{2})\s?(?:-|to)\s?((?:19|20)?\d{2})(?![\w.])")
DIESEL = re.compile(r"\b(DIESEL|TDCI|TDI|CRDI|HDI|DCI|CDTI|D4D|SKYACTIV-D|BLUEHDI|DID)\b")
PETROL = re.compile(r"\b(PETROL|ECOBOOST|VTEC|TSI|TFSI|GDI|SKYACTIV-G|VVT-?I)\b")
SIZE = re.compile(r"(?<![\d.])([0-6]\.\d)(?![\d.])")


def mode():
    """BEAR_NULL_PART_ID: 'off' (default), 'test' or 'on'. An unknown value warns and falls back to 'off'."""
    raw = (os.environ.get("BEAR_NULL_PART_ID") or "off").strip().lower()
    if raw in MODES:
        return raw
    print(f"BEAR_NULL_PART_ID {raw!r} is not one of {', '.join(MODES)}: using 'off'", file=sys.stderr, flush=True)
    return "off"


def side_marker(s1):
    """The side the yard wrote on the part (NF -> NSF, OR -> OSR, NS -> NS), or None."""
    for x in (s1 or {}).get("candidates") or []:
        m = MARKER.match(c.norm(x.get("text") or ""))
        if m:
            return f"{m.group(1)}S{m.group(2) or ''}"
    return None


def car_words(vehicle):
    """Make and model from the channel's car, or None when the car is unknown."""
    words = (vehicle or "").upper().split()
    if not words or words[0] == "UNKNOWN":
        return None
    make = words[:2] if words[0] in TWO_WORD_MAKES and len(words) > 1 else words[:1]
    rest = words[len(make):]
    if not rest or STOP_WORDS.match(rest[0]):
        return None
    return " ".join(make + [rest[0].split("/")[0]])


def part_queries(desc, vehicle=""):
    """Part words to search, most specific first, dropping car words and filler."""
    car = {w.lower() for w in re.findall(r"[A-Za-z0-9\-]+", vehicle or "")}
    d = re.sub(r"\(.*?\)", " ", (desc or "").lower())
    d = re.split(r"\s/\s|/| with | for | and | or |,|;", d)[0]
    words = [w for w in re.findall(r"[a-z0-9\-]+", d)
             if w not in FILLER and w not in car and not STOP_WORDS.match(w.upper())][:5]
    out = []
    for q in [words, words[-3:], words[-2:], words[:2]]:
        q = " ".join(q)
        if q and q not in out and (len(q.split()) >= 2 or not out):
            out.append(q)
    return out[:4]


def name_part(photo_path, s1, vehicle):
    """(part description, side): BEAR_NO_NUMBER_NAMER when set, else the photo read's description."""
    model = (os.environ.get("BEAR_NO_NUMBER_NAMER") or "").strip()
    side = side_marker(s1)
    if not model or not photo_path:
        return (s1 or {}).get("part_description"), side
    prompt = ("This used car part has no part number. Car: " + vehicle + ". The yard may write the side on "
              "the part: NF/OF/NR/OR = near/off side front/rear. Reply with JSON only: {\"part\": \"what UK eBay "
              "sellers call this part, 2-5 words, no car, no side\", \"side\": \"NSF|OSF|NSR|OSR|NS|OS|NONE\"}")
    txt, _ = c.chat(model, [{"role": "user", "content": [
        {"type": "text", "text": prompt},
        {"type": "image_url", "image_url": {"url": c.img_data_uri(photo_path, 1024)}}]}],
        max_tokens=600, tag="null_part_id_name", extra={"reasoning": {"effort": "low"}})
    try:
        d = json.loads(re.search(r"\{.*\}", txt, re.S).group(0))
    except (AttributeError, ValueError):
        return (s1 or {}).get("part_description"), side
    s = str(d.get("side") or "").upper()
    return d.get("part") or (s1 or {}).get("part_description"), side or (s if s in SIDES else None)


def names_part(title, words):
    """Does the listing title name one of the search's last two words?"""
    t = re.findall(r"[a-z0-9]+", (title or "").lower())
    for w in words.split()[-2:]:
        stem = w.replace("-", "")[:5]
        if len(stem) >= 3 and any(x.startswith(stem) for x in t):
            return True
    return False


def marks(text):
    """Car generations named in text: 'FORD FOCUS MK3' -> {'3'}."""
    return {ROMAN.get(m, m) for m in MARK.findall((text or "").upper())}


def car_year(vehicle):
    m = re.search(r"\b(19[5-9]\d|20[0-4]\d)\b", vehicle or "")
    return int(m.group(1)) if m else None


def _year(y):
    y = int(y)
    return y if y > 100 else (2000 + y if y <= 50 else 1900 + y)


def fits_car(title, vehicle):
    """False when the title is for another generation, year range, fuel or engine size."""
    t, v = (title or "").upper(), (vehicle or "").upper()
    want, got = marks(v), marks(t)
    if want and got and not (want & got):
        return False
    for mine, other in ((DIESEL, PETROL), (PETROL, DIESEL)):
        if mine.search(v) and other.search(t) and not mine.search(t):
            return False
    sizes = {s for s in SIZE.findall(t) if 0.6 <= float(s) <= 6.9}
    car_size = SIZE.search(v)
    if car_size and sizes and car_size.group(1) not in sizes:
        return False
    year = car_year(vehicle)
    if year:
        ranges = [(_year(a), _year(b)) for a, b in YEARS.findall((title or "").upper())]
        ranges = [(a, b) for a, b in ranges if 1950 <= a <= b <= 2049]
        if ranges and not any(a <= year <= b for a, b in ranges):
            return False
    return True


def names_car(title, car):
    """Does the listing title name the channel's car?"""
    t = c.norm(title or "")
    make, model = car.rsplit(" ", 1)
    m = c.norm(model)
    return (c.norm(make) + m) in t if len(m) < 3 else m in t


def _id(it):
    return it.get("legacyItemId") or it.get("itemId")


def search(car, desc, vehicle=""):
    """eBay UK text search for car + part, filtered to titles that name the part and fit this car."""
    tried, best = [], []
    for words in part_queries(desc, car):
        q = f"{car} {words}"
        tried.append(q)
        items = [it for it in c.ebay_search_raw(q, limit=SEARCH_LIMIT) if names_part(it.get("title"), words)
                 and names_car(it.get("title"), car) and fits_car(it.get("title"), vehicle)]
        if len(items) >= MIN_KEPT:
            return items, tried
        if len(items) > len(best):
            best = items
    return best, tried


def judged_listings(scored):
    """[[listing id, title, Jev's yes]] for the run notes."""
    return [[_id(it), it.get("title"), round(p, 2)] for it, p in scored]


def _photo_b64(photo_path):
    from PIL import Image, ImageOps
    im = ImageOps.exif_transpose(Image.open(photo_path)).convert("RGB")
    im.thumbnail((1024, 1024))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode()


# What Jev is told to reject. The title must name the thing in the photo, so a close look-alike is a "no".
KIND_RULE = ("Answer false for a different component, even a close one: a part that sits next to, around or "
             "inside it is a different component (a trim, cover, surround, bracket, cable or fixing; the "
             "mechanism without its motor; the motor without its mechanism). Also answer false for a bigger "
             "assembly that only includes it, a small piece of it, or a pair/set/multiple pieces.")


def same_kind(photo_path, desc, listings):
    """[(listing, yes-probability)]: Jev checks whether each listing sells this kind of part as one item."""
    listings = listings[:CAP]
    state = {"described_as": desc, "listings": {f"L{i+1}": (it.get("title") or "") for i, it in enumerate(listings)}}
    assets = None
    if photo_path:
        state["photo_of_the_part"] = "@part"
        assets = {"@part": {"type": "image", "format": "jpeg", "data_base64": _photo_b64(photo_path)}}
    qs = {f"L{i+1}": {"type": "noul", "instructions": (
        f"photo_of_the_part is one used car part with no part number. Is listing L{i+1} selling the same kind "
        "of part (the same component), as one single item? Which car, which side and front/rear do not "
        "matter. " + KIND_RULE)} for i in range(len(listings))}
    r = c.jev(state, qs, tag="null_part_id_kind", assets=assets)
    return [(it, j.get_value(r, f"L{i+1}")) for i, it in enumerate(listings)]


PHOTO_CHECK_MODEL = "google/gemini-3.5-flash"   # the same model as the number steps' photo check


def photo_check(photo_path, desc, kept):
    """The listings Jev kept that a vision model, looking at the photo, says sell exactly this part as one
    item. Jev's yes on a title alone hardly tells the part from its neighbours: on the i40 null part test
    (1 Dec 2026) it gave a door card handle trim and a window regulator with its motor about the same yes
    (0.4 to 0.7) as the right door handle and window motor, and those were priced. One call per photo,
    about 0.3p. Returns (passed, trace); no photo means nothing to check, so every listing passes."""
    if not photo_path or not kept:
        return kept, {}
    keys = {f"L{i+1}": (it, p) for i, (it, p) in enumerate(kept[:CAP])}
    titles = "\n".join(f"{k}: {(it.get('title') or '')[:110]}" for k, (it, _) in keys.items())
    prompt = ("Look at the PHOTO: one used car part, described as \"" + (desc or "") + "\". Below are eBay "
              "listing titles. Which listings sell exactly the part in the photo, as one single item? Judge by "
              "the physical part (shape, connector, mounting). Which car, which side and front/rear do not "
              "matter. Leave out a different component, even a close one (a trim, cover, surround, bracket, "
              "cable or fixing; the mechanism without its motor; the motor without its mechanism), a bigger "
              "assembly that only includes the part, a small piece of it, and a pair, set or several pieces.\n"
              "Reply with JSON only: {\"same\": [\"L1\", ...]} (an empty list when none is).\nListings:\n" + titles)
    for attempt in range(2):
        out, _ = c.chat(PHOTO_CHECK_MODEL, [{"role": "user", "content": [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": c.img_data_uri(photo_path, 1600)}}]}],
            max_tokens=2000, temperature=0 if attempt == 0 else 0.3,
            extra={"reasoning": {"effort": "low", "exclude": True}}, tag="null_part_id_photo_check")
        try:
            same = json.loads(re.search(r"\{.*\}", out or "", re.S).group(0)).get("same")
        except (AttributeError, ValueError):
            continue
        if isinstance(same, list):
            passed = [keys[k] for k in keys if k in {str(x).strip().upper() for x in same}]
            return passed, {"sent": len(keys), "passed": [_id(it) for it, _ in passed]}
    return [], {"sent": len(keys), "passed": [], "no_answer": True}


def photo_search(photo_path, car, desc, skip, vehicle=""):
    """Search eBay by photo, keeping only listings for this car that Jev says are the same kind of part.
    Returns (kept, trace, raw_found) so the raw results can be reused for fallback look-alikes."""
    found = possible_matches.search_by_image(photo_path)
    for_car = [it for it in found if names_car(it.get("title"), car) and fits_car(it.get("title"), vehicle)
               and _id(it) not in skip]
    tr = {"found": len(found), "for_this_car": len(for_car)}
    if not for_car:
        return [], tr, found
    scored = same_kind(photo_path, desc, for_car)
    tr["judged"] = judged_listings(scored)
    kept = [(it, p) for it, p in scored if p >= KEEP_FROM]
    tr["kept"] = len(kept)
    kept, tr["photo_check"] = photo_check(photo_path, desc, kept)
    return kept, tr, found


def _summarize_fallback(it):
    s = c.summarize(it)
    return {"id": s["id"], "title": (s["title"] or "").replace("|", " "),
            "price": s["price"], "category": s["category"], "url": s["url"]}


def fallback_look_alikes(found, vehicle, matched_titles=None):
    """Top PER_PHOTO look-alike listings, ranked for this car, summarized for the run notes and sheet."""
    ctx = possible_matches.job_context(vehicle, matched_titles or [])
    top = possible_matches.rank(found or [], ctx)[:PER_PHOTO]
    return [_summarize_fallback(it) for it in top]


def _default_stops_run(e):
    return any(t in str(e) for t in ("spend cap reached", "OpenRouter HTTP 402", "OpenRouter HTTP 401"))


def identify(name, s1, vehicle, photo_path=None, fail_cause=None, stops_run=None):
    """Identify and price one null part. Always returns a dict recorded in trace.json under 'null_part_id',
    with 'outcome' in ('priced', 'fallback', 'error'), 'reason' and 'cost_usd'."""
    stop_check = stops_run or _default_stops_run
    tr = {}
    raw_photo_found = None
    with c.track_spend() as spent:
        try:
            car = car_words(vehicle)
            desc, side = name_part(photo_path, s1, vehicle)
            tr.update(car=car, described_as=desc, side=side)
            if not car or not desc:
                return _finish_fallback(tr, "car or part unknown", photo_path, raw_photo_found, vehicle, spent)
            items, tried = search(car, desc, vehicle)
            tr["searches"] = tried
            scored = same_kind(photo_path, desc, items) if items else []
            kept = [(it, p) for it, p in scored if p >= KEEP_FROM]
            tr["judged"] = judged_listings(scored)
            tr["kept"] = len(kept)
            tr["of"] = len(scored)
            tr["ladder"] = "text"
            kept, tr["photo_check"] = photo_check(photo_path, desc, kept)
            if len(kept) < MIN_KEPT:
                extra = []
                if photo_path:
                    extra, tr["photo_search"], raw_photo_found = photo_search(
                        photo_path, car, desc, {_id(it) for it in items}, vehicle)
                kept += extra
                tr["ladder"] = "photo" if extra else "few"
                if not kept:
                    checked = (tr.get("photo_check") or {}).get("sent") or \
                        ((tr.get("photo_search") or {}).get("photo_check") or {}).get("sent")
                    why = ("the photo check passed none of the listings" if checked
                           else "no listing for this car is this kind of part")
                    return _finish_fallback(tr, why, photo_path, raw_photo_found, vehicle, spent)
            item, pinfo = s3.pick_listing(kept, "", vehicle, title_tag="null_part_id_title")
            tr["market_titles"] = pinfo.pop("market_titles", [])[:30]
            tr["pick"] = pinfo
            if not item:
                return _finish_fallback(tr, "no listing picked", photo_path, raw_photo_found, vehicle, spent)
            s = c.summarize(item)
            title = (s["title"] or "").replace("|", " ")
            sell = pinfo["sell_price"]
            tr["outcome"] = "priced"
            tr["reason"] = f"priced from {len(kept)} checked listing{'s' if len(kept) != 1 else ''} ({tr['ladder']})"
            tr["listing"] = {"id": s["id"], "title": title, "price": s["price"], "sell_price": sell,
                             "category": s["category"], "url": s["url"]}
            tr["line"] = f"{name} |  | {title} | {s['category']} | {sell:.2f} | {s['url']}"
            tr["cost_usd"] = round(spent[0], 6)
            return tr
        except Exception as e:
            if stop_check(e):
                raise
            err_text = f"{type(e).__name__}: {str(e)[:200]}"
            tr["outcome"] = "error"
            tr["reason"] = err_text
            tr["error"] = err_text
            if fail_cause:
                tr["fail_line"] = fail_cause(e)
            tr["cost_usd"] = round(spent[0], 6)
            return tr


def _finish_fallback(tr, reason, photo_path, raw_photo_found, vehicle, spent):
    found = raw_photo_found
    if found is None and photo_path:
        found = possible_matches.search_by_image(photo_path)
    tr["outcome"] = "fallback"
    tr["reason"] = reason
    tr["fallback_listings"] = fallback_look_alikes(found, vehicle)
    tr["cost_usd"] = round(spent[0], 6)
    return tr


def look_alike_line(vehicle, name, s, img):
    """A look-alike written like any other line (car - name, price on BEAR's x.99 rule), shaded orange."""
    price = f"{s3.sell_price(s['price']):.2f}" if (s.get("price") or 0) > 0 else ""
    return f"{LOOK_ALIKE}{vehicle} - {name} | {price} | {s.get('category', '')} | {s.get('url', '')} | {img}"


def apply_fallbacks(run_dir, vehicle):
    """Used when BEAR_NULL_PART_ID=on instead of possible_matches.main(). Replaces each null part ID
    fallback line in agent3_results.txt with up to 3 cleaned orange look-alike lines (or 'none found'),
    leaving priced lines and service-error FAILED lines untouched. Rebuilds results.xlsx."""
    import build_lines
    run = Path(run_dir)
    a3 = [l for l in (run / "agent3_results.txt").read_text().splitlines() if l.strip()]
    trace_file = run / "trace.json"
    trace = json.loads(trace_file.read_text()) if trace_file.exists() else {}
    entries, hint_rows, has_fallback = [], {}, False
    for line in a3:
        f = [x.strip() for x in line.split("|")]
        img = f[4] if len(f) == 5 else ""
        np = (trace.get(img) or {}).get("null_part_id") if isinstance(trace.get(img), dict) else None
        if not (len(f) == 5 and f[0].startswith("FAILED - Null part ID failed")
                and isinstance(np, dict) and np.get("outcome") == "fallback"):
            entries.append((line, None, None))
            continue
        has_fallback = True
        hints = []
        for s in (np.get("fallback_listings") or [])[:PER_PHOTO]:
            hid = f"h{len(hint_rows)}"
            hint_rows[hid] = [img, "", (s.get("title") or "").replace("|", " ")]
            hints.append((hid, s))
        entries.append((line, img, hints))
    if not has_fallback:
        return 0
    try:
        names = build_lines.clean_names(
            hint_rows, build_lines.start_model(), tag="null_part_id_clean_names") if hint_rows else {}
    except build_lines.NamesFailed as e:   # never a raw eBay title, never lose the whole run
        print(f"Look-alikes left out: {e}", file=sys.stderr, flush=True)
        names = None
    out, n_hints = [], 0
    for line, img, hints in entries:
        if hints is None:
            out.append(line)
        elif not hints or names is None:
            out.append(f"{NONE_FOUND} | | | | {img}")
        else:
            for hid, s in hints:
                out.append(look_alike_line(vehicle, names[hid], s, img))
                n_hints += 1
    (run / "results_sheet.txt").write_text("\n".join(out) + "\n")
    subprocess.run([sys.executable, str(c.ROOT / "run_steps/write_spreadsheet.py"),
                    str(run / "results_sheet.txt"), str(run / "results.xlsx")],
                   capture_output=True, text=True, check=True)
    return n_hints


def _today_cell(img, a2_by_img, a3_by_img, entry, vehicle):
    """(answer, price, link, cost) for today's system on one null part."""
    nn = entry.get("no_number") if isinstance(entry.get("no_number"), dict) else {}
    cost = float(nn.get("cost_usd") or 0.0)
    a2 = a2_by_img.get(img)
    a3 = a3_by_img.get(img)
    if a2 and a2[1] != "FAILED":
        info = a3[0] if a3 else a2[2]
        prefix = f"{vehicle} - "
        name = info[len(prefix):] if info.startswith(prefix) else info
        price = a3[1] if a3 else a2[-2]
        link = a3[3] if a3 else a2[-1]
        return name, price, link, cost
    if nn.get("error"):
        return f"error: {nn['error']}", "", "", cost
    if nn.get("not_sure"):
        return f"fallback: {nn['not_sure']}", "", "", cost
    why = a2[3] if a2 and len(a2) > 3 else "unpriced"
    return f"FAILED: {why}", "", "", cost


def build_test_tab(run_dir, vehicle, a2_rows, a3_lines, trace):
    """Build null_part_id_test.json (one row per null part) for the 'Null part ID test' sheet tab."""
    import build_lines
    run = Path(run_dir)
    a2_by_img = {f[0]: f for f in a2_rows if f}
    a3_by_img = {}
    for line in a3_lines:
        f = [x.strip() for x in line.split("|")]
        if len(f) == 5:
            a3_by_img[f[4]] = f
    null_imgs = [img for img, entry in (trace or {}).items()
                 if isinstance(entry, dict) and isinstance(entry.get("null_part_id"), dict)]
    null_imgs.sort(key=build_lines.image_no)

    to_name, others = {}, {}
    for k, img in enumerate(null_imgs):
        np = trace[img]["null_part_id"]
        if np.get("outcome") == "priced" and isinstance(np.get("listing"), dict):
            key = f"np{k}"
            to_name[key] = [img, "", np["listing"].get("title") or ""]
            others[key] = np.get("market_titles") or []
    cleaned = {}
    if to_name:
        try:
            cleaned = build_lines.clean_names(
                to_name, build_lines.start_model(), others=others, tag="null_part_id_clean_names")
        except build_lines.NamesFailed as e:   # never lose the main sheet over the test tab
            print(f"Null part ID test tab names skipped: {e}", file=sys.stderr, flush=True)

    rows = []
    for k, img in enumerate(null_imgs):
        entry = trace[img]
        np = entry["null_part_id"]
        t_ans, t_price, t_link, t_cost = _today_cell(img, a2_by_img, a3_by_img, entry, vehicle)
        np_cost = float(np.get("cost_usd") or 0.0)
        if np.get("outcome") == "priced" and isinstance(np.get("listing"), dict):
            lst = np["listing"]
            raw_clean = cleaned.get(f"np{k}")
            np_ans = build_lines.no_number_name(raw_clean, np.get("side")) if raw_clean else (lst.get("title") or "")
            np_price = f"{float(lst['sell_price']):.2f}"
            np_link = lst.get("url") or ""
        elif np.get("outcome") == "fallback":
            np_ans, np_price, np_link = f"fallback: {np.get('reason') or 'not sure'}", "", ""
        else:
            np_ans, np_price, np_link = f"error: {np.get('reason') or np.get('error') or 'service error'}", "", ""
        rows.append({
            "photo": img,
            "today_answer": t_ans,
            "today_price": t_price,
            "today_link": t_link,
            "today_cost": round(t_cost, 6),
            "null_part_id_answer": np_ans,
            "null_part_id_price": np_price,
            "null_part_id_link": np_link,
            "null_part_id_cost": round(np_cost, 6),
        })
    (run / "null_part_id_test.json").write_text(json.dumps({"rows": rows}, indent=1))
    return rows
