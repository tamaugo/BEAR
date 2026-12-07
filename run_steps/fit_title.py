"""Keeps an eBay title within eBay's 80 characters by dropping the least useful details first.

A title comes in as its pieces, in order: a list of (field, text) pairs, joined with single spaces.
The fields are make, model, generation, year, engine (size and fuel, "1.4 Petrol"), gearbox,
engine_code, facelift, spec, colour, dash ("-"), part_name and part_number. A detail the car
doesn't have is left out of the list.

A title within the limit is returned exactly as it is. The make, model, year, part name and part number
are what matter most and are never dropped; everything else is extra, kept when it fits. A longer title
is shortened in this order, checking the length after each step, and stops as soon as it fits:

  1. a long make's second word: MERCEDES-BENZ becomes MERCEDES (nothing is lost: the model, such as
     S205, still says which car it is)
  2. the spec edition (SE, Titanium ...)
  3. facelift / pre-facelift
  4. the generation (MK1 ...): the year is still there
  5. the gearbox
  6. the colour
  7. the engine code
  8. the engine size and fuel

Words are never cut short. A title still over the limit after all of that comes back with only the
details that matter most, and flagged so a person shortens it by hand (the final check flags its line).

Fixed rules, no AI.
"""

EBAY_TITLE_LIMIT = 80

# The extras, dropped in this order when a title is too long (after the make is shortened).
DROP_ORDER = ("spec", "facelift", "generation", "gearbox", "colour", "engine_code", "engine")

# Makes with a shorter name buyers know, used first (in capitals; the first word is kept as written).
SHORT_MAKES = {"MERCEDES-BENZ", "MERCEDES BENZ"}


def join(pieces):
    """The title the pieces make: their text joined with single spaces."""
    return " ".join(text for _, text in pieces if text)


def fit_title(pieces, limit=EBAY_TITLE_LIMIT):
    """(title, flagged) for a title's pieces. Within the limit: the pieces joined, unchanged, not
    flagged. Over it: the make shortened, then extras dropped in DROP_ORDER until it fits; flagged True
    if it still doesn't, with every extra gone and no word cut short."""
    pieces = list(pieces)
    title = join(pieces)
    if len(title) <= limit:
        return title, False
    pieces = [(f, shorter_make(text) if f == "make" else text) for f, text in pieces]
    title = join(pieces)
    for field in DROP_ORDER:
        if len(title) <= limit:
            break
        pieces = [(f, text) for f, text in pieces if f != field]
        title = join(pieces)
    return title, len(title) > limit


def shorter_make(make):
    """Mercedes-Benz as Mercedes, keeping it as written (MERCEDES-BENZ -> MERCEDES); any other make as it is."""
    return make.replace("-", " ").split()[0] if make.upper() in SHORT_MAKES else make
