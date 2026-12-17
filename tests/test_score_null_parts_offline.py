#!/usr/bin/env python3
"""Offline checks for the scoring tool (run_steps/score_null_parts.py): the null part score and the whole run score
(--all). No network, no cost: made-up run folders and a made-up answer key go in, the result for each photo and
the counts come out.

A line is right when the listing is the same kind of part for the same car model:
an answer key row says which listings count (their eBay numbers) and which title words do.

usage: python3 tests/test_score_null_parts_offline.py
"""
import contextlib, io, json, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="bear-score-test-"))
sys.path.insert(0, str(ROOT / "run_steps"))
import score_null_parts as S  # noqa: E402
import run as R  # noqa: E402

FAILS = []


def check(what, got, want):
    if got != want:
        FAILS.append(f"{what}: got {got!r}, want {want!r}")


KEY = """# Null part answer key (made up for the test)

Words before the table are ignored.

| Photo | Car | Part | Right number | Right listings | Right words | Wrong words | Null part | Confirmed |
|---|---|---|---|---|---|---|---|---|
| IMG_0001.JPG | MAZDA 6 MK2 2008 | door handle |  |  | door handle; door pull | MK3, pair | yes | yes |
| IMG_0002.JPG | MAZDA 6 MK2 2008 | towing eye |  | 555 |  |  | yes | yes |
| IMG_0003.JPG | MAZDA 6 MK2 2008 | fuel cap |  |  | fuel cap |  | yes | yes |
| IMG_0004.JPG | MAZDA 6 MK2 2008 | wiper arm |  |  | wiper arm |  | yes | no |
| IMG_0005.JPG | MAZDA 6 MK2 2008 | badge |  | 777 | badge |  | yes | yes |
| IMG_0006.JPG | MAZDA 6 MK2 2008 | grab handle |  |  | grab handle | MK3 | yes | yes |
| IMG_0007.JPG | MAZDA 6 MK2 2008 | bonnet stay |  |  | bonnet stay |  | yes | yes |
| IMG_0008.JPG | MAZDA 6 MK2 2008 | boot handle |  |  | boot handle |  | yes | yes |
| 004.jpg | FORD FOCUS MK3 2012 | cup holder |  |  | cup holder |  | yes | yes |
| IMG_0010.JPG | FORD FOCUS MK3 2012 | sun visor |  |  | sun visor |  | yes | yes |
| IMG_0011.JPG | FORD FOCUS MK3 2012 | mirror glass |  |  | mirror glass |  | yes | yes |
"""


def line(name, title, n, number=""):
    return f"{name} | {number} | {title} | 33716 | 24.99 | https://www.ebay.co.uk/itm/{n}"


def failed(name, why):
    return f"{name} | {why}"


def make_run(folder, photos_tsv, a2_lines, trace, hints=None):
    run = TMP / folder
    (run / "results").mkdir(parents=True)
    (run / "photos.tsv").write_text("".join(f"{n}\t{orig}\thttps://discord.com/x\n" for n, orig in photos_tsv))
    (run / "results" / "agent2_results.md").write_text("\n".join(a2_lines) + "\n")
    (run / "results" / "trace.json").write_text(json.dumps(trace))
    if hints is not None:
        (run / "results" / "possible_matches.json").write_text(json.dumps({"context": [], "hints": hints}))
    return run


