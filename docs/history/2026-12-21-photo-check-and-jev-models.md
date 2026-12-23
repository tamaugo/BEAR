# Photo check and Jev models: what the 21 Dec 2026 tests found

**Result: HY4 Flash (`tencent/hy4-flash`) replaces Gemini 3.5 Flash as the photo check. Jev stays on 1.13.**
On 30 parts HY4 Flash gave the same finished lines as Gemini 3.5 Flash, at 0.007p a check instead of 0.30p.
Neither Jev 1.16 nor Gemini Decision 2 got more part numbers right than Jev 1.13.

On the fixed 80-part baseline (23 Dec, below) HY4 Flash got 57 parts fully right against 56, and cost about 0.11p a
part against 0.33p. It also let through two bad matches that Gemini 3.5 Flash stopped. The owner accepted that.

Follows the [9 Dec model search](2026-12-09-openrouter-model-search.md), which found HY4 Flash. Tracked in #149.

## How the work went

1. **The question.** Are any newer models worth using in BEAR? The ones named were Mistral 5 Nano and "the newest
   Gemma decisions model". OpenRouter lists no Gemma decisions model; the match is Gemini Decision 2
   (`google/gemini-decision-2`, 15 Dec). Jev 1.16 (`typesafe/jev-1.16`, 16 Dec) turned up in the same search.
2. **The plan agreed.** Compare Gemini Decision 2 and Jev 1.16 with today's Jev 1.13, then run a new baseline with
   HY4 Flash as the photo check. Use the parts database, a mix of parts with a number and null parts, and at
   least three makes. Spend at most 10p on the test key.
3. **The runs.** All four versions ran on all 30 parts, plus 50 made-up mismatches for HY4 Flash. Spent: 9.9p.
4. **The decision.** Switch the photo check to HY4 Flash; keep Jev 1.13. Mistral 5 Nano
   (`mistralai/mistral-5-nano`, 17 Dec) was left out of the agreed plan, so it is still untested.

## How it was tested

- **Parts:** 30 from the parts database, 10 each from the Mazda CX-5, Kia Venga and Honda CR-V: 18 with a part number,
  12 null parts. Drawn at random (fixed seed) from parts whose photos are matched and approved. No exam cars.
- **Photos:** each part's main photo. A part with a number was only eligible if the number read when its photos
  were matched is the one in its title. A null part was only eligible if no number was read. So the right answer
  can be seen on every photo, and this is **not a test of hard reads**.
- **Runs:** BEAR at `19c2ff4`, every `/run` step, live eBay UK listings, with only the model under test changed.
- **Saved answers:** the same question to the same model reused its saved answer, and all versions saw the same
  photo reads. Differences come from the model being tested, but each version is one run, so a gap of one or
  two parts can be luck.
- **Scoring:** `run_steps/score_null_parts.py`. Its part name check is strict (`Door Lock` is marked wrong for `Off Side
  Rear Door Lock`), so "fully right" is only for comparing versions, not BEAR's real accuracy. IMG_3695 has two
  numbers in its title (K5T46585 and SH1A4124); either counted as right.

## 1. Choosing and checking numbers: keep Jev 1.13

| | Jev 1.13 (today) | Jev 1.16 | Gemini Decision 2 |
|---|---:|---:|---:|
| Right number (of 18) | 14 | 14 | 14 |
| Priced (of 30) | 24 | 26 | 27 |
| Fully right (of 30, strict) | 8 | 8 | 5 |
| Decisions cost per part | 0.021p | 0.011p | 0.045p |
| Median time per decision | 0.24s | 0.26s | 0.30s |

- **Jev 1.16** priced two more parts, both wrongly: a steering wheel wiring loom as a door switch, and a fog light loom as
  a parking sensor loom. It costs half as much, but decisions are already a small share of a part's cost.
- **Gemini Decision 2** priced three more: a loom as a roof light switch (wrong), a drive shaft bracket as an engine
  bracket (wrong), and a fog light loom as just "Wiring Loom Cable Lead" (too vague).
- **Gemini Decision 2 takes photos differently.** It refuses (HTTP 400) BEAR's layout, where the photo is a named field of
  `state`. `state` has to be a list with the photo as its own item. Only the test copy was changed to do that.

## 2. The photo check: HY4 Flash

Both versions used Jev 1.13.

| | Gemini 3.5 Flash | HY4 Flash (reasoning off) |
|---|---:|---:|
| Finished lines | | the same on all 30 parts |
| Photo check verdicts | 14 yes, 1 no | the same 15 |
| Right number (of 18) / priced (of 30) | 14 / 24 | 14 / 24 |
| Cost per check | 0.30p | 0.007p |
| Median time per check | 2.0s | 1.1s |
| Model cost per part, all steps | 0.25p | about 0.11p |

