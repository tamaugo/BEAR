# Rules for anyone (human or AI) working on this repo

BEAR reads part numbers off photos of used car parts, prices them against live eBay UK listings
and posts a spreadsheet. It runs as a Discord bot on a Debian VM. The owner is not a programmer:
explain things in plain English.

## Branches and pull requests

- **`discord-bear` is the live product** and the branch all work goes into. `main` is old and
  unsupported: don't branch from it or open pull requests into it.
- Start from an up-to-date `discord-bear`: `git fetch && git checkout -b <new-branch> origin/discord-bear`.
- **Never push straight to `discord-bear`.** Every change goes in through a pull request.
- **Who may merge** (no merge before GitHub's offline tests are green; a merge goes live on the
  server that night):
  - **Claude models** may merge pull requests (`gh pr merge`).
  - **Gemini, Grok and GPT models** never merge their own pull requests. Each one needs a code
    review first, from a Claude model or the owner, and whoever reviews it merges it.
- First run `gh pr list --state open` and tell the owner what is still open. Don't quietly build
  on top of an unmerged branch.
- One pull request per piece of work, opened with `gh pr create --base discord-bear`. Give the owner
  the link. Merged branches are deleted: don't reuse them.
- **Close an issue once it is fixed.** A pull request that fixes an issue says `Closes #<number>`
  in its description, so GitHub closes the issue when it is merged. An issue fixed some other way
  is closed by hand, with a comment saying which pull request or change fixed it.
- **Pull request layout:** the description follows the `pr` skill's layout exactly (Summary,
  Evidence, Merge Danger), in plain English using `GLOSSARY.md`'s words. Don't change that layout.
- **Pull request title:** one plain sentence saying what changes for BEAR, as the owner would say
  it ("Price parts that have no part number", not "feat(stage4): add no-number pricing"). No
  prefixes, ticket numbers or step numbers.

## How to work

- **Accuracy comes first.** The owner will pay more per part for better accuracy, up to **6p a part**,
  for every part, null parts included (today about 0.5p for a part with a number). Never make BEAR less
  accurate to make it cheaper.
- **Proof before merging a change to how BEAR picks or prices.** Open the pull request but leave it for
  the owner to merge once it is proved by scored runs (`run_steps/score_null_parts.py`: null parts, or with `--all`
  every row of whole folders).
- **A results row holds listing data only.** The rows go into a master sheet that is uploaded to eBay with
  its bulk upload, so no note, flag, warning or "not confirmed" goes in any cell of a row: not the title,
  number, price or any other column. Anything BEAR needs to say about a row goes in a separate file next to
  `results.xlsx` (JSON, for example). The one exception: FAILED rows and the shaded lines (look-alikes and
  the like), which the owner sorts by hand before anything reaches the master sheet.
  - Bad: `... - Door Lock Switch 93700-1P950 (number not confirmed) | 24.99 | ...`
  - Good: the row stays `... - Door Lock Switch 93700-1P950 | 24.99 | ...` and the note goes in the separate file.
- **Diagnose and propose before fixing** anything the owner didn't ask for: explain the cause,
  give options with a recommendation, and wait for the owner to choose.
- **No notes to yourself in the repo.** Code comments, test comments and docs say what the code does
  and why, for the next reader. Don't write who asked for it or when ("owner, 30 Nov 2026"). What the
  owner decided belongs in the docs (`docs/how-bear-works.md`, `GLOSSARY.md`), not in a comment.
- **No version bumps.** Don't change `VERSION` or `CHANGELOG.md`; the owner does that once a
  release is complete.
- **Folder names and SKUs are whatever the owner types, kept exactly.** Never add rules on which
  characters are allowed, never shorten or tidy them, and the spreadsheet is always named
  `<folder name>.xlsx`. The only refusals are an empty name or one too long for a file name; a
  character no file name can hold becomes its look-alike in the file name only.
  `tests/test_discord_offline.py` and `tests/test_discord_flow_offline.py` check this.
