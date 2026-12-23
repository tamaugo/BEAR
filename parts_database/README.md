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

- **Parts:** search and filter; change any box and it saves straight away; tick several parts to change them together.
  **Checked** can only be cleared here, because a line is confirmed in **Check parts**. Changing a checked line's name,
  number, price or **Number on photo** clears its tick. **Download for Excel** saves every part.
- **Match photos:** says which photos show which line (see below).
- **Check suggestions:** the AI's photos for each line, to say yes or no to (see below).
- **Check parts:** each line beside its photos, to confirm, correct or skip (see below).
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

## Checking each line against its photo

**Check parts** asks about one line at a time: its main photo is large, and beside it are the original listing, as the
sheet had it, and boxes for the right name, number and price. It has every line with a main photo, in the folder that
photo is in. A line with no photo has to be matched first: the top says how many there are, for the folder you picked or for
all of them. A line whose sheet names no folder you have photos of is only counted under **All folders**.

1. Pick a folder at the top, or go through them all.
2. Look at the photo. Scroll, or press **+**, to zoom in on the number, and drag to move around. The part's other photos are underneath.
3. Put the name, number or price right if it is wrong. A box that differs from the sheet has a blue edge. Leave the
   number empty if the part has no usable number.
4. Say whether the part number can be read **in the main photo**, because that is the photo BEAR is given.
5. Press **Confirm** (it says **Save correction** once you have changed something), or **Skip** if you aren't sure.

| Key | What it does |
|---|---|
| 1, 2, 3 | The number is readable, hard to read, or there is no number |
| Y | Confirm or save the correction, mark the line **checked**, and go to the next line not checked yet |
| S | Skip: the line is **not** checked, and its name, number and price stay as they were. Only the note and what you said about the number are saved |
| U | Undo your last answer and go back to that line. It also works after a reload. Press it again for the one before |
| K | Next skipped line |
| E | Type in the boxes. Tab goes to the next box, Enter goes back to the keys |
| ↑ ↓ | The part's other photos |
| ← → | Previous or next line, without answering |
| + − 0 | Zoom in, zoom out, whole photo |

- **Stop whenever you like.** Every answer is saved, and the same browser opens the same folder and line again. Anything
  typed but not saved is still in the boxes, marked **Not saved yet**.
- **Confirm waits until the main photo has been shown** and you have said whether the number can be read.
- **A line changed somewhere else since the page was loaded is refused**, so you never confirm something you didn't see.
- **If a line gets its first main photo, or another one, it has to be looked at again.** A checked line goes back to not
  checked, and on any line the answer about the number is cleared, saved or not. A skipped line stays skipped.
- **If a checked line's name, number, price or answer about the number is changed in Parts, it has to be checked again**,
  because nobody has compared the new one with the photo. Undoing the change puts the check back.
- **Undo puts a line back as it was just before that answer.** It is refused, with the reason, if:
  - a box that answer changed has been changed again;
  - it would bring a check back, but the name, number, price, number answer or main photo isn't exactly what was confirmed
    in **Check parts**;
  - it would bring back an answer about the number for a main photo the line no longer has.

  So a change to the name, number, price or number answer from before a check can't be undone until the check is. An older
  photo change can be, but if that changes the main photo, the line has to be checked again. A changed note doesn't matter,
  unless the answer changed the note too.
- **If your last answers can't be undone any more, U says so first**: how many lines, which ones, and the older answer it
  would undo instead. Press it again to undo that one. To put the others right, check those lines again.

To try it without touching the real database, set `BEAR_PARTS_HOME` to an empty folder, read in a small sheet and add some photos.

## What the boxes mean

| Box | Choices |
|---|---|
| Use for | **testing** (run BEAR against it), **exam** (kept back, never looked at while writing fixes), **keep only** (kept, never tested), not decided |
| Number on photo | **readable**, **hard to read**, **no number**, not looked. This is about the photo: the sheet can have a number the photo doesn't show |
| Checked | **yes**: a person has checked the part against its photo. **skipped**: a person looked and wasn't sure (a dash in the **Parts** tick box). Otherwise no. Only **Check parts** sets yes or skipped; unticking it in **Parts**, or changing the line's answer there, sets no |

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
- **Only a person can mark a line checked.** Nothing does it automatically: not a yes to a photo suggestion, not reading a
  sheet in. Only **Check parts** can do it, because it shows the photo and asks about the number. The page's server refuses
  it from **Parts**, for one line or many, and undo only brings back a check made in **Check parts**. A tick made in
  **Parts** by an older version is left as it is: to confirm that line properly, untick it and check it.
- **It doesn't feed the scorer.** Side-by-side runs still read `docs/hand-checked-answers.jsonl`.

Test: `python3 tests/test_parts_database_offline.py`.
