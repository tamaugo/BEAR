#!/usr/bin/env python3
"""
Self-asserting test suite for run_steps/final_check.py.

Stdlib-only, no network, no external fixtures required beyond what each test builds
itself in a tempdir. Each test writes an Agent-3-shaped output file and an Agent-2-
shaped input file, runs the validator's core entry point directly (run_validator, not
subprocess -- faster and gives direct access to the report string / exit signal), and
asserts on the resulting report, exit signal, and (where relevant) the repaired file
contents on disk.
"""

import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "run_steps"))

from final_check import flagged_photos, run_validator  # noqa: E402

FAILURES = []


def check(name, condition, detail=""):
    if condition:
        print(f"PASS: {name}")
    else:
        print(f"FAIL: {name} {detail}")
        FAILURES.append(name)


def write(path, content):
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def with_tempdir(fn):
    """Run fn(tmpdir) inside a fresh temp directory, always cleaned up."""
    with tempfile.TemporaryDirectory() as tmpdir:
        fn(tmpdir)


# ---------------------------------------------------------------------------
# 1. Sorted pass-through: correct file in, no repairs, no marks, exit clean.
# ---------------------------------------------------------------------------
def test_sorted_pass_through(tmpdir):
    input_path = os.path.join(tmpdir, "input.md")
    output_path = os.path.join(tmpdir, "output.md")
    write(input_path, "img_1.jpg | AAA111 | Part A | 9886 | 10.00 | http://a\n"
                       "img_2.jpg | BBB222 | Part B | 9886 | 10.00 | http://b\n")
    write(output_path,
          "VEH - Part A AAA111 | 19.99 | 9886 | http://a | img_1.jpg\n"
          "VEH - Part B BBB222 | 19.99 | 9886 | http://b | img_2.jpg\n")
    original = read(output_path)
    report, any_marks = run_validator(output_path, input_path)
    check("sorted pass-through: no marks", any_marks is False, report)
    check("sorted pass-through: pass count 2", "pass        : 2" in report, report)
    check("sorted pass-through: file untouched", read(output_path) == original)


# ---------------------------------------------------------------------------
# 2. Out-of-order repair: rows sorted by image number ascending.
# ---------------------------------------------------------------------------
def test_out_of_order_repair(tmpdir):
    input_path = os.path.join(tmpdir, "input.md")
    output_path = os.path.join(tmpdir, "output.md")
    write(input_path, "img_1.jpg | AAA111 | Part A | 9886 | 10.00 | http://a\n"
                       "img_2.jpg | BBB222 | Part B | 9886 | 10.00 | http://b\n")
    write(output_path,
          "VEH - Part B BBB222 | 19.99 | 9886 | http://b | img_2.jpg\n"
          "VEH - Part A AAA111 | 19.99 | 9886 | http://a | img_1.jpg\n")
    report, any_marks = run_validator(output_path, input_path)
    lines = [l for l in read(output_path).splitlines() if l.strip()]
    check("out-of-order: repaired, no marks", any_marks is False, report)
    check("out-of-order: img_1 now first", lines[0].endswith("img_1.jpg"), lines)
    check("out-of-order: img_2 now second", lines[1].endswith("img_2.jpg"), lines)
    check("out-of-order: repaired count 2", "repaired    : 2" in report, report)


# ---------------------------------------------------------------------------
# 3. Price floor repair: below 19.99 -> 19.99.
# ---------------------------------------------------------------------------
def test_price_floor_repair(tmpdir):
    input_path = os.path.join(tmpdir, "input.md")
    output_path = os.path.join(tmpdir, "output.md")
    write(input_path, "img_1.jpg | AAA111 | Part A | 9886 | 5.00 | http://a\n")
    write(output_path, "VEH - Part A AAA111 | 5.00 | 9886 | http://a | img_1.jpg\n")
    report, any_marks = run_validator(output_path, input_path)
    out = read(output_path)
    check("price floor: repaired to 19.99", "| 19.99 | " in out, out)
    check("price floor: no marks", any_marks is False, report)


