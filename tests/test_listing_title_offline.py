#!/usr/bin/env python3
"""Offline checks for the eBay listing title at the start of each finished line (no network, no cost):
the layouts by kind of part (engine, suspension, interior, exterior) with the examples given for them, fields
the car doesn't have left out cleanly, how the car typed by the owner is split up, the kind of part
decided by the name model (run_steps/build_lines.py part_kinds), the final check on every layout,
titles kept within 80 characters (fit_title.py), and test mode (BEAR_SIM).

usage: python3 tests/test_listing_title_offline.py
"""
import json, os, re, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="bear-title-test-"))
os.environ["BEAR_SPEND_LEDGER"] = str(TMP / "spend.jsonl")   # never the real cost log
sys.path.insert(0, str(ROOT / "run_steps"))
sys.path.insert(0, str(ROOT / "discordbot"))
import listing_title as T  # noqa: E402
import build_lines as a  # noqa: E402
import ebay_and_ai as c  # noqa: E402
import null_part_id  # noqa: E402
from final_check import run_validator  # noqa: E402
import folders as fo  # noqa: E402

FAILS = []
KIA = "KIA VENGA MK1 2012 1.4 PETROL 5 SPEED MANUAL G4FA SILVER 9S"


def check(what, got, want):
    if got != want:
        FAILS.append(f"{what}:\n  got  {got!r}\n  want {want!r}")


def layout_checks():
    """The layouts' examples, exactly, from one car typed in capitals: the car's words in capitals,
    the part name as the name model wrote it."""
    check("engine example", T.listing_title(KIA, "engine", "Air Intake Pipe", "28138-1P100"),
          "KIA VENGA MK1 2012 1.4 PETROL 5 SPEED MANUAL G4FA - Air Intake Pipe 28138-1P100")
    check("suspension example: the engine layout", T.listing_title(KIA, "suspension", "Brake Caliper", "581901P000"),
          "KIA VENGA MK1 2012 1.4 PETROL 5 SPEED MANUAL G4FA - Brake Caliper 581901P000")
    check("suspension over 80: MK and gearbox go, year stays",
          T.listing_title(KIA, "suspension", "Off Side Front Brake Caliper", "581901P000"),
          "KIA VENGA 2012 1.4 PETROL G4FA - Off Side Front Brake Caliper 581901P000")
    check("suspension with no generation",
          T.listing_title("TOYOTA YARIS 2010 1.33 VVT-I", "suspension", "Front Shock Absorber", "4851009X80"),
          "TOYOTA YARIS 2010 1.33 VVT-I - Front Shock Absorber 4851009X80")
    check("interior example", T.listing_title(KIA, "interior", "Off Side Front Dashboard Vent", "97490-1P000EQ"),
          "KIA VENGA MK1 2012 1.4 PETROL - Off Side Front Dashboard Vent 97490-1P000EQ")
    check("exterior example (with the part number it has)",
          T.listing_title(KIA, "exterior", "Off Side Front Wing Panel", "841101P000"),
          "KIA VENGA MK1 2012 SILVER 9S - Off Side Front Wing Panel 841101P000")
    check("exterior with no part number ends at the name", T.listing_title(KIA, "exterior", "Off Side Front Wing Panel", ""),
          "KIA VENGA MK1 2012 SILVER 9S - Off Side Front Wing Panel")
    check("engine pieces", T.title_pieces(KIA, "engine", "Air Intake Pipe", "28138-1P100"),
          [("make", "KIA"), ("model", "VENGA"), ("generation", "MK1"), ("year", "2012"), ("engine", "1.4 PETROL"),
           ("gearbox", "5 SPEED MANUAL"), ("engine_code", "G4FA"), ("dash", "-"), ("part_name", "Air Intake Pipe"),
           ("part_number", "28138-1P100")])
    check("exterior pieces", T.title_pieces("KIA VENGA MK1 2012 FACELIFT SPORT SILVER 9S", "exterior", "Wing", "X1"),
          [("make", "KIA"), ("model", "VENGA"), ("generation", "MK1"), ("year", "2012"), ("facelift", "FACELIFT"),
           ("spec", "SPORT"), ("colour", "SILVER 9S"), ("dash", "-"), ("part_name", "Wing"), ("part_number", "X1")])
    for kind in T.KINDS:
        names = [f for f, _ in T.title_pieces(KIA, kind, "Part", "N1")]
        check(f"{kind}: field names are the shared ones, in order", [f for f in T.FIELDS if f in names], names)
    check("the same car, typed in small letters, still in capitals", T.listing_title(KIA.lower(), "engine", "Air Intake Pipe", "1"),
          "KIA VENGA MK1 2012 1.4 PETROL 5 SPEED MANUAL G4FA - Air Intake Pipe 1")
    check("join_title: single spaces", T.join_title([("make", "Kia"), ("dash", "-"), ("part_name", "Wing")]), "Kia - Wing")
    try:
        T.title_pieces(KIA, "boot", "Wing", "")
        check("unknown kind refused", "accepted", "refused")
    except ValueError:
        pass


