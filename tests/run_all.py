#!/usr/bin/env python3
"""Run every offline test (free, no network, no keys). One command for people, agents and GitHub.

It finds every tests/test_*.py by itself, so a new test is picked up without editing a list here.
Each test runs on its own; at the end you get one line per test and "all passed" or what failed.

usage: python3 tests/run_all.py      (needs discord.py and Pillow: pip install -r requirements.txt -r discordbot/requirements.txt)
"""
import subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main():
    tests = sorted(HERE.glob("test_*.py"))
    failed = []
    for t in tests:
        r = subprocess.run([sys.executable, str(t)], capture_output=True, text=True)
        last = (r.stdout.strip().splitlines() or [""])[-1]
        print(f"{'ok  ' if r.returncode == 0 else 'FAIL'}  {t.name}: {last}")
        if r.returncode != 0:
            failed.append(t.name)
            print(r.stdout[-3000:] + r.stderr[-3000:])
    if failed:
        sys.exit(f"{len(failed)} of {len(tests)} tests failed: {', '.join(failed)}")
    print(f"all {len(tests)} tests passed")


if __name__ == "__main__":
    main()
