#!/usr/bin/env python3
"""Offline checks for no-number pricing, parts with no part number (run_steps/price_without_number.py). No network, no cost:
eBay, Jev and the photo search are faked.

A part with no number is priced from eBay listings of the same kind of part
for the channel's car; which side or position the listing is for does not matter ("a door handle is a
door handle"); no side or position word is in the name, even when the yard wrote a side on the part;
the listing the price came from is the link. A part whose numbers were all rejected
is treated the same way, and when the text search keeps fewer than 3 listings, eBay's search by photo
(this car, same kind of part) adds to them and even 1 or 2 checked listings are priced; nothing kept at
all = the FAILED row stays, as before.

usage: python3 tests/test_no_number_offline.py
"""
import json, os, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="bear-nonum-test-"))
os.environ["BEAR_SPEND_LEDGER"] = str(TMP / "spend.jsonl")   # never the real call log
os.environ["BEAR_NULL_PART_ID"] = "off"                      # these check no-number pricing
sys.path.insert(0, str(ROOT / "run_steps"))
import ebay_and_ai as c  # noqa: E402
import price_without_number  # noqa: E402
import run as R  # noqa: E402
import build_lines as a  # noqa: E402
import jev_client  # noqa: E402
from final_check import run_validator  # noqa: E402

V = "MAZDA 6 MK2 2008 SEDAN 2.5 PETROL"
CAR = "MAZDA 6 SEDAN MK2 2008 2.5 PETROL"     # V at the start of an interior-layout title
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
    check("car", price_without_number.car_words("MAZDA CX-5 MK1 2014 2.2 DIESEL"), "MAZDA CX-5")
    check("car slash", price_without_number.car_words("MITSUBISHI SHOGUN/PAJERO GLS 1998 2.8 DIESEL"), "MITSUBISHI SHOGUN")
    check("car two-word make", price_without_number.car_words("LAND ROVER DISCOVERY 3 2006"), "LAND ROVER DISCOVERY")
    check("car unknown", price_without_number.car_words("UNKNOWN VEHICLE"), None)
    check("queries", price_without_number.part_queries("exterior door handle assembly with lock mechanism"),
          ["exterior door handle", "door handle", "exterior door"])
    check("queries try the start too", price_without_number.part_queries("crankshaft pulley harmonic balancer")[-1], "crankshaft pulley")
    check("queries drop car words", price_without_number.part_queries("Mazda CX-5 MK1 climate control panel unit", "MAZDA CX-5"),
          ["climate control panel", "control panel", "climate control"])
    check("queries alternatives", price_without_number.part_queries("fuel injector leak off return pipe / fuel rail feed pipe")[0],
          "fuel injector leak off return")
    check("title names the part", price_without_number.names_part("FORD S-MAX CAMSHAFT PULLEY QXWA", "engine timing belt camshaft pulley"), True)
    check("an engine is not a pulley", price_without_number.names_part("Ford S-Max 2.0 TDCi Reconditioned Engine", "engine timing belt camshaft pulley"), False)
    check("plural", price_without_number.names_part("MAZDA CX-5 TOW HOOKS", "towing eye hook"), True)
    check("name, side first", a.no_number_name("Rear Door Handle", "NSF"), "Near Side Front Door Handle")
    check("name, no side", a.no_number_name("Towing Eye", None), "Towing Eye")
    check("name, only position words is kept", a.no_number_name("Front"), "Front")
    check("name, no location drops position words", a.no_number_name("Near Side Rear Door Handle"), "Door Handle")
    check("name, Front keeps Left", a.no_number_name("Front Left Door Handle", "FRONT"), "Front Left Door Handle")
    check("name, Front replaces Rear but keeps Left", a.no_number_name("Rear Light Left", "FRONT"), "Front Light Left")
    check("name, Front keeps Right", a.no_number_name("Headlight Right", "FRONT"), "Front Headlight Right")
    check("other generation", price_without_number.fits_car("FORD FOCUS MK2 05-12 ACCELERATOR PEDAL", "FORD FOCUS MK3 2012 HATCHBACK 1.6 DIESEL"), False)
    check("same generation", price_without_number.fits_car("Ford Focus Mk3 Front Door Lock Latch", "FORD FOCUS MK3 2012 HATCHBACK 1.6 DIESEL"), True)
    check("both generations", price_without_number.fits_car("Ford Focus Mk2 Mk3 handle", "FORD FOCUS MK3 2012 HATCHBACK 1.6 DIESEL"), True)
    check("roman generation", price_without_number.fits_car("FORD FOCUS MK III mirror trim", "FORD FOCUS MK3 2012"), True)
    check("years outside", price_without_number.fits_car("FORD FOCUS 03-07 DOOR PULL HANDLE", "FORD FOCUS MK3 2012"), False)
    check("years inside", price_without_number.fits_car("MK3 FORD FOCUS 2011-2018 WINDOW SWITCH", "FORD FOCUS MK3 2012"), True)
    check("other fuel", price_without_number.fits_car("08-12 MAZDA 6 MK2 2.2 DIESEL THROTTLE BODY", V), False)
    check("other engine size", price_without_number.fits_car("MAZDA 6 MK2 2.0 16V PETROL ENGINE MOUNT", V), False)
    check("same engine", price_without_number.fits_car("Mazda 6 Mk2 2008 Sedan 2.5 Petrol Engine Mount", V), True)
    check("says nothing: fits", price_without_number.fits_car("MAZDA 6 GH FRONT LEFT EXTERIOR DOOR HANDLE", V), True)
    check("part numbers are not years", price_without_number.fits_car("FORD FOCUS 3M51-226A36-AEW handle", "FORD FOCUS MK3 2012"), True)
    check("car named", price_without_number.names_car("2014 Mazda CX5 Front Bumper Bracket", "MAZDA CX-5"), True)
    check("car spelt with a space", price_without_number.names_car("MAZDA CX 5 BRACKET", "MAZDA CX-5"), True)
    check("another car", price_without_number.names_car("Mazda 3 bracket", "MAZDA CX-5"), False)
    check("short model needs the make", price_without_number.names_car("MAZDA 6 GH HANDLE", "MAZDA 6"), True)
    check("short model alone is not enough", price_without_number.names_car("FORD FOCUS 6 PIN PLUG", "MAZDA 6"), False)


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
        check("off: no no-number search", [q for q in fake_search.queries if "door handle" in q.lower()], [])

        # on by default: nothing in .env prices it
        os.environ.pop("BEAR_NO_NUMBER", None)
        check("on by default", price_without_number.enabled(), True)
        os.environ["BEAR_NO_NUMBER"] = "on"
        check("on when set on", price_without_number.enabled(), True)
        line, tr = R.process("001.jpg", s1, V, "MAZDA", photo)
        f = [x.strip() for x in line.split("|")]
        check("priced: blank number", f[1], "")
        # kept: 24.00, 24.50, 23.90, 12.00 (used) -> most common x.99 = 23.99/24.99 tie... see most common
        check("priced: BEAR's price rule", f[4], f"{price_without_number.pick_and_price.sell_price(price_without_number.pick_and_price.consensus_price([24.0, 24.5, 23.9, 12.0])):.2f}")
        check("priced: link is a kept listing", f[5] in {"https://www.ebay.co.uk/itm/1", "https://www.ebay.co.uk/itm/2",
                                                     "https://www.ebay.co.uk/itm/3", "https://www.ebay.co.uk/itm/6"}, True)
        check("priced: no side taken from the yard marker", "side" in tr["no_number"], False)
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

        # a real number was read but not found: treated exactly like no number
        LISTINGS[:] = [item(1, "MAZDA 6 GH 2008 FRONT LEFT EXTERIOR DOOR HANDLE", 24.0),
                       item(2, "Mazda 6 2010 rear right outer door handle", 24.5),
                       item(3, "MAZDA 6 MK2 DOOR HANDLE OSF BLACK", 23.9)]
        s1n = dict(s1, candidates=[{"text": "GS1D-58-410", "role": "primary", "legibility": "poor", "alt_readings": []}])
        line, tr = R.process("001.jpg", s1n, V, "MAZDA", photo)
        check("real number not on eBay: sent to no-number pricing", tr.get("to_stage4"), True)
        check("real number not on eBay: priced, no number", [x.strip() for x in line.split("|")][1], "")

        # eBay failing in no-number pricing keeps the FAILED row; a spend stop still stops the run
        c.ebay_search_raw = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("eBay 503"))
        line, tr = R.process("001.jpg", s1, V, "MAZDA", photo)
        check("no-number pricing error: FAILED kept", line, f"001.jpg | {R.FAIL1}")
        c.ebay_search_raw = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("OpenRouter HTTP 402 (Jev): no credit"))
        try:
            R.process("001.jpg", s1, V, "MAZDA", photo)
            FAILS.append("a spend stop in no-number pricing did not stop the run")
        except RuntimeError:
            pass
    finally:
        c.ebay_search_raw, c.jev, R.possible_matches.corroborate = saved[:3]
        R.possible_matches.search_by_image = saved[4]
        if saved[3] is None:
            os.environ.pop("BEAR_NO_NUMBER", None)
        else:
            os.environ["BEAR_NO_NUMBER"] = saved[3]


