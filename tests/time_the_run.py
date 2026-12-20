#!/usr/bin/env python3
"""Time a folder through the /run steps (run_steps/run.py) and show where the time goes. Free: no key,
no credits, no network.

The models and eBay are stand-ins that wait as long as the real ones did on the server (WAITS) and
answer so each part goes the way real parts do (a clear number, a hard read, or no number). The steps
themselves, and everything BEAR does between calls (resizing photos, queues, one step waiting for the
last), are the real code. Only a model's answer is a wait BEAR has to have; an eBay search is an
allowed wait too, counted on its own. The rest is time to cut.

The report gives, for each step: how long it took, and in that time how long BEAR was waiting on a
model, on eBay only, or on nothing outside itself. Then the calls that took longest, how long parts
queued for a place (run.PRICE_WORKERS of them), and the fastest the folder could finish if every part ran at once.

usage: python3 tests/time_the_run.py                  a 20-part car channel folder and a 20-part /sheet
       python3 tests/time_the_run.py --parts 40       a bigger folder
       python3 tests/time_the_run.py --save before.json        keep this report's numbers
       python3 tests/time_the_run.py --compare before.json     show what changed since then
       --folder run|sheet (one kind only), --quick 20 (every wait 20 times shorter, for the tests: the times are then not real)

Every part is checked in the finished lines, so a change that makes BEAR faster but wrong fails here.
"""
import argparse, io, json, os, random, sys, threading, time, zlib
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "run_steps"))
import run  # noqa: E402

c, build_lines, possible_matches, collect_test_parts = run.c, run.build_lines, run.possible_matches, run.collect_test_parts

VEHICLE = "FORD FOCUS MK3 2012 HATCHBACK 1.6 DIESEL"

# Seconds each call takes. The model times are medians from the server's call logs (runs of Oct to
# Dec 2026: the gap before each call's log line in one-photo runs, and photo reads 6 at a time in
# bigger ones). The log has no eBay times, so those are estimates.
WAITS = {
    "photo read": 2.5,          # google/gemini-3.1-flash-lite, tag s1
    "photo check": 2.4,         # google/gemini-3.5-flash, tag visual_gate
    "Jev": 0.4,                 # typesafe/jev-1.13, every decision
    "part names": 1.1,          # qwen/qwen3.8-flash, tag clean_names
    "title language": 0.9,      # qwen/qwen3.8-flash, tag title_language
    "kind of part": 1.1,        # estimate: qwen/qwen3.8-flash, tag part_kinds, one call per folder like a names call
    "eBay search": 0.8,         # estimate: a one-photo run's first Jev call comes ~4.6s in, after ~4 searches
    "eBay photo search": 1.5,   # estimate
}
MODEL_CALLS = {"photo read", "photo check", "Jev", "part names", "title language", "kind of part"}

NAMES = ["Fuel Pump", "Door Handle", "Oil Cooler", "Door Lock", "Window Switch", "Wiper Motor", "Abs Pump",
         "Throttle Body", "Heater Blower Motor", "Egr Valve", "Ignition Coil", "Mass Air Flow Sensor",
         "Starter Motor", "Alternator", "Power Steering Pump", "Radiator Fan", "Brake Caliper",
         "Headlight Switch", "Fuel Injector", "Turbo Actuator"]


def parts_for(n):
    """n parts in the server's mix (runs of Nov and Dec 2026): about 1 in 6 with no number, and 4 in 10
    of the rest a hard read, one whose number has fewer than 3 eBay listings, so BEAR tries look-alike
    numbers (retry_hard_reads.py). Each part: (photo name, kind, part name, number)."""
    kinds = ["none" if i % 6 == 5 else "hard" if i % 5 in (1, 3) else "clear" for i in range(n)]
    return [(f"{i + 1:03d}.jpg", k, NAMES[i % len(NAMES)], f"BM5{i + 1:03d}AB{i % 7}") for i, k in enumerate(kinds)]


