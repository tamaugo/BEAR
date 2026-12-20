"""#part-id: a way to put parts into BEAR one checked photo at a time. It works in folders, like a car channel:

  /newfolder name car   starts a folder, with the car typed in (make first). One folder open per channel.
  part photos           each photo is one part. The photo reader (Gemini, partid/read_numbers.py, given the
                        folder's car) reads every possible part number and reading, Jev scores them, and the
                        reply card has the top 3 by Jev's score, most likely first (Jev's order, never Gemini's).
                        Buttons 1, 2, 3 pick one; ✏️ Type your own opens a box for a correction; 🚫 No part
                        number marks a part with no number. Until someone picks, the answer is 1, or no part
                        number when the reader found none. BEAR also finds the part's name (partid/find_part_name.py:
                        from the number's eBay listings, or null part ID for null parts behind
                        BEAR_PARTID_NULL_PART_ID): ✅ Name OK verifies it and ✏️ Change name lets you type
                        the right name and looks it up on eBay UK. Number and name are changed independently
                        (a name a person checked or typed stays when the number changes; a name BEAR found
                        is looked up again for the new number). A second row of buttons gives the part's side on
                        the car (near side rear, near side front, off side rear, off side front), and a third
                        row gives Front and Rear on their own for parts with no side; clicking the picked one
                        again clears it. Answers can be changed; the last one counts.
  /sheet                ends the folder straight away (no wait for uploads, as /run has): bot.py prices its
                        parts with the /run steps and posts <folder name>.xlsx, the same spreadsheet a car
                        channel gets. Each part is priced with the number on its card (run_steps/run.py --s1,
                        so no photo is read twice), a 🚫 part as a part with no number, and the picked place
                        goes at the start of the part's name (run_steps/build_lines.py, locations.json).

A photo posted with no folder open, or while the folder is being priced, is deleted and the person is
told why. Text messages are left alone.

On a 🚫 card the photo itself goes to eBay's search-by-image (partid/photo_search.py, free) and the top 3
look-alike listings are shown on the card, to check by eye. The spreadsheet has the /run steps' own
answer for the part.

Storage, all under <storage>/part-id/:
  folders/<channel id>.json   the channel's open folder: name, car, who started it, and its state
                              (open, or pricing while /sheet runs). A priced folder moves to folders/done/.
  cards/<channel id>/<reply message id>.json  each photo's card, in its channel's own folder of cards: its
                              folder, the photo, the options, the answer (choice 1-3, "typed" or "none"; how:
                              default / picked / typed / none; by whom, when), the location, when the photo was
                              posted, the whole read. A card saved straight in cards/ (from when there was one
                              #part-id channel) still counts, and moves into its channel's folder when it changes.
  <message id>-<n>.<ext>      the photos; spend.jsonl, the readers' spend, apart from the runs.
The priced folder is a run like a car channel's, in <storage>/<channel>-<channel id>/<folder>-<time>/.

There are six #part-id channels, part-id-demo then part-id-1 to part-id-5 (setup_discord_server.py makes them),
all working the same, so several people can each have a folder open at once. part-id-demo is for showing BEAR
to someone or trying it out without filling the numbered ones; its folders run and are priced like any other. Each channel has its own open folder, its own
folder of cards and its own runs, so one channel's /sheet never holds another's parts. The old single #part-id
channel still counts: PART_ID_CHANNEL_ID, or else the channel named part-id (setup_discord_server.py renames
it part-id-1, keeping its messages and any open folder).
How a card looks is card_text() and Buttons below. The buttons keep working after a restart: the bot
registers Buttons() once (bot.py setup_hook) and each click finds its card file by the message id.
"""
import asyncio, json, logging, os, shutil, signal, sys, tempfile, time
from pathlib import Path, PurePath

import discord
import folders as fo
from rename_photos import is_image

log = logging.getLogger("bear-bot")
RUN = Path(__file__).resolve().parent.parent / "partid" / "find_part_number.py"
SEARCH = Path(__file__).resolve().parent.parent / "partid" / "photo_search.py"
NAME = Path(__file__).resolve().parent.parent / "partid" / "find_part_name.py"
OLD_CHANNEL = "part-id"        # the old single #part-id channel's name
DEMO = "part-id-demo"           # the demo channel, first in the list; it works the same as the others
FIRST = "part-id-1"            # the old single #part-id is renamed this, and PART_ID_CHANNEL_ID names it
CHANNELS = [DEMO] + [f"part-id-{n}" for n in range(1, 6)]   # the six #part-id channels, all working the same
HOW_MANY = 3                   # options shown (partid/find_part_number.py HOW_MANY)
READS = asyncio.Semaphore(4)   # photos read at once
SEARCHES = asyncio.Semaphore(2)   # eBay photo searches at once
NAMES = asyncio.Semaphore(3)   # part name lookups at once
SEARCHING = set()              # cards whose photo search is running now
NAMING = set()                 # cards whose name lookup is running now
READING = {}                   # folder id: photos of that folder being read now
TIMEOUT = 180                  # seconds before a read or a photo search is stopped
LOCATIONS = {"nsr": "near side rear", "nsf": "near side front", "osr": "off side rear", "osf": "off side front"}
FRONT_REAR = ("front", "rear")
NOTICE_SECONDS = 20            # how long the note on a deleted photo stays up
FOLDER = Path("part-id")       # set by setup()
ENV = lambda: dict(os.environ)   # noqa: E731  the photo search's environment (bot.py: run_env)


