#!/usr/bin/env python3
"""
The final check: checks every finished line (part info | price | eBay category ID | url | photo)
against the lines the earlier steps found, fixes what has one right answer, and flags the rest.

It catches mistakes in the layout, not the content: a row out of order, a row pointing at the
wrong photo, a price that breaks the x.99 / 19.99 rule, a FAILED row with stray price or URL text,
a title (the part info) longer than eBay's 80 characters. Fixed rules, no AI. It never judges
whether the part or the price is right.
(The finished lines used to be written by an AI, "Agent 3", which is why the file names below
still say agent3 and agent2: they are kept because the server's saved runs use them.)

Usage:
    python3 run_steps/final_check.py <agent3_output_file> <agent2_input_lines_file> [backup_path]

Exit codes:
    0 -- no unrepairable issues found (repairs may still have been applied and saved).
    2 -- at least one issue could not be safely repaired; see the report for detail.
"""

import json
import os
import re
import sys
import tempfile

from fit_title import EBAY_TITLE_LIMIT

# The failure strings BEAR writes: the four the v4 prompt defines verbatim (agent3_instructions
# section "Input" + "Absolute rules"), plus the rows run_steps/run.py writes for an unreadable photo
# (FAIL_PHOTO, FAIL_READ) and for the service that failed (fail_cause). Anything claiming to be a
# failure row that isn't exactly one of these -- or the NO PART NUMBER shape below -- is not something we can trust
# enough to silently clean up, so it gets marked instead of repaired.
FAILURE_PATTERNS = {
    "FAILED - Agent 1 - Could Not Produce Clear Part Number",
    "FAILED - Agent 1 - Photo Could Not Be Opened",
    "FAILED - Agent 1 - Photo Read Unavailable",
    "FAILED - Agent 2 - No eBay Listing Found",
    "FAILED - Agent 2 - eBay Lookup Unavailable",
    "FAILED - Agent 2 - Jev Unavailable",
    "FAILED - Agent 2 - Model Unavailable",
    "FAILED - Agent 2 - Spend Limit Reached",
    "FAILED - Agent 2 - Unexpected Error",
    "FAILED - Agent 3 - Malformed Input Line",
}

# `NO PART NUMBER - <vehicle> - <location>`, with vehicle and/or location optionally
# omitted (both, either, or neither -- the prompt allows all four shapes). We don't try
# to validate the vehicle/location text itself; we only need to recognise the row as a
# genuine "no part number" row so its price/url fields get the same empty-field rule as
# a failure row.
NO_PART_NUMBER_RE = re.compile(r"^NO PART NUMBER( - .+)?$")
FALLBACK_RE = re.compile(r"^FAILED - Null part ID failed \(fallback below\) - .*\S.*$")

PRICE_FLOOR = 19.99

# Written by run_steps/build_lines.py next to the input lines: {photo: [kind of part, ...]}. An exterior
# part's eBay title (a body panel, matched by paint colour) has no part number: its layout leaves it out.
PART_KINDS = "part_kinds.json"

FIELD_COUNT = 5
IMAGE = 4  # index of the image filename field


class Row:
    """One line of Agent 3's output, tracked through validation and repair."""

    def __init__(self, raw, index):
        self.raw = raw
        self.index = index  # arrival order, used to keep sort stable on ties
        self.parse_error = False
        self.fields = None  # [part_info, price, category, url, image] once parsed
        self.repairs = []  # human-readable notes: silently-applied fixes
        self.marks = []  # human-readable notes: could not repair, must flag
        self.long_title = None  # the mark for a title over eBay's limit, also in marks

    def rebuild_raw(self):
        """Reconstruct the output line from (possibly repaired) fields."""
        if self.parse_error:
            return self.raw
        return join_fields(self.fields)


def parse_output_line(line, index):
    """Rule 1: split into exactly 5 fields on the pipe delimiter. A bad split is left
    untouched (not repaired) but still counted -- guessing at field boundaries risks
    corrupting data worse than the original mistake.

    We split on bare '|' and strip whitespace from each piece rather than literally on
    ' | ': the prompt's own failure-row example (`FAILED - ... Found | | | file.JPEG`)
    writes an empty field as nothing between two separators, which makes consecutive
    empty fields share a single space (`| | |`, not `|  |  |`). Splitting on the
    3-character ' | ' token eats across that shared space and undercounts fields on
    every failure/no-part-number row -- confirmed against the v4 fixture, where
    literal ' | ' splitting misparses every failure line.
    """
    row = Row(line, index)
    fields = [piece.strip() for piece in line.split("|")]
    if len(fields) != FIELD_COUNT:
        row.parse_error = True
        row.marks.append(
            f"malformed line: split on ' | ' gave {len(fields)} fields, expected {FIELD_COUNT}"
        )
        return row
    row.fields = fields
    return row


