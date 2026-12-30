#!/usr/bin/env python3
"""The parts database: every part from the listing sheets and every part photo, in one SQLite file.

Everything lives in one folder outside git (DEFAULT_HOME, or BEAR_PARTS_HOME):

  parts.db                           the database
  photos/<car>/<folder>/<photo>      the part photos, exactly as uploaded
  spreadsheets/                      a copy of every sheet that was read in
  suggestions/                       the AI's photo suggestions (photo_suggestions.py)
  backups/                           a copy of parts.db from each day it was used

Photos are only ever read: nothing here moves, renames or deletes one. Every change to a part or a photo's
label is written to the changes table, so it can be seen and undone.

usage: python3 parts_database/parts_db.py import <sheet.xlsx>    read a listing sheet in (safe to repeat)
       python3 parts_database/parts_db.py photos                 look for new photos
"""
import hashlib, io, os, re, shutil, sqlite3, sys, threading, uuid, zipfile
import xml.etree.ElementTree as ET
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path

if os.environ.get("BEAR_BLOOD") == "on":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "run_steps"))
    import bear_blood
else:
    bear_blood = None

DEFAULT_HOME = Path.home() / "bear-parts"
PHOTO_TYPES = {".jpg", ".jpeg", ".png", ".webp"}

USE_FOR = ("not decided", "testing", "exam", "keep only")
NUMBER_ON_PHOTO = ("not looked", "readable", "hard to read", "no number")
PHOTO_LABELS = ("not looked", "useful", "not needed")
YES_NO = ("no", "yes")
CHECKED = ("no", "yes", "skipped")     # skipped: a person looked at it and wasn't sure
SUGGESTION_ANSWERS = ("not answered", "yes", "no", "no photo found")     # to the AI's photo suggestions

# Every box a change can be written down for, and the only values allowed where there is a fixed list.
BOXES = {
    "parts": {"title": None, "car": None, "part_name": None, "part_number": None, "price": None, "folder": None,
              "shelf": None, "use_for": USE_FOR, "number_on_photo": NUMBER_ON_PHOTO, "checked": CHECKED, "notes": None,
              "suggested_photos": SUGGESTION_ANSWERS},
    "photos": {"label": PHOTO_LABELS, "part_id": None, "is_main": YES_NO},
}
OTHER_CARS = "Other cars"     # in photos/: folders whose car the sheets can't say
LONGEST_NAME = 255            # bytes, the most a file or folder name can have
BACKING_UP = threading.Lock()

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
  suggested_photos TEXT NOT NULL DEFAULT 'not answered', -- the answer to the AI's photos for this line
  UNIQUE (sheet, sheet_row));
CREATE TABLE IF NOT EXISTS photos (
  id INTEGER PRIMARY KEY,
  path TEXT NOT NULL UNIQUE,           -- inside photos/
  folder TEXT NOT NULL,
  sha256 TEXT NOT NULL,                -- the photo's fingerprint: the same photo twice has the same one
  label TEXT NOT NULL DEFAULT 'not looked',
  part_id INTEGER REFERENCES parts(id),
  added_at TEXT NOT NULL,
  is_main TEXT NOT NULL DEFAULT 'no');  -- the one photo of its part that BEAR is given
CREATE TABLE IF NOT EXISTS changes (
  id INTEGER PRIMARY KEY,
  changed_at TEXT NOT NULL,
  kind TEXT NOT NULL,                  -- parts or photos
  row_id INTEGER NOT NULL,
  field TEXT NOT NULL,
  old TEXT, new TEXT,
  undone INTEGER NOT NULL DEFAULT 0,
  batch INTEGER);                      -- the first change of several made by one press, undone together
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
    for table, column, kind in (("photos", "is_main", "TEXT NOT NULL DEFAULT 'no'"), ("changes", "batch", "INTEGER"),
                                ("parts", "suggested_photos", "TEXT NOT NULL DEFAULT 'not answered'")):
        if column in [r["name"] for r in db.execute(f"PRAGMA table_info({table})")]:
            continue
        try:       # a database made before this column
            db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
        except sqlite3.OperationalError as e:
            if "duplicate column" not in str(e):   # another request added it first
                raise
            continue
        if column == "is_main":      # photos matched before there were main photos: each part's first one
            with db:
                db.execute("UPDATE photos SET is_main = 'yes' WHERE id IN (SELECT id FROM"
                           " (SELECT id, MIN(path) FROM photos WHERE part_id IS NOT NULL GROUP BY part_id))")
    return db


