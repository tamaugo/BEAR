#!/usr/bin/env python3
"""Offline checks of #part-id (no Discord, no network, no credits). Needs discord.py (the server's
.venv has it). #part-id works in folders: /newfolder with the folder's name and car, then part photos,
then /sheet. A photo with no folder open (or while the folder is priced) is deleted with a note. Each
photo goes through the real bot and the real partid/read_numbers.py in test mode, given the folder's car:
the card with Jev's top 3 and their scores, the answer 1 until someone picks, the 1/2/3 buttons,
✏️ Type your own (typed and blank), 🚫 No part number and its eBay photo search on the card, the
location buttons, the buttons after a restart, other channels, text, HEIC and failures. /sheet waits for
photos still being read, lays the folder out as a run (photos 001.jpg ..., each card's number in
reads.json, the places in locations.json), runs BEAR in test mode with --s1, posts <folder name>.xlsx
and closes the folder; a failed run leaves it open. Then Jev doing the scoring (its order, not the
photo reader's; a Jev failure fails the read) with the Decisions call faked.

usage: .venv/bin/python tests/test_partid_offline.py
"""
import asyncio, json, logging, os, sys, tempfile
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace as NS

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="bear-partid-test-"))
os.environ.update({"DISCORD_GUILD_ID": "1", "ERROR_CHANNEL_ID": "99", "BEAR_STORAGE": str(TMP), "BEAR_SIM": "ok"})
for k in ("CARS_CATEGORY_ID", "PART_ID_CHANNEL_ID"):
    os.environ.pop(k, None)
sys.path.insert(0, str(ROOT / "run_steps"))
import jev_client  # noqa: E402
jev_client.ENV_FILE = TMP / "no.env"
sys.path.insert(0, str(ROOT / "discordbot"))
sys.path.insert(0, str(ROOT / "partid"))
import bot as B  # noqa: E402
import partid_channel as P  # noqa: E402
import read_numbers as A  # noqa: E402
import score_readings as J  # noqa: E402
import find_part_number as R  # noqa: E402
import find_part_name as N  # noqa: E402
import photo_search as S  # noqa: E402
import start_bear as SB  # noqa: E402
from PIL import Image  # noqa: E402

logging.disable(logging.CRITICAL)
P.setup(TMP)
fails = []


def check(what, got, want):
    if got != want:
        fails.append(f"{what}: got {got!r}, want {want!r}")


def agents_map_matches_code():
    """AGENTS.md is what the next change copies. The #part-id row has to name every channel
    this code has, and the note about a new test file has to name the test that checks setup.sh."""
    text = (ROOT / "AGENTS.md").read_text()
    missing = [n for n in P.CHANNELS if n not in text]
    if missing:
        fails.append("AGENTS.md's #part-id map does not name " + ", ".join(missing)
                     + ". List every name in partid_channel.CHANNELS. "
                     "The row still said five after part-id-demo was added")
    if "five #part-id" in text:
        fails.append("AGENTS.md still says five #part-id channels. "
                     "List every name in partid_channel.CHANNELS")
    if "test_repo_offline.py` fails until" in text:
        fails.append("AGENTS.md says tests/test_repo_offline.py fails when a test is missing from "
                     "setup.sh. The check is in tests/test_discord_offline.py")
    if "test_discord_offline.py` fails until" not in text:
        fails.append("AGENTS.md must say tests/test_discord_offline.py fails until a new test file "
                     "is listed in discordbot/deploy/setup.sh")


class Att:
    def __init__(self, filename):
        self.filename, self.content_type = filename, None

    async def save(self, path):
        Image.new("RGB", (64, 48), "white").save(path, "JPEG")


def message(channel, files=(), mid=500):
    replies = []

    async def reply(content=None, file=None, view=None, mention_author=True):
        r = NS(id=mid * 10 + len(replies), content=content, view=view, edits=0)

        async def edit(content=None, view=None):
            r.content, r.view, r.edits = content, view, r.edits + 1
        r.edit = edit
        replies.append(r)
        return r
    m = NS(id=mid, author=NS(bot=False, mention="<@Sam>"), guild=NS(id=1), channel=channel, type=None,
           created_at=datetime.now(timezone.utc), jump_url=f"https://discord.com/channels/1/5/{mid}",
           attachments=[Att(f) for f in files], reply=reply, deleted=False)

    async def delete():
        m.deleted = True
    m.delete = delete
    return m, replies


class Channel:
    """A fake #part-id (or car) channel: what the bot sends in it (the run card, notes), edits included."""

    def __init__(self, cid, name="part-id"):
        self.id, self.name, self.category_id, self.sent = cid, name, None, []

    async def send(self, content=None, embeds=None, file=None, delete_after=None, view=None, **kw):
        post = {"content": content, "embeds": embeds, "file": file, "delete_after": delete_after}
        self.sent.append(post)

        async def edit(content=None, embeds=None, attachments=None, view=False):
            post.update(content=content, embeds=embeds, file=(attachments or [post["file"]])[0])
        return NS(id=len(self.sent), edit=edit)

    def text(self, k=-1):
        post = self.sent[k]
        return "\n".join([post["content"] or ""] + [f"{e.title or ''}\n{e.description or ''}" for e in post["embeds"] or []])


class Command:
    """A slash command typed in a channel: its replies (private or not)."""

    def __init__(self, channel, user="Sam"):
        self.channel, self.user, self.said = channel, User(user), []
        self.response = NS(send_message=self.say, defer=self.defer, send_modal=self.box)
        self.modal = None
        self.followup = NS(send=self.say)

    async def say(self, content=None, embeds=None, ephemeral=False, **kw):
        self.said.append((content, embeds, ephemeral))

    async def defer(self, **kw):
        pass

    async def box(self, modal):
        self.modal = modal


class User:
    def __init__(self, name):
        self.name, self.mention = name, f"<@{name}>"

    def __str__(self):
        return self.name


class Inter:
    """A click on a card (message = the card's reply). Records the edit, modal or private reply."""

    def __init__(self, card_msg, user="Sam"):
        self.message, self.user = card_msg, User(user)
        self.edited, self.modal, self.private = None, None, None
        self.response = NS(edit_message=self.edit, send_modal=self.send_modal, send_message=self.send_message)

    async def edit(self, content=None, view=None):
        self.edited = content
        self.message.content, self.message.view = content, view

    async def send_modal(self, modal):
        self.modal = modal

    async def send_message(self, content=None, ephemeral=False):
        self.private = content


def button(view, custom_id):
    return next((b for b in view.children if b.custom_id == custom_id), None)


LOC = ["partid:loc:nsr", "partid:loc:nsf", "partid:loc:osr", "partid:loc:osf",
       "partid:loc:front", "partid:loc:rear"]   # 4 side buttons (row 1) + Front/Rear apart (row 2)
NAME_BTNS = ["partid:name:ok", "partid:name:edit"]   # ✅ Name OK + ✏️ Change name (row 3)


def styles(view):
    """The number buttons' colours (the location and name buttons are checked on their own)."""
    return [b.style.name for b in view.children if not b.custom_id.startswith(("partid:loc:", "partid:name:"))]


CAR = "HONDA CR-V MK3 2008 2.2 DIESEL"