def runs():
    nn = lambda **k: {"to_stage4": True, "no_number": dict({"described_as": "a part", "searches": ["MAZDA 6 x"]}, **k)}
    mazda = make_run("mazda-6-mk2-2008-111/Q1-20261201-090000", [
        ("001.jpg", "IMG_0001.JPG"), ("002.jpg", "IMG_0002.JPG"), ("003.jpg", "IMG_0003.JPG"),
        ("004.jpg", "parts.zip/IMG_0004.JPG"), ("005.jpg", "IMG_0005.JPG"), ("006.jpg", "IMG_0006.JPG"),
        ("007.jpg", "IMG_0007.JPG")], [
        # right by words, priced by no-number pricing
        line("001.jpg", "MAZDA 6 GH 2008 FRONT LEFT EXTERIOR DOOR HANDLE", 1),
        # right by listing number, even though the title says nothing useful
        line("002.jpg", "MAZDA 6 GENUINE PART", 555),
        # wrong: a fuel filler flap; the right listing (a fuel cap) had been judged
        line("003.jpg", "MAZDA 6 FUEL FILLER FLAP", 30),
        # wrong, and the right listing was never found: priced by the number steps from a read number
        line("004.jpg", "MAZDA 6 REAR WIPER MOTOR", 40, number="GS1D67450"),
        # fallback; the right listing was among the look-alike rows (by title only)
        failed("005.jpg", R.FAIL1),
        # fallback, nothing right found anywhere
        failed("006.jpg", R.FAIL_NF),
        # error: eBay down during no-number pricing, so the FAILED row is not a real fallback
        failed("007.jpg", R.FAIL1)],
        {"001.jpg": nn(judged=[["1", "MAZDA 6 GH 2008 FRONT LEFT EXTERIOR DOOR HANDLE", 0.9]]),
         "002.jpg": nn(judged=[["555", "MAZDA 6 GENUINE PART", 0.8]]),
         "003.jpg": nn(judged=[["30", "MAZDA 6 FUEL FILLER FLAP", 0.9], ["31", "Mazda 6 Fuel Cap Petrol", 0.4]]),
         "004.jpg": {"scored": [["40", 0.9, "MAZDA 6 REAR WIPER MOTOR", "39.0", "Used"]]},
         "005.jpg": nn(not_sure="no listing for this car is this kind of part",
                       judged=[["70", "MAZDA 6 BOOT LID TRIM", 0.2]]),
         "006.jpg": nn(not_sure="no listing for this car is this kind of part",
                       judged=[["60", "MAZDA 6 DOOR GRAB HANDLE MK3", 0.1]],   # wrong generation: not right
                       photo_search={"found": 4, "for_this_car": 1, "judged": [["61", "MAZDA 6 ROOF GRAB", 0.3]]}),
         "007.jpg": nn(error="RuntimeError: eBay 503")},
        hints={"005.jpg": [["Mazda 6 GH 2008 Rear Badge", "9.99"]], "006.jpg": [["MAZDA 6 DOOR MIRROR", "5.00"]]})
    ford = make_run("ford-focus-mk3-2012-222/Q2-20261201-100000", [
        ("004.jpg", "IMG_0009.JPG"), ("001.jpg", "IMG_0010.JPG")], [
        # 004.jpg is named in the answer key as the run names it (the Mazda run has a 004.jpg too): right
        line("004.jpg", "FORD FOCUS MK3 CENTRE CONSOLE CUP HOLDER", 90),
        # eBay down in the number steps: error
        failed("001.jpg", R.FAIL_UN)],
        {"004.jpg": {}, "001.jpg": {}})
    # IMG_0008 (Mazda) and IMG_0011 (Ford) are in no run: missing
    return [mazda, ford]


