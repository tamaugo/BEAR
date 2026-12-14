"""Runs a folder through the /run steps (read, eBay check, pick and price, no-number pricing). Writes one line per photo
(`filename | part_number | title | category | price | url`, category = the eBay category ID of
the listing BEAR picked) for build_lines.py + validator + write_spreadsheet.py, plus the run notes (trace.json).

usage: python3 run_steps/run.py <photo_dir> "<VEHICLE STRING>" <out_dir> [--s1 photo_reads.json]
         (--s1: use these photo reads instead of reading the photos, e.g. a #part-id folder's,
          whose one number per photo is the answer checked on its card)
       python3 run_steps/run.py <photo_dir> "<VEHICLE STRING>" <out_dir> --names-only
         (finish only the names of a run in out_dir that stopped at the names)
"""
import json, sys, threading, concurrent.futures as cf
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import ebay_and_ai as c, read_photos, check_on_ebay, retry_hard_reads, pick_and_price, build_lines, possible_matches
import price_without_number, null_part_id, collect_test_parts

FAIL1 = "FAILED | Agent 1 | Could Not Produce Clear Part Number"
FAIL_NF = "FAILED | Agent 2 | No eBay Listing Found"
FAIL_UN = "FAILED | Agent 2 | eBay Lookup Unavailable"
FAIL_PHOTO = "FAILED | Agent 1 | Photo Could Not Be Opened"      # corrupt or not really an image
FAIL_READ = "FAILED | Agent 1 | Photo Read Unavailable"          # the reading model failed after its retries


def stops_run(e):
    """Errors that would hit every photo, so the run still stops and the bot reports them:
    BEAR's spend cap (BEAR-K02), OpenRouter out of credit (HTTP 402, BEAR-K01), a bad key (401)."""
    return any(t in str(e) for t in ("spend cap reached", "OpenRouter HTTP 402", "OpenRouter HTTP 401"))


def read_failure(path, e):
    """The FAILED reason for a photo whose read raised e: the photo itself, or the reading model."""
    try:
        from PIL import Image
        with Image.open(path) as im:
            im.load()
    except Exception:
        return FAIL_PHOTO
    return FAIL_READ


READ_WORKERS = 40    # photos read at once in read_all
PRICE_WORKERS = 40   # parts priced at once in main


def read_all(photos, read, tick=None, on_read=None):
    """{name: the photo read read} for every photo, read READ_WORKERS at a time. One photo that can't be read (a
    corrupt image, or a model call that fails after all its retries) becomes a FAILED row instead
    of ending the run: returns (reads, {name: (FAILED reason, error text)}). Errors that would hit
    every photo (stops_run), or every photo failing, still stop the run as before.
    When on_read(photo, read_data) is given, it is called as soon as each photo's read succeeds so
    later steps can start without waiting for the rest of the folder to finish reading."""
    errors = {}

    def one(p):
        try:
            with c.log_as(step="photo read", photo=p.name):
                res = read(p)
            if on_read:
                on_read(p, res)
            return res
        except Exception as e:
            if stops_run(e):
                raise
            errors[p.name] = (read_failure(p, e), e)
            return None
        finally:
            if tick:
                tick()
    with cf.ThreadPoolExecutor(READ_WORKERS) as ex:
        reads = dict(zip([p.name for p in photos], ex.map(one, photos)))
    # The reading model failed on some photos (a busy spell): give each one more try at the end.
    for p in [p for p in photos if errors.get(p.name, ("",))[0] == FAIL_READ]:
        try:
            with c.log_as(step="photo read", photo=p.name):
                reads[p.name] = read(p)
            del errors[p.name]
            if on_read:
                on_read(p, reads[p.name])
        except Exception as e:
            if stops_run(e):
                raise
            errors[p.name] = (FAIL_READ, e)
    if errors and len(errors) == len(photos) and any(why != FAIL_PHOTO for why, _ in errors.values()):
        raise next(iter(errors.values()))[1]   # nothing was read at all: an outage, not a photo
    reads = {k: v for k, v in reads.items() if k not in errors}   # the photo read.json holds real reads only
    return reads, {k: (why, f"{type(e).__name__}: {str(e)[:200]}") for k, (why, e) in errors.items()}