def read_xlsx_rows(xlsx_path):
    """Read {row_number: (cell_values, cell_fills)} from results.xlsx for offline spreadsheet checks."""
    import zipfile, xml.etree.ElementTree as ET
    with zipfile.ZipFile(xlsx_path) as z:
        styles = ET.fromstring(z.read("xl/styles.xml"))
        sheet = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
    ns = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    fills = styles.findall("s:fills/s:fill", ns)
    xfs = styles.findall("s:cellXfs/s:xf", ns)
    out = {}
    for r in sheet.findall(".//s:row", ns):
        vals, cell_fills = {}, {}
        for cell in r.findall("s:c", ns):
            col = cell.attrib["r"][0]
            t = cell.find("s:is/s:t", ns)
            vals[col] = t.text if t is not None else ""
            s_idx = int(cell.attrib.get("s", "0"))
            f_idx = int(xfs[s_idx].attrib.get("fillId", "0"))
            fg = fills[f_idx].find(".//s:fgColor", ns)
            cell_fills[col] = fg.attrib.get("rgb") if fg is not None else None
        out[int(r.attrib["r"])] = (vals, cell_fills)
    return out


def sheet_checks():
    """The finished line of a null part, through build_lines, the final check, and results.xlsx."""
    run = TMP / "run"
    run.mkdir()
    a2 = ["001.jpg | 9657144580 | FORD INJECTOR 9657144580 | 33553 | 44.99 | https://www.ebay.co.uk/itm/10",
          "002.jpg |  | MAZDA 6 FRONT LEFT EXTERIOR DOOR HANDLE | 33716 | 24.99 | https://www.ebay.co.uk/itm/1",
          f"003.jpg | {R.FAIL1}"]
    (run / "agent2_results.md").write_text("\n".join(a2) + "\n")
    f = a.parse_row(a2[1])
    line = a.part_line(a.listing_title.car_details(V), f, a.no_number_name("Exterior Door Handle"), "interior")
    check("finished line", line, f"{CAR} - Exterior Door Handle | 24.99 | 33716 | "
                                 "https://www.ebay.co.uk/itm/1 | 002.jpg")
    out = [a.part_line(a.listing_title.car_details(V), a.parse_row(a2[0]), "Fuel Injector", "engine"), line,
           f"FAILED - Agent 1 - Could Not Produce Clear Part Number | | | | 003.jpg"]
    (run / "agent3_results.txt").write_text("\n".join(out) + "\n")
    report, marked = run_validator(str(run / "agent3_results.txt"), str(run / "agent2_results.md"))
    check("final check passes a null part row", marked, False)
    # results.xlsx: priced null part line is shaded light blue across all 5 cells; numbered and failed rows stay unshaded
    import subprocess
    subprocess.run([sys.executable, str(ROOT / "run_steps/write_spreadsheet.py"),
                    str(run / "agent3_results.txt"), str(run / "results.xlsx")], check=True, capture_output=True)
    xlsx_rows = read_xlsx_rows(run / "results.xlsx")
    check("xlsx: numbered row unshaded", set(xlsx_rows[2][1].values()), {None})
    check("xlsx: null part row spans A..E", sorted(xlsx_rows[3][1]), ["A", "B", "C", "D", "E"])
    check("xlsx: null part row shaded light blue", set(xlsx_rows[3][1].values()), {"FFD9E1F2"})
    check("xlsx: failed row unshaded", set(xlsx_rows[4][1].values()), {None})
    # and a number appearing on a null part row is still caught
    (run / "agent3_results.txt").write_text(line.replace("Handle |", "Handle GS1D58410 |") + "\n")
    report, marked = run_validator(str(run / "agent3_results.txt"), str(run / "agent2_results.md"))
    check("final check catches an invented number", marked, True)


