"""What BEAR has to say about each row goes in row_notes.json next to results.xlsx, never in the row: the
rows are uploaded to eBay as they are. One entry per part photo:

  {"photo": "006.jpeg", "number": "93700-1P950", "happened": ["photo check said no to 93700-1P950"]}

`number` is the part number the photo read found (null when it found none) and `happened` is a list of
plain sentences, empty when there is nothing to say. When a part priced with no part number keeps a number
at the end of its title (check_on_ebay.kept_number), `happened` says which: "kept 91850-1P021 in the title". Fixed rules on the run's own files, no AI."""
import json
import ebay_and_ai as c, check_on_ebay


def read_json(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):   # test mode saves no photo reads
        return {}


def note(photo, used, read, trace, kept=None):
    """One photo's entry. used: the row's part number ('' or 'FAILED' when it has none); read: its photo
    read; trace: its run notes; kept: the number at the end of its title when it has no part number."""
    cands = [x for role in ("primary", "unclear") for x in read.get("candidates") or []
             if x.get("role") == role and x.get("text") and not check_on_ebay.is_brand(x["text"])]
    number = next((x["text"] for x in cands if c.norm(x["text"]) == c.norm(used)),
                  cands[0]["text"] if cands else None)
    happened = [f"no eBay listing for {v['text']}" for v in trace.get("verified") or []
                if number and c.norm(v["text"]) == c.norm(number) and not v["n"] and not v["err"]]
    happened += [f"part-type check said no to {t['text']}" for t in trace.get("type_check") or [] if not t["ok"]]
    happened += [f"photo check said no to {text}" for text, ok in (trace.get("gate") or {}).get("tried") or []
                 if not ok]
    happened += [f"listing check rejected every listing for {text}" for text in trace.get("veto_all") or []]
    null = trace.get("null_part_id") or {}
    how = ("null part ID" if null.get("mode") == "on" else   # in test mode its answer is only the second tab
           "no-number pricing" if trace.get("to_stage4") else None)
    if number and how and used in ("", "FAILED"):
        happened.append(f"{number} not used to price the part: " + (
            f"priced as a null part by {how}" if not used else f"a null part, but {how} didn't price it"))
    if number and used not in ("", "FAILED") and c.norm(used) != c.norm(number):
        happened.append(f"{used} used in place of {number}")
    if kept:
        happened.append(f"kept {kept} in the title")
    return {"photo": photo, "number": number, "happened": happened}


def write(run, rows, trace, kept):
    """run: the run folder; rows: build_lines.parse_row's fields, one per photo; kept: {photo: number} for
    the parts priced with no part number whose title ends with a kept number."""
    reads = read_json(run / "stage1.json")
    notes = [note(f[0], f[1], reads.get(f[0]) or {}, trace.get(f[0]) or {}, kept.get(f[0]) if not f[1] else None)
             for f in rows]
    (run / "row_notes.json").write_text(json.dumps(notes, indent=1))
