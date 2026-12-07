# Number family: what the proof found (4 Dec 2026)

**Status: on hold, not merged.** Pull request #103 (branch `scatter-shot-number-family`) adds the number
family: when no number read off a part is listed on eBay, BEAR prices it from the same number's other
revisions. The owner sees it as a new way of pricing parts and too risky to merge yet; it stays open to see
where it goes. This page keeps every finding so the work can carry on without redoing it.

## The idea

A number nobody lists often has a relative that sellers do list. Hyundai i40 window motor `82450-3Z000` has
no UK listing; `82450-3Z010` (the same motor, a later revision) has 38. Without the family, that part goes
to no-number pricing. The family search runs only after every number tried has failed and no number read is
strongly listed (3+ listings), so a part that prices today takes exactly the same path.

| Number read | Family searched |
|---|---|
| Hyundai/Kia/Toyota `82450-3Z000` | `82450-3Z` + 3 digits |
| Honda `32131-SWA-E002` | `32131-SWA-` + a revision as long as the one read |
| VW/Audi `4F0 820 521 A`, Mazda `KD45-675S0-M`, Ford `8A61-17E847-AB` | the number without its letter revision |
| Ford read with extra characters, `NOAA6T-18C815-DG` | `AA6T-18C815-DG` |

All-digit 10-character numbers (PSA `9653249480`, Denso) are left out: nothing in them marks a revision.

## The three weak spots, measured

The first version (3 Dec) priced 3 more lines on the saved runs, all right, but had three open questions:
a revision can sell for a different price, a letter revision can be the other side, and the gain was small.
Each was tested on 4 Dec.

### How it was tested

All on the BEAR server from copies in /tmp, with the server's keys and the owner's OK (50p limit); the
live bot and /opt/bear were not touched, and the copies were deleted afterwards. Total model cost $0.14,
about 1,500 eBay searches.

- **63 numbers with their own listings hidden.** Every number in the 32 saved runs that is strongly listed
  and has a family. The test removed every listing carrying the number, priced it from its family through
  the part-type check and Jev's listing check, and compared that with the number's own price that day.
  "Right" means within £10 or 30%.
- **No-number pricing on the same 63 parts** (text search, no photo), as the fallback a refused family gets.
- **45 Hyundai/Kia/Toyota/Honda families from eBay** (211 revisions, 3+ sellers each), harvested from car
  searches, because the saved runs hold few of these numbers. eBay only, no Jev checks.
- **Whole number path with photos**: every part in the 7 saved folders that still had photos and could reach
  the family (40 parts), plus the Fiesta radio photo from the owner's library (`Q239 FFIESTA-2`, IMG_8117),
  through the eBay check and pick and price, first version against fixed version.

### 1. Price: confirmed

A family mixes versions of the part, and BEAR's "most common price wins" rule lets one seller's repeats win.

| What prices the part | Right | Wrong | No line | Lines right |
|---|---|---|---|---|
| Number family, first version | 53 | 8 | 4 | 87% |
| Number family, with the guards below | 51 | 3 | 11 | 94% |
| No-number pricing on the same parts | 43 | 17 | 5 | 72% |
| First version, then no-number pricing if nothing priced | 56 | 9 | 0 | 86% |
| With the guards, then no-number pricing if refused | 60 | 4 | 1 | 94% |

Worst misses of the first version:

- `4E0 035 110 A` Audi CD changer, £29.99 → £99.99
- `4F0 920 982 T` Audi cluster, £19.99 → £89.99: the family covers petrol and diesel clusters (£24 to £99),
  and one seller listed the same £89.99 cluster under three car models
- `8V51-A611B68-BJ` Fiesta seat belt, £59.99 → £29.99: the family mixed rear-right and rear-centre belts

Still wrong with the guards: `8V51-A613K21-AC` £19.99 → £33.99, `8A6T-10849-BE` £35.99 → £24.99,
`3M51-6F012-BH` £19.99 → £34.99.

