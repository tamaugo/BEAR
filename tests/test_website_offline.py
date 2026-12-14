#!/usr/bin/env python3
"""Offline checks for the BEAR website (website/): what the page is sent about the runs, spreadsheet
downloads named <folder>.xlsx exactly as typed, part photo thumbnails, that a run id or photo name
from the page can't reach any other file, that no key reaches the page, and that the service,
setup.sh and Tailscale agree on where the website is. Then website folders: name and car exactly as
typed and both required, uploads in order (zips unpacked in place, HEIC and non-photos turned away by
name, too-big files refused), taking a photo out, processing in test mode (a spreadsheet, the usage
log, process again, refused while processing or with no photos), the run limit shared with the bot,
runs cut off by a restart, and photos deleted only after a folder has run. No network, no keys, no credit.

usage: python3 tests/test_website_offline.py
"""
import asyncio, io, json, os, re, subprocess, sys, tempfile, time, zipfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "website"))
sys.path.insert(0, str(ROOT / "run_steps"))
os.environ["BEAR_SIM"] = "1"   # test mode (fake_run.py's "ok"): the OpenRouter key is never checked
os.environ["BEAR_SIM_PAUSE"] = "0.01"
os.environ["OPENROUTER_API_KEY"] = "sk-or-test-NEVER-SHOWN"
os.environ["BEAR_RUN_CAP_USD"] = "3"
import jev_client  # noqa: E402
jev_client.ENV_FILE = Path(tempfile.mkdtemp()) / "no.env"   # the server's own .env must not change the test
import serve_website as sw  # noqa: E402
import server_state as ss  # noqa: E402
import process_folder as pf  # noqa: E402
import start_bear as sb  # noqa: E402
import website_folders as wf  # noqa: E402
# The test's folders are in /tmp, which on the server is a small RAM disk (1.4 GB): far less than the
# room the website keeps spare on the real disk. The spare room is checked on its own below.
wf.DISK_SPARE = 0
from aiohttp import FormData  # noqa: E402
from aiohttp.test_utils import TestClient, TestServer  # noqa: E402
from PIL import ExifTags, Image  # noqa: E402

fails = []


def check(what, got, want):
    if got != want:
        fails.append(f"{what}: got {got!r}, want {want!r}")


def jpeg(colour="red", taken=None, fraction=None):
    out = io.BytesIO()
    exif = Image.Exif()
    if taken:
        exif.get_ifd(ExifTags.IFD.Exif)[ExifTags.Base.DateTimeOriginal] = taken
        if fraction:
            exif.get_ifd(ExifTags.IFD.Exif)[ExifTags.Base.SubsecTimeOriginal] = fraction
    Image.new("RGB", (800, 600), colour).save(out, "JPEG", exif=exif)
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


def zipped(members, bodies=None):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, body in zip(members, bodies or [jpeg("blue")] * len(members)):
            z.writestr(name, body)
    return out.getvalue()


async def upload(client, fid, files):
    form = FormData()
    for name, body in files:
        form.add_field("files", body, filename=name)
    return await client.post(f"/api/folders/{fid}/photos", data=form, headers={"X-BEAR": "1"})


async def finished(site, fid, seconds=60):
    end = time.time() + seconds
    while fid in site.runs.going and time.time() < end:
        await asyncio.sleep(0.05)
    return fid not in site.runs.going


async def taken_order_checks(client, storage):
    """The rows follow the order the photos were taken, whatever the files are called."""
    fid = wf.create(storage, "Q180", "KIA VENGA")["id"]
    at = lambda second, fraction=None: jpeg(taken=f"2026:12:07 15:00:{second:02d}", fraction=fraction)
    await upload(client, fid, [("NULL_IMG_4672.jpg", at(40)), ("NULL_IMG_4395.jpg", at(20, "900")), ("no_time.jpg", jpeg()),
                               ("PN_IMG_4392.jpg", at(10)), ("PN_IMG_4394.jpg", at(20, "100"))])
    r = await upload(client, fid, [("later.zip", zipped(["a.jpg", "b.jpg"], [at(30), jpeg(taken="0000:00:00 00:00:00")]))])
    check("taken order: across uploads and zips, photos with no time last in upload order",
          [p["from"] for p in (await r.json())["folder"]["photos"]],
          ["PN_IMG_4392.jpg", "PN_IMG_4394.jpg", "NULL_IMG_4395.jpg", "later.zip/a.jpg", "NULL_IMG_4672.jpg",
           "no_time.jpg", "later.zip/b.jpg"])


