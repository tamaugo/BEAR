# Null part answer key

The right answer for each **null part** photo in the test set, so BEAR's accuracy on null parts is
measured, not guessed. `run_steps/score_null_parts.py` reads this file and scores a run against it
(see "Scoring a run" below). An assistant drafts each row; the owner checks it and puts **yes** in
Confirmed.

## The rule

A line is **right** when its listing is the same kind of part for the same car model. Side and
front/rear don't matter. A different model or generation is wrong, and so is a pair, a set, a bigger
assembly or a small piece of the part.

## Layout

One row per photo in the table under "Answers". The columns, in this order:

| Column | What goes in it |
|---|---|
| Photo | The photo's name as it was uploaded (`IMG_3931.JPG`; a photo from a zip by its own name in the zip), or its name in the run (`004.jpg`) |
| Car | The channel's car, as in the channel name (`MAZDA 6 MK2 2008 2.5 PETROL`). Its make and model pick the run when two runs have a photo with the same name |
| Part | What the part is, in plain words (`exterior door handle`) |
| Right listings | eBay item numbers (from the listing's link) that are right, separated by commas. Any one of them is right whatever its title says |
| Right words | Words a right listing's title has. Groups separated by `;`: a title is right when it has every word of one group (any order). Spelling with a hyphen or a space doesn't matter (`CX-5` = `CX5` = `CX 5`), and a word of 4 or more letters also matches its longer forms (`handle` matches `HANDLES`) |
| Wrong words | Words that make a title wrong even when it has the right words (another generation, `pair`, `set`), separated by commas. A word under 4 letters (`MK2`) must be a whole word |
| Confirmed | `yes` once the owner has checked the row; anything else counts as not yet confirmed |

Each row needs right listings or right words (or both), or it can't be scored. Example:

```
| IMG_1234.JPG | MAZDA 6 MK2 2008 2.5 PETROL | exterior door handle | 226512345678 | door handle; door pull | MK3, pair, set | yes |
```

## Scoring a run

On the server (the runs are only there), read-only:

```
sudo /opt/bear/.venv/bin/python /opt/bear/run_steps/score_null_parts.py /opt/bear/docs/null-part-answer-key.md /var/lib/bear/runs/<channel>-<id>/<folder>-<date-time> [more run folders]
```

For each photo it says **right**, **wrong**, **fallback** (no line: BEAR wasn't sure), **error** (a service
was down) or **missing** (the photo is in none of the runs), and for right, wrong and fallback whether
the right listing was among the listings BEAR found. Possible matches are matched by their title only
for now (their run notes don't keep the listing number), so for a fallback whose answer is only right
listings, "found" can be missed. The summary at the top can be pasted into an issue.
The target is at least 95% of filled lines right.

## Answers

| Photo | Car | Part | Right listings | Right words | Wrong words | Confirmed |
|---|---|---|---|---|---|---|
