"""Scores a run (or several) against an answer key: on null parts, how often a filled line is right; with
--all, every row of the runs: priced, right part, right number, clean title, and the cost per part.

Not a /run step: a tool run by hand, read-only and free. It reads each run's notes
(`results/agent2_results.md`, `results/agent3_results.txt`, `results/trace.json`,
`results/possible_matches.json`), `photos.tsv` and `spend.jsonl`, and changes nothing. It doesn't open results.xlsx: each spreadsheet line is made from agent2_results.md,
and the eBay title there still has the car and generation words the rule needs (the sheet's cleaned
name has them taken out).

A line is right when the listing is the same kind of part for the same car model;
side and front/rear don't matter. The answer key says, for each null part photo, which listings count:
see docs/null-part-answer-key.md for its layout.

For each photo in the answer key it gives one result:
  right     the photo got a line and its listing is right
  wrong     the photo got a line and its listing is not right
  fallback  no line (null part ID or no-number pricing wasn't sure): the row is FAILED with possible matches
  error     no line because a service was down (eBay, Jev, a model): not a hard part, just a broken service
  missing   the photo is in none of the runs given
and, for right, wrong and fallback, whether the right listing was among the listings BEAR found (judged
by the search, or shown as a possible match; possible matches are matched by title only, as their
run notes don't keep the listing number yet): this splits "never found it" from "found it, picked wrong".
Only the answer key's null part rows (Null part: yes) are scored.

With --all, every photo in the runs is scored against its answer key row:
  priced    the photo has a line with a price (not FAILED; the shaded look-alike lines don't count)
  part      right or wrong (the listing, judged as above), or no line. A hand-checked row with no right
            listings or right words is judged by its part name instead: right when the line's part name has
            every word of the answer's (and/the/of/for/with left out), else "name differs"
  number    the number at the end of its finished line (agent3_results.txt, what goes in results.xlsx):
            right, wrong, missing (none on the line), or extra (the part has no number to list, the line has one);
            blank when there is no line or the answer key gives no right number
  title     clean, or what is wrong with it: over eBay's 80 characters, or a label left in (ENGINE CODE)
A row is right when it is priced, its part is right, its number is right (or not scored) and its title is clean.
The cost per part is the model credit in each run's spend.jsonl (none for a run without one).

The answer key is a Markdown table (docs/null-part-answer-key.md) or the hand-checked answers, one JSON
object a line (docs/hand-checked-answers.jsonl; skipped photos are left out).

usage:
  python3 run_steps/score_null_parts.py [--all] <answer key> <run folder> [<run folder> ...]
A run folder is /var/lib/bear/runs/<channel>-<id>/<folder>-<date-time>/ (or its results/ folder) on the server,
or the output folder of a run.py run (docs/null-part-answer-key.md says how to rerun the whole test).
"""
import json, re, sys
from pathlib import Path

# The two FAILED reasons a null part ends with (run.py's FAIL1 and FAIL_NF): no number read, or every
# number rejected. Any other FAILED reason is a service that was down, or a photo that couldn't be read.
NULL_REASONS = ("Could Not Produce Clear Part Number", "No eBay Listing Found")
COLUMNS = ["photo", "car", "part", "right number", "right listings", "right words", "wrong words", "null part",
           "confirmed"]
TARGET = 95   # per cent of filled lines right
TITLE_LIMIT = 80   # eBay's limit on a listing title
LABELS = ("ENGINE CODE", "COLOR CODE", "COLOUR CODE", "PAINT CODE")   # car-card labels that don't belong in a title
FILLER = {"AND", "THE", "OF", "FOR", "WITH", "A"}   # left out when comparing part names