def listing(number_or_name, i, price="34.99"):
    item = 300000000000 + zlib.crc32(number_or_name.encode()) % 10**9 * 100 + i
    return {"itemId": f"v1|{item}|0", "legacyItemId": str(item), "condition": "Used",
            "price": {"value": price}, "leafCategoryIds": ["33546"], "itemWebUrl": f"https://www.ebay.co.uk/itm/{item}"}


class Clock:
    """Every stand-in call (what, which part, which step, start, end) and when each step ran."""
    def __init__(self, quick):
        self.quick, self.lock, self.local = quick, threading.Lock(), threading.local()
        self.calls, self.steps, self.queued = [], {}, {}
        self.t0 = time.perf_counter()

    def now(self):
        return time.perf_counter() - self.t0

    def wait(self, what, part=None):
        start = self.now()
        time.sleep(WAITS[what] / self.quick)
        with self.lock:
            self.calls.append((what, part or getattr(self.local, "part", None), start, self.now()))

    def step(self, name, fn):
        def timed(*a, **k):
            start = self.now()
            try:
                return fn(*a, **k)
            finally:
                self.steps[name] = (start, self.now())
        return timed


class World:
    """The stand-in models and eBay: answers that send each part down a real part's path."""
    def __init__(self, parts, clock):
        self.parts = {p[0]: p for p in parts}
        self.clock = clock
        self.by_number = {c.norm(p[3]): p for p in parts}

    def reading(self, photo):
        _, kind, name, number = self.parts[photo]
        if kind == "none":
            return {"part_description": name, "has_any_text": False, "candidates": []}
        if kind == "hard":   # the right number, unclear, with one listing: BEAR tries its look-alikes too
            return {"part_description": name, "has_any_text": True, "candidates": [
                {"text": number, "role": "primary", "legibility": "unclear", "alt_readings": []}]}
        return {"part_description": name, "has_any_text": True, "candidates": [
            {"text": number, "role": "primary", "legibility": "clear", "alt_readings": []},
            {"text": "E1" + number[-4:] + "X", "role": "secondary", "legibility": "clear", "alt_readings": []}]}

    def chat(self, model, messages, *, tag="", **kw):
        c.log_spend("chat", model, 0, {"tag": tag})   # as the real call does, so the call log can be checked
        if tag.startswith("s1:"):
            photo = tag.split(":", 1)[1]
            self.clock.wait("photo read", photo)
            return json.dumps(self.reading(photo)), {}
        if tag == "visual_gate":
            self.clock.wait("photo check")
            return "YES", {}
        if tag == "title_language":
            self.clock.wait("title language")
            return json.dumps({"not_english": []}), {}
        if tag == "clean_names":
            self.clock.wait("part names")
            items = json.loads(messages[-1]["content"].rsplit("Items:\n", 1)[1])
            return json.dumps({"names": {k: next((n for n in NAMES if n in (it.get("title") or "")), "Part")
                                         for k, it in items.items()}}), {}
        if tag == "part_kinds":
            self.clock.wait("kind of part")
            items = json.loads(messages[-1]["content"].rsplit("Items:\n", 1)[1])
            return json.dumps({"kinds": {k: "interior" for k in items}}), {}
        raise AssertionError(f"time_the_run.py has no stand-in for the model call {tag!r}: add one")

    def jev(self, state, questions, tag="", **kw):
        c.log_spend("decisions", c.JEV_MODEL, 0, {"tag": tag})
        self.clock.wait("Jev")
        answers = {}
        for key, q in questions.items():
            if q.get("type") == "choice":
                first = next(iter(q["criteria"]))
                answers[key] = {"type": "choice", "choice": first, "confidence": 0.95,
                                "probabilities": {k: (0.95 if k == first else 0.05) for k in q["criteria"]}}
            else:
                answers[key] = {"type": "noul", "noul": 0.95}
        return {"answers": answers}

    def search(self, q, limit=200, **kw):
        c.log_spend("ebay", "ebay search", 0, {"tag": q})
        self.clock.wait("eBay search")
        part = self.by_number.get(c.norm(q))
        if part:
            n = 1 if part[1] == "hard" else 12
            return [{**listing(part[3], i), "title": f"FORD FOCUS MK3 {part[2]} {part[3]}"} for i in range(n)]
        if part is None and q.upper().startswith("FORD FOCUS"):   # a search for a part with no number
            name = next((n for n in NAMES if n.lower() in q.lower()), None)
            if name:
                return [{**listing(name, i, "29.99"), "title": f"FORD FOCUS MK3 2012 {name}"} for i in range(8)]
        return []

    def search_by_photo(self, path, limit=50):
        c.log_spend("ebay", "ebay photo search", 0, {"tag": Path(path).name})
        self.clock.wait("eBay photo search", Path(path).name)
        return []


