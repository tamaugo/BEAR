"""Folders made on the BEAR website. Each is <storage>/website/folders/<id>/:

  folder.json   its name and car exactly as typed, its part photos in order (each with the time it was
                taken), its runs
  photos/       the part photos as uploaded. This is the only copy: a Discord folder's photos stay in
                Discord, a website folder's don't. They are deleted BEAR_KEEP_DAYS days after the
                folder last ran or received photos, whichever is later (clear_old_photos), never
                before it has run. When no upload date was recorded, the first eligible cleanup
                starts the retention period.

The photos are in the order they were taken (the time the camera wrote in each one), whatever their
file names and however they were uploaded; photos with no time taken go after them, in upload order. A
zip stands for the photos in it. Kept free of aiohttp: serve_website.py is the website side.
"""
import json, os, re, secrets, shutil, threading, time
from pathlib import Path, PurePath

import server_state  # noqa: F401  (puts discordbot/ on the path)
import folders as fo

ID = re.compile(r"^[0-9a-f]{12}$")
# BEAR reads these; anything else that is a photo (HEIC from an iPhone ...) is turned away by name.
READS = fo.PHOTO_EXT
PHOTO_MAX_BYTES = fo.ZIP_MAX_PHOTO_BYTES
ZIP_MAX_BYTES = 2 * 1024**3        # one uploaded zip (what it unpacks to is limited by fo.zip_photos)
DISK_SPARE = 2 * 1024**3           # an upload is refused if it would leave less than this free
LOCK = threading.RLock()           # one change to a folder.json at a time


class Problem(Exception):
    """Something the person on the page can fix, in words they can act on."""

    def __init__(self, text, status=400):
        super().__init__(text)
        self.text, self.status = text, status


def root(storage):
    return Path(storage) / "website" / "folders"


def folder_dir(storage, fid):
    if not ID.match(str(fid)):
        raise Problem("No such folder", 404)
    d = root(storage) / fid
    if not (d / "folder.json").is_file():
        raise Problem("No such folder", 404)
    return d


def taken(path):
    return list(fo.taken_order(lambda: path))   # a list, as it comes back from folder.json


def load(storage, fid):
    """The folder. One saved without its photos' times taken gets them now, and its photos put in that
    order."""
    d = folder_dir(storage, fid)
    folder = json.loads((d / "folder.json").read_text())
    if all("taken" in p for p in folder["photos"]):
        return folder
    with LOCK:
        folder = json.loads((d / "folder.json").read_text())   # as it is now that nothing else can change it
        for p in folder["photos"]:
            if "taken" not in p:
                p["taken"] = taken(d / "photos" / p["file"])
        folder["photos"].sort(key=lambda p: p["taken"])   # stable
        save(storage, folder)
    return folder


def save(storage, folder):
    d = root(storage) / folder["id"]
    tmp = d / "folder.json.new"
    tmp.write_text(json.dumps(folder, indent=1))
    os.replace(tmp, d / "folder.json")   # never half written


def name_and_car(name, car):
    """The name and car as they will be kept, or Problem. Any name goes (only empty or too long for a
    file name is turned away), kept exactly as typed; the car is kept on one line (fo.one_line)."""
    name = "" if name is None else str(name)
    problem = fo.name_problem(name)
    if problem == "empty":
        raise Problem("Type the folder's name")
    if problem:
        raise Problem("That folder name is too long for a file name")
    car = fo.one_line(str(car or ""))
    if not car:
        raise Problem("Type the car (make first, e.g. FORD FIESTA MK7 2012 1.4 DIESEL)")
    return name, car


def create(storage, name, car, now=None):
    name, car = name_and_car(name, car)
    with LOCK:
        while (root(storage) / (fid := secrets.token_hex(6))).exists():
            pass
        (root(storage) / fid / "photos").mkdir(parents=True)
        folder = {"id": fid, "name": name, "car": car, "created": now or time.time(), "photos": [], "next": 1,
                  "runs": [], "last_run": None, "photos_cleared": None}
        save(storage, folder)
    return folder


def rename(storage, fid, name, car):
    """Change the name and car (both, as typed). A run already done keeps what it ran with."""
    name, car = name_and_car(name, car)
    with LOCK:
        folder = load(storage, fid)
        folder.update(name=name, car=car)
        save(storage, folder)
    return folder


def all_folders(storage):
    """Every website folder, newest first."""
    out = []
    try:
        dirs = list(root(storage).iterdir())
    except OSError:
        return out
    for d in dirs:
        try:
            out.append(json.loads((d / "folder.json").read_text()))
        except (OSError, ValueError):
            continue
    return sorted(out, key=lambda f: f["created"], reverse=True)


def kind(filename):
    """"photo", "zip", "unreadable" (a photo type BEAR can't read, e.g. HEIC) or "other"."""
    ext = PurePath(filename).suffix.lower()
    if ext in READS:
        return "photo"
    if ext in fo.ZIP_EXT:
        return "zip"
    if ext in fo.IMAGE_EXT:
        return "unreadable"
    return "other"


def upload_limit(filename):
    return ZIP_MAX_BYTES if kind(filename) == "zip" else PHOTO_MAX_BYTES


