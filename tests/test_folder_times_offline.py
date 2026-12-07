"""Time five fixed parts through /run in four folders. See README.md for the comparison command."""
import argparse
from contextlib import ExitStack, redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from threading import Lock
from time import perf_counter, sleep
from unittest.mock import patch
import xml.etree.ElementTree as ET
from zipfile import ZipFile

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "run_steps"))
import run

CAR = "FORD FOCUS"
PARTS = dict(zip(("001.jpg", "002.jpg", "003.jpg", "004.jpg", "005.jpg"),
                 ("Fuel Pump", "Door Handle", "Oil Cooler", "Door Lock", "Window Switch")))
CASES = ("Clear numbers", "One slow read", "Checked numbers", "Possible matches")


def number(photo):
    return "BM51" + Path(photo).stem


def reading(photo):
    return {"part_description": PARTS[photo], "candidates": [{"text": number(photo), "role": "primary"}]}


def listings(photo, count):
    base = 100000000000 + int(Path(photo).stem) * 10
    return [{"itemId": str(base + i), "title": f"{CAR} {PARTS[photo]} {number(photo)}",
             "condition": "Used", "price": {"value": "24.99"}, "leafCategoryIds": ["12345"],
             "itemWebUrl": f"https://www.ebay.co.uk/itm/{base + i}"} for i in range(count)]


class Services:
    """Fixed service replies and waits. Record the first eBay search against the folder clock."""
    def __init__(self, case):
        self.case = case
        self.first_search = None
        self.lock = Lock()

    def search_started(self):
        with self.lock:
            if self.first_search is None:
                self.first_search = perf_counter()

    def search(self, query):
        self.search_started()
        sleep(0.04)
        photo = next(photo for photo in PARTS if number(photo) == query)
        return listings(photo, 3)

    def search_by_photo(self, path):
        self.search_started()
        sleep(0.04)
        return listings(path.name, 1)

    def chat(self, model, messages, *, tag, **kwargs):
        sleep(0.015)
        if tag.startswith("s1:"):
            photo = tag.split(":", 1)[1]
            if self.case == "One slow read" and photo == "005.jpg":
                sleep(0.20)
            reply = reading(photo)
            if self.case == "Possible matches":
                reply["candidates"] = []
        elif tag == "visual_gate":
            return "YES", {}
        elif tag == "title_language":
            reply = {"not_english": []}
        elif tag == "clean_names":
            items = json.loads(messages[-1]["content"].rsplit("Items:\n", 1)[1])
            reply = {"names": {key: next(name for name in PARTS.values() if name in item["title"])
                               for key, item in items.items()}}
        else:
            raise AssertionError(f"Unexpected model request {tag}")
        return json.dumps(reply), {}

    def decide(self, state, questions, tag):
        sleep(0.015)
        if tag == "best_title":
            return {"answers": {"title": {"type": "choice", "choice": "T1", "confidence": 1.0}}}
        return {"answers": {key: {"type": "noul", "noul": 1.0} for key in questions}}


def check_spreadsheet(path, case):
    with ZipFile(path) as book:
        sheet = ET.fromstring(book.read("xl/worksheets/sheet1.xml"))
    rows = sheet.findall(".//{*}sheetData/{*}row")[1:]
    if len(rows) != len(PARTS):
        raise AssertionError(f"{case}: expected five rows, got {len(rows)}")
    for row, photo in zip(rows, PARTS):
        cells = ["".join(cell.itertext()) for cell in row.findall("{*}c")]
        title = f"{CAR} - {PARTS[photo]}"
        if case != "Possible matches":
            title += " " + number(photo)
        expected = [title, "24.99", "12345", listings(photo, 1)[0]["itemWebUrl"], photo]
        if cells != expected:
            raise AssertionError(f"{case}: {cells!r} differs from {expected!r}")


def measure(root, case):
    photos, output = root / "photos", root / "result"
    photos.mkdir()
    for index, photo in enumerate(PARTS):
        image = Image.new("RGB", (1600, 1200), (80 + index * 20, 100, 120))
        ImageDraw.Draw(image).text((100, 100), number(photo), fill="white")
        image.save(photos / photo)
    args = ["run.py", str(photos), CAR, str(output)]
    if case == "Checked numbers":
        saved = root / "checked.json"
        saved.write_text(json.dumps({p: reading(p) for p in PARTS}))
        args.extend(["--s1", str(saved)])
    services = Services(case)
    log = io.StringIO()
    with ExitStack() as stack:
        stack.enter_context(patch.dict(os.environ, BEAR_TEST_SET="off", BEAR_NULL_PART_ID="off",
                                       BEAR_NO_NUMBER="off", BEAR_NAME_MODEL=""))
        for module, attr, value in (
            (sys, "argv", args), (run.c, "CACHE", root), (run.s1m, "READS", root / "reads"),
            (run.c, "LEDGER", root / "spend.jsonl"), (run.c, "chat", services.chat),
            (run.c, "jev", services.decide), (run.c, "ebay_search_raw", services.search),
            (run.possible_matches, "search_by_image", services.search_by_photo),
        ):
            stack.enter_context(patch.object(module, attr, value))
        stack.enter_context(patch("urllib.request.urlopen", side_effect=AssertionError("Unexpected network call")))
        stack.enter_context(redirect_stdout(log))
        stack.enter_context(redirect_stderr(log))
        start = perf_counter()
        run.main()
        elapsed = perf_counter() - start
    check_spreadsheet(output / "results.xlsx", case)
    if services.first_search is None:
        raise AssertionError(f"{case}: missing eBay search")
    return services.first_search - start, elapsed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeat", type=int, default=1, help="fresh five-part folders per case")
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error("--repeat must be positive")
    for case in CASES:
        samples = []
        for _ in range(args.repeat):
            with TemporaryDirectory() as folder:
                samples.append(measure(Path(folder), case))
        first, total = zip(*samples)
        print(f"{case:18} | 5 parts | first eBay search {median(first):.3f}s | "
              f"spreadsheet ready {median(total):.3f}s | totals " + ", ".join(f"{t:.3f}s" for t in total))
    print(f"All four folder timing tests passed ({args.repeat} run(s) each).")


if __name__ == "__main__":
    main()
