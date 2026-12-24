#!/usr/bin/env python3
"""Replay of the wrong lines from issue #69 (every line is right, or it is not there).

tests/data/wrong_lines.json holds what the server saved for 22 parts: all 16 photos of Mazda run 196
(folder Q194, with the ECU written as "Throttle Body K4238" and the bumper bracket as "Bonnet Lock Latch
Trim K3006") and 6 more wrong lines from other runs. eBay, Jev and the photo check answer from the saved
data, so this is free and needs no network. Checked:
  1. none of the 8 wrong lines can come back; each goes to no-number pricing instead (which finds nothing here,
     because its eBay searches were never saved, so the row is FAILED);
  2. the other lines of run 196 come out exactly as before, but for one whose clearly read number was swapped for
     another by the search by photo;
  3. the wrong lines that Jev's "no" or the brand filter stop on their own stay stopped even if the
     new part-type check and the photo check wrongly say yes;
  The part-type check rejects only numbers whose listings are a mix of parts; whether the part is a
  different one from what the photo read says is left to the photo check (live test, 28 Nov 2026).
  4. the run notes says what each check did (brand_dropped, veto_all, gate, type_check, to_stage4).
Also: a Kia dash vent's number printed over two label lines ("84775" over "1P0001S") is searched as one,
whichever line the photo reader wasn't sure of, with its end letters kept when sellers list them, and one
line of it is never priced on its own once eBay has the whole number. And the part's main number is the only
one used: nothing replaces it when it is on eBay, and no side code stands in for it when it isn't.

usage: python3 tests/test_wrong_lines_offline.py
"""
import itertools, json, os, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="bear-wrong-lines-"))
os.environ["BEAR_SPEND_LEDGER"] = str(TMP / "spend.jsonl")   # never the real call log
os.environ.pop("BEAR_NO_NUMBER", None)                       # no-number pricing on
os.environ["BEAR_NULL_PART_ID"] = "off"                      # checks which rows reach no-number pricing
sys.path.insert(0, str(ROOT / "run_steps"))
import ebay_and_ai as c  # noqa: E402
import run as R  # noqa: E402

DATA = json.loads((ROOT / "tests/data/wrong_lines.json").read_text())["cases"]
FAILS = []


def check(what, got, want):
    if got != want:
        FAILS.append(f"{what}: got {got!r}, want {want!r}")


class Replay:
    """eBay, Jev and the photo check for one saved part. trusting=True: the two new checks (part type,
    photo) say yes to everything, to see what the other fixes stop on their own."""

    def __init__(self, case, trusting=False):
        self.case, self.trusting = case, trusting
        self.listings = {c.norm(k): v for k, v in case["chosen_listings"].items()}
        self.gate = {t: ok for t, ok in case.get("gate") or []}
        f = [x.strip() for x in case["old_line"].split("|")]
        self.old_title = f[2] if f[1] != "FAILED" else None

    def ebay_for(self, text, quick=False):
        """The saved listings of the number BEAR chose, however its reading is spaced; any other reading
        was not saved, so here it is not on eBay."""
        return [dict(it) for it in self.listings.get(c.norm(text), [])], None

    def corroborate(self, photo, chosen, raws):
        st = self.case.get("image_corroboration")
        return tuple(st) if st else ("none", None)

    def visual_gate(self, photo, reading):
        if self.trusting:
            return True
        want = (self.case.get("expected_gate") or {}).get(reading["text"])
        if want is not None:
            return want
        return self.gate.get(reading["text"], True)   # not asked then: the photo check says yes

    def numbers_of(self, titles):
        for num, L in self.case["chosen_listings"].items():
            if [(it.get("title") or "")[:110] for it in L[:len(titles)]] == titles:
                return num, L
        return None, []

    def jev(self, state, qs, tag="", assets=None):
        if tag == "choose_number":
            want = (self.case.get("choose") or {}).get("text")
            pick = next((k for k, r in state["readings"].items() if r["reading"] == want), "R1")
            return {"answers": {"number": {"type": "choice", "choice": pick, "confidence": 0.9,
                                           "probabilities": {k: float(k == pick) for k in state["readings"]}}}}
        if tag == "type_check":
            num, _ = self.numbers_of(list(state["listings_with_this_number"].values()))
            want = {"same_as_photo": 0.9, "one_part": 0.9} if self.trusting or not num else \
                self.case["expected_type_check"][num]
            return {"answers": {k: {"type": "noul", "noul": want[k]} for k in qs}}
        if tag == "listing_match":
            titles = list(state["listings"].values())
            _, L = self.numbers_of([t[:110] for t in titles])
            return {"answers": {f"L{i+1}": {"type": "noul", "noul": L[i]["jev_listing_match"]} for i in range(len(titles))}}
        if tag == "best_title":
            cands = state["candidate_titles"]
            pick = next((k for k, t in cands.items() if t.replace("|", " ") == self.old_title), "T1")
            return {"answers": {"title": {"type": "choice", "choice": pick, "confidence": 0.9}}}
        raise AssertionError(f"unexpected Jev call {tag}")


