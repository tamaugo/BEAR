# How BEAR works today (28 Nov 2026)

What BEAR does now, in one page. Rules for working on it are in [`AGENTS.md`](../AGENTS.md); setting up
and running the server is in [`docs/server-setup.md`](server-setup.md); how every Discord post
looks is in [`docs/discord-posts.md`](discord-posts.md). Older plans and research are in
[`history/`](history/): they explain why things are as they are, but may be out of date.

## What it does

BEAR runs as a Discord bot and the BEAR website, side by side on a Debian VM. On the website (for your own
devices through Tailscale) you start a folder with its name and car, upload the part photos and process it;
see [server-setup.md part 11](server-setup.md#11-the-bear-website). In Discord each car has its own
channel, with the car (make first) in the channel topic. Either way a run works the same:

1. `/newfolder name:Q184` starts a folder. People upload the part-number photos below it; each photo is one part.
2. `/run` waits until uploads stop, downloads the photos and runs BEAR on them (up to 2 folders at once, the rest queue).
3. **Read:** Gemini 3.1 Flash Lite reads every possible part number on each photo, re-reading rotated if it finds none.
   The mark for the type of plastic (PP-GF20, PA 66 GF) is never a number, so a photo showing only that is re-read too.
   A photo already read (byte-identical, same model, prompt and car) reuses its saved read if it found a number.
4. **Check on eBay:** every reading is searched on eBay UK; a number nobody lists is not used, and a maker's
   name (FoMoCo, DENSO, BOSCH ...) is never a number. Nor is a plastic mark made by joining two readings or trying look-alikes.
   The part's **main number** (the one the photo read calls its
   own, on one label line or over two) comes first: if eBay has it, even once, nothing replaces it, not a side
   code, a joined-up number, a look-alike, the photo read's second guess or a number from eBay's search by photo.
   If eBay doesn't have it, the same number without its revision letters comes next (Ford `3M51-6030-BA` is
   searched as `3M51-6030`; the row keeps the full number), then the photo read's second guesses. Look-alike
   letters and the search by photo are a fallback, only for a number the photo read wasn't sure of (not clear, or
   it gave a second guess). A side code printed on the part (a factory code such as Mazda's `K5458`) is never used
   in its place: the part is treated as a null part, because no number is better than a false one. Side codes are
   only used when no main number was read; look-alikes are a fallback then too, never used when eBay has the
   number as read. If the eBay search for one of these fails, and eBay has none of those before it, the row says
   `eBay Lookup Unavailable`.
   A number printed over two label lines is also searched joined up, and half of it isn't used when eBay has the
   whole one. A main number under 9 characters (or of any length, under a line of 5 digits) is joined to the text
   beside it when that text could be the other line: the photo read calls it a main number too, or it has 3 or
   more characters with a digit (`39794-SDA` over `A03`, not `LH`). A rating such as `12V` or `0.5A` never is. One
   or two letters on the next line are joined as end letters when the first line is laid out like a VW or Audi
   number (`1K0 959 653` over `C`) or two groups with a dash, like Ford's (`3M51-6030` over `BA`), but never a
   side mark such as `LH` or `R`. Any other text beside a main number, side marks and ratings aside, is joined to it
   only when at least half of the eBay listings with either of them (one of 5 characters or more) write the two with
   no gap, as sellers do with one number: Mercedes `A 204 820 01` over `10` is sold as `A2048200110`, but Mazda's `AJ51` and `156700-2560`
   are two codes and are written apart, and `13255295AA` from one seller is outvoted by `13255295` from the rest. It
   counts the same with one letter in front, as Mercedes numbers are often printed without their `A`. When the first line is 5 digits (Hyundai/Kia, some Honda), it is searched like a
   number on one line: every reading of each line, each in full and with the letters on the end left off (`84775`
   over `1P0001S` is searched as `847751P0001S` and `84775-1P000`). Other readings stop being joined at 120 per
   photo. Once eBay has the joined number, what was read on either line alone is no longer a possible number, so
   another part's number that starts or ends the same can't be used.
   Photos are read, and parts priced, 20 at a time. A part's eBay searches (its readings and their look-alike
   rescues, and turned re-reads) all go off at once, keeping the same order, so a hard read takes about as long as
   one search rather than dozens. No more than 16 eBay searches run at once across the whole run, so eBay doesn't
   start refusing searches for coming too fast.
   A photo read that comes back blank, as prose or cut off before any number is not taken as "no number": it
   is asked once more, and if that fails too the row says `Model Unavailable`. So is a reply without the list of
   numbers, or with a list that can't be read. If a turned re-read fails twice and no other view finds a number,
   the row says `Model Unavailable` too. A whole number in a cut-off reply is kept and checked like any other.