async def folder_checks(client, storage):
    site = client.server.app["site"]
    H = {"X-BEAR": "1"}
    r = await client.post("/api/folders", json={"name": "Q184", "car": "FORD FIESTA"})
    check("changes need X-BEAR (another web site can't send it)", r.status, 403)
    r = await client.post("/api/folders", json={"name": "  ", "car": "FORD FIESTA"}, headers=H)
    check("new folder: a name is required", (r.status, (await r.json())["error"]), (400, "Type the folder's name"))
    r = await client.post("/api/folders", json={"name": "Q184", "car": " "}, headers=H)
    check("new folder: the car is required", r.status, 400)
    r = await client.post("/api/folders", json={"name": "x" * 300, "car": "FORD"}, headers=H)
    check("new folder: too long for a file name", r.status, 400)
    r = await client.post("/api/folders", json={"name": " Q1/2 ✓ ", "car": "FORD | FIESTA\nMK7 2012"}, headers=H)
    folder = (await r.json())["folder"]
    fid = folder["id"]
    check("new folder: name exactly as typed", folder["name"], " Q1/2 ✓ ")
    check("new folder: car on one line, no |", folder["car"], "FORD FIESTA MK7 2012")

    r = await upload(client, fid, [
        ("IMG_10.jpg", jpeg()), ("IMG_2.jpg", jpeg()), ("batch.zip", zipped(["b/002.jpg", "b/001.jpg", "__MACOSX/b/._001.jpg"])),
        ("x.HEIC", b"heic"), ("notes.txt", b"hi"), ("fake.jpg", b"not a photo")])
    out = await r.json()
    check("upload: no time taken in any, so upload order (a zip's photos at its place)",
          [p["from"] for p in out["folder"]["photos"]],
          ["IMG_10.jpg", "IMG_2.jpg", "batch.zip/b/002.jpg", "batch.zip/b/001.jpg"])
    check("upload: the rest turned away by name", sorted(x["name"] for x in out["refused"]), ["fake.jpg", "notes.txt", "x.HEIC"])
    r = await upload(client, fid, [("IMG_1.jpg", jpeg())])
    photos = (await r.json())["folder"]["photos"]
    check("upload: the next upload goes on the end", photos[-1]["from"], "IMG_1.jpg")
    check("upload: nothing left half-saved", list((storage / "website" / "incoming").iterdir()), [])

    limit, wf.PHOTO_MAX_BYTES = wf.PHOTO_MAX_BYTES, 1000
    r = await upload(client, fid, [("IMG_3.jpg", jpeg())])
    wf.PHOTO_MAX_BYTES = limit
    check("upload: too big is refused", r.status, 413)
    check("upload: and nothing of it is kept", (len(wf.load(storage, fid)["photos"]), list((storage / "website" / "incoming").iterdir())),
          (5, []))

    spare, wf.DISK_SPARE = wf.DISK_SPARE, 10**18
    r = await upload(client, fid, [("IMG_3.jpg", jpeg())])
    wf.DISK_SPARE = spare
    check("upload: refused when the disk is nearly full", ((await r.json())["error"], r.status),
          ("The server's disk is nearly full: nothing was saved", 507))
    check("upload: and nothing of it is kept", len(wf.load(storage, fid)["photos"]), 5)

    r = await client.get(f"/api/folders/{fid}/photos/{photos[0]['file']}")
    check("folder photo: a thumbnail", (r.status, r.content_type), (200, "image/jpeg"))
    for bad in ("../folder.json", "..%2Ffolder.json", "9999.jpg"):
        r = await client.get(f"/api/folders/{fid}/photos/{bad}")
        check(f"folder photo: nothing for {bad!r}", r.status, 404)
    r = await client.get("/api/folders/../photos/x.jpg")
    check("folder: a made-up id finds nothing", r.status, 404)

    r = await client.delete(f"/api/folders/{fid}/photos/{photos[-1]['file']}", headers=H)
    check("remove: the photo is gone", [p["from"] for p in (await r.json())["folder"]["photos"]],
          ["IMG_10.jpg", "IMG_2.jpg", "batch.zip/b/002.jpg", "batch.zip/b/001.jpg"])
    check("remove: from the disk too", (storage / "website" / "folders" / fid / "photos" / photos[-1]["file"]).exists(), False)

    r = await client.patch(f"/api/folders/{fid}", json={"name": "Q1/2", "car": "FORD FIESTA MK7 2012 1.4 DIESEL"}, headers=H)
    check("rename: name and car changed", ((await r.json())["folder"]["name"], wf.load(storage, fid)["car"]),
          ("Q1/2", "FORD FIESTA MK7 2012 1.4 DIESEL"))

    empty = wf.create(storage, "Empty", "FORD")
    r = await client.post(f"/api/folders/{empty['id']}/process", headers=H)
    check("process: refused with no photos", r.status, 400)

    r = await client.post(f"/api/folders/{fid}/process", headers=H)
    run_id = (await r.json())["run"]
    check("process: started", r.status, 202)
    r = await client.post(f"/api/folders/{fid}/process", headers=H)
    check("process: refused while processing", r.status, 409)
    r = await client.delete(f"/api/folders/{fid}/photos/{photos[0]['file']}", headers=H)
    check("remove: refused while processing", r.status, 409)
    check("process: finishes", await finished(site, fid), True)

    run_dir = storage / run_id
    info = json.loads((run_dir / "run.json").read_text())
    check("process: the run is kept with the website's runs", run_dir.parent, storage / "website")
    check("process: its photos, numbered in order", sorted(p.name for p in (run_dir / "photos").iterdir()),
          ["001.jpg", "002.jpg", "003.jpg", "004.jpg"])
    check("process: same photos, not copies", (run_dir / "photos" / "003.jpg").stat().st_ino,
          (storage / "website" / "folders" / fid / "photos" / photos[2]["file"]).stat().st_ino)
    check("process: what it was given and how it ended", (info["folder"], info["car"], info["outcome"]),
          ("Q1/2", "FORD FIESTA MK7 2012 1.4 DIESEL", "sheet"))
    usage = [json.loads(l) for l in (storage / "usage" / "usage.jsonl").read_text().splitlines()]
    check("process: a line in the usage log", {k: usage[-1][k] for k in ("kind", "channel", "folder", "outcome")},
          {"kind": "run", "channel": "website", "folder": "Q1/2", "outcome": "sheet"})
    check("process: its note is gone", list((storage / "website" / "running").iterdir()), [])

    data = await (await client.get("/api/data")).json()
    run = next(r for r in data["snapshot"]["runs"] if r["id"] == run_id)
    check("data: the website run", (run["folder"], run["channel"], run["website_folder"], run["has_sheet"], run["going"]),
          ("Q1/2", "website", fid, True, False))
    check("data: the folder lists its run", next(f for f in data["folders"] if f["id"] == fid)["runs"], [run_id])
    check("data: cars typed before, newest first", data["cars"], ["FORD", "FORD FIESTA MK7 2012 1.4 DIESEL"])
    r = await client.get("/api/sheet", params={"run": run_id})
    check("sheet: a website run's spreadsheet, named exactly", r.headers.get("Content-Disposition"),
          "attachment; filename*=UTF-8''Q1%EF%BC%8F2.xlsx")

    r = await client.post(f"/api/folders/{fid}/process", headers=H)
    check("process again: a second run", (r.status, await finished(site, fid), len(wf.load(storage, fid)["runs"])), (202, True, 2))

    # A run that fails says why
    os.environ["BEAR_SIM"] = "crash"
    r = await client.post(f"/api/folders/{fid}/process", headers=H)
    crash = (await r.json())["run"]
    await finished(site, fid)
    os.environ["BEAR_SIM"] = "1"
    data = await site.data(fresh=True)
    run = next(r for r in data["snapshot"]["runs"] if r["id"] == crash)
    check("failed run: its error code", (run["outcome"], run["problem"]["code"], run["has_sheet"]), ("failed", "BEAR-R01", False))


