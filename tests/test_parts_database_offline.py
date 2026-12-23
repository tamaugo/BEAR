#!/usr/bin/env python3
"""Offline tests for the parts database: reading a listing sheet, changes and undo, photos, the AI's photo
suggestions, checking each line, backups, the page's server.

usage: python3 tests/test_parts_database_offline.py
"""
import io, json, os, random, shutil, subprocess, sys, tempfile, threading, urllib.error, urllib.request, zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "parts_database"))
import check_lines as cl  # noqa: E402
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


def line_checks(where):
    db = pdb.connect(where)
    with db:
        for n in range(1, 5):
            db.execute("INSERT INTO parts (id, title, part_name, part_number, price, added_at) VALUES (?,?,'Switch','12345','24.99','')",
                       (n, f"FORD FOCUS - Switch 12345 #{n}"))
            db.execute("INSERT INTO photos (id, path, folder, sha256, added_at) VALUES (?,?,'Q1','','')", (n, f"car/Q1/{n}.jpg"))
    for n in (1, 2, 3):
        pdb.match(db, n, n)
    line = lambda i: dict(db.execute("SELECT * FROM parts WHERE id = ?", (i,)).fetchone())  # noqa: E731
    boxes = lambda i: tuple(line(i)[f] for f in ("checked", "part_name", "part_number", "price", "number_on_photo", "notes"))  # noqa: E731
    right = {"part_name": "Switch", "part_number": "12345", "price": "24.99", "number_on_photo": "readable", "notes": ""}
    untouched = ("no", "Switch", "12345", "24.99", "not looked", "")

    def say(i, said="yes", main=None, seen=None, **typed):
        return cl.answer(db, i, said, {**right, **typed}, {**line(i), "main": main or i, **(seen or {})})

    nothing = {"id": None, "row_id": None, "passed": []}
    check("nothing to undo yet", cl.last(db), nothing)
    for label, typed in {
        "no answer about the number": {"number_on_photo": "not looked"}, "a made-up answer about it": {"number_on_photo": "maybe"},
        "a readable number left out": {"part_number": " "}, "no name": {"part_name": " "}, "no price": {"price": ""},
        "a price with a comma": {"price": "24,99"}, "a price of nothing": {"price": "0.00"}, "a price that isn't one": {"price": "nan"}}.items():
        refused(f"checked with {label}", lambda: say(1, **typed))
        check(f"{label} changes nothing", boxes(1), untouched)
    refused("a made-up answer", lambda: say(1, "no"))
    refused("a line with no photo", lambda: cl.answer(db, 4, "yes", right, {**line(4), "main": None}))
    refused("a line changed since the page was loaded", lambda: say(1, seen={"price": "19.99"}))
    refused("another main photo since the page was loaded", lambda: say(1, main=2))
    check("and none of it was saved", (boxes(1), cl.last(db)), (untouched, nothing))
    check("a price", [pdb.price(x) for x in ("24.99", "£1,299.99", " 24 ")], ["24.99", "1299.99", "24.00"])

    done = say(1)
    check("confirmed as it was", boxes(1), ("yes", "Switch", "12345", "24.99", "readable", ""))
    check("only that line", [boxes(i) for i in (2, 3, 4)], [untouched] * 3)
    refused("the same answer twice", lambda: say(1))
    fixed = say(2, part_name=" Window  Switch ", part_number="", price="£29.99", number_on_photo="no number", notes="worn")
    check("corrected", boxes(2), ("yes", "Window Switch", "", "29.99", "no number", "worn"))
    check("the title stays as it was", line(2)["title"], "FORD FOCUS - Switch 12345 #2")
    shown = lambda: {p["id"]: p for p in pdb.everything(db)["parts"]}  # noqa: E731
    sheet_had = {"part_name": "Switch", "part_number": "12345", "price": "24.99"}
    check("what the sheet had is kept", shown()[2]["original"], sheet_had)
    check("and comes back with the answer, so the page never shows the correction as the original", fixed["part"]["original"], sheet_had)
    newest = pdb.everything(db)["changes"][0]
    check("a correction is one entry in Changes", (newest["field"], [c["field"] for c in newest["also"]]),
          ("checked", ["number_on_photo", "notes", "part_name", "part_number", "price"]))
    say(3, "skipped", part_name="Not sure", price="rubbish", number_on_photo="hard to read", notes="two parts?")
    check("a skip isn't checked, and leaves the answer alone", boxes(3), ("skipped", "Switch", "12345", "24.99", "hard to read", "two parts?"))
    check("progress after a reload", [shown()[i]["checked"] for i in (1, 2, 3, 4)], ["yes", "yes", "skipped", "no"])

    check("the last answer is the one to undo", cl.last(db)["row_id"], 3)
    pdb.undo(db, cl.last(db)["id"])
    check("a skip is undone", boxes(3), untouched)
    check("then the one before", cl.last(db), fixed["last_check"])
    pdb.change_parts(db, [1], "notes", "typed in the Parts tab")
    check("an edit in the Parts tab isn't the last answer", cl.last(db), fixed["last_check"])
    pdb.undo(db, cl.last(db)["id"])
    check("one undo takes a whole correction back", boxes(2), untouched)
    check("back to the first answer", cl.last(db), done["last_check"])
    say(1, price="34.99", notes="typed in the Parts tab")
    check("a checked line can be corrected", boxes(1)[:4], ("yes", "Switch", "12345", "34.99"))
    pdb.undo(db, cl.last(db)["id"])
    check("undoing that leaves it checked", (boxes(1)[:4], cl.last(db)), (("yes", "Switch", "12345", "24.99"), done["last_check"]))
    say(3, "skipped")
    say(3)
    check("a skipped line can be checked later", boxes(3)[0], "yes")
    ps.answer(db, 4, "yes", [4], 4)
    check("a yes to photos isn't the last answer, and doesn't check the line", (cl.last(db)["row_id"], boxes(4)), (3, untouched))

    latest = lambda: db.execute("SELECT MAX(batch) FROM changes WHERE undone = 0").fetchone()[0]  # noqa: E731
    with db:
        db.execute("INSERT INTO photos (id, path, folder, sha256, added_at) VALUES (9,'car/Q1/9.jpg','Q1','','')")
    pdb.match(db, 9, 1)
    check("another photo added leaves it checked", boxes(1)[0], "yes")
    pdb.make_main(db, 9)
    check("another main photo has to be checked again", (boxes(1)[0], boxes(1)[4]), ("no", "not looked"))
    pdb.undo(db, latest())
    check("undoing that puts the check back with its photo", (boxes(1)[0], boxes(1)[4]), ("yes", "readable"))
    pdb.match(db, 3, None)
    check("a line whose photo was taken off isn't checked", boxes(3)[0], "no")
    pdb.undo(db, latest())
    check("until it is put back", boxes(3)[0], "yes")
    first_match = db.execute("SELECT MIN(id) FROM changes WHERE kind = 'photos' AND row_id = 3").fetchone()[0]
    pdb.undo(db, first_match)
    check("undoing an old match unchecks the line too", boxes(3)[0], "no")
    db.close()