def replay(case, trusting=False):
    rp = Replay(case, trusting)
    saved = (R.check_on_ebay.ebay_for, R.possible_matches.corroborate, R.retry_hard_reads.visual_gate, c.jev, c.ebay_search_raw,
             R.price_without_number.possible_matches.search_by_image)
    R.check_on_ebay.ebay_for, R.possible_matches.corroborate, R.retry_hard_reads.visual_gate, c.jev = rp.ebay_for, rp.corroborate, rp.visual_gate, rp.jev
    c.ebay_search_raw = lambda *a, **k: []              # no-number pricing's searches were never saved
    R.price_without_number.possible_matches.search_by_image = lambda *a, **k: []
    try:
        photo = TMP / case["photo"]
        return R.process(case["photo"], case["s1"], case["vehicle"], case["vehicle"].split()[0], photo)
    finally:
        (R.check_on_ebay.ebay_for, R.possible_matches.corroborate, R.retry_hard_reads.visual_gate, c.jev, c.ebay_search_raw,
         R.price_without_number.possible_matches.search_by_image) = saved


def same_part_line(line):
    """The line without the category (older runs did not write it), its number however it is spaced."""
    f = [x.strip() for x in line.split("|")]
    return [f[0], c.norm(f[1]), f[2].replace("|", " "), f[-2], f[-1]] if len(f) >= 5 and f[1] != "FAILED" else f


def two_line_number():
    """"1P0001S" ends in the vent's colour letters, which no seller lists, so the joined number is
    also searched without them, dash between the two lines. The first line alone is a fragment of it and drops out."""
    s1 = {"candidates": [{"text": "84775", "role": "secondary"}, {"text": "1P0001S", "role": "primary"},
                         {"text": "160112", "role": "secondary"}, {"text": "A000014", "role": "secondary"}]}
    listing = {"itemId": "1", "title": "KIA VENGA AIR VENT DASH HEATER 84775-1P000 SILVER"}
    saved, c.ebay_search_raw = c.ebay_search_raw, lambda q, **k: [listing]
    try:
        live = R.pick_and_price.drop_substring_readings(R.check_on_ebay.verify(s1, "KIA"))
    finally:
        c.ebay_search_raw = saved
    check("two-line number: searched as one", [v["text"] for v in live], ["84775-1P000"])
    check("other joined codes keep their ends", "160112A000" in
          [t for t, _ in R.check_on_ebay.expand_candidates(s1)], False)

    # The reader wasn't sure of a character on either line, or both: the number sellers list is found whatever
    # the misread, with its end letters kept when sellers list them. (first line, second line) as printed and misread.
    # eBay also lists other parts with either line, as printed or misread, in their numbers: none of those is left.
    for listed, first, second in (
            ("84775-1P000", ("84775", "84175"), ("1P000", "IP000")),
            ("84775-1P000", ("84775", "84175"), ("1P0001S", "IP0001S")),        # colour letters nobody lists
            ("97490-1P000EQ", ("97490", "91490"), ("1P000EQ", "IP000EQ")),      # end letters sellers do list
            ("39794-SDA-A03", ("39794", "39194"), ("SDA-A03", "S0A-A03"))):     # Honda
        for unsure in ("neither line", "first line", "second line", "both lines"):
            lines = [{"text": wrong, "alt_readings": [right]} if unsure in (name, "both lines") else {"text": right}
                     for name, (right, wrong) in (("first line", first), ("second line", second))]
            titles = [f"PART {listed}"] + [f"OTHER {x}-9X999" for x in first] + [f"OTHER 70000 {x}" for x in second]
            saved, c.ebay_search_raw = c.ebay_search_raw, lambda q, **k: [{"itemId": t, "title": t} for t in titles]
            try:
                live = R.pick_and_price.drop_substring_readings(R.check_on_ebay.verify({"candidates": lines}, "KIA"))
            finally:
                c.ebay_search_raw = saved
            check(f"two-line number: {first[0]} over {second[0]}, unsure on {unsure}",
                  [c.norm(v["text"]) for v in live], [c.norm(listed)])
    # Neighbouring codes without a 5-digit first line are joined by their best guesses only.
    s1 = {"candidates": [{"text": "K5458"}, {"text": "59SK44", "alt_readings": ["58SK44"]}]}
    check("other neighbouring codes: best guesses only", [t for t, _ in R.check_on_ebay.expand_candidates(s1)],
          ["K5458", "59SK44", "58SK44", "K5458 59SK44"])
    # The same number read on one line as well, on its own or as a line's other reading: it stays, the lines go.
    for name, lines in (
            ("on its own", [{"text": "84775-1P000"}, {"text": "84775", "alt_readings": ["84175"]}, {"text": "1P000"}]),
            ("as another reading", [{"text": "84775", "alt_readings": ["84775-1P000", "84175"]}, {"text": "1P000"}])):
        saved, c.ebay_search_raw = c.ebay_search_raw, lambda q, **k: [
            {"itemId": t, "title": t} for t in ("84775-1P000", "84175-9X999")]
        try:
            live = R.pick_and_price.drop_substring_readings(R.check_on_ebay.verify({"candidates": lines}, "KIA"))
        finally:
            c.ebay_search_raw = saved
        check(f"two-line number: read on one line too, {name}", [v["text"] for v in live], ["84775-1P000"])
    # A very unclear label: joined searches stop at the limit, and the best guess is always searched.
    s1 = {"candidates": [{"text": "84775", "alt_readings": [str(n) for n in range(10000, 10030)]},
                         {"text": "1P0001S", "alt_readings": [f"1P{n}S" for n in range(1000, 1030)]}]}
    joined = [t for t, cand in R.check_on_ebay.expand_candidates(s1) if cand.get("role") == "joined"]
    check("two-line number: joined searches limited", (len(joined) <= 120, joined[:2]), (True, ["84775 1P0001S", "84775-1P000"]))


