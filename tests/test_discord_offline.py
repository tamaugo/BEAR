#!/usr/bin/env python3
"""Offline checks for the Discord bot's own rules (no Discord, no network, no cost): finding the
folder, picking the photos BEAR gets, the BEAR-D errors, photo and spreadsheet names, the upload wait,
which error code a failed run gets, renaming (every photo, SKU names, splitting the zips), and
the shadow test's log, note and report, and the up/down monitor's URLs and notes, and the update log, and bear-send, and the nightly update.

usage: python3 tests/test_discord_offline.py
"""
import logging, os, re, subprocess, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace as NS
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "discordbot"))
sys.path.insert(0, str(ROOT / "run_steps"))
sys.path.append(str(ROOT / "partid"))
import folders as fo  # noqa: E402
import heartbeat as hb  # noqa: E402
import rename_photos as rn  # noqa: E402
import bear_send as sd  # noqa: E402
import shadow as sh  # noqa: E402

BOT, ALICE = NS(id=1, bot=True), NS(id=2, bot=False)
NOW = datetime(2026, 10, 16, 12, 0, tzinfo=timezone.utc)
_n = [0]


def msg(author=ALICE, files=(), content="", ago=120):
    _n[0] += 1
    return NS(author=author, content=content, created_at=NOW - timedelta(seconds=ago),
              attachments=[NS(filename=f) for f in files], jump_url=f"https://discord.com/x/{_n[0]}",
              reactions=[NS(emoji="\N{THUMBS UP SIGN}")])


fails = []


def check(what, got, want):
    if got != want:
        fails.append(f"{what}: got {got!r}, want {want!r}")


def raises(what, fn, code):
    try:
        fn()
        fails.append(f"{what}: no error, want {code}")
    except fo.FolderError as e:
        check(what, e.code, code)


# Finding the folder: the latest marker posted by this bot wins; other people's look-alikes don't count.
old = msg(BOT, content=fo.marker("Q183"))
fake = msg(ALICE, content=fo.marker("FAKE"))
mark = msg(BOT, content=fo.marker("Q184"))
p1, label, p2 = msg(files=["IMG_1.jpg", "IMG_2.jpg"]), msg(files=["IMG_4821.JPG"]), msg(files=["b.png"])
reply = msg(BOT, content="Checking the folder ...", files=[])
history = [old, msg(files=["x.jpg"]), fake, mark, p1, label, p2, reply]
name, m, after = fo.split_folder(history[::-1], BOT.id)
check("folder name", name, "Q184")
check("folder messages", after, [p1, label, p2, reply])
check("no folder", fo.split_folder([p1, fake][::-1], BOT.id)[0], None)
check("marker round trip", fo.marker_name(msg(BOT, content=fo.marker("Box_7-a")), BOT.id), "Box_7-a")

# Picking the photos: every photo people posted is a part, in order, several to a message too.
picks = fo.part_photos(after)
check("every photo, in order", [a.filename for _, a in picks], ["IMG_1.jpg", "IMG_2.jpg", "IMG_4821.JPG", "b.png"])
check("webp accepted", [a.filename for _, a in fo.part_photos([msg(files=["c.webp"])])], ["c.webp"])
check("bot's own files ignored", len(fo.part_photos([msg(BOT, files=["r.jpg", "results.xlsx"]), label])), 1)
check("videos and other files ignored", len(fo.part_photos([msg(files=["clip.mov", "notes.pdf"]), label])), 1)
raises("no photos", lambda: fo.part_photos([reply, msg(content="hi")]), "BEAR-D03")
raises("only a video", lambda: fo.part_photos([msg(files=["clip.mp4"])]), "BEAR-D03")
heic = msg(files=["IMG_9.HEIC"])
raises("HEIC", lambda: fo.part_photos([label, heic]), "BEAR-D05")
try:
    fo.part_photos([label, heic])
except fo.FolderError as e:
    check("D05 says which message", heic.jump_url in e.detail, True)
check("BEAR and the bot read the same photo types", fo.PHOTO_EXT, __import__("ebay_and_ai").PHOTO_EXT)

# Zips of photos: a zip counts as an upload (its photos are parts), the bot's own /rename zips don't.
check("zip picked with the photos", [a.filename for _, a in fo.part_photos([label, msg(files=["parts.zip"])])],
      ["IMG_4821.JPG", "parts.zip"])
raises("bot's own zip isn't a folder upload", lambda: fo.part_photos([msg(BOT, files=["SKU-1.zip"])]), "BEAR-D03")
import tempfile, zipfile  # noqa: E402
ztmp = Path(tempfile.mkdtemp(prefix="bear-zip-test-"))


def make_zip(name, members):
    path = ztmp / name
    with zipfile.ZipFile(path, "w") as z:
        for m in members:
            z.writestr(m, b"x" * 10)
    return path


good = make_zip("good.zip", ["10.jpg", "2.jpg", "pics/1.JPG", "__MACOSX/._2.jpg", "._3.jpg", ".DS_Store",
                             "notes.txt", "pics/"])
check("zip photos in name order, clutter skipped", fo.zip_photos(good, "good.zip"), ["2.jpg", "10.jpg", "pics/1.JPG"])
check("zip with no photos", fo.zip_photos(make_zip("none.zip", ["a.txt"]), "none.zip"), [])
raises("HEIC inside a zip", lambda: fo.zip_photos(make_zip("h.zip", ["1.jpg", "2.HEIC"]), "h.zip"), "BEAR-D05")
(ztmp / "bad.zip").write_bytes(b"not a zip")
raises("broken zip", lambda: fo.zip_photos(ztmp / "bad.zip", "bad.zip"), "BEAR-D08")
fo.ZIP_MAX_PHOTOS, _max = 2, fo.ZIP_MAX_PHOTOS
raises("too many photos in a zip", lambda: fo.zip_photos(good, "good.zip"), "BEAR-D08")
fo.ZIP_MAX_PHOTOS = _max
fo.unzip_photo(good, "pics/1.JPG", ztmp / "001.jpg", "good.zip")
check("photo copied out of the zip", (ztmp / "001.jpg").read_bytes(), b"x" * 10)
check("zip left as it was", good.exists() and fo.zip_photos(good, "good.zip")[-1], "pics/1.JPG")

