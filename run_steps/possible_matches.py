"""Possible-match hints for photos BEAR could not price (FAILED rows).

eBay's search-by-image returns listings that LOOK like the photo. Measured 2026-10-01:
right part in the top 50 for 5/9 photos with known answers, and a vision "same part?"
check on listing photos said SAME for 3/4 wrong parts. So they are only ever look-alikes to check
by eye, marked by their orange shading. One line is either a part or what a part could be (see
docs/how-bear-works.md). A photo BEAR looked at properly but couldn't price loses its FAILED line: the
look-alikes take its place, written like any other line (car - name, price on the x.99 rule), or
"none found" if there are none. A photo that failed because a service was down keeps its FAILED
line with no look-alikes, so it is clear the folder should be run again.

Ranking: the parts in one job come off one car, so listings whose titles share words with
the vehicle string and with the titles of this job's successfully matched parts (make,
engine, model) rank first; eBay's visual order breaks ties. Cost: free (eBay API only).
"""
import base64, collections, io, json, re, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import ebay_and_ai as c, build_lines, listing_title, pick_and_price

PER_PHOTO = 3
# Lines BEAR wrote after looking properly and finding nothing: these get look-alikes in their place.
# Every other FAILED line (a service down, the spend limit, a photo that won't open) stays as it is.
LOOKED_NOT_FOUND = ("FAILED - Agent 1 - Could Not Produce Clear Part Number",
                    "FAILED - Agent 2 - No eBay Listing Found",
                    "FAILED - Null part ID failed",
                    "NO PART NUMBER")
# Marks a look-alike line in results_sheet.txt; write_spreadsheet.py shades the line and drops the mark.
LOOK_ALIKE = "\u21b3 "
NONE_FOUND = "\u21b3 POSSIBLE MATCH - none found by image search"
GENERIC = set("""USED GENUINE OEM NEW PART PARTS UNIT FREE POSTAGE FITS FOR WITH AND THE MK1 MK2 MK3 MK4
FRONT REAR LEFT RIGHT DIESEL PETROL ENGINE SENSOR PUMP MODULE ASSEMBLY X1 1X PCS SET""".split())


def _b64(path, side):
    from PIL import Image, ImageOps
    im = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    im.thumbnail((side, side))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode()


def search_by_image(path, limit=50):
    """eBay UK car-parts listings visually similar to the photo. Retries at a smaller size
    (measured: one photo got HTTP 500 at 800px on one attempt, fine on the next)."""
    params = {"limit": str(limit), "filter": "itemLocationCountry:GB", "category_ids": c.CAR_PARTS_CATEGORY}
    t0, err, pushed = time.time(), None, 0
    for side in (800, 640, 512):
        req = urllib.request.Request(
            "https://api.ebay.com/buy/browse/v1/item_summary/search_by_image?" + urllib.parse.urlencode(params),
            data=json.dumps({"image": _b64(path, side)}).encode(), method="POST")
        req.add_header("Authorization", f"Bearer {c.ebay_token()}")
        req.add_header("X-EBAY-C-MARKETPLACE-ID", "EBAY_GB")
        req.add_header("Content-Type", "application/json")
        c.count_ebay_call()
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                items = json.loads(r.read()).get("itemSummaries", []) or []
            c.log_ebay("ebay photo search", t0, Path(path).name, items, size=side, **c.pushed_back_field(pushed))
            return items
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError) as e:
            err, pushed = e, pushed + c.answered_429(e)
            time.sleep(1)
        except Exception as e:
            c.log_ebay("ebay photo search", t0, Path(path).name, None, error=f"{type(e).__name__}: {e}")
            raise
    c.log_ebay("ebay photo search", t0, Path(path).name, None, error=f"{type(err).__name__}: {err}",
               **c.pushed_back_field(pushed))
    return []


def words(text):
    return {w for w in re.findall(r"[A-Z0-9][A-Z0-9.\-]*", (text or "").upper())
            if len(w) >= 2 and w not in GENERIC and not re.fullmatch(r"\d{1,2}", w)}


def job_context(vehicle, matched_titles):
    """Words that identify THIS car: vehicle string + words repeated across the job's
    matched listing titles (e.g. FORD, S-MAX, 2.0, TDCI, HDI)."""
    ctx = collections.Counter()
    for w in words(vehicle) - {"UNKNOWN", "VEHICLE"}:
        ctx[w] += 3
    seen = collections.Counter(w for t in matched_titles for w in words(t))
    for w, n in seen.items():
        if n >= 2:
            ctx[w] += 1
    return ctx


def rank(items, ctx):
    scored = []
    for pos, it in enumerate(items):
        s = sum(ctx.get(w, 0) for w in words(it.get("title")))
        used = (it.get("condition") or "").lower().startswith("used")
        scored.append((-s, not used, pos, it))
    scored.sort(key=lambda x: x[:3])
    return [x[3] for x in scored]


def look_alike_line(title, s, img):
    """A look-alike written like any other line: its title (in the layout for its kind of part, or the car as
    typed - name when the kind call failed), price on BEAR's x.99 rule (blank when eBay gave no price),
    category, link and photo. The LOOK_ALIKE mark shades it."""
    price = f"{pick_and_price.sell_price(s['price']):.2f}" if s["price"] > 0 else ""
    return f"{LOOK_ALIKE}{title} | {price} | {s['category']} | {s['url']} | {img}"