async def limit_checks(storage):
    """BEAR_MAX_RUNS is one limit across the bot and the website: lock files any process can see."""
    a, b = sb.Slots(storage / "run-slots", 1), sb.Slots(storage / "run-slots", 1)
    got, done = asyncio.Event(), asyncio.Event()

    async def second():
        async with b.hold():
            got.set()
            await done.wait()
    async with a.hold():
        check("limit: taken by one, the other sees it", b.free(), False)
        waiting = asyncio.create_task(second())
        await asyncio.sleep(0.1)
        check("limit: the other waits", got.is_set(), False)
    await asyncio.wait_for(got.wait(), sb.SLOT_WAIT + 2)
    check("limit: and gets it once it is let go", a.free(), False)
    done.set()
    await waiting
    check("limit: free again", a.free(), True)

    lock = storage / "other-slots" / "slot-0.lock"
    lock.parent.mkdir()
    held = subprocess.Popen([sys.executable, "-c", "import fcntl, sys, time; f = open(sys.argv[1], 'a'); "
                             "fcntl.flock(f, fcntl.LOCK_EX); print('held', flush=True); time.sleep(30)", str(lock)],
                            stdout=subprocess.PIPE, text=True)
    held.stdout.readline()
    check("limit: a slot held by another process (the bot) counts", sb.Slots(lock.parent, 1).free(), False)
    held.kill()
    held.wait()
    check("limit: a process that ends lets go", sb.Slots(lock.parent, 1).free(), True)