def setup(storage, env=None):
    """At the bot's start. A folder left being priced was cut off by a restart (its run card says so):
    it is open again, so /sheet can be typed again."""
    global FOLDER, ENV
    FOLDER = Path(storage) / "part-id"
    if env:
        ENV = env
    for path in (FOLDER / "folders").glob("*.json"):
        try:
            folder = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        if folder.get("state") == "pricing":
            save_folder({**folder, "state": "open"})


def is_partid(channel, channel_id):
    """One of the six #part-id channels (found by name), or the old single #part-id channel: channel_id is
    PART_ID_CHANNEL_ID (None: the old channel is the one named part-id)."""
    name = getattr(channel, "name", None)
    if name in CHANNELS:
        return True
    return channel.id == channel_id if channel_id else name == OLD_CHANNEL


# --- Folders -------------------------------------------------------------------------------------

def folder_path(channel_id):
    return FOLDER / "folders" / f"{channel_id}.json"


def open_folder(channel_id):
    """The channel's folder (open, or being priced), or None."""
    try:
        return json.loads(folder_path(channel_id).read_text())
    except (OSError, ValueError):
        return None


def save_folder(folder):
    path = folder_path(folder["channel"])
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(folder, indent=1, ensure_ascii=False))
    os.replace(tmp, path)


def start_folder(channel_id, name, car, user):
    """(the new folder, None), or (None, the folder already here) if there is one: one at a time, so no
    part can end up in the wrong folder."""
    now = open_folder(channel_id)
    if now:
        return None, now
    folder = {"id": f"{channel_id}-{int(time.time() * 1000)}", "channel": channel_id, "name": name, "car": car,
              "state": "open", "started": time.time(), "by": getattr(user, "mention", None),
              "by_name": str(user) if user else None}
    save_folder(folder)
    return folder, None


def set_state(channel_id, state):
    """open or pricing. None if the channel has no folder."""
    folder = open_folder(channel_id)
    if folder:
        save_folder({**folder, "state": state})
    return folder


def close_folder(channel_id):
    """Its sheet is posted: the folder moves to folders/done/ and the channel is free for the next."""
    folder = open_folder(channel_id)
    if folder is None:
        return
    done = FOLDER / "folders" / "done" / f"{folder['id']}.json"
    done.parent.mkdir(parents=True, exist_ok=True)
    os.replace(folder_path(channel_id), done)


async def reads_done(folder_id, limit=TIMEOUT + 30):
    """Wait until every photo of this folder posted so far has its card (a read stops after TIMEOUT)."""
    waited = 0
    while READING.get(folder_id) and waited < limit:
        await asyncio.sleep(1)
        waited += 1


def folder_cards(folder_id):
    """Every saved card of the folder, first posted first: the sheet's order, top to bottom. Only its own
    channel's cards are looked at (and any saved straight in cards/ from when there was one channel)."""
    cards = []
    cards_dir = FOLDER / "cards"
    for path in [*(cards_dir / channel_of_folder(folder_id)).glob("*.json"), *cards_dir.glob("*.json")]:
        try:
            card = json.loads(path.read_text())
        except (OSError, ValueError):
            log.warning("part-id card %s can't be read, left out of the sheet", path.name)
            continue
        if card.get("card") and card.get("folder") == folder_id:
            cards.append(card)
    return sorted(cards, key=posted)


def posted(card):
    """When the card's photo was posted, and its place on the message."""
    _, _, n = PurePath(card["photo"]).stem.partition("-")
    return card.get("posted") or 0, int(n or 1)


# --- Pricing a folder ----------------------------------------------------------------------------

