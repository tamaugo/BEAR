#!/usr/bin/env python3
"""Offline checks for part-name tidying and the finished line layout (no network, no cost).

The layout is the Q269 sheet, as listed on eBay, with the eBay category ID after the price and the
part info laid out as an eBay title for the kind of part (run_steps/listing_title.py; a fog light is
an interior-layout part):
  HYUNDAI 140 SEDAN MK1 2015 1.7 DIESEL - Front Fog Light 922023Z010 | 24.99 | 33709 | <url> | IMG_4969-OSF.JPEG

The NSF/NSR/OSF/OSR location words were removed from the server code (the bot names photos
001.jpg ...), so the finished line carries the tidied name as-is and the filename is passed
through untouched, even when it contains a location word.

Also run_steps/run.py's handling of photos that can't be read: one bad photo becomes a FAILED row and
the rest of the folder carries on (pipeline_checks, all faked: no network).

usage: python3 tests/test_names_offline.py
"""
import json, os, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="bear-names-test-"))
os.environ["BEAR_SPEND_LEDGER"] = str(TMP / "spend.jsonl")   # never the real call log
sys.path.insert(0, str(ROOT / "run_steps"))
import build_lines as a  # noqa: E402
import run as R  # noqa: E402
from final_check import run_validator  # noqa: E402

V = "HYUNDAI 140 MK1 SEDAN 2015 1.7 DIESEL"
FOG_OSF = ["IMG_4969-OSF.JPEG", "922023Z010", "HYUNDAI I40 FRONT RIGHT FOG LIGHT 92202-3Z010",
           "33709", "24.99", "https://www.ebay.co.uk/itm/800068400352"]
# A run saved before the category field: the category is left blank.
FOG = ["IMG_4976.-NSFJPEG.JPEG", "922013Z010", "HYUNDAI I40 FRONT LEFT FOG LIGHT 92201-3Z010",
       "24.99", "https://www.ebay.co.uk/itm/167617751562"]

CASES = [  # (model's name, part number, expected tidy name or None = BEAR stops and asks)
    ("Fog Light", "922023Z010", "Fog Light"),
    ("fog LIGHT", "922023Z010", "Fog Light"),
    ("Relay MB627895", "MB627895", "Relay"),                     # part number left in: removed
    ("Headlamp Cap 1061 KFA04", "LP 1061 KFA04", "Headlamp Cap"),
    ("Srs & Ecu Module", "959103Z300", "Srs & Ecu Module"),
    ("Relay | Omron", "MB627895", "Relay Omron"),
    ("", "MB627895", None),
    ("MB627895", "MB627895", None),                              # nothing left but the number
    ("Relay 25252701", "MB686443", None),                        # a different long number
    (None, "MB627895", None),
    (42, "MB627895", None),
    ("x" * 95, "MB627895", None),
]


def main():
    bad = 0
    for name, pn, want in CASES:
        got = a.tidy_name(name, pn)
        if got != want:
            bad += 1
            print(f"FAIL tidy_name({name!r}, {pn!r}) = {got!r}, want {want!r}")
    lines = [a.part_line(a.listing_title.car_details(V), FOG_OSF, "Front Fog Light", "interior"),
             a.part_line(a.listing_title.car_details(V), FOG, "Front Fog Light", "interior")]
    want = ["HYUNDAI 140 SEDAN MK1 2015 1.7 DIESEL - Front Fog Light 922023Z010 | 24.99 | 33709 | "
            "https://www.ebay.co.uk/itm/800068400352 | IMG_4969-OSF.JPEG",
            "HYUNDAI 140 SEDAN MK1 2015 1.7 DIESEL - Front Fog Light 922013Z010 | 24.99 |  | "
            "https://www.ebay.co.uk/itm/167617751562 | IMG_4976.-NSFJPEG.JPEG"]
    for got, exp in zip(lines, want):
        if got != exp:
            bad += 1
            print(f"FAIL line\n  got  {got}\n  want {exp}")
    bad += pipeline_checks()
    bad += batch_checks()
    bad += spend_checks()
    bad += row_notes_checks()
    bad += audit_checks()
    bad += english_checks()
    # The Terminal / web page question code is gone: the server never asks, it stops (tidy, 2026-11-13).
    import inspect
    gone = [f for f in ("terminal_ask", "web_ask", "web_say", "asker", "verify", "approve", "pick_model", "save_check")
            if hasattr(a, f)]
    if gone or list(inspect.signature(a.main).parameters) != ["run_dir", "vehicle"]:
        bad += 1
        print(f"FAIL question code still in build_lines.py: {gone}")
    if "JEV_MODEL" in (Path(__file__).resolve().parent.parent / "discordbot/deploy/env.example").read_text():
        bad += 1
        print("FAIL discordbot/deploy/env.example still lists JEV_MODEL, which nothing reads")
    print("all passed" if not bad else f"{bad} failed")
    return 1 if bad else 0