def optional_field_checks():
    """A field the car doesn't have is left out: no empty pieces, no double spaces, no stray dash."""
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
        pieces = T.title_pieces(car, kind, name, number)
        got = T.join_title(pieces)
        check(f"title for {car!r} ({kind})", got, want)
        check(f"no empty piece for {car!r} ({kind})", [p for p in pieces if not p[1].strip()], [])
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
        ("CITROEN C4 GRAND PICASSO 13-18 1.6 HDI DIESEL",
         {"make": "Citroen", "model": "C4 Grand Picasso 13-18", "engine": "1.6 HDi Diesel"}),
    ]
    for car, want in cases:
        check(f"car {car!r}", T.car_details(car), {k: v.upper() for k, v in want.items()})   # car words in capitals
    check("a | in the car never reaches the line", "|" in T.listing_title("FORD FIESTA|1.4 PETROL", "engine", "Egr", "1"),
          False)
    # No word typed is lost: every word of the car (except a lone dash) is in one of its fields.
    for car, _ in cases:
        typed = {w.upper() for w in car.replace(" - ", " ").replace("PAINT CODE ", "").split()}
        placed = " ".join(T.car_details(car).values()).upper()
        missing = {w for w in typed if w not in placed}
        check(f"no word lost from {car!r}", missing, set())


def fake_kinds_chat(answers, seen):
    """A stand-in for the name model's kind call: answers[i] is the reply to the i-th call."""
    def chat(model, messages, **kw):
        seen.append((kw.get("tag"), json.loads(re.search(r"Items:\n(\{.*\})", messages[1]["content"], re.S).group(1)),
                     messages[0]["content"], kw.get("temperature")))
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
        check("one call, tagged part_kinds for the cost log", [s[0] for s in seen], ["part_kinds"])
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
        many = {f"i{n}": rows["i0"] for n in range(a.NAME_BATCH + 3)}
        c.chat = lambda model, messages, **kw: (seen.append(1) or json.dumps({"kinds": {
            k: "engine" for k in json.loads(re.search(r"Items:\n(\{.*\})", messages[1]["content"], re.S).group(1))}}), {})
        check("a big folder in batches", (len(a.part_kinds(many, {}, attempts=1)), len(seen)), (a.NAME_BATCH + 3, 2))
    finally:
        c.chat = real


def fit_checks():
    """Every title goes through fit_title.py: one over eBay's 80 characters loses its extras (the MK
    first here) and keeps its year, one already within 80 is left alone."""
    long_kia = "KIA VENGA MK1 2012 1.4 PETROL"
    check("interior title over 80 loses the MK, keeps the year",
          T.listing_title(long_kia, "interior", "Off Side Front Dashboard Air Vent Trim", "974901P000EQ"),
          "KIA VENGA 2012 1.4 PETROL - Off Side Front Dashboard Air Vent Trim 974901P000EQ")
    check("title within 80 keeps everything",
          T.listing_title(long_kia, "interior", "Off Side Front Dashboard Vent", "974901P000EQ"),
          "KIA VENGA MK1 2012 1.4 PETROL - Off Side Front Dashboard Vent 974901P000EQ")
    sprinter = T.listing_title("MERCEDES-BENZ SPRINTER W906 2014 2.1 DIESEL 6 SPEED MANUAL OM651", "engine",
                               "Intake Manifold Inlet Pipe", "A6510900628")
    check("engine title over 80: MERCEDES-BENZ shortened, then gearbox and engine code go",
          sprinter, "MERCEDES SPRINTER W906 2014 2.1 DIESEL - Intake Manifold Inlet Pipe A6510900628")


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

    # The null part ID test tab still finds the part name after the title's dash.
    check("part name after the dash", T.part_name_of("KIA VENGA MK1 2012 - Off Side Front Wing Panel"),
          "Off Side Front Wing Panel")
    check("part name: a line with no dash", T.part_name_of("Wing Panel"), "Wing Panel")
    check("null part ID uses it", null_part_id.listing_title is T, True)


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
    car_checks()
    kind_checks()
    build_checks()
    test_mode_checks()
    if FAILS:
        print("\n".join(FAILS))
        sys.exit(f"listing title checks: {len(FAILS)} failed")
    print("listing title checks: all passed")