def cut_short_number_never_priced():
    """The whole /run path for "84775" over "1P0001S" when eBay also lists other parts with one line's readings, and
    each later step would rather have one of those: Jev's choice, the hard-read retry and the search by photo. The row
    gets the whole number, or no number when the photo check turns that down; never one line of it."""
    s1 = {"part_description": "dash vent", "candidates": [
        {"text": "84775", "alt_readings": ["84175"], "role": "primary", "legibility": "clear"},
        {"text": "1P0001S", "alt_readings": [], "role": "primary", "legibility": "clear"}]}
    titles = ["VENT 84775-1P000", "HOSE 84175-9X999", "SWITCH 70000 1P0001S", "RELAY 70000 1P00015"]

    def jev(state, qs, tag="", assets=None):
        if tag == "choose_number":
            pick = next((k for k, x in state["readings"].items() if c.norm(x["reading"]) != "847751P000"), "R1")
            return {"answers": {"number": {"type": "choice", "choice": pick, "confidence": 0.9,
                                           "probabilities": {k: float(k == pick) for k in state["readings"]}}}}
        if tag == "best_title":
            return {"answers": {"title": {"type": "choice", "choice": "T1", "confidence": 0.9}}}
        return {"answers": {k: {"type": "noul", "noul": 0.9} for k in qs}}

    saved = c.ebay_search_raw, c.jev, R.possible_matches.image_tokens, R.retry_hard_reads.visual_gate
    c.ebay_search_raw = lambda q, **k: [{"itemId": t, "title": t, "price": {"value": "24.00", "currency": "GBP"}}
                                        for t in titles]
    c.jev = jev
    R.possible_matches.image_tokens = lambda photo: {"1P0001S": 3}
    try:
        for photo_check_says, want in ((True, "84775-1P000"), (False, "FAILED")):
            R.retry_hard_reads.visual_gate = lambda photo, v: photo_check_says or c.norm(v["text"]) != "847751P000"
            line, _ = R.process_number("vent.jpg", s1, "KIA VENGA", "KIA", "vent.jpg")
            check(f"cut-short number: photo check says {photo_check_says}", line.split(" | ")[1], want)
    finally:
        c.ebay_search_raw, c.jev, R.possible_matches.image_tokens, R.retry_hard_reads.visual_gate = saved