No-number pricing often found a different part, not only a different price: a £174.99 racing cam cover
for an intake cover, a Puma screen for a Fiesta screen, a C7 blower motor for a C6 resistor. So a refused
family never leaves a part better off than the family would.

### 2. Side: confirmed

Ford's first revision letter marks the version, and the version is often the side or position:

- Focus wiper motor `BM51-17504-A?` (AH, AJ, AK, AL) is the left (passenger) motor, `-B?` (BG, BJ, BK) the right
- Fiesta belt `8V51-A611B68-A?` is rear right, `-BL` rear centre

In the first version, 30% of the family listings Jev kept (96 of 321) named the other side from the part's
real listing. Keeping only revisions with the same first letter: 4% (4 of 98). Family lines naming the other
side: 4 → 0.

### 3. Small gain: confirmed, and it is the photos

Of the 72 saved parts the family search reaches, about 55 have no real number on them (blank reads, "AWD",
"OK", "KD53", "01"). Only about 15 carry a real number. A few extra lines is close to the most this step can
give on those runs. 72 of the 74 families in the saved runs are the letter-revision kind (mostly Ford).

### Hyundai, Kia, Toyota, Honda: the weakest part

Their revisions differ in price more than Ford's. Pricing each of 211 revisions from the most listed other
revision in its family:

| Rule | Priced | Right |
|---|---|---|
| Most listed other revision | 211 | 65% |
| Same first revision digit only | 150 | 69% |
| Nearest revision number | 90 to 163 | 61% to 71% |
| No price when revisions spread more than 2x | 99 | 79% |
| No price when spread more than 1.5x, 2+ other revisions | 29 | 90% |

Revision pairs with the same first digit had the same price 66% of the time; with a different first digit,
40%. These were measured without Jev's checks and many are engine ECUs (`3911x`, `954xx`), so this is a
rough worst case, and it was not measured against no-number pricing on the same parts.

## The guards (in pull request #103)

1. **Same version.** A revision of two or more characters starting with a letter (Ford `BH`, Honda `E002`):
   only listings whose revision starts with the same letter, unless none does.
2. **One vote per seller** and price.
3. **No price when the listings disagree**: prices spread more than 2x (top quarter against bottom quarter),
   or the listings name both sides in numbers (each side 2+ and at least a quarter).
4. **Position letters are not a revision**: `RH`, `RR`, `FL` and the like are never dropped. `SWA-E1 RH-RR`
   (rear right lock) had lost its `RR` and priced a front right lock at £49.99 against £23.99.
5. **Honda revisions as long as the one read**: a title's `32131-SWA-E00 2` had been read as revision `E00`
   and priced a £692.99 loom.

Whole number path with photos, first version against fixed: the same 2 family lines (i40 018 window motor
`82450-3Z010` £19.99; Fiesta radio `AA6T-18C815-DG` £64.99) and every other line the same. The Fiesta radio
passed the photo check, which had not run before because its photo was gone from the server.

## Still open

- **Price against real sales** was never measured; "right" here means the number's own eBay price that day.
- **Hyundai-type families** need measuring with Jev's checks and against no-number pricing on the same
  parts, on real part photos (the i40 folders in the owner's test library would do).
- **A live trial**: the family sees few parts per folder, so its accuracy needs more real folders than the
  saved runs hold. It could run side by side with today's pricing (a test tab, as null part ID did) before
  it fills the main sheet.
- About 1 in 20 family lines may still be mispriced (3 of 54 in the test).

## Lessons

- Hide a number's own listings to test a family: the number's own price is a free answer key for every
  strongly listed number in the saved runs, and it covers far more parts than the null part answer key.
- A family is a mix of versions. Price agreement (spread) and seller repeats matter more than which
  revision is "nearest".
- Every proof-run bug here was found by looking at the worst prices, not the averages.
- On the server, use `/opt/bear/.venv/bin/python`: the system Python has no Pillow. Share the eBay cache
  between side-by-side copies, or the hard-read retry repeats hundreds of searches.
