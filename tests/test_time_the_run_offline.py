#!/usr/bin/env python3
"""Checks tests/time_the_run.py, the tool that times a folder through the /run steps: its report adds up,
it sees the calls each kind of part makes, and it fails when a part is priced wrong. Uses waits 50 times
shorter than the server's, so it takes seconds.

usage: python3 tests/test_time_the_run_offline.py
"""
import contextlib, io, json, sys, tempfile, time, urllib.error
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import time_the_run as t  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"{'ok  ' if ok else 'FAIL'}  {name}" + (f": {detail}" if detail and not ok else ""))
    if not ok:
        failures.append(name)


QUICK = 50
reports = {}
for kind in ("run", "sheet"):
    r, lines = t.time_folder(kind, 8, QUICK)
    reports[kind] = r
    steps = {x["step"]: x for x in r["steps"]}
    check(f"{kind}: every part has a finished line", len(lines) == 8)
    check(f"{kind}: the steps add up to the whole folder", abs(sum(x["time"] for x in r["steps"]) - r["total"]) < 0.01,
          f"{sum(x['time'] for x in r['steps']):.3f} vs {r['total']:.3f}")
    check(f"{kind}: each step's models, eBay and nothing add up to the step",
          all(abs(x["models"] + x["ebay"] + x["own"] - x["time"]) < 0.001 for x in r["steps"]))
    check(f"{kind}: the fastest possible is no more than it took", 0 < r["fastest"] <= r["total"] + 0.001)
    check(f"{kind}: pricing is timed", "Pricing on eBay" in steps and steps["Pricing on eBay"]["time"] > 0)
    check(f"{kind}: the names are timed", steps.get("Names and spreadsheet", {}).get("models", 0) > 0)
    if kind == "run":   # a number on a #part-id card is never a hard read
        check("run: a hard read is among the slowest parts", any(x["kind"] == "hard" for x in r["slowest"]),
              str([x["kind"] for x in r["slowest"]]))
    check(f"{kind}: the photo check and Jev are counted", {"photo check", "Jev", "eBay search"} <= set(r["calls"]))

check("a car channel folder reads its photos", "Reading photos" in {x["step"] for x in reports["run"]["steps"]}
      and reports["run"]["calls"]["photo read"]["calls"] >= 8)
check("a no-number photo is read four ways (upright, then turned)",
      reports["run"]["calls"]["photo read"]["calls"] == 8 + 3 * sum(1 for p in t.parts_for(8) if p[1] == "none"))
check("a #part-id folder reads no photo", "photo read" not in reports["sheet"]["calls"]
      and "Reading photos" not in {x["step"] for x in reports["sheet"]["steps"]})
check("the mix has every kind of part", {p[1] for p in t.parts_for(8)} == {"clear", "hard", "none"})

parts = t.parts_for(3)
good = [f"{p} | {'' if k == 'none' else n} | FORD FOCUS {name} | 33546 | 34.99 | https://www.ebay.co.uk/itm/1"
        for p, k, name, n in parts]
t.check_lines("run", parts, good)
for bad, why in ((good[:2] + [f"{parts[2][0]} | FAILED | Agent 1 | Could Not Produce Clear Part Number"], "a FAILED row"),
                 ([good[0].replace(parts[0][3], "WRONG1"), *good[1:]], "the wrong number")):
    try:
        t.check_lines("run", parts, bad)
        check(f"{why} fails the timing", False)
    except AssertionError:
        check(f"{why} fails the timing", True)

try:
    t.World(parts, t.Clock(QUICK)).chat("m", [], tag="something_new")
    check("a model call with no stand-in fails loudly", False)
except AssertionError:
    check("a model call with no stand-in fails loudly", True)

with tempfile.TemporaryDirectory() as d:
    saved = Path(d) / "before.json"
    out = io.StringIO()
    with patch.object(sys, "argv", ["time_the_run.py", "--parts", "3", "--folder", "sheet", "--quick", str(QUICK),
                                    "--save", str(saved)]), contextlib.redirect_stdout(out):
        t.main()
    check("--save keeps the numbers", "sheet" in json.loads(saved.read_text()))
    out = io.StringIO()
    with patch.object(sys, "argv", ["time_the_run.py", "--parts", "3", "--folder", "sheet", "--quick", str(QUICK),
                                    "--compare", str(saved)]), contextlib.redirect_stdout(out):
        t.main()
    check("--compare shows the change since then", "s)" in out.getvalue() and "Pricing on eBay" in out.getvalue())

