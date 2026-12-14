# Setting up and looking after the BEAR server

How to go from nothing to a working BEAR bot on a Debian 13 VM in Proxmox. The bot and both
BEAR runs live on the VM; the Mac is not involved. Takes about 30 minutes.

1. Make the VM (Proxmox)
2. Make the Discord bot and channels
3. Install BEAR on the VM (one script)
4. Rehearse in test mode (no credits spent)
5. Go live
6. Everyday jobs and fixing problems
7. Is BEAR up? (down/up messages in the error channel)
8. Update log (#update-log)
9. Say something from the terminal (`bear-send:`)
10. Part ID (#part-id)
11. The BEAR website

---

## 1. Make the VM

| Setting | Value |
|---|---|
| OS | Debian 13 (trixie) netinst ISO, amd64, uploaded to the Proxmox `local` storage |
| CPU | 2 cores, type `host` |
| RAM | 4 GB (2 GB minimum) |
| Disk | 32 GB, VirtIO SCSI |
| Network | VirtIO, bridge `vmbr0`, DHCP |
| Options | Start at boot: **Yes**; QEMU Guest Agent: **on** |

Why that size: BEAR mostly waits on OpenRouter and eBay, so CPU barely matters. Each run opens
up to 6 photos at once (~300 MB peak), two runs plus the bot fit easily in 4 GB. Every photo in a
folder is kept (~3 MB each) for 4 days (`BEAR_KEEP_DAYS`), then BEAR deletes it from the server (§6).

The VM only connects **out** (to Discord, OpenRouter, eBay): no port forwarding, no public IP.

Installing Debian: pick a hostname like `bear-bot`, **set a root password**, create your normal
user, and at "Software selection" untick the desktop; tick only **SSH server** and **standard
system utilities**. After the install, in Proxmox: VM > Hardware > CD/DVD > "Do not use any media".

Optional but handy: give the VM a fixed IP (a DHCP reservation on the router) so you can
`ssh <you>@<ip>` from the Mac instead of using the Proxmox console.

---

## 2. Make the Discord bot and channels

1. <https://discord.com/developers/applications> > **New Application**, name it `BEAR`.
2. **Bot** page:
   - **Reset Token** and copy it. This is `DISCORD_TOKEN`. Never paste it in chat, only in the
     VM's `.env` (§3). If it ever leaks, Reset Token again.
   - Turn on **Message Content Intent** (needed to see the photos on people's messages).
   - Turn off **Public Bot** (only you can invite it).
3. **General Information** page: copy the **Application ID**.
4. Invite the bot. Open this link with your Application ID in place of `APP_ID`:
   ```
   https://discord.com/oauth2/authorize?client_id=APP_ID&scope=bot+applications.commands&permissions=2251802229730384
   ```
   That gives it: View Channels, Send Messages, Read Message History, Attach Files,
   **Embed Links** (the bot's cards don't show without it), Add Reactions, Manage Messages (to
   tidy up), **Pin Messages** (to pin the guide; Discord split it from Manage
   Messages), Use Application Commands, plus **Manage
   Channels** and **Manage Roles**, which only the one-off layout script in §3 uses. You can take
   those two away afterwards (Server Settings > Roles > BEAR).
5. Copy the server ID: Discord settings > Advanced > turn on **Developer Mode**, then right-click
   the server icon > **Copy Server ID** → `DISCORD_GUILD_ID`.
6. The channels are made for you in §3 (`setup_discord_server.py`):
   - **🐻 BEAR** with `#how-to-bear` (the guide, pinned) and `#bear-errors` (the error channel),
     both read-only for everyone but the bot.
   - **🚗 Cars**: every car gets a text channel here; the channel **topic** is the exact vehicle
     text, make first, e.g. `FORD FIESTA MK7 2012 HATCHBACK 1.4 DIESEL`.
   - **🗄️ Done**: drag finished cars here; it's read-only and commands are refused.

   The layout and how every message looks are explained in [discord-posts.md](discord-posts.md).
   To make them by hand instead, copy the IDs with right-click: the error channel > **Copy
   Channel ID** → `ERROR_CHANNEL_ID`, the Cars category > **Copy Category ID** → `CARS_CATEGORY_ID`.

---

## 3. Install BEAR on the VM

Log in on the VM (Proxmox console or SSH), become root, and run the setup script:

```
su -
wget -qO setup.sh https://raw.githubusercontent.com/tamaugo/BEAR/discord-bear/discordbot/deploy/setup.sh && bash setup.sh
```

The bot always installs from the `discord-bear` branch, so that branch must stay on GitHub
(never delete it; it is the server edition and isn't merged into `main`).

It installs git and Python, makes a `bear` user, puts the code in `/opt/bear` (branch
`discord-bear`), installs the Python packages, runs the offline tests (no network, no credits)
and installs the `bear-bot` service. It ends with "Almost done. Fill in the PASTE_HERE lines".

Fill in the settings:

```
nano /opt/bear/.env
```

Paste the OpenRouter key and eBay keys (the same ones the Mac uses), the Discord token and the
server ID from §2. Leave `BEAR_SIM=ok` for now. Save with Ctrl+O, Enter, Ctrl+X. Then lay out
the server. This makes the channels, pins the guide and writes the other two IDs into `.env`.
It's safe to run again; it only adds what's missing:

```
/opt/bear/.venv/bin/python /opt/bear/discordbot/setup_discord_server.py --write-env
systemctl restart bear-bot
systemctl status bear-bot        # should say "active (running)"
```

Within a few seconds `#bear-errors` shows a green **🟢 BEAR is up** card with the version, that mentions test mode.
If not, see §6.

`.env` is only readable by root and the `bear` user and never leaves the VM.

---

## 4. Rehearse in test mode (no credits spent)

With `BEAR_SIM=ok` every run is BEAR's simulation (`run_steps/fake_run.py`): the Discord side is
real (folders, downloads, queue, errors) but the photo reads, eBay results and names are fake
(a Mitsubishi Shogun), so it costs nothing.

1. In Cars, make a channel `test-car` with topic `MITSUBISHI SHOGUN 2007 3.2 DI-D`.
2. `/newfolder name: T1` → the bot posts **📁 Folder T1**.
3. Upload two photos. Type some text: it stays, and BEAR ignores it.
4. `/run` → one card that changes as it goes: "Checking the folder", "Running 2 parts", then green
   "Done" with the spreadsheet `T1.xlsx` attached. The footer says TEST MODE.
5. Try the mistakes: `/run` in a new folder with no photos (→ `BEAR-D03`), an iPhone HEIC photo
   (→ `BEAR-D05`), a channel with no topic (→ `BEAR-D01`). Each one turns the card red with what to
   do (D05 links to the photo), and the error channel gets the code, the fix and the details.
6. Two at once: make a second car channel, start a folder in each, `/run` both, then `/status`.
   With three channels, the third says "queued" and starts when one finishes.
7. Error scenarios: in `.env` change `BEAR_SIM=ok` to `rate-limit`, `no-response`, `unusable` or
   `crash` (no restart needed) and `/run` again → `BEAR-N01`, `N02`, `N03`, `R01`.

---

## 5. Go live

1. `nano /opt/bear/.env`, put `#` in front of `BEAR_SIM=ok`, save, `systemctl restart bear-bot`.
   The "BEAR is up" card no longer mentions test mode, and the cards lose the TEST MODE footer.
2. **Photo quality check first** (PLAN §8): Discord's phone app may shrink photos. Upload a few
   test-set photos from the phone, run a small folder, and compare the part numbers with the
   Mac run of the same photos. Only switch over once they match.
3. First real folder: a small folder, checked by hand.

Cost: the BEAR website shows the live cost per part, from each run's call log (see `docs/how-bear-works.md`). `BEAR_RUN_CAP_USD` (default 3 in `.env`) stops a single folder from
spending more than that; the OpenRouter key's own cap is the real limit (`BEAR-K01` when hit).

---

## 6. Everyday jobs and fixing problems

| Job | Command (as root on the VM) |
|---|---|
| Is it running? | `systemctl status bear-bot` |
| Live log | `journalctl -u bear-bot -f` (Ctrl+C to stop watching) |
| Restart | `systemctl restart bear-bot` (a running folder is lost; `/run` it again) |
| Update to the latest `discord-bear` | Type **/update** in Discord (anyone can; it refuses while folders are running unless `force:True`), or `/status` first and then `sudo bash /opt/bear/discordbot/deploy/setup.sh` on the VM. `/update` works once `setup.sh` has been run by hand after this change (it installs `bear-update.path`, which runs `setup.sh` as root when the bot leaves a note). Its output: `journalctl -u bear-update`. **You don't have to:** every night at 3am the server checks `discord-bear` and, if there are new commits and no folder is running, does the same update by itself (a busy night waits for the next one). What it decided: `journalctl -u bear-autoupdate`; when it next runs: `systemctl list-timers bear-autoupdate`; to turn it off: `BEAR_AUTO_UPDATE=off` in `.env`. With §7 set up the error channel says 🔴 down, then 🟢 up; a failed update says which step failed. |
| Change a setting | `nano /opt/bear/.env`. `BEAR_RUN_CAP_USD`, `BEAR_NAME_MODEL`, `BEAR_NO_NUMBER`, `BEAR_NO_NUMBER_NAMER`, `BEAR_NULL_PART_ID`, `BEAR_SIM`, `BEAR_RENAME_OFFER`, `BEAR_RENAME_WAIT` apply to the next `/run`; anything else needs a restart. |
| Bring back `/run`'s rename offer (off since 2026-10-25) | In `.env`: `BEAR_RENAME_OFFER=1`. No restart. `/rename` works either way. |
| Give people longer to type a SKU | In `.env`: `BEAR_RENAME_WAIT=120` (seconds; default 60; only with the offer on). No restart. |
| What was renamed | `cat /var/lib/bear/runs/renames/renames.log` (one line per rename: when, channel, folder, SKU, what happened, photos, zips) |
| Shadow test results | `/opt/bear/.venv/bin/python /opt/bear/discordbot/shadow_report.py /var/lib/bear/runs/shadow/shadow.jsonl`. Add `--review /tmp/review.csv` for a sheet of 💸 photos to fill in the right location, then `--truth /tmp/review.csv` to score the models. |
| Shadow test on/off | **Off since 2026-11-13**; the code and data are kept. To turn it back on: in `.env`, `BEAR_SHADOW=1`. No restart. `BEAR_SHADOW_PING_PARTS=300` sets how often it reminds you; `BEAR_SHADOW_PING_USER=<your user ID>` @mentions you. |
| Swap the name model (Qwen keeps failing, `BEAR-N01`–`N03`) | In `.env`: `BEAR_NAME_MODEL=google/gemini-3.1-flash-lite` (or `anthropic/claude-haiku-5.5`) |
| Disk space | `df -h /var/lib/bear/runs` and `du -sh /var/lib/bear/runs/*` |
| Delete runs older than 60 days | `find /var/lib/bear/runs -mindepth 2 -maxdepth 2 -type d -mtime +60 -exec rm -rf {} +` |

**Where things are:** each run is in
`/var/lib/bear/runs/<channel>-<id>/<folder>-<date-time>/`: `photos/` (every photo in the folder,
each one a part, `001.jpg`, … in upload order; a zip's photos sit at the zip's place, in the order
they were taken (those with no time saved in them last, as stored in the zip); a website folder's run numbers all of them in the order they were taken),
`zips/` (every zip uploaded to the folder, as it was, kept to look into later),
`photos.tsv` (which Discord message each photo came from, and for a zip the photo's name inside it,
so a spreadsheet row can be traced back), `results/` (`results.xlsx`, `agent2_results.md`, `trace.json`, …), `bear.log` and
`spend.jsonl` (the call log: every model, Jev and eBay call the folder made, what it found and cost).

Renames are in `/var/lib/bear/runs/renames/<channel>-<id>/<SKU>-<date-time>/`, on the same disk
as the runs (the SSD). Once the zips are posted the photos and zips are deleted; `renamed.tsv`
stays (new name, Discord name, message link), and so does the line in `renames/renames.log`.
A photo too big for Discord stays in `photos/` so it can be handed over by hand.

The shadow test logs to `/var/lib/bear/runs/shadow/shadow.jsonl` (one line per photo per model,
with a link to its message) and counts its reminders in `shadow/pinged`. It is switched off
(since 2026-11-13; 214 photos logged, kept). With `BEAR_SHADOW=1` it runs only when live (never in
test mode), after the spreadsheet is posted, and nothing it does can fail a `/run`.

| Problem | Fix |
|---|---|
| Status says `inactive` / `status=78` | A setting in `.env` is not filled in or wrong; the last log line says which. Fix it, then `systemctl restart bear-bot` (it won't retry by itself). |
| `/run` says "The application did not respond" | The bot is down or the VM has no internet: `systemctl status bear-bot`, then the log. |
| `/newfolder` and `/run` don't appear | Wrong `DISCORD_GUILD_ID`, or the bot was invited without `applications.commands`: re-open the invite link (§2.4). Then restart. |
| Log says `PrivilegedIntentsRequired` | Turn on Message Content Intent (§2.2), restart. |
| Log says `Improper token` / `LoginFailure` | Token wrong or reset: paste the new one in `.env`, restart. |
| Nothing arrives in the error channel | Wrong `ERROR_CHANNEL_ID`, or the bot can't see/post there (channel permissions). |
| Setup stops at "flow test failed" | The last lines show why; the full output is in `/var/lib/bear/flow-test.log`. |

Error codes in the error channel (fixes are in each message):
`D01` no topic · `D02` no folder · `D03` no photos · `D05` photo BEAR can't
read (HEIC) · `D06` download failed · `D07` renaming failed (a photo or zip) · `D08` an uploaded zip couldn't be opened or is too big · `N01`/`N02`/`N03` name model rate limited / not responding /
unusable names · `K01` OpenRouter out of credit · `K02` BEAR's per-folder cap · `V01` the final check flagged rows in a posted spreadsheet (check them before listing) · `E01` most parts failed because eBay, Jev or a model was down (the spreadsheet is still posted) · `T01` run took over
2 hours · `R01` anything else (log attached).

---

### BEAR looks after itself

- **Old photos:** once a day BEAR deletes the photos (and zips) of runs older than `BEAR_KEEP_DAYS`
  days (4) from the server. They stay in Discord and `/run` downloads them again. Spreadsheets, logs
  and reads are kept. `BEAR_KEEP_DAYS=0` keeps photos for good.
- **Daily check:** once a day BEAR checks that the OpenRouter and eBay keys still work, how much
  credit is left and how full the disk is. The error channel hears only when something is wrong.
  `/health` shows all of it at any time, in the channel for everyone to see.
- **eBay calls:** eBay allows about 5,000 calls a day (`BEAR_EBAY_DAILY_LIMIT`). The error channel
  hears once when BEAR has used 80% of them; past the limit parts come back *eBay Lookup Unavailable*.
  BEAR counts by the UTC day, which may not be exactly when eBay starts its own count again.
- **Weekly summary:** every Monday the error channel gets last week's cost (weeks run Monday to Sunday), runs, the change on the
  week before, and how many updates there were, day by day. `/summary` shows this week so far (since
  Monday) at any time, in the channel for everyone to see, compared with the same days of last week. The numbers come from BEAR's own
  log, `/var/lib/bear/runs/usage/usage.jsonl` (one line per `/run`, kept for good), in US dollars.

## 7. Is BEAR up? (down/up messages in the error channel)

A VM that is down can't say so itself, so a free outside monitor (healthchecks.io) watches it.
The bot checks in every 10 minutes. If a check-in is missed, healthchecks posts 🔴 **down** in
the error channel, and 🟢 **up** once check-ins start again. Updates use it too: `setup.sh` says
down just before it restarts the bot, and the bot's first check-in says up. Nothing is posted
while all is well. (`discordbot/heartbeat.py`)

One-time setup, about 5 minutes:

1. Sign up at https://healthchecks.io (free).
2. **Add Check.** Name: `BEAR`. Period: **10 minutes**. Grace: **5 minutes** (so "down" means no
   check-in for 15 minutes; a slow minute never sets it off).
3. **Integrations > Add Integration > Discord.** Discord asks for a server and channel: pick
   your server and the error channel (`#bear-errors`), then Authorize.
4. Open the `BEAR` check. Under **Notification Methods** turn Discord **on** and Email **off**,
   so every down/up message goes to the error channel and nowhere else.
5. Copy the check's ping URL (`https://hc-ping.com/...`) and on the VM:

   ```
   nano /opt/bear/.env          # add:  BEAR_HEARTBEAT_URL=https://hc-ping.com/...
   systemctl restart bear-bot
   ```

   Within a minute the check turns green on healthchecks.io.
6. Try it: `python3 /opt/bear/discordbot/heartbeat.py down` posts 🔴 down in the error channel,
   then `systemctl restart bear-bot` posts 🟢 up.

| What you see in the error channel | Meaning |
|---|---|
| 🔴 BEAR is down, right after you ran `setup.sh` | The update is restarting the bot. 🟢 up follows within a minute. |
| 🔴 BEAR is down, out of the blue | No check-in for 15 minutes: the VM, its internet or the bot stopped. `systemctl status bear-bot` on the VM, or check the VM in Proxmox. |
| 🟢 BEAR is up | Check-ins started again. |
| 🔴 Update failed at: *step* | `setup.sh` stopped part way. The bot wasn't restarted and still runs the version from before. The full output is in the terminal that ran it, or `journalctl -u bear-update` if it was `/update`. |

To turn it off, delete the `BEAR_HEARTBEAT_URL` line and restart the bot (pause the check on
healthchecks.io, or it will say down).

---

## 8. Update log (#update-log)

The first time the bot starts on new code (after `setup.sh`), it posts **🐻 BEAR updated to
0.4.13** in `#update-log` with the pull requests that came in, each linked to GitHub. A restart
with no new code posts nothing there.

The version is automatic: the number in `VERSION` plus how many changes were merged since it was
last changed (0.4.13 = the 13th merge after 0.4). Bump `VERSION` to 0.5 and it starts again at 0.5.0.
The **🟢 BEAR is up** card in the error channel shows the same number.

The channel: run `/opt/bear/.venv/bin/python /opt/bear/discordbot/setup_discord_server.py --write-env`
once (it adds `#update-log` next to `#bear-errors`, read-only, and writes `UPDATE_CHANNEL_ID`),
or make a text channel called exactly `update-log` by hand. With neither, nothing is posted and
the changes wait for the next start that has somewhere to post them.

---

## 9. Say something from the terminal (`bear-send:`)

On the VM, type the message, then the channel's name with an `@`:

```
bear-send: my message here @example-channel
```

The BEAR bot posts "my message here" in `#example-channel` (any text channel in the server; the
last word is the channel). It posts plain text, so nobody is @mentioned, and works even when the
bot is stopped. `setup.sh` installs the command; it asks for `su -` if you are not root and have no
`sudo`, because only the `bear` user can read the token in `.env`.

If the message has `'` `"` `!` `(` `)` `;` `&` `<` or `>` in it, put it in quotes, because the
shell reads those first: `bear-send: 'all done! (really)' @general` (single quotes; a `'` inside the
message can't go in single quotes, so write it with double quotes and no `!`). `bear-send` without the colon does
the same. A wrong channel name lists the real ones.

---

## 10. Part ID (#part-id)

`#part-id` puts parts into BEAR one checked photo at a time. It works in folders, like a car channel,
but the car is typed in and every part number is checked on a card before pricing. There are six
#part-id channels, `#part-id-demo` then `#part-id-1` to `#part-id-5`, all working the same (the demo one is for
showing BEAR to someone or trying it out). Each has its own open folder, so
six people can each work on a folder at once, and a channel's `/sheet` only ever holds its own parts.

1. **`/newfolder name car`**, e.g. `/newfolder Q184 HONDA CR-V MK3 2008 2.2 DIESEL`: the folder's name
   (anything, kept exactly as typed) and the car, make first. Discord hides the **car** field until it is
   picked from `/newfolder`'s list, so `/newfolder` with no car opens a box asking for both, the name
   filled in with what was typed. One folder is open at a time: a second
   `/newfolder` says the first is still open. (In a car channel the car is the channel topic, so typing
   one there is refused.)
2. **Post the part photos.** Each photo is one part and gets a card (about 2 s).
3. **`/sheet`** ends the folder straight away, with no wait for uploads (`/run`'s 30 seconds): BEAR prices
   it and posts `<folder name>.xlsx` on a run card, as a car channel's `/run` does. `/status` lists it and
   `/quit` stops it.

A photo posted with no folder open, or while the folder is being priced, is **deleted**, and a note that
goes away after 20 seconds says why. Other files and text are left alone.

**The card.** **The photo reader** (Gemini, given the folder's car) reads the photo for every possible part
number and every possible reading of it, then **Jev** scores all of them from most to least likely. The
card shows Jev's top 3, best first, each with Jev's score. The order is always Jev's, never Gemini's. If Jev
fails, the card says to send the photo again. Buttons **1**, **2**, **3**, **✏️ Type your own** and
**🚫 No part number**. Until someone picks or types, the answer is **1**. A blank ✏️ box also means 1.
Answers can be changed; the last one counts and the card shows who gave it.

**🚫 No part number** is for a part with no number on it. The same photo is sent to eBay's search-by-image
(car parts, UK sellers, used first) and the 3 closest-looking listings appear on the card with their price,
to check by eye. If the photo reader finds no number at all, the card starts as *No part number* and
searches straight away. Clicking 🚫 again goes back to option 1; picking 1-3 or typing a number replaces it.

Under them, four side location buttons (**Near side rear**, **Near side front**, **Off side rear**,
**Off side front**), and separate **Front** and **Rear** buttons on their own row for parts with no side.
One location per card: picking Front or Rear clears a side (and vice versa), nothing picked leaves the
location blank, and clicking the picked button again clears it.

**How `/sheet` prices.** It waits for photos still being read, then lays the folder out as a run, exactly as
a car channel's: `photos/001.jpg ...` in the order they were posted, `photos.tsv`, and `reads.json`, one photo
read per part whose only number is the answer on its card (option 1 if nobody touched it). The `/run` steps
take that (`run_steps/run.py --s1 reads.json`) instead of reading the photos again, so nothing is paid for
twice, and then check, price and name every part as they do for a car channel. A 🚫 part has no number, so it
is priced as a null part. The location goes at the start of the part's name ("Near Side Front Door Handle",
from `results/locations.json`). Once the spreadsheet is posted the folder is closed; if the run fails or is
stopped, the folder stays open and `/sheet` can be typed again. A restart in the middle opens it again too.

The channels: run `/opt/bear/.venv/bin/python /opt/bear/discordbot/setup_discord_server.py --write-env`
once (it adds `#part-id-demo` and `#part-id-1` to `#part-id-5` under BEAR, open to everyone, with the demo
one just above `#part-id-1`, and writes `PART_ID_CHANNEL_ID`, `#part-id-1`'s ID), then `systemctl restart bear-bot`.
Run it again on a server that already has 1 to 5 and it only adds `#part-id-demo`. Or make text channels
called exactly `part-id-demo` and `part-id-1` to `part-id-5` by hand: the bot finds them by name. The old single `#part-id` channel keeps working
until then; the setup script renames it `#part-id-1`, keeping its messages and any folder open in it. If a
`#part-id-1` is already there, the script leaves the old channel as it is and keeps `PART_ID_CHANNEL_ID` on
it, so it still works and a folder open in it can still be priced.

Under `/var/lib/bear/runs/part-id/`: the photos, `cards/<channel id>/` (each channel's own cards: each card's
answer and the whole read, the photo reader's raw answer and Jev's scores; a card saved straight in `cards/` from
when there was one channel still counts, and moves into its channel's folder when it changes), `folders/` (each channel's open folder; priced ones in `folders/done/`) and
`spend.jsonl` (the photo reads' spend). Each `/sheet` run is in `/var/lib/bear/runs/<channel name>-<channel id>/` (e.g. `part-id-2-<channel id>/`),
like a car channel's runs, so after the old `#part-id` is renamed its earlier runs stay in
`part-id-<channel id>/` and new ones go in `part-id-1-<channel id>/`. Test mode (`BEAR_SIM`) gives a made-up read, made-up look-alikes and a made-up run,
no credit spent. The code: `partid/partid_channel.py` (the channel and the card's look, `card_text()`),
`partid/read_numbers.py` (its own copy of the photo reader), `partid/score_readings.py` (Jev),
`partid/find_part_number.py` (runs the two), `partid/photo_search.py` (the eBay photo search); `/sheet` itself
is in `discordbot/bot.py`.

## 11. The BEAR website

The BEAR website is a page for using BEAR from a browser on your own phone or computer, without
Discord's upload limits. Why it is built this way: [adr/0001](adr/0001-bear-website-on-the-bear-server.md).

- **A folder:** New Folder, type its name (kept exactly as typed; it names the spreadsheet) and the car
  (make first; cars typed before are offered). Then drop part photos or zips on the upload box, in as many
  goes as you like. The folder's photos, and so the spreadsheet's rows, are in the order they were taken
  (the time the camera saves in each photo), whatever their file names, even across uploads. Photos with
  no time saved in them (screenshots, or pictures some apps have re-saved) go after the rest, in the order
  they were uploaded (inside a zip, as the zip stores them). HEIC, other files, and photos over 60 MB (zips over 2 GB) are turned away by name.
  × takes a photo out. The name and car can be changed until it is processing.
- **Process Folder** runs it like `/run`: it waits for a place if 2 folders (Discord's or the website's)
  are already running, then the spreadsheet appears in Run History. **Process Again** runs the same
  folder again, as a new run. A run that fails says its error code.
- **Run History** lists every run, Discord's too, with its lines, photos and `<folder name>.xlsx`
  download, its **Call log** (every call and what each step cost, live while it runs), and the website
  folders not run yet. The usage panel shows what BEAR is spending and how the server is.
- **Photos:** a website folder's photos are the only copy (Discord keeps its own; the website doesn't),
  so they are kept until `BEAR_KEEP_DAYS` days (4) after the folder last ran or received photos,
  whichever is later, never before it has run. Existing folders with photos and no recorded upload
  date get a full retention period starting the first time cleanup checks them after a run.
  They are in `/var/lib/bear/runs/website/folders/`, its runs in `/var/lib/bear/runs/website/`.

- **Where:** `https://<the server's Tailscale name>/`, e.g. `https://bear-server-hostname.tail7704cc.ts.net/`.
  Only devices signed in to your Tailscale network can open it (`tailscale serve`, never Funnel), so it
  has no password. The server must be signed in to Tailscale.
- **What runs it:** its own service, `bear-web` (`website/serve_website.py`, as the `bear` user, on
  `127.0.0.1:8090`). It runs apart from the bot: if Discord or the bot is down, the website still works.
  `setup.sh` installs it, restarts it on every update and points Tailscale at it.
- **Look after it:** `systemctl status bear-web`, log `journalctl -u bear-web -f`, restart
  `systemctl restart bear-web`. If the page won't open: `tailscale serve status` should list
  `http://127.0.0.1:8090`; if not, `tailscale serve --bg --https=443 http://127.0.0.1:8090`.
- **First time:** an update runs the setup.sh it already had, so the website starts at the update after
  the one that brings it. Or run `bash /opt/bear/discordbot/deploy/setup.sh` once by hand.
- It never shows a key: the only settings it reads for the page are the spend cap, the eBay daily
  limit, test mode and the days photos are kept.