# ---------------------------------------------------------------------------
# 4. Price format repair: '19.9' -> floors/normalizes to '19.99'.
# ---------------------------------------------------------------------------
def test_price_format_repair(tmpdir):
    input_path = os.path.join(tmpdir, "input.md")
    output_path = os.path.join(tmpdir, "output.md")
    write(input_path, "img_1.jpg | AAA111 | Part A | 9886 | 19.90 | http://a\n")
    write(output_path, "VEH - Part A AAA111 | 19.9 | 9886 | http://a | img_1.jpg\n")
    report, any_marks = run_validator(output_path, input_path)
    out = read(output_path)
    check("price format: '19.9' -> '19.99'", "| 19.99 | " in out, out)
    check("price format: no marks", any_marks is False, report)


# ---------------------------------------------------------------------------
# 5. Rounding repair: 25.00 -> 25.99 (round up to next .99, never down).
# ---------------------------------------------------------------------------
def test_price_rounding_repair(tmpdir):
    input_path = os.path.join(tmpdir, "input.md")
    output_path = os.path.join(tmpdir, "output.md")
    write(input_path, "img_1.jpg | AAA111 | Part A | 9886 | 25.00 | http://a\n")
    write(output_path, "VEH - Part A AAA111 | 25.00 | 9886 | http://a | img_1.jpg\n")
    report, any_marks = run_validator(output_path, input_path)
    out = read(output_path)
    check("rounding: 25.00 -> 25.99", "| 25.99 | " in out, out)
    check("rounding: no marks", any_marks is False, report)


# ---------------------------------------------------------------------------
# 6. Row-shift remap repair: a duplicated image claim + one orphan input
#    filename, resolved via the unique part-number match.
# ---------------------------------------------------------------------------
def test_row_shift_remap_repair(tmpdir):
    input_path = os.path.join(tmpdir, "input.md")
    output_path = os.path.join(tmpdir, "output.md")
    write(input_path,
          "img_1.jpg | AAA111 | Part A | 9886 | 10.00 | http://a\n"
          "img_2.jpg | BBB222 | Part B | 9886 | 10.00 | http://b\n"
          "img_3.jpg | CCC333 | Part C | 9886 | 10.00 | http://c\n")
    # img_2.jpg's row wrongly claims img_3.jpg (a row-shift cascade); img_3.jpg's own
    # row still correctly claims img_3.jpg too, so img_3.jpg is duplicated and img_2.jpg
    # (the true home of BBB222) is an orphan -- exactly the row-shift signature.
    write(output_path,
          "VEH - Part A AAA111 | 19.99 | 9886 | http://a | img_1.jpg\n"
          "VEH - Part B BBB222 | 19.99 | 9886 | http://b | img_3.jpg\n"
          "VEH - Part C CCC333 | 19.99 | 9886 | http://c | img_3.jpg\n")
    report, any_marks = run_validator(output_path, input_path)
    out = read(output_path)
    check("row-shift: BBB222 remapped to img_2.jpg",
          "Part B BBB222 | 19.99 | 9886 | http://b | img_2.jpg" in out, out)
    check("row-shift: CCC333 stays on img_3.jpg",
          "Part C CCC333 | 19.99 | 9886 | http://c | img_3.jpg" in out, out)
    check("row-shift: no marks", any_marks is False, report)


# ---------------------------------------------------------------------------
# 7. Failure-row cleanup repair: stray price/category/url cleared on a known pattern.
# ---------------------------------------------------------------------------
def test_failure_row_cleanup_repair(tmpdir):
    input_path = os.path.join(tmpdir, "input.md")
    output_path = os.path.join(tmpdir, "output.md")
    write(input_path, "img_1.jpg | FAILED | Agent 1 | Could Not Produce Clear Part Number\n")
    write(output_path,
          "FAILED - Agent 1 - Could Not Produce Clear Part Number | 9.99 | 9886 | http://x | img_1.jpg\n")
    report, any_marks = run_validator(output_path, input_path)
    out = read(output_path)
    check("failure cleanup: price/category/url cleared",
          "Number | | | | img_1.jpg" in out, out)
    check("failure cleanup: no marks", any_marks is False, report)


