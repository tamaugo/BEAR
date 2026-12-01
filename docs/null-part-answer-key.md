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
| IMG_3137.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | general purpose relay | 227220945864 | CR-V relay | MK1, MK2, MK4, pair, set | yes |
| IMG_3153.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | general purpose relay | 227220945864 | CR-V relay | MK1, MK2, MK4, pair, set | yes |
| IMG_3159.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | relay cleaner control module | 267787972186 | CR-V relay; CR-V control module; CR-V cleaner | MK1, MK2, MK4, pair, set | yes |
| IMG_3169.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | general purpose relay | 227220945864 | CR-V relay | MK1, MK2, MK4, pair, set | yes |
| IMG_3178.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | mass air flow sensor | 286469160611 | CR-V mass air flow; CR-V maf; CR-V air flow | MK1, MK2, MK4, petrol, pair, set | yes |
| IMG_3185.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | general purpose relay | 227220945864 | CR-V relay | MK1, MK2, MK4, pair, set | yes |
| IMG_3204.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | general purpose relay | 227220945864 | CR-V relay | MK1, MK2, MK4, pair, set | yes |
| IMG_3210.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | horn | 168862069713 | CR-V horn | MK1, MK2, MK4, switch, clock spring, pair, set | yes |
| IMG_3217.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | bumper mount bracket | 205682329698 | CR-V bumper bracket; CR-V bumper mount | MK1, MK2, MK4, pair, set | yes |
| IMG_3225.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | door mirror corner triangle trim | 800236024425 | CR-V mirror trim; CR-V corner trim; CR-V mirror triangle | MK1, MK2, MK4, pair, set | yes |
| IMG_3232.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | dashboard blank button switch | 186839479301 | CR-V blank switch; CR-V dash switch; CR-V dashboard switch; CR-V blank button | MK1, MK2, MK4, pair, set | yes |
| IMG_3238.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | door mirror corner triangle trim | 800236024425 | CR-V mirror trim; CR-V corner trim; CR-V mirror triangle | MK1, MK2, MK4, pair, set | yes |
| IMG_3243.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | windscreen washer pump | 224766445746 | CR-V washer pump | MK1, MK2, MK4, bottle, tank, pair, set | yes |
| IMG_3251.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | interior heater flap motor actuator | 177848903820 | CR-V heater actuator; CR-V flap actuator; CR-V heater motor | MK1, MK2, MK4, blower, pair, set | yes |
| IMG_3260.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | parking sensor switch | 800929397151 | CR-V parking switch; CR-V parking sensor switch | MK1, MK2, MK4, pair, set | yes |
| IMG_3278.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | headlight washer relay fuse box cover | 278373705776 | CR-V fuse box cover; CR-V relay cover | MK1, MK2, MK4, pair, set | yes |
| IMG_0732.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | roof interior reading courtesy light | 267765787659 | i40 courtesy light; i40 reading light; i40 roof light; i40 interior light | rear, boot, pair, set | yes |
| IMG_0745.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | seat belt stalk buckle | 206530732775 | i40 seat belt buckle; i40 seatbelt buckle; i40 belt stalk; i40 seat belt stalk | pair, set | yes |
| IMG_0765.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | electric window switch | 117538166471 | i40 window switch | pair, set | yes |
| IMG_0781.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | seat belt stalk buckle | 206530732775 | i40 seat belt buckle; i40 seatbelt buckle; i40 belt stalk; i40 seat belt stalk | pair, set | yes |
| IMG_0788.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | electric window motor | 267847931757 | i40 window motor; i40 window regulator motor | pair, set | yes |
| IMG_0797.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | middle seat belt buckle | 267793729157 | i40 seat belt buckle; i40 seatbelt buckle; i40 belt stalk; i40 seat belt stalk | pair, set | yes |
| IMG_0804.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | bumper reflector | 196328842248 | i40 bumper reflector; i40 rear reflector | pair, set | yes |
| IMG_0811.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | bootlid tailgate lock catch | 137927143752 | i40 tailgate lock; i40 boot lock; i40 boot catch; i40 tailgate catch | pair, set | yes |
| IMG_0820.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | number plate light | 147615684748 | i40 number plate light; i40 licence plate light | pair, set | yes |
| IMG_0829.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | electric window motor | 267793792573 | i40 window motor; i40 window regulator motor | pair, set | yes |
| IMG_0837.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | interior door handle | 198734486690 | i40 interior door handle; i40 inside door handle; i40 inner door handle | exterior, outer, pair, set | yes |
| IMG_0843.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | alarm siren horn | 267825153748 | i40 alarm siren; i40 alarm horn; i40 siren | pair, set | yes |
| IMG_0853.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | interior door handle | 820050256000 | i40 interior door handle; i40 inside door handle; i40 inner door handle | exterior, outer, pair, set | yes |
| IMG_0861.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | electric window motor | 267847931757 | i40 window motor; i40 window regulator motor | pair, set | yes |
| IMG_0870.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | exterior door handle | 377677297517 | i40 exterior door handle; i40 outer door handle; i40 door handle | interior, inside, inner, pair, set | yes |
| IMG_0880.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | electric window regulator motor | 820419276247 | i40 window motor; i40 window regulator | pair, set | yes |
| IMG_0889.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | interior door handle | 198734486690 | i40 interior door handle; i40 inside door handle; i40 inner door handle | exterior, outer, pair, set | yes |
| IMG_0898.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | seat belt stalk buckle | 206530732775 | i40 seat belt buckle; i40 seatbelt buckle; i40 belt stalk; i40 seat belt stalk | pair, set | yes |
| IMG_6527.JPEG | FORD FOCUS MK3 2012 HATCHBACK 1.6 DIESEL | engine mounting bracket | | Focus engine mount bracket; Focus alternator bracket; Focus mounting bracket | MK1, MK2, MK4, pair, set | no |
| IMG_6536.JPEG | FORD FOCUS MK3 2012 HATCHBACK 1.6 DIESEL | engine mount | | Focus engine mount; Focus engine mounting | MK1, MK2, MK4, pair, set | no |
| IMG_6546.JPEG | FORD FOCUS MK3 2012 HATCHBACK 1.6 DIESEL | door check strap | | Focus door check strap; Focus check strap; Focus door stay | MK1, MK2, MK4, pair, set | no |
| IMG_6556.JPEG | FORD FOCUS MK3 2012 HATCHBACK 1.6 DIESEL | diesel fuel leak off return pipe | | Focus leak off pipe; Focus fuel return pipe; Focus leak off rail | MK1, MK2, MK4, pair | no |
| IMG_3891.JPEG | FORD S-MAX MK1 2007 2.0 DIESEL | vacuum solenoid valve | | S-Max vacuum solenoid; S-Max purge valve; S-Max boost solenoid; S-Max control valve | MK2, pair, set | no |
| IMG_3892.JPEG | FORD S-MAX MK1 2007 2.0 DIESEL | vacuum reservoir tank | | S-Max vacuum reservoir; S-Max vacuum tank; S-Max vacuum canister | MK2, washer, coolant, pair, set | no |
| IMG_3898.JPEG | FORD S-MAX MK1 2007 2.0 DIESEL | engine mounting bracket | | S-Max engine mount bracket; S-Max mounting bracket; S-Max engine bracket | MK2, pair, set | no |
| IMG_3915.JPEG | FORD S-MAX MK1 2007 2.0 DIESEL | throttle body | | S-Max throttle body; S-Max air flap | MK2, pedal, pair, set | no |
| IMG_3095.JPEG | MAZDA 6 MK2 2008 SEDAN 2.5 PETROL | power steering pump | | Mazda 6 power steering pump; Mazda6 power steering pump; Mazda 6 PAS pump | MK1, MK3, GG, GY, GJ, GL, diesel, pair, set | no |
| IMG_3098.JPEG | MAZDA 6 MK2 2008 SEDAN 2.5 PETROL | engine mount | | Mazda 6 engine mount; Mazda6 engine mount; Mazda 6 engine mounting | MK1, MK3, GG, GY, GJ, GL, torque, gearbox, pair, set | no |
| IMG_3104.JPEG | MAZDA 6 MK2 2008 SEDAN 2.5 PETROL | throttle body | | Mazda 6 throttle body; Mazda6 throttle body | MK1, MK3, GG, GY, GJ, GL, diesel, pedal, pair, set | no |
| IMG_3122.JPEG | MAZDA 6 MK2 2008 SEDAN 2.5 PETROL | brake master cylinder with reservoir | | Mazda 6 master cylinder; Mazda6 master cylinder; Mazda 6 brake cylinder | MK1, MK3, GG, GY, GJ, GL, clutch, reservoir only, pair, set | no |
| IMG_0176.JPEG | PEUGEOT PARTNER MK1 2003 FACELIFT 1.9 DIESEL | instrument cluster speedometer | | Partner speedometer; Partner speedo; Partner instrument cluster; Partner clocks | MK2, B9, K9, pair, set | no |
| IMG_0188.JPEG | PEUGEOT PARTNER MK1 2003 FACELIFT 1.9 DIESEL | heater blower motor fan | | Partner heater blower; Partner blower motor; Partner heater fan; Partner blower fan | MK2, B9, K9, resistor, pair, set | no |
| IMG_2065.JPEG | MITSUBISHI SHOGUN/PAJERO GLS 1998 2.8 DIESEL | vehicle tool kit in tray | | Shogun tool kit; Shogun toolkit; Pajero tool kit; Pajero toolkit | MK1, MK3, MK4, Sport, L200, jack only, pair | no |
| IMG_2071.JPEG | MITSUBISHI SHOGUN/PAJERO GLS 1998 2.8 DIESEL | front corner indicator light | | Shogun indicator; Shogun corner light; Pajero indicator; Pajero corner light; Shogun side light | MK1, MK3, MK4, Sport, L200, headlight, rear, tail, fog, pair, set | no |

## Where the photos live

Source folders on the owner's Mac (to be uploaded to Discord into one folder per car channel before running):

| Car | Source folder(s) on Mac | Photos in key |
|---|---|---|
| Honda CR-V Mk3 | `~/Downloads/discord-2026-11-30-1712` | 16 (confirmed) |
| Hyundai i40 | `~/Downloads/discord-2026-12-01-1148` | 18 (confirmed) |
| Ford Focus Mk3 | `~/Documents/BEAR/Q184 FFOCUSMK3-3 09-10-20261013-220645` | 4 |
| Ford S-Max Mk1 | `~/Documents/eBay/Q232 FSMAX-1 19-09` | 4 |
| Mazda 6 Mk2 | `~/Documents/eBay/TEST MATERIAL /Q244 M6MK2-2 03-09` | 4 |
| Peugeot Partner | `~/Documents/BEAR/Q309 PARTNER-2 30-07-20261009-133516` | 2 |
| Mitsubishi Shogun | `~/Documents/eBay/TEST MATERIAL /Q284 MSHOGUN-1 21-08` | 2 |
