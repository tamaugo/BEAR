# BEAR today (2026-11-28)

What BEAR does now, in one page. Rules for working on it are in [`AGENTS.md`](../AGENTS.md); setting up
and running the server is in [`discordbot/SETUP.md`](../discordbot/SETUP.md); how every Discord post
looks is in [`discordbot/FRONTEND.md`](../discordbot/FRONTEND.md). Older plans and research are in
[`history/`](history/): they explain why things are as they are, but may be out of date.

## What it does

BEAR runs as a Discord bot on a Debian VM. Each car has its own channel, with the car (make first)
in the channel topic.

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
   fails, the next one is tried (up to 3). The price is the market consensus rounded up to x.99, never below 19.99.
6. **Name:** Qwen 3.8 Flash turns the listing title into a short part name (25 parts per call). If it fails, the
   bot retries only the names twice before reporting.
7. The card in the channel ends green with the spreadsheet, or red with what to do.

**Every line is right, or it is not there** (owner, 28 Nov 2026): a wrong line is worse than a missing one.
So a part whose own number can't be found (none read, none on eBay, or every number failed the checks) is
treated exactly like a part with **no part number** (a door handle, a towing eye, a badge) and priced by what
it is (`BEAR_NO_NUMBER=off` in `.env` switches this off): stage 1's description of the part, an eBay search for
the channel's car + that part (listings for another model, generation, year range, fuel or engine size are
dropped: a Focus Mk2 part for a Mk3, a 2.2 diesel throttle body for a 2.5 petrol), Jev (looking at the photo)
keeps only listings of that kind of part, and BEAR's usual price rule. Fewer than 3 kept: eBay's search by photo adds listings that name this car and that Jev says
are the same kind of part, and even 1 or 2 checked listings are priced. The side the yard wrote on the part
(NF, OR ...) goes first in the name; the line has no number and links the listing the price came from. Nothing
kept at all leaves the FAILED row. `bear2/stage4_no_number.py`; about 0.03p for each part that gets there.
`trace.json` in each run says what every check did for each part (`brand_dropped`, `type_check`, `gate`,
`veto_all`, `to_stage4`, `no_number`).

Unpriced photos get up to 3 eBay search-by-image suggestions, shaded, to check by eye.
`#part-id` is separate: a photo posted there gets Jev's top 3 part numbers to pick from (`partid/`). A part
with no number is marked 🚫 and looked up on eBay by its photo; `/sheet` lists the look-alikes under it.

**Cost:** about 0.42p a part since the checks above, on folders where most parts have a number (the photo
check on every number is about 0.28p, the part-type check about 0.01p). Measured in a test on 28 Nov 2026 on
two folders where most parts had no number (Focus Mk3 Q263, Mazda 6 Mk2 Q244): 0.22p and 0.17p a part. Before them it was
about 0.13p (measured 16 Nov 2026: $0.52 over 318 parts in 25 `/run` folders, 0.164 US cents a part; usually 0.10 to 0.19 US cents, the latest Mazda runs 0.15 to 0.27). #part-id is not counted. Each folder has its own cap, `BEAR_RUN_CAP_USD`. The spend
ledger (`spend.jsonl` in each run folder) records cost and token counts per call.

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

| Where | What |
|---|---|
| `bear2/` | The `/run` pipeline (`run.py` and its stages, `assemble.py` for names and the spreadsheet) |
| `discordbot/` | The bot (`bot.py`), its wording (`look.py`), rules and error codes (`folders.py`), deploy files |
| `partid/`, `discordbot/partid_*.py` | #part-id |
| `tools/` | The final check (`agent3_validator.py`) and the Jev client |
| `tests/` | Six offline tests, run by GitHub on every pull request and by `setup.sh` on every update |
| `docs/history/` | Earlier plans, research, validation and the old front end ↔ back end contract |

Settings live in `/opt/bear/.env` on the server; the full list is at the top of `discordbot/bot.py`.
The server updates itself at 3am when `discord-bear` has new commits and no folder is running
(`discordbot/autoupdate.py`); `/update` or `bash /opt/bear/discordbot/deploy/setup.sh` updates it straight away.
