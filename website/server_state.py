"""What the BEAR website shows about the server, read from disk: every run (its spreadsheet's lines, its
call log, its photos), the usage log, the eBay call counts, the disk, and whether the Discord bot is up.
It only reads, and it never reads or returns a key: the only settings it passes on are SETTINGS.

A run is a folder <storage>/<where>/<folder>-<YYYYmmdd-HHMMSS>/ (bot.py new_dir). <where> is the car
channel ("<channel slug>-<channel id>").
"""
import html, json, re, shutil, subprocess, sys, time, zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "discordbot"))
sys.path.insert(0, str(REPO / "run_steps"))
import folders as fo  # noqa: E402
import heartbeat as hb  # noqa: E402  (the .env reader the bot uses)
import upkeep as up  # noqa: E402

# Folders in <storage> that hold no runs. website/ holds the BEAR website's runs, and its folders and
# notes in website/folders/ and website/running/ (website_folders.py, process_folder.py).
NOT_RUNS = {"part-id", "renames", "running", "run-slots", "shadow", "test-set", "usage"}
# The only settings the page sees (none of them is secret).
SETTINGS = ("BEAR_RUN_CAP_USD", "BEAR_EBAY_DAILY_LIMIT", "BEAR_SIM", "BEAR_KEEP_DAYS")
RUN_NAME = re.compile(r"^(?P<folder>.+)-(?P<date>\d{8})-(?P<time>\d{6})(?:-\d+)?$")
CHANNEL_NAME = re.compile(r"^(?P<name>.+)-(?P<id>\d{15,})$")
CELL = re.compile(r'<c r="([A-Z]+)\d+"([^>]*?)(?:/>|>(.*?)</c>)', re.S)
VALUE = re.compile(r"<t[^>]*>(.*?)</t>|<v>(.*?)</v>", re.S)
ROW = re.compile(r'<row r="(\d+)"[^>]*>(.*?)</row>', re.S)
CODE = re.compile(r"\bBEAR-([A-Z]\d\d)\b")
# run_steps/write_spreadsheet.py's cell styles: 4, 5, 9 shade possible-match lines; 6, 7, 8 null part ID lines.
MATCH_STYLES, NULL_STYLES = {4, 5, 9}, {6, 7, 8}
MATCH_WINDOW = 120   # a usage log line can't come from a run that started more than this many seconds after it


def settings():
    return {name: v for name in SETTINGS if (v := hb.setting(name)) is not None}


def read_jsonl(path):
    rows = []
    try:
        with open(path, errors="replace") as f:
            for line in f:
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    pass
    except OSError:
        pass
    return rows


def sheet_lines(path):
    """The Parts tab of a results.xlsx: one dict per line, in sheet order; None if it can't be read."""
    try:
        with zipfile.ZipFile(path) as z:
            xml = z.read("xl/worksheets/sheet1.xml").decode("utf-8", "replace")
    except (OSError, KeyError, zipfile.BadZipFile):
        return None
    lines = []
    for number, body in ROW.findall(xml):
        if number == "1":
            continue
        cells, style = {}, 0
        for col, attrs, inner in CELL.findall(body):
            s = re.search(r' s="(\d+)"', attrs)
            if col == "A" and s:
                style = int(s.group(1))
            v = VALUE.search(inner or "")
            cells[col] = html.unescape((v.group(1) or v.group(2) or "") if v else "")
        info = cells.get("A", "")
        if "FAILED" in info:
            kind = "failed"
        elif style in MATCH_STYLES:
            kind = "match"
        elif style in NULL_STYLES:
            kind = "null"
        else:
            kind = "priced"
        try:
            price = float(cells.get("B", ""))
        except ValueError:
            price = None
        lines.append({"info": info, "price": price, "category": cells.get("C", ""),
                      "url": cells.get("D", ""), "image": cells.get("E", ""), "kind": kind})
    return lines