def make_photos(folder, parts):
    """Photos the size a phone takes (4032 x 3024), so resizing them costs what it does on the server."""
    folder.mkdir()
    rng = random.Random(1)
    for photo, _, name, number in parts:
        im = Image.new("RGB", (4032, 3024), (rng.randrange(60, 200), rng.randrange(60, 200), 120))
        d = ImageDraw.Draw(im)
        for _ in range(40):
            x, y = rng.randrange(4000), rng.randrange(3000)
            d.rectangle([x, y, x + rng.randrange(400), y + rng.randrange(300)], fill=tuple(rng.randrange(256) for _ in range(3)))
        d.text((200, 200), f"{name} {number}", fill="white")
        im.save(folder / photo, quality=90)


def time_folder(kind, n, quick):
    """One folder through run.main(): (report dict, finished lines)."""
    parts = parts_for(n)
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        make_photos(root / "photos", parts)
        out = root / "results"
        args = ["run.py", str(root / "photos"), VEHICLE, str(out)]
        clock = Clock(quick)
        world = World(parts, clock)
        if kind == "sheet":   # #part-id's /sheet: the numbers come from the cards, no photo is read
            reads = {p: {"part_description": name, "candidates": (
                [{"text": number, "role": "primary", "legibility": "clear", "alt_readings": []}] if k != "none" else [])}
                for p, k, name, number in parts}
            (root / "reads.json").write_text(json.dumps(reads))
            args += ["--s1", str(root / "reads.json")]
        original_process, original_all_at_once = run.process, c.all_at_once
        pricing = {}

        def process(name, *a, **k):   # which part each call is for, and how long it queued for a place
            clock.queued[name] = clock.now() - pricing.setdefault("start", clock.now())
            clock.local.part = name
            try:
                return original_process(name, *a, **k)
            finally:
                clock.local.part = None

        def all_at_once(fn, jobs, workers=6):
            part = getattr(clock.local, "part", None)

            def job(j):
                clock.local.part = part
                return fn(j)
            return original_all_at_once(job, jobs, workers)

        def read_all(photos, read, tick=None):
            def one(p):
                clock.local.part = p.name
                return read(p)
            return run_read_all(photos, one, tick)
        run_read_all = run.read_all

        log = io.StringIO()
        with ExitStack() as stack:
            stack.enter_context(patch.dict(os.environ, BEAR_TEST_SET="off", BEAR_NULL_PART_ID="on",
                                           BEAR_NO_NUMBER="on", BEAR_NAME_MODEL="", BEAR_NO_NUMBER_NAMER="",
                                           BEAR_RUN_CAP_USD="100", BEAR_SIM=""))
            for module, attr, value in (
                (sys, "argv", args), (c, "CACHE", root / "cache"), (run.read_photos, "READS", root / "cache" / "reads"),
                (c, "LEDGER", root / "spend.jsonl"), (c, "chat", world.chat), (c, "jev", world.jev),
                (c, "ebay_search_raw", world.search), (possible_matches, "search_by_image", world.search_by_photo),
                (run, "process", process), (c, "all_at_once", all_at_once),
                (run, "read_all", clock.step("Reading photos", read_all)),
                (build_lines, "main", clock.step("Names and spreadsheet", build_lines.main)),
                (possible_matches, "main", clock.step("Possible matches", possible_matches.main)),
                (collect_test_parts, "collect", clock.step("Test set", collect_test_parts.collect)),
            ):
                stack.enter_context(patch.object(module, attr, value))
            (root / "cache").mkdir()
            stack.enter_context(patch("urllib.request.urlopen", side_effect=AssertionError("network call in time_the_run.py")))
            stack.enter_context(redirect_stdout(log))
            stack.enter_context(redirect_stderr(log))
            clock.t0 = time.perf_counter()
            run.main()
            total = clock.now()
        lines = (out / "agent2_results.md").read_text().splitlines()
        if not (out / "results.xlsx").exists():
            raise AssertionError(f"{kind}: no results.xlsx\n{log.getvalue()[-2000:]}")
        logged = [json.loads(line) for line in (root / "spend.jsonl").read_text().splitlines()]
    check_lines(kind, parts, lines)
    return {**report(clock, total, parts), "call_log": call_log_gaps(logged)}, lines