# Upload wait: the newest file from a person counts, not the bot's messages.
check("upload age", fo.seconds_since_last_upload([p1, msg(files=["n.jpg"], ago=5), msg(BOT, files=["r.xlsx"], ago=1)], NOW), 5)
check("no uploads", fo.seconds_since_last_upload([msg(content="x")], NOW), None)

# Names.
check("photo names", [fo.photo_name(i, f) for i, f in [(1, "IMG_4821.JPG"), (12, "image0.webp"), (100, "a.jpeg")]],
      ["001.jpg", "012.webp", "100.jpeg"])
import build_lines  # noqa: E402
check("BEAR names carry no location or NULL codes", [fo.photo_name(i, "IMG_NSF_NULL.jpg") for i in (1, 2)],
      ["001.jpg", "002.jpg"])
check("BEAR keeps upload order", sorted([fo.photo_name(i, "x.jpg") for i in (10, 2, 1)], key=build_lines.image_no),
      ["001.jpg", "002.jpg", "010.jpg"])
# Folder names: anything goes, kept exactly. Never restrict or change them.
check("xlsx name is the folder name", fo.xlsx_name("Q184"), "Q184.xlsx")
check("xlsx name keeps any name", fo.xlsx_name("bay 3 - Ford's *best* #1 \N{BEAR FACE}"), "bay 3 - Ford's ＊best＊ #1 \N{BEAR FACE}.xlsx")
check("xlsx name can't make folders", fo.xlsx_name("../a/b\\c"), "..／a／b＼c.xlsx")
check("folder names", [fo.name_problem(n) for n in ["Q184", "a b", "-x", "../x", "x" * 41, "\N{BEAR FACE}*_~`|<>#[]()",
                                                    "", "  ", "x" * 201]],
      [None, None, None, None, None, None, "empty", "empty", "too_long"])
for odd in ["Q184", "Box_7-a", "a *b* _c_ ~~d~~ `e` |f| <g> #h [i](j) \\k", "\N{BEAR FACE} 12/3 ?: \"x\""]:
    check(f"marker round trip {odd!r}", fo.marker_name(msg(BOT, content=fo.marker(odd)), BOT.id), odd)
check("marker from before any name went", fo.marker_name(msg(BOT, content="\N{FILE FOLDER} Folder **Box_7-a**"), BOT.id),
      "Box_7-a")

# Results and error codes.
a2 = "001.jpg | 1810A001 | T | 45.99 | u\n002.jpg | FAILED | Agent 2 | No eBay Listing Found\n\n"
check("count results", fo.count_results(a2), (2, 1))
LOGS = [
    ("Qwen 3.8 Flash is unavailable: OpenRouter HTTP 429: rate-limited upstream. No names were written.", "BEAR-N01"),
    ("Qwen 3.8 Flash is unavailable: <urlopen error timed out> (simulated). No names were written.", "BEAR-N02"),
    ("Qwen 3.8 Flash gave a name BEAR can't use for 001.jpg: 'Relay 25252701'. No names were written.", "BEAR-N03"),
    ("Qwen 3.8 Flash is unavailable: OpenRouter HTTP 402: insufficient credits. No names were written.", "BEAR-K01"),
    ("RuntimeError: spend cap reached: $3.0100 this run (cap $3.00)", "BEAR-K02"),
    ("Traceback ...\nRuntimeError: simulated crash while pricing on eBay (BEAR_SIM=crash)", "BEAR-R01"),
]
for text, code in LOGS:
    check(f"classify {code}", fo.classify("5 photos to price.\nReading part numbers 4/4\n" + text), code)
check("partial: cap", fo.partial_problem('{"003.jpg": {"error": "RuntimeError: spend cap reached: $1"}}'), "BEAR-K02")
check("partial: clean", fo.partial_problem('{"003.jpg": {"s1": {}}}'), None)
# Most rows lost to an outage (eBay, Jev, a model): BEAR-E01 under the green card.
DOWN = "| FAILED | Agent 2 | eBay Lookup Unavailable\n"
check("outage: most rows down", fo.outage_problem(f"001.jpg | 1 | T | 1 | 9.99 | u\n002.jpg {DOWN}003.jpg "
                                                  "| FAILED | Agent 2 | Jev Unavailable\n"), "BEAR-E01")
check("outage: half is not most", fo.outage_problem(f"001.jpg | 1 | T | 1 | 9.99 | u\n002.jpg {DOWN}"), None)
check("outage: photo failures aren't outages", fo.outage_problem(
    "001.jpg | FAILED | Agent 2 | No eBay Listing Found\n002.jpg | FAILED | Agent 1 | Could Not Produce Clear Part Number\n"), None)
check("outage: empty", fo.outage_problem(""), None)


