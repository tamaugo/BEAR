# Answer key

The right answer for each part photo in the test sets, so BEAR's accuracy is measured, not guessed. Two tests
use it, both scored by `run_steps/score_null_parts.py` (see "Scoring a run" below):

- **Null part score**: the **null part** photos (Null part: yes), scored on whether each filled line is right.
- **Whole run score**: every part photo of three whole folders (Honda CR-V, Mazda CX-5, Kia Venga), the parts
  of the owner's live sheet from the 14 Dec incident (#182), scored on right part, right number and priced.
  Rerun it to compare code: see "Rerunning the whole test".

An assistant drafts each row; the owner checks it and puts **yes** in Confirmed.

## The rule

A line is **right** when its listing is the same kind of part for the same car model. Side and
front/rear don't matter. A different model or generation is wrong, and so is a pair, a set, a bigger
assembly or a small piece of the part. A part with a number is the same part on any car its number fits, so its
right words leave the car out.

Its **number** is right when the number at the end of its line is the part's right number. A colour or trim code
of up to 2 letters after it is also right (`933701P900ED` for 93370-1P900); a look-alike (`972501P150EQ` for
97250-1P160EQ) or a piece of the number (`95680` for 95680-1P000) is wrong.

## Layout

One row per photo in the table under "Answers". The columns, in this order:

