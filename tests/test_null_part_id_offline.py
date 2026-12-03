#!/usr/bin/env python3
"""Offline checks for null part ID (run_steps/null_part_id.py), its off/test/on switch,
and the side-by-side 'Null part ID test' spreadsheet tab. No network, no cost: eBay, Jev,
search by photo and the name model are faked.

usage: python3 tests/test_null_part_id_offline.py
"""
import json, os, re, sys, tempfile, zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="bear-null-part-id-test-"))
os.environ["BEAR_SPEND_LEDGER"] = str(TMP / "spend.jsonl")   # never the real cost log
sys.path.insert(0, str(ROOT / "run_steps"))

import ebay_and_ai as c  # noqa: E402
import null_part_id as NP  # noqa: E402
import price_without_number as s4  # noqa: E402
import possible_matches as pm  # noqa: E402
import run as R  # noqa: E402
import build_lines as a  # noqa: E402
import score_null_parts as S  # noqa: E402
from final_check import run_validator  # noqa: E402

V = "MAZDA 6 MK2 2008 SEDAN 2.5 PETROL"
FAILS = []


def check(what, got, want):
    if got != want:
        FAILS.append(f"{what}: got {got!r}, want {want!r}")


def item(n, title, price, used=True):
    return {
        "itemId": f"v1|{n}|0",
        "legacyItemId": str(n),
        "title": title,
        "price": {"value": str(price)},
        "condition": "Used" if used else "New",
        "itemWebUrl": f"https://www.ebay.co.uk/itm/{n}?x=1",
        "leafCategoryIds": ["33716"],
    }


def read_xlsx(xlsx_path):
    """Read sheet names and per-sheet {row: (values, fills, hyperlinked_cols)} from an .xlsx."""
    ns = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
          "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
    rel_ns = {"p": "http://schemas.openxmlformats.org/package/2006/relationships"}
    with zipfile.ZipFile(xlsx_path) as z:
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        styles = ET.fromstring(z.read("xl/styles.xml"))
        fills = styles.findall("s:fills/s:fill", ns)
        xfs = styles.findall("s:cellXfs/s:xf", ns)
        sheet_names = [s.attrib["name"] for s in wb.findall(".//s:sheet", ns)]
        sheets = {}
        for idx, name in enumerate(sheet_names, start=1):
            sheet_xml = ET.fromstring(z.read(f"xl/worksheets/sheet{idx}.xml"))
            rels_path = f"xl/worksheets/_rels/sheet{idx}.xml.rels"
            rel_targets = {}
            if rels_path in z.namelist():
                rels = ET.fromstring(z.read(rels_path))
                for rel in rels.findall("p:Relationship", rel_ns):
                    rel_targets[rel.attrib["Id"]] = rel.attrib["Target"]
            hyperlinks = {}
            for hl in sheet_xml.findall(".//s:hyperlink", ns):
                hyperlinks[hl.attrib["ref"]] = rel_targets.get(
                    hl.attrib.get(f"{{{ns['r']}}}id", ""), "")
            rows = {}
            for r in sheet_xml.findall(".//s:row", ns):
                vals, cell_fills = {}, {}
                for cell in r.findall("s:c", ns):
                    col = re.match(r"[A-Z]+", cell.attrib["r"]).group(0)
                    t = cell.find("s:is/s:t", ns)
                    v = cell.find("s:v", ns)
                    vals[col] = t.text if t is not None else (v.text if v is not None else "")
                    s_idx = int(cell.attrib.get("s", "0"))
                    f_idx = int(xfs[s_idx].attrib.get("fillId", "0"))
                    fg = fills[f_idx].find(".//s:fgColor", ns)
                    cell_fills[col] = fg.attrib.get("rgb") if fg is not None else None
                rows[int(r.attrib["r"])] = (vals, cell_fills)
            sheets[name] = (rows, hyperlinks)
    return sheet_names, sheets


def mode_checks():
    saved = os.environ.get("BEAR_NULL_PART_ID")
    try:
        os.environ.pop("BEAR_NULL_PART_ID", None)
        check("default mode is off", NP.mode(), "off")
        for val, want in (("off", "off"), ("TEST", "test"), (" on ", "on"), ("unknown", "off")):
            os.environ["BEAR_NULL_PART_ID"] = val
            check(f"mode {val!r}", NP.mode(), want)
    finally:
        if saved is None:
            os.environ.pop("BEAR_NULL_PART_ID", None)
        else:
            os.environ["BEAR_NULL_PART_ID"] = saved


