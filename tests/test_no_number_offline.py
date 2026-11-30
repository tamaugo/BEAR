#!/usr/bin/env python3
"""Offline checks for no-number pricing, parts with no part number (run_steps/price_without_number.py). No network, no cost:
eBay, Jev and the photo search are faked.

Owner's rules (2026-11-17): a part with no number is priced from eBay listings of the same kind of part
for the channel's car; which side or position the listing is for does not matter ("a door handle is a
door handle"); the side the yard wrote on the part goes first in the name ("Near Side Front Door Handle");
the listing the price came from is the link. Owner, 28 Nov 2026: a part whose numbers were all rejected
is treated the same way, and when the text search keeps fewer than 3 listings, eBay's search by photo
(this car, same kind of part) adds to them and even 1 or 2 checked listings are priced; nothing kept at
all = the FAILED row stays, as before.

usage: python3 tests/test_no_number_offline.py
"""
import json, os, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="bear-nonum-test-"))
os.environ["BEAR_SPEND_LEDGER"] = str(TMP / "spend.jsonl")   # never the real cost log
sys.path.insert(0, str(ROOT / "run_steps"))
sys.path.insert(0, str(ROOT / "run_steps"))
import ebay_and_ai as c  # noqa: E402
import price_without_number as s4  # noqa: E402
import run as R  # noqa: E402
import build_lines as a  # noqa: E402
import jev_client  # noqa: E402
from final_check import run_validator  # noqa: E402

V = "MAZDA 6 MK2 2008 SEDAN 2.5 PETROL"
FAILS = []


def check(what, got, want):
    if got != want:
        FAILS.append(f"{what}: got {got!r}, want {want!r}")


def item(n, title, price, used=True):
    return {"itemId": f"v1|{n}|0", "legacyItemId": str(n), "title": title, "price": {"value": str(price)},
            "condition": "Used" if used else "New", "itemWebUrl": f"https://www.ebay.co.uk/itm/{n}?x=1",
            "leafCategoryIds": ["33716"]}


LISTINGS = [item(1, "MAZDA 6 GH 2008 FRONT LEFT EXTERIOR DOOR HANDLE", 24.0),
            item(2, "Mazda 6 2010 rear right outer door handle", 24.5),
            item(3, "MAZDA 6 MK2 DOOR HANDLE OSF BLACK", 23.9),
            item(4, "MAZDA 6 PAIR OF FRONT DOOR HANDLES", 45.0),        # a pair: Jev says no
            item(5, "MAZDA 6 FRONT DOOR LOCK ACTUATOR", 35.0),          # a different part: Jev says no
            item(6, "Mazda 6 exterior door handle 2009", 12.0),
            item(7, "MAZDA MX5 MK2 EXTERIOR DOOR HANDLE", 15.0),             # another model: dropped, free
            item(8, "MAZDA 6 MK3 GJ 2014 EXTERIOR DOOR HANDLE", 30.0)]       # another generation: dropped


def fake_jev(state, qs, tag="", assets=None):
    """Listing check: yes for a single door handle. Best title: the first one."""
    fake_jev.calls.append((tag, assets is not None))
    if "title" in qs:
        return {"answers": {"title": {"type": "choice", "choice": "T1", "confidence": 0.9}}}
    ans = {}
    for k in qs:
        t = state["listings"][k].upper()
        ans[k] = {"type": "noul", "noul": 0.9 if "HANDLE" in t and "PAIR" not in t and "HANDLES" not in t else 0.05}
    return {"answers": ans}


fake_jev.calls = []


def fake_search(q, limit=200, **k):
    fake_search.queries.append(q)
    return LISTINGS if "door handle" in q.lower() else []


fake_search.queries = []


