#!/usr/bin/env python3
"""Offline checks for the side-by-side runner (run_steps/side_by_side.py). No network, no cost: each "version"
of BEAR is a stand-in run.py that writes fixed lines and a fixed cost, so the test checks the runner itself:
which test parts it picks, finding photos by their bytes, spending nothing without --go, the spend cap, the
day's saved baseline being reused, and the scorecard.

usage: python3 tests/test_side_by_side_offline.py
"""
import contextlib, hashlib, io, json, os, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="bear-side-by-side-test-"))
sys.path.insert(0, str(ROOT / "run_steps"))
import side_by_side as B  # noqa: E402

FAILS = []
CAR = "MAZDA 6 MK2 2008 SEDAN 2.5 PETROL"


def check(what, got, want):
    if got != want:
        FAILS.append(f"{what}: got {got!r}, want {want!r}")


# A stand-in run.py: lines from lines.json in its code folder, a cost of $0.002 a photo, and one run counted
# in runs.count (so a version that isn't run again can be seen).
FAKE_RUN = '''import json, os, sys
from pathlib import Path
here = Path(__file__).resolve().parent.parent
photos, car, out = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
lines = json.loads((here / "lines.json").read_text())
names = sorted(p.name for p in photos.iterdir())
a2, a3, s1 = [], [], {}
for n in names:
    line, number, read = lines[n]
    if line:
        a2.append(f"{n} | {number} | MAZDA 6 GH {line} | 9886 | 19.99 | https://www.ebay.co.uk/itm/1")
        a3.append(f"{car} - {line} | 19.99 | 9886 | https://www.ebay.co.uk/itm/1 | {n}")
    else:
        a2.append(f"{n} | FAILED | Agent 2 | No eBay Listing Found")
        a3.append(f"FAILED - Agent 2 - No eBay Listing Found | | | | {n}")
    s1[n] = {"candidates": [{"text": read}] if read else []}
(out / "agent2_results.md").write_text("\\n".join(a2) + "\\n")
(out / "agent3_results.txt").write_text("\\n".join(a3) + "\\n")
(out / "trace.json").write_text("{}")
(out / "stage1.json").write_text(json.dumps(s1))
with open(os.environ["BEAR_SPEND_LEDGER"], "a") as f:
    for n in names:
        f.write(json.dumps({"cost": 0.002, "tag": n}) + "\\n")
with open(here / "runs.count", "a") as f:
    f.write("x")
'''


def photo(folder, name, body):
    p = TMP / "photos" / folder / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(body)
    return hashlib.sha256(body).hexdigest()


def answer(name, sha, part, number, **k):
    return dict({"photo": name, "photo_sha256": sha, "car": CAR, "part_name": part, "part_number": number,
                 "price": "19.99", "null_part": number == "none", "skipped": False, "set": "working",
                 "confirmed": "yes"}, **k)


def setup():
    s1 = photo("a", "IMG_1.JPG", b"switch photo")
    s2 = photo("b", "IMG_1.JPG", b"relay photo")       # same name, other folder: matched by its bytes
    s3 = photo("a", "IMG_3.JPG", b"handle photo")
    s4 = photo("a", "IMG_4.JPG", b"exam photo")
    s5 = photo("a", "IMG_5.JPG", b"cap photo")
    rows = [answer("IMG_1.JPG", s1, "Heated Seat Switch", "GS1D 66 420", fast_check=True),
            answer("IMG_1.JPG", s2, "Fuse Relay Box Module", "GS1D-66750A"),
            answer("IMG_3.JPG", s3, "Interior Door Handle", "none"),
            answer("IMG_4.JPG", s4, "Exam Part", "none", set="exam"),
            answer("IMG_5.JPG", s5, "Fuel Cap", "none"),
            answer("IMG_6.JPG", "0" * 64, "Skipped Part", "none", skipped=True)]
    key = TMP / "answers.jsonl"
    key.write_text("".join(json.dumps(r) + "\n" for r in rows))
    return key, (s1, s2, s3)


# What each stand-in version gives each photo: (finished line's part half, agent2 number, what was read).
# The second IMG_1.JPG is laid out as <sha8>-IMG_1.JPG (two photos of one car share a name).
BEFORE = {"IMG_1.JPG": ("Heated Seat Switch GS1D66420", "GS1D66420", "GS1D66420"),
          "IMG_3.JPG": ("Interior Door Handle", "", ""),
          "IMG_5.JPG": ("Fuel Cap", "", "")}
AFTER = {"IMG_1.JPG": ("Heated Seat Switch GS1D66470", "GS1D66470", "GS1D66420"),   # look-alike: worse
         "IMG_3.JPG": ("Interior Door Handle", "", ""),
         "IMG_5.JPG": ("Fuel Cap", "", "")}


def install_versions(relay_before, relay_after):
    """Stand-in code for two commits; commit_of gives each ref its own 40-character commit."""
    codes = {}
    for ref, lines in (("before", BEFORE), ("after", AFTER), ("after2", AFTER)):
        commit = hashlib.sha1(ref.encode()).hexdigest()
        lines = dict(lines)
        codes[commit] = lines
        codes[commit]["relay"] = relay_before if ref == "before" else relay_after

    def export_code(commit, dest, cache):
        (dest / "run_steps").mkdir(parents=True, exist_ok=True)
        (dest / "run_steps" / "run.py").write_text(FAKE_RUN)
        lines = dict(codes[commit])
        relay = lines.pop("relay")
        (dest / "lines.json").write_text(json.dumps(lines | {RELAY_NAME: relay}))
    B.commit_of = lambda ref: hashlib.sha1(ref.encode()).hexdigest()
    B.export_code = export_code


