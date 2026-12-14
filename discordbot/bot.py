"""Discord BEAR bot. One channel per car (the vehicle text is the channel topic):
/newfolder name:<x> starts a folder, people upload only part-number photos, /run downloads every
photo in the folder and runs BEAR on them as a separate process (each photo is one part), then
posts the spreadsheet. Up to BEAR_MAX_RUNS folders (default 2) run at once, counting the BEAR website's
(start_bear.py); more wait in a queue. Errors go to the error
channel with a code and a fix (folders.ERRORS). /status lists what is running. Every 10 minutes
the bot checks in with an outside monitor that says in the error channel when BEAR is down, and after
an update it lists what changed in #update-log (heartbeat.py).
Renaming (rename_photos.py) is separate from BEAR: /rename renames every photo in the folder to
SKU-1, SKU-2 ... and posts them as zips. /run's offer to do the same is dormant (BEAR_RENAME_OFFER).
/quit stops everything /run or /rename is doing in the channel.
The shadow test (shadow.py) is switched off since 2026-11-13; its code and data are kept. With
BEAR_SHADOW=1, after each /run it quietly asks Decisions models to read the location on every photo
in the folder and logs the answers; nothing is posted until there is enough data to look at.
#part-id (partid_channel.py) is a second way in: /newfolder there takes the name and the car, each part photo
posted gets a card (Jev's top 3 part numbers to pick from, or type your own, plus the location), and /sheet ends
the folder at once and prices it like /run, with the number on each card (partid_run below).
Anywhere that is not a car channel, any message from a person gets a brick wall picture back, deleted 4 seconds later.
How every post looks and reads is in discord_posts.py (docs/discord-posts.md): each /run is one card,
edited as it goes, that ends green with the spreadsheet or red with what to do.

Settings come from the environment, then .env at the repo root (docs/server-setup.md):
  DISCORD_TOKEN, DISCORD_GUILD_ID, ERROR_CHANNEL_ID   required
  CARS_CATEGORY_ID     car channels live in this category
  BEAR_MAX_RUNS        folders running at once (2)
  BEAR_UPLOAD_WAIT     seconds with no new upload before /run starts (30)
  BEAR_RUN_TIMEOUT     seconds before a run is stopped (7200)
  BEAR_STORAGE         where photos, results and logs are kept (<repo>/runs); renames go in its renames/
  BEAR_RENAME_OFFER    1 brings back /run's offer to rename the photos (off); read at each /run
  BEAR_RENAME_WAIT     seconds that offer gives people to type a SKU (60); read at each /run, no restart
  BEAR_RENAME_DOWNLOADS  photos downloaded at once by /run and /rename, across all channels (6)
  BEAR_ZIP_MB          biggest zip posted, in MiB (10: Discord's limit without server boosts)
  BEAR_SIM             test mode: run run_steps/fake_run.py with this scenario, no credits spent
  BEAR_SHADOW          1 turns the shadow test back on (off since 2026-11-13, never in test mode); read at each /run
  BEAR_SHADOW_PING_PARTS  the error channel is told to look at the shadow data every this many part photos (300)
  BEAR_SHADOW_PING_USER   a Discord user ID to @mention in that note (blank: no mention)
  BEAR_HEARTBEAT_URL   the healthchecks.io ping URL checked in with every 10 minutes (blank: off)
  UPDATE_CHANNEL_ID    where the update log goes (blank: the channel named update-log; none: no log)
  PART_ID_CHANNEL_ID   the first numbered #part-id channel, part-id-1 (blank: the channel named part-id);
                       part-id-demo and part-id-1 to part-id-5 are #part-id channels by their names
  BEAR_KEEP_DAYS       days a run's photos stay on the server (4; 0 = for good). They stay in Discord
  BEAR_EBAY_DAILY_LIMIT  eBay's daily call allowance (5000); the error channel hears at 80% of it
  BEAR_NO_NUMBER       off stops no-number pricing (on); only used when BEAR_NULL_PART_ID is off or test; read at each /run
  BEAR_NO_NUMBER_NAMER a vision model that names those parts (blank: the photo read's description, no extra cost)
  BEAR_NULL_PART_ID    null part ID mode: on (default), off, or test (side-by-side tab); read at each /run
  BEAR_PARTID_NULL_PART_ID  null part ID on #part-id cards: on (default) or off, independent of BEAR_NULL_PART_ID
  BEAR_TEST_SET        on collects the part number test set (run_steps/collect_test_parts.py); off by default; read at each /run
Looking after itself (upkeep.py): every /run is added to the usage log; once a day old photos are
cleared and the keys, credit and disk are checked (the error channel hears only about problems);
each Monday the error channel gets the week's summary. /health and /summary show both at any time,
in the channel for everyone to see.
Every BEAR_* line in .env is passed to the BEAR runs (BEAR_RUN_CAP_USD, BEAR_NAME_MODEL, ...)
and read again for each run, so changing them needs no restart. The token is never passed on.

usage: python3 discordbot/bot.py       (systemd runs this: discordbot/deploy/bear-bot.service)
"""
import asyncio, json, logging, os, shutil, sys, time, traceback
from datetime import datetime, timezone
from pathlib import Path, PurePath

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(REPO / "run_steps"))
sys.path.append(str(REPO / "partid"))   # #part-id lives in its own folder (partid_channel.py)
import jev_client  # noqa: E402  (the .env reader BEAR itself uses)
import discord  # noqa: E402
from discord import app_commands  # noqa: E402
import folders as fo  # noqa: E402
import heartbeat as hb  # noqa: E402
import discord_posts  # noqa: E402
import partid_channel  # noqa: E402
import rename_photos as rn  # noqa: E402
import shadow as sh  # noqa: E402
import start_bear as sb  # noqa: E402
import upkeep as up  # noqa: E402

log = logging.getLogger("bear-bot")
HISTORY_LIMIT = 5000      # messages read back looking for the folder marker
NAME_RETRY_WAITS = (60, 180)   # a name-model failure: retry only the names after these many seconds
MAX_UPLOAD_WAIT = 600     # /run gives up waiting for uploads to stop after this many seconds
CHORES_EVERY = 600        # seconds between looks at the daily and weekly jobs (chores)
EBAY_CACHE = REPO / "run_steps" / "cache"   # where run_steps/ebay_and_ai.py counts today's eBay calls
UPDATE_STALE = 45 * 60    # an /update note older than this was never picked up (an update takes 30 minutes at most)
BRICK_WALL = Path(__file__).resolve().parent / "assets" / "brick-wall.jpg"
BRICK_WALL_SECONDS = 4    # the brick wall picture deletes itself after this long
LINK = __import__("re").compile(r"https://discord\.com/channels/\S+")


def dotenv():
    return jev_client._parse_dotenv(jev_client.ENV_FILE)


def setting(name, default=None):
    """A setting, or default when it is unset, blank or still the PASTE_HERE placeholder."""
    v = (os.environ.get(name) or dotenv().get(name) or "").strip()
    return v if v and v != "PASTE_HERE" else default


def config_error(text):
    """Stop with a message for the log. Exit 78 tells systemd not to restart (bear-bot.service):
    the bot stays stopped until .env is fixed and it is restarted."""
    print(text, file=sys.stderr)
    sys.exit(78)


def number(name, default=None):
    """A whole-number setting; a typo stops the bot with a clear message instead of a crash loop."""
    v = setting(name)
    if v is None:
        if default is None:
            config_error(f"{name} is not filled in, in /opt/bear/.env (see docs/server-setup.md)")
        return default
    if not v.isdigit():
        config_error(f"{name} in .env must be a number only (no spaces or comments after it), not {v!r}")
    return int(v)


