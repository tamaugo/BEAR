"""Runs two versions of BEAR on the same hand-checked test parts on the same day, scores both and prints a
plain-English scorecard: before -> after, the parts fixed, every part that got worse, what is still wrong
grouped by cause, the cost per part and the run time.

Not a /run step: a tool run by hand. Without --go it spends nothing: it prints what it would run and what that
should cost, so the owner can say yes first. With --go it runs each version's /run steps (run_steps/run.py
from that version's own code) one car at a time, the two versions one after the other, and stops at the spend cap.

Saved and reused, so a comparison costs as little as it can without changing the answer:
  - each version's runs are kept by day, test parts and commit: a version already run today (the day's
    baseline, usually discord-bear) is scored from its saved runs, not run again;
  - both versions share one cache folder, so a photo read before (same bytes, model, prompt and car) is reused
    and an eBay search made earlier today gives both versions the same listings. A change to the photo read
    changes its prompt or model, so its reads are not reused.
The cost per part is also given as if no saved read had been reused, so two versions compare fairly.

Test parts (--parts) come from the hand-checked answers (docs/hand-checked-answers.jsonl), confirmed only:
  fast     the fast check: working parts marked "fast_check": true (30-40 parts, while working on a fix)
  working  every working part (before a change is merged)
  exam     the held-out exam parts: only ever run on their own, for a milestone check
The part photos are found under --photos by their photo_sha256 (two folders' IMG_0001.JPG never mix).

usage:
  set -a; . <file with the demo keys>; set +a
  python3 run_steps/side_by_side.py --before <commit or branch> --after <commit or branch> --photos <folder>
      [--parts fast|working|exam] [--cap 1.00] [--key docs/hand-checked-answers.jsonl] [--out runs/side-by-side] [--go]
--cap is in pounds, for both versions together. docs/side-by-side-runs.md says more.
"""
import argparse, hashlib, json, os, re, shutil, subprocess, sys, tarfile, io, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "run_steps"))
import score_null_parts as S  # noqa: E402

POUNDS_PER_DOLLAR = 0.77      # the live test plan's rate (20p for $0.26); the spend log is in dollars
COST_PER_PART = 0.0036        # dollars, for the estimate: the three test folders' 73 parts cost $0.263
KEYS = ("OPENROUTER_API_KEY", "EBAY_APP_ID", "EBAY_CERT_ID")
PHOTO_EXT = (".jpg", ".jpeg", ".png", ".webp")
SIDES = ("before", "after")
# A run that ends with one of these didn't get through every part: it is never kept as finished.
CUT_SHORT = ("Spend Limit Reached", "spend cap reached", "OpenRouter HTTP 401", "OpenRouter HTTP 402")


def pick_parts(answers, parts):
    """The confirmed answers for these test parts. The exam parts are never mixed into the other two."""
    if parts not in ("fast", "working", "exam"):
        raise ValueError(f"--parts is fast, working or exam, not {parts!r}")
    sets = "exam" if parts == "exam" else "working"
    out = [a for a in answers if a["confirmed"] and a.get("set", "working") == sets]
    return [a for a in out if a.get("fast_check")] if parts == "fast" else out


def find_photos(folder, answers):
    """({photo_sha256: path}, [answers with no photo found]). Photos are matched by their bytes."""
    want = {a["photo_sha256"] for a in answers if a.get("photo_sha256")}
    found = {}
    for p in sorted(Path(folder).rglob("*")):
        if p.is_file() and p.suffix.lower() in PHOTO_EXT and len(found) < len(want):
            h = hashlib.sha256(p.read_bytes()).hexdigest()
            if h in want:
                found.setdefault(h, p)
    return found, [a for a in answers if a.get("photo_sha256") not in found]


def car_folder(car):
    """The car as a folder name, like a car channel's (`MAZDA 6 MK2 2008` -> mazda-6-mk2-2008), so the scorer
    matches a photo name two cars share to the right car."""
    return "-".join(re.findall(r"[a-z0-9]+", car.lower())) or "car"


def lay_out_photos(answers, photos, dest):
    """Copy each car's part photos into dest/<car>/, one folder per car. Returns ({car: folder}, the answers
    with each photo under its name in that folder). A name two photos of one car share gets the start of its
    photo_sha256 in front, so each photo is scored against its own answer."""
    cars, renamed = {}, []
    for a in answers:
        src = photos.get(a.get("photo_sha256"))
        if not src:
            continue
        folder = dest / car_folder(a["car"])
        folder.mkdir(parents=True, exist_ok=True)
        name = a["photo"]
        if (folder / name).exists() and _sha(folder / name) != a["photo_sha256"]:
            name = f"{a['photo_sha256'][:8]}-{name}"
        if not (folder / name).exists():
            shutil.copy2(src, folder / name)
        cars[a["car"]] = folder
        renamed.append(dict(a, photo=name))
    return cars, renamed


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def commit_of(ref):
    """The full commit a branch, tag or commit names (raises when there is none)."""
    return subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--verify", f"{ref}^{{commit}}"],
                          capture_output=True, text=True, check=True).stdout.strip()


