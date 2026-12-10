#!/usr/bin/env python3
"""The BEAR website: the page for using BEAR from a browser (docs/adr/0001-bear-website-on-the-bear-server.md).

It runs on the BEAR server as its own service (discordbot/deploy/bear-web.service), apart from the
Discord bot, and listens on this machine only (127.0.0.1:PORT). Tailscale serves it to the owner's own
devices (setup.sh: tailscale serve), so there is no login. It reads the runs straight from disk
(server_state.py), keeps the folders made here (website_folders.py) and processes them
(process_folder.py). It never sends a key to the page.

  GET    /                                       the page (page.html)
  GET    /api/data                               what the page shows, and the OpenRouter key check
  GET    /api/sheet?run=<id>                     a run's spreadsheet, named <folder>.xlsx
  GET    /api/calls?run=<id>                     a run's call log: every model, Jev and eBay call, and per step
  GET    /api/photo?run=<id>&name=<f>            a small copy of one of a run's part photos
  POST   /api/folders                            a new folder: {"name", "car"}
  PATCH  /api/folders/<id>                       change its name and car: {"name", "car"}
  POST   /api/folders/<id>/photos                add part photos and zips (a multipart upload)
  GET    /api/folders/<id>/photos/<file>         a small copy of one of the folder's photos
  DELETE /api/folders/<id>/photos/<file>         take a photo out of the folder
  POST   /api/folders/<id>/process               process the folder (a run, like /run)

Anything that changes something needs the header X-BEAR: 1, which the page sends. Another web site
open on the same phone can't send it, so it can't change BEAR through the owner's browser.

usage: python3 website/serve_website.py      (systemd runs this; never rename it: the service starts it by path)
"""
import asyncio, logging, secrets, sys, time
from collections import OrderedDict
from pathlib import Path, PureWindowsPath
from urllib.parse import quote

from aiohttp import web

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import server_state as ss  # noqa: E402  (puts discordbot/ and run_steps/ on the path)
import folders as fo  # noqa: E402
import heartbeat as hb  # noqa: E402
import process_folder as pf  # noqa: E402
import start_bear as sb  # noqa: E402
import upkeep as up  # noqa: E402
import website_folders as wf  # noqa: E402

log = logging.getLogger("bear-web")
PORT = 8090                 # setup.sh's tailscale serve points here
PAGE = HERE / "page.html"
CACHE = ss.REPO / "run_steps" / "cache"   # where run_steps/ebay_and_ai.py counts the eBay calls
SNAPSHOT_TTL = 15           # seconds the page's data is reused for
OPENROUTER_TTL = 600        # seconds the key check is reused for (it asks OpenRouter)
HOUSEKEEPING_EVERY = 3600   # seconds between looks for website folders whose photos are due to go
THUMBS_KEPT = 500
CHUNK = 1024 * 1024
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def storage():
    return Path(hb.setting("BEAR_STORAGE") or ss.REPO / "runs")


