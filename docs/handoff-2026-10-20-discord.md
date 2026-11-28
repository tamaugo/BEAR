# Handoff: Discord BEAR (bot + VM + SSD), 2026-10-20

This is written for a new assistant (ChatGPT) that continues this work in **one chat**: a main agent
plus **one sub-agent**. The work was previously split across two Claude chats in T3 Code (back end and
front end). **Read this file in full before touching anything.** No secrets are in it, and none
should ever be written into it.

---

## 0. TL;DR

- **Status:** the BEAR Discord bot is **running on the VM** (Debian 13, Proxmox VM 108, `192.168.1.206`)
  in **dev mode** (`BEAR_SIM=ok`: fake runs, no money spent). It is online in the owner's Discord
  server **Zlompol**.
- **Storage:** everything BEAR keeps (code, `.env`, photos, results, logs) is on a **Kingston 240 GB
  SSD** passed through to the VM.
- **Integration checks:**
  - **passed:** C1, C2, C3, C5, C8;
  - **not done:** C4, C9;
  - **still owed by the back end:** C6 (reboot), C7 (live run on the VM).
- **Open PRs** into `discord-bear`, which the owner merges:
  - **#27**: front-end fixes, reviewed with no objections;
  - **#28**: `docs/api-contract.md`, not yet reviewed by the front end.
- **Next steps, in order:**
  1. Owner merges #27 and #28.
  2. Update the VM.
  3. Run C4, C9 and C6.
  4. Switch to live mode.
  5. Run C7.
  6. Do the photo-quality check.

---

## 1. Previous chats (T3 Code thread IDs)