def pipeline_checks():
    """run.py: a photo that can't be read is its own FAILED row; outages still stop the run."""
    from PIL import Image
    fails = []

    def check(what, got, want):
        if got != want:
            fails.append(what)
            print(f"FAIL {what}: got {got!r}, want {want!r}")

    photos = TMP / "photos"
    photos.mkdir()
    for n, colour in (("001.jpg", "white"), ("002.jpg", "red"), ("004.jpg", "blue")):   # different photos:
        Image.new("RGB", (32, 32), colour).save(photos / n, "JPEG")   # identical ones would share a saved read
    (photos / "003.jpg").write_bytes(b"not a photo at all")   # corrupt upload
    ps = sorted(photos.iterdir())

    def read(p):
        if p.name == "002.jpg":
            raise RuntimeError("OpenRouter HTTP 503: upstream down")   # failed after its retries, twice
        if p.name == "003.jpg":
            Image.open(p)   # what the real read does first: raises on a corrupt file
        return {"candidates": [{"text": f"PN{p.stem}", "role": "primary"}]}
    reads, unread = R.read_all(ps, read)
    check("good photos read", sorted(k for k, v in reads.items() if v), ["001.jpg", "004.jpg"])
    check("model failure row", unread["002.jpg"][0], R.FAIL_READ)
    check("corrupt photo row", unread["003.jpg"][0], R.FAIL_PHOTO)
    check("reason kept", "HTTP 503" in unread["002.jpg"][1], True)
    check("failed reads left out of the photo reads", sorted(reads), ["001.jpg", "004.jpg"])

    # A busy spell: the photo's first read fails, the retry at the end works.
    tries = []

    def busy(p):
        tries.append(p.name)
        if p.name == "001.jpg" and tries.count("001.jpg") == 1:
            raise RuntimeError("OpenRouter HTTP 429: busy")
        return {"candidates": [{"text": "X1234567", "role": "primary"}]}
    reads, unread = R.read_all([ps[0], ps[3]], busy)
    check("busy photo read on its second try", (sorted(reads), unread, tries.count("001.jpg")), (["001.jpg", "004.jpg"], {}, 2))

    # A folder of one corrupt photo is a FAILED row, not a stopped run.
    reads, unread = R.read_all([ps[2]], read)
    check("one corrupt photo alone", unread["003.jpg"][0], R.FAIL_PHOTO)

    for msg in ("spend cap reached: $1.0000 this run (cap $1.00)", "OpenRouter HTTP 402: no credit",
                "OpenRouter HTTP 401: bad key"):
        def stop(p, msg=msg):
            if p.name == "004.jpg":
                raise RuntimeError(msg)
            return {"candidates": []}
        try:
            R.read_all(ps, stop)
            check(f"stops the run: {msg[:25]}", "carried on", "raised")
        except RuntimeError as e:
            check(f"stops the run: {msg[:25]}", str(e), msg)   # same text the bot's K01/K02 look for
    try:
        R.read_all(ps, lambda p: (_ for _ in ()).throw(TimeoutError("timed out")))
        check("every photo failing stops the run", "carried on", "raised")
    except TimeoutError:
        pass

    # The whole of run.py main(): the folder finishes with every row, bad photos as FAILED rows.
    out = TMP / "results"
    saved = R.read_photos.read_photo_robust, R.process, R.finish, sys.argv, R.read_photos.READS
    R.read_photos.READS = TMP / "reads"   # never the real saved reads
    R.read_photos.read_photo_robust = lambda p, vehicle, model=None: read(p)
    R.process = lambda name, s1, *rest: (f"{name} | {s1['candidates'][0]['text']} | Title | 1 | 19.99 | https://e/x", {})
    R.finish = lambda *args, **kw: None
    sys.argv = ["run.py", str(photos), V, str(out)]
    try:
        R.main()
    finally:
        R.read_photos.read_photo_robust, R.process, R.finish, sys.argv, R.read_photos.READS = saved
    rows = (out / "agent2_results.md").read_text().splitlines()
    check("every photo has a row, in order", [r.split(" | ")[0] for r in rows], ["001.jpg", "002.jpg", "003.jpg", "004.jpg"])
    check("rows", rows[1:3], ["002.jpg | " + R.FAIL_READ, "003.jpg | " + R.FAIL_PHOTO])
    check("trace says why", "HTTP 503" in json.loads((out / "trace.json").read_text())["002.jpg"]["error"], True)

    # The validator accepts the new FAILED rows as they come out of build_lines.py
    a3, a2 = TMP / "a3.txt", TMP / "a2.md"
    a3.write_text("FAILED - Agent 1 - Photo Read Unavailable | | | | 002.jpg\n"
                  "FAILED - Agent 1 - Photo Could Not Be Opened | | | | 003.jpg\n")
    a2.write_text("002.jpg | " + R.FAIL_READ + "\n003.jpg | " + R.FAIL_PHOTO + "\n")
    report, marked = run_validator(str(a3), str(a2))
    check("validator: new FAILED rows are fine", marked, False)
    return len(fails)