def main_number_or_none():
    """The whole /run path when eBay also lists numbers that are not the part's. Jev and the search by photo would
    each rather have one of those, and every check says yes, so only the rules on the main number can stop them."""
    def read(*numbers, legibility="clear"):
        return {"part_description": "part", "candidates": [
            {"text": t, "role": role, "legibility": legibility, "alt_readings": guesses} for t, role, *guesses in numbers]}
    cases = [   # what, the photo read, what eBay lists, what the search by photo finds, the number used
        ("a joined number and a look-alike never replace it", read(("AJ51", "secondary"), ("156700-2560", "primary")),
         ["156700-2560", "AJ51 156700-2560", "156700-2660"], {}, "156700-2560"),
        ("the search by photo never replaces it", read(("91860-1P211", "primary")),
         ["91860-1P211", "91860-1P111"], {"918601P111": 9}, "91860-1P211"),
        ("a side code never replaces it", read(("K6021", "secondary"), ("KD49-67UC1", "primary")),
         ["K6021", "KD49-67UC1"], {}, "KD49-67UC1"),
        ("also read as a side code, without its end letters", read(("97250-1P160", "secondary"), ("97250-1P160EQ", "primary")),
         ["97250-1P160", "97250-1P150"], {}, "97250-1P160"),
        ("not on eBay: no side code", read(("KD51-67-230A", "primary"), ("K5458", "secondary")), ["K5458"], {}, "FAILED"),
        ("not on eBay: no two side codes joined", read(("78100", "primary"), ("E420", "secondary"), ("SWY", "secondary")),
         ["E420 SWY"], {}, "FAILED"),
        ("read clearly, not on eBay: no look-alike", read(("156700-2560", "primary")), ["156700-2580"], {}, "FAILED"),
        ("read clearly, not on eBay: its revision letters are left off", read(("3M51-6030-BA", "primary")),
         ["3M51-6030"], {}, "3M51-6030-BA"),
        ("read clearly: the search by photo never corrects it", read(("3M51-6030-BA", "primary")),
         ["3M51-6030", "3M51-6039-BA"], {"3M516039BA": 9}, "3M51-6030-BA"),
        ("called clear but with a second guess, neither on eBay: a look-alike is tried",
         read(("K0S3-50EK1", "primary", "K053-50EK1")), ["KD53-50EK1"], {}, "KD53-50EK1"),
        ("not read clearly, not on eBay: a look-alike is tried",
         read(("0165-18", "primary"), ("K5458", "secondary"), legibility="poor"),
         ["D165-1B", "K5458"], {}, "D165-1B"),
        ("not on eBay: no code the photo read calls unclear", read(("KD51-67-230A", "primary"), ("K5458", "unclear")),
         ["K5458"], {}, "FAILED"),
        ("too short to search: no side code", read(("KD51", "primary"), ("K5458", "secondary")), ["K5458"], {}, "FAILED"),
        ("not on eBay: no look-alike of an unclear code", read(("KD51-67-230A", "primary"), ("0165-18", "unclear"), legibility="poor"),
         ["D165-1B"], {}, "FAILED"),
        ("over two lines, both called main: never half of it", read(("LP1061", "primary"), ("KFA04", "primary")),
         ["LP1061 KFA04", "LP1061"], {}, "LP1061 KFA04"),
        ("over two lines, one called main: never half of it", read(("LP1061", "primary"), ("KFA04", "secondary")),
         ["LP1061 KFA04", "LP1061"], {}, "LP1061 KFA04"),
        ("a second guess never replaces it", read(("91860-1P211", "primary", "91860-1P111")),
         ["91860-1P211", "91860-1P111"], {}, "91860-1P211"),
        ("not on eBay: a second guess is used", read(("91860-1P211", "primary", "91860-1P111")),
         ["91860-1P111"], {}, "91860-1P111"),
        ("no main number read: a side code can be used", read(("00054X", "secondary")), ["00054X"], {}, "00054X"),
    ]

    cases += [
        ("a short code beside it is not its other line", read(("ACM33221", "primary"), ("12V", "secondary")),
         ["ACM33221", "ACM33221 12V"], {}, "ACM33221"),
        ("no main number read: a look-alike never replaces one on eBay", read(("156700-2560", "unclear"), legibility="poor"),
         ["156700-2560", "156700-2580", "156700-2660"], {}, "156700-2560"),
        ("not read clearly, on eBay without its revision letters: no look-alike",
         read(("3M51-6030-BA", "primary"), legibility="poor"), ["3M51-6030", "3M51-8030-BA", "3M51-6039-BA"],
         {"3M516039BA": 9}, "3M51-6030-BA"),
        ("on eBay without its revision letters: not a second guess that is on eBay in full",
         read(("3M51-6030-BA", "primary", "3M51-6039-BA")), ["3M51-6030", "3M51-6039-BA"], {}, "3M51-6030-BA"),
        ("a short second line, not called main: never half of it", read(("39794-SDA", "primary"), ("A03", "secondary")),
         ["39794-SDA", "39794-SDA-A03"], {}, "39794-SDA-A03"),
        ("a second line ending like a current", read(("1K0 959", "primary"), ("801A", "secondary")),
         ["1K0 959", "1K0 959 801 A"], {}, "1K0 959 801A"),
        ("a rating is not its other line, even called main", read(("ACM33221", "primary"), ("13.5V", "primary")),
         ["ACM33221", "ACM33221 13.5V"], {}, "ACM33221"),
        ("nor is a rating the photo read isn't sure of", read(("ACM33221", "unclear"), ("12V 30A", "unclear")),
         ["ACM33221", "ACM33221 12V 30A"], {}, "ACM33221"),
        ("nor is a rating under 1", read(("ACM33221", "primary"), ("0.5A", "secondary")),
         ["ACM33221", "ACM33221 0.5A"], {}, "ACM33221"),
        ("end letters on the next line, VW", read(("1K0 959 653", "primary"), ("C", "secondary")),
         ["1K0 959 653 D", "1K0959653C"], {}, "1K0 959 653C"),
        ("end letters on the next line, Ford", read(("AV6N-14A067", "unclear"), ("AB", "unclear")),
         ["AV6N-14A067", "AV6N 14A067 AB"], {}, "AV6N-14A067AB"),
        ("a side mark is not its end letters, VW", read(("1K0 959 653", "primary"), ("L", "secondary")),
         ["1K0 959 653", "1K0 959 653 L"], {}, "1K0 959 653"),
        ("a side mark is not its end letters, Ford", read(("3M51-6030", "primary"), ("RH", "secondary")),
         ["3M51-6030", "3M51-6030 RH"], {}, "3M51-6030"),
        *((f"{side} is not its end letters", read(("84775-1P000", "primary"), (side, "secondary")),
           ["84775-1P000", f"84775-1P000 {side}"], {}, "84775-1P000") for side in ("LF", "RF", "LR")),
        ("a word that starts with the letter is not its end letter", read(("3M51-6030", "primary"), ("B", "secondary")),
         ["3M51-6030 BLACK"], {}, "3M51-6030"),
        ("a number in another layout takes no end letters", read(("ACM33221", "primary"), ("AB", "secondary")),
         ["ACM33221", "ACM33221 AB"], {}, "ACM33221"),
        ("nor are the letters for its side", read(("ACM33221", "unclear"), ("LH", "unclear")),
         ["ACM33221", "ACM33221 LH"], {}, "ACM33221"),
    ]

    # Lines too long or too short to be joined on their looks: joined when sellers write them as one number, whichever
    # line is called main. eBay lists the half on its own too.
    for first, second in (("A 204 820 01", "10"), ("A", "204 820 01 10"), ("61", "35 6 943 791"), ("96 386 698", "80"),
                          ("13", "255 295"), ("28", "52 755 21R"), ("89221-0D010", "C0"), ("39794-SDA-A030", "M1")):
        whole, half = c.norm(first + second), max(first, second, key=len)   # half: other parts' listings have it too
        for roles in (("primary", "primary"), ("unclear", "unclear"),
                      ("primary", "secondary") if half == first else ("secondary", "primary")):
            s1 = read((first, roles[0]), (second, roles[1]))
            cases += [
                (f"{first} over {second} {roles}, written as one", s1, [whole, half], {}, whole),
                (f"{first} over {second} {roles}, half of the sellers write it as one", s1,
                 [whole, f"{first} {second}"], {}, whole),
                (f"{first} over {second} {roles}, most sellers write them apart", s1,
                 [whole, f"{first} {second}", f"{first}, {second}", half], {},
                 # two short lines both called main are joined on their looks, however sellers write them
                 whole if roles == ("primary", "primary") and len(c.norm(half)) < 9 else half)]
    cases += [
        ("a code sellers write beside it is not its other line", read(("GS1M 62 6K0", "primary"), ("K7400", "secondary")),
         ["GS1M626K0", "GS1M626K0 K7400"], {}, "GS1M 62 6K0"),
        ("a code only one seller adds is outvoted", read(("13 255 295", "primary"), ("AA", "secondary")),
         ["13255295", "13255295 FUSE", "13255295AA"], {}, "13 255 295"),
        *((f"a code only one seller adds to a 6-character number is outvoted: {' over '.join(t for t, _ in rows)}", read(*rows),
           ["6490X8", "6490X8 FUSE", "".join(c.norm(t) for t, _ in rows)], {}, "6490 X8")
          for code in ("AA", "01") for rows in ([("6490 X8", "primary"), (code, "secondary")],
                                                [(code, "secondary"), ("6490 X8", "primary")])),
        ("a code most sellers add", read(("13 255 295", "primary"), ("AA", "secondary")),
         ["13255295", "13255295AA", "13255295AA FUSE"], {}, "13 255 295AA"),
        ("a Mercedes number printed without its A", read(("204 820 01", "primary"), ("10", "secondary")),
         ["A2048200110", "A 204 820 01 97"], {}, "204 820 01 10"),
        ("a Mercedes number with its A on a line of its own",
         read(("A", "secondary"), ("204 820 01", "primary"), ("10", "secondary")), ["A2048200110"], {}, "204 820 01 10"),
        ("another maker's longer number is not it", read(("204 820 01", "primary"), ("10", "secondary")),
         ["204 820 01", "KD2048200110", "72048200110"], {}, "204 820 01"),
        ("written as one inside a longer number", read(("A 204 820 01", "primary"), ("10", "secondary")),
         ["A 204 820 01", "A20482001109051"], {}, "A 204 820 01"),
        ("a side mark is not its other line, even written as one", read(("06A 906 461", "primary"), ("L", "secondary")),
         ["06A906461", "06A906461L"], {}, "06A 906 461"),
        ("nor is a rating", read(("156700-2560", "primary"), ("12V", "secondary")),
         ["156700-2560", "156700256012V"], {}, "156700-2560"),
    ]

    def jev(state, qs, tag="", assets=None):
        if tag == "choose_number":
            pick = next((k for k, x in state["readings"].items() if x["vision_role"] != "primary" or "2660" in x["reading"] or "1P111" in x["reading"]), "R1")
            return {"answers": {"number": {"type": "choice", "choice": pick, "confidence": 0.9,
                                           "probabilities": {k: float(k == pick) for k in state["readings"]}}}}
        if tag == "best_title":
            return {"answers": {"title": {"type": "choice", "choice": "T1", "confidence": 0.9}}}
        return {"answers": {k: {"type": "noul", "noul": 0.9} for k in qs}}

    saved = c.ebay_search_raw, c.jev, R.possible_matches.image_tokens, R.retry_hard_reads.visual_gate
    c.jev, R.retry_hard_reads.visual_gate = jev, lambda photo, v: True
    try:
        for what, s1, listed, by_photo, want in cases:
            c.ebay_search_raw = lambda q, **k: [{"itemId": t, "title": f"PART {t}", "price": {"value": "24.00"}} for t in listed]
            R.possible_matches.image_tokens = lambda photo: by_photo
            line, _ = R.process_number("part.jpg", s1, "MAZDA CX-5", "MAZDA", "part.jpg")
            check(f"main number: {what}", c.norm(line.split(" | ")[1]), c.norm(want))

        # eBay fails on the number without its revision letters: it may well be listed, so no look-alike is used
        def family_fails(q, **k):
            if c.norm(q) == "3M516030":
                raise TimeoutError("timed out")
            return [{"itemId": "1", "title": "PART 3M51-8030-BA", "price": {"value": "24.00"}}]
        c.ebay_search_raw = family_fails
        line, _ = R.process_number("part.jpg", read(("3M51-6030-BA", "primary"), legibility="poor"), "FORD FOCUS", "FORD", "part.jpg")
        check("main number: the search without its revision letters failed", line, f"part.jpg | {R.FAIL_UN}")

        # eBay fails on two lines that may be one number: the half it does have is not used
        def whole_fails(q, **k):
            if c.norm(q) == "A2048200110":
                raise TimeoutError("timed out")
            return [{"itemId": "1", "title": "PART A 204 820 01", "price": {"value": "24.00"}}]
        c.ebay_search_raw = whole_fails
        line, _ = R.process_number("part.jpg", read(("A 204 820 01", "primary"), ("10", "secondary")), "MERCEDES VITO", "MERCEDES", "part.jpg")
        check("main number: the search for the two lines as one failed", line, f"part.jpg | {R.FAIL_UN}")

        # eBay fails on the main number itself: how many sellers write it on its own isn't known, so nothing is joined
        for number in ("13 255 295", "6490 X8"):
            def main_fails(q, **k):
                if c.norm(q) == c.norm(number):
                    raise TimeoutError("timed out")
                return [{"itemId": "1", "title": f"PART {c.norm(number)}AA", "price": {"value": "24.00"}}]
            c.ebay_search_raw = main_fails
            line, _ = R.process_number("part.jpg", read((number, "primary"), ("AA", "secondary")), "VAUXHALL CORSA", "VAUXHALL", "part.jpg")
            check(f"main number: the search for {number} failed, with a code beside it", line, f"part.jpg | {R.FAIL_UN}")
    finally:
        c.ebay_search_raw, c.jev, R.possible_matches.image_tokens, R.retry_hard_reads.visual_gate = saved