def bear_retry_checks():
    """bear2: eBay and Jev hiccups are retried; a part that still fails names the real cause."""
    import io, tempfile, urllib.error, json as _json
    import ebay_and_ai as c, run as R, retry_hard_reads, check_on_ebay
    import jev_client as jc
    from final_check import FAILURE_PATTERNS
    c.CACHE = Path(tempfile.mkdtemp())
    c.LEDGER = c.CACHE / "spend.jsonl"   # never the real call log
    slept, calls = [], []
    real = (c.time.sleep, jc.time.sleep, c.urllib.request.urlopen, jc.urllib.request.urlopen, c.ebay_token,
            jc.resolve_api_key)
    c.time.sleep = jc.time.sleep = slept.append
    jc.resolve_api_key = lambda: "test-key"   # no real key needed (GitHub has none)
    c.ebay_token = lambda: "t"

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

    def http(code):
        return urllib.error.HTTPError("u", code, "x", {}, io.BytesIO(b"{}"))

    def opener(script):
        def urlopen(req, timeout=None):
            calls.append(1)
            step = script.pop(0)
            if isinstance(step, BaseException):
                raise step
            return Resp(_json.dumps(step).encode())
        return urlopen
    try:
        item = {"itemId": "1", "title": "x", "condition": "Used"}
        c.urllib.request.urlopen = opener([http(503), TimeoutError("read timed out"), {"itemSummaries": [item]}])
        check("eBay: 503 and a timeout are retried", c.ebay_search_raw("ABC123"), [item])
        check("eBay: backoff 2s then 4s", slept, [2, 4])
        calls.clear()
        c.urllib.request.urlopen = opener([http(400)])
        try:
            c.ebay_search_raw("BAD")
            check("eBay: 400 raises", "no error", "HTTPError")
        except urllib.error.HTTPError:
            check("eBay: 400 is not retried", len(calls), 1)
        c.urllib.request.urlopen = opener([http(503)] * c.EBAY_ATTEMPTS)
        check("eBay: still down after its retries", check_on_ebay.ebay_for("XYZ999", quick=True), (None, "HTTPError"))
        # eBay down: after EBAY_DOWN_AFTER searches fail in a row, the rest try once with no wait
        c.urllib.request.urlopen = opener([http(503)] * c.EBAY_ATTEMPTS * (c.EBAY_DOWN_AFTER - 1) + [http(503)] * 2)
        for q in range(c.EBAY_DOWN_AFTER - 1):
            check_on_ebay.ebay_for(f"DOWN{q}", quick=True)
        slept.clear()
        check("eBay down: one try, no waiting", (check_on_ebay.ebay_for("DOWN9", quick=True), slept), ((None, "HTTPError"), []))
        c.urllib.request.urlopen = opener([{"itemSummaries": [item]}, http(503), {"itemSummaries": [item]}])
        c.ebay_search_raw("BACK1")
        check("eBay back: retries again", (c.ebay_search_raw("BACK2"), c._ebay_fails[0]), ([item], 0))

        # A call the service answered with 429 says so in the call log, even when a retry worked; a normal call doesn't.
        def last_line():
            return _json.loads(c.LEDGER.read_text().splitlines()[-1])
        c.urllib.request.urlopen = opener([http(429), http(429), {"itemSummaries": [item]}])
        c.ebay_search_raw("BUSY1")
        check("call log: eBay search pushed back twice, then fine", last_line()["pushed_back"], 2)
        c.urllib.request.urlopen = opener([http(503), {"itemSummaries": [item]}])
        c.ebay_search_raw("BUSY2")
        check("call log: a 503 is not pushback", "pushed_back" in last_line(), False)
        c.urllib.request.urlopen = opener([http(429)] * c.EBAY_ATTEMPTS)
        try:
            c.ebay_search_raw("BUSY3")
        except urllib.error.HTTPError:
            pass
        check("call log: eBay search pushed back every try", (last_line()["pushed_back"], "error" in last_line()),
                  (c.EBAY_ATTEMPTS, True))
        c._ebay_fails[0] = 0
        c.urllib.request.urlopen = opener([http(429), {"choices": [{"message": {"content": "hi"}}], "usage": {"cost": 0}}])
        check("OpenRouter: one 429 then fine", c.chat("m", [])[0], "hi")
        check("call log: chat pushed back once", (last_line()["pushed_back"], last_line()["tries"]), (1, 2))
        c.urllib.request.urlopen = opener([{"choices": [{"message": {"content": "hi"}}], "usage": {"cost": 0}}])
        c.chat("m", [])
        check("call log: a normal chat call has no pushed_back", "pushed_back" in last_line(), False)
        c.urllib.request.urlopen = opener([http(429)] * 2 + [{"choices": [{"message": {"content": "x"}}]}])
        try:
            c.chat("m", [], attempts=2)
        except RuntimeError:
            pass
        check("call log: failed chat call carries pushed_back", (last_line()["pushed_back"], "error" in last_line()), (2, True))
        jc.urllib.request.urlopen = opener([http(429), {"answers": {}, "usage": {"cost": 0}}])
        c.decide("m", "s", {})
        check("call log: Jev pushed back once", last_line()["pushed_back"], 1)
        jc.urllib.request.urlopen = opener([http(429)] * c.CHAT_ATTEMPTS)
        try:
            c.decide("m", "s", {})
        except c.JevFailed:
            pass
        check("call log: failed Jev call counts its last 429 too", last_line()["pushed_back"], c.CHAT_ATTEMPTS)
        c._jev_fails[0] = 0
        jc.urllib.request.urlopen = opener([{"answers": {}, "usage": {"cost": 0}}])
        c.decide("m", "s", {})
        check("call log: a normal Jev call has no pushed_back", "pushed_back" in last_line(), False)
        import possible_matches
        from PIL import Image
        photo = c.CACHE / "part.jpg"
        Image.new("RGB", (20, 20)).save(photo)
        c.urllib.request.urlopen = opener([http(429), {"itemSummaries": [item]}])
        check("eBay photo search: one 429 then fine", possible_matches.search_by_image(photo), [item])
        check("call log: eBay photo search pushed back once", last_line()["pushed_back"], 1)
        slept.clear()

        # Jev gets the same backoff as chat calls (about a minute), not 1+2 seconds.
        slept.clear()
        jc.urllib.request.urlopen = opener([http(429)] * 5 + [{"answers": {}, "usage": {"cost": 0}}])
        check("Jev: 5 busy answers then fine", c.decide("m", "s", {})["answers"], {})
        check("Jev: waits like chat", slept, [2, 4, 8, 16, 30])
        # Jev down: after JEV_DOWN_AFTER calls fail in a row, the rest try once with no wait
        jc.urllib.request.urlopen = opener([http(503)] * (c.CHAT_ATTEMPTS * c.JEV_DOWN_AFTER + 1))
        for _ in range(c.JEV_DOWN_AFTER):
            try:
                c.decide("m", "s", {})
            except c.JevFailed:
                pass
        slept.clear()
        try:
            c.decide("m", "s", {})
        except c.JevFailed:
            pass
        check("Jev down: one try, no waiting", slept, [])
        c._jev_fails[0] = 0
        # eBay login down counts towards eBay being down
        c.ebay_token, c._ebay_fails[0], c._tok["v"] = real[4], 0, None
        c._env = lambda name: "x"
        c.urllib.request.urlopen = opener([http(503)] * (c.EBAY_ATTEMPTS + 1))
        try:
            c.ebay_token()
        except RuntimeError:
            check("eBay login outage counted", c._ebay_fails[0], 1)
        c.ebay_token, c._ebay_fails[0] = (lambda: "t"), 0
        jc.urllib.request.urlopen = opener([http(402)])
        try:
            c.decide("m", "s", {})
        except c.JevFailed as e:
            check("Jev 402 reads as BEAR-K01", fo.partial_problem(str(e)), "BEAR-K01")

        # rescue() reports eBay errors instead of dropping them
        errs = []
        retry_hard_reads.check_on_ebay.ebay_for, saved = (lambda t, quick=False: (None, "HTTPError")), check_on_ebay.ebay_for
        check("rescue: nothing found", retry_hard_reads.rescue({"candidates": [{"text": "0165-18", "role": "primary"}]}, "VW", errs), [])
        check("rescue: errors kept", bool(errs) and errs[0].endswith("HTTPError"), True)
        retry_hard_reads.check_on_ebay.ebay_for = saved
    finally:
        (c.time.sleep, jc.time.sleep, c.urllib.request.urlopen, jc.urllib.request.urlopen, c.ebay_token,
         jc.resolve_api_key) = real

    # A part that still fails is labelled by what failed, not always "eBay Lookup Unavailable".
    for e, want in [(c.JevFailed("Jev failed: JevAPIError: 503"), R.FAIL_JEV),
                    (RuntimeError("OpenRouter HTTP 503: down"), R.FAIL_MODEL),
                    (RuntimeError("OpenRouter call failed: TimeoutError"), R.FAIL_MODEL),
                    (RuntimeError("spend cap reached: $1.00"), R.FAIL_MONEY),
                    (c.JevFailed("OpenRouter HTTP 402 (Jev): no credit"), R.FAIL_MONEY),
                    (RuntimeError("eBay OAuth failed HTTP 500"), R.FAIL_UN),
                    (urllib.error.URLError("down"), R.FAIL_UN),
                    (KeyError("price"), R.FAIL_ERR)]:
        got = R.fail_cause(e)
        check(f"cause of {type(e).__name__}: {str(e)[:30]}", got, want)
        check(f"validator knows {got}", got.replace(" | ", " - ") in FAILURE_PATTERNS, True)

    # A reading whose eBay search failed, and nothing else found: eBay, not "no listing".
    saved = check_on_ebay.verify, retry_hard_reads.rescue
    R.check_on_ebay.verify = lambda s1, make: [{"text": "1K0615601", "cand": {"role": "primary"}, "listings": [], "make_hits": 0,
                                     "error": "HTTPError"},
                                    {"text": "1K0615GO1", "cand": {"role": "unclear"}, "listings": [], "make_hits": 0}]
    R.retry_hard_reads.rescue = lambda s1, make, errors=None: []
    try:
        line, tr = R.process("001.jpg", {"candidates": [{"text": "1K0615601", "role": "primary",
                                                         "legibility": "clear"}]}, "VW GOLF", "VW")
        check("eBay error + nothing found = eBay Lookup Unavailable", line, "001.jpg | " + R.FAIL_UN)
    finally:
        R.check_on_ebay.verify, R.retry_hard_reads.rescue = saved