def load_answer_key(path):
    """The answer key's rows: [{photo, car, part, right_numbers, right_listings, right_words, wrong_words,
    null_part, confirmed}], from the table whose header is COLUMNS (other tables and code blocks are skipped).
    right_numbers is None when the row gives none, [] when the part has no number to list ("none").
    Raises ValueError for a row that says nothing about what is right (it couldn't be scored)."""
    if str(path).endswith(".jsonl"):
        return load_hand_checked(path)
    rows, header, in_code, seen = [], None, False, False
    for raw in Path(path).read_text().splitlines():
        line = raw.strip()
        if line.startswith("```"):
            in_code = not in_code
        if in_code or not line.startswith("|"):
            header = None   # a table ends at the first line that isn't one of its rows
            continue
        cells = [x.strip() for x in line.strip("|").split("|")]
        if header is None:
            header = [x.lower() for x in cells]
            seen = seen or header == COLUMNS
            continue
        if header != COLUMNS or all(set(x) <= set("-: ") for x in cells):
            continue   # another table (the layout's), or the |---|---| line under the header
        d = dict(zip(header, cells + [""] * len(header)))
        numbers = d["right number"].strip()
        a = {"photo": d["photo"], "car": d["car"], "part": d["part"],
             "right_numbers": None if not numbers else [] if numbers.lower() == "none"
             else [_norm(n) for n in numbers.split(",") if _norm(n)],
             "right_listings": re.findall(r"\d+", d["right listings"]),
             "right_words": [g.split() for g in d["right words"].split(";") if g.strip()],
             "wrong_words": [w.strip() for w in d["wrong words"].split(",") if w.strip()],
             "null_part": d["null part"].lower() == "yes",
             "confirmed": d["confirmed"].lower() == "yes"}
        if not a["right_listings"] and not a["right_words"]:
            raise ValueError(f"answer key row {a['photo']}: give right listings or right words, or it can't be scored")
        rows.append(a)
    if not seen:
        raise ValueError(f"no table with the answer key's columns: {' | '.join(COLUMNS)}")
    return rows


def load_hand_checked(path):
    """The hand-checked answers (one JSON object a line, written by review_parts/), as load_answer_key's rows,
    plus photo_sha256, price, set and fast_check. Skipped photos are left out. Right listings and right
    words are optional: without them the part is judged by its part name."""
    rows = []
    for line in Path(path).read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r.get("skipped"):
            continue
        numbers = str(r.get("part_number") or "").strip()
        words = r.get("right_words") or []
        rows.append({
            "photo": r["photo"], "photo_sha256": r.get("photo_sha256"), "car": r.get("car", ""),
            "part": r.get("part_name", ""),
            "right_numbers": None if not numbers else [] if numbers.lower() == "none"
            else [_norm(n) for n in numbers.split(",") if _norm(n)],
            "right_listings": [str(x) for x in r.get("right_listings") or []],
            "right_words": [g.split() for g in (words.split(";") if isinstance(words, str) else words) if g.strip()],
            "wrong_words": [str(w).strip() for w in r.get("wrong_words") or [] if str(w).strip()],
            "null_part": bool(r.get("null_part")), "confirmed": r.get("confirmed") == "yes",
            "price": r.get("price", ""), "set": r.get("set", "working"), "fast_check": bool(r.get("fast_check"))})
    return rows


def _norm(text):
    """A part number as BEAR writes it at the end of a line: letters and digits only, upper case."""
    return re.sub(r"[^A-Z0-9]", "", (text or "").upper())


def _tokens(title):
    """The title's words, upper case, plus each pair of neighbours joined ("CX 5" also gives "CX5")."""
    t = re.findall(r"[A-Z0-9]+", (title or "").upper())
    return set(t) | {a + b for a, b in zip(t, t[1:])}


def _has(tokens, word):
    """Is the word in the title? Spelling with a hyphen or a space doesn't matter, and a word of 4 or
    more letters also matches its longer forms ("handle" matches HANDLES). A shorter word must be whole."""
    w = re.sub(r"[^A-Z0-9]", "", word.upper())
    return bool(w) and any(t == w or (len(w) >= 4 and t.startswith(w)) for t in tokens)


def listing_right(answer, listing_id, title):
    """Is this listing right for the answer? Its eBay number is one of the right listings, or its title
    has every word of one right-words group and none of the wrong words."""
    if listing_id and str(listing_id) in answer["right_listings"]:
        return True
    tokens = _tokens(title)
    if any(_has(tokens, w) for w in answer["wrong_words"]):
        return False
    return any(all(_has(tokens, w) for w in group) for group in answer["right_words"])


