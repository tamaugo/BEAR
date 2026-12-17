#!/usr/bin/env python3
"""Offline checks for the eBay listing title at the start of each finished line (no network, no cost):
the layouts by kind of part (engine, suspension, interior, exterior) with the examples given for them, fields
the car doesn't have left out cleanly, how the car typed by the owner is split up, the kind of part
decided by the name model (run_steps/build_lines.py part_kinds), the final check on every layout,
titles kept within 80 characters, the null part ID test tab's part names, and test mode (BEAR_SIM).

usage: python3 tests/test_listing_title_offline.py
"""
import json, os, re, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="bear-title-test-"))
os.environ["BEAR_SPEND_LEDGER"] = str(TMP / "spend.jsonl")   # never the real call log
sys.path.insert(0, str(ROOT / "run_steps"))
sys.path.insert(0, str(ROOT / "discordbot"))
import listing_title as T  # noqa: E402
import build_lines as a  # noqa: E402
import ebay_and_ai as c  # noqa: E402
import null_part_id  # noqa: E402
import possible_matches  # noqa: E402
from final_check import run_validator  # noqa: E402
import folders as fo  # noqa: E402

FAILS = []
KIA = "KIA VENGA MK1 2012 1.4 PETROL 5 SPEED MANUAL G4FA SILVER 9S"


def check(what, got, want):
    if got != want:
        FAILS.append(f"{what}:\n  got  {got!r}\n  want {want!r}")


def title(car, kind, name, number):
    """The listing title for a car typed as text."""
    return T.listing_title(T.car_details(car), kind, name, number)


def layout_checks():
    """The layouts' examples, exactly, from one car typed in capitals: the car's words in capitals,
    the part name as the name model wrote it."""
    check("engine example", title(KIA, "engine", "Air Intake Pipe", "28138-1P100"),
          "KIA VENGA MK1 2012 1.4 PETROL 5 SPEED MANUAL G4FA - Air Intake Pipe 28138-1P100")
    check("suspension example: the engine layout", title(KIA, "suspension", "Brake Caliper", "581901P000"),
          "KIA VENGA MK1 2012 1.4 PETROL 5 SPEED MANUAL G4FA - Brake Caliper 581901P000")
    check("suspension over 80: MK and gearbox go, year stays",
          title(KIA, "suspension", "Off Side Front Brake Caliper", "581901P000"),
          "KIA VENGA 2012 1.4 PETROL G4FA - Off Side Front Brake Caliper 581901P000")
    check("suspension with no generation",
          title("TOYOTA YARIS 2010 1.33 VVT-I", "suspension", "Front Shock Absorber", "4851009X80"),
          "TOYOTA YARIS 2010 1.33 VVT-I - Front Shock Absorber 4851009X80")
    check("interior example", title(KIA, "interior", "Off Side Front Dashboard Vent", "97490-1P000EQ"),
          "KIA VENGA MK1 2012 1.4 PETROL - Off Side Front Dashboard Vent 97490-1P000EQ")
    check("exterior example (with the part number it has)",
          title(KIA, "exterior", "Off Side Front Wing Panel", "841101P000"),
          "KIA VENGA MK1 2012 SILVER 9S - Off Side Front Wing Panel 841101P000")
    check("exterior with no part number ends at the name", title(KIA, "exterior", "Off Side Front Wing Panel", ""),
          "KIA VENGA MK1 2012 SILVER 9S - Off Side Front Wing Panel")
    check("exterior with facelift and spec", title("KIA VENGA MK1 2012 FACELIFT SPORT SILVER 9S", "exterior", "Wing", "X1"),
          "KIA VENGA MK1 2012 FACELIFT SPORT SILVER 9S - Wing X1")
    check("a layout for every kind", set(T.CAR_LAYOUTS), set(T.KINDS))
    check("suspension is the engine layout", T.CAR_LAYOUTS["suspension"], T.CAR_LAYOUTS["engine"])
    for kind, layout in T.CAR_LAYOUTS.items():
        check(f"{kind}: make, model and year in it, never dropped", ({"make", "model", "year"} <= set(layout),
              {"make", "model", "year"} & set(T.DROP_ORDER)), (True, set()))
        check(f"{kind}: every extra can be dropped", set(layout) - {"make", "model", "year"} <= set(T.DROP_ORDER), True)
    check("the same car, typed in small letters, still in capitals", title(KIA.lower(), "engine", "Air Intake Pipe", "1"),
          "KIA VENGA MK1 2012 1.4 PETROL 5 SPEED MANUAL G4FA - Air Intake Pipe 1")
    try:
        title(KIA, "boot", "Wing", "")
        check("unknown kind refused", "accepted", "refused")
    except ValueError:
        pass