def batch_checks():
    """clean_names sends NAME_BATCH rows per call, so a big folder can't be cut off at max_tokens,
    and sends those calls at the same time, with their spend still counted to the caller."""
    import json, re, threading, time
    calls, bad = [], 0
    lock = threading.Lock()
    real = a.c.chat

    def fake_chat(model, messages, **kw):
        if kw.get("tag") == "title_language":
            return json.dumps({"not_english": []}), {}
        items = json.loads(re.search(r"Items:\n(\{.*\})", messages[1]["content"], re.S).group(1))
        with lock:
            calls.append(len(items))
        time.sleep(0.3)   # a slow network: one after another, 3 calls would take 0.9s
        a.c.log_spend("names", model, 0.001)
        if kw.get("tag") == "clean_names" and "i55" in items:
            names = {k: "Relay" for k in items if k != "i55"}   # one name missing in the last batch
            return json.dumps({"names": names}), {}
        return json.dumps({"names": {k: "Fog Light" for k in items}}), {}
    a.c.chat = fake_chat
    try:
        rows = {f"i{k}": FOG_OSF for k in range(55)}
        start = time.perf_counter()
        with a.c.track_spend() as spent:
            got = a.clean_names(rows)
        took = time.perf_counter() - start
        for what, ok in [("55 rows -> 3 calls of 25, 25, 5", sorted(calls) == [5, 25, 25]),
                         ("every row named", got == {k: "Fog Light" for k in rows}),
                         ("the 3 calls go at the same time", took < 0.75),
                         ("their spend is counted to the caller", round(spent[0], 6) == 0.003)]:
            if not ok:
                bad += 1
                print(f"FAIL batch: {what} (calls {calls})")
        try:
            a.clean_names({**rows, "i55": FOG_OSF})
            bad += 1
            print("FAIL batch: a name missing from one batch must stop the run")
        except a.NamesFailed:
            pass
    finally:
        a.c.chat = real
    return bad