- **Keys never appear in chat, logs or code.** Never read or print `.env`.
- Say **"folder"**, never "box", and **"part photos"**, never "job photos" or "customer photos".
  Part photos are not secret (they're the kind of photo anyone sees on eBay). They stay out of git
  only because they're big: keep one in the repo only if code or a test needs it.
- **Keep the repo tidy.** No experiments, mockups or one-off scripts at the top level: delete them
  when done. Git keeps the history, so old code is deleted, not kept in a folder. Add anything new to the map below
  and to the README's map; `tests/test_repo_offline.py` fails if the README's map misses one.
- **Words and names:** use `GLOSSARY.md`'s words, and follow its **naming rule** for anything you
  name or write: no numbered steps ("stage 2b"), files named for what they do, plain words, not
  jargon.
- **The agent skills' own files stay as the skills set them up:** the "Agent skills" part of
  `CLAUDE.md` and everything in `docs/agents/`. Don't edit or rename them.
- **#part-id is a way to put parts into the `/run` steps.** Its channel code is in `partid/` (with its
  own copy of the reader prompt); `/sheet` prices a #part-id folder with the `/run` steps, using the
  number on each part's card (`run_steps/run.py --s1`). A change made for #part-id must leave `/run` in
  the car channels working exactly as before.
- **Some files can never be renamed or moved**: the 8 test files listed in
  `discordbot/deploy/setup.sh`, both `requirements.txt` files, everything in `discordbot/deploy/`,
  and `discordbot/bot.py`, `autoupdate.py`, `heartbeat.py`, `website/serve_website.py`. During an update
  the server keeps running the old `setup.sh`, and its installed services start these by path: renaming
  one makes every update fail and undo itself. `tests/test_repo_offline.py` has the full list.
- Every change keeps the offline tests passing and adds a test for what it changes.

## Map