def a_few_sellers_never_add_a_code():
    """A code beside the main number is never joined to it when most sellers with that number leave the code off, however
    they write the number: every mix of its length, what they put in front of or after it, the gaps in it, the code
    printed before or after it, called a side code or a main number, and a search that fails. eBay finds each listing
    under both searches, or only under the one for what it says."""
    def cand(text, role):
        return {"text": text, "role": role, "legibility": "clear", "alt_readings": []}

    saved = c.ebay_search_raw, c.jev, R.possible_matches.image_tokens, R.retry_hard_reads.visual_gate
    c.jev = lambda state, qs, tag="", assets=None: {"answers": {
        k: {"type": "choice", "choice": "R1", "confidence": 0.9, "probabilities": {}} if q["type"] == "choice"
        else {"type": "noul", "noul": 0.9} for k, q in qs.items()}}
    R.retry_hard_reads.visual_gate, R.possible_matches.image_tokens = lambda photo, v: True, lambda photo: {}
    # each number in its parts: 5 characters up to 11
    numbers = (("649", "05"), ("6490", "X8"), ("6", "943", "791"), ("13", "255", "295"), ("8K0", "907", "063"),
               ("96", "671", "997", "80"), ("61", "35", "6", "943", "791"))
    mixes = itertools.product(numbers, ("AA", "01"), (True, False), ("secondary", "primary"),
                              (("", ""), ("GM", ""), ("6135", ""), ("", "BE"), ("", " BLACK"), ("GM ", " {code}")), ("", " ", "-"),
                              ("both", "own", "main fails", "joined fails"))
    try:
        for parts, code, after, role, (front, end), gap, ebay in mixes:
            number = " ".join(parts)
            if (len("".join(parts)) < R.check_on_ebay.WHOLE and role == "primary") or (code == "AA" and parts[0] == "8K0"):
                continue   # joined on their looks, however sellers write them (is_main_joined)
            rows = [cand(number, "primary"), cand(code, role)][::1 if after else -1]
            joined = c.norm("".join(x["text"] for x in rows))
            most, one = f"PART {front}{gap.join(parts)}{end.format(code=code)}", f"PART {joined}"

            def search(q, **k):
                if ebay == ("joined fails" if c.norm(q) == joined else "main fails"):
                    raise TimeoutError("timed out")
                titles = [most] * 3 if c.norm(q) != joined else []
                titles += [one] if ebay != "own" or c.norm(q) == joined else []
                return [{"itemId": f"{t}{n}", "title": t, "price": {"value": "24.00"}} for n, t in enumerate(titles)]
            c.ebay_search_raw = search
            line, _ = R.process_number("part.jpg", {"part_description": "part", "candidates": rows}, "BMW X5", "BMW", "part.jpg")
            want = [c.norm(number)] if ebay in ("both", "own") else [c.norm(number), "FAILED"]
            if c.norm(line.split(" | ")[1]) not in want:
                FAILS.append(f"few sellers add a code: {number}, {code} {'after' if after else 'before'} it, {role}, "
                             f"most write {most!r}, {ebay}: got {line!r}")
    finally:
        c.ebay_search_raw, c.jev, R.possible_matches.image_tokens, R.retry_hard_reads.visual_gate = saved