def photo_read(card):
    """The /run steps' photo read (run_steps/read_photos.py's layout) for one card: the photo reader's
    description of the part, with the card's answer as the one number. A no-part-number card has no
    number, so the /run steps price it as a part with no number.
    The description is replaced by the card's part name when a person checked or typed it, or, on a
    no-part-number card, when null part ID found it. A name BEAR took from a number's own top eBay listing
    is never passed on: the /run steps check that number's listings against what the photo shows, and a
    name taken from those same listings would always agree with them."""
    raw = ((card.get("read") or {}).get("agent1") or {}).get("raw")
    try:
        read = json.loads(raw) if raw else {}
    except ValueError:
        read = {}
    read = {k: read[k] for k in ("has_any_text", "part_description", "item_count", "visual_features")
            if isinstance(read, dict) and k in read}
    if card.get("part_name") and (named_by_person(card) or (
            name_key(card) == "none" and card.get("name_source") in ("null_part_id", "null_part_id_fallback"))):
        read["part_description"] = card["part_name"]
    number = card.get("answer") if card.get("how") != "none" else None
    read["candidates"] = ([{"text": number, "role": "primary", "legibility": "clear", "alt_readings": [],
                            "card": card.get("how"),   # "default": nobody picked it, so it is never a kept number
                            "note": f"the answer on its #part-id card ({card.get('how')})"}] if number else [])
    return read


def side_code(card):
    """NSF, OSR, FRONT, REAR ... for the card's picked location on the car, or None."""
    names = {**{v: k.upper() for k, v in LOCATIONS.items()}, **{name: name.upper() for name in FRONT_REAR}}
    return names.get(card.get("location"))


def prepare_run(cards, run_dir):
    """The folder as a run, laid out as a car channel's: photos/001.jpg ... (in the cards' order),
    photos.tsv (each photo's Discord message), reads.json (each card's number, for run.py --s1) and
    results/locations.json (the places picked on the cards). Returns (photos, results, reads.json)."""
    run_dir = Path(run_dir)
    photos, results = run_dir / "photos", run_dir / "results"
    photos.mkdir(parents=True)
    results.mkdir()
    reads, places, rows = {}, {}, []
    for i, card in enumerate(cards, 1):
        name = fo.photo_name(i, card["photo"])
        shutil.copyfile(card["photo"], photos / name)
        reads[name] = photo_read(card)
        if side_code(card):
            places[name] = side_code(card)
        rows.append(f"{name}\t{card.get('photo_name') or ''}\t{card.get('message') or ''}\n")
    (run_dir / "photos.tsv").write_text("".join(rows))
    (run_dir / "reads.json").write_text(json.dumps(reads, indent=1, ensure_ascii=False))
    (results / "locations.json").write_text(json.dumps(places, indent=1))
    return photos, results, run_dir / "reads.json"


# --- The card ------------------------------------------------------------------------------------

def shown(text, n=80):
    """A reading or file name as it goes on the card: one line, no backticks (they would end the
    code style early) and cut to n characters, so three very long readings can't push the card past
    Discord's 2000 and lose the reply. The saved answer and the /sheet keep the whole text."""
    text = " ".join(str(text).replace("`", "'").split())
    return text if len(text) <= n else text[: n - 1] + "\N{HORIZONTAL ELLIPSIS}"


def card_text(card):
    lines = [f"**Part number** · `{shown(card['photo_name'])}` · scored by Jev"]
    for i, o in enumerate(card["options"], 1):
        lines.append(f"**{i}** `{shown(o['text'])}` · {o['score']:.0%}" + ("  ← most likely" if i == 1 else ""))
    if not card["options"]:
        lines.append("Agent 1 found no part number. If there is one, type it with ✏️.")
    lines.append("")
    if card.get("how") == "none":
        lines.append(f"Answer: 🚫 **No part number**, marked by {card['by']}" if card.get("by")
                     else "Answer: 🚫 **No part number** (Agent 1 found none)")
    elif card["answer"] is None:
        lines.append("Answer: none yet")
    elif card["how"] == "default":
        lines.append(f"Answer: **1** `{shown(card['answer'])}` (nobody has picked, so 1)")
    elif card["how"] == "picked":
        lines.append(f"Answer: **{card['choice']}** `{shown(card['answer'])}`, picked by {card['by']}")
    else:
        lines.append(f"Answer: ✏️ `{shown(card['answer'])}`, typed by {card['by']}")
    lines += name_lines(card)
    if card.get("how") == "none" and card.get("name_source") != "null_part_id":
        lines += matches_text(card)
    if card.get("location"):
        lines.append(f"Location: **{card['location']}**, picked by {card['location_by']}")
    else:
        lines.append("Location: none yet")
    return "\n".join(lines)


