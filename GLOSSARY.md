# BEAR glossary

The words used for BEAR, a tool that reads part numbers off photos of used car parts, prices them
against eBay UK listings and makes a spreadsheet.

**Only the names under [Names](#names) are used as names.** For anything else, say what it does in
plain words. Don't make up a short name for it and drop it into the middle of a sentence.

## Names

**folder**: a batch of part photos for one car.
_Avoid_: box

**part photo**: one photo of one used car part, usually showing its part number. Not secret.
_Avoid_: job photo, customer photo

**car card**: the white card with the car's details printed on it (make, model, year, body, engine size
and fuel, gearbox, colour code, engine code), photographed on its own and next to each part.

**PN**: part number. The number that is the part's own.
_Avoid_: main number

**factory code**: any other number printed on a part, often printed on many different parts (such as
Mazda's K5458). It is never used in place of a **PN** that eBay doesn't have.
_Avoid_: side code

**null part**: a **part photo** where BEAR ends up with no usable **PN**: it read none, or every number it
read was rejected.
_Avoid_: no-number part, unnumbered part

**row**: one part in the spreadsheet: name, **PN**, price, listing link and photo. Every row is right or it
isn't there: a wrong row is worse than a missing one. A row holds listing data only.
_Avoid_: line

**run**: what BEAR does to a **folder**: reads every photo, prices every part and makes the spreadsheet.

**spend cap**: the most one **folder** may spend.

**answer key**: the right part name, **PN** and price for each test **part photo**, checked by a person,
never by AI.
_Avoid_: hand-checked answers

**decision model**: a model that makes a judgement call instead of writing text. It is given some
information and a question, and returns a choice or a score.

**Jev**: the **decision model** BEAR uses (through OpenRouter's Decisions API). It picks which **PN** is
right and which listings to keep. Anything that replaces it is another **decision model**.

**model instructions**: what BEAR's own models are told while they work on parts. They are written in the
code, not in a file of their own.

**agent MD**: `AGENTS.md`, the file of rules for AI agents working on the code base. Not the **model
instructions**.

## What BEAR does, in plain words

These are descriptions, not names. How each one works is in [docs/how-bear-works.md](docs/how-bear-works.md).

### Putting parts in

- In Discord each car has its own channel, with the car (make first) as the channel's topic. On the BEAR
  website the car is typed when a folder is started.
- The BEAR website is for using BEAR from a browser on your own devices. It is taking over from Discord.
- #part-id is a set of six Discord channels for putting parts in one checked photo at a time, picking each
  part's PN and where it goes on the car.
- Sorting a folder's photos into one group for each part is done by hand so far; BEAR doesn't do it yet.

### During a run

- An AI (Gemini) reads every possible PN on each photo, and what the part is.
- Each number is searched on eBay UK, and a number nobody lists isn't used.
- When a number was hard to read, BEAR tries characters that look alike, such as 0 and O.
- Jev picks the number and listings, and the price is the most common one rounded up to x.99, never
  below 19.99.
- Before a number is used, three checks: do its listings sell one kind of part, does the photo show that
  kind of part, and which listings are wrong (pairs, sets, bigger assemblies).
- A null part is priced by working out what the part is and searching eBay for it for that car. It is right
  when the listing is the same kind of part for the same car model; side and front or rear don't matter.
- When BEAR isn't sure about a photo, it shows up to 3 similar-looking parts from eBay's search by photo,
  to check by eye.
- A cheap model writes each part's name and says whether it is engine, suspension, interior or exterior,
  which sets the layout of the title.
- A last check looks over every finished row and flags the doubtful ones.

### What comes out

- One spreadsheet for each folder, named after it.
- A title starts with the car in capitals, then the part name and its PN, in 80 characters at most. Its
  colour matches the part photo, never just the seller's listing.
- A row that says FAILED is a photo BEAR couldn't price, with the reason. A light blue row is a null part
  BEAR priced. An orange row is a similar-looking part to check by eye.
- Anything BEAR needs to say about a row goes in a separate file next to the spreadsheet, never in the row.

### Testing BEAR

- A free pretend run and the offline tests use no credit and no network.
- The parts database holds every part from the listing sheets and every part photo, on a page where they
  can be seen, searched, changed and checked against their photos.
- The answer key's parts are split in two: ones used while writing fixes, and ones from cars never looked
  at while writing fixes, run only at a milestone.
- Old and new BEAR can be run on the same test parts on the same day, to show what got better or worse.
- Parts whose own PN BEAR found can be saved, up to 120, to compare later changes against.
- The test set and the back-to-basics reset came from a live sheet for a Venga, CR-V and CX-5 (14 Dec 2026)
  with too many wrong rows.

### Looking after BEAR

- Every model call and eBay search is logged with its cost, and each run saves what every check decided.
- Problems get an error code and are posted in the #bear-errors channel, with a weekly summary.
- The server checks in with an outside monitor, so you hear if it goes down.
- `discord-bear` is the live branch: whatever is merged there goes on the server that night. `main` is
  retired.

## Naming rule

Names say what something does, in plain words.

- **No numbered steps.** Never "stage 1" or "step 2b". Say what the step does.
- **Files are named for what they do**: `check_on_ebay.py`, not `helpers.py`, `misc.py` or `utils.py`. One
  job per file where possible.
- **Plain words, not AI or tech jargon.** Write it the way you'd say it out loud.
- Old names still in the code because the server or saved runs need them (`BEAR_SIM`, `spend.jsonl`,
  `trace.json`, `agent3_results.txt`, "Agent 1/2" in FAILED rows, `tests/test_agent3_validator.py`) stay
  until they can be changed safely.

`tests/test_repo_offline.py` fails on any word in this table, except box, trace, candidate and Agent 1/2/3:
those are also right in other senses (a fuse box, `trace.json`, a read's candidates, the FAILED rows), so
watch for them by eye.

| Don't write | Write |
|---|---|
| stage 1 / stage 2 / stage 2b / stage 3 / stage 4 | what the step does |
| Agent 1 | the AI that reads the photo |
| Agent 2, Agent 3 | (old code, gone: say what the step does) |
| deterministic | fixed rules, no AI |
| pipeline | what a run does |
| consensus price | the most common price |
| spend ledger, cost log | the log of model calls and eBay searches |
| plumbing | shared code |
| candidate | possible number |
| trace | what each check decided |
| dev mode | a pretend run |
| box | folder |
| job photo, customer photo | part photo |
