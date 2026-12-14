# The photo sorter

Turns each car folder of part photos into one folder per part, names one key photo for each, marks
the null parts, sets aside photos with no part, and reads the car card. It makes test data for the
answer key. It is run by hand on the dev box and is not part of the bot or the website.

Only the grouping and the null parts matter. The part folder names are Hydrogen's reading of the
part numbers, and BEAR reads part numbers itself.

## Sort

```
python3 photo_sorter/sort_photos.py <photos folder> <work folder>
```

It needs `agy`, signed in. Two folders run at once, and the command ends when all of them have:
one `OK` or `FAIL` line each, then `ALL DONE`. Run the same command again to retry the failures.
The work folder gets `sorted/` (one folder per car) and `logs/`. Photos keep their own file names;
each car folder's `key-photos.json` says which photo is each part's key photo. A car folder moved to
`dropped/` in the work folder is left alone. The original photos are never changed.

Don't start it while anything else on the box is running `agy` (`pgrep -af "[a]gy --model"` lists
what is running): with more than two runs, the box runs out of memory and runs time out.

What Hydrogen is told is in `photo_sorter/sort_instructions.md` and
`photo_sorter/car_card_instructions.md`.

## Check the output

```
python3 photo_sorter/draw_review_page.py <work folder>/sorted ~/work/bear-sort-handoff/review
```

Needs Pillow. `keys.html` shows every part's key photo, `nulls.html` every photo of every null
part, and each car folder has a page of its own.

The pages are served by a service that stays up after the terminal closes, on the Tailscale
address only:

```
cp photo_sorter/review-page.service ~/.config/systemd/user/bear-review-page.service
systemctl --user enable --now bear-review-page
```

Then open `http://<the box's Tailscale address>:8767/`.

## What the checks can't see

`sort_photos.py` checks counts, not pictures. A key photo that shows only the car card, or a photo
filed with the wrong part, passes. Look at `keys.html` and `nulls.html` after every run.