def back_up(where):
    """Keep one copy of the database per day, made before that day's first change."""
    where = Path(where)
    target = where / "backups" / f"parts {datetime.now():%Y-%m-%d}.db"
    with BACKING_UP:      # several photos can be uploading at once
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


def split_titles(titles):
    """Separate the car, name and number in listing sheet order."""
    if bear_blood and bear_blood.enabled and len(titles) >= 16:
        return bear_blood.split_titles(titles, split_title)
    return [split_title(title) for title in titles]


def import_sheet(db, where, path):
    """Read a listing sheet in. Rows already in are left alone, so nobody's edits are lost. Returns (new, already in)."""
    path = Path(path)
    name = " ".join(path.stem.split())
    rows = read_sheet(path)
    heads = [n for n, c in rows.items() if c.get("B", "").startswith("Nazwa aukcji")]
    if not heads:
        raise Problem("That isn't a listing sheet: no 'Nazwa aukcji' heading in column B")
    new = old = 0
    parts = [(n, c) for n, c in sorted(rows.items()) if n > heads[0] and " - " in c.get("B", "")]
    titles = split_titles([c["B"] for _, c in parts])
    with db:
        for (n, c), (car, part_name, number) in zip(parts, titles, strict=True):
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
        if not p.name.startswith(".") and p.suffix.lower() in PHOTO_TYPES and rel.as_posix() not in known and p.is_file():
            new.append(p)
    return add_photos(db, root, new)


def folder_words(name):
    return [w for w in name.upper().split() if w != "DONE"]


def car_codes(db):
    """{car code: the cars it is used for}, from the sheet's full folder names: "KVENGA-1" is {"KIA VENGA"}."""
    codes = {}
    for folder, car in db.execute("SELECT DISTINCT folder, car FROM parts"):
        words = folder_words(folder)
        if len(words) > 1:
            codes.setdefault(words[1], set()).add(car)
    return codes


def same_folder(sheet_folder, photo_folder, car, photo_path, codes):
    """Could this part's photos be in that folder? The sheet often leaves out the date ("Q181 MCX5MK1-1") or gives
    only "Q212", and two cars can share a Q number: then the car code, or the car's folder in photos/, decides."""
    a, b = folder_words(sheet_folder), folder_words(photo_folder)
    if not a or not b or a[0] != b[0]:
        return False
    if len(a) > 1 and len(b) > 1:
        return all(x == y for x, y in zip(a, b))
    top = photo_path.split("/")[0].upper()
    if top == OTHER_CARS.upper() and (len(b) == 1 or b[1] not in codes):   # the photo folder can't say which car either
        return True
    return (len(b) > 1 and car in codes.get(b[1], ())) or top in (car.replace("/", "-").upper(), photo_folder.upper())


def car_folder(db, folder):
    """The folder in photos/ a new photo folder belongs in: its car's, or "Other cars" when the sheet can't say."""
    words = folder_words(folder)
    named = [(folder_words(f), car) for f, car in db.execute("SELECT DISTINCT folder, car FROM parts WHERE folder != ''")]
    if len(words) == 1:
        cars = {car for w, car in named if w[0] == words[0]}
    else:
        cars = {car for w, car in named if w == words} or car_codes(db).get(words[1], set()) if words else set()
    return next(iter(cars)).replace("/", "-") if len(cars) == 1 else OTHER_CARS