def check_room(storage, incoming_bytes=0):
    try:
        free = shutil.disk_usage(storage).free
    except OSError:
        return
    if free - incoming_bytes < DISK_SPARE:
        raise Problem("The server's disk is nearly full: nothing was saved", 507)


def is_readable_photo(path):
    """True if Pillow can open it as a picture (a renamed PDF or a broken upload can't be priced)."""
    from PIL import Image
    try:
        with Image.open(path) as im:
            im.verify()
        return True
    except Exception:
        return False


def add_photos(storage, fid, uploads):
    """Add one upload's files [(name it had, saved path)] to the folder, a zip as the photos in it, and
    put the folder's photos in the order they were taken. Returns (the folder,
    [(name, why it was turned away)]). The saved paths are moved or deleted either way."""
    d = folder_dir(storage, fid)
    refused, picks = [], []   # picks: (name it had, path to take it from, member in a zip or None)
    try:
        for name, path in uploads:
            k = kind(name)
            if k == "photo":
                if is_readable_photo(path):
                    picks.append((name, path, None))
                else:
                    refused.append((name, "isn't a photo BEAR can open"))
            elif k == "zip":
                try:
                    members = fo.zip_photos(path, name)
                except fo.FolderError as e:
                    why = ("holds photos BEAR can't read (e.g. HEIC): make them JPG" if e.code == "BEAR-D05"
                           else f"couldn't be opened, or is bigger than BEAR takes ({fo.ZIP_MAX_PHOTOS} photos, "
                                f"{fo.ZIP_MAX_BYTES // 2**20} MB)")
                    refused.append((name, why))
                    continue
                if not members:
                    refused.append((name, "has no photos in it"))
                picks += [(f"{name}/{m}", path, m) for m in members]
            elif k == "unreadable":
                refused.append((name, "is a photo type BEAR can't read (e.g. HEIC): send it as JPG"))
            else:
                refused.append((name, "isn't a photo or a zip of photos"))
        with LOCK:
            folder = load(storage, fid)
            added = False
            for name, path, member in picks:
                ext = PurePath(member or name).suffix.lower()
                file = f"{folder['next']:04d}{ext}"
                dest = d / "photos" / file
                if member is None:
                    shutil.move(path, dest)
                else:
                    try:
                        fo.unzip_photo(path, member, dest, name[:-len(member) - 1])
                    except fo.FolderError:
                        dest.unlink(missing_ok=True)
                        refused.append((name, "couldn't be taken out of its zip"))
                        continue
                folder["next"] += 1
                folder["photos"].append({"file": file, "from": name, "taken": taken(dest)})
                added = True
            if added:
                folder["photos"].sort(key=lambda p: p["taken"])   # stable
                folder["photo_retention_start"] = time.time()
            folder["photos_cleared"] = None if folder["photos"] else folder["photos_cleared"]
            save(storage, folder)
    finally:
        for _, path in uploads:
            Path(path).unlink(missing_ok=True)
    return folder, refused


def remove_photo(storage, fid, file):
    d = folder_dir(storage, fid)
    with LOCK:
        folder = load(storage, fid)
        if not any(p["file"] == file for p in folder["photos"]):
            raise Problem("That photo isn't in the folder", 404)
        folder["photos"] = [p for p in folder["photos"] if p["file"] != file]
        (d / "photos" / file).unlink(missing_ok=True)
        save(storage, folder)
    return folder


def photo_path(storage, fid, file):
    """The path of one of the folder's photos, or Problem: a name from the page is never used as a path
    unless the folder lists it."""
    folder = load(storage, fid)
    if not any(p["file"] == file for p in folder["photos"]):
        raise Problem("That photo isn't in the folder", 404)
    return folder_dir(storage, fid) / "photos" / file


def ran(storage, fid, run_id, now=None):
    with LOCK:
        folder = load(storage, fid)
        folder["runs"].append(run_id)
        folder["last_run"] = now or time.time()
        save(storage, folder)


def clear_old_photos(storage, keep_days, busy=(), now=None):
    """Delete photos keep_days after the latest run or upload (0 or less: never). A folder that hasn't
    run yet, or is running (busy: folder ids), is left alone. If there is no upload date, start the
    retention period on the first eligible cleanup. Returns how many folders were cleared."""
    if keep_days <= 0:
        return 0
    now = time.time() if now is None else now
    cutoff, cleared = now - keep_days * 86400, 0
    for f in all_folders(storage):
        if f["id"] in busy:
            continue
        with LOCK:
            folder = load(storage, f["id"])
            if not folder["photos"] or not folder["last_run"]:
                continue
            if "photo_retention_start" not in folder:
                folder["photo_retention_start"] = now
                save(storage, folder)
                continue
            if max(folder["last_run"], folder["photo_retention_start"]) >= cutoff:
                continue
            shutil.rmtree(root(storage) / f["id"] / "photos", ignore_errors=True)
            (root(storage) / f["id"] / "photos").mkdir()
            folder.update(photos=[], photos_cleared=now)
            save(storage, folder)
        cleared += 1
    return cleared
