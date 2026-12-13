#!/usr/bin/env python3
"""Show the BEAR website with made-up runs, for screenshots of a website change (the run history, a
run's sheet, its call log). Like discordbot/preview_posts.py for the Discord posts.

The made-up runs go in a temporary folder, deleted when the preview stops. It listens on this
computer only (127.0.0.1), in test mode (BEAR_SIM): no internet, no keys, no credit. Processing a
folder made on the preview page runs the fake run (run_steps/fake_run.py).

usage: python3 website/preview_website.py [--port 8091]     (stop it with Ctrl-C)
"""
import argparse, io, json, os, shutil, sys, tempfile, time
from pathlib import Path

from aiohttp import web
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import serve_website as sw  # noqa: E402  (puts discordbot/ and run_steps/ on the path)
import jev_client  # noqa: E402
import write_spreadsheet as ws  # noqa: E402

CHANNEL = "ford-fiesta-mk7-2012-1577311904844615782"
CAR = "FORD FIESTA MK7 2012 HATCHBACK 1.4 DIESEL"
GATE, NAMER, READER = "google/gemini-3.5-flash", "google/gemini-3.1-flash-lite", "google/gemini-3.5-flash"

# The full run: one line of each kind the website shows, and a call log covering every /run step.
LINES = [
    f"{CAR} - Wing Mirror 2S6117682 | 24.99 | 50459 | https://www.ebay.co.uk/itm/198829313470 | 001.jpg",
    "FAILED - Agent 2 - No eBay Listing Found |  |  |  | 002.jpg",
    f"↳ {CAR} - Rear Wiper Motor | 18.50 | 174116 | https://www.ebay.co.uk/itm/204411278812 | 003.jpg",
    f"{CAR} - Window Regulator Front Right | 29.99 | 174115 | https://www.ebay.co.uk/itm/226104987231 | 004.jpg",
]
NULL_PARTS = ["004.jpg"]   # priced by null part ID: a light blue line
CALLS = [   # (seconds into the run, step, photo, kind, model, cost, extra)
    (0, "photo read", "001.jpg", "chat", READER, 0.0011, {"why": "first read", "found": "2S6117682", "secs": 3.1}),
    (0, "photo read", "002.jpg", "chat", READER, 0.0012, {"why": "first read", "found": "8V51-17K441", "secs": 3.4}),
    (0, "photo read", "003.jpg", "chat", READER, 0.0010, {"why": "first read", "found": "nothing read", "secs": 2.9}),
    (0, "photo read", "004.jpg", "chat", READER, 0.0010, {"why": "first read", "found": "nothing read", "secs": 2.7}),
    (4, "photo read", "001.jpg", "jev", "typesafe/jev-1.13", 0.0020, {"found": "2S6117682", "secs": 1.2}),
    (6, "eBay check", "001.jpg", "ebay", "ebay search", 0, {"tag": "2S6117682", "found": "12 listings", "secs": 0.4}),
    (6, "eBay check", "002.jpg", "ebay", "ebay search", 0, {"tag": "8V51-17K441", "found": "0 listings", "secs": 0.5}),
    (8, "hard-read retry", "002.jpg", "chat", READER, 0.0030, {"why": "read again: the first answer was broken",
                                                               "found": "8V51-17K441", "secs": 5.2}),
    (14, "pick and price", "001.jpg", "chat", GATE, 0.0030, {"tag": "visual_gate", "found": "YES", "secs": 2.5}),
    (17, "no-number pricing", "003.jpg", "chat", READER, 0.0040, {"found": "rear wiper motor", "secs": 4.0}),
    (21, "null part ID", "004.jpg", "chat", READER, 0.0090, {"found": "window regulator, front right", "secs": 6.8}),
    (28, "possible matches", "003.jpg", "ebay", "ebay photo search", 0, {"why": "search by photo: no reading is on eBay",
                                                                           "found": "5 look-alikes", "secs": 1.9}),
    (30, "possible matches", "002.jpg", "ebay", "ebay photo search", 0, {"why": "search by photo: no reading is on eBay",
                                                                           "error": "eBay timed out", "secs": 10.0}),
    (41, "building the lines", None, "chat", NAMER, 0.0020, {"found": "4 part names", "secs": 3.3}),
]


