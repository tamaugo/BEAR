#!/usr/bin/env python3
"""Offline checks for how the Discord bot's posts look (discordbot/discord_posts.py): every error code has
wording, every post fits Discord's limits, the folder marker still reads back, commands fit.
No Discord, no network, no cost.

usage: python3 tests/test_discord_look_offline.py
"""
import re, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "discordbot"))
import discord_posts  # noqa: E402
from folders import ERRORS, MARKER, marker  # noqa: E402

CAR = "FORD FIESTA MK7 2012 HATCHBACK 1.4 DIESEL"
fails = []


def check(what, ok):
    if not ok:
        fails.append(what)


def fits(what, post):
    L = discord_posts.LIMITS
    check(f"{what}: content too long", len(post["content"] or "") <= L["content"])
    check(f"{what}: too many embeds", 1 <= len(post["embeds"]) <= 10)
    total = 0
    for e in post["embeds"]:
        check(f"{what}: no colour", isinstance(e.get("color"), int))
        check(f"{what}: title", len(e.get("title", "")) <= L["title"])
        check(f"{what}: description", len(e.get("description", "")) <= L["description"])
        check(f"{what}: fields", len(e.get("fields", [])) <= L["fields"])
        for f in e.get("fields", []):
            check(f"{what}: field", len(f["name"]) <= L["field_name"] and len(f["value"]) <= L["field_value"])
        total += discord_posts.embed_length(e)
    check(f"{what}: embeds over 6000", total <= L["embed_total"])


# Use the backend's registry so a new error cannot silently ship without frontend wording.
for code in ERRORS:
    check(f"{code} has an uploader entry", code in discord_posts.UPLOADER_FIX)
    check(f"{code} has a title", code in discord_posts.TITLES)
    fits(code, discord_posts.problem_card("Q184", code, 1, ["https://discord.com/x"] * 30))
    fits(code, discord_posts.error_report("Q184", code, "meaning", "fix", 2, CAR, "x" * 5000, "https://discord.com/x"))
    check(f"{code} error report keeps the agreed first line",
          discord_posts.error_report("Q184", code, "m", "do this", 2)["content"].startswith(f"**Q184** encountered an issue — `{code}` — fix: do this"))
# D codes are for the uploader; the rest must not tell a phone user to edit .env or read logs.
for code, fix in discord_posts.UPLOADER_FIX.items():
    check(f"{code}: uploader text mentions settings", fix is None or (".env" not in fix and "log" not in fix))
    check(f"{code}: D codes need uploader text", (fix is not None) == code.startswith("BEAR-D"))
check("owner problem says nothing to do", "Nothing for you to do" in discord_posts.problem_card("Q1", "BEAR-N01", 9)["embeds"][0]["description"])
check("photo links capped at 10", discord_posts.problem_card("Q1", "BEAR-D05", 9, ["u"] * 14)["embeds"][0]["description"].count("[Photo") == 10)

m = MARKER.match(discord_posts.folder_card("Q184", CAR)["content"])
check("odd names show as typed", discord_posts.folder_card("Q_1_ *x*", CAR)["content"] == "\N{FILE FOLDER} Folder **Q\\_1\\_ \\*x\\***")
check("marker exactly matches the backend", discord_posts.folder_card("Q184", CAR)["content"] == marker("Q184"))
check("marker reads back", m and m.group(1) == "Q184")
fits("folder", discord_posts.folder_card("Q184", CAR, test_mode=True))
for state in ("checking", "waiting", "downloading", "queued", "running"):
    p = discord_posts.run_card(state, "Q184", CAR, parts=12, got=3, queue_ahead=2, since=1, max_runs=2, test_mode=True)
    fits(state, p)
    if state not in ("checking", "waiting"):
        check(f"{state} says Running x parts", "Running 12 parts" in p["embeds"][0]["title"])
check("1 part is singular", "Running 1 part " in discord_posts.run_card("running", "Q", CAR, parts=1)["embeds"][0]["title"] + " ")
check("checking before the folder is known", discord_posts.run_card("checking", None, CAR)["embeds"][0]["title"].endswith("Checking the folder"))
check("problem with no folder", "None" not in discord_posts.problem_card(None, "BEAR-D02", 9)["embeds"][0]["title"])
try:
    discord_posts.run_card("bogus", "Q", CAR)
    fails.append("unknown state accepted")
except ValueError:
    pass