bear_retry_checks()
check("error report lives in discord_posts.py only", hasattr(fo, "error_report"), False)
check("every code has a meaning and a fix", all(len(v) == 2 and all(v) for v in fo.ERRORS.values()), True)
# The final check's verdict in bear.log (run_steps/build_lines.py prints it): exit 2 is BEAR-V01 with the rows.
VLOG = ("Writing results.xlsx ...\nvalidator exit 2 | wrote results.xlsx\nAgent 3 output validation report\n"
        "File-level issues:\n  - line count deficit: 2 output lines vs 3 input lines\n\n"
        "Line (image='008.jpeg'):\n  [repaired] price normalized: '19' -> '19.99'\n"
        "  [MARKED]   part number '4F0820511B' not found among input records\n"
        "Line (image='002.jpeg'):\n  [repaired] price normalized\nrun cost $0.01\n")
code, flagged = fo.validator_problem(VLOG)
check("validator: exit 2 is V01", code, "BEAR-V01")
check("validator: only what was flagged", flagged.splitlines(),
      ["- line count deficit: 2 output lines vs 3 input lines",
       "Line (image='008.jpeg'): part number '4F0820511B' not found among input records"])
check("validator: a title over 80 is listed for the owner",
      fo.validator_problem("validator exit 2 | wrote results.xlsx\nLine (image='003.jpeg'):\n"
                           "  [MARKED]   title is 83 characters, over eBay's 80: shorten it by hand before listing\n"),
      ("BEAR-V01", "Line (image='003.jpeg'): title is 83 characters, over eBay's 80: shorten it by hand before listing"))
check("validator: V01 says a long title is one reason", "over eBay's 80 characters" in fo.ERRORS["BEAR-V01"][0], True)
check("validator: exit 0 is fine", fo.validator_problem("validator exit 0 | wrote results.xlsx\n"), (None, ""))
check("validator: the check crashing is not V01", fo.validator_problem("validator exit 1 | x\nTraceback ...\n"), (None, ""))
check("validator: no check ran", fo.validator_problem("crash"), (None, ""))

# Renaming: every photo people posted, in order, flags or not; other files and the bot's left out.
both = msg(files=["a.jpg", "b.HEIC", "clip.mov"])
photos, others = rn.all_photos([mark, p1, label, both, reply, msg(BOT, files=["r.jpg"])])
check("rename takes every photo", [a.filename for _, a in photos], ["IMG_1.jpg", "IMG_2.jpg", "IMG_4821.JPG", "a.jpg", "b.HEIC"])
check("rename leaves out other files", others, 1)
check("rename by content type", rn.is_image(NS(filename="photo", content_type="image/jpeg")), True)
check("rename names", [rn.new_name("MYSKU", i, f) for i, f in [(1, "IMG_4821.JPG"), (12, "x.webp"), (3, "noext")]],
      ["MYSKU-1.jpg", "MYSKU-12.webp", "MYSKU-3.jpg"])
check("zip names", [rn.zip_name("MYSKU", 1), rn.zip_name("MYSKU", 2)], ["MYSKU-1.zip", "MYSKU-2.zip"])
check("SKUs", [rn.name_problem(n) for n in ["MYSKU", "AB-12_c", "-x", "a b", "../x", "x" * 41, "", "x" * 201]],
      [None, None, None, None, None, None, "empty", "too_long"])
check("any SKU names the photos", [rn.new_name("My SKU: 1/2", 1, "a.JPG"), rn.zip_name("My SKU: 1/2", 1)],
      ["My SKU： 1／2-1.jpg", "My SKU： 1／2-1.zip"])
