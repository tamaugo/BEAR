"""The eBay listing title at the start of each finished line, laid out by the kind of part. Fixed
rules, no AI: the kind of part is decided before this (build_lines.part_kinds) and the car is the
free text the owner typed (the car channel's topic, or the car typed on the BEAR website).

The three layouts (the fields in order; a field the car doesn't have is left out):

  engine    make model generation | engine size & fuel | gearbox | engine code - part name part number
            Kia Venga MK1 1.4 Petrol 5 Speed Manual G4FA - Air Intake Pipe 28138-1P100
  interior  make model generation | year | engine size & fuel - part name part number
            Kia Venga MK1 2012 1.4 Petrol - Off Side Front Dashboard Vent 97490-1P000EQ
  exterior  make model generation | year | facelift | spec | colour - part name
            Kia Venga MK1 2012 Silver 9S - Off Side Front Wing Panel

"interior" is also the layout for every part that is neither engine nor painted bodywork (lights,
brakes, suspension ...): it has the year and the engine, and keeps the part number.

How the car is split up: words BEAR knows are placed in their field (MK3 is the generation, 2012 the
year, 1.4 and Petrol the engine, 5 Speed Manual the gearbox, Facelift, a trim such as Zetec after the
model, a colour with the maker's name for it and the paint code after it). The first other word is
the make (two words for Land Rover, Alfa Romeo ...). A word with letters and digits typed after the
engine (G4FA) is the engine code. Every other word stays with the model, in the order typed, so it is
in every title: a word BEAR can't place is never dropped (a body style such as Estate, a chassis code
such as GJ, "Range Rover Sport"'s Sport).

The part number is written as it is given: build_lines.py gives it in letters and digits only
(281381P100), which is how the final check finds it at the end of the title.
"""
import re

from fit_title import fit_title

FIELDS = ("make", "model", "generation", "year", "engine", "gearbox", "engine_code", "facelift", "spec",
          "colour", "dash", "part_name", "part_number")
KINDS = ("engine", "interior", "exterior")
LAYOUTS = {
    "engine": ("make", "model", "generation", "engine", "gearbox", "engine_code", "dash", "part_name", "part_number"),
    "interior": ("make", "model", "generation", "year", "engine", "dash", "part_name", "part_number"),
    "exterior": ("make", "model", "generation", "year", "facelift", "spec", "colour", "dash", "part_name"),
}
DASH = "-"

TWO_WORD_MAKES = {("LAND", "ROVER"), ("ALFA", "ROMEO"), ("ASTON", "MARTIN"), ("MERCEDES", "BENZ"),
                  ("ROLLS", "ROYCE")}
FUELS = {"PETROL", "DIESEL", "HYBRID", "ELECTRIC", "LPG", "PHEV", "MHEV", "EV", "PLUG-IN", "BI-FUEL"}
ENGINE_WORDS = {"TDI", "TDCI", "HDI", "BLUEHDI", "CRDI", "DCI", "DI-D", "DID", "D4D", "D-4D", "CDTI", "CDI", "JTD",
                "JTDM", "MULTIJET", "ECOBOOST", "ECOBLUE", "DURATEC", "DURATORQ", "SKYACTIV", "SKYACTIV-D",
                "SKYACTIV-G", "VTEC", "I-VTEC", "I-DTEC", "TSI", "TFSI", "FSI", "GDI", "T-GDI", "TGDI", "CRD",
                "PURETECH", "VVT", "VVT-I", "TURBO", "BITURBO", "TWINTURBO", "TCE", "THP", "VTI", "D-CAT", "TDV6",
                "TDV8", "SDV6", "SDV8", "TD4", "SD4", "ED4", "TD5", "SKYACTIVD", "SKYACTIVG"}
POWER = re.compile(r"\d+(V|KW|BHP|HP|PS)")
POWER_UNITS = {"KW", "BHP", "HP", "PS"}
GEARBOX_WORDS = {"MANUAL", "AUTO", "AUTOMATIC", "SEMI-AUTO", "SEMI-AUTOMATIC", "DSG", "CVT", "TIPTRONIC",
                 "POWERSHIFT", "S-TRONIC", "STRONIC", "MULTITRONIC", "EDC", "DCT", "GEARBOX"}
