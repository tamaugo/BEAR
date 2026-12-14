#!/usr/bin/env python3
"""The photo sorter's runner and review pages, with a stand-in for agy. Free, no network.

usage: python3 tests/test_photo_sorter_offline.py
"""
import os, subprocess, sys, tempfile
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
FAILS = []

# Files each photo in one part and names its key photo. A car folder named "loses" drops a photo,
# and one named "badkey" names a key photo that isn't there.
AGY = f"""#!{sys.executable}
import json, shutil, sys
from pathlib import Path
prompt = sys.argv[-1]
if "CAR_CARD" in prompt:
    Path("sorted", prompt.split("car folder: ")[1], "car-card.txt").write_text("FORD FOCUS <2012>")
else:
    for car in Path("input").iterdir():
        part = Path("sorted", car.name, "null-01")
        part.mkdir(parents=True)
        photos = sorted(car.iterdir())[1 if car.name == "loses" else 0:]
        for p in photos:
            shutil.copy(p, part / p.name)
        key = "IMG_9.JPEG" if car.name == "badkey" else photos[0].name
        Path("sorted", car.name, "key-photos.json").write_text(json.dumps({{"null-01": key}}))
"""


def check(what, ok):
    if not ok:
        FAILS.append(f"FAIL {what}")


def run(script, *args, **env):
    return subprocess.run([sys.executable, str(ROOT / "photo_sorter" / script), *map(str, args)],
                          capture_output=True, text=True, env={**os.environ, **env})


with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    source, work, pages, agy = tmp / "photos", tmp / "work", tmp / "pages", tmp / "agy"
    agy.write_text(AGY)
    agy.chmod(0o755)
    for n, car in enumerate(("Q1 CAR 01-01", "loses", "small", "badkey")):
        (source / car).mkdir(parents=True)
        for i in (1, 2):
            Image.new("RGB", (40, 30), (n * 80, i * 80, 0)).save(source / car / f"IMG_{i}.JPEG")
    (source / "Q1 CAR 01-01" / ".DS_Store").write_text("not a photo")
    (work / "dropped" / "small").mkdir(parents=True)

    r = run("sort_photos.py", source, work, PHOTO_SORTER_AGY=str(agy))
    out = r.stdout + r.stderr
    check(f"a good folder is sorted and its car card read: {out}",
          (work / "sorted" / "Q1 CAR 01-01" / "car-card.txt").is_file()
          and (work / "sorted" / "Q1 CAR 01-01" / "null-01" / "IMG_1.JPEG").is_file())
    check("sorted photos keep their own names",
          sorted(p.name for p in (work / "sorted" / "Q1 CAR 01-01" / "null-01").iterdir())
          == ["IMG_1.JPEG", "IMG_2.JPEG"])
    check(f"a key photo that is not in its part is not kept: {out}",
          "FAIL [badkey]" in out and not (work / "sorted" / "badkey").exists())
    check(f"a sort that loses a photo is not kept: {out}",
          "FAIL [loses]" in out and not (work / "sorted" / "loses").exists() and r.returncode == 1)
    check(f"a dropped folder is left alone: {out}", "small" not in out)

    r = run("draw_review_page.py", work / "sorted", pages)
    check(f"the review pages are drawn: {r.stderr}", r.returncode == 0)
    if r.returncode == 0:
        check("the key photo page shows the key photo only",
              "IMG_1" in (pages / "keys.html").read_text()
              and "IMG_2" not in (pages / "keys.html").read_text())
        check("the null part page shows every photo of the part",
              "IMG_2" in (pages / "nulls.html").read_text())
        check("the car card's text is escaped on the car's page",
              "FORD FOCUS &lt;2012&gt;" in (pages / "Q1 CAR 01-01.html").read_text())

if FAILS:
    print("\n".join(FAILS))
    sys.exit(f"photo sorter checks: {len(FAILS)} failed")
print("photo sorter checks: all passed")
