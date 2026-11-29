#!/usr/bin/env python3
"""Keeps the repo tidy (owner, 29 Nov 2026: easy to find your way round, for people and agents).

Checked:
  (that every test runs on GitHub and in setup.sh is checked in test_discord_offline.py)
  1. every link between the repo's Markdown files points at a file or folder that exists;
  2. the top level holds only what the README's map lists, so a stray folder gets noticed;
  3. nothing live points at folders that were removed (harness/, legacy/) or at the old guide places.

usage: python3 tests/test_repo_offline.py
"""
import re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FAILS = []


def check(what, ok):
    if not ok:
        FAILS.append(f"FAIL {what}")


def tracked():
    """Files git tracks, so stray local files (on a Mac or the server) never fail an update."""
    r = subprocess.run(["git", "-C", str(ROOT), "ls-files"], capture_output=True, text=True)
    return [ROOT / f for f in r.stdout.splitlines()] if r.returncode == 0 else None


def md_files(files):
    # docs/history is kept as written at the time, old links and all
    return [p for p in files if p.suffix == ".md" and "history" not in p.relative_to(ROOT).parts]


def main():
    files = tracked()
    if files is None:
        print("repo checks: git not available here, checks skipped")
        return

    for md in md_files(files):
        for target in re.findall(r"\]\(([^)\s]+)\)", md.read_text()):
            if target.startswith(("http", "#", "mailto:")):
                continue
            path = (md.parent / target.split("#")[0]).resolve()
            check(f"{md.relative_to(ROOT)} links to {target}", path.exists())

    readme = (ROOT / "README.md").read_text()
    for name in sorted({f.relative_to(ROOT).parts[0] for f in files}):
        if not name.startswith(".") and name != "README.md":
            check(f"README.md's map mentions the top-level {name}", f"`{name}" in readme)

    gone = ("harness/", "legacy/", "discordbot/SETUP.md", "discordbot/FRONTEND.md")
    for f in files:
        rel = f.relative_to(ROOT)
        if "history" in rel.parts or rel.name == "CHANGELOG.md" or not f.is_file():   # history as written
            continue
        if f.suffix not in {".py", ".md", ".sh", ".yml", ".example", ".service"} or f.name == Path(__file__).name:
            continue
        text = f.read_text(errors="ignore")
        for g in gone:
            check(f"{rel} no longer mentions {g}", g not in text)


if __name__ == "__main__":
    main()
    if FAILS:
        print("\n".join(FAILS))
        sys.exit(f"repo checks: {len(FAILS)} failed")
    print("repo checks: all passed")
