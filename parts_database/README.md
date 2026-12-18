# The parts database

Every part from the listing sheets and every part photo, in one place you can see, search and change. It is one
SQLite file (the most widely used kind of database: free, no server, opens in any SQLite app) with a web page on top.

## Where things are

Everything is in `~/bear-parts/` on the dev box, outside git because the photos are big:

| Where | What |
|---|---|
| `photos/<car>/<folder>/` | The part photos, exactly as uploaded, such as `photos/KIA VENGA/Q179 KVENGA-1 13-12/`. Put new folders here |
| `spreadsheets/` | A copy of every listing sheet that was read in |
| `parts.db` | The database |
| `backups/` | A copy of the database for each day it was changed |

Photos are never moved, renamed or deleted by the database. A photo marked **not needed** is only labelled.

## Using it

```
python3 parts_database/parts_db.py import "<sheet>.xlsx"   # read a listing sheet in
python3 parts_database/serve_database.py                   # the page, on http://127.0.0.1:8770
```

It needs Pillow (`requirements.txt`) to show photos. Set `BEAR_PARTS_HOME` to keep the data somewhere else.

- **Parts:** search and filter; change any box and it saves straight away; tick several parts to change them together;
  **Download for Excel** saves every part.
- **Photos:** press **Look for new photos** after adding folders, then mark each photo useful or not needed and say
  which part it is. The parts offered are the ones the sheet says came from that folder.
- **Changes:** what was changed, when, what it was before, and **Undo**.

## What the boxes mean

| Box | Choices |
|---|---|
| Use for | **testing** (run BEAR against it), **exam** (kept back, never looked at while writing fixes), **keep only** (kept, never tested), not decided |
| Number on photo | **readable**, **hard to read**, **no number**, not looked. This is about the photo: the sheet can have a number the photo doesn't show |
| Checked | A person has checked the part against its photo |

## Why it works this way

- **Reading the same sheet in twice is safe.** Rows already in are left alone, so edits aren't lost. A row is known by
  the sheet's file name and row number, so don't re-sort a sheet and read it in again under the same name.
- **The part number comes from the end of the title** by fixed rules, no AI. The title itself is kept as written;
  changing the part name or number doesn't rewrite it.
- **The sheet often gives only "Q212" for a folder**, and two cars can share a Q number, so a part is matched to a folder
  by its Q number and its car's folder in `photos/`.
- **It doesn't feed the scorer.** Side-by-side runs still read `docs/hand-checked-answers.jsonl`.

Test: `python3 tests/test_parts_database_offline.py`.