# ---------------------------------------------------------------------------
# 8. Unparseable price: marked, not repaired, file left untouched.
# ---------------------------------------------------------------------------
def test_unparseable_price_mark(tmpdir):
    input_path = os.path.join(tmpdir, "input.md")
    output_path = os.path.join(tmpdir, "output.md")
    write(input_path, "img_1.jpg | AAA111 | Part A | 9886 | 10.00 | http://a\n")
    write(output_path, "VEH - Part A AAA111 | ask seller | 9886 | http://a | img_1.jpg\n")
    original = read(output_path)
    report, any_marks = run_validator(output_path, input_path)
    check("unparseable price: marked", any_marks is True, report)
    check("unparseable price: reported in report", "unparseable" in report, report)
    check("unparseable price: file untouched", read(output_path) == original)


# ---------------------------------------------------------------------------
# 9. Count-mismatch mark: fewer output lines than input lines.
# ---------------------------------------------------------------------------
def test_count_mismatch_mark(tmpdir):
    input_path = os.path.join(tmpdir, "input.md")
    output_path = os.path.join(tmpdir, "output.md")
    write(input_path,
          "img_1.jpg | AAA111 | Part A | 9886 | 10.00 | http://a\n"
          "img_2.jpg | BBB222 | Part B | 9886 | 10.00 | http://b\n")
    write(output_path, "VEH - Part A AAA111 | 19.99 | 9886 | http://a | img_1.jpg\n")
    report, any_marks = run_validator(output_path, input_path)
    check("count mismatch: marked", any_marks is True, report)
    check("count mismatch: reported", "line count deficit" in report, report)


# ---------------------------------------------------------------------------
# 10. Invented part-number mark: output number doesn't match the input's.
# ---------------------------------------------------------------------------
def test_invented_part_number_mark(tmpdir):
    input_path = os.path.join(tmpdir, "input.md")
    output_path = os.path.join(tmpdir, "output.md")
    write(input_path, "img_1.jpg | AAA111 | Part A | 9886 | 10.00 | http://a\n")
    write(output_path, "VEH - Part A ZZZ999 | 19.99 | 9886 | http://a | img_1.jpg\n")
    original = read(output_path)
    report, any_marks = run_validator(output_path, input_path)
    check("invented part number: marked", any_marks is True, report)
    check("invented part number: reported", "invented or changed number" in report, report)
    check("invented part number: file untouched", read(output_path) == original)


# ---------------------------------------------------------------------------
# 11. Numbers read with dots or slashes are the same number once written without them
#     (server runs 2026-10-27 to 11-08: 4F0.820.511.A, 8A61-A27000/01, 96.728.750.80).
# ---------------------------------------------------------------------------
def test_punctuated_part_number_not_marked(tmpdir):
    input_path = os.path.join(tmpdir, "input.md")
    output_path = os.path.join(tmpdir, "output.md")
    write(input_path, "008.jpeg | 4F0.820.511.A | Heater Flap Motor | 33546 | 19.99 | http://a\n"
                      "009.jpeg | 8A61-A27000/01 | Window Regulator | 1 | 19.99 | http://b\n"
                      "010.jpeg | 96.728.750.80 | Solenoid Valve | 1 | 19.99 | http://c\n")
    write(output_path,
          "VEH - Heater Flap Motor 4F0820511A | 19.99 | 33546 | http://a | 008.jpeg\n"
          "VEH - Window Regulator 8A61A2700001 | 19.99 | 1 | http://b | 009.jpeg\n"
          "VEH - Solenoid Valve 9672875080 | 19.99 | 1 | http://c | 010.jpeg\n")
    report, any_marks = run_validator(output_path, input_path)
    check("punctuated part numbers: not marked", any_marks is False, report)
    write(output_path, "VEH - Heater Flap Motor 4F0820511B | 19.99 | 33546 | http://a | 008.jpeg\n"
                       "VEH - Window Regulator 8A61A2700001 | 19.99 | 1 | http://b | 009.jpeg\n"
                       "VEH - Solenoid Valve 9672875080 | 19.99 | 1 | http://c | 010.jpeg\n")
    report, any_marks = run_validator(output_path, input_path)
    check("punctuated part numbers: a real change is still marked", any_marks is True and "4F0820511B" in report, report)