check("spaces around a SKU stay in its file name", rn.new_name("  MY SKU  ", 1, "a.JPG"), "  MY SKU  -1.jpg")
check("a SKU of only spaces is empty", rn.name_problem("   "), "empty")
# strip() may only decide that a blank SKU is empty (name_problem). It must never change the SKU that is kept.
tidy_sku = re.compile(r"\bsku\b\s*=\s*.*\.strip\s*\(|\.sku\.value\.strip\s*\(")
tidied = [f"{p.relative_to(ROOT)}:{n}: {line.strip()}"
          for p in sorted(ROOT.rglob("*.py")) if "__pycache__" not in p.parts
          for n, line in enumerate(p.read_text(errors="ignore").splitlines(), 1) if tidy_sku.search(line)]
check("nothing tidies a SKU with strip(); keep it exactly as typed", tidied, [])
MB = 1024 * 1024
files = [(f"S-{i}.jpg", 3 * MB) for i in range(1, 8)]
plan, big = rn.plan_zips(files, 10 * MB)
check("zips split in order", plan, [[0, 1, 2], [3, 4, 5], [6]])
check("every zip fits", all(sum(files[i][1] + 100 for i in z) < 10 * MB for z in plan), True)
plan, big = rn.plan_zips([("S-1.jpg", MB), ("S-2.jpg", 11 * MB), ("S-3.jpg", MB)], 10 * MB)
check("too big for any zip", (plan, big), ([[0, 2]], [1]))
check("nothing to zip", rn.plan_zips([], 10 * MB), ([], []))
import tempfile, zipfile  # noqa: E402
with tempfile.TemporaryDirectory() as d:
    src = Path(d) / "x.jpg"
    src.write_bytes(b"\xff\xd8" + b"x" * 5000)
    rn.write_zip(Path(d) / "S-1.zip", [(src, "S-1.jpg"), (src, "S-2.jpg")])
    z = zipfile.ZipFile(Path(d) / "S-1.zip")
    check("zip holds the renamed photos", z.namelist(), ["S-1.jpg", "S-2.jpg"])
    check("zip is stored, not compressed", {i.compress_type for i in z.infolist()}, {zipfile.ZIP_STORED})
    real = (Path(d) / "S-1.zip").stat().st_size
    check("zip size planned right", real <= 2 * (5002 + rn.ENTRY_BYTES + 2 * 7) + rn.END_BYTES, True)
line = rn.log_line("car-1", "Q184", "MYSKU", "posted", 6, 1, "/x")
check("log line", line.rstrip("\n").split("\t")[1:], ["car-1", "Q184", "MYSKU", "posted", "6", "1", "/x"])

# --- Shadow test (shadow.py, shadow_report.py) ---
import csv, io, json, subprocess, tempfile  # noqa: E402
check("label + location asked together", list(sh.questions(True)), ["label", "loc"])
check("location only", list(sh.questions(False)), ["loc"])
check("location choices", list(sh.LOC_Q["criteria"]), ["NF", "OF", "NR", "OR", "NONE"])
check("answers read", sh.answers({"answers": {"label": {"noul": 0.8}, "loc": {"choice": "NF", "probabilities": {"NF": 0.9}}},
                                  "usage": {"cost": 0.0001}}),
      {"label": 0.8, "loc": "NF", "loc_p": {"NF": 0.9}, "cost": 0.0001})
check("location-only answers", sh.answers({"answers": {"loc": {"choice": "OR", "probabilities": {"OR": 1}}}})["label"], None)
try:
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (3000, 1500), "white").save(buf, "JPEG")
    uri = sh.data_uri(buf.getvalue())
    import base64
    small = Image.open(io.BytesIO(base64.b64decode(uri.split(",", 1)[1])))
    check("photo shrunk to 800px", small.size, (800, 400))
except ImportError:
    pass   # Pillow is in the server's .venv; the plain Mac python may not have it


def srow(marker, run, n, flagged, model=sh.LABEL_MODEL, label=0.9, loc="NF", p=0.9, channel="car-1"):
    return {"channel": channel, "folder": f"Q{marker}", "marker": marker, "run": run, "n": n, "flagged": flagged,
            "url": f"https://discord.com/{marker}/{n}", "model": model, "label": label if model == sh.LABEL_MODEL else None,
            "loc": loc, "loc_p": {loc: p}, "cost": 0.0001}


rows = [srow(1, "a", 1, False, label=0.2), srow(1, "a", 2, True),            # first run of folder 1
        srow(1, "b", 1, False, label=0.1), srow(1, "b", 2, True, label=0.95),  # /run again: replaces run a
        srow(1, "b", 2, True, model=sh.LOC_MODELS[0], loc="NR", p=0.6),
        srow(1, "b", 3, False, label=0.92),                                  # next to the 💸 photo
        srow(2, "c", 1, True, label=0.4, loc="OF", p=0.5),                   # a 💸 photo it would miss
        srow(2, "c", 1, True, model=sh.LOC_MODELS[0], loc="OF", p=0.7)]
check("newest run of each folder only", sorted((r["marker"], r["run"]) for r in sh.latest_runs(rows))[:1], [(1, "b")])
check("old run dropped", any(r["run"] == "a" for r in sh.latest_runs(rows)), False)
check("folders and 💸 photos counted", sh.counts(rows), (2, 2))
check("same marker in another channel is another folder", sh.counts(rows + [srow(1, "z", 1, True, channel="car-2")]), (3, 3))
check("no note before the first 300", sh.pings_due(299, 0), None)
check("note at 300", sh.pings_due(300, 0), 1)
check("no second note at 450", sh.pings_due(450, 1), None)
check("second note at 600", sh.pings_due(610, 1), 2)
check("note every N set in .env", sh.pings_due(4, 0, every=3), 1)