def _item_id(url):
    m = re.search(r"/itm/(?:[^/?]+/)?(\d+)", url or "")
    return m.group(1) if m else None


def _run_folders(path):
    """(run folder, results folder) for a run folder or its results/ folder."""
    p = Path(path)
    return (p.parent, p) if (p / "agent2_results.md").exists() else (p, p / "results")


def _photo_names(run, rows):
    """{photo name: its name in the run}: each photo by its name in the run (001.jpg) and by the name it
    was uploaded with (photos.tsv; a photo from a zip by its own name in the zip)."""
    names = {n: n for n in rows}
    tsv = run / "photos.tsv"
    if tsv.exists():
        for line in tsv.read_text().splitlines():
            f = line.split("\t")
            if len(f) >= 2 and f[0] in rows:
                names.setdefault(f[1].rsplit("/", 1)[-1], f[0])
    return names


def _load(results):
    """(pricing rows by photo, run notes by photo, possible matches by photo) for one results folder. A
    pricing row is a line of agent2_results.md split at |: photo, part number, title, category, price, link
    (or photo, FAILED, step, reason)."""
    rows = {}
    for line in (results / "agent2_results.md").read_text().splitlines():
        f = [x.strip() for x in line.split("|")]
        if len(f) >= 2 and f[0]:
            rows[f[0]] = f
    trace_file, hints_file = results / "trace.json", results / "possible_matches.json"
    trace = json.loads(trace_file.read_text()) if trace_file.exists() else {}
    hints = json.loads(hints_file.read_text()).get("hints", {}) if hints_file.exists() else {}
    return rows, trace, hints


def found_listings(tr, hints):
    """[(listing id or None, title)] BEAR found for a photo: every listing no-number pricing or null
    part ID judged (text search and search by photo), the number steps' listings, and the fallback
    or possible-match look-alikes."""
    nn = tr.get("no_number") or tr.get("null_part_id") or {}
    out = [(x[0], x[1]) for x in nn.get("judged") or []]
    out += [(x[0], x[1]) for x in (nn.get("photo_search") or {}).get("judged") or []]
    out += [(x.get("id"), x.get("title")) for x in nn.get("fallback_listings") or [] if isinstance(x, dict)]
    out += [(x[0], x[2]) for x in tr.get("scored") or [] if len(x) >= 3]
    out += [(x[2] if len(x) >= 3 else None, x[0]) for x in hints or []]
    return out


def score_photo(answer, run_name, notes):
    rows, trace, hints = notes
    f, tr = rows[run_name], trace.get(run_name) or {}
    np = tr.get("null_part_id")
    using_np = not tr.get("no_number") and isinstance(np, dict) and np.get("mode") != "test"
    nn = np if using_np else (tr.get("no_number") or {})
    out = {"photo": answer["photo"], "run_photo": run_name, "described_as": nn.get("described_as")}
    found = any(listing_right(answer, i, t) for i, t in found_listings(tr, hints.get(run_name)))
    if f[1] == "FAILED":
        reason = f[3] if len(f) > 3 else ""
        if reason not in NULL_REASONS:
            return dict(out, result="error", why=reason or "FAILED")
        if nn.get("error") or nn.get("outcome") == "error":
            return dict(out, result="error", why=nn.get("error") or nn.get("reason") or reason)
        return dict(out, result="fallback", found=found, why=nn.get("not_sure") or nn.get("reason") or reason)
    title, url = (f[2] if len(f) > 2 else ""), (f[-1] if len(f) > 5 else "")
    right = listing_right(answer, _item_id(url), title)
    system = "number steps" if f[1] else ("null part ID" if using_np else "no-number pricing")
    return dict(out, result="right" if right else "wrong", found=right or found, title=title, url=url,
                priced_by=system)


