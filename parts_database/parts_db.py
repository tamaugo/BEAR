#!/usr/bin/env python3
"""The parts database: every part from the listing sheets and every part photo, in one SQLite file.

Everything lives in one folder outside git (DEFAULT_HOME, or BEAR_PARTS_HOME):

  parts.db                           the database
  photos/<car>/<folder>/<photo>      the part photos, exactly as uploaded
  spreadsheets/                      a copy of every sheet that was read in
  backups/                           a copy of parts.db from each day it was used

Photos are only ever read: nothing here moves, renames or deletes one. Every change to a part or a photo's
label is written to the changes table, so it can be seen and undone.

usage: python3 parts_database/parts_db.py import <sheet.xlsx>    read a listing sheet in (safe to repeat)
       python3 parts_database/parts_db.py photos                 look for new photos
"""
import hashlib, os, re, shutil, sqlite3, sys, zipfile
import xml.etree.ElementTree as ET
from contextlib import closing
from datetime import datetime
from pathlib import Path

DEFAULT_HOME = Path.home() / "bear-parts"
PHOTO_TYPES = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif"}

USE_FOR = ("not decided", "testing", "exam", "keep only")
NUMBER_ON_PHOTO = ("not looked", "readable", "hard to read", "no number")
PHOTO_LABELS = ("not looked", "useful", "not needed")
YES_NO = ("no", "yes")