async def main():
    part_id, car, errors = Channel(5), Channel(6, "car-x"), Channel(99, "bear-errors")
    B.STORAGE = TMP

    async def error_channel():
        return errors
    B.bot.error_channel = error_channel

    # No folder open: a photo is deleted with a note that goes away, and /sheet says how to start.
    m, replies = message(part_id, ["early.jpg"], 400)
    await B.bot.on_message(m)
    check("no folder: photo deleted", (m.deleted, replies), (True, []))
    check("no folder: note says why", ("No folder is open here" in part_id.sent[-1]["content"],
                                       part_id.sent[-1]["delete_after"]), (True, P.NOTICE_SECONDS))
    i = Command(part_id)
    await B.sheet.callback(i)
    check("/sheet with no folder", i.said[0][0], B.discord_posts.reply("sheet_no_folder"))
    m, _ = message(part_id, ["notes.pdf"], 401)
    await B.bot.on_message(m)
    check("not an image: left alone", m.deleted, False)

    # /newfolder in #part-id: the car is typed in; one folder open at a time. In a car channel the car
    # is the topic, so typing one there is refused.
    # No car typed (Discord hides the car field, so it all lands in the name): a box asks for the name
    # and the car, the name filled in with what was typed. A blank car there is still refused.
    i = Command(part_id)
    await B.newfolder.callback(i, "Q1 HONDA CR-V", None)
    check("no car: the box opens", (isinstance(i.modal, B.FolderBox), i.modal.name.default, i.said, P.open_folder(5)),
          (True, "Q1 HONDA CR-V", [], None))
    i.modal.name._value, i.modal.car._value = "Q0", "   "
    await i.modal.on_submit(i)
    check("box with no car: not started", (i.said[0][0], P.open_folder(5)), (B.discord_posts.reply("partid_no_car", name="Q0"), None))
    i = Command(part_id)
    await B.newfolder.callback(i, "Q0", None)
    i.modal.name._value, i.modal.car._value = "Q0", "HONDA CR-V MK3 2008 2.2 DIESEL"
    await i.modal.on_submit(i)
    check("box: folder started", (P.open_folder(5)["name"], P.open_folder(5)["car"]), ("Q0", "HONDA CR-V MK3 2008 2.2 DIESEL"))
    P.close_folder(5)
    i = Command(part_id)
    await B.newfolder.callback(i, "  ", CAR)
    check("empty name refused", i.said[0][0], B.discord_posts.reply("name_empty"))
    i = Command(part_id)
    await B.newfolder.callback(i, "Q1 / front", "  honda  CR-V MK3 2008 2.2 DIESEL ")
    check("folder card", (i.said[0][0], i.said[0][2]), ("\N{FILE FOLDER} Folder **Q1 / front**", False))
    check("folder card shows the car", "**honda CR-V MK3 2008 2.2 DIESEL**" in i.said[0][1][0].description, True)
    folder = P.open_folder(5)
    check("folder saved", (folder["name"], folder["car"], folder["state"], folder["by_name"]),
          ("Q1 / front", "honda CR-V MK3 2008 2.2 DIESEL", "open", "Sam"))
    i = Command(part_id)
    await B.newfolder.callback(i, "Q2", CAR)
    check("second folder refused", i.said[0][0], B.discord_posts.reply("partid_open", folder="Q1 / front"))
    i = Command(car)
    await B.newfolder.callback(i, "Q3", CAR)
    check("car typed in a car channel", i.said[0][0], B.discord_posts.reply("car_from_topic"))
    check("replies that send people to #part-id name the six channels",
          [all(f"#{n}" in B.discord_posts.reply(k) for n in (P.CHANNELS[0], P.CHANNELS[-1]))
           for k in ("car_from_topic", "sheet_where")], [True, True])
    i = Command(Channel(8))
    await B.newfolder.callback(i, "Q9", "2008 HONDA")
    check("car not starting with the make", i.said[-1][0], B.discord_posts.reply("car_order", first="2008"))

    # A photo in the folder: one card, 3 options most likely first, answer 1 until someone picks.
    m, replies = message(part_id, ["IMG_1.jpg"])
    await B.bot.on_message(m)
    check("one card", len(replies), 1)
    card_msg = replies[0]
    # test mode's made-up Jev scores reverse the photo reader's order, so this order can only be Jev's
    for i, (text, pc) in enumerate([("39R293-1200", 46), ("97420-3Z0O0", 31), ("97420-3Z000", 23)], 1):
        check(f"option {i}", f"**{i}** `{text}` · {pc}%" in card_msg.content, True)
    check("says Jev", "scored by Jev" in card_msg.content, True)
    check("default answer", "Answer: **1** `39R293-1200` (nobody has picked, so 1)" in card_msg.content, True)
    check("buttons", [b.custom_id for b in card_msg.view.children],
          ["partid:pick:1", "partid:pick:2", "partid:pick:3", "partid:type", "partid:none", *LOC, *NAME_BTNS])
    check("name buttons on row 3", [button(card_msg.view, cid).row for cid in NAME_BTNS], [3, 3])
    check("1 is green", styles(card_msg.view), ["success", "secondary", "secondary", "primary", "secondary"])
    saved = json.loads((TMP / "part-id" / "cards" / "5" / f"{card_msg.id}.json").read_text())   # its channel's cards
    check("saved default", (saved["choice"], saved["answer"], saved["how"]), (1, "39R293-1200", "default"))
    check("numbered card got a name", (saved["part_name"], saved["name_source"], saved["name_how"]),
          ("Rear Wiper Motor", "number", "auto"))
    check("card shows the found name", "Part name: **Rear Wiper Motor** (from eBay) (not verified yet)" in card_msg.content, True)
    check("card is in the folder", (saved["folder"], saved["car"]), (folder["id"], folder["car"]))
    check("raw read kept", saved["read"]["agent1"]["raw"], A.SIM_RAW)
    check("Jev's scores kept", saved["read"]["jev"]["method"], "jev (test mode)")

    # Pick 2, then 3: the last pick counts.
    i = Inter(card_msg)
    await button(card_msg.view, "partid:pick:2").callback(i)
    check("picked 2", "Answer: **2** `97420-3Z0O0`, picked by <@Sam>" in (i.edited or ""), True)
    check("2 is green", styles(card_msg.view), ["secondary", "success", "secondary", "primary", "secondary"])
    i = Inter(card_msg, "Ali")
    await button(card_msg.view, "partid:pick:3").callback(i)
    saved = P.load(card_msg.id)
    check("picked 3", (saved["choice"], saved["answer"], saved["how"], saved["by_name"]),
          (3, "97420-3Z000", "picked", "Ali"))

    # ✏️ Type your own: the box, a typed number, then a blank box goes back to 1.
    i = Inter(card_msg)
    await button(card_msg.view, "partid:type").callback(i)
    check("box opened", isinstance(i.modal, P.TypeBox), True)
    check("box hint is option 1", i.modal.number.placeholder, "39R293-1200")
    i.modal.number._value = "  97420-3Z010  "
    await i.modal.on_submit(i)
    saved = P.load(card_msg.id)
    check("typed", (saved["choice"], saved["answer"], saved["how"]), ("typed", "97420-3Z010", "typed"))
    check("typed shown", "Answer: ✏️ `97420-3Z010`, typed by <@Sam>" in (i.edited or ""), True)
    check("type is green", styles(card_msg.view), ["secondary", "secondary", "secondary", "success", "secondary"])
    i = Inter(card_msg)
    await button(card_msg.view, "partid:type").callback(i)
    i.modal.number._value = "   "
    await i.modal.on_submit(i)
    saved = P.load(card_msg.id)
    check("blank = 1", (saved["choice"], saved["answer"], saved["how"]), (1, "39R293-1200", "default"))

    # After a restart: the registered Buttons() find the card by its message id.
    i = Inter(NS(id=card_msg.id, content=None, view=None))
    await button(P.Buttons(), "partid:pick:2").callback(i)
    check("after restart", P.load(card_msg.id)["choice"], 2)
    i = Inter(NS(id=12345, content=None, view=None))
    await button(P.Buttons(), "partid:pick:1").callback(i)
    check("unknown card", i.private, "This card isn't saved any more.")

    # Location: side buttons (row 1) and Front/Rear on their own row (row 2); one location per card,
    # clicking the picked one again clears it, and Front/Rear work after a restart too.
    check("side buttons on row 1", [button(card_msg.view, cid).row for cid in LOC[:4]], [1, 1, 1, 1])
    check("front and rear on row 2", [button(card_msg.view, cid).row for cid in LOC[4:]], [2, 2])
    i = Inter(card_msg)
    await button(card_msg.view, "partid:loc:nsf").callback(i)
    check("location picked", (P.load(card_msg.id)["location"], "Location: **near side front**, picked by <@Sam>" in i.edited),
          ("near side front", True))
    i = Inter(card_msg)
    await button(card_msg.view, "partid:loc:front").callback(i)
    check("front replaces side", (P.load(card_msg.id)["location"], "Location: **front**, picked by <@Sam>" in i.edited,
                                  button(card_msg.view, "partid:loc:front").style.name,
                                  button(card_msg.view, "partid:loc:nsf").style.name),
          ("front", True, "success", "secondary"))
    await button(card_msg.view, "partid:loc:front").callback(Inter(card_msg))
    check("front again clears it", P.load(card_msg.id)["location"], None)
    await button(P.Buttons(), "partid:loc:rear").callback(Inter(NS(id=card_msg.id, content=None, view=None)))
    check("rear after restart", P.load(card_msg.id)["location"], "rear")
    await button(card_msg.view, "partid:loc:osr").callback(Inter(card_msg))
    check("side replaces rear", P.load(card_msg.id)["location"], "off side rear")

    # 🚫 No part number with BEAR_PARTID_NULL_PART_ID=off: eBay's photo search on the same photo, shown on the card.
    os.environ["BEAR_PARTID_NULL_PART_ID"] = "off"
    i = Inter(card_msg, "Jo")
    await button(card_msg.view, "partid:none").callback(i)
    saved = P.load(card_msg.id)
    check("no number saved", (saved["choice"], saved["answer"], saved["how"], saved["by_name"]), ("none", None, "none", "Jo"))
    check("no number shown", "Answer: 🚫 **No part number**, marked by <@Jo>" in (i.edited or ""), True)
    check("search shown as looking first", "eBay photo search: looking…" in (i.edited or ""), True)
    check("photo searched", [m["title"] for m in saved["matches"]], [m["title"] for m in S.SIM])
    check("card redrawn with the look-alikes", ("`1` [(test mode) made-up look-alike listing 1](<https://www.ebay.co.uk/itm/100000000001>)"
                                               " · listed £14.99") in card_msg.content, True)
    check("no number is green", styles(card_msg.view), ["secondary", "secondary", "secondary", "primary", "success"])
    # 🚫 again: back to option 1, and the look-alikes are kept (not searched twice)
    i = Inter(card_msg)
    await button(card_msg.view, "partid:none").callback(i)
    saved = P.load(card_msg.id)
    check("🚫 again = 1", (saved["choice"], saved["answer"], saved["how"]), (1, "39R293-1200", "default"))
    check("look-alikes not on a numbered card", "eBay photo search" in (i.edited or ""), False)
    searched, P.SEARCH = P.SEARCH, TMP / "must-not-run.py"
    await button(card_msg.view, "partid:none").callback(Inter(card_msg))
    check("searched once per card", P.load(card_msg.id)["matches_error"], None)
    P.SEARCH = searched
    await button(card_msg.view, "partid:pick:2").callback(Inter(card_msg))
    check("a pick replaces no number", P.load(card_msg.id)["how"], "picked")

    # The photo reader finds no number (with BEAR_PARTID_NULL_PART_ID=off): the card starts as no part number
    # and is searched by its photo at once. The reader is given the folder's car.
    fake = TMP / "no_number_read.py"
    fake.write_text('import json, sys; print(json.dumps({"options": [], "readings": [], "cost": 0, "car": sys.argv[2]}))')
    real, P.RUN = P.RUN, fake
    m, replies = message(part_id, ["blank.jpg"], 505)
    await B.bot.on_message(m)
    P.RUN = real
    blank = P.load(replies[0].id)
    check("the reader is given the car", blank["read"]["car"], folder["car"])
    check("none found = no part number", (blank["choice"], blank["answer"], blank["how"], blank["by"]), ("none", None, "none", None))
    check("none found shown", "Answer: 🚫 **No part number** (Agent 1 found none)" in replies[0].content, True)
    check("none found searched at once", len(blank["matches"]), 3)
    check("none found buttons", [b.custom_id for b in replies[0].view.children][:2], ["partid:type", "partid:none"])
    # Pick Rear on the no-number card too so /sheet checks both a side and Front/Rear in locations.json.
    await button(replies[0].view, "partid:loc:rear").callback(Inter(replies[0]))
    check("rear picked on blank card", P.load(replies[0].id)["location"], "rear")
    i = Inter(replies[0])
    await button(replies[0].view, "partid:type").callback(i)
    i.modal.number._value = ""
    await i.modal.on_submit(i)
    check("blank box with no options = no part number", P.load(replies[0].id)["how"], "none")

    # The photo search failing says so on the card.
    searched, P.SEARCH, P.RUN = P.SEARCH, TMP / "missing-search.py", fake
    m, replies = message(part_id, ["shiny.jpg"], 506)
    await B.bot.on_message(m)
    P.RUN = real
    failed = P.load(replies[0].id)
    check("search failed kept", (failed["matches"], bool(failed["matches_error"])), (None, True))
    check("search failed shown", "eBay photo search: failed" in replies[0].content, True)
    P.SEARCH = searched
    os.environ.pop("BEAR_PARTID_NULL_PART_ID", None)

    # No number found: only ✏️, no answer yet.
    empty = {"card": 1, "photo_name": "x.jpg", "options": [], "choice": None, "answer": None, "how": "default"}
    check("no number text", "Agent 1 found no part number" in P.card_text(empty) and "Answer: none yet" in P.card_text(empty), True)
    check("no number buttons", [b.custom_id for b in P.Buttons(empty).children], ["partid:type", "partid:none", *LOC, *NAME_BTNS])

    # Very long readings and backticks can't push the card past Discord's 2000 characters or break
    # its layout; the saved answer keeps the whole text.
    long = {"card": 2, "photo_name": "x.jpg", "choice": 1, "answer": "A`B" + "9" * 900, "how": "default",
            "options": [{"text": "A`B" + "9" * 900, "score": 0.5}] * 3}
    check("long readings fit a message", len(P.card_text(long)) < 2000 and "`A'B9" in P.card_text(long), True)
    check("short readings shown whole", P.shown("97420-3Z000"), "97420-3Z000")

    # Two photos and a HEIC in one message: a card each, and HEIC is refused.
    m, replies = message(part_id, ["a.jpg", "b.png", "c.heic", "notes.pdf"], 501)
    await B.bot.on_message(m)
    check("two cards + HEIC note", len(replies), 3)
    check("HEIC refused", any("Can't read c.heic" in (r.content or "") for r in replies), True)

    # Other channels and text-only messages are not read; PART_ID_CHANNEL_ID wins over the name.
    m, replies = message(car, ["x.jpg"], 502)
    await B.bot.on_message(m)
    check("other channel ignored", (replies, m.deleted), ([], False))
    m, replies = message(part_id, [], 503)
    await B.bot.on_message(m)
    check("text ignored", (replies, m.deleted), ([], False))
    check("by id", P.is_partid(car, 6), True)
    check("by id, name not enough", P.is_partid(part_id, 6), False)
    B.CARS_CATEGORY_ID = 555
    m, _ = message(part_id, [], 509)
    walls = []
    m.reply = lambda **kw: walls.append(kw)
    await B.bot.on_message(m)
    check("no brick wall in #part-id", walls, [])
    B.CARS_CATEGORY_ID = None

    # A failed read says so.
    real, P.RUN = P.RUN, TMP / "missing.py"
    m, replies = message(part_id, ["y.jpg"], 504)
    await B.bot.on_message(m)
    check("failure replied", "failed, send the photo again" in (replies[0].content if replies else ""), True)
    P.RUN = real
    check("no reads left waiting", P.READING, {})

    # /sheet: BEAR prices the folder with the numbers on its cards (test mode's run), at once, and posts
    # <folder name>.xlsx; the folder is closed. A photo still being read is waited for.
    argv = TMP / "argv.json"
    wrapper = TMP / "fake_run_wrapper.py"
    wrapper.write_text(f"import json, runpy, sys\nopen({str(argv)!r}, 'w').write(json.dumps(sys.argv))\n"
                       f"sys.path.insert(0, {str(ROOT / 'run_steps')!r})\n"
                       f"runpy.run_path({str(SB.SIM_PY)!r}, run_name='__main__')\n")
    SB.SIM_PY = wrapper
    slow = TMP / "slow_read.py"
    slow.write_text(f"import runpy, sys, time\ntime.sleep(1)\nrunpy.run_path({str(real)!r}, run_name='__main__')\n")
    os.environ["BEAR_SIM_PAUSE"] = "0"
    P.RUN = slow
    m, slow_replies = message(part_id, ["late.jpg"], 510)
    reading = asyncio.create_task(B.bot.on_message(m))
    await asyncio.sleep(0.2)
    i = Command(part_id)
    await asyncio.gather(B.sheet.callback(i), reading)
    P.RUN = real
    check("/sheet: on it", i.said[0][0], B.discord_posts.reply("on_it"))
    check("/sheet: the photo still being read is in", len(slow_replies), 1)
    done = part_id.text()
    check("/sheet: done card", "Q1 / front · Done" in done, True)
    check("/sheet: <folder name>.xlsx", part_id.sent[-1]["file"].filename, B.fo.xlsx_name("Q1 / front"))
    check("/sheet: folder closed", (P.open_folder(5), (TMP / "part-id" / "folders" / "done" / f"{folder['id']}.json").exists()),
          (None, True))
    run_dir = next((TMP / "part-id-5").iterdir())
    cards = P.folder_cards(folder["id"])
    check("/sheet: every card, first posted first", [c["photo_name"] for c in cards],
          ["IMG_1.jpg", "blank.jpg", "shiny.jpg", "a.jpg", "b.png", "late.jpg"])
    check("/sheet: photos numbered in that order", sorted(p.name for p in (run_dir / "photos").iterdir()),
          ["001.jpg", "002.jpg", "003.jpg", "004.jpg", "005.png", "006.jpg"])
    reads = json.loads((run_dir / "reads.json").read_text())
    check("/sheet: a picked number is the one priced", reads["001.jpg"]["candidates"],
          [{"text": "97420-3Z0O0", "role": "primary", "legibility": "clear", "alt_readings": [], "card": "picked",
            "note": "the answer on its #part-id card (picked)"}])
    check("/sheet: the card's part name goes into reads.json", reads["001.jpg"]["part_description"], "(test mode) made-up read")
    check("/sheet: a name found from the number's eBay listing is not passed on", reads["004.jpg"]["part_description"],
          "(test mode) made-up read")
    check("/sheet: no part number = no number", reads["002.jpg"]["candidates"], [])
    check("/sheet: untouched card = option 1", reads["004.jpg"]["candidates"][0]["text"], "39R293-1200")
    import check_on_ebay
    check("/sheet: a picked number can be kept on a null part's title",
          check_on_ebay.kept_number({"s1": reads["001.jpg"]}), "97420-3Z0O0")
    check("/sheet: an untouched card's number (nobody picked it) is never kept",
          check_on_ebay.kept_number({"s1": reads["004.jpg"]}), None)
    check("/sheet: places picked", json.loads((run_dir / "results" / "locations.json").read_text()),
          {"001.jpg": "OSR", "002.jpg": "REAR"})
    check("/sheet: each photo's message", (run_dir / "photos.tsv").read_text().splitlines()[0],
          "001.jpg\tIMG_1.jpg\thttps://discord.com/channels/1/5/500")
    ran = json.loads(argv.read_text())
    check("/sheet: BEAR given the car and the cards' numbers",
          (ran[2], ran[-2:]), (folder["car"], ["--s1", str(run_dir / "reads.json")]))
    m, _ = message(part_id, ["after.jpg"], 511)
    await B.bot.on_message(m)
    check("after /sheet: photo deleted", m.deleted, True)
    i = Command(part_id)
    await B.sheet.callback(i)
    check("after /sheet: nothing to end", i.said[0][0], B.discord_posts.reply("sheet_no_folder"))

    # The next folder: /sheet with no photos says so; a photo while it is priced is deleted with a note;
    # a failed run leaves the folder open for /sheet again; a restart in the middle opens it again.
    await B.newfolder.callback(Command(part_id), "Q2", CAR)
    i = Command(part_id)
    await B.sheet.callback(i)
    check("/sheet with no photos", i.said[0][0], B.discord_posts.reply("sheet_empty", folder="Q2"))
    m, _ = message(part_id, ["q2.jpg"], 520)
    await B.bot.on_message(m)
    P.set_state(5, "pricing")
    m, _ = message(part_id, ["while.jpg"], 521)
    await B.bot.on_message(m)
    check("while priced: photo deleted", (m.deleted, "is being priced" in part_id.sent[-1]["content"]), (True, True))
    i = Command(part_id)
    await B.newfolder.callback(i, "Q3", CAR)
    check("while priced: no new folder", i.said[0][0], B.discord_posts.reply("partid_pricing", folder="Q2"))
    P.setup(TMP)
    check("restart: folder open again", P.open_folder(5)["state"], "open")
    os.environ["BEAR_SIM"] = "crash"
    await B.sheet.callback(Command(part_id))
    os.environ["BEAR_SIM"] = "ok"
    check("failed run: problem card", "BEAR run failed" in part_id.text(), True)
    check("failed run: report, with the folder's car", ("BEAR-R01" in errors.text(),
          [f.value for f in errors.sent[-1]["embeds"][0].fields if f.name == "Car"]), (True, [CAR]))
    check("failed run: folder open again", P.open_folder(5)["state"], "open")
    await B.sheet.callback(Command(part_id))
    check("/sheet again: done", ("Q2 · Done" in part_id.text(), P.open_folder(5)), (True, None))

    # Six #part-id channels, part-id-demo then part-id-1 to part-id-5, found by name; the old single #part-id
    # channel still counts (by PART_ID_CHANNEL_ID, or by its name when that is blank).
    check("the six #part-id channels, demo first", P.CHANNELS,
          ["part-id-demo", "part-id-1", "part-id-2", "part-id-3", "part-id-4", "part-id-5"])
    six = [Channel(30 + n, name) for n, name in enumerate(P.CHANNELS)]
    check("six #part-id channels", [P.is_partid(ch, None) for ch in six], [True] * 6)
    check("six #part-id channels, with PART_ID_CHANNEL_ID", [P.is_partid(ch, 31) for ch in six], [True] * 6)
    check("not a #part-id channel", [P.is_partid(Channel(40, n), None) for n in ("part-id-6", "part-id-0", "part-id-demo2", "car-x")],
          [False] * 4)
    check("the old #part-id by its name", P.is_partid(Channel(41, "part-id"), None), True)
    check("the old #part-id by PART_ID_CHANNEL_ID", P.is_partid(Channel(41, "parts-check"), 41), True)

    # All six at once, the demo channel too: each keeps its own folder and cards, and each /sheet prices only
    # its own.
    cars = {ch.id: f"FORD FIESTA MK{n + 4} 201{n} 1.{n} DIESEL" for n, ch in enumerate(six, 1)}
    for n, ch in enumerate(six):
        await B.newfolder.callback(Command(ch), f"F{n}", cars[ch.id])
    check("a folder open in each", [P.open_folder(ch.id)["name"] for ch in six], ["F0", "F1", "F2", "F3", "F4", "F5"])
    posts, mid = {ch.id: [] for ch in six}, 600
    for k in range(2):   # photos posted in turn into all six, so their reads overlap
        for ch in six:
            files = [f"{ch.name}-{k}{x}.jpg" for x in ("a", "b")[: 1 + (ch.id % 2) * k]]
            m, replies = message(ch, files, mid)
            mid += 1
            await B.bot.on_message(m)
            check(f"card in #{ch.name}", (len(replies), m.deleted), (len(files), False))
            posts[ch.id] += [(f, r) for f, r in zip(files, replies)]
    for ch in six:
        check(f"#{ch.name}'s cards in its own folder of cards",
              sorted(p.name for p in (TMP / "part-id" / "cards" / str(ch.id)).glob("*.json")),
              sorted(f"{r.id}.json" for _, r in posts[ch.id]))
        check(f"#{ch.name}'s folder: only its cards", [c["photo_name"] for c in P.folder_cards(P.open_folder(ch.id)["id"])],
              [f for f, _ in posts[ch.id]])

    # A button pressed on a card in #part-id-3 changes that card only.
    three_card = posts[six[3].id][0][1]
    i = Inter(three_card)
    await button(three_card.view, "partid:pick:2").callback(i)
    check("#part-id-3: pick 2", "picked by <@Sam>" in (i.edited or ""), True)
    check("#part-id-3: other channels' cards untouched",
          {c["how"] for ch in six if ch is not six[3] for c in P.folder_cards(P.open_folder(ch.id)["id"])}, {"default"})
    i = Inter(three_card)
    await button(three_card.view, "partid:loc:osf").callback(i)
    check("#part-id-3: location", P.load(three_card.id)["location"], "off side front")

    # A card saved straight in cards/ (from when there was one #part-id channel) still counts, and moves
    # into its channel's folder of cards when it changes.
    four = six[4]
    moved = posts[four.id][0][1]
    new_place = TMP / "part-id" / "cards" / str(four.id) / f"{moved.id}.json"
    old_place = TMP / "part-id" / "cards" / f"{moved.id}.json"
    os.replace(new_place, old_place)
    check("old card: still in its folder", [c["card"] for c in P.folder_cards(P.open_folder(four.id)["id"])].count(moved.id), 1)
    check("old card: other folders don't get it",
          [c["card"] for c in P.folder_cards(P.open_folder(six[1].id)["id"])].count(moved.id), 0)
    i = Inter(moved)
    await button(moved.view, "partid:pick:3").callback(i)
    check("old card: a click works and moves it", (old_place.exists(), json.loads(new_place.read_text())["choice"]),
          (False, 3))

    for n, ch in enumerate(six):
        await B.sheet.callback(Command(ch))
        check(f"/sheet in #{ch.name}: done", (f"F{n} · Done" in ch.text(), ch.sent[-1]["file"].filename),
              (True, B.fo.xlsx_name(f"F{n}")))
        check(f"/sheet in #{ch.name}: its car", json.loads(argv.read_text())[2], cars[ch.id])
        run = next((TMP / f"{ch.name}-{ch.id}").iterdir())
        check(f"#{ch.name}'s sheet: only its parts",
              [ln.split("\t")[1] for ln in (run / "photos.tsv").read_text().splitlines()], [f for f, _ in posts[ch.id]])
        check(f"/sheet in #{ch.name} leaves the others open",
              [P.open_folder(c.id) is not None for c in six], [False] * (n + 1) + [True] * (5 - n))

    # The photo reader only lists: every reading in its own order, each other reading tied to its number.
    raw = json.dumps({"part_description": "door mirror", "candidates": [
        {"text": "SEC 1", "role": "secondary", "legibility": "clear"},
        {"text": "PRI-2", "role": "primary", "legibility": "poor", "alt_readings": ["PRI 2", "PRL-2"]},
        "junk", {"text": "  "}]})
    found = A.readings(raw)
    check("readings", [(r["text"], r["alt_of"]) for r in found],
          [("SEC 1", None), ("PRI-2", None), ("PRL-2", "PRI-2")])
    check("broken JSON", A.readings('{"candidates": [{"text": "A'), [])

    # Jev does the scoring: one choice call over every reading, and its probabilities set the order.
    os.environ.pop("BEAR_SIM")
    calls = []

    def fake_jev(state, questions, tag=""):
        calls.append((state, questions))
        return {"answers": {"number": {"type": "choice", "choice": "R3", "confidence": 0.7,
                                       "probabilities": {"R1": 0.05, "R2": 0.25, "R3": 0.7}}},
                "usage": {"cost": 0.00003}}
    J.c.jev = fake_jev
    R.read_numbers.read = lambda path, vehicle: {"model": "m", "seconds": 1, "cost": 0.0005, "raw": raw}
    out = R.run("x.jpg")
    check("one Jev call", len(calls), 1)
    check("Jev sees every reading", [r["reading"] for r in calls[0][0]["readings"].values()], ["SEC 1", "PRI-2", "PRL-2"])
    check("Jev sees the part", calls[0][0]["part_in_photo"], "door mirror")
    check("a choice question", (calls[0][1]["number"]["type"], list(calls[0][1]["number"]["criteria"])),
          ("choice", ["R1", "R2", "R3"]))
    check("Jev's order", [(o["text"], o["score"]) for o in out["options"]], [("PRL-2", 0.7), ("PRI-2", 0.25), ("SEC 1", 0.05)])
    check("cost adds up", round(out["cost"], 5), 0.00053)

    # Jev failing fails the read: never the photo reader's order instead.
    def broken_jev(state, questions, tag=""):
        raise RuntimeError("Decisions API returned 503")
    J.c.jev = broken_jev
    try:
        R.run("x.jpg")
        fails.append("Jev failing: no error")
    except RuntimeError as e:
        check("Jev failing", str(e), "Decisions API returned 503")
    J.c.jev = lambda state, questions, tag="": {"answers": {"number": {"type": "choice", "choice": "R1"}},
                                                "usage": {"cost": 0}}
    try:
        R.run("x.jpg")
        fails.append("Jev without scores: no error")
    except RuntimeError as e:
        check("Jev without scores", str(e).startswith("Jev gave no scores"), True)

    # One reading: nothing to score, no Jev call. None: no options.
    calls.clear()
    J.c.jev = fake_jev
    R.read_numbers.read = lambda path, vehicle: {"model": "m", "seconds": 1, "cost": 0, "raw": '{"candidates": [{"text": "ONLY-1"}]}'}
    check("one reading", [o["text"] for o in R.run("x.jpg")["options"]], ["ONLY-1"])
    check("one reading, no call", calls, [])
    R.read_numbers.read = lambda path, vehicle: {"model": "m", "seconds": 1, "cost": 0, "raw": '{"candidates": []}'}
    check("no readings", R.run("x.jpg")["options"], [])

    # More than 3 readings: Jev scores them all, the top 3 are shown.
    R.read_numbers.read = lambda path, vehicle: {"model": "m", "seconds": 1, "cost": 0, "raw": json.dumps(
        {"candidates": [{"text": f"NUM-{k}"} for k in range(1, 6)]})}
    J.c.jev = lambda state, questions, tag="": {"answers": {"number": {"type": "choice", "probabilities": {
        "R1": 0.1, "R2": 0.05, "R3": 0.4, "R4": 0.15, "R5": 0.3}}}, "usage": {"cost": 0}}
    check("top 3 of 5", [o["text"] for o in R.run("x.jpg")["options"]], ["NUM-3", "NUM-5", "NUM-4"])

    await name_and_null_part_id_checks()
    await name_follows_number_checks()
    await server_layout()


