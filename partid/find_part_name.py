#!/usr/bin/env python3
"""#part-id's part naming: finds the part's name for every photo and looks up changed names on eBay UK.

- Numbered part: searches eBay UK for the part number, cleans the top listing title with the name model,
  and falls back to null part ID if nobody lists that number.
- Null part (no usable number: none read, marked 🚫, or every reading rejected): runs
  run_steps/null_part_id.py untouched with the folder's car, behind BEAR_PARTID_NULL_PART_ID (default 'on',
  independent of /run's BEAR_NULL_PART_ID). When sure, returns null part ID's answer (name, price, listing
  link); when not sure, returns the fallback (up to 3 eBay search-by-photo look-alikes).
- Changed/typed name: searches eBay UK for the folder's car plus the typed name and returns the top
  listing, eBay category and price.

Model calls go to #part-id's call log (BEAR_SPEND_LEDGER = <storage>/part-id/spend.jsonl) under tags
('partid_name', 'null_part_id_*') that do not start with 'partid:', so discordbot/upkeep.py counts their
cost in #part-id spend without inflating the #part-id photo count.

BEAR_SIM set (test mode): made-up answers, no network call, no credit.

usage:
  python3 partid/find_part_name.py number <photo> <vehicle> <part_number> [read_json_file]
  python3 partid/find_part_name.py null <photo> <vehicle> [read_json_file]
  python3 partid/find_part_name.py lookup <vehicle> <typed_name>
"""
import json, os, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "run_steps"))

NAME_TAG = "partid_name"


def null_part_id_enabled():
    """BEAR_PARTID_NULL_PART_ID: 'on' (default) or 'off', independent of /run's BEAR_NULL_PART_ID."""
    raw = (os.environ.get("BEAR_PARTID_NULL_PART_ID") or "on").strip().lower()
    return raw not in ("off", "0", "false", "no")


def _listing_dict(summary, sell_price=None):
    price = summary.get("price")
    if sell_price is None and (price or 0) > 0:
        import pick_and_price
        sell_price = pick_and_price.sell_price(price)
    return {
        "title": (summary.get("title") or "").replace("|", " "),
        "price": price,
        "sell_price": sell_price,
        "category": summary.get("category") or "",
        "url": summary.get("url") or "",
    }


def _pick_best_listing(items):
    """Best listing summary and up to 10 market titles from raw eBay items (used with price first)."""
    if not items:
        return None, []
    import ebay_and_ai as c
    summaries = [c.summarize(it) for it in items]
    used = [s for s in summaries if "USED" in str(s.get("cond") or "").upper() and (s.get("price") or 0) > 0]
    priced = [s for s in summaries if (s.get("price") or 0) > 0]
    best = (used or priced or summaries)[0]
    titles = [s["title"] for s in summaries if s.get("title")][:10]
    return best, titles


def _clean_title(title, part_number="", market_titles=None):
    """Turn an eBay listing title into a short part name with the name model (tag=NAME_TAG)."""
    import build_lines
    try:
        cleaned = build_lines.clean_names(
            {"p1": ["photo.jpg", part_number, title]},
            build_lines.start_model(),
            others={"p1": market_titles} if market_titles else None,
            tag=NAME_TAG,
        )
        name = (cleaned.get("p1") or "").strip()
        if name:
            return name
    except Exception:
        pass
    return " ".join(str(title or "").split())[:80] or None


def find_for_number(photo_path, vehicle, part_number, read_dict=None):
    """Find a clean part name from the part number's eBay UK listings, falling back to null part ID."""
    if os.environ.get("BEAR_SIM"):
        return {
            "source": "number",
            "name": "Rear Wiper Motor",
            "listing": {
                "title": f"(test mode) Rear Wiper Motor {part_number}",
                "price": 29.99,
                "sell_price": 29.99,
                "category": "33645",
                "url": "https://www.ebay.co.uk/itm/100000000010",
            },
            "fallback_matches": None,
            "error": None,
        }
    import check_on_ebay
    import ebay_and_ai as c

    target = c.norm(part_number or "")
    items = []
    for q in check_on_ebay.query_variants(part_number):
        found = c.ebay_search_raw(q, limit=20)
        matched = [it for it in found if target and target in c.norm(it.get("title") or "")]
        if matched:
            items = matched
            break
        if found and not items:
            items = found
    if not items:
        return find_for_null(photo_path, vehicle, read_dict)
    best, titles = _pick_best_listing(items)
    listing = _listing_dict(best)
    name = _clean_title(listing["title"], part_number, titles)
    return {
        "source": "number",
        "name": name,
        "listing": listing,
        "fallback_matches": None,
        "error": None,
    }