| Where | What it is | State |
|---|---|---|
| `run_steps/bear_blood/` | Optional Blood library for matching eBay listings, grouping prices, fitting titles, writing spreadsheet rows and splitting titles for the parts database. [Build and compare](docs/blood.md) with `tests/time_blood.py` | Live (testing) |
| `run_steps/` | The `/run` steps, in order: `run.py` (runs every step), `read_photos.py`, `check_on_ebay.py`, `retry_hard_reads.py`, `pick_and_price.py`, `price_without_number.py` (no-number pricing, only when null part ID is `off` or `test`, and unless `BEAR_NO_NUMBER=off`), `null_part_id.py` (null part ID, behind `BEAR_NULL_PART_ID`: `on` by default, `off` or `test`), `possible_matches.py` (search by photo for unpriced photos), `build_lines.py` (part names, kind of part, finished lines), `listing_title.py` (the eBay title's layout for each kind of part, kept within 80 characters), `final_check.py` (checks every line, flags a title over 80), `write_spreadsheet.py` (`results.xlsx`), `row_notes.py` (what BEAR says about a row, in `row_notes.json`, never in the row). Shared: `match_the_part.py` (whether a listing is this part for this car; no-number pricing and null part ID both use it), `ebay_and_ai.py` (eBay search, model calls, call log), `jev_client.py` (Jev), `model_setup.py` (which models) | Live |
| `run_steps/fake_run.py` | Fake run for test mode (`BEAR_SIM`), no credits | Live (tests) |
| `run_steps/collect_test_parts.py` | Saves parts whose own number was found (photo + finished line) as the part number test set, up to 120, behind `BEAR_TEST_SET` (off by default); called at the end of every run | Live (testing) |
| `run_steps/score_null_parts.py` | Scores runs against the answer key (`docs/null-part-answer-key.md` or `docs/hand-checked-answers.jsonl`): null parts, or with `--all` every row (priced, right part, right number, clean title, cost per part). Run by hand, read-only and free; not a `/run` step | Live (testing) |
| `run_steps/side_by_side.py` | Runs two versions of BEAR on the same hand-checked test parts the same day and prints the scorecard (before → after, fixed, got worse, causes, cost, time). Spends nothing without `--go`; spend cap; one saved baseline a day. Run by hand; see `docs/side-by-side-runs.md` | Live (testing) |
| `discordbot/` | The bot: `bot.py` (commands, runs), `discord_posts.py` (every post's look and wording), `folders.py` (folders, error codes), `start_bear.py` (starts a run; the limit on runs at once, shared with the website), `upkeep.py` (usage log, weekly summary, housekeeping, health), `heartbeat.py` (is BEAR up?), `autoupdate.py` (nightly update), `rename_photos.py`, `bear_send.py` (`bear-send`), `setup_discord_server.py` (lays out the Discord server), `preview_posts.py` (draws the posts as a web page) | Live |
| `discordbot/shadow.py`, `shadow_report.py` | Location shadow test | Dormant (off) |
| `discordbot/deploy/` | Server install and update (`setup.sh`, systemd services, `env.example` = the settings template) | Live, never rename |
| `partid/` | #part-id: `partid_channel.py` (the six #part-id channels: `#part-id-demo`, `#part-id-1`, `#part-id-2`, `#part-id-3`, `#part-id-4`, `#part-id-5`), `find_part_number.py` (one photo), `find_part_name.py` (part name from eBay, null part ID for null parts, typed-name eBay lookup), `read_numbers.py`, `score_readings.py` (Jev), `photo_search.py` (eBay search by photo on a 🚫 card), `part_stickers.py` (draws a printable sticker for each part and a PDF of a folder's stickers; no command uses it yet) | Live |
| `website/` | The BEAR website, its own service (`bear-web`): `serve_website.py` (the website), `server_state.py` (reads the runs, spend and health off disk), `website_folders.py` (folders made on the website, their photos), `process_folder.py` (runs a website folder), `page.html` (the page), `preview_website.py` (the website with made-up runs, for screenshots; no server, no credit). Why it is built this way: `docs/adr/` | Live |
| `review_parts/` | Local macOS split-window app for hand-checking part photos to build the human-verified test set: `start_mac.command` (double-click launcher), `mac_ocr.swift` (local Apple Vision OCR), `answer_key.py` (Title Case naming, `.99` price formatting, OCR ranking, JSONL/Markdown export), `app/` (Electron desktop window with zoom/rotate/crop photo viewer, 3-field form, and built-in eBay UK + Google browser tabs) | Live (testing) |
| `parts_database/` | The parts database, run by hand on the dev box; its data is in `~/bear-parts/`, not in git: `parts_db.py` (the SQLite tables, reading a listing sheet in, saving and finding photos, matching photos to lines, changes and undo), `serve_database.py` (its page's server), `page.html` (the page), `match.js` (its Match photos tab), `photo_suggestions.py` (the AI's photo suggestions and the yes or no to each), `suggestions.js` (its Check suggestions tab), `check_lines.py` (a person's answer about one line: checked, corrected or skipped), `check.js` (its Check parts tab) | Live (testing) |
| `tests/` | Offline tests; `run_all.py` runs them all | Live |
| `tests/time_the_run.py` | Times a folder through the `/run` steps with stand-in models and eBay that wait as long as the real ones: each step's time, split into waiting on models, on eBay and on nothing, the slowest calls and parts, and the fastest possible; `--save`/`--compare` for before and after a change. Free, run by hand | Live (testing) |
| `docs/how-bear-works.md` | What BEAR does today, in one page: read this first | Live |
| `docs/server-setup.md` | Setting up and looking after the server | Live |
| `docs/discord-posts.md` | How every Discord post looks, and why | Live |
| `docs/jev-api.md` | How Jev's answers look, and its smoke test | Live |
| `docs/null-part-answer-key.md` | The answer key: the right answer for each test photo (null parts, and every part of three whole folders), its layout, how to score a run and how to rerun the whole test | Live (testing) |
| `docs/side-by-side-runs.md` | How to run two versions of BEAR side by side on the test parts, and how to read the scorecard | Live (testing) |
| `docs/live-test-plan.md` | Step-by-step plan for the human-verified live test set, glossary review, head-to-head scoring and getting back to 98% accuracy | Live (testing) |
| `docs/hand-checked-answer-key.md` | The live test set's answer key: every part checked by a person, from the Mac review app, the boss's listing sheet and the null part answer key (`docs/hand-checked-answers.jsonl` holds the full records and photo hashes) | Live (testing) |
| `docs/agents/` | How agent skills use the issue tracker, labels and glossary | Live |
| `docs/history/` | Earlier plans, research and checks, dated; may be out of date | History |
| `docs/adr/` | Decisions that are hard to undo, and why they were made | Live |
| `GLOSSARY.md` | BEAR's words and what they mean | Live |

The old Mac `bear` command and `bear ui` web page (branch `main`) are retired and not coming back:
don't build on them or copy from them.

**Tests** (free, no network, need `discord.py`, Pillow and segno): `python3 tests/run_all.py` runs every
`tests/test_*.py` and must end with "passed". GitHub runs it on every pull request. A new test file
must also be added to the list in `discordbot/deploy/setup.sh` (the server runs that list on every
update); `tests/test_discord_offline.py` fails until it is.

**Server updates:** the server updates itself at 3am when `discord-bear` has new commits and no
folder is running, or straight away when the owner types `/update` or runs
`bash /opt/bear/discordbot/deploy/setup.sh` on the VM. It pulls `discord-bear`, runs the offline
tests and restarts the bot. So anything merged into `discord-bear` goes live that night. Assistants don't deploy; server access
is read-only and only when a task needs evidence.