class Website:
    """What the routes share: the latest snapshot, the key check and thumbnails (each kept a while), and
    the website folders being processed."""

    def __init__(self, storage, cache, check_key=up.openrouter, waits=pf.NAME_RETRY_WAITS):
        self.storage, self.cache, self.check_key = Path(storage), Path(cache), check_key
        self.snap, self.snap_at, self.key, self.key_at = None, 0.0, None, 0.0
        self.lock = asyncio.Lock()
        self.thumbs = OrderedDict()
        self.slots = sb.Slots(self.storage / "run-slots", pf.whole_number("BEAR_MAX_RUNS", 2))
        self.runs = pf.Runs(self.storage, self.slots, waits, ended=self.stale)

    def stale(self):
        """The next data() reads the disk again (a run has just ended)."""
        self.snap_at = 0.0

    async def data(self, fresh=False):
        async with self.lock:
            now = time.time()
            if fresh or now - self.snap_at > SNAPSHOT_TTL:
                self.snap, self.snap_at = await asyncio.to_thread(ss.snapshot, self.storage, self.cache), now
            if now - self.key_at > OPENROUTER_TTL:
                self.key, self.key_at = await asyncio.to_thread(self.key_check), now
            snap, snap_at, key = self.snap, self.snap_at, self.key
        folders = await asyncio.to_thread(wf.all_folders, self.storage)
        for f in folders:
            f["going"] = self.runs.going.get(f["id"])
        cars = list(dict.fromkeys(f["car"] for f in folders))
        return {"snapshot": snap, "snapshot_at": snap_at, "openrouter": key, "error": None,
                "folders": folders, "cars": cars}

    def key_check(self):
        if hb.setting("BEAR_SIM"):
            return {"ok": True, "text": "test mode: key not checked", "spent": None, "left": None}
        try:
            return self.check_key()
        except Exception as e:   # the page shows the rest whatever happens here
            log.warning("OpenRouter key check failed: %s", type(e).__name__)
            return {"ok": False, "text": "key check didn't answer", "spent": None, "left": None}

    def run(self, request):
        """The run the request's ?run= names, from the latest snapshot, or None."""
        run_id = request.query.get("run", "")
        return next((r for r in (self.snap or {}).get("runs", []) if r["id"] == run_id), None)

    async def thumb(self, key, path):
        body = self.thumbs.get(key)
        if body is None:
            body = await asyncio.to_thread(ss.thumb, path)
            self.thumbs[key] = body
            while len(self.thumbs) > THUMBS_KEPT:
                self.thumbs.popitem(last=False)
        return body

    async def housekeeping(self):
        """Once an hour: website folders whose photos are due to go (website_folders.clear_old_photos)."""
        while True:
            try:
                keep = pf.whole_number("BEAR_KEEP_DAYS", up.KEEP_DAYS)
                n = await asyncio.to_thread(wf.clear_old_photos, self.storage, keep, set(self.runs.going))
                if n:
                    log.info("housekeeping: photos of %s website folders deleted", n)
            except Exception:
                log.exception("website housekeeping failed")
            await asyncio.sleep(HOUSEKEEPING_EVERY)


def fail(code, text):
    return web.json_response({"error": text}, status=code)


@web.middleware
async def guard(request, handler):
    """Changes need X-BEAR: 1 (see the top of this file); a Problem becomes its message for the page."""
    if request.method not in ("GET", "HEAD") and request.headers.get("X-BEAR") != "1":
        return fail(403, "Use the BEAR website's own page")
    try:
        return await handler(request)
    except wf.Problem as e:
        return fail(e.status, e.text)


async def page(request):
    return web.FileResponse(PAGE, headers={"Cache-Control": "no-store"})


async def data(request):
    return web.json_response(await request.app["site"].data(), headers={"Cache-Control": "no-store"})


async def sheet(request):
    site = request.app["site"]
    await site.data()
    run = site.run(request)
    path = ss.run_path(site.storage, run["id"]) if run and run["has_sheet"] else None
    if path is None or not (path / "results" / "results.xlsx").is_file():
        return fail(404, "No spreadsheet for that run")
    name = fo.xlsx_name(run["folder"])
    return web.FileResponse(path / "results" / "results.xlsx", headers={
        "Content-Type": XLSX, "Cache-Control": "no-store",
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})


async def calls(request):
    site = request.app["site"]
    await site.data()
    run = site.run(request)
    path = ss.run_path(site.storage, run["id"]) if run else None
    if path is None:
        return fail(404, "No such run")
    return web.json_response(ss.call_log(path), headers={"Cache-Control": "no-store"})


async def run_photo(request):
    site = request.app["site"]
    await site.data()
    run, name = site.run(request), request.query.get("name", "")
    path = ss.run_path(site.storage, run["id"]) if run and name in run["photos"] else None
    if path is None or not (path / "photos" / name).is_file():
        return fail(404, "No such photo (photos are deleted from the server after a few days)")
    return await thumb_response(site, (run["id"], name), path / "photos" / name)


async def thumb_response(site, key, path):
    try:
        body = await site.thumb(key, path)
    except Exception:
        log.warning("can't make a thumbnail of %s", path, exc_info=True)
        return fail(415, "That photo can't be shown")
    return web.Response(body=body, content_type="image/jpeg", headers={"Cache-Control": "max-age=86400"})


async def json_body(request):
    try:
        body = await request.json()
    except ValueError:
        raise wf.Problem("That request wasn't understood")
    if not isinstance(body, dict):
        raise wf.Problem("That request wasn't understood")
    return body


async def new_folder(request):
    site, body = request.app["site"], await json_body(request)
    folder = await asyncio.to_thread(wf.create, site.storage, body.get("name"), body.get("car"))
    return web.json_response({"folder": folder})