def optional_field_checks():
    """A field the car doesn't have is left out: no double spaces, no stray dash."""
    cases = [  # (car, kind, name, number, title)
        ("HONDA CR-V MK3 2008 2.2 DIESEL", "engine", "Egr Valve", "18710RBDE01",
         "HONDA CR-V MK3 2008 2.2 DIESEL - Egr Valve 18710RBDE01"),
        ("HONDA CR-V MK3 2008 2.2 DIESEL", "interior", "Heater Control Panel", "79600SWAG41",
         "HONDA CR-V MK3 2008 2.2 DIESEL - Heater Control Panel 79600SWAG41"),
        ("HONDA CR-V MK3 2008 2.2 DIESEL", "exterior", "Near Side Front Wing", "",
         "HONDA CR-V MK3 2008 - Near Side Front Wing"),
        ("KIA VENGA 1.4 PETROL", "interior", "Dashboard Vent", "974901P000",
         "KIA VENGA 1.4 PETROL - Dashboard Vent 974901P000"),
        ("KIA VENGA", "engine", "Air Intake Pipe", "", "KIA VENGA - Air Intake Pipe"),
        ("TOYOTA YARIS 2010 1.33 VVT-I", "engine", "Starter Motor", "2810033120",
         "TOYOTA YARIS 2010 1.33 VVT-I - Starter Motor 2810033120"),
        ("", "interior", "Dashboard Vent", "974901P000", "Dashboard Vent 974901P000"),
        ("", "exterior", "Wing", "", "Wing"),
        ("KIA VENGA MK1 2012 1.4 PETROL", "engine", "Starter Motor", "  ", "KIA VENGA MK1 2012 1.4 PETROL - Starter Motor"),
    ]
    for car, kind, name, number, want in cases:
        got = title(car, kind, name, number)
        check(f"title for {car!r} ({kind})", got, want)
        check(f"no double space or stray dash for {car!r} ({kind})",
              ("  " in got, got.startswith("-"), got.endswith("-"), got.count(" - ") > 1), (False, False, False, False))