def audit_checks():
    """Fixes from the 2026-11-16 audit: a folder at its spend cap still gets its names (so its
    spreadsheet), a bad BEAR_RUN_CAP_USD says so, a model's slightly-off possible numbers no longer crash
    the photo's read, and one listing with no price no longer loses every possible-match row."""
    import re, tempfile
    import ebay_and_ai as c, read_photos, possible_matches as h
    fails = []

    def check(what, got, want):
        if got != want:
            fails.append(what)
            print(f"FAIL {what}: got {got!r}, want {want!r}")
    tmp = Path(tempfile.mkdtemp(prefix="bear-audit-test-"))
    saved = c.LEDGER, c._SPEND_AT_IMPORT, c.chat, os.environ.get("BEAR_RUN_CAP_USD"), h.search_by_image
    c.LEDGER, c._SPEND_AT_IMPORT = tmp / "spend.jsonl", 0.0
    try:
        # a. the cap is reached: other chat calls stop, the names call still goes out
        os.environ["BEAR_RUN_CAP_USD"] = "0.50"
        c.log_spend("chat", "m", 0.75, {"tag": "x"})
        try:
            c.chat("m", [])
            check("cap stops a normal call", "no error", "spend cap reached")
        except RuntimeError as e:
            check("cap stops a normal call", "spend cap reached" in str(e), True)
        sent = []

        def fake_chat(model, messages, **kw):
            sent.append(kw.get("capped"))
            if kw.get("capped", True):
                c._check_cap()
            if kw.get("tag") == "title_language":
                return json.dumps({"not_english": []}), {}
            items = json.loads(re.search(r"Items:\n(\{.*\})", messages[1]["content"], re.S).group(1))
            return json.dumps({"names": {k: "Fog Light" for k in items}}), {}
        c.chat = fake_chat
        check("names still made at the cap", a.clean_names({"i0": FOG_OSF}), {"i0": "Fog Light"})
        check("names calls (language check, names) are not capped", sent, [False, False])
        c.chat = saved[2]

        # b. a cap that isn't a number says so
        os.environ["BEAR_RUN_CAP_USD"] = "3 # dollars"
        try:
            c._check_cap()
            check("bad cap is an error", "no error", "error")
        except RuntimeError as e:
            check("bad cap says what to fix", "BEAR_RUN_CAP_USD in .env must be a number" in str(e), True)

        # c. possible numbers a little off the asked shape are put right, not a crash; good ones are untouched
        good = {"text": "97420-3Z000", "role": "primary", "legibility": "clear", "alt_readings": ["97420-3Z0O0"], "note": "n"}
        check("good candidate unchanged", read_photos.usable([good]), [good])
        odd = read_photos.usable([{"text": 9643895780, "alt_readings": "9643695780"}, "junk", None, {"text": None},
                         {"text": "1K0615601", "alt_readings": [None, 5, "1K0615G01"]}, {"text": "A1", "alt_readings": None}])
        check("odd candidates", [(x["text"], x["alt_readings"]) for x in odd],
              [("9643895780", ["9643695780"]), ("1K0615601", ["5", "1K0615G01"]), ("A1", [])])
        check("candidates not a list", read_photos.usable("nope"), [])
        check("dedupe takes them", [x["text"] for x in read_photos.dedupe(odd)], ["9643895780", "1K0615601", "A1"])

        # d. the mark for the type of plastic is never a possible number, so the photo is read again turned
        for mark in ("PP-GF20", "PP-GF20K", "PBT-GF10", "PA 66 GF", "PA66-GF30", ">PP<", "PA6-GF15M25", "PP-T20",
                     "PP+EPDM-TD20", "PC+ABS", "PP/EPDM-T20", "PP+E/P-TD20", "PBT-GF30 HR", "PA66-GF30-V0", "PPA-GF33"):
            check(f"plastic mark {mark}", c.is_plastic_mark(mark), True)
        for number in ("97420-3Z000", "1K0615601", "PCM12", "PE01-18-881", "PA66123", "ABS12345", "19010-PNA-G01", ">97420-3Z000<"):
            check(f"part number {number}", c.is_plastic_mark(number), False)

        def one_read(cands):
            c.chat = lambda *a, **kw: (json.dumps({"part_description": "tank", "candidates": cands}), {})
            return read_photos.read_photo(__file__, "HONDA CR-V")["candidates"]
        uri_was, c.img_data_uri = c.img_data_uri, lambda *a: "data:,"
        try:
            check("only a plastic mark: no number read", one_read([{"text": "PP-GF20K", "role": "unclear"}]), [])
            check("a number beside a mark is kept", [(x["text"], x["alt_readings"]) for x in one_read(
                [{"text": "PBT-GF10"}, {"text": "19010-PNA-G01", "alt_readings": ["PA66-GF30"]}])],
                [("19010-PNA-G01", [])])
        finally:
            c.img_data_uri, c.chat = uri_was, saved[2]

        # A mark made after the photo read (two readings joined, a look-alike, end letters dropped) is never searched for
        import check_on_ebay
        import retry_hard_reads
        search_was, searched = c.ebay_search_raw, []
        c.ebay_search_raw = lambda q, *a, **kw: searched.append(q) or [{"itemId": q, "title": f"Air Flow Sensor {q}"}]
        try:
            def hard(*texts):
                return {"candidates": [{"text": t, "role": "primary", "legibility": "poor", "alt_readings": []} for t in texts]}
            check("a plastic mark read as two numbers is not joined and used",
                  [v["text"] for v in check_on_ebay.verify(hard("PBT", "GF30")) if v["listings"]], [])
            check("no look-alike is a plastic mark",
                  [v["text"] for v in retry_hard_reads.rescue(hard("PBT-6F30"), "HONDA") if c.is_plastic_mark(v["text"])], [])
            check("no plastic mark is searched for", [q for q in searched if c.is_plastic_mark(q)], [])
            check("a real number is still searched for", len(check_on_ebay.ebay_for("97420-3Z000")[0]) > 0, True)
        finally:
            c.ebay_search_raw = search_was

        # e. Jev's veto question names the listing in every sentence (one used to say "L{i+1}" as text)
        import pick_and_price
        asked = {}
        jev_was, pick_and_price.c.jev = pick_and_price.c.jev, lambda state, qs, tag="": asked.update(qs) or {
            "answers": {k: {"type": "noul", "noul": 0.9} for k in qs}}
        its = [{"title": f"PUMP {k}", "price": {"value": "20"}} for k in range(3)]
        pick_and_price.listing_match({"item_count": 1}, its, "VW GOLF")
        pick_and_price.c.jev = jev_was
        check("veto question: no unfilled blanks", [k for k, q in asked.items() if "{" in q["instructions"]], [])
        check("veto question: names its own listing", asked["L3"]["instructions"].count("L3"), 2)

        # f. a name that can't be used is asked for once more, on its own and less strictly; the
        #    good names are not asked for again, and a name still unusable stops the run as before
        asks = []

        def names_chat(model, messages, **kw):
            if kw.get("tag") == "title_language":
                return json.dumps({"not_english": []}), {}
            items = json.loads(re.search(r"Items:\n(\{.*\})", messages[1]["content"], re.S).group(1))
            asks.append((sorted(items), kw.get("temperature")))
            second = kw.get("temperature", 0) > 0
            return json.dumps({"names": {k: ("Fog Light" if second or k != "i1" else "Fog Light 2015")
                                         for k in items if stubborn is False or not second}}), {}
        c.chat, stubborn = names_chat, False
        check("second ask gives the name", a.clean_names({"i0": FOG_OSF, "i1": FOG_OSF}), {"i0": "Fog Light", "i1": "Fog Light"})
        check("second ask: only the bad row, less strictly", asks, [(["i0", "i1"], 0), (["i1"], a.NAME_RETRY_TEMPERATURE)])
        stubborn = True
        try:
            a.clean_names({"i0": FOG_OSF, "i1": FOG_OSF})
            check("still unusable stops the run", "no stop", "NamesFailed")
        except a.NamesFailed as e:
            check("still unusable stops the run", "gave a name BEAR can't use" in str(e), True)
        c.chat = saved[2]

        # d. possible matches: a listing with no price keeps its row, and the others keep theirs
        run = tmp / "run"
        run.mkdir()
        (run / "agent3_results.txt").write_text("FAILED - Agent 2 - No eBay Listing Found | | | | 001.jpg\n")
        (run / "agent2_results.md").write_text("001.jpg | FAILED | Agent 2 | No eBay Listing Found\n")
        h.search_by_image = lambda path, limit=50: [
            {"title": "FORD FOCUS PUMP", "condition": "Used", "itemWebUrl": "https://www.ebay.co.uk/itm/1"},
            {"title": "FORD FOCUS PUMP B", "price": {"value": "12.50"}, "condition": "Used",
             "itemWebUrl": "https://www.ebay.co.uk/itm/2"}]
        c.chat = fake_chat
        check("hints: both rows added", h.main(run, tmp, "FORD FOCUS"), 2)
        sheet = (run / "results_sheet.txt").read_text()
        # no price from eBay: blank, never the 19.99 floor; 12.50 goes on the x.99 rule (floor 19.99)
        check("hints: prices", [l.split("|")[1].strip() for l in sheet.splitlines()], ["", "19.99"])
    finally:
        c.LEDGER, c._SPEND_AT_IMPORT, c.chat = saved[:3]
        h.search_by_image = saved[4]
        os.environ.pop("BEAR_RUN_CAP_USD", None) if saved[3] is None else os.environ.update(BEAR_RUN_CAP_USD=saved[3])
    return len(fails)