def outcome_and_switch_checks():
    """Test point 1: outcomes (priced, fallback, error), working vs rejected numbers, off/test/on switch."""
    from PIL import Image
    photo = TMP / "001.jpg"
    Image.new("RGB", (64, 64), (40, 40, 40)).save(photo)

    s1_null = {
        "candidates": [{"text": "NF", "role": "unclear", "legibility": "clear", "alt_readings": []}],
        "part_description": "exterior door handle assembly with lock mechanism",
        "item_count": 1,
    }
    s1_rejected = {
        "candidates": [{"text": "GS1D-58-410", "role": "primary", "legibility": "clear", "alt_readings": []}],
        "part_description": "exterior door handle",
        "item_count": 1,
    }
    s1_working = {
        "candidates": [{"text": "9657144580", "role": "primary", "legibility": "clear", "alt_readings": []}],
        "part_description": "fuel injector",
        "item_count": 1,
    }

    handle_listings = [
        item(1, "MAZDA 6 GH 2008 FRONT LEFT EXTERIOR DOOR HANDLE", 24.0),
        item(2, "Mazda 6 2010 rear right outer door handle", 24.5),
        item(3, "MAZDA 6 MK2 DOOR HANDLE OSF BLACK", 23.9),
        item(4, "MAZDA 6 PAIR OF FRONT DOOR HANDLES", 45.0),           # pair: Jev says no
        item(5, "MAZDA 6 MK3 GJ 2014 EXTERIOR DOOR HANDLE", 30.0),     # wrong generation: dropped
        item(6, "MAZDA MX5 MK2 EXTERIOR DOOR HANDLE", 15.0),           # other model: dropped
    ]
    injector_listings = [
        item(10, "MAZDA 6 2.5 FUEL INJECTOR 9657144580", 45.0),
        item(11, "MAZDA 6 FUEL INJECTOR 9657144580 OEM", 44.5),
    ]

    state = {"handles": list(handle_listings), "by_photo": [], "sbi_calls": 0, "jev_tags": [],
             "s4_calls": 0, "np_calls": 0}

    def fake_search(q, limit=200, **kw):
        ql = q.lower()
        if "9657144580" in ql:
            return list(injector_listings)
        if "door handle" in ql:
            return list(state["handles"])
        return []

    def fake_jev(st, qs, tag="", assets=None):
        state["jev_tags"].append(tag)
        # Write a small cost so cost-log tags and per-part costs are exercised end to end
        c.log_spend("decisions", c.JEV_MODEL, 0.0005, {"tag": tag})
        if "title" in qs:
            return {"answers": {"title": {"type": "choice", "choice": "T1", "confidence": 0.9}}}
        if "one_part" in qs or "same_as_photo" in qs:
            return {"answers": {k: {"type": "noul", "noul": 0.95} for k in qs}}
        if tag == "listing_match":
            return {"answers": {k: {"type": "noul", "noul": 0.95} for k in qs}}
        ans = {}
        for k in qs:
            t = st["listings"][k].upper()
            ok = "HANDLE" in t and "PAIR" not in t and "HANDLES" not in t
            ans[k] = {"type": "noul", "noul": 0.9 if ok else 0.05}
        return {"answers": ans}

    def fake_sbi(path, limit=50):
        state["sbi_calls"] += 1
        return list(state["by_photo"])

    def fake_chat(model, messages, **kw):
        # The photo check passes every listing it is sent: Jev's answers decide these tests
        sent = re.findall(r"^(L\d+): ", messages[0]["content"][0]["text"], re.M)
        c.log_spend("chat", model, 0.003, {"tag": kw.get("tag")})
        return json.dumps({"same": sent}), {}

    saved = (
        c.ebay_search_raw, c.jev, pm.corroborate, pm.search_by_image,
        R.s2b.visual_gate, s4.price, NP.identify, c.chat,
        os.environ.get("BEAR_NULL_PART_ID"), os.environ.get("BEAR_NO_NUMBER"),
    )
    orig_s4_price = s4.price
    orig_np_identify = NP.identify

    def tracked_s4_price(*args, **kw):
        state["s4_calls"] += 1
        return orig_s4_price(*args, **kw)

    def tracked_np_identify(*args, **kw):
        state["np_calls"] += 1
        return orig_np_identify(*args, **kw)

    c.ebay_search_raw = fake_search
    c.jev = fake_jev
    c.chat = fake_chat
    pm.corroborate = lambda *args, **kw: ("none", None)
    pm.search_by_image = fake_sbi
    R.s2b.visual_gate = lambda *args, **kw: True
    s4.price = tracked_s4_price
    NP.identify = tracked_np_identify
    os.environ["BEAR_NO_NUMBER"] = "on"

    try:
        # 1. Setting off: behaves exactly like today; null part ID never runs
        os.environ["BEAR_NULL_PART_ID"] = "off"
        state["s4_calls"] = state["np_calls"] = 0
        line, tr = R.process("001.jpg", s1_null, V, "MAZDA", photo)
        check("off: today's no-number pricing ran", state["s4_calls"], 1)
        check("off: null part ID did not run", state["np_calls"], 0)
        check("off: no null_part_id in trace", "null_part_id" in tr, False)
        check("off: priced with blank number", [x.strip() for x in line.split("|")][1], "")

        # 2. Setting on: null part ID runs, today's no-number pricing does NOT run
        os.environ["BEAR_NULL_PART_ID"] = "on"
        state["s4_calls"] = state["np_calls"] = 0
        state["jev_tags"].clear()
        line, tr = R.process("001.jpg", s1_null, V, "MAZDA", photo)
        f = [x.strip() for x in line.split("|")]
        check("on: today's no-number pricing did not run", state["s4_calls"], 0)
        check("on: null part ID ran", state["np_calls"], 1)
        check("on: outcome is priced", tr["null_part_id"]["outcome"], "priced")
        check("on: blank part number", f[1], "")
        check("on: price matches BEAR rule", f[4], "23.99")
        check("on: link is a kept handle listing",
              f[5] in {"https://www.ebay.co.uk/itm/1", "https://www.ebay.co.uk/itm/2", "https://www.ebay.co.uk/itm/3"},
              True)
        check("on: side recorded", tr["null_part_id"]["side"], "NSF")
        check("on: pair vetoed and wrong gen/model dropped", (tr["null_part_id"]["of"], tr["null_part_id"]["kept"]), (4, 3))
        check("on: cost recorded on null part", tr["null_part_id"]["cost_usd"] > 0, True)
        check("on: every Jev call tagged null_part_id_*",
              all(t.startswith("null_part_id_") for t in state["jev_tags"]) and bool(state["jev_tags"]), True)
        # Check the cost log has null_part_id tags
        ledger_tags = [json.loads(l).get("tag") for l in c.LEDGER.read_text().splitlines() if l.strip()]
        check("cost log records null_part_id_kind", "null_part_id_kind" in ledger_tags, True)
        check("cost log records null_part_id_title", "null_part_id_title" in ledger_tags, True)
        check("cost log records null_part_id_photo_check", "null_part_id_photo_check" in ledger_tags, True)

        # 3. Working part number NEVER reaches null part ID
        state["np_calls"] = 0
        line_w, tr_w = R.process("001.jpg", s1_working, V, "MAZDA", photo)
        check("working number: never reaches null part ID", state["np_calls"], 0)
        check("working number: keeps its part number", [x.strip() for x in line_w.split("|")][1], "9657144580")

        # 4. Rejected part number (not on eBay) DOES reach null part ID
        state["np_calls"] = 0
        line_r, tr_r = R.process("001.jpg", s1_rejected, V, "MAZDA", photo)
        check("rejected number: reaches null part ID", state["np_calls"], 1)
        check("rejected number: priced by null part ID", tr_r["null_part_id"]["outcome"], "priced")

        # 5. Photo-search ladder: text search keeps 0, search by photo finds a matching handle for this car -> priced
        state["handles"] = [item(4, "MAZDA 6 PAIR OF FRONT DOOR HANDLES", 45.0)]
        state["by_photo"] = [
            item(500, "MAZDA 6 MK2 2008 O/S EXTERIOR DOOR HANDLE", 26.00),
            item(502, "FORD FOCUS REAR BUMPER", 50.00),
        ]
        state["sbi_calls"] = 0
        line_pl, tr_pl = R.process("001.jpg", s1_null, V, "MAZDA", photo)
        check("photo ladder: priced via photo search",
              (tr_pl["null_part_id"]["outcome"], tr_pl["null_part_id"]["ladder"]), ("priced", "photo"))
        check("photo ladder: picked photo-search listing", line_pl.split("|")[-1].strip(), "https://www.ebay.co.uk/itm/500")

        # 6. Unsure part -> fallback outcome with reason and look-alike listings (no double search_by_image)
        state["handles"] = [item(4, "MAZDA 6 PAIR OF FRONT DOOR HANDLES", 45.0)]
        state["by_photo"] = [
            item(501, "MAZDA 6 MK2 2008 FRONT DOOR LOCK CATCH", 18.50),
            item(502, "FORD FOCUS REAR BUMPER", 50.00),
        ]
        state["sbi_calls"] = 0
        line_fb, tr_fb = R.process("001.jpg", s1_null, V, "MAZDA", photo)
        check("fallback: outcome is fallback", tr_fb["null_part_id"]["outcome"], "fallback")
        check("fallback: reason recorded", bool(tr_fb["null_part_id"].get("reason")), True)
        check("fallback: look-alike listings kept", [x["id"] for x in tr_fb["null_part_id"]["fallback_listings"]],
              ["501", "502"])
        check("fallback: search_by_image called only once (reused)", state["sbi_calls"], 1)
        check("fallback: row stays FAIL1 for build_lines", line_fb, f"001.jpg | {R.FAIL1}")

        # 6. Service down during null part ID -> error outcome, NOT fallback!
        c.ebay_search_raw = lambda *args, **kw: (_ for _ in ()).throw(RuntimeError("eBay 503"))
        line_err, tr_err = R.process("001.jpg", s1_null, V, "MAZDA", photo)
        check("eBay down: outcome is error", tr_err["null_part_id"]["outcome"], "error")
        check("eBay down: line reports eBay unavailable", line_err, f"001.jpg | {R.FAIL_UN}")

        c.ebay_search_raw = fake_search
        state["handles"] = list(handle_listings)
        c.jev = lambda *args, **kw: (_ for _ in ()).throw(c.JevFailed("Jev 503"))
        line_jev, tr_jev = R.process("001.jpg", s1_null, V, "MAZDA", photo)
        check("Jev down: outcome is error", tr_jev["null_part_id"]["outcome"], "error")
        check("Jev down: line reports Jev unavailable", line_jev, f"001.jpg | {R.FAIL_JEV}")

        # Spend cap / 402 inside null part ID still stops the run
        c.jev = lambda *args, **kw: (_ for _ in ()).throw(RuntimeError("spend cap reached: $3.00"))
        try:
            R.process("001.jpg", s1_null, V, "MAZDA", photo)
            FAILS.append("spend cap in null part ID did not stop the run")
        except RuntimeError:
            pass

        # Number-step outage is NOT a null part and never reaches null part ID
        c.ebay_search_raw = lambda *args, **kw: (_ for _ in ()).throw(RuntimeError("eBay 503"))
        c.jev = fake_jev
        state["np_calls"] = 0
        line_out, tr_out = R.process("001.jpg", s1_rejected, V, "MAZDA", photo)
        check("number-step outage: never reaches null part ID", state["np_calls"], 0)
        check("number-step outage: keeps eBay unavailable", line_out, f"001.jpg | {R.FAIL_UN}")

        # 7. Setting test: BOTH today's system and null part ID run; main line is today's
        c.ebay_search_raw = fake_search
        os.environ["BEAR_NULL_PART_ID"] = "test"
        state["s4_calls"] = state["np_calls"] = 0
        line_t, tr_t = R.process("001.jpg", s1_null, V, "MAZDA", photo)
        check("test: today's no-number pricing ran", state["s4_calls"], 1)
        check("test: null part ID also ran", state["np_calls"], 1)
        check("test: both recorded in trace", ("no_number" in tr_t, "null_part_id" in tr_t), (True, True))
        check("test: both record their own cost",
              (tr_t["no_number"]["cost_usd"] > 0, tr_t["null_part_id"]["cost_usd"] > 0), (True, True))
        check("test: working number still skips both", (R.process("001.jpg", s1_working, V, "MAZDA", photo)[1].get("null_part_id")), None)
    finally:
        (c.ebay_search_raw, c.jev, pm.corroborate, pm.search_by_image,
         R.s2b.visual_gate, s4.price, NP.identify, c.chat) = saved[:8]
        for k, v in (("BEAR_NULL_PART_ID", saved[8]), ("BEAR_NO_NUMBER", saved[9])):
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def photo_check_checks():
    """The photo check (a vision model with the photo) drops listings Jev kept that are a close neighbour of
    the part or a bigger assembly, as on the i40 null part test: a window regulator with its motor was
    priced for a window motor."""
    from PIL import Image
    photo = TMP / "motor.jpg"
    Image.new("RGB", (64, 64), (90, 90, 90)).save(photo)
    i40 = "HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL"
    s1 = {"candidates": [], "part_description": "window regulator motor", "item_count": 1}
    listings = [
        item(820419276247, "HYUNDAI I40 MK1 VF Window Regulator Mech Electric Front Right Side 824813Z000", 39.0),
        item(820371640084, "HYUNDAI I40 MK1 Window Regulator Mech Electric Front Right Side 824813Z000", 39.0),
        item(900070045925, "2016 HYUNDAI I40 5DR TOURER PASSENGER FRONT WINDOW REGULATOR + MOTOR", 39.0),
        item(267847931757, "HYUNDAI I40 FACELIFT 2015-ON FRONT RIGHT SIDE WINDOW MOTOR 82460-3Z010", 34.0),
        item(257863797856, "HYUNDAI I40 WINDOW MOTOR FRONT RIGHT SALOON 2016 824603Z010", 34.0),
        item(257863797874, "HYUNDAI I40 WINDOW MOTOR FRONT LEFT SALOON 2016 824503Z010", 33.5),
    ]
    st = {"answer": None, "calls": [], "by_photo": []}

    def fake_jev(state, qs, tag="", assets=None):
        if "title" in qs:
            return {"answers": {"title": {"type": "choice", "choice": "T1", "confidence": 0.9}}}
        return {"answers": {k: {"type": "noul", "noul": 0.6} for k in qs}}   # Jev keeps them all

    def fake_chat(model, messages, **kw):
        text = messages[0]["content"][0]["text"]
        st["calls"].append((model, kw.get("tag"), messages[0]["content"][1]["type"]))
        sent = dict(re.findall(r"^(L\d+): (.*)$", text, re.M))
        if st["answer"] == "motor only":
            return json.dumps({"same": [k for k, t in sent.items() if "REGULATOR" not in t.upper()]}), {}
        if st["answer"] == "none":
            return json.dumps({"same": []}), {}
        return "I think it is a window motor", {}   # no JSON at all

    saved = (c.ebay_search_raw, c.jev, c.chat, pm.search_by_image)
    c.ebay_search_raw = lambda q, limit=200, **kw: list(listings) if "window" in q.lower() else []
    c.jev = fake_jev
    c.chat = fake_chat
    pm.search_by_image = lambda path, limit=50: list(st["by_photo"])
    try:
        st["answer"] = "motor only"
        tr = NP.identify("018.jpeg", s1, i40, photo)
        check("photo check: priced", tr["outcome"], "priced")
        check("photo check: priced from a window motor, not a regulator",
              "WINDOW MOTOR" in tr["listing"]["title"].upper() and "REGULATOR" not in tr["listing"]["title"].upper(), True)
        check("photo check: notes say which listings passed", sorted(tr["photo_check"]["passed"]),
              ["257863797856", "257863797874", "267847931757"])
        check("photo check: one call, with the photo, on Gemini 3.5 Flash, tagged null_part_id_*",
              st["calls"], [("google/gemini-3.5-flash", "null_part_id_photo_check", "image_url")])

        st["answer"], st["calls"] = "none", []
        tr = NP.identify("018.jpeg", s1, i40, photo)
        check("photo check passes none: not sure, so a fallback", tr["outcome"], "fallback")
        check("photo check passes none: says why", tr["reason"], "the photo check passed none of the listings")

        st["answer"], st["calls"] = "no json", []
        tr = NP.identify("018.jpeg", s1, i40, photo)
        check("photo check gives no answer: asked twice", len(st["calls"]), 2)
        check("photo check gives no answer: never priced", tr["outcome"], "fallback")

        kept, ptr = NP.photo_check(None, "window motor", [(listings[0], 0.6)])
        check("no photo: nothing to check, every listing passes", (len(kept), ptr), (1, {}))
    finally:
        c.ebay_search_raw, c.jev, c.chat, pm.search_by_image = saved


