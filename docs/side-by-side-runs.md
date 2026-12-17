# Side-by-side runs: is a change to BEAR better or worse?

`run_steps/side_by_side.py` runs **two versions of BEAR on the same hand-checked test parts on the same day**,
scores both against the owner's answers and prints a scorecard. It is how a change to how BEAR reads, picks,
prices or names is proved before it is merged ([live-test-plan.md](live-test-plan.md), step 3). It is run by
hand, never by the bot.

## What it needs

- **The hand-checked answers**: `docs/hand-checked-answers.jsonl` (made with the Mac review app,
  `review_parts/`). Only rows with `confirmed: yes` are used. Every answer is checked by a person.
- **The part photos**: a folder (any layout, any depth) that holds them. Each photo is found by its
  `photo_sha256`, so two folders' `IMG_0001.JPG` never mix. A photo that isn't found is left out and named.
- **The demo keys** in the environment: `OPENROUTER_API_KEY`, `EBAY_APP_ID`, `EBAY_CERT_ID`. Use the demo eBay key,
  never the live one. The runner never reads `.env`.
- The Python that runs BEAR (Pillow and the other `requirements.txt` packages).

## The three sets of test parts (`--parts`)

| `--parts` | Which answers | Use |
|---|---|---|
| `fast` | working parts marked `"fast_check": true` (Tier 1, 30–40 parts) | while working on a fix, ~10–15p |
| `working` | every working part (Tier 2) | once, before a change that passed `fast` is merged |
| `exam` | the held-out exam parts (Tier 3) | only at a milestone (95%, 98%), with `--milestone`. Never while writing fixes |

The exam parts are never mixed into `fast` or `working`. A part joins the fast check when its answer row gets
`"fast_check": true`.

## Running it

First without `--go`. That only prints what it would run and the estimated cost, and spends nothing. Show the
owner the estimate and wait for their yes before the live run.

```
set -a; . <file with the demo keys>; set +a
python3 run_steps/side_by_side.py --before origin/discord-bear --after <branch> --photos <photo folder> --parts fast
python3 run_steps/side_by_side.py --before origin/discord-bear --after <branch> --photos <photo folder> --parts fast --go
```

`--cap` is the most both versions may spend together in one command, in pounds (default £1). Each car's run gets
what is left as its spend cap (`BEAR_RUN_CAP_USD`), and the runner stops before the next car once the cap is
reached. Spend from earlier commands that day doesn't count against it. Costs
are logged in dollars and shown in pence at the live test plan's rate (77p to the dollar).

Each version runs from its own copy of its code (`git archive`, so no checkout is touched), with that
version's own default settings: any `BEAR_` setting in your shell is left out, so a version that had null part
ID off by default runs with it off. The part number test set is off.

## What is saved, and what is reused

Everything goes under `runs/side-by-side/` (not in git):

| Where | What |
|---|---|
| `<day>/<parts>/<commit>/<car>/run/` | one version's run of one car: `results/`, `spend.jsonl` (the call log), `run.log`, `done.json` (run time) |
| `<day>/<parts>/scorecard-<before>-<after>.md` | the scorecard |
| `code/<commit>/` | that version's code |
| `photos/<day>/<parts>/<car>/` | the part photos, one folder per car |
| `cache/` | the saved photo reads and eBay searches both versions share |

- **One baseline a day.** A version already run today on the same parts is scored from its saved runs. Run
  `discord-bear` once in the morning, and each branch compared with it that day costs only the branch's run.
- **Saved reads and eBay searches are shared.** A photo read is reused only for the same photo bytes, model,
  prompt, car and `READ_VERSION` (`run_steps/read_photos.py`), so a change to the photo read's prompt or model gets
  fresh reads. A change to how the read is done in code must bump `READ_VERSION`, or the other version's saved
  reads are reused. An eBay search is reused for 24 hours, so both
  versions see the same listings and eBay's changes can't fake a better score. The other model calls (Jev, null
  part ID, the photo check) are made fresh by each version.
- The **cost per part** on the scorecard is given as if no saved read had been reused, so a version that ran
  second doesn't look cheaper than it is. Its **run time** isn't corrected: the version run second is faster.
- A run that didn't get through every part (the spend cap, OpenRouter credit, a bad key, a crash) is never kept
  as finished: that car is left out of the scorecard and run again from scratch next time.
- A part added to the answers after the day's baseline was run isn't in it: the scorecard says how many test parts
  were scored on both ("38 of 40").

## The scorecard

```
| | Before | After |
| **Fully right** | 45% | 52% |     priced + right part + right number + clean title
| Priced | ...                       a line with a price (FAILED rows and fallbacks are not)
| Right part | ...                   the line's part name has every word of the hand-checked name
| Right number | ...                 of the rows with a number to judge
| Clean title | ...                  within 80 characters, no car-card label (ENGINE CODE) left in
| Cost per part | 0.36p | 0.41p |
| Run time | 6m 10s | 5m 02s |
```

Under the table: what each version spent today, and how many parts each lost to a service being down (eBay, Jev,
a model), which is not BEAR's fault.

Then **Fixed**: every part that went from not right to right. **Got worse**: every part that went from right to
not right. **Changed, not right either time**: every other part whose line changed. Each shows both versions' lines. Last, **Still not right, by cause** for each version. A row's cause
is the first thing that went wrong, in the order the `/run` steps go:

| Cause | Means |
|---|---|
| not priced: a service was down | no priced line: eBay, Jev or a model was down (not BEAR's fault) |
| not priced: right number never read | no priced line, and the photo read never had the right number |
| not priced: right number read | no priced line, though the photo read had the right number |
| not priced: null part | a null part with no priced line (a FAILED row or a fallback) |
| number on a null part | the part has no number to list, the line has one |
| look-alike swap | the line's number is one or two letters off the right one |
| right number read, another used | the photo read had the right number, the line has another or none |
| wrong read | the photo read never had the right number |
| bad part name | right number, but the part name isn't the hand-checked one |
| null part ID guess | a null part priced as the wrong part (by its right listings or words) |
| wrong eBay listing | a numbered part priced from the wrong listing (by its right listings or words) |
| title layout | over 80 characters, or a car-card label left in |

The title check doesn't yet check the layout for each kind of part: the answers have no kind of part to check it
against. Price is never scored: the hand-checked price is for reference only.

**How the part is judged.** An answer row that has right listings or right words (`right_listings`,
`right_words`, `wrong_words`, as in [null-part-answer-key.md](null-part-answer-key.md)) is judged by the listing.
Otherwise its part name is compared: the line's part name must have every word of the hand-checked name
(plural endings don't matter; and, the, of, for, with are left out). That is strict: `Headlamp Switch` for
`Headlight Switch` counts as a bad part name. It is equally strict on both versions, and both lines are on the
scorecard so the owner can judge. A row that keeps failing on a fair synonym can be given `right_words`.

## Checking it

`python3 tests/test_side_by_side_offline.py` (free, no network) runs the runner on stand-in versions of BEAR:
picking the test parts, finding photos by their bytes, nothing spent without `--go`, the cap, the day's
baseline reused and the scorecard. The scorer's own checks are in `tests/test_score_null_parts_offline.py`.