def car_checks():
    """How the car typed by the owner is split: words BEAR can't place stay with the model, never lost."""
    cases = [
        ("MAZDA 6 MK2 2008 SEDAN 2.5 PETROL",
         {"make": "Mazda", "model": "6 Sedan", "generation": "MK2", "year": "2008", "engine": "2.5 Petrol"}),
        ("HYUNDAI 140 MK1 SEDAN 2015 1.7 DIESEL",
         {"make": "Hyundai", "model": "140 Sedan", "generation": "MK1", "year": "2015", "engine": "1.7 Diesel"}),
        ("MITSUBISHI SHOGUN 2007 3.2 DI-D",
         {"make": "Mitsubishi", "model": "Shogun", "year": "2007", "engine": "3.2 DI-D"}),
        ("2012 FORD FIESTA", {"year": "2012", "make": "Ford", "model": "Fiesta"}),
        ("land rover range rover sport 2012 3.0 tdv6 diesel auto black",
         {"make": "Land Rover", "model": "Range Rover Sport", "year": "2012", "engine": "3.0 TDV6 Diesel",
          "gearbox": "Auto", "colour": "Black"}),
        ("FORD FIESTA MK7 2012 ZETEC 1.4 PETROL PANTHER BLACK",
         {"make": "Ford", "model": "Fiesta", "generation": "MK7", "year": "2012", "spec": "Zetec",
          "engine": "1.4 PETROL", "colour": "Panther Black"}),
        ("FORD FOCUS MK3 2011 - 2014 1.6 TDCI 115BHP",
         {"make": "Ford", "model": "Focus", "generation": "MK3", "year": "2011-2014", "engine": "1.6 TDCi 115BHP"}),
        ("VW GOLF MK 7 FL 2018 GT LINE 2.0 TDI DSG PAINT CODE LC9A",
         {"make": "VW", "model": "Golf", "generation": "MK7", "facelift": "FL", "year": "2018", "spec": "GT Line",
          "engine": "2.0 TDI", "gearbox": "DSG", "colour": "LC9A"}),
        ("MAZDA 6 GJ 2015 2.2 DIESEL SH01 6 SPEED MANUAL",
         {"make": "Mazda", "model": "6 GJ", "year": "2015", "engine": "2.2 Diesel", "engine_code": "SH01",
          "gearbox": "6 Speed Manual"}),
        ("MAZDA 6 MK2 2008 SEDAN BLACK",
         {"make": "Mazda", "model": "6 Sedan", "generation": "MK2", "year": "2008", "colour": "Black"}),
        ("KIA CEED GT 2019", {"make": "Kia", "model": "Ceed GT", "year": "2019"}),
        ("Mercedes-Benz C220 W204 2010 2.1 CDI", {"make": "Mercedes-Benz", "model": "C220 W204", "year": "2010",
                                                   "engine": "2.1 CDI"}),
        ("TOYOTA YARIS 2012 SILVER 1F7 2013", {"make": "Toyota", "model": "Yaris", "year": "2012 2013",
                                              "colour": "Silver 1F7"}),
        ("VW GOLF 2.0 TDI 2012 5DR BLACK 4X4",   # body style and drive stay with the model
         {"make": "VW", "model": "Golf 5DR 4X4", "engine": "2.0 TDI", "year": "2012", "colour": "Black"}),
        ("NISSAN QASHQAI J11 2016 1.5 DCI K9K 6 SPEED MANUAL WHITE QM1",
         {"make": "Nissan", "model": "Qashqai J11", "year": "2016", "engine": "1.5 dCi", "engine_code": "K9K",
          "gearbox": "6 Speed Manual", "colour": "White QM1"}),
        ("Kia Venga MK1 2012 1.4 Petrol Engine code G4FA",   # the words "Engine code" never reach the model
         {"make": "Kia", "model": "Venga", "generation": "MK1", "year": "2012", "engine": "1.4 Petrol",
          "engine_code": "G4FA"}),
        ("KIA VENGA MK1 2012 1.4 PETROL 5 SPEED MANUAL GEARBOX COLOR CODE: SILVER (9S) ENGINE CODE: G4FA",
         {"make": "Kia", "model": "Venga", "generation": "MK1", "year": "2012", "engine": "1.4 Petrol",
          "gearbox": "5 Speed Manual Gearbox", "colour": "Silver 9S", "engine_code": "G4FA"}),
        ("FORD FIESTA 2012 COLOUR: PANTHER BLACK",   # the maker's name for the colour after the label
         {"make": "Ford", "model": "Fiesta", "year": "2012", "colour": "Panther Black"}),
        ("VW GOLF ENGINE CODE CAYC 2012 1.6 TDI",
         {"make": "VW", "model": "Golf", "engine_code": "CAYC", "year": "2012", "engine": "1.6 TDI"}),
        ("FORD FOCUS ENGINE: K9K 2012", {"make": "Ford", "model": "Focus", "engine_code": "K9K", "year": "2012"}),
        ("FORD FOCUS ENGINE BAY 2012",   # a word, not a code: stays with the model
         {"make": "Ford", "model": "Focus Engine Bay", "year": "2012"}),
        ("CITROEN C4 GRAND PICASSO 13-18 1.6 HDI DIESEL",
         {"make": "Citroen", "model": "C4 Grand Picasso 13-18", "engine": "1.6 HDi Diesel"}),
    ]
    for car, want in cases:
        check(f"car {car!r}", T.car_details(car), {k: v.upper() for k, v in want.items()})   # car words in capitals
    check("the label 'Engine code' is not in the title",
          title("Kia Venga MK1 2012 1.4 Petrol Engine code G4FA", "interior", "Wiring Loom Cable Lead", "918601P111"),
          "KIA VENGA MK1 2012 1.4 PETROL - Wiring Loom Cable Lead 918601P111")
    check("the label 'Color code' is not in the title",
          title("KIA VENGA MK1 2012 COLOR CODE: SILVER (9S)", "exterior", "Off Side Front Wing Panel", "841101P000"),
          "KIA VENGA MK1 2012 SILVER 9S - Off Side Front Wing Panel 841101P000")
    check("a | in the car never reaches the line", "|" in title("FORD FIESTA|1.4 PETROL", "engine", "Egr", "1"),
          False)
    # No word typed is lost: every word of the car (except a lone dash) is in one of its fields.
    for car, _ in cases:
        text = re.sub(r"\b(PAINT|COLOUR|COLOR|ENGINE)( CODE)?:? ", " ", car.upper())   # labels left out on purpose
        typed = {w.strip(",;:()") for w in text.replace(" - ", " ").split()}
        placed = " ".join(T.car_details(car).values()).upper()
        missing = {w for w in typed if w not in placed}
        check(f"no word lost from {car!r}", missing, set())


