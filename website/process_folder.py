"""Processing a website folder: what /run does for a Discord folder, for a folder made on the BEAR website.

A run is made like a Discord run (start_bear.py): <storage>/website/<folder>-<YYYYmmdd-HHMMSS>/ with
photos/ (001.jpg ... linked to the folder's own photos, not copied), photos.tsv (each photo's name as
uploaded), bear.log, spend.jsonl and results/. run.json beside them keeps what the run was given and
how it ended: the folder's name and car exactly as typed, the folder's id, and the error code if any.
Every run goes in the usage log under the place "website", like a car channel's.

It waits for one of BEAR_MAX_RUNS places, shared with the Discord bot. While it works it keeps a note in
<storage>/website/running/<folder id>.json, so the nightly update waits for it; a restart cuts a run
off, and the next start marks it stopped (stopped_by_restart).
"""
import asyncio, json, logging, os, shutil, time, traceback
from pathlib import Path

import server_state  # noqa: F401  (puts discordbot/ on the path)
import folders as fo
import heartbeat as hb
import start_bear as sb
import upkeep as up
import website_folders as wf

log = logging.getLogger("bear-web")
PLACE = "website"   # where website runs are kept, and their place in the usage log
NAME_RETRY_WAITS = (60, 180)   # the same as the bot: a name-model failure is retried after these many seconds


def whole_number(name, default):
    v = hb.setting(name)
    return int(v) if v and v.isdigit() else default


def write_json(path, data):
    tmp = path.with_name(path.name + ".new")
    tmp.write_text(json.dumps(data, indent=1))
    os.replace(tmp, path)


class Runs:
    """The website folders going now: {folder id: {"state", "since", "run", "parts"}}."""

    def __init__(self, storage, slots, waits=NAME_RETRY_WAITS, ended=None):
        """ended(): called each time a run ends, so what the page is sent can be read again."""
        self.storage, self.slots, self.waits, self.ended = Path(storage), slots, waits, ended
        self.going, self.tasks = {}, set()
        self.notes = self.storage / PLACE / "running"

    def start(self, fid):
        """Start processing the folder; Problem if it can't. Returns the new run's id."""
        folder = wf.load(self.storage, fid)
        if fid in self.going:
            raise wf.Problem("This folder is already being processed", 409)
        if not folder["photos"]:
            raise wf.Problem("Add part photos to the folder first" if not folder["photos_cleared"] else
                             "This folder's photos were deleted from the server: upload them again")
        run_dir = sb.new_dir(self.storage / PLACE, fo.file_name(folder["name"]))
        (run_dir / "photos").mkdir(parents=True)
        src = wf.folder_dir(self.storage, fid) / "photos"
        names = [fo.photo_name(i, p["file"]) for i, p in enumerate(folder["photos"], 1)]
        for name, p in zip(names, folder["photos"]):
            try:
                os.link(src / p["file"], run_dir / "photos" / name)   # same disk: no second copy
            except OSError:
                shutil.copy2(src / p["file"], run_dir / "photos" / name)
        (run_dir / "photos.tsv").write_text("".join(f"{n}\t{p['from']}\twebsite\n" for n, p in zip(names, folder["photos"])))
        run_id = f"{PLACE}/{run_dir.name}"
        write_json(run_dir / "run.json", {"folder": folder["name"], "car": folder["car"], "website_folder": fid,
                                          "outcome": None, "problem": None, "warnings": []})
        self.notes.mkdir(parents=True, exist_ok=True)
        write_json(self.notes / f"{fid}.json", {"folder_id": fid, "run": run_id, "since": time.time()})
        wf.ran(self.storage, fid, run_id)
        self.going[fid] = {"state": "queued" if not self.slots.free() else "starting", "since": time.time(),
                           "run": run_id, "parts": len(names)}
        task = asyncio.create_task(self.work(fid, folder, run_dir))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        return run_id

    async def work(self, fid, folder, run_dir):
        g, car = self.going[fid], folder["car"]
        photos, results, logfile = run_dir / "photos", run_dir / "results", run_dir / "bear.log"
        info = json.loads((run_dir / "run.json").read_text())
        timeout = whole_number("BEAR_RUN_TIMEOUT", 7200)
        try:
            if not self.slots.free():
                g.update(state="queued")
            async with self.slots.hold():
                g.update(state="running", since=time.time())
                rc = await sb.run_bear(photos, car, results, logfile, timeout)

            def retrying(code, wait):
                g.update(state="retrying the part names")
                log.info("%s: names failed (%s), retrying only the names in %ss", folder["name"], code, wait)
            rc, log_from = await sb.retry_names(photos, car, results, logfile, rc, self.slots, self.waits, timeout,
                                                retrying)
            info.update(judge(rc, run_dir, log_from))
        except asyncio.CancelledError:
            info.update(outcome="stopped")
            raise
        except Exception:
            log.exception("website run of %s failed", folder["name"])
            info.update(outcome="failed", problem="BEAR-R01")
            with open(logfile, "a") as f:
                f.write("\n" + traceback.format_exc())
        finally:
            write_json(run_dir / "run.json", info)
            record(self.storage, run_dir, folder["name"], info["outcome"])
            (self.notes / f"{fid}.json").unlink(missing_ok=True)
            self.going.pop(fid, None)
            if self.ended:
                self.ended()

    def stopped_by_restart(self):
        """At start: every website run the last restart cut off (its note is still there) is marked stopped,
        and what it spent goes in the usage log."""
        for note in sorted(self.notes.glob("*.json")):
            try:
                run_dir = self.storage / json.loads(note.read_text())["run"]
                info = json.loads((run_dir / "run.json").read_text())
                if info.get("outcome") is None:
                    info["outcome"] = "stopped"
                    write_json(run_dir / "run.json", info)
                    record(self.storage, run_dir, info["folder"], "stopped")
            except (OSError, ValueError, KeyError):
                log.warning("can't mark the website run in %s stopped", note.name, exc_info=True)
            note.unlink(missing_ok=True)