def export_code(commit, dest, cache):
    """That commit's code in dest (git archive, no checkout of this one is touched), its run_steps/cache
    pointing at the shared cache folder."""
    if not (dest / "run_steps" / "run.py").exists():
        dest.mkdir(parents=True, exist_ok=True)
        tar = subprocess.run(["git", "-C", str(ROOT), "archive", commit], capture_output=True, check=True).stdout
        with tarfile.open(fileobj=io.BytesIO(tar)) as t:
            t.extractall(dest, filter="data")
    link = dest / "run_steps" / "cache"
    if not link.is_symlink():
        shutil.rmtree(link, ignore_errors=True)
        cache.mkdir(parents=True, exist_ok=True)
        link.symlink_to(cache.resolve(), target_is_directory=True)


def run_dir(saved, car):
    """Where one car's run of one version is kept: <saved>/<car>/run (the scorer reads it)."""
    return saved / car_folder(car) / "run"


def is_done(run):
    """Did this run get through every part (see run_folder)?"""
    f = run / "done.json"
    return f.exists() and json.loads(f.read_text()).get("finished") is True


def spent(run):
    """Model credit (dollars) in a run's call log."""
    return S.run_cost([run])[0]


def run_folder(code, photos, car, run, cap_left):
    """Run one version's /run steps on one car's photos, its spend capped at cap_left dollars. Settings are
    that version's own defaults: any BEAR_ setting in this shell is left out."""
    shutil.rmtree(run, ignore_errors=True)   # an unfinished earlier try: start it again with an empty call log
    (run / "results").mkdir(parents=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith("BEAR_")}
    env.update(BEAR_SPEND_LEDGER=str((run / "spend.jsonl").resolve()), BEAR_RUN_CAP_USD=f"{cap_left:.4f}",
               BEAR_TEST_SET="off")
    t0 = time.time()
    with (run / "run.log").open("w") as log:
        done = subprocess.run([sys.executable, "run_steps/run.py", str(photos.resolve()), car,
                               str((run / "results").resolve())], cwd=code, env=env, stdout=log, stderr=log)
    a2 = run / "results" / "agent2_results.md"
    said = (run / "run.log").read_text(errors="replace") + (a2.read_text(errors="replace") if a2.exists() else "")
    finished = done.returncode == 0 and not any(x in said for x in CUT_SHORT)
    (run / "done.json").write_text(json.dumps({"seconds": round(time.time() - t0, 1), "exit": done.returncode,
                                               "finished": finished}))
    return finished


def reused_read_cost(run, cache):
    """What the saved reads this run reused first cost (dollars): added to its cost so two versions compare
    fairly when one of them reused the other's reads."""
    ledger, total = run / "spend.jsonl", 0.0
    for line in (ledger.read_text().splitlines() if ledger.exists() else []):
        key = json.loads(line).get("reused") if line.strip() else None
        for f in (cache / "reads").glob(f"{key}*.json") if key else ():
            total += json.loads(f.read_text()).get("_cost") or 0
            break
    return total


def score_version(answers, saved, cars, cache):
    """({(car, photo): scored row}, totals) for one version's saved runs, one car at a time. Each row also
    says whether one of its photo's readings (stage1.json) was a right number."""
    rows, runs = {}, [run_dir(saved, car) for car in cars]
    for car, run in zip(cars, runs):
        f = run / "results" / "stage1.json"
        reads = json.loads(f.read_text()) if f.exists() else {}
        for r in S.score_rows([a for a in answers if a["car"] == car], [run]):
            if r["result"] == "no answer":
                continue
            cands = (reads.get(r["run_photo"]) or {}).get("candidates") or []
            texts = [x.get("text") or "" for x in cands] + [t for x in cands for t in x.get("alt_readings") or []]
            r["right_read"] = any(S._norm(t) in (r.get("right_numbers") or []) for t in texts)
            rows[(car, r["photo"])] = r
    dollars = sum(spent(r) for r in runs)
    return rows, {"parts": len(rows), "dollars": dollars,
                  "without_reuse": dollars + sum(reused_read_cost(r, cache) for r in runs),
                  "service_down": sum(r.get("unpriced") == "error" for r in rows.values()),
                  "seconds": sum(json.loads((r / "done.json").read_text())["seconds"] for r in runs)}