async def name_and_null_part_id_checks():
    """Part names, null part ID (sure + fallback + off switch), independent number/name editing,
    typed-name eBay lookup, spend tag, and /sheet passing the card's name into reads.json."""
    os.environ["BEAR_SIM"] = "ok"
    os.environ.pop("BEAR_PARTID_NULL_PART_ID", None)
    ch = Channel(91, "part-id-1")
    await B.newfolder.callback(Command(ch), "N1", CAR)
    folder = P.open_folder(ch.id)

    # 1. Numbered part card: gets a name from eBay, can verify it, change it, and change the number
    #    each without touching the other.
    m, replies = message(ch, ["wiper.jpg"], 900)
    await B.bot.on_message(m)
    card_msg = replies[0]
    saved = P.load(card_msg.id)
    check("name: numbered card gets name", (saved["part_name"], saved["name_source"], saved["name_how"]),
          ("Rear Wiper Motor", "number", "auto"))
    check("name: listing shown on card", "eBay: [(test mode) Rear Wiper Motor 39R293-1200]" in card_msg.content, True)

    # Verify the name (✅ Name OK): records who verified it, leaves the part number untouched.
    i = Inter(card_msg, "Sam")
    await button(card_msg.view, "partid:name:ok").callback(i)
    saved = P.load(card_msg.id)
    check("name: verified saved", (saved["name_how"], saved["name_by_name"], saved["answer"], saved["how"]),
          ("verified", "Sam", "39R293-1200", "default"))
    check("name: verified shown", "Part name: ✅ **Rear Wiper Motor** (from eBay), verified by <@Sam>" in card_msg.content, True)
    check("name: ok button is green", button(card_msg.view, "partid:name:ok").style.name, "success")

    # Picking a different number never wipes a verified name.
    await button(card_msg.view, "partid:pick:2").callback(Inter(card_msg, "Ali"))
    saved = P.load(card_msg.id)
    check("name: pick number keeps verified name",
          (saved["answer"], saved["by_name"], saved["part_name"], saved["name_how"], saved["name_by_name"]),
          ("97420-3Z0O0", "Ali", "Rear Wiper Motor", "verified", "Sam"))

    # Typing a different number never wipes a verified name.
    i = Inter(card_msg, "Ali")
    await button(card_msg.view, "partid:type").callback(i)
    i.modal.number._value = "97420-99999"
    await i.modal.on_submit(i)
    saved = P.load(card_msg.id)
    check("name: type number keeps verified name",
          (saved["answer"], saved["by_name"], saved["part_name"], saved["name_how"], saved["name_by_name"]),
          ("97420-99999", "Ali", "Rear Wiper Motor", "verified", "Sam"))

    # Unticking ✅ Name OK goes back to the name BEAR finds for the card's number now, looked up for it.
    await button(card_msg.view, "partid:name:ok").callback(Inter(card_msg, "Sam"))
    saved = P.load(card_msg.id)
    check("name: untick looks the name up for the new number",
          (saved["name_how"], saved["name_by_name"], saved["name_looking"], sorted(saved["name_found"])),
          ("auto", None, False, ["number:39R293-1200", "number:97420-99999"]))

    # After restart: ✅ Name OK still finds the card by message ID; unticked again, the found name comes back
    # from the card without another lookup.
    await button(P.Buttons(), "partid:name:ok").callback(Inter(NS(id=card_msg.id, content=None, view=None), "Pat"))
    check("name: verify after restart", (P.load(card_msg.id)["name_how"], P.load(card_msg.id)["name_by_name"]),
          ("verified", "Pat"))
    await button(P.Buttons(), "partid:name:ok").callback(Inter(NS(id=card_msg.id, content=None, view=None), "Pat"))
    check("name: toggle verify off", (P.load(card_msg.id)["name_how"], P.load(card_msg.id)["name_by_name"],
                                      P.load(card_msg.id)["part_name"]), ("auto", None, "Rear Wiper Motor"))

    # Change the name (✏️ Change name): looks it up on eBay with the car, records who changed it,
    # leaves the part number untouched.
    i = Inter(card_msg, "Jo")
    await button(card_msg.view, "partid:name:edit").callback(i)
    check("name: modal opened", isinstance(i.modal, P.NameBox), True)
    i.modal.part_name._value = "  Tailgate Wiper Motor  "
    await i.modal.on_submit(i)
    saved = P.load(card_msg.id)
    check("name: changed saved", (saved["part_name"], saved["name_source"], saved["name_how"], saved["name_by_name"]),
          ("Tailgate Wiper Motor", "typed", "typed", "Jo"))
    check("name: number untouched by name change", (saved["answer"], saved["how"], saved["by_name"]),
          ("97420-99999", "typed", "Ali"))
    check("name: changed shown with eBay lookup",
          ("Part name: ✏️ **Tailgate Wiper Motor**, changed by <@Jo>" in card_msg.content
           and "£24.99" in card_msg.content and "cat 33645" in card_msg.content), True)
    check("name: edit button is green", button(card_msg.view, "partid:name:edit").style.name, "success")

    # ✅ Name OK on a typed name: it already counts as checked, so it stays typed by the same person.
    i = Inter(card_msg, "Pat")
    await button(card_msg.view, "partid:name:ok").callback(i)
    saved = P.load(card_msg.id)
    check("name: Name OK on a typed name", (saved["name_how"], saved["name_by_name"], "already counts as checked" in i.private),
          ("typed", "Jo", True))

    # Marking 🚫 No part number never wipes a user-changed name.
    await button(card_msg.view, "partid:none").callback(Inter(card_msg, "Sam"))
    saved = P.load(card_msg.id)
    check("name: 🚫 keeps changed name",
          (saved["how"], saved["by_name"], saved["part_name"], saved["name_how"], saved["name_by_name"]),
          ("none", "Sam", "Tailgate Wiper Motor", "typed", "Jo"))

    # Blank NameBox goes back to the name BEAR finds for the card as it is now: no part number, so null part ID.
    i = Inter(card_msg, "Jo")
    await button(card_msg.view, "partid:name:edit").callback(i)
    i.modal.part_name._value = "   "
    await i.modal.on_submit(i)
    saved = P.load(card_msg.id)
    check("name: blank goes back to the found name for no number", (saved["part_name"], saved["name_source"], saved["name_how"]),
          ("Door Mirror", "null_part_id", "auto"))

    # Picking a number again brings back the name found for it, kept on the card: no second lookup.
    real_name, P.NAME = P.NAME, TMP / "must-not-run-name.py"
    await button(card_msg.view, "partid:pick:1").callback(Inter(card_msg, "Sam"))
    P.NAME = real_name
    saved = P.load(card_msg.id)
    check("name: going back to a number reuses its name",
          (saved["answer"], saved["part_name"], saved["name_source"], saved["name_how"], saved["name_error"]),
          ("39R293-1200", "Rear Wiper Motor", "number", "auto", None))

    # 2. Null part card with BEAR_PARTID_NULL_PART_ID=on (default): sure answer from null part ID.
    fake_no_num = TMP / "no_number_read2.py"
    fake_no_num.write_text('import json, sys; print(json.dumps({"options": [], "readings": [], "cost": 0, "car": sys.argv[2]}))')
    real_run, P.RUN = P.RUN, fake_no_num
    m, replies = message(ch, ["mirror.jpg"], 901)
    await B.bot.on_message(m)
    P.RUN = real_run
    null_msg = replies[0]
    null_saved = P.load(null_msg.id)
    check("null part ID sure: saved",
          (null_saved["part_name"], null_saved["name_source"], null_saved["matches"]),
          ("Door Mirror", "null_part_id", None))
    check("null part ID sure: shown as null part ID without fallback look-alikes",
          ("Part name: **Door Mirror** (from null part ID)" in null_msg.content
           and "Null part ID:" in null_msg.content and "£34.99" in null_msg.content
           and "eBay photo search" not in null_msg.content), True)

    # 3. Null part card when null part ID is NOT sure: shows fallback look-alikes on the card.
    fake_fb = TMP / "fake_null_fallback.py"
    fake_fb.write_text(json.dumps({
        "source": "null_part_id_fallback", "name": "Door Handle", "listing": None,
        "fallback_matches": [
            {"title": "HONDA CR-V Door Handle 1", "price": 19.99, "category": "33645", "url": "https://www.ebay.co.uk/itm/1"},
            {"title": "HONDA CR-V Door Handle 2", "price": 22.50, "category": "33645", "url": "https://www.ebay.co.uk/itm/2"},
        ], "reason": "no listing for this car is this kind of part", "error": None,
    }))
    fb_script = TMP / "fake_null_fallback_run.py"
    fb_script.write_text(f"import pathlib; print(pathlib.Path({str(fake_fb)!r}).read_text())")
    real_run, real_name, P.RUN, P.NAME = P.RUN, P.NAME, fake_no_num, fb_script
    m, replies = message(ch, ["handle.jpg"], 902)
    await B.bot.on_message(m)
    P.RUN, P.NAME = real_run, real_name
    fb_msg = replies[0]
    fb_saved = P.load(fb_msg.id)
    check("null part ID fallback: saved",
          (fb_saved["part_name"], fb_saved["name_source"], len(fb_saved["matches"])),
          ("Door Handle", "null_part_id_fallback", 2))
    check("null part ID fallback: look-alikes shown",
          ("null part ID not sure" in fb_msg.content and "HONDA CR-V Door Handle 1" in fb_msg.content), True)

    # 4. /sheet prepare_run passes the card's verified/changed/found part name into reads.json.
    # Change name on null_msg so we check a changed name in prepare_run too.
    i = Inter(null_msg, "Jo")
    await button(null_msg.view, "partid:name:edit").callback(i)
    i.modal.part_name._value = "Wing Mirror Assembly"
    await i.modal.on_submit(i)
    prep_dir = TMP / "prep-names-run"
    P.prepare_run(P.folder_cards(folder["id"]), prep_dir)
    prep_reads = json.loads((prep_dir / "reads.json").read_text())
    # A numbered card's name BEAR took from that number's own top eBay listing is not passed on: the listing
    # check in the /run steps is still told what the photo reader saw.
    check("/sheet prepare_run: numbered card's found name not passed on", prep_reads["001.jpg"]["part_description"],
          "(test mode) made-up read")
    # Once a person checks it (✅ Name OK), it is.
    await button(card_msg.view, "partid:name:ok").callback(Inter(card_msg, "Sam"))
    prep_dir2 = TMP / "prep-names-run-2"
    P.prepare_run(P.folder_cards(folder["id"]), prep_dir2)
    check("/sheet prepare_run: checked numbered card name in reads.json",
          json.loads((prep_dir2 / "reads.json").read_text())["001.jpg"]["part_description"], "Rear Wiper Motor")
    check("/sheet prepare_run: changed null part name in reads.json", prep_reads["002.jpg"]["part_description"], "Wing Mirror Assembly")
    check("/sheet prepare_run: fallback card name in reads.json", prep_reads["003.jpg"]["part_description"], "Door Handle")
    # Card with no part_name keeps the photo reader's description.
    legacy = {"read": {"agent1": {"raw": json.dumps({"part_description": "old desc"})}}, "answer": "12345", "how": "default"}
    check("/sheet prepare_run: legacy card keeps photo reader description", P.photo_read(legacy)["part_description"], "old desc")
    P.close_folder(ch.id)

    # 5. Unit checks of partid/find_part_name.py (faked eBay / AI / null_part_id, no network).
    os.environ.pop("BEAR_SIM", None)
    import build_lines, ebay_and_ai, null_part_id

    # Spend tag must NOT start with 'partid:' so upkeep.py does not inflate partid_photos.
    check("spend tag does not inflate partid_photos", N.NAME_TAG.startswith("partid:"), False)

    # BEAR_PARTID_NULL_PART_ID=off skips null_part_id.identify even when BEAR_NULL_PART_ID=on.
    called_null = []
    real_identify = null_part_id.identify

    def spy_identify(name, s1, vehicle, photo_path=None, **kw):
        called_null.append((name, vehicle, s1))
        return {"outcome": "priced",
                "listing": {"title": "HONDA CR-V MK3 2008 REAR DOOR MIRROR", "price": 25.0,
                            "sell_price": 29.99, "category": "33649", "url": "https://www.ebay.co.uk/itm/55"},
                "market_titles": ["HONDA CR-V DOOR MIRROR"], "described_as": "door mirror"}

    null_part_id.identify = spy_identify
    real_clean = build_lines.clean_names
    clean_tags = []

    def fake_clean(rows, model=None, attempts=1, others=None, tag="clean_names"):
        clean_tags.append(tag)
        return {k: "Door Mirror" if "MIRROR" in f[2].upper() else "Wiper Motor" for k, f in rows.items()}

    build_lines.clean_names = fake_clean
    real_ebay = ebay_and_ai.ebay_search_raw
    try:
        os.environ["BEAR_NULL_PART_ID"] = "on"
        os.environ["BEAR_PARTID_NULL_PART_ID"] = "off"
        off_res = N.find_for_null("p.jpg", CAR, {"part_description": "door trim"})
        check("BEAR_PARTID_NULL_PART_ID=off skips null_part_id", (off_res["source"], off_res["name"], called_null),
              ("off", "door trim", []))

        # BEAR_PARTID_NULL_PART_ID=on runs null_part_id.identify even when BEAR_NULL_PART_ID=off.
        os.environ["BEAR_NULL_PART_ID"] = "off"
        os.environ["BEAR_PARTID_NULL_PART_ID"] = "on"
        on_res = N.find_for_null("p.jpg", CAR, {"part_description": "mirror"})
        check("BEAR_PARTID_NULL_PART_ID=on calls null_part_id", (len(called_null), on_res["source"], on_res["name"],
              on_res["listing"]["sell_price"], on_res["listing"]["category"]),
              (1, "null_part_id", "Door Mirror", 29.99, "33649"))
        check("name cleaning uses partid_name tag", clean_tags[-1], "partid_name")

        # Null part ID returning fallback returns fallback_matches.
        null_part_id.identify = lambda *a, **kw: {
            "outcome": "fallback", "reason": "not sure", "described_as": "trim",
            "fallback_listings": [{"title": "Lookalike 1", "price": 12.0, "category": "111", "url": "https://e/1"}],
        }
        fb_res = N.find_for_null("p.jpg", CAR, {"part_description": "trim"})
        check("find_for_null fallback", (fb_res["source"], len(fb_res["fallback_matches"])), ("null_part_id_fallback", 1))

        # Numbered part: eBay search -> cleaned name.
        ebay_and_ai.ebay_search_raw = lambda q, limit=20: [
            {"itemId": "1", "title": "HONDA CR-V REAR WIPER MOTOR 97420-3Z000", "condition": "Used",
             "price": {"value": "24.50"}, "categories": [{"categoryId": "33645"}],
             "itemWebUrl": "https://www.ebay.co.uk/itm/123"}
        ]
        num_res = N.find_for_number("p.jpg", CAR, "97420-3Z000", {"part_description": "motor"})
        check("find_for_number: eBay + clean name",
              (num_res["source"], num_res["name"], num_res["listing"]["category"], num_res["listing"]["sell_price"]),
              ("number", "Wiper Motor", "33645", 24.99))

        # Numbered part with no eBay listings falls back to null part ID.
        ebay_and_ai.ebay_search_raw = lambda q, limit=20: []
        null_part_id.identify = spy_identify
        fb_num = N.find_for_number("p.jpg", CAR, "NO-SUCH-PART", {"part_description": "mirror"})
        check("find_for_number: no eBay listings falls back to null part ID",
              (fb_num["source"], fb_num["name"]), ("null_part_id", "Door Mirror"))

        # Typed-name eBay lookup with the car.
        ebay_and_ai.ebay_search_raw = lambda q, limit=20: [
            {"itemId": "2", "title": "HONDA CR-V MK3 2008 2.2 DIESEL TAILGATE WIPER MOTOR", "condition": "Used",
             "price": {"value": "19.00"}, "categories": [{"categoryId": "33645"}],
             "itemWebUrl": "https://www.ebay.co.uk/itm/456"}
        ]
        lk = N.lookup_typed_name(CAR, "tailgate wiper motor")
        check("lookup_typed_name: returns listing, category, price",
              (lk["source"], lk["name"], lk["listing"]["category"], lk["listing"]["sell_price"], lk["listing"]["url"]),
              ("typed", "tailgate wiper motor", "33645", 19.99, "https://www.ebay.co.uk/itm/456"))
    finally:
        null_part_id.identify = real_identify
        build_lines.clean_names = real_clean
        ebay_and_ai.ebay_search_raw = real_ebay
        os.environ.pop("BEAR_NULL_PART_ID", None)
        os.environ.pop("BEAR_PARTID_NULL_PART_ID", None)
        os.environ["BEAR_SIM"] = "ok"