def kind_question_checks():
    """The listing check tells Jev a trim, a cover or a half of the part is a different component."""
    asked = {}

    def fake_jev(st, qs, tag="", assets=None):
        asked.update(qs)
        return {"answers": {k: {"type": "noul", "noul": 0.9} for k in qs}}

    saved = c.jev
    c.jev = fake_jev
    try:
        NP.same_kind(None, "window motor", [{"title": "I40 WINDOW MOTOR"}])
    finally:
        c.jev = saved
    text = asked["L1"]["instructions"]
    check("kind question rejects a trim or cover", "trim" in text and "cover" in text, True)
    check("kind question rejects half a part", "without its motor" in text and "without its mechanism" in text, True)
    check("kind question still ignores side and front/rear", "front/rear do not matter" in text, True)


def spreadsheet_test_mode_checks():
    """Test point 2 (test mode): main tab unchanged, 'Null part ID test' tab has one row per null part."""
    run = TMP / "run-test-mode"
    run.mkdir()
    a2 = [
        "001.jpg | 9657144580 | MAZDA 6 FUEL INJECTOR 9657144580 | 33553 | 44.99 | https://www.ebay.co.uk/itm/10",
        "002.jpg |  | MAZDA 6 FRONT LEFT EXTERIOR DOOR HANDLE | 33716 | 24.99 | https://www.ebay.co.uk/itm/1",
        f"003.jpg | {R.FAIL1}",
        f"004.jpg | {R.FAIL_UN}",
        f"005.jpg | {R.FAIL_NF}",
    ]
    (run / "agent2_results.md").write_text("\n".join(a2) + "\n")
    (run / "trace.json").write_text(json.dumps({
        "001.jpg": {},
        "002.jpg": {
            "no_number": {"side": "NSF", "cost_usd": 0.0004},
            "null_part_id": {
                "outcome": "priced",
                "reason": "priced from 3 checked listings (text)",
                "side": "NSF",
                "listing": {
                    "id": "2",
                    "title": "MAZDA 6 MK2 OUTER DOOR HANDLE GENUINE",
                    "price": 24.50,
                    "sell_price": 24.99,
                    "category": "33716",
                    "url": "https://www.ebay.co.uk/itm/2",
                },
                "cost_usd": 0.0006,
            },
        },
        "003.jpg": {
            "no_number": {"not_sure": "no listing for this car is this kind of part", "cost_usd": 0.0003},
            "null_part_id": {
                "outcome": "fallback",
                "reason": "no listing for this car is this kind of part",
                "fallback_listings": [],
                "cost_usd": 0.0005,
            },
        },
        "004.jpg": {},   # number-step outage: NOT a null part
        "005.jpg": {
            "no_number": {"not_sure": "no listing picked", "cost_usd": 0.0002},
            "null_part_id": {
                "outcome": "error",
                "reason": "JevFailed: Jev 503",
                "error": "JevFailed: Jev 503",
                "cost_usd": 0.0001,
            },
        },
    }))

    saved_chat = c.chat
    saved_sbi = pm.search_by_image
    saved_mode = os.environ.get("BEAR_NULL_PART_ID")

    def fake_chat(model, messages, **kw):
        if "title_language" in (kw.get("tag") or ""):
            return json.dumps({"not_english": []}), {}
        items = json.loads(re.search(r"Items:\n(\{.*\})", messages[1]["content"], re.S).group(1))
        out = {}
        for k, v in items.items():
            t = v["title"].upper()
            if "INJECTOR" in t:
                out[k] = "Fuel Injector"
            elif "LOCK" in t:
                out[k] = "Door Lock Catch"
            else:
                out[k] = "Exterior Door Handle"
        return json.dumps({"names": out}), {}

    def fake_sbi(path, limit=50):
        if Path(path).name == "003.jpg":
            return [item(501, "MAZDA 6 MK2 DOOR LOCK CATCH OEM", 22.0)]
        return []

    c.chat = fake_chat
    pm.search_by_image = fake_sbi
    os.environ["BEAR_NULL_PART_ID"] = "test"
    try:
        R.finish(run, TMP, V, 0.0, 5)
    finally:
        c.chat = saved_chat
        pm.search_by_image = saved_sbi
        if saved_mode is None:
            os.environ.pop("BEAR_NULL_PART_ID", None)
        else:
            os.environ["BEAR_NULL_PART_ID"] = saved_mode

    names, sheets = read_xlsx(run / "results.xlsx")
    check("test mode: two tabs in workbook", names, ["Parts", "Null part ID test"])

    # Main tab is unchanged: numbered unshaded, null part light blue, look-alikes orange, outage unshaded
    parts_rows, _ = sheets["Parts"]
    check("test mode main tab: 001 numbered unshaded", set(parts_rows[2][1].values()), {None})
    check("test mode main tab: 002 null part light blue", set(parts_rows[3][1].values()), {"FFD9E1F2"})
    check("test mode main tab: 003 look-alike orange", set(parts_rows[4][1].values()), {"FFFFF2CC"})
    check("test mode main tab: 004 outage unshaded",
          (parts_rows[5][0]["A"], set(parts_rows[5][1].values())),
          ("FAILED - Agent 2 - eBay Lookup Unavailable", {None}))

    # Second tab: one row per null part ONLY (002, 003, 005 — not 001 numbered or 004 outage)
    test_rows, test_links = sheets["Null part ID test"]
    check("test tab: header row", test_rows[1][0]["A"], "photo")
    check("test tab: 3 null part rows (rows 2..4)", sorted(test_rows), [1, 2, 3, 4])
    check("test tab: photos in order", [test_rows[r][0]["A"] for r in (2, 3, 4)], ["002.jpg", "003.jpg", "005.jpg"])
    check("test tab row 2: today priced",
          (test_rows[2][0]["B"], test_rows[2][0]["C"], test_rows[2][0]["D"], test_rows[2][0]["E"]),
          ("Near Side Front Exterior Door Handle", "24.99", "https://www.ebay.co.uk/itm/1", "0.0004"))
    check("test tab row 2: null part ID priced with cleaned name + side",
          (test_rows[2][0]["F"], test_rows[2][0]["G"], test_rows[2][0]["H"], test_rows[2][0]["I"]),
          ("Near Side Front Exterior Door Handle", "24.99", "https://www.ebay.co.uk/itm/2", "0.0006"))
    check("test tab: both links are clickable hyperlinks",
          (test_links.get("D2"), test_links.get("H2")),
          ("https://www.ebay.co.uk/itm/1", "https://www.ebay.co.uk/itm/2"))
    check("test tab row 3: fallback with reason on both sides",
          (test_rows[3][0]["B"].startswith("fallback:"), test_rows[3][0]["F"].startswith("fallback:")),
          (True, True))
    check("test tab row 4: null part ID error shown as error",
          test_rows[4][0]["F"], "error: JevFailed: Jev 503")


