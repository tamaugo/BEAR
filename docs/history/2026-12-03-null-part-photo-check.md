# Null part ID photo check: tried and dropped (3 Dec 2026)

**Result: not used.** A photo check on null part ID's listings was no more accurate and cost about 10 times
as much. Pull request #99 was closed unmerged. Read this before trying something like it again.

## The idea

On the 1 Dec null part test runs (Honda CR-V and Hyundai i40), null part ID filled 29 of 32 lines right
(91%; the target is 95%). Two of the wrong lines priced a close neighbour of the part:

- IMG_0837, an interior door handle, priced as `HYUNDAI I40 2011-2019 FRONT DOOR CARD HANDLE TRIM`
- IMG_0861, a window motor, priced as `HYUNDAI I40 MK1 VF Window Regulator Mech Electric`

Jev's yes-probability on the listing titles was about the same (0.4 to 0.7) for right and wrong listings,
so it looked as if Jev couldn't tell a part from its neighbours. The change: after Jev, Gemini 3.5 Flash
looks at the photo and the kept titles and keeps only listings that sell exactly that part as one item.

## The proof run

Both versions were run side by side on the server, from a copy in /tmp, with null part ID on, on all 45
answer-key photos: the 33 from the 1 Dec test runs (reusing their saved photo reads) and 12 from the
owner's "Null part test photos - 5 new cars". Scored with `run_steps/score_null_parts.py`.

| | Null part ID as it was | With the photo check |
|---|---|---|
| Filled lines right | 40 of 43 (93%) | 39 of 43 (91%) |
| Fallbacks | 2 | 2 |
| Cost for 45 photos | $0.07 | $0.73 |

- The two misses the change was built for came out **right without it** in this run. eBay's listings and
  Jev's answers change from run to run, so one run's misses can be luck.
- The photo check's two extra "wrong" lines were borderline: a CR-V wing mirror trim with the right part
  number but no "mirror" in its title (IMG_3225), and a Mazda 6 Mk2 brake master cylinder whose title lacks
  "reservoir" (IMG_3122).
- The check cost about 1.3p a photo, not the 0.3p estimated from the number steps' photo check: it sends
  more listing titles and a bigger answer.

## What to learn from it

1. **Don't build on one run's misses.** Run the same photos at least twice first, to see which misses come
   back every time. A miss that comes and goes is noise.
2. **Measure on all the answer-key photos, side by side, before opening a pull request.** The proof run
   took about 10 minutes and under $1.
3. **Check the answer key against the photo when a line looks wrong.** IMG_0829 is a seat motor; the key
   says window motor (issue #100).
4. **A better place to look:** IMG_6546, an oil level sensor, was wrong in both versions because the photo
   read described it as a "door check strap", so the search looked for the wrong part. Wrong descriptions
   cause misses that no listing check can fix.