TOKEN = setting("DISCORD_TOKEN")
GUILD_ID = number("DISCORD_GUILD_ID")
ERROR_CHANNEL_ID = number("ERROR_CHANNEL_ID")
CARS_CATEGORY_ID = number("CARS_CATEGORY_ID", 0) or None   # unset: commands work in any channel
MAX_RUNS = max(1, number("BEAR_MAX_RUNS", 2))
UPLOAD_WAIT = number("BEAR_UPLOAD_WAIT", 30)
RUN_TIMEOUT = number("BEAR_RUN_TIMEOUT", 7200)
STORAGE = Path(setting("BEAR_STORAGE", str(REPO / "runs")))
RENAMES_DIR = STORAGE / "renames"   # on the same disk as the runs (the SSD on the VM)
SHADOW_DIR = STORAGE / "shadow"
UPDATE_REQUEST = STORAGE / "update-request"   # /update leaves this; bear-update.path (root) sees it and runs setup.sh
UPDATE_UNIT = Path("/etc/systemd/system/bear-update.path")   # there once setup.sh has installed /update's watcher
RUNNING_DIR = STORAGE / "running"   # one note per /run still working: a restart marks its card stopped
RENAME_DOWNLOADS = max(1, number("BEAR_RENAME_DOWNLOADS", 6))
ZIP_MB = max(1, number("BEAR_ZIP_MB", 10))
PART_ID_CHANNEL_ID = number("PART_ID_CHANNEL_ID", 0) or None
NO_CAR = "No car in the topic"

SLOTS = sb.Slots(STORAGE / "run-slots", MAX_RUNS)   # shared with the BEAR website (start_bear.py)
# Runs and renames download photos RENAME_DOWNLOADS at a time across all of them (each is held in
# memory while it is saved). Renames have no limit on how many run at once; their zips are written
# two at a time (stored, not compressed: disk work only).
DOWNLOADS = asyncio.Semaphore(RENAME_DOWNLOADS)
ZIPPING = asyncio.Semaphore(2)
ACTIVE = {}   # channel id -> {"folder", "state", "parts", "since", "task"}: one /run per car channel at a time
RENAMES = {}  # channel id -> set of /rename tasks, so /quit can stop them
SHADOW = set()   # running shadow tests (kept so they aren't garbage collected mid-way)
SHADOW_CALLS = asyncio.Semaphore(4)   # photos asked about at once, across all folders


def test_mode():
    return bool(setting("BEAR_SIM"))


def rename_offer_on():
    """BEAR_RENAME_OFFER, read at each /run. Off by default: the renaming is kept but /run doesn't
    offer it. /rename still works."""
    return setting("BEAR_RENAME_OFFER", "0").lower() in ("1", "on", "yes", "true")


def rename_wait():
    """BEAR_RENAME_WAIT, read again at each /run. A typo here logs a warning and uses 60 rather
    than stopping the bot in the middle of a run."""
    v = setting("BEAR_RENAME_WAIT", "60")
    if not v.isdigit():
        log.warning("BEAR_RENAME_WAIT in .env must be a number of seconds, not %r: using 60", v)
        return 60
    return max(5, int(v))


def version():
    return hb.version()   # VERSION plus the merges since it changed, e.g. 0.4.12


class Card:
    """The one live message for a /run (discord_posts.run_card), edited at each step. A normal channel
    message, not the reply to /run: replies stop being editable after 15 minutes."""

    def __init__(self, ch, on_post=None):
        self.ch, self.msg, self.on_post = ch, None, on_post   # on_post(): called each time a new message goes up

    async def show(self, post, file=None, view=False):
        """view: buttons to put under the card, None to take them away, False to leave them.
        file: a function that makes the discord.File to attach. It is called again for each try,
        because discord.py closes a file once it has tried to send it: when the card couldn't be
        edited (someone deleted it, or Discord hiccuped) the same File can't go on the new message."""
        buttons = {} if view is False else {"view": view}
        try:
            if self.msg is not None:
                extra = {"attachments": [file()]} if file else {}
                return await self.msg.edit(**discord_posts.kwargs(post), **extra, **buttons)
        except discord.DiscordException:
            log.warning("can't edit the card in %s, posting a new one", self.ch, exc_info=True)
        extra = {"file": file()} if file else {}
        self.msg = await self.ch.send(**discord_posts.kwargs(post), **extra, **({"view": view} if view else {}))
        if self.on_post:
            self.on_post()


class Bot(discord.Client):
    def __init__(self):
        intents = discord.Intents.default()
        intents.message_content = True   # needed to see files on other people's messages
        super().__init__(intents=intents, allowed_mentions=discord.AllowedMentions.none())
        self.tree = app_commands.CommandTree(self)
        self.started = False

    async def setup_hook(self):
        partid_channel.setup(STORAGE, sb.run_env)   # run_env: the eBay keys and BEAR_SIM for #part-id's photo search
        self.add_view(partid_channel.Buttons())   # #part-id cards' buttons, also on cards from before a restart
        guild = discord.Object(GUILD_ID)
        self.tree.copy_global_to(guild=guild)
        await self.tree.sync(guild=guild)   # this server only, so commands appear at once

    async def on_ready(self):
        log.info("logged in as %s", self.user)
        if self.started:   # on_ready fires again after reconnects
            return
        self.started = True
        self.heartbeat = asyncio.create_task(heartbeat())
        await self.to_errors(discord_posts.bot_started(setting("BEAR_SIM"), version()))
        # First start on new code: say what changed in #update-log (nothing when the code is the same)
        try:
            await asyncio.to_thread(hb.update_log, STORAGE / "update-log.last")
        except Exception:   # the update log is a nicety: cards cut off by the restart still get marked
            log.exception("can't post the update log")
        await asyncio.to_thread(note_update)
        self.chores = asyncio.create_task(chores())   # after note_update: both keep notes in the same file
        await stopped_by_restart()

    async def error_channel(self):
        return self.get_channel(ERROR_CHANNEL_ID) or await self.fetch_channel(ERROR_CHANNEL_ID)

    async def to_errors(self, post, files=None, mention=False):
        extra = {"allowed_mentions": discord.AllowedMentions(users=True)} if mention else {}
        try:
            try:
                return await (await self.error_channel()).send(**discord_posts.kwargs(post), files=files or [], **extra)
            except (discord.DiscordException, OSError, ValueError):
                if not files:
                    raise
                # The report matters more than its log (too big for Discord, or unreadable): send it alone.
                log.warning("can't attach the log to the error report, posting it without", exc_info=True)
            await (await self.error_channel()).send(**discord_posts.kwargs(post), **extra)
        except (discord.DiscordException, OSError, ValueError):
            log.exception("can't post to the error channel %s", ERROR_CHANNEL_ID)

    async def fail(self, ch, folder, code, detail="", logfile=None, card=None, partial=False, jump_url=None, car=None):
        """Post a problem to the error channel (the owner's fix, the log) and to the car channel
        (only what the uploader can do, with links to the photos it is about). car: a #part-id folder's
        (a car channel's is its topic)."""
        label = folder or "(no folder)"
        log.warning("%s %s %s: %s", ch, label, code, detail[:300])
        files = [discord.File(logfile, filename=f"{label}-log.txt")] if logfile and Path(logfile).exists() else []
        meaning, fix = fo.ERRORS[code]
        await self.to_errors(discord_posts.error_report(label, code, meaning, fix, ch.id, car or car_of(ch) or None,
                                               detail, jump_url, test_mode()), files)
        links = LINK.findall(detail) if code in ("BEAR-D05", "BEAR-D06", "BEAR-D07") else []
        post = discord_posts.problem_card(folder, code, ERROR_CHANNEL_ID, links, test_mode(), partial)
        try:
            await (card or Card(ch)).show(post)
        except discord.DiscordException:
            log.exception("can't post in %s", ch)

    async def on_message(self, msg):
        """Only #part-id photos are handled here. Text in car channels is left alone: notes
        people type are never read, so they can't change a folder or the sheet. Photos in
        #part-id go to its own photo reader (partid_channel.py), and #part-id gets no brick wall. A
        message anywhere else (not a car channel) gets the brick wall picture, which deletes itself a
        few seconds later."""
        if partid_channel.is_partid(msg.channel, PART_ID_CHANNEL_ID):   # a working channel: no brick wall
            if msg.attachments and not msg.author.bot and msg.guild:
                await partid_channel.handle(msg, sb.run_env())
            return
        if wants_brick_wall(msg):
            await brick_wall(msg)


bot = Bot()


def wants_brick_wall(msg):
    """True for a person's message in this server outside the car channels. Needs CARS_CATEGORY_ID:
    with it unset every channel is a car channel (see car_channel_problem), so none gets the picture."""
    if CARS_CATEGORY_ID is None or not msg.guild or msg.author.bot:
        return False
    if msg.type not in (discord.MessageType.default, discord.MessageType.reply):
        return False   # joins, pins and the like are not people talking
    return getattr(msg.channel, "category_id", None) != CARS_CATEGORY_ID   # a thread counts as its channel