FAIL_JEV = "FAILED | Agent 2 | Jev Unavailable"
FAIL_MODEL = "FAILED | Agent 2 | Model Unavailable"        # an OpenRouter chat call (the photo check)
FAIL_MONEY = "FAILED | Agent 2 | Spend Limit Reached"      # BEAR's cap or OpenRouter credit (K02 / K01)
FAIL_ERR = "FAILED | Agent 2 | Unexpected Error"


def fail_cause(e):
    """The FAILED row for a part whose pricing raised e: the service that really failed."""
    text = str(e)
    if "spend cap reached" in text or "OpenRouter HTTP 402" in text:
        return FAIL_MONEY
    if isinstance(e, c.JevFailed):
        return FAIL_JEV
    if "OpenRouter" in text:
        return FAIL_MODEL
    if "eBay" in text or isinstance(e, c.NETWORK_ERRORS):
        return FAIL_UN
    return FAIL_ERR


def no_match_fail(s1):
    """A clearly-read primary number that no UK seller lists (or only lists as a different
    component) is an eBay miss, not a reading failure - tell the operator which it was."""
    clear = [x for x in s1.get("candidates") or [] if x.get("role") == "primary"
             and x.get("legibility") == "clear" and len(c.norm(x.get("text") or "")) >= 7]
    return FAIL_NF if clear else FAIL1


NO_NUMBER_LEFT = (FAIL1, FAIL_NF)   # rows no-number pricing may price; eBay down / a model down stay as they are


def process(name, s1, vehicle, make, photo_path=None):
    """The eBay check and pick and price on one photo's read. When no number survives the checks (none read,
    none on eBay, or all rejected), the photo is a null part:
      BEAR_NULL_PART_ID=on    (default) null part ID fills the main tab and no-number pricing does not run
      BEAR_NULL_PART_ID=off   no-number pricing runs (unless BEAR_NO_NUMBER=off)
      BEAR_NULL_PART_ID=test  no-number pricing fills the main tab and null part ID also runs
                              for the 'Null part ID test' tab
    Rows that failed because a service was down are not null parts and keep their error."""
    with c.log_as(photo=name, step="pick and price"):   # the other steps inside set their own step
        line, tr = process_number(name, s1, vehicle, make, photo_path)
        if not (line.endswith(NO_NUMBER_LEFT) and s1):
            return line, tr
        mode = null_part_id.mode()
        if mode == "on":
            with c.log_as(step="null part ID"):
                res = null_part_id.identify(name, s1, vehicle, photo_path,
                                            fail_cause=fail_cause, stops_run=stops_run)
            res["mode"] = "on"
            tr["null_part_id"] = res
            if res["outcome"] == "priced":
                tr["market_titles"] = res.get("market_titles") or []
                return res["line"], tr
            if res["outcome"] == "error" and res.get("fail_line"):
                return f"{name} | {res['fail_line']}", tr
            return line, tr

        today_line = line
        if price_without_number.enabled():
            tr["to_stage4"] = True
            with c.track_spend() as today_spent, c.log_as(step="no-number pricing"):
                try:
                    priced, tr["no_number"] = price_without_number.price(name, s1, vehicle, photo_path)
                except Exception as e:   # eBay or Jev failing here keeps today's row; a spend stop still stops
                    if stops_run(e):
                        raise
                    priced, tr["no_number"] = None, {"error": f"{type(e).__name__}: {str(e)[:200]}"}
            tr["no_number"]["cost_usd"] = round(today_spent[0], 6)
            if priced:
                tr["market_titles"] = tr["no_number"].pop("market_titles", [])
                today_line = priced
        if mode == "test":
            with c.log_as(step="null part ID", why="test: beside no-number pricing"):
                res = null_part_id.identify(
                    name, s1, vehicle, photo_path, fail_cause=fail_cause, stops_run=stops_run)
            res["mode"] = "test"
            tr["null_part_id"] = res
        return today_line, tr


