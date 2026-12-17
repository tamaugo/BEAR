"""What BEAR has to say about each row goes in row_notes.json next to results.xlsx, never in the row: the
rows are uploaded to eBay as they are. One entry per part photo:

  {"photo": "006.jpeg", "number": "93700-1P950", "happened": ["photo check said no to 93700-1P950"]}

`number` is the part number the photo read found (null when it found none) and `happened` is a list of
plain sentences, empty when there is nothing to say. Fixed rules on the run's own files, no AI."""
import json
import ebay_and_ai as c, check_on_ebay


def read_json(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):   # test mode saves no photo reads
        return {}


def note(photo, used, read, trace):
    """One photo's entry. used: the row's part number ('' or 'FAILED' when it has none); read: its photo
    read; trace: its run notes."""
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
    happened += [f"no listing's name matched the photo for {text}" for text in trace.get("no_name_match") or []]
    null = trace.get("null_part_id") or {}
    how = ("null part ID" if null.get("mode") == "on" else   # in test mode its answer is only the second tab
           "no-number pricing" if trace.get("to_stage4") else None)
    if number and how and used in ("", "FAILED"):
        happened.append(f"{number} not used to price the part: " + (
            f"priced as a null part by {how}" if not used else f"a null part, but {how} didn't price it"))
    if number and used not in ("", "FAILED") and c.norm(used) != c.norm(number):
        happened.append(f"{used} used in place of {number}")
    source = trace if used else trace.get("no_number") or null
    pick = source.get("pick") or {}
    if not used and pick.get("name_check") == "none fit":
        happened.append("no listing's name matched the photo")
    elif pick.get("rejected_title"):
        happened.append("the first listing did not match the photo: another listing and its price used")
    elif pick.get("name_check") in ("unsure", "unreadable"):
        happened.append("the photo could not confirm the listing's name: kept it")
    if pick.get("wrong_colour"):
        happened.append("the listing's colour is not the part's colour in the photo: left out of the name")
    return {"photo": photo, "number": number, "happened": happened}


def write(run, rows, trace):
    """run: the run folder; rows: build_lines.parse_row's fields, one per photo; trace: the run notes."""
    reads = read_json(run / "stage1.json")
    notes = [note(f[0], f[1], reads.get(f[0]) or {}, trace.get(f[0]) or {}) for f in rows]
    (run / "row_notes.json").write_text(json.dumps(notes, indent=1))