def fake_kinds_chat(answers, seen):
    """A stand-in for the name model's kind call: answers[i] is the reply to the i-th call."""
    def chat(model, messages, **kw):
        seen.append((kw.get("tag"), json.loads(re.search(r"Items:\n(\{.*\})", messages[1]["content"], re.S).group(1)),
                     messages[0]["content"], kw.get("temperature"), kw.get("max_tokens")))
        reply = answers[min(len(seen), len(answers)) - 1]
        if isinstance(reply, Exception):
            raise reply
        return reply, {}
    return chat


def kind_checks():
    """The kind of part comes from the name model, in its own call; a missing or unusable kind is asked for
    once more, then stops the run like a failed name does (never a guessed layout)."""
    rows = {"i0": ["001.jpg", "281381P100", "KIA VENGA AIR INTAKE PIPE 28138-1P100", "1", "24.99", "u"],
            "i1": ["002.jpg", "", "KIA VENGA OSF WING SILVER", "1", "79.99", "u"],
            "i2": ["003.jpg", "974901P000", "KIA VENGA DASH VENT", "1", "19.99", "u"]}
    names = {"i0": "Air Intake Pipe", "i1": "Wing", "i2": "Dashboard Vent"}
    real, seen = c.chat, []
    try:
        c.chat = fake_kinds_chat([json.dumps({"kinds": {"i0": "Engine", "i1": " exterior ", "i2": "suspension"}})], seen)
        check("kinds", a.part_kinds(rows, names, attempts=1), {"i0": "engine", "i1": "exterior", "i2": "suspension"})
        check("the four kinds are asked for", all(f'"{k}"' in seen[0][2] for k in T.KINDS), True)
        check("one call, tagged part_kinds for the call log", [s[0] for s in seen], ["part_kinds"])
        check("each item has its name and listing title", seen[0][1]["i0"],
              {"name": "Air Intake Pipe", "title": "KIA VENGA AIR INTAKE PIPE 28138-1P100"})
        check("the name instructions are not sent with it", a.CLEAN_PROMPT in seen[0][2], False)

        seen.clear()
        c.chat = fake_kinds_chat([json.dumps({"kinds": {"i0": "engine", "i1": "boot", "i2": "interior"}}),
                                  json.dumps({"kinds": {"i1": "exterior"}})], seen)
        check("a kind it got wrong is asked again", a.part_kinds(rows, names, attempts=1),
              {"i0": "engine", "i1": "exterior", "i2": "interior"})
        check("asked again for that row only, less strictly", (list(seen[1][1]), seen[1][3]),
              (["i1"], a.NAME_RETRY_TEMPERATURE))

        for what, answers, code in (
                ("still wrong", [json.dumps({"kinds": {"i0": "engine", "i2": "interior"}})], "BEAR-N03"),
                ("no kinds at all", ['{"names": {}}'], "BEAR-N03"),
                ("model down", [RuntimeError("OpenRouter HTTP 503")], "BEAR-N02"),
                ("rate limited", [RuntimeError("OpenRouter HTTP 429: rate limit")], "BEAR-N01")):
            c.chat = fake_kinds_chat(answers, [])
            try:
                a.part_kinds(rows, names, attempts=1)
                check(f"{what}: stops", "carried on", "stopped")
            except a.NamesFailed as e:
                check(f"{what}: the bot's error code", fo.classify(f"\n{e}. No names were written.\n"), code)

        seen.clear()
        many = {f"i{n}": rows["i0"] for n in range(120)}
        c.chat = fake_kinds_chat([json.dumps({"kinds": {k: "engine" for k in many}})], seen)
        check("a big folder in one call", (len(a.part_kinds(many, {k: "Air Intake Pipe" for k in many}, attempts=1)),
                                           len(seen)), (120, 1))
        check("an empty folder asks nothing", (a.part_kinds({}, {}, attempts=1), len(seen)), ({}, 1))
        check("room in the answer for every part", seen[0][4] >= 120 * 15, True)
    finally:
        c.chat = real


