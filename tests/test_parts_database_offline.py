#!/usr/bin/env python3
"""Offline tests for the parts database: reading a listing sheet, changes and undo, photos, the AI's photo
suggestions, backups, the page's server.

usage: python3 tests/test_parts_database_offline.py
"""
import io, json, sys, tempfile, threading, urllib.error, urllib.request, zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "parts_database"))
import parts_db as pdb  # noqa: E402
import photo_suggestions as ps  # noqa: E402
import serve_database as sd  # noqa: E402

FAILS = []
NS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def check(label, got, want):
    if got != want:
        FAILS.append(f"FAIL {label}: got {got!r}, want {want!r}")


def refused(label, fn):
    try:
        fn()
    except pdb.Problem:
        return
    FAILS.append(f"FAIL {label}: was allowed")


def make_sheet(path, rows):
    body = "".join(f'<row r="{n}">' + "".join(
        f'<c r="{col}{n}" t="inlineStr"><is><t>{escape(v)}</t></is></c>' for col, v in cells.items()) + "</row>"
        for n, cells in rows.items())
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook {NS} xmlns:r="{REL}"><sheets><sheet name="a" r:id="r1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships><Relationship Id="r1" Target="worksheets/s.xml"/></Relationships>')
        z.writestr("xl/worksheets/s.xml", f"<worksheet {NS}><sheetData>{body}</sheetData></worksheet>")


def title_checks():
    for title, want in {
        "KIA VENGA MK1 2012 1.4 PETROL - Multi-use Blue Relay 952303A400 #2": ("KIA VENGA", "Multi-use Blue Relay", "952303A400"),
        "Mazda CX-5 Mk1 2014 - Off Side Front Loud Speaker 342358-0010 KD4566A60": ("MAZDA CX-5", "Off Side Front Loud Speaker", "342358-0010 KD4566A60"),
        "BMW 1 Series F40 - Near Side Rear Door Check Strap Hinge": ("BMW 1 SERIES", "Near Side Rear Door Check Strap Hinge", ""),
        "AUDI A6 C6 2008 - 5-Pin Black Relay (404) Multi-Use 7M0951253C": ("AUDI A6", "5-Pin Black Relay (404) Multi-Use", "7M0951253C"),
        "KIA Venga Mk1 2012 - Near Side Front Wing Panel In Silver 9S": ("KIA VENGA", "Near Side Front Wing Panel In Silver 9S", ""),
        "Mercedes-Benz EQC - Tail Light Lamp A2939062501 (Spare/Repair)": ("MERCEDES-BENZ EQC", "Tail Light Lamp", "A2939062501"),
    }.items():
        check(title, pdb.split_title(title), want)
    check("folder in E, shelf in D", pdb.folder_and_shelf("50459.0", "Q179 KVENGA-1 13-12"), ("Q179 KVENGA-1 13-12", "50459"))
    check("folder in D", pdb.folder_and_shelf("Q210 AUDIA6C6-2 done", "Free Delivery"), ("Q210 AUDIA6C6-2", ""))
    check("no folder", pdb.folder_and_shelf("middle shelf", ""), ("", "middle shelf"))
    check("price", pdb.tidy_price("39.990000000000002"), "39.99")
    for args, want in [
        (("Q212", "Q212 AUDIA6C6-2 07-11", "AUDI A6", "AUDI A6/Q212 AUDIA6C6-2 07-11/a.jpg"), True),
        (("Q206", "Q206 TS 11-11", "MAZDA CX-5", "BMW 1 SERIES/Q206 TS 11-11/a.jpg"), False),
        (("Q191 HCRV3-2 26-11", "Q191 MCX5MK1-1 26-11", "HONDA CR-V", "MAZDA CX-5/Q191 MCX5MK1-1 26-11/a.jpg"), False),
        (("", "Q212", "AUDI A6", "AUDI A6/Q212/a.jpg"), False),
        (("Q181 MCX5MK1-1", "Q181 MCX5MK1-1 13-11", "MAZDA CX-5", "MAZDA CX-5/x/a.jpg"), True),
        (("Q206", "Q206", "MAZDA CX-5", "Other cars/Q206/a.jpg"), True),
        (("Q201", "Q201 TS 11-11", "VOLKSWAGEN T-CROSS", "Other cars/Q201 TS 11-11/a.jpg"), True),
        (("Q201", "Q201 NEW-1 11-11", "VOLKSWAGEN T-CROSS", "Other cars/Q201 NEW-1 11-11/a.jpg"), True),
        (("Q201", "Q201 TS 11-11", "MAZDA CX-5", "Other cars/Q201 TS 11-11/a.jpg"), False),
    ]:
        codes = {"TS": {"BMW 1 SERIES", "VOLKSWAGEN T-CROSS"}}
        check(f"same folder {args[:2]}", pdb.same_folder(*args, codes), want)