def english_checks():
    """A title not in English gets the English name (run 2026-11-15, Mazda CX-5 021.jpeg: the only
    listing at the chosen price was a German seller's "Wischergriff", and the sheet said so). The
    name model is now sent what the other UK sellers call the part, read from trace.json."""
    import json, re
    bad = 0

    def check(what, got, want):
        nonlocal bad
        if got != want:
            bad += 1
            print(f"FAIL english: {what}: got {got!r}, want {want!r}")

    german = "MAZDA CX-5 KE, GH Wischergriff KD4766128 KD47-66-128 2.19 Diesel 110kw 30685304"
    english = "Mazda CX-5 KE 12-17 Wiper Stalk Switch KD47-66-128, KS04-66-128 A69531"
    row = ["021.jpeg", "KD47 66 128", german, "50459", "21.99", "https://www.ebay.co.uk/itm/820269666915"]

    # the run's trace.json gives each photo's titles; a run without one gives none
    run = TMP / "english-run"
    run.mkdir()
    check("no trace.json: no other titles", a.market_titles(run), {})
    (run / "trace.json").write_text(json.dumps({"021.jpeg": {"market_titles": [german, english]},
                                                "019.jpeg": {"error": "x"}}))
    seen = a.market_titles(run)
    check("trace.json read", seen["021.jpeg"], [german, english])

    # the chosen title is not repeated, duplicates go, and at most OTHER_TITLES are sent
    check("other titles sent", a.title_item(row, seen["021.jpeg"]),
          {"title": german, "other_titles": [english]})
    check("no others: same item as before", a.title_item(row, []), {"title": german})
    many = [f"Wiper Stalk Switch {n}" for n in range(15)] + [english, english]
    check("capped", len(a.title_item(row, many)["other_titles"]), a.OTHER_TITLES)

    # English titles are named with exactly the instructions and input they always had
    check("English instructions unchanged", ("do not invent or reword" in a.CLEAN_PROMPT,
          "other_titles" in a.CLEAN_PROMPT + a.EXAMPLES), (True, False))
    check("foreign instructions explain other_titles", "other_titles" in a.FOREIGN_PROMPT and "not in English" in a.FOREIGN_PROMPT, True)

    # a folder with one English and one German title: only the German one is named with the other
    # sellers' titles, on the first ask and on the retry; the English one is asked for as before
    fog = FOG_OSF
    sent, real = [], a.c.chat

    def fake_chat(model, messages, **kw):
        if kw.get("tag") == "title_language":
            titles = json.loads(messages[1]["content"].split("Items:\n", 1)[1])
            sent.append(("lang", sorted(titles)))
            return json.dumps({"not_english": [k for k, t in titles.items() if "Wischergriff" in t]}), {}
        items = json.loads(re.search(r"Items:\n(\{.*\})", messages[1]["content"], re.S).group(1))
        foreign = messages[0]["content"] == a.FOREIGN_PROMPT
        sent.append(("foreign" if foreign else "english", items))
        if not foreign:
            return json.dumps({"names": {k: "Fog Light" for k in items}}), {}
        retry = kw.get("temperature", 0) > 0
        seen_en = "Wiper Stalk Switch" in " ".join(items["i1"].get("other_titles", []))
        return json.dumps({"names": {"i1": "Wiper Stalk Switch" if retry and seen_en else "Wischergriff 30685304"}}), {}
    a.c.chat = fake_chat
    try:
        got = a.clean_names({"i0": fog, "i1": row}, others={"i0": [fog[2], "FOG LAMP"], "i1": seen["021.jpeg"]})
    finally:
        a.c.chat = real
    check("english name for the German title", got, {"i0": "Fog Light", "i1": "Wiper Stalk Switch"})
    check("calls", [x[0] for x in sent], ["lang", "english", "foreign", "foreign"])
    check("English title asked exactly as before", sent[1][1], {"i0": {"title": fog[2]}})
    check("German title sent with the others, first ask and retry", [x[1]["i1"].get("other_titles") for x in sent[2:]],
          [[english], [english]])

    # the model sometimes answers the language question with a bare list: [] still means all English
    for answer, want in (("[]", set()), ('["i1"]', {"i1"}), ('{"not_english": ["i1", "i9"]}', {"i1"})):
        a.c.chat = lambda model, messages, answer=answer, **kw: (answer, {})
        try:
            check(f"language answer {answer}", a.not_english({"i0": fog, "i1": row}, a.MODEL, 1), want)
        finally:
            a.c.chat = real

    # the language check never falls back silently: no usable answer stops the run like the names
    a.c.chat = lambda model, messages, **kw: (json.dumps({"names": {}}), {})
    try:
        a.clean_names({"i0": fog})
        check("unusable language answer stops", "no stop", "NamesFailed")
    except a.NamesFailed as e:
        check("unusable language answer stops", "title languages" in str(e), True)
    finally:
        a.c.chat = real
    return bad


