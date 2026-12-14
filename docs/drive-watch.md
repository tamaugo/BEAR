# The Drive watcher

`drive_watch/watch_drive.py` says which folders of part photos in the Google Drive folder
**Zlompol - Alfie** are new or changed, so they can be sorted into parts. It only reads Drive.
It does not sort or price anything, and it is not part of the bot or the website.

## What it watches

| In Zlompol - Alfie | What happens |
|---|---|
| A folder | Reported once it has stopped changing, and again if its files change later |
| `TEST MATERIAL` | Each folder inside it counts as already done on the first check; later changes and new folders are reported |
| `file renamer`, `Experimento` | Never opened |
| `Q189 HCRV3-2 26-11`, `Q191 HCRV3-2 26-11`, `Q191 MCX5MK1-1 26-11` | Already being run: never opened |
| A loose file (not in a folder) | Ignored |

Folders are told apart by their Drive ID, so the lists are in the script as IDs.

A folder is ready when two checks in a row see the same files in it, so a half-uploaded folder
waits. If an upload pauses for longer than the time between checks, the folder is reported early and
then again as `updated`. Empty folders are not reported. Renaming a folder is not a change.

## What comes out

Each ready folder is one line added to `~/.local/state/bear-drive-watch/ready.jsonl`, and printed:

```json
{"folder_id": "…", "folder": "Q200 HCRV3-2 14-12", "files": 214, "change": "new", "found_at": "2026-12-14T09:20:00+00:00"}
```

This file is what the photo sorter should read. It and the SQL database are not built yet. The
watcher never removes lines, so whatever reads them keeps its own place. A line can rarely appear
twice (if the computer stops between writing it and saving), so treat `folder_id` + `found_at` as
possibly repeated.

`state.json` beside it remembers each folder. Delete it to start over: everything in TEST MATERIAL
counts as done again, and every other watched folder is reported again.

## Running it

It needs Orca running on this computer with Google Drive connected (`orca drive list root` works).

```sh
python3 drive_watch/watch_drive.py --dry-run   # check now, save nothing
python3 drive_watch/watch_drive.py             # one real check
```

Every 10 minutes, with `crontab -e` (cron does not know where `orca` is, hence `PATH`; use the path
of the checkout that stays):

```
*/10 * * * * PATH=$HOME/.orca/cli/bin:/usr/bin:/bin /usr/bin/python3 /path/to/bear/drive_watch/watch_drive.py >>$HOME/.local/state/bear-drive-watch.log 2>&1
```

A check that can't read Drive saves nothing and fails; the next one tries again. Two checks never
run at once. Nothing tells you when checks keep failing, so look at the log.

## How long it takes

A new folder is reported on the second check after its upload ends: within about 20 minutes with
checks every 10, plus the time of a check (about 80 seconds in December 2026). This holds only
while the computer is on and Orca is running.

## Google's rules and limits

`orca drive list` calls the Drive API's `files.list` with the connected account, which is the
supported way in: no web pages are scraped.

- A check in December 2026 made 90 listings. `files.list` costs 100 quota units and the limit is
  325,000 units a minute for each user ([limits](https://developers.google.com/workspace/drive/api/guides/limits)),
  so one check uses under 3% of a minute's allowance. Checks every 10 minutes make about 13,000
  listings a day. Listings grow by one for every folder and every 50 files.
- The listings count against the quota of Orca's Google project, not one of our own.
- A refused listing is tried again after 2, 4 and 8 seconds, as Google asks.
- The [API terms](https://developers.google.com/terms) forbid getting round limits and building
  stores of content without the owner's permission. The watcher keeps only folder names, IDs, file
  counts and a fingerprint of each folder, of the owner's own shared folder.
- Google's limits page says that from 1 February 2027 "external AI agents or similar access tools"
  must use Google's MCP servers or `gwscli` to reach Workspace data. Check then that Orca's Drive
  connection still works.

Google's cheaper way to follow changes is `changes.list` with a saved page token. `orca drive` does
not offer it, and calling it directly needs our own Google Cloud project and sign-in. Worth doing
only if the number of listings becomes a problem.
