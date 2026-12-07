# BEAR

BEAR reads the part numbers off photos of used car parts, prices each part against live eBay UK
listings, and makes a spreadsheet ready for listing. You use it through the BEAR website, on your own
devices through Tailscale: start a folder, upload the part photos, process it and download the
spreadsheet. Or through Discord: each car has its own channel, `/newfolder` starts a folder, you upload
the part photos, and `/run` posts the finished spreadsheet back. It costs about 0.5p a part with a number
and 0.15p a part without one.
BEAR is built with Grok, Grok Build, Antigravity CLI, Claude CLI and Codex.

## Start here

| You want to… | Read |
|---|---|
| Know what BEAR does today | [docs/how-bear-works.md](docs/how-bear-works.md) |
| Set up or look after the server | [docs/server-setup.md](docs/server-setup.md) |
| See how every Discord post looks | [docs/discord-posts.md](docs/discord-posts.md) |
| Know what a word means (folder, line, FAILED, Jev…) | [GLOSSARY.md](GLOSSARY.md) |
| Work on the code (people and AI) | [AGENTS.md](AGENTS.md): the rules and a full map |
| See what changed between versions | [CHANGELOG.md](CHANGELOG.md) |

## What's in the repo

| Folder or file | What it is |
|---|---|
| `run_steps/` | The `/run` work: reads the photos, checks the numbers on eBay, picks a listing and price, runs null part ID (`null_part_id.py`, controlled by `BEAR_NULL_PART_ID`), checks every line, writes the spreadsheet. `collect_test_parts.py` saves the part number test set (`BEAR_TEST_SET`). Also `score_null_parts.py`, run by hand on the server to score runs on null parts |
| `discordbot/` | The Discord bot, its wording, and the server's install and update files (`deploy/`) |
| `partid/` | The five #part-id channels (`#part-id-1` to `#part-id-5`): folders of part photos, each part number and part name checked on a card (using null part ID for null parts), then priced by the `/run` steps with `/sheet`; also `part_stickers.py`, which draws printable part stickers (no command uses it yet) |
| `website/` | The BEAR website (its own service on the server, reached through Tailscale) |
| `tests/` | Free offline tests: `python3 tests/run_all.py`. Folder timings: `tests/test_folder_times_offline.py` |
| `docs/` | The guides above, Jev's answers (`jev-api.md`), the null part answer key (`null-part-answer-key.md`), decisions and why (`adr/`), notes for agents (`agents/`) and older, dated plans (`history/`) |
| `GLOSSARY.md` | BEAR's words |
| `AGENTS.md`, `CLAUDE.md` | Rules for anyone working on the repo (`CLAUDE.md` just points to `AGENTS.md`) |
| `VERSION`, `CHANGELOG.md` | The version number and what changed |
| `requirements.txt` | What Python needs installed (plus `discordbot/requirements.txt`) |

## Compare folder times

Run `python3 tests/test_folder_times_offline.py --repeat 5` before and after a change on the same machine.
Each test sends the same five sample parts through the run to a finished spreadsheet. The four folders
cover clear numbers, one slow photo read, numbers already checked on cards, and possible matches
when all five photos have no number and no-number pricing is switched off.

The clock starts after the sample photos are created. The report shows the median time to the first
eBay search and to the finished spreadsheet, plus every individual folder time. Model and eBay replies
have fixed simulated waits so the comparison is free and repeatable. Each repetition starts with an
empty photo-read cache and checks the five spreadsheet rows against the expected parts and prices.
The offline tests check the results. Times vary by machine.

## Branches

`discord-bear` is BEAR: it's the live product, and the server runs whatever is on it (it updates
itself at 3am). `main` is the old Mac edition with the `bear ui` web page. It's retired and not
coming back. The server as it was before the October 2026 cleanup is the git tag `server-pre-cleanup`.