def main(run_dir, photo_dir, vehicle):
    """Rebuilds results.xlsx with up to 3 look-alike lines in place of each line BEAR looked at
    properly but couldn't price (LOOKED_NOT_FOUND), keeping the scanned order. Look-alike titles go
    through the name model so no raw eBay title reaches the sheet; if the name model fails, those
    photos say "none found" and the run still finishes. The validated agent3_results.txt is left
    untouched; the merged sheet text is results_sheet.txt."""
    run, photo_dir = Path(run_dir), Path(photo_dir)
    a3 = [l for l in (run / "agent3_results.txt").read_text().splitlines() if l.strip()]
    a2 = [l.split("|") for l in (run / "agent2_results.md").read_text().splitlines() if l.strip()]
    matched = [f[2] for f in a2 if len(f) >= 5 and f[1].strip() != "FAILED"]
    ctx = job_context(vehicle, matched)
    entries, trace, hint_rows = [], {}, {}
    for line in a3:
        f = line.split("|")
        if not (len(f) == 5 and f[0].strip().startswith(LOOKED_NOT_FOUND)):
            entries.append((line, None, None))
            continue
        img = f[4].strip()
        try:
            with c.log_as(photo=img):
                found = search_by_image(photo_dir / img)
        except Exception:   # e.g. a corrupt photo: no hints for it, the others still get theirs
            found = []
        top = rank(found, ctx)[:PER_PHOTO]
        # (it.get("price") or {}): one listing with no price used to lose every hint in the folder
        trace[img] = [(it.get("title"), (it.get("price") or {}).get("value")) for it in top]
        hints = []
        for it in top:
            s = c.summarize(it)
            title = (s["title"] or "").replace("|", " ")
            hid = f"h{len(hint_rows)}"
            hint_rows[hid] = [img, "", title]
            hints.append((hid, s))
        entries.append((line, img, hints))
    (run / "possible_matches.json").write_text(json.dumps({"context": ctx.most_common(15), "hints": trace}, indent=1))
    if not trace:
        return 0
    model = build_lines.start_model()
    try:
        names = build_lines.clean_names(hint_rows, model) if hint_rows else {}
    except build_lines.NamesFailed as e:   # never a raw eBay title, never the whole run lost
        print(f"Look-alikes left out: {e}", file=sys.stderr, flush=True)
        names = None
    try:
        kinds = build_lines.part_kinds(hint_rows, names, model) if hint_rows and names else {}
    except build_lines.NamesFailed as e:   # the look-alikes stay, written as the car typed - name
        print(f"Look-alike titles not laid out: {e}", file=sys.stderr, flush=True)
        kinds = None
    car = listing_title.car_details(vehicle)
    out, n_hints = [], 0
    for line, img, hints in entries:
        if hints is None:
            out.append(line)
        elif not hints or names is None:
            out.append(f"{NONE_FOUND} | | | | {img}")
        else:
            for hid, s in hints:
                title = (listing_title.listing_title(car, kinds[hid], names[hid], "") if kinds is not None
                         else f"{vehicle} - {names[hid]}")
                out.append(look_alike_line(title, s, img))
                n_hints += 1
    (run / "results_sheet.txt").write_text("\n".join(out) + "\n")
    subprocess.run([sys.executable, str(c.ROOT / "run_steps/write_spreadsheet.py"), str(run / "results_sheet.txt"),
                    str(run / "results.xlsx")], capture_output=True, text=True, check=True)
    return n_hints


if __name__ == "__main__":
    print(main(sys.argv[1], sys.argv[2], sys.argv[3]))


# ---------------- corroboration (used inside the /run steps) ----------------
_sbi_cache = {}


def image_tokens(photo_path):
    """Part-number-shaped tokens from the titles of visually similar listings."""
    key = str(photo_path)
    if key not in _sbi_cache:
        toks = collections.Counter()
        for it in search_by_image(photo_path):
            t = (it.get("title") or "").upper()
            for m in re.findall(r"[A-Z0-9][A-Z0-9\-.]{4,}[A-Z0-9]", t):
                n = c.norm(m)
                if len(n) >= 6 and re.search(r"\d", n) and re.search(r"\d.*\d.*\d", n):
                    toks[n] += 1
            # numbers printed in spaced groups, e.g. "96 436 957 80"
            for m in re.findall(r"\b\d{2,3}(?: \d{2,4}){2,4}\b", t):
                n = c.norm(m)
                if 8 <= len(n) <= 12:
                    toks[n] += 1
        _sbi_cache[key] = toks
    return _sbi_cache[key]


def lev(a, b):
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def corroborate(photo_path, chosen_text, raw_readings):
    """Returns (status, token).
    'agrees'  - the chosen number (or its family) appears in visually similar listings.
    'better'  - a listing token within 1-2 characters of what vision READ off the part
                (two independent signals agreeing) that the chosen number is not.
    'none'    - image search adds nothing."""
    toks = image_tokens(photo_path)
    ch = c.norm(chosen_text)
    if any(ch in t or (len(t) >= 7 and t in ch) for t in toks):
        return "agrees", ch
    best = None
    for raw in raw_readings:
        r = c.norm(raw)
        if len(r) < 7:
            continue
        for t in toks:
            if abs(len(t) - len(r)) > 2:
                continue
            d = lev(r, t)
            if d <= (1 if len(r) < 9 else 2) and (best is None or (d, -toks[t]) < best[0]):
                best = ((d, -toks[t]), t)
    return ("better", best[1]) if best else ("none", None)
