"""Discord BEAR: renaming a folder's photos to SKU-1, SKU-2 ... and zipping them for Discord.
Separate from BEAR: it never reads 💸 flags and BEAR never sees these files. Kept free of
discord.py so it can be tested offline (tests/test_discord_offline.py); bot.py does the Discord side.

Messages are the same shapes as in folders.py.
"""
import zipfile
from datetime import datetime
from pathlib import PurePath

# Folder names and SKUs: whatever the owner types, kept exactly (owner, 2026-12-01: never restrict or
# change them again). The only limit is length, because a file name can't be longer than 255 bytes.
NAME_MAX_BYTES = 200
# The few characters a file name can't hold (on the server, a Mac or Windows) become their
# look-alikes, so the file still reads the same: Q1/2 -> Q1／2. Nothing else is touched.
LOOK_ALIKE = str.maketrans({"/": "\uff0f", "\\": "\uff3c", ":": "\uff1a", "*": "\uff0a", "?": "\uff1f",
                            '"': "\uff02", "<": "\uff1c", ">": "\uff1e", "|": "\uff5c"})
# Any photo, not only the ones BEAR reads: renaming doesn't open them.
IMAGE_EXT = (".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".gif", ".bmp", ".tif", ".tiff", ".avif")
# A zip entry costs its file plus two headers holding the name (local + central directory);
# the zip ends with a 22-byte record. SPARE covers anything Discord adds to the upload.
ENTRY_BYTES, END_BYTES, SPARE = 76, 22, 64 * 1024


def is_image(att):
    ext = PurePath(att.filename).suffix.lower()
    return ext in IMAGE_EXT or (getattr(att, "content_type", None) or "").startswith("image/")


def all_photos(messages):
    """([(message, attachment)] for every photo people posted, oldest first, in the order Discord
    shows them within a message; how many other files were left out). Reactions don't matter."""
    picks, other = [], 0
    for msg in messages:
        if msg.author.bot:
            continue
        for att in msg.attachments:
            if is_image(att):
                picks.append((msg, att))
            else:
                other += 1
    return picks, other


def name_problem(name):
    """Why a folder name or SKU can't be used ("empty" or "too_long"), else None. Anything else goes."""
    if not name or not name.strip():
        return "empty"
    if len(file_name(name).encode()) > NAME_MAX_BYTES:
        return "too_long"
    return None


def file_name(name):
    """The name as it goes in a file name: exactly as typed, except a character no file name can
    hold becomes its look-alike and invisible control characters are dropped."""
    return "".join(ch for ch in name.translate(LOOK_ALIKE) if ch.isprintable())


def new_name(sku, i, filename):
    """MYSKU-1.jpg: the SKU, the photo's number from the start of the folder, its own extension."""
    ext = PurePath(filename).suffix.lower() or ".jpg"
    return f"{file_name(sku)}-{i}{ext}"


def zip_name(sku, n):
    """MYSKU-1.zip, MYSKU-2.zip ... always numbered, even when there is only one."""
    return f"{file_name(sku)}-{n}.zip"


def plan_zips(files, limit):
    """Split [(name, bytes)] in order into zips that each fit Discord's upload limit.
    Returns ([[index, ...] per zip], [index of each photo too big for any zip])."""
    room = limit - END_BYTES - SPARE
    zips, too_big, cur, used = [], [], [], 0
    for i, (name, size) in enumerate(files):
        cost = size + ENTRY_BYTES + 2 * len(name.encode())
        if cost > room:
            too_big.append(i)
            continue
        if cur and used + cost > room:
            zips.append(cur)
            cur, used = [], 0
        cur.append(i)
        used += cost
    if cur:
        zips.append(cur)
    return zips, too_big


def write_zip(path, files):
    """Write [(file on disk, name in the zip)] as a zip. Stored, not compressed: photos are already
    compressed, so squeezing them only costs CPU. zipfile copies each file in chunks, so memory
    stays small whatever the photo sizes."""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as z:
        for src, arc in files:
            z.write(src, arc)


def log_line(channel, folder, sku, outcome, photos=0, zips=0, where=""):
    """One line of rename_photos.log (tab separated): when, channel, folder, SKU, what happened, photos,
    zips, where the job's files are."""
    stamp = datetime.now().astimezone().isoformat(timespec="seconds")
    return "\t".join(str(x) for x in (stamp, channel, folder or "-", sku or "-", outcome, photos, zips, where)) + "\n"
