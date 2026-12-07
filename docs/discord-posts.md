# How every Discord post looks

What people see and touch in the Discord server: the layout, the messages, the feel. The plan
is in [how-bear-works.md](how-bear-works.md), and setting up the VM and the bot is in [server-setup.md](server-setup.md).

- **Every message's look and wording** lives in [`discord_posts.py`](../discordbot/discord_posts.py). `bot.py` decides *when*
  to post, `discord_posts.py` decides *what it looks like*.
- **The server layout** is made by [`setup_discord_server.py`](../discordbot/setup_discord_server.py) (server-setup.md §3). It's safe to run again.
- **Mockup:** run `python3 discordbot/preview_posts.py`, then open the `discordbot/preview_posts.html` it writes. It draws
  the real `discord_posts.py` posts in Discord's style. Click the channels on the left to switch views.
- **Checks:** `python3 tests/test_discord_look_offline.py` checks the wording and Discord's
  limits. `tests/test_discord_flow_offline.py` drives the real bot through every card.

---

## 1. The feel, in five rules

1. **One message per run.** `/run` posts a single card and edits it as it goes:
   checking → waiting for uploads → *Running 12 parts* → queued → running → done/failed.
   A folder should leave three bot messages in the car channel: the 📁 marker, the run card, and
   the spreadsheet. Six status lines per folder would bury the photos.
2. **Colour shows the state.** Grey = working, amber = waiting on something, green = done,
   red = problem. You can tell how a folder went without reading anything.
3. **The car channel only shows what the uploader can do.** For a problem the uploader can fix
   (`BEAR-D…`), the card says what to do and links to the exact photo. For a problem the owner
   must fix (name model, credit, timeouts), the card says *"Nothing for you to do: the owner
   has been told"*. Mentions of `.env`, logs and model names stay in `#bear-errors`.
4. **Phone first.** Short lines, the action in **bold**, no walls of text. Photo links are
   tap targets.
5. **Quiet by default.** Small refusals (wrong channel, bad folder name, "still running") are only
   seen by the person who typed the command. Discord shows them as "Only you can see this".

---

## 2. Server layout

```
BEAR Parts
├── 🐻 BEAR
│   ├── #how-to-bear       read-only; the bot posts and pins the guide (discord_posts.guide)
│   ├── #bear-errors       read-only for staff; bot posts problems + "BEAR is up"
│   ├── #update-log        read-only; the bot posts what changed in each update
│   └── #part-id-demo, #part-id-1 ... #part-id-5   six the same: a folder each, part photos checked on cards, /sheet
├── 🚗 Cars                (CARS_CATEGORY_ID) one channel per car
│   ├── #ford-fiesta-mk7-2012     topic: FORD FIESTA MK7 2012 HATCHBACK 1.4 DIESEL
│   └── #vw-golf-mk6-2010         topic: VW GOLF MK6 2010 ESTATE 1.6 TDI
└── 🗄️ Done                finished cars are moved here (keeps Cars under 50 channels)
```

**Car channels**
- Name: `make-model-mark-year`, lowercase, e.g. `ford-fiesta-mk7-2012`. The name is only for
  people. BEAR reads the car from the **topic**.
- Topic: the exact vehicle text, **make first**, e.g. `FORD FIESTA MK7 2012 HATCHBACK 1.4 DIESEL`.
- Pin the guide in each car channel too (right-click the guide → Pin, or have the bot post it).
- When a car is finished, drag the channel into **🗄️ Done**. Commands there are refused.
  (Discord allows 50 channels per category and 500 per server.)

**Folder names:** anything the owner types, e.g. `Q184`, kept exactly as typed. The spreadsheet is named
after it: `Q184.xlsx`. The only refusals are an empty name or one too long for a file name (about 200
letters). A character no file name can hold (`/ \ : * ? " < > |`) is swapped for its look-alike in the file
name only (`Q1/2` → `Q1／2.xlsx`). SKUs for `/rename` follow the same rule.

