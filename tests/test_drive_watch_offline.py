#!/usr/bin/env python3
"""The Drive watcher (drive_watch/watch_drive.py), against a made-up Drive. No network.

usage: python3 tests/test_drive_watch_offline.py
"""
import json, subprocess, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "drive_watch"))
import watch_drive as w

FAILS = []
RUNNING = "1Dp5xMnDASvOM8PN9ace7emnzZ9Tw6v5Y"


def check(what, ok):
    if not ok:
        FAILS.append(f"FAIL {what}")


def folder(i, name):
    return {"id": i, "name": name, "mimeType": w.FOLDER_TYPE, "modifiedAt": 1}


def photo(i, changed=1):
    return {"id": i, "name": i + ".JPEG", "mimeType": "image/jpeg", "modifiedAt": changed}


class FakeDrive:
    """Folder id -> what is in it; hands out two items a page."""
    def __init__(self, tree):
        self.tree, self.opened = tree, set()

    def __call__(self, folder_id, page=None):
        self.opened.add(folder_id)
        start = int(page or 0)
        items = self.tree.get(folder_id, [])
        more = {"nextPageToken": str(start + 2)} if start + 2 < len(items) else {}
        return {"files": items[start:start + 2], **more}


def names(ready):
    return [(r["folder"], r["change"], r["files"]) for r in ready]


def watching(state_dir):
    drive = FakeDrive({
        w.ROOT_ID: [folder(next(iter(w.SKIP_IDS)), "skipped"), folder(RUNNING, "Q189"),
                    folder(w.TEST_MATERIAL_ID, "TEST MATERIAL "), photo("loose")],
        w.TEST_MATERIAL_ID: [folder("old", "Q232")],
        "old": [photo("a")],
    })
    check("first run: TEST MATERIAL counts as already done", w.check_drive(state_dir, drive) == [])
    check("skipped and running folders are never opened", not drive.opened & w.SKIP_IDS)
    check("and stay quiet on the next run", w.check_drive(state_dir, drive) == [])

    drive.tree[w.ROOT_ID].append(folder("car", "Q200 "))
    drive.tree["car"] = []
    w.check_drive(state_dir, drive)
    check("an empty folder is not ready", w.check_drive(state_dir, drive) == [])
    drive.tree["car"] = [photo("p1"), photo("p2")]
    check("a folder just changed waits one check", w.check_drive(state_dir, drive) == [])
    drive.tree["car"] += [folder("sub", "more")]
    drive.tree["sub"] = [photo("p3")]
    check("still uploading: waits again", w.check_drive(state_dir, drive) == [])
    check("a dry run finds it", names(w.check_drive(state_dir, drive, dry_run=True)) == [("Q200 ", "new", 3)])
    check("new folder, every page and subfolder, name kept exactly",
          names(w.check_drive(state_dir, drive)) == [("Q200 ", "new", 3)])
    check("reported once", w.check_drive(state_dir, drive) == [])

    drive.tree["old"] = [photo("a", changed=2)]
    w.check_drive(state_dir, drive)
    check("a change inside TEST MATERIAL is an update",
          names(w.check_drive(state_dir, drive)) == [("TEST MATERIAL /Q232", "updated", 1)])

    before = (state_dir / "state.json").read_text()

    def broken(folder_id, page=None):
        if folder_id == "car":
            raise RuntimeError("Drive is down")
        return drive(folder_id, page)

    try:
        w.check_drive(state_dir, broken)
        check("a failed check raises", False)
    except RuntimeError:
        pass
    check("a failed check saves nothing", (state_dir / "state.json").read_text() == before)

    ready = [json.loads(line) for line in (state_dir / "ready.jsonl").read_text().splitlines()]
    check("ready.jsonl holds each ready folder once", [r["folder_id"] for r in ready] == ["car", "old"])


def retries():
    replies = ['{"ok": false, "error": {"message": "rate limit"}}', "not json",
               '{"ok": true, "result": {"files": []}}']
    real_run, real_sleep, waits = subprocess.run, w.time.sleep, []
    w.subprocess.run = lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, replies.pop(0), "")
    w.time.sleep = waits.append
    try:
        check("a refused listing is tried again", w.list_page("x") == {"files": []})
        check("with longer waits", waits == [2, 4])
        replies.extend(["not json"] * 4)
        try:
            w.list_page("x")
            check("gives up after four tries", False)
        except RuntimeError:
            pass
    finally:
        w.subprocess.run, w.time.sleep = real_run, real_sleep


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d:
        watching(Path(d))
    retries()
    if FAILS:
        print("\n".join(FAILS))
        sys.exit(f"Drive watcher: {len(FAILS)} failed")
    print("Drive watcher: all passed")