with tempfile.TemporaryDirectory() as d:
    log = Path(d) / "shadow.jsonl"
    sh.append(log, rows[:4])
    with open(log, "a") as f:
        f.write('{"cut short')   # a crash mid-line is skipped
    sh.append(log, rows[4:])
    check("log read back", len(sh.read_log(log)), len(rows))
    review, script = Path(d) / "review.csv", ROOT / "discordbot" / "shadow_report.py"
    out = subprocess.run([sys.executable, str(script), str(log), "--review", str(review)],
                         capture_output=True, text=True)
    check("report runs", out.returncode, 0)
    check("report: folders and 💸 photos", "2 folders, 2 💸 photos" in out.stdout, True)
    check("report: a miss at 0.5", "| 0.5 | 1 of 2 | 1 | 0 |" in out.stdout, True)
    table = list(csv.DictReader(open(review)))
    check("review: one row per 💸 photo", len(table), 2)
    for r in table:
        r["truth"] = "NF" if r["folder"] == "Q1" else "OF"
    with open(review, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(table[0]))
        w.writeheader()
        w.writerows(table)
    out = subprocess.run([sys.executable, str(script), str(log), "--truth", str(review)], capture_output=True, text=True)
    check("report with truth runs", out.returncode, 0)
    # Luna: NF 0.9 (right, sure) and OF 0.5 (right, not sure). Jev: NR 0.6 (wrong) and OF 0.7 (right).
    check("report: Luna at 0.5", "| gpt-6-luna-decisions | 0.5 | 2 | 0 | 0 |" in out.stdout, True)
    check("report: Jev at 0.5", "| jev-1.13 | 0.5 | 1 | 1 | 0 |" in out.stdout, True)
    check("report: confirmed by Jev", "| jev-1.13 | 2 | 0 | 0 |" in out.stdout, True)
    if out.returncode:
        print(out.stderr)

# Up/down monitor (heartbeat.py): healthchecks.io URLs, and nothing is sent when it isn't set up.
URL = "https://hc-ping.com/abc"
check("heartbeat up URL", hb.ping_url(URL + "/"), URL)
check("heartbeat down URL", hb.ping_url(URL, "fail"), URL + "/fail")
check("heartbeat every 10 minutes", hb.EVERY, 600)
check("update failed names the step", "Python packages" in hb.update_failed_text("Python packages"), True)
_saved = {k: os.environ.pop(k, None) for k in ("BEAR_HEARTBEAT_URL", "DISCORD_TOKEN", "ERROR_CHANNEL_ID",
                                                "BEAR_KEEP_DAYS", "BEAR_MAX_RUNS", "BEAR_RUN_TIMEOUT")}
_env_file = hb.jev_client.ENV_FILE
with tempfile.TemporaryDirectory() as d:
    hb.jev_client.ENV_FILE = Path(d) / ".env"
    hb.jev_client.ENV_FILE.write_text("BEAR_HEARTBEAT_URL=PASTE_HERE\nDISCORD_TOKEN=\n")
    check("heartbeat placeholder is off", hb.setting("BEAR_HEARTBEAT_URL"), None)
    check("heartbeat off: no ping", hb.ping(), False)
    check("no token: nothing posted", hb.post_error("x"), False)
    hb.jev_client.ENV_FILE.write_text(f"BEAR_HEARTBEAT_URL={URL}\n")
    check("heartbeat URL read from .env", hb.setting("BEAR_HEARTBEAT_URL"), URL)
    # Whole-number settings, one reader for the bot and the website: a typo warns and uses the default.
    hb.jev_client.ENV_FILE.write_text("BEAR_KEEP_DAYS=30\nBEAR_MAX_RUNS=2 runs\n")
    check("number setting read from .env", hb.whole_number("BEAR_KEEP_DAYS", 14), 30)
    check("unset number setting uses default", hb.whole_number("BEAR_RUN_TIMEOUT", 7200), 7200)

    class Warnings(logging.Handler):
        def __init__(self):
            super().__init__()
            self.seen = []

        def emit(self, record):
            self.seen.append(record.getMessage())

    _warnings = Warnings()
    hb.log.addHandler(_warnings)
    try:
        check("number setting typo uses default", hb.whole_number("BEAR_MAX_RUNS", 2), 2)
    finally:
        hb.log.removeHandler(_warnings)
    check("number setting typo is logged", any("BEAR_MAX_RUNS" in w for w in _warnings.seen), True)
hb.jev_client.ENV_FILE = _env_file
os.environ.update({k: v for k, v in _saved.items() if v is not None})

# Update log: what changed since the last commit posted, a pull request under its own title, and
# the automatic version (VERSION's major.minor + merges since it last changed).
with tempfile.TemporaryDirectory() as d:
    g = lambda *a: subprocess.run(["git", "-C", d, "-c", "user.name=t", "-c", "user.email=t@t", *a],
                                  check=True, capture_output=True, text=True).stdout.strip()
    g("init", "-q", "-b", "main")
    Path(d, "VERSION").write_text("0.4.0\n")
    g("add", "VERSION"); g("commit", "-q", "-m", "Bump version to 0.4")
    first = g("rev-parse", "HEAD")
    for n, title in ((41, "Update log"), (42, "Faster runs")):
        g("checkout", "-q", "-b", f"pr{n}")
        Path(d, f"f{n}").write_text("x"); g("add", "."); g("commit", "-q", "-m", "work in progress")
        g("checkout", "-q", "main")
        g("merge", "-q", "--no-ff", f"pr{n}", "-m", f"Merge pull request #{n} from tamaugo/pr{n}\n\n{title}")
    Path(d, "g").write_text("x"); g("add", "."); g("commit", "-q", "-m", "A direct commit")
    _repo, hb.REPO = hb.REPO, Path(d)
    check("changes since last posted", hb.changes(first, "HEAD"), [(None, "A direct commit"), (42, "Faster runs"), (41, "Update log")])
    check("first update log: just the latest", hb.changes(None, "HEAD"), [(None, "A direct commit")])
    check("automatic version", hb.version(), "0.4.3")
    _channel, hb.update_channel = hb.update_channel, lambda: None
    state = Path(d) / "last"
    check("nowhere to post: nothing posted", hb.update_log(state), False)
    check("nowhere to post: kept for next time", state.exists(), False)
    state.write_text(g("rev-parse", "HEAD") + "\n")
    check("same code: nothing posted", hb.update_log(state), False)
    hb.REPO, hb.update_channel = _repo, _channel