def fit_checks():
    """Every title is kept within eBay's 80 characters: one over it loses its extras (the MK first here) and
    keeps its year, one already within 80 is left alone."""
    long_kia = "KIA VENGA MK1 2012 1.4 PETROL"
    check("interior title over 80 loses the MK, keeps the year",
          title(long_kia, "interior", "Off Side Front Dashboard Air Vent Trim", "974901P000EQ"),
          "KIA VENGA 2012 1.4 PETROL - Off Side Front Dashboard Air Vent Trim 974901P000EQ")
    check("title within 80 keeps everything",
          title(long_kia, "interior", "Off Side Front Dashboard Vent", "974901P000EQ"),
          "KIA VENGA MK1 2012 1.4 PETROL - Off Side Front Dashboard Vent 974901P000EQ")
    sprinter = title("MERCEDES-BENZ SPRINTER W906 2014 2.1 DIESEL 6 SPEED MANUAL OM651", "engine",
                               "Intake Manifold Inlet Pipe", "A6510900628")
    check("engine title over 80: MERCEDES-BENZ shortened, then gearbox and engine code go",
          sprinter, "MERCEDES SPRINTER W906 2014 2.1 DIESEL - Intake Manifold Inlet Pipe A6510900628")
    check("a car of extras only, all dropped: no stray dash",
          title("SILVER 9S", "exterior", "Off Side Front Dashboard Air Vent Trim Panel Cover Assembly Unit", "281381P100"),
          "Off Side Front Dashboard Air Vent Trim Panel Cover Assembly Unit 281381P100")


def joined(car, part, leave_out=()):
    return " - ".join(t for t in (" ".join(text for f, text in car if f not in leave_out), part) if t)


def shortening_checks():
    """The order a title over 80 is shortened in, checking the length after each step (T.fit)."""
    check("eBay's limit is 80", T.EBAY_TITLE_LIMIT, 80)
    check("the extras, least useful first", T.DROP_ORDER,
          ("spec", "facelift", "generation", "gearbox", "colour", "engine_code", "engine"))
    venga = [("make", "KIA"), ("model", "VENGA"), ("generation", "MK1"), ("year", "2012"), ("engine", "1.4 PETROL")]
    exactly = "Off Side Front Dashboard Air Vent T 974901P000EQ"
    check("exactly 80 is 80", len(joined(venga, exactly)), 80)
    check("exactly 80: unchanged", T.fit(venga, exactly), joined(venga, exactly))

    everything = [("make", "MERCEDES-BENZ"), ("model", "SPRINTER"), ("generation", "W906"), ("year", "2014"),
                  ("engine", "2.1 DIESEL"), ("gearbox", "6 SPEED MANUAL"), ("engine_code", "OM651"),
                  ("facelift", "PRE-FACELIFT"), ("spec", "EXECUTIVE"), ("colour", "ARCTIC WHITE 9147")]
    part = "Egr Valve A6510900628"
    short = [(f, "MERCEDES" if f == "make" else t) for f, t in everything]
    steps = [()]
    for field in T.DROP_ORDER:
        steps.append(steps[-1] + (field,))
    for gone in steps:
        want = joined(short, part, gone)
        check(f"fits once {list(gone) or 'the make is shortened'} are gone", T.fit(everything, part, limit=len(want)), want)
    check("MERCEDES-BENZ is shortened before any extra goes",
          T.fit(everything, part, limit=len(joined(everything, part)) - 1).split()[0], "MERCEDES")
    check("typed as two words too",
          T.fit([("make", "MERCEDES BENZ")] + everything[1:], part, limit=len(joined(short, part))).split()[:2],
          ["MERCEDES", "SPRINTER"])
    check("other makes never shortened",
          T.fit([("make", "VOLKSWAGEN")] + everything[1:], part, limit=40).startswith("VOLKSWAGEN SPRINTER"), True)
    # What matters most is never dropped: a title that still doesn't fit keeps only that, whole.
    still_long = T.fit(everything, part, limit=20)
    check("can't fit: make, model, year, dash, part name, part number", still_long,
          "MERCEDES SPRINTER 2014 - Egr Valve A6510900628")
    check("no word cut short", set(still_long.split()) <= {w for _, t in short for w in t.split()} | {"-"} | set(part.split()),
          True)
    check("Ford Transit engine part fits",
          title("FORD TRANSIT MK8 2016 2.0 ECOBLUE DIESEL 6 SPEED MANUAL YLF6", "engine", "Egr Valve Cooler Assembly",
                "GK2Q9U438AA"),
          "FORD TRANSIT 2016 2.0 ECOBLUE DIESEL - Egr Valve Cooler Assembly GK2Q9U438AA")
    check("body panel: spec, facelift and colour go",
          T.fit([("make", "LAND ROVER"), ("model", "RANGE ROVER SPORT L494"), ("year", "2016"),
                 ("facelift", "PRE-FACELIFT"), ("spec", "HSE"), ("colour", "SANTORINI BLACK 1AG")],
                "Off Side Front Wing Panel LR045046"),
          "LAND ROVER RANGE ROVER SPORT L494 2016 - Off Side Front Wing Panel LR045046")