def join_fields(fields):
    """Rebuild a 5-field line with the spacing the v4 prompt used for empty fields.

    Plain " | ".join(fields) is wrong here: an empty field between two separators
    should leave a *single* space between the two pipes ("| | |", as in every
    failure-row example in the prompt and fixture), but joining with the 3-char
    " | " token produces a double space for each empty field ("|  |  |"). Instead,
    emit a literal "|" token between every pair of fields, only emit a field's own
    text when it's non-empty, and join everything with single spaces -- this is
    the construction that actually reproduces "text | | | filename".
    """
    tokens = []
    for i, field in enumerate(fields):
        if i > 0:
            tokens.append("|")
        if field:
            tokens.append(field)
    return " ".join(tokens)


def normalize_partnum(text):
    """Letters and digits only, uppercased: the same as run_steps/ebay_and_ai.py norm(), which
    run_steps/build_lines.py uses to write the number into the finished line. Stripping only
    hyphens and spaces here flagged numbers read with dots or slashes (4F0.820.511.A,
    8A61-A27000/01, 96.728.750.80) as "invented" when they were the same number."""
    return "".join(ch for ch in text.upper() if ch.isalnum())


def parse_input_file(path):
    """Read the Agent-2-lines file Agent 3 processed (argv[2]). Returns:
        index: dict filename -> list of {"part_number_norm": str|None, "is_failed": bool}
        line_count: number of non-empty lines (for the count-parity check)
    One filename can legitimately appear more than once (two parts, one photo), hence
    the list rather than a single record per filename."""
    index = {}
    line_count = 0
    with open(path, encoding="utf-8") as f:
        for raw_line in f:
            line = raw_line.rstrip("\n")
            if not line.strip():
                continue
            line_count += 1
            fields = line.split(" | ")
            filename = fields[0].strip()
            if len(fields) < 2:
                # No ' | ' at all (Agent 3's own malformed-input case). No usable
                # part-number field, but the filename slot still needs registering
                # so it counts as "claimed" and doesn't look like an orphan.
                index.setdefault(filename, []).append(
                    {"part_number_norm": None, "is_failed": False}
                )
                continue
            is_failed = fields[1].strip() == "FAILED"
            part_number_norm = None if is_failed else normalize_partnum(fields[1].strip())
            index.setdefault(filename, []).append(
                {"part_number_norm": part_number_norm, "is_failed": is_failed}
            )
    return index, line_count


def extract_image_number(filename):
    """Rule 2a: sort key is the first run of digits in the filename; None (sorts
    first) when there are no digits at all, matching the prompt's row-order rule."""
    match = re.search(r"\d+", filename)
    return int(match.group()) if match else None


def extract_trailing_partnumber(part_info):
    """The part number is always the last token of the part-info field (prompt:
    "It is the last thing in the part info field"), written as one uppercase
    alnum run with no hyphens or spaces. Anything else in that position means we
    can't identify a part number to cross-check -- return None rather than guess."""
    text = part_info.rstrip()
    if not text:
        return None
    last_token = text.rsplit(None, 1)[-1]
    return last_token if re.fullmatch(r"[A-Z0-9]+", last_token) else None


def is_known_failure_shape(part_info):
    return (
        part_info in FAILURE_PATTERNS
        or NO_PART_NUMBER_RE.match(part_info) is not None
        or FALLBACK_RE.match(part_info) is not None
    )


def looks_like_failure_shape(part_info):
    """Starts like a failure/no-part-number row but didn't match the known-good
    patterns above -- e.g. a reworded failure reason. Never repaired (rule 3b)."""
    return part_info.startswith("FAILED - ") or part_info.startswith("NO PART NUMBER")


def fix_price(raw_price):
    """Rules 2c/2d combined: normalize format, then apply the prompt's own price
    rules (round up to the next .99, then floor at 19.99, floor applied last) so
    the repaired value is always what Agent 3 was supposed to produce, not just a
    reformatted version of what it wrote.

    Returns (new_value, repaired, mark_reason). mark_reason is set (and new_value
    is the untouched original) when the field can't be parsed as a number at all.
    """
    raw_price = raw_price.strip()
    if raw_price == "":
        return "", False, None  # empty price is valid on failure/no-part-number rows

    match = re.search(r"\d+(?:\.\d+)?", raw_price)
    if not match:
        return raw_price, False, f"price unparseable: {raw_price!r}"

    value = float(match.group())
    whole = int(value)
    candidate = whole + 0.99
    if candidate < value - 1e-9:  # e.g. value=27.995 -> whole+.99 not yet >= value
        candidate += 1.0
    if candidate < PRICE_FLOOR:
        candidate = PRICE_FLOOR
    new_value = f"{candidate:.2f}"

    repaired = new_value != raw_price
    return new_value, repaired, None