async def brick_wall(msg):
    """Reply with the brick wall picture; Discord deletes it BRICK_WALL_SECONDS later. A joke, so
    any failure (no permission to post there, the message gone) is only logged."""
    try:
        await msg.reply(file=discord.File(BRICK_WALL), mention_author=False, delete_after=BRICK_WALL_SECONDS)
    except (discord.DiscordException, OSError):
        log.debug("can't post the brick wall in %s", msg.channel, exc_info=True)


def car_of(ch):
    """The car, from the channel topic, on one line (fo.one_line)."""
    return fo.one_line(getattr(ch, "topic", None) or "")


def car_channel_problem(ch):
    if not isinstance(ch, discord.TextChannel):
        return discord_posts.reply("not_car_channel")
    if CARS_CATEGORY_ID is not None and ch.category_id != CARS_CATEGORY_ID:
        return discord_posts.reply("not_car_channel")
    return None


def never_run(msgs):
    """True if a folder (messages after its marker) has photos but /run never posted a card."""
    has_photos = any(not m.author.bot and any(fo.is_photo(att) or fo.is_zip(att) for att in m.attachments)
                     for m in msgs)
    has_card = any(m.author.bot and getattr(m, "embeds", None) for m in msgs)
    return has_photos and not has_card


@bot.tree.command(name="newfolder", description=discord_posts.COMMANDS["newfolder"]["description"])
@app_commands.describe(**discord_posts.COMMANDS["newfolder"]["options"])
async def newfolder(inter: discord.Interaction, name: str, car: str = None):
    ch = inter.channel
    if partid_channel.is_partid(ch, PART_ID_CHANNEL_ID):
        return await partid_newfolder(inter, name, car)
    if car and car.strip():
        return await inter.response.send_message(discord_posts.reply("car_from_topic"), ephemeral=True)
    problem = car_channel_problem(ch)
    if problem:
        return await inter.response.send_message(problem, ephemeral=True)
    problem = fo.name_problem(name)   # any name goes; only empty or too long is refused
    if problem:
        return await inter.response.send_message(discord_posts.reply(f"name_{problem}"), ephemeral=True)
    car = car_of(ch)
    if not car:
        await inter.response.send_message(discord_posts.reply("no_topic", name=name), ephemeral=True)
        return await bot.fail(ch, name, "BEAR-D01")
    # This reply is the marker /run looks for (its first line must stay fo.marker(name)).
    post = discord_posts.folder_card(name, car, test_mode())
    if post["content"] != fo.marker(name):
        post = {**post, "content": fo.marker(name)}
    await inter.response.send_message(**discord_posts.kwargs(post))
    # Then look at the folder before this one: skip back past the new marker to the previous one.
    previous, msgs = None, []
    try:
        history = [m async for m in ch.history(limit=500)]
        new = next((i for i, m in enumerate(history) if fo.marker_name(m, bot.user.id)), None)
        if new is not None:
            previous, _, msgs = fo.split_folder(history[new + 1:], bot.user.id)
    except discord.DiscordException:
        pass
    notes = []
    if previous and never_run(msgs):
        notes.append(discord_posts.open_folder_warning(previous))
    first = car.split()[0]
    if first.isdigit():
        notes.append(discord_posts.reply("topic_order", first=first))
    if notes:
        try:
            await inter.followup.send("\n\n".join(notes), ephemeral=True)
        except discord.DiscordException:
            pass


@bot.tree.command(name="run", description=discord_posts.COMMANDS["run"]["description"])
async def run(inter: discord.Interaction):
    ch = inter.channel
    problem = car_channel_problem(ch)
    if problem:
        return await inter.response.send_message(problem, ephemeral=True)
    await start_job(inter, ch, "/run", lambda card, a: whole_run(ch, card, a))


async def start_job(inter, ch, command, job):
    """One folder at a time per channel (ACTIVE, which /status and /quit read): job(card, a) does the work.
    command: the one to type again, for the busy reply."""
    if ch.id in ACTIVE:
        a = ACTIVE[ch.id]
        return await inter.response.send_message(discord_posts.reply("busy", folder=a["folder"] or "(checking)",
                                                                     state=a["state"], command=command),
                                                  ephemeral=True)
    # Claimed before the first await, so a second /run straight after this one is refused.
    a = ACTIVE[ch.id] = {"folder": None, "state": "being checked", "parts": 0, "since": time.time(),
                         "channel_id": ch.id}
    card = Card(ch, on_post=lambda: remember_run(ch, card, a))
    stopping = False
    try:
        await inter.response.send_message(discord_posts.reply("on_it"), ephemeral=True)
        if not a.get("quit"):
            a["task"] = asyncio.create_task(job(card, a))   # /quit cancels this
            await a["task"]
    except asyncio.CancelledError:
        if not a.get("quit"):   # the bot is stopping, not /quit: the note stays for the restart
            stopping = True
            raise
    finally:
        ACTIVE.pop(ch.id, None)
        if not stopping:
            forget_run(ch)
    if a.get("quit") and not a.get("bear_finished"):   # a finished spreadsheet card stays as it is
        try:
            await card.show(discord_posts.stopped_card(a["folder"], test_mode()))
        except discord.DiscordException:
            log.exception("can't post in %s", ch)
    log.info("run %s in %s (%s)", "stopped" if a.get("quit") else "finished", ch, a["folder"])


async def whole_run(ch, card, a):
    """Everything one /run does: BEAR on the folder's photos, and, if BEAR_RENAME_OFFER is on, beside it
    the offer to rename every photo in the folder, whose zip is posted after the spreadsheet. The
    two don't depend on each other: either can fail on its own. Cancelling this task (/quit) stops both."""
    car = car_of(ch)
    await card.show(discord_posts.run_card("checking", None, car or NO_CAR, test_mode=test_mode()))
    ready, bear_done = asyncio.get_running_loop().create_future(), asyncio.Event()
    renaming = asyncio.create_task(offer_rename(ch, ready, bear_done)) if rename_offer_on() else None
    try:
        try:
            await run_folder(ch, card, a, ready)
        except fo.FolderError as e:
            await bot.fail(ch, a["folder"], e.code, e.detail, card=card, jump_url=a.get("marker_url"))
        except Exception:
            log.exception("run failed in %s", ch)
            await bot.fail(ch, a["folder"], "BEAR-R01", traceback.format_exc()[-1400:], card=card,
                           jump_url=a.get("marker_url"))
        finally:
            if not ready.done():   # no folder: nothing for the rename to number
                ready.set_result(None)
        a["bear_finished"] = True
        forget_run(ch)   # its card is final now (spreadsheet or problem): a restart leaves it alone
        record_run(ch, a, "sheet" if a.get("sheet") else "failed")
        bear_done.set()
        got = ready.result() if ready.done() and not ready.cancelled() else None
        if got and shadow_on():
            start_shadow(ch, got[0], a.get("marker_id"), got[1])
        if renaming and not renaming.done():
            a.update(state="renaming photos")
            await renaming
    finally:
        if not a.get("recorded"):   # stopped part way (/quit, a restart): what it spent still counts
            record_run(ch, a, "stopped")
        if renaming and not renaming.done():
            renaming.cancel()
            await asyncio.gather(renaming, return_exceptions=True)


def record_run(ch, a, outcome):
    """One line in the usage log for this /run (upkeep.py), once: what it cost and how it ended.
    Runs that never got as far as downloading photos (no folder, no photos) aren't runs. Never raises."""
    if a.get("recorded") or not a.get("run_dir"):
        return
    a["recorded"] = True
    try:
        run_dir = a["run_dir"]
        a2 = run_dir / "results" / "agent2_results.md"
        parts, priced = fo.count_results(a2.read_text()) if outcome == "sheet" and a2.exists() else (a.get("parts", 0), 0)
        up.record(STORAGE, "run", channel=f"{ch.name}-{ch.id}", folder=a.get("folder"), parts=parts, priced=priced,
                  cost=round(up.spend_total(run_dir / "spend.jsonl"), 6), outcome=outcome, test_mode=test_mode())
    except Exception:
        log.exception("can't add the run in %s to the usage log", ch)