def score_checks():
    key = TMP / "key.md"
    key.write_text(KEY)
    answers = S.load_answer_key(key)
    check("answer key rows", len(answers), 11)
    check("null part reasons are run.py's", [f"FAILED | Agent {n} | {r}" for n, r in zip((1, 2), S.NULL_REASONS)],
          [R.FAIL1, R.FAIL_NF])
    check("answer key: right words split", answers[0]["right_words"], [["door", "handle"], ["door", "pull"]])
    check("answer key: wrong words", answers[0]["wrong_words"], ["MK3", "pair"])
    check("answer key: confirmed", [a["confirmed"] for a in answers[2:5]], [True, False, True])

    mazda, ford = runs()
    got = {r["photo"]: r for r in S.score(answers, [mazda / "results", ford])}   # a results folder or its run folder
    want = {"IMG_0001.JPG": ("right", True), "IMG_0002.JPG": ("right", True), "IMG_0003.JPG": ("wrong", True),
            "IMG_0004.JPG": ("wrong", False), "IMG_0005.JPG": ("fallback", True),
            "IMG_0006.JPG": ("fallback", False), "IMG_0007.JPG": ("error", None), "IMG_0008.JPG": ("missing", None),
            "004.jpg": ("right", True), "IMG_0010.JPG": ("error", None), "IMG_0011.JPG": ("missing", None)}
    for photo, (result, found) in want.items():
        r = got.get(photo, {})
        check(f"{photo} result", r.get("result"), result)
        if result in ("right", "wrong", "fallback"):
            check(f"{photo} right listing found", r.get("found"), found)
    check("which system priced it", (got["IMG_0001.JPG"].get("priced_by"), got["IMG_0004.JPG"].get("priced_by")),
          ("no-number pricing", "number steps"))
    check("fallback says why", got["IMG_0005.JPG"].get("why"), "no listing for this car is this kind of part")
    check("error says why", got["IMG_0007.JPG"].get("why"), "RuntimeError: eBay 503")

    counts = S.counts(got.values())
    check("counts", counts, {"right": 3, "wrong": 2, "wrong_found": 1, "fallback": 2, "fallback_found": 1,
                             "error": 2, "missing": 2, "photos": 11, "confirmed": 10})
    text = S.summary(got.values())
    check("summary: share of filled lines right", "3 of 5 filled lines right (60%)" in text, True)
    check("summary: against the target", "target at least 95%" in text, True)
    check("summary: null parts that got a line", "5 of 7 null parts in the runs got a line" in text, True)
    check("summary: unconfirmed answers said", "1 answer not yet confirmed by the owner" in text, True)

    # a photo in two runs is scored from the first, and said
    twice = S.score([answers[0]], [mazda, mazda])
    check("photo in two runs: scored once", len(twice), 1)
    check("photo in two runs: said", "more than one run" in twice[0].get("note", ""), True)

    # an answer that says nothing about what is right can't be scored: the answer key is refused
    bad = TMP / "bad.md"
    bad.write_text("| Photo | Car | Part | Right number | Right listings | Right words | Wrong words | Null part | Confirmed |\n"
                   "|---|---|---|---|---|---|---|---|---|\n"
                   "| IMG_9.JPG | MAZDA 6 | badge | | | | | yes | yes |\n")
    try:
        S.load_answer_key(bad)
        FAILS.append("an answer with no right listings or words was accepted")
    except ValueError as e:
        check("bad answer named", "IMG_9.JPG" in str(e), True)


def words_checks():
    right = lambda title, words, wrong=(): S.listing_right({"right_listings": [], "right_words": words,
                                                            "wrong_words": list(wrong)}, None, title)
    check("words in any order", right("HANDLE DOOR MAZDA", [["door", "handle"]]), True)
    check("plural", right("MAZDA 6 DOOR HANDLES", [["door", "handle"]]), True)
    check("spelt with a hyphen", right("MAZDA CX5 HANDLE", [["CX-5", "handle"]]), True)
    check("spelt with a space", right("MAZDA CX 5 HANDLE", [["CX5", "handle"]]), True)
    check("missing word", right("MAZDA 6 DOOR", [["door", "handle"]]), False)
    check("any group will do", right("MAZDA 6 DOOR PULL", [["door", "handle"], ["door", "pull"]]), True)
    check("a wrong word wins", right("MAZDA 6 MK3 DOOR HANDLE", [["door", "handle"]], ["MK3"]), False)
    check("a short word is whole", right("MAZDA 6 MK2 DOOR HANDLE", [["door", "handle"]], ["MK"]), True)
    check("listing number", S.listing_right({"right_listings": ["555"], "right_words": [], "wrong_words": []},
                                            "555", "anything"), True)


def answer_key_file_checks():
    """The repo's own answer key loads: its example of the layout (in a code block) is not read as an answer."""
    try:
        rows = S.load_answer_key(ROOT / "docs" / "null-part-answer-key.md")
    except Exception as e:
        FAILS.append(f"the repo's answer key doesn't load: {e}")
        return
    check("example rows are not answers", [r["photo"] for r in rows if r["photo"] == "IMG_1234.JPG"], [])
    # The null part score proves null part changes, so its answers must all be checked by the owner, and the set
    # must stay big and varied enough to trust.
    null = [r for r in rows if r["null_part"]]
    check("every null part answer is confirmed", [r["photo"] for r in null if not r["confirmed"]], [])
    check("at least 40 null part answers", len(null) >= 40, True)
    check("at least 4 cars", len({r["car"] for r in null}) >= 4, True)
    # The whole run test: every part photo of the three test folders has an answer.
    cars = {}
    for r in rows:
        cars.setdefault(" ".join(r["car"].split()[:2]), set()).add(r["photo"])
    check("whole run test photos", {k: len(cars.get(k, ())) for k in ("HONDA CR-V", "MAZDA CX-5", "KIA VENGA")},
          {"HONDA CR-V": 28, "MAZDA CX-5": 9, "KIA VENGA": 36})
    check("each photo answered once for its car", len(rows), len({(r["photo"], r["car"]) for r in rows}))