fits("done", discord_posts.done_card("Q184", CAR, 12, 10, "Q184.xlsx", 9, test_mode=True))
check("done says 2 not priced", "2 not priced" in discord_posts.done_card("Q", CAR, 12, 10, "f.xlsx")["embeds"][0]["description"])
check("done all priced has no 'not priced'", "not priced" not in discord_posts.done_card("Q", CAR, 5, 5, "f.xlsx")["embeds"][0]["description"])
fits("status empty", discord_posts.status_card([], 2, 1000))
fits("status", discord_posts.status_card([{"folder": "Q1", "channel_id": 5, "state": "running", "parts": 3, "since": 0}] * 40, 2, 600))
fits("started", discord_posts.bot_started("all_ok", "0.4.12"))
fits("started empty", discord_posts.bot_started())
up = discord_posts.bot_started(None, "0.4.12")["embeds"][0]
check("up card: green, version only, no footer",
      up["color"] == discord_posts.GREEN and up["description"] == "**Version 0.4.12**" and "footer" not in up)
check("up card: no folder count or /run note",
      "folder" not in up["description"] and "/run" not in up["description"])
check("up card: test mode said", "Test mode" in discord_posts.bot_started("ok")["embeds"][0]["description"])
log_post = discord_posts.update_log([(40, "Down/up messages"), (None, "A direct commit")], "0.4.13", more=3)
fits("update log", log_post)
e = log_post["embeds"][0]
check("update log: version in title", e["title"].endswith("updated to 0.4.13"))
check("update log: PR linked", "[#40](https://github.com/tamaugo/BEAR/pull/40) Down/up messages" in e["description"])
check("update log: older ones counted", "3 older changes" in e["description"])
fits("update log, long", discord_posts.update_log([(i, "x" * 300) for i in range(15)], "0.4.13", more=40))
fits("guide", discord_posts.guide(9))
fits("#part-id folder card", discord_posts.partid_folder_card("Q1", "HONDA CR-V MK3 2008 2.2 DIESEL"))
for key in discord_posts.REPLIES:
    text = discord_posts.reply(key, folder="Q1", state="running", name="Q1", first="2012", wait=60, sku="MYSKU", what="Q1", n="2 folders", command="/run")
    check(f"reply {key} fits", 0 < len(text) <= 2000)
for name, c in discord_posts.COMMANDS.items():
    check(f"/{name} name", re.fullmatch(r"[a-z0-9_-]{1,32}", name) is not None)
    check(f"/{name} description", 1 <= len(c["description"]) <= 100)
    check(f"/{name} options", all(1 <= len(d) <= 100 for d in c["options"].values()))
check("messages say folder, not box", "box" not in str([discord_posts.guide(), discord_posts.REPLIES, discord_posts.UPLOADER_FIX, discord_posts.TITLES, discord_posts.COMMANDS]))
check("agreed command names", set(discord_posts.COMMANDS) == {"newfolder", "run", "status", "rename", "quit", "sheet", "update",
                                                     "health", "summary"})

# Uploads that arrived after /run started are called out on the done card.
late = discord_posts.done_card("Q", CAR, 5, 5, "f.xlsx", late=2)["embeds"][0]["description"]
check("done card warns of late uploads", "2 uploads arrived after /run started" in late and "/run** again" in late)
check("done card: no warning without late uploads", "arrived after" not in discord_posts.done_card("Q", CAR, 5, 5, "f.xlsx")["embeds"][0]["description"])

# Upkeep: the warnings, /health and the weekly summary all fit and say the numbers.
import datetime as dt  # noqa: E402
fits("disk warning", discord_posts.disk_warning(1.2, 4))
fits("ebay warning", discord_posts.ebay_warning(4100, 5000))
check("ebay warning says how many", "4100 of 5000" in discord_posts.ebay_warning(4100, 5000)["embeds"][0]["description"])
rows = [("OpenRouter", True, "key works, $4.20 credit left"), ("eBay", False, "eBay sign-in failed: HTTP 401"),
        ("Disk", None, "can't be read")]
fits("health", discord_posts.health_card(rows))
check("health: a problem is red and named", discord_posts.health_card(rows)["embeds"][0]["color"] == discord_posts.RED
      and "eBay sign-in failed" in discord_posts.health_card(rows)["embeds"][0]["description"])
check("health: all good is green", discord_posts.health_card(rows[:1])["embeds"][0]["color"] == discord_posts.GREEN)
start = dt.datetime(2026, 11, 16)
week = {"whole_week": False, "start": start, "end": start + dt.timedelta(days=2, hours=9), "cost": 0.42, "runs": 12,
        "parts": 431, "priced": 388, "partid_cost": 0.02, "partid_photos": 14, "updates": 2, "change": 18, "all_time": 3.5,
        "last": {"cost": 0.356, "runs": 9}, "days": [{"day": "Mon 16 Nov", "runs": 5, "parts": 200, "cost": 0.2},
                                                     {"day": "Tue 17 Nov", "runs": 7, "parts": 231, "cost": 0.22}]}
