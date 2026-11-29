# BEAR glossary

The words BEAR uses, in plain English. People and agents should use these words, and not swap in
others: for example say "folder", never "box", and "part photo", never "job photo".

## The things you work with

| Word | What it means |
|---|---|
| **Car channel** | One Discord channel per car. The car (make first) goes in the channel topic, and BEAR uses it to search eBay. |
| **Folder** | A batch of part photos in a car channel, started with `/newfolder name:Q184`. Never "box". |
| **Part photo** | One photo of one used car part, usually showing its part number. They aren't secret: it's the kind of photo anyone sees on eBay. They stay out of git only because they're big. |
| **Run** | What `/run` does to a folder: read every photo, price every part, post the spreadsheet. Up to 2 run at once; the rest queue. |
| **Card** | The single bot message for a run. It's edited as the run goes and ends green (done) or red (problem). |
| **Spreadsheet** (`results.xlsx`) | What a run posts: one line per part photo. |
| **Line** (or row) | One part in the spreadsheet: name, part number, price, listing link, photo. The rule is that **every line is right, or it isn't there**: a wrong line is worse than a missing one. |
| **FAILED row** | A photo BEAR couldn't price. It says why (e.g. "eBay Lookup Unavailable"). |
| **Possible matches** | Up to 3 shaded rows under an unpriced photo, from eBay's search by photo. Hints to check by eye, never a BEAR price. |
| **#part-id** | A separate channel: post one photo and get Jev's top 3 part numbers to pick from. Its code is separate from runs (`partid/`). |
| **#bear-errors** | The error channel. Problems, error codes and the weekly summary go here. |

## How a run works

| Word | What it means |
|---|---|
| **Stage 1: read** | A vision model reads every possible part number on the photo, plus what the part is. |
| **Stage 2: numbers** | Each reading is searched on eBay UK. A number nobody lists isn't used. **Rescue** (stage 2b) tries look-alike letters (0/O, 8/B…) on hard reads. |
| **Stage 3: listing** | Jev picks the number and the listings, and the price is set. |
| **Stage 4: no number** | Prices a part with no usable number (a door handle, a badge) by what it is, searching eBay for this car plus that part. |
| **Jev** | OpenRouter's Decisions API. It makes BEAR's judgement calls: which number, which listings to keep. |
| **Part-type check** | Jev: do this number's listings all sell one kind of part, or a mix? |
| **Photo check** | A vision model compares the photo with the listings: is it that kind of part? |
| **Listing check** (veto) | Jev throws out wrong listings (pairs, sets, bigger assemblies). If it throws out all of them, the number is rejected. |
| **Price rule** | The usual price across the listings, rounded up to the next x.99, never below 19.99. |
| **Name model** | The cheap model that turns a listing title into a short part name (`BEAR_NAME_MODEL`). |
| **Location** | The side the yard wrote on the part (NF, OF, NR, OR, NS, OS). It goes first in the name. |
| **Final check** | `pipeline/final_check.py` checks every finished line. Flagged lines give error V01. |

## Money and safety

| Word | What it means |
|---|---|
| **Spend cap** | The most one folder may spend (`BEAR_RUN_CAP_USD`). Hitting it gives error K02. |
| **Spend ledger** | `spend.jsonl` in each run: the cost and tokens of every model call. |
| **Trace** | `trace.json` in each run: what every check did for each part. |
| **Error code** | `BEAR-` plus a letter and number (D01, N02, K01, V01…). The full list is in [docs/how-bear-works.md](docs/how-bear-works.md). |
| **Dev mode** (`BEAR_SIM`) | A fake run that uses no credit, used by the tests. |
| **Offline tests** | Free tests with no network: `python3 tests/run_all.py`. |
| **Shadow test** | A switched-off experiment that compared ways of reading the location. |

## The repo

| Word | What it means |
|---|---|
| **`discord-bear`** | The live branch. Whatever is merged here goes on the server that night. |
| **`main`** | The old Mac edition with the `bear ui` web page. It's retired. |