def save_photo(db, where, name, body):
    """Keep one uploaded photo. `name` is its path from the folder that was picked: "Q179 KVENGA-1 13-12/IMG_1.JPG".
    Returns "new" or "already here". A different photo with a name that is taken is kept as "IMG_1 (2).JPG"."""
    steps = name.split("/")
    if any(s in ("", ".", "..") for s in steps) or steps[-1].startswith("."):
        raise Problem("That file name can't be used")
    if any(len(s.encode()) > LONGEST_NAME - 10 for s in steps):     # room for " (2)"
        raise Problem("That name is too long for a file")
    if Path(steps[-1]).suffix.lower() in (".heic", ".heif"):     # neither this page nor the BEAR website can open one
        raise Problem("HEIC photos can't be used. Save it as a JPG first")
    if Path(steps[-1]).suffix.lower() not in PHOTO_TYPES:
        raise Problem("That isn't a photo")
    if len(steps) < 2:
        raise Problem("Pick the folder the photos are in, not the photos on their own")
    if not body:
        raise Problem("That photo is empty")
    start = next((i for i in range(len(steps) - 2, -1, -1) if re.match(r"Q\d+\b", steps[i])), 0)
    steps = steps[start:]
    root = Path(where) / "photos"
    top = next((p.parent for p in root.glob(f"*/{glob_safe(steps[0])}") if p.is_dir()), root / car_folder(db, steps[0]))
    target = plain = top.joinpath(*steps)
    target.parent.mkdir(parents=True, exist_ok=True)
    half = target.with_name(f".{uuid.uuid4().hex}.part")      # so a photo is in its folder whole or not at all
    try:
        half.write_bytes(body)
        n, result = 1, "new"
        while True:
            try:
                os.link(half, target)     # refused if the name is taken, so no photo is written over
                break
            except FileExistsError:
                if target.read_bytes() == body:
                    result = "already here"
                    break
                n += 1
                target = plain.with_name(f"{plain.stem} ({n}){plain.suffix}")
    finally:
        half.unlink(missing_ok=True)
    add_photos(db, root, [target])
    return result


def glob_safe(name):
    return re.sub(r"([*?\[])", r"[\1]", name)


def add_photos(db, root, paths):
    rows = []
    for p in paths:
        rel = p.relative_to(root)
        with p.open("rb") as f:
            rows.append((rel.as_posix(), folder_of(rel), hashlib.file_digest(f, "sha256").hexdigest(), now()))
    with db:
        db.executemany("INSERT OR IGNORE INTO photos (path, folder, sha256, added_at) VALUES (?,?,?,?)", rows)
    return len(rows)


# ---- changes ----

@contextmanager
def one_press(db):
    """Everything inside is saved together or not at all, and undone together."""
    with db:
        db.execute("BEGIN IMMEDIATE")      # no other request can change anything until this is done
        before = db.execute("SELECT COALESCE(MAX(id), 0) FROM changes").fetchone()[0]
        yield before
        db.execute("UPDATE changes SET batch = (SELECT MIN(id) FROM changes WHERE id > ?) WHERE id > ?", (before, before))


def change(db, kind, row_id, field, value):
    """Change one box of one part or photo, and write down what it was."""
    if field not in BOXES.get(kind, {}):
        raise Problem(f"{field} can't be changed")
    allowed = BOXES[kind][field]
    if field == "part_id":
        if value is not None and not db.execute("SELECT 1 FROM parts WHERE id = ?", (value,)).fetchone():
            raise Problem("No such part")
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


def price(text):
    """24.99 from "24.99", "£24.99" or "1,299.99". Anything unclear is refused, such as "24,99" or a blank."""
    text = str(text).strip().removeprefix("£").strip()
    if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", text, re.ASCII):
        text = text.replace(",", "")
    if not re.fullmatch(r"\d+(\.\d{1,2})?", text, re.ASCII) or float(text) == 0:
        raise Problem("The price has to be a number, such as 24.99")
    return tidy_price(text)


def whole_answer(line):
    """Refuse a line that can't be a checked one, because part of its answer is missing."""
    price(line["price"])
    if not line["part_name"]:
        raise Problem("The part needs a name")
    if line["number_on_photo"] == "not looked":
        raise Problem("Say whether the number can be read in the main photo")
    if line["number_on_photo"] == "readable" and not line["part_number"]:
        raise Problem("Type in the number you can read. If the part has no usable number, choose No number")


def called(db, part_id):
    """How a message names a line."""
    line = db.execute("SELECT part_name, sheet_row FROM parts WHERE id = ?", (part_id,)).fetchone()
    return (line["part_name"] or "a part with no name") + (f" (row {line['sheet_row']})" if line["sheet_row"] else "")