def process_number(name, s1, vehicle, make, photo_path=None):
    tr = {"s1": s1}
    if not s1 or not s1.get("candidates"):
        return f"{name} | {FAIL1}", tr
    brands = check_on_ebay.brand_readings(s1)
    if brands:
        tr["brand_dropped"] = brands
    with c.log_as(step="eBay check"):
        verified = check_on_ebay.verify(s1, make)
    tr["verified"] = [{"text": v["text"], "n": len(v["listings"]), "make": v["make_hits"],
                       "err": v.get("error")} for v in verified]
    if verified and all(v.get("error") for v in verified):
        return f"{name} | {FAIL_UN}", tr
    ebay_errors = [f"{v['text']}: {v['error']}" for v in verified if v.get("error")]
    live = pick_and_price.drop_substring_readings(verified)
    # Rescue unless a PRIMARY-role reading is strongly listed. Secondary junk like "10 10 3"
    # (150 substring hits) must not suppress the rescue (IMG_3931, pt2).
    if not any(len(v["listings"]) >= retry_hard_reads.STRONG and v["cand"].get("role") == "primary" for v in live):
        # hard read: try confusable-character / revision-suffix rescues
        with c.log_as(step="hard-read retry"):
            rescued = retry_hard_reads.rescue(s1, make, ebay_errors)
        tr["rescued"] = [{"text": v["text"], "n": len(v["listings"]), "from": v["cand"].get("read_as"),
                          "how": v["cand"].get("rescue")} for v in rescued]
        live = pick_and_price.drop_substring_readings(live + rescued)
    raw_reads = [x.get("text") for x in s1.get("candidates") or [] if x.get("role") in ("primary", "unclear")] + \
                [a for x in s1.get("candidates") or [] if x.get("role") in ("primary", "unclear") for a in x.get("alt_readings") or []]
    raw_reads = [r for r in raw_reads if r]
    if not live and photo_path and raw_reads:
        with c.log_as(why="search by photo: no reading is on eBay"):
            st, tok = possible_matches.corroborate(photo_path, "", raw_reads)
            tr["image_corroboration"] = (st, tok)
            if st == "better":
                items, err = check_on_ebay.ebay_for(tok)
                if items:
                    live = [{"text": tok, "cand": {"role": "primary", "rescue": "image-corroborated"},
                             "listings": items, "make_hits": 0}]
    if not live:
        if ebay_errors:   # a search that failed might have found it: say eBay, not "no listing"
            tr["ebay_errors"] = ebay_errors[:20]
            return f"{name} | {FAIL_UN}", tr
        return f"{name} | {no_match_fail(s1)}", tr
    chosen, info = pick_and_price.choose_number(s1, live, vehicle)
    tr["choose"] = {"text": chosen["text"], **info}
    weak = len(chosen["listings"]) < retry_hard_reads.STRONG or chosen["cand"].get("rescue")
    if info.get("method") == "jev" and (info.get("confidence") or 0) < 0.5:
        prim = [v for v in live if v["cand"].get("role") == "primary" and not v["cand"].get("rescue")]
        if not (len(prim) == 1 and prim[0] is chosen):
            weak = True  # low confidence: see if the photo search knows a better number
    if weak and photo_path:
        with c.log_as(why="search by photo: the chosen number is weak"):
            st, tok = possible_matches.corroborate(photo_path, chosen["text"], raw_reads)
        tr["image_corroboration"] = (st, tok)
        if st == "better" and c.norm(tok) not in {c.norm(v["text"]) for v in live}:
            items, err = check_on_ebay.ebay_for(tok)
            if items:
                alt = {"text": tok, "cand": {"role": "primary", "rescue": "image-corroborated"},
                       "listings": items, "make_hits": 0}
                live = [alt] + live
                chosen = alt
                info = {"method": "image-corroborated", "probs": {"R1": 1.0}}
                tr["choose"] = {"text": tok, **info}
    # Every number BEAR might use passes every check, whichever way it was chosen:
    # the part-type check (Jev, text), the photo check (gemini-3.5-flash with the photo) and Jev's
    # listing check, whose "no" is final. The first of the top 3 numbers to pass all three is used.
    ranked = sorted(live, key=lambda v: -(info.get("probs") or {}).get(f"R{live.index(v)+1}", 1 if v is chosen else 0))
    tr["gate"], tr["type_check"], tr["veto_all"] = {"tried": []}, [], []
    for v in ranked[:3]:
        got = check_number(s1, v, vehicle, photo_path, tr)
        if got:
            break
    else:
        return f"{name} | {no_match_fail(s1)}", tr
    chosen, item, pinfo = got
    tr["choose"]["text"] = chosen["text"]
    if tr["choose"].get("method") == "image-corroborated" and chosen["cand"].get("rescue") != "image-corroborated":
        tr["choose"]["method"] = "ranked-fallback"
    out_number = chosen["cand"].get("read_as") if chosen["cand"].get("rescue") == "suffix-family" else chosen["text"]
    s = c.summarize(item)
    title = (s["title"] or "").replace("|", " ")
    # Operator-rule sell price (x.99, floor 19.99) computed here so Agent 3's own
    # round-up rule is a no-op on it (x.99 stays x.99).
    price = f"{pinfo['sell_price']:.2f}"
    return f"{name} | {out_number} | {title} | {s['category']} | {price} | {s['url']}", tr