def repair_row_order(rows):
    """Rule 2a: stable-sort all successfully-parsed rows by image number ascending;
    parse-error rows have no trustworthy image field, so they're anchored at the end
    (still in their own arrival order) rather than guessed at."""
    def sort_key(row):
        if row.parse_error:
            return (1, 0)
        image_num = extract_image_number(row.fields[IMAGE])
        return (0, -1 if image_num is None else image_num)

    original_order = list(rows)
    rows.sort(key=sort_key)  # stable: ties keep arrival order automatically
    if rows != original_order:
        for row in rows:
            row.repairs.append("row order: resorted by image number ascending")
        return True
    return False


def repair_image_field_remap(rows, input_filenames, input_index):
    """Rule 2b: the row-shift cascade repair.

    Signature of a row-shift: one input filename is claimed (as the image field) by two
    output rows, while another input filename is claimed by none (an "orphan").
    That happens when Agent 3 drops or duplicates a row and every row after it
    silently inherits the previous row's image reference. We resolve it only when
    exactly one of the duplicate-claiming rows has a part number that uniquely
    matches the orphan's input record -- if that match isn't unique, remapping
    would be a guess, so we leave it for the mark pass instead.
    """
    claim_counts = {}
    for row in rows:
        if row.parse_error:
            continue
        claim_counts[row.fields[IMAGE]] = claim_counts.get(row.fields[IMAGE], 0) + 1

    orphans = [fn for fn in input_filenames if fn not in claim_counts]
    duplicated = [fn for fn, count in claim_counts.items() if count > 1]

    for filename in duplicated:
        claimants = [
            row for row in rows
            if not row.parse_error
            and row.fields[IMAGE] == filename
            and not is_known_failure_shape(row.fields[0])
        ]
        for orphan in list(orphans):
            orphan_partnums = {
                rec["part_number_norm"] for rec in input_index.get(orphan, [])
                if not rec["is_failed"]
            }
            matching_claimants = [
                row for row in claimants
                if extract_trailing_partnumber(row.fields[0]) in orphan_partnums
                and extract_trailing_partnumber(row.fields[0]) is not None
            ]
            if len(matching_claimants) == 1:
                row = matching_claimants[0]
                old = row.fields[IMAGE]
                row.fields[IMAGE] = orphan
                row.repairs.append(f"image field remap (row-shift cascade): {old!r} -> {orphan!r}")
                orphans.remove(orphan)
                break


def read_part_kinds(input_path):
    """{photo: [kind, ...]} from part_kinds.json beside the input lines file, or {} when there is none
    (a run saved before titles were laid out by the kind of part, or the tests' bare files)."""
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(input_path)), PART_KINDS), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def validate_rows(rows, input_index, input_filenames, part_kinds=None):
    """Rules 2c/2d/2e (repair) and 3b/3c/3d/3e (mark) for every successfully-parsed
    row. Row order and image remap have already run by the time this is called."""
    part_kinds = part_kinds or {}
    for row in rows:
        if row.parse_error:
            continue
        part_info, price, category, url, image = row.fields

        if is_known_failure_shape(part_info):
            # Rule 2e: failure / no-part-number rows must carry no price, category or url.
            if price != "" or category != "" or url != "":
                row.fields[1:4] = ["", "", ""]
                row.repairs.append("cleared stray price/category/url on failure/no-part-number row")
            continue

        if looks_like_failure_shape(part_info):
            # Rule 3b: starts like a failure row but doesn't match a known pattern
            # exactly -- never guess at what it was supposed to say.
            row.marks.append(f"unrecognised failure/no-part-number pattern: {part_info!r}")
            continue

        # Success row: title length, price, url, and part-number cross-check against the input.
        if len(part_info) > EBAY_TITLE_LIMIT:
            # Flagged, never cut: only a person can tell which words this title can lose.
            row.long_title = (f"title is {len(part_info)} characters, over eBay's {EBAY_TITLE_LIMIT}: "
                              "shorten it by hand before listing")
            row.marks.append(row.long_title)

        new_price, repaired, mark_reason = fix_price(price)
        if mark_reason:
            row.marks.append(mark_reason)
        elif repaired:
            row.fields[1] = new_price
            row.repairs.append(f"price normalized: {price!r} -> {new_price!r}")

        if url != "" and not url.startswith("http"):
            row.marks.append(f"url does not start with http: {url!r}")

        part_number = extract_trailing_partnumber(part_info)
        records = input_index.get(image)
        if records is None:
            row.marks.append(
                f"image {image!r} not found in input file and could not be "
                "unambiguously remapped"
            )
            continue
        input_partnums = {rec["part_number_norm"] for rec in records if not rec["is_failed"]}
        if part_number is None and "" in input_partnums:
            # A part priced with no part number (run_steps/price_without_number.py): its input line has a
            # blank number and the part info ends at the name, so there is nothing to cross-check.
            continue
        if part_number is None and "exterior" in (part_kinds.get(image) or []) and input_partnums:
            # An exterior part's title ends at the name: its layout has no part number.
            continue
        if part_number is None or part_number not in input_partnums:
            row.marks.append(
                f"part number {part_number!r} not found among input records for "
                f"{image!r} (invented or changed number)"
            )