def database_checks(where):
    sheet = where / "boss sheet .xlsx"
    make_sheet(sheet, {
        9: {"B": "Nazwa aukcji:"},
        11: {"B": "KIA VENGA MK1 2012 - Hazard Switch 93790-1P900", "C": "24.99", "D": "50459", "E": "Q179 KVENGA-1 13-12"},
        12: {"I": "a car list on the side"},
        13: {"B": "KIA VENGA MK1 2012 - Seat Buckle", "C": "20.99", "E": "Q179 KVENGA-1 13-12"}})
    db = pdb.connect(where)
    check("first import", pdb.import_sheet(db, where, sheet), (2, 0))
    pdb.change_parts(db, [1], "part_name", " Hazard  Warning Switch ")
    check("import again keeps edits", pdb.import_sheet(db, where, sheet), (0, 2))
    name = lambda: db.execute("SELECT part_name FROM parts WHERE id = 1").fetchone()[0]  # noqa: E731
    check("edited, spaces tidied", name(), "Hazard Warning Switch")
    check("the sheet is kept", (where / "spreadsheets" / "boss sheet.xlsx").is_file(), True)
    check("a folder for the car", (where / "photos" / "KIA VENGA").is_dir(), True)

    pdb.undo(db, 1)
    check("undone", name(), "Hazard Switch")
    refused("undo twice", lambda: pdb.undo(db, 1))
    pdb.change_parts(db, [1], "notes", "a")
    older = db.execute("SELECT MAX(id) FROM changes").fetchone()[0]
    pdb.change_parts(db, [1], "notes", "b")
    refused("undo under a newer change", lambda: pdb.undo(db, older))
    refused("made-up use", lambda: pdb.change_parts(db, [1], "use_for", "whatever"))
    refused("a box that isn't editable", lambda: pdb.change_parts(db, [1], "id", "9"))
    refused("one bad row", lambda: pdb.change_parts(db, [2, 999], "use_for", "exam"))
    check("one bad row changes none", db.execute("SELECT use_for FROM parts WHERE id = 2").fetchone()[0], "not decided")

    from PIL import Image
    photo = where / "photos" / "KIA VENGA" / "Q179 KVENGA-1 13-12" / "switch" / "IMG_1.JPG"
    photo.parent.mkdir(parents=True)
    Image.new("RGB", (900, 600), "red").save(photo, "JPEG")
    (photo.parent / "._IMG_1.JPG").write_bytes(b"a Mac's hidden file")
    before = photo.read_bytes()
    check("photo found", pdb.find_photos(db, where), 1)
    check("found once", pdb.find_photos(db, where), 0)
    refused("no such part", lambda: pdb.match(db, 1, 999))
    pdb.match(db, 1, 2)
    refused("not needed while it is matched", lambda: pdb.label_photo(db, 1, "not needed"))
    pdb.match(db, 1, None)
    pdb.label_photo(db, 1, "not needed")
    check("photo untouched", photo.read_bytes(), before)
    all_ = pdb.everything(db)
    check("photo's folder", all_["photos"][0]["folder"], "Q179 KVENGA-1 13-12")
    check("part offered for the folder", all_["parts"][0]["photo_folders"], ["Q179 KVENGA-1 13-12"])
    match_checks(db, where)
    pdb.back_up(where)
    check("a day's backup", len(list((where / "backups").glob("*.db"))), 1)
    db.close()