def cause(r):
    """The first thing that went wrong with a row that is not right, in the order the /run steps go."""
    n, rights, line = r.get("number"), r.get("right_numbers") or [], r.get("line") or ""
    if not r.get("priced"):
        if r.get("unpriced") == "error":
            return "not priced: a service was down"
        if not rights:
            return "not priced: null part"
        return "not priced: right number read" if r.get("right_read") else "not priced: right number never read"
    if n == "extra":
        return "number on a null part"
    if n in ("wrong", "missing"):
        got = S.line_number(line) or ""
        if got and any(len(got) == len(x) and sum(a != b for a, b in zip(got, x)) <= 2 for x in rights):
            return "look-alike swap"
        return "right number read, another used" if r.get("right_read") else "wrong read"
    if r.get("part") == "name differs":
        return "bad part name"
    if r.get("part") == "wrong":
        return "null part ID guess" if r.get("null_part") else "wrong eBay listing"
    if r.get("title") not in ("", "clean"):
        return "title layout"
    return "other"


def _share(k, n):
    return f"{100 * k / n:.0f}%" if n else "-"


def _pence(dollars):
    return f"{100 * dollars * POUNDS_PER_DOLLAR:.2f}p"


def _time(seconds):
    return f"{int(seconds // 60)}m {int(seconds % 60):02d}s"


def scorecard(before, after, labels, parts_name, day, n_parts):
    """The plain-English scorecard (Markdown). before/after: (rows by photo, totals)."""
    (b, bt), (a, at) = before, after
    keys = [k for k in a if k in b]

    def line(name, test, of=lambda r: True):
        def pc(rows):
            pool = [rows[k] for k in keys if of(rows[k])]
            return _share(sum(test(r) for r in pool), len(pool))
        return f"| {name} | {pc(b)} | {pc(a)} |"

    out = [f"## Side-by-side: {labels[0]} -> {labels[1]}", "",
           f"{day}, {parts_name} test parts: {len(keys)} of {n_parts} scored on both.", "",
           "| | Before | After |", "|---|---|---|",
           line("**Fully right**", lambda r: r["result"] == "right"),
           line("Priced", lambda r: r.get("priced")),
           line("Right part", lambda r: r.get("part") == "right"),
           line("Right number", lambda r: r.get("number") == "right", lambda r: r.get("number")),
           line("Clean title", lambda r: r.get("title") == "clean", lambda r: r.get("title")),
           f"| Cost per part | {_pence(bt['without_reuse'] / max(1, bt['parts']))} | "
           f"{_pence(at['without_reuse'] / max(1, at['parts']))} |",
           f"| Run time | {_time(bt['seconds'])} | {_time(at['seconds'])} |", "",
           f"Cost per part is as if no saved read had been reused. Spent today: before {_pence(bt['dollars'])}, "
           f"after {_pence(at['dollars'])} in all (${bt['dollars']:.4f} and ${at['dollars']:.4f}).",
           f"Parts lost to a service being down (eBay, Jev, a model; not BEAR's fault): before {bt['service_down']}, "
           f"after {at['service_down']}.",
           "Run time: the version run second reuses the first one's saved reads and eBay searches, so it runs faster.",
           ""]
    fixed = [k for k in keys if b[k]["result"] != "right" and a[k]["result"] == "right"]
    worse = [k for k in keys if b[k]["result"] == "right" and a[k]["result"] != "right"]
    changed = [k for k in keys if b[k]["result"] != "right" and a[k]["result"] != "right" and _said(b[k]) != _said(a[k])]
    for title, ks in ((f"### Fixed ({len(fixed)})", fixed), (f"### Got worse ({len(worse)})", worse),
                      (f"### Changed, not right either time ({len(changed)})", changed)):
        out += [title, ""]
        if not ks:
            out += ["None.", ""]
            continue
        out += ["| Photo | Part | Before | After |", "|---|---|---|---|"]
        for k in ks:
            out.append(f"| {k[1]} | {a[k].get('answer', '')} | {_said(b[k])} | {_said(a[k])} |")
        out.append("")
    groups = {}
    for k in keys:
        for side, rows in ((0, b), (1, a)):
            if rows[k]["result"] != "right":
                groups.setdefault(cause(rows[k]), [0, 0])[side] += 1
    out += ["### Still not right, by cause", "", "| Cause | Before | After |", "|---|---|---|"]
    out += [f"| {c} | {n[0]} | {n[1]} |" for c, n in sorted(groups.items(), key=lambda x: -x[1][1])] or ["| none | 0 | 0 |"]
    return "\n".join(out) + "\n"