def write_backup(output_path, backup_path):
    with open(output_path, encoding="utf-8") as f:
        original = f.read()
    with open(backup_path, "w", encoding="utf-8") as f:
        f.write(original)


def write_repaired_file(output_path, rows):
    """Atomic write: build the new content in a tempfile in the same directory, then
    os.replace it over the original. Avoids ever leaving a half-written output file
    if the process is interrupted mid-write."""
    directory = os.path.dirname(os.path.abspath(output_path)) or "."
    content = "\n".join(row.rebuild_raw() for row in rows) + "\n"
    fd, tmp_path = tempfile.mkstemp(dir=directory, prefix=".agent3_validator_")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
        os.replace(tmp_path, output_path)
    except BaseException:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        raise


def build_report(rows, file_level_marks):
    total = len(rows)
    marked = [r for r in rows if r.marks]
    repaired_only = [r for r in rows if r.repairs and not r.marks]
    clean_pass = [r for r in rows if not r.repairs and not r.marks]

    lines = [
        "Agent 3 output validation report",
        f"  total lines : {total}",
        f"  pass        : {len(clean_pass)}",
        f"  repaired    : {len(repaired_only)}",
        f"  marked      : {len(marked)}",
        "",
    ]
    if file_level_marks:
        lines.append("File-level issues:")
        for note in file_level_marks:
            lines.append(f"  - {note}")
        lines.append("")
    for row in rows:
        if not row.repairs and not row.marks:
            continue
        label = row.fields[IMAGE] if row.fields else row.raw[:60]
        lines.append(f"Line (image={label!r}):")
        for note in row.repairs:
            lines.append(f"  [repaired] {note}")
        for note in row.marks:
            lines.append(f"  [MARKED]   {note}")
    return "\n".join(lines)


def _validate(output_path, input_path):
    """Parse and validate output_path against input_path without modifying any file on disk."""
    with open(output_path, encoding="utf-8") as f:
        output_lines = [line.rstrip("\n") for line in f if line.strip()]

    input_index, input_line_count = parse_input_file(input_path)
    input_filenames = set(input_index.keys())

    rows = [parse_output_line(line, i) for i, line in enumerate(output_lines)]

    file_level_marks = []
    if len(output_lines) < input_line_count:
        file_level_marks.append(
            f"line count deficit: {len(output_lines)} output lines vs "
            f"{input_line_count} input lines -- rows may have been lost"
        )

    reordered = repair_row_order(rows)
    repair_image_field_remap(rows, input_filenames, input_index)
    validate_rows(rows, input_index, input_filenames, read_part_kinds(input_path))
    return rows, file_level_marks, reordered


def flagged_photos(output_path, input_path):
    """Read-only check: photo names the final check marked or had to repair, or None on file-level issues.
    A line flagged only for a title over eBay's limit is not in it: its number and price are not in doubt,
    so it can still join the part number test set (run_steps/collect_test_parts.py)."""
    rows, file_level_marks, _ = _validate(output_path, input_path)
    if file_level_marks:
        return None
    return {row.fields[IMAGE] for row in rows
            if row.fields and (row.repairs or [m for m in row.marks if m != row.long_title])}


def run_validator(output_path, input_path, backup_path=None):
    """Core entry point, callable directly from tests without going through argv/exit."""
    if backup_path:
        write_backup(output_path, backup_path)

    rows, file_level_marks, reordered = _validate(output_path, input_path)

    any_repairs = reordered or any(r.repairs for r in rows)
    any_marks = bool(file_level_marks) or any(r.marks for r in rows)

    if any_repairs:
        write_repaired_file(output_path, rows)

    report = build_report(rows, file_level_marks)
    return report, any_marks


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return 1
    output_path = sys.argv[1]
    input_path = sys.argv[2]
    backup_path = sys.argv[3] if len(sys.argv) > 3 else None

    report, any_marks = run_validator(output_path, input_path, backup_path)
    print(report)
    return 2 if any_marks else 0


if __name__ == "__main__":
    sys.exit(main())
