"""Discord BEAR: the bot's own rules (folders, which photos BEAR gets, file names, error codes), kept free of
discord.py so they can be tested offline (tests/test_discord_offline.py).

Messages are anything shaped like a discord.py Message: .author (.id, .bot), .attachments
(.filename, .content_type), .reactions (.emoji), .created_at, .jump_url, .content.
"""
import re, zipfile
from datetime import datetime, timezone
from pathlib import PurePath

from discord_posts import shown
from rename_photos import IMAGE_EXT, file_name, is_image, name_problem  # noqa: F401  (name_problem: bot.py)

# Any folder name (see rename_photos.NAME_MAX_BYTES), written with its markdown characters escaped
# (discord_posts.shown) so it shows exactly as typed; read back by undoing that.
MARKER = re.compile(r"^\N{FILE FOLDER} Folder \*\*(.+)\*\*$")
PHOTO_EXT = (".jpg", ".jpeg", ".png", ".webp")   # same as run_steps/ebay_and_ai.py PHOTO_EXT
ZIP_EXT = (".zip",)
# Limits on what one uploaded zip may unpack to, so a broken or hostile zip can't fill the disk.
ZIP_MAX_PHOTOS, ZIP_MAX_PHOTO_BYTES, ZIP_MAX_BYTES = 500, 60 * 1024 * 1024, 600 * 1024 * 1024

# code: (what went wrong, how to fix it). D = Discord side, N = name model, K = credit, R = anything else.
ERRORS = {
    "BEAR-D01": ("The channel has no topic, so BEAR doesn't know the car.",
                 "Put the vehicle text in the channel topic (make first, e.g. FORD FIESTA MK7 2012 1.4 DIESEL), then /run again."),
    "BEAR-D02": ("/run was used but no folder was started in this channel.",
                 "Use /newfolder first, upload the photos, then /run."),
    "BEAR-D03": ("There are no photos in the folder.",
                 "Upload the part-number photos below the folder marker, then /run again."),
    "BEAR-D05": ("A photo in the folder is a type BEAR can't read (e.g. HEIC).",
                 "Re-upload it as JPG, PNG or WEBP, delete the original, then /run again."),
    "BEAR-D06": ("A photo in the folder couldn't be downloaded from Discord.",
                 "/run again. If it keeps failing, re-upload that photo."),
    "BEAR-D07": ("The photos couldn't be renamed: one didn't download, or a zip couldn't be posted.",
                 "/rename again with the same SKU. If it keeps failing, re-upload that photo or look at the bot's log."),
    "BEAR-D08": ("A zip in the folder couldn't be opened, or unpacks to more than BEAR takes "
                 f"({ZIP_MAX_PHOTOS} photos, {ZIP_MAX_BYTES // 2**20} MB).",
                 "Make the zip again and re-upload it, delete the old one, then /run again. The old zip is kept on the server."),
    "BEAR-N01": ("The name model is rate limited (BEAR already retried only the names, twice).",
                 "Wait a few minutes and /run again, or set BEAR_NAME_MODEL in the server's .env to another name model."),
    "BEAR-N02": ("The name model is not responding (BEAR already retried only the names, twice).",
                 "/run again later, or set BEAR_NAME_MODEL in the server's .env to another name model."),
    "BEAR-N03": ("The name model gave part names BEAR can't use (BEAR already retried only the names, twice).",
                 "Set BEAR_NAME_MODEL in the server's .env to another name model, then /run again."),
    "BEAR-K01": ("OpenRouter refused: out of credit or the key's spend cap was reached (HTTP 402).",
                 "Top up OpenRouter or raise the key's cap, then /run again."),
    "BEAR-K02": ("BEAR's own spend cap for one folder was reached, so some parts were not priced.",
                 "Raise BEAR_RUN_CAP_USD in the server's .env, then /run again."),
    "BEAR-V01": ("BEAR's final check flagged rows in the spreadsheet it couldn't confirm (e.g. a part number that doesn't "
                 "match what was read off the photo, a price it couldn't read, or a title over eBay's 80 characters). "
                 "The spreadsheet was posted.",
                 "Check the flagged rows below in the spreadsheet before listing them; the attached log has the full report."),
    "BEAR-E01": ("Most parts weren't priced because eBay, Jev or a model was down or failing during the run.",
                 "/run again later (the photos are saved). If it keeps happening, the log and trace.json say which service failed."),
    "BEAR-T01": ("The BEAR run took too long and was stopped.",
                 "/run again. If it happens again, the owner looks at the log."),
    "BEAR-R01": ("The BEAR run failed.",
                 "The owner looks at the attached log."),
}