def undo_check_checks(where):
    """Undo with a skip, a check and another main photo in every order: a check never ends up on a photo nobody checked."""
    db = pdb.connect(where)
    with db:
        for n in range(1, 7):
            db.execute("INSERT INTO parts (id, title, part_name, part_number, price, added_at) VALUES (?,'T','Switch','12345','24.99','')", (n,))
            for photo in (n * 10, n * 10 + 1):
                db.execute("INSERT INTO photos (id, path, folder, sha256, added_at) VALUES (?,?,'Q1','','')", (photo, f"car/Q1/{photo}.jpg"))
    for n in range(1, 7):
        pdb.match(db, n * 10, n)
        pdb.match(db, n * 10 + 1, n)
    line = lambda i: dict(db.execute("SELECT * FROM parts WHERE id = ?", (i,)).fetchone())  # noqa: E731
    main = lambda i: pdb.main_photos(db)[i]  # noqa: E731
    state = lambda i: (line(i)["checked"], line(i)["number_on_photo"], main(i) - i * 10)  # noqa: E731
    undo_last = lambda: pdb.undo(db, cl.last(db)["id"])  # noqa: E731
    newest = lambda: db.execute("SELECT MAX(batch) FROM changes WHERE undone = 0").fetchone()[0]  # noqa: E731

    def say(i, said, number):
        cl.answer(db, i, said, {"part_name": "Switch", "part_number": "12345", "price": "24.99", "number_on_photo": number, "notes": ""},
                  {**line(i), "main": main(i)})

    say(1, "skipped", "hard to read")
    say(1, "yes", "readable")
    undo_last()
    check("undoing a check brings the skip back", state(1), ("skipped", "hard to read", 0))
    undo_last()
    check("and the skip can be undone too", state(1), ("no", "not looked", 0))

    say(2, "yes", "readable")
    say(2, "skipped", "readable")
    skip = cl.last(db)["id"]
    pdb.make_main(db, 21)
    check("a skipped line with another main photo is asked about the number again", state(2), ("skipped", "not looked", 1))
    refused("undoing a skip onto another main photo", lambda: pdb.undo(db, skip))
    check("and nothing was changed", state(2), ("skipped", "not looked", 1))
    pdb.undo(db, newest())
    check("undoing the main photo brings the answer back", state(2), ("skipped", "readable", 0))
    undo_last()
    check("then the skip can be undone", state(2), ("yes", "readable", 0))

    say(3, "yes", "readable")
    pdb.change_parts(db, [3], "checked", "no")
    untick = db.execute("SELECT MAX(id) FROM changes").fetchone()[0]
    pdb.make_main(db, 31)
    refused("undoing an untick onto another main photo", lambda: pdb.undo(db, untick))
    check("the line stays unchecked", state(3), ("no", "not looked", 1))
    pdb.make_main(db, 30)
    refused("undoing it once the answer about the number is gone", lambda: pdb.undo(db, untick))

    say(4, "yes", "readable")
    pdb.make_main(db, 41)
    check("a checked line with another main photo", state(4), ("no", "not looked", 1))
    changed = newest()
    pdb.change_parts(db, [4], "price", "19.99")
    pdb.undo(db, changed)
    check("the main photo and the check come back together, and a new price stays", (state(4), line(4)["price"]), (("yes", "readable", 0), "19.99"))
    say(4, "skipped", "hard to read")
    pdb.match(db, 40, None)
    check("a skipped line whose main photo was taken off", state(4), ("skipped", "not looked", 1))

    pdb.make_main(db, 51)
    changed = newest()
    pdb.change_parts(db, [5], "number_on_photo", "readable")
    pdb.undo(db, changed)
    check("an answer about the photo that undo takes away goes with it", state(5), ("no", "not looked", 0))
    pdb.change_parts(db, [6], "number_on_photo", "readable")
    pdb.change_parts(db, [6], "number_on_photo", "not looked")
    cleared = db.execute("SELECT MAX(id) FROM changes").fetchone()[0]
    pdb.make_main(db, 61)
    refused("undo bringing back an answer about another main photo", lambda: pdb.undo(db, cleared))
    db.close()