SPEEDS = re.compile(r"\d-?(SPEED|SPD)")
FACELIFT = {"FACELIFT", "FL", "PRE-FACELIFT", "PREFACELIFT", "PRE-FL", "NON-FACELIFT"}
COLOURS = {"BLACK", "WHITE", "SILVER", "GREY", "GRAY", "RED", "BLUE", "GREEN", "YELLOW", "ORANGE", "BROWN",
           "BEIGE", "GOLD", "BRONZE", "PURPLE", "MAROON", "BURGUNDY", "CREAM", "TURQUOISE", "CHAMPAGNE"}
COLOUR_FINISH = {"METALLIC", "PEARL", "PEARLESCENT", "MICA", "MATT", "MATTE", "SOLID"}
COLOUR_LABELS = {"PAINT", "COLOUR", "COLOR"}
# Body styles and drive words stay with the model wherever they are typed: never the colour's name
# ("SEDAN BLACK"), a paint code ("BLACK 4X4") or the engine code ("2.0 TDI 5DR").
MODEL_WORDS = {"SEDAN", "SALOON", "HATCHBACK", "HATCH", "ESTATE", "TOURER", "COUPE", "CONVERTIBLE", "CABRIOLET",
               "CABRIO", "ROADSTER", "MPV", "SUV", "VAN", "PICKUP", "SPORTBACK", "AVANT", "LIFTBACK", "FASTBACK",
               "DOOR", "3DR", "5DR", "3-DOOR", "5-DOOR", "LWB", "SWB", "4X4", "4WD", "AWD", "2WD", "FWD", "RWD",
               "QUATTRO", "XDRIVE", "4MOTION", "4MATIC"}
TRIMS = {"SE", "S", "SPORT", "GT", "GT-LINE", "ST-LINE", "S-LINE", "R-LINE", "M-SPORT", "ZETEC", "TITANIUM",
         "GHIA", "LX", "EX", "ES", "SX", "SXI", "SRI", "SR", "TEKNA", "ACENTA", "VISIA", "N-CONNECTA", "ICON",
         "EXCITE", "ELEGANCE", "EXECUTIVE", "PREMIUM", "LUXURY", "LIMITED", "AMBIENTE", "TREND", "STYLE",
         "EDITION", "DESIGN", "SPORTLINE", "ACTIVE", "EXCLUSIVE", "PRESTIGE", "PLATINUM", "VIGNALE", "CONNECT"}
TWO_WORD_TRIMS = {("GT", "LINE"), ("ST", "LINE"), ("S", "LINE"), ("R", "LINE"), ("M", "SPORT"), ("N", "CONNECTA")}
# Words that end the model: a trim typed after one of these is the spec ("FIESTA 2012 ZETEC"); before
# them it is part of the model ("RANGE ROVER SPORT 2012").
MODEL_ENDS = ("generation", "year", "engine", "gearbox", "facelift", "colour")

# How a word is written in the title when it was typed all in capitals or all in small letters.
# A word typed in mixed case (TDCi, i40) is kept exactly as typed.
SPELLING = {"BMW": "BMW", "GTI": "GTI", "GTD": "GTD", "AMG": "AMG", "TDI": "TDI", "TDCI": "TDCi", "HDI": "HDi",
            "BLUEHDI": "BlueHDi", "CRDI": "CRDi", "DCI": "dCi", "CDTI": "CDTi", "CDI": "CDI", "JTD": "JTD",
            "JTDM": "JTDm", "TSI": "TSI", "TFSI": "TFSI", "FSI": "FSI", "GDI": "GDi", "T-GDI": "T-GDi",
            "TGDI": "T-GDi", "D4D": "D-4D", "D-4D": "D-4D", "DID": "DI-D", "VTEC": "VTEC", "I-VTEC": "i-VTEC",
            "I-DTEC": "i-DTEC", "ECOBOOST": "EcoBoost", "ECOBLUE": "EcoBlue", "PURETECH": "PureTech",
            "SKYACTIV": "Skyactiv", "SKYACTIV-D": "Skyactiv-D", "SKYACTIV-G": "Skyactiv-G", "VVT-I": "VVT-i",
            "TCE": "TCe", "THP": "THP", "VTI": "VTi", "CRD": "CRD", "VVT": "VVT", "DSG": "DSG", "CVT": "CVT",
            "EDC": "EDC", "DCT": "DCT", "LPG": "LPG", "PHEV": "PHEV", "MHEV": "MHEV", "SUV": "SUV", "MPV": "MPV",
            "AWD": "AWD", "4WD": "4WD", "SRI": "SRi", "SXI": "SXi", "GSI": "GSi", "KW": "kW", "BHP": "BHP",
            "HP": "HP", "PS": "PS"}