5. **Choose and price:** Jev (OpenRouter's Decisions API) picks the number. Before it is used, the number must pass
   three checks: the **part-type check** (Jev: do its listings sell one kind of part, or a mix like a factory
   code printed on many parts?), the **photo check** (HY4 Flash looks at the photo and the listings:
   is it that kind of part? A reply that is not a clear yes or no is asked once more; if it is still unclear the
   row says `Model Unavailable`) and Jev's
   **listing check** (it vetoes wrong listings, and if it vetoes them all the number is rejected). A number that
   fails, the next one is tried (up to 3). The price is the most common price rounded up to x.99, never below 19.99.
6. **Name:** Qwen 3.8 Flash turns the listing title into a short part name (25 parts per call, all sent at the same time),
   then, in a separate call for the whole folder, says which **kind of part** each one is (engine, suspension, interior or
   exterior), which picks the layout of the part's title (below). If either fails, the bot retries only the names twice
   before reporting (BEAR-N01 to N03).
7. The card in the channel ends green with the spreadsheet, or red with what to do.

**Row order.** The spreadsheet's rows follow the part photos. On the website, and inside a zip posted in Discord,
that is the order the photos were taken (the time the camera saves in each), whatever their file names; photos with
no time saved go last (in a Discord zip, in the order the zip stores them; on the website, in upload order). Photos
posted straight into a Discord channel keep the order they were posted.

**Titles.** Each priced line starts with the part's own eBay title, laid out for its kind of part
(`run_steps/listing_title.py`):

| Kind of part | Layout | Example |
|---|---|---|
| Engine (engine, gearbox, fuel, intake, exhaust, cooling, engine electrics) | make, model, generation, year, engine size and fuel, gearbox, engine code - part name, part number | KIA VENGA MK1 2012 1.4 PETROL 5 SPEED MANUAL G4FA - Air Intake Pipe 281381P100 |
| Suspension (brakes, suspension, steering) | the engine layout | KIA VENGA MK1 2012 1.4 PETROL 5 SPEED MANUAL G4FA - Brake Caliper 581901P000 |
| Interior (inside the car, and every part that is not engine, suspension or painted bodywork: lights, mirror glass, locks ...) | make, model, generation, year, engine size and fuel - part name, part number | KIA VENGA MK1 2012 1.4 PETROL - Dashboard Vent 974901P000EQ |
| Exterior (body panels and parts painted in the car's colour) | make, model, generation, year, facelift, spec, colour - part name, part number | KIA VENGA MK1 2012 SILVER 9S - Off Side Front Wing Panel 841101P000 |

Every title has the year, and every part that has a part number has it in its title. The car's words are in capitals; the part name is written Like This.
All of the car's words come from the car as typed (the channel topic, or the car typed on the website), so put in it whatever
the titles should say, make first, in capitals or not: for example `KIA VENGA MK1 2012 1.4 PETROL 5 SPEED MANUAL
G4FA SILVER 9S`. Anything the car doesn't say is left out of the title, with no gap. BEAR places the words it knows:
MK1 is the generation; 2012 or 2008-2012 the year; 1.4, Petrol, TDCi or 110kW the engine; 5 Speed, Manual, Auto or DSG
the gearbox; Facelift, FL or Pre-Facelift the facelift; a trim such as Zetec, SE or GT Line typed after the year,
generation or engine is the spec; a colour (with the maker's name for it, such as Panther Black) and the paint code
straight after it (Silver 9S) is the colour; the words `PAINT CODE`, `COLOUR CODE` or `COLOR CODE` typed before a
colour or code are left out (`COLOR CODE: SILVER (9S)` is Silver 9S). German colours on a car card are known too
(`COLOR CODE 892/7 TITANGRAU METALIC`); a colour name in another language that doesn't end in a colour word BEAR
knows is only caught up to its code. A code with letters and digits typed after the
engine size or fuel (G4FA), or after `ENGINE CODE` or `ENGINE:` anywhere, is the engine code; the words `ENGINE CODE`
are left out. The first other word is the make (two for Land Rover, Alfa Romeo ...), and
every other word stays with the model, in the order typed, so a word BEAR doesn't know is never lost: it is in every
title (a body style such as Estate, a chassis code such as GJ, the Sport of Range Rover Sport). When the name model
isn't sure a part is painted bodywork, it doesn't call it exterior. The kind of part costs one more call to the name model for every 25 parts, a tiny fraction of a penny per
part (`part_kinds` in the call log).

**Colours in part names.** A part's colour comes from the photo read, never from an eBay title, because sellers
call a green relay blue. A colour in the name is swapped for the one on the photo (beige and brown count as the
same), and left out when the photo read gives none. A name with no colour gets one only for a relay or a painted
outside part (a fuel flap, door handle or mirror cover), so a bumper bracket or reflector doesn't gain one. In a long
title the car's extras, such as the gearbox, make room for the colour as they do for any name; if it still doesn't
fit in 80 characters, the colour is left out. Possible matches (the orange look-alike lines) keep their
listing's words.

FAILED rows keep their wording. Parts priced with no part number (no-number pricing, null part ID) get a title like
any other part, ending at the name. Possible matches (the orange look-alike lines) still start with the car as
typed, less its paint colour and colour code, then the name: they are suggestions to check by eye, not titles. A #part-id `/sheet` builds its lines with
the same steps, so its titles follow the same layouts.

**Notes about a row** (`run_steps/row_notes.py`): a row holds listing data only, so what BEAR has to say about
one is in `row_notes.json`, next to `results.xlsx` in the run folder. Every `/run` writes it, at no cost; it isn't
posted or offered for download. It has one entry per part photo: the photo, the number the photo read found and what
happened (an empty list when there is nothing to say):
`{"photo": "006.jpeg", "number": "93700-1P950", "happened": ["photo check said no to 93700-1P950"]}`. It says when
the read number had no eBay listing, when the part-type check or photo check said no or the listing check rejected
every listing (and for which number), when the read number isn't used and the part goes to null part ID or no-number
pricing as a null part (and whether that priced it), and when the row uses a different number from the one read.

**eBay titles** can be at most 80 characters. What matters most in a title is the make, model, year, part number and
part name: those are never dropped. Everything else is extra, kept when it fits. A title over 80 is shortened by
`run_steps/listing_title.py`, checking the length after each step: first MERCEDES-BENZ becomes MERCEDES (the model, such as
S205, still says which car it is), then the extras go in this order: spec, facelift, MK, gearbox, colour, engine code,
engine size and fuel. No word is cut short. A title that still doesn't fit keeps only what matters most and the final
check flags its line (BEAR-V01) so a person shortens it by hand. A title under 80 is left exactly as it is.

**Every line is right, or it is not there** (owner, 28 Nov 2026): a wrong line is worse than a missing one.
So a part whose own number can't be found (none read, none on eBay, or every number failed the checks) is a
**null part**, priced by **null part ID** (below). With `BEAR_NULL_PART_ID=off` or `test` it is instead treated exactly like a part with **no part number** (a door handle, a towing eye, a badge) and priced by what
it is (`BEAR_NO_NUMBER=off` in `.env` switches this off): the photo read's description of the part, an eBay search for
the channel's car + that part (listings for another model, generation, year range, fuel or engine size are
dropped: a Focus Mk2 part for a Mk3, a 2.2 diesel throttle body for a 2.5 petrol), Jev (looking at the photo)
keeps only listings of that kind of part, and BEAR's usual price rule. Fewer than 3 kept: eBay's search by photo adds listings that name this car and that Jev says
are the same kind of part, and even 1 or 2 checked listings are priced. The name has no side or position words
(the listing may be for another side of the same part); the line has no number and links the listing the price came from. Nothing
kept at all leaves the FAILED row. `run_steps/price_without_number.py`; about 0.03p for each part that gets there.
`trace.json` in each run says what every check did for each part (`brand_dropped`, `type_check`, `gate`,
`veto_all`, `to_stage4`, `no_number`).


Also with null part ID `off` or `test`, a photo BEAR looked at but couldn't price gets up to 3 eBay search-by-image look-alikes in place of its FAILED
line: written like any other line (car - name, price on the x.99 rule), shaded orange, to check by eye; or one
"none found" line. A photo that failed because a service was down keeps its FAILED line, so run the folder again.

**Null part ID** (`run_steps/null_part_id.py`) is the `/run` step for null parts (parts where
the number steps ended with no usable part number: none read, or every reading rejected). It is controlled by
`BEAR_NULL_PART_ID` in `.env` (read at each `/run`, no restart): `on` (default), `off` (no-number pricing and possible matches, as above) or
`test` (no-number pricing still fills the main `Parts` tab, and null part ID also runs and fills a second
`Null part ID test` tab comparing both answers and their costs side by side). When `on`, null part ID fills the
main tab with light blue lines when sure and cleaned orange fallback look-alikes when not sure, and
no-number pricing and possible matches do not run. Every null part ID model call is in the call log under the
`null part ID` step and its own `null_part_id_*` tag, and the folder's spend cap still applies.

**Part number test set** (`run_steps/collect_test_parts.py`) gathers test cases for comparing future changes. With
`BEAR_TEST_SET=on` in `.env` (read at each `/run`, no restart), every finished run adds the parts whose own part
number was found, until 120 different parts are saved (`BEAR_TEST_SET_PARTS`). A part is left out if it is a null
part, its number came from eBay's search by photo or a look-alike-letter rescue, it is a FAILED row or possible
match, or the final check flagged or repaired its line (a line flagged only for a title over 80 characters can
still join: its number and price are not in doubt). A part whose photo or number is already saved is skipped, so
all 120 are different parts. Each is saved in `<storage>/test-set/` on the server (not git: the photos are big):
`photos/001.jpg ...` and `parts.jsonl` (its number, finished line, price, listing, the photo read and the run
notes). It costs nothing. `python3 run_steps/collect_test_parts.py` says how many are saved.

`#part-id` is a second way in, one checked photo at a time (`partid/`). There are six #part-id channels,
`#part-id-demo` then `#part-id-1` to `#part-id-5`, all the same (the demo one is for showing BEAR or trying it out), each with its own folder, cards and runs, so several people can
work at once without mixing their parts. `/newfolder` there takes the folder's
name and the car. Each part photo gets a card with Jev's top 3 part numbers (read with the car given) to pick
from, ✏️ to type the right one, 🚫 for a part with no number, and the part's name (`partid/find_part_name.py`):
for a numbered part from its eBay UK listings (null part ID when nobody lists the number), and for a null part
from null part ID. **#part-id has its own null part ID switch**,
`BEAR_PARTID_NULL_PART_ID` in `.env`, which is `on` unless set to `off` (then a null part shows the photo
reader's description and eBay's photo search look-alikes, as before). When null part ID isn't sure, the card
says so and shows the fallback look-alikes. The name lookups' model calls go in #part-id's spend. Changing the
number looks the name up again for the new number. ✅ Name OK verifies the name and ✏️ Change name lets you type the right one (looking it up on eBay UK
with the car); number and name are changed independently, and a name a person checked or typed stays when the
number changes. Each card also has
its location on the car: four side buttons (near side rear, near side front, off side rear, off side front) and
separate Front and Rear buttons on their own row for parts with no side. One location per card: picking Front or
Rear clears a side, picking a side clears Front or Rear, and clicking the picked button again clears it. `/sheet`
ends the folder straight away, with no wait for uploads or names still being looked up: the `/run` steps above
price each part with the number on its card (nothing is read twice), a 🚫 part as a null part, and the picked
location goes at the start of the part's name ("Near Side Front Door Handle", "Front Bumper", "Rear Wiper Motor"). It posts `<folder name>.xlsx`,
the same spreadsheet a car channel gets. The card's name goes to the `/run` steps in place of the photo reader's
description of the part when a person checked or typed it, or when null part ID found it for a 🚫 part. A name
BEAR took from a number's own eBay listing stays on the card only: the `/run` steps check that number's
listings against what the photo reader saw, and a name taken from those same listings would always agree.
A photo posted with no folder open is deleted.

**Cost:** the live figures are on the BEAR website, read from each run's **call log** (`spend.jsonl` in the run
folder): the usage panel shows the average cost per part over every run, and a run's **Call log** tab shows every
call it made and what each step cost. Don't copy cost figures into these docs: they go stale, the call log
doesn't. #part-id's own calls are in its own call log (`part-id/spend.jsonl`). Each folder has its own cap,
`BEAR_RUN_CAP_USD`.

**Call log:** one line for every model call, Jev call and eBay search (the search by photo too), written as it
happens, so a running folder's log is live. Each line says the step (`photo read`, `eBay check`, `hard-read
retry`, `pick and price`, `no-number pricing`, `null part ID`, `possible matches`, `building the lines`), the
part photo, why the call was made (`first read`, `read again: the first answer was broken`, `turned 90°: nothing
read upright`, `search by photo: ...`), which call (`tag`), what it found (the answer, cut to 300 characters, or
how many listings), its cost, tokens and seconds, and the error when it failed after its retries. An eBay
search answered from the 24-hour saved searches says `saved` and cost no eBay call. A call that eBay or
OpenRouter (Jev too) answered with "too many requests" (HTTP 429) on any try, even if a retry then worked, has
`pushed_back`, the number of times; calls that weren't pushed back don't have it. (The eBay login has no line of
its own, so its 429s aren't counted.) Calls made before the log
said its step show under "not recorded".

## When something goes wrong

eBay and Jev busy spells are retried; if a service stays down, BEAR fails fast and says which one in
the FAILED row (eBay Lookup / Jev / Model / Photo Read Unavailable). One bad photo is its own FAILED row.
Error codes go to the error channel with the fix:

| Code | Meaning |
|---|---|
| D01–D07 | Discord side: no car in the topic, no folder, no photos, a photo type BEAR can't read, a download failed, renaming failed |
| N01–N03 | The name model was busy, not answering, or gave unusable names (after two names-only retries) |
| K01 / K02 | Out of OpenRouter credit / the folder hit BEAR's spend cap |
| E01 | Most parts failed because eBay, Jev or a model was down (spreadsheet still posted) |
| V01 | The final check flagged rows in a posted spreadsheet: check them before listing (a title over 80 characters: shorten it by hand) |
| T01 | The run took over 2 hours |
| R01 | Anything else (log attached) |

A restart in the middle of a run marks its card "stopped by a restart": `/run` it again.

## Looking after itself

Every `/run` is added to a usage log (cost, parts, how it ended). Each Monday the error channel gets the
week's summary (cost, runs, change on the week before, updates); `/summary` shows this week so far (weeks start on Monday).
`/health` and `/summary` post in the channel, for everyone to see.
Once a day BEAR deletes run photos older than 4 days from the server (`BEAR_KEEP_DAYS`; they stay in
Discord) and checks its keys, credit and disk: the error channel hears only about problems, and
`/health` shows it all. eBay calls are counted, with a warning at 80% of the daily 5,000. Photos
uploaded after `/run` started are called out on the finished card. All of this is `discordbot/upkeep.py`.

## Where things are

The map of the repo is in the [README](../README.md) (short) and [AGENTS.md](../AGENTS.md) (every file).
BEAR's words are in [GLOSSARY.md](../GLOSSARY.md).

Settings live in `/opt/bear/.env` on the server; the full list is at the top of `discordbot/bot.py`.
The server updates itself at 3am when `discord-bear` has new commits and no folder is running
(`discordbot/autoupdate.py`); `/update` or `bash /opt/bear/discordbot/deploy/setup.sh` updates it straight away.