def judge(rc, run_dir, log_from=0):
    """How a run ended, the same way the bot judges a /run (bot.py report): {"outcome", "problem",
    "warnings"}. A spreadsheet can still come with warnings (spend cap, a service down, the final check)."""
    logfile, results = run_dir / "bear.log", run_dir / "results"
    text = logfile.read_text(errors="replace")[log_from:] if logfile.exists() else ""
    if rc is None:
        return {"outcome": "failed", "problem": "BEAR-T01", "warnings": []}
    if rc != 0 or not (results / "results.xlsx").exists():
        return {"outcome": "failed", "problem": fo.classify(text), "warnings": []}
    trace, a2 = results / "trace.json", results / "agent2_results.md"
    a2_text = a2.read_text(errors="replace") if a2.exists() else ""
    warnings = [fo.partial_problem(trace.read_text(errors="replace")) if trace.exists() else None,
                fo.outage_problem(a2_text), fo.validator_problem(text)[0]]
    return {"outcome": "sheet", "problem": None, "warnings": [w for w in warnings if w]}


def record(storage, run_dir, folder, outcome):
    """The run's line in the usage log (upkeep.py), as the bot writes one per /run. Never raises."""
    try:
        a2 = run_dir / "results" / "agent2_results.md"
        parts, priced = (fo.count_results(a2.read_text()) if outcome == "sheet" and a2.exists()
                         else (len(list((run_dir / "photos").glob("*"))), 0))
        up.record(storage, "run", channel=PLACE, folder=folder, parts=parts, priced=priced,
                  cost=round(up.spend_total(run_dir / "spend.jsonl"), 6), outcome=outcome,
                  test_mode=bool(hb.setting("BEAR_SIM")))
    except Exception:
        log.exception("can't add the website run %s to the usage log", run_dir.name)