def spell(word):
    """A word of the car as it goes in the title: capitals for codes and short words (MK1, G4FA,
    CR-V, GT), a capital first letter for the rest (Venga, Petrol), and a word typed in mixed case
    left exactly as typed."""
    letters = [ch for ch in word if ch.isalpha()]
    if any(ch.isupper() for ch in letters) and any(ch.islower() for ch in letters):
        return word
    up = word.upper()
    if up in SPELLING:
        return SPELLING[up]
    if POWER.fullmatch(up):
        return up[:-2] + "kW" if up.endswith("KW") else up
    if any(ch.isdigit() for ch in word):
        return up
    if "-" in word:
        return "-".join(spell(piece) if piece else piece for piece in word.split("-"))
    return up if len(word) <= 2 else up[:1] + up[1:].lower()


def year_like(word):
    """2012, or a range such as 2008-2012 or 2008-12."""
    m = re.fullmatch(r"(\d{4})(?:-(\d{2}|\d{4}))?", word)
    return bool(m) and 1950 <= int(m.group(1)) <= 2039


def known_word(word):
    """A word (in capitals) that has a field of its own, or stays with the model, so it is never taken
    for a paint code."""
    return (year_like(word) or bool(re.fullmatch(r"MK(\d+(\.\d)?[A-Z]?|[IVX]+)", word)) or word in ENGINE_WORDS
            or word in MODEL_WORDS or bool(POWER.fullmatch(word)) or bool(SPEEDS.fullmatch(word)))


def paint_code_like(word):
    """A paint code: up to 8 letters and digits with a digit in it (9S, LY7W, NH731P, 040), never a year
    or another word BEAR knows."""
    return bool(re.fullmatch(r"[A-Z0-9]{1,8}", word)) and any(ch.isdigit() for ch in word) and not known_word(word)


def has_letters_and_digits(word):
    return any(ch.isalpha() for ch in word) and any(ch.isdigit() for ch in word)