The cost per part counts every photo read as if none had been reused.

Only one of those 15 checks was a "no" (the look-alike 98700-1P000, below), so HY4 Flash was also shown 50 mismatches: a real part photo beside the eBay
listings of a different part from the same car. **It said no to all 50.** Gemini 3.5 Flash wasn't run on these. They were
paired at random, so few are close look-alikes. In the 9 Dec tests, on 40 cases chosen to be hard, HY4 Flash got
40 right and Gemini 3.5 Flash 38.

## 3. What was holding these parts back

All four numbers BEAR missed are Kia Venga parts, and **BEAR read all four correctly**. eBay UK had no listing with
the number, so BEAR dropped it: 93790-1P900, 97480-1P000EQ, 610884500 and 96700-1P000. For the
last one, the hard-read retry then tried the look-alike 98700-1P000, and both photo checks rightly rejected it. No decision model or photo check
can fix that. #184 (keep a clearly read number) is the related issue.

## 4. The 80-part baseline, 23 Dec

The same 80 parts, 40 from the exam cars and 40 others, run with each photo check and marked the same way (side and
location words ignored). Totals only.

A maker's number printed or moulded on a part counts as its part number. Three answers that had left one out were
corrected, which moved both scores up by 3 (from 53 and 54).

| | Gemini 3.5 Flash | HY4 Flash |
|---|---:|---:|
| Fully right (of 80) | 56 | 57 |
| Model cost per part, all steps | 0.33p | about 0.11p |

The photo check answered differently on 3 parts: one was gained, and two were bad matches that Gemini 3.5 Flash had
stopped (a wrong number and a wrong listing). All 62 photo checks in the HY4 Flash run came back as a plain YES or
NO: none was blank or unclear. A reply that is not a clear YES or NO is asked once more, and if it is still unclear
the row says `Model Unavailable`.

## Not tested yet

From the list in #149:

- **The full 120-part test set, past wrong lines and close look-alikes (#153):** including Mazda's factory codes K4238
  and K3006.
- **Busy running (#155):** a live `/run` makes up to 20 photo checks at once. No run here checked each OpenRouter
  host on its own, counted "busy" (429) answers or measured the slowest calls.
- **Repeats:** the hardest cases run three times.
- **HY4 Flash as the name model:** the replay on 200+ saved titles, and the decision on it, are still open.

## Every part

The number after each car is the part's line in the parts database. ✓ = fully right by the strict score. "Same" = the
same line as Jev 1.13. The Jev 1.13 column is the same with either photo check.

| Part (database line) | Photo | Right answer | Jev 1.13, with either photo check | Jev 1.16 | Gemini Decision 2 |
|---|---|---|---|---|---|
| MAZDA CX-5 (12) | IMG_2464.JPEG | Roof Interior Light Lamp Courtesy EH1467SS1F | Interior Roof Reading Comfort Light Panel EH1467SS1F | same | same |
| MAZDA CX-5 (64) | IMG_2166.JPEG | Parking Distance Control Module Unit KE7867UU0 | Parking Distance Control Module Unit KE7867UU0 ✓ | same | same |
| MAZDA CX-5 (47) | IMG_2681.JPEG | Anti Theft Alarm Siren Horn Signal KD4767SB1 | Anti Theft Alarm Siren Horn Signal KD4767SB1 ✓ | same | same |
| MAZDA CX-5 (226) | IMG_3695.JPEG | Vacuum Solenoid Valve K5T46585 SH1A4124 | Vacuum Solenoid Valve K5T46585 ✓ | same | same |
| MAZDA CX-5 (5) | IMG_2406.JPEG | Off Side Rear Bose Speaker Quarter NE6466A60 | Door Tweeter Speaker NE6466A60 | same | Bose Speaker Door Tweeter NE6466A60 |
| MAZDA CX-5 (129) | IMG_1843.JPEG | Near Side Front Window Switch Button KD4566370 | Front Window Switch KD4566370 | same | same |
| MAZDA CX-5 (144) | IMG_2571.JPEG | Drive Shaft Bracket (null part) | not priced | same | Engine Bracket Support Mount |
| MAZDA CX-5 (145) | IMG_2580.JPEG | Steering Column Shaft (null part) | not priced | same | same |
| MAZDA CX-5 (217) | IMG_3878.JPEG | Turbocharger Metal Pipe (null part) | Fuel Injector Return Line Pipe Hose | same | Fuel Rail Injector Pipe Hose |
| MAZDA CX-5 (215) | IMG_3865.JPEG | Turbocharger Metal Pipe (null part) | Oil Feed Pipe | same | same |
| KIA VENGA (409) | IMG_4405.JPEG | Hazard Warning Switch 93790-1P900 | not priced | same | same |
| KIA VENGA (405) | IMG_4668.JPEG | Near Side Front ABS Sensor 956701P000 | Front Abs Sensor 956701P000 | same | same |
| KIA VENGA (398) | IMG_4604.JPEG | Near Side Front Air Vent 97480-1P000EQ | Air Vents | Air Ventilator Duct Assembly | Air Ventilator Duct Assembly |
| KIA VENGA (389) | IMG_4525.JPEG | Engine Control Unit ECU 391182B280 | Engine Control Unit Ecu With Plug 391182B280 ✓ | same | Engine Ecu 391182B280 |
| KIA VENGA (391) | IMG_4544.JPEG | Steering Wheel Wiring Loom 610884500 | not priced | Door Interior Warning Light Shut Open Close Switch Sensor | Interior Light Map Reading Switch Control Roof |
| KIA VENGA (385) | IMG_4493.JPEG | NS Steering Wheel Audio Control 96700-1P000 | not priced | same | same |
| KIA VENGA (408) | IMG_4395.JPEG | Off Side Rear Seatbelt Catcher Buckle (null part) | Seat Belt Stalk Catch Receiver | Middle Centre Seat Belt Stalk Catch Receiver Buckle | Seatbelt Catcher Buckle Anchor Clip |
| KIA VENGA (406) | IMG_4672.JPEG | Rear Bumper Fog Light Wiring Loom (null part) | not priced | Pdc Parking Sensor Wiring Loom Harness | Wiring Loom Cable Lead |
| KIA VENGA (410) | IMG_4410.JPEG | Near Side Rear Seatbelt Catcher Buckle Anchor Clip (null part) | Seat Belt Stalk Catch Receiver | Seatbelt Catcher Buckle Anchor Clip | Seatbelt Catcher Buckle Anchor Clip |
| KIA VENGA (412) | IMG_4426.JPEG | Middle Centre Seat Belt Stalk Catch Receiver Buckle (null part) | Centre Seat Belt Stalk Catch Receiver | Middle Centre Seat Belt Stalk Catch Receiver Buckle ✓ | Centre Seat Belt Stalk Catch Receiver Buckle |
| HONDA CR-V (354) | IMG_3605.JPEG | Off Side Rear Door Lock 72611SWAE1 | Door Lock 72611SWAE1 | same | Door Lock Catch Mechanism 72611SWAE1 |
| HONDA CR-V (356) | IMG_3139.JPEG | General Purpose Relay G8HL-H71 | A/c Fan Relay G8HLH71 | same | A C Fan Relay G8HLH71 |
| HONDA CR-V (355) | IMG_3612.JPEG | Wiring Loom Sensor Wires 32131SWAE002 | Front Parking Sensor Wiring Loom 32131SWAE002 | same | same |
| HONDA CR-V (373) | IMG_3270.JPEG | Parking Sensor Control Module 39670-SWW-G02 | Parking Sensor Control Module 39670SWWG02 ✓ | same | Pdc Parking Distance Control Module 39670SWWG02 |
| HONDA CR-V (357) | IMG_3143.JPEG | Yaw Rate Sensor 39960STKA01 | Yaw Rate Sensor 39960STKA01 ✓ | same | same |
| HONDA CR-V (358) | IMG_3151.JPEG | General Purpose Relay RC-5102 | Relay RC5102 | same | same |
| HONDA CR-V (374) | IMG_3278.JPEG | Headlight Washer Relay Fuse Box Cover (null part) | Headlight Washer Relay Fuse Box Cover ✓ | same | same |
| HONDA CR-V (352) | IMG_3584.JPEG | Tailgate Third Brake Light (null part) | Brake Light Stop Lamp | High Level Brake Light Stop Lamp | Led Brake Light Stop Lamp |
| HONDA CR-V (359) | IMG_3159.JPEG | Relay Cleaner Control Module Unit (null part) | Relay Cleaner Control Module Unit ✓ | Cleaner Control Module Unit | Ecu Module |
| HONDA CR-V (353) | IMG_3592.JPEG | Tailgate Rear Wiper Motor (null part) | Windscreen Wiper Motor | Wiper Motor | Wiper Motor |
