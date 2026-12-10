"""No-number pricing: price a part that has no part number.

Runs for a photo the number steps could not price: the photo read read no real part number at all (a door
handle, a towing eye, a badge), or every number it read was rejected (not on eBay, or it failed the
checks in the eBay check and pick and price: a maker's name, Jev's "no", the photo check, the part-type check).
A part whose own number can't be found is treated exactly like a part with no number.

How it prices, using what BEAR already has (pilot 2026-11-17 on 17 part photos):
  1. what the part is: the photo read's own part_description (already paid for; right on about 29 of 33
     no-number photos), or a naming model if BEAR_NO_NUMBER_NAMER names one (about 0.14p a part)
  2. the side: a yard marker the photo read read off the part (NF, OF, NR, OR, NS, OS ...), for the name only
  3. eBay UK text search for "<make> <model> <part>": the car comes from the channel, so every
     listing is already for this car. Photo-similarity search was tried and lost: it found parts
     that look alike off other cars (1 of 17 right).
  4. titles that don't name the part are dropped (free), then Jev, looking at the photo, vetoes listings that are not this kind of part (or are a pair, set or
     bigger assembly). Side and car are NOT judged: the owner's rule is that a door handle is a door
     handle when the car is the same.
  5. at least MIN_KEPT listings left: BEAR's own price rule (used first, most common x.99 price,
     floor 19.99) and the listing it came from is the link in the sheet.
  6. fewer than MIN_KEPT: eBay's search by photo, keeping only listings whose
     title names this car and that Jev, looking at the photo, says are the same kind of part. Whatever
     the two searches kept together is priced, even 1 or 2 listings. Nothing kept at all: the row stays
     FAILED with the eBay look-alike hints under it, as before.
Cost: about 0.03p a part (one Jev call with the photo, one Jev best-title call), plus one more Jev call
with the photo when the search by photo is needed. eBay calls are free.

On unless BEAR_NO_NUMBER=off (.env).

Which listing names this part and fits this car is match_the_part.py, shared with null part ID.
Jev's "same kind of part?" question below is this step's own.
"""
import os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import ebay_and_ai as c, pick_and_price, jev_client as j, possible_matches  # noqa: E402
from match_the_part import (  # noqa: E402
    CAP, KEEP_FROM, MIN_KEPT, SIDES, _id, _photo_b64, car_words, fits_car, judged_listings, marks,
    name_part as ask_name, names_car, names_part, part_queries, search, side_marker,
)


def enabled():
    """On unless BEAR_NO_NUMBER=off."""
    return (os.environ.get("BEAR_NO_NUMBER") or "on").strip().lower() not in ("0", "off", "no", "false")


def name_part(photo_path, s1, vehicle):
    """(part description, side). The call log records this call as no_number_name."""
    return ask_name(photo_path, s1, vehicle, "no_number_name")


def photo_search(photo_path, car, desc, skip, vehicle=""):
    """Step 6: eBay's search by photo, only listings naming this car (and its generation) that Jev (with
    the photo) says are the same kind of part. skip: listing ids already judged. Returns (kept, trace)."""
    found = possible_matches.search_by_image(photo_path)
    for_car = [it for it in found if names_car(it.get("title"), car) and fits_car(it.get("title"), vehicle)
               and _id(it) not in skip]
    tr = {"found": len(found), "for_this_car": len(for_car)}
    if not for_car:
        return [], tr
    scored = same_kind(photo_path, desc, for_car)
    tr["judged"] = judged_listings(scored)
    kept = [(it, p) for it, p in scored if p >= KEEP_FROM]
    tr["kept"] = len(kept)
    return kept, tr


def same_kind(photo_path, desc, listings):
    """[(listing, yes-probability)]: Jev looks at the photo and each title and says whether the listing
    sells this kind of part as one item. Car and side are not judged (owner's rule)."""
    listings = listings[:CAP]
    state = {"described_as": desc, "listings": {f"L{i+1}": (it.get("title") or "") for i, it in enumerate(listings)}}
    assets = None
    if photo_path:
        state["photo_of_the_part"] = "@part"
        assets = {"@part": {"type": "image", "format": "jpeg", "data_base64": _photo_b64(photo_path)}}
    qs = {f"L{i+1}": {"type": "noul", "instructions": (
        f"photo_of_the_part is one used car part with no part number. Is listing L{i+1} selling the same kind "
        "of part (the same component), as one single item? Which car, which side and front/rear do not "
        "matter. Answer false for a different component, a bigger assembly that only includes it, a small "
        "piece of it, or a pair/set/multiple pieces.")} for i in range(len(listings))}
    r = c.jev(state, qs, tag="no_number_kind", assets=assets)
    return [(it, j.get_value(r, f"L{i+1}")) for i, it in enumerate(listings)]


def price(name, s1, vehicle, photo_path=None):
    """(agent-2 line or None, trace). None = not sure: the caller keeps the FAILED row."""
    tr = {}
    car = car_words(vehicle)
    desc, side = name_part(photo_path, s1, vehicle)
    tr.update(car=car, described_as=desc, side=side)
    if not car or not desc:
        tr["not_sure"] = "car or part unknown"
        return None, tr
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
            extra, tr["photo_search"] = photo_search(photo_path, car, desc, {_id(it) for it in items}, vehicle)
        kept += extra
        tr["ladder"] = "photo" if extra else "few"
        if not kept:
            tr["not_sure"] = "no listing for this car is this kind of part"
            return None, tr
    item, pinfo = pick_and_price.pick_listing(kept, "", vehicle)
    tr["market_titles"] = pinfo.pop("market_titles", [])[:30]
    tr["pick"] = pinfo
    if not item:
        tr["not_sure"] = "no listing picked"
        return None, tr
    s = c.summarize(item)
    title = (s["title"] or "").replace("|", " ")
    return f"{name} |  | {title} | {s['category']} | {pinfo['sell_price']:.2f} | {s['url']}", tr
