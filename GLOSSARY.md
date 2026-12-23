# BEAR glossary

The words BEAR uses, in plain English. People and agents should use these words, and not swap in
others: for example say "folder", never "box", and "part photo", never "job photo".

## The things you work with

| Word | What it means |
|---|---|
| **Car** | The car a folder's parts come off, written make first (e.g. "HONDA CR-V MK3 2008 2.2 DIESEL"). It starts every **title** and goes into every eBay search. In Discord it is the **car channel**'s topic; on the **BEAR website** you type it when you start a folder. |
| **Car channel** | One Discord channel per car. The car goes in the channel topic. |
| **Folder** | A batch of part photos for one car. In Discord it is started in a car channel with `/newfolder name:Q184`; on the **BEAR website** with New Folder, a name and the car. Never "box". |
| **Part photo** | One photo of one used car part, usually showing its part number. They aren't secret: it's the kind of photo anyone sees on eBay. They stay out of git only because they're big. |
| **Run** | What `/run` (or Process Folder on the **BEAR website**) does to a folder: read every photo, price every part, make the spreadsheet. Up to 2 run at once, Discord's and the website's together; the rest queue. |
| **Card** | The single bot message for a run. It's edited as the run goes and ends green (done) or red (problem). |
| **Spreadsheet** (`results.xlsx`) | What a run posts: one line per part photo. |
| **Row notes** (`row_notes.json`) | What BEAR has to say about each row (e.g. "photo check said no to 93700-1P950"), one entry per part photo, in a file next to `results.xlsx`. Never in the row itself. |
| **Line** (or row) | One part in the spreadsheet: name, part number, price, listing link, photo. The rule is that **every line is right, or it isn't there**: a wrong line is worse than a missing one. |
| **Title** | The start of a priced line, written to be the part's own eBay title (not the title of the listing it was priced from): the car in capitals, a dash, the part name (Like This) and its part number when it has one. Its layout depends on the **kind of part** (`run_steps/listing_title.py`). Make, model, year, part number and part name matter most and are never dropped; at most 80 characters: a longer one loses its extras first, and one that still doesn't fit is flagged by the **final check**, never cut. Colours matter for pricing when they match the part in the photo (painted mirrors, door handles, flaps, trim), so colours are kept when they match the photo — never blindly copied from a seller's listing when the photo shows another colour. |
| **Kind of part** | Engine, suspension, interior or exterior, decided by the **name model** for each priced part; it picks the title's layout. Engine: make, model, generation (MK1), year, engine size and fuel, gearbox, engine code. Suspension (brakes, suspension, steering): the same as engine. Interior (also every part that is not engine, suspension or painted bodywork, such as lights and mirror glass): make, model and generation, year, engine size and fuel. Exterior (body panels and parts painted in the car's colour): make, model and generation, year, facelift, spec, colour. |
| **FAILED row** | A photo BEAR couldn't price. It says why (e.g. "eBay Lookup Unavailable"). |
| **Possible matches** | Up to 3 look-alike lines from eBay's search by photo, in place of a photo BEAR looked at but couldn't price. Each is written like any other line (car, part name, price) and shaded orange, so it is checked by eye. If eBay finds none, the photo's line says "none found". One line is always a part or what a part could be. |
| **Main number** | The number the photo read says is the part's own. When it is on eBay, nothing replaces it. When it isn't, a **side code** is never used in its place: no number is better than a false one. |
| **Side code** | Any other number on a part, such as a factory code printed on many different parts (Mazda's K5458). Only used when no **main number** was read. |
| **Null part** | A part photo where BEAR ends up with no usable part number: it read none, or every number it read was rejected. Avoid "no-number part", "unnumbered part". |
| **Null part ID** | The system that prices a **null part** with no checking by hand: one trusted line, shaded light blue so you know it priced it. A null part line is right when the listing is the same kind of part for the same car model (side and front/rear don't matter). When it isn't sure, the row says so and the **fallback** is shown instead of a guess. It is on by default in `/run` (`BEAR_NULL_PART_ID=off` in `.env` goes back to **no-number pricing** and **possible matches**) and in #part-id, where it names null parts on the cards (`BEAR_PARTID_NULL_PART_ID=off` switches it off there). |
| **Part number test set** | 120 different parts whose own part number BEAR found, saved with their part photo and finished line, to compare future changes against. Never a **null part**, a number from eBay's search by photo, a rescued number, or a flagged line (a line flagged only for a title over 80 characters can join). Collected on the server by `run_steps/collect_test_parts.py` when `BEAR_TEST_SET=on`. |
| **Fallback** | What a **null part** gets when **null part ID** isn't sure: the **possible matches** for the photo, in place of a failed line, so there is still something to go off. |
| **Photo sorter** | The system that sorts a folder's part photos into parts: one group per part with every photo of that part, one key photo marked (the clearest part number photo, or the clearest whole view of a **null part**), and photos that show no part set aside. It also reads the **car card**. Only the grouping and which parts are null parts matter: BEAR reads the part numbers itself. Its results will go into the SQL database that feeds the answer key (#152). Not built into BEAR yet: so far it has been run by hand on the test folders. Nothing to do with the part picker (#152). |
| **Car card** | The white card with the car's details printed on it (make, model, year, body, engine size and fuel, gearbox, colour code, engine code), photographed on its own and next to each part. Not the bot's **card**. |
| **#part-id** | The channels for putting parts into BEAR one checked photo at a time: six the same, `#part-id-demo` then `#part-id-1` to `#part-id-5`, each with its own folder, so several people can work at once. `#part-id-demo` is for showing BEAR to someone or trying it out; it runs and prices exactly like the others. Start a **folder** with its name and car, post the **part photos** (each gets a card: Jev's top 3 part numbers to pick from, or type your own, and where the part goes on the car), then `/sheet` prices the folder with the `/run` steps straight away and posts `<folder name>.xlsx`, the same spreadsheet a car channel gets. Its channel code is in `partid/`. |
| **#bear-errors** | The error channel. Problems, error codes and the weekly summary go here. |
| **BEAR website** | The page for using BEAR from a browser on your own devices (Tailscale only): start folders, upload part photos, process them, download the spreadsheets, and see spend and server health. It runs on the BEAR server and is taking over from Discord. Not the retired `bear ui` web page on `main`. |
| **Hand-checked answers** | `docs/hand-checked-answers.jsonl`: the right part name, part number and price for each test part photo, checked by a person (never by AI), made with the Mac review app (`review_parts/`). Each part is a **working** part or an **exam** part. |
| **Parts database** | Every part from the listing sheets and every part photo, in one file you can see, search and change on a page (`parts_database/`). It keeps everything; only parts marked for **testing** or the **exam** are meant for testing BEAR. |
| **Main photo** | The one photo of a line in the **parts database** that BEAR is given. The line's other photos are kept with it to check by eye. |
| **Photo suggestion** | The photos an AI thinks show one line in the **parts database**, with the one it would make the **main photo**. Nothing is matched until a person says yes. |
| **Checked line** | A line in the **parts database** whose name, number and price a person has confirmed or corrected beside its **main photo** in **Check parts**, the only place a line can be confirmed. **Parts** shows the tick and can clear it. Changing the line there keeps the tick. Never marked by AI. Accepting a **photo suggestion** doesn't make a line checked. |
| **Skipped line** | A line in the **parts database** a person looked at and wasn't sure about. It isn't checked, and its name, number and price are left as they were. The note and whether the number can be read in the **main photo** are saved. |
| **Fast check** | The 30–40 working parts (`"fast_check": true`) run while working on a fix: the hardest cases and some easy ones. |
| **Exam parts** | Hand-checked parts from cars never looked at while writing fixes. Only run at a milestone, never mixed with the working parts. |
| **Side-by-side run** | Two versions of BEAR run on the same test parts on the same day (`run_steps/side_by_side.py`), so eBay's changes can't fake a better score. |
| **Scorecard** | What a side-by-side run prints: before → after, the parts fixed, every part that got worse, what is still wrong by cause, the cost per part and the run time. |
| **The Venga incident** | The 14 Dec 2026 live listing sheet (Kia Venga, Honda CR-V, Mazda CX-5; issue #182) where too many rows came back with wrong parts, swapped look-alike numbers or bad seller titles (such as a dash vent called Headlight and a green relay called Blue Relay). It kicked off the human-verified live test set and the back-to-basics reset. |

## How a run works

A `/run` goes through these steps, in this order. Call them by these names (see the naming rule below).

| Word | What it means | File |
|---|---|---|
| **The photo read** | An AI reads every possible part number on the photo, plus what the part is. | `run_steps/read_photos.py` |
| **The eBay check** | Each reading is searched on eBay UK. A number nobody lists isn't used. | `run_steps/check_on_ebay.py` |
| **The hard-read retry** | For hard-to-read parts (cast metal, faded labels), tries look-alike letters (0/O, 8/B…), only when the photo read wasn't sure of the **main number** and it has no eBay listing. | `run_steps/retry_hard_reads.py` |
| **Pick and price** | Jev picks the number and the listings, then the price is set. | `run_steps/pick_and_price.py` |
| **No-number pricing** | Prices a part with no usable number (a door handle, a badge) by what it is, searching eBay for this car plus that part. Used when **null part ID** is off or in test. | `run_steps/price_without_number.py` |
| **Possible matches** | eBay's search by photo, for photos still unpriced. Also **null part ID**'s **fallback**. | `run_steps/possible_matches.py` |
| **Building the lines** | Fixed rules turn each result into a finished line. The only AI here writes the part name and says the kind of part. | `run_steps/build_lines.py` |
| **Final check** | Checks every finished line. Flagged lines give error V01. | `run_steps/final_check.py` |

| **Jev** | OpenRouter's Decisions API. It makes BEAR's judgement calls: which number, which listings to keep. |
| **The photo reader** | The AI that does the photo read (Gemini). In old code and in FAILED rows it's still called "Agent 1". |
| **Part-type check** | Jev: do this number's listings all sell one kind of part, or a mix? |
| **Photo check** (gate) | An AI compares the photo with the listings: is it that kind of part? |
| **Listing check** (veto) | Jev throws out wrong listings (pairs, sets, bigger assemblies). If it throws out all of them, the number is rejected. |
| **Price rule** | The most common price across the listings, rounded up to the next x.99, never below 19.99. |
| **Name model** | The cheap model that turns a listing title into a short part name, and says the **kind of part** in a separate call (`BEAR_NAME_MODEL`). |
| **Location** | Where the part goes on the car, picked with a button on a `#part-id` card (one per card: a side, or **Front** / **Rear** on their own). It goes at the start of the part's name ("Near Side Front Door Handle", "Front Bumper", "Rear Wiper Motor"). Only a card gives a part a location: BEAR takes none from the part photo or its file name. |

## Money and safety

| Word | What it means |
|---|---|
| **Spend cap** | The most one folder may spend (`BEAR_RUN_CAP_USD`). Hitting it gives error K02. |
| **Call log** | `spend.jsonl` in each run: one line for every model call, Jev call and eBay search, with its step, part photo, why it was made, what it found, cost, tokens and seconds. A call that eBay or OpenRouter answered with "too many requests" (HTTP 429), on any try, even if a retry then worked, also has `pushed_back`: how many times. Calls that weren't pushed back don't have it. The BEAR website's **Call log** tab shows it. |
| **Run notes** | `trace.json` in each run: what every check did for each part. |
| **Error code** | `BEAR-` plus a letter and number (D01, N02, K01, V01…). The full list is in [docs/how-bear-works.md](docs/how-bear-works.md). |
| **Test mode** (`BEAR_SIM`) | A fake run that uses no credit, used by the tests. |
| **Offline tests** | Free tests with no network: `python3 tests/run_all.py`. |
| **Shadow test** | A switched-off experiment that compared ways of reading the location. Its code is kept so it can be looked at again (`discordbot/shadow.py`). |
| **Heartbeat** | BEAR checking in with an outside monitor every 10 minutes, so you hear if the server goes down (`discordbot/heartbeat.py`). |

## The repo

| Word | What it means |
|---|---|
| **`discord-bear`** | The live branch. Whatever is merged here goes on the server that night. |
| **`main`** | The old Mac edition with the `bear ui` web page. It's retired. |

## Naming rule

Names should say what something does, in plain words, so nobody has to remember what a code means.

- **No numbered steps.** Never "stage 1", "stage 2-3", "step 2b" or `stage3.py`. Use the step's name: "the photo read",
  "pick and price", `pick_and_price.py`. Numbers in blocks of text are easy to forget and hard to read.
- **Files are named for what they do**: `check_on_ebay.py`, `write_spreadsheet.py`, not `helpers.py`, `misc.py` or
  `utils.py`. One job per file where possible.
- **Plain words, not AI or tech jargon.** Write it the way you'd say it out loud.
- **Words we keep on purpose:** veto, gate, heartbeat, shadow test, Jev.
- Old names still in the code because the server or saved runs need them (`BEAR_SIM`, `spend.jsonl`, `trace.json`,
  `agent3_results.txt`, "Agent 1/2" in FAILED rows, `tests/test_agent3_validator.py`) stay until they can be changed safely.

`tests/test_repo_offline.py` fails on any word in this table, except box, trace, candidate and Agent 1/2/3: those
are also right in other senses (a fuse box, `trace.json`, a read's candidates, the FAILED rows), so watch for them by eye.

| Don't write | Write |
|---|---|
| stage 1 / stage 2 / stage 2b / stage 3 / stage 4 | the photo read / the eBay check / the hard-read retry / pick and price / no-number pricing |
| Agent 1 | the photo reader |
| Agent 2, Agent 3 | (old /run code, gone: name the step instead) |
| deterministic | fixed rules, no AI |
| pipeline | the `/run` steps |
| consensus price | the most common price |
| spend ledger, cost log | call log |
| plumbing | shared code |
| candidate | possible number |
| trace | run notes |
| dev mode | test mode |
| box | folder |
| job photo, customer photo | part photo |