def change_parts(db, ids, field, value):
    """The same change to one part or several: all of them, or none if one is refused. Undone together. Returns the value saved.
    This is the Parts tab, which can clear a tick but not make one: only check_lines.answer marks a line checked or skipped.
    A checked line stays checked when a person changes something on it, so it can't be left with half an answer."""
    if field == "checked" and value != "no":
        raise Problem("Only Check parts can confirm a line. Here a tick can only be cleared")
    with db:
        db.execute("BEGIN IMMEDIATE")
        if field == "number_on_photo" and value != "not looked":
            main = main_photos(db)
            without = len([i for i in ids if i not in main])
            if without:
                raise Problem("That part has no photo yet, so nobody can say whether its number can be read" if len(ids) == 1
                              else f"{without} of those {len(ids)} parts have no photo yet, so nobody can say whether their number"
                                   " can be read. Untick them first")
        checked = [i for i in ids if db.execute("SELECT 1 FROM parts WHERE id = ? AND checked = 'yes'", (i,)).fetchone()]
        if field == "price" and checked:
            value = price(value)
        before = db.execute("SELECT COALESCE(MAX(id), 0) FROM changes").fetchone()[0]
        for row_id in ids:
            change(db, "parts", row_id, field, value)
        if field in ("part_name", "part_number", "price", "number_on_photo"):
            for row_id in checked:
                try:
                    whole_answer(db.execute("SELECT * FROM parts WHERE id = ?", (row_id,)).fetchone())
                except Problem as e:
                    which = "That part" if len(ids) == 1 else called(db, row_id)
                    raise Problem(f"{which} is checked, so it needs a whole answer. {e}. Or untick Checked first") from None
        first, count = db.execute("SELECT MIN(id), COUNT(*) FROM changes WHERE id > ?", (before,)).fetchone()
        if count > 1:
            db.execute("UPDATE changes SET batch = ? WHERE id > ?", (first, before))
    return " ".join(str(value if value is not None else "").split())


def photos_of(db, part_ids, photo_id):
    """The photos a press can have changed: this one, and every photo of these parts."""
    marks = ",".join("?" * len(part_ids))
    return [dict(r) for r in db.execute(f"SELECT * FROM photos WHERE id = ? OR part_id IN ({marks}) ORDER BY path",
                                        (photo_id, *part_ids))]


def photo_row(db, photo_id):
    photo = db.execute("SELECT * FROM photos WHERE id = ?", (photo_id,)).fetchone()
    if photo is None:
        raise Problem("That photo isn't in the database")
    return photo


def keep_one_main(db, part_id, wanted=None):
    """Every part with photos has exactly one main photo: `wanted`, or the one it has, or else its first."""
    photos = db.execute("SELECT id, is_main FROM photos WHERE part_id = ? ORDER BY path", (part_id,)).fetchall()
    if not photos:
        return
    main = wanted or next((p["id"] for p in photos if p["is_main"] == "yes"), photos[0]["id"])
    change(db, "photos", main, "is_main", "yes")
    for p in photos:
        if p["id"] != main:
            change(db, "photos", p["id"], "is_main", "no")


def main_photos(db):
    """{line: its main photo}"""
    return dict(db.execute("SELECT part_id, id FROM photos WHERE part_id IS NOT NULL AND is_main = 'yes'").fetchall())


def look_again(db, before, put_back=()):
    """What a person said about a line's main photo doesn't hold for another one. So where the main photo isn't the one in
    `before` any more, whether its number can be read has to be answered again, and a checked line checked again.
    `put_back` is the (line, box) pairs an undo has put back as they were: undo() looks at those itself."""
    after = main_photos(db)
    for part_id, photo_id in before.items():
        if after.get(part_id) == photo_id:
            continue
        if (part_id, "number_on_photo") not in put_back:
            change(db, "parts", part_id, "number_on_photo", "not looked")
        checked = db.execute("SELECT checked FROM parts WHERE id = ?", (part_id,)).fetchone()[0]
        if checked == "yes" and (part_id, "checked") not in put_back:
            change(db, "parts", part_id, "checked", "no")


# A press of Confirm or Skip in Check parts, picked out of the changes. Other presses can change a line too, but start with
# something else: the answer to a photo suggestion with suggested_photos, and a match or a new main photo with a photo. An
# edit in the Parts tab has no batch, unless it was to several lines, when its second change is to another line.
CHECK_PRESS = ("batch = id AND undone = 0 AND kind = 'parts' AND field != 'suggested_photos' AND NOT EXISTS (SELECT 1 FROM"
               " changes AS second WHERE second.id = changes.id + 1 AND second.batch = changes.id"
               " AND second.row_id != changes.row_id)")


def main_photos_before(db, change_id):
    """main_photos(), just before a change: every photo change since is taken back."""
    photos = {r["id"]: dict(r) for r in db.execute("SELECT id, part_id, is_main FROM photos")}
    for c in db.execute("SELECT * FROM changes WHERE id >= ? AND kind = 'photos' AND field IN ('part_id', 'is_main')"
                        " ORDER BY id DESC", (change_id,)):
        photos[c["row_id"]][c["field"]] = int(c["old"]) if c["field"] == "part_id" and c["old"] is not None else c["old"]
    return {p["part_id"]: p["id"] for p in photos.values() if p["part_id"] is not None and p["is_main"] == "yes"}


