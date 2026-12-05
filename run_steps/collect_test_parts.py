"""The part number test set: a growing collection of parts whose own part number BEAR found, kept as
test cases (the part photo plus the finished line) to compare future changes against.

Every finished run is looked at once. A part joins the test set only when its line is as reliable as BEAR
gets: the number was read off the part and listed on eBay, and the line passed every check and the final
check. A part never joins when:
  - it is a null part (no usable number, so it was priced by what it is, by null part ID or no-number pricing)
  - its number came from eBay's search by photo (the image corroboration), or from a look-alike-letter rescue
  - it is a FAILED row, a possible match, or a line the final check flagged
  - its photo, or its part number, is already in the test set (so the 120 are all different parts)

Controlled by BEAR_TEST_SET in .env, read at each run (no restart): `on` collects; anything else
(the default) does not. BEAR_TEST_SET_PARTS is how many parts to collect before stopping (120).
It makes no model or eBay call and costs nothing, and a problem here never fails a run.

The test set is kept in <storage>/test-set/ (BEAR_STORAGE, set by the services), outside git because the photos are big:
  parts.jsonl    one JSON line per part: its number, its finished line and fields, the photo read and the
                 run notes for that photo, and where it came from
  photos/        the part photos, named 001.jpg, 002.jpg ... as in parts.jsonl
Two runs finishing at once are safe: a lock file serialises the writes.

usage: python3 run_steps/collect_test_parts.py            (how many parts are collected so far)
       python3 run_steps/collect_test_parts.py <run_dir> <photo_dir> "<VEHICLE STRING>"   (look at one finished run by hand)
"""
import fcntl, hashlib, json, os, re, shutil, sys, tempfile
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import ebay_and_ai as c

DEFAULT_PARTS = 120


def on():
    return (os.environ.get("BEAR_TEST_SET") or "").strip().lower() == "on" and not os.environ.get("BEAR_SIM")


def limit():
    try:
        return max(1, int(os.environ.get("BEAR_TEST_SET_PARTS") or DEFAULT_PARTS))
    except ValueError:
        return DEFAULT_PARTS


def test_set_dir():
    return Path(os.environ.get("BEAR_STORAGE") or c.ROOT / "runs") / "test-set"


def read_parts(folder=None):
    """Every part collected so far, oldest first."""
    f = (folder or test_set_dir()) / "parts.jsonl"
    if not f.exists():
        return []
    return [json.loads(line) for line in f.read_text().splitlines() if line.strip()]


def flagged_photos(agent3_file, agent2_file):
    """The photos the final check marked or had to repair (None if it flags the file as a whole, e.g. rows
    lost). Only lines it passed untouched can join. The check runs on a copy, so the run's own lines
    are never touched."""
    import final_check
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "agent3_results.txt"
        shutil.copy(agent3_file, copy)
        report, _ = final_check.run_validator(str(copy), str(agent2_file))
    if "File-level issues:" in report:
        return None
    return set(re.findall(r"^Line \(image=['\"](.*?)['\"]\):", report, re.M))


def why_not(f, tr):
    """None when this part (its agent2_results.md fields and its run notes) can join the test set, else
    the reason it can't."""
    if len(f) < 6 or f[1] in ("", "FAILED"):
        return "no part number"
    if tr.get("null_part_id") or tr.get("to_stage4") or tr.get("no_number"):
        return "priced by what it is"
    choose = tr.get("choose") or {}
    number = c.norm(choose.get("text") or "")
    if not number:
        return "no number chosen"
    if choose.get("method") == "image-corroborated":
        return "number from the search by photo"
    seen = tr.get("image_corroboration")
    if seen and seen[0] == "better" and c.norm(seen[1] or "") == number:
        return "number from the search by photo"
    if number in {c.norm(r.get("text") or "") for r in tr.get("rescued") or []}:
        return "number from a rescue"
    if (tr.get("gate") or {}).get("tried") and not tr["gate"]["tried"][-1][1]:
        return "photo check failed"
    return None


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def collect(run_dir, photo_dir, vehicle):
    """Add the parts of one finished run that qualify. Returns how many were added."""
    if not on():
        return 0
    run, photo_dir = Path(run_dir), Path(photo_dir)
    agent2, agent3 = run / "agent2_results.md", run / "agent3_results.txt"
    if not (agent2.exists() and agent3.exists()):
        return 0
    try:
        trace = json.loads((run / "trace.json").read_text())
    except (OSError, ValueError):
        return 0
    reads = {}
    try:
        reads = json.loads((run / "stage1.json").read_text())
    except (OSError, ValueError):
        pass
    flagged = flagged_photos(agent3, agent2)
    if flagged is None:
        return 0
    finished = {}
    for line in agent3.read_text().splitlines():
        fields = [x.strip() for x in line.split("|")]
        if len(fields) == 5:
            finished[fields[4]] = (line, fields)
    folder = test_set_dir()
    (folder / "photos").mkdir(parents=True, exist_ok=True)
    added = 0
    with open(folder / "lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        parts = read_parts(folder)
        have_photo = {p["photo_sha256"] for p in parts}
        have_number = {c.norm(p["part_number"]) for p in parts}
        for row in agent2.read_text().splitlines():
            if len(parts) >= limit():
                break
            f = [x.strip() for x in row.split("|")]
            name = f[0]
            tr = trace.get(name) or {}
            photo = photo_dir / name
            if why_not(f, tr) or name in flagged or name not in finished or not photo.is_file():
                continue
            number, digest = f[1], sha(photo)
            if digest in have_photo or c.norm(number) in have_number:
                continue
            line, fields = finished[name]
            n = len(parts) + 1
            kept = f"{n:03d}{photo.suffix.lower()}"
            shutil.copy(photo, folder / "photos" / kept)
            part = {"id": f"{n:03d}", "photo": kept, "photo_sha256": digest, "part_number": number,
                    "car": vehicle, "line": line,
                    "part_info": fields[0], "price": fields[1], "category": fields[2], "url": fields[3],
                    "listing_title": f[2], "photo_read": reads.get(name), "run_notes": tr,
                    "from_run": f"{run.parent.name}/{run.name}",
                    "from_photo": name, "collected": datetime.now(timezone.utc).isoformat(timespec="seconds")}
            with open(folder / "parts.jsonl", "a") as out:
                out.write(json.dumps(part, default=str) + "\n")
            parts.append(part)
            have_photo.add(digest)
            have_number.add(c.norm(number))
            added += 1
    return added


def main():
    if len(sys.argv) == 4:
        os.environ["BEAR_TEST_SET"] = "on"
        print(f"added {collect(sys.argv[1], sys.argv[2], sys.argv[3])} parts")
    print(f"{len(read_parts())} of {limit()} parts in {test_set_dir()}")


if __name__ == "__main__":
    main()