**Emoji:** none needed: only part-number photos are uploaded and every photo is a part (💸
was dropped on 2026-10-27). Later, maybe: four custom emojis for location (`:nsf:` `:nsr:` `:osf:` `:osr:`). Upload them as server emojis so they look the
same on every phone.

**Roles and permissions**

| Who | Car channels | `#how-to-bear` | `#bear-errors` |
|---|---|---|---|
| `@everyone` (staff) | View, Send, Attach Files, Add Reactions, Use Application Commands, Read History | View, Read History | View, Read History |
| `BEAR` (the bot's role) | + Manage Messages, Embed Links | + Send, Manage Messages (to pin) | + Send, Attach Files, Embed Links |
| Owner | everything | everything | everything |

`setup_discord_server.py` sets these up. The bot needs **Embed Links**, or the cards don't show. The
invite link in server-setup.md §2 includes it.

**Notifications:** set the server's default to *Only @mentions* so each upload doesn't ping
everyone. The owner can set `#bear-errors` to *All messages* so problems still ping them.

---

## 3. Every message, in order

| When | What people see | `discord_posts.py` |
|---|---|---|
| Typing `/` | `/newfolder` *Start a new folder of parts (in #part-id, type the car too)*, `/run` *Finish the folder and price every photo in it*, `/status` *See which folders BEAR is working on*, `/rename` *Rename every photo in this folder to SKU-1, SKU-2 ... and get them back as a zip*, `/quit` *Stop everything /run or /rename is doing in this channel*, `/sheet` *#part-id: end the folder and get its spreadsheet straight away*, `/update` *Update BEAR to the latest version and restart it (anyone can)*, `/health` *Check BEAR's keys, credit, eBay calls today and disk space*, `/summary` *What BEAR has cost and done this week so far, day by day* | `COMMANDS` |
| `/health` | In the channel, for everyone: green *BEAR health: all good*, or red with what needs a look (keys, credit, eBay calls today, disk) | `health_card` |
| `/summary` | In the channel, for everyone: *This week so far* (since Monday): cost, runs, % higher or lower than the same days last week, updates, a line per day | `summary_card` |
| Finished, but photos arrived after `/run` started | The green card adds: *2 uploads arrived after /run started … /run again* | `done_card(late=)` |
| `/newfolder Q184` | `📁 Folder **Q184**` + a brand-red card: the car, then the three steps | `folder_card` |
| `/newfolder` while the last folder was never run | Only you: *"Heads up: folder Q183 was never run…"* | `open_folder_warning` |
| `/newfolder Q184 HONDA CR-V ...` in #part-id | `📁 Folder **Q184**` + a brand-red card: the car, then post the part photos and **/sheet** | `partid_folder_card` |
| `/newfolder Q184` in #part-id (no car typed) | A box: *Folder name* (filled in) and *Car, make first* | `FolderBox` |
| A photo in #part-id with no folder open (or while it is priced) | The photo is deleted; a note saying why goes away after 20 seconds | `partid_channel.refuse` |
| `/sheet` in #part-id | The same run card as `/run`, from *Checking the folder* (it waits for photos still being read) to green with `<folder name>.xlsx` | `run_card`, `done_card` |
| Someone types text | Nothing: it stays in the channel and BEAR ignores it (only photos are read) | none |
| `/run` | One card: *Checking the folder* | `run_card("checking")` |
| …photos still arriving | Same card, amber: *Waiting for uploads* | `run_card("waiting")` |
| …photos found | Same card: **Running 12 parts**, saving 7/12, with *"uploaded more? some photos aren't in this folder"* | `run_card("downloading")` |
| …2 folders already running | Same card, amber: *Queued: 1 folder ahead* | `run_card("queued")` |
| …BEAR running | Same card: *BEAR is pricing the parts (started 4 minutes ago)* | `run_card("running")` |
| Done | Same card, green: *BEAR priced 10 of 12 parts (2 not priced)* + the `.xlsx` | `done_card` |
| Problem the uploader can fix | Same card, red: title, what to do, links to the photo(s) | `problem_card` |
| Problem the owner fixes | Same card, red: *"Nothing for you to do: the owner has been told in #bear-errors"* | `problem_card` |
| Spreadsheet posted but parts lost to money | Amber: *Some parts not priced* | `problem_card(partial=True)` |
| In `#bear-errors` | `**Q184** encountered an issue — \`BEAR-D05\` — fix: …` + red card with meaning, car, link to the folder, log excerpt (+ log file) | `error_report` |
| Bot starts | Green *🟢 BEAR is up* card in `#bear-errors`, with the version (automatic: `VERSION` + merges since, e.g. 0.4.12) | `bot_started` |
| After an update | Green *🐻 BEAR updated to 0.4.13* in `#update-log`: the merged pull requests, linked | `update_log` |
| `/status` | *1 of 2 running*, one line per folder with a channel link | `status_card` |
| `/run` (beside the run card; only with `BEAR_RENAME_OFFER=1`, off since 2026-10-25) | Amber *🏷️ Rename the photos?* + **Rename photos** button (opens a SKU box), *closes in 1 minute* | `rename_card("offer")` |
| …left blank | Same card, grey: *No SKU given, photos not renamed* | `rename_card("skipped")` |
| …SKU typed | Same card: *Renaming 23 photos*, saving 10/23, then *Zip ready. It's posted after the spreadsheet* | `rename_card("saving"/"posting")` |
| After the spreadsheet | `🏷️ **MYSKU-1.zip** (1 of 2): MYSKU-1.jpg to MYSKU-14.jpg` + the zip; the card turns green | `zip_post`, `rename_card("done")` |
| `/rename MYSKU` | The same card and zips, with no BEAR run | `rename_card` |
| `/quit` | Run card red *Stopped*; rename card *Stopped* (a finished spreadsheet card is left as it is) | `stopped_card`, `rename_card("stopped")` |

Wording choices:
- **"folder"** everywhere, matching `/newfolder` and the 📁 marker.
- **"BEAR priced 10 of 12 parts"**, not "found 10 listings". The number is parts with a price.
  "Listings" suggests eBay ads, which would be wrong.

---

## 4. What's built, and what's left for the backend

**Built into `bot.py` (front-end changes only; the run, queue and download logic is unchanged):**
every post goes through `discord_posts.py`. Other changes:
- One live run card per `/run`, with the spreadsheet attached to its final edit.
- Owner-side fixes are kept out of car channels.
- D05/D06 cards link to the exact photos.
- "priced X of Y parts".
- A private heads-up on `/newfolder` when the previous folder was never run, or when the topic
  doesn't start with the make.
- A TEST MODE footer on simulated runs.
- `/status` is a private card.
- Command descriptions come from `discord_posts.COMMANDS`.
- The invite link now includes Embed Links.

**Still open for the backend (not done):**

| # | Change | Why it matters for the feel | Size |
|---|---|---|---|
| B1 | **Progress while running.** If BEAR printed per-photo progress to `bear.log` (the `progress-output` branch did), the bot could tail it every ~15 s and edit the card to "Pricing 7/12". | A 10-minute run that looks frozen feels broken. | M |
| B2 | **⚠️ reaction on the offending photos** for D05. `part_photos` would need to hand back the message objects, not just their links in the detail text. | They stand out when scrolling, not only via the link. | S |
| B3 | **Restart leaves a grey "Running" card behind.** On startup the bot could find cards still in a running state (bot messages whose embed colour is grey/amber) and turn them red: "The bot restarted, /run again". | Otherwise a card says "running" forever. | M |
| B4 | **Folder marker gets a ✅ after a successful run** so it's easy to see which folders are done when scrolling back. | Scanning a busy car channel | S |
| B5 | **Cost on the done card** ("cost 3p") from the run's `spend.jsonl`. `done_card` has a footer slot for it. | Owner sees spend without the VM | S |

## 5. Open questions for the owner

- Should the guide be pinned in every car channel, or only in `#how-to-bear`?
