# Compare BEAR with Blood

BEAR uses Python by default. For a local comparison, set `BEAR_BLOOD=on` after building the library. Python loads the library once per process so it can pass a group of listings or rows straight to Blood. Starting a new program for each part took longer than the calculation on small folders.

## Build and check

Use [Blood](https://github.com/anomalyco/blood) 0.0.28, Clang 16 or newer on Linux, and the usual BEAR test dependencies. From the repo root run

```sh
(
  cd run_steps/bear_blood &&
  blood check && blood test && blood lint &&
  blood build bear --release --emit cdylib -o bear.so
)
python3 tests/run_all.py
BEAR_BLOOD=on python3 tests/run_all.py
BEAR_BLOOD=on python3 tests/time_blood.py
```

Rebuild after source changes. The compiled file stays out of git. With the switch on, a missing library stops startup so a comparison cannot silently measure Python twice. Leave the switch unset to use Python alone. The server needs no new software.

## What the numbers cover

The final command prints median milliseconds for 20, 100 and 1,000 parts. Each comparison uses the same made-up input on both paths, skips one warm-up, then alternates which goes first for 21 pairs. A speedup above 1 means less time with Blood. The timer includes moving data between Python and Blood and excludes program startup, live services and disk reads. The results must agree on every pass. The separate tasks have different inputs and their times do not add up to a folder run.

| File | Work timed |
|---|---|
| `check_on_ebay.py` | Match the number against 20 returned listings per part, with searches replaced by local data. |
| `pick_and_price.py` | Check scores and conditions, group prices and return every listing eligible for the title. Jev's title choice is left out. |
| `listing_title.py` | Lay out titles and shorten long ones without cutting a part name or number. |
| `write_spreadsheet.py` | Build the workbook in memory, including links and compression. Compare each uncompressed file so ZIP timestamps do not matter. |
| `parts_db.py` | Split titles into car, part name and number before database insertion. |

The library has no network, database or file access. The Python code still makes model calls and writes files. It handles small batches, unusual prices, non-ASCII listing searches and complex titles on import. Amounts in Blood are whole pence. The minimum applies only after voting. Titles are shortened by character count. Spreadsheet cells keep their original styles and links. The tests cover shaded rows, the extra tab and rejected listings.

The timing comparison checks agreement on supplied inputs. Changes to picking or pricing also need scored runs on hand-checked parts before merging. See [side-by-side runs](side-by-side-runs.md).
