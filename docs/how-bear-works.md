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
   A photo already read (byte-identical, same model, prompt and car) reuses its saved read if it found a number.
4. **Check on eBay:** every reading is searched on eBay UK; a number nobody lists is not used, and a maker's name
   (FoMoCo, DENSO, BOSCH ...) is never a number. Hard reads get look-alike-letter rescues.
5. **Choose and price:** Jev (OpenRouter's Decisions API) picks the number. Before it is used, the number must pass
   three checks: the **part-type check** (Jev: do its listings sell one kind of part, or a mix like a factory
   code printed on many parts?), the **photo check** (Gemini 3.5 Flash looks at the photo and the listings:
   is it that kind of part?) and Jev's
   **listing check** (it vetoes wrong listings, and if it vetoes them all the number is rejected). A number that
   fails, the next one is tried (up to 3). The price is the most common price rounded up to x.99, never below 19.99.
   **Number family:** when no number read is strongly listed (3+ listings) and every number tried failed, BEAR
   searches eBay for the read number's family and puts up to 2 family numbers, most listed first, through the
   same three checks: other revisions of a Hyundai/Kia/Toyota or Honda number (i40 window motor 82450-3Z000,
   which nobody lists, is sold as 82450-3Z010), a VW/Audi, Mazda or Ford number without its letter revision,
   and a Ford number read with extra characters in front of its 4-character prefix (NOAA6T-18C815-DG is
   AA6T-18C815-DG). The line shows the number read off the part (for the Ford case, without the extra
   characters); the title, price and link come from the family listing. A family's listings are other
   versions of the part, so three rules keep its price honest: where the revision is two or more characters
   starting with a letter (Ford BH, Honda E002), only listings whose revision starts with the same letter
   count (Focus wiper motors BM51-17504-A? are the left one, -B? the right); each seller counts once per
   price; and the family is not priced when its listings' prices spread more than 2x or name both sides.
   Letters that say where the part goes (RH, RR, FL) are never taken for a revision. It adds about 1 eBay
   search per part that gets there and no model cost unless a family number is found. `family` in
   `trace.json` lists what it found, `family_refused` why a family was not priced.
   `BEAR_NUMBER_FAMILY` in `.env` (read at each `/run`, no restart) says what the number family may do:
   `trial` (default) runs it on every part it reaches but leaves every line as if it were off, and writes
   what it would have priced to a `Number family trial` tab: the photo, the number read, the main tab's
   answer, price and link, and the family number with its answer, price and link (or which check stopped
   it). A folder where it reached nothing gets no tab. `family_trial` in `trace.json` holds the same. `on`
   lets it price the main tab as described above; `off` skips it. It stays on trial until its answers in
   real folders show it is at least as accurate as today's system on the same parts.
6. **Name:** Qwen 3.8 Flash turns the listing title into a short part name (25 parts per call). If it fails, the
   bot retries only the names twice before reporting.
7. The card in the channel ends green with the spreadsheet, or red with what to do.

**Every line is right, or it is not there** (owner, 28 Nov 2026): a wrong line is worse than a missing one.
So a part whose own number can't be found (none read, none on eBay, or every number failed the checks) is
treated exactly like a part with **no part number** (a door handle, a towing eye, a badge) and priced by what
it is (`BEAR_NO_NUMBER=off` in `.env` switches this off): the photo read's description of the part, an eBay search for
the channel's car + that part (listings for another model, generation, year range, fuel or engine size are
dropped: a Focus Mk2 part for a Mk3, a 2.2 diesel throttle body for a 2.5 petrol), Jev (looking at the photo)
keeps only listings of that kind of part, and BEAR's usual price rule. Fewer than 3 kept: eBay's search by photo adds listings that name this car and that Jev says
are the same kind of part, and even 1 or 2 checked listings are priced. The side the yard wrote on the part
(NF, OR ...) goes first in the name; the line has no number and links the listing the price came from. Nothing
kept at all leaves the FAILED row. `run_steps/price_without_number.py`; about 0.03p for each part that gets there.
`trace.json` in each run says what every check did for each part (`brand_dropped`, `type_check`, `gate`,
`veto_all`, `to_stage4`, `no_number`).

A photo BEAR looked at but couldn't price gets up to 3 eBay search-by-image look-alikes in place of its FAILED
line: written like any other line (car - name, price on the x.99 rule), shaded orange, to check by eye; or one
"none found" line. A photo that failed because a service was down keeps its FAILED line, so run the folder again.

**Null part ID** (`run_steps/null_part_id.py`, in testing) is the new `/run` step for null parts (parts where
the number steps ended with no usable part number: none read, or every reading rejected). It is controlled by
`BEAR_NULL_PART_ID` in `.env` (read at each `/run`, no restart): `off` (default: today's system only),
`test` (today's system still fills the main `Parts` tab, and null part ID also runs and fills a second
`Null part ID test` tab comparing both answers and their costs side by side), or `on` (null part ID fills the
main tab with light blue lines when sure and cleaned orange fallback look-alikes when not sure, and today's
no-number pricing and possible matches do not run). Every null part ID model call is logged under its own
`null_part_id_*` tag in `spend.jsonl`, and the folder's spend cap still applies.

**Part number test set** (`run_steps/collect_test_parts.py`) gathers test cases for comparing future changes. With
`BEAR_TEST_SET=on` in `.env` (read at each `/run`, no restart), every finished run adds the parts whose own part
number was found, until 120 different parts are saved (`BEAR_TEST_SET_PARTS`). A part is left out if it is a null
part, its number came from eBay's search by photo or a look-alike-letter rescue, it is a FAILED row or possible
match, or the final check flagged or repaired its line. A part whose photo or number is already saved is skipped, so
all 120 are different parts. Each is saved in `<storage>/test-set/` on the server (not git: the photos are big):
`photos/001.jpg ...` and `parts.jsonl` (its number, finished line, price, listing, the photo read and the run
notes). It costs nothing. `python3 run_steps/collect_test_parts.py` says how many are saved.

`#part-id` is a second way in, one checked photo at a time (`partid/`). There are five #part-id channels,
`#part-id-1` to `#part-id-5`, all the same, each with its own folder, cards and runs, so several people can
work at once without mixing their parts. `/newfolder` there takes the folder's
name and the car. Each part photo gets a card with Jev's top 3 part numbers (read with the car given) to pick
from, ✏️ to type the right one, 🚫 for a part with no number, and the part's name (`partid/find_part_name.py`):
for a numbered part from its eBay UK listings (null part ID when nobody lists the number), and for a null part
from null part ID. **Null part ID is on in
#part-id**, though `/run` in the car channels keeps it off until it is proved: #part-id has its own switch,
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

**Cost**, per part: about **0.5p** for a part with a number (the photo check on each number is most of it)
and about **0.15p** for a null part (no number), with null part ID adding about 0.02p of that. The search by
photo is an eBay search and costs nothing. Measured 1 Dec 2026 on 6 folders (65 photos: 19 with a number, 46
null parts, mostly the null part test folders; converted at about $0.79 to £1), so the figure for a part with
a number rests on few parts. Before the photo and part-type checks were added it was about 0.13p (measured 16 Nov 2026: $0.52 over 318 parts in 25 `/run` folders, 0.164 US cents a part; usually 0.10 to 0.19 US cents, the latest Mazda runs 0.15 to 0.27). #part-id is not counted. Each folder has its own cap, `BEAR_RUN_CAP_USD`. The spend
cost log (`spend.jsonl` in each run folder) records cost and token counts per call.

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
| V01 | The final check flagged rows in a posted spreadsheet: check them before listing |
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