def note_update():
    """Add an "update" line to the usage log when the bot starts on different code from last time
    (the weekly summary counts them). The first start only remembers the code. Never raises."""
    try:
        head = hb.git("rev-parse", "HEAD").strip()
        state = up.load_state(STORAGE)
        if state.get("head") and state["head"] != head:
            up.record(STORAGE, "update", head=head[:12], version=version())
        if state.get("head") != head:
            up.save_state(STORAGE, {**state, "head": head})
    except Exception:
        log.warning("can't note the update in the usage log", exc_info=True)


@bot.tree.command(name="quit", description=discord_posts.COMMANDS["quit"]["description"])
async def quit_cmd(inter: discord.Interaction):
    """Stops the /run in this channel (BEAR, its queue place, the rename offer and zip) and any /rename."""
    ch = inter.channel
    a = ACTIVE.get(ch.id)
    renaming = [t for t in RENAMES.get(ch.id, ()) if not t.done()]
    if not a and not renaming:
        return await inter.response.send_message(discord_posts.reply("quit_none"), ephemeral=True)
    what = []
    if a:
        a["quit"] = True
        if a.get("task"):
            a["task"].cancel()
        what.append(f"folder **{a['folder']}**" if a["folder"] else "the run")
    for t in renaming:
        t.cancel()
    if renaming:
        what.append("the renaming")
    log.info("/quit in %s by %s", ch, inter.user)
    await inter.response.send_message(discord_posts.reply("quit_done", what=" and ".join(what)), ephemeral=True)


@bot.tree.command(name="rename", description=discord_posts.COMMANDS["rename"]["description"])
@app_commands.describe(**discord_posts.COMMANDS["rename"]["options"])
async def rename(inter: discord.Interaction, sku: str):
    """Only the renaming: every photo in the folder, as SKU-1, SKU-2 ... in zips. No BEAR run, so
    it runs next to a /run or another /rename."""
    ch = inter.channel
    problem = car_channel_problem(ch)
    if problem:
        return await inter.response.send_message(problem, ephemeral=True)
    problem = rn.name_problem(sku)   # any SKU goes; only empty or too long is refused
    if problem:
        return await inter.response.send_message(discord_posts.reply(f"sku_{problem}"), ephemeral=True)
    await inter.response.send_message(discord_posts.reply("rename_on_it", sku=sku), ephemeral=True)
    rcard = Card(ch)
    task = asyncio.create_task(rename_alone(ch, rcard, sku))
    RENAMES.setdefault(ch.id, set()).add(task)
    try:
        await task
    except asyncio.CancelledError:
        if not task.cancelled():   # the bot is stopping, not /quit
            raise
    finally:
        RENAMES.get(ch.id, set()).discard(task)
        if not RENAMES.get(ch.id):
            RENAMES.pop(ch.id, None)


async def rename_alone(ch, rcard, sku):
    folder = None

    async def seen(name, marker):
        nonlocal folder
        folder = name

    async def work():
        await rcard.show(discord_posts.rename_card("waiting", sku, test_mode=test_mode()))
        _, msgs, _ = await settled_folder(ch, seen)
        await rename_folder(ch, rcard, folder, msgs, sku)
    await guard_rename(ch, rcard, lambda: folder, sku, work())


@bot.tree.command(name="status", description=discord_posts.COMMANDS["status"]["description"])
async def status(inter: discord.Interaction):
    active = [{**a, "folder": a["folder"] or "(checking)", "channel_id": cid} for cid, a in ACTIVE.items()]
    await inter.response.send_message(**discord_posts.kwargs(discord_posts.status_card(active, MAX_RUNS, time.time(), test_mode())),
                                      ephemeral=True)


@bot.tree.command(name="sheet", description=discord_posts.COMMANDS["sheet"]["description"])
async def sheet(inter: discord.Interaction):
    """#part-id's /run: ends the channel's folder at once (no wait for uploads) and prices it."""
    ch = inter.channel
    if not partid_channel.is_partid(ch, PART_ID_CHANNEL_ID):
        return await inter.response.send_message(discord_posts.reply("sheet_where"), ephemeral=True)
    folder = partid_channel.open_folder(ch.id)
    if ch.id not in ACTIVE:
        if folder is None:
            return await inter.response.send_message(discord_posts.reply("sheet_no_folder"), ephemeral=True)
        if not partid_channel.READING.get(folder["id"]) and not partid_channel.folder_cards(folder["id"]):
            return await inter.response.send_message(discord_posts.reply("sheet_empty", folder=folder["name"]),
                                                     ephemeral=True)
    await start_job(inter, ch, "/sheet", lambda card, a: partid_run(ch, card, a, folder))


class FolderBox(discord.ui.Modal, title="Start a folder"):
    """The box /newfolder opens in #part-id when no car was typed. Discord hides /newfolder's car field
    until it is picked from its list, so people type the whole thing into the name: the box shows
    that as the name, ready to split into the name and the car."""
    name = discord.ui.TextInput(label="Folder name", placeholder="e.g. Q184")
    car = discord.ui.TextInput(label="Car, make first", placeholder="e.g. HONDA CR-V MK3 2008 2.2 DIESEL")

    def __init__(self, name):
        super().__init__()
        self.name.default = name

    async def on_submit(self, inter):
        await partid_start(inter, self.name.value, self.car.value)


async def partid_newfolder(inter, name, car):
    """/newfolder in #part-id: the folder's name and its car. No car typed: the box asks for both."""
    if not fo.one_line(car or ""):
        return await inter.response.send_modal(FolderBox(name))
    await partid_start(inter, name, car)


async def partid_start(inter, name, car):
    """Start a #part-id folder. One folder open at a time."""
    ch = inter.channel
    problem = fo.name_problem(name)
    if problem:
        return await inter.response.send_message(discord_posts.reply(f"name_{problem}"), ephemeral=True)
    car = fo.one_line(car or "")
    if not car:
        return await inter.response.send_message(discord_posts.reply("partid_no_car", name=name), ephemeral=True)
    folder, now = partid_channel.start_folder(ch.id, name, car, inter.user)
    if now:
        key = "partid_pricing" if now.get("state") == "pricing" else "partid_open"
        return await inter.response.send_message(discord_posts.reply(key, folder=now["name"]), ephemeral=True)
    await inter.response.send_message(**discord_posts.kwargs(discord_posts.partid_folder_card(name, car, test_mode())))
    first = car.split()[0]
    if first.isdigit():
        try:
            await inter.followup.send(discord_posts.reply("car_order", first=first), ephemeral=True)
        except discord.DiscordException:
            pass


async def partid_run(ch, card, a, folder):
    """Everything one /sheet in #part-id does: wait for the photos still being read, then price the folder's
    parts with the numbers on their cards and post <folder name>.xlsx. New photos are refused meanwhile;
    once the sheet is posted the folder is closed, and if it isn't (a problem, /quit) it is open again
    so /sheet can be typed again."""
    name, car = folder["name"], folder["car"]
    a.update(folder=name)
    partid_channel.set_state(ch.id, "pricing")
    try:
        try:
            await card.show(discord_posts.run_card("checking", name, car, test_mode=test_mode()))
            await partid_channel.reads_done(folder["id"])
            cards = await asyncio.to_thread(partid_channel.folder_cards, folder["id"])
            if not cards:   # every photo's read failed: nothing to price
                raise fo.FolderError("BEAR-D03")
            run_dir = sb.new_dir(STORAGE / f"{fo.slug(ch.name)}-{ch.id}", fo.file_name(name))
            a.update(run_dir=run_dir, parts=len(cards))
            _, _, reads = await asyncio.to_thread(partid_channel.prepare_run, cards, run_dir)
            await price(ch, card, a, name, car, run_dir, reads=reads)
        except fo.FolderError as e:
            await bot.fail(ch, name, e.code, e.detail, card=card, car=car)
        except Exception:
            log.exception("/sheet failed in %s", ch)
            await bot.fail(ch, name, "BEAR-R01", traceback.format_exc()[-1400:], card=card, car=car)
        a["bear_finished"] = True
        forget_run(ch)   # its card is final now (spreadsheet or problem): a restart leaves it alone
        record_run(ch, a, "sheet" if a.get("sheet") else "failed")
    finally:
        if not a.get("recorded"):   # stopped part way (/quit, a restart): what it spent still counts
            record_run(ch, a, "stopped")
        if a.get("sheet"):
            partid_channel.close_folder(ch.id)
        else:
            partid_channel.set_state(ch.id, "open")