def spreadsheet_on_mode_checks():
    """Test point 2 (on mode): light blue null part lines, fallback wording + orange cleaned look-alikes,
    error stays unshaded FAILED, possible_matches.main does NOT run, no test tab, scoring works."""
    run = TMP / "run-on-mode"
    (run / "results").mkdir(parents=True)
    res_dir = run / "results"
    (run / "photos.tsv").write_text(
        "001.jpg\tIMG_1.JPG\thttps://discord.com/x\n"
        "002.jpg\tIMG_2.JPG\thttps://discord.com/x\n"
        "003.jpg\tIMG_3.JPG\thttps://discord.com/x\n"
        "004.jpg\tIMG_4.JPG\thttps://discord.com/x\n"
        "005.jpg\tIMG_5.JPG\thttps://discord.com/x\n"
    )
    a2 = [
        "001.jpg | 9657144580 | MAZDA 6 FUEL INJECTOR 9657144580 | 33553 | 44.99 | https://www.ebay.co.uk/itm/10",
        "002.jpg |  | MAZDA 6 FRONT LEFT EXTERIOR DOOR HANDLE | 33716 | 24.99 | https://www.ebay.co.uk/itm/1",
        f"003.jpg | {R.FAIL1}",
        f"004.jpg | {R.FAIL_NF}",
        f"005.jpg | {R.FAIL_UN}",
    ]
    (res_dir / "agent2_results.md").write_text("\n".join(a2) + "\n")
    (res_dir / "trace.json").write_text(json.dumps({
        "001.jpg": {},
        "002.jpg": {
            "null_part_id": {
                "outcome": "priced",
                "reason": "priced from 3 checked listings (text)",
                "described_as": "exterior door handle",
                "side": "NSF",
                "judged": [["1", "MAZDA 6 FRONT LEFT EXTERIOR DOOR HANDLE", 0.9]],
                "cost_usd": 0.0005,
            },
        },
        "003.jpg": {
            "null_part_id": {
                "outcome": "fallback",
                "reason": "no listing for this car is this kind of part",
                "described_as": "door lock catch",
                "fallback_listings": [
                    {"id": "501", "title": "MAZDA 6 MK2 2008 O/S DOOR LOCK CATCH GENUINE",
                     "price": 18.50, "category": "33716", "url": "https://www.ebay.co.uk/itm/501"},
                ],
                "cost_usd": 0.0004,
            },
        },
        "004.jpg": {
            "null_part_id": {
                "outcome": "fallback",
                "reason": "no listing picked",
                "described_as": "grab handle",
                "fallback_listings": [],
                "cost_usd": 0.0003,
            },
        },
        "005.jpg": {
            "null_part_id": {
                "outcome": "error",
                "reason": "RuntimeError: eBay 503",
                "error": "RuntimeError: eBay 503",
                "fail_line": R.FAIL_UN,
                "cost_usd": 0.0,
            },
        },
    }))

    saved_chat = c.chat
    saved_pm_main = pm.main
    saved_mode = os.environ.get("BEAR_NULL_PART_ID")
    pm_called = [0]

    def trap_pm_main(*args, **kw):
        pm_called[0] += 1
        return 0

    def fake_chat(model, messages, **kw):
        if "title_language" in (kw.get("tag") or ""):
            return json.dumps({"not_english": []}), {}
        items = json.loads(re.search(r"Items:\n(\{.*\})", messages[1]["content"], re.S).group(1))
        out = {}
        for k, v in items.items():
            t = v["title"].upper()
            if "INJECTOR" in t:
                out[k] = "Fuel Injector"
            elif "LOCK" in t:
                out[k] = "Door Lock Catch"
            else:
                out[k] = "Exterior Door Handle"
        return json.dumps({"names": out}), {}

    c.chat = fake_chat
    pm.main = trap_pm_main
    os.environ["BEAR_NULL_PART_ID"] = "on"
    try:
        R.finish(res_dir, TMP, V, 0.0, 5)
    finally:
        c.chat = saved_chat
        pm.main = saved_pm_main
        if saved_mode is None:
            os.environ.pop("BEAR_NULL_PART_ID", None)
        else:
            os.environ["BEAR_NULL_PART_ID"] = saved_mode

    check("on mode: old possible_matches.main did NOT run", pm_called[0], 0)

    # agent3_results.txt has the shading ticket's fallback wording and passes final_check
    a3_lines = (res_dir / "agent3_results.txt").read_text().splitlines()
    by_img = {l.split("|")[-1].strip(): l for l in a3_lines if l.strip()}
    check("on mode: null part priced line has side first",
          by_img["002.jpg"],
          f"{V} - Near Side Front Exterior Door Handle | 24.99 | 33716 | https://www.ebay.co.uk/itm/1 | 002.jpg")
    check("on mode: fallback row reads as in shading ticket",
          by_img["003.jpg"],
          "FAILED - Null part ID failed (fallback below) - no listing for this car is this kind of part | | | | 003.jpg")
    check("on mode: error row keeps service error, not fallback wording",
          by_img["005.jpg"],
          "FAILED - Agent 2 - eBay Lookup Unavailable | | | | 005.jpg")
    _, marked = run_validator(str(res_dir / "agent3_results.txt"), str(res_dir / "agent2_results.md"))
    check("on mode: final_check passes", marked, False)

    # results.xlsx: only 1 tab (no test tab), light blue null part, cleaned orange look-alikes, unshaded error
    names, sheets = read_xlsx(res_dir / "results.xlsx")
    check("on mode: single Parts tab only", names, ["Parts"])
    rows, _ = sheets["Parts"]
    check("on mode sheet: numbered unshaded", set(rows[2][1].values()), {None})
    check("on mode sheet: null part light blue across A..E",
          (sorted(rows[3][1]), set(rows[3][1].values())), (["A", "B", "C", "D", "E"], {"FFD9E1F2"}))
    check("on mode sheet: fallback 003 replaced by cleaned orange look-alike",
          (rows[4][0]["A"], rows[4][0]["B"], set(rows[4][1].values())),
          (f"{V} - Door Lock Catch", "19.99", {"FFFFF2CC"}))
    check("on mode sheet: no raw title text in look-alike", "GENUINE" in rows[4][0]["A"], False)
    check("on mode sheet: fallback 004 with no look-alikes says none found, orange",
          (rows[5][0]["A"], set(rows[5][1].values())),
          ("\u21b3 POSSIBLE MATCH - none found by image search", {"FFFFF2CC"}))
    check("on mode sheet: error 005 keeps FAILED line, unshaded, no look-alikes",
          (rows[6][0]["A"], set(rows[6][1].values())),
          ("FAILED - Agent 2 - eBay Lookup Unavailable", {None}))

    # score_null_parts scores a BEAR_NULL_PART_ID=on run properly
    key = TMP / "key.md"
    key.write_text(
        "| Photo | Car | Part | Right listings | Right words | Wrong words | Confirmed |\n"
        "|---|---|---|---|---|---|---|\n"
        "| IMG_2.JPG | MAZDA 6 MK2 2008 | door handle | | door handle | MK3 | yes |\n"
        "| IMG_3.JPG | MAZDA 6 MK2 2008 | door lock | 501 | door lock | | yes |\n"
        "| IMG_5.JPG | MAZDA 6 MK2 2008 | mirror | | mirror | | yes |\n"
    )
    scored = {r["photo"]: r for r in S.score(S.load_answer_key(key), [run])}
    check("score on-mode right", (scored["IMG_2.JPG"]["result"], scored["IMG_2.JPG"]["priced_by"]), ("right", "null part ID"))
    check("score on-mode fallback found via fallback_listings",
          (scored["IMG_3.JPG"]["result"], scored["IMG_3.JPG"]["found"]), ("fallback", True))
    check("score on-mode error", scored["IMG_5.JPG"]["result"], "error")