fits("summary so far", discord_posts.summary_card(week, 3.21))
d = discord_posts.summary_card(week, 3.21)["embeds"][0]["description"]
check("summary: cost, runs, change, updates, key total, a line per day",
      all(t in d for t in ("cost **$0.420** this week so far", "**12 runs**", "**18% higher** than the same days last week",
                           "**2 updates**", "key has spent **$3.21**", "Mon 16 Nov", "Tue 17 Nov")))
done = discord_posts.summary_card({**week, "whole_week": True, "end": start + dt.timedelta(days=7), "change": -25}, None)
check("weekly summary: the whole week, lower, own log when OpenRouter can't say",
      all(t in done["embeds"][0]["description"] for t in ("Mon 16 Nov to Sun 22 Nov", "**25% lower** than the week before",
                                                          "BEAR's own log adds up to **$3.50**")))
check("summary: nothing last week", "nothing to compare with" in
      discord_posts.summary_card({**week, "change": None, "last": {"cost": 0, "runs": 0}})["embeds"][0]["description"])
fits("summary, a full week of big numbers", discord_posts.summary_card({**week, "days": [{"day": "Sun 15 Nov", "runs": 999, "parts": 99999,
                                                                               "cost": 123.45}] * 7}, 99999.0))

# Renaming: every state fits, the offer says when it closes, the done card names the zips.
fits("stopped", discord_posts.stopped_card("Q184", test_mode=True))
fits("stopped by a restart", discord_posts.stopped_card("Q184", test_mode=True, restarted=True))
restart = discord_posts.stopped_card("Q184", restarted=True)["embeds"][0]
check("restart card says what happened", "Stopped by a restart" in restart["title"] and "**/run**" in restart["description"])
check("restart card says folder, not box", "box" not in str(restart) and "folder" in restart["description"])
for state in ("offer", "skipped", "stopped", "nothing", "waiting", "saving", "posting", "done"):
    fits(f"rename {state}", discord_posts.rename_card(state, "MYSKU", "Q184", deadline=100, photos=40, got=10, zips=3,
                                             first="MYSKU-1.jpg", last="MYSKU-40.jpg", others=2,
                                             too_big=[f"MYSKU-{i}.jpg" for i in range(30)], test_mode=True))
check("offer shows the deadline", "<t:100:R>" in discord_posts.rename_card("offer", deadline=100)["embeds"][0]["description"])
done = discord_posts.rename_card("done", "MYSKU", "Q184", photos=6, zips=2, first="MYSKU-1.jpg", last="MYSKU-6.jpg")["embeds"][0]
check("done names the photos", "`MYSKU-1.jpg` to `MYSKU-6.jpg`" in done["description"] and "2 zips" in done["description"])
check("rename cards carry the tag", all(discord_posts.TAG in discord_posts.rename_card(s, "S", "Q", photos=1, zips=1, first="S-1.jpg",
                                                                  last="S-1.jpg")["embeds"][0]["title"]
                                        for s in ("skipped", "stopped", "nothing", "waiting", "saving", "posting", "done")))
check("zip line", discord_posts.zip_post("MYSKU-1.zip", 1, 2, "MYSKU-1.jpg", "MYSKU-14.jpg")["content"].endswith(
    "**MYSKU-1.zip** (1 of 2): `MYSKU-1.jpg` to `MYSKU-14.jpg`"))
try:
    discord_posts.rename_card("bogus")
    fails.append("unknown rename state accepted")
except ValueError:
    pass

# GLOSSARY.md: say "test mode", not the old name. The setting stays BEAR_SIM.
# The old name is built here so this file does not contain the words it is looking for.
# The code name is the same word: a function, argument or flag called that is what the next
# change copies, and the phrase comes back with it. Older usage-log lines are read in
# upkeep.simulated, which builds the old field name the same way, so this file can keep
# looking for the whole word.
old_phrase = "de" + "v mode"
old_word = "de" + "v"
# Only the files git tracks: on the server BEAR's folder also holds the installed libraries (.venv).
tracked = subprocess.run(["git", "-C", str(ROOT), "ls-files", "*.py"], capture_output=True,
                         text=True, check=True).stdout.splitlines()
for path in (ROOT / name for name in tracked):
    for n, line in enumerate(path.read_text(errors="ignore").splitlines(), 1):
        low = line.lower()
        if old_phrase in low:
            check(f"{path.relative_to(ROOT)}:{n} says {old_phrase!r}. Say test mode. The setting stays BEAR_SIM", False)
        elif re.search(r"\b" + old_word + r"\b", line):
            check(f"{path.relative_to(ROOT)}:{n} names it {old_word!r}. Call it test_mode. "
                  "The setting stays BEAR_SIM. An old usage-log line is read in upkeep.simulated", False)

if fails:
    print("\n".join("FAIL " + f for f in fails))
    sys.exit(1)
print("discord look: all checks passed")