def match(db, photo_id, part_id):
    """Say which part a photo shows, or None to take it off its part. A part's first photo becomes its main photo.
    Returns the photos that may have changed."""
    with one_press(db):
        photo, mains = photo_row(db, photo_id), main_photos(db)
        if photo["part_id"] != part_id:
            change(db, "photos", photo_id, "part_id", part_id)
            change(db, "photos", photo_id, "is_main", "no")
        change(db, "photos", photo_id, "label", "useful" if part_id is not None else "not looked")
        parts = [p for p in (photo["part_id"], part_id) if p is not None]
        for part in parts:
            keep_one_main(db, part)
        look_again(db, mains)
    return photos_of(db, parts, photo_id)


def make_main(db, photo_id):
    """Make this the photo of its part that BEAR is given. The part's other photos stay with it."""
    with one_press(db):
        part_id, mains = photo_row(db, photo_id)["part_id"], main_photos(db)
        if part_id is None:
            raise Problem("Match the photo to a line first")
        keep_one_main(db, part_id, photo_id)
        look_again(db, mains)
    return photos_of(db, [part_id], photo_id)


def label_photo(db, photo_id, label):
    with one_press(db):
        if label == "not needed" and photo_row(db, photo_id)["part_id"] is not None:
            raise Problem("That photo is matched to a line. Take it off the line first")
        change(db, "photos", photo_id, "label", label)
    return photos_of(db, [], photo_id)


def main_photos_zip(db, where, folder):
    """The main photo of every line matched in this folder, as a zip the BEAR website takes."""
    chosen = db.execute("SELECT path FROM photos WHERE folder = ? AND is_main = 'yes' ORDER BY path", (folder,)).fetchall()
    if not chosen:
        raise Problem("No line has a photo from this folder yet")
    out, used = io.BytesIO(), set()
    with zipfile.ZipFile(out, "w") as z:     # photos are already compressed
        for p in chosen:
            path = Path(where) / "photos" / p["path"]
            if not path.is_file():
                raise Problem(f"{path.name} isn't in its folder any more")
            name, n = path.name, 1
            while name.lower() in used:
                n += 1
                name = f"{path.stem} ({n}){path.suffix}"
            used.add(name.lower())
            z.write(path, name)
    return out.getvalue()


def undo(db, change_id):
    """Put one press back, or raise Problem and change nothing. Refused if
    - a box it changed has been changed again since, even back to the same value;
    - it would bring back a check, or an answer about the number, for a main photo the line no longer has;
    - it would leave a checked line with half an answer.
    A change to several parts is put back on every part it can be. Returns the names of the others, which stay in the changes
    to be undone one by one."""
    try:
        with one_press(db) as before:
            take_back(db, press_of(db, change_id), before)
        return []
    except Problem:
        together = press_of(db, change_id)
        if {c["kind"] for c in together} != {"parts"} or len({c["row_id"] for c in together}) == 1:
            raise
    with one_press(db) as before:
        done, left = [], []
        for c in reversed(press_of(db, change_id)):
            db.execute("SAVEPOINT one_part")
            try:
                take_back(db, [c], before)
                done.append(c["id"])
            except Problem:
                db.execute("ROLLBACK TO one_part")
                left.append(c)
            db.execute("RELEASE one_part")
        if not done:
            raise Problem("None of those parts can be put back, because each has changed since. Undo the newer changes first")
        db.execute(f"UPDATE changes SET batch = ? WHERE id IN ({','.join('?' * len(done))})", (done[0], *done))
        db.executemany("UPDATE changes SET batch = NULL WHERE id = ?", [(c["id"],) for c in left])
        return [called(db, c["row_id"]) for c in left]


def press_of(db, change_id):
    """Everything one press changed, newest first."""
    c = db.execute("SELECT * FROM changes WHERE id = ? AND undone = 0", (change_id,)).fetchone()
    if c is None:
        raise Problem("That change was already undone")
    return db.execute("SELECT * FROM changes WHERE id = ? OR batch = ? ORDER BY id DESC", (change_id, c["batch"])).fetchall()