def parts_tab_checks(where):
    """What the Parts tab can do to a line: clear a tick but not make one, keep the tick when something is changed, and say
    whether a number can be read only once the line has a photo. A change to several lines is undone in one go."""
    db = pdb.connect(where)
    with db:
        for n in range(1, 7):
            db.execute("INSERT INTO parts (id, title, part_name, part_number, price, added_at) VALUES (?,'T','Switch','12345','24.99','')", (n,))
            db.execute("INSERT INTO photos (id, path, folder, sha256, added_at) VALUES (?,?,'Q1','','')", (n * 10, f"car/Q1/{n}.jpg"))
    for n in range(1, 5):
        pdb.match(db, n * 10, n)
    line = lambda i: dict(db.execute("SELECT * FROM parts WHERE id = ?", (i,)).fetchone())  # noqa: E731
    state = lambda i: tuple(line(i)[f] for f in ("checked", "number_on_photo", "price"))  # noqa: E731
    count = lambda: db.execute("SELECT COUNT(*) FROM changes").fetchone()[0]  # noqa: E731
    newest = lambda: db.execute("SELECT MAX(COALESCE(batch, id)) FROM changes WHERE undone = 0").fetchone()[0]  # noqa: E731

    def say(i, said="yes"):
        cl.answer(db, i, said, {**line(i), "number_on_photo": "readable"}, {**line(i), "main": pdb.main_photos(db)[i]})

    before = count()
    for ids in ([1], [1, 2, 3], []):
        for value in ("yes", "skipped", " yes ", "Yes", None, True):
            refused(f"marking {ids} {value!r} from the Parts tab", lambda: pdb.change_parts(db, ids, "checked", value))
    for ids in ([5], [1, 5, 6]):
        for value in ("readable", "hard to read", "no number", " readable "):
            refused(f"{value!r} for {ids}, with no photo", lambda: pdb.change_parts(db, ids, "number_on_photo", value))
    check("none of them changed anything", count(), before)

    for i in (1, 2, 3):
        say(i)
    last = cl.last(db)
    for box, value in (("part_name", "Knob"), ("part_number", "99999"), ("price", "29.99"), ("number_on_photo", "hard to read"), ("notes", "x")):
        pdb.change_parts(db, [1], box, value)
        check(f"a new {box} keeps the tick", (line(1)["checked"], line(1)[box]), ("yes", value))
        check("and isn't the last answer", cl.last(db)["passed"] + [cl.last(db)["row_id"]], [3])
        pdb.undo(db, newest())
        check("undoing it keeps the tick too", state(1), ("yes", "readable", "24.99"))

    pdb.change_parts(db, [4, 1, 2, 3], "number_on_photo", "hard to read")
    check("a change to several lines clears no tick", [state(i)[:2] for i in (1, 2, 3, 4)], [("yes", "hard to read")] * 3 + [("no", "hard to read")])
    entry = pdb.everything(db)["changes"][0]
    check("it is one entry in Changes, which says how many", (entry["row_id"], entry["more"], entry["also"]), (4, 3, []))
    check("and isn't taken for an answer", cl.last(db)["row_id"] != 4 and 4 not in cl.last(db)["passed"], True)
    pdb.undo(db, entry["id"])
    check("one undo puts every line back", [state(i)[:2] for i in (1, 2, 3, 4)], [("yes", "readable")] * 3 + [("no", "not looked")])
    check("and the last answer can be undone again", cl.last(db), last)
    pdb.change_parts(db, [1, 4], "number_on_photo", "readable")
    check("only one line really changed", (cl.last(db), state(4)[1]), (last, "readable"))

    pdb.change_parts(db, [1, 2, 3], "checked", "no")
    check("ticks can be cleared together", [state(i)[0] for i in (1, 2, 3)], ["no"] * 3)
    check("Undo in Check parts says which lines it passes over", cl.last(db), {"id": None, "row_id": None, "passed": [3, 2, 1]})
    pdb.undo(db, newest())
    check("one undo brings them all back", [state(i) for i in (1, 2, 3)], [("yes", "readable", "24.99")] * 3)

    # A checked line can't be left with half an answer, and one refused line refuses a change to several.
    before = count()
    for ids, box, value in (([1], "price", ""), ([1], "price", "24,99"), ([1], "price", "0"), ([1], "part_name", " "), ([1], "part_number", ""),
                            ([1], "number_on_photo", "not looked"), ([4, 1], "price", "abc"), ([4, 1], "part_name", "")):
        refused(f"{box} {value!r} on checked line in {ids}", lambda: pdb.change_parts(db, ids, box, value))
    check("nothing was changed", (count(), state(1)), (before, ("yes", "readable", "24.99")))
    check("a price is tidied on a checked line", (pdb.change_parts(db, [1], "price", "£1,029.5"), state(1)[2]), ("1029.50", "1029.50"))
    pdb.undo(db, newest())
    pdb.change_parts(db, [1], "number_on_photo", "no number")
    check("no number needs no part number", pdb.change_parts(db, [1], "part_number", " "), "")
    refused("undo leaving a readable number with no part number", lambda: pdb.undo(db, newest() - 1))
    pdb.undo(db, newest())
    pdb.undo(db, newest())
    check("undone in order", (state(1), line(1)["part_number"]), (("yes", "readable", "24.99"), "12345"))
    check("a line not checked can be left blank", (pdb.change_parts(db, [4], "price", " "), state(4)[2]), ("", ""))
    pdb.undo(db, newest())

    # One line that can't be put back doesn't stop the others.
    first = db.execute("SELECT MIN(id) FROM changes WHERE kind = 'photos' AND row_id = 20").fetchone()[0]
    pdb.change_parts(db, [2, 1, 3], "number_on_photo", "hard to read")
    many = newest()
    pdb.undo(db, first)
    check("undoing an old match takes one line's answer away", state(2)[:2], ("no", "not looked"))
    check("undoing the change to several names the line it can't", pdb.undo(db, many), ["Switch"])
    check("and puts the others back", [state(i)[:2] for i in (1, 2, 3)], [("yes", "readable"), ("no", "not looked"), ("yes", "readable")])
    shown = {c["id"]: c for c in pdb.everything(db)["changes"]}
    check("the one left is on its own in Changes", (shown[many]["undone"], shown[many]["more"]), (0, 0))
    check("beside the others, which are undone", [(c["undone"], c["more"]) for i, c in shown.items() if many < i < many + 3], [(1, 1)])
    refused("the one left, on its own", lambda: pdb.undo(db, many))
    pdb.match(db, 20, 2)
    pdb.change_parts(db, [1, 3], "number_on_photo", "hard to read")
    many = newest()
    for i in (1, 3):
        pdb.change_parts(db, [i], "number_on_photo", "no number")
    before = count()
    refused("a change to several when none can be put back", lambda: pdb.undo(db, many))
    check("nothing was changed by that", count(), before)
    for _ in range(3):
        pdb.undo(db, newest())
    check("newest first, they all can be", [state(i)[1] for i in (1, 3)], ["readable"] * 2)

    first = db.execute("SELECT MIN(id) FROM changes WHERE kind = 'photos' AND row_id = 40").fetchone()[0]
    say(4)
    pdb.undo(db, first)
    check("a check and a number answer go with the only photo", state(4), ("no", "not looked", "24.99"))
    db.close()