def spend_of(rows):
    """A call log's model and Jev calls added up: cost (US dollars), calls and tokens, overall and per
    model. Its eBay searches cost nothing and are not model calls: they are only counted, in ebay."""
    out = {"cost": 0.0, "calls": 0, "tokens": 0, "models": {}, "ebay": 0}
    for r in rows:
        if r.get("kind") == "ebay":
            out["ebay"] += 1
            continue
        cost = r.get("cost") if isinstance(r.get("cost"), (int, float)) else 0.0
        tokens = sum(r.get(k) or 0 for k in ("prompt_tokens", "completion_tokens", "reasoning_tokens")
                     if isinstance(r.get(k), (int, float)))
        m = out["models"].setdefault(r.get("model") or "unknown", {"cost": 0.0, "calls": 0, "tokens": 0})
        for total in (out, m):
            total["cost"] += cost
            total["calls"] += 1
            total["tokens"] += tokens
    return out


CALL_FIELDS = ("t", "kind", "model", "cost", "step", "photo", "why", "tag", "found", "error", "secs", "saved", "reused")


def call_log(run_dir):
    """A run's call log (spend.jsonl) for the page: every line, oldest first, and the lines added up
    per step and per part photo (cost, model calls, eBay searches, seconds), costliest first. Lines
    with no step (from before the log said it) or no photo (calls for the whole folder) are put under
    "not recorded" and "whole folder"."""
    calls = [{k: r[k] for k in CALL_FIELDS if r.get(k) is not None}
             for r in read_jsonl(Path(run_dir) / "spend.jsonl")]

    def added_up(field, missing):
        totals = {}
        for r in calls:
            s = totals.setdefault(r.get(field) or missing, {"cost": 0.0, "calls": 0, "ebay": 0, "secs": 0.0})
            s["cost"] += r.get("cost") if isinstance(r.get("cost"), (int, float)) else 0.0
            s["ebay" if r.get("kind") == "ebay" else "calls"] += 1
            s["secs"] += r.get("secs") if isinstance(r.get("secs"), (int, float)) else 0.0
        return sorted(({"name": k, **v} for k, v in totals.items()), key=lambda s: -s["cost"])
    return {"calls": calls, "steps": added_up("step", "not recorded"), "photos": added_up("photo", "whole folder")}


def run_dirs(storage):
    """(where, run folder name) for every run kept in storage."""
    storage = Path(storage)
    try:
        wheres = sorted(p for p in storage.iterdir() if p.is_dir() and p.name not in NOT_RUNS)
    except OSError:
        return
    for where in wheres:
        for run in sorted(where.iterdir()):
            if run.is_dir() and RUN_NAME.match(run.name):
                yield where.name, run.name


def run_path(storage, run_id):
    """The folder of a run id ("<where>/<run>") as snapshot() gives it, or None for anything else:
    an id from the page is never trusted as a path."""
    where, _, name = str(run_id).partition("/")
    if (where, name) not in set(run_dirs(storage)):
        return None
    return Path(storage) / where / name


def bot_state():
    """systemd's word for the Discord bot: active, inactive, failed ... or unknown off the server."""
    try:
        return subprocess.run(["systemctl", "is-active", "bear-bot"], capture_output=True, text=True,
                              timeout=10).stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def same_place(logged, where):
    """True when a usage log line's channel ("<channel name>-<id>") is this run's place: the run's folder
    name uses the channel's slug, so channels are matched by their id."""
    a, b = CHANNEL_NAME.match(str(logged or "")), CHANNEL_NAME.match(where)
    return logged == where or bool(a and b and a.group("id") == b.group("id"))


def going_now(storage):
    """Run ids of the runs working now: a website run's note names its run; a bot note names only its
    car channel, whose newest run is the one working."""
    storage, going = Path(storage), set()
    for note in (storage / "website" / "running").glob("*.json"):
        try:
            going.add(json.loads(note.read_text())["run"])
        except (OSError, ValueError, KeyError):
            pass
    channels = {p.stem for p in (storage / "running").glob("*.json")}
    newest = {}
    for where, name in run_dirs(storage):
        c = CHANNEL_NAME.match(where)
        if c and c.group("id") in channels:
            newest[where] = max(newest.get(where, name), name, key=lambda n: (RUN_NAME.match(n).group("date", "time"), n))
    return going | {f"{w}/{n}" for w, n in newest.items()}