def jpeg(colour):
    out = io.BytesIO()
    Image.new("RGB", (800, 600), colour).save(out, "JPEG")
    return out.getvalue()


def make_run(storage, where, name, photos, lines=(), null_parts=(), calls=(), started=0.0, info=None):
    d = storage / where / name
    (d / "photos").mkdir(parents=True)
    (d / "results").mkdir()
    for photo, colour in photos:
        (d / "photos" / photo).write_bytes(jpeg(colour))
    (d / "photos.tsv").write_text("".join(f"{p}\tIMG_{p}\n" for p, _ in photos))
    (d / "spend.jsonl").write_text("".join(json.dumps(
        {"t": started + secs, "kind": kind, "model": model, "cost": cost, "step": step,
         **({"photo": photo} if photo else {}), **extra}) + "\n"
        for secs, step, photo, kind, model, cost, extra in calls))
    (d / "bear.log").write_text("made-up run for the website preview\n")
    if info:
        (d / "run.json").write_text(json.dumps(info))
    if lines:
        txt = d / "results" / "agent3_results.txt"
        txt.write_text("\n".join(lines) + "\n")
        (d / "results" / "agent2_results.md").write_text("".join(f"{p} |  | 1\n" for p in null_parts))
        (d / "results" / "results.xlsx").write_bytes(
            ws.build_xlsx_bytes(ws.read_rows(str(txt)), null_part_images=ws.read_null_part_images(str(txt))))


def make_storage(storage):
    """Fill storage (a new, empty folder) with the made-up runs, their usage log and today's eBay count.
    Returns the eBay count's folder (what serve_website calls the cache)."""
    storage, now = Path(storage), time.time()
    started = now - 3600
    make_run(storage, CHANNEL, f"Q184-{time.strftime('%Y%m%d-%H%M%S', time.localtime(started))}",
             [("001.jpg", "firebrick"), ("002.jpg", "slategray"), ("003.jpg", "darkkhaki"), ("004.jpg", "steelblue")],
             LINES, NULL_PARTS, CALLS, started)
    failed = now - 86400
    make_run(storage, "website", f"Shelf 3-{time.strftime('%Y%m%d-%H%M%S', time.localtime(failed))}",
             [("001.jpg", "olive")], calls=[(0, "photo read", "001.jpg", "chat", READER, 0, {"error": "HTTP 402"})],
             started=failed, info={"folder": "Shelf 3", "car": "VW GOLF MK6 2010 1.6 TDI",
                                   "outcome": "failed", "problem": "BEAR-K01", "warnings": []})
    (storage / "usage").mkdir()
    version = (sw.ss.REPO / "VERSION").read_text().strip()
    (storage / "usage" / "usage.jsonl").write_text("".join(json.dumps(u) + "\n" for u in [
        {"t": failed + 20, "kind": "run", "channel": "website", "folder": "Shelf 3", "parts": 1, "priced": 0,
         "cost": 0, "outcome": "failed", "test_mode": True},
        {"t": started + 45, "kind": "run", "channel": CHANNEL, "folder": "Q184", "parts": 4, "priced": 3,
         "cost": round(sum(c[5] for c in CALLS), 4), "outcome": "sheet", "test_mode": True},
        {"t": started - 600, "kind": "update", "head": "preview", "version": version},
    ]))
    cache = storage / "cache"
    cache.mkdir()
    (cache / f"calls-ebay-{time.strftime('%Y-%m-%d', time.gmtime())}.count").write_bytes(b"x" * 6)
    return cache


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--port", type=int, default=8091)
    port = p.parse_args().port
    os.environ["BEAR_SIM"] = "1"
    jev_client.ENV_FILE = Path("/nonexistent/.env")   # this computer's own settings never reach the preview
    storage = Path(tempfile.mkdtemp(prefix="bear-website-preview-"))
    try:
        cache = make_storage(storage)
        print(f"BEAR website preview: http://127.0.0.1:{port}   (Ctrl-C to stop)", flush=True)
        web.run_app(sw.make_app(storage, cache), host="127.0.0.1", port=port, print=None, access_log=None)
    finally:
        shutil.rmtree(storage, ignore_errors=True)


if __name__ == "__main__":
    main()