def _channel_is(path, car):
    """Is the run in this car's channel? The channel's folder (<channel>-<id>) starts with the car's make
    and model ("FORD FOCUS MK3 2012" -> ford-focus...). Photos are named 001.jpg... in every run, so an
    answer key that names a photo that way is matched to the run for its car."""
    channel = _run_folders(path)[0].parent.name.lower()
    words = re.findall(r"[a-z0-9]+", (car or "").lower())[:2]
    return bool(words) and channel.startswith("-".join(words))


def score(answers, run_paths):
    """One result for each answer key row, from the runs given (see the module's notes)."""
    runs = []
    for p in run_paths:
        run, results = _run_folders(p)
        notes = _load(results)
        runs.append((_photo_names(run, notes[0]), notes))
    results = []
    for a in answers:
        hits = [(names[a["photo"]], notes, path) for (names, notes), path in zip(runs, run_paths)
                if a["photo"] in names]
        same_car = [h for h in hits if _channel_is(h[2], a["car"])]
        hits = [h[:2] for h in same_car or hits]
        if not hits:
            results.append({"photo": a["photo"], "result": "missing", "confirmed": a["confirmed"]})
            continue
        r = score_photo(a, *hits[0])
        if len(hits) > 1:
            r["note"] = f"in more than one run ({len(hits)}): scored from the first given"
        r["confirmed"] = a["confirmed"]
        results.append(r)
    return results


def counts(results):
    results = list(results)
    n = {k: sum(r["result"] == k for r in results) for k in ("right", "wrong", "fallback", "error", "missing")}
    n["wrong_found"] = sum(r["result"] == "wrong" and r.get("found") for r in results)
    n["fallback_found"] = sum(r["result"] == "fallback" and r.get("found") for r in results)
    n["photos"], n["confirmed"] = len(results), sum(bool(r.get("confirmed")) for r in results)
    return n


def summary(results):
    """A short plain-English summary (Markdown, so it can be pasted into an issue), then one line per photo."""
    results = list(results)
    n = counts(results)
    filled, scored = n["right"] + n["wrong"], n["photos"] - n["missing"] - n["error"]
    share = f"{100 * n['right'] / filled:.0f}%" if filled else "no lines"
    unconfirmed = n["photos"] - n["confirmed"]
    out = ["**Null part score**", "",
           f"- **{n['right']} of {filled} filled lines right ({share})**: target at least {TARGET}%",
           f"- {filled} of {scored} null parts in the runs got a line (not counting errors)",
           f"- Right line: {n['right']}",
           f"- Wrong line: {n['wrong']} (right listing was found for {n['wrong_found']}: picked wrong)",
           f"- Fallback: {n['fallback']} (right listing was found for {n['fallback_found']}, "
           f"never found for {n['fallback'] - n['fallback_found']})",
           f"- Error (a service was down): {n['error']}",
           f"- Missing (photo in none of the runs): {n['missing']}"]
    if unconfirmed:
        out.append(f"- {unconfirmed} answer{'s' if unconfirmed != 1 else ''} not yet confirmed by the owner")
    out += ["", "| Photo | Result | Right listing found | Taken to be | Listing or why |", "|---|---|---|---|---|"]
    for r in results:
        found = {True: "yes", False: "no"}.get(r.get("found"), "")
        detail = r.get("url") or r.get("why") or ""
        if r.get("priced_by"):
            detail = f"{r['title']} ({r['priced_by']}) {detail}"
        if r.get("note"):
            detail += f" ({r['note']})"
        out.append(f"| {r['photo']} | {r['result']} | {found} | {r.get('described_as') or ''} | {detail.replace('|', ' ')} |")
    return "\n".join(out)


def finished_lines(results):
    """{photo: (finished line, price)} from agent3_results.txt (`line | price | category | url | photo`), the
    lines results.xlsx is written from. Only each photo's own line: the shaded look-alike lines (↳) are left out."""
    out, f = {}, results / "agent3_results.txt"
    for line in (f.read_text().splitlines() if f.exists() else []):
        x = [y.strip() for y in line.split(" | ")]
        if len(x) >= 5 and not x[0].startswith("↳"):
            out.setdefault(x[-1], (x[0], x[1]))
    return out