def undo_order_checks(where):
    """Checks undone around other changes: no line stays checked on a main photo nobody checked, or without an answer about
    its number, and the Undo button never gets stuck."""
    db = pdb.connect(where)
    with db:
        for n in range(1, 9):
            db.execute("INSERT INTO parts (id, title, part_name, part_number, price, added_at) VALUES (?,'T','Switch','12345','24.99','')", (n,))
            for photo in (n * 10, n * 10 + 1):
                db.execute("INSERT INTO photos (id, path, folder, sha256, added_at) VALUES (?,?,'Q1','','')", (photo, f"car/Q1/{photo}.jpg"))
    for n in range(1, 9):
        pdb.match(db, n * 10, n)
        pdb.match(db, n * 10 + 1, n)
    start = db.execute("SELECT MAX(id) FROM changes").fetchone()[0]
    line = lambda i: dict(db.execute("SELECT * FROM parts WHERE id = ?", (i,)).fetchone())  # noqa: E731
    boxes = lambda i: tuple(line(i)[f] for f in ("checked", "number_on_photo", "price"))  # noqa: E731

    def say(i, said, number, **typed):
        """Returns the id of the press, as the Changes tab has it."""
        part = line(i)
        cl.answer(db, i, said, {**{f: part[f] for f in ("part_name", "part_number", "price", "notes")}, "number_on_photo": number, **typed},
                  {**part, "main": pdb.main_photos(db)[i]})
        return db.execute("SELECT MAX(batch) FROM changes").fetchone()[0]

    say(1, "skipped", "hard to read")
    say(1, "skipped", "readable")
    say(1, "yes", "readable")
    refused("undoing a number answer under a check", lambda: pdb.undo(db, db.execute(
        "SELECT MIN(id) FROM changes WHERE row_id = 1 AND kind = 'parts'").fetchone()[0]))
    check("keeps what was confirmed", boxes(1), ("yes", "readable", "24.99"))
    skip = say(3, "skipped", "readable")
    pdb.change_parts(db, [3], "part_name", "Another Name")
    pdb.undo(db, skip)
    check("a later edit doesn't stop an undo", (boxes(3), line(3)["part_name"]), (("no", "not looked", "24.99"), "Another Name"))

    # Undo after answers that no longer apply.
    four = say(4, "yes", "readable")
    one = say(5, "yes", "readable")
    say(5, "skipped", "readable")
    say(5, "yes", "readable")
    refused("undoing the first of two checks under the second", lambda: pdb.undo(db, one))
    for want in (5, 5, 5, 4):
        check("Undo goes back one answer at a time", (cl.last(db)["row_id"], cl.last(db)["passed"]), (want, []))
        pdb.undo(db, cl.last(db)["id"])
    four, six = say(4, "yes", "readable"), say(6, "yes", "readable")
    before = [tuple(r) for r in db.execute("SELECT * FROM changes")]
    pdb.make_main(db, 61)
    other = db.execute("SELECT MAX(batch) FROM changes").fetchone()[0]
    check("an answer that no longer applies is passed over, and named", cl.last(db), {"id": four, "row_id": 4, "passed": [6]})
    check("looking for it changes nothing", [tuple(r) for r in db.execute("SELECT * FROM changes WHERE id < ?", (other,))], before)
    pdb.undo(db, other)
    check("it can be undone again once the newer change is", cl.last(db), {"id": six, "row_id": 6, "passed": []})
    with db:
        db.execute("UPDATE changes SET undone = 1 WHERE id > ? AND id < ?", (start, six))
    pdb.make_main(db, 61)
    check("when none can be undone, it says which was last", cl.last(db), {"id": None, "row_id": None, "passed": [6]})

    # Many presses in any order.
    chance, confirmed, undone = random.Random(218), set(), 0
    main = lambda i: pdb.main_photos(db).get(i)  # noqa: E731
    for _ in range(500):
        i, do = chance.choice((7, 8)), chance.choice(("yes", "skipped", "edit", "edit both", "clear", "main", "off", "undo", "undo", "last"))
        box = chance.choice((("price", "19.99"), ("price", "24.99"), ("number_on_photo", "readable"), ("number_on_photo", "hard to read")))
        try:
            if do in ("yes", "skipped") and main(i):
                say(i, do, chance.choice(("readable", "hard to read", "no number")), price=chance.choice(("19.99", "24.99")))
                if do == "yes":
                    confirmed.add((i, main(i)))
            elif do == "edit":
                pdb.change_parts(db, [i], *box)
            elif do == "edit both":
                pdb.change_parts(db, [7, 8], *box)
            elif do == "clear":
                pdb.change_parts(db, [i], "checked", "no")
            elif do == "main":
                photo = i * 10 + chance.choice((0, 1))
                pdb.match(db, photo, i)
                pdb.make_main(db, photo)
            elif do == "off":
                pdb.match(db, i * 10 + chance.choice((0, 1)), None)
            elif do == "undo":
                ids = [r[0] for r in db.execute("SELECT id FROM changes WHERE undone = 0 AND (batch IS NULL OR batch = id) AND id > ?", (other,))]
                if ids:
                    pdb.undo(db, chance.choice(ids[-8:]))
                    undone += 1
        except pdb.Problem:
            pass
        if do == "last" and cl.last(db)["id"]:
            pdb.undo(db, cl.last(db)["id"])      # raises, and fails the test, if Undo offers something it can't do
        for n in (7, 8):
            checked, number, _ = boxes(n)
            if checked == "yes" and ((n, main(n)) not in confirmed or number == "not looked"):
                FAILS.append(f"FAIL after {do}: line {n} is checked on photo {main(n)} ({number}), which nobody confirmed")
                return db.close()
            if number != "not looked" and main(n) is None:
                FAILS.append(f"FAIL after {do}: line {n} has a number answer and no photo")
                return db.close()
    check("plenty were undone", undone > 20, True)
    db.close()