def unit_checks():
    check("side NF", s4.side_marker({"candidates": [{"text": "NF"}]}), "NSF")
    check("side OR", s4.side_marker({"candidates": [{"text": "O R"}]}), "OSR")
    check("side NS", s4.side_marker({"candidates": [{"text": "NS"}, {"text": "NF"}]}), "NS")
    check("no side", s4.side_marker({"candidates": [{"text": "GS1D"}]}), None)
    check("car", s4.car_words("MAZDA CX-5 MK1 2014 2.2 DIESEL"), "MAZDA CX-5")
    check("car slash", s4.car_words("MITSUBISHI SHOGUN/PAJERO GLS 1998 2.8 DIESEL"), "MITSUBISHI SHOGUN")
    check("car two-word make", s4.car_words("LAND ROVER DISCOVERY 3 2006"), "LAND ROVER DISCOVERY")
    check("car unknown", s4.car_words("UNKNOWN VEHICLE"), None)
    check("queries", s4.part_queries("exterior door handle assembly with lock mechanism"),
          ["exterior door handle", "door handle", "exterior door"])
    check("queries try the start too", s4.part_queries("crankshaft pulley harmonic balancer")[-1], "crankshaft pulley")
    check("queries drop car words", s4.part_queries("Mazda CX-5 MK1 climate control panel unit", "MAZDA CX-5"),
          ["climate control panel", "control panel", "climate control"])
    check("queries alternatives", s4.part_queries("fuel injector leak off return pipe / fuel rail feed pipe")[0],
          "fuel injector leak off return")
    check("title names the part", s4.names_part("FORD S-MAX CAMSHAFT PULLEY QXWA", "engine timing belt camshaft pulley"), True)
    check("an engine is not a pulley", s4.names_part("Ford S-Max 2.0 TDCi Reconditioned Engine", "engine timing belt camshaft pulley"), False)
    check("plural", s4.names_part("MAZDA CX-5 TOW HOOKS", "towing eye hook"), True)
    check("name, side first", a.no_number_name("Rear Door Handle", "NSF"), "Near Side Front Door Handle")
    check("name, no side", a.no_number_name("Towing Eye", None), "Towing Eye")
    check("name, only position words", a.no_number_name("Front", "OS"), "Off Side Front")
    check("other generation", s4.fits_car("FORD FOCUS MK2 05-12 ACCELERATOR PEDAL", "FORD FOCUS MK3 2012 HATCHBACK 1.6 DIESEL"), False)
    check("same generation", s4.fits_car("Ford Focus Mk3 Front Door Lock Latch", "FORD FOCUS MK3 2012 HATCHBACK 1.6 DIESEL"), True)
    check("both generations", s4.fits_car("Ford Focus Mk2 Mk3 handle", "FORD FOCUS MK3 2012 HATCHBACK 1.6 DIESEL"), True)
    check("roman generation", s4.fits_car("FORD FOCUS MK III mirror trim", "FORD FOCUS MK3 2012"), True)
    check("years outside", s4.fits_car("FORD FOCUS 03-07 DOOR PULL HANDLE", "FORD FOCUS MK3 2012"), False)
    check("years inside", s4.fits_car("MK3 FORD FOCUS 2011-2018 WINDOW SWITCH", "FORD FOCUS MK3 2012"), True)
    check("other fuel", s4.fits_car("08-12 MAZDA 6 MK2 2.2 DIESEL THROTTLE BODY", V), False)
    check("other engine size", s4.fits_car("MAZDA 6 MK2 2.0 16V PETROL ENGINE MOUNT", V), False)
    check("same engine", s4.fits_car("Mazda 6 Mk2 2008 Sedan 2.5 Petrol Engine Mount", V), True)
    check("says nothing: fits", s4.fits_car("MAZDA 6 GH FRONT LEFT EXTERIOR DOOR HANDLE", V), True)
    check("part numbers are not years", s4.fits_car("FORD FOCUS 3M51-226A36-AEW handle", "FORD FOCUS MK3 2012"), True)
    check("car named", s4.names_car("2014 Mazda CX5 Front Bumper Bracket", "MAZDA CX-5"), True)
    check("car spelt with a space", s4.names_car("MAZDA CX 5 BRACKET", "MAZDA CX-5"), True)
    check("another car", s4.names_car("Mazda 3 bracket", "MAZDA CX-5"), False)
    check("short model needs the make", s4.names_car("MAZDA 6 GH HANDLE", "MAZDA 6"), True)
    check("short model alone is not enough", s4.names_car("FORD FOCUS 6 PIN PLUG", "MAZDA 6"), False)