def card_location_checks():
    """A place picked on a #part-id card (locations.json) goes at the start of the part's name, numbered
    or not, in place of the listing's own position words. Without one a numbered part keeps its name and a
    null part's has no position words; anything that isn't a location code is ignored."""
    run = TMP / "card-locations"
    run.mkdir()
    a2 = ["001.jpg | 9657144580 | FORD REAR LEFT DOOR HANDLE | 33553 | 44.99 | https://www.ebay.co.uk/itm/10",
          "002.jpg |  | MAZDA 6 FRONT LEFT EXTERIOR DOOR HANDLE | 33716 | 24.99 | https://www.ebay.co.uk/itm/1",
          "003.jpg | 1K0615601 | VW BRAKE CALIPER | 33564 | 30.99 | https://www.ebay.co.uk/itm/2",
          "004.jpg | 8E0955711 | AUDI REAR WIPER MOTOR | 33657 | 29.99 | https://www.ebay.co.uk/itm/3",
          "005.jpg |  | FORD REAR BUMPER | 33640 | 79.99 | https://www.ebay.co.uk/itm/4",
          "006.jpg | 8K0941030 | AUDI HEADLIGHT RIGHT | 33710 | 89.99 | https://www.ebay.co.uk/itm/5",
          "007.jpg |  | MAZDA 6 FRONT LEFT DOOR HANDLE | 33716 | 24.99 | https://www.ebay.co.uk/itm/6"]
    (run / "agent2_results.md").write_text("\n".join(a2) + "\n")
    (run / "locations.json").write_text(json.dumps(
        {"001.jpg": "NSF", "002.jpg": "OSR", "003.jpg": "middle", "004.jpg": "REAR", "005.jpg": "FRONT",
         "006.jpg": "FRONT"}))
    check("card locations read", a.card_locations(run),
          {"001.jpg": "NSF", "002.jpg": "OSR", "004.jpg": "REAR", "005.jpg": "FRONT", "006.jpg": "FRONT"})
    check("no locations file", a.card_locations(TMP), {})
    names = {"i0": "Rear Left Door Handle", "i1": "Front Left Exterior Door Handle", "i2": "Front Brake Caliper",
             "i3": "Rear Wiper Motor", "i4": "Rear Bumper", "i5": "Headlight Right",
             "i6": "Near Side Front Door Handle"}
    kinds = {"i4": "exterior"}
    was = a.clean_names, a.start_model, a.part_kinds
    a.clean_names, a.start_model = (lambda rows, model=None, others=None: {k: names[k] for k in rows}), (lambda: "m")
    a.part_kinds = lambda rows, names, model=None: {k: kinds.get(k, "interior") for k in rows}
    try:
        text = a.main(run, V)
    finally:
        a.clean_names, a.start_model, a.part_kinds = was
    lines = text.splitlines()
    check("numbered part: card's place first", lines[0].split(" | ")[0], f"{CAR} - Near Side Front Door Handle 9657144580")
    check("no-number part: card's place", lines[1].split(" | ")[0],
          f"{CAR} - Off Side Rear Exterior Door Handle")
    check("no place picked: name as before", lines[2].split(" | ")[0], f"{CAR} - Front Brake Caliper 1K0615601")
    check("rear card place: Rear first, not doubled", lines[3].split(" | ")[0], f"{CAR} - Rear Wiper Motor 8E0955711")
    check("front card place: replaces listing's Rear (exterior title)", lines[4].split(" | ")[0],
          "MAZDA 6 SEDAN MK2 2008 - Front Bumper")
    check("front card place on numbered part: keeps Right", lines[5].split(" | ")[0],
          f"{CAR} - Front Headlight Right 8K0941030")
    check("no-number part, no place picked: no side or position", lines[6].split(" | ")[0], f"{CAR} - Door Handle")