class FolderError(Exception):
    """/run can't go ahead: one of the BEAR-D codes, with the messages it is about."""

    def __init__(self, code, detail=""):
        super().__init__(code)
        self.code, self.detail = code, detail


def marker(name):
    return f"\N{FILE FOLDER} Folder **{shown(name)}**"


def marker_name(msg, bot_id):
    """The folder name if msg is one of this bot's /newfolder markers, else None."""
    if msg.author.id != bot_id:
        return None
    m = MARKER.match(msg.content or "")
    return re.sub(r"\\(.)", r"\1", m.group(1)) if m else None


def split_folder(newest_first, bot_id):
    """(folder name, marker message, messages after it oldest first) from channel history read
    newest first; (None, None, []) if no folder was started."""
    after = []
    for msg in newest_first:
        name = marker_name(msg, bot_id)
        if name:
            return name, msg, after[::-1]
        after.append(msg)
    return None, None, []


def is_photo(att):
    return PurePath(att.filename).suffix.lower() in PHOTO_EXT


def is_zip(att):
    return PurePath(att.filename).suffix.lower() in ZIP_EXT


def part_photos(messages):
    """[(message, attachment)] for every photo and zip of photos people posted, oldest first, in the
    order Discord shows them within a message. Each photo is a part: only part-number photos are
    uploaded (no 💸 needed); a zip stands for the photos in it (zip_photos).
    Raises FolderError D05 for an image BEAR can't read (HEIC), D03 if there are no photos or zips.
    Bot messages (so the bot's own /rename zips) and other files (videos, PDFs) are left out."""
    picks, unreadable = [], []
    for msg in messages:
        if msg.author.bot:
            continue
        for att in msg.attachments:
            if is_photo(att) or is_zip(att):
                picks.append((msg, att))
            elif is_image(att):
                unreadable.append((msg, att.filename))
    if unreadable:
        raise FolderError("BEAR-D05", "\n".join(f"{fn}: {m.jump_url}" for m, fn in unreadable))
    if not picks:
        raise FolderError("BEAR-D03")
    return picks


def taken_order(open_photo):
    """Sort key for when a photo was taken (EXIF DateTimeOriginal, with its fraction of a second);
    open_photo() gives its path or open file. A photo that doesn't say, or can't be opened, sorts
    after every photo that does."""
    from PIL import ExifTags, Image
    try:
        with Image.open(open_photo()) as im:
            exif = im.getexif().get_ifd(ExifTags.IFD.Exif)
        when = str(exif.get(ExifTags.Base.DateTimeOriginal) or "")
        if when.startswith(("1", "2")):   # a camera with no clock writes blanks or zeros
            return 0, when, str(exif.get(ExifTags.Base.SubsecTimeOriginal) or "")
    except Exception:
        pass                              # whatever is wrong with it shows when it is unpacked or read
    return 1, "", ""


def zip_photos(path, label):
    """The photos inside the zip at path, in the order they were taken (taken_order; those with no time
    taken come last, as they are stored in the zip), skipping folders and Mac/Windows clutter
    (__MACOSX, ._x, .DS_Store).
    label is how the zip is named in errors. Raises FolderError D08 if it can't be opened or is
    too big, D05 if it holds an image BEAR can't read (HEIC). A zip with no photos gives []."""
    try:
        with zipfile.ZipFile(path) as z:
            infos = z.infolist()
    except (zipfile.BadZipFile, OSError, ValueError) as e:
        raise FolderError("BEAR-D08", f"{label}: {type(e).__name__}: {e}")
    photos, unreadable = [], []
    for info in infos:
        name = PurePath(info.filename)
        if info.is_dir() or "__MACOSX" in name.parts or name.name.startswith("."):
            continue
        ext = name.suffix.lower()
        if ext in PHOTO_EXT:
            photos.append(info)
        elif ext in IMAGE_EXT:
            unreadable.append(info.filename)
    if unreadable:
        raise FolderError("BEAR-D05", "\n".join(f"{label}: {n}" for n in unreadable))
    if (len(photos) > ZIP_MAX_PHOTOS or any(i.file_size > ZIP_MAX_PHOTO_BYTES for i in photos)
            or sum(i.file_size for i in photos) > ZIP_MAX_BYTES):
        raise FolderError("BEAR-D08", f"{label}: {len(photos)} photos, "
                                      f"{sum(i.file_size for i in photos) // 2**20} MB unpacked")
    with zipfile.ZipFile(path) as z:
        photos.sort(key=lambda i: taken_order(lambda: z.open(i)))   # stable
    return [i.filename for i in photos]


