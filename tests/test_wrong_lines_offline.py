#!/usr/bin/env python3
"""Replay of the wrong lines from issue #69 (every line is right, or it is not there).

tests/data/wrong_lines.json holds what the server saved for 22 parts: all 16 photos of Mazda run 196
(folder Q194, with the ECU written as "Throttle Body K4238" and the bumper bracket as "Bonnet Lock Latch
Trim K3006") and 6 more wrong lines from other runs. eBay, Jev and the photo check answer from the saved
data, so this is free and needs no network. Checked:
  1. none of the 8 wrong lines can come back; each goes to no-number pricing instead (which finds nothing here,
     because its eBay searches were never saved, so the row is FAILED);
  2. the other 14 lines of run 196 come out exactly as before;
  3. the wrong lines that Jev's "no" or the brand filter stop on their own stay stopped even if the
     new part-type check and the photo check wrongly say yes;
  The part-type check rejects only numbers whose listings are a mix of parts; whether the part is a
  different one from what the photo read says is left to the photo check (live test, 28 Nov 2026).
  4. the run notes says what each check did (brand_dropped, veto_all, gate, type_check, to_stage4).

usage: python3 tests/test_wrong_lines_offline.py
"""
import json, os, sys, tempfile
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
        self.listings = {k.upper().strip(): v for k, v in case["chosen_listings"].items()}
        self.gate = {t: ok for t, ok in case.get("gate") or []}
        f = [x.strip() for x in case["old_line"].split("|")]
        self.old_title = f[2] if f[1] != "FAILED" else None

    def ebay_for(self, text, quick=False):
        """The saved listings of the number BEAR chose, for exactly that reading; any other reading
        was not saved, so here it is not on eBay."""
        return [dict(it) for it in self.listings.get(text.upper().strip(), [])], None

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
    """The line without the category (older runs did not write it)."""
    f = [x.strip() for x in line.split("|")]
    return [f[0], f[1], f[2].replace("|", " "), f[-2], f[-1]] if len(f) >= 5 and f[1] != "FAILED" else f


def digit_readings():
    """A digits-only reading counts a listing only where it stands as a number of its own, and a 5-digit one is
    still reported by the eBay check but tried after the others, so it is the fallback when they fail."""
    good = ["RELAY 12345 OEM", "CLUSTER 12345-ABC", "PUMP 123.45", "PUMP 12 - 345", "PUMP 12\u2013345",
            "ECU P/N12345", "ECU pn12345"]
    bad = ["CLUSTER 12345TF0", "BALLAST 8912345", "GASKET HR12345", "ECU XPN12345", "ECU 12345KF"]
    saved = c.ebay_search_raw
    c.ebay_search_raw = lambda q, **k: [{"itemId": t, "title": t} for t in good + bad]
    try:
        check("whole numbers only", [it["title"] for it in R.check_on_ebay.ebay_for("12345")[0]], good)
    finally:
        c.ebay_search_raw = saved

    tried = []
    s1 = {"candidates": [{"text": "78100", "role": "primary"}, {"text": "HR0359478", "role": "secondary"}]}
    saved = c.ebay_search_raw, R.pick_and_price.choose_number, R.check_number
    c.ebay_search_raw = lambda q, **k: [{"itemId": q, "title": f"HONDA CLUSTER {q}"}] if q in ("78100", "HR0359478") else []
    R.pick_and_price.choose_number = lambda s1, live, vehicle: (live[0], {"method": "jev", "confidence": 0.9,
                                                                          "probs": {"R1": 0.8, "R2": 0.2}})
    R.check_number = lambda s1, v, *a: tried.append(v["text"])   # every number fails its checks
    try:
        _, tr = R.process_number("001.jpg", s1, "HONDA CR-V", "HONDA")
    finally:
        c.ebay_search_raw, R.pick_and_price.choose_number, R.check_number = saved
    check("5 digits tried last, not dropped", tried, ["HR0359478", "78100"])
    check("run notes: what was put last", tr.get("five_digit_last"), ["78100"])
    check("run notes: its listing count stays", [v["n"] for v in tr["verified"] if v["text"] == "78100"], [1])


def main():
    digit_readings()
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
        else:
            check(f"{where}: right line unchanged", same_part_line(line), same_part_line(case["old_line"]))
            check(f"{where}: passed the part-type check", [t["ok"] for t in tr["type_check"]][-1:], [True])
    # Jev's "no" (fix 1) and the brand filter (fix 2) stop these even if the two new checks say yes
    for case in DATA:
        if case["wrong"] and case["photo_shows"] in ("engine ECU", "front bumper side bracket",
                                                     "exhaust manifold", "fuel pressure sensor"):
            line, tr = replay(case, trusting=True)
            check(f'{case["run"]} {case["photo"]}: stopped without the new checks',
                  same_part_line(line) == same_part_line(case["old_line"]), False)
    by = {(c_["run"].split("/")[1], c_["photo"]): c_ for c_ in DATA}
    _, tr = replay(by[("196-20261115-060301", "014.jpeg")])
    check("ECU: K4238 failed the part-type check", [t["text"] for t in tr["type_check"] if not t["ok"]], ["K4238"])
    _, tr = replay(by[("196-20261115-060301", "014.jpeg")], trusting=True)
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
    if "-v" in sys.argv:
        for where, old, new in rows:
            print(f"{where}\n  old: {old}\n  new: {new}")


if __name__ == "__main__":
    main()
    if FAILS:
        print("\n".join(FAILS))
        sys.exit(f"wrong-line checks: {len(FAILS)} failed")
    print("wrong-line checks: all passed")