FOLDER_CALLS = {"clean_names", "part_kinds", "title_language"}   # one call for many parts: no part photo


def call_log_gaps(logged):
    """The call log lines with no step, and those for one part with no part photo, as their tags."""
    return {"lines": len(logged), "no_step": [r["tag"] for r in logged if not r.get("step")],
            "no_photo": [r["tag"] for r in logged if not r.get("photo") and r["tag"] not in FOLDER_CALLS]}


def check_lines(kind, parts, lines):
    """Every part priced, a numbered part with its own number and a part with no number without one."""
    got = {line.split(" | ")[0]: line.split(" | ") for line in lines}
    for photo, k, name, number in parts:
        cols = got.get(photo)
        if not cols or len(cols) < 6 or cols[1].startswith("FAILED"):
            raise AssertionError(f"{kind}: {photo} ({k}) was not priced: {cols}")
        want = "" if k == "none" else number
        if cols[1].strip() != want:
            raise AssertionError(f"{kind}: {photo} ({k}) priced as {cols[1]!r}, not {want!r}")


def covered(spans, lo, hi):
    """Seconds between lo and hi that at least one span covers."""
    spans = sorted((max(a, lo), min(b, hi)) for a, b in spans if b > lo and a < hi)
    total, end = 0.0, lo
    for a, b in spans:
        if b > end:
            total += b - max(a, end)
            end = b
    return total


def report(clock, total, parts):
    calls = clock.calls
    s = clock.steps
    read_end = s.get("Reading photos", (0, 0))[1]
    marks = [("Starting", 0, s.get("Reading photos", (read_end, read_end))[0]),
             ("Reading photos", *s.get("Reading photos", (0, 0))),
             ("Pricing on eBay", read_end, s["Names and spreadsheet"][0]),
             ("Names and spreadsheet", *s["Names and spreadsheet"]),
             ("Possible matches", *s.get("Possible matches", (0, 0))),
             ("Test set", *s.get("Test set", (0, 0))),
             ("Finishing", max(b for _, b in s.values()), total)]
    model = [(a, b) for w, _, a, b in calls if w in MODEL_CALLS]
    ebay = [(a, b) for w, _, a, b in calls if w not in MODEL_CALLS]
    steps = []
    for name, lo, hi in marks:
        if hi - lo < 0.0005:
            continue
        m = covered(model, lo, hi)
        any_wait = covered(model + ebay, lo, hi)
        steps.append({"step": name, "time": hi - lo, "models": m, "ebay": any_wait - m, "own": hi - lo - any_wait})
    by_call = {}
    for w, _, a, b in calls:
        n, t = by_call.get(w, (0, 0.0))
        by_call[w] = (n + 1, t + b - a)
    per_part, part_calls = {}, {}
    for w, p, a, b in calls:
        if p:
            per_part.setdefault(p, []).append((a, b))
            n, t = part_calls.setdefault(p, {}).get(w, (0, 0.0))
            part_calls[p][w] = (n + 1, t + b - a)
    kinds = {photo: k for photo, k, _, _ in parts}
    slowest = sorted(per_part, key=lambda p: -covered(per_part[p], 0, total))[:3]
    folder_wide = [(a, b) for w, p, a, b in calls if not p]
    chain = max((covered(v, 0, total) for v in per_part.values()), default=0)
    fastest = chain + covered(folder_wide, 0, total)
    queued = sorted(clock.queued.values())
    return {"parts": len(parts), "quick": clock.quick, "total": total, "fastest": fastest, "steps": steps,
            "calls": {w: {"calls": n, "seconds": t} for w, (n, t) in by_call.items()},
            "slowest": [{"photo": p, "kind": kinds[p], "waiting": covered(per_part[p], 0, total),
                         "calls": {w: {"calls": n, "seconds": t} for w, (n, t) in part_calls[p].items()}}
                        for p in slowest],
            "queued_most": queued[-1] if queued else 0, "queued_avg": sum(queued) / len(queued) if queued else 0}