@bot.tree.command(name="update", description=discord_posts.COMMANDS["update"]["description"])
@app_commands.describe(**discord_posts.COMMANDS["update"]["options"])
async def update(inter: discord.Interaction, force: bool = False):
    """Anyone can ask. The bot can't update itself (it is the unprivileged bear user, and the update
    restarts it), so it leaves a note: systemd's bear-update.path sees it and runs setup.sh as root."""
    if not UPDATE_UNIT.exists():
        return await inter.response.send_message(discord_posts.reply("update_off"), ephemeral=True)
    if update_waiting():
        return await inter.response.send_message(discord_posts.reply("update_queued"), ephemeral=True)
    working = set(ACTIVE) | {cid for cid, tasks in RENAMES.items() if any(not t.done() for t in tasks)}
    working |= {p.stem for p in (STORAGE / "website" / "running").glob("*.json")}   # BEAR website runs
    if working and not force:
        n = f"{len(working)} folder" + ("" if len(working) == 1 else "s")
        return await inter.response.send_message(discord_posts.reply("update_busy", n=n), ephemeral=True)
    try:
        UPDATE_REQUEST.parent.mkdir(parents=True, exist_ok=True)
        UPDATE_REQUEST.write_text(f"{inter.user} {datetime.now(timezone.utc).isoformat()}\n")
    except OSError:
        log.exception("can't write %s", UPDATE_REQUEST)
        return await inter.response.send_message(discord_posts.reply("oops"), ephemeral=True)
    log.info("/update by %s (force=%s)", inter.user, force)
    await inter.response.send_message(discord_posts.reply("update_started"), ephemeral=True)
    await bot.to_errors(discord_posts.update_requested(inter.user, bool(working)))


def update_waiting():
    """True while an /update note is waiting to be picked up. A note older than UPDATE_STALE was
    never picked up (the watcher wasn't running): it no longer blocks /update, which writes a new one."""
    try:
        return time.time() - UPDATE_REQUEST.stat().st_mtime < UPDATE_STALE
    except OSError:
        return False


async def read_folder(ch, pinned=None):
    """(name, messages after the latest marker oldest first, the marker). Raises D02 if there is no folder.
    Reads back from the newest message and stops at the marker (the same answer as fo.split_folder
    over all HISTORY_LIMIT messages), so a folder of 40 photos reads about 40 messages, not 5000.
    pinned: the id of the marker /run started with. A /newfolder typed while /run was still waiting
    for uploads doesn't take the run over: the run keeps the folder it started with, which is then
    the messages between its marker and the newer one."""
    after = []
    async for m in ch.history(limit=HISTORY_LIMIT):
        name = fo.marker_name(m, bot.user.id)
        if name and pinned is not None and getattr(m, "id", None) != pinned:
            after = []   # a newer folder: what came after its marker belongs to it, not to this run
            continue
        if name:
            return name, after[::-1], m
        after.append(m)
    raise fo.FolderError("BEAR-D02")


async def settled_folder(ch, seen=None, waiting=None):
    """The folder once uploads have stopped: (name, messages oldest first, marker). The bot can't
    see an upload still in progress, so it waits for UPLOAD_WAIT seconds with no new photo.
    seen(name, marker) is awaited after each read; waiting(name) once, if it has to wait."""
    folder, msgs, marker = await read_folder(ch)
    if seen:
        await seen(folder, marker)
    waited, told = 0, False
    while waited < MAX_UPLOAD_WAIT:
        age = fo.seconds_since_last_upload(msgs)
        if age is None or age >= UPLOAD_WAIT:
            break
        if not told and waiting:
            await waiting(folder)
            told = True
        pause = UPLOAD_WAIT - age + 1
        await asyncio.sleep(pause)
        waited += pause
        folder, msgs, marker = await read_folder(ch, getattr(marker, "id", None))
        if seen:
            await seen(folder, marker)
    return folder, msgs, marker


async def run_folder(ch, card, a, ready):
    """BEAR's side of /run. ready gets (folder, messages) once uploads have stopped, for the rename."""
    car = car_of(ch)

    async def seen(folder, marker):
        first = a["folder"] is None
        a.update(folder=folder, marker_url=getattr(marker, "jump_url", None), marker_id=getattr(marker, "id", None))
        if first:
            await card.show(discord_posts.run_card("checking", folder, car or NO_CAR, test_mode=test_mode()))
            remember_run(ch, card, a)   # the folder's name, for the card a restart leaves

    async def waiting(folder):
        await card.show(discord_posts.run_card("waiting", folder, car or NO_CAR, wait_seconds=UPLOAD_WAIT, test_mode=test_mode()))

    folder, msgs, marker = await settled_folder(ch, seen, waiting)
    ready.set_result((folder, msgs))
    if not car:
        raise fo.FolderError("BEAR-D01")
    uploads = fo.part_photos(msgs)   # every photo (and zip of photos) in the folder: each photo is a part
    a.update(state="downloading photos")

    # Download now: Discord's file links expire after 24 hours.
    run_dir = sb.new_dir(STORAGE / f"{fo.slug(ch.name)}-{ch.id}", fo.file_name(folder))
    photos, results = run_dir / "photos", run_dir / "results"
    photos.mkdir(parents=True)
    a["run_dir"] = run_dir
    picks = await unpack_zips(uploads, run_dir / "zips")   # [(message, attachment, photo in its zip or None)]
    a.update(parts=len(picks))
    await card.show(discord_posts.run_card("downloading", folder, car, parts=len(picks), got=0, test_mode=test_mode()))
    names = [fo.photo_name(i, member or att.filename) for i, (_, att, member) in enumerate(picks, 1)]

    async def progress(got):
        await card.show(discord_posts.run_card("downloading", folder, car, parts=len(picks), got=got, test_mode=test_mode()))
    await download_all([(m, att, photos / n) for n, (m, att, member) in zip(names, picks) if member is None],
                       "BEAR-D06", progress, every=5)
    for n, (m, att, member) in zip(names, picks):
        if member is not None:
            await asyncio.to_thread(fo.unzip_photo, att.local_zip, member, photos / n, att.filename)
    (run_dir / "photos.tsv").write_text("".join(   # 001.jpg -> the Discord message (and the photo's name in its zip)
        f"{n}\t{att.filename + '/' + member if member else att.filename}\t{m.jump_url}\n"
        for n, (m, att, member) in zip(names, picks)))

    await price(ch, card, a, folder, car, run_dir, lambda: late_uploads(ch, marker, msgs))
    return folder


async def price(ch, card, a, folder, car, run_dir, late=None, reads=None):
    """BEAR on run_dir/photos once a run slot is free (queued until then), the names retried if they
    failed, then the spreadsheet or the problem on the card. late(): uploads that came after the folder
    was read. reads: #part-id's checked numbers (run.py --s1) instead of reading the photos."""
    photos, results, parts = run_dir / "photos", run_dir / "results", a.get("parts", 0)
    started = time.time()
    if not SLOTS.free():
        a.update(state="queued", queued_at=time.time())
        ahead = sum(1 for o in ACTIVE.values() if o is not a and o["state"] == "queued"
                    and o.get("queued_at", 0) < a["queued_at"])
        await card.show(discord_posts.run_card("queued", folder, car, parts=parts, queue_ahead=ahead,
                                      max_runs=MAX_RUNS, test_mode=test_mode()))
    async with SLOTS.hold():
        a.update(state="running", since=time.time())
        await card.show(discord_posts.run_card("running", folder, car, parts=parts, since=a["since"], test_mode=test_mode()))
        rc = await sb.run_bear(photos, car, results, run_dir / "bear.log", RUN_TIMEOUT, reads=reads)

    def retrying(code, wait):
        a.update(state="retrying the part names")
        log.info("names failed (%s), retrying only the names in %ss", code, wait)
    rc, log_from = await sb.retry_names(photos, car, results, run_dir / "bear.log", rc, SLOTS, NAME_RETRY_WAITS,
                                        RUN_TIMEOUT, retrying)
    a["sheet"] = await report(ch, card, folder, car, rc, run_dir, results, started, a.get("marker_url"), log_from,
                              await late() if late else 0)


