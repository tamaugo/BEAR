# Hand-checked part answers

The answer key for BEAR's live test set: the right answer for each part photo, checked by a person.
No AI answer goes in. The full records, with each photo's fingerprint (`photo_sha256`, so two folders'
`IMG_0001.JPG` never get mixed up), are in [hand-checked-answers.jsonl](hand-checked-answers.jsonl);
this table is the readable copy. [live-test-plan.md](live-test-plan.md) says how the set is used.

## Where the answers came from

| Source | Rows | How a person checked them |
|---|---|---|
| Mac review app | 22 | The owner, part by part, in `review_parts/` |
| Boss's listing sheet (Venga incident folders) | 68 | The owner corrected every line of the live sheet and the boss checked it. Five photos with an open question are left out until they are checked in the Mac app: Honda IMG_3577, Kia IMG_4769, IMG_4544, IMG_4672, IMG_4436 |
| Null part answer key | 29 | The owner confirmed each row of [null-part-answer-key.md](null-part-answer-key.md) |

## What each field means

- **Right number:** the number on the part; several separated by commas when any one is right
  (a part made of two pieces sold together, each with its own number, such as the hazard switch IMG_4404: one number
  moulded on the switch, one on the connector's sticker). Whether both count depends on the part, so the owner
  decides each one; `none` when the
  part has no usable number. Blank when nobody has said yet (the null part answer key's rows): the number isn't scored.
- **Null part:** `yes` when the part has no usable number, so BEAR has to price it by what it is. This is about the
  part, not about which test it was in: a part with a number BEAR once failed to read is `no`.
- **Price:** a reference, not a target. eBay prices move, so a run is never marked wrong for a different
  price; the price is there to compare against. Sheet rows keep the price the part was listed at. Five photos had no line of their own on the sheet,
  so their price is the one BEAR listed them at under another name: IMG_4421 ISG off switch 42.99, IMG_4455
  roof light 19.99, IMG_4461 brightness switch 119.99, IMG_4481 display 24.99 (listed twice; the other was
  19.99); IMG_4404 hazard switch was never listed, so it is blank.
  Blank when there is none (the null part answer key had no prices).
- **Right listings, right words, wrong words** (in the records only): which eBay listings count as the same
  part, by the rule in [null-part-answer-key.md](null-part-answer-key.md). Copied from that key and its rows
  for the Venga incident folders.
- **Saved at:** when the row was saved in the Mac app, or added to this file for the other sources.
- **Kind of part** is not recorded yet, so the title layout check can't use this key until it is.
- **Car** is the car as typed for the folder's run, so one car can appear in two spellings (Honda CR-V has a long
  and a short one).
- **Set:** `working` for day-to-day testing, `exam` for the held-out cars that are never looked at while fixing.

## Count

119 parts, all `working`: Kia Venga 32, Honda CR-V 27, Mazda 6 24, Hyundai i40 17, Mazda CX-5 9, Ford Focus 4, Ford S-Max 2, Peugeot Partner 2, Mitsubishi Shogun 2.

## Answers

| Photo | Car | Part | Right number | Price | Null part | Set | Source |
|---|---|---|---|---|---|---|---|
| 014.JPEG | MAZDA 6 MK2 2008 SEDAN 2.5 PETROL | Bumper Mounting Bracket | none | 19.99 | yes | working | Mac review app |
| 0116ep.JPEG | MAZDA 6 MK2 2008 SEDAN 2.5 PETROL | White Fuel Filler Flap | none | 19.99 | yes | working | Mac review app |
| 0119.JPEG | MAZDA 6 MK2 2008 SEDAN 2.5 PETROL | Fuel Cap | none | 19.99 | yes | working | Mac review app |
| 0124.JPEG | MAZDA 6 MK2 2008 SEDAN 2.5 PETROL | Interior Door Handle | none | 19.99 | yes | working | Mac review app |
| 0132.JPEG | MAZDA 6 MK2 2008 SEDAN 2.5 PETROL | White Exterior Door Handle | none | 24.99 | yes | working | Mac review app |
| 0150.JPEG | MAZDA 6 MK2 2008 SEDAN 2.5 PETROL | Window Motor | none | 29.99 | yes | working | Mac review app |
| 0164.JPEG | MAZDA 6 MK2 2008 SEDAN 2.5 PETROL | Light Control Module Relay | GS1G 67890A | 29.99 | no | working | Mac review app |
| 0175.JPEG | MAZDA 6 MK2 2008 SEDAN 2.5 PETROL | Crash Impact Sensor | G33C 676NO | 24.99 | no | working | Mac review app |
| 0185.JPEG | MAZDA 6 MK2 2008 SEDAN 2.5 PETROL | Clutch Pedal Position Switch | none | 39.99 | yes | working | Mac review app |
| 0194.JPEG | MAZDA 6 MK2 2008 SEDAN 2.5 PETROL | SRS Airbagged Side Impact Crash Sensor | none | 19.99 | yes | working | Mac review app |
| 01101.JPEG | MAZDA 6 MK2 2008 SEDAN 2.5 PETROL | Heated Seat Switch | GS1D 66 420 | 19.99 | no | working | Mac review app |
| 01109.JPEG | MAZDA 6 MK2 2008 SEDAN 2.5 PETROL | Fuse Relay Box Module | GS1D-66750A | 19.99 | no | working | Mac review app |
| 01123.JPEG | MAZDA 6 MK2 2008 SEDAN 2.5 PETROL | Bluetooth Hands-Free Phone Microphone | none | 19.99 | yes | working | Mac review app |
| 01131.JPEG | MAZDA 6 MK2 2008 SEDAN 2.5 PETROL | Keyless Entry / Central Locking Rf Receiver | GAN6-67-5R0C | 24.99 | no | working | Mac review app |
| 01141.JPEG | MAZDA 6 MK2 2008 SEDAN 2.5 PETROL | SRS Airbagged Side Impact Crash Sensor | none | 19.99 | yes | working | Mac review app |
| 01144.JPEG | MAZDA 6 MK2 2008 SEDAN 2.5 PETROL | Door Tailgate Control Module | GS1M 626K0 |  | no | working | Mac review app |
| 01155.JPEG | MAZDA 6 MK2 2008 SEDAN 2.5 PETROL | Interior Courtesy Roof Light | none | 24.99 | yes | working | Mac review app |
| 01167.JPEG | MAZDA 6 MK2 2008 SEDAN 2.5 PETROL | Steering Wheel Button Switches | GS1F664M0D | 19.99 | no | working | Mac review app |
| 01186.JPEG | MAZDA 6 MK2 2008 SEDAN 2.5 PETROL | Steering Wheel Button Switches | 03744420 | 19.99 | no | working | Mac review app |
| 01190.JPEG | MAZDA 6 MK2 2008 SEDAN 2.5 PETROL | Brake Light Switch Sensor | none | 19.99 | yes | working | Mac review app |
| 01201.JPEG | MAZDA 6 MK2 2008 SEDAN 2.5 PETROL | Heated Seat Button Switch | none | 19.99 | yes | working | Mac review app |
| 01203.JPEG | MAZDA 6 MK2 2008 SEDAN 2.5 PETROL | Windscreen Rain and Light Sensor | BP4K-66-5G0A |  | no | working | Mac review app |
| IMG_3137.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | General Purpose Relay | G8HL-H71 | 19.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_3153.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | General Purpose Relay | RC-5102 | 19.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_3159.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | Relay Cleaner Control Module | none | 19.99 | yes | working | boss's listing sheet (Venga incident folders) |
| IMG_3169.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | General Purpose Relay | G8HL-H71 | 19.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_3178.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | Mass Air Flow Sensor | AFH70M-62A | 20.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_3185.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | General Purpose Relay | G8HL-H71 | 19.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_3204.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | General Purpose Relay | G8HL-H71 | 19.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_3210.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | Horn | none | 19.99 | yes | working | boss's listing sheet (Venga incident folders) |
| IMG_3217.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | Bumper Mount Bracket | none | 19.99 | yes | working | boss's listing sheet (Venga incident folders) |
| IMG_3225.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | Door Mirror Corner Triangle Trim | none | 39.99 | yes | working | boss's listing sheet (Venga incident folders) |
| IMG_3232.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | Dashboard Blank Button Switch | none | 19.99 | yes | working | boss's listing sheet (Venga incident folders) |
| IMG_3238.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | Door Mirror Corner Triangle Trim | none | 39.99 | yes | working | boss's listing sheet (Venga incident folders) |
| IMG_3243.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | Windscreen Washer Pump | none | 19.99 | yes | working | boss's listing sheet (Venga incident folders) |
| IMG_3251.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | Interior Heater Flap Motor Actuator | MF113800-2380 | 19.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_3260.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | Parking Sensor Switch | none | 23.99 | yes | working | boss's listing sheet (Venga incident folders) |
| IMG_3278.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL 6 SPEED MANUAL GEARBOX | Headlight Washer Relay Fuse Box Cover | none | 19.99 | yes | working | boss's listing sheet (Venga incident folders) |
| IMG_0745.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | Seat Belt Stalk Buckle |  |  | yes | working | null part answer key |
| IMG_0765.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | Electric Window Switch |  |  | yes | working | null part answer key |
| IMG_0781.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | Seat Belt Stalk Buckle |  |  | yes | working | null part answer key |
| IMG_0788.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | Electric Window Motor |  |  | yes | working | null part answer key |
| IMG_0797.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | Middle Seat Belt Buckle |  |  | yes | working | null part answer key |
| IMG_0804.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | Bumper Reflector |  |  | yes | working | null part answer key |
| IMG_0811.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | Bootlid Tailgate Lock Catch |  |  | yes | working | null part answer key |
| IMG_0820.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | Number Plate Light |  |  | yes | working | null part answer key |
| IMG_0829.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | Electric Window Motor |  |  | yes | working | null part answer key |
| IMG_0837.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | Interior Door Handle |  |  | yes | working | null part answer key |
| IMG_0843.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | Alarm Siren Horn |  |  | yes | working | null part answer key |
| IMG_0853.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | Interior Door Handle |  |  | yes | working | null part answer key |
| IMG_0861.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | Electric Window Motor |  |  | yes | working | null part answer key |
| IMG_0870.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | Exterior Door Handle |  |  | yes | working | null part answer key |
| IMG_0880.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | Electric Window Regulator Motor |  |  | yes | working | null part answer key |
| IMG_0889.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | Interior Door Handle |  |  | yes | working | null part answer key |
| IMG_0898.JPEG | HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL 6 SPEED MANUAL GEARBOX | Seat Belt Stalk Buckle |  |  | yes | working | null part answer key |
| IMG_6527.JPEG | FORD FOCUS MK3 2012 HATCHBACK 1.6 DIESEL | Engine Mounting Bracket |  |  | yes | working | null part answer key |
| IMG_6536.JPEG | FORD FOCUS MK3 2012 HATCHBACK 1.6 DIESEL | Engine Mount |  |  | yes | working | null part answer key |
| IMG_6546.JPEG | FORD FOCUS MK3 2012 HATCHBACK 1.6 DIESEL | Engine Oil Level Sensor |  |  | yes | working | null part answer key |
| IMG_6556.JPEG | FORD FOCUS MK3 2012 HATCHBACK 1.6 DIESEL | Injector Spill Rail |  |  | yes | working | null part answer key |
| IMG_3898.JPEG | FORD S-MAX MK1 2007 2.0 DIESEL | Engine Mounting Bracket |  |  | yes | working | null part answer key |
| IMG_3915.JPEG | FORD S-MAX MK1 2007 2.0 DIESEL | Throttle Body |  |  | yes | working | null part answer key |
| IMG_3104.JPEG | MAZDA 6 MK2 2008 SEDAN 2.5 PETROL | Throttle Body |  |  | yes | working | null part answer key |
| IMG_3122.JPEG | MAZDA 6 MK2 2008 SEDAN 2.5 PETROL | Brake Master Cylinder with Reservoir |  |  | yes | working | null part answer key |
| IMG_0176.JPEG | PEUGEOT PARTNER MK1 2003 FACELIFT 1.9 DIESEL | Instrument Cluster Speedometer |  |  | yes | working | null part answer key |
| IMG_0188.JPEG | PEUGEOT PARTNER MK1 2003 FACELIFT 1.9 DIESEL | Heater Blower Motor Fan |  |  | yes | working | null part answer key |
| IMG_2065.JPEG | MITSUBISHI SHOGUN/PAJERO GLS 1998 2.8 DIESEL | Vehicle Tool Kit in Tray |  |  | yes | working | null part answer key |
| IMG_2071.JPEG | MITSUBISHI SHOGUN/PAJERO GLS 1998 2.8 DIESEL | Front Corner Indicator Light |  |  | yes | working | null part answer key |
| IMG_3143.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL | Yaw Rate Sensor | 39960-STK-A01 | 19.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_3199.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL | Horn | 55BI1200 | 19.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_3275.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL | Control Module Unit | 39670-SWW-G02 | 19.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_3286.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL | Steering Wheel Volume Control Switch | none | 19.99 | yes | working | boss's listing sheet (Venga incident folders) |
| IMG_3294.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL | Headlight Adjustment and Wing Mirror Control Switch | none | 19.99 | yes | working | boss's listing sheet (Venga incident folders) |
| IMG_3305.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL | Steering Wheel Cruise Control Switch | none | 19.99 | yes | working | boss's listing sheet (Venga incident folders) |
| IMG_3568.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL | Heater Blower Fan Motor | AV272700-5080 | 39.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_3587.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL | Tailgate Third Brake Light | none | 19.99 | yes | working | boss's listing sheet (Venga incident folders) |
| IMG_3592.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL | Tailgate Rear Wiper Motor | none | 49.99 | yes | working | boss's listing sheet (Venga incident folders) |
| IMG_3605.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL | Rear Door Lock | 72611-SWA-E1 | 29.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_3612.JPEG | HONDA CR-V MK3 2008 2.2 DIESEL | Parking Sensor Wiring Loom | 32131-SWA-E002 | 24.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_3065.JPEG | MAZDA CX-5 MK1 2014 2.2 DIESEL | 4-Pin Black Relay | V23134-J59-X431 | 19.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_3075.JPEG | MAZDA CX-5 MK1 2014 2.2 DIESEL | Under Bonnet Fuse Box Lid Cover | none | 19.99 | yes | working | boss's listing sheet (Venga incident folders) |
| IMG_3078.JPEG | MAZDA CX-5 MK1 2014 2.2 DIESEL | Multi-Use Blue Relay | 156700-2560 | 19.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_3086.JPEG | MAZDA CX-5 MK1 2014 2.2 DIESEL | Battery Negative Wire Cable | none | 19.99 | yes | working | boss's listing sheet (Venga incident folders) |
| IMG_3097.JPEG | MAZDA CX-5 MK1 2014 2.2 DIESEL | 5-Pin Grey Relay | UM46-67-720 | 19.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_3104.JPEG | MAZDA CX-5 MK1 2014 2.2 DIESEL | Glow Plug Wiring Loom | none | 19.99 | yes | working | boss's listing sheet (Venga incident folders) |
| IMG_3112.JPEG | MAZDA CX-5 MK1 2014 2.2 DIESEL | 4-Pin Black Relay | ACM33221 | 19.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_3120.JPEG | MAZDA CX-5 MK1 2014 2.2 DIESEL | Body Control Module | KD45-675X0C | 24.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_3125.JPEG | MAZDA CX-5 MK1 2014 2.2 DIESEL | Relay Box with Two Relays | V23134-J59-X431 | 19.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_4756.JPEG | KIA VENGA MK1 2012 1.4 PETROL | Front ABS Sensor | 95680-1P000 | 19.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_4763.JPEG | KIA VENGA MK1 2012 1.4 PETROL | Dash Air Vent | 84770-1P000 | 24.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_4776.JPEG | KIA VENGA MK1 2012 1.4 PETROL | Dash Air Vent | 84775-1P000 | 63.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_4788.JPEG | KIA VENGA MK1 2012 1.4 PETROL | Engine Bay Fuse Box | 91321-1P520 | 42.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_4794.JPEG | KIA VENGA MK1 2012 1.4 PETROL | Battery Holder Tray | 37150-1P360 | 29.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_4805.JPEG | KIA VENGA MK1 2012 1.4 PETROL | Positive Battery Wiring Loom | 91850-1P021 | 29.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_4493.JPEG | KIA VENGA MK1 2012 1.4 PETROL | Steering Wheel Audio Control Switch | 96700-1P000 | 19.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_4496.JPEG | KIA VENGA MK1 2012 1.4 PETROL | 5-Pin Power Relay | 95225-2D000 | 19.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_4511.JPEG | KIA VENGA MK1 2012 1.4 PETROL | Steering Wheel Switches Multi Function | 96700-1P100 | 19.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_4515.JPEG | KIA VENGA MK1 2012 1.4 PETROL | Light Brown Relay | 95220-2S000 | 19.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_4525.JPEG | KIA VENGA MK1 2012 1.4 PETROL | Engine Control Unit ECU | 39118-2B280 | 49.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_4534.JPEG | KIA VENGA MK1 2012 1.4 PETROL | Multi-Use Blue Relay | 95230-3A400 | 19.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_4557.JPEG | KIA VENGA MK1 2012 1.4 PETROL | Multi-Use Green Relay | 95224-2D000 | 19.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_4566.JPEG | KIA VENGA MK1 2012 1.4 PETROL | Airbag ECU | 95910-1P000 | 44.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_4589.JPEG | KIA VENGA MK1 2012 1.4 PETROL | Ignition Barrel and Key | 81920-1P000 | 79.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_4604.JPEG | KIA VENGA MK1 2012 1.4 PETROL | Dashboard Air Vents | 97480-1P000EQ | 28.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_4622.JPEG | KIA VENGA MK1 2012 1.4 PETROL | Steering Column Combination Switch | 93420-2K560 | 35.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_4640.JPEG | KIA VENGA MK1 2012 1.4 PETROL | Front Air Vent | 97490-1P000EQ | 19.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_4645.JPEG | KIA VENGA MK1 2012 1.4 PETROL | Main Relay | 39160-3C200 | 19.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_4661.JPEG | KIA VENGA MK1 2012 1.4 PETROL | Heater Control Panel | 97250-1P160EQ | 44.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_4668.JPEG | KIA VENGA MK1 2012 1.4 PETROL | Front ABS Sensor | 95670-1P000 | 19.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_4392.JPEG | KIA VENGA MK1 2012 1.4 PETROL | Internal Door Lock Switch | 93700-1P950 | 24.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_4395.JPEG | KIA VENGA MK1 2012 1.4 PETROL | Rear Seatbelt Catcher Buckle | none | 20.99 | yes | working | boss's listing sheet (Venga incident folders) |
| IMG_4404.JPEG | KIA VENGA MK1 2012 1.4 PETROL | Hazard Warning Switch | 93790-1P900, 93790-1P950 |  | no | working | boss's listing sheet (Venga incident folders) |
| IMG_4410.JPEG | KIA VENGA MK1 2012 1.4 PETROL | Rear Seatbelt Catcher Buckle | none | 20.99 | yes | working | boss's listing sheet (Venga incident folders) |
| IMG_4421.JPEG | KIA VENGA MK1 2012 1.4 PETROL | ISG Off Switch | 93390-1P800, 93300-1P810 | 42.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_4426.JPEG | KIA VENGA MK1 2012 1.4 PETROL | Middle Seat Belt Stalk Buckle | none | 19.99 | yes | working | boss's listing sheet (Venga incident folders) |
| IMG_4441.JPEG | KIA VENGA MK1 2012 1.4 PETROL | Front Seat Belt Stalk Buckle | none | 19.99 | yes | working | boss's listing sheet (Venga incident folders) |
| IMG_4455.JPEG | KIA VENGA MK1 2012 1.4 PETROL | Interior Roof Light | 92850-1M000 | 19.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_4461.JPEG | KIA VENGA MK1 2012 1.4 PETROL | Headlight Brightness Adjust Switch | 94950-1P900 | 119.99 | no | working | boss's listing sheet (Venga incident folders) |
| IMG_4466.JPEG | KIA VENGA MK1 2012 1.4 PETROL | Middle Rear Seatbelt Catcher Buckle | none | 20.99 | yes | working | boss's listing sheet (Venga incident folders) |
| IMG_4481.JPEG | KIA VENGA MK1 2012 1.4 PETROL | Multifunction Display Screen Unit | 94101-1P011 | 24.99 | no | working | boss's listing sheet (Venga incident folders) |