def restart_and_housekeeping_checks(storage):
    runs = pf.Runs(storage, sb.Slots(storage / "run-slots", 2))
    f = wf.create(storage, "Cut off", "FORD")
    run_dir = storage / "website" / "Cut off-20261201-120000"
    (run_dir / "photos").mkdir(parents=True)
    (run_dir / "run.json").write_text(json.dumps({"folder": "Cut off", "car": "FORD", "website_folder": f["id"],
                                                  "outcome": None, "problem": None, "warnings": []}))
    runs.notes.mkdir(parents=True, exist_ok=True)
    (runs.notes / f"{f['id']}.json").write_text(json.dumps({"run": "website/Cut off-20261201-120000"}))
    runs.stopped_by_restart()
    check("restart: the cut-off run is marked stopped", json.loads((run_dir / "run.json").read_text())["outcome"], "stopped")
    check("restart: its note is gone", list(runs.notes.iterdir()), [])
    last = json.loads((storage / "usage" / "usage.jsonl").read_text().splitlines()[-1])
    check("restart: and it is in the usage log", (last["folder"], last["outcome"]), ("Cut off", "stopped"))

    now = time.time()
    old, fresh, never, busy = (wf.create(storage, n, "FORD") for n in ("old", "fresh", "never", "busy"))
    for folder, last_run in ((old, now - 5 * 86400), (fresh, now - 86400), (never, None), (busy, now - 5 * 86400)):
        with patch.object(wf.time, "time", return_value=now - 6 * 86400):
            wf.add_photos(storage, folder["id"], [("a.jpg", _saved(storage))])
        if last_run:
            wf.ran(storage, folder["id"], "website/x", now=last_run)
    check("housekeeping: only folders that ran long enough ago", wf.clear_old_photos(storage, 4, busy={busy["id"]}, now=now), 1)
    check("housekeeping: photos gone, and it says so", [(len(wf.load(storage, x["id"])["photos"]), bool(wf.load(storage, x["id"])["photos_cleared"]))
                                                        for x in (old, fresh, never, busy)],
          [(0, True), (1, False), (1, False), (1, False)])
    check("housekeeping: 0 keeps them for good", wf.clear_old_photos(storage, 0, now=now + 999 * 86400), 0)

    # A cleared folder can receive new photos long after its previous run.
    with patch.object(wf.time, "time", return_value=now):
        folder, _ = wf.add_photos(storage, old["id"], [("fresh.jpg", _saved(storage))])
    photo = wf.photo_path(storage, old["id"], folder["photos"][0]["file"])
    wf.clear_old_photos(storage, 4, busy={busy["id"]}, now=now)
    check("housekeeping: a new upload to an old folder survives", (photo.exists(),
          len(wf.load(storage, old["id"])["photos"])), (True, 1))
    wf.clear_old_photos(storage, 4, busy={busy["id"]}, now=now + 4 * 86400)
    check("housekeeping: upload kept for the full retention period", photo.exists(), True)
    wf.clear_old_photos(storage, 4, busy={busy["id"]}, now=now + 4 * 86400 + 1)
    check("housekeeping: new upload eventually expires", photo.exists(), False)

    # The folder list can become stale while cleanup waits for an upload's lock.
    with patch.object(wf.time, "time", return_value=now):
        wf.add_photos(storage, old["id"], [("older.jpg", _saved(storage))])
    snapshot = wf.all_folders(storage)
    with patch.object(wf.time, "time", return_value=now + 5 * 86400):
        folder, _ = wf.add_photos(storage, old["id"], [("newer.jpg", _saved(storage))])
    photo = wf.photo_path(storage, old["id"], folder["photos"][0]["file"])
    with patch.object(wf, "all_folders", return_value=snapshot):
        wf.clear_old_photos(storage, 4, now=now + 5 * 86400)
    check("housekeeping: rechecks uploads after listing folders", photo.exists(), True)

    with patch.object(wf.time, "time", return_value=now + 20 * 86400):
        wf.add_photos(storage, old["id"], [("notes.txt", _saved(storage))])
    check("housekeeping: a refused upload does not extend retention",
          wf.load(storage, old["id"])["photo_retention_start"], now + 5 * 86400)

    legacy = wf.create(storage, "legacy", "FORD")
    wf.add_photos(storage, legacy["id"], [("a.jpg", _saved(storage))])
    legacy = wf.load(storage, legacy["id"])
    legacy.pop("photo_retention_start")
    wf.save(storage, legacy)
    wf.ran(storage, legacy["id"], "website/legacy", now=now - 5 * 86400)
    photo = wf.photo_path(storage, legacy["id"], legacy["photos"][0]["file"])
    wf.clear_old_photos(storage, 4, busy={busy["id"]}, now=now)
    check("housekeeping: a pre-update upload survives the first cleanup", photo.exists(), True)
    wf.clear_old_photos(storage, 4, busy={busy["id"]}, now=now + 4 * 86400)
    check("housekeeping: a pre-update upload gets the full retention period", photo.exists(), True)
    wf.clear_old_photos(storage, 4, busy={busy["id"]}, now=now + 4 * 86400 + 1)
    check("housekeeping: a pre-update upload eventually expires", photo.exists(), False)