def check_number(s1, v, vehicle, photo_path, tr):
    """One number through the checks, run at the same time and judged in order (part-type check,
    photo check, listing check). (number, listing, pick info) when it passes all of them, else None.
    What each check said goes in the run notes."""
    jobs = [
        lambda: pick_and_price.type_check(s1, v["listings"], vehicle),
        (lambda: retry_hard_reads.visual_gate(str(photo_path), v)) if photo_path else (lambda: True),
        lambda: pick_and_price.listing_match(s1, v["listings"], vehicle),
    ]
    (ok_type, info), ok_gate, scored = c.all_at_once(lambda fn: fn(), jobs, workers=3)
    tr["type_check"].append({"text": v["text"], **info})
    if not ok_type:
        return None
    if photo_path:
        tr["gate"]["tried"].append((v["text"], ok_gate))
        if not ok_gate:
            return None
    tr["scored"] = [((it.get("legacyItemId") or it.get("itemId")), round(p, 2), it.get("title"),
                     it["price"]["value"], it.get("condition")) for it, p in scored]
    item, pinfo = pick_and_price.pick_listing(scored, v["text"], vehicle)
    tr["market_titles"] = pinfo.pop("market_titles", [])[:30]
    tr["pick"] = pinfo
    if not item:
        tr["veto_all"].append(v["text"])
        return None
    return v, item, pinfo


def progress(label, total):
    """Thread-safe `label n/total` counter on stderr, so long jobs visibly move."""
    lock, done = threading.Lock(), [0]

    def tick(*_):
        with lock:
            done[0] += 1
            end = "\n" if done[0] >= total else ""
            print(f"\r{label} {done[0]}/{total}", end=end, file=sys.stderr, flush=True)
    return tick