def line_number(line):
    """The part number at the end of a finished line (BEAR writes it last, letters and digits only), or None.
    The last word counts as a number when it is letters and digits only (so not a year range like 2010-2015
    or a tyre size like 205/55R16), at least 5 of them, 3 of them digits."""
    words = line.rsplit(" - ", 1)[-1].split()
    n = words[-1].upper() if words and re.fullmatch(r"[A-Za-z0-9]+", words[-1]) else ""
    return n if len(n) >= 5 and sum(ch.isdigit() for ch in n) >= 3 else None


def number_result(answer, line):
    """right, wrong, missing or extra (see the module's notes); "" when there is no line or the answer key gives
    no right number. A right number followed by a colour or trim code of up to 2 letters is right (933701P900ED)."""
    rights = answer["right_numbers"]
    if rights is None or not line:
        return ""
    n = line_number(line)
    if not rights:
        return "extra" if n else "right"
    if n is None:
        return "missing"
    return "right" if any(n == r or (n.startswith(r) and n[len(r):].isalpha() and len(n) - len(r) <= 2)
                          for r in rights) else "wrong"


def _forms(word):
    """The word, and the word without a plural ending (SWITCHES gives SWITCHE and SWITCH; HOSES gives HOSE)."""
    out = {word}
    if len(word) >= 4 and word.endswith("S"):
        out |= {word[:-1], word[:-2] if word.endswith("ES") else word[:-1]}
    return out


def name_right(answer_name, line):
    """Does the finished line's part name have every word of the hand-checked part name? Plural endings
    don't matter, and a word of 4 or more letters also matches its longer forms. The car half of the line
    (before " - ") and its part number don't count."""
    half = line.rsplit(" - ", 1)[-1]
    n = line_number(line)
    if n:
        half = half.rsplit(" ", 1)[0]
    have = {f for w in re.findall(r"[A-Z0-9]+", half.upper()) for f in _forms(w)}
    want = [_forms(w) for w in re.findall(r"[A-Z0-9]+", answer_name.upper()) if w not in FILLER]
    return bool(want) and all(any(h in forms or any(len(w) >= 4 and h.startswith(w) for w in forms)
                                  for h in have) for forms in want)


def title_result(line):
    """clean, or what is wrong with the finished line's title: over eBay's 80 characters, or a car-card label
    left in. "" when there is no line."""
    if not line:
        return ""
    if len(line) > TITLE_LIMIT:
        return f"over {TITLE_LIMIT} ({len(line)})"
    label = next((x for x in LABELS if x in line.upper()), None)
    return f"label left in ({label})" if label else "clean"


def run_cost(run_paths):
    """(model credit in dollars, True when every run has a spend.jsonl) for the runs given."""
    total, every = 0.0, True
    for path in run_paths:
        ledger = _run_folders(path)[0] / "spend.jsonl"
        if not ledger.exists():
            every = False
            continue
        total += sum(json.loads(l).get("cost") or 0 for l in ledger.read_text().splitlines() if l.strip())
    return total, every


def score_rows(answers, run_paths):
    """--all: one result for each photo in the runs, in the runs' order (see the module's notes)."""
    by_photo = {}
    for a in answers:
        by_photo.setdefault(a["photo"], []).append(a)
    out = []
    for path in run_paths:
        run, results = _run_folders(path)
        notes, lines = _load(results), finished_lines(results)
        tsv = run / "photos.tsv"
        uploaded = {f[0]: f[1].rsplit("/", 1)[-1] for f in (l.split("\t") for l in
                    (tsv.read_text().splitlines() if tsv.exists() else [])) if len(f) >= 2}
        for name in notes[0]:
            rows = by_photo.get(name) or by_photo.get(uploaded.get(name)) or []
            a = next((x for x in rows if _channel_is(path, x["car"])), rows[0] if rows else None)
            if a is None:
                out.append({"photo": uploaded.get(name, name), "run_photo": name, "result": "no answer"})
                continue
            r = score_photo(a, name, notes)
            if len(rows) > 1 and not _channel_is(path, a["car"]):
                r["note"] = f"answered for more than one car: scored as {a['car']}"
            line, price = lines.get(name, ("", ""))
            priced = bool(price) and not line.startswith("FAILED")
            line = line if priced else ""
            number = number_result(a, line)
            if line and not a["right_listings"] and not a["right_words"]:
                r["result"] = "right" if name_right(a["part"], line) else "name differs"
            if r["result"] in ("fallback", "error"):
                r["unpriced"] = r["result"]
            title = title_result(line)
            r.update(part=r["result"] if r["result"] in ("right", "wrong", "name differs") else "no line",
                     priced=priced, number=number, title=title, line=line, answer=a["part"],
                     null_part=a["null_part"], right_numbers=a["right_numbers"], confirmed=a["confirmed"])
            r["result"] = ("right" if priced and r["part"] == "right" and number in ("right", "") and title == "clean"
                           else "not right")
            out.append(r)
    return out