async def rename_folder(request):
    site, body = request.app["site"], await json_body(request)
    fid = request.match_info["fid"]
    if fid in site.runs.going:
        raise wf.Problem("Wait for the folder to finish processing", 409)
    folder = await asyncio.to_thread(wf.rename, site.storage, fid, body.get("name"), body.get("car"))
    return web.json_response({"folder": folder})


async def add_photos(request):
    """Save each uploaded file as it arrives (never all of it in memory), then add them to the folder."""
    site, fid = request.app["site"], request.match_info["fid"]
    await asyncio.to_thread(wf.folder_dir, site.storage, fid)
    await asyncio.to_thread(wf.check_room, site.storage, request.content_length or 0)
    incoming = site.storage / "website" / "incoming"
    incoming.mkdir(parents=True, exist_ok=True)
    saved = []
    try:
        reader = await request.multipart()
        while (part := await reader.next()) is not None:
            if not part.filename:
                continue
            name = PureWindowsPath(part.filename).name   # a name, never a path (also C:\...\x.jpg)
            limit, size = wf.upload_limit(name), 0
            path = incoming / secrets.token_hex(8)
            saved.append((name, path))
            with open(path, "wb") as f:
                while chunk := await part.read_chunk(CHUNK):
                    size += len(chunk)
                    if size > limit:
                        raise wf.Problem(f"{name} is too big (over {limit // 2**20} MB): nothing was added", 413)
                    f.write(chunk)
        if not saved:
            raise wf.Problem("No files came with that upload")
        folder, refused = await asyncio.to_thread(wf.add_photos, site.storage, fid, saved)
        saved = []   # add_photos has moved or deleted them
    finally:
        for _, path in saved:
            path.unlink(missing_ok=True)
    return web.json_response({"folder": folder, "refused": [{"name": n, "why": w} for n, w in refused]})


async def folder_photo(request):
    site, fid, file = request.app["site"], request.match_info["fid"], request.match_info["file"]
    path = await asyncio.to_thread(wf.photo_path, site.storage, fid, file)
    return await thumb_response(site, (fid, file), path)


async def remove_photo(request):
    site, fid = request.app["site"], request.match_info["fid"]
    if fid in site.runs.going:
        raise wf.Problem("Wait for the folder to finish processing", 409)
    folder = await asyncio.to_thread(wf.remove_photo, site.storage, fid, request.match_info["file"])
    return web.json_response({"folder": folder})


async def process(request):
    site = request.app["site"]
    run_id = site.runs.start(request.match_info["fid"])
    await site.data(fresh=True)   # the new run shows straight away
    return web.json_response({"run": run_id}, status=202)


async def starting(app):
    site = app["site"]
    await asyncio.to_thread(site.runs.stopped_by_restart)
    app["housekeeping"] = asyncio.create_task(site.housekeeping())


async def stopping(app):
    """A stop or restart: runs going now are stopped, and each says so (process_folder.Runs.work)."""
    app["housekeeping"].cancel()
    tasks = list(app["site"].runs.tasks)
    for t in tasks:
        t.cancel()
    await asyncio.gather(app["housekeeping"], *tasks, return_exceptions=True)


def make_app(storage, cache=CACHE, check_key=up.openrouter, waits=pf.NAME_RETRY_WAITS):
    app = web.Application(middlewares=[guard])
    app["site"] = Website(storage, cache, check_key, waits)
    app.on_startup.append(starting)
    app.on_shutdown.append(stopping)
    r = app.router
    r.add_get("/", page)
    r.add_get("/api/data", data)
    r.add_get("/api/sheet", sheet)
    r.add_get("/api/calls", calls)
    r.add_get("/api/photo", run_photo)
    r.add_post("/api/folders", new_folder)
    r.add_patch("/api/folders/{fid}", rename_folder)
    r.add_post("/api/folders/{fid}/photos", add_photos)
    r.add_get("/api/folders/{fid}/photos/{file}", folder_photo)
    r.add_delete("/api/folders/{fid}/photos/{file}", remove_photo)
    r.add_post("/api/folders/{fid}/process", process)
    return app


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    web.run_app(make_app(storage()), host="127.0.0.1", port=PORT, access_log=None)


if __name__ == "__main__":
    main()