def off_mode_no_test_tab_check():
    """Off mode produces only the Parts tab (and removes any stale test tab file)."""
    run = TMP / "run-off-mode"
    run.mkdir()
    (run / "agent2_results.md").write_text(
        "001.jpg | 9657144580 | MAZDA 6 FUEL INJECTOR 9657144580 | 33553 | 44.99 | https://www.ebay.co.uk/itm/10\n"
    )
    (run / "trace.json").write_text(json.dumps({"001.jpg": {}}))
    (run / "null_part_id_test.json").write_text(json.dumps({"rows": []}))   # stale file from an earlier test run

    saved_chat = c.chat
    saved_mode = os.environ.get("BEAR_NULL_PART_ID")
    c.chat = lambda model, messages, **kw: (
        json.dumps({"not_english": []}) if "title_language" in (kw.get("tag") or "")
        else json.dumps({"names": {"i0": "Fuel Injector"}}), {}
    )
    os.environ["BEAR_NULL_PART_ID"] = "off"
    try:
        a.main(run, V)
    finally:
        c.chat = saved_chat
        if saved_mode is None:
            os.environ.pop("BEAR_NULL_PART_ID", None)
        else:
            os.environ["BEAR_NULL_PART_ID"] = saved_mode

    names, _ = read_xlsx(run / "results.xlsx")
    check("off mode: single Parts tab only", names, ["Parts"])
    check("off mode: stale test tab file cleaned up", (run / "null_part_id_test.json").exists(), False)


if __name__ == "__main__":
    mode_checks()
    outcome_and_switch_checks()
    photo_check_checks()
    kind_question_checks()
    spreadsheet_test_mode_checks()
    spreadsheet_on_mode_checks()
    off_mode_no_test_tab_check()
    if FAILS:
        print("\n".join(FAILS))
        sys.exit(f"null part ID checks: {len(FAILS)} failed")
    print("null part ID checks: all passed")