def _format_listing(listing):
    """One eBay listing formatted for a card: title link, price and eBay category."""
    title = discord.utils.escape_markdown(" ".join(str(listing.get("title") or "listing").split())[:80])
    title = title.replace("[", "(").replace("]", ")")
    url = listing.get("url") or ""
    parts = [f"[{title}](<{url}>)" if url else title]
    price = listing.get("sell_price") if listing.get("sell_price") is not None else listing.get("price")
    if price is not None and float(price) > 0:
        parts.append(f"£{float(price):.2f}")
    if listing.get("category"):
        parts.append(f"cat {listing['category']}")
    return " · ".join(parts)


def name_lines(card):
    """The part name, who verified or changed it, and its eBay / null part ID listing."""
    lines = []
    name = card.get("part_name")
    how = card.get("name_how")
    src = card.get("name_source")
    looking = card.get("name_looking")
    src_note = {"null_part_id": " (from null part ID)", "number": " (from eBay)",
                "null_part_id_fallback": " (null part ID not sure)"}.get(src, "")
    if looking and not name:
        lines.append("Part name: looking…")
    elif name:
        if how == "verified":
            lines.append(f"Part name: ✅ **{shown(name)}**{src_note}, verified by {card['name_by']}")
        elif how == "typed":
            lines.append(f"Part name: ✏️ **{shown(name)}**, changed by {card['name_by']}")
        else:
            lines.append(f"Part name: **{shown(name)}**{src_note} (not verified yet)")
    elif card.get("name_error"):
        lines.append("Part name: lookup failed")
    elif src == "null_part_id_fallback":
        lines.append("Part name: none (null part ID not sure)")
    else:
        lines.append("Part name: none yet")

    listing = card.get("name_listing")
    if how == "typed" and looking:
        lines.append("eBay lookup: looking…")
    elif how == "typed" and card.get("name_error"):
        lines.append("eBay lookup: failed")
    elif listing:
        prefix = "Null part ID" if src == "null_part_id" else "eBay"
        lines.append(f"{prefix}: {_format_listing(listing)}")
    elif how == "typed":
        lines.append("eBay lookup: no matching listing found")
    return lines


def matches_text(card):
    """The eBay photo search's look-alikes under a no-part-number answer."""
    found = card.get("matches")
    if found is None:
        return ["eBay photo search: failed" if card.get("matches_error")
                else "eBay photo search: looking…"]
    if not found:
        return ["eBay photo search: nothing similar found"]
    lines = ["eBay photo search, look-alikes to check by eye:"]
    for k, m in enumerate(found, 1):
        title = discord.utils.escape_markdown(" ".join(str(m.get("title") or "listing").split())[:80])
        title = title.replace("[", "(").replace("]", ")")
        lines.append(f"`{k}` [{title}](<{m['url']}>) · listed £{float(m.get('price') or 0):.2f}")
    return lines


class Buttons(discord.ui.View):
    """1, 2, 3 (as many as there are options), ✏️ Type your own and 🚫 No part number; the current answer's
    button is green.
    Under them the four side locations, Front / Rear on row 2, and ✅ Name OK / ✏️ Change name on row 3.
    Buttons() with no card has all of them, for registering after a restart."""

    def __init__(self, card=None):
        super().__init__(timeout=None)
        count = len(card["options"]) if card else HOW_MANY
        chosen = card and card["choice"]
        for i in range(1, count + 1):
            self.add_item(Pick(i, chosen == i))
        self.add_item(TypeOwn(chosen == "typed"))
        self.add_item(NoNumber(chosen == "none"))
        for key, name in LOCATIONS.items():
            self.add_item(Location(key, name, bool(card) and card.get("location") == name, row=1))
        for name in FRONT_REAR:
            self.add_item(Location(name, name, bool(card) and card.get("location") == name, row=2))
        self.add_item(VerifyName(bool(card) and card.get("name_how") == "verified"))
        self.add_item(ChangeName(bool(card) and card.get("name_how") == "typed"))


class Pick(discord.ui.Button):
    def __init__(self, i, chosen):
        super().__init__(label=str(i), custom_id=f"partid:pick:{i}", row=0,
                         style=discord.ButtonStyle.success if chosen else discord.ButtonStyle.secondary)
        self.i = i

    async def callback(self, inter):
        card = load(inter.message.id)
        if card is None or self.i > len(card["options"]):
            return await inter.response.send_message("This card isn't saved any more.", ephemeral=True)
        answer(card, self.i, card["options"][self.i - 1]["text"], "picked", inter.user)
        look_up = number_changed(card)
        await inter.response.edit_message(content=card_text(card), view=Buttons(card))
        await after_number_change(card, inter.message, look_up)