def runs(storage, usage):
    """Every run, newest first. Each is matched to its line in the usage log (same place, same folder,
    the first line after the run started), which has the folder's name exactly as typed. A website run
    also has run.json (process_folder.py): its name and car as typed, and how it ended."""
    finished = [u for u in usage if u.get("kind") == "run"]
    going = going_now(storage)
    used, out = set(), []
    for where, name in run_dirs(storage):
        d = Path(storage) / where / name
        dir_folder = RUN_NAME.match(name).group("folder")
        spend_rows = read_jsonl(d / "spend.jsonl")
        times = [r["t"] for r in spend_rows if isinstance(r.get("t"), (int, float))]
        try:
            started = min(times) if times else (d / "photos.tsv").stat().st_mtime
        except OSError:
            started = d.stat().st_mtime
        record = None
        for i, u in enumerate(finished):
            if i in used or not same_place(u.get("channel"), where) or fo.file_name(str(u.get("folder") or "")) != dir_folder:
                continue
            if u.get("t", 0) >= started - MATCH_WINDOW and (record is None or u["t"] < finished[record]["t"]):
                record = i
        if record is not None:
            used.add(record)
        u = finished[record] if record is not None else {}
        try:
            info = json.loads((d / "run.json").read_text())
        except (OSError, ValueError):
            info = {}
        lines = sheet_lines(d / "results" / "results.xlsx")
        photos = sorted(p.name for p in (d / "photos").iterdir()) if (d / "photos").is_dir() else []
        try:
            codes = set(CODE.findall((d / "bear.log").read_text(errors="replace")))
        except OSError:
            codes = set()
        codes |= {c.removeprefix("BEAR-") for c in [info.get("problem"), *info.get("warnings", [])] if c}
        problem = info.get("problem")
        c = CHANNEL_NAME.match(where)
        out.append({
            "id": f"{where}/{name}", "folder": info.get("folder") or u.get("folder") or dir_folder,
            "channel": c.group("name") if c else where, "test_channel": where.startswith("test-"),
            "car": info.get("car"), "website_folder": info.get("website_folder"),
            "started": started, "finished": u.get("t"), "outcome": info.get("outcome") or u.get("outcome"),
            "going": f"{where}/{name}" in going,
            "problem": {"code": problem, "meaning": fo.ERRORS.get(problem, ("",))[0]} if problem else None,
            "parts": u.get("parts"), "priced": u.get("priced"), "test_mode": up.simulated(u),
            "spend": spend_of(spend_rows), "lines": lines, "has_sheet": lines is not None,
            "photos": photos, "error_codes": sorted(codes),
        })
    out.sort(key=lambda r: r["started"], reverse=True)
    return out


def ebay_days(cache):
    """{day: eBay calls}: run_steps/ebay_and_ai.py adds one byte per call to that day's file."""
    days = {}
    try:
        for f in Path(cache).iterdir():
            m = re.fullmatch(r"calls-ebay-(\d{4}-\d{2}-\d{2})\.count", f.name)
            if m:
                days[m.group(1)] = f.stat().st_size
    except OSError:
        pass
    return days


def snapshot(storage, cache):
    """Everything the page shows, as one JSON-ready dict."""
    storage = Path(storage)
    usage = read_jsonl(storage / "usage" / "usage.jsonl")
    updates = [u for u in usage if u.get("kind") == "update"]
    try:
        disk = shutil.disk_usage(storage)
        free, total = disk.free, disk.total
    except OSError:
        free = total = None
    running = going_now(storage)
    return {
        "now": time.time(), "bot": bot_state(), "running": sorted(running),
        "version": updates[-1].get("version") if updates else None,
        "updated": updates[-1].get("t") if updates else None,
        "settings": settings(),
        "disk": {"free": free, "total": total},
        "ebay_calls": ebay_days(cache), "ebay_today": time.strftime("%Y-%m-%d", time.gmtime()),
        "usage_runs": [u for u in usage if u.get("kind") == "run"],
        "part_id_spend": spend_of(read_jsonl(storage / "part-id" / "spend.jsonl")),
        "runs": runs(storage, usage),
    }


def thumb(path, size=240):
    """A small JPEG of one part photo, the right way up."""
    import io
    from PIL import Image, ImageOps
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((size, size))
        out = io.BytesIO()
        im.save(out, "JPEG", quality=80)
        return out.getvalue()