def show(title, r, before=None):
    def diff(new, old):
        return f"  ({new - old:+.1f}s)" if old is not None else ""
    old_steps = {x["step"]: x for x in (before or {}).get("steps", [])}
    print(f"\n{title}: {r['parts']} parts" + (f" (every wait {r['quick']:g} times shorter)" if r["quick"] != 1 else ""))
    print(f"  Took {r['total']:.1f}s{diff(r['total'], (before or {}).get('total'))}. Fastest possible with every part "
          f"at once: {r['fastest']:.1f}s. Time to win back: {r['total'] - r['fastest']:.1f}s.")
    print(f"\n  {'Step':24}{'took':>9}{'waiting on models':>20}{'on eBay only':>15}{'on nothing':>13}")
    for x in sorted(r["steps"], key=lambda x: -x["time"]):
        print(f"  {x['step']:24}{x['time']:8.1f}s{x['models']:19.1f}s{x['ebay']:14.1f}s{x['own']:12.1f}s"
              + diff(x["time"], old_steps.get(x["step"], {}).get("time")))
    print(f"\n  {'Calls, longest first':24}{'calls':>9}{'seconds, all parts':>20}")
    for w, v in sorted(r["calls"].items(), key=lambda kv: -kv[1]["seconds"]):
        print(f"  {w:24}{v['calls']:9}{v['seconds']:19.1f}s")
    kind_words = {"clear": "clear number", "hard": "hard read", "none": "no number"}
    print("\n  Slowest parts (time spent waiting on its own calls):")
    for x in r["slowest"]:
        print(f"  {x['photo']} ({kind_words[x['kind']]}) {x['waiting']:.1f}s: " + ", ".join(
            f"{v['calls']} {w} {v['seconds']:.1f}s" for w, v in sorted(x["calls"].items(), key=lambda kv: -kv[1]["seconds"])))
    print(f"\n  Parts queued for one of the {run.PRICE_WORKERS} places before pricing: {r['queued_avg']:.1f}s on average, "
          f"{r['queued_most']:.1f}s at most.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--parts", type=int, default=20)
    ap.add_argument("--folder", choices=["run", "sheet", "both"], default="both")
    ap.add_argument("--quick", type=float, default=1.0, help="divide every wait by this (the tests use it)")
    ap.add_argument("--save")
    ap.add_argument("--compare")
    a = ap.parse_args()
    if a.parts < 1 or a.quick <= 0:
        ap.error("--parts and --quick must be above 0")
    before = json.loads(Path(a.compare).read_text()) if a.compare else {}
    titles = {"run": "Car channel folder (/run, photos read)", "sheet": "#part-id folder (/sheet, numbers from the cards)"}
    results = {}
    for kind in (["run", "sheet"] if a.folder == "both" else [a.folder]):
        results[kind], _ = time_folder(kind, a.parts, a.quick)
        show(titles[kind], results[kind], before.get(kind))
    if a.save:
        Path(a.save).write_text(json.dumps(results, indent=1))
        print(f"\nSaved to {a.save}")
    print("\nEvery part priced as expected.")


if __name__ == "__main__":
    main()