def pipeline_checks():
    from PIL import Image
    photo = TMP / "001.jpg"
    Image.new("RGB", (64, 64), (40, 40, 40)).save(photo)
    s1 = {"candidates": [{"text": "NF", "role": "unclear", "legibility": "clear", "alt_readings": []}],
          "part_description": "exterior door handle assembly with lock mechanism", "item_count": 1}
    saved = (c.ebay_search_raw, c.jev, R.possible_matches.corroborate, os.environ.get("BEAR_NO_NUMBER"),
             R.possible_matches.search_by_image)
    c.ebay_search_raw, c.jev = fake_search, fake_jev
    R.possible_matches.corroborate = lambda *a, **k: ("none", None)
    by_photo = []   # what eBay's search by photo finds
    R.possible_matches.search_by_image = lambda *a, **k: list(by_photo)
    try:
        # off: exactly the old FAILED row, no no-number pricing search
        os.environ["BEAR_NO_NUMBER"] = "off"
        line, tr = R.process("001.jpg", s1, V, "MAZDA", photo)
        check("off: FAILED as before", line, f"001.jpg | {R.FAIL1}")
        check("off: no stage 4 search", [q for q in fake_search.queries if "door handle" in q.lower()], [])

        # on by default (owner, 2026-11-28): nothing in .env prices it
        os.environ.pop("BEAR_NO_NUMBER", None)
        check("on by default", s4.enabled(), True)
        os.environ["BEAR_NO_NUMBER"] = "on"
        check("on when set on", s4.enabled(), True)
        line, tr = R.process("001.jpg", s1, V, "MAZDA", photo)
        f = [x.strip() for x in line.split("|")]
        check("priced: blank number", f[1], "")
        # kept: 24.00, 24.50, 23.90, 12.00 (used) -> most common x.99 = 23.99/24.99 tie... see most common
        check("priced: BEAR's price rule", f[4], f"{s4.s3.sell_price(s4.s3.consensus_price([24.0, 24.5, 23.9, 12.0])):.2f}")
        check("priced: link is a kept listing", f[5] in {"https://www.ebay.co.uk/itm/1", "https://www.ebay.co.uk/itm/2",
                                                     "https://www.ebay.co.uk/itm/3", "https://www.ebay.co.uk/itm/6"}, True)
        check("priced: side from the yard marker", tr["no_number"]["side"], "NSF")
        check("priced: search is car + part", fake_search.queries[-1], "MAZDA 6 exterior door handle")
        check("priced: pair and other part vetoed", tr["no_number"]["kept"], 4)
        check("priced: other model and generation never reach Jev", tr["no_number"]["of"], 6)
        check("Jev was shown the photo", ("no_number_kind", True) in fake_jev.calls, True)
        judged = {x[0]: x for x in tr["no_number"].get("judged", [])}   # the run notes say which listings were judged
        check("notes: every judged listing", sorted(judged), ["1", "2", "3", "4", "5", "6"])
        check("notes: title and Jev's yes", judged.get("4", [None])[1:], ["MAZDA 6 PAIR OF FRONT DOOR HANDLES", 0.05])

        check("priced: text search was enough", tr["no_number"]["ladder"], "text")

        # the ladder: the text search keeps only 1 -> the search by photo adds listings naming this car
        LISTINGS[:] = LISTINGS[3:5] + LISTINGS[:1]
        by_photo[:] = [item(20, "MAZDA 6 GH OUTER DOOR HANDLE BLACK", 26.0),
                       item(21, "FORD FOCUS EXTERIOR DOOR HANDLE", 15.0),             # another car: not judged
                       item(22, "MAZDA 6 FRONT BUMPER", 80.0),                        # this car, other part: Jev no
                       item(1, "MAZDA 6 GH 2008 FRONT LEFT EXTERIOR DOOR HANDLE", 24.0)]  # already judged
        fake_jev.calls.clear()
        line, tr = R.process("001.jpg", s1, V, "MAZDA", photo)
        f = [x.strip() for x in line.split("|")]
        check("ladder: photo search used", tr["no_number"]["ladder"], "photo")
        check("ladder: only this car, not already judged", tr["no_number"]["photo_search"]["for_this_car"], 2)
        check("ladder: Jev kept the handle", tr["no_number"]["photo_search"]["kept"], 1)
        check("ladder notes: photo search listings judged", [x[0] for x in tr["no_number"]["photo_search"].get("judged", [])],
              ["20", "22"])
        check("ladder: priced from the 2 checked listings", f[5] in {"https://www.ebay.co.uk/itm/1",
                                                                    "https://www.ebay.co.uk/itm/20"}, True)
        check("ladder: Jev saw the photo both times", fake_jev.calls.count(("no_number_kind", True)), 2)

        # the photo search finds nothing for this car: the 1 checked listing is priced
        by_photo[:] = [item(21, "FORD FOCUS EXTERIOR DOOR HANDLE", 15.0)]
        line, tr = R.process("001.jpg", s1, V, "MAZDA", photo)
        check("few: priced from 1 checked listing", line.split("|")[-1].strip(), "https://www.ebay.co.uk/itm/1")
        check("few: ladder says so", tr["no_number"]["ladder"], "few")

        # nothing anywhere is this kind of part: FAILED row kept
        LISTINGS[:] = LISTINGS[:2]   # the pair and the actuator: Jev says no to both
        line, tr = R.process("001.jpg", s1, V, "MAZDA", photo)
        check("nothing kept: FAILED kept", line, f"001.jpg | {R.FAIL1}")
        check("nothing kept: reason saved", "not_sure" in tr["no_number"], True)

        # a real number was read but not found: treated exactly like no number (owner, 28 Nov 2026)
        LISTINGS[:] = [item(1, "MAZDA 6 GH 2008 FRONT LEFT EXTERIOR DOOR HANDLE", 24.0),
                       item(2, "Mazda 6 2010 rear right outer door handle", 24.5),
                       item(3, "MAZDA 6 MK2 DOOR HANDLE OSF BLACK", 23.9)]
        s1n = dict(s1, candidates=[{"text": "GS1D-58-410", "role": "primary", "legibility": "poor", "alt_readings": []}])
        line, tr = R.process("001.jpg", s1n, V, "MAZDA", photo)
        check("real number not on eBay: to stage 4", tr.get("to_stage4"), True)
        check("real number not on eBay: priced, no number", [x.strip() for x in line.split("|")][1], "")

        # eBay failing in no-number pricing keeps the FAILED row; a spend stop still stops the run
        c.ebay_search_raw = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("eBay 503"))
        line, tr = R.process("001.jpg", s1, V, "MAZDA", photo)
        check("stage 4 error: FAILED kept", line, f"001.jpg | {R.FAIL1}")
        c.ebay_search_raw = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("OpenRouter HTTP 402 (Jev): no credit"))
        try:
            R.process("001.jpg", s1, V, "MAZDA", photo)
            FAILS.append("a spend stop in stage 4 did not stop the run")
        except RuntimeError:
            pass
    finally:
        c.ebay_search_raw, c.jev, R.possible_matches.corroborate = saved[:3]
        R.possible_matches.search_by_image = saved[4]
        if saved[3] is None:
            os.environ.pop("BEAR_NO_NUMBER", None)
        else:
            os.environ["BEAR_NO_NUMBER"] = saved[3]