def build_checks():
    """build_lines.main lays every priced line out by its kind, every numbered part keeps its number, the
    final check passes the layouts and still flags a title whose number is missing."""
    run = TMP / "run"
    run.mkdir()
    a2 = ["001.jpg | 28138-1P100 | KIA VENGA AIR INTAKE PIPE 28138-1P100 | 33553 | 24.99 | https://www.ebay.co.uk/itm/1",
          "002.jpg | 97490-1P000EQ | KIA VENGA O/S/F DASH VENT 97490-1P000EQ | 33700 | 19.99 | https://www.ebay.co.uk/itm/2",
          "003.jpg | 84110-1P000 | KIA VENGA FRONT RIGHT WING SILVER 84110-1P000 | 33650 | 79.99 | https://www.ebay.co.uk/itm/3",
          "004.jpg | FAILED | Agent 2 | eBay Lookup Unavailable"]
    (run / "agent2_results.md").write_text("\n".join(a2) + "\n")
    (run / "trace.json").write_text(json.dumps({}))
    (run / "locations.json").write_text(json.dumps({"002.jpg": "OSF", "003.jpg": "OSF"}))
    names = {"i0": "Air Intake Pipe", "i1": "Dashboard Vent", "i2": "Wing Panel"}
    kinds = {"i0": "engine", "i1": "interior", "i2": "exterior"}
    was = a.clean_names, a.start_model, a.part_kinds
    a.clean_names, a.start_model = (lambda rows, model=None, others=None: {k: names[k] for k in rows}), (lambda: "m")
    a.part_kinds = lambda rows, names, model=None: {k: kinds[k] for k in rows}
    try:
        lines = a.main(run, KIA).splitlines()
    finally:
        a.clean_names, a.start_model, a.part_kinds = was
    check("engine line", lines[0],
          "KIA VENGA MK1 2012 1.4 PETROL 5 SPEED MANUAL G4FA - Air Intake Pipe 281381P100 | 24.99 | 33553 | "
          "https://www.ebay.co.uk/itm/1 | 001.jpg")
    check("interior line", lines[1],
          "KIA VENGA MK1 2012 1.4 PETROL - Off Side Front Dashboard Vent 974901P000EQ | 19.99 | 33700 | "
          "https://www.ebay.co.uk/itm/2 | 002.jpg")
    check("exterior line", lines[2],
          "KIA VENGA MK1 2012 SILVER 9S - Off Side Front Wing Panel 841101P000 | 79.99 | 33650 | https://www.ebay.co.uk/itm/3 | 003.jpg")
    check("FAILED row unchanged", lines[3], "FAILED - Agent 2 - eBay Lookup Unavailable | | | | 004.jpg")
    check("the run's own final check passed", json.loads((run / "final_check.json").read_text()),
          {"file_issues": False, "flagged": []})
    _, marked = run_validator(str(run / "agent3_results.txt"), str(run / "agent2_results.md"))
    check("final check passes the layouts", marked, False)

    # A title that lost its number is flagged.
    text = (run / "agent3_results.txt").read_text().replace(" 281381P100 |", " |")
    (run / "agent3_results.txt").write_text(text)
    report, marked = run_validator(str(run / "agent3_results.txt"), str(run / "agent2_results.md"))
    check("a title with its number missing is flagged", (marked, "001.jpg" in report, "003.jpg" in report),
          (True, True, False))

    # The null part ID test tab gets each line's part name from build_lines, as it is on the line.
    trace = {"003.jpg": {"null_part_id": {"outcome": "fallback", "reason": "not sure"}}}
    (run / "trace.json").write_text(json.dumps(trace))
    was = a.clean_names, a.start_model, a.part_kinds, null_part_id.mode
    a.clean_names, a.start_model = (lambda rows, model=None, others=None, tag=None: {k: names[k] for k in rows}), (lambda: "m")
    a.part_kinds = lambda rows, names, model=None: {k: kinds[k] for k in rows}
    null_part_id.mode = lambda: "test"
    try:
        a.main(run, KIA)
    finally:
        a.clean_names, a.start_model, a.part_kinds, null_part_id.mode = was
    tab = json.loads((run / "null_part_id_test.json").read_text())
    check("null part ID test tab: today's answer is the line's part name", json.dumps(tab).count("Off Side Front Wing Panel"),
          1)