def kept_number_checks():
    """A part priced with no part number keeps the number read clearly off it at the end of its title (Kia loom
    91850-1P021 had no eBay listing; Kia door lock switch 93700-1P950's only listings were climate panels, so the
    photo check said no). Not kept: a mould stamp read as a secondary mark (Honda WP10 00), an unclear or short
    reading, a maker's name, a code the part-type check said no to, a #part-id card's answer nobody picked, or a
    number on a photo with two lines. With BEAR_KEEP_ONLY_NUMBERS_NOT_ON_EBAY=on only a number no check saw is kept.
    The row stays a null part; the final check is told the kept number and row_notes.json says it."""
    import contextlib, io
    import check_on_ebay as E
    import write_spreadsheet

    def cand(text, role="primary", legibility="clear", **more):
        return {"text": text, "role": role, "legibility": legibility, **more}
    loom = {"s1": {"candidates": [cand("91850-1P021")]}, "verified": [{"text": "91850-1P021", "n": 0, "err": None}]}
    lock = {"s1": {"candidates": [cand("93700-1P950"), cand("CS95 B0160", "secondary")]},
            "choose": {"text": "93700-1P950", "method": "single"},
            "type_check": [{"text": "93700-1P950", "ok": True}], "gate": {"tried": [["93700-1P950", False]]}}
    check("no eBay listing: kept", E.kept_number(loom), "91850-1P021")
    check("photo check said no: kept", E.kept_number(lock), "93700-1P950")
    check("secondary mark: not kept", E.kept_number({"s1": {"candidates": [cand("WP10 00", "secondary")]}}), None)
    check("unclear: not kept", E.kept_number({"s1": {"candidates": [cand("93700-1P950", legibility="partial")]}}), None)
    check("short: not kept", E.kept_number({"s1": {"candidates": [cand("K4238")]}}), None)
    check("maker's name: not kept", E.kept_number({"s1": {"candidates": [cand("MAGNETI MARELLI")]}}), None)
    check("part-type check said no: next clear number", E.kept_number(
        {"s1": {"candidates": [cand("K4238-0001"), cand("GJ6A-59-410")]},
         "type_check": [{"text": "K42380001", "ok": False}]}), "GJ6A-59-410")
    check("#part-id card nobody picked: not kept", E.kept_number({"s1": {"candidates": [cand("39R293-1200", card="default")]}}), None)
    check("#part-id card picked: kept", E.kept_number({"s1": {"candidates": [cand("39R293-1200", card="picked")]}}), "39R293-1200")
    check("no run notes", E.kept_number(None), None)
    os.environ["BEAR_KEEP_ONLY_NUMBERS_NOT_ON_EBAY"] = "on"
    try:
        check("only not on eBay: no number reached the checks, kept", E.kept_number(loom), "91850-1P021")
        check("only not on eBay: a check said no, not kept", E.kept_number(lock), None)
    finally:
        del os.environ["BEAR_KEEP_ONLY_NUMBERS_NOT_ON_EBAY"]
    check("FAILED wording unchanged: a clear reading that is only a maker's name",
          R.no_match_fail({"candidates": [cand("MAGNETI MARELLI")]}), R.FAIL_NF)
    check("FAILED wording unchanged: nothing clear", R.no_match_fail({"candidates": [cand("K4238")]}), R.FAIL1)

    run = TMP / "kept-number"
    run.mkdir()
    a2 = ["001.jpg |  | KIA VENGA POSITIVE BATTERY WIRING LOOM 91850 | 179847 | 29.99 | https://www.ebay.co.uk/itm/1",
          "002.jpg |  | HONDA CR-V TAILGATE RELEASE HANDLE | 50459 | 19.99 | https://www.ebay.co.uk/itm/2",
          "003.jpg |  | KIA VENGA FRONT LEFT DOOR HANDLE | 33716 | 24.99 | https://www.ebay.co.uk/itm/3",
          "003.jpg |  | KIA VENGA DOOR HANDLE TRIM | 33716 | 19.99 | https://www.ebay.co.uk/itm/4"]
    (run / "agent2_results.md").write_text("\n".join(a2) + "\n")
    (run / "trace.json").write_text(json.dumps(
        {"001.jpg": {**loom, "null_part_id": {"mode": "on"}}, "002.jpg": {"s1": {"candidates": [cand("WP10 00", "secondary")]}},
         "003.jpg": {"s1": {"candidates": [cand("82651-1P000")]}}}))
    (run / "stage1.json").write_text(json.dumps({"001.jpg": loom["s1"]}))
    names = {"i0": "Positive Battery Wiring Loom", "i1": "Tailgate Release Handle", "i2": "Door Handle",
             "i3": "Door Handle Trim"}
    was = a.clean_names, a.start_model, a.part_kinds
    a.clean_names, a.start_model = (lambda rows, model=None, others=None: {k: names[k] for k in rows}), (lambda: "m")
    a.part_kinds = lambda rows, names, model=None: {k: "interior" for k in rows}
    printed = io.StringIO()
    try:
        with contextlib.redirect_stdout(printed):
            lines = a.main(run, V).splitlines()
    finally:
        a.clean_names, a.start_model, a.part_kinds = was
    check("kept number ends the title", lines[0].split(" | ")[0], f"{CAR} - Positive Battery Wiring Loom 918501P021")
    check("no clear number: title ends at the name", lines[1].split(" | ")[0], f"{CAR} - Tailgate Release Handle")
    check("two lines from one photo: neither keeps the number", [l.split(" | ")[0] for l in lines[2:]],
          [f"{CAR} - Door Handle", f"{CAR} - Door Handle Trim"])
    check("the run's final check passes the kept number", "validator exit 0" in printed.getvalue(), True)
    check("the run's read-only final check too", json.loads((run / "final_check.json").read_text()),
          {"file_issues": False, "flagged": []})
    check("row_notes.json says which number went in the title",
          json.loads((run / "row_notes.json").read_text())[0]["happened"], ["no eBay listing for 91850-1P021",
                                                                            "91850-1P021 not used to price the part: priced as a null part by null part ID",
                                                                            "kept 91850-1P021 in the title"])
    check("rows are still null parts (shaded)", write_spreadsheet.read_null_part_images(str(run / "agent3_results.txt")),
          {"001.jpg", "002.jpg", "003.jpg"})
    a3, a2_path = str(run / "agent3_results.txt"), str(run / "agent2_results.md")
    report, marked = run_validator(a3, a2_path, kept={"001.jpg": "91850-1P021"})
    check("final check told the kept number: passes", marked, False)
    report, marked = run_validator(a3, a2_path)
    check("final check not told: flags the number", marked, True)
    (run / "agent3_results.txt").write_text(Path(a3).read_text().replace("918501P021", "918501P022"))
    report, marked = run_validator(a3, a2_path, kept={"001.jpg": "91850-1P021"})
    check("final check catches a number that is not the kept one", marked, True)


