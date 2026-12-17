#!/usr/bin/env python3
"""Offline tests for the local Mac part-review app and answer key helper.

usage: python3 tests/test_review_parts_offline.py
"""
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "review_parts"))
import answer_key as ak  # noqa: E402

FAILS = []


def check(label, got, want):
    if got != want:
        FAILS.append(f"FAIL {label}: got {got!r}, want {want!r}")


def name_checks():
    check("basic title case", ak.format_part_name("door lock switch"), "Door Lock Switch")
    check("extra spaces", ak.format_part_name("  rear   wiper  motor "), "Rear Wiper Motor")
    check("acronyms stay uppercase", ak.format_part_name("abs pump ecu module"), "ABS Pump ECU Module")
    check("a/c acronym", ak.format_part_name("a/c heater blower motor"), "A/C Heater Blower Motor")
    check("hyphenated words", ak.format_part_name("anti-roll bar drop link"), "Anti-Roll Bar Drop Link")
    check("slash words", ak.format_part_name("stop/start button switch"), "Stop/Start Button Switch")
    check("small middle word", ak.format_part_name("brake master cylinder with reservoir"),
          "Brake Master Cylinder with Reservoir")
    check("blank name", ak.format_part_name("   "), "")


def price_checks():
    check("whole pounds to .99", ak.format_price("24"), "24.99")
    check("pound sign stripped", ak.format_price("£19"), "19.99")
    check("single decimal padded", ak.format_price("24.5"), "24.50")
    check("exact price kept", ak.format_price("34.99"), "34.99")
    check("blank price", ak.format_price(""), "")


def ocr_ranking_checks():
    ranked = ak.rank_ocr_readings([
        "MADE IN KOREA",
        "HYUNDAI",
        "93700-1P950",
        "93700 1P950",
        "12V",
        "281381P100",
        "LOT 44",
    ])
    check("part numbers ranked first", ranked["numbers"][:2], ["93700-1P950", "281381P100"])
    check("duplicate space/hyphen collapsed", len(ranked["numbers"]), 2)
    check("prose stays in other", "MADE IN KOREA" in ranked["other"], True)


def save_and_export_checks():
    with tempfile.TemporaryDirectory() as tmp:
        jsonl = Path(tmp) / "answers.jsonl"
        md = Path(tmp) / "answers.md"

        first = ak.save_answer(jsonl, {
            "photo": "IMG_0001.JPG",
            "photo_sha256": "aaa111",
            "car": "KIA VENGA MK1 2012 1.4 PETROL",
            "part_number": "93700-1p950",
            "part_name": "door lock switch",
            "price": "24",
            "null_part": False,
            "set": "working",
        })
        check("saved part name formatted", first["part_name"], "Door Lock Switch")
        check("saved price formatted", first["price"], "24.99")
        check("saved part number upper", first["part_number"], "93700-1P950")

        # Updating the same photo hash replaces in place instead of duplicating
        ak.save_answer(jsonl, {
            "photo": "IMG_0001.JPG",
            "photo_sha256": "aaa111",
            "car": "KIA VENGA MK1 2012 1.4 PETROL",
            "part_number": "93700-1P950",
            "part_name": "central door lock switch",
            "price": "29",
            "null_part": False,
            "set": "working",
        })
        ak.save_answer(jsonl, {
            "photo": "IMG_0002.JPG",
            "photo_sha256": "bbb222",
            "car": "KIA VENGA MK1 2012 1.4 PETROL",
            "part_number": "should-be-cleared",
            "part_name": "interior door handle",
            "price": "19.99",
            "null_part": True,
            "set": "exam",
        })
        ak.save_answer(jsonl, {
            "photo": "IMG_0003.JPG",
            "photo_sha256": "ccc333",
            "car": "KIA VENGA MK1 2012 1.4 PETROL",
            "part_name": "",
            "skipped": True,
        })

        loaded = ak.load_answers(jsonl)
        check("three unique records saved", len(loaded), 3)
        check("updated name kept", loaded[0]["part_name"], "Central Door Lock Switch")
        check("null part clears number to none", loaded[1]["part_number"], "none")
        check("exam set kept", loaded[1]["set"], "exam")

        count = ak.export_markdown(jsonl, md)
        check("skipped photo excluded from markdown", count, 2)
        text = md.read_text(encoding="utf-8")
        check("markdown has numbered row", "| IMG_0001.JPG | KIA VENGA MK1 2012 1.4 PETROL | Central Door Lock Switch | 93700-1P950 | 29.99 | no | working | yes |" in text, True)
        check("markdown has null row", "| IMG_0002.JPG | KIA VENGA MK1 2012 1.4 PETROL | Interior Door Handle | none | 19.99 | yes | exam | yes |" in text, True)


def app_files_checks():
    needed = [
        "review_parts/answer_key.py",
        "review_parts/mac_ocr.swift",
        "review_parts/start_mac.command",
        "review_parts/README.md",
        "review_parts/app/package.json",
        "review_parts/app/main.js",
        "review_parts/app/preload.js",
        "review_parts/app/index.html",
        "review_parts/app/style.css",
        "review_parts/app/renderer.js",
    ]
    for rel in needed:
        check(f"{rel} exists", (ROOT / rel).is_file(), True)

    pkg = json.loads((ROOT / "review_parts/app/package.json").read_text(encoding="utf-8"))
    check("electron listed in package.json", "electron" in pkg.get("dependencies", {}), True)

    html = (ROOT / "review_parts/app/index.html").read_text(encoding="utf-8")
    check("eBay UK webview present", 'id="ebayView"' in html and "ebay.co.uk" in html, True)
    check("Google webview present", 'id="googleView"' in html and "google.co.uk" in html, True)


def answer_key_file_checks():
    """The committed answer key: one record per photo, each checked by a person."""
    key_file = ROOT / "docs" / "hand-checked-answers.jsonl"
    rows = ak.load_answers(key_file)
    lines = [line for line in key_file.read_text().splitlines() if line.strip()]
    check("every line is a record", len(rows), len(lines))
    shas = [r.get("photo_sha256", "") for r in rows]
    check("every photo has a fingerprint", [s for s in shas if len(s) != 64], [])
    check("no photo twice", len(set(shas)), len(shas))
    check("only confirmed rows", [r["photo"] for r in rows if r.get("confirmed") != "yes"], [])
    check("set is working or exam", [r["photo"] for r in rows if r.get("set") not in ("working", "exam")], [])
    check("none only on a null part", [r["photo"] for r in rows if r["part_number"] == "none" and not r["null_part"]], [])
    check("a numbered part has its number", [r["photo"] for r in rows if not r["null_part"] and not r["part_number"]], [])
    check("a null part has no number", [r["photo"] for r in rows if r["null_part"] and r["part_number"] not in ("none", "")], [])
    check("price is blank or x.99", [r["photo"] for r in rows if r["price"] and r["price"] != ak.format_price(r["price"])], [])


if __name__ == "__main__":
    name_checks()
    price_checks()
    ocr_ranking_checks()
    save_and_export_checks()
    app_files_checks()
    answer_key_file_checks()
    if FAILS:
        print("\n".join(FAILS))
        sys.exit(f"review parts checks: {len(FAILS)} failed")
    print("review parts checks: all passed")