async def name_follows_number_checks():
    """The card's name always belongs to its number: changing the number looks the name up again (even while
    a lookup is running), /sheet doesn't wait for names, and no eBay photo search runs once null part ID is sure."""
    os.environ["BEAR_SIM"] = "ok"
    names_log, searches_log, slow = TMP / "names.log", TMP / "searches.log", TMP / "slow-names"
    fake_name = TMP / "fake_find_part_name.py"
    fake_name.write_text(
        "import json, sys, time, pathlib\n"
        f"slow = pathlib.Path({str(slow)!r})\n"
        "if slow.exists(): time.sleep(float(slow.read_text()))\n"
        "mode = sys.argv[1]\n"
        "number = sys.argv[4] if mode == 'number' else ''\n"
        f"with open({str(names_log)!r}, 'a') as f: f.write(f'{{mode}} {{number}}'.strip() + '\\n')\n"
        "print(json.dumps({'source': 'null_part_id' if mode == 'null' else 'number',\n"
        "                  'name': 'Null part name' if mode == 'null' else f'Name for {number}',\n"
        "                  'listing': None, 'fallback_matches': None, 'error': None}))\n")
    fake_search = TMP / "fake_photo_search.py"
    fake_search.write_text(
        f"import json; open({str(searches_log)!r}, 'a').write('searched\\n'); print(json.dumps({{'matches': []}}))\n")
    fake_no_num = TMP / "no_number_read3.py"
    fake_no_num.write_text('import json, sys; print(json.dumps({"options": [], "readings": [], "cost": 0, "car": sys.argv[2]}))')
    logged = lambda path: path.read_text().splitlines() if path.exists() else []   # noqa: E731
    real_name, real_search, P.NAME, P.SEARCH = P.NAME, P.SEARCH, fake_name, fake_search
    ch = Channel(92, "part-id-2")
    await B.newfolder.callback(Command(ch), "N2", CAR)
    folder = P.open_folder(ch.id)
    try:
        # Picking another number looks its name up; going back reuses the first one.
        m, replies = message(ch, ["motor.jpg"], 950)
        await B.bot.on_message(m)
        card_msg = replies[0]
        check("follows: first name", P.load(card_msg.id)["part_name"], "Name for 39R293-1200")
        await button(card_msg.view, "partid:pick:2").callback(Inter(card_msg))
        check("follows: pick 2 changes the name", (P.load(card_msg.id)["part_name"], "Name for 97420-3Z0O0" in card_msg.content),
              ("Name for 97420-3Z0O0", True))
        await button(card_msg.view, "partid:pick:1").callback(Inter(card_msg))
        check("follows: back to 1 reuses its name", (P.load(card_msg.id)["part_name"], logged(names_log)),
              ("Name for 39R293-1200", ["number 39R293-1200", "number 97420-3Z0O0"]))

        # The number changes twice while a slow lookup runs: the name ends up as the last number's.
        slow.write_text("0.8")
        names_log.unlink()
        first, second = Inter(card_msg), Inter(card_msg)
        await button(card_msg.view, "partid:type").callback(first)
        await button(card_msg.view, "partid:type").callback(second)
        first.modal.number._value, second.modal.number._value = "NEW-1", "NEW-2"
        running = asyncio.create_task(first.modal.on_submit(first))
        await asyncio.sleep(0.3)
        check("follows: name shown as looking while the number changes", P.load(card_msg.id)["name_looking"], True)
        await second.modal.on_submit(second)   # returns at once: the running lookup looks again when it ends
        await running
        saved = P.load(card_msg.id)
        check("follows: changed during a lookup ends with the last number's name",
              (saved["answer"], saved["part_name"], saved["name_looking"], logged(names_log)),
              ("NEW-2", "Name for NEW-2", False, ["number NEW-1", "number NEW-2"]))
        check("follows: card shows the last number's name", "Name for NEW-2" in card_msg.content, True)

        # /sheet doesn't wait for a name: the photo stops counting as being read once its card is posted.
        m, replies = message(ch, ["slow.jpg"], 951)
        posting = asyncio.create_task(B.bot.on_message(m))
        seen = None
        for _ in range(200):
            await asyncio.sleep(0.02)
            card = P.load(replies[0].id) if replies else None
            if card and card.get("name_looking"):
                seen = (bool(P.READING.get(folder["id"])), card["part_name"])
                break
        check("follows: /sheet doesn't wait while the name is looked up", seen, (False, None))
        await posting
        check("follows: the slow name arrives", P.load(replies[0].id)["part_name"], "Name for 39R293-1200")
        slow.unlink()

        # A photo with no number: null part ID is sure, so eBay's photo search never runs, not even when 🚫 is
        # clicked again, or when the card goes to a number and back.
        names_log.unlink()
        real_run, P.RUN = P.RUN, fake_no_num
        m, replies = message(ch, ["mirror.jpg"], 952)
        await B.bot.on_message(m)
        P.RUN = real_run
        null_msg = replies[0]
        saved = P.load(null_msg.id)
        check("no search: null part ID sure", (saved["part_name"], saved["name_source"], saved["matches"]),
              ("Null part name", "null_part_id", None))
        await button(null_msg.view, "partid:none").callback(Inter(null_msg))
        i = Inter(null_msg)
        await button(null_msg.view, "partid:type").callback(i)
        i.modal.number._value = "TYPED-9"
        await i.modal.on_submit(i)
        check("no search: a typed number gets its own name", P.load(null_msg.id)["part_name"], "Name for TYPED-9")
        await button(null_msg.view, "partid:none").callback(Inter(null_msg))
        saved = P.load(null_msg.id)
        check("no search: back to no number reuses null part ID's name",
              (saved["part_name"], saved["name_source"], logged(names_log)),
              ("Null part name", "null_part_id", ["null", "number TYPED-9"]))
        check("no search: eBay photo search never ran", logged(searches_log), [])

        # The name a person checked goes to /sheet; the name found from the number's own eBay listing doesn't,
        # and on a no-number card null part ID's name does.
        numbered = P.load(card_msg.id)
        check("guard: found name from the number's listing stays out", P.photo_read(numbered)["part_description"],
              "(test mode) made-up read")
        check("guard: checked name goes in", P.photo_read({**numbered, "name_how": "verified"})["part_description"],
              "Name for NEW-2")
        check("guard: typed name goes in",
              P.photo_read({**numbered, "part_name": "Boot Lock", "name_how": "typed"})["part_description"], "Boot Lock")
        check("guard: null part ID's name goes in", P.photo_read(P.load(null_msg.id))["part_description"], "Null part name")
    finally:
        P.NAME, P.SEARCH = real_name, real_search
        slow.unlink(missing_ok=True)
        P.close_folder(ch.id)