# bear-send: the last @word is the channel, the rest is the message; nothing is posted unless both are there.
check("send: message and channel", sd.parse(["my", "message", "here", "@Example-Channel"]), ("my message here", "example-channel"))
check("send: one quoted argument", sd.parse(["my message here @example-channel"]), ("my message here", "example-channel"))
check("send: # works too", sd.parse(["hi", "#general"]), ("hi", "general"))
check("send: an @ in the middle is just text", sd.parse(["ask", "@bob", "later", "@general"]), ("ask @bob later", "general"))
check("send: no channel", sd.parse(["just", "words"]), ("just words", None))
check("send: no message", sd.parse(["@general"]), (None, "general"))
check("send: nothing typed", sd.parse([]), (None, None))
check("send: no channel is the usage line", sd.send(["just", "words"]), (sd.USAGE, False))
check("send: too long is refused before Discord", sd.send(["x" * 2001, "@general"])[1], False)
_channels, sd.text_channels = sd.text_channels, lambda: None
check("send: Discord out of reach", sd.send(["hi", "@general"])[1], False)
sd.text_channels = lambda: {"general": "1", "update-log": "2"}
check("send: unknown channel lists the real ones", sd.send(["hi", "@nope"]),
      ("No channel called nope. The channels are: general, update-log", False))
_post, hb._discord = hb._discord, lambda path, body=None, token=None: (posted.append((path, body)) or True)
posted = []
check("send: posts", sd.send(["hi", "there", "@update-log"]), ("Sent to #update-log.", True))
check("send: posted plain, nobody mentioned", posted, [("/channels/2/messages", {"content": "hi there", "allowed_mentions": {"parse": []}})])
sd.text_channels, hb._discord = _channels, _post

# Every offline test runs both on GitHub (each pull request) and in setup.sh (each server update)
setup_sh = (ROOT / "discordbot/deploy/setup.sh").read_text()
workflow = (ROOT / ".github/workflows/offline-tests.yml").read_text()
for t in sorted((ROOT / "tests").glob("test_*.py")):
    check(f"setup.sh runs {t.name}", f"tests/{t.name}" in setup_sh, True)
check("GitHub runs every test through tests/run_all.py", "python tests/run_all.py" in workflow, True)
check("run_all.py finds every test_*.py by itself", 'HERE.glob("test_*.py")' in (ROOT / "tests/run_all.py").read_text(), True)

# --- Upkeep (discordbot/upkeep.py): the usage log and summary, housekeeping, eBay calls, health ---
import upkeep as up  # noqa: E402
import os, tempfile, time, urllib.error  # noqa: E402
from datetime import datetime as _dt, timedelta as _td  # noqa: E402
store = Path(tempfile.mkdtemp(prefix="bear-upkeep-test-"))
wed = _dt(2026, 11, 18, 9, 30, tzinfo=up.UK)   # a Wednesday morning; that week started Monday 16 Nov
check("week starts on Monday", up.week_start(wed), _dt(2026, 11, 16, tzinfo=up.UK))
check("a Monday starts its own week", up.week_start(_dt(2026, 11, 16, 0, 5, tzinfo=up.UK)), _dt(2026, 11, 16, tzinfo=up.UK))
check("a Sunday is the end of its week", up.week_start(_dt(2026, 11, 22, 23, 0, tzinfo=up.UK)), _dt(2026, 11, 16, tzinfo=up.UK))


def at(when, kind="run", **f):
    (up.usage_dir(store)).mkdir(parents=True, exist_ok=True)
    with (up.usage_dir(store) / "usage.jsonl").open("a") as fh:
        fh.write(json.dumps({"t": when.timestamp(), "kind": kind, **f}) + "\n")


mon = _dt(2026, 11, 16, tzinfo=up.UK)
at(mon + _td(hours=10), parts=40, priced=36, cost=0.05)
at(mon + _td(days=1, hours=11), parts=10, priced=9, cost=0.02)
at(mon + _td(days=1, hours=12), parts=7, priced=0, cost=0.5, **{"de" + "v": True})  # old usage-log field: still not counted
at(mon + _td(days=1, hours=12, minutes=1), parts=3, priced=0, cost=0.4, test_mode=True)  # test mode: never counted
at(mon + _td(days=1, hours=13), kind="update")
at(mon + _td(days=2, hours=15), parts=99, priced=99, cost=9.0)                  # later on Wednesday: not yet
at(mon - _td(days=7) + _td(hours=10), parts=20, priced=20, cost=0.04)           # last week, Monday
at(mon - _td(days=7) + _td(days=3), parts=50, priced=45, cost=0.10)             # last week, Thursday
at(mon - _td(days=7) + _td(days=4), kind="update")
(up.usage_dir(store) / "usage.jsonl").open("a").write("not json\n")
(store / "part-id").mkdir()
(store / "part-id" / "spend.jsonl").write_text(json.dumps({"t": (mon + _td(hours=12)).timestamp(), "kind": "chat",
                                                          "cost": 0.01, "tag": "partid:1.jpg"}) + "\n")
s = up.summary(store, wed)
check("so far: Monday to now", (s["start"], s["end"], s["whole_week"]), (mon, wed, False))
check("so far: runs, parts, priced (no test-mode run, nothing from later)", (s["runs"], s["parts"], s["priced"]), (2, 50, 45))
check("so far: cost with #part-id", (round(s["cost"], 4), round(s["partid_cost"], 4), s["partid_photos"]), (0.08, 0.01, 1))
check("so far: compared with the same days last week", (round(s["last"]["cost"], 4), s["last"]["runs"], s["change"]), (0.04, 1, 100))
check("so far: updates this week", s["updates"], 1)
check("so far: a line per day so far", [(d["day"], d["runs"], round(d["cost"], 4)) for d in s["days"]],
      [("Mon 16 Nov", 1, 0.06), ("Tue 17 Nov", 1, 0.02), ("Wed 18 Nov", 0, 0)])
w = up.summary(store, mon + _td(days=7, minutes=5), whole_week=True)   # the next Monday: the week just ended
check("weekly: the whole week", (w["start"], w["end"], w["runs"], round(w["cost"], 4)), (mon, mon + _td(days=7), 3, 9.08))
check("weekly: against the whole week before", (round(w["last"]["cost"], 4), w["last"]["runs"], w["change"]), (0.14, 2, 6386))
check("weekly: seven days", len(w["days"]), 7)
check("nothing last week: no percent", up.summary(store, mon - _td(days=5))["change"], None)
check("record adds a line", up.record(store, "run", parts=1) and up.read_lines(up.usage_dir(store) / "usage.jsonl")[-1]["parts"], 1)
up.save_state(store, {"daily": "2026-11-17"})
check("state kept", up.load_state(store), {"daily": "2026-11-17"})

