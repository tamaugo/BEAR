"""The eBay listing title at the start of each finished line, laid out by the kind of part. Fixed
rules, no AI: the kind of part is decided before this (build_lines.part_kinds) and the car is the
free text the owner typed (the car channel's topic, or the car typed on the BEAR website).

The layouts (the fields in order; a field the car doesn't have is left out):

  engine    make model generation | year | engine size & fuel | gearbox | engine code - part name part number
            KIA VENGA MK1 2012 1.4 PETROL 5 SPEED MANUAL G4FA - Air Intake Pipe 281381P100
  suspension  brakes, suspension and steering: the engine layout
            KIA VENGA MK1 2012 1.4 PETROL 5 SPEED MANUAL G4FA - Off Side Front Brake Caliper 581901P000
  interior  make model generation | year | engine size & fuel - part name part number
            KIA VENGA MK1 2012 1.4 PETROL - Off Side Front Dashboard Vent 974901P000EQ
  exterior  make model generation | year | facelift | spec | colour - part name part number
            KIA VENGA MK1 2012 SILVER 9S - Off Side Front Wing Panel 841101P000

Every title has the year, whatever the kind of part: with the make, model, part name and part number it is
what matters most (fit() keeps those and drops the rest first when a title is too long). The part number
is in every title whose part has one. The car's words are in capitals and the part name is as the name
model wrote it (Like This).

"interior" is also the layout for every part that is not engine, suspension or painted bodywork
(lights, mirror glass, locks ...): it has the year and the engine.

How the car is split up: words BEAR knows are placed in their field (MK3 is the generation, 2012 the
year, 1.4 and Petrol the engine, 5 Speed Manual the gearbox, Facelift, a trim such as Zetec after the
model, a colour with the maker's name for it and the paint code next to it, in English or in the German on
a car card (892/7 Titangrau Metalic); the words PAINT, COLOUR or COLOR CODE typed before a colour or code
are left out). The first other word is the make (two words
for Land Rover, Alfa Romeo ...). A word with letters and digits typed after the engine (G4FA), or
after the words ENGINE CODE or ENGINE: anywhere, is the engine code (the words ENGINE CODE are left
out). Every other word stays with the model, in the order typed, so it is in every title: a word BEAR
can't place is never dropped (a body style such as Estate, a chassis code such as GJ, "Range Rover
Sport"'s Sport).

The part number is written as it is given: build_lines.py gives it in letters and digits only
(281381P100), which is how the final check finds it at the end of the title.

A title is two halves joined by " - ": the car's details in the layout's order, then the part name and
number. Only the car half is ever shortened. A title over eBay's 80 characters is shortened in this order,
checking the length after each step, and stops as soon as it fits:

  1. a long make's second word: MERCEDES-BENZ becomes MERCEDES (nothing is lost: the model, such as
     S205, still says which car it is)
  2. the spec edition (SE, Titanium ...)
  3. facelift / pre-facelift
  4. the generation (MK1 ...): the year is still there
  5. the gearbox
  6. the colour
  7. the engine code
  8. the engine size and fuel

Words are never cut short. A title still over the limit after all of that comes back with only the make,
model, year, part name and part number, and the final check flags its line so a person shortens it by hand.
"""
import re
if __package__:
    from . import bear_blood
else:
    import bear_blood

EBAY_TITLE_LIMIT = 80
KINDS = ("engine", "suspension", "interior", "exterior")
# The car's details in each layout, in order (the part name and number always follow, after " - ").
ENGINE_LAYOUT = ("make", "model", "generation", "year", "engine", "gearbox", "engine_code")
CAR_LAYOUTS = {
    "engine": ENGINE_LAYOUT,
    "suspension": ENGINE_LAYOUT,
    "interior": ("make", "model", "generation", "year", "engine"),
    "exterior": ("make", "model", "generation", "year", "facelift", "spec", "colour"),
}
# The extras, dropped in this order when a title is too long (after the make is shortened). The make,
# model and year are not in it: they are never dropped.
DROP_ORDER = ("spec", "facelift", "generation", "gearbox", "colour", "engine_code", "engine")
DROP_RANK = {name: str(i) for i, name in enumerate(DROP_ORDER, 1)}
# Makes with a shorter name buyers know, used first (in capitals; the first word is kept as written).
SHORT_MAKES = {"MERCEDES-BENZ", "MERCEDES BENZ"}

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
COLOUR_FINISH = {"METALLIC", "METALIC", "METTALIC", "PEARL", "PEARLESCENT", "MICA", "MATT", "MATTE", "SOLID"}
COLOUR_LABELS = {"PAINT", "COLOUR", "COLOR"}
# German paint names end in the colour: TITANGRAU, SAPHIRSCHWARZ, ALPINWEISS.
GERMAN_COLOURS = ("GRAU", "SCHWARZ", "WEISS", "BLAU", "SILBER")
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