class TypeOwn(discord.ui.Button):
    def __init__(self, chosen):
        super().__init__(label="Type your own", emoji="\N{PENCIL}\N{VARIATION SELECTOR-16}", custom_id="partid:type", row=0,
                         style=discord.ButtonStyle.success if chosen else discord.ButtonStyle.primary)

    async def callback(self, inter):
        card = load(inter.message.id)
        if card is None:
            return await inter.response.send_message("This card isn't saved any more.", ephemeral=True)
        await inter.response.send_modal(TypeBox(card))


class TypeBox(discord.ui.Modal, title="Type the part number"):
    number = discord.ui.TextInput(label="Part number (leave blank for option 1)", required=False, max_length=60)

    def __init__(self, card):
        super().__init__()
        self.card_id = card["card"]
        if card["options"]:
            self.number.placeholder = card["options"][0]["text"]

    async def on_submit(self, inter):
        card = load(self.card_id)
        if card is None:
            return await inter.response.send_message("This card isn't saved any more.", ephemeral=True)
        typed = self.number.value.strip()
        if typed:
            answer(card, "typed", typed, "typed", inter.user)
        else:   # blank: back to the most likely (none found: back to no part number)
            default(card)
        look_up = number_changed(card)
        await inter.response.edit_message(content=card_text(card), view=Buttons(card))
        await after_number_change(card, inter.message, look_up)


class NoNumber(discord.ui.Button):
    def __init__(self, chosen):
        super().__init__(label="No part number", emoji="\N{NO ENTRY SIGN}", custom_id="partid:none", row=0,
                         style=discord.ButtonStyle.success if chosen else discord.ButtonStyle.secondary)

    async def callback(self, inter):
        card = load(inter.message.id)
        if card is None:
            return await inter.response.send_message("This card isn't saved any more.", ephemeral=True)
        if card.get("how") == "none" and card["options"]:   # 🚫 again: back to the most likely
            default(card)
        else:
            answer(card, "none", None, "none", inter.user)
        look_up = number_changed(card)
        await inter.response.edit_message(content=card_text(card), view=Buttons(card))
        await after_number_change(card, inter.message, look_up)


class VerifyName(discord.ui.Button):
    def __init__(self, verified):
        super().__init__(label="Name OK", emoji="\N{WHITE HEAVY CHECK MARK}", custom_id="partid:name:ok", row=3,
                         style=discord.ButtonStyle.success if verified else discord.ButtonStyle.secondary)

    async def callback(self, inter):
        card = load(inter.message.id)
        if card is None:
            return await inter.response.send_message("This card isn't saved any more.", ephemeral=True)
        if card.get("name_how") == "typed":
            return await inter.response.send_message(
                f"This name was typed by {card.get('name_by')}, so it already counts as checked. Change it with "
                "✏️ Change name, or leave that box blank to go back to the name BEAR found.", ephemeral=True)
        if not card.get("part_name"):
            return await inter.response.send_message(
                "No part name to verify yet — type one with ✏️ Change name.", ephemeral=True)
        look_up = False
        if card.get("name_how") == "verified":   # unticked: back to the name BEAR found for the card's number
            look_up = not use_found_name(card)
        else:
            card.update(name_how="verified", name_by=inter.user.mention,
                        name_by_name=str(inter.user), name_at=time.time())
        save(card)
        await inter.response.edit_message(content=card_text(card), view=Buttons(card))
        if look_up:
            await find_name(card["card"], inter.message)


class ChangeName(discord.ui.Button):
    def __init__(self, typed):
        super().__init__(label="Change name", emoji="\N{PENCIL}\N{VARIATION SELECTOR-16}",
                         custom_id="partid:name:edit", row=3,
                         style=discord.ButtonStyle.success if typed else discord.ButtonStyle.primary)

    async def callback(self, inter):
        card = load(inter.message.id)
        if card is None:
            return await inter.response.send_message("This card isn't saved any more.", ephemeral=True)
        await inter.response.send_modal(NameBox(card))


class NameBox(discord.ui.Modal, title="Change the part name"):
    part_name = discord.ui.TextInput(label="Part name (leave blank for automatic)", required=False, max_length=100)

    def __init__(self, card):
        super().__init__()
        self.card_id = card["card"]
        if card.get("part_name"):
            self.part_name.placeholder = card["part_name"][:100]

    async def on_submit(self, inter):
        card = load(self.card_id)
        if card is None:
            return await inter.response.send_message("This card isn't saved any more.", ephemeral=True)
        typed = " ".join(self.part_name.value.split())
        if typed:
            card.update(part_name=typed, name_source="typed", name_how="typed",
                        name_by=inter.user.mention, name_by_name=str(inter.user), name_at=time.time(),
                        name_listing=None, name_error=None, name_looking=True)
            save(card)
            await inter.response.edit_message(content=card_text(card), view=Buttons(card))
            await lookup_name(card["card"], inter.message, typed)
        else:   # blank: back to the name BEAR found for the card's number (looked up if not found yet)
            look_up = not use_found_name(card)
            save(card)
            await inter.response.edit_message(content=card_text(card), view=Buttons(card))
            if look_up:
                await find_name(card["card"], inter.message)


