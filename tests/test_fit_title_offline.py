#!/usr/bin/env python3
"""Offline checks for keeping eBay titles within 80 characters (run_steps/fit_title.py). No network, no cost:
a title's pieces go in, the title and whether it needs a person to shorten it come out.

usage: python3 tests/test_fit_title_offline.py
"""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "run_steps"))
from fit_title import fit_title, EBAY_TITLE_LIMIT  # noqa: E402

FAILS = []


def check(what, got, want):
    if got != want:
        FAILS.append(f"{what}: got {got!r}, want {want!r}")


def venga(part_name):
    """The interior parts example from issue #132, with its part name swapped for part_name."""
    return [("make", "Kia"), ("model", "Venga"), ("generation", "MK1"), ("year", "2012"),
            ("engine", "1.4 Petrol"), ("dash", "-"), ("part_name", part_name), ("part_number", "97490-1P000EQ")]


check("eBay's limit is 80", EBAY_TITLE_LIMIT, 80)

# A title within the limit is left exactly as it is, year and all.
EXAMPLE = "Kia Venga MK1 2012 1.4 Petrol - Off Side Front Dashboard Vent 97490-1P000EQ"
check("under 80: unchanged", fit_title(venga("Off Side Front Dashboard Vent")), (EXAMPLE, False))
exactly = venga("Off Side Front Dashboard Air Vents")
check("exactly 80: unchanged", fit_title(exactly), (" ".join(t for _, t in exactly), False))
check("exactly 80 is 80", len(fit_title(exactly)[0]), 80)

# The issue's example: the year goes first, because MK1 already gives the years.
check("issue example: year dropped", fit_title(venga("Off Side Front Dashboard Vent"), limit=len(EXAMPLE) - 1),
      ("Kia Venga MK1 1.4 Petrol - Off Side Front Dashboard Vent 97490-1P000EQ", False))
long = venga("Off Side Front Dashboard Air Vent Trim")
check("padded example is over 80", len(" ".join(t for _, t in long)) > 80, True)
check("padded example: year dropped, fits", fit_title(long),
      ("Kia Venga MK1 1.4 Petrol - Off Side Front Dashboard Air Vent Trim 97490-1P000EQ", False))

# With no generation the year is the only thing saying which car it fits: it stays.
title, flagged = fit_title([("make", "Kia"), ("model", "Venga"), ("year", "2012"), ("engine", "1.4 Petrol"),
                            ("dash", "-"), ("part_name", "Off Side Front Dashboard Air Vent Trim Panel Cover"),
                            ("part_number", "97490-1P000EQ")])
check("no generation: year kept", "2012" in title.split(), True)
check("no generation: flagged, not cut", (flagged, len(title) > 80), (True, True))

# Exterior parts: year, then spec edition, then facelift, checking the length after each.


def exterior(part_name):
    return [("make", "Kia"), ("model", "Venga"), ("generation", "MK1"), ("year", "2012"),
            ("facelift", "Facelift"), ("spec", "Edition 2"), ("colour", "Silver 9S"), ("dash", "-"),
            ("part_name", part_name)]


check("exterior: year enough", fit_title(exterior("Off Side Front Wing Panel Repeater")),
      ("Kia Venga MK1 Facelift Edition 2 Silver 9S - Off Side Front Wing Panel Repeater", False))
check("exterior: then spec", fit_title(exterior("Off Side Front Wing Panel With Repeater Lens")),
      ("Kia Venga MK1 Facelift Silver 9S - Off Side Front Wing Panel With Repeater Lens", False))
check("exterior: then facelift",
      fit_title(exterior("Off Side Front Wing Panel With Repeater Lens Trim")),
      ("Kia Venga MK1 Silver 9S - Off Side Front Wing Panel With Repeater Lens Trim", False))

# Make, model, the dash, part name and part number are never dropped, and nor are generation, engine,
# gearbox, engine code and colour. A title still over 80 comes back whole, as short as it can safely be,
# and flagged.
everything = [("make", "Mercedes-Benz"), ("model", "Sprinter"), ("generation", "W906"), ("year", "2014"),
              ("engine", "2.1 Diesel"), ("gearbox", "6 Speed Manual"), ("engine_code", "OM651.955"),
              ("facelift", "Pre-Facelift"), ("spec", "Executive"), ("colour", "Arctic White 9147"),
              ("dash", "-"), ("part_name", "Intake Manifold Inlet Pipe"), ("part_number", "A6510900628")]
title, flagged = fit_title(everything)
check("can't fit: flagged", flagged, True)
check("can't fit: the shortest safe title, Mercedes-Benz shortened to Mercedes",
      title, "Mercedes Sprinter W906 2.1 Diesel 6 Speed Manual OM651.955 Arctic White 9147 - "
             "Intake Manifold Inlet Pipe A6510900628")
kept = {f for f, _ in everything} - {"year", "spec", "facelift"}
everything = [(f, "Mercedes" if f == "make" else t) for f, t in everything]
for field, text in everything:
    if field in kept:
        check(f"never dropped: {field}", text in title, True)
check("no word cut short", set(title.split()) <= {w for _, t in everything for w in t.split()}, True)
check("words in their order", title.split(), [w for f, t in everything if f in kept for w in t.split()])

# Mercedes-Benz becomes Mercedes only when every other drop wasn't enough, and only then.
def sprinter(part_name, make="MERCEDES-BENZ"):
    return [("make", make), ("model", "SPRINTER"), ("generation", "W906"), ("engine", "2.1 DIESEL"),
            ("gearbox", "6 SPEED MANUAL"), ("engine_code", "OM651"), ("dash", "-"), ("part_name", part_name),
            ("part_number", "A6510900628")]


check("Mercedes-Benz kept when it fits", fit_title(sprinter("Egr")),
      ("MERCEDES-BENZ SPRINTER W906 2.1 DIESEL 6 SPEED MANUAL OM651 - Egr A6510900628", False))
check("over 80: MERCEDES-BENZ becomes MERCEDES, fits", fit_title(sprinter("Oil Cooler")),
      ("MERCEDES SPRINTER W906 2.1 DIESEL 6 SPEED MANUAL OM651 - Oil Cooler A6510900628", False))
check("typed as two words too", fit_title(sprinter("Oil Cooler", "MERCEDES BENZ"))[0].split()[:2],
      ["MERCEDES", "SPRINTER"])
check("still over 80 after it: flagged", fit_title(sprinter("Intake Manifold Inlet Pipe Assembly"))[1], True)
check("other makes never shortened", fit_title(sprinter("Intake Manifold Inlet Pipe Assembly", "VOLKSWAGEN"))[0]
      .startswith("VOLKSWAGEN SPRINTER"), True)

# A title that only fits once every droppable detail is gone is not flagged.
check("nothing to drop, fits", fit_title([("make", "Ford"), ("model", "Focus"), ("dash", "-"),
                                          ("part_name", "Wing Mirror"), ("part_number", "1234567")]),
      ("Ford Focus - Wing Mirror 1234567", False))
check("nothing to drop, too long, flagged",
      fit_title([("make", "Ford"), ("model", "Focus"), ("dash", "-"), ("part_name", " ".join(["Mirror"] * 12)),
                 ("part_number", "1234567")])[1], True)

if FAILS:
    print("\n".join(FAILS))
    sys.exit(f"eBay title checks: {len(FAILS)} failed")
print("eBay title checks: all passed")