GENERATION = re.compile(r"MK(\d+(\.\d)?[A-Z]?|[IVX]+)")      # MK3, MK2.5, MKIV
GENERATION_NUMBER = re.compile(r"\d+(\.\d)?|[IVX]+")       # the 3 of "MK 3"
ENGINE_SIZE = re.compile(r"\d\.\d{1,2}[A-Z-]*")              # 1.4, 2.0TDI
HAS_TEXT = re.compile(r"[A-Z0-9]")                         # a lone - or & has none


def year_like(word):
    """2012, or a range such as 2008-2012 or 2008-12."""
    m = re.fullmatch(r"(\d{4})(?:-(\d{2}|\d{4}))?", word)
    return bool(m) and 1950 <= int(m.group(1)) <= 2039


def known_word(word):
    """A word (in capitals) that has a field of its own, or stays with the model, so it is never taken
    for a paint code."""
    return (year_like(word) or bool(GENERATION.fullmatch(word)) or word in ENGINE_WORDS
            or word in MODEL_WORDS or bool(POWER.fullmatch(word)) or bool(SPEEDS.fullmatch(word)))


def paint_code_like(word):
    """A paint code: up to 8 letters and digits with a digit in it (9S, LY7W, NH731P, 040), perhaps with
    a slash and up to 4 more (892/7), never a year or another word BEAR knows."""
    return bool(re.fullmatch(r"[A-Z0-9]{1,8}(/[A-Z0-9]{1,4})?", word)) and any(ch.isdigit() for ch in word) and not known_word(word)


def colour_word(word):
    """A colour or finish (in capitals)."""
    return word in COLOURS or word in COLOUR_FINISH or word.endswith(GERMAN_COLOURS)


def code_after_colour(words, j):
    """Whether word j is the paint code of the colour just before it. After a German colour only a code of
    digits, with or without a slash, counts (354, 892/7): on those cars E65 or 745LI there is the model."""
    code = _at(words, j)
    german = any(w.endswith(GERMAN_COLOURS) for w in words[max(0, j - 3):j])
    return paint_code_like(code) and (not german or bool(re.fullmatch(r"\d+(/\w+)?", code)))


def has_letters_and_digits(word):
    return any(ch.isalpha() for ch in word) and any(ch.isdigit() for ch in word)


# The rules for placing the car's words, tried in order on each word. Each one looks at the word at i
# (and the words after it) and returns the fields of the words it places, starting at i, or None when it
# doesn't apply. words: the car's words in capitals; field: the fields placed so far.

def _at(words, i):
    return words[i] if 0 <= i < len(words) else ""


def _model_ended(field, i):
    """Whether the model has ended before word i (a trim after that is the spec)."""
    return any(f in MODEL_ENDS for f in field[:i])


def generation_rule(words, i, field):
    if GENERATION.fullmatch(words[i]):
        return ["generation"]
    if words[i] == "MK" and GENERATION_NUMBER.fullmatch(_at(words, i + 1)):
        return ["generation"] * 2                              # MK 3
    return None


def year_rule(words, i, field):
    if not year_like(words[i]):
        return None
    if _at(words, i + 1) in ("-", "TO") and re.fullmatch(r"\d{2}|\d{4}", _at(words, i + 2)):
        return ["year"] * 3                                    # 2008 - 2012, 2008 TO 2012
    return ["year"]


def engine_rule(words, i, field):
    w = words[i]
    if ENGINE_SIZE.fullmatch(w) or w in FUELS or w in ENGINE_WORDS or POWER.fullmatch(w):
        return ["engine"]
    if re.fullmatch(r"\d+", w) and _at(words, i + 1) in POWER_UNITS:
        return ["engine"] * 2                                  # 110 KW
    return None


