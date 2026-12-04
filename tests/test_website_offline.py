#!/usr/bin/env python3
"""Offline checks for the BEAR website (website/): what the page is sent about the runs, spreadsheet
downloads named <folder>.xlsx exactly as typed, part photo thumbnails, that a run id or photo name
from the page can't reach any other file, that no key reaches the page, and that the service,
setup.sh and Tailscale agree on where the website is. No network, no keys, no credit.

usage: python3 tests/test_website_offline.py
"""
import asyncio, io, json, os, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "website"))
os.environ["BEAR_SIM"] = "1"   # test mode: the OpenRouter key is never checked
os.environ["OPENROUTER_API_KEY"] = "sk-or-test-NEVER-SHOWN"
os.environ["BEAR_RUN_CAP_USD"] = "3"
import serve_website as sw  # noqa: E402
import server_state as ss  # noqa: E402
from aiohttp.test_utils import TestClient, TestServer  # noqa: E402
from PIL import Image  # noqa: E402

fails = []


def check(what, got, want):
    if got != want:
        fails.append(f"{what}: got {got!r}, want {want!r}")


def jpeg(colour="red"):
    out = io.BytesIO()
    Image.new("RGB", (800, 600), colour).save(out, "JPEG")
    return out.getvalue()


def make_run(storage, where, dir_name, rows, photos=("001.jpg",), spend=(), log=""):
    d = storage / where / dir_name
    (d / "photos").mkdir(parents=True)
    (d / "results").mkdir()
    for p in photos:
        (d / "photos" / p).write_bytes(jpeg())
    (d / "photos.tsv").write_text("".join(f"{p}\tIMG_{p}\thttps://discord.com/x\n" for p in photos))
    (d / "spend.jsonl").write_text("".join(json.dumps(r) + "\n" for r in spend))
    (d / "bear.log").write_text(log)
    if rows:
        txt = d / "results" / "agent3_results.txt"
        txt.write_text("\n".join(rows) + "\n")
        subprocess.run([sys.executable, str(ROOT / "run_steps" / "write_spreadsheet.py"), str(txt),
                        str(d / "results" / "results.xlsx")], check=True, capture_output=True)
    return d


