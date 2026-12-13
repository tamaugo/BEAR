#!/usr/bin/env python3
"""Says which folders of part photos in Google Drive are new or changed, so they can be sorted into parts.

Run it every 10 minutes (docs/drive-watch.md). It reads Drive through `orca drive list`, which uses
Google's own Drive API and the Google account connected to Orca, and never changes anything there.

usage: python3 drive_watch/watch_drive.py [--state DIR] [--dry-run]
"""
import argparse, fcntl, hashlib, json, subprocess, sys, time
from datetime import datetime, timezone
from pathlib import Path

ROOT_ID = "12A9iAjA5STXkg-BhgWN3LlpnAbA-h-t9"          # Zlompol - Alfie
TEST_MATERIAL_ID = "1AH9XVb8xsLyLJHn8GLmzd0EaGH2EAP0s"  # already run: only later changes count
SKIP_IDS = {                                            # never opened
    "1RCrP9HCqMLlVITk9OyT3aWPv0UE2l77L",   # file renamer
    "1iI2TrVlcCQwJaDiNRhP0XfETDCTLDKIG",   # Experimento
    "1Dp5xMnDASvOM8PN9ace7emnzZ9Tw6v5Y",   # Q189 HCRV3-2 26-11, already being run
    "1x24HZ0soVMircA9-VvM0A3ycG-kGm7uT",   # Q191 HCRV3-2 26-11, already being run
    "1hzP9nZFLVVdIzWdsISEa15dm2UwqnZa3",   # Q191 MCX5MK1-1 26-11, already being run
}
FOLDER_TYPE = "application/vnd.google-apps.folder"
STATE_DIR = Path.home() / ".local/state/bear-drive-watch"


def list_page(folder_id, page=None):
    """One page (up to 50) of what is in a Drive folder, trying again with longer waits if it fails."""
    cmd = ["orca", "drive", "list", folder_id, "--limit", "50", "--json"] + (["--page", page] if page else [])
    for wait in (2, 4, 8, None):
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            reply = json.loads(r.stdout)
            if reply["ok"]:
                return reply["result"]
            problem = reply["error"]["message"]
        except (subprocess.TimeoutExpired, ValueError) as e:
            problem = str(e)
        if wait is None:
            raise RuntimeError(f"could not list Drive folder {folder_id}: {problem}")
        time.sleep(wait)


def children(folder_id, lister):
    page = None
    while True:
        result = lister(folder_id, page)
        yield from result["files"]
        page = result.get("nextPageToken")
        if not page:
            return


def files_under(folder_id, lister):
    """Every file in a folder and its subfolders, as (id, name, when changed)."""
    for item in children(folder_id, lister):
        if item["mimeType"] == FOLDER_TYPE:
            yield from files_under(item["id"], lister)
        else:
            yield item["id"], item["name"], item["modifiedAt"]


def scan(lister):
    """The folders being watched: each one in Zlompol - Alfie, and each one inside TEST MATERIAL."""
    found = {}

    def add(parent_id, prefix, in_test_material):
        for item in children(parent_id, lister):
            if item["mimeType"] != FOLDER_TYPE or item["id"] in SKIP_IDS:
                continue
            if item["id"] == TEST_MATERIAL_ID:
                add(item["id"], item["name"] + "/", True)
                continue
            files = sorted(files_under(item["id"], lister))
            found[item["id"]] = {"folder": prefix + item["name"], "files": len(files),
                                 "print": hashlib.sha256(json.dumps(files).encode()).hexdigest(),
                                 "in_test_material": in_test_material}

    add(ROOT_ID, "", False)
    return found


def compare(state, found, now):
    """(new state, folders ready to sort). A folder is ready once two checks in a row see the same
    files in it, so one that is still uploading waits. state is None on the very first run."""
    new_state, ready = {}, []
    for folder_id, f in found.items():
        old = (state or {}).get(folder_id, {})
        done = old.get("done")
        if state is None and f["in_test_material"]:
            done = f["print"]
        elif f["files"] and old.get("seen") == f["print"] and done != f["print"]:
            ready.append({"folder_id": folder_id, "folder": f["folder"], "files": f["files"],
                          "change": "updated" if done else "new", "found_at": now})
            done = f["print"]
        new_state[folder_id] = {"folder": f["folder"], "seen": f["print"], "done": done}
    return new_state, ready


def check_drive(state_dir, lister=list_page, dry_run=False):
    """One check. Ready folders are added to ready.jsonl; if Drive can't be read, nothing is saved."""
    state_dir.mkdir(parents=True, exist_ok=True)
    with open(state_dir / "lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("the last check is still running", file=sys.stderr)
            return []
        state_file = state_dir / "state.json"
        state = json.loads(state_file.read_text()) if state_file.exists() else None
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        new_state, ready = compare(state, scan(lister), now)
        if not dry_run:
            with open(state_dir / "ready.jsonl", "a") as out:
                out.writelines(json.dumps(r) + "\n" for r in ready)
            tmp = state_file.with_suffix(".tmp")
            tmp.write_text(json.dumps(new_state, indent=1))
            tmp.replace(state_file)
        print(f"{len(new_state)} folders checked, {len(ready)} ready to sort", file=sys.stderr)
        return ready


def main():
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    args.add_argument("--state", type=Path, default=STATE_DIR, help=f"where it remembers folders (default {STATE_DIR})")
    args.add_argument("--dry-run", action="store_true", help="check, but save nothing")
    a = args.parse_args()
    for r in check_drive(a.state, dry_run=a.dry_run):
        print(json.dumps(r))


if __name__ == "__main__":
    main()
