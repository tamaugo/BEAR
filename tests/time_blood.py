"""Compare Python with Blood on identical generated listings, without model or eBay calls.

Build first (docs/blood.md), then run BEAR_BLOOD=on python3 tests/time_blood.py.
Output is CSV. A difference stops the comparison before the affected timing is printed.
"""
import csv, io, random, statistics, sys, time, zipfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "run_steps"))
sys.path.insert(0, str(ROOT / "parts_database"))
import bear_blood, check_on_ebay, listing_title, parts_db, pick_and_price, write_spreadsheet


def examples(n):
    rng = random.Random(1729)
    car = listing_title.car_details("MERCEDES-BENZ SPRINTER W906 MK3 2014 2.1 DIESEL 6 SPEED MANUAL OM651")
    names = ["Off Side Rear Window Regulator Motor", "Front Brake Caliper", "Oil Pump",
             "Near Side Front Suspension Control Arm", "Rear Door Handle Assembly"]
    titles, rows, groups, inputs = [], [], [], []
    for i in range(n):
        name = names[i % len(names)]
        code = f"AB{i:06d}CD"
        title = f"MERCEDES SPRINTER W906 2014 - {name} {code}"
        titles.append(title)
        inputs.append((car, "engine", name, code))
        url = f"https://www.ebay.co.uk/itm/{i}?a=1&b=2"
        rows.append((i+1, [title, "49.99", "00341", url, f"{i}.jpg"], False))
        items, scored = [], []
        for j in range(20):
            value = rng.choice(["49.99", "50.00", "10.95", "59.00", "34.99", "120.00", "99.99"])
            item = dict(itemId=str(j), title=title if j % 4 else "Other part",
                        condition="Used" if j % 5 else "New", price={"value": value})
            items.append(item)
            if j % 4:
                scored.append((item, rng.choice([0.19, 0.2, 0.8, 1.0])))
        groups.append((code, items, scored))
    return titles, rows, groups, inputs


def unpack(workbook):
    # ZIP timestamps can differ. Compare every enclosed file including styles and links.
    with zipfile.ZipFile(io.BytesIO(workbook)) as archive:
        return [(name, archive.read(name)) for name in archive.namelist()]


def workloads(n):
    titles, rows, groups, inputs = examples(n)
    answers = {code: items for code, items, _ in groups}
    with patch.object(check_on_ebay.c, "ebay_search_raw", answers.__getitem__), \
            patch.object(check_on_ebay.c, "all_at_once", lambda fn, jobs, workers: list(map(fn, jobs))), \
            patch.object(pick_and_price, "best_title", lambda items, *a, **kw: (items, {})):
        yield "check_on_ebay.py", lambda: [check_on_ebay.ebay_for(code) for code in answers]
        yield "pick_and_price.py", lambda: [pick_and_price.pick_listing(scored) for _, _, scored in groups]
    yield "listing_title.py", lambda: [listing_title.listing_title(*args) for args in inputs]
    yield "write_spreadsheet.py", lambda: write_spreadsheet.build_xlsx_bytes(rows)
    yield "parts_db.py", lambda: parts_db.split_titles(titles)


def compare(fn, trials):
    times = {False: [], True: []}
    for i in range(trials + 1):
        results = {}
        for enabled in ((True, False) if i % 2 else (False, True)):
            with patch.object(bear_blood, "enabled", enabled):
                start = time.perf_counter_ns()
                result = fn()
                elapsed = time.perf_counter_ns() - start
                results[enabled] = unpack(result) if isinstance(result, bytes) else result
                if i:
                    times[enabled].append(elapsed / 1e6)
        if results[False] != results[True]:
            raise AssertionError("Python and Blood results differ")
    return [statistics.median(times[mode]) for mode in (False, True)]


def main():
    if not bear_blood.enabled:
        sys.exit("Build the library and set BEAR_BLOOD=on (docs/blood.md)")
    out = csv.writer(sys.stdout)
    out.writerow(["file", "parts", "trials", "python_ms", "blood_ms", "speedup"])
    for n in (20, 100, 1000):
        for name, fn in workloads(n):
            python, blood = compare(fn, 21)
            out.writerow([name, n, 21, f"{python:.5f}", f"{blood:.5f}", f"{python/blood:.2f}"])


if __name__ == "__main__":
    main()