def main():
    photo_dir, vehicle, out_dir = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
    make = vehicle.split()[0]
    s1_cache = sys.argv[sys.argv.index("--s1") + 1] if "--s1" in sys.argv else None
    out_dir.mkdir(parents=True, exist_ok=True)
    c.prune_ebay_cache()
    spend0 = c.total_spend()
    photos = sorted(p for p in photo_dir.iterdir() if p.suffix.lower() in c.PHOTO_EXT)
    if "--names-only" in sys.argv:
        return finish(out_dir, photo_dir, vehicle, spend0, len(photos))
    print(f"{len(photos)} photos to price. This takes a few minutes for a big job.", file=sys.stderr, flush=True)
    S1 = json.loads(Path(s1_cache).read_text()) if s1_cache else {}
    rest = photos
    lines, trace, futs = {}, {}, {}
    futs_lock = threading.Lock()
    tick_price = progress("Pricing on eBay", len(rest))
    with cf.ThreadPoolExecutor(PRICE_WORKERS) as ex:
        def submit_price(p, read_data):
            fut = ex.submit(process, p.name, read_data, vehicle, make, p)
            fut.add_done_callback(tick_price)
            with futs_lock:
                futs[fut] = p.name

        if not s1_cache:
            reads, unread = read_all(rest, lambda p: read_photos.read_photo_cached(p, vehicle),
                                     progress("Reading part numbers", len(rest)), on_read=submit_price)
            S1.update(reads)
        else:
            unread = {}
        (out_dir / "stage1.json").write_text(json.dumps(S1, indent=1))
        for name, (why, err) in unread.items():
            lines[name], trace[name] = f"{name} | {why}", {"error": err}
        if s1_cache:
            for p in rest:
                submit_price(p, S1.get(p.name))
        for f in list(futs):
            try:
                lines[futs[f]], trace[futs[f]] = f.result()
            except Exception as e:
                lines[futs[f]] = f"{futs[f]} | {fail_cause(e)}"
                trace[futs[f]] = {"error": f"{type(e).__name__}: {str(e)[:200]}"}
    ordered = [lines[p.name] for p in photos]
    (out_dir / "agent2_results.md").write_text("\n".join(ordered) + "\n")
    (out_dir / "trace.json").write_text(json.dumps(trace, indent=1, default=str))
    finish(out_dir, photo_dir, vehicle, spend0, len(photos))


def finish(out_dir, photo_dir, vehicle, spend0, n):
    """Names, results.xlsx and fallback look-alikes."""
    print("Building results.xlsx ...", file=sys.stderr, flush=True)
    try:
        with c.log_as(step="building the lines"):
            print(build_lines.main(out_dir, vehicle))
    except build_lines.Stop as e:
        build_lines.stop_exit(e)
    if null_part_id.mode() == "on":
        print("Adding fallback look-alikes for unpriced null parts ...", file=sys.stderr, flush=True)
        try:
            with c.log_as(step="possible matches"):
                added = null_part_id.apply_fallbacks(out_dir, vehicle)
            if added:
                print(f"Added {added} fallback look-alike lines (shaded, check by eye) in results.xlsx")
        except Exception as e:
            print(f"(fallback look-alikes skipped: {type(e).__name__})")
    else:
        print("Looking for possible matches for unpriced photos ...", file=sys.stderr, flush=True)
        try:
            with c.log_as(step="possible matches"):
                added = possible_matches.main(out_dir, photo_dir, vehicle)
            if added:
                print(f"Added {added} look-alike lines (shaded, check by eye) in place of unpriced photos in results.xlsx")
        except Exception as e:  # hints are a convenience; never fail the run over them
            print(f"(image hints skipped: {type(e).__name__})")
    try:   # the part number test set: free, and never worth failing a run over
        added = collect_test_parts.collect(out_dir, photo_dir, vehicle)
        if added:
            print(f"Added {added} parts to the part number test set ({len(collect_test_parts.read_parts())} so far)")
    except Exception as e:
        print(f"(part number test set skipped: {type(e).__name__})")
    cost = c.total_spend() - spend0
    print(f"\nrun cost ${cost:.4f} for {n} parts (${cost/max(1,n):.5f}/part); total spend ${c.total_spend():.4f}")


if __name__ == "__main__":
    main()
