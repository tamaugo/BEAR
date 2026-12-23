#!/usr/bin/env python3
"""The parts database's page: see and change every part, look through the photos, undo a change.

It listens on this machine only (127.0.0.1:PORT); Tailscale serves it to the owner's own devices, so there is
no login. Anything that changes something needs the header X-BEAR: 1, which the page sends and another web
site open in the same browser can't.

usage: python3 parts_database/serve_database.py
"""
import csv, io, json, sqlite3, sys
from contextlib import closing
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check_lines  # noqa: E402
import parts_db as pdb  # noqa: E402
import photo_suggestions  # noqa: E402

PORT = 8770
BIGGEST_PHOTO = 60_000_000   # bytes
CSV_COLUMNS = ("id", "title", "car", "part_name", "part_number", "price", "folder", "shelf", "use_for",
               "number_on_photo", "checked", "notes", "sheet", "sheet_row")


@lru_cache(maxsize=600)
def small(path, size):
    """The photo made small enough to load fast, the right way up."""
    from PIL import Image, ImageOps
    with Image.open(path) as im:
        im.draft("RGB", (size, size))
        im = ImageOps.exif_transpose(im)
        im.thumbnail((size, size))
        out = io.BytesIO()
        im.convert("RGB").save(out, "JPEG", quality=82)
    return out.getvalue()


def parts_csv(db):
    """Every part as a file Excel opens. A text starting with = + - @ gets a ' so Excel can't run it as a formula."""
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(CSV_COLUMNS)
    for r in db.execute(f"SELECT {', '.join(CSV_COLUMNS)} FROM parts ORDER BY sheet, sheet_row, id"):
        w.writerow(["'" + v if isinstance(v, str) and v[:1] in "=+-@" and v else v for v in r])
    return ("\ufeff" + out.getvalue()).encode()


class Handler(BaseHTTPRequestHandler):
    where = None     # set by server()

    def send(self, code, body, kind="application/json", **headers):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(code)
        for k, v in {"Content-Type": kind, "Content-Length": str(len(body)), "Cache-Control": "no-store",
                     "X-Content-Type-Options": "nosniff", **headers}.items():
            self.send_header(k.replace("_", "-"), v)
        self.end_headers()
        self.wfile.write(body)

    def failed(self, e):
        """A full disk, or the database busy for too long: say so, on the page and in the log."""
        print(f"{self.path} failed: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
        self.send(500, {"error": f"That didn't work ({type(e).__name__}). Try again"})

    def do_GET(self):
        try:
            self.answer()
        except (BrokenPipeError, ConnectionResetError):      # the page moved on before the photo arrived
            pass
        except (OSError, sqlite3.Error) as e:
            self.failed(e)

    def answer(self):
        url = urlparse(self.path)
        if url.path == "/":
            return self.send(200, (HERE / "page.html").read_bytes(), "text/html; charset=utf-8")
        if url.path in ("/match.js", "/suggestions.js", "/check.js"):
            return self.send(200, (HERE / url.path[1:]).read_bytes(), "text/javascript; charset=utf-8")
        with closing(pdb.connect(self.where)) as db:
            if url.path == "/api/data":
                return self.send(200, {**pdb.everything(db), "suggestions": photo_suggestions.suggestions(db, self.where),
                                       "last_check": check_lines.last(db), "photos_go_in": str(self.where / "photos")})
            if url.path == "/api/parts.csv":
                return self.send(200, parts_csv(db), "text/csv; charset=utf-8",
                                 Content_Disposition='attachment; filename="parts.csv"')
            if url.path == "/api/main-photos.zip":
                folder = parse_qs(url.query).get("folder", [""])[0]
                try:
                    body = pdb.main_photos_zip(db, self.where, folder)
                except pdb.Problem as e:
                    return self.send(400, {"error": str(e)})
                return self.send(200, body, "application/zip",
                                 Content_Disposition=f"attachment; filename*=UTF-8''{quote(folder + '.zip', safe='')}")
            if url.path == "/api/photo":
                q = parse_qs(url.query)
                row = db.execute("SELECT path FROM photos WHERE id = ?", (q.get("id", [""])[0],)).fetchone()
                path = self.where / "photos" / row["path"] if row else None
                if path is None or not path.is_file():
                    return self.send(404, {"error": "That photo isn't there any more"})
                try:
                    if "full" in q:       # to zoom in on. Too big to keep in memory
                        body = small.__wrapped__(str(path), 6000)
                    else:
                        body = small(str(path), 1800 if "big" in q else 360)
                except Exception as e:   # a damaged photo, or a kind Pillow can't open
                    return self.send(415, {"error": f"That photo can't be shown ({type(e).__name__})"})
                return self.send(200, body, "image/jpeg", Cache_Control="max-age=86400")
        self.send(404, {"error": "No such page"})

    def do_POST(self):
        if self.headers.get("X-BEAR") != "1":
            return self.send(403, {"error": "Use the parts database's own page"})
        try:
            size = int(self.headers.get("Content-Length") or 0)
            if not 0 <= size <= BIGGEST_PHOTO:
                self.close_connection = True
                return self.send(413, {"error": "That file is too big to be a part photo"})
            body = self.rfile.read(size)
            if len(body) != size:
                return self.send(400, {"error": "The upload was cut off"})
            upload = self.path == "/api/upload"
            body = body if upload else json.loads(body or b"{}")
            pdb.back_up(self.where)
            with closing(pdb.connect(self.where)) as db:
                if upload:
                    name = unquote(self.headers.get("X-Photo-Name") or "")
                    return self.send(200, {"result": pdb.save_photo(db, self.where, name, body)})
                if self.path == "/api/match":
                    part = None if body["part"] is None else int(body["part"])
                    return self.send(200, {"photos": pdb.match(db, int(body["photo"]), part)})
                if self.path == "/api/label":
                    return self.send(200, {"photos": pdb.label_photo(db, int(body["photo"]), body["label"])})
                if self.path == "/api/main":
                    return self.send(200, {"photos": pdb.make_main(db, int(body["photo"]))})
                if self.path == "/api/suggestion":
                    main = None if body["main"] is None else int(body["main"])
                    return self.send(200, photo_suggestions.answer(
                        db, int(body["line"]), body["answer"], [int(i) for i in body["photos"]], main))
                if self.path == "/api/check":
                    return self.send(200, check_lines.answer(db, int(body["line"]), body["answer"], body["typed"], body["seen"]))
                if self.path == "/api/change":
                    pdb.change_parts(db, [int(i) for i in body["ids"]], body["field"], body["value"])
                    return self.send(200, {"ok": True})
                if self.path == "/api/undo":
                    pdb.undo(db, int(body["id"]))
                    return self.send(200, {"ok": True})
                if self.path == "/api/find-photos":
                    return self.send(200, {"new": pdb.find_photos(db, self.where)})
            self.send(404, {"error": "No such page"})
        except pdb.Problem as e:
            self.send(400, {"error": str(e)})
        except (ValueError, KeyError, TypeError):
            self.send(400, {"error": "That request wasn't understood"})
        except (OSError, sqlite3.Error) as e:
            self.failed(e)

    def log_message(self, *args):
        pass


def server(where, port=PORT):
    with closing(pdb.connect(where)):
        pass
    return ThreadingHTTPServer(("127.0.0.1", port), type("H", (Handler,), {"where": Path(where)}))


if __name__ == "__main__":
    print(f"Parts database: http://127.0.0.1:{PORT}  (data in {pdb.home()})", flush=True)
    server(pdb.home()).serve_forever()
