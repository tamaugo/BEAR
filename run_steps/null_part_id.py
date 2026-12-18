"""Null part ID: prices a null part (a part photo where the number steps ended with no usable part
number: none read, or every reading rejected) without checking it by hand.

Controlled by one setting, BEAR_NULL_PART_ID:
  off   no-number pricing and possible matches instead
  test  no-number pricing fills the main tab; null part ID also runs and fills a second tab,
        "Null part ID test", comparing both answers and their costs side by side
  on    (default) null part ID fills the main tab (light blue lines when sure, fallback look-alikes when
        not sure), and no-number pricing and possible matches do not run

To start with, this runs the same checked ladder as today's no-number pricing:
  1. what the part is (the photo read's description, or BEAR_NO_NUMBER_NAMER if set)
  2. eBay UK text search for the channel's car plus the part, dropping listings for other models,
     generations, years, fuels or engine sizes
  3. Jev, looking at the photo, keeps only single-item listings of this kind of part
  4. if fewer than MIN_KEPT listings are kept, eBay's search by photo adds listings for this car
     that Jev says are the same kind of part
  5. BEAR's usual price rule picks one listing and price

For each null part, identify() returns one of three outcomes recorded in the run notes:
  priced    one line plus the listing it came from
  fallback  not sure, with the reason and up to 3 look-alike listings from search by photo
  error     a service was down (never silently turned into a fallback)

Every model call is written to the call log under a null_part_id_* tag, and the folder's spend cap
still applies. Kept in its own file among the /run steps; #part-id stays separate.

Which listing names this part and fits this car is match_the_part.py, shared with no-number
pricing. Jev's "same kind of part?" question below is this step's own, and it is stricter.
"""
import json, os, subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import ebay_and_ai as c, pick_and_price, jev_client as j, listing_title, possible_matches  # noqa: E402
from match_the_part import (  # noqa: E402
    CAP, KEEP_FROM, MIN_KEPT, _id, _photo_b64, car_words, fits_car, judged_listings, marks,
    name_part as ask_name, names_car, names_part, part_queries, search,
)

MODES = ("off", "test", "on")
PER_PHOTO = 3       # look-alike listings kept for a fallback

LOOK_ALIKE = "\u21b3 "
NONE_FOUND = "\u21b3 POSSIBLE MATCH - none found by image search"


def mode():
    """BEAR_NULL_PART_ID: 'off', 'test' or 'on' (default). An unknown value warns and falls back to 'on'."""
    raw = (os.environ.get("BEAR_NULL_PART_ID") or "on").strip().lower()
    if raw in MODES:
        return raw
    print(f"BEAR_NULL_PART_ID {raw!r} is not one of {', '.join(MODES)}: using 'on'", file=sys.stderr, flush=True)
    return "on"


def name_part(photo_path, s1, vehicle):
    """The part description. The call log records this call as null_part_id_name."""
    return ask_name(photo_path, s1, vehicle, "null_part_id_name")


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
            desc = name_part(photo_path, s1, vehicle)
            tr.update(car=car, described_as=desc)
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
            if len(kept) < MIN_KEPT:
                extra = []
                if photo_path:
                    extra, tr["photo_search"], raw_photo_found = photo_search(
                        photo_path, car, desc, {_id(it) for it in items}, vehicle)
                kept += extra
                tr["ladder"] = "photo" if extra else "few"
                if not kept:
                    return _finish_fallback(
                        tr, "no listing for this car is this kind of part", photo_path, raw_photo_found, vehicle, spent)
            item, pinfo = pick_and_price.pick_listing(kept, "", vehicle, title_tag="null_part_id_title")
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


def look_alike_line(title, s, img):
    """A look-alike written like any other line (its title in the layout for its kind of part, or the car as
    typed - name when the kind call failed; price on BEAR's x.99 rule), shaded orange."""
    price = f"{pick_and_price.sell_price(s['price']):.2f}" if (s.get("price") or 0) > 0 else ""
    return f"{LOOK_ALIKE}{title} | {price} | {s.get('category', '')} | {s.get('url', '')} | {img}"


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
    model = build_lines.start_model()
    try:
        names = build_lines.clean_names(hint_rows, model, tag="null_part_id_clean_names") if hint_rows else {}
    except build_lines.NamesFailed as e:   # never a raw eBay title, never lose the whole run
        print(f"Look-alikes left out: {e}", file=sys.stderr, flush=True)
        names = None
    try:
        kinds = build_lines.part_kinds(hint_rows, names, model, tag="null_part_id_part_kinds") if hint_rows and names else {}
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
    subprocess.run([sys.executable, str(c.ROOT / "run_steps/write_spreadsheet.py"),
                    str(run / "results_sheet.txt"), str(run / "results.xlsx")],
                   capture_output=True, text=True, check=True)
    return n_hints


def _today_cell(img, a2_by_img, a3_by_img, part_names, entry):
    """(answer, price, link, cost) for today's system on one null part."""
    nn = entry.get("no_number") if isinstance(entry.get("no_number"), dict) else {}
    cost = float(nn.get("cost_usd") or 0.0)
    a2 = a2_by_img.get(img)
    a3 = a3_by_img.get(img)
    if a2 and a2[1] != "FAILED":
        name = part_names.get(img) or a2[2]
        price = a3[1] if a3 else a2[-2]
        link = a3[3] if a3 else a2[-1]
        return name, price, link, cost
    if nn.get("error"):
        return f"error: {nn['error']}", "", "", cost
    if nn.get("not_sure"):
        return f"fallback: {nn['not_sure']}", "", "", cost
    why = a2[3] if a2 and len(a2) > 3 else "unpriced"
    return f"FAILED: {why}", "", "", cost


def build_test_tab(run_dir, a2_rows, a3_lines, part_names, trace):
    """Build null_part_id_test.json (one row per null part) for the 'Null part ID test' sheet tab.
    part_names: {photo: the part name on its finished line} (a null part priced today has no part number,
    so its name is all of its line's part info after the car)."""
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
        t_ans, t_price, t_link, t_cost = _today_cell(img, a2_by_img, a3_by_img, part_names, entry)
        np_cost = float(np.get("cost_usd") or 0.0)
        if np.get("outcome") == "priced" and isinstance(np.get("listing"), dict):
            lst = np["listing"]
            raw_clean = cleaned.get(f"np{k}")
            np_ans = build_lines.no_number_name(raw_clean) if raw_clean else (lst.get("title") or "")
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