class Location(discord.ui.Button):
    def __init__(self, key, name, chosen, row=1):
        super().__init__(label=name.capitalize(), custom_id=f"partid:loc:{key}", row=row,
                         style=discord.ButtonStyle.success if chosen else discord.ButtonStyle.secondary)
        self.place = name

    async def callback(self, inter):
        card = load(inter.message.id)
        if card is None:
            return await inter.response.send_message("This card isn't saved any more.", ephemeral=True)
        if card.get("location") == self.place:   # the picked one again: back to none
            card.update(location=None, location_by=None)
        else:
            card.update(location=self.place, location_by=inter.user.mention)
        save(card)
        await inter.response.edit_message(content=card_text(card), view=Buttons(card))


def default(card):
    """Nobody's answer: option 1, or no part number if the photo reader found none."""
    if card["options"]:
        answer(card, 1, card["options"][0]["text"], "default", None)
    else:
        answer(card, "none", None, "none", None)


def answer(card, choice, text, how, user):
    card.update(choice=choice, answer=text, how=how, by=getattr(user, "mention", None),
                by_name=str(user) if user else None, at=time.time())
    save(card)


def channel_of_folder(folder_id):
    """The channel ID a folder belongs to, as text: a folder's ID is <channel id>-<when it was started>."""
    return str(folder_id).rsplit("-", 1)[0]


def card_path(card_id):
    """Where a card is saved: in its channel's folder of cards (a card's ID is its reply's message ID, never
    the same in two channels), or straight in cards/ for a card from when there was one #part-id channel."""
    cards_dir = FOLDER / "cards"
    return next(cards_dir.glob(f"*/{card_id}.json"), cards_dir / f"{card_id}.json")


def load(card_id):
    try:
        return json.loads(card_path(card_id).read_text())
    except (OSError, ValueError):
        return None


def save(card):
    """Into its channel's folder of cards. A card saved straight in cards/ moves there."""
    path = FOLDER / "cards" / channel_of_folder(card["folder"]) / f"{card['card']}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(card, indent=1, ensure_ascii=False))
    os.replace(tmp, path)
    (FOLDER / "cards" / f"{card['card']}.json").unlink(missing_ok=True)


# --- Reading a photo -----------------------------------------------------------------------------

async def handle(msg, env):
    """A message with files in #part-id. With a folder open, every photo on it is read and replied to with
    its own card as soon as it is done. With none open (or the folder being priced) the message is
    deleted, and a note that disappears after a while says why. Files that aren't images are left alone."""
    images = [a for a in msg.attachments if is_image(a)]
    if not images:
        return
    folder = open_folder(msg.channel.id)
    if not folder or folder.get("state") != "open":
        return await refuse(msg, folder)
    photos = [a for a in images if fo.is_photo(a)]
    READING[folder["id"]] = READING.get(folder["id"], 0) + len(photos)   # before any wait: /sheet waits for these
    unreadable = [a.filename for a in images if not fo.is_photo(a)]
    if unreadable:
        await safe(msg.reply(f"Can't read {', '.join(unreadable)}: send it as JPG, PNG or WEBP.",
                             mention_author=False))
    await asyncio.gather(*(one(msg, att, n, env, folder) for n, att in enumerate(photos, 1)))


async def refuse(msg, folder):
    """Delete a photo posted with no folder open (or while its folder is being priced), and say why."""
    who = getattr(msg.author, "mention", "")
    if folder:
        why = (f"{who} Folder **{shown(folder['name'])}** is being priced, so your photo was removed. "
               "Wait for its sheet, start the next folder with **/newfolder**, then post the photo again.")
    else:
        why = (f"{who} No folder is open here, so your photo was removed. Start one with **/newfolder** "
               "(the folder's name and the car), then post the part photos.")
    await safe(msg.channel.send(why, delete_after=NOTICE_SECONDS))
    await safe(msg.delete())