# ---------------------------------------------------------------------------
# 12. Null part ID fallback rows: accepted, stray fields cleared, malformed marked.
# ---------------------------------------------------------------------------
def test_null_part_fallback_row(tmpdir):
    input_path = os.path.join(tmpdir, "input.md")
    output_path = os.path.join(tmpdir, "output.md")
    write(input_path, "img_1.jpg | FAILED | Agent 1 | Could Not Produce Clear Part Number\n")
    write(output_path,
          "FAILED - Null part ID failed (fallback below) - no listing for this car is this kind of part | 19.99 | 9886 | http://x | img_1.jpg\n")
    report, any_marks = run_validator(output_path, input_path)
    check("fallback row: not marked", any_marks is False, report)
    check("fallback row: stray fields cleared",
          read(output_path) == "FAILED - Null part ID failed (fallback below) - no listing for this car is this kind of part | | | | img_1.jpg\n",
          read(output_path))
    write(output_path, "FAILED - Null part ID failed (fallback below) -  | | | | img_1.jpg\n")
    report, any_marks = run_validator(output_path, input_path)
    check("fallback row without reason: marked", any_marks is True, report)


# ---------------------------------------------------------------------------
# 13. A title (the part info) over eBay's 80 characters is flagged for a person to shorten,
#     never cut; 80 exactly passes, FAILED rows are not titles.
# ---------------------------------------------------------------------------
def test_title_over_80_mark(tmpdir):
    input_path = os.path.join(tmpdir, "input.md")
    output_path = os.path.join(tmpdir, "output.md")
    write(input_path, "img_1.jpg | 974901P000EQ | Vent | 9886 | 10.00 | http://a\n"
                      "img_2.jpg | 974901P000EQ | Vent | 9886 | 10.00 | http://b\n"
                      "img_3.jpg |  | Door Handle | 9886 | 10.00 | http://c\n"
                      "img_4.jpg | FAILED | Agent 2 | eBay Lookup Unavailable\n")
    long_title = "KIA VENGA MK1 2012 1.4 PETROL - Off Side Front Dashboard Air Vent Trim 974901P000EQ"
    exactly_80 = "KIA VENGA MK1 2012 1.4 PETROL - Near Side Front Dashboard Air Vents 974901P000EQ"
    long_null_part = "KIA VENGA MK1 2012 1.4 PETROL 5 SPEED MANUAL G4FA - Near Side Front Door Handle Cover"
    check("title over 80: test lines are the lengths they should be",
          (len(long_title), len(exactly_80), len(long_null_part)) == (83, 80, 85))
    lines = (f"{long_title} | 19.99 | 9886 | http://a | img_1.jpg\n"
             f"{exactly_80} | 19.99 | 9886 | http://b | img_2.jpg\n"
             f"{long_null_part} | 19.99 | 9886 | http://c | img_3.jpg\n"
             "FAILED - Agent 2 - eBay Lookup Unavailable | | | | img_4.jpg\n")
    write(output_path, lines)
    report, any_marks = run_validator(output_path, input_path)
    check("title over 80: marked", any_marks is True, report)
    check("title over 80: says why", "title is 83 characters, over eBay's 80: shorten it by hand" in report, report)
    check("title over 80: a null part line too", "title is 85 characters" in report, report)
    check("title over 80: exactly 80 not marked", "img_2.jpg" not in report, report)
    check("title over 80: FAILED row not marked", "img_4.jpg" not in report, report)
    check("title over 80: never cut", read(output_path) == lines, read(output_path))
    check("title over 80: still joins the test set", flagged_photos(output_path, input_path) == set())
    write(output_path, lines.replace("| 19.99 | 9886 | http://a", "| abc | 9886 | http://a"))
    check("title over 80: another flag still counts", flagged_photos(output_path, input_path) == {"img_1.jpg"})


TESTS = [
    test_sorted_pass_through,
    test_out_of_order_repair,
    test_price_floor_repair,
    test_price_format_repair,
    test_price_rounding_repair,
    test_row_shift_remap_repair,
    test_failure_row_cleanup_repair,
    test_unparseable_price_mark,
    test_count_mismatch_mark,
    test_invented_part_number_mark,
    test_punctuated_part_number_not_marked,
    test_null_part_fallback_row,
    test_title_over_80_mark,
]


def main():
    for test in TESTS:
        with_tempdir(test)
    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILED: {', '.join(FAILURES)}")
        return 1
    print(f"All {len(TESTS)} test groups passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