def main_out(*args):
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            B.main(list(args))
    except SystemExit as e:
        out.write(str(e))
    return out.getvalue()


def picking_checks(key):
    answers = B.S.load_answer_key(key)
    check("skipped photos are left out", [a["photo"] for a in answers if a["part"] == "Skipped Part"], [])
    check("working parts", [a["part"] for a in B.pick_parts(answers, "working")],
          ["Heated Seat Switch", "Fuse Relay Box Module", "Interior Door Handle", "Fuel Cap"])
    check("fast check parts", [a["part"] for a in B.pick_parts(answers, "fast")], ["Heated Seat Switch"])
    check("exam parts only on their own", [a["part"] for a in B.pick_parts(answers, "exam")], ["Exam Part"])
    unconfirmed = [dict(a, confirmed=False) for a in answers]
    check("unconfirmed answers are never test parts", B.pick_parts(unconfirmed, "working"), [])
    found, missing = B.find_photos(TMP / "photos", B.pick_parts(answers, "working"))
    check("photos found by their bytes", sorted(p.parent.name + "/" + p.name for p in found.values()),
          ["a/IMG_1.JPG", "a/IMG_3.JPG", "a/IMG_5.JPG", "b/IMG_1.JPG"])
    check("nothing missing", missing, [])


def run_checks(key, shas):
    global RELAY_NAME
    RELAY_NAME = f"{shas[1][:8]}-IMG_1.JPG"
    install_versions(("", "", ""), ("Fuse Relay Box Module GS1D66750A", "GS1D66750A", "GS1D66750A"))
    out = TMP / "out"
    common = ["--before", "before", "--photos", str(TMP / "photos"), "--key", str(key), "--out", str(out)]
    os.environ.update({k: "test" for k in B.KEYS})

    check("exam parts need --milestone", "add --milestone" in main_out(*common, "--after", "after", "--parts", "exam"), True)
    text = main_out(*common, "--after", "after")
    check("without --go: the estimate", "Estimated model credit: about" in text, True)
    check("without --go: nothing run", (out / "code").exists(), False)
    check("without --go: says so", "Nothing run and nothing spent" in text, True)

    text = main_out(*common, "--after", "after", "--cap", "0.001", "--go")
    check("the cap stops the second version", "Stopped: the spend cap" in text, True)

    text = main_out(*common, "--after", "after", "--go")
    day = next((out).glob("20*")).name
    card = text[text.index("## Side-by-side"):]
    check("scorecard: fully right", "| **Fully right** | 75% | 75% |" in card, True)
    check("scorecard: right number", "| Right number | 100% | 75% |" in card, True)
    check("scorecard: fixed part listed", "### Fixed (1)" in card and "Fuse Relay Box Module |" in card, True)
    check("scorecard: worse part listed", "### Got worse (1)" in card and "(look-alike swap)" in card, True)
    check("scorecard: causes", "| not priced: right number never read | 1 | 0 |" in card, True)
    check("scorecard: cost per part", "| Cost per part | 0.15p | 0.15p |" in card, True)
    check("scorecard saved", len(list((out / day / "working").glob("scorecard-*.md"))), 1)

    before_code = out / "code" / B.commit_of("before")[:12]
    runs_before = (before_code / "runs.count").read_text()
    main_out(*common, "--after", "after2", "--go")
    check("the day's saved baseline is reused, not run again", (before_code / "runs.count").read_text(), runs_before)


def cut_short_checks():
    """A run that hits the spend cap (or a bad key) is never kept as finished, so it is never a saved baseline."""
    code = TMP / "capped-code"
    (code / "run_steps").mkdir(parents=True)
    (code / "run_steps" / "run.py").write_text(
        "import sys; from pathlib import Path\n"
        "Path(sys.argv[3], 'agent2_results.md').write_text('001.jpg | FAILED | Agent 2 | Spend Limit Reached\\n')\n")
    photos = TMP / "capped-photos"
    photos.mkdir()
    run = TMP / "capped-run" / "run"
    check("a capped run is not finished", B.run_folder(code, photos, CAR, run, 0.01), False)
    check("a capped run is not kept as done", B.is_done(run), False)


def score_checks(key):
    check("cause: a number one or two letters off is a look-alike swap",
          B.cause({"priced": True, "number": "wrong", "right_numbers": ["GS1D66420"], "line": "X - Switch GS1D66470"}),
          "look-alike swap")
    check("cause: right number read but not used",
          B.cause({"priced": True, "number": "missing", "right_numbers": ["GS1D66420"], "line": "X - Switch",
                   "right_read": True}), "right number read, another used")
    check("cause: not priced, split by why", [B.cause(dict(r, priced=False)) for r in (
        {"unpriced": "error", "right_numbers": ["A"]}, {"right_numbers": []}, {"right_numbers": ["A"], "right_read": True})],
        ["not priced: a service was down", "not priced: null part", "not priced: right number read"])
    check("cause: never read", B.cause({"priced": True, "number": "missing", "right_numbers": ["GS1D66420"],
                                        "line": "X - Switch"}), "wrong read")
    check("cause: wrong listing on a null part", B.cause({"priced": True, "number": "right", "part": "wrong",
                                                          "null_part": True}), "null part ID guess")
    check("cause: title", B.cause({"priced": True, "number": "right", "part": "right", "title": "over 80 (91)"}),
          "title layout")


if __name__ == "__main__":
    k, shas = setup()
    picking_checks(k)
    run_checks(k, shas)
    cut_short_checks()
    score_checks(k)
    if FAILS:
        print("\n".join(FAILS))
        sys.exit(1)
    print("side-by-side checks: all passed")