WHOLE_KEY = """| Photo | Car | Part | Right number | Right listings | Right words | Wrong words | Null part | Confirmed |
|---|---|---|---|---|---|---|---|---|
| IMG_0101.JPG | KIA VENGA MK1 2012 | heater control panel | 97250-1P160EQ | | heater control | | | yes |
| IMG_0102.JPG | KIA VENGA MK1 2012 | headlight switch | 93370-1P900 | | headlight switch | | | yes |
| IMG_0103.JPG | KIA VENGA MK1 2012 | front ABS sensor | 95680-1P000 | | abs sensor | | | yes |
| IMG_0104.JPG | KIA VENGA MK1 2012 | battery wiring loom | 91850-1P021 | | battery loom | | | no |
| IMG_0105.JPG | KIA VENGA MK1 2012 | seat belt buckle | none | | Venga seat belt buckle | pair | | yes |
| IMG_0106.JPG | KIA VENGA MK1 2012 | fuse box lid | none | | Venga fuse box lid | | | yes |
| IMG_0107.JPG | KIA VENGA MK1 2012 | door lock switch | 93700-1P950 | | door lock switch | climate | | yes |
| IMG_0108.JPG | KIA VENGA MK1 2012 | hazard switch | 93790-1P900 | | hazard switch | | | yes |
| IMG_0109.JPG | KIA VENGA MK1 2012 | wiring loom | | | Venga loom | | | no |
| IMG_0110.JPG | KIA VENGA MK1 2012 | ISG off switch | 93390-1P800, 93300-1P810 | | ISG switch | traction | yes | yes |
"""