# Runs check.js with just enough of a page around it to press its buttons. Prints what the page showed, as JSON.
PAGE = r"""
const fs = require('fs'), vm = require('vm'), boxes = {}, photo = { id: 10, part_id: 1, is_main: 'yes', folder: 'Q1', path: 'car/Q1/1.jpg' };
const box = () => ({ textContent: '', value: '', hidden: false, disabled: false, dataset: {}, style: {}, options: [], attrs: {}, clientWidth: 9, clientHeight: 9,
  firstChild: { textContent: '' }, classList: { toggle() {} }, setAttribute(k, v) { this.attrs[k] = v; }, blur() {}, addEventListener() {},
  replaceChildren(...kids) { this.kids = kids; }, get firstElementChild() { return this.kids?.[0]; }, querySelector() { return null; } });
const part = { id: 1, title: 'T', part_name: 'Switch', part_number: '12345', price: '24.99', number_on_photo: 'not looked', notes: '',
  checked: 'no', photo_folders: [], original: {}, sheet: 'S', sheet_row: 5 };
const kept = {}, sent = [];
const page = vm.createContext({ console, Image: function () {}, D: { parts: [part], photos: [photo], last_check: { id: null, passed: [] } },
  $: id => boxes[id] ??= box(), el: (tag, props) => Object.assign(box(), { isConnected: true }, props), totals() {}, load() {},
  problem() {}, mainPhotos: () => ({ 1: photo }), copyNumber: () => '', photoName: () => '1.jpg', photoById: () => photo,
  folderMenu() {}, drawThumbs() {}, tabKeys() {}, percent: () => '', roundFrom: () => [], firstThree: () => '',
  localStorage: { getItem: k => kept[k] ?? null, setItem(k, v) { kept[k] = v; } }, document: { addEventListener() {} }, window: { addEventListener() {} },
  post: async (url, body) => { sent.push(body); return { part: { ...part, ...body.typed, checked: body.answer, original: { price: '24.99' } }, last_check: { id: 1, passed: [] } }; } });
vm.runInContext(fs.readFileSync(process.argv[2], 'utf8') + ';this.run = { startCheck, drawCheck, type, saveCheck };', page);
const press = id => { const b = page.$(id); if (!b.disabled) b.onclick({ currentTarget: b }); }, said = {};
(async () => {
  page.run.startCheck();
  page.run.drawCheck();
  for (const id of ['#c-readable', '#c-hard', '#c-nonumber']) press(id);
  said.before_photo = page.$('#c-readable').attrs['aria-pressed'] || page.$('#c-hard').attrs['aria-pressed'] || page.$('#c-nonumber').attrs['aria-pressed'];
  page.$('#c-view').firstElementChild.onload();
  press('#c-readable');
  said.after_photo = page.$('#c-readable').attrs['aria-pressed'];
  page.run.type('price', '29.99');
  await page.run.saveCheck('yes');
  said.sent = sent.map(b => [b.answer, b.typed.price, b.typed.number_on_photo]);
  page.run.drawCheck();
  said.original = page.$('#c-was-price').textContent;
  said.answer = page.$('#c-price').value;
  console.log(JSON.stringify(said));
})();
"""