def gearbox_rule(words, i, field):
    w = words[i]
    if w in GEARBOX_WORDS or SPEEDS.fullmatch(w):
        return ["gearbox"]
    if re.fullmatch(r"\d", w) and _at(words, i + 1) in ("SPEED", "SPD", "-SPEED"):
        return ["gearbox"] * 2                                 # 5 SPEED
    return None


def facelift_rule(words, i, field):
    if words[i] in FACELIFT:
        return ["facelift"]
    if words[i] in ("PRE", "NON") and _at(words, i + 1) in ("FACELIFT", "FL"):
        return ["facelift"] * 2
    return None


def colour_rule(words, i, field):
    """A colour, any colour or finish words after it, and the paint code straight after them (Silver
    9S). A colour followed by EDITION is a spec instead (Black Edition)."""
    w = words[i]
    if w in COLOURS and _at(words, i + 1) == "EDITION":
        return ["spec"] * 2
    if not colour_word(w):
        return None
    j = i + 1
    while colour_word(_at(words, j)):
        j += 1
    if code_after_colour(words, j):
        j += 1
    return ["colour"] * (j - i)


def paint_line_rule(words, i, field):
    """The car card's colour line, from PAINT, COLOUR or COLOR (CODE): a paint code, the colour's name up
    to its last colour or finish word, or both, in either order (COLOR CODE 892/7 TITANGRAU METALIC,
    PAINT 9S, COLOUR: PANTHER BLACK). The colour's name is letters only, so a model (320D, 9-3) ends it, as
    does a year, engine or gearbox word. It takes at most one code, so a model typed after it (745LI) stays."""
    if words[i] not in COLOUR_LABELS:
        return None
    start = i + 1 + (_at(words, i + 1) == "CODE")
    # Straight after CODE, 46V is Mazda's paint code, not 46 valves.
    coded = paint_code_like(_at(words, start)) or (words[start - 1] == "CODE"
                                                   and bool(re.fullmatch(r"\d{2}V", _at(words, start))))
    end = start + coded
    for k in range(end, len(words)):
        w = words[k]
        if (k - end > 2 or not w.isalpha() or known_word(w) or w in FUELS or w in GEARBOX_WORDS
                or w == "ENGINE"):
            break
        if colour_word(w):
            end = k + 1
    if end == start:
        return None
    if not coded and code_after_colour(words, end):
        end += 1
    return ["paint_label"] * (start - i) + ["colour"] * (end - start)


def engine_code_rule(words, i, field):
    """ENGINE CODE G4FA, ENGINE: G4FA: the code is the engine code; the words saying so are left out
    ("label"). After ENGINE CODE the code is one word of up to 8 letters and digits with a letter in it
    (G4FA, CAYC); after ENGINE alone it must have letters and digits, so ENGINE BAY stays with the model."""
    if words[i] != "ENGINE":
        return None
    label = 1 + (_at(words, i + 1) == "CODE")
    code = _at(words, i + label)
    if not re.fullmatch(r"[A-Z0-9-]{2,8}", code) or code in FUELS or known_word(code):
        return None
    if has_letters_and_digits(code) or (label == 2 and any(ch.isalpha() for ch in code)):
        return ["label"] * label + ["engine_code"]
    return None


def spec_rule(words, i, field):
    """A trim typed once the model has ended (Fiesta 2012 Zetec, GT Line)."""
    if not _model_ended(field, i):
        return None
    if (words[i], _at(words, i + 1)) in TWO_WORD_TRIMS:
        return ["spec"] * 2
    if words[i] in TRIMS:
        return ["spec"]
    return None


RULES = (generation_rule, year_rule, engine_rule, gearbox_rule, facelift_rule, colour_rule, paint_line_rule,
         engine_code_rule, spec_rule)


def place(words, i, field):
    """The fields of the words the first rule that applies at word i places, or None."""
    for rule in RULES:
        got = rule(words, i, field)
        if got:
            return got
    return None


