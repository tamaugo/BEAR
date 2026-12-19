# The parts database

Every part from the listing sheets and every part photo, in one place you can see, search and change. It is one
SQLite file (the most widely used kind of database: free, no server, opens in any SQLite app) with a web page on top.

## Where things are

Everything is in `~/bear-parts/` on the dev box, outside git because the photos are big:

| Where | What |
|---|---|
| `photos/<car>/<folder>/` | The part photos, exactly as uploaded, such as `photos/KIA VENGA/Q179 KVENGA-1 13-12/`. A folder whose car isn't in any sheet goes under `Other cars/` |
| `spreadsheets/` | A copy of every listing sheet that was read in |
| `suggestions/` | The AI's photo suggestions, one file for each photo folder |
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
- **Match photos:** says which photos show which line (see below).
- **Check suggestions:** the AI's photos for each line, to say yes or no to (see below).
- **Changes:** what was changed, when, what it was before, and **Undo**.

## Matching photos to lines

1. **Add folders:** drag folders of part photos onto the page (several at once is fine). Adding a folder again only adds
   what is missing. Folders copied straight into `photos/` are found with **Look for new photos**.
2. Pick a folder at the top. Its photos are on the left, the chosen one is large in the middle, and the lines the sheet
   says came from that folder are on the right. For the rest, tick **Show lines from every folder**, search,
   and press Enter to go back to the keys. Once matched, a line shows with that folder.
3. Pick a line, go through the photos and press **X** on each one that shows it.

| Key | What it does |
|---|---|
| ↑ ↓ | Previous or next photo |
| ← → | Previous or next line |
| X (or ⌘X) | Match the photo to the line and go to the next photo; on a photo already matched to that line, take it off |
| M | Make it the line's **main photo** |
| N | Not needed |
| Enter | Next line with no photo |
| O, S | Add folders, download the main photos |

A line can have many photos but one **main photo**: the one BEAR is given, since BEAR prices a part from one photo. The
first photo matched is the main one until another is chosen. **Download main photos** saves a folder's main photos as a
zip, which the BEAR website takes as it is.

## Checking the AI's suggestions

An AI has looked through the folders and suggested which photos show which line. **Check suggestions** asks about one
line at a time: the main photo it chose is large, the line's other photos are underneath, and the line's own number is
shown above the number the AI read. Nothing is matched until you say yes.

| Key | What it does |
|---|---|
| Y | **Yes:** match these photos to the line and go to the next line |
| N | **No:** match nothing. The line isn't asked about again; match it by hand in **Match photos**. A line with no suggested photo does come back if a later file has one for it |
| ↑ ↓ | Look at the line's other photos |
| M | Make the photo you are looking at the main one |
| X | Leave the photo you are looking at out, or put it back |
| ← → | Previous or next line, without answering |
| U | Undo your last answer, back to when the page was opened. Older ones are in **Changes** |

- **Lines to look at closely come first**, with the reason in red: the number read isn't the line's number, the AI wasn't
  sure, or no photo was found. It isn't always a mistake: many are extra codes on parts listed without a number.
- **Work already done is never changed.** A photo that is on another line, or marked not needed, is left alone, and a line
  that already has photos can't be answered.
- **Yes is only about the photos.** It doesn't tick **Checked**, which also covers the name, number and price.
- Stop whenever you like: every answer is saved, and the page opens at the next line without one.
- A new file put in `suggestions/` shows up when the page is reloaded. The top of `photo_suggestions.py` shows its layout.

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
  by its Q number and the car code in the photo folder's name (`MCX5MK1-1`), or its car's folder in `photos/`.
- **HEIC photos are refused**, because the BEAR website can't open them. Save them as JPG first.
- **An uploaded photo never replaces another.** A different photo with the same name is kept as `IMG_1 (2).JPG`.
- **Whether a number differs is worked out each time**, from the line as it is now, because lines get corrected after
  the suggestions were made. Spaces, dots and dashes don't count, but a missing letter on the end does.
- **It doesn't feed the scorer.** Side-by-side runs still read `docs/hand-checked-answers.jsonl`.

Test: `python3 tests/test_parts_database_offline.py`.