def every_mix_of_reads_and_listings():
    """Every mix of: the number, and the photo read's second guess at it, on eBay, not on eBay or its search failed;
    read clearly or not; called the main number or not sure; on one label line or two, either one long or short;
    and, for a Ford number, the same again for each without its revision letters. eBay always lists a side code,
    a look-alike (which the search by photo finds too) and other parts with either half of a two-line number, and
    Jev is tried picking each number it is offered."""
    pick = [0]

    def jev(state, qs, tag="", assets=None):
        if tag == "choose_number":
            keys = list(state["readings"])
            key = keys[pick[0] % len(keys)]
            return {"answers": {"number": {"type": "choice", "choice": key, "confidence": 0.4,
                                           "probabilities": {k: float(k == key) for k in keys}}}}
        if tag == "best_title":
            return {"answers": {"title": {"type": "choice", "choice": "T1", "confidence": 0.9}}}
        return {"answers": {k: {"type": "noul", "noul": 0.9} for k in qs}}

    def cand(text, role, legibility="clear", guess=None):
        return {"text": text, "role": role, "legibility": legibility, "alt_readings": [guess] if guess else []}

    def one_line(number, guess, before, after, role, legibility):
        return [cand(before, "secondary"), cand(number, role, legibility, guess), cand(after, "secondary"), cand("K5458", "secondary")]

    def two_lines(roles, first, second, guess, legibility):
        return [cand(first, roles[0], legibility), cand(second, roles[1], legibility, guess)]

    # what, the photo read, the number, the second guess, the look-alike, what else is always listed, main number read?
    mixes = []
    for legibility in ("clear", "poor"):
        for role in ("primary", "unclear"):
            for number, guess, alike, before, after in (("156700-2560", "156700-2568", "156700-2580", "AJ51", "LH"),
                                                        ("ACM33221", "ACM33Z21", "ACM3322L", "K7", "12V"),
                                                        ("3M51-6030-BA", "3M51-6039-BA", "3M51-6O30-BA", "K7", "12V")):
                for g in (None, guess):
                    mixes.append((f"{number} {role} {legibility}", one_line(number, g, before, after, role, legibility),
                                  number, g, alike, ["K5458"], role == "primary", [f"{before} {number}", f"{number} {after}"]))
        for roles in (("primary", "primary"), ("primary", "secondary"), ("secondary", "primary"), ("unclear", "unclear")):
            for g in (None, "1P008"):
                mixes.append((f"84775 over 1P000 {roles} {legibility}", two_lines(roles, "84775", "1P000", g, legibility),
                              "84775-1P000", g and "84775-1P008", "84775-1PO00", ["84775-9X999", "70000 1P000"],
                              "primary" in roles, []))
            for first, second in (("LP1061", "KFA04"), ("39794-SDA", "A03"), ("1K0 959", "653C"), ("06A", "906 461 L"),
                                  ("39794", "SDA-A030-M1"), ("1K0 959 653", "C"), ("3M51-6030", "BA")):
                mixes.append((f"{first} over {second} {roles} {legibility}", two_lines(roles, first, second, None, legibility),
                              f"{first} {second}", None, "LP1061 KFAO4", [f"{first} 9X9", f"9X9 {second}"], "primary" in roles, []))

    saved = c.ebay_search_raw, c.jev, R.possible_matches.image_tokens, R.retry_hard_reads.visual_gate
    c.jev, R.retry_hard_reads.visual_gate = jev, lambda photo, v: True
    try:
        for what, cands, number, guess, alike, always, main_read, beside in mixes:
            # everything searched for the part's own number, best first, and the number the row then shows
            searched = [(t, full) for full in (number, guess) if full
                        for t in ([full, full[:-3]] if full.endswith("-BA") else [full])]
            for found in itertools.product(("listed", "not listed", "failed"), repeat=len(searched)):
                if len(cands) == 2 and set(found) == {"not listed"}:
                    continue   # half of a two-line number that eBay doesn't have: issue 191
                unsure = guess or any(x["legibility"] == "poor" for x in cands)
                side = set() if main_read or len(cands) == 2 else {"K5458"}
                first = next(((full, how) for (_, full), how in zip(searched, found) if how != "not listed"), None)
                if first:
                    want = {"FAILED"} if first[1] == "failed" else {first[0]} | side
                else:
                    want = ({alike} if unsure else set()) | side or {"FAILED"}
                titles = always + [alike] + [t for (t, _), how in zip(searched, found) if how == "listed"]
                titles += beside if found[0] == "listed" else []
                failing = {c.norm(t) for (t, _), how in zip(searched, found) if how == "failed"}

                def search(q, **k):
                    if c.norm(q) in failing:
                        raise TimeoutError("timed out")
                    return [{"itemId": t, "title": f"PART {t}", "price": {"value": "24.00"}} for t in titles]
                c.ebay_search_raw = search
                R.possible_matches.image_tokens = lambda photo: {c.norm(alike): 9}
                for pick[0] in range(4):
                    line, _ = R.process_number("part.jpg", {"candidates": cands}, "MAZDA CX-5", "MAZDA", "part.jpg")
                    got = line.split(" | ")[1]
                    if c.norm(got) not in map(c.norm, want):
                        FAILS.append(f"mix: {what}, guess {guess}, {found}: got {line!r}, want {want}")
                        break
                if first and first[1] == "failed":
                    check(f"mix: {what}, a search failed", line, f"part.jpg | {R.FAIL_UN}")
    finally:
        c.ebay_search_raw, c.jev, R.possible_matches.image_tokens, R.retry_hard_reads.visual_gate = saved