| Column | What goes in it |
|---|---|
| Photo | The photo's name as it was uploaded (`IMG_3931.JPG`; a photo from a zip by its own name in the zip), or its name in the run (`004.jpg`) |
| Car | The channel's car, as in the channel name (`MAZDA 6 MK2 2008 2.5 PETROL`). Its make and model pick the run when two runs have a photo with the same name |
| Part | What the part is, in plain words (`exterior door handle`) |
| Right number | The part's own number, as written on it (`93700-1P950`); several separated by commas when any one is right. `none` when the part has no number to list. Blank when not known yet: the number isn't scored |
| Right listings | eBay item numbers (from the listing's link) that are right, separated by commas. Any one of them is right whatever its title says |
| Right words | Words a right listing's title has. Groups separated by `;`: a title is right when it has every word of one group (any order). Spelling with a hyphen or a space doesn't matter (`CX-5` = `CX5` = `CX 5`), and a word of 4 or more letters also matches its longer forms (`handle` matches `HANDLES`) |
| Wrong words | Words that make a title wrong even when it has the right words (another generation, `pair`, `set`), separated by commas. A word under 4 letters (`MK2`) must be a whole word |
| Null part | `yes` when the photo is in the null part test set (the null part score scores only these rows) |
| Confirmed | `yes` once the owner has checked the row; anything else counts as not yet confirmed |

Each row needs right listings or right words (or both), or it can't be scored. Example:

```
| IMG_1234.JPG | MAZDA 6 MK2 2008 2.5 PETROL | exterior door handle | none | 226512345678 | door handle; door pull | MK3, pair, set | yes | yes |
```

The whole run rows come from the owner's live sheet (column B: what the part really is, when BEAR's line was
wrong; otherwise BEAR's line, which the owner passed). Each sheet row was matched to its photo by the run notes on
the server and the photo sorter's folders, and the photos were looked at. A row the owner's sheet doesn't settle is
not confirmed (Confirmed: no) until the owner checks it.

## Scoring a run

Free and read-only. On the server:

```
sudo /opt/bear/.venv/bin/python /opt/bear/run_steps/score_null_parts.py /opt/bear/docs/null-part-answer-key.md /var/lib/bear/runs/<channel>-<id>/<folder>-<date-time> [more run folders]
```

or on any computer, on a run made with `run.py` (below): `python3 run_steps/score_null_parts.py
docs/null-part-answer-key.md <run folder> ...`.

**Null part score** (as above, no `--all`). For each null part photo it says **right**, **wrong**, **fallback**
(no line: BEAR wasn't sure), **error** (a service was down) or **missing** (the photo is in none of the runs),
and for right, wrong and fallback whether the right listing was among the listings BEAR found. Possible matches
are matched by their title only for now (their run notes don't keep the listing number), so for a fallback whose
answer is only right listings, "found" can be missed. The summary at the top can be pasted into an issue.
The target is at least 95% of filled lines right.

**Whole run score** (`--all` before the answer key). For every photo in the runs: whether it is **priced** (it
has a line with a price; FAILED rows and their shaded look-alike lines don't count), whether its **part** is right
(as above), and its **number**: **right**, **wrong**, **missing** (no number on the line) or **extra** (a
number on a part with none to list), read off the end of its finished line (`agent3_results.txt`, the lines
results.xlsx is written from). A row is **right** when it is priced, its part is right and its number is right
(or not scored). The scorer reads the rows and never changes them.

## Rerunning the whole test

The same photos, settings and commands each time, so two versions of BEAR can be compared.

**Photos** (never committed; they are big). Copy them into one folder per car, one photo per part, named as
below (the camera's names, so the run's order is the order they were taken):

| Folder | Photos | Where they come from |
|---|---|---|
| `photos/honda` | 28: IMG_3137 to IMG_3305 (bag Q191) and IMG_3568 to IMG_3612 (bag Q189), as listed under "Answers" | The owner's bags `Q191 HCRV3-2 26-11` and `Q189 HCRV3-2 26-11` (on the dev box in `~/found-on-mac/`) |
| `photos/mazda` | 9: IMG_3065 to IMG_3125 | The owner's bag `Q191 MCX5MK1-1 26-11` (same place) |
| `photos/kia` | 36: IMG_4392 to IMG_4805 | The photo sorter's `00 important` folder of `Q176`, `Q177`, `Q179` and `Q180 KVENGA-1 13-12` (on the dev box's Desktop), with the sorter's `NULL ` / `PN ` taken off the front of each name |

The server deletes a run's photos after 4 days, so they can't be fetched from old runs.

**Settings.** The server's defaults (`discordbot/deploy/env.example`): null part ID `on`, no-number pricing
`on`, test mode off (no `BEAR_SIM`), part number test set off, the default models. The demo eBay key and the
model key come from the environment; the code folder has no `.env`. `BEAR_RUN_CAP_USD` caps each folder's spend.

**Commands**, from a checkout of the code to test, one folder at a time (the run folder's parent is named like
the car's channel, so a photo name two cars share is matched to the right car):

```
set -a; . <file with the demo keys>; set +a
export BEAR_RUN_CAP_USD=1 BEAR_SPEND_LEDGER=runs/<label>/honda-cr-v-mk3-2008-22-diesel/HCRV3-2/spend.jsonl
python3 run_steps/run.py photos/honda "HONDA CR-V MK3 2008 2.2 DIESEL" runs/<label>/honda-cr-v-mk3-2008-22-diesel/HCRV3-2/results
#   mazda: "MAZDA CX-5 MK1 2014 2.2 DIESEL", runs/<label>/mazda-cx-5-mk1-2014-22-diesel/MCX5MK1-1
#   kia:   "KIA VENGA MK1 2012 1.4 PETROL 5 SPEED MANUAL GEARBOX COLOR CODE: SILVER (9S) ENGINE CODE: G4FA",
#          runs/<label>/kia-venga-mk1-2012-14-petrol/KVENGA-1
python3 run_steps/score_null_parts.py --all docs/null-part-answer-key.md runs/<label>/*/*
```

The model credit a run spent is the sum of `cost` in its `spend.jsonl`.

**Why runs of the same photos can differ.** Run each version from the same checkout folder: a photo read is
saved and reused for the same photo (`run_steps/cache/reads/`) and an eBay search for 24 hours, so later runs
read the same numbers and see the same listings, and the difference between two versions is the code's. The
other model calls (Jev, null part ID, the photo check) are not saved, so a part can still change between two
runs of the same code.

## Answers

| Photo | Car | Part | Right number | Right listings | Right words | Wrong words | Null part | Confirmed |
|---|---|---|---|---|---|---|---|---|
| IMG_3137.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | general purpose relay | G8HL-H71 | 227220945864 | CR-V relay | MK1, MK2, MK4, pair, set | yes | yes |
| IMG_3153.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | general purpose relay | RC-5102 | 227220945864 | CR-V relay | MK1, MK2, MK4, pair, set | yes | yes |
| IMG_3159.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | relay cleaner control module | none | 267787972186 | CR-V cleaner relay; CR-V headlight washer relay; CR-V cleaner control | MK1, MK2, MK4, pair, set | yes | yes |
| IMG_3169.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | general purpose relay | G8HL-H71 | 227220945864 | CR-V relay | MK1, MK2, MK4, pair, set | yes | yes |
| IMG_3178.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | mass air flow sensor | AFH70M-62A | 286469160611 | CR-V mass air flow; CR-V maf; CR-V air flow | MK1, MK2, MK4, petrol, pair, set | yes | yes |
| IMG_3185.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | general purpose relay | G8HL-H71 | 227220945864 | CR-V relay | MK1, MK2, MK4, pair, set | yes | yes |
| IMG_3204.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | general purpose relay | G8HL-H71 | 227220945864 | CR-V relay | MK1, MK2, MK4, pair, set | yes | yes |
| IMG_3210.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | horn | none | 168862069713 | CR-V horn | MK1, MK2, MK4, switch, clock, clockspring, pair, set | yes | yes |
| IMG_3217.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | bumper mount bracket | none | 205682329698 | CR-V bumper bracket; CR-V bumper mount | MK1, MK2, MK4, pair, set | yes | yes |
| IMG_3225.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | door mirror corner triangle trim | none | 800236024425 | CR-V mirror trim; CR-V corner trim; CR-V mirror triangle | MK1, MK2, MK4, pair, set | yes | yes |
| IMG_3232.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | dashboard blank button switch | none | 186839479301 | CR-V blank switch; CR-V dash switch; CR-V dashboard switch; CR-V blank button | MK1, MK2, MK4, pair, set | yes | yes |
| IMG_3238.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | door mirror corner triangle trim | none | 800236024425 | CR-V mirror trim; CR-V corner trim; CR-V mirror triangle | MK1, MK2, MK4, pair, set | yes | yes |
| IMG_3243.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | windscreen washer pump | none | 224766445746 | CR-V washer pump | MK1, MK2, MK4, bottle, tank, pair, set | yes | yes |
| IMG_3251.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | interior heater flap motor actuator | MF113800-2380 | 177848903820 | CR-V heater actuator; CR-V flap actuator; CR-V heater motor | MK1, MK2, MK4, blower, pair, set | yes | yes |
| IMG_3260.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | parking sensor switch | none | 800929397151 | CR-V parking switch; CR-V parking sensor switch | MK1, MK2, MK4, pair, set | yes | yes |
| IMG_3278.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | headlight washer relay fuse box cover | none | 278373705776 | CR-V fuse box cover; CR-V relay cover | MK1, MK2, MK4, pair, set | yes | yes |
| IMG_0745.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | seat belt stalk buckle |  | 206530732775 | i40 seat belt buckle; i40 seatbelt buckle; i40 belt stalk; i40 seat belt stalk | pair, set | yes | yes |
| IMG_0765.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | electric window switch |  | 117538166471 | i40 window switch | pair, set | yes | yes |
| IMG_0781.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | seat belt stalk buckle |  | 206530732775 | i40 seat belt buckle; i40 seatbelt buckle; i40 belt stalk; i40 seat belt stalk | pair, set | yes | yes |
| IMG_0788.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | electric window motor |  | 267847931757 | i40 window motor; i40 window regulator motor | pair, set | yes | yes |
| IMG_0797.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | middle seat belt buckle |  | 267793729157 | i40 seat belt buckle; i40 seatbelt buckle; i40 belt stalk; i40 seat belt stalk | pair, set | yes | yes |
| IMG_0804.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | bumper reflector |  | 196328842248 | i40 bumper reflector; i40 rear reflector | pair, set | yes | yes |
| IMG_0811.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | bootlid tailgate lock catch |  | 137927143752 | i40 tailgate lock; i40 boot lock; i40 boot catch; i40 tailgate catch | pair, set | yes | yes |
| IMG_0820.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | number plate light |  | 147615684748 | i40 number plate light; i40 licence plate light | pair, set | yes | yes |
| IMG_0829.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | electric window motor |  | 267793792573 | i40 window motor; i40 window regulator motor | pair, set | yes | yes |
| IMG_0837.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | interior door handle |  | 198734486690 | i40 interior door handle; i40 inside door handle; i40 inner door handle | exterior, outer, pair, set | yes | yes |
| IMG_0843.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | alarm siren horn |  | 267825153748 | i40 alarm siren; i40 alarm horn; i40 siren | pair, set | yes | yes |
| IMG_0853.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | interior door handle |  | 820050256000 | i40 interior door handle; i40 inside door handle; i40 inner door handle | exterior, outer, pair, set | yes | yes |
| IMG_0861.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | electric window motor |  | 267847931757 | i40 window motor; i40 window regulator motor | pair, set | yes | yes |
| IMG_0870.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | exterior door handle |  | 377677297517 | i40 exterior door handle; i40 outer door handle; i40 door handle | interior, inside, inner, pair, set | yes | yes |
| IMG_0880.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | electric window regulator motor |  | 820419276247 | i40 window motor; i40 window regulator | pair, set | yes | yes |
| IMG_0889.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | interior door handle |  | 198734486690 | i40 interior door handle; i40 inside door handle; i40 inner door handle | exterior, outer, pair, set | yes | yes |
| IMG_0898.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | seat belt stalk buckle |  | 206530732775 | i40 seat belt buckle; i40 seatbelt buckle; i40 belt stalk; i40 seat belt stalk | pair, set | yes | yes |
| IMG_6527.JPEG | FORD FOCUS MK3 2012 HATCHBACK 1.6 DIESEL | engine mounting bracket |  |  | Focus engine mount bracket; Focus alternator bracket; Focus engine bracket | MK1, MK2, MK4, pair, set | yes | yes |
| IMG_6536.JPEG | FORD FOCUS MK3 2012 HATCHBACK 1.6 DIESEL | engine mount |  |  | Focus engine mount; Focus engine mounting | MK1, MK2, MK4, pair, set | yes | yes |
| IMG_6546.JPEG | FORD FOCUS MK3 2012 HATCHBACK 1.6 DIESEL | engine oil level sensor |  |  | Focus oil level sensor; Focus oil level sender; Focus oil sensor | MK1, MK2, MK4, pressure, dipstick, pair, set | yes | yes |
| IMG_6556.JPEG | FORD FOCUS MK3 2012 HATCHBACK 1.6 DIESEL | injector spill rail |  |  | Focus spill rail; Focus leak off pipe; Focus leak off rail; Focus injector return pipe; Focus fuel return pipe | MK1, MK2, MK4, pair, set | yes | yes |
| IMG_3898.JPEG | FORD S-MAX MK1 2007 2.0 DIESEL | engine mounting bracket |  |  | S-Max engine mount bracket; S-Max engine bracket | MK2, pair, set | yes | yes |
| IMG_3915.JPEG | FORD S-MAX MK1 2007 2.0 DIESEL | throttle body |  |  | S-Max throttle body; S-Max air flap | MK2, pedal, pair, set | yes | yes |
| IMG_3104.JPEG | MAZDA 6 MK2 2008 SEDAN 2.5 PETROL | throttle body |  |  | Mazda 6 throttle body; Mazda6 throttle body | MK1, MK3, GG, GY, GJ, GL, diesel, pedal, pair, set | yes | yes |
| IMG_3122.JPEG | MAZDA 6 MK2 2008 SEDAN 2.5 PETROL | brake master cylinder with reservoir |  |  | Mazda 6 master cylinder reservoir; Mazda6 master cylinder reservoir | MK1, MK3, GG, GY, GJ, GL, clutch, pair, set | yes | yes |
| IMG_0176.JPEG | PEUGEOT PARTNER MK1 2003 FACELIFT 1.9 DIESEL | instrument cluster speedometer |  |  | Partner speedometer; Partner speedo; Partner instrument cluster; Partner clocks | MK2, B9, K9, pair, set | yes | yes |
| IMG_0188.JPEG | PEUGEOT PARTNER MK1 2003 FACELIFT 1.9 DIESEL | heater blower motor fan |  |  | Partner heater blower; Partner blower motor; Partner heater fan; Partner blower fan | MK2, B9, K9, resistor, pair, set | yes | yes |
| IMG_2065.JPEG | MITSUBISHI SHOGUN/PAJERO GLS 1998 2.8 DIESEL | vehicle tool kit in tray |  |  | Shogun tool kit; Shogun toolkit; Pajero tool kit; Pajero toolkit | MK1, MK3, MK4, Sport, L200, pair | yes | yes |
| IMG_2071.JPEG | MITSUBISHI SHOGUN/PAJERO GLS 1998 2.8 DIESEL | front corner indicator light |  |  | Shogun indicator; Shogun corner light; Pajero indicator; Pajero corner light; Shogun side light | MK1, MK3, MK4, Sport, L200, headlight, rear, tail, fog, stalk, switch, repeater, pair, set | yes | yes |
| IMG_3143.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL | yaw rate sensor | 39960-STK-A01 |  | yaw rate sensor; yaw sensor | pair, set |  | yes |
| IMG_3199.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL | horn | 55BI1200 |  | horn | switch, clockspring, pair, set |  | yes |
| IMG_3275.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL | control module unit | 39670-SWW-G02 |  | control module; control unit; ecu | pair, set |  | yes |
| IMG_3286.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL | steering wheel volume control switch | none |  | CR-V steering wheel switch; CR-V volume switch; CR-V volume control; CR-V audio switch; CR-V audio control | MK1, MK2, MK4, pair, set |  | yes |
| IMG_3294.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL | headlight adjustment and wing mirror control switch | none |  | CR-V headlight adjustment switch; CR-V headlight adjust switch; CR-V mirror switch; CR-V mirror control | MK1, MK2, MK4, pair, set |  | yes |
| IMG_3305.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL | steering wheel cruise control switch | none |  | CR-V cruise switch; CR-V cruise control | MK1, MK2, MK4, pair, set |  | yes |
| IMG_3568.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL | heater blower fan motor | AV272700-5080 |  | blower motor; heater blower; blower fan; heater fan; heater motor | resistor, pair, set |  | yes |
| IMG_3577.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL | speedometer instrument cluster | HR0359478 |  | speedometer; instrument cluster; speedo; clocks | pair, set |  | no |
| IMG_3587.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL | tailgate third brake light | none |  | CR-V brake light; CR-V stop light; CR-V third brake; CR-V high level brake | MK1, MK2, MK4, switch, handle, release, pair, set |  | yes |
| IMG_3592.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL | tailgate rear wiper motor | none |  | CR-V wiper motor | MK1, MK2, MK4, pair, set |  | yes |
| IMG_3605.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL | rear door lock | 72611-SWA-E1 |  | door lock; door latch; lock catch; lock mechanism | tailgate, boot, pair, set |  | yes |
| IMG_3612.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL | parking sensor wiring loom | 32131-SWA-E002 |  | wiring loom; loom; wiring harness; sensor wires | pair, set |  | yes |
| IMG_3065.JPEG | MAZDA CX-5 MK1 2014 2.2 DIESEL | 4-pin black relay | V23134-J59-X431 |  | relay | blue, green, grey, box, pair, set |  | yes |
| IMG_3075.JPEG | MAZDA CX-5 MK1 2014 2.2 DIESEL | under bonnet fuse box lid cover | none |  | CX-5 fuse box lid; CX-5 fuse box cover; CX-5 fusebox lid; CX-5 fusebox cover | pair, set |  | yes |
| IMG_3078.JPEG | MAZDA CX-5 MK1 2014 2.2 DIESEL | multi-use blue relay | 156700-2560 |  | relay | black, green, grey, box, pair, set |  | yes |
| IMG_3086.JPEG | MAZDA CX-5 MK1 2014 2.2 DIESEL | battery negative wire cable | none |  | CX-5 battery cable; CX-5 battery negative; CX-5 battery lead; CX-5 battery wire; CX-5 earth cable | pair, set |  | yes |
| IMG_3097.JPEG | MAZDA CX-5 MK1 2014 2.2 DIESEL | 5-pin grey relay | UM46-67-720 |  | relay | black, blue, green, box, pair, set |  | yes |
| IMG_3104.JPEG | MAZDA CX-5 MK1 2014 2.2 DIESEL | glow plug wiring loom | none |  | CX-5 glow plug loom; CX-5 glow plug wiring; CX-5 glow plug harness | pair, set |  | yes |
| IMG_3112.JPEG | MAZDA CX-5 MK1 2014 2.2 DIESEL | 4-pin black relay | ACM33221 |  | relay | blue, green, grey, box, pair, set |  | yes |
| IMG_3120.JPEG | MAZDA CX-5 MK1 2014 2.2 DIESEL | body control module | KD45-675X0C |  | body control module; bcm | pair, set |  | yes |
| IMG_3125.JPEG | MAZDA CX-5 MK1 2014 2.2 DIESEL | relay box with two relays | V23134-J59-X431 |  | relay box; relays box; relay fuse box; relays fuse box; relay holder | pair, set |  | yes |
| IMG_4756.JPEG | KIA VENGA MK1 2012 1.4 PETROL | front ABS sensor | 95680-1P000 |  | abs sensor; wheel speed sensor | pair, set |  | yes |
| IMG_4763.JPEG | KIA VENGA MK1 2012 1.4 PETROL | dash air vent | 84770-1P000 |  | air vent; dash vent; dashboard vent; vents | headlight, pair, set |  | yes |
| IMG_4769.JPEG | KIA VENGA MK1 2012 1.4 PETROL | wiring loom cable lead | 91860-1P211 |  | wiring loom; loom; cable; lead | pair, set |  | no |
| IMG_4776.JPEG | KIA VENGA MK1 2012 1.4 PETROL | dash air vent | 84775-1P000 |  | air vent; dash vent; dashboard vent; vents | headlight, pair, set |  | yes |
| IMG_4788.JPEG | KIA VENGA MK1 2012 1.4 PETROL | engine bay fuse box | 91321-1P520 |  | fuse box; fusebox; fuse relay box | lid, cover, pair, set |  | yes |
| IMG_4794.JPEG | KIA VENGA MK1 2012 1.4 PETROL | battery holder tray | 37150-1P360 |  | battery tray; battery holder; battery box | pair, set |  | yes |
| IMG_4805.JPEG | KIA VENGA MK1 2012 1.4 PETROL | positive battery wiring loom | 91850-1P021 |  | battery wiring loom; battery loom; battery cable; battery lead; battery wiring | pair, set |  | yes |
| IMG_4493.JPEG | KIA VENGA MK1 2012 1.4 PETROL | steering wheel audio control switch | 96700-1P000 |  | steering wheel switch; steering wheel control; steering wheel audio; audio control; multi function switch; multifunction switch | pair, set |  | yes |
| IMG_4496.JPEG | KIA VENGA MK1 2012 1.4 PETROL | 5-pin power relay | 95225-2D000 |  | relay | box, pair, set |  | yes |
| IMG_4511.JPEG | KIA VENGA MK1 2012 1.4 PETROL | steering wheel switches multi function | 96700-1P100 |  | steering wheel switch; steering wheel control; steering wheel audio; audio control; multi function switch; multifunction switch | pair, set |  | yes |
| IMG_4515.JPEG | KIA VENGA MK1 2012 1.4 PETROL | light brown relay | 95220-2S000 |  | relay | blue, green, black, box, pair, set |  | yes |
| IMG_4525.JPEG | KIA VENGA MK1 2012 1.4 PETROL | engine control unit ECU | 39118-2B280 |  | engine control unit; engine ecu; ecu | airbag, abs, body, pair, set |  | yes |
| IMG_4534.JPEG | KIA VENGA MK1 2012 1.4 PETROL | multi-use blue relay | 95230-3A400 |  | relay | green, brown, black, box, pair, set |  | yes |
| IMG_4544.JPEG | KIA VENGA MK1 2012 1.4 PETROL | steering wheel wiring loom |  |  | Venga steering wheel loom; Venga steering wheel wiring; Venga steering loom | pair, set |  | no |
| IMG_4557.JPEG | KIA VENGA MK1 2012 1.4 PETROL | multi-use green relay | 95224-2D000 |  | relay | blue, brown, black, box, pair, set |  | yes |
| IMG_4566.JPEG | KIA VENGA MK1 2012 1.4 PETROL | airbag ECU | 95910-1P000 |  | airbag ecu; airbag control; airbag module; srs module; srs ecu; airbag sensor | pair, set |  | yes |
| IMG_4589.JPEG | KIA VENGA MK1 2012 1.4 PETROL | ignition barrel and key | 81920-1P000 |  | ignition barrel; ignition lock; ignition switch | pair, set |  | yes |
| IMG_4604.JPEG | KIA VENGA MK1 2012 1.4 PETROL | dashboard air vents | 97480-1P000EQ |  | air vent; dash vent; dashboard vent; vents | headlight, pair, set |  | yes |
| IMG_4622.JPEG | KIA VENGA MK1 2012 1.4 PETROL | steering column combination switch | 93420-2K560 |  | combo switch; combination switch; column switch; indicator stalk; wiper stalk; stalk switch | pair, set |  | yes |
| IMG_4640.JPEG | KIA VENGA MK1 2012 1.4 PETROL | front air vent | 97490-1P000EQ |  | air vent; dash vent; dashboard vent; vents | headlight, pair, set |  | yes |
| IMG_4645.JPEG | KIA VENGA MK1 2012 1.4 PETROL | main relay | 39160-3C200 |  | relay | box, pair, set |  | yes |
| IMG_4661.JPEG | KIA VENGA MK1 2012 1.4 PETROL | heater control panel | 97250-1P160EQ |  | heater control; climate control; heater panel; ac control; air con control | pair, set |  | yes |
| IMG_4668.JPEG | KIA VENGA MK1 2012 1.4 PETROL | front ABS sensor | 95670-1P000 |  | abs sensor; wheel speed sensor | pair, set |  | yes |
| IMG_4672.JPEG | KIA VENGA MK1 2012 1.4 PETROL | rear light wiring loom with two bulb holders |  |  | Venga wiring loom; Venga loom; Venga wiring harness; Venga bulb holder | pair, set |  | no |
| IMG_4392.JPEG | KIA VENGA MK1 2012 1.4 PETROL | internal door lock switch | 93700-1P950 |  | door lock switch; central locking switch; lock switch; locking switch | climate, heater, ecu, module, pair, set |  | yes |
| IMG_4395.JPEG | KIA VENGA MK1 2012 1.4 PETROL | rear seatbelt catcher buckle | none |  | Venga seat belt buckle; Venga seatbelt buckle; Venga belt buckle; Venga seat belt catch; Venga seatbelt catch; Venga seat belt stalk; Venga seatbelt stalk | pair, set |  | yes |
| IMG_4404.JPEG | KIA VENGA MK1 2012 1.4 PETROL | hazard warning switch | 93790-1P900 |  | hazard switch; hazard warning switch; hazard light switch | pair, set |  | yes |
| IMG_4410.JPEG | KIA VENGA MK1 2012 1.4 PETROL | rear seatbelt catcher buckle | none |  | Venga seat belt buckle; Venga seatbelt buckle; Venga belt buckle; Venga seat belt catch; Venga seatbelt catch; Venga seat belt stalk; Venga seatbelt stalk | pair, set |  | yes |
| IMG_4421.JPEG | KIA VENGA MK1 2012 1.4 PETROL | ISG off switch | 93390-1P800, 93300-1P810 |  | ISG switch; ISG off; stop start switch; start stop switch | traction, headlight, pair, set |  | yes |
| IMG_4426.JPEG | KIA VENGA MK1 2012 1.4 PETROL | middle seat belt stalk buckle | none |  | Venga seat belt buckle; Venga seatbelt buckle; Venga belt buckle; Venga seat belt catch; Venga seatbelt catch; Venga seat belt stalk; Venga seatbelt stalk | pair, set |  | yes |
| IMG_4436.JPEG | KIA VENGA MK1 2012 1.4 PETROL | headlight level adjuster switch | 93370-1P900 |  | headlight level; headlamp level; headlight leveling; headlamp leveling; headlight adjuster; level adjuster | pair, set |  | no |
| IMG_4441.JPEG | KIA VENGA MK1 2012 1.4 PETROL | front seat belt stalk buckle | none |  | Venga seat belt buckle; Venga seatbelt buckle; Venga belt buckle; Venga seat belt catch; Venga seatbelt catch; Venga seat belt stalk; Venga seatbelt stalk | pair, set |  | yes |
| IMG_4455.JPEG | KIA VENGA MK1 2012 1.4 PETROL | interior roof light | 92850-1M000 |  | roof light; interior light; courtesy light; map light; dome light; room lamp; reading light | number plate, licence plate, license plate, pair, set |  | yes |
| IMG_4461.JPEG | KIA VENGA MK1 2012 1.4 PETROL | headlight brightness adjust switch | 94950-1P900 |  | brightness switch; brightness adjust; dimmer switch; dimmer; illumination switch; rheostat | speedo, pair, set |  | yes |
| IMG_4466.JPEG | KIA VENGA MK1 2012 1.4 PETROL | middle rear seatbelt catcher buckle | none |  | Venga seat belt buckle; Venga seatbelt buckle; Venga belt buckle; Venga seat belt catch; Venga seatbelt catch; Venga seat belt stalk; Venga seatbelt stalk | pair, set |  | yes |
| IMG_4481.JPEG | KIA VENGA MK1 2012 1.4 PETROL | multifunction display screen unit | 94101-1P011 |  | display; multifunction display; display screen; trip computer | ecu, central locking, pair, set |  | yes |

## Where the null part photos live

Source folders on the owner's Mac (to be uploaded to Discord into one folder per car channel before running):

| Car | Source folder(s) on Mac | Photos in key |
|---|---|---|
| Honda CR-V Mk3 | `~/Downloads/discord-2026-11-30-1712` | 16 (confirmed) |
| Hyundai i40 | `~/Downloads/discord-2026-12-01-1148` | 17 (confirmed) |
| Ford Focus Mk3 | `~/Documents/BEAR/Q184 FFOCUSMK3-3 09-10-20261013-220645` | 4 (confirmed) |
| Ford S-Max Mk1 | `~/Documents/eBay/Q232 FSMAX-1 19-09` | 2 (confirmed) |
| Mazda 6 Mk2 | `~/Documents/eBay/TEST MATERIAL /Q244 M6MK2-2 03-09` | 2 (confirmed) |
| Peugeot Partner | `~/Documents/BEAR/Q309 PARTNER-2 30-07-20261009-133516` | 2 (confirmed) |
| Mitsubishi Shogun | `~/Documents/eBay/TEST MATERIAL /Q284 MSHOGUN-1 21-08` | 2 (confirmed) |