class Guild:
    """A fake Discord server for setup_discord_server.py: its text channels, which can be made, renamed and moved."""

    def __init__(self, names):
        self.text_channels, self.made = [], []
        for n in names:
            self.add(n)

    def add(self, name):
        ch = NS(id=700 + len(self.text_channels), name=name, topic=None, renamed=[], moved=[])

        async def edit(name=None, topic=None, overwrites=None):
            if name:
                ch.renamed.append((ch.name, name))
                ch.name = name
            ch.topic = topic if topic is not None else ch.topic
        ch.edit = edit

        async def move(before=None):
            ch.moved.append(before.name)
        ch.move = move
        self.text_channels.append(ch)
        return ch

    def get_channel(self, cid):
        return next((c for c in self.text_channels if c.id == cid), None)

    async def create_text_channel(self, name, category=None, topic=None, overwrites=None):
        self.made.append(name)
        ch = self.add(name)
        ch.topic = topic
        return ch


async def server_layout():
    """setup_discord_server.py makes #part-id-demo and #part-id-1 to #part-id-5, renaming the old #part-id to
    #part-id-1 (same channel, so its messages and open folder carry on), and puts a new #part-id-demo just above
    #part-id-1. Run again, it changes nothing. If a #part-id-1 is already there, the old channel is left alone
    and PART_ID_CHANNEL_ID stays on it, so it keeps working."""
    import contextlib, io
    import setup_discord_server as L
    not_first = [n for n in P.CHANNELS if n != P.FIRST]
    with contextlib.redirect_stdout(io.StringIO()):
        g = Guild(["bear-errors", "part-id"])
        old = g.text_channels[1]
        chans, setting = await L.part_id_channels(g, None, {})
        check("layout: six channels, in order", [c.name for c in chans], P.CHANNELS)
        check("layout: the old #part-id is #part-id-1", (chans[1] is old, old.renamed), (True, [("part-id", "part-id-1")]))
        check("layout: PART_ID_CHANNEL_ID is #part-id-1", setting, old.id)
        check("layout: the other five made", g.made, not_first)
        check("layout: #part-id-demo moved above #part-id-1", chans[0].moved, ["part-id-1"])
        check("layout: each has the topic", {c.topic for c in chans}, {L.PART_ID_TOPIC})
        again, setting = await L.part_id_channels(g, None, {}, old.id)
        check("layout again: nothing new", ([c.id for c in again], g.made, old.renamed, setting, chans[0].moved),
              ([c.id for c in chans], not_first, [("part-id", "part-id-1")], old.id, ["part-id-1"]))

        g = Guild(["part-id-1", "part-id-2", "part-id-3", "part-id-4", "part-id-5"])   # a server from before the demo
        chans, setting = await L.part_id_channels(g, None, {}, 700)
        check("layout: demo added to a server with 1 to 5", (g.made, chans[0].moved, setting),
              (["part-id-demo"], ["part-id-1"], 700))

        g = Guild(["parts-check"])   # PART_ID_CHANNEL_ID names a channel called something else
        chans, setting = await L.part_id_channels(g, None, {}, g.text_channels[0].id)
        check("layout: the PART_ID_CHANNEL_ID channel is #part-id-1", (chans[1].id, chans[1].name, setting),
              (700, "part-id-1", 700))

        g = Guild(["part-id", "part-id-1"])   # #part-id-1 already made by hand: the old one is left alone
        chans, setting = await L.part_id_channels(g, None, {})
        check("layout: #part-id-1 already there", (chans[1].id, g.text_channels[0].name, g.made),
              (701, "part-id", not_first))
        check("layout: the old one left alone still counts", (setting, P.is_partid(g.text_channels[0], setting)),
              (700, True))

        g = Guild(["parts-check", "part-id-1"])   # the same, with PART_ID_CHANNEL_ID on the old one
        chans, setting = await L.part_id_channels(g, None, {}, 700)
        check("layout: PART_ID_CHANNEL_ID stays on the old one", (g.text_channels[0].name, setting,
              P.is_partid(g.text_channels[0], setting), P.is_partid(chans[1], setting)), ("parts-check", 700, True, True))

        g = Guild([])
        chans, setting = await L.part_id_channels(g, None, {})
        check("layout: from nothing", ([c.name for c in chans], g.made, setting), (P.CHANNELS, P.CHANNELS, chans[1].id))


agents_map_matches_code()
asyncio.run(main())
if fails:
    print("FAIL\n  " + "\n  ".join(fails))
    sys.exit(1)
print("part-id offline checks: all passed")
