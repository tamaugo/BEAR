# Rules for anyone (human or AI) working on this repo

BEAR reads part numbers off photos of used car parts, prices them against live eBay UK listings
and posts a spreadsheet. It runs as a Discord bot on a Debian VM. The owner is not a programmer:
explain things in plain English, and keep pull request descriptions plain.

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
- One pull request per piece of work, opened with `gh pr create --base discord-bear`, with a plain
  title and description. Give the owner the link. Merged branches are deleted: don't reuse them.

## How to work

- **Accuracy comes first.** The owner will pay more per part for better accuracy, up to about
  30p a part (today about 0.42p). Never make BEAR less accurate to make it cheaper.
- **Diagnose and propose before fixing** anything the owner didn't ask for: explain the cause,
  give options with a recommendation, and wait for the owner to choose.
- **No version bumps.** Don't change `VERSION` or `CHANGELOG.md`; the owner does that once a
  release is complete.
- **Keys never appear in chat, logs or code.** Never read or print `.env`.
- Say **"folder"**, never "box", and **"part photos"**, never "job photos" or "customer photos".
  Part photos are not secret (they're the kind of photo anyone sees on eBay). They stay out of git
  only because they're big: keep one in the repo only if code or a test needs it.
- **Keep the repo tidy.** No experiments, mockups or one-off scripts at the top level: delete them
  when done. Git keeps the history, so old code is deleted, not kept in a folder. Add anything new to the map below
  and to the README's map; `tests/test_repo_offline.py` fails if the README's map misses one.
- Words BEAR uses (folder, line, FAILED, Jev, stage 4 ...) are in `GLOSSARY.md`: use them.
- **#part-id stays separate from the `/run` pipeline.** Its code is in `partid/`,
  `discordbot/partid_bot.py` and `discordbot/partid_sheet.py`. `partid/` deliberately has its own
  copy of the reader prompt. Never change `bear2/` for #part-id.
- Every change keeps the offline tests passing and adds a test for what it changes.

## Map

| Where | What it is | State |
|---|---|---|
| `bear2/` | The `/run` pipeline: `run.py` (stages 1-3), `stage1_read.py` (photo read), `stage2_numbers.py` + `stage2b_rescue.py` (eBay checks), `stage3_listing.py` (pick listing, price), `stage4_no_number.py` (parts with no number, on unless `BEAR_NO_NUMBER=off`), `image_hints.py` (search by photo), `assemble.py` (part names, spreadsheet rows), `make_xlsx.py` (writes `results.xlsx`), `common.py` (eBay, OpenRouter, spend ledger), `configs.py` (models) | Live |
| `bear2/simulate.py` | Fake run for dev mode (`BEAR_SIM`), no credits | Live (tests) |
| `discordbot/` | The bot: `bot.py` (commands, runs), `look.py` (every post's wording), `folders.py` (folders, error codes), `upkeep.py` (usage log, weekly summary, housekeeping, health), `heartbeat.py`, `autoupdate.py` (nightly update), `renames.py`, `send.py` (`bear-send`), `setup_server.py` (lays out the Discord server), `mockup.py` (preview of the posts) | Live |
| `discordbot/partid_bot.py`, `partid_sheet.py`, `partid/` | #part-id channel | Live, separate |
| `discordbot/shadow.py`, `shadow_report.py` | Location shadow test | Dormant (off) |
| `discordbot/deploy/` | Server install and update (`setup.sh`, systemd services, `env.example`) | Live |
| `tools/` | `agent3_validator.py` (checks the finished lines), `jev_client.py` (Jev / Decisions API) | Live |
| `tests/` | Offline tests; `run_all.py` runs them all | Live |
| `docs/CURRENT.md` | What BEAR does today, in one page: read this first | Live |
| `docs/SETUP.md`, `docs/FRONTEND.md` | Server setup; how every Discord post looks | Live |
| `docs/agents/` | How agent skills use the issue tracker, labels and glossary | Live |
| `docs/history/` | Earlier plans, research, validation, the front end ↔ back end contract | History |
| `GLOSSARY.md` | BEAR's words and what they mean | Live |

The old Mac `bear` command and `bear ui` web page (branch `main`) are retired and not coming back:
don't build on them or copy from them.

**Tests** (free, no network, need `discord.py` and Pillow): `python3 tests/run_all.py` runs every
`tests/test_*.py` and must end with "passed". GitHub runs it on every pull request. A new test file
must also be added to the list in `discordbot/deploy/setup.sh` (the server runs that list on every
update); `tests/test_repo_offline.py` fails until it is.

**Server updates:** the server updates itself at 3am when `discord-bear` has new commits and no
folder is running, or straight away when the owner types `/update` or runs
`bash /opt/bear/discordbot/deploy/setup.sh` on the VM. It pulls `discord-bear`, runs the offline
tests and restarts the bot. So anything merged into `discord-bear` goes live that night. Assistants don't deploy; server access
is read-only and only when a task needs evidence.