# Parallel hard-read rescue and eBay verify keep exact candidate order while running at once.
retry_hard_reads, check_on_ebay, c = t.run.retry_hard_reads, t.run.check_on_ebay, t.c
s1_hard = {"candidates": [{"text": "0165-18", "role": "primary"}]}
cands = retry_hard_reads.rescue_candidates(s1_hard)[:8]
with patch.object(retry_hard_reads, "rescue_candidates", return_value=cands):
    def fake_ebay_for(text, quick=False):
        time.sleep(0.04)
        if text == cands[2][0]:
            return None, "HTTPError"
        return ([{"title": f"VW {text}"}], None) if text in (cands[1][0], cands[5][0]) else ([], None)
    errs = []
    t0 = time.perf_counter()
    with patch.object(check_on_ebay, "ebay_for", side_effect=fake_ebay_for):
        found = retry_hard_reads.rescue(s1_hard, "VW", errs)
    dt = time.perf_counter() - t0
    check("rescue runs look-alikes in parallel", dt < 0.22, f"took {dt:.3f}s for 8x0.04s")
    check("rescue keeps candidate order", [x["text"] for x in found] == [cands[1][0], cands[5][0]],
          f"{[x['text'] for x in found]} vs {[cands[1][0], cands[5][0]]}")
    check("rescue keeps errors in order", errs == [f"{cands[2][0]}: HTTPError"], str(errs))

# Many searches run at once, so eBay can be found down while one search is mid-retry: it stops retrying then.
calls = []


def down_mid_search(req, timeout=None):
    calls.append(req.full_url)
    c._ebay_fails[0] = c.EBAY_DOWN_AFTER   # other searches found eBay down meanwhile
    raise urllib.error.URLError("timed out")


with tempfile.TemporaryDirectory() as d, patch.object(c, "CACHE", Path(d)), \
        patch.object(c, "_tok", {"v": "tok", "exp": time.time() + 3600}), \
        patch.object(c, "_ebay_fails", [0]), patch.object(c.time, "sleep", lambda s: None), \
        patch.object(c.urllib.request, "urlopen", down_mid_search):
    try:
        c._ebay_search_raw("0165-18", 200, 24, c.CAR_PARTS_CATEGORY, [0])
    except urllib.error.URLError:
        pass
    check("a search stops retrying once eBay is found down", len(calls) == 1, f"{len(calls)} tries")

# Threads that waited on an eBay login that failed get that error instead of each logging in again.
logins = []


def login_fails(req, timeout=None):
    logins.append(1)
    time.sleep(0.1)
    raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {}, io.BytesIO(b""))


with tempfile.TemporaryDirectory() as d, patch.object(c, "_tok", {"v": None, "exp": 0}), \
        patch.object(c, "_env", lambda k: "x"), patch.object(c, "CACHE", Path(d)), \
        patch.object(c.urllib.request, "urlopen", login_fails):
    def try_login(_):
        try:
            c.ebay_token()
        except RuntimeError as e:
            return str(e)
    errors = c.all_at_once(try_login, range(5), workers=5)
    check("one failed eBay login is shared by the threads waiting on it",
          (len(logins), set(errors)) == (1, {"eBay OAuth failed HTTP 401"}), f"{len(logins)} logins, {set(errors)}")

# The default test needs no compiler. Repeat with BEAR_BLOOD=on after building
# the library to check every result against the Python path in the same process.
import time_blood as b
for name, job in b.workloads(20):
    if b.bear_blood.enabled:
        b.compare(job, 1)
        check(f"Blood matches Python for {name}", True)
    else:
        check(f"offline example for {name}", bool(job()))

if b.bear_blood.enabled:
    native = b.bear_blood
    check("keep Unicode matching in Python", native.matches("STRASSE", ["Straße"]) is None)
    check("one flag per listing", native.matches("AB12", ["AB", "12", "ab-12", "AB.12"]) == bytes([0, 0, 1, 1]))
    check("keep unusual prices in Python", native.price_group([({"price": {"value": "10.001"}}, 1)]) is None)
    titles = ["BMW 3 Series - Lamp X1234", "FORD KUGA - Fan 3-Pin", "KIA RIO - Motor 12345 #2",
              "CITROËN C3 - Wing 12345", "ABC - Lamp A1234 (Spare)", "FORD  FIESTA - Switch 12345"] * 4
    check("database fields including remarks", b.parts_db.split_titles(titles) ==
          [b.parts_db.split_title(title) for title in titles])
    sheet = b.write_spreadsheet
    samples = ["↳ POSSIBLE MATCH", "↳ Wing & <Door>", "FAILED", "NO PART NUMBER", "", "Café"]
    rows = [(i, [title, price, "0012", 'https://example.org/?a=1&b="2"', "a.jpg"], False)
            for i, title in enumerate(samples) for price in ["", "10.00", "£45.99", "nan"]]
    rows.append((99, ["MALFORMED ROW", "", "", "", ""], True))
    check("Blood wrote the shaded rows", sheet._blood_rows(rows, {"a.jpg"}) is not None)
    b.compare(lambda: sheet.build_xlsx_bytes(rows, {"a.jpg"}, [{"photo": "a.jpg"}]), 1)
    check("long names, accents and part numbers stay intact",
          native.fit([("make", "KIA"), ("spec", "SPORT"), ("year", "2014")],
                     "Écu 12345", 20, b.listing_title.DROP_RANK) == "KIA 2014 - Écu 12345")

if failures:
    sys.exit(f"{len(failures)} failed: {', '.join(failures)}")
print("time_the_run offline tests passed")