def match_checks(db, where):
    from PIL import Image
    root = where / "photos"

    def jpeg(colour):
        out = io.BytesIO()
        Image.new("RGB", (60, 40), colour).save(out, "JPEG")
        return out.getvalue()

    save = lambda name, body: pdb.save_photo(db, where, name, body)  # noqa: E731
    check("upload", save("to upload/Q300 KVENGA-1 14-12/IMG_5.JPG", jpeg("blue")), "new")
    check("the car code picks the car", (root / "KIA VENGA" / "Q300 KVENGA-1 14-12" / "IMG_5.JPG").is_file(), True)
    check("same photo again", save("Q300 KVENGA-1 14-12/IMG_5.JPG", jpeg("blue")), "already here")
    check("other photo, same name", save("Q300 KVENGA-1 14-12/IMG_5.JPG", jpeg("green")), "new")
    check("both kept", (root / "KIA VENGA" / "Q300 KVENGA-1 14-12" / "IMG_5 (2).JPG").read_bytes(), jpeg("green"))
    check("first one untouched", (root / "KIA VENGA" / "Q300 KVENGA-1 14-12" / "IMG_5.JPG").read_bytes(), jpeg("blue"))
    save("Q301 FORD-1 14-12/IMG_9.JPG", jpeg("blue"))
    check("a car the sheet doesn't have", (root / "Other cars" / "Q301 FORD-1 14-12" / "IMG_9.JPG").is_file(), True)
    for bad in ("../x/a.jpg", "Q1/../../a.jpg", "/etc/a.jpg", "Q1/a.txt", "Q1/a.heic", "a.jpg", "Q1/.a.jpg", "Q1/" + "x" * 260 + ".jpg"):
        refused(f"upload {bad}", lambda: save(bad, b"x"))
    refused("an empty photo", lambda: save("Q1/a.jpg", b""))

    save("Q303 ODD \\ name /IMG_1.JPG", jpeg("red"))
    check("a folder's name is kept exactly", (root / "Other cars" / "Q303 ODD \\ name " / "IMG_1.JPG").is_file(), True)
    save("Q179/IMG_1.JPG", jpeg("pink"))
    check("only a Q number, one car has it", (root / "KIA VENGA" / "Q179" / "IMG_1.JPG").is_file(), True)
    check("nothing half-written is left", [p for p in root.rglob(".*") if p.suffix == ".part"], [])

    one, two = (r[0] for r in db.execute("SELECT id FROM photos WHERE folder LIKE 'Q300%' ORDER BY id"))
    get = lambda i: tuple(db.execute("SELECT part_id, is_main, label FROM photos WHERE id = ?", (i,)).fetchone())  # noqa: E731
    refused("main before it is matched", lambda: pdb.make_main(db, one))
    pdb.match(db, one, 1)
    check("first photo is the main one", get(one), (1, "yes", "useful"))
    check("a match gives back the part's photos", len(pdb.match(db, two, 1)), 2)
    check("second isn't", get(two), (1, "no", "useful"))
    pdb.make_main(db, two)
    check("main moved", (get(one)[1], get(two)[1]), ("no", "yes"))
    names = lambda: zipfile.ZipFile(io.BytesIO(pdb.main_photos_zip(db, where, "Q300 KVENGA-1 14-12"))).namelist()  # noqa: E731
    check("only main photos are in the zip", names(), ["IMG_5 (2).JPG"])
    pdb.match(db, two, None)
    check("taken off", get(two), (None, "no", "not looked"))
    check("the photo left stands in", names(), ["IMG_5.JPG"])
    check("and is saved as main", get(one)[1], "yes")
    pdb.match(db, two, 1)
    check("a later match doesn't take over", (get(one)[1], get(two)[1]), ("yes", "no"))
    latest = lambda: db.execute("SELECT MAX(batch) FROM changes WHERE undone = 0").fetchone()[0]  # noqa: E731
    pdb.match(db, one, 2)
    check("moved to another line", (get(one), get(two)), ((2, "yes", "useful"), (1, "yes", "useful")))
    pdb.undo(db, latest())
    check("one undo puts the whole press back", (get(one), get(two)), ((1, "yes", "useful"), (1, "no", "useful")))
    pdb.make_main(db, two)
    pdb.undo(db, latest())
    check("choosing a main photo is undone too", (get(one)[1], get(two)[1]), ("yes", "no"))
    refused("match to no such part", lambda: pdb.match(db, two, 999))
    for i in (one, two):
        pdb.match(db, i, None)
    refused("an empty zip", names)
    for i in (one, two):
        db.execute("DELETE FROM photos WHERE id = ?", (i,))
    db.commit()