async def late_uploads(ch, marker, msgs):
    """How many photos or zips were uploaded to the folder after /run read it (msgs): they are not in
    this run, and the card says so. 0 if the channel can't be read: the run matters more."""
    try:
        seen = {m.id for m in msgs}
        _, now, _ = await read_folder(ch, getattr(marker, "id", None))
        return sum(1 for m in now if m.id not in seen and not m.author.bot
                   for att in m.attachments if fo.is_photo(att) or fo.is_zip(att))
    except (fo.FolderError, discord.DiscordException, AttributeError):
        return 0


class _Zip:
    """A zip attachment, plus where its copy on the server is."""

    def __init__(self, att, local_zip):
        self.att, self.local_zip, self.filename = att, local_zip, att.filename


async def unpack_zips(uploads, zips):
    """Turn [(message, attachment)] into [(message, attachment, photo in its zip or None)], each zip
    standing in for the photos in it, in the order they were taken, at the zip's place in the folder.
    Every zip is downloaded to zips/ (01-<its name>.zip ...) and kept there to look into later, as it
    is kept in Discord. Raises FolderError D06 (download), D08 (bad zip), D05 (HEIC inside), D03 if
    the folder ends up with no photos."""
    got = [(m, att) for m, att in uploads if fo.is_zip(att)]
    if got:
        zips.mkdir(parents=True, exist_ok=True)
        paths = [zips / f"{k:02d}-{PurePath(att.filename).name}" for k, (_, att) in enumerate(got, 1)]
        await download_all([(m, att, p) for (m, att), p in zip(got, paths)], "BEAR-D06")
        local = {id(att): p for (_, att), p in zip(got, paths)}
    picks = []
    for m, att in uploads:
        if not fo.is_zip(att):
            picks.append((m, att, None))
            continue
        z = _Zip(att, local[id(att)])
        members = await asyncio.to_thread(fo.zip_photos, z.local_zip, att.filename)
        log.info("zip %s from %s holds %s photos", att.filename, m.jump_url, len(members))
        picks += [(m, z, member) for member in members]
    if not picks:
        raise fo.FolderError("BEAR-D03")
    return picks


def remember_run(ch, card, a):
    """Note this /run's card in <storage>/running/<channel id>.json while it works. A restart
    (systemctl, an update) kills the run without a word; the next start finds the note and marks
    the card stopped (stopped_by_restart). Never raises: the run matters more than the note."""
    if card.msg is None or a.get("bear_finished"):
        return
    try:
        RUNNING_DIR.mkdir(parents=True, exist_ok=True)
        (RUNNING_DIR / f"{ch.id}.json").write_text(json.dumps(
            {"channel_id": ch.id, "message_id": card.msg.id, "folder": a.get("folder"), "since": time.time()}))
    except OSError:
        log.exception("can't note the run in %s", ch)


def forget_run(ch):
    try:
        (RUNNING_DIR / f"{ch.id}.json").unlink(missing_ok=True)
    except OSError:
        log.exception("can't remove the run note for %s", ch)


async def stopped_by_restart():
    """At the first start: every run the last restart cut off (its note is still in running/) gets
    its card edited to say so, and to /run again. A channel or card that is gone is skipped. Never raises."""
    try:
        notes = sorted(RUNNING_DIR.glob("*.json"))
    except OSError:
        return
    for path in notes:
        try:
            note = json.loads(path.read_text())
            cid = int(note["channel_id"])
            if cid in ACTIVE:   # a /run started since this start: not cut off
                continue
            ch = bot.get_channel(cid) or await bot.fetch_channel(cid)
            msg = await ch.fetch_message(int(note["message_id"]))
            await msg.edit(**discord_posts.kwargs(discord_posts.stopped_card(note.get("folder"), test_mode(), restarted=True)), view=None)
            log.info("run card in %s marked stopped by the restart (%s)", ch, note.get("folder"))
        except Exception:
            log.warning("can't mark the run card from %s stopped", path.name, exc_info=True)
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


async def download(att, path, msg, code):
    """Save one Discord file, three tries; then FolderError(code) with a link to its message."""
    for attempt in range(3):
        try:
            return await att.save(path)
        except (discord.DiscordException, OSError) as e:
            if attempt == 2:
                raise fo.FolderError(code, f"{att.filename}: {msg.jump_url}\n{type(e).__name__}: {e}")
            await asyncio.sleep(2 + attempt * 3)


async def download_all(files, code, progress=None, every=10):
    """Download [(message, attachment, path)], DOWNLOADS at a time across the server. progress(got)
    is awaited every `every` photos (Discord limits how often a message is edited). The first
    failure raises FolderError(code) and stops the rest."""
    async def one(msg, att, path):
        async with DOWNLOADS:
            await download(att, path, msg, code)
    tasks = [asyncio.create_task(one(*f)) for f in files]
    try:
        for got, t in enumerate(asyncio.as_completed(tasks), 1):
            await t
            if progress and got % every == 0 and got < len(tasks):
                await progress(got)
    finally:
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


# --- Renaming -----------------------------------------------------------------------------------

class SkuAsk(discord.ui.View):
    """The Rename photos button under /run's offer. It keeps its own deadline: a View's timeout
    starts again on every click, so it can't be the clock."""

    def __init__(self, deadline, wait):
        super().__init__(timeout=None)
        self.deadline, self.wait = deadline, wait
        self.answer = asyncio.get_running_loop().create_future()

    def open(self):
        return not self.answer.done() and time.time() < self.deadline

    def close(self):
        if not self.answer.done():
            self.answer.cancel()
        self.stop()

    @discord.ui.button(label="Rename photos", emoji=discord_posts.TAG, style=discord.ButtonStyle.primary)
    async def rename_photos(self, inter: discord.Interaction, button):
        if not self.open():
            return await inter.response.send_message(discord_posts.reply("too_late", wait=self.wait), ephemeral=True)
        await inter.response.send_modal(SkuBox(self))


class SkuBox(discord.ui.Modal, title="Rename the photos"):
    sku = discord.ui.TextInput(label="SKU (anything you like)", placeholder="e.g. MYSKU",
                               min_length=1, max_length=rn.NAME_MAX_BYTES)

    def __init__(self, ask):
        super().__init__(timeout=max(1, ask.deadline - time.time()) + 300)
        self.ask = ask

    async def on_submit(self, inter: discord.Interaction):
        sku = self.sku.value
        if not self.ask.open():
            return await inter.response.send_message(discord_posts.reply("too_late", wait=self.ask.wait), ephemeral=True)
        problem = rn.name_problem(sku)
        if problem:   # the button is still there to try again
            return await inter.response.send_message(discord_posts.reply(f"sku_{problem}"), ephemeral=True)
        self.ask.answer.set_result(sku)
        log.info("SKU %s given by %s in %s", sku, inter.user, inter.channel)
        await inter.response.send_message(discord_posts.reply("sku_ok", sku=sku), ephemeral=True)


async def ask_sku(rcard, wait, ready):
    """Post the offer with its button; the SKU typed within `wait` seconds, or None. It closes
    early if ready says there is no folder."""
    deadline = time.time() + wait
    ask = SkuAsk(deadline, wait)

    def no_folder(f):
        if f.result() is None and not ask.answer.done():
            ask.answer.set_result(None)
    ready.add_done_callback(no_folder)
    await rcard.show(discord_posts.rename_card("offer", deadline=deadline, test_mode=test_mode()), view=ask)
    try:
        return await asyncio.wait_for(asyncio.shield(ask.answer), wait)
    except asyncio.TimeoutError:
        return None
    finally:
        ask.close()


async def offer_rename(ch, ready, bear_done):
    """/run's rename: offer it, and if a SKU is given, rename the photos BEAR's side settled on
    (ready) and post the zips once the spreadsheet is out (bear_done)."""
    rcard, sku, folder = Card(ch), None, None

    async def work():
        nonlocal sku, folder
        sku = await ask_sku(rcard, rename_wait(), ready)
        if not sku and ready.done() and ready.result() is None:   # no folder: the run card says so
            rename_log(ch, None, None, "no folder")
            return await rcard.show(discord_posts.rename_card("nothing", test_mode=test_mode()), view=None)
        if not sku:
            rename_log(ch, None, None, "no SKU given")
            return await rcard.show(discord_posts.rename_card("skipped", test_mode=test_mode()), view=None)
        await rcard.show(discord_posts.rename_card("waiting", sku, test_mode=test_mode()), view=None)
        got = await ready
        if not got:   # no folder: the run card already says so
            rename_log(ch, None, sku, "no folder")
            return await rcard.show(discord_posts.rename_card("nothing", sku, test_mode=test_mode()))
        folder = got[0]
        await rename_folder(ch, rcard, folder, got[1], sku, bear_done.wait)
    await guard_rename(ch, rcard, lambda: folder, lambda: sku, work())