def _said(r):
    """What BEAR gave for a row, short: its line, or why it has none, and the cause when not right."""
    text = (r.get("line") or r.get("why") or "no line").replace("|", " ")
    return text if r["result"] == "right" else f"{text} ({cause(r)})"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--before", required=True)
    p.add_argument("--after", required=True)
    p.add_argument("--photos", required=True, type=Path)
    p.add_argument("--parts", default="working")
    p.add_argument("--cap", type=float, default=1.00, help="pounds, both versions together")
    p.add_argument("--key", type=Path, default=ROOT / "docs" / "hand-checked-answers.jsonl")
    p.add_argument("--out", type=Path, default=ROOT / "runs" / "side-by-side")
    p.add_argument("--go", action="store_true", help="run it (without, only the plan and cost estimate)")
    p.add_argument("--milestone", action="store_true", help="needed with --parts exam")
    args = p.parse_args(argv)
    if args.parts == "exam" and not args.milestone:
        sys.exit("The exam parts are only run at a milestone (the working parts at 95%, then 98%): add --milestone.")

    answers = pick_parts(S.load_answer_key(args.key), args.parts)
    if not answers:
        sys.exit(f"No confirmed {args.parts} test parts in {args.key}.")
    photos, missing = find_photos(args.photos, answers)
    answers = [a for a in answers if a.get("photo_sha256") in photos]
    day = time.strftime("%Y-%m-%d")
    base = args.out / day / args.parts
    versions = [(ref, commit_of(ref)) for ref in (args.before, args.after)]
    if versions[0][1] == versions[1][1]:
        sys.exit("--before and --after are the same commit.")
    cars = list(dict.fromkeys(a["car"] for a in answers))
    saved = [base / c[:12] for _, c in versions]
    to_run = [(i, car) for car in cars for i in (0, 1) if not is_done(run_dir(saved[i], car))]
    n_parts = {car: sum(a["car"] == car for a in answers) for car in cars}
    estimate = sum(n_parts[car] for _, car in to_run) * COST_PER_PART
    cap = args.cap / POUNDS_PER_DOLLAR

    print(f"Side-by-side, {day}, {args.parts} test parts: {len(answers)} parts, {len(cars)} car(s)")
    for i, (ref, commit) in enumerate(versions):
        todo = sum(n_parts[car] for j, car in to_run if j == i)
        state = f"run now: {todo} parts" if todo else "saved today: reused, nothing to spend"
        print(f"  {SIDES[i]:6}  {ref} ({commit[:12]})  {state}")
    if missing:
        print(f"  {len(missing)} part photo(s) not found under {args.photos}, left out: "
              + ", ".join(a["photo"] for a in missing))
    print(f"Estimated model credit: about {_pence(estimate)} (${estimate:.3f}); cap £{args.cap:.2f} (${cap:.2f}).")
    if not args.go:
        print("Nothing run and nothing spent. Add --go to run it.")
        return
    if to_run and [k for k in KEYS if not os.environ.get(k)]:
        sys.exit(f"Missing from the environment: {', '.join(k for k in KEYS if not os.environ.get(k))}. "
                 "Load the demo keys first (set -a; . <file>; set +a).")

    cache = args.out / "cache"
    layout, answers = lay_out_photos(answers, photos, args.out / "photos" / day / args.parts)
    total = 0.0
    for i, car in to_run:
        left = cap - total
        if left <= 0:
            print(f"Stopped: the spend cap (£{args.cap:.2f}) is reached. Run again tomorrow or with a higher --cap.")
            break
        code = args.out / "code" / versions[i][1][:12]
        export_code(versions[i][1], code, cache)
        run = run_dir(saved[i], car)
        print(f"Running {SIDES[i]} on {car} ({n_parts[car]} parts) ...", flush=True)
        finished = run_folder(code, layout[car], car, run, left)
        total += spent(run)
        if not finished:
            print(f"  It didn't get through every part (spend cap, credit, a key or a crash): see {run / 'run.log'}. "
                  "This car is left out of the scorecard and run again next time.")
    done = [car for car in cars if all(is_done(run_dir(s, car)) for s in saved)]
    if not done:
        sys.exit("No car was run by both versions: nothing to compare.")
    scored = [score_version(answers, s, done, cache) for s in saved]
    labels = [f"{ref} ({c[:12]})" for ref, c in versions]
    text = scorecard(scored[0], scored[1], labels, args.parts, day, len(answers))
    out = base / f"scorecard-{versions[0][1][:12]}-{versions[1][1][:12]}.md"
    out.write_text(text)
    print(text + f"\nSaved: {out}")


if __name__ == "__main__":
    main()
