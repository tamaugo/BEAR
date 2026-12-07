#!/usr/bin/env python3
"""Offline checks for keeping eBay titles within 80 characters (run_steps/fit_title.py). No network, no cost:
a title's pieces go in, the title and whether it needs a person to shorten it come out.

usage: python3 tests/test_fit_title_offline.py
"""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "run_steps"))
from fit_title import fit_title, EBAY_TITLE_LIMIT, DROP_ORDER  # noqa: E402

FAILS = []


def check(what, got, want):
    if got != want:
        FAILS.append(f"{what}: got {got!r}, want {want!r}")


def venga(part_name):
    """The interior parts example, with its part name swapped for part_name."""
    return [("make", "KIA"), ("model", "VENGA"), ("generation", "MK1"), ("year", "2012"),
            ("engine", "1.4 PETROL"), ("dash", "-"), ("part_name", part_name), ("part_number", "974901P000EQ")]


def joined(pieces, leave_out=()):
    return " ".join(t for f, t in pieces if f not in leave_out)


check("eBay's limit is 80", EBAY_TITLE_LIMIT, 80)
check("the extras, least useful first", DROP_ORDER,
      ("spec", "facelift", "generation", "gearbox", "colour", "engine_code", "engine"))

# A title within the limit is left exactly as it is, MK and all.
EXAMPLE = "KIA VENGA MK1 2012 1.4 PETROL - Off Side Front Dashboard Vent 974901P000EQ"
check("under 80: unchanged", fit_title(venga("Off Side Front Dashboard Vent")), (EXAMPLE, False))
exactly = venga("Off Side Front Dashboard Air Vent T")
check("exactly 80 is 80", len(joined(exactly)), 80)
check("exactly 80: unchanged", fit_title(exactly), (joined(exactly), False))

# Over 80: the MK goes before anything that matters most, and the year stays.
check("over 80: MK dropped, year kept", fit_title(venga("Off Side Front Dashboard Air Vent Trim")),
      ("KIA VENGA 2012 1.4 PETROL - Off Side Front Dashboard Air Vent Trim 974901P000EQ", False))

# Every extra in order, checking the length after each.
EVERYTHING = [("make", "MERCEDES-BENZ"), ("model", "SPRINTER"), ("generation", "W906"), ("year", "2014"),
              ("engine", "2.1 DIESEL"), ("gearbox", "6 SPEED MANUAL"), ("engine_code", "OM651"),
              ("facelift", "PRE-FACELIFT"), ("spec", "EXECUTIVE"), ("colour", "ARCTIC WHITE 9147"),
              ("dash", "-"), ("part_name", "Egr Valve"), ("part_number", "A6510900628")]
SHORT = [(f, "MERCEDES" if f == "make" else t) for f, t in EVERYTHING]
title_at = len(joined(SHORT))
steps = [()]
for field in DROP_ORDER:
    steps.append(steps[-1] + (field,))
for gone in steps:
    want = joined(SHORT, gone)
    check(f"fits once {list(gone) or 'the make is shortened'} are gone", fit_title(EVERYTHING, limit=len(want)),
          (want, False))
check("MERCEDES-BENZ is shortened before any extra goes",
      fit_title(EVERYTHING, limit=len(joined(EVERYTHING)) - 1)[0].split()[0], "MERCEDES")
check("typed as two words too", fit_title([("make", "MERCEDES BENZ")] + EVERYTHING[1:], limit=title_at)[0].split()[:2],
      ["MERCEDES", "SPRINTER"])
check("other makes never shortened",
      fit_title([("make", "VOLKSWAGEN")] + EVERYTHING[1:], limit=40)[0].startswith("VOLKSWAGEN SPRINTER"), True)

# What matters most is never dropped: a title that still doesn't fit keeps only that, whole, and is flagged.
title, flagged = fit_title(EVERYTHING, limit=20)
check("can't fit: flagged", flagged, True)
check("can't fit: make, model, year, dash, part name, part number",
      title, "MERCEDES SPRINTER 2014 - Egr Valve A6510900628")
check("no word cut short", set(title.split()) <= {w for _, t in SHORT for w in t.split()}, True)

# The real-length examples.
check("Ford Transit engine part fits", fit_title([
    ("make", "FORD"), ("model", "TRANSIT"), ("generation", "MK8"), ("year", "2016"), ("engine", "2.0 ECOBLUE DIESEL"),
    ("gearbox", "6 SPEED MANUAL"), ("engine_code", "YLF6"), ("dash", "-"), ("part_name", "Egr Valve Cooler Assembly"),
    ("part_number", "GK2Q9U438AA")]),
    ("FORD TRANSIT 2016 2.0 ECOBLUE DIESEL - Egr Valve Cooler Assembly GK2Q9U438AA", False))
check("body panel: spec, facelift and colour go", fit_title([
    ("make", "LAND ROVER"), ("model", "RANGE ROVER SPORT L494"), ("year", "2016"), ("facelift", "PRE-FACELIFT"),
    ("spec", "HSE"), ("colour", "SANTORINI BLACK 1AG"), ("dash", "-"), ("part_name", "Off Side Front Wing Panel"),
    ("part_number", "LR045046")]),
    ("LAND ROVER RANGE ROVER SPORT L494 2016 - Off Side Front Wing Panel LR045046", False))

if FAILS:
    print("\n".join(FAILS))
    sys.exit(f"eBay title checks: {len(FAILS)} failed")
print("eBay title checks: all passed")
