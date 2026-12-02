#!/usr/bin/env python3
"""Offline checks for the null part scoring tool (run_steps/score_null_parts.py). No network, no cost:
made-up run folders and a made-up answer key go in, the result for each photo and the counts come out.

A line is right when the listing is the same kind of part for the same car model (owner, 29 Nov 2026):
an answer key row says which listings count (their eBay numbers) and which title words do.

usage: python3 tests/test_score_null_parts_offline.py
"""
import json, sys, tempfile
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

| Photo | Car | Part | Right listings | Right words | Wrong words | Confirmed |
|---|---|---|---|---|---|---|
| IMG_0001.JPG | MAZDA 6 MK2 2008 | door handle | | door handle; door pull | MK3, pair | yes |
| IMG_0002.JPG | MAZDA 6 MK2 2008 | towing eye | 555 | | | yes |
| IMG_0003.JPG | MAZDA 6 MK2 2008 | fuel cap | | fuel cap | | yes |
| IMG_0004.JPG | MAZDA 6 MK2 2008 | wiper arm | | wiper arm | | no |
| IMG_0005.JPG | MAZDA 6 MK2 2008 | badge | 777 | badge | | yes |
| IMG_0006.JPG | MAZDA 6 MK2 2008 | grab handle | | grab handle | MK3 | yes |
| IMG_0007.JPG | MAZDA 6 MK2 2008 | bonnet stay | | bonnet stay | | yes |
| IMG_0008.JPG | MAZDA 6 MK2 2008 | boot handle | | boot handle | | yes |
| 004.jpg | FORD FOCUS MK3 2012 | cup holder | | cup holder | | yes |
| IMG_0010.JPG | FORD FOCUS MK3 2012 | sun visor | | sun visor | | yes |
| IMG_0011.JPG | FORD FOCUS MK3 2012 | mirror glass | | mirror glass | | yes |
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
    bad.write_text("| Photo | Car | Part | Right listings | Right words | Wrong words | Confirmed |\n|---|---|---|---|---|---|---|\n"
                   "| IMG_9.JPG | MAZDA 6 | badge | | | | yes |\n")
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
    # Only answers the owner has checked are scored, so the key must stay big and varied enough to trust.
    check("every answer is confirmed", [r["photo"] for r in rows if not r["confirmed"]], [])
    check("at least 40 answers", len(rows) >= 40, True)
    check("at least 4 cars", len({r["car"] for r in rows}) >= 4, True)


if __name__ == "__main__":
    answer_key_file_checks()
    words_checks()
    score_checks()
    if FAILS:
        print("\n".join(FAILS))
        sys.exit(f"null part scoring checks: {len(FAILS)} failed")
    print("null part scoring checks: all passed")