# Housekeeping: photos and zips of runs older than 4 days go; everything else, and newer runs, stay.
for name, days in (("old", 5), ("new", 3), ("busy", 9)):
    run = store / "car-1" / name
    for sub in ("photos", "zips", "results"):
        (run / sub).mkdir(parents=True)
        (run / sub / "f.bin").write_bytes(b"x" * 1000)
    (run / "photos.tsv").write_text("001.jpg\n")
    os.utime(run / "photos.tsv", (time.time() - days * 86400,) * 2)
(store / "renames" / "car-1" / "SKU" / "photos").mkdir(parents=True)   # too-big photos kept for the owner
check("housekeeping: one old run cleared", up.clear_old_photos(store, 4, busy=[store / "car-1" / "busy"]), (1, 2000))
check("housekeeping: what is left", sorted(str(p.relative_to(store / "car-1")) for p in (store / "car-1").glob("*/*")),
      ["busy/photos", "busy/photos.tsv", "busy/results", "busy/zips", "new/photos", "new/photos.tsv", "new/results",
       "new/zips", "old/photos.tsv", "old/results"])
check("housekeeping: renames untouched", (store / "renames" / "car-1" / "SKU" / "photos").is_dir(), True)
check("housekeeping: 0 days keeps everything", up.clear_old_photos(store, 0), (0, 0))

# eBay calls: run_steps/ebay_and_ai.py adds a byte per call, upkeep reads the count.
import ebay_and_ai as bc  # noqa: E402
cache_was, bc.CACHE = bc.CACHE, store
for _ in range(3):
    bc.count_ebay_call()
bc.CACHE = cache_was
check("eBay calls counted", up.ebay_calls(store), 3)
check("eBay calls: another day is its own count", up.ebay_calls(store, "2020-01-01"), 0)

# Health: the keys are checked through fakes here (no network); no key ever appears in the text.
def fake_get(answers):
    def get(url, key):
        a = answers[url.rsplit("/", 1)[1]]
        if isinstance(a, Exception):
            raise a
        return a
    return get


ok = up.openrouter(fake_get({"key": {"data": {"usage": 3.21, "limit": None, "limit_remaining": None}},
                             "credits": {"data": {"total_credits": 10, "total_usage": 5.8}}}), key="SECRET")
check("openrouter: works, spend and credit", (ok["ok"], ok["spent"], round(ok["left"], 2), ok["text"]),
      (True, 3.21, 4.2, "key works, $4.20 credit left"))
low = up.openrouter(fake_get({"key": {"data": {"usage": 9.9, "limit_remaining": 0.4}}, "credits": OSError("no")}), key="SECRET")
check("openrouter: nearly out of credit is a problem", (low["ok"], low["text"]), (False, "OpenRouter credit is nearly gone: $0.40 left"))
bad = up.openrouter(fake_get({"key": urllib.error.HTTPError("u", 401, "no", {}, None)}), key="SECRET")
check("openrouter: a refused key", (bad["ok"], "SECRET" in str(bad)), (False, False))
check("openrouter: unreachable", up.openrouter(fake_get({"key": TimeoutError()}), key="SECRET")["text"],
      "OpenRouter can't be reached (TimeoutError)")
rows = up.health(store, store, check_openrouter=lambda: ok, check_ebay=lambda: {"ok": False, "text": "eBay sign-in failed: x"}, limit=3)
check("health rows", [(r[0], r[1]) for r in rows], [("OpenRouter", True), ("eBay", False), ("eBay calls today", False), ("Disk", True)])
check("health: test mode checks no keys", [r[1] for r in up.health(store, store, test_mode=True)][:2], [None, None])

# The nightly update (autoupdate.py): updates only with new commits and no folder running
import autoupdate as au  # noqa: E402
import tempfile, time  # noqa: E402
A, B = "a" * 40, "b" * 40
check("nightly: nothing new", au.decide(True, True, A, A, 0, False)[0], False)
check("nightly: new commits, quiet", au.decide(True, True, A, B, 0, False), (True, f"new commits on discord-bear ({A[:12]} -> {B[:12]}): updating"))
check("nightly: a folder running waits", au.decide(True, True, A, B, 1, False), (False, "1 folder running: trying again tomorrow night"))
check("nightly: an update already waiting", au.decide(True, True, A, B, 0, True)[0], False)
check("nightly: off", au.decide(False, True, "", "", 0, False)[0], False)
check("nightly: no watcher installed", au.decide(True, False, A, B, 0, False)[0], False)
with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    check("nightly: no running folder", au.busy(d / "running"), 0)
    (d / "running").mkdir()
    (d / "running" / "1.json").write_text("{}")
    old = d / "running" / "2.json"
    old.write_text("{}")
    os.utime(old, (time.time() - 13 * 3600,) * 2)   # left over from a crash: not a folder working
    check("nightly: counts working folders, not leftovers", au.busy(d / "running"), 1)
    req = d / "update-request"
    check("nightly: no note waiting", au.waiting(req), False)
    req.write_text("x")
    check("nightly: note waiting", au.waiting(req), True)
    check("nightly: old note never picked up", au.waiting(req, now=time.time() + 46 * 60), False)
deploy = ROOT / "discordbot" / "deploy"
setup = (deploy / "setup.sh").read_text()
check("nightly: setup.sh installs and starts the timer", all(x in setup for x in (
    "bear-autoupdate.service", "bear-autoupdate.timer", "enable -q --now bear-autoupdate.timer")), True)
check("nightly: timer at 3am", "OnCalendar=*-*-* 03:00:00" in (deploy / "bear-autoupdate.timer").read_text(), True)
svc = (deploy / "bear-autoupdate.service").read_text()
check("nightly: check runs as bear, not root", ("User=bear" in svc, "autoupdate.py" in svc), (True, True))
check("nightly: leaves the same note /update leaves", au.STORAGE.name == "runs" and "update-request" in (deploy / "bear-update.path").read_text(), True)

# AGENTS.md (read by every assistant) points pull requests at the live branch, not the old main
agents = (ROOT / "AGENTS.md").read_text()
check("AGENTS.md: PRs into discord-bear", "gh pr create --base discord-bear" in agents, True)
check("AGENTS.md: never into main", "--base main" in agents, False)
check("AGENTS.md: says how to run every offline test", "python3 tests/run_all.py" in agents, True)

if fails:
    print("\n".join(fails))
    sys.exit(f"{len(fails)} failed")
print("all Discord bot checks passed")
