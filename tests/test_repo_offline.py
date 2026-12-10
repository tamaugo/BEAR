#!/usr/bin/env python3
"""Keeps the repo tidy: easy to find your way round, for people and agents.

Checked:
  (that every test runs on GitHub and in setup.sh is checked in test_discord_offline.py)
  1. every link between the repo's Markdown files points at a file or folder that exists;
  2. the top level holds only what the README's map lists, so a stray folder gets noticed;
  3. no call log is in git, and .gitignore's rules work;
     nothing live points at old names (bear2/, pipeline/, tools/, harness/, legacy/, the old guide names);
  4. the files the server's update needs are still where it looks for them. During an update the
     server keeps running the OLD setup.sh, with its old list of test files, and its installed
     services start autoupdate.py, setup.sh and bot.py by path. Renaming any of them would make
     every update fail and put itself back, so BEAR would never update again;
  5. no Python file says who decided something and when. Say what the code does and why.
     A decision goes in docs/how-bear-works.md or GLOSSARY.md.

usage: python3 tests/test_repo_offline.py
"""
import re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FAILS = []
SERVER_NEEDS = [
    "requirements.txt", "discordbot/requirements.txt", "discordbot/bot.py", "discordbot/autoupdate.py",
    "discordbot/heartbeat.py", "discordbot/deploy/setup.sh", "discordbot/deploy/env.example",
    "discordbot/deploy/bear-send", "discordbot/deploy/bear-bot.service", "discordbot/deploy/bear-update.service",
    "discordbot/deploy/bear-update.path", "discordbot/deploy/bear-autoupdate.service",
    "discordbot/deploy/bear-autoupdate.timer", "discordbot/deploy/bear-web.service", "website/serve_website.py",
    # the test list in setup.sh as it was on 29 Nov 2026
    "tests/test_names_offline.py", "tests/test_discord_offline.py", "tests/test_discord_look_offline.py",
    "tests/test_partid_offline.py", "tests/test_agent3_validator.py", "tests/test_no_number_offline.py",
    "tests/test_wrong_lines_offline.py", "tests/test_discord_flow_offline.py",
]


def check(what, ok):
    if not ok:
        FAILS.append(f"FAIL {what}")


def tracked():
    """Files git tracks, so stray local files (on a Mac or the server) never fail an update."""
    r = subprocess.run(["git", "-C", str(ROOT), "ls-files"], capture_output=True, text=True)
    return [ROOT / f for f in r.stdout.splitlines()] if r.returncode == 0 else None


def owner_dated(text):
    """Notes that name who decided a thing and when, such as a dated owner note.

    The pattern is built from pieces so this file does not contain the note it is looking for.
    """
    who = "own" + "er"
    iso = r"\d{4}-\d{2}-\d{2}"
    long = r"\d{1,2}\s+[A-Za-z]+\s+\d{4}"
    return re.compile("|".join((
        who + r"\s*,\s*(?:" + iso + r"|" + long + r")",
        who + r"\s+" + iso,
        who + r"(?:'s|\u2019s)\s+rules?\s*\(\s*\d{4}",
        who + r"-approved\b[\s\S]{0,80}?\d{4}",
        who + r"(?:'s|\u2019s)\s+\"[^\"]{0,40}\"\s*,\s*" + long,
    )), re.I).finditer(text)


def path_inserts(text):
    """(line number, the folder being added) for each sys.path insert or append on one line."""
    found = []
    for n, line in enumerate(text.splitlines(), 1):
        m = re.search(r"sys\.path\.(?:insert|append)\((.*)\)\s*(?:#.*)?$", line.strip())
        if m:
            found.append((n, re.sub(r"\s+", "", m.group(1))))
    return found


def md_files(files):
    # docs/history is kept as written at the time, old links and all
    return [p for p in files if p.suffix == ".md" and "history" not in p.relative_to(ROOT).parts]


def main():
    for f in SERVER_NEEDS:
        check(f"{f} is still there (the server's update needs it; see the top of this file)", (ROOT / f).is_file())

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

    check("no call log (spend.jsonl) is in git", not any(f.name == "spend.jsonl" for f in files))
    for line in (ROOT / ".gitignore").read_text().splitlines():
        check(f".gitignore: comments go on their own line, or the rule stops working: {line!r}",
              line.startswith("#") or " #" not in line)

    gone = ("bear2/", "pipeline/", "tools/", "harness/", "legacy/", "SETUP.md", "FRONTEND.md", "CURRENT.md",
            "agent3_validator.py", "look.py", "common.py", "image_hints.py", "partid_bot.py")
    for f in files:
        rel = f.relative_to(ROOT)
        if "history" in rel.parts or rel.name == "CHANGELOG.md" or not f.is_file():   # history as written
            continue
        if f.suffix not in {".py", ".md", ".sh", ".yml", ".example", ".service"} or f.name == Path(__file__).name:
            continue
        text = f.read_text(errors="ignore")
        for g in gone:
            check(f"{rel} no longer mentions {g}", not re.search(rf"(?<![\w/.-]){re.escape(g)}", text))

    for f in files:
        if f.suffix != ".py" or not f.is_file():
            continue
        rel = f.relative_to(ROOT)
        if "history" in rel.parts:
            continue
        text = f.read_text(errors="ignore")
        seen = {}
        for n, arg in path_inserts(text):
            if arg in seen:
                check(f"{rel}:{n} adds the same folder to the Python path as line {seen[arg]}. "
                      "One insert is enough; a second copy is how the path list grows", False)
            else:
                seen[arg] = n
        for hit in owner_dated(text):
            line_no = text.count("\n", 0, hit.start()) + 1
            shown = " ".join(hit.group().split())
            check(f"{rel}:{line_no} says who decided it and when ({shown!r}). "
                  "Say what the code does and why. A decision goes in docs/how-bear-works.md or GLOSSARY.md",
                  False)


if __name__ == "__main__":
    main()
    if FAILS:
        print("\n".join(FAILS))
        sys.exit(f"repo checks: {len(FAILS)} failed")
    print("repo checks: all passed")