def whole_run_checks():
    """--all scores every photo of a run: priced, right part, and the number at the end of its finished line."""
    key = TMP / "whole-key.md"
    key.write_text(WHOLE_KEY)
    answers = S.load_answer_key(key)
    check("right numbers: several, written as BEAR writes them", answers[-1]["right_numbers"], ["933901P800", "933001P810"])
    check("right number none: no number to list", answers[4]["right_numbers"], [])
    check("right number blank: not scored", answers[8]["right_numbers"], None)
    check("null part column", [a["null_part"] for a in answers[-2:]], [False, True])

    car = "KIA VENGA MK1 2012 1.4 PETROL - "
    rows = [  # (run photo, uploaded name, agent2 line, finished line or None)
        ("001.jpg", "IMG_0101.JPG", line("001.jpg", "KIA VENGA HEATER CONTROL PANEL 97250-1P150EQ", 1, "97250-1P150EQ"),
         car + "Heater Control Panel 972501P150EQ"),        # a look-alike swapped in: wrong number
        ("002.jpg", "IMG_0102.JPG", line("002.jpg", "KIA VENGA HEADLIGHT SWITCH 933701P900ED", 2, "933701P900ED"),
         car + "Headlamp Headlight Switch 933701P900ED"),   # a 2-letter colour code after the number: right
        ("003.jpg", "IMG_0103.JPG", line("003.jpg", "KIA RIO ABS SENSOR 95680-2K000", 3, "95680"),
         car + "Front Abs Sensor"),                         # no number on the line: missing
        ("004.jpg", "IMG_0104.JPG", line("004.jpg", "KIA VENGA POSITIVE BATTERY WIRING LOOM", 4),
         car + "Positive Battery Wiring Loom 918501P021"),  # a null part line ending with its number: right
        ("005.jpg", "IMG_0105.JPG", line("005.jpg", "KIA VENGA SEAT BELT BUCKLE", 5),
         car + "Seat Belt Buckle"),                         # no number to list, none on the line: right
        ("006.jpg", "IMG_0106.JPG", line("006.jpg", "KIA VENGA FUSE BOX LID", 6),
         car + "Fuse Box Lid KD4566750"),                   # a number on a part with none to list: extra
        ("007.jpg", "IMG_0107.JPG", line("007.jpg", "KIA VENGA CLIMATE CONTROL PANEL 93700-1P950", 7, "93700-1P950"),
         car + "Climate Control Panel 937001P950"),         # right number, wrong part
        ("008.jpg", "IMG_0108.JPG", failed("008.jpg", R.FAIL_NF), None),   # FAILED: no line, not priced
        ("009.jpg", "IMG_0109.JPG", line("009.jpg", "KIA VENGA WIRING LOOM", 9), car + "Wiring Loom"),  # no number given
        ("010.jpg", "IMG_0999.JPG", line("010.jpg", "KIA VENGA BADGE", 10), car + "Badge"),  # no answer key row
    ]
    run = make_run("kia-venga-mk1-2012-333/KVENGA-1-20261214-090000", [(r[0], r[1]) for r in rows],
                   [r[2] for r in rows], {r[0]: {} for r in rows})
    a3 = [f"{fin} | 19.99 | 9886 | https://www.ebay.co.uk/itm/1 | {name}" for name, _, _, fin in rows if fin]
    a3.insert(7, "FAILED - Null part ID failed (fallback below) - no listing | | | | 008.jpg")
    a3.insert(8, f"↳ {car}Hazard Switch 937901P900 | 21.99 | 9886 | https://www.ebay.co.uk/itm/8 | 008.jpg")
    (run / "results" / "agent3_results.txt").write_text("\n".join(a3) + "\n")

    got = {r["photo"]: r for r in S.score_rows(answers, [run])}
    want = {  # photo: (row, priced, part, number)
        "IMG_0101.JPG": ("not right", True, "right", "wrong"),
        "IMG_0102.JPG": ("right", True, "right", "right"),
        "IMG_0103.JPG": ("not right", True, "right", "missing"),
        "IMG_0104.JPG": ("right", True, "right", "right"),
        "IMG_0105.JPG": ("right", True, "right", "right"),
        "IMG_0106.JPG": ("not right", True, "right", "extra"),
        "IMG_0107.JPG": ("not right", True, "wrong", "right"),
        "IMG_0108.JPG": ("not right", False, "no line", ""),
        "IMG_0109.JPG": ("right", True, "right", ""),
    }
    for photo, w in want.items():
        r = got.get(photo, {})
        check(f"--all {photo}", (r.get("result"), r.get("priced"), r.get("part"), r.get("number")), w)
    check("--all: a photo with no answer is listed, not scored", got.get("IMG_0999.JPG", {}).get("result"), "no answer")
    other_cars = [dict(answers[2], car="HONDA CR-V 2008"), dict(answers[2], car="MAZDA CX-5 2013")]
    guessed = {r["photo"]: r for r in S.score_rows(other_cars, [run])}["IMG_0103.JPG"]
    check("--all: a photo answered for other cars only says which it was scored as", guessed.get("note"),
          "answered for more than one car: scored as HONDA CR-V 2008")
    check("--all: in the runs' order", [r["photo"] for r in S.score_rows(answers, [run])][:3],
          ["IMG_0101.JPG", "IMG_0102.JPG", "IMG_0103.JPG"])

    text = S.rows_summary(got.values())
    check("--all summary: rows right", "4 of 9 rows right" in text, True)
    check("--all summary: numbers", "Numbers right: 4 of 7 (wrong 1, missing 1, extra 1)" in text, True)
    check("--all summary: parts", "Right part: 7; wrong part: 1" in text, True)
    check("--all summary: rows right as a share", "4 of 9 rows right (44%)" in text, True)
    check("--all summary: no line, split", "no line (FAILED): 1 (fallback with look-alikes 1, a service down" in text, True)
    check("--all summary: no answer", "1 photos with no answer key row" in text, True)

    # the null part score (no --all) scores only the answer key's null part rows
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        S.main([str(key), str(run)])
    check("null part score: only null part rows", out.getvalue().count("| IMG_01"), 1)


def line_number_checks():
    check("number at the end", S.line_number("KIA VENGA 2012 - Front Abs Sensor 956801P000"), "956801P000")
    check("no number", S.line_number("KIA VENGA 2012 - Seat Belt Stalk Buckle"), None)
    check("a car word is not a number", S.line_number("HONDA CR-V MK3 2008 2.2 DIESEL - Horn"), None)
    check("short codes count", S.line_number("HONDA CR-V - General Purpose Relay G8HLH71"), "G8HLH71")
    check("5 digits count (and are wrong for a longer right number)",
          S.line_number("KIA VENGA - Front Abs Sensor 95680"), "95680")
    check("a year range is not a number", S.line_number("KIA VENGA - Fuse Box Lid 2010-2015"), None)
    check("a tyre size is not a number", S.line_number("MAZDA 6 - Alloy Wheel 205/55R16"), None)