def look_alike_checks():
    """Fallback look-alikes (null_part_id.apply_fallbacks and possible_matches.main) lay out their
    titles through listing_title.py by kind of part, stripping labels like GEARBOX / COLOR CODE /
    ENGINE CODE and staying within eBay's 80-character limit."""
    car_topic = ("KIA VENGA MK1 2012 1.4 PETROL 5 SPEED MANUAL GEARBOX "
                 "COLOR CODE: SILVER (9S) ENGINE CODE: G4FA")

    # 1. null_part_id.apply_fallbacks: exterior, interior, and engine look-alikes
    run_np = TMP / "look-alikes-np"
    run_np.mkdir()
    (run_np / "agent3_results.txt").write_text(
        "FAILED - Null part ID failed (fallback below) - no listing for this car is this kind of part | | | | 001.jpg\n"
    )
    (run_np / "trace.json").write_text(json.dumps({
        "001.jpg": {
            "null_part_id": {
                "outcome": "fallback",
                "reason": "no listing for this car is this kind of part",
                "fallback_listings": [
                    {"title": "KIA VENGA WING MIRROR SILVER", "price": 49.00, "category": "262161",
                     "url": "https://www.ebay.co.uk/itm/1"},
                    {"title": "KIA VENGA STEERING WHEEL MULTIFUNCTIONAL SWITCH", "price": 33.00, "category": "50459",
                     "url": "https://www.ebay.co.uk/itm/2"},
                    {"title": "KIA VENGA AIR INTAKE PIPE", "price": 24.00, "category": "33553",
                     "url": "https://www.ebay.co.uk/itm/3"},
                ],
            }
        }
    }))
    was = a.clean_names, a.start_model, a.part_kinds
    a.start_model = lambda: "m"
    a.clean_names = lambda rows, model=None, others=None, tag=None: {
        "h0": "Wing Mirror",
        "h1": "Steering Wheel Multifunctional Switch",
        "h2": "Air Intake Pipe",
    }
    a.part_kinds = lambda rows, names, model=None, tag=None: {
        "h0": "exterior",
        "h1": "interior",
        "h2": "engine",
    }
    try:
        added = null_part_id.apply_fallbacks(run_np, car_topic)
    finally:
        a.clean_names, a.start_model, a.part_kinds = was
    check("null_part_id look-alikes: 3 added", added, 3)
    lines = (run_np / "results_sheet.txt").read_text().splitlines()
    titles = [l.split(" | ")[0].removeprefix("\u21b3 ") for l in lines]
    check("null_part_id look-alikes: exterior layout drops GEARBOX/COLOR CODE/ENGINE CODE",
          titles[0], "KIA VENGA MK1 2012 SILVER 9S - Wing Mirror")
    check("null_part_id look-alikes: interior layout stays under 80 chars",
          titles[1], "KIA VENGA MK1 2012 1.4 PETROL - Steering Wheel Multifunctional Switch")
    check("null_part_id look-alikes: engine layout keeps gearbox and engine code cleanly",
          titles[2], "KIA VENGA MK1 2012 1.4 PETROL 5 SPEED MANUAL GEARBOX G4FA - Air Intake Pipe")
    check("null_part_id look-alikes: all within 80 chars", [len(t) <= 80 for t in titles], [True, True, True])
    check("null_part_id look-alikes: no COLOR CODE or ENGINE CODE labels",
          any("COLOR CODE" in t or "ENGINE CODE" in t for t in titles), False)

    # 2. possible_matches.main: same layout formatting, and NamesFailed in part_kinds falls back cleanly
    run_pm = TMP / "look-alikes-pm"
    run_pm.mkdir()
    (run_pm / "agent3_results.txt").write_text("FAILED - Agent 2 - No eBay Listing Found | | | | 001.jpg\n")
    (run_pm / "agent2_results.md").write_text("001.jpg | FAILED | Agent 2 | No eBay Listing Found\n")
    saved_sbi = possible_matches.search_by_image
    possible_matches.search_by_image = lambda path, limit=50: [
        {"title": "KIA VENGA WING MIRROR", "price": {"value": "49.00"}, "condition": "Used",
         "itemWebUrl": "https://www.ebay.co.uk/itm/1", "leafCategoryIds": ["262161"]},
    ]
    was = a.clean_names, a.start_model, a.part_kinds
    a.start_model = lambda: "m"
    a.clean_names = lambda rows, model=None, others=None, tag=None: {"h0": "Wing Mirror"}
    a.part_kinds = lambda rows, names, model=None, tag=None: {"h0": "exterior"}
    try:
        added_pm = possible_matches.main(run_pm, TMP, car_topic)
        pm_title = (run_pm / "results_sheet.txt").read_text().splitlines()[0].split(" | ")[0].removeprefix("\u21b3 ")
        a.part_kinds = lambda rows, names, model=None, tag=None: (_ for _ in ()).throw(a.NamesFailed("kinds down"))
        added_fail = possible_matches.main(run_pm, TMP, car_topic)
        fail_line = (run_pm / "results_sheet.txt").read_text().splitlines()[0]
    finally:
        possible_matches.search_by_image = saved_sbi
        a.clean_names, a.start_model, a.part_kinds = was
    check("possible_matches look-alike: exterior layout", (added_pm, pm_title),
          (1, "KIA VENGA MK1 2012 SILVER 9S - Wing Mirror"))
    check("possible_matches look-alike: part_kinds failure keeps the look-alike, car as typed - name",
          (added_fail, fail_line.split(" | ")[0]), (1, "\u21b3 " + car_topic + " - Wing Mirror"))