async def guard_rename(ch, rcard, folder, sku, work):
    """Run a rename, and say on its card how it ended if it didn't finish: stopped by /quit, or
    BEAR-D07. folder and sku are the name and SKU, or functions giving them as they are now."""
    get = lambda v: v() if callable(v) else v   # noqa: E731
    try:
        await work
    except asyncio.CancelledError:
        rename_log(ch, get(folder), get(sku), "stopped with /quit")
        try:
            await rcard.show(discord_posts.rename_card("stopped", get(sku), test_mode=test_mode()), view=None)
        except discord.DiscordException:
            pass
        raise
    except fo.FolderError as e:
        await bot.fail(ch, get(folder) or get(sku), e.code, e.detail, card=rcard)
        rename_log(ch, get(folder), get(sku), f"failed {e.code}")
    except Exception:
        log.exception("rename failed in %s", ch)
        await bot.fail(ch, get(folder) or get(sku), "BEAR-D07", traceback.format_exc()[-1400:], card=rcard)
        rename_log(ch, get(folder), get(sku), "failed BEAR-D07")


async def rename_folder(ch, rcard, folder, msgs, sku, before_post=None):
    """Every photo in msgs, numbered from the start of the folder, saved as SKU-1.jpg ... in
    <storage>/renames/<channel>/<SKU>-<time>/, zipped to fit Discord and posted. before_post is
    awaited before the zips go up (/run: the spreadsheet first). Afterwards only renamed.tsv
    (new name, Discord name, message) stays on disk, and a line in renames/renames.log."""
    picks, others = rn.all_photos(msgs)
    if not picks:
        rename_log(ch, folder, sku, "no photos")
        return await rcard.show(discord_posts.rename_card("nothing", sku, folder, test_mode=test_mode()))
    job = sb.new_dir(RENAMES_DIR / f"{fo.slug(ch.name)}-{ch.id}", rn.file_name(sku))
    photos, zips = job / "photos", job / "zips"
    photos.mkdir(parents=True)
    zips.mkdir()
    names = [rn.new_name(sku, i, att.filename) for i, (_, att) in enumerate(picks, 1)]
    too_big = []
    (job / "renamed.tsv").write_text("".join(f"{n}\t{att.filename}\t{m.jump_url}\n"
                                             for n, (m, att) in zip(names, picks)))
    try:
        await rcard.show(discord_posts.rename_card("saving", sku, folder, photos=len(picks), got=0, test_mode=test_mode()))

        async def progress(got):
            await rcard.show(discord_posts.rename_card("saving", sku, folder, photos=len(picks), got=got, test_mode=test_mode()))
        await download_all([(m, att, photos / n) for n, (m, att) in zip(names, picks)], "BEAR-D07", progress)

        plan, too_big = rn.plan_zips([(n, (photos / n).stat().st_size) for n in names], ZIP_MB * 1024 * 1024)
        made = []
        for k, part in enumerate(plan, 1):
            path = zips / rn.zip_name(sku, k)
            async with ZIPPING:
                await asyncio.to_thread(rn.write_zip, path, [(photos / names[i], names[i]) for i in part])
            made.append((path, names[part[0]], names[part[-1]]))
        await rcard.show(discord_posts.rename_card("posting", sku, folder, photos=len(picks), alone=before_post is None,
                                          test_mode=test_mode()))
        if before_post:
            await before_post()
        for k, (path, first, last) in enumerate(made, 1):
            try:
                await ch.send(**discord_posts.kwargs(discord_posts.zip_post(path.name, k, len(made), first, last)),
                              file=discord.File(path, filename=path.name))
            except discord.DiscordException as e:
                raise fo.FolderError("BEAR-D07", f"{path.name} ({path.stat().st_size} bytes) wasn't posted: "
                                                 f"{type(e).__name__}: {e}")
        await rcard.show(discord_posts.rename_card("done", sku, folder, photos=len(picks), zips=len(made), first=names[0],
                                          last=names[-1], others=others, too_big=[names[i] for i in too_big],
                                          test_mode=test_mode()))
        rename_log(ch, folder, sku, "posted", len(picks), len(made), job)
    finally:
        # Tidy up whatever happened; photos too big for Discord stay so the owner can hand them over.
        keep = {names[i] for i in too_big}
        shutil.rmtree(zips, ignore_errors=True)
        for p in photos.iterdir():
            if p.name not in keep:
                p.unlink(missing_ok=True)
        if not keep:
            shutil.rmtree(photos, ignore_errors=True)


def rename_log(ch, folder, sku, outcome, photos=0, zips=0, where=""):
    """One line per rename (or offer left blank) in <storage>/renames/renames.log, kept for good."""
    log.info("rename in %s: %s %s %s (%s photos, %s zips)", ch, folder, sku, outcome, photos, zips)
    try:
        RENAMES_DIR.mkdir(parents=True, exist_ok=True)
        with open(RENAMES_DIR / "rename_photos.log", "a") as f:
            f.write(rn.log_line(f"{ch.name}-{ch.id}", folder, sku, outcome, photos, zips, where))
    except OSError:
        log.exception("can't write the rename log")


async def report(ch, card, folder, car, rc, run_dir, results, started, jump_url=None, log_from=0, late=0):
    """log_from: where the last attempt starts in bear.log (after names-only retries). late: uploads
    that arrived after /run started. Returns True when the spreadsheet was posted."""
    logfile = run_dir / "bear.log"
    text = logfile.read_text(errors="replace")[log_from:] if logfile.exists() else ""
    xlsx = results / "results.xlsx"
    if rc is None:
        return await bot.fail(ch, folder, "BEAR-T01", text[-1200:], logfile, card, jump_url=jump_url, car=car)
    if rc != 0 or not xlsx.exists():
        return await bot.fail(ch, folder, fo.classify(text), text[-1200:], logfile, card, jump_url=jump_url, car=car)
    a2 = results / "agent2_results.md"
    photos, priced = fo.count_results(a2.read_text() if a2.exists() else "")
    name = fo.xlsx_name(folder)
    await card.show(discord_posts.done_card(folder, car, photos, priced, name, round((time.time() - started) / 60), test_mode(),
                                   late),
                    file=lambda: discord.File(xlsx, filename=name))
    trace = results / "trace.json"
    code = fo.partial_problem(trace.read_text(errors="replace")) if trace.exists() else None
    code = code or fo.outage_problem(a2.read_text() if a2.exists() else "")
    if code:   # a new message under the green card, which keeps its spreadsheet
        await bot.fail(ch, folder, code, "The spreadsheet was posted, but some parts failed because of this.",
                       logfile, partial=True, jump_url=jump_url, car=car)
    code, flagged = fo.validator_problem(text)
    if code:   # for the owner only: the uploader's card stays green
        meaning, fix = fo.ERRORS[code]
        log.warning("%s %s %s: %s", ch, folder, code, flagged[:300])
        await bot.to_errors(discord_posts.error_report(folder, code, meaning, fix, ch.id, car, flagged, jump_url, test_mode()),
                            [discord.File(logfile, filename=f"{folder}-log.txt")] if logfile.exists() else [])
    return True


# --- Shadow test (shadow.py) ------------------------------------------------------------------

def shadow_on():
    """Read at each /run. Off unless BEAR_SHADOW=1 (switched off 2026-11-13, data kept), and never
    in test mode: it would spend credit."""
    return not test_mode() and setting("BEAR_SHADOW", "0").lower() in ("1", "on", "yes", "true")


def start_shadow(ch, folder, marker_id, msgs):
    """Start the shadow test for a folder in the background: /run doesn't wait for it, and /quit
    doesn't stop it. Skipped when the folder had no usable photos (D03, D05)."""
    try:
        photos = [(m, att) for m, att in fo.part_photos(msgs) if fo.is_photo(att)]   # not zips
    except fo.FolderError:
        return
    if not photos:
        return
    task = asyncio.create_task(shadow_folder(ch, folder, marker_id, photos))
    SHADOW.add(task)
    task.add_done_callback(SHADOW.discard)