def photo_check_replies():
    """The photo check's own call: HY4 Flash with reasoning off. Only a clear YES or NO is an answer;
    anything else is asked again, then the part's row says the model was unavailable."""
    gate, sent, replies = R.retry_hard_reads, [], []

    def fake_chat(model, messages, **kw):
        sent.append((model, kw["extra"]["reasoning"]))
        return replies.pop(0), {}

    def ask(*given):
        replies[:], sent[:] = given, []
        try:
            return gate.visual_gate("001.jpg", {"listings": [{"title": "Relay"}]})
        except RuntimeError as e:
            return R.fail_cause(e)

    real_chat, real_photo = c.chat, c.img_data_uri
    c.chat, c.img_data_uri = fake_chat, lambda path, side: "data:image/jpeg;base64,"
    try:
        for reply, want in (("YES", True), ("yes.", True), ("**YES**", True), ("The answer is YES", True),
                            ("Answer: yes", True), ("NO", False), ("**No**", False),
                            ("The answer is NO.", False)):
            check(f"photo check: a reply of {reply!r}", (ask(reply), len(sent)), (want, 1))
        for reply in ("", "I can't see the image", "YES or NO", "Yes and no.", "No idea", "Not sure",
                      "No, I cannot see the photo", "No - can't see the image", "Yes, but I am not sure"):
            check(f"photo check: {reply!r} twice", (ask(reply, reply), len(sent)), (R.FAIL_MODEL, 2))
        check("photo check: unclear, then YES", (ask("", "YES"), len(sent)), (True, 2))
        check("photo check: HY4 Flash with reasoning off", sent, [("tencent/hy4-flash", {"enabled": False})] * 2)
    finally:
        c.chat, c.img_data_uri = real_chat, real_photo


