"""Starting a BEAR run, shared by the Discord bot (bot.py) and the BEAR website (website/): the run's
settings, BEAR as its own process, the names-only retry, and the one limit on how many folders run at
once (BEAR_MAX_RUNS) across both. Kept free of discord.py.

The limit lives on disk, not in memory, because the bot and the website are separate services: each
run holds one of BEAR_MAX_RUNS lock files in <storage>/run-slots/ while it works. The system lets go
of a lock when its process ends, so a crash or restart never leaves a slot taken.
"""
import asyncio, fcntl, os, signal, sys
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "run_steps"))
import jev_client  # noqa: E402  (the .env reader BEAR itself uses)
import folders as fo  # noqa: E402  (this file's own folder)

RUN_PY = REPO / "run_steps" / "run.py"
SIM_PY = REPO / "run_steps" / "fake_run.py"
SLOT_WAIT = 2   # seconds between looks for a free slot


def run_env():
    """Environment for one BEAR run: this process's, plus every BEAR_* line in .env (read now),
    minus the Discord token."""
    env = {**{k: v for k, v in jev_client._parse_dotenv(jev_client.ENV_FILE).items() if k.startswith("BEAR_")},
           **os.environ}
    env.pop("DISCORD_TOKEN", None)
    env["PYTHONUNBUFFERED"] = "1"
    return env


def new_dir(parent, name):
    """parent/<name>-<date-time>, with -2, -3 ... if the same name was started within a second."""
    base = Path(parent) / f"{name}-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    path, n = base, 1
    while path.exists():
        n += 1
        path = base.with_name(f"{base.name}-{n}")
    return path


class Slots:
    """BEAR_MAX_RUNS places to run, shared by every process that uses the same folder."""

    def __init__(self, folder, size):
        self.folder, self.size = Path(folder), max(1, size)

    def _take(self):
        """An open, locked slot file, or None if every slot is taken."""
        self.folder.mkdir(parents=True, exist_ok=True)
        for i in range(self.size):
            f = open(self.folder / f"slot-{i}.lock", "a")
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return f
            except BlockingIOError:
                f.close()
        return None

    def free(self):
        """True if a run could start now."""
        f = self._take()
        if f is None:
            return False
        f.close()
        return True

    @asynccontextmanager
    async def hold(self):
        """Wait for a free slot and keep it until the block ends."""
        while (f := self._take()) is None:
            await asyncio.sleep(SLOT_WAIT)
        try:
            yield
        finally:
            f.close()   # closing the file lets go of its lock


async def run_bear(photos, car, results, logfile, timeout, names_only=False, reads=None):
    """Run BEAR as its own process; returns its exit code, or None if it ran longer than timeout seconds.
    No stdin: BEAR asks no questions, and stops with no names written if the name model fails.
    names_only: finish only the names of the saved run in results, added to the same log.
    reads: a file of photo reads to use instead of reading the photos (run.py --s1): #part-id's
    checked numbers. If this is cancelled, BEAR is stopped too."""
    env = run_env()
    script = SIM_PY if env.get("BEAR_SIM") else RUN_PY
    env["BEAR_SPEND_LEDGER"] = str(Path(logfile).parent / "spend.jsonl")   # this folder's spend only
    with open(logfile, "ab" if names_only else "wb") as out:
        if names_only:
            out.write(b"\n--- retrying only the part names ---\n")
            out.flush()
        proc = await asyncio.create_subprocess_exec(
            sys.executable, str(script), str(photos), car, str(results), *(["--names-only"] if names_only else []),
            *(["--s1", str(reads)] if reads and not names_only else []),
            stdin=asyncio.subprocess.DEVNULL, stdout=out, stderr=asyncio.subprocess.STDOUT,
            cwd=str(REPO), env=env, start_new_session=True)
        try:
            return await asyncio.wait_for(proc.wait(), timeout)
        except (asyncio.TimeoutError, asyncio.CancelledError) as e:
            try:
                os.killpg(proc.pid, signal.SIGKILL)   # BEAR and the final check / spreadsheet steps it started
            except ProcessLookupError:   # it finished just as time ran out
                pass
            await proc.wait()
            if isinstance(e, asyncio.CancelledError):
                raise
            return None


async def retry_names(photos, car, results, logfile, rc, slots, waits, timeout, retrying=None):
    """A run that read and priced every photo but stopped at the names (BEAR-N01 to N03): run only
    the names again (run.py --names-only, nothing re-read or re-priced), after each of waits (seconds).
    retrying() is called before each wait. Returns the last exit code and where in the log the last
    attempt starts."""
    log_from = 0
    for wait in waits:
        text = logfile.read_text(errors="replace")[log_from:] if logfile.exists() else ""
        if rc in (0, None) or fo.classify(text) not in fo.NAME_CODES \
                or not (results / "agent2_results.md").exists():
            break
        if retrying:
            retrying(fo.classify(text), wait)
        await asyncio.sleep(wait)
        async with slots.hold():
            log_from = len(logfile.read_text(errors="replace")) if logfile.exists() else 0
            rc = await run_bear(photos, car, results, logfile, timeout, names_only=True)
    return rc, log_from