async def main():
    storage = Path(tempfile.mkdtemp(prefix="bear-website-test-"))
    cache = storage / "cache"
    cache.mkdir()
    today = time.strftime("%Y-%m-%d", time.gmtime())
    (cache / f"calls-ebay-{today}.count").write_bytes(b"x" * 7)
    channel = "honda-cr-v-1577311904844615782"
    started = time.time() - 600
    # The folder was typed as Q1/2: on disk the / is its look-alike, in the usage log it is as typed.
    run = make_run(storage, channel, "Q1\uff0f2-20261201-165141", [
        "HONDA CR-V MK3 2008 - Wing Mirror | 24.99 | 50459 | https://www.ebay.co.uk/itm/198829313470 | 001.jpg",
        "HONDA CR-V MK3 2008 - FAILED (eBay Lookup Unavailable) |  |  |  | 002.jpg",
    ], photos=("001.jpg", "002.jpg"), spend=[
        {"t": started, "model": "google/gemini-3.1-flash-lite", "cost": 0.004, "prompt_tokens": 1000, "completion_tokens": 50},
        {"t": started + 5, "model": "typesafe/jev-1.13", "cost": 0.002},
    ], log="model failed\nBEAR-E01 most rows failed\n")
    old = make_run(storage, channel, "Q9-20261130-090000", [], photos=())   # stopped before its spreadsheet
    os.utime(old / "photos.tsv", (started - 86400,) * 2)   # no cost log: it started when its photos came
    (storage / "usage").mkdir()
    (storage / "usage" / "usage.jsonl").write_text("".join(json.dumps(u) + "\n" for u in [
        {"t": started + 60, "kind": "run", "channel": "honda-cr-v-1577311904844615782", "folder": "Q1/2",
         "parts": 2, "priced": 1, "cost": 0.006, "outcome": "sheet", "dev": False},
        {"t": started + 70, "kind": "update", "head": "abc", "version": "0.5.1"},
    ]))
    for not_runs in ("part-id", "renames", "running", "shadow"):
        (storage / not_runs / "Q5-20261201-165141").mkdir(parents=True)   # looks like a run, isn't one
    (storage / "part-id" / "spend.jsonl").write_text(json.dumps({"t": started, "model": "m", "cost": 0.01}) + "\n")

    async with TestClient(TestServer(sw.make_app(storage, cache))) as client:
        r = await client.get("/")
        check("page: served", (r.status, r.content_type), (200, "text/html"))

        r = await client.get("/api/data")
        body = await r.text()
        data = json.loads(body)
        snap = data["snapshot"]
        check("data: no key reaches the page", "sk-or-test" in body, False)
        check("data: only the settings the page shows", set(snap["settings"]) <= set(ss.SETTINGS), True)
        check("data: the spend cap is shown", snap["settings"].get("BEAR_RUN_CAP_USD"), "3")
        check("data: only real runs, newest first", [r["folder"] for r in snap["runs"]], ["Q1/2", "Q9"])
        first = snap["runs"][0]
        check("data: folder name exactly as typed, from the usage log", first["folder"], "Q1/2")
        check("data: car channel name", first["channel"], "honda-cr-v")
        check("data: matched to its usage line", (first["outcome"], first["parts"], first["priced"]), ("sheet", 2, 1))
        check("data: the run's lines", [(l["kind"], l["price"], l["image"]) for l in first["lines"]],
              [("priced", 24.99, "001.jpg"), ("failed", None, "002.jpg")])
        check("data: spend adds up", (round(first["spend"]["cost"], 6), first["spend"]["calls"], first["spend"]["tokens"]),
              (0.006, 2, 1050))
        check("data: error codes from the log", first["error_codes"], ["E01"])
        check("data: photos", first["photos"], ["001.jpg", "002.jpg"])
        check("data: a run with no spreadsheet", (snap["runs"][1]["has_sheet"], snap["runs"][1]["lines"]), (False, None))
        check("data: eBay calls today", snap["ebay_calls"].get(today), 7)
        check("data: #part-id spend", round(snap["part_id_spend"]["cost"], 6), 0.01)
        check("data: version from the usage log", snap["version"], "0.5.1")
        check("data: key not checked in test mode", data["openrouter"]["text"], "test mode: key not checked")

        rid = first["id"]
        r = await client.get("/api/sheet", params={"run": rid})
        check("sheet: downloads", r.status, 200)
        check("sheet: named <folder>.xlsx, exactly as typed (look-alike / in the file name)",
              r.headers.get("Content-Disposition"), "attachment; filename*=UTF-8''Q1%EF%BC%8F2.xlsx")
        check("sheet: the run's own file", await r.read(), (run / "results" / "results.xlsx").read_bytes())
        for bad in (snap["runs"][1]["id"], "nope", f"{channel}/../../etc", "../usage", "part-id/Q5-20261201-165141"):
            r = await client.get("/api/sheet", params={"run": bad})
            check(f"sheet: nothing for {bad!r}", r.status, 404)

        r = await client.get("/api/photo", params={"run": rid, "name": "001.jpg"})
        got = await r.read()
        check("photo: a thumbnail", (r.status, r.content_type), (200, "image/jpeg"))
        check("photo: small", max(Image.open(io.BytesIO(got)).size) <= 240, True)
        for name in ("003.jpg", "../results/results.xlsx", "../../usage/usage.jsonl", ""):
            r = await client.get("/api/photo", params={"run": rid, "name": name})
            check(f"photo: nothing for {name!r}", r.status, 404)

    # The key check: a failure shows as a failure, never stops the page
    os.environ.pop("BEAR_SIM")
    site = sw.Website(storage, cache, check_key=lambda: (_ for _ in ()).throw(TimeoutError()))
    check("key check: failure shown", (await site.data())["openrouter"]["ok"], False)
    site = sw.Website(storage, cache, check_key=lambda: {"ok": True, "text": "key works", "spent": 1.0, "left": 2.0})
    check("key check: passed on", (await site.data())["openrouter"]["left"], 2.0)


asyncio.run(main())

# The service, setup.sh and Tailscale agree on where the website is
deploy = ROOT / "discordbot" / "deploy"
svc = (deploy / "bear-web.service").read_text()
setup = (deploy / "setup.sh").read_text()
check("service: starts the website by its path", "ExecStart=/opt/bear/.venv/bin/python /opt/bear/website/serve_website.py" in svc
      and (ROOT / "website" / "serve_website.py").is_file(), True)
check("service: runs as bear, not root", "User=bear" in svc, True)
check("setup.sh: installs and starts the website", all(x in setup for x in (
    'bear-web.service" /etc/systemd/system/bear-web.service', "enable -q bear-web", "restart bear-web")), True)
check("setup.sh: Tailscale points at the website's port", f"http://127.0.0.1:{sw.PORT}" in setup, True)
check("setup.sh: never on the open internet", "funnel" in setup, False)

if fails:
    print("\n".join(fails))
    sys.exit(f"{len(fails)} failed")
print("all website checks passed")