def main():
    two_line_number()
    cut_short_number_never_priced()
    main_number_or_none()
    a_few_sellers_never_add_a_code()
    every_mix_of_reads_and_listings()
    from PIL import Image
    for case in DATA:
        Image.new("RGB", (32, 32)).save(TMP / case["photo"])
    rows = []
    for case in DATA:
        where = f'{case["run"]} {case["photo"]}'
        line, tr = replay(case)
        rows.append((where, case["old_line"], line))
        if case["wrong"]:
            check(f"{where}: the wrong line is gone", same_part_line(line) == same_part_line(case["old_line"]), False)
            check(f"{where}: sent to no-number pricing", tr.get("to_stage4"), True)
            check(f"{where}: FAILED here (no-number pricing has no saved searches)", line.split("|")[1].strip(), "FAILED")
        elif case["photo"] == "005.jpeg":   # read clearly as KD49-67UC1, not on eBay: no other number is used
            check(f"{where}: a clear number is not swapped for KD4767UC1", line.split("|")[1].strip(), "FAILED")
        else:
            check(f"{where}: right line unchanged", same_part_line(line), same_part_line(case["old_line"]))
            check(f"{where}: passed the part-type check", [t["ok"] for t in tr.get("type_check") or []][-1:], [True])
    # Jev's "no" (fix 1), the brand filter (fix 2) and never using a side code stop these even if the two new
    # checks say yes
    for case in DATA:
        if case["wrong"] and case["photo_shows"] in ("engine ECU", "front bumper side bracket", "airbag impact sensor", "heater blend door motor",
                                                     "exhaust manifold", "fuel pressure sensor"):
            line, tr = replay(case, trusting=True)
            check(f'{case["run"]} {case["photo"]}: stopped without the new checks',
                  same_part_line(line) == same_part_line(case["old_line"]), False)
    by = {(c_["run"].split("/")[1], c_["photo"]): c_ for c_ in DATA}
    # K4238 as the only number read, so that it reaches the checks
    ecu = by[("196-20261115-060301", "014.jpeg")]
    ecu = {**ecu, "s1": {**ecu["s1"], "candidates": [x for x in ecu["s1"]["candidates"] if x["text"] == "K4238"]}}
    _, tr = replay(ecu)
    check("ECU: K4238 failed the part-type check", [t["text"] for t in tr["type_check"] if not t["ok"]], ["K4238"])
    _, tr = replay(ecu, trusting=True)
    check("ECU: Jev's no is final for K4238", tr["veto_all"], ["K4238"])
    _, tr = replay(by[("199-20261027-110916", "011.jpeg")])
    check("FoMoCo: dropped as a brand", tr.get("brand_dropped"), ["FoMoCo"])
    _, tr = replay(by[("196-20261115-060301", "001.jpeg")])
    check("photo check ran on a strong number too", tr["gate"]["tried"], [("KD45500U1", True)])
    # a different part from what the photo read says is the photo check's call, not the text check's
    # (live test 28 Nov: the photo read misnamed right parts), so the engine mount is stopped by the photo
    _, tr = replay(by[("199-20261027-114552", "017.jpeg")])
    check("engine mount: part-type check passes a one-part number", tr["type_check"][0]["ok"], True)
    check("engine mount: the photo check stops it", tr["gate"]["tried"][0], ("94775 03", False))
    photo_check_replies()
    if "-v" in sys.argv:
        for where, old, new in rows:
            print(f"{where}\n  old: {old}\n  new: {new}")


if __name__ == "__main__":
    main()
    if FAILS:
        print("\n".join(FAILS))
        sys.exit(f"wrong-line checks: {len(FAILS)} failed")
    print("wrong-line checks: all passed")