def old_database_check(where):
    db = pdb.connect(where)
    pdb.match(db, 1, 2)
    db.execute("ALTER TABLE photos DROP COLUMN is_main")
    db.execute("ALTER TABLE changes DROP COLUMN batch")
    db.execute("ALTER TABLE parts DROP COLUMN suggested_photos")
    db.close()
    db = pdb.connect(where)
    check("an older database gets main photos", "is_main" in [r["name"] for r in db.execute("PRAGMA table_info(photos)")], True)
    check("and a photo matched before is its line's main one",
          db.execute("SELECT is_main FROM photos WHERE id = 1").fetchone()[0], "yes")
    check("and every line's suggestion is unanswered",
          [r[0] for r in db.execute("SELECT DISTINCT suggested_photos FROM parts")], ["not answered"])
    db.close()


def suggestion_checks(where):
    db = pdb.connect(where)
    with db:
        for n, number in enumerate(["12-34.5A", "12345", "", "777", "888", "999"], 1):
            db.execute("INSERT INTO parts (id, title, part_number, added_at) VALUES (?,?,?,'')", (n, f"Line {n}", number))
        for n in range(1, 13):
            db.execute("INSERT INTO photos (id, path, folder, sha256, added_at) VALUES (?,?,'Q1','','')", (n, f"car/Q1/{n}.jpg"))
    (where / "suggestions").mkdir()

    def write(folder, *lines):
        (where / "suggestions" / f"{folder}.json").write_text(json.dumps({"folder": folder, "by": "made up", "lines": [
            {"line": line, "title": "out of date", "main": f"car/Q1/{main}.jpg" if main else None, "number_differs": False,
             "photos": [f"car/Q1/{p}.jpg" for p in photos], "number_read": read, "confidence": sure}
            for line, main, photos, read, sure in lines]}))

    check("no suggestions yet", ps.suggestions(db, where), {"lines": [], "problems": []})
    write("Q1", (1, 2, [1, 2, 3], "12 345-a", "high"), (2, 4, [4, 5], "12345A", "high"), (3, 6, [6], "ABC1", "high"),
          (4, 7, [7], "777", "medium"), (5, None, [], "", ""))
    found = lambda: {s["line"]: s for s in ps.suggestions(db, where)["lines"]}  # noqa: E731
    order = [s["line"] for s in ps.suggestions(db, where)["lines"]]
    check("lines to look at closely come first", order, [2, 3, 4, 5, 1])
    check("spaces, dots and dashes don't matter", found()[1]["look_closer"], [])
    check("one letter less does", found()[2]["look_closer"], ["The number read off the photo is different"])
    check("no photo is the only thing said", found()[5]["look_closer"], ["No photo was found for this line"])
    pdb.change_parts(db, [2], "part_number", "12345A")
    check("the line as it is now is compared", found()[2]["look_closer"], [])

    get = lambda i: tuple(db.execute("SELECT part_id, is_main, label FROM photos WHERE id = ?", (i,)).fetchone())  # noqa: E731
    said = lambda i: db.execute("SELECT suggested_photos FROM parts WHERE id = ?", (i,)).fetchone()[0]  # noqa: E731
    free = (None, "no", "not looked")
    done = ps.answer(db, 1, "yes", [1, 2, 3], 2)
    check("yes matches them all", [get(i) for i in (1, 2, 3)], [(1, "no", "useful"), (1, "yes", "useful"), (1, "no", "useful")])
    check("yes is remembered", said(1), "yes")
    check("yes doesn't tick Checked", done["part"]["checked"], "no")
    check("yes is one entry in Changes", [c["id"] for c in pdb.everything(db)["changes"]][0], done["change"])
    refused("yes to a line with photos", lambda: ps.answer(db, 1, "yes", [8], 8))
    refused("no to a line with photos", lambda: ps.answer(db, 1, "no"))
    pdb.undo(db, done["change"])
    check("one undo takes a yes back", ([get(i) for i in (1, 2, 3)], said(1)), ([free] * 3, "not answered"))

    done = ps.answer(db, 1, "yes", [1, 3], 3)
    check("another main photo, and one left out", [get(i) for i in (1, 2, 3)], [(1, "no", "useful"), free, (1, "yes", "useful")])
    refused("a main photo that was left out", lambda: ps.answer(db, 2, "yes", [4], 5))

    pdb.match(db, 5, 6)
    refused("a photo already on another line", lambda: ps.answer(db, 2, "yes", [4, 5], 4))
    check("and nothing was changed", (get(4), get(5), said(2)), (free, (6, "yes", "useful"), "not answered"))
    ps.answer(db, 2, "yes", [4], 4)
    check("the rest can still be matched", (get(4), get(5)[0]), ((2, "yes", "useful"), 6))
    pdb.label_photo(db, 6, "not needed")
    refused("a photo marked not needed", lambda: ps.answer(db, 3, "yes", [6], 6))

    no = ps.answer(db, 4, "no")
    check("no matches nothing", (get(7), said(4)), (free, "no"))
    pdb.undo(db, no["change"])
    check("a no is undone", said(4), "not answered")
    ps.answer(db, 4, "no")
    refused("no twice", lambda: ps.answer(db, 4, "no"))
    refused("yes with no photos", lambda: ps.answer(db, 5, "yes"))
    check("isn't saved as a no", said(5), "not answered")
    refused("a made-up answer", lambda: ps.answer(db, 5, "maybe"))
    ps.answer(db, 5, "no photo found")
    check("a no to a line with no photo is told apart", said(5), "no photo found")
    refused("no such line", lambda: ps.answer(db, 99, "yes", [8], 8))

    write("Q2", (6, 8, [8], "999", "high"), (4, 9, [9], "777", "high"), (99, 10, [10], "", "high"))
    (where / "suggestions" / "Q3.json").write_text("{half a fi")
    later = ps.suggestions(db, where)
    check("a later file shows up", found()[6]["photos"], [8])
    check("the answers already given are kept", (said(1), said(2), said(4)), ("yes", "yes", "no"))
    check("a line in two files is asked about once", (found()[4]["photos"], found()[4]["main"]), ([7, 9], 7))
    write("Q2", (6, 8, [8], "999", "high"), (4, 9, [9], "999", "high"), (5, 10, [10], "888", "high"))
    check("a different number in either file is shown", (found()[4]["number_read"], found()[4]["look_closer"][0]),
          ("777 / 999", "The number read off the photo is different"))
    check("the file that found no photo doesn't count", (found()[5]["look_closer"], found()[5]["folder"]), ([], "Q2"))
    (where / "suggestions" / "Q4.json").write_text('{"folder": "Q4", "lines": [{"line": 6, "main": ["a"], "photos": []}]}')
    check("a main photo laid out wrongly doesn't stop the page", found()[6]["photos"], [8])
    check("what can't be used is said", later["problems"],
          ["Q2.json names 1 lines or photos that aren't in the database", "Q3.json can't be read"])
    db.close()


