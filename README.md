# BEAR

BEAR reads the part numbers off photos of used car parts, prices each part against live eBay UK
listings, and makes a spreadsheet ready for listing. You use it through the BEAR website, on your own
devices through Tailscale: start a folder, upload the part photos, process it and download the
spreadsheet. Or through Discord: each car has its own channel, `/newfolder` starts a folder, you upload
the part photos, and `/run` posts the finished spreadsheet back. What it costs a part, live, is on the BEAR website (each
run's call log).
BEAR is built with Grok, Grok Build, Antigravity CLI, Claude CLI and Codex.

## Start here

| You want to… | Read |
|---|---|
| Know what BEAR does today | [docs/how-bear-works.md](docs/how-bear-works.md) |
| Set up or look after the server | [docs/server-setup.md](docs/server-setup.md) |
| See how every Discord post looks | [docs/discord-posts.md](docs/discord-posts.md) |
| Know what a word means (folder, row, PN, Jev…) | [GLOSSARY.md](GLOSSARY.md) |
| Work on the code (people and AI) | [AGENTS.md](AGENTS.md): the rules and a full map |
| See what changed between versions | [CHANGELOG.md](CHANGELOG.md) |

## What's in the repo

| Folder or file | What it is |
|---|---|
| `run_steps/bear_blood/` | Optional Blood library for matching eBay listings, grouping prices, fitting titles, writing spreadsheet rows and splitting titles for the parts database. [Build and compare](docs/blood.md) with `tests/time_blood.py` |
| `run_steps/` | The `/run` work: reads the photos, checks the numbers on eBay, picks a listing and price, runs null part ID (`null_part_id.py`, controlled by `BEAR_NULL_PART_ID`; it shares `match_the_part.py` with no-number pricing), lays each line's eBay title out for its kind of part and keeps it within 80 characters (`listing_title.py`), checks every line, writes the spreadsheet (`row_notes.py` puts what BEAR says about a row in a separate file). `collect_test_parts.py` saves the part number test set (`BEAR_TEST_SET`). Also `score_null_parts.py`, run by hand to score runs against the answer key (null parts, or every row with `--all`), and `side_by_side.py`, which runs two versions of BEAR on the hand-checked test parts and prints a scorecard |
| `discordbot/` | The Discord bot, its wording, and the server's install and update files (`deploy/`) |
| `partid/` | The six #part-id channels (`#part-id-demo`, then `#part-id-1` to `#part-id-5`): folders of part photos, each part number and part name checked on a card (using null part ID for null parts), then priced by the `/run` steps with `/sheet`; also `part_stickers.py`, which draws printable part stickers (no command uses it yet) |
| `website/` | The BEAR website (its own service on the server, reached through Tailscale); `preview_website.py` shows it with made-up runs, for screenshots |
| `review_parts/` | Local macOS split-window app for hand-checking part photos with Apple Vision OCR, auto-capitalised names, `.99` prices, and built-in eBay UK + Google tabs (`start_mac.command`) |
| `parts_database/` | The parts database: every part from the listing sheets and every part photo, with a page to see, search and change them ([how to use it](parts_database/README.md)) |
| `tests/` | Free offline tests: `python3 tests/run_all.py`; and `time_the_run.py`, which times a folder through the `/run` steps and shows which step takes longest (free, no key) |
| `docs/` | The guides above, Jev's answers (`jev-api.md`), the answer key for null parts and whole test folders (`null-part-answer-key.md`), the live test plan (`live-test-plan.md`), side-by-side runs (`side-by-side-runs.md`), the hand-checked answer key (`hand-checked-answer-key.md`, `hand-checked-answers.jsonl`), decisions and why (`adr/`), notes for agents (`agents/`) and older, dated plans (`history/`) |
| `GLOSSARY.md` | BEAR's words |
| `AGENTS.md`, `CLAUDE.md` | Rules for anyone working on the repo (`CLAUDE.md` just points to `AGENTS.md`) |
| `VERSION`, `CHANGELOG.md` | The version number and what changed |
| `requirements.txt` | What Python needs installed (plus `discordbot/requirements.txt`) |
| `LICENSE` | The MIT licence |

## Branches

`discord-bear` is BEAR: it's the live product, and the server runs whatever is on it (it updates
itself at 3am). `main` is the old Mac edition with the `bear ui` web page. It's retired and not
coming back. The server as it was before the October 2026 cleanup is the git tag `server-pre-cleanup`.

Licensed under MIT, see [LICENSE](LICENSE).