def car_details(car):
    """{field: text} for the car as typed, each field's words in the order typed and spelled for the
    title. A field the car doesn't have is left out. See the module docstring for the rules."""
    words = [w.strip(",;:()[]{}") for w in (car or "").replace("|", " ").split()]   # | splits a line's fields
    up = [w.upper() for w in words]
    n = len(words)
    field = [None] * n

    def at(i):
        return up[i] if 0 <= i < n else ""

    def placed_before(i):
        return any(f in MODEL_ENDS for f in field[:i])

    i = 0
    while i < n:
        w, nxt = up[i], at(i + 1)
        if not re.search(r"[A-Z0-9]", w):
            i += 1                                     # a lone - / & carries nothing: left out
            continue
        if re.fullmatch(r"MK(\d+(\.\d)?[A-Z]?|[IVX]+)", w):
            field[i] = "generation"
        elif w == "MK" and re.fullmatch(r"\d+(\.\d)?|[IVX]+", nxt):
            field[i] = field[i + 1] = "generation"
            i += 1
        elif year_like(w):
            field[i] = "year"
            if nxt in ("-", "TO") and re.fullmatch(r"\d{2}|\d{4}", at(i + 2)):
                field[i + 1] = field[i + 2] = "year"
                i += 2
        elif re.fullmatch(r"\d\.\d{1,2}[A-Z-]*", w) or w in FUELS or w in ENGINE_WORDS or POWER.fullmatch(w):
            field[i] = "engine"
        elif re.fullmatch(r"\d+", w) and nxt in POWER_UNITS:
            field[i] = field[i + 1] = "engine"
            i += 1
        elif w in GEARBOX_WORDS or SPEEDS.fullmatch(w):
            field[i] = "gearbox"
        elif re.fullmatch(r"\d", w) and nxt in ("SPEED", "SPD", "-SPEED"):
            field[i] = field[i + 1] = "gearbox"
            i += 1
        elif w in FACELIFT:
            field[i] = "facelift"
        elif w in ("PRE", "NON") and nxt in ("FACELIFT", "FL"):
            field[i] = field[i + 1] = "facelift"
            i += 1
        elif w in COLOURS and nxt == "EDITION":
            field[i] = field[i + 1] = "spec"
            i += 1
        elif w in COLOURS or w in COLOUR_FINISH:
            field[i] = "colour"
            j = i + 1
            while at(j) in COLOURS or at(j) in COLOUR_FINISH:
                field[j] = "colour"
                j += 1
            if paint_code_like(at(j)):
                field[j] = "colour"                    # the paint code after the colour: Silver 9S
                j += 1
            i = j - 1
        elif w in COLOUR_LABELS and paint_code_like(at(i + 1 + (nxt == "CODE"))):
            j = i + 1 + (nxt == "CODE")
            field[i:j] = ["label"] * (j - i)           # "PAINT CODE 9S": the words saying it is the colour
            field[j] = "colour"
            i = j
        elif placed_before(i) and (w, nxt) in TWO_WORD_TRIMS:
            field[i] = field[i + 1] = "spec"
            i += 1
        elif placed_before(i) and w in TRIMS:
            field[i] = "spec"
        i += 1

    # The maker's name for a colour, typed before it once the model has ended: Panther Black, Deep
    # Crystal Blue (at most two words, never a body style, never the make).
    for i in range(n):
        if field[i] == "colour" and up[i] in COLOURS:
            j = i - 1
            while (j >= 0 and i - j <= 2 and field[j] is None and up[j].isalpha() and up[j] not in MODEL_WORDS
                   and placed_before(j) and any(field[k] is None for k in range(j))):
                field[j] = "colour"
                j -= 1

    rest = [i for i in range(n) if field[i] is None and re.search(r"[A-Z0-9]", up[i])]
    if rest:
        make = rest[:2] if len(rest) > 1 and (up[rest[0]], up[rest[1]]) in TWO_WORD_MAKES else rest[:1]
        for i in make:
            field[i] = "make"
        engine_at = next((i for i in range(n) if field[i] == "engine"), None)
        for i in rest[len(make):]:
            code = (engine_at is not None and i > engine_at and has_letters_and_digits(words[i]) and len(words[i]) <= 8
                    and up[i] not in MODEL_WORDS)
            field[i] = "engine_code" if code else "model"

    details = {}
    for i in range(n):
        if field[i] and field[i] != "label":
            text = "-" if up[i] in ("-", "TO") and field[i] == "year" else spell(words[i])
            details.setdefault(field[i], []).append(text)
    out = {}
    for f, parts in details.items():
        text = " ".join(parts)
        if f == "year":
            text = re.sub(r"\s*-\s*", "-", text)       # 2008 - 2012 -> 2008-2012
        if f == "generation":
            text = re.sub(r"^(MK) (\S+)$", r"\1\2", text)   # MK 3 -> MK3
        out[f] = text
    return out


def title_pieces(car, kind, part_name, part_number):
    """The title as an ordered list of (field, text) pairs, in the layout for this kind of part
    (one of KINDS). A field the car doesn't have is left out, never an empty piece; the dash is left
    out too when nothing comes before it. The exterior layout has no part number."""
    if kind not in LAYOUTS:
        raise ValueError(f"kind of part must be one of {', '.join(KINDS)}, not {kind!r}")
    have = car_details(car)
    have["part_name"] = " ".join((part_name or "").split())
    have["part_number"] = " ".join((part_number or "").split())
    pieces = []
    for f in LAYOUTS[kind]:
        if f == "dash":
            if pieces:
                pieces.append(("dash", DASH))
        elif have.get(f):
            pieces.append((f, have[f]))
    if pieces and pieces[-1][0] == "dash":
        pieces.pop()
    return pieces


def join_title(pieces):
    """The title text: the pieces' text with single spaces between them."""
    return " ".join(text for _, text in pieces if text)


def listing_title(car, kind, part_name, part_number):
    """The listing title for one part: its pieces, kept within eBay's 80 characters by fit_title.py. A title
    that still doesn't fit comes back whole, and the final check flags its line."""
    return fit_title(title_pieces(car, kind, part_name, part_number))[0]


def part_name_of(part_info):
    """The part name (and number) from a finished line's part info: what comes after the title's dash.
    The car side never contains " - " (a lone dash typed in the car is left out of the title)."""
    return part_info.split(" - ", 1)[1] if " - " in part_info else part_info