def find_for_null(photo_path, vehicle, read_dict=None):
    """Identify a null part using run_steps/null_part_id.py untouched, behind BEAR_PARTID_NULL_PART_ID."""
    desc = (read_dict or {}).get("part_description") or None
    if not null_part_id_enabled():
        return {
            "source": "off",
            "name": desc,
            "listing": None,
            "fallback_matches": None,
            "error": None,
        }
    if os.environ.get("BEAR_SIM"):
        return {
            "source": "null_part_id",
            "name": "Door Mirror",
            "listing": {
                "title": f"(test mode) {vehicle} Door Mirror".strip(),
                "price": 34.99,
                "sell_price": 34.99,
                "category": "33649",
                "url": "https://www.ebay.co.uk/itm/100000000020",
            },
            "fallback_matches": None,
            "error": None,
        }
    import null_part_id

    photo = Path(photo_path) if photo_path else None
    res = null_part_id.identify(photo.name if photo else "photo.jpg", read_dict or {}, vehicle, photo_path=photo)
    outcome = res.get("outcome")
    if outcome == "priced" and isinstance(res.get("listing"), dict):
        lst = res["listing"]
        title = (res.get("pick") or {}).get("photo_name") or lst.get("title")
        name = _clean_title(title or "", "", res.get("market_titles") or None)
        return {
            "source": "null_part_id",
            "name": name or res.get("described_as") or desc,
            "listing": {
                "title": lst.get("title") or "",
                "price": lst.get("price"),
                "sell_price": lst.get("sell_price"),
                "category": lst.get("category") or "",
                "url": lst.get("url") or "",
            },
            "fallback_matches": None,
            "error": None,
        }
    if outcome == "fallback":
        return {
            "source": "null_part_id_fallback",
            "name": res.get("described_as") or desc,
            "listing": None,
            "fallback_matches": res.get("fallback_listings") or [],
            "reason": res.get("reason") or "not sure",
            "error": None,
        }
    return {
        "source": "null_part_id_error",
        "name": desc,
        "listing": None,
        "fallback_matches": None,
        "error": res.get("error") or res.get("reason") or "null part ID error",
    }


def lookup_typed_name(vehicle, typed_name):
    """Look up a user-changed part name on eBay UK with the folder's car."""
    typed_name = " ".join(str(typed_name or "").split())
    if os.environ.get("BEAR_SIM"):
        return {
            "source": "typed",
            "name": typed_name,
            "listing": {
                "title": f"(test mode) {vehicle} {typed_name}".strip(),
                "price": 24.99,
                "sell_price": 24.99,
                "category": "33645",
                "url": "https://www.ebay.co.uk/itm/100000000030",
            },
            "error": None,
        }
    import ebay_and_ai as c
    import null_part_id

    car = null_part_id.car_words(vehicle)
    items = null_part_id.search(car, typed_name, vehicle)[0] if car else []
    if not items:
        items = c.ebay_search_raw(f"{vehicle} {typed_name}".strip(), limit=20)
    best, _ = _pick_best_listing(items)
    return {
        "source": "typed",
        "name": typed_name,
        "listing": _listing_dict(best) if best else None,
        "error": None,
    }


def _load_read(path):
    if not path:
        return {}
    try:
        data = json.loads(Path(path).read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


if __name__ == "__main__":
    started = time.time()
    args = sys.argv[1:]
    if not args:
        sys.exit(__doc__.split("usage:")[1])
    mode = args[0]
    if mode == "number" and len(args) in (4, 5):
        out = find_for_number(args[1], args[2], args[3], _load_read(args[4] if len(args) == 5 else None))
    elif mode == "null" and len(args) in (3, 4):
        out = find_for_null(args[1], args[2], _load_read(args[3] if len(args) == 4 else None))
    elif mode == "lookup" and len(args) == 3:
        out = lookup_typed_name(args[1], args[2])
    else:
        sys.exit(__doc__.split("usage:")[1])
    out["seconds"] = round(time.time() - started, 1)
    print(json.dumps(out))