| Role | T3 thread ID | Title | Owned |
|---|---|---|---|
| **Back end** (author of this handoff) | `0e870217-4ae4-4611-a5ef-a7f83c0f7142` | Deploy Multi-Instance Discord Integration | `bot.py` runtime (run/queue/download/settings), `folders.py`, `deploy/*`, `SETUP.md`, `bear2/*`, the VM, the SSD, `docs/api-contract.md` |
| **Front end** | `3b788929-9456-41f4-9f13-515931068dfe` | Build the Discord Server Front End | `look.py` (every message's look and wording), `setup_server.py`, `FRONTEND.md`, `mockup.*`, the `look.*` call sites in `bot.py`, the Discord developer portal and server layout |

Older, now-settled threads (history only):
- `e687e541-2a1a-4166-a840-a7a1b825ec86`: an interrupted earlier back-end attempt.
- A Sonnet sub-agent "Review bot and deploy code" under the back-end thread.

**For a single chat with a sub-agent, keep the same split:**
- **Main agent = back end.** It owns the VM, deploy, `bot.py` logic, BEAR and `docs/api-contract.md`.
- **Sub-agent = front end.** It owns `look.py`, `setup_server.py`, `FRONTEND.md`, `mockup.*` and the Discord-side checks.
- Neither edits the other's files. Cross-boundary changes go by message with the branch + commit.
- The ownership table is also in `docs/api-contract.md` (PR #28).

---

## 2. The owner's rules (from `AGENTS.md` and the owner's standing instructions)

1. **Never push to or merge `main`. Never merge any PR** (no `gh pr merge`). The owner merges.
2. **Discord work targets the `discord-bear` branch**, not `main`. `discord-bear` is the long-lived
   "server edition" (the web UI and Mac launcher are stripped). It is never merged into `main`.
   The VM installs from it, so **never delete `discord-bear`**.
3. **One PR per piece of work**, on a new branch from an up-to-date `origin/discord-bear`. Don't
   reuse merged branches (they are auto-deleted).
4. **Check open PRs first** (`gh pr list --state open`) and tell the owner about unmerged work.
5. **Keys and the token never go in chat, logs, code or git.** They live only in the `.env` file on
   the VM. Copy them machine to machine by script without printing.
6. **Leave the Mac flow on `main` untouched** (`bear` / `bear ui`).
7. **Never lower accuracy:** a cheaper change is only acceptable if accuracy is equal or better.
8. **No `VERSION` bump in feature PRs**; the owner bumps it.
9. **Diagnose and propose before fixing** anything not asked for; the owner decides.
10. **Wording:** messages say **"folder"**, never "box".
11. Commit messages end with a `Co-Authored-By:` line for the AI. PR bodies end with a "Generated with …" line.
12. The owner prefers plain-English explanations, is not a programmer, and wants things to just work.

---

## 3. Repository and branches

- **GitHub:** `tamaugo/BEAR` (https://github.com/tamaugo/BEAR)
- **Main Mac checkout:** `~/Desktop/bear`. It is currently on branch `discord-api-contract`, with an
  untracked `design/` folder that isn't ours; leave it.
- **Front-end Mac checkout:** `~/Desktop/bear-discord-frontend`, branch `discord-live`.
  - **Its `.env` holds the real Discord token and keys**, so never print it.
  - The Mac bot from that checkout is **stopped** and must **stay stopped**: two bots on one token both
    answer every command.

| Branch / PR | State | What |
|---|---|---|
| `discord-bear` @ `78be6cb` | the deployed branch | the bot, setup, front end (#25 and #26 merged) |
| PR #26 `discord-vm-setup` | **merged** | bot, VM setup, 2 runs at once, exit-78 config handling |
| PR #25 `discord-frontend` | **merged** | `look.py` cards, `setup_server.py`, mockup |
| **PR #27** `frontend-setup-fixes` (0b94ad3, d53d8e0) | **open** | `setup_server.py` pin crash fix; invite permissions → `2251802229730384` (adds Pin Messages 1<<51) in `SETUP.md` |
| **PR #28** `discord-api-contract` (a119744) | **open** | `docs/api-contract.md` (force-added because `docs/` is gitignored) |

---

## 4. How the system works

- **One Discord channel per car**, under the **🚗 Cars** category. The **channel topic** is the
  vehicle text, make first, e.g. `FORD FOCUS MK3 ...`.
- **`/newfolder name:Q184`** posts the marker `📁 Folder **Q184**`. That exact line is how `/run`
  finds the folder (`folders.MARKER`). **Never change its wording.**
- **Photos:** people upload photos. The **part-number photo** is posted **on its own** and reacted with
  💸. Only 💸 photos go to BEAR.
- **Text:** text-only messages in car channels are deleted, with a notice that removes itself after 10 s.
- **`/run`:**
  1. Waits until no upload has arrived for `BEAR_UPLOAD_WAIT` (30 s).
  2. Downloads the 💸 photos to the SSD.
  3. Queues the folder; at most `BEAR_MAX_RUNS=2` run at once.
  4. Runs BEAR as a subprocess: `bear2/run.py <photos> "<car>" <results>`, or `bear2/simulate.py`
     when `BEAR_SIM` is set.
  5. Edits **one run card** through the states (checking → waiting → downloading → queued → running)
     and ends **green** with `<folder>-<car>.xlsx` attached, or **red** with an error code.
- **`/status`** lists what's running and queued.
- **Errors** go to **#bear-errors**, with a code + fix + log. Codes:
  - D01–D06: the uploader's fault (no topic, no folder, no 💸, several photos on one 💸, HEIC, download failed).
  - N01–N03: the name model failed.
  - K01: OpenRouter is out of credit.
  - K02: BEAR's per-folder spend cap was hit.
  - T01: the run timed out.
  - R01: anything else.
- **Key files:**
  - `discordbot/bot.py`, `folders.py` (pure rules), `look.py` (look and wording), `setup_server.py`;
  - `deploy/setup.sh`, `deploy/bear-bot.service`, `deploy/env.example`;
  - `discordbot/SETUP.md` (the owner's guide), `FRONTEND.md`;
  - `docs/api-contract.md` (PR #28).
- **Offline tests:** `tests/test_names_offline.py`, `test_discord_offline.py`,
  `test_discord_flow_offline.py`, `test_discord_look_offline.py`. All pass on the VM.

---

## 5. The VM

| Item | Value |
|---|---|
| Proxmox host | `atlas` (no agent access; the owner uses its web Shell) |
| VM | **108 `bear-server`**, Debian 13, 2 cores, **~2.7 GB RAM** (the spec said 4 GB; suggest raising it), 32 GB internal disk |
| SSH | `ssh bear-server@192.168.1.206`. The Mac's key is installed. `bear-server` has **passwordless sudo** (`/etc/sudoers.d/bear-server`); the owner was told it can be removed once things are live |
| SSH from an AI sandbox | the sandbox blocked the LAN ("No route to host"), so SSH had to run outside the sandbox |
| Service | `bear-bot.service`: runs as user `bear`, `/opt/bear/.venv/bin/python /opt/bear/discordbot/bot.py`, `Restart=always`, `RestartPreventExitStatus=78` |
| Drop-in | `/etc/systemd/system/bear-bot.service.d/ssd.conf`: `RequiresMountsFor=/mnt/bear-ssd /opt/bear /var/lib/bear` |
| Exit 78 | a missing or invalid setting, a refused token, or Message Content Intent off → the bot stops with the reason in the journal and does not restart |
| Update code | `sudo bash /opt/bear/discordbot/deploy/setup.sh`. It pulls `discord-bear`, installs packages, runs the 4 offline tests, and restarts the bot. It never overwrites `.env`. Check `/status` first: the restart kills running folders |
| Logs | `sudo journalctl -u bear-bot -f`; each run's `bear.log` is in its run folder |

### The Kingston SSD (everything lives here)

- **Disk:** passed through on the host with `qm set 108 -scsi1 /dev/disk/by-id/ata-KINGSTON_SA400S37240G_50026B738110C265`.
  The old Windows install on it was wiped (the owner approved).
- **Inside the VM:** `/dev/sdb1`, ext4, label `BEAR-SSD`, UUID `0aa8ba72-e813-4174-92ab-fe328671a9b2`,
  mounted at `/mnt/bear-ssd` (`nofail`).
- **Bind mounts** in `/etc/fstab`:
  - `/mnt/bear-ssd/opt-bear` → `/opt/bear` (code, venv, **`.env`**)
  - `/mnt/bear-ssd/var-lib-bear` → `/var/lib/bear` (`runs/` = `BEAR_STORAGE`, the photos and results, plus the `bear` user's home)
  - `/mnt/bear-ssd/journal` → `/var/log/journal` (all system logs, including the bot's)
- The empty mount points on the internal disk are `chattr +i`, so nothing can write to the internal
  disk if the SSD is missing. The bot then refuses to start.
- **Suggested to the owner, not done:** on the Proxmox host, add `,backup=0` to scsi1 so VM backups
  don't copy the whole SSD.

### `/opt/bear/.env` on the VM

Mode 600, owner `bear`. **Values are never shown.**

| Key | State |
|---|---|
| `OPENROUTER_API_KEY`, `EBAY_APP_ID`, `EBAY_CERT_ID` | set (the owner pasted them) |
| `DISCORD_TOKEN` | set (copied from the Mac `.env` by script) |
| `DISCORD_GUILD_ID` | `1559923225746739334` (Zlompol) |
| `ERROR_CHANNEL_ID` | `1562152387739914300` (#bear-errors) |
| `CARS_CATEGORY_ID` | `1562152391204151404` (🚗 Cars) |
| `BEAR_MAX_RUNS=2`, `BEAR_RUN_CAP_USD=3`, `BEAR_UPLOAD_WAIT=30` | set |
| `BEAR_SIM=ok` | **dev mode on** (put `#` in front of it to go live, then restart) |
| `BEAR_SIM_PAUSE` | removed again (it was 4.5 for C4; a pause of 1 ≈ 14 s per sim run) |

To edit it: `sudo nano /opt/bear/.env`. **Close nano when done.** A nano left open and saved later
overwrites the file with its old copy; this happened once and was caught.

---

## 6. Discord

- **Application:** "BEAR", Application ID `1561135845782851626`, bot user `BEAR#8676`.
  - Message Content Intent is **on**.
  - **Public Bot is still on.** It's harmless, but the owner can turn it off: Installation →
    Install Link = None, then Bot → Public Bot off.
- **Server:** Zlompol (`1559923225746739334`). Layout made by `setup_server.py`:
  - 🐻 BEAR: `#how-to-bear` (the guide) and `#bear-errors`.
  - 🚗 Cars: `#test-ford-fiesta`, `#test-ford-focus` (`1562152643160444958`), and the leftover test
    channels `test-c4-b` (`1562162274528002210`) and `test-c4-c` (`1562162276222373932`).
  - 🗄️ Done.
- **Invite permissions:** `2251802229730384` (after #27).
- **Testing limit:** slash commands and uploads must come from a **human account**; a bot can't
  trigger them. The front end drove the tests through the Discord web client logged in as the owner,
  then verified them with the bot's REST API.

---

## 7. Integration checks (as in `docs/api-contract.md` §7)

| # | Check | Status |
|---|---|---|
| C1 | Online card in #bear-errors; 3 commands registered | **PASS** (2026-10-20 17:49Z) |
| C2 | Dev `/run` → one card → green + xlsx; run folder on the SSD | **PASS** (`/var/lib/bear/runs/test-ford-focus-1562152643160444958/C2-20261020-135236/`) |
| C3 | No 💸 → red D03 card + #bear-errors report | **PASS** |
| C4 | 3 `/run`s at once → 2 run, 1 queued, `/status` lists them, all finish | **NOT DONE**: needs `BEAR_SIM_PAUSE=4.5` set temporarily so sim runs overlap (about 63 s each); remove it afterwards |
| C5 | Text deleted + a notice that goes after 10 s | **PASS** |
| C6 | VM reboot → bot back by itself | **NOT DONE**: run `sudo systemctl reboot`, then check `systemctl is-active bear-bot`, `findmnt /opt/bear`, and the new online card |
| C7 | Live run on the VM (BEAR_SIM off) with a real part photo | **NOT DONE on the VM.** Already proven on the Mac bot: folder Q184, 2 parts priced (BM51-17504-BH, 3M51-6F012-BH at £19.99), cost $0.0075 |
| C8 | D04 card links to the exact message | **PASS** |
| C9 | `/newfolder` warns privately when the previous folder was never `/run` | **NOT DONE** |

---

## 8. Remaining work, in order

1. **Owner merges #27 and #28.** Then on the VM run `sudo bash /opt/bear/discordbot/deploy/setup.sh`
   and confirm the tests pass and the bot is active.
2. **Run C4, C9 and C6** (§7).
3. **Go live:** comment out `BEAR_SIM=ok`, run `sudo systemctl restart bear-bot`, then **C7** with one
   real part-number photo.
4. **Photo-quality check (required before real use, `PLAN.md` §8):** Discord's phone app may shrink
   photos. Upload test-set photos from a phone, run them, and compare the part numbers with a Mac run
   of the same photos. Only use it for real once they match.
5. **Front end:** switch `tests/test_discord_look_offline.py` to import `folders.ERRORS`, so a code
   missing from `look.TITLES` or `look.UPLOADER_FIX` fails. `folders.py` has no discord.py import, so
   this is safe offline. The front end also still has to review PR #28.
6. **Follow-ups to propose to the owner** (don't just do them):
   - `bear2/simulate.py` always says "priced 6 of 7" whatever the photo count;
   - a live "Pricing 7/12" count on the card;
   - fixing cards stuck on "running" after a bot restart;
   - a ✅ on finished folders;
   - the cost on the green card;
   - automatic cleanup of old runs;
   - a total spend cap across parallel runs;
   - removing passwordless sudo;
   - `backup=0` on scsi1;
   - raising the VM's RAM to 4 GB.
7. **Housekeeping:** the owner can delete `test-c4-b` and `test-c4-c`.

---

## 9. Gotchas learned the hard way

- **Two bots, one token.** Only the VM bot may run. The Mac copy in `~/Desktop/bear-discord-frontend`
  must stay stopped.
- **`.env` placeholders.** `PASTE_HERE` counts as unset. The flow test ignores `.env` on purpose,
  otherwise a fresh server failed setup.
- **`docs/` is gitignored.** Tracked docs there need `git add -f`.
- **Careful with the bind mounts.** Before deleting files under `/opt/bear`, `/var/lib/bear` or
  `/var/log/journal`, check `findmnt <dir>`: once mounted, those paths **are the SSD**. Once, an
  empty folder, a test log and a cache were deleted from the SSD by mistake; nothing real was lost.
- **Discord edit limits.** The run card is edited sparingly: every 5 downloads, not every photo.
- **Marker line.** `look.folder_card(...)["content"]` must equal `folders.marker(name)` exactly.
- **New error codes** need `folders.ERRORS` (back end) plus `look.TITLES` and `look.UPLOADER_FIX`
  (front end), added in the same change.
