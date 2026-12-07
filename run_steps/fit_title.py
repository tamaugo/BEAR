"""Keeps an eBay title within eBay's 80 characters by dropping the least useful details first.

A title comes in as its pieces, in order: a list of (field, text) pairs, joined with single spaces.
The fields are make, model, generation, year, engine (size and fuel, "1.4 Petrol"), gearbox,
engine_code, facelift, spec, colour, dash ("-"), part_name and part_number. A detail the car
doesn't have is left out of the list.

A title within the limit is returned exactly as it is. A longer one loses details in this order,
checking the length after each, and stops as soon as it fits:

  1. the year, when a generation (MK1, MK2 ...) is there: the generation already tells a buyer
     the years the part fits, and a single year only narrows that to one of them
  2. the spec edition (SE, Titanium ...): parts rarely differ by it and buyers rarely search it
  3. facelift / pre-facelift: the generation and part number still say what the part fits
  4. a long make's second word: Mercedes-Benz becomes Mercedes (the model, such as S205, still says
     which car it is)

Nothing else is ever dropped:
  - make (only ever shortened, as in 4), model, the dash, part name and part number: the title doesn't
    make sense without them
  - generation, and the year when there is no generation: the only thing saying which car it fits
  - engine size and fuel: the first thing buyers of engine parts search for, and an engine code
    does not replace it, because most buyers don't know the code
  - gearbox and engine code: what decides whether an engine part fits
  - colour: what a buyer of a body panel needs, to know if it will need painting
Words are never cut short. A title still over the limit after every drop above comes back as short
as it can safely be, and flagged so a person shortens it by hand (the final check flags its line).

Fixed rules, no AI.
"""

EBAY_TITLE_LIMIT = 80

# Dropped in this order when a title is too long. The year is dropped only when a generation is
# there (IMPLIED_BY below).
DROP_ORDER = ("year", "spec", "facelift")

# A detail that another one already says: dropped only when that other one is in the title.
IMPLIED_BY = {"year": "generation"}

# Makes with a shorter name buyers know, used once every detail above is dropped (in capitals; the first
# word is kept as written).
SHORT_MAKES = {"MERCEDES-BENZ", "MERCEDES BENZ"}


def join(pieces):
    """The title the pieces make: their text joined with single spaces."""
    return " ".join(text for _, text in pieces if text)


def droppable(field, fields):
    """True if this detail may be dropped from a title holding these fields."""
    needs = IMPLIED_BY.get(field)
    return field in DROP_ORDER and (needs is None or needs in fields)


def fit_title(pieces, limit=EBAY_TITLE_LIMIT):
    """(title, flagged) for a title's pieces. Within the limit: the pieces joined, unchanged, not
    flagged. Over it: details dropped in DROP_ORDER until it fits; flagged True if it still
    doesn't, with every droppable detail gone and no word cut short."""
    pieces = list(pieces)
    title = join(pieces)
    if len(title) <= limit:
        return title, False
    for field in DROP_ORDER:
        if not droppable(field, {f for f, _ in pieces}):
            continue
        pieces = [(f, text) for f, text in pieces if f != field]
        title = join(pieces)
        if len(title) <= limit:
            return title, False
    pieces = [(f, shorter_make(text) if f == "make" else text) for f, text in pieces]
    title = join(pieces)
    return title, len(title) > limit


def shorter_make(make):
    """Mercedes-Benz as Mercedes, keeping it as written (MERCEDES-BENZ -> MERCEDES); any other make as it is."""
    return make.replace("-", " ").split()[0] if make.upper() in SHORT_MAKES else make