def fallback_checks():
    """Unpriced null parts say failed + fallback + reason; outages and Discord counts still work."""
    import re
    sys.path.insert(0, str(ROOT / "discordbot"))
    import folders as fo
    run = TMP / "fallback-run"
    run.mkdir()
    a2 = [
        "001.jpg | 9657144580 | FORD INJECTOR 9657144580 | 33553 | 44.99 | https://www.ebay.co.uk/itm/10",
        "002.jpg |  | MAZDA 6 DOOR HANDLE | 33716 | 24.99 | https://www.ebay.co.uk/itm/1",
        f"003.jpg | {R.FAIL1}",
        f"004.jpg | {R.FAIL_NF}",
        f"005.jpg | {R.FAIL_UN}",
        f"006.jpg | {R.FAIL1}",
        f"007.jpg | {R.FAIL_NF}",
    ]
    a2_text = "\n".join(a2) + "\n"
    (run / "agent2_results.md").write_text(a2_text)
    (run / "trace.json").write_text(json.dumps({
        "002.jpg": {"no_number": {}},
        "003.jpg": {"no_number": {"not_sure": "no listing for this car is this kind of part"}},
        "004.jpg": {"no_number": {"not_sure": "no listing picked"}},
        "005.jpg": {},
        "006.jpg": {"no_number": {"error": "RuntimeError: eBay 503"}},
        "007.jpg": {},
    }))

    # Discord card counters and outage detection read agent2_results.md and keep working
    check("discord card counts priced null parts", fo.count_results(a2_text), (7, 2))
    check("discord outage check ignores single outage", fo.outage_problem(a2_text), None)

    saved_chat = c.chat

    def fake_chat(model, messages, **kw):
        if kw.get("tag") == "title_language":
            return json.dumps({"not_english": []}), {}
        items = json.loads(re.search(r"Items:\n(\{.*\})", messages[1]["content"], re.S).group(1))
        if kw.get("tag") == "part_kinds":
            return json.dumps({"kinds": {k: "interior" for k in items}}), {}
        return json.dumps({"names": {k: "Door Handle" for k in items}}), {}

    c.chat = fake_chat
    try:
        out_text = a.main(run, V)
    finally:
        c.chat = saved_chat

    by_img = {l.split("|")[-1].strip(): l for l in out_text.splitlines() if l.strip()}
    check("fallback: not_sure reason",
          by_img["003.jpg"],
          "FAILED - Null part ID failed (fallback below) - no listing for this car is this kind of part | | | | 003.jpg")
    check("fallback: clear number not priced",
          by_img["004.jpg"],
          "FAILED - Null part ID failed (fallback below) - no listing picked | | | | 004.jpg")
    check("outage: keeps eBay unavailable error",
          by_img["005.jpg"],
          "FAILED - Agent 2 - eBay Lookup Unavailable | | | | 005.jpg")
    check("outage: null part service error keeps FAILED",
          by_img["006.jpg"],
          "FAILED - Agent 1 - Could Not Produce Clear Part Number | | | | 006.jpg")
    check("switched off: keeps FAILED without fallback label",
          by_img["007.jpg"],
          "FAILED - Agent 2 - No eBay Listing Found | | | | 007.jpg")
    report, marked = run_validator(str(run / "agent3_results.txt"), str(run / "agent2_results.md"))
    check("validator passes fallback and outage rows", marked, False)

    # possible_matches cleans look-alike titles with the name model and keeps orange shading alongside light-blue null part rows
    import possible_matches as h
    saved_sbi = h.search_by_image

    def fake_sbi(path, limit=50):
        if Path(path).name == "003.jpg":
            return [
                {"title": "MAZDA 6 MK2 2008 O/S EXTERIOR DOOR HANDLE GS1D58410 GENUINE",
                 "price": {"value": "18.50"}, "condition": "Used",
                 "itemWebUrl": "https://www.ebay.co.uk/itm/501", "leafCategoryIds": ["33716"]},
                {"title": "MAZDA 6 GH FRONT DOOR LOCK CATCH",
                 "price": {"value": "22.00"}, "condition": "Used",
                 "itemWebUrl": "https://www.ebay.co.uk/itm/502", "leafCategoryIds": ["33716"]},
            ]
        return []

    def fake_hint_chat(model, messages, **kw):
        if kw.get("tag") == "title_language":
            return json.dumps({"not_english": []}), {}
        items = json.loads(re.search(r"Items:\n(\{.*\})", messages[1]["content"], re.S).group(1))
        out_names = {k: ("Exterior Door Handle" if "HANDLE" in v["title"] else "Door Lock Catch")
                     for k, v in items.items()}
        return json.dumps({"names": out_names}), {}

    h.search_by_image = fake_sbi
    c.chat = fake_hint_chat
    try:
        added = h.main(run, TMP, V)
    finally:
        h.search_by_image = saved_sbi
        c.chat = saved_chat

    check("possible matches: 2 hints added", added, 2)
    sheet_lines = (run / "results_sheet.txt").read_text().splitlines()
    sheet_txt = "\n".join(sheet_lines)
    check("possible matches: cleaned name used", "Exterior Door Handle" in sheet_txt and "Door Lock Catch" in sheet_txt, True)
    check("possible matches: no raw eBay title in sheet", "GS1D58410" in sheet_txt or "GENUINE" in sheet_txt, False)
    # The look-alikes take the FAILED line's place, written like a normal line, price on the x.99 rule; no gaps.
    check("look-alikes: lines in order, FAILED lines replaced", sheet_lines[2:], [
        f"\u21b3 {V} - Exterior Door Handle | 19.99 | 33716 | https://www.ebay.co.uk/itm/501 | 003.jpg",
        f"\u21b3 {V} - Door Lock Catch | 21.99 | 33716 | https://www.ebay.co.uk/itm/502 | 003.jpg",
        "\u21b3 POSSIBLE MATCH - none found by image search | | | | 004.jpg",
        "FAILED - Agent 2 - eBay Lookup Unavailable | | | | 005.jpg",
        "\u21b3 POSSIBLE MATCH - none found by image search | | | | 006.jpg",
        "\u21b3 POSSIBLE MATCH - none found by image search | | | | 007.jpg",
    ])
    check("look-alikes: no 'check by eye' or 'listed' wording", ("check by eye" in sheet_txt, "listed" in sheet_txt), (False, False))

    xlsx_rows = read_xlsx_rows(run / "results.xlsx")
    # row 2: 001.jpg numbered, row 3: 002.jpg light blue, rows 4-5: 003.jpg's look-alikes (orange),
    # row 6: 004.jpg none found (orange), row 7: 005.jpg outage, still FAILED and unshaded
    check("sheet: numbered unshaded", set(xlsx_rows[2][1].values()), {None})
    check("sheet: null part still light blue after hints", set(xlsx_rows[3][1].values()), {"FFD9E1F2"})
    check("sheet: look-alike row 1 orange", set(xlsx_rows[4][1].values()), {"FFFFF2CC"})
    check("sheet: look-alike row 1 shows only car - name", xlsx_rows[4][0]["A"], f"{V} - Exterior Door Handle")
    check("sheet: look-alike price is a number, not text", xlsx_rows[4][0]["B"], "")
    check("sheet: none found keeps its wording, shaded",
          (xlsx_rows[6][0]["A"], set(xlsx_rows[6][1].values())),
          ("\u21b3 POSSIBLE MATCH - none found by image search", {"FFFFF2CC"}))
    check("sheet: outage FAILED line unshaded", (xlsx_rows[7][0]["A"], set(xlsx_rows[7][1].values())),
          ("FAILED - Agent 2 - eBay Lookup Unavailable", {None}))
    check("sheet: no blank rows", sorted(xlsx_rows), list(range(1, 10)))

    # the name model failing on the look-alikes leaves them out (never a raw title) and the run finishes
    def broken_chat(model, messages, **kw):
        raise RuntimeError("name model down")
    h.search_by_image, c.chat = fake_sbi, broken_chat
    try:
        added = h.main(run, TMP, V)
    finally:
        h.search_by_image = saved_sbi
        c.chat = saved_chat
    sheet_txt = (run / "results_sheet.txt").read_text()
    check("names down: no look-alikes added", added, 0)
    check("names down: 003.jpg says none found",
          "\u21b3 POSSIBLE MATCH - none found by image search | | | | 003.jpg" in sheet_txt, True)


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


def one_copy_checks():
    """The listing rules (this car, this part) are one function. A second copy in null part ID
    would pass these checks on its own and then drift. Jev's kind-of-part question stays separate:
    null part ID's is stricter."""
    import null_part_id as NP
    shared = ("car_words", "part_queries", "names_part", "names_car", "fits_car",
              "search", "marks", "judged_listings", "_photo_b64", "_id", "ask_name")
    for name in shared:
        check(f"{name} is the one copy in match_the_part.py", getattr(price_without_number, name) is getattr(NP, name), True)
    check("null part ID keeps its own stricter kind-of-part question", price_without_number.same_kind is NP.same_kind, False)


if __name__ == "__main__":
    unit_checks()
    one_copy_checks()
    pipeline_checks()
    sheet_checks()
    card_location_checks()
    kept_number_checks()
    fallback_checks()
    jev_assets_check()
    if FAILS:
        print("\n".join(FAILS))
        sys.exit(f"no-number checks: {len(FAILS)} failed")
    print("no-number checks: all passed")