def spend_checks():
    """Spend saving without changing results: token counts in the call log, saved reads reused for a
    byte-identical photo, no Jev call for a single listing, old eBay cache files deleted."""
    import json, os, tempfile, time
    import ebay_and_ai as c, read_photos, pick_and_price
    fails = []

    def check(what, got, want):
        if got != want:
            fails.append(what)
            print(f"FAIL {what}: got {got!r}, want {want!r}")
    tmp = Path(tempfile.mkdtemp(prefix="bear-spend-test-"))
    saved = c.LEDGER, c.CACHE, read_photos.READS, read_photos.read_photo_robust, c.jev
    real_read = read_photos.read_photo_robust
    c.LEDGER, c.CACHE, read_photos.READS = tmp / "spend.jsonl", tmp, tmp / "reads"
    try:
        # a. token counts next to the cost
        c.log_spend("chat", "m", 0.001, {"tag": "x"}, {"prompt_tokens": 1200, "completion_tokens": 80,
                                                       "completion_tokens_details": {"reasoning_tokens": 30}})
        line = json.loads(c.LEDGER.read_text().splitlines()[-1])
        check("ledger tokens", (line["cost"], line["prompt_tokens"], line["completion_tokens"], line["reasoning_tokens"]),
              (0.001, 1200, 80, 30))

        # a2. the call log: each line carries its step, part photo and why, in helper threads too
        def last():
            return json.loads(c.LEDGER.read_text().splitlines()[-1])
        with c.log_as(step="pick and price", photo="001.jpg"):
            with c.log_as(why="search by photo"):
                c.log_spend("chat", "m", 0.001, {"tag": "x"})
                check("call log: step, photo and why", (last()["step"], last()["photo"], last()["why"]),
                      ("pick and price", "001.jpg", "search by photo"))
            c.log_spend("chat", "m", 0.001, {"tag": "y"})
            check("call log: an inner block's why ends with it", "why" in last(), False)
            c.all_at_once(lambda i: c.log_spend("chat", "m", 0, {"tag": f"t{i}"}), [1, 2])
            check("call log: helper threads keep the step and photo",
                  {(json.loads(l)["tag"], json.loads(l).get("photo")) for l in c.LEDGER.read_text().splitlines()[-2:]},
                  {("t1", "001.jpg"), ("t2", "001.jpg")})
        c.log_spend("chat", "m", 0.001, {"tag": "z"})
        check("call log: nothing carried after the block", "step" in last(), False)
        check("call log: what a call found, on one short line", c.short("a\n b " + "x" * 400, 20), "a b " + "x" * 15 + "…")

        # a3. every eBay search is logged, a saved one too, and a failed model call says why
        (tmp / "ebay_q").mkdir()
        c.CACHE = tmp / "ebay_q"
        import hashlib
        key = hashlib.sha1(f"1K0615601|200|{c.CAR_PARTS_CATEGORY}".encode()).hexdigest()[:16]
        (c.CACHE / f"ebay_{key}.json").write_text(json.dumps({"q": "1K0615601", "items": [{}, {}]}))
        with c.log_as(step="eBay check", photo="001.jpg"):
            c.ebay_search_raw("1K0615601")
        check("call log: a saved eBay search", {k: last().get(k) for k in ("kind", "tag", "found", "saved", "cost", "step")},
              {"kind": "ebay", "tag": "1K0615601", "found": "2 listings", "saved": True, "cost": 0, "step": "eBay check"})
        c.CACHE = tmp
        import io, urllib.error, urllib.request
        urlopen, key_before = urllib.request.urlopen, os.environ.get("OPENROUTER_API_KEY")
        os.environ["OPENROUTER_API_KEY"] = "test-key"   # never sent: the call is refused before it leaves

        def refuse(*a, **k):
            raise urllib.error.HTTPError("u", 400, "bad", {}, io.BytesIO(b"bad request"))
        urllib.request.urlopen = refuse
        try:
            c.chat("m", [], tag="visual_gate")
        except RuntimeError:
            pass
        finally:
            urllib.request.urlopen = urlopen
            if key_before is None:
                os.environ.pop("OPENROUTER_API_KEY")
            else:
                os.environ["OPENROUTER_API_KEY"] = key_before
        check("call log: a failed model call", (last()["tag"], last()["cost"], last()["error"]),
              ("visual_gate", 0, "OpenRouter HTTP 400: bad request"))

        # b. a saved read is reused for the same photo, model, prompt and vehicle, at cost 0
        photo = tmp / "001.jpg"
        photo.write_bytes(b"photo bytes A")
        reads = []

        def fake_read(path, vehicle, model=read_photos.MODEL):
            reads.append((Path(path).read_bytes(), vehicle, model))
            found = b"blank" not in Path(path).read_bytes()
            return {"candidates": [{"text": "1K0615601", "role": "primary"}] if found else [], "_cost": 0.002}
        read_photos.read_photo_robust = fake_read
        first = read_photos.read_photo_cached(photo, "VW GOLF")
        again = read_photos.read_photo_cached(photo, "VW GOLF")
        check("first read pays", (len(reads), first["_cost"]), (1, 0.002))
        check("same photo reused at cost 0", (len(reads), again["_cost"], again["candidates"]), (1, 0, first["candidates"]))
        check("reuse logged with cost 0", json.loads(c.LEDGER.read_text().splitlines()[-1])["cost"], 0)
        read_photos.read_photo_cached(photo, "VW POLO")
        check("other vehicle reads again", len(reads), 2)
        read_photos.read_photo_cached(photo, "VW GOLF", model="other/model")
        check("other model reads again", len(reads), 3)
        prompt = read_photos.PROMPT
        read_photos.PROMPT = prompt + " "
        read_photos.read_photo_cached(photo, "VW GOLF")
        read_photos.PROMPT = prompt
        check("changed prompt reads again", len(reads), 4)
        photo.write_bytes(b"photo bytes B")
        read_photos.read_photo_cached(photo, "VW GOLF")
        check("changed photo reads again", len(reads), 5)
        blank = tmp / "002.jpg"
        blank.write_bytes(b"blank photo")
        read_photos.read_photo_cached(blank, "VW GOLF")
        read_photos.read_photo_cached(blank, "VW GOLF")
        check("no number found: read fresh every time", len(reads), 7)

        # b2. nothing read upright: the photo is turned three ways, and a number found that way is kept
        from PIL import Image
        Image.new("RGB", (40, 20)).save(blank, "JPEG")
        one, read_photos.read_photo = read_photos.read_photo, lambda p, v, model=None, rotate=0: {
            "candidates": [{"text": "1K0615601"}] if rotate == 90 else [], "_cost": 0.001}
        try:
            got = real_read(blank, "VW GOLF")
        finally:
            read_photos.read_photo = one
        check("turned read", ([(x["text"], x["note"]) for x in got["candidates"]], got["_cost"]),
              ([("1K0615601", "(read after rotating 90deg) ")], 0.004))

        # b3. a reply that is not a proper answer is asked again, and is never taken as "no number"
        none = json.dumps({"part_description": "fuel cap", "has_any_text": False, "candidates": []})
        number = json.dumps({"candidates": [{"text": "1K0615601", "role": "primary"}]})
        cut = '{"part_description": "pump", "candidates": [{"text": "1K0615601", "role": "primary", "alt_'
        bad = {"blank": "", "prose": "I can't make out a number on this part.",
               "cut off": '{"part_description": "pump", "candidates": [{"te', "empty object": "{}",
               "a part name and no list": '{"part_description": "fuel cap"}',
               "numbers as bare text": '{"candidates": ["1K0615601"]}',
               "a number under another name": '{"candidates": [{"number": "1K0615601"}]}',
               "a list that isn't one": '{"candidates": "1K0615601"}'}
        real_chat, sent = c.chat, []

        def reading(replies, fn=read_photos.read_photo):
            queue = list(replies)
            sent.clear()

            def chat(*a, **k):
                sent.append(1)
                return queue.pop(0) if queue else none, {"usage": {"cost": 0.001}}
            c.chat = chat
            try:
                d = fn(blank, "VW GOLF")
                return [x["text"] for x in d["candidates"]], len(sent)
            except read_photos.NoAnswer:
                return "no answer", len(sent)
            finally:
                c.chat = real_chat
        for what, reply in bad.items():
            check(f"{what} twice", reading([reply, reply]), ("no answer", 2))
            check(f"{what} then a number", reading([reply, number]), (["1K0615601"], 2))
            check(f"{what}: no turned reads", reading([reply, reply], real_read), ("no answer", 2))
        check("a real no number", reading([none]), ([], 1))
        check("a normal number", reading([number]), (["1K0615601"], 1))
        check("cut off with a number, then blank: number kept", reading([cut, ""]), (["1K0615601"], 2))
        check("cut off with a number, then no number: number kept", reading([cut, none]), (["1K0615601"], 2))
        half = '{"part_description": "pump", "candidates": [{"text": "1K0615'
        check("half a number is not kept", reading([half, none]), ([], 2))
        check("half a number twice", reading([half, half]), ("no answer", 2))
        check("no number upright: turned three ways as before", reading([none], real_read), ([], 4))
        check("one bad turned read is asked again", reading([none, ""], real_read), ([], 5))
        check("turned reads all bad: not a no number", reading([none] + [""] * 6, real_read), ("no answer", 7))
        ok_view, turned_number = read_photos.read_photo, {"candidates": [{"text": "1K0615601"}], "_cost": 0}
        for found, want in ((False, "no answer"), (True, ["1K0615601"])):
            def view(p, v, model=None, rotate=0, found=found):
                if rotate == 180:
                    raise read_photos.NoAnswer("x")
                return dict(turned_number) if found and rotate == 90 else {"candidates": [], "_cost": 0}
            read_photos.read_photo = view
            try:
                got = [x["text"] for x in real_read(blank, "VW GOLF")["candidates"]]
            except read_photos.NoAnswer:
                got = "no answer"
            finally:
                read_photos.read_photo = ok_view
            check(f"one turned view fails, number found elsewhere: {found}", got, want)
        check("no proper answer is Model Unavailable",
              R.read_failure(blank, read_photos.NoAnswer("x")), R.FAIL_MODEL)

        # c. one listing: no Jev listing call (the part-type check judges it instead), and it is picked
        calls = []
        c.jev = lambda *a, **k: calls.append(1)
        it = {"title": "VW GOLF ABS PUMP 1K0615601", "price": {"value": "34.50"}, "condition": "Used",
              "itemWebUrl": "https://www.ebay.co.uk/itm/1"}
        scored = pick_and_price.listing_match({"item_count": 1}, [it], "VW GOLF")
        check("one listing: no Jev call", calls, [])
        check("one listing: picked", pick_and_price.pick_listing(scored, "1K0615601", "VW GOLF")[0], it)
        # Jev's "no" is final: below the pass mark there is no pick, not the best reject
        for p in (0.0, 0.1, 0.19):
            got = pick_and_price.pick_listing([(it, p)], "1K0615601", "VW GOLF")
            check(f"Jev says no ({p}): no pick", (got[0], got[1].get("veto_all")), (None, True))
        check("Jev says yes (0.2): picked", pick_and_price.pick_listing([(it, 0.2)], "1K0615601", "VW GOLF")[0], it)

        # d. eBay cache files past their 24 hours are deleted; fresh ones and saved reads stay
        old, new = tmp / "ebay_old.json", tmp / "ebay_new.json"
        for f in (old, new):
            f.write_text("{}")
        os.utime(old, (time.time() - 25 * 3600,) * 2)
        check("prune: one old file", c.prune_ebay_cache(), 1)
        check("prune: fresh kept, old gone", (new.exists(), old.exists(), any(read_photos.READS.iterdir())), (True, False, True))
    finally:
        c.LEDGER, c.CACHE, read_photos.READS, read_photos.read_photo_robust, c.jev = saved
    return len(fails)