def hand_checked_checks():
    """The hand-checked answers (JSON lines) load as answer key rows, and a row with no right words is judged by
    its part name."""
    key = TMP / "hand-checked.jsonl"
    rows = [{"photo": "0164.JPEG", "photo_sha256": "ab", "car": "MAZDA 6 MK2 2008", "part_name": "Light Control Module Relay",
             "part_number": "GS1G 67890A", "price": "29.99", "null_part": False, "skipped": False, "set": "working",
             "confirmed": "yes", "fast_check": True},
            {"photo": "014.JPEG", "car": "MAZDA 6 MK2 2008", "part_name": "Bumper Mounting Bracket", "part_number": "none",
             "null_part": True, "skipped": False, "set": "exam", "confirmed": "yes"},
            {"photo": "015.JPEG", "car": "MAZDA 6 MK2 2008", "part_name": "", "part_number": "", "skipped": True}]
    key.write_text("".join(json.dumps(r) + "\n" for r in rows))
    got = S.load_answer_key(key)
    check("hand-checked: skipped photos left out", [a["photo"] for a in got], ["0164.JPEG", "014.JPEG"])
    check("hand-checked: number as BEAR writes it", got[0]["right_numbers"], ["GS1G67890A"])
    check("hand-checked: none", got[1]["right_numbers"], [])
    check("hand-checked: set, fast check, sha", (got[1]["set"], got[0]["fast_check"], got[0]["photo_sha256"]),
          ("exam", True, "ab"))
    check("hand-checked: the repo's answers load", all(a["confirmed"] for a in S.load_answer_key(
        ROOT / "docs" / "hand-checked-answers.jsonl")), True)

    car = "MAZDA 6 MK2 2008 - "
    check("name: every word there", S.name_right("Light Control Module Relay", car + "Light Control Module Relay GS1G67890A"), True)
    check("name: plural endings don't matter", S.name_right("Steering Wheel Button Switches", car + "Steering Wheel Button Switch"), True)
    check("name: -es plurals", (S.name_right("Coolant Hose", car + "Coolant Hoses"), S.name_right("Brake Pipes", car + "Brake Pipe")),
          (True, True))
    check("name: a missing word is a different name", S.name_right("White Fuel Filler Flap", car + "Fuel Filler Flap"), False)
    check("name: the car half doesn't count", S.name_right("Mazda Relay", "MAZDA 6 - Light Relay"), False)
    check("title: clean", S.title_result(car + "Fuel Cap"), "clean")
    check("title: over 80", S.title_result("X" * 81), "over 80 (81)")
    check("title: a car-card label left in", S.title_result("KIA VENGA ENGINE CODE: G4FA - Fuel Cap"),
          "label left in (ENGINE CODE)")

    run = make_run("mazda-6-mk2-2008-555/H1", [], [line("001.jpg", "MAZDA 6 RELAY", 1, "GS1G67890A"),
                                                line("002.jpg", "MAZDA 6 BUMPER BRACKET", 2)], {})
    (run / "results" / "agent3_results.txt").write_text(
        f"{car}Light Control Module Relay GS1G67890A | 29.99 | 1 | u | 001.jpg\n"
        f"{car}Bumper Bracket | 19.99 | 1 | u | 002.jpg\n")
    (run / "spend.jsonl").write_text('{"cost": 0.004}\n{"cost": 0.002}\n')
    answers = [dict(a, photo=p) for a, p in zip(got, ("001.jpg", "002.jpg"))]
    scored = {r["photo"]: r for r in S.score_rows(answers, [run])}
    check("--all hand-checked: right by name and number", (scored["001.jpg"]["result"], scored["001.jpg"]["part"]),
          ("right", "right"))
    check("--all hand-checked: name differs", (scored["002.jpg"]["result"], scored["002.jpg"]["part"]),
          ("not right", "name differs"))
    check("cost from spend.jsonl", S.run_cost([run]), (0.006, True))
    text = S.rows_summary(scored.values(), S.run_cost([run]))
    check("--all summary: cost per part", "$0.0060, $0.00300 a part" in text, True)
    check("--all summary: clean titles", "Clean titles: 2 of 2" in text, True)


if __name__ == "__main__":
    answer_key_file_checks()
    words_checks()
    score_checks()
    whole_run_checks()
    line_number_checks()
    hand_checked_checks()
    if FAILS:
        print("\n".join(FAILS))
        sys.exit(f"null part scoring checks: {len(FAILS)} failed")
    print("null part scoring checks: all passed")
