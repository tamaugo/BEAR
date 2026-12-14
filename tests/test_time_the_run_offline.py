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
    check(f"{kind}: a hard read is among the slowest parts", any(x["kind"] == "hard" for x in r["slowest"]),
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

# read_all calls on_read as soon as each photo finishes so pricing starts before all reads end.
with tempfile.TemporaryDirectory() as d:
    p1, p2 = Path(d) / "001.jpg", Path(d) / "002.jpg"
    p1.write_bytes(b"a")
    p2.write_bytes(b"b")
    events = []

    def staged_read(p):
        if p.name == "002.jpg":
            time.sleep(0.08)
        return {"candidates": [{"text": p.stem}]}

    def on_read(p, data):
        events.append((p.name, time.perf_counter()))

    t0 = time.perf_counter()
    t.run.read_all([p1, p2], staged_read, on_read=on_read)
    end = time.perf_counter()
    check("on_read fires for the fast photo before the slow read finishes",
          len(events) == 2 and events[0][0] == "001.jpg" and events[0][1] < end - 0.03,
          f"events={[e[0] for e in events]}, gap={end - events[0][1] if events else 0:.3f}s")

# check_number runs part-type check, photo check and listing match in parallel while keeping exact order.
pick_and_price = t.run.pick_and_price
with tempfile.TemporaryDirectory() as d:
    photo = Path(d) / "001.jpg"
    photo.write_bytes(b"x")
    item = {"legacyItemId": "1", "title": "FORD FOCUS FUEL PUMP BM5001AB", "price": {"value": "34.99"},
            "condition": "Used", "itemWebUrl": "https://www.ebay.co.uk/itm/1"}
    v = {"text": "BM5001AB", "cand": {"role": "primary"}, "listings": [item, {**item, "legacyItemId": "2"}]}

    def slow_type(*a, **k):
        time.sleep(0.06)
        return True, {"one_part": 0.95, "ok": True}

    def slow_gate(*a, **k):
        time.sleep(0.06)
        return True

    def slow_match(*a, **k):
        time.sleep(0.06)
        return [(item, 0.95)]

    tr = {"gate": {"tried": []}, "type_check": [], "veto_all": []}
    t0 = time.perf_counter()
    with patch.object(pick_and_price, "type_check", side_effect=slow_type), \
            patch.object(retry_hard_reads, "visual_gate", side_effect=slow_gate), \
            patch.object(pick_and_price, "listing_match", side_effect=slow_match):
        got = t.run.check_number({"part_description": "Fuel Pump"}, v, "FORD FOCUS", photo, tr)
    dt = time.perf_counter() - t0
    check("check_number runs all three checks in parallel", got is not None and dt < 0.14, f"took {dt:.3f}s")
    check("check_number records type_check, gate and scored",
          len(tr["type_check"]) == 1 and tr["gate"]["tried"] == [("BM5001AB", True)] and len(tr["scored"]) == 1)

# img_b64 reuses its cached resized image and invalidates when the file changes.
from PIL import Image
with tempfile.TemporaryDirectory() as d:
    photo = Path(d) / "001.jpg"
    Image.new("RGB", (64, 48), "red").save(photo, "JPEG")
    opens = [0]
    real_open = Image.open

    def count_open(*a, **k):
        opens[0] += 1
        return real_open(*a, **k)

    with patch.object(Image, "open", side_effect=count_open):
        u1 = c.img_data_uri(photo, 1600, 0)
        u2 = c.img_data_uri(photo, 1600, 0)
        u3 = c.img_data_uri(photo, 1600, 90)
        u4 = c.img_b64(photo, 1024, 85, 0)
    check("img_b64 decodes the photo once across repeated/rotated/smaller calls",
          opens[0] == 1 and u1 == u2 and u1 != u3 and bool(u4), f"opens={opens[0]}")

# total_spend stays accurate in-memory across log_spend calls and ledger swaps.
with tempfile.TemporaryDirectory() as d:
    l1, l2 = Path(d) / "spend_a.jsonl", Path(d) / "spend_b.jsonl"
    saved_ledger = c.LEDGER
    try:
        c.LEDGER = l1
        c.log_spend("chat", "m", 0.002)
        c.log_spend("chat", "m", 0.003)
        t1 = round(c.total_spend(), 6)
        c.LEDGER = l2
        c.log_spend("chat", "m", 0.010)
        t2 = round(c.total_spend(), 6)
    finally:
        c.LEDGER = saved_ledger
    check("total_spend tracks spend in memory and resets on ledger change", (t1, t2) == (0.005, 0.01), f"{t1}, {t2}")

if failures:
    sys.exit(f"{len(failures)} failed: {', '.join(failures)}")
print("time_the_run offline tests passed")