def server_checks(where):
    srv = sd.server(where, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    def call(path, body=None, headers=None):
        req = urllib.request.Request(base + path, json.dumps(body).encode() if body is not None else None, headers or {})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    own = {"X-BEAR": "1"}
    check("page", call("/")[0], 200)
    check("data", len(json.loads(call("/api/data")[1])["parts"]), 2)
    edit = {"ids": [1], "field": "use_for", "value": "testing"}
    check("another site can't change it", call("/api/change", edit)[0], 403)
    check("the page can", call("/api/change", edit, own)[0], 200)
    check("a refused change", call("/api/change", {**edit, "value": "x"}, own)[0], 400)
    check("nonsense", call("/api/change", {}, own)[0], 400)
    call("/api/change", {**edit, "field": "notes", "value": "=1+1"}, own)
    sheet = call("/api/parts.csv")[1].decode("utf-8-sig")
    check("change is in the download", "testing" in sheet, True)
    check("no live formula in the download", ",'=1+1," in sheet, True)
    check("small photo", call("/api/photo?id=1")[1][:2], b"\xff\xd8")
    from PIL import Image
    width = lambda q: Image.open(io.BytesIO(call("/api/photo?" + q)[1])).width  # noqa: E731
    check("a small photo, and the full one", (width("id=1"), width("big=1&id=1")), (360, 900))
    for page in ("/", "/match.js", "/suggestions.js"):
        check(f"{page} asks for the full photo the way the server reads it", b"?big&" in call(page)[1], False)
    check("no such photo", call("/api/photo?id=../x")[0], 404)
    check("match.js", call("/match.js")[0], 200)
    check("suggestions.js", call("/suggestions.js")[0], 200)
    check("suggestions are in the data", json.loads(call("/api/data")[1])["suggestions"], {"lines": [], "problems": []})
    no = {"line": 1, "answer": "no", "photos": [], "main": None}
    check("an answer needs the page", call("/api/suggestion", no)[0], 403)
    said = json.loads(call("/api/suggestion", no, own)[1])
    check("an answer over the page", said["part"]["suggested_photos"], "no")
    check("undone over the page", call("/api/undo", {"id": said["change"]}, own)[0], 200)
    for old in (where / "backups").iterdir():
        old.unlink()

    def upload(n):
        req = urllib.request.Request(base + "/api/upload", b"photo %d" % n, {**own, "X-Photo-Name": f"Q400/{n}.jpg"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())["result"]

    with ThreadPoolExecutor(8) as pool:
        check("photos uploaded at once, before the day's backup", list(pool.map(upload, range(40))), ["new"] * 40)
    match = lambda body: json.loads(call("/api/match", body, own)[1])["photos"][0]["part_id"]  # noqa: E731
    check("match over the page", match({"photo": 1, "part": 1}), 1)
    check("zip over the page", call("/api/main-photos.zip?folder=Q179%20KVENGA-1%2013-12")[1][:2], b"PK")
    check("no zip for an unknown folder", call("/api/main-photos.zip?folder=x")[0], 400)
    up = urllib.request.Request(base + "/api/upload", b"photo", {**own, "X-Photo-Name": "Q302%20%C5%81/a.jpg"})
    check("upload over the page", json.loads(urllib.request.urlopen(up, timeout=10).read()), {"result": "new"})
    check("upload needs the page", call("/api/upload", {}, {"X-Photo-Name": "Q1/a.jpg"})[0], 403)
    srv.shutdown()
    srv.server_close()


def main():
    title_checks()
    with tempfile.TemporaryDirectory() as d:
        database_checks(Path(d))
        old_database_check(Path(d))
        server_checks(Path(d))
    with tempfile.TemporaryDirectory() as d:
        suggestion_checks(Path(d))
    if FAILS:
        print("\n".join(FAILS))
        sys.exit(1)
    print("parts database: all checks passed")


if __name__ == "__main__":
    main()