def page_checks(where):
    """What check.js does on the page. Needs Node.js, which GitHub has; the server doesn't, so it is left out there."""
    node = shutil.which("node")
    if not node:
        if os.environ.get("GITHUB_ACTIONS"):
            FAILS.append("FAIL the page's own checks need Node.js")
        return
    (where / "page.js").write_text(PAGE)
    r = subprocess.run([node, str(where / "page.js"), str(ROOT / "parts_database" / "check.js")], capture_output=True, text=True, timeout=60)
    if r.returncode or not r.stdout:
        FAILS.append(f"FAIL check.js on a page: {r.stderr[-600:]}")
        return
    said = json.loads(r.stdout)
    check("nobody can say whether the number can be read before the photo is shown", said["before_photo"], False)
    check("they can once it is", said["after_photo"], True)
    check("what was saved", said["sent"], [["yes", "29.99", "readable"]])
    check("after a correction the page still shows the sheet's price as the original", (said["original"], said["answer"]), ("£24.99", "29.99"))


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
    check("the page can, and hears what was saved", call("/api/change", {**edit, "value": " testing "}, own), (200, b'{"value": "testing"}'))
    check("a refused change", call("/api/change", {**edit, "value": "x"}, own)[0], 400)
    check("nonsense", call("/api/change", {}, own)[0], 400)
    for ids in ([1], [1, 2]):
        check("a tick from the Parts tab", call("/api/change", {"ids": ids, "field": "checked", "value": "yes"}, own)[0], 400)
        check("clearing one", call("/api/change", {"ids": ids, "field": "checked", "value": "no"}, own)[0], 200)
    check("no line was ticked", {p["checked"] for p in json.loads(call("/api/data")[1])["parts"]}, {"no"})
    call("/api/change", {**edit, "field": "notes", "value": "=1+1"}, own)
    sheet = call("/api/parts.csv")[1].decode("utf-8-sig")
    check("change is in the download", "testing" in sheet, True)
    check("no live formula in the download", ",'=1+1," in sheet, True)
    main = [p["id"] for p in json.loads(call("/api/data")[1])["photos"] if p["part_id"] == 2 and p["is_main"] == "yes"][0]
    part = next(p for p in json.loads(call("/api/data")[1])["parts"] if p["id"] == 2)
    body = {"line": 2, "answer": "skipped", "typed": {"notes": "blurred", "number_on_photo": "hard to read"}, "seen": {**part, "main": main}}
    check("checking a line needs the page", call("/api/check", body)[0], 403)
    for bad in ({**body, "typed": {}}, {**body, "seen": None}, {"line": 2}):
        check("a check that isn't whole", call("/api/check", bad, own)[0], 400)
    said = json.loads(call("/api/check", body, own)[1])
    check("skipped over the page", (said["part"]["checked"], said["part"]["notes"]), ("skipped", "blurred"))
    check("a page loaded before that is refused", call("/api/check", body, own)[0], 400)
    check("what to undo is in the data", json.loads(call("/api/data")[1])["last_check"], said["last_check"])
    check("the check is undone over the page", call("/api/undo", {"id": said["last_check"]["id"]}, own)[0], 200)
    check("small photo", call("/api/photo?id=1")[1][:2], b"\xff\xd8")
    from PIL import Image
    width = lambda q: Image.open(io.BytesIO(call("/api/photo?" + q)[1])).width  # noqa: E731
    check("a small photo, and the full one", (width("id=1"), width("big=1&id=1"), width("full=1&id=1")), (360, 900, 900))
    for page in ("/", "/match.js", "/suggestions.js", "/check.js"):
        check(f"{page} asks for the full photo the way the server reads it", b"?big&" in call(page)[1], False)
    check("no such photo", call("/api/photo?id=../x")[0], 404)
    check("match.js", call("/match.js")[0], 200)
    check("suggestions.js", call("/suggestions.js")[0], 200)
    check("check.js", call("/check.js")[0], 200)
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
    with tempfile.TemporaryDirectory() as d:
        line_checks(Path(d))
    with tempfile.TemporaryDirectory() as d:
        undo_check_checks(Path(d))
    with tempfile.TemporaryDirectory() as d:
        undo_order_checks(Path(d))
    with tempfile.TemporaryDirectory() as d:
        parts_tab_checks(Path(d))
    with tempfile.TemporaryDirectory() as d:
        page_checks(Path(d))
    if FAILS:
        print("\n".join(FAILS))
        sys.exit(1)
    print("parts database: all checks passed")


if __name__ == "__main__":
    main()