# What can be changed, and the only values allowed where there is a fixed list.
EDITABLE = {
    "parts": {"title": None, "car": None, "part_name": None, "part_number": None, "price": None, "folder": None,
              "shelf": None, "use_for": USE_FOR, "number_on_photo": NUMBER_ON_PHOTO, "checked": YES_NO, "notes": None},
    "photos": {"label": PHOTO_LABELS, "part_id": None},
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS parts (
  id INTEGER PRIMARY KEY,
  title TEXT NOT NULL,                 -- the eBay title, exactly as it is in the sheet
  car TEXT NOT NULL DEFAULT '',        -- short car name, to group parts: "MAZDA CX-5"
  part_name TEXT NOT NULL DEFAULT '',
  part_number TEXT NOT NULL DEFAULT '', -- taken from the title; blank when the title has none
  price TEXT NOT NULL DEFAULT '',
  folder TEXT NOT NULL DEFAULT '',     -- the photo folder: "Q179 KVENGA-1 13-12", or just "Q212"
  shelf TEXT NOT NULL DEFAULT '',      -- where the part is kept
  use_for TEXT NOT NULL DEFAULT 'not decided',
  number_on_photo TEXT NOT NULL DEFAULT 'not looked',
  checked TEXT NOT NULL DEFAULT 'no',
  notes TEXT NOT NULL DEFAULT '',
  sheet TEXT NOT NULL DEFAULT '',
  sheet_row INTEGER,
  added_at TEXT NOT NULL,
  UNIQUE (sheet, sheet_row));
CREATE TABLE IF NOT EXISTS photos (
  id INTEGER PRIMARY KEY,
  path TEXT NOT NULL UNIQUE,           -- inside photos/
  folder TEXT NOT NULL,
  sha256 TEXT NOT NULL,                -- the photo's fingerprint: the same photo twice has the same one
  label TEXT NOT NULL DEFAULT 'not looked',
  part_id INTEGER REFERENCES parts(id),
  added_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS changes (
  id INTEGER PRIMARY KEY,
  changed_at TEXT NOT NULL,
  kind TEXT NOT NULL,                  -- parts or photos
  row_id INTEGER NOT NULL,
  field TEXT NOT NULL,
  old TEXT, new TEXT,
  undone INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS photos_by_part ON photos(part_id);
"""


class Problem(Exception):
    """Something the person using the database can put right."""


def now():
    return datetime.now().isoformat(sep=" ", timespec="seconds")


def home():
    return Path(os.environ.get("BEAR_PARTS_HOME") or DEFAULT_HOME)


def connect(where):
    """Open the database in folder `where`, making the folders and tables if they aren't there."""
    where = Path(where)
    for name in ("photos", "spreadsheets", "backups"):
        (where / name).mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(where / "parts.db", timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(SCHEMA)
    return db


def back_up(where):
    """Keep one copy of the database per day, made before that day's first change."""
    where = Path(where)
    target = where / "backups" / f"parts {datetime.now():%Y-%m-%d}.db"
    if not (where / "parts.db").exists() or target.exists():
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    half = target.with_suffix(".part")
    with closing(sqlite3.connect(where / "parts.db")) as src, closing(sqlite3.connect(half)) as dst:
        src.backup(dst)
    half.replace(target)


# ---- reading a listing sheet ----

def read_sheet(path):
    """{row number: {column letter: text}} for the workbook's first sheet."""
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    rel_ns = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
    with zipfile.ZipFile(path) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            for si in ET.fromstring(z.read("xl/sharedStrings.xml")).iter(ns + "si"):
                shared.append("".join(t.text or "" for t in si.iter(ns + "t")))
        first = ET.fromstring(z.read("xl/workbook.xml")).find(f"{ns}sheets/{ns}sheet").get(rel_ns + "id")
        rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        target = next(r.get("Target") for r in rels if r.get("Id") == first)
        sheet = ET.fromstring(z.read("xl/" + target.removeprefix("/xl/")))
    rows = {}
    for row in sheet.iter(ns + "row"):
        cells = {}
        for c in row.iter(ns + "c"):
            if c.get("t") == "inlineStr":
                text = "".join(t.text or "" for t in c.iter(ns + "t"))
            else:
                text = c.findtext(ns + "v") or ""
                if c.get("t") == "s" and text:
                    text = shared[int(text)]
            if text.strip():
                cells[re.match(r"[A-Z]+", c.get("r"))[0]] = text.strip()
        rows[int(row.get("r"))] = cells
    return rows


NOT_A_NUMBER = re.compile(r"\d+-(?:pin|blade|speed|door)", re.I)


def split_title(title):
    """(car, part name, part number) from an eBay title. The number is the run of codes at the end, or ""."""
    long_car, _, rest = title.partition(" - ")
    words = long_car.upper().split()
    car = " ".join(words[:3] if words[2:3] == ["SERIES"] else words[:2])
    words = re.sub(r"\s*#\d+\s*$", "", rest).split()
    codes = []
    while len(words) > 1:
        w = words[-1]
        if w.startswith("(") and codes == []:     # a remark after the number: "(Spare/Repair)"
            if len(words) > 2 and re.search(r"\d", words[-2]) and len(words[-2]) >= 5:
                words.pop()
                continue
            break
        if not re.search(r"\d", w) or len(w) < 5 or w.startswith("(") or NOT_A_NUMBER.fullmatch(w):
            break
        codes.insert(0, words.pop())
    return car, " ".join(words), " ".join(codes)


def tidy_price(text):
    """The sheet's price, with a float's stray digits gone: 39.99, not 39.990000000000002."""
    try:
        return f"{float(text):.2f}"
    except ValueError:
        return text


def folder_and_shelf(d, e):
    """The sheet keeps the photo folder in column D or E; a D that isn't a folder is the part's shelf."""
    is_folder = re.compile(r"Q\d+\b")
    folder = next((x for x in (e, d) if is_folder.match(x)), "")
    folder = re.sub(r"\s+done$", "", " ".join(folder.split()), flags=re.I)
    shelf = "" if is_folder.match(d) else re.sub(r"\.0$", "", d)
    return folder, shelf


def import_sheet(db, where, path):
    """Read a listing sheet in. Rows already in are left alone, so nobody's edits are lost. Returns (new, already in)."""
    path = Path(path)
    name = " ".join(path.stem.split())
    rows = read_sheet(path)
    heads = [n for n, c in rows.items() if c.get("B", "").startswith("Nazwa aukcji")]
    if not heads:
        raise Problem("That isn't a listing sheet: no 'Nazwa aukcji' heading in column B")
    new = old = 0
    with db:
        for n, c in sorted(rows.items()):
            if n <= heads[0] or " - " not in c.get("B", ""):
                continue
            car, part_name, number = split_title(c["B"])
            folder, shelf = folder_and_shelf(c.get("D", ""), c.get("E", ""))
            got = db.execute(
                "INSERT OR IGNORE INTO parts (title, car, part_name, part_number, price, folder, shelf, sheet,"
                " sheet_row, added_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (c["B"], car, part_name, number, tidy_price(c.get("C", "")), folder, shelf, name, n, now())).rowcount
            new, old = new + got, old + 1 - got
    for (car,) in db.execute("SELECT DISTINCT car FROM parts"):
        (Path(where) / "photos" / car.replace("/", "-")).mkdir(parents=True, exist_ok=True)
    copy = Path(where) / "spreadsheets" / f"{name}.xlsx"
    if path.resolve() != copy.resolve() and not copy.exists():
        shutil.copy2(path, copy)
    return new, old


# ---- photos ----

def folder_of(rel):
    """The photo's folder: the nearest one named like "Q179 ...", or else the one it is in."""
    names = [p.name for p in rel.parents if p.name]
    return next((n for n in names if re.match(r"Q\d+\b", n)), names[0] if names else "(no folder)")


def find_photos(db, where):
    """Add photos that aren't in the database yet. Returns how many were new."""
    root = Path(where) / "photos"
    known = {r["path"] for r in db.execute("SELECT path FROM photos")}
    new = []
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        hidden = any(part.startswith(".") for part in rel.parts)
        if hidden or p.suffix.lower() not in PHOTO_TYPES or rel.as_posix() in known or not p.is_file():
            continue
        with p.open("rb") as f:
            new.append((rel.as_posix(), folder_of(rel), hashlib.file_digest(f, "sha256").hexdigest(), now()))
    with db:
        db.executemany("INSERT OR IGNORE INTO photos (path, folder, sha256, added_at) VALUES (?,?,?,?)", new)
    return len(new)


def same_folder(sheet_folder, photo_folder, car, photo_path):
    """Could this part's photos be in that folder? The sheet often says only "Q212", and two cars can share a Q number."""
    def words(s):
        return [w for w in s.upper().split() if w != "DONE"]
    a, b = words(sheet_folder), words(photo_folder)
    if not a or not b or a[0] != b[0]:
        return False
    if len(a) > 1 and len(b) > 1:
        return a == b
    top = photo_path.split("/")[0].upper()
    return top == car.replace("/", "-").upper() or top == photo_folder.upper()


# ---- changes ----

def change(db, kind, row_id, field, value):
    """Change one box of one part or photo, and write down what it was."""
    if field not in EDITABLE.get(kind, {}):
        raise Problem(f"{field} can't be changed")
    allowed = EDITABLE[kind][field]
    if field == "part_id":
        if value in ("", None):
            value = None
        elif not str(value).isdigit() or not db.execute("SELECT 1 FROM parts WHERE id = ?", (int(value),)).fetchone():
            raise Problem("No such part")
        else:
            value = int(value)
    else:
        value = " ".join(str(value if value is not None else "").split())
        if allowed and value not in allowed:
            raise Problem(f"{field} has to be one of: {', '.join(allowed)}")
        if field == "title" and not value:
            raise Problem("A part needs a title")
    row = db.execute(f"SELECT {field} AS was FROM {kind} WHERE id = ?", (row_id,)).fetchone()
    if row is None:
        raise Problem("That row isn't in the database")
    if row["was"] == value:
        return
    db.execute(f"UPDATE {kind} SET {field} = ? WHERE id = ?", (value, row_id))
    db.execute("INSERT INTO changes (changed_at, kind, row_id, field, old, new) VALUES (?,?,?,?,?,?)",
               (now(), kind, row_id, field, row["was"], value))


def change_many(db, kind, ids, field, value):
    """The same change to several rows: all of them, or none if one is refused."""
    with db:
        for row_id in ids:
            change(db, kind, row_id, field, value)


def undo(db, change_id):
    """Put one change back. Refused if that box has been changed again since."""
    with db:
        c = db.execute("SELECT * FROM changes WHERE id = ? AND undone = 0", (change_id,)).fetchone()
        if c is None:
            raise Problem("That change was already undone")
        row = db.execute(f"SELECT {c['field']} AS is_now FROM {c['kind']} WHERE id = ?", (c["row_id"],)).fetchone()
        if str(row["is_now"]) != str(c["new"]):
            raise Problem("That box has been changed again since. Undo the newer change first")
        change(db, c["kind"], c["row_id"], c["field"], c["old"])
        db.execute("UPDATE changes SET undone = 1 WHERE id = ? OR id = (SELECT MAX(id) FROM changes)", (change_id,))


def everything(db):
    """What the page shows."""
    parts = [dict(r) for r in db.execute("SELECT * FROM parts ORDER BY sheet, sheet_row, id")]
    photos = [dict(r) for r in db.execute("SELECT * FROM photos ORDER BY path")]
    folders = {}
    for p in photos:
        folders.setdefault(p["folder"], p["path"])
    for part in parts:
        part["photo_folders"] = [f for f, path in folders.items() if same_folder(part["folder"], f, part["car"], path)]
    changes = [dict(r) for r in db.execute("SELECT * FROM changes ORDER BY id DESC LIMIT 200")]
    return {"parts": parts, "photos": photos, "changes": changes,
            "choices": {"use_for": USE_FOR, "number_on_photo": NUMBER_ON_PHOTO, "label": PHOTO_LABELS}}


def main(args):
    where = home()
    back_up(where)
    with closing(connect(where)) as db:
        if len(args) == 2 and args[0] == "import":
            new, old = import_sheet(db, where, args[1])
            print(f"{new} parts added, {old} were already in. Database: {where / 'parts.db'}")
        elif args == ["photos"]:
            print(f"{find_photos(db, where)} new photos. Photos go in: {where / 'photos'}")
        else:
            sys.exit(__doc__)


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except Problem as e:
        sys.exit(str(e))