def place_words(car):
    """(the words as typed, the same words in capitals with no punctuation around them, each word's field)
    for the car as typed."""
    # | splits a line's fields; CODE:892/7 is two words
    words = (car or "").replace("|", " ").replace(":", ": ").split()
    up = [w.strip(",;:()[]{}").upper() for w in words]
    n = len(words)
    field = [None] * n

    i = 0
    while i < n:
        placed = place(up, i, field) if HAS_TEXT.search(up[i]) else None
        if placed:
            field[i:i + len(placed)] = placed
            i += len(placed)
        else:
            i += 1

    # The maker's name for a colour, typed before it once the model has ended: Panther Black, Deep
    # Crystal Blue (at most two words, never a body style, never the make).
    for i in range(n):
        if field[i] == "colour" and up[i] in COLOURS:
            j = i - 1
            while (j >= 0 and i - j <= 2 and field[j] is None and up[j].isalpha() and up[j] not in MODEL_WORDS
                   and up[j] not in COLOUR_LABELS and up[j] != "CODE"
                   and _model_ended(field, j) and any(field[k] is None for k in range(j))):
                field[j] = "colour"
                j -= 1

    rest = [i for i in range(n) if field[i] is None and HAS_TEXT.search(up[i])]
    if rest:
        make = rest[:2] if len(rest) > 1 and (up[rest[0]], up[rest[1]]) in TWO_WORD_MAKES else rest[:1]
        for i in make:
            field[i] = "make"
        engine_at = next((i for i in range(n) if field[i] == "engine"), None)
        for i in rest[len(make):]:
            code = (engine_at is not None and i > engine_at and has_letters_and_digits(up[i]) and len(up[i]) <= 8
                    and up[i] not in MODEL_WORDS)
            field[i] = "engine_code" if code else "model"
    return words, up, field


def without_paint(car):
    """The car as typed, less its paint colour and colour code: how the shaded look-alike lines start."""
    words, _, field = place_words(car)
    return " ".join(w for w, f in zip(words, field) if f not in ("colour", "paint_label"))


def car_details(car):
    """{field: text} for the car as typed, each field's words in the order typed, in capitals. A field the
    car doesn't have is left out. See the module docstring for the rules."""
    _, up, field = place_words(car)
    details = {}
    for i in range(len(up)):
        if field[i] and field[i] not in ("label", "paint_label"):
            text = "-" if up[i] in ("-", "TO") and field[i] == "year" else up[i]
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


def listing_title(car, kind, part_name, part_number):
    """The listing title for one part (kind: one of KINDS), kept within eBay's 80 characters. car is the
    car's details (car_details(), worked out once per folder). A detail the car doesn't have is left out,
    never an empty gap; the dash is left out when there is no car, and the part number when the part has
    none. A title that still doesn't fit comes back whole, and the final check flags its line."""
    if kind not in CAR_LAYOUTS:
        raise ValueError(f"kind of part must be one of {', '.join(KINDS)}, not {kind!r}")
    car_half = [(f, car[f]) for f in CAR_LAYOUTS[kind] if car.get(f)]
    part_half = " ".join(f"{part_name or ''} {part_number or ''}".split())
    return fit(car_half, part_half)


def fit(car_half, part_half, limit=EBAY_TITLE_LIMIT):
    """The title for a car half ([(field, text)]) and a part half: unchanged when within the limit; over it,
    the make shortened, then extras dropped in DROP_ORDER until it fits (or none are left)."""
    def joined(car):
        return " - ".join(t for t in (" ".join(text for _, text in car), part_half) if t)
    title = joined(car_half)
    if len(title) <= limit:
        return title
    car = [(f, shorter_make(text) if f == "make" else text) for f, text in car_half]
    if bear_blood.enabled:
        fitted = bear_blood.fit(car, part_half, limit, DROP_RANK)
        if fitted is not None:
            return fitted
    for field in (None,) + DROP_ORDER:
        car = [(f, text) for f, text in car if f != field]
        title = joined(car)
        if len(title) <= limit:
            break
    return title


def shorter_make(make):
    """Mercedes-Benz as Mercedes, keeping it as written (MERCEDES-BENZ -> MERCEDES); any other make as it is."""
    return make.replace("-", " ").split()[0] if make.upper() in SHORT_MAKES else make