def unzip_photo(path, member, dest, label):
    """Copy one photo (a name zip_photos gave) out of the zip at path to dest. The zip itself is
    left as it is. Raises FolderError D08 if it can't be read or is bigger than its header said."""
    try:
        with zipfile.ZipFile(path) as z, z.open(member) as src, open(dest, "wb") as out:
            while chunk := src.read(1024 * 1024):
                out.write(chunk)
                if out.tell() > ZIP_MAX_PHOTO_BYTES:
                    raise zipfile.BadZipFile("photo bigger than its header says")
    except (zipfile.BadZipFile, OSError, ValueError, KeyError, RuntimeError) as e:
        raise FolderError("BEAR-D08", f"{label}: {member}: {type(e).__name__}: {e}")


def seconds_since_last_upload(messages, now=None):
    """Seconds since the newest message with a file, or None if there is none."""
    times = [m.created_at for m in messages if m.attachments and not m.author.bot]
    if not times:
        return None
    return max(0.0, ((now or datetime.now(timezone.utc)) - max(times)).total_seconds())


def photo_name(i, filename):
    """001.jpg, 002.webp ... BEAR reads row order from the first number in the name, so the
    Discord name (IMG_4821.jpg, image0.jpg) is never kept."""
    return f"{i:03d}{PurePath(filename).suffix.lower()}"


def one_line(car):
    """The car on one line. BEAR's result lines are one line each with | between the fields, so a car
    typed over two lines or with a | in it would break every row of the spreadsheet: line breaks and
    | become spaces."""
    return " ".join(car.replace("|", " ").split())


def slug(text, words=None):
    parts = re.findall(r"[a-z0-9]+", text.lower())
    return "-".join(parts[:words] if words else parts) or "car"


def xlsx_name(folder):
    """The folder's name exactly as typed, then .xlsx: Q184.xlsx. Never change this."""
    return f"{file_name(folder)}.xlsx"


def count_results(agent2_text):
    """(photos, priced) from agent2_results.md."""
    rows = [l for l in agent2_text.splitlines() if l.strip()]
    return len(rows), sum(1 for l in rows if " | FAILED | " not in l)


NAME_FAIL = re.compile(r"^(.+?) (is unavailable|gave an unusable answer|gave a name BEAR can't use)", re.M)


NAME_CODES = ("BEAR-N01", "BEAR-N02", "BEAR-N03")


def classify(log):
    """The error code for a failed run, from its log (the same codes as the old web page)."""
    if "OpenRouter HTTP 402" in log:
        return "BEAR-K01"
    if "spend cap reached" in log:
        return "BEAR-K02"
    m = NAME_FAIL.search(log)
    if m and m.group(2) == "is unavailable":
        return "BEAR-N01" if re.search(r"HTTP 429|rate.?limit", log[m.start():], re.I) else "BEAR-N02"
    if m:
        return "BEAR-N03"
    return "BEAR-R01"


def partial_problem(trace_text):
    """A code for a run that finished but lost parts to running out of money, else None.
    run.py turns those errors into FAILED rows, so they only show in trace.json."""
    if "OpenRouter HTTP 402" in trace_text:
        return "BEAR-K01"
    if "spend cap reached" in trace_text:
        return "BEAR-K02"
    return None


VALIDATOR = re.compile(r"^validator exit (\d+)", re.M)


def validator_problem(log):
    """(BEAR-V01, the flagged rows) when the final check (run_steps/final_check.py, run by
    run_steps/build_lines.py) found rows it couldn't confirm, else (None, "")."""
    m = VALIDATOR.search(log)
    if not m or m.group(1) != "2":   # 2 = rows flagged; anything else is not a verdict on the rows
        return None, ""
    flagged, row, file_level = [], "", False
    for line in log[m.end():].splitlines():
        if line.startswith("Line (image="):
            row, file_level = line.strip(), False
        elif line.startswith("File-level issues"):
            file_level = True
        elif "[MARKED]" in line:
            flagged.append(f"{row} {line.split('[MARKED]', 1)[1].strip()}".strip())
        elif file_level and line.strip().startswith("- "):
            flagged.append(line.strip())
    return "BEAR-V01", "\n".join(flagged) or log[m.start():][:1200]


OUTAGE = re.compile(r" \| FAILED \| [^|]*\| [^|]*Unavailable\s*$")   # eBay Lookup / Jev / Model ... Unavailable


def outage_problem(agent2_text):
    """BEAR-E01 when most rows (more than half) failed because a service was down, not because of
    the photos: the run still ends green with its spreadsheet, so this says why so little was priced."""
    rows = [l for l in agent2_text.splitlines() if l.strip()]
    down = sum(1 for l in rows if OUTAGE.search(l))
    return "BEAR-E01" if rows and down * 2 > len(rows) else None

