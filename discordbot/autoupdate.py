#!/usr/bin/env python3
"""The nightly update: once a night (bear-autoupdate.timer, 3am), if discord-bear has new commits
and no folder is running, ask for the same full update /update asks for. It leaves the same note
/update leaves, so bear-update.path runs setup.sh as root: tests, put back on a failed test,
"down"/"up" in the error channel, what changed in #update-log. Nothing new: nothing happens.

It runs as the bear user (bear-autoupdate.service) and only reads git and writes the note.
BEAR_AUTO_UPDATE=off in .env turns it off (no restart needed); /update and setup.sh still work.

usage: python3 discordbot/autoupdate.py          prints what it decided (journalctl -u bear-autoupdate)
"""
import os, subprocess, sys, time
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BRANCH = "discord-bear"
STORAGE = Path(os.environ.get("BEAR_STORAGE", "/var/lib/bear/runs"))
UPDATE_UNIT = Path("/etc/systemd/system/bear-update.path")
UPDATE_STALE = 45 * 60          # the same as bot.py: an older note was never picked up
RUN_NOTE_STALE = 12 * 3600      # a /run note this old is left over from a crash, not a folder working


def git(*args):
    return subprocess.run(["git", "-C", str(REPO), *args], check=True, capture_output=True, text=True).stdout.strip()


def busy(running_dir, now=None):
    """Folders still working: the bot keeps one note per /run in running/ (bot.py remember_run), the
    BEAR website one per run in website/running/ (website/process_folder.py)."""
    now = now or time.time()
    try:
        notes = list(Path(running_dir).glob("*.json"))
    except OSError:
        return 0
    n = 0
    for p in notes:
        try:
            if now - p.stat().st_mtime < RUN_NOTE_STALE:
                n += 1
        except OSError:
            pass
    return n


def waiting(request, now=None):
    """An update note is already waiting (from /update or an earlier night)."""
    try:
        return (now or time.time()) - Path(request).stat().st_mtime < UPDATE_STALE
    except OSError:
        return False


def decide(enabled, installed, here, latest, working, queued):
    """(update?, why) for the log."""
    if not enabled:
        return False, "nightly update is off (BEAR_AUTO_UPDATE=off)"
    if not installed:
        return False, "the update watcher (bear-update.path) isn't installed: run setup.sh by hand once"
    if here == latest:
        return False, f"already up to date ({here[:12]})"
    if queued:
        return False, "an update is already waiting to start"
    if working:
        return False, f"{working} folder{'' if working == 1 else 's'} running: trying again tomorrow night"
    return True, f"new commits on {BRANCH} ({here[:12]} -> {latest[:12]}): updating"


def enabled():
    sys.path.insert(0, str(REPO / "discordbot"))
    try:
        import heartbeat as hb   # the .env reader the rest of the bot uses (stdlib only)
        v = hb.setting("BEAR_AUTO_UPDATE")
    except Exception:
        v = os.environ.get("BEAR_AUTO_UPDATE")
    return (v or "on").strip().lower() not in ("off", "0", "no", "false")


def main():
    on = enabled()
    here = latest = ""
    if on:
        git("fetch", "-q", "origin", BRANCH)
        here, latest = git("rev-parse", "HEAD"), git("rev-parse", f"origin/{BRANCH}")
    request = STORAGE / "update-request"
    working = busy(STORAGE / "running") + busy(STORAGE / "website" / "running")
    go, why = decide(on, UPDATE_UNIT.exists(), here, latest, working, waiting(request))
    print(why)
    if go:
        request.parent.mkdir(parents=True, exist_ok=True)
        request.write_text(f"nightly update {datetime.now(timezone.utc).isoformat()}\n")


if __name__ == "__main__":
    main()
