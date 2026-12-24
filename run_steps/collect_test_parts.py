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
import fcntl, hashlib, json, os, shutil, sys
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import ebay_and_ai as c, final_check, jev_client

DEFAULT_PARTS = 120
SERVER_STORAGE = Path("/var/lib/bear/runs")


def on():
    return (os.environ.get("BEAR_TEST_SET") or "").strip().lower() == "on" and not os.environ.get("BEAR_SIM")


def limit():
    try:
        return max(1, int(os.environ.get("BEAR_TEST_SET_PARTS") or DEFAULT_PARTS))
    except ValueError:
        return DEFAULT_PARTS


def test_set_dir():
    storage = os.environ.get("BEAR_STORAGE")
    if not storage:
        storage = jev_client._parse_dotenv(jev_client.ENV_FILE).get("BEAR_STORAGE")
    if not storage:
        storage = SERVER_STORAGE if SERVER_STORAGE.is_dir() else c.ROOT / "runs"
    return Path(storage) / "test-set"


def read_parts(folder=None):
    """Every part collected so far, oldest first; skips any damaged line."""
    parts_file = (folder or test_set_dir()) / "parts.jsonl"
    if not parts_file.exists():
        return []
    parts = []
    for line in parts_file.read_text(errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict) and "photo_sha256" in item and "part_number" in item:
            parts.append(item)
    return parts


def flagged_photos(agent3_file, agent2_file, run_dir=None):
    """The photos the final check marked or had to repair (None if it flags the file as a whole, e.g. rows
    lost). Uses final_check.json written before final_check.py repaired agent3_results.txt in place when
    available, otherwise runs final_check's read-only check."""
    if run_dir is not None:
        saved = Path(run_dir) / "final_check.json"
        if saved.exists():
            try:
                data = json.loads(saved.read_text())
                if isinstance(data, dict):
                    return None if data.get("file_issues") else set(data.get("flagged") or [])
            except (OSError, ValueError):
                pass
    return final_check.flagged_photos(agent3_file, agent2_file)


def why_not(row_fields, run_notes):
    """None when this part (its agent2_results.md fields and its run notes) can join the test set, else
    the reason it can't."""
    if len(row_fields) < 6 or row_fields[1] in ("", "FAILED"):
        return "no part number"
    if run_notes.get("null_part_id") or run_notes.get("to_stage4") or run_notes.get("no_number"):
        return "priced by what it is"
    choose = run_notes.get("choose") or {}
    number = c.norm(choose.get("text") or "")
    if not number:
        return "no number chosen"
    if choose.get("method") == "image-corroborated":
        return "number from the search by photo"
    seen = run_notes.get("image_corroboration")
    if seen and seen[0] == "better" and c.norm(seen[1] or "") == number:
        return "number from the search by photo"
    if number in {c.norm(r.get("text") or "") for r in run_notes.get("rescued") or []}:
        return "number from a rescue"
    if c.norm(row_fields[1]) != number:   # the row keeps the full number, eBay only has it without its revision letters
        return "number not on eBay in full"
    if (run_notes.get("gate") or {}).get("tried") and not run_notes["gate"]["tried"][-1][1]:
        return "photo check failed"
    return None


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _from_run(run):
    """Readable run label: <channel-or-website>/<folder-timestamp> when run is .../results, else <parent>/<run>."""
    if run.name == "results" and run.parent.parent.name:
        return f"{run.parent.parent.name}/{run.parent.name}"
    return f"{run.parent.name}/{run.name}"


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
    flagged = flagged_photos(agent3, agent2, run)
    if flagged is None:
        return 0
    finished = {}
    for line in agent3.read_text().splitlines():
        fields = [x.strip() for x in line.split("|")]
        if len(fields) == 5:
            finished[fields[4]] = (line, fields)
    folder = test_set_dir()
    (folder / "photos").mkdir(parents=True, exist_ok=True)
    max_parts = limit()
    run_label = _from_run(run)
    added = 0
    with open(folder / "lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        parts = read_parts(folder)
        have_photo = {p["photo_sha256"] for p in parts}
        have_number = {c.norm(p["part_number"]) for p in parts}
        for row in agent2.read_text().splitlines():
            if len(parts) >= max_parts:
                break
            row_fields = [x.strip() for x in row.split("|")]
            name = row_fields[0]
            run_notes = trace.get(name) or {}
            photo = photo_dir / name
            if why_not(row_fields, run_notes) or name in flagged or name not in finished or not photo.is_file():
                continue
            number, digest = row_fields[1], sha(photo)
            if digest in have_photo or c.norm(number) in have_number:
                continue
            line, fields = finished[name]
            n = len(parts) + 1
            kept = f"{n:03d}{photo.suffix.lower()}"
            kept_path = folder / "photos" / kept
            part = {"id": f"{n:03d}", "photo": kept, "photo_sha256": digest, "part_number": number,
                    "car": vehicle, "line": line,
                    "part_info": fields[0], "price": fields[1], "category": fields[2], "url": fields[3],
                    "listing_title": row_fields[2], "photo_read": reads.get(name), "run_notes": run_notes,
                    "from_run": run_label,
                    "from_photo": name, "collected": datetime.now(timezone.utc).isoformat(timespec="seconds")}
            shutil.copy(photo, kept_path)
            try:
                with open(folder / "parts.jsonl", "a") as out:
                    out.write(json.dumps(part, default=str) + "\n")
                    out.flush()
            except Exception:
                kept_path.unlink(missing_ok=True)
                raise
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
