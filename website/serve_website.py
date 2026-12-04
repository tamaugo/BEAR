#!/usr/bin/env python3
"""The BEAR website: the page for using BEAR from a browser (docs/adr/0001-bear-website-on-the-bear-server.md).

It runs on the BEAR server as its own service (discordbot/deploy/bear-web.service), apart from the
Discord bot, and listens on this machine only (127.0.0.1:PORT). Tailscale serves it to the owner's own
devices (setup.sh: tailscale serve), so there is no login. It reads the runs straight from disk
(server_state.py) and never sends a key to the page.

  GET /                               the page (page.html)
  GET /api/data                       what the page shows (server_state.snapshot) and the OpenRouter key check
  GET /api/sheet?run=<id>             a run's spreadsheet, named <folder>.xlsx
  GET /api/photo?run=<id>&name=<f>    a small copy of one part photo

usage: python3 website/serve_website.py      (systemd runs this; never rename it: the service starts it by path)
"""
import asyncio, logging, sys, time
from collections import OrderedDict
from pathlib import Path
from urllib.parse import quote

from aiohttp import web

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import server_state as ss  # noqa: E402  (puts discordbot/ and run_steps/ on the path)
import folders as fo  # noqa: E402
import heartbeat as hb  # noqa: E402
import upkeep as up  # noqa: E402

log = logging.getLogger("bear-web")
PORT = 8090                 # setup.sh's tailscale serve points here
PAGE = HERE / "page.html"
CACHE = ss.REPO / "run_steps" / "cache"   # where run_steps/ebay_and_ai.py counts the eBay calls
SNAPSHOT_TTL = 15           # seconds the page's data is reused for
OPENROUTER_TTL = 600        # seconds the key check is reused for (it asks OpenRouter)
THUMBS_KEPT = 500
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def storage():
    return Path(hb.setting("BEAR_STORAGE") or ss.REPO / "runs")


class Website:
    """The data the routes share: the latest snapshot, the key check and thumbnails, each kept a while."""

    def __init__(self, storage, cache, check_key=up.openrouter):
        self.storage, self.cache, self.check_key = Path(storage), Path(cache), check_key
        self.snap, self.snap_at, self.key, self.key_at = None, 0.0, None, 0.0
        self.lock = asyncio.Lock()
        self.thumbs = OrderedDict()

    async def data(self):
        async with self.lock:
            now = time.time()
            if now - self.snap_at > SNAPSHOT_TTL:
                self.snap, self.snap_at = await asyncio.to_thread(ss.snapshot, self.storage, self.cache), now
            if now - self.key_at > OPENROUTER_TTL:
                self.key, self.key_at = await asyncio.to_thread(self.key_check), now
            return {"snapshot": self.snap, "snapshot_at": self.snap_at, "openrouter": self.key, "error": None}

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


def fail(code, text):
    return web.json_response({"error": text}, status=code)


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


async def photo(request):
    site = request.app["site"]
    await site.data()
    run, name = site.run(request), request.query.get("name", "")
    path = ss.run_path(site.storage, run["id"]) if run and name in run["photos"] else None
    if path is None or not (path / "photos" / name).is_file():
        return fail(404, "No such photo (photos are deleted from the server after a few days)")
    key = (run["id"], name)
    body = site.thumbs.get(key)
    if body is None:
        try:
            body = await asyncio.to_thread(ss.thumb, path / "photos" / name)
        except Exception:
            log.warning("can't make a thumbnail of %s in %s", name, run["id"], exc_info=True)
            return fail(415, "That photo can't be shown")
        site.thumbs[key] = body
        while len(site.thumbs) > THUMBS_KEPT:
            site.thumbs.popitem(last=False)
    return web.Response(body=body, content_type="image/jpeg", headers={"Cache-Control": "max-age=86400"})


def make_app(storage, cache=CACHE, check_key=up.openrouter):
    app = web.Application()
    app["site"] = Website(storage, cache, check_key)
    app.router.add_get("/", page)
    app.router.add_get("/api/data", data)
    app.router.add_get("/api/sheet", sheet)
    app.router.add_get("/api/photo", photo)
    return app


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    web.run_app(make_app(storage()), host="127.0.0.1", port=PORT, access_log=None)


if __name__ == "__main__":
    main()