def rows_summary(results, cost=None):
    """--all: a short summary (Markdown), then one line per photo. cost: (dollars, every run had a call log)."""
    results = list(results)
    scored = [r for r in results if r["result"] != "no answer"]
    n = lambda key, value: sum(r.get(key) == value for r in scored)
    numbers = [r for r in scored if r["number"]]
    pc = lambda k: f"{100 * k / len(scored):.0f}%" if scored else "-"
    out = ["**Whole run score**", "",
           f"- **{n('result', 'right')} of {len(scored)} rows right ({pc(n('result', 'right'))})** "
           f"(priced, right part, right number)",
           f"- Priced: {n('priced', True)} ({pc(n('priced', True))}); no line (FAILED): {n('part', 'no line')} "
           f"(fallback with look-alikes {n('unpriced', 'fallback')}, a service down or photo unreadable "
           f"{n('unpriced', 'error')})",
           f"- Right part: {n('part', 'right')}; wrong part: {n('part', 'wrong')}; "
           f"part name differs from the hand-checked one: {n('part', 'name differs')}",
           f"- Numbers right: {n('number', 'right')} of {len(numbers)} (wrong {n('number', 'wrong')}, "
           f"missing {n('number', 'missing')}, extra {n('number', 'extra')})",
           f"- Clean titles: {n('title', 'clean')} of {sum(bool(r.get('title')) for r in scored)}"]
    if cost is not None and results:
        dollars, every = cost
        out.append(f"- Model credit: ${dollars:.4f}, ${dollars / len(results):.5f} a part"
                   + ("" if every else " (some runs have no spend.jsonl: not counted)"))
    if len(scored) < len(results):
        out.append(f"- {len(results) - len(scored)} photos with no answer key row (not scored)")
    unconfirmed = sum(not r["confirmed"] for r in scored)
    if unconfirmed:
        out.append(f"- {unconfirmed} answer{'s' if unconfirmed != 1 else ''} not yet confirmed by the owner")
    out += ["", "| Photo | Part | Row | Priced | Part right | Number | Title | BEAR's line |",
            "|---|---|---|---|---|---|---|---|"]
    for r in results:
        priced = {True: "yes", False: "no"}.get(r.get("priced"), "")
        detail = (r.get("line") or r.get("why") or "") + (f" ({r['note']})" if r.get("note") else "")
        out.append(f"| {r['photo']} | {r.get('answer', '')} | {r['result']} | {priced} | {r.get('part', '')} | "
                   f"{r.get('number', '')} | {r.get('title', '')} | {detail.replace('|', ' ')} |")
    return "\n".join(out)


def main(argv):
    whole = argv[:1] == ["--all"]
    argv = argv[1:] if whole else argv
    if len(argv) < 2:
        sys.exit(__doc__)
    answers = load_answer_key(argv[0])
    if whole:
        print(rows_summary(score_rows(answers, argv[1:]), run_cost(argv[1:])))
    else:
        print(summary(score([a for a in answers if a["null_part"]], argv[1:])))


if __name__ == "__main__":
    main(sys.argv[1:])