def stored_times(storage):
    """Each photo's time taken is read once, when it is added; a folder saved without them is put in order
    the first time it is used."""
    folder = wf.create(storage, "times", "FORD")

    def upload(name, taken):
        p = storage / f"up-{time.time_ns()}.jpg"
        p.write_bytes(jpeg(taken=taken))
        return wf.add_photos(storage, folder["id"], [(name, p)])[0]

    def names(f):
        return [p["from"] for p in f["photos"]]

    upload("late.jpg", "2026:12:07 15:00:30")
    upload("none.jpg", None)
    with patch.object(wf.fo, "taken_order", wraps=wf.fo.taken_order) as read:
        added = upload("early.jpg", "2026:12:07 15:00:10")
        wf.load(storage, folder["id"])
    check("times: only the new photo is read", read.call_count, 1)
    check("times: in the order taken", names(added), ["early.jpg", "late.jpg", "none.jpg"])

    old = {**added, "photos": [{"file": p["file"], "from": p["from"]}
                               for p in sorted(added["photos"], key=lambda p: p["file"])]}
    wf.save(storage, old)
    with patch.object(wf.fo, "taken_order", wraps=wf.fo.taken_order) as read:
        first = wf.load(storage, folder["id"])   # what Process Again reads
        again = wf.load(storage, folder["id"])
    check("times: an old folder comes out in the order taken", (names(first), names(again)),
          (["early.jpg", "late.jpg", "none.jpg"],) * 2)
    check("times: and its photos are read once", read.call_count, 3)


