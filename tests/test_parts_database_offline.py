#!/usr/bin/env python3
"""Offline tests for the parts database: reading a listing sheet, changes and undo, photos, backups, the page's server.

usage: python3 tests/test_parts_database_offline.py
"""
import json, sys, tempfile, threading, urllib.error, urllib.request, zipfile
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "parts_database"))
import parts_db as pdb  # noqa: E402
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
    ]:
        check(f"same folder {args[:2]}", pdb.same_folder(*args), want)


def database_checks(where):
    sheet = where / "boss sheet .xlsx"
    make_sheet(sheet, {
        9: {"B": "Nazwa aukcji:"},
        11: {"B": "KIA VENGA MK1 2012 - Hazard Switch 93790-1P900", "C": "24.99", "D": "50459", "E": "Q179 KVENGA-1 13-12"},
        12: {"I": "a car list on the side"},
        13: {"B": "KIA VENGA MK1 2012 - Seat Buckle", "C": "20.99", "E": "Q179 KVENGA-1 13-12"}})
    db = pdb.connect(where)
    check("first import", pdb.import_sheet(db, where, sheet), (2, 0))
    pdb.change_many(db, "parts", [1], "part_name", " Hazard  Warning Switch ")
    check("import again keeps edits", pdb.import_sheet(db, where, sheet), (0, 2))
    name = lambda: db.execute("SELECT part_name FROM parts WHERE id = 1").fetchone()[0]  # noqa: E731
    check("edited, spaces tidied", name(), "Hazard Warning Switch")
    check("the sheet is kept", (where / "spreadsheets" / "boss sheet.xlsx").is_file(), True)
    check("a folder for the car", (where / "photos" / "KIA VENGA").is_dir(), True)

    pdb.undo(db, 1)
    check("undone", name(), "Hazard Switch")
    refused("undo twice", lambda: pdb.undo(db, 1))
    pdb.change_many(db, "parts", [1], "notes", "a")
    older = db.execute("SELECT MAX(id) FROM changes").fetchone()[0]
    pdb.change_many(db, "parts", [1], "notes", "b")
    refused("undo under a newer change", lambda: pdb.undo(db, older))
    refused("made-up use", lambda: pdb.change_many(db, "parts", [1], "use_for", "whatever"))
    refused("a box that isn't editable", lambda: pdb.change_many(db, "parts", [1], "id", "9"))
    refused("one bad row", lambda: pdb.change_many(db, "parts", [2, 999], "use_for", "exam"))
    check("one bad row changes none", db.execute("SELECT use_for FROM parts WHERE id = 2").fetchone()[0], "not decided")

    from PIL import Image
    photo = where / "photos" / "KIA VENGA" / "Q179 KVENGA-1 13-12" / "switch" / "IMG_1.JPG"
    photo.parent.mkdir(parents=True)
    Image.new("RGB", (900, 600), "red").save(photo, "JPEG")
    (photo.parent / "._IMG_1.JPG").write_bytes(b"a Mac's hidden file")
    before = photo.read_bytes()
    check("photo found", pdb.find_photos(db, where), 1)
    check("found once", pdb.find_photos(db, where), 0)
    refused("no such part", lambda: pdb.change_many(db, "photos", [1], "part_id", 999))
    pdb.change_many(db, "photos", [1], "part_id", 2)
    pdb.change_many(db, "photos", [1], "label", "not needed")
    check("photo untouched", photo.read_bytes(), before)
    all_ = pdb.everything(db)
    check("photo's folder", all_["photos"][0]["folder"], "Q179 KVENGA-1 13-12")
    check("part offered for the folder", all_["parts"][0]["photo_folders"], ["Q179 KVENGA-1 13-12"])
    pdb.back_up(where)
    check("a day's backup", len(list((where / "backups").glob("*.db"))), 1)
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
    edit = {"kind": "parts", "ids": [1], "field": "use_for", "value": "testing"}
    check("another site can't change it", call("/api/change", edit)[0], 403)
    check("the page can", call("/api/change", edit, own)[0], 200)
    check("a refused change", call("/api/change", {**edit, "value": "x"}, own)[0], 400)
    check("nonsense", call("/api/change", {}, own)[0], 400)
    call("/api/change", {**edit, "field": "notes", "value": "=1+1"}, own)
    sheet = call("/api/parts.csv")[1].decode("utf-8-sig")
    check("change is in the download", "testing" in sheet, True)
    check("no live formula in the download", ",'=1+1," in sheet, True)
    check("small photo", call("/api/photo?id=1")[1][:2], b"\xff\xd8")
    check("no such photo", call("/api/photo?id=../x")[0], 404)
    srv.shutdown()
    srv.server_close()


def main():
    title_checks()
    with tempfile.TemporaryDirectory() as d:
        database_checks(Path(d))
        server_checks(Path(d))
    if FAILS:
        print("\n".join(FAILS))
        sys.exit(1)
    print("parts database: all checks passed")


if __name__ == "__main__":
    main()