async def shadow_folder(ch, folder, marker_id, photos):
    """Ask the Decisions models about every photo in the folder and log the answers. Every photo is
    a part-number photo now, so each is logged as flagged (the log's old name for that) and asked
    the location by every model. Never raises."""
    try:
        base = {"channel": f"{ch.name}-{ch.id}", "folder": folder, "marker": marker_id,
                "run": datetime.now().strftime("%Y%m%d-%H%M%S-%f"), "of": len(photos)}

        async def one(n, msg, att):
            models = [sh.LABEL_MODEL, *sh.LOC_MODELS]
            async with SHADOW_CALLS:
                try:
                    uri = await asyncio.to_thread(sh.data_uri, await att.read())
                except Exception as e:
                    results = {m: {"error": f"photo: {type(e).__name__}: {e}"[:300]} for m in models}
                else:
                    results = {m: await asyncio.to_thread(sh.check, m, uri, m == sh.LABEL_MODEL) for m in models}
            return [sh.record(base, n, att.filename, msg.jump_url, True, m, r) for m, r in results.items()]
        done = await asyncio.gather(*(one(n, m, att) for n, (m, att) in enumerate(photos, 1)))
        path = SHADOW_DIR / "shadow.jsonl"
        sh.append(path, [r for rows in done for r in rows])
        log.info("shadow test logged %s photos of %s in %s", len(photos), folder, ch)
        await shadow_ping(path)
    except asyncio.CancelledError:
        raise
    except Exception:
        log.exception("shadow test failed for %s in %s", folder, ch)


async def shadow_ping(path):
    """Tell the error channel to look at the data each time another BEAR_SHADOW_PING_PARTS part photos
    have been logged. The number of notes so far is kept in shadow/pinged."""
    v = setting("BEAR_SHADOW_PING_PARTS", str(sh.PING_EVERY))
    every = int(v) if v.isdigit() and int(v) > 0 else sh.PING_EVERY
    folders, parts = sh.counts(sh.read_log(path))
    marker = SHADOW_DIR / "pinged"
    try:
        done = int(marker.read_text().strip())
    except (OSError, ValueError):
        done = 0
    due = sh.pings_due(parts, done, every)
    if due is None:
        return
    marker.write_text(f"{due}\n")
    user = setting("BEAR_SHADOW_PING_USER")
    user = user if user and user.isdigit() else None
    await bot.to_errors(discord_posts.shadow_ping(folders, parts, path, user), mention=bool(user))


def whole_number(name, default):
    """A whole-number setting read now (no restart needed); a typo logs a warning and uses default."""
    v = setting(name)
    if v is None:
        return default
    if not v.isdigit():
        log.warning("%s in .env must be a number only, not %r: using %s", name, v, default)
        return default
    return int(v)


def health_rows():
    return up.health(STORAGE, EBAY_CACHE, test_mode(), whole_number("BEAR_EBAY_DAILY_LIMIT", up.EBAY_DAILY_LIMIT))


@bot.tree.command(name="health", description=discord_posts.COMMANDS["health"]["description"])
async def health(inter: discord.Interaction):
    """Posted in the channel, for everyone to see."""
    await inter.response.defer(thinking=True)   # the key checks can take longer than Discord's 3 s
    rows = await asyncio.to_thread(health_rows)
    await inter.followup.send(**discord_posts.kwargs(discord_posts.health_card(rows, test_mode())))


@bot.tree.command(name="summary", description=discord_posts.COMMANDS["summary"]["description"])
async def summary(inter: discord.Interaction):
    """This week so far (since Monday), against last week up to the same day. Posted in the channel,
    for everyone to see. Changes nothing: the weekly post still goes out on Monday."""
    await inter.response.defer(thinking=True)
    await inter.followup.send(**discord_posts.kwargs(await summary_post(False)))


async def summary_post(whole_week, now=None):
    s = await asyncio.to_thread(up.summary, STORAGE, now, whole_week)
    spent = None if test_mode() else (await asyncio.to_thread(up.openrouter))["spent"]
    return discord_posts.summary_card(s, spent, test_mode())


async def chores():
    """The daily and weekly jobs, looked at every CHORES_EVERY seconds. A problem in one never stops the bot."""
    while True:
        try:
            await chores_once()
        except Exception:
            log.exception("chores failed")
        await asyncio.sleep(CHORES_EVERY)


async def chores_once(now=None):
    """What is due now (upkeep.py; <storage>/usage/state.json remembers what was done):
    - any time: the error channel hears once a day when BEAR has used 80% of eBay's daily calls;
    - once a day: photos of runs older than BEAR_KEEP_DAYS are deleted from the server, and the disk,
      keys and credit are checked. The error channel hears only when something is wrong;
    - once a week, the first look on or after Monday: the summary of the week that just ended."""
    now = now or up.uk_now()
    state = up.load_state(STORAGE)
    today, utc_day = now.strftime("%Y-%m-%d"), time.strftime("%Y-%m-%d", time.gmtime())
    limit = whole_number("BEAR_EBAY_DAILY_LIMIT", up.EBAY_DAILY_LIMIT)
    calls = up.ebay_calls(EBAY_CACHE)
    if calls >= limit * up.EBAY_WARN_AT and state.get("ebay_warned") != utc_day:
        state["ebay_warned"] = utc_day
        await bot.to_errors(discord_posts.ebay_warning(calls, limit))
    if state.get("daily") != today:
        state["daily"] = today
        up.save_state(STORAGE, state)   # first, so a job that fails isn't tried again every ten minutes
        busy = [a["run_dir"] for a in ACTIVE.values() if a.get("run_dir")]
        cleared, freed = await asyncio.to_thread(up.clear_old_photos, STORAGE, whole_number("BEAR_KEEP_DAYS", up.KEEP_DAYS),
                                                 None, busy)
        if cleared:
            log.info("housekeeping: photos of %s old runs deleted, %.1f MB freed", cleared, freed / 2**20)
        await asyncio.to_thread(up.prune_ebay_counts, EBAY_CACHE)
        rows = await asyncio.to_thread(health_rows)
        free, percent = up.disk(STORAGE)
        if free is not None and percent < up.DISK_WARN_PERCENT:
            await bot.to_errors(discord_posts.disk_warning(free, percent))
        problems = [r for r in rows if r[1] is False and r[0] not in ("Disk", "eBay calls today")]   # those two have their own posts
        if problems:
            await bot.to_errors(discord_posts.health_card(problems, test_mode(), daily=True))
    week = up.week_start(now).strftime("%Y-%m-%d")
    if state.get("weekly") != week:
        first = "weekly" not in state   # the first start: nothing to sum up yet
        state["weekly"] = week
        up.save_state(STORAGE, state)
        if not first:
            await bot.to_errors(await summary_post(True, now))
    up.save_state(STORAGE, state)


async def heartbeat():
    """Check in with the outside monitor every 10 minutes (heartbeat.py); it posts in the error
    channel only when check-ins stop or start again. BEAR_HEARTBEAT_URL is read each time."""
    while True:
        await asyncio.to_thread(hb.ping)
        await asyncio.sleep(hb.EVERY)


@bot.tree.error
async def on_command_error(inter: discord.Interaction, error):
    log.error("command error: %s", error, exc_info=error)
    msg = discord_posts.reply("oops")
    try:
        if inter.response.is_done():
            await inter.followup.send(msg, ephemeral=True)
        else:
            await inter.response.send_message(msg, ephemeral=True)
    except discord.DiscordException:
        pass


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if not TOKEN:
        config_error("DISCORD_TOKEN is not filled in, in /opt/bear/.env (see docs/server-setup.md)")
    STORAGE.mkdir(parents=True, exist_ok=True)
    try:
        bot.run(TOKEN, log_handler=None)
    except discord.LoginFailure:
        config_error("Discord refused DISCORD_TOKEN: paste the current token from the Bot page into .env (docs/server-setup.md part 2)")
    except discord.PrivilegedIntentsRequired:
        config_error("Turn on Message Content Intent on the Discord Bot page (docs/server-setup.md part 2), then restart")


if __name__ == "__main__":
    main()
