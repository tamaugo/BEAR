#!/usr/bin/env python3
"""Checks tests/time_the_run.py, the tool that times a folder through the /run steps: its report adds up,
it sees the calls each kind of part makes, and it fails when a part is priced wrong. Uses waits 50 times
shorter than the server's, so it takes seconds.

usage: python3 tests/test_time_the_run_offline.py
"""
import contextlib, gzip, http.client, io, json, sys, tempfile, time, urllib.error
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

# Persistent HTTPS connection reuse, gzip decompression, and reconnect on dropped keep-alive socket.
created = []


class FakeResp:
    def __init__(self, status, body, headers=None):
        self.status, self.reason = status, "OK" if status < 400 else "Error"
        self._body, self.headers = body, headers or {}

    def read(self):
        return self._body

    def getheader(self, k):
        return self.headers.get(k)


class FakeConn:
    def __init__(self, host, timeout=45):
        created.append(self)
        self.n = 0

    def request(self, method, path, headers=None):
        self.n += 1
        self.last_headers = headers or {}
        if len(created) == 1 and self.n == 2:
            raise http.client.RemoteDisconnected("idle close")

    def getresponse(self):
        if len(created) == 1 and self.n == 1:
            return FakeResp(200, gzip.compress(b'{"ok":1}'), {"Content-Encoding": "gzip"})
        if len(created) == 2 and self.n == 1:
            return FakeResp(200, b'{"ok":2}')
        return FakeResp(429, b"slow down", {"Retry-After": "3"})

    def close(self):
        pass


c._ebay_tls.conn = None
with patch.object(http.client, "HTTPSConnection", FakeConn):
    b1 = c._ebay_get("/test1", {"Authorization": "Bearer x"})
    b2 = c._ebay_get("/test2", {"Authorization": "Bearer x"})
    check("eBay keep-alive decompresses gzip", b1 == b'{"ok":1}', repr(b1))
    check("eBay keep-alive reconnects once on dropped idle socket", (b2, len(created)) == (b'{"ok":2}', 2),
          repr((b2, len(created))))
    try:
        c._ebay_get("/test3", {"Authorization": "Bearer x"})
        check("eBay keep-alive turns 429 into HTTPError", False)
    except urllib.error.HTTPError as e:
        check("eBay keep-alive turns 429 into HTTPError", e.code == 429 and e.headers.get("Retry-After") == "3")
c._ebay_tls.conn = None

if failures:
    sys.exit(f"{len(failures)} failed: {', '.join(failures)}")
print("time_the_run offline tests passed")