def sheet_checks():
    """The finished line of a no-number part, through assemble and the final check."""
    run = TMP / "run"
    run.mkdir()
    a2 = ["001.jpg | 9657144580 | FORD INJECTOR 9657144580 | 33553 | 44.99 | https://www.ebay.co.uk/itm/10",
          "002.jpg |  | MAZDA 6 FRONT LEFT EXTERIOR DOOR HANDLE | 33716 | 24.99 | https://www.ebay.co.uk/itm/1",
          f"003.jpg | {R.FAIL1}"]
    (run / "agent2_results.md").write_text("\n".join(a2) + "\n")
    (run / "trace.json").write_text(json.dumps({"002.jpg": {"no_number": {"side": "NSF"}}, "001.jpg": {}}))
    check("sides from trace", a.no_number_sides(run), {"002.jpg": "NSF"})
    f = a.parse_row(a2[1])
    line = a.part_line(V, f, a.no_number_name("Exterior Door Handle", "NSF"))
    check("finished line", line, f"{V} - Near Side Front Exterior Door Handle | 24.99 | 33716 | "
                                 "https://www.ebay.co.uk/itm/1 | 002.jpg")
    out = [a.part_line(V, a.parse_row(a2[0]), "Fuel Injector"), line, f"FAILED - Agent 1 - Could Not Produce Clear Part Number | | | | 003.jpg"]
    (run / "agent3_results.txt").write_text("\n".join(out) + "\n")
    report, marked = run_validator(str(run / "agent3_results.txt"), str(run / "agent2_results.md"))
    check("final check passes a no-number row", marked, False)
    # and a number appearing on a no-number row is still caught
    (run / "agent3_results.txt").write_text(line.replace("Handle |", "Handle GS1D58410 |") + "\n")
    report, marked = run_validator(str(run / "agent3_results.txt"), str(run / "agent2_results.md"))
    check("final check catches an invented number", marked, True)


def jev_assets_check():
    """The photo goes to the Decisions API as an asset, and a call without one is unchanged."""
    sent = []

    class Resp:
        def __init__(self, body): self.body = body
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return b'{"answers": {}, "usage": {"cost": 0}}'
    was = jev_client.urllib.request.urlopen
    jev_client.urllib.request.urlopen = lambda req, timeout=0: sent.append(json.loads(req.data)) or Resp(req.data)
    try:
        jev_client.call_decisions("m", {"p": "@x"}, {}, api_key="k", assets={"@x": {"type": "image"}})
        jev_client.call_decisions("m", {"p": 1}, {}, api_key="k")
    finally:
        jev_client.urllib.request.urlopen = was
    check("assets sent", sent[0].get("assets"), {"@x": {"type": "image"}})
    check("no assets: body unchanged", sorted(sent[1]), ["model", "questions", "state"])


if __name__ == "__main__":
    unit_checks()
    pipeline_checks()
    sheet_checks()
    jev_assets_check()
    if FAILS:
        print("\n".join(FAILS))
        sys.exit(f"no-number checks: {len(FAILS)} failed")
    print("no-number checks: all passed")
