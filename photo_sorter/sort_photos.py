#!/usr/bin/env python3
"""Runs the photo sorter on every car folder, several at once, and waits for all of them.

For each car folder: Hydrogen sorts a copy of its photos into one folder per part, then reads the
car card. A sort is kept only if every photo landed exactly once, each part has one key photo and
the originals are unchanged. A folder already in sorted/ or dropped/ is not sorted again.

usage: python3 photo_sorter/sort_photos.py <photos folder> <work folder>
"""
import collections, hashlib, os, shutil, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
AGY = os.environ.get("PHOTO_SORTER_AGY", str(Path.home() / ".local/bin/agy"))
MODEL = "gemini-4-hydrogen-high"
AT_ONCE = 2         # agy runs; with more, a box of this size runs out of memory and runs time out
TIME_LIMIT = 3600   # seconds for one run; the biggest folders take about 25 minutes


def photos(folder):
    return sorted(p for p in folder.rglob("*") if p.suffix.lower() in (".jpg", ".jpeg") and p.is_file())


def checksums(folder):
    return collections.Counter(hashlib.sha256(p.read_bytes()).hexdigest() for p in photos(folder))


def ask(prompt, cwd, log):
    with open(log, "w") as out:
        subprocess.run([AGY, "--model", MODEL, "--dangerously-skip-permissions", "--output-format",
                        "stream-json", "-p", prompt], cwd=cwd, stdout=out, stderr=subprocess.STDOUT,
                       check=True, timeout=TIME_LIMIT)


def sort(src, work):
    """Sorts one car folder in its own copy, so runs at once never see each other's photos."""
    run = work / "running" / src.name
    shutil.rmtree(run, ignore_errors=True)
    copy = run / "input" / src.name
    copy.mkdir(parents=True)
    for p in photos(src):
        shutil.copy2(p, copy / p.name)
    shutil.copy(HERE / "sort_instructions.md", run / "INSTRUCTIONS.md")
    before = checksums(src)
    ask("Follow INSTRUCTIONS.md", run, work / "logs" / f"{src.name}.sort.jsonl")
    result = run / "sorted" / src.name
    if checksums(result) != before:
        raise ValueError("the sorted photos are not the folder's photos, each exactly once")
    if checksums(src) != before:
        raise ValueError("the original photos changed")
    for part in result.iterdir():
        if part.is_dir() and not part.name.startswith("skipped"):
            keys = [p for p in photos(part) if p.name.startswith(("PN ", "NULL "))]
            if len(keys) != 1:
                raise ValueError(f"{part.name} has {len(keys)} key photos")
    shutil.move(result, work / "sorted" / src.name)
    shutil.rmtree(run)


def read_car_card(name, work):
    folder = work / "sorted" / name
    before = checksums(folder)
    ask(f"Follow CAR_CARD.md for the car folder: {name}", work, work / "logs" / f"{name}.card.jsonl")
    if not (folder / "car-card.txt").is_file() or checksums(folder) != before:
        raise ValueError("no car-card.txt, or the photos changed")


def one(src, work):
    try:
        if not (work / "sorted" / src.name).is_dir():
            sort(src, work)
        if not (work / "sorted" / src.name / "car-card.txt").is_file():
            read_car_card(src.name, work)
    except (ValueError, OSError, subprocess.SubprocessError) as e:
        print(f"FAIL [{src.name}] {e}", flush=True)
        return False
    print(f"OK   [{src.name}]", flush=True)
    return True


def main(source, work):
    for d in ("sorted", "logs"):
        (work / d).mkdir(parents=True, exist_ok=True)
    shutil.copy(HERE / "car_card_instructions.md", work / "CAR_CARD.md")
    todo = [d for d in sorted(source.iterdir()) if d.is_dir() and not (work / "dropped" / d.name).exists()]
    with ThreadPoolExecutor(AT_ONCE) as pool:
        done = list(pool.map(lambda d: one(d, work), todo))
    print(f"ALL DONE: {sum(done)} of {len(done)} folders")
    return 0 if all(done) else 1


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    sys.exit(main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()))