def can_undo(db, change_id):
    """Would undo() work? Tries it and takes it back, so the two can't disagree."""
    db.execute("BEGIN IMMEDIATE")
    try:
        take_back(db, press_of(db, change_id), db.execute("SELECT MAX(id) FROM changes").fetchone()[0])
        return True
    except Problem:
        return False
    finally:
        db.rollback()


def take_back(db, together, before):
    """undo()'s work, on the changes in `together`. `before` is the newest change there was when it started."""
    mains = main_photos(db)
    touched, put_back = set(), set()        # touched: parts whose photos changed
    for c in together:
        row = db.execute(f"SELECT * FROM {c['kind']} WHERE id = ?", (c["row_id"],)).fetchone()
        newer = db.execute("SELECT 1 FROM changes WHERE kind = ? AND row_id = ? AND field = ? AND undone = 0"
                           " AND id > ? AND id <= ?", (c["kind"], c["row_id"], c["field"], c["id"], before)).fetchone()
        if newer or str(row[c["field"]]) != str(c["new"]):
            raise Problem("That box has been changed again since. Undo the newer change first" if newer else
                          "An undo has changed that box since, so this can't be undone. Put it right by hand instead")
        old = int(c["old"]) if c["field"] == "part_id" and c["old"] is not None else c["old"]
        change(db, c["kind"], c["row_id"], c["field"], old)
        if c["kind"] == "photos":
            touched |= {row["part_id"], photo_row(db, c["row_id"])["part_id"]} - {None}
        else:
            put_back.add((c["row_id"], c["field"]))
        db.execute("UPDATE changes SET undone = 1 WHERE id = ?", (c["id"],))
    for part in touched:
        keep_one_main(db, part)
    look_again(db, mains, put_back)
    said = {part_id for part_id, field in put_back if field in ("checked", "number_on_photo")}
    was, main = (main_photos_before(db, together[-1]["id"]), main_photos(db)) if said else ({}, {})
    for part_id in said:
        line = db.execute("SELECT checked, number_on_photo FROM parts WHERE id = ?", (part_id,)).fetchone()
        if (line["checked"] == "yes" or line["number_on_photo"] != "not looked") and main.get(part_id) != was.get(part_id):
            raise Problem("That line's main photo has changed since. Look at the line again in Check parts")
    for part_id in {part_id for part_id, _ in put_back}:
        line = db.execute("SELECT * FROM parts WHERE id = ?", (part_id,)).fetchone()
        if line["checked"] == "yes":
            try:
                whole_answer(line)
            except Problem:
                raise Problem("That would leave a checked line with half an answer. Look at the line again in Check parts") from None
    db.execute("UPDATE changes SET undone = 1 WHERE id > ?", (before,))


def originals(db, part_id=None):
    """{part: {box: what the sheet had}}, for the boxes changed since. For every part, or one."""
    found = {}
    for r in db.execute("SELECT row_id, field, old FROM changes WHERE id IN"
                        " (SELECT MIN(id) FROM changes WHERE kind = 'parts' AND (? IS NULL OR row_id = ?) GROUP BY row_id, field)"
                        " AND field IN ('title', 'part_name', 'part_number', 'price')", (part_id, part_id)):
        found.setdefault(r["row_id"], {})[r["field"]] = r["old"]
    return found


def everything(db):
    """What the page shows."""
    parts = [dict(r) for r in db.execute("SELECT * FROM parts ORDER BY sheet, sheet_row, id")]
    photos = [dict(r) for r in db.execute("SELECT * FROM photos ORDER BY path")]
    folders = {}
    for p in photos:
        folders.setdefault(p["folder"], p["path"])
    codes = car_codes(db)
    was = originals(db)
    for part in parts:
        part["original"] = was.get(part["id"], {})
        part["photo_folders"] = [f for f, path in folders.items()
                                 if same_folder(part["folder"], f, part["car"], path, codes)]
    changes = [dict(r) for r in db.execute("SELECT * FROM changes WHERE batch IS NULL OR batch = id"
                                             " ORDER BY id DESC LIMIT 200")]
    for c in changes:
        press = [dict(r) for r in db.execute("SELECT row_id, field, old, new FROM changes WHERE batch = ? AND id != ? AND kind = 'parts'"
                                             " ORDER BY id", (c["id"], c["id"]))] if c["kind"] == "parts" and c["batch"] else []
        c["also"] = [r for r in press if r["row_id"] == c["row_id"]]      # the other boxes of the same part, such as a corrected price
        c["more"] = len({r["row_id"] for r in press} - {c["row_id"]})     # how many other parts the same change was made to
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