def row_notes_checks():
    """row_notes.json: one entry per photo, writing it changes no cell of results.xlsx, and failing to
    write it doesn't stop results.xlsx."""
    import zipfile
    fails = []

    def check(what, got, want):
        if got != want:
            fails.append(what)
            print(f"FAIL {what}: got {got!r}, want {want!r}")

    def read(*cands):
        return {"candidates": [{"text": t, "role": role} for t, role in cands]}

    url = "https://www.ebay.co.uk/itm/1"
    agent2 = [f"001.jpg | 97250-1P150EQ | KIA VENGA HEATER CONTROL | 33544 | 24.99 | {url}",
              "002.jpg |  | KIA VENGA DOOR LOCK SWITCH | 33709 | 19.99 | " + url,
              "003.jpg | FAILED | Agent 1 | Could Not Produce Clear Part Number",
              f"004.jpg | 96700-1P000 | KIA VENGA SWITCH | 33709 | 19.99 | {url}",
              "005.jpg |  | KIA VENGA WIRING LOOM | 33709 | 19.99 | " + url,
              "006.jpg | FAILED | Agent 2 | No eBay Listing Found",
              "007.jpg |  | KIA VENGA DOOR HANDLE | 33709 | 19.99 | " + url]
    reads = {"001.jpg": read(("FOMOCO", "primary"), ("97250-1P160EQ", "primary")),
             "002.jpg": read(("93700-1P950", "primary")),
             "004.jpg": read(("91850-1P021", "primary"), ("96700 1P000", "primary")),
             "005.jpg": read(("91850-1P021", "primary")),
             "006.jpg": read(("WP10", "primary"))}
    trace = {"001.jpg": {"verified": [{"text": "97250-1P160EQ", "n": 0, "err": None}]},
             "002.jpg": {"type_check": [{"text": "93700-1P950", "ok": True}, {"text": "93700", "ok": False}],
                         "gate": {"tried": [["93700-1P950", False]]}, "veto_all": ["93700-1P95"]},
             "005.jpg": {"null_part_id": {"mode": "on", "outcome": "priced"}},
             "006.jpg": {"to_stage4": True, "no_number": {"not_sure": "no listing picked"},
                         "null_part_id": {"mode": "test", "outcome": "priced"}},
             "007.jpg": {"to_stage4": True, "no_number": {}}}
    real = a.clean_names, a.part_kinds, a.row_notes.write
    a.clean_names = lambda rows, *x, **k: {key: "Part" for key in rows}
    a.part_kinds = lambda rows, *x, **k: {key: "interior" for key in rows}

    def build(name):
        run = TMP / name
        run.mkdir()
        (run / "agent2_results.md").write_text("\n".join(agent2) + "\n")
        (run / "stage1.json").write_text(json.dumps(reads))
        (run / "trace.json").write_text(json.dumps(trace))
        a.main(run, V)
        with zipfile.ZipFile(run / "results.xlsx") as z:
            return run, {n: z.read(n) for n in z.namelist()}
    try:
        run, with_notes = build("row-notes")
        a.row_notes.write = lambda *x: None
        _, without_notes = build("no-row-notes")

        def broken(*x):
            raise OSError("disk full")
        a.row_notes.write = broken
        _, notes_failed = build("broken-row-notes")
    finally:
        a.clean_names, a.part_kinds, a.row_notes.write = real
    check("writing row notes changes nothing in results.xlsx", with_notes, without_notes)
    check("row notes that can't be written still leave results.xlsx", notes_failed, without_notes)
    check("row notes", json.loads((run / "row_notes.json").read_text()), [
        {"photo": "001.jpg", "number": "97250-1P160EQ",
         "happened": ["no eBay listing for 97250-1P160EQ", "97250-1P150EQ used in place of 97250-1P160EQ"]},
        {"photo": "002.jpg", "number": "93700-1P950",
         "happened": ["part-type check said no to 93700", "photo check said no to 93700-1P950",
                      "listing check rejected every listing for 93700-1P95"]},
        {"photo": "003.jpg", "number": None, "happened": []},
        {"photo": "004.jpg", "number": "96700 1P000", "happened": []},
        {"photo": "005.jpg", "number": "91850-1P021",
         "happened": ["91850-1P021 not used to price the part: priced as a null part by null part ID"]},
        {"photo": "006.jpg", "number": "WP10",
         "happened": ["WP10 not used to price the part: a null part, but no-number pricing didn't price it"]},
        {"photo": "007.jpg", "number": None, "happened": []}])
    return len(fails)


if __name__ == "__main__":
    sys.exit(main())