def _saved(storage):
    p = storage / f"up-{time.time_ns()}.jpg"
    p.write_bytes(jpeg())
    return p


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
        {"t": started + 6, "kind": "chat", "model": "google/gemini-3.5-flash", "cost": 0.003, "step": "pick and price",
         "photo": "001.jpg", "tag": "visual_gate", "found": "YES", "secs": 2.5},
        {"t": started + 7, "kind": "ebay", "model": "ebay search", "cost": 0, "step": "eBay check", "photo": "001.jpg",
         "tag": "1K0615601", "found": "12 listings", "secs": 0.4},
    ], log="model failed\nBEAR-E01 most rows failed\n")
    old = make_run(storage, channel, "Q9-20261130-090000", [], photos=())   # stopped before its spreadsheet
    os.utime(old / "photos.tsv", (started - 86400,) * 2)   # no call log: it started when its photos came
    (storage / "usage").mkdir()
    (storage / "usage" / "usage.jsonl").write_text("".join(json.dumps(u) + "\n" for u in [
        {"t": started + 60, "kind": "run", "channel": "honda-cr-v-1577311904844615782", "folder": "Q1/2",
         "parts": 2, "priced": 1, "cost": 0.006, "outcome": "sheet", "test_mode": False},
        {"t": started + 70, "kind": "update", "head": "abc", "version": "0.5.1"},
    ]))
    for not_runs in ("part-id", "renames", "running", "shadow"):
        (storage / not_runs / "Q5-20261201-165141").mkdir(parents=True)   # looks like a run, isn't one
    (storage / "part-id" / "spend.jsonl").write_text(json.dumps({"t": started, "model": "m", "cost": 0.01}) + "\n")

    async with TestClient(TestServer(sw.make_app(storage, cache, waits=(0, 0)))) as client:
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
              (0.009, 3, 1050))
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

        r = await client.get("/api/calls", params={"run": rid})
        log = await r.json()
        check("calls: every line of the call log, oldest first", [x.get("tag") for x in log["calls"]],
              [None, None, "visual_gate", "1K0615601"])
        check("calls: added up per step, costliest first", [(s["name"], round(s["cost"], 6), s["calls"], s["ebay"], s["secs"])
                                                             for s in log["steps"]],
              [("not recorded", 0.006, 2, 0, 0.0), ("pick and price", 0.003, 1, 0, 2.5), ("eBay check", 0.0, 0, 1, 0.4)])
        check("calls: added up per part photo", [(s["name"], round(s["cost"], 6), s["calls"], s["ebay"]) for s in log["photos"]],
              [("whole folder", 0.006, 2, 0), ("001.jpg", 0.003, 1, 1)])
        check("data: eBay searches counted apart from model calls", first["spend"]["ebay"], 1)
        check("calls: what a call found", log["calls"][2]["found"], "YES")
        for bad in ("nope", f"{channel}/../../etc", "part-id/Q5-20261201-165141"):
            r = await client.get("/api/calls", params={"run": bad})
            check(f"calls: nothing for {bad!r}", r.status, 404)

        r = await client.get("/api/photo", params={"run": rid, "name": "001.jpg"})
        got = await r.read()
        check("photo: a thumbnail", (r.status, r.content_type), (200, "image/jpeg"))
        check("photo: small", max(Image.open(io.BytesIO(got)).size) <= 240, True)
        for name in ("003.jpg", "../results/results.xlsx", "../../usage/usage.jsonl", ""):
            r = await client.get("/api/photo", params={"run": rid, "name": name})
            check(f"photo: nothing for {name!r}", r.status, 404)

        await folder_checks(client, storage)
        await taken_order_checks(client, storage)
    await limit_checks(storage)
    restart_and_housekeeping_checks(storage)
    stored_times(storage)
    # The key check: a failure shows as a failure, never stops the page
    os.environ.pop("BEAR_SIM")
    site = sw.Website(storage, cache, check_key=lambda: (_ for _ in ()).throw(TimeoutError()))
    check("key check: failure shown", (await site.data())["openrouter"]["ok"], False)
    site = sw.Website(storage, cache, check_key=lambda: {"ok": True, "text": "key works", "spent": 1.0, "left": 2.0})
    check("key check: passed on", (await site.data())["openrouter"]["left"], 2.0)


asyncio.run(main())

# The website preview's made-up runs load, with every kind of line and a call log covering every /run step
import preview_website  # noqa: E402
preview = Path(tempfile.mkdtemp(prefix="bear-website-preview-test-"))
snap = ss.snapshot(preview, preview_website.make_storage(preview))
full = next(r for r in snap["runs"] if r["has_sheet"])
check("preview: its runs load", [(r["folder"], r["outcome"]) for r in snap["runs"]], [("Q184", "sheet"), ("Shelf 3", "failed")])
check("preview: a priced, FAILED, possible match and null part line", sorted(l["kind"] for l in full["lines"]),
      ["failed", "match", "null", "priced"])
run_step_names = {m for f in (ROOT / "run_steps").glob("*.py") for m in re.findall(r'log_as\([^)]*step="([^"]+)"', f.read_text())}
check("preview: its call log covers every /run step",
      run_step_names - {s["name"] for s in ss.call_log(ss.run_path(preview, full["id"]))["steps"]}, set())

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

page = (ROOT / "website" / "page.html").read_text()
check("page: has a BEAR Demo link in the top bar", 'id="demoLink"' in page and "BEAR Demo" in page, True)
check("page: the health line no longer says the website is up", "Website up" in page, False)
check("page: a run's call log tab reads /api/calls", 'data-filter="calls"' in page and "/calls?run=" in page, True)

if fails:
    print("\n".join(fails))
    sys.exit(f"{len(fails)} failed")
print("all website checks passed")