async def one(msg, att, n, env, folder):
    reply = None
    try:
        FOLDER.mkdir(parents=True, exist_ok=True)
        path = FOLDER / f"{msg.id}-{n}{PurePath(att.filename).suffix.lower()}"
        try:
            await att.save(path)
            async with READS:
                out = await script(RUN, [path, folder["car"]], {**env, "BEAR_SPEND_LEDGER": str(FOLDER / "spend.jsonl")})
            options = out["options"][:HOW_MANY]
            card = {"card": None, "folder": folder["id"], "car": folder["car"], "photo": str(path),
                    "photo_name": att.filename, "message": msg.jump_url,
                    "posted": msg.created_at.timestamp(), "location": None, "location_by": None,
                    "options": options, "choice": 1 if options else "none", "answer": options[0]["text"] if options else None,
                    "how": "default" if options else "none", "by": None, "by_name": None, "at": time.time(),
                    "part_name": None, "name_source": None, "name_how": None, "name_by": None,
                    "name_by_name": None, "name_at": None, "name_listing": None, "name_error": None,
                    "name_looking": True, "name_found": {},
                    "matches": None, "matches_error": None, "read": out}
            reply = await msg.reply(card_text(card), view=Buttons(card), mention_author=False)
            card["card"] = reply.id
            save(card)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.warning("part-id read failed for %s: %s", att.filename, e)
            await safe(msg.reply(f"**Part number** · `{att.filename}` failed, send the photo again:\n"
                                 f"```\n{str(e)[-1500:]}\n```", mention_author=False))
            return
    finally:
        READING[folder["id"]] -= 1
        if READING[folder["id"]] <= 0:
            del READING[folder["id"]]
    # The card is saved, so the photo no longer counts as being read: /sheet doesn't wait for its name,
    # and uses the photo reader's description if the name isn't found by then.
    await find_name(card["card"], reply, env)


def name_key(card):
    """What the card's name is found for: "none" for a part with no number, else "number:<its number>"."""
    if card.get("how") == "none" or not card.get("answer"):
        return "none"
    return f"number:{card['answer']}"


def named_by_person(card):
    """True when a person checked (✅ Name OK) or typed (✏️ Change name) the card's part name."""
    return card.get("name_how") in ("verified", "typed")


def use_found_name(card):
    """Put the name BEAR found for the card's number (or for no number) on the card, so a name found for
    another number is never left showing. Each number's name is kept on the card (name_found), so going
    back to a number costs nothing. Returns False when it hasn't been found yet: the name is left empty
    and shown as being looked up."""
    found = (card.get("name_found") or {}).get(name_key(card))
    name = (found or {}).get("part_name")
    card.update(part_name=name, name_source=(found or {}).get("name_source"),
                name_how="auto" if name else None, name_by=None, name_by_name=None, name_at=time.time(),
                name_listing=(found or {}).get("name_listing"), name_error=None, name_looking=not found)
    return bool(found)


def number_changed(card):
    """After the card's number changes (picked, typed or 🚫): a name a person checked or typed stays; any
    other name is swapped for the one found for the new number. Saves the card. Returns True when that
    name still has to be looked up."""
    if named_by_person(card):
        return False
    look_up = not use_found_name(card)
    save(card)
    return look_up


async def after_number_change(card, message, look_up, env=None):
    """Looks the name up for the card's new number when needed; a no-part-number card also gets its eBay
    look-alikes, unless null part ID is sure what the part is."""
    if look_up:
        await find_name(card["card"], message, env)
    elif card.get("how") == "none":
        await find_matches(card["card"], message, env)


def _read_dict(card):
    """The photo reader's raw JSON dict for passing to partid/find_part_name.py."""
    raw = ((card.get("read") or {}).get("agent1") or {}).get("raw")
    try:
        d = json.loads(raw) if raw else {}
    except ValueError:
        return {}
    return d if isinstance(d, dict) else {}


async def _name_for(card, key, run_env):
    """partid/find_part_name.py on the card's photo: by its number, or by null part ID for no number.
    Returns (its answer, None), or (None, the error) when it failed or was stopped after TIMEOUT."""
    tmp_read = None
    try:
        fd, tmp_read = tempfile.mkstemp(prefix="partid-read-", suffix=".json")
        with os.fdopen(fd, "w") as f:
            json.dump(_read_dict(card), f)
        if key == "none":
            args = ["null", card["photo"], card.get("car") or "", tmp_read]
        else:
            args = ["number", card["photo"], card.get("car") or "", card["answer"], tmp_read]
        async with NAMES:
            return await script(NAME, args, run_env), None
    except asyncio.CancelledError:
        raise
    except Exception as e:
        log.warning("part-id name lookup failed for %s: %s", card.get("photo_name"), e)
        return None, str(e)[-300:]
    finally:
        if tmp_read:
            try:
                os.unlink(tmp_read)
            except OSError:
                pass