def test_mode_checks():
    """Test mode (BEAR_SIM) makes the titles with no credits: the kind of part is faked too."""
    out = TMP / "sim"
    env = {**os.environ, "BEAR_SIM": "ok", "BEAR_SIM_PAUSE": "0"}
    r = subprocess.run([sys.executable, str(ROOT / "run_steps/fake_run.py"), str(TMP), "MITSUBISHI SHOGUN 2007 3.2 DI-D",
                        str(out)], capture_output=True, text=True, env=env)
    check("test mode finishes", (r.returncode, "validator exit 0" in r.stdout), (0, True))
    lines = (out / "agent3_results.txt").read_text().splitlines()
    check("test mode: engine title", lines[0].split(" | ")[0], "MITSUBISHI SHOGUN 2007 3.2 DI-D - Starter Motor 1810A001")
    check("test mode: interior title", lines[1].split(" | ")[0], "MITSUBISHI SHOGUN 2007 3.2 DI-D - Headlight 8301A123")


if __name__ == "__main__":
    layout_checks()
    optional_field_checks()
    fit_checks()
    shortening_checks()
    car_checks()
    kind_checks()
    build_checks()
    look_alike_checks()
    test_mode_checks()
    if FAILS:
        print("\n".join(FAILS))
        sys.exit(f"listing title checks: {len(FAILS)} failed")
    print("listing title checks: all passed")
