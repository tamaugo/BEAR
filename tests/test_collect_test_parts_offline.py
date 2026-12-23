#!/usr/bin/env python3
"""Offline checks for the part number test set (run_steps/collect_test_parts.py). No network, no cost:
made-up finished runs go in, and the test set must hold only parts whose own number was found,
each part once, never more than the limit.

usage: python3 tests/test_collect_test_parts_offline.py
"""
import json, os, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="bear-testset-test-"))
os.environ["BEAR_STORAGE"] = str(TMP / "storage")
sys.path.insert(0, str(ROOT / "run_steps"))
import collect_test_parts as T  # noqa: E402

FAILS = []
CAR = "MAZDA 6 MK2 2008 2.2 DIESEL"


def check(what, got, want):
    if got != want:
        FAILS.append(f"{what}: got {got!r}, want {want!r}")


def agent2(name, number, price="44.99"):
    return f"{name} | {number} | MAZDA 6 {number} STARTER MOTOR | 33640 | {price} | https://www.ebay.co.uk/itm/{abs(hash(number)) % 10**9}"


def final(name, number, price="44.99"):
    return f"{CAR} - Starter Motor {number} | {price} | 33640 | https://www.ebay.co.uk/itm/1 | {name}"


def make_run(name, parts, place="website"):
    """parts: [(photo name, agent2 row, finished line or None, run notes, photo bytes)] -> (run_dir, photo_dir)"""
    run, photos = TMP / place / name / "results", TMP / place / name / "photos"
    run.mkdir(parents=True)
    photos.mkdir()
    for photo, a2, line, tr, raw in parts:
        (photos / photo).write_bytes(raw)
    (run / "agent2_results.md").write_text("\n".join(p[1] for p in parts) + "\n")
    (run / "agent3_results.txt").write_text("\n".join(p[2] for p in parts) + "\n")
    (run / "trace.json").write_text(json.dumps({p[0]: p[3] for p in parts}))
    (run / "stage1.json").write_text(json.dumps({p[0]: {"candidates": [{"text": "x"}]} for p in parts}))
    return run, photos


def notes(number, **more):
    return {"choose": {"text": number}, "gate": {"tried": [[number, True]]}, **more}


def part(photo, number, raw, **more):
    return (photo, agent2(photo, number), final(photo, number), notes(number, **more), raw)


# Off by default, and always off in test mode: nothing is written.
run, photos = make_run("r0", [part("001.jpg", "1810A001", b"one")])
os.environ.pop("BEAR_TEST_SET", None)
check("off by default", T.collect(run, photos, CAR), 0)
os.environ["BEAR_TEST_SET"] = "on"
os.environ["BEAR_SIM"] = "ok"
check("off in test mode", T.collect(run, photos, CAR), 0)
del os.environ["BEAR_SIM"]
check("nothing written while off", T.read_parts(), [])

# What joins and what doesn't.
run, photos = make_run("r1", [
    part("001.jpg", "1810A001", b"a"),                                              # joins
    part("002.jpg", "2220B002", b"b", image_corroboration=["better", "2220B002"]),  # number from search by photo
    part("003.jpg", "3330C003", b"c", rescued=[{"text": "3330C003", "how": "0/O"}]),  # rescued number
    part("004.jpg", "4440D004", b"d", null_part_id={"outcome": "priced"}),          # priced by what it is
    ("005.jpg", "005.jpg | FAILED | Agent 2 | No eBay Listing Found", "x - FAILED | | | | 005.jpg", {}, b"e"),
    ("006.jpg", "006.jpg |  | LIGHT | 1 | 29.99 | https://x", final("006.jpg", "", "29.99"),
     {"to_stage4": True, "no_number": {}}, b"f"),                                    # no-number pricing
    part("007.jpg", "7770G007", b"g"),                                              # joins
    part("008.jpg", "1810A001", b"h"),                                              # same number as 001
    part("009.jpg", "9990I009", b"a"),                                              # same photo as 001
    part("010.jpg", "1010J010", b"j", image_corroboration=["same", "1010J010"]),    # search by photo agreed: fine
    ("011.jpg", agent2("011.jpg", "3M51-6030-BA"), final("011.jpg", "3M51-6030-BA"), notes("3M51-6030"), b"m"),  # on eBay only without its end letters
])
check("collect added", T.collect(run, photos, CAR), 3)
got = T.read_parts()
check("who joined", [p["part_number"] for p in got], ["1810A001", "7770G007", "1010J010"])
check("ids", [p["id"] for p in got], ["001", "002", "003"])
check("photos kept", sorted(f.name for f in (T.test_set_dir() / "photos").iterdir()), ["001.jpg", "002.jpg", "003.jpg"])
check("photo bytes", (T.test_set_dir() / "photos" / "002.jpg").read_bytes(), b"g")
check("line kept", got[0]["line"], final("001.jpg", "1810A001"))
check("price, url and car", (got[0]["price"], got[0]["url"], got[0]["car"]),
      ("44.99", "https://www.ebay.co.uk/itm/1", CAR))