async def find_name(card_id, message, env=None):
    """Find the part's name for the card's number (from the number's eBay listings) or, for a part with no
    number, from null part ID. A name a person checked or typed is never replaced. If the number changes
    while the name is looked up, it is looked up again for the new number (up to 3 times in all), so the
    card never shows a name found for a number it no longer has. Redraws the card."""
    card = load(card_id)
    if card is None or card_id in NAMING:
        return   # the lookup already running sees a changed number when it ends, and looks again
    NAMING.add(card_id)
    run_env = {**(env or ENV()), "BEAR_SPEND_LEDGER": str(FOLDER / "spend.jsonl")}
    try:
        key, tries = name_key(card), 0
        while True:
            out, error = await _name_for(card, key, run_env)
            tries += 1
            card = load(card_id) or card   # buttons may have been clicked while the name was looked up
            if out is not None and not out.get("error"):
                card["name_found"] = {**(card.get("name_found") or {}), key: {
                    "part_name": out.get("name"), "name_source": out.get("source"),
                    "name_listing": out.get("listing")}}
            if key == "none" and out is not None and out.get("fallback_matches") is not None:
                card.update(matches=out["fallback_matches"], matches_error=None, matches_at=time.time())
            now = name_key(card)
            if now == key or now in (card.get("name_found") or {}) or tries >= 3:
                break
            key = now
        if not named_by_person(card) and not use_found_name(card) and name_key(card) == key:
            # Not found: the lookup failed or answered with an error. Shown on the card; tried again next time.
            got = out or {}
            card.update(part_name=got.get("name"), name_source=got.get("source"),
                        name_how="auto" if got.get("name") else None, name_listing=got.get("listing"),
                        name_error=got.get("error") or error)
        card["name_looking"] = False
        save(card)
    finally:
        NAMING.discard(card_id)
    if message is not None:
        await safe(message.edit(content=card_text(card), view=Buttons(card)))
    if card.get("how") == "none" and card.get("matches") is None:
        await find_matches(card_id, message, env)


async def lookup_name(card_id, message, typed_name, env=None):
    """Look up a user-changed part name on eBay UK with the folder's car and redraw the card."""
    card = load(card_id)
    if card is None:
        return
    run_env = {**(env or ENV()), "BEAR_SPEND_LEDGER": str(FOLDER / "spend.jsonl")}
    listing, error = None, None
    try:
        async with NAMES:
            out = await script(NAME, ["lookup", card.get("car") or "", typed_name], run_env)
        listing, error = out.get("listing"), out.get("error")
    except asyncio.CancelledError:
        raise
    except Exception as e:
        log.warning("part-id typed name lookup failed for %s: %s", card.get("photo_name"), e)
        error = str(e)[-300:]
    card = load(card_id) or card
    if card.get("name_how") == "typed" and card.get("part_name") == typed_name:
        card.update(name_listing=listing, name_error=error, name_looking=False)
        save(card)
        if message is not None:
            await safe(message.edit(content=card_text(card), view=Buttons(card)))


async def find_matches(card_id, message, env=None):
    """eBay photo search for a card marked no part number: once per card (a failed search is tried again
    when the card is marked again), and not at all when null part ID is sure what the part is. The look-alikes are saved on the card and the card's message (if given) is redrawn."""
    card = load(card_id)
    if (card is None or card.get("matches") is not None or card_id in SEARCHING
            or card.get("name_source") == "null_part_id"):   # null part ID is sure: no look-alikes needed
        return
    SEARCHING.add(card_id)
    try:
        try:
            async with SEARCHES:
                found, error = (await script(SEARCH, [card["photo"]], env or ENV()))["matches"], None
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.warning("part-id photo search failed for %s: %s", card.get("photo_name"), e)
            found, error = None, str(e)[-300:]
        card = load(card_id) or card   # the answer may have changed while eBay was searched
        card.update(matches=found, matches_error=error, matches_at=time.time())
        save(card)
    finally:
        SEARCHING.discard(card_id)
    if message is not None and card.get("how") == "none" and card.get("name_source") != "null_part_id":
        await safe(message.edit(content=card_text(card), view=Buttons(card)))


async def script(run, args, env):
    """partid/find_part_number.py (or photo_search.py) on one photo as its own process (so it can always be
    stopped): its JSON."""
    proc = await asyncio.create_subprocess_exec(
        sys.executable, str(run), *map(str, args), stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, env=env, start_new_session=True)
    try:
        out, err = await asyncio.wait_for(proc.communicate(), TIMEOUT)
    except (asyncio.TimeoutError, asyncio.CancelledError) as e:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        await proc.wait()
        if isinstance(e, asyncio.CancelledError):
            raise
        raise RuntimeError(f"no answer after {TIMEOUT} s, stopped") from None
    if proc.returncode != 0:
        raise RuntimeError(err.decode(errors="replace").strip() or f"exit code {proc.returncode}")
    return json.loads(out)


async def safe(post):
    try:
        return await post
    except Exception:
        log.exception("can't reply in #part-id")