check("from_run keeps place and folder", got[0]["from_run"], "website/r1")
check("run notes kept", got[0]["run_notes"]["choose"]["text"], "1810A001")
check("photo read kept", got[0]["photo_read"], {"candidates": [{"text": "x"}]})

# The same run again, or a later folder with the same part: nothing new.
check("same run again", T.collect(run, photos, CAR), 0)
run, photos = make_run("r2", [part("001.jpg", "1810-A001", b"zzz"), part("002.jpg", "5550K005", b"k")])
check("same number written differently is a duplicate", T.collect(run, photos, CAR), 1)

# A line the final check repairs (price under 19.99) OR flags (invented part number) doesn't join,
# even after final_check.py has already repaired agent3_results.txt in place (as build_lines.py does).
import final_check as FC  # noqa: E402
run, photos = make_run("r3", [
    ("001.jpg", agent2("001.jpg", "6660L006", "5.00"), final("001.jpg", "6660L006", "5.00"),
     notes("6660L006"), b"l"),                                                      # repaired by final_check
    ("002.jpg", agent2("002.jpg", "6661L006"), final("002.jpg", "WRONG999"),
     notes("6661L006"), b"l2"),                                                     # flagged (invented number)
    part("003.jpg", "7771M007", b"m"),                                              # clean: joins
])
pre_flagged = FC.flagged_photos(run / "agent3_results.txt", run / "agent2_results.md")
(run / "final_check.json").write_text(json.dumps({"file_issues": pre_flagged is None, "flagged": sorted(pre_flagged or [])}))
FC.run_validator(str(run / "agent3_results.txt"), str(run / "agent2_results.md"))   # overwrites 001.jpg with 19.99
before = len(T.read_parts())
T.collect(run, photos, CAR)
check("repaired and flagged lines are left out, clean one joins",
      [p["part_number"] for p in T.read_parts()[before:]], ["7771M007"])

# A damaged line in parts.jsonl is skipped rather than breaking future runs.
with open(T.test_set_dir() / "parts.jsonl", "a") as out:
    out.write("{broken json\n")
check("damaged line in parts.jsonl skipped", len(T.read_parts()), before + 1)

# It stops at the limit.
os.environ["BEAR_TEST_SET_PARTS"] = "6"
run, photos = make_run("r4", [part(f"{i:03d}.jpg", f"88{i}N00{i}", bytes([i])) for i in range(1, 6)])
check("stops at the limit", T.collect(run, photos, CAR), 6 - before - 1)
check("exactly the limit", len(T.read_parts()), 6)
check("a part is never half-saved", len(list((T.test_set_dir() / "photos").iterdir())), 6)

# If writing parts.jsonl fails after copying the photo, the orphan photo is cleaned up.
os.environ["BEAR_TEST_SET_PARTS"] = "10"
run, photos = make_run("r5", [part("001.jpg", "9999Z999", b"z")])
real_open = open
def fail_on_parts(path, *a, **kw):
    if Path(path).name == "parts.jsonl" and a and "a" in a[0]:
        raise OSError("disk full")
    return real_open(path, *a, **kw)
import builtins
builtins.open = fail_on_parts
try:
    failed = False
    try:
        T.collect(run, photos, CAR)
    except OSError:
        failed = True
finally:
    builtins.open = real_open
check("write error surfaces", failed, True)
check("orphan photo removed on write failure", len(list((T.test_set_dir() / "photos").iterdir())), 6)

# Nothing breaks on a run with missing files.
check("no files", T.collect(TMP / "nowhere", TMP, CAR), 0)

if FAILS:
    print("\n".join(FAILS))
    sys.exit(1)
print("part number test set: all checks passed")
