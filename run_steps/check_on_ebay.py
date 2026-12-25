"""The eBay check: turn the possible numbers the photo read found into eBay-verified part numbers.

For every possible reading (text + alt readings + joined split codes) search eBay
UK with several punctuation variants and keep the exact-match listings. A reading
that no UK seller lists is not a sellable part number. Jev only arbitrates when
more than one reading survives.
"""
import itertools, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import ebay_and_ai as c

JUNK = re.compile(r"^(\d{1,4}|[A-Z]{1,4})$")

# Makers' and suppliers' names moulded or printed on parts. They are never part numbers: "FoMoCo" (Ford's
# own name) matched 174 listings of anything Ford and priced an exhaust manifold as a relay and a washer
# bottle (Focus and Fiesta runs 199, Oct 2026). Compared after norm(), so "Magneti Marelli" = MAGNETIMARELLI.
BRANDS = {c.norm(b) for b in """FOMOCO FORD MOTORCRAFT DENSO BOSCH VALEO HELLA CONTINENTAL DELPHI MAGNETI-MARELLI
MARELLI SIEMENS VDO LUCAS TRW BREMBO AISIN HITACHI MITSUBISHI MAHLE BEHR NGK SACHS LEMFORDER GATES DAYCO
PIERBURG BORGWARNER GARRETT VISTEON PANASONIC SANDEN DELCO ACDELCO MOPAR KOYO TOKICO BILSTEIN MONROE VARTA
YUASA EXIDE OSRAM PHILIPS KOITO STANLEY ICHIKOH AUTOLIV TAKATA KEIHIN MIKUNI WEBASTO EBERSPACHER ALPS
NIPPONDENSO HYUNDAI MOBIS KIA TOYOTA NISSAN HONDA MAZDA SUBARU SUZUKI VOLKSWAGEN AUDI SKODA SEAT RENAULT
PEUGEOT CITROEN VAUXHALL OPEL VOLVO JAGUAR LANDROVER MERCEDES BENZ TOYODA DAIHATSU YAZAKI SUMITOMO
FURUKAWA MITSUBA OMRON BERU FEBI MEYLE TEXTAR FERODO MINTEX BOSAL WALKER ELRING VICTORREINZ REINZ
JOHNSONCONTROLS HELLABEHR KAYABA SHOWA NIDEC BROSE KOSTAL HUF KIEKERT""".split()}


def is_brand(text):
    """A reading that is only a maker's name (FoMoCo, DENSO, Magneti Marelli), not a part number."""
    n = c.norm(text or "")
    return n.isalpha() and n in BRANDS


def brand_readings(s1):
    """The readings expand_candidates leaves out because they are only a maker's name (for the run notes)."""
    return [t for x in (s1 or {}).get("candidates") or [] for t in [x.get("text")] + list(x.get("alt_readings") or [])
            if t and is_brand(t)]


def query_variants(text):
    n = c.norm(text)
    v = [text.strip(), n]
    if re.fullmatch(r"\d{5}[A-Z0-9]{4,6}", n):          # Hyundai/Kia 5-5 style
        v.append(n[:5] + "-" + n[5:])
    m = re.fullmatch(r"([A-Z]+)(\d+)([A-Z]+\d+)", n)    # LP1061KFA04 style
    if m:
        v.append(" ".join(m.groups()))
    return [x for x in dict.fromkeys(v) if x]


HY_SUFFIX = re.compile(r"^(\d{5}[A-Z0-9]{5})([A-Z0-9]{1,3})$")


MAX_JOINED = 120   # other readings stop being joined at this many per photo; only a label with dozens of them gets there
WHOLE = 9          # a main number this long is a whole number, never one line of a longer one
# A voltage, current or power printed beside a number (12V, 24V 10A, 0.5A), never part of it. Three digits and a letter,
# or a zero first, are not taken for one: VW and Audi numbers have those (1K0 959 over 801A, 06A over 906 461 L).
RATING = re.compile(r"(([1-9]\d?|0(?=\.))(\.\d+)?\s*(V|A|W|VDC|VOLTS?|AMPS?|WATTS?)[\s/,-]*)+", re.I)
# A whole number whose one or two end letters may be on the next line: VW and Audi (1K0 959 653 over C) or two groups
# with a dash, like Ford's (3M51-6030 over BA). The marks for a part's side are never end letters.
TAKES_END_LETTERS = re.compile(r"\d(?=\d?[A-Z])[A-Z0-9]{2}[ .-]?\d{3}[ .-]?\d{3}|[A-Z0-9]{3,5}-[A-Z0-9]{3,6}")
SIDE_MARKS = {"LH", "RH", "L", "R", "NS", "OS", "FL", "FR", "RL", "RR", "LF", "RF", "LR"}

# What a reading of the part's own number can be, best first. Once eBay has one kind, the ones after it are never used.
OWN = ("main", "main, no end letters", "second guess", "second guess, no end letters")


def main_numbers(s1):
    """The possible numbers the photo read calls the part's own (primary), makers' names left out."""
    return [x for x in s1.get("candidates") or [] if x.get("role") == "primary" and x.get("text") and not is_brand(x["text"])]


def own_numbers(s1):
    """The possible numbers that can be the part's own: its main numbers or, when none was read, the ones the photo
    read isn't sure are ("unclear")."""
    return main_numbers(s1) or [x for x in s1.get("candidates") or []
                                if x.get("role") == "unclear" and x.get("text") and not is_brand(x["text"])]


def read_clearly(cand):
    """Whether the photo read was sure of the number: it says it is clear and has no second guess at it. Look-alikes are
    only a fallback for a number it wasn't sure of."""
    guesses = {c.norm(t) for t in cand.get("alt_readings") or [] if t} - {c.norm(cand.get("text") or "")}
    return cand.get("legibility") == "clear" and not guesses


def suffix_base(text):
    """A number without its revision letters (Ford 3M51-6030-BA -> 3M51-6030), or None when it has none."""
    m = re.fullmatch(r"([A-Z0-9]{3,5}[- ][A-Z0-9]{3,6})[- ]([A-Z]{1,2})", text.strip().upper())
    return m.group(1) if m else None


def can_be_a_line(cand):
    """Whether this can be one label line of a number printed over two: the photo read calls it the main number, or it
    looks like part of one (3 or more characters with a digit: "A03", "653C", not "LH"). A rating (12V) never is."""
    n = c.norm(cand["text"])
    return not RATING.fullmatch(cand["text"].strip()) and (
        cand.get("role") == "primary" or len(n) >= 3 and any(ch.isdigit() for ch in n))


def has_end_letters(pair):
    """Whether the second of two neighbouring possible numbers looks like the end letters of the first."""
    letters = c.norm(pair[1]["text"])
    return bool(re.fullmatch(r"[A-Z]{1,2}", letters) and letters not in SIDE_MARKS
                and TAKES_END_LETTERS.fullmatch(pair[0]["text"].strip().upper()))


def ends_there(text, listing):
    """Whether the listing has this number with nothing more after it: "3M51-6030 Black" doesn't have 3M51-6030 B."""
    return re.search(r"[^A-Z0-9]*".join(c.norm(text)) + r"(?![A-Z0-9])", c.match_text(listing).upper()) is not None


def is_main_joined(pair, own):
    """Whether two neighbouring possible numbers, joined, are the part's own number over two label lines: at least one
    is an own number, no own number is long enough to be whole already ("156700-2560" beside "AJ51"), and both can be
    a line of it. Below a line of 5 digits a long number is still only a line (Honda "39794" over "SDA-A030-M1"). End
    letters on the second line (see has_end_letters) are always part of the number above. The joined number is only
    used when eBay has it. A pair turned down here can still be one number (see may_be_joined)."""
    five_digits = re.fullmatch(r"\d{5}", c.norm(pair[0]["text"]))
    return any(x in own for x in pair) and (has_end_letters(pair) or all(
        can_be_a_line(x) and (five_digits or x not in own or len(c.norm(x["text"])) < WHOLE) for x in pair))


def may_be_joined(pair, own):
    """Whether two neighbouring possible numbers that is_main_joined turns down can still be one number, if sellers write
    them as one (see written_as_one): at least one is an own number, and neither is a side mark or a rating. This is how
    a long first line (Mercedes "A 204 820 01" over "10") or a short one (BMW "61" over "35 6 943 791") is joined."""
    return any(x in own for x in pair) and all(
        c.norm(x["text"]) and c.norm(x["text"]) not in SIDE_MARKS and not RATING.fullmatch(x["text"].strip()) for x in pair)


def written_as_one(lines, searches):
    """Whether sellers write the two lines as one number, with no gap where they meet (A2048200110): at least half of the
    listings with the joined number or either line do. searches holds what eBay found for the joined number and for each
    line long enough to be searched. Two separate codes are written apart (Mazda's AJ51 156700-2560), and a code only a
    few sellers add (13255295AA) is outvoted.
    A listing has a line whatever is in front of it (BMW 6 943 791 in 61356943791) or after it, but for a digit: that
    makes it another number (A 204 820 01 in A2048200197). Written as one, only a single letter may be in front of a first
    digit, as Mercedes numbers are often printed without their A."""
    def spaced(text):
        return r"[^A-Z0-9]*".join(c.norm(text))
    whole = c.norm("".join(lines))
    as_one = re.compile(rf"(?<![A-Z0-9]){'[A-Z]?' if whole[0].isdigit() else ''}{spaced(lines[0])}{spaced(lines[1])}(?![A-Z0-9])")
    has_line = re.compile("|".join(rf"{spaced(t)}(?!\d)" for t in lines if c.norm(t) in searches) or r"(?!)")
    listings = {it.get("legacyItemId") or it.get("itemId"): c.match_text(it).upper() for found in searches.values() for it in found}
    votes = [bool(as_one.search(t)) for t in listings.values() if whole in c.norm(t) or has_line.search(t)]
    return any(votes) and 2 * sum(votes) >= len(votes)


def expand_candidates(s1):
    """All readings worth checking, normalised-deduped, in vision's priority order. Each one's "is" says what it is:
    "main" (one of the part's own_numbers, as read), "second guess" (another reading of one), either of those with
    "no end letters" (Ford 3M51-6030-BA -> 3M51-6030; "read_as" keeps the full number) or "side code"."""
    out, own = [], own_numbers(s1)
    cands = s1.get("candidates") or []
    for cand in cands:
        for i, t in enumerate([cand.get("text")] + list(cand.get("alt_readings") or [])):
            if not t or len(c.norm(t)) < 5 or JUNK.match(c.norm(t)) or is_brand(t):
                continue
            kind = "side code" if cand not in own else "second guess" if i else "main"
            out.append((t, {**cand, "is": kind}))
            m = HY_SUFFIX.match(c.norm(t))       # Hyundai revision/colour suffix
            if m:
                out.append((m.group(1), {**cand, "is": kind}))
            base = suffix_base(t)
            if base and cand in own:
                out.append((base, {**cand, "is": f"{kind}, no end letters", "rescue": "suffix-family", "read_as": t}))
    # A number printed over two label lines: join neighbouring possible numbers. When the first line is 5 digits
    # (Hyundai/Kia "84775" over "1P0001S", Honda "39794" over "SDA-A03") the joined number is treated like one read
    # on one line: every reading of each line, each searched in full and without its suffix.
    rows = [x for x in cands if x.get("text") and not is_brand(x["text"])]
    lines = [[x["text"]] + [t for t in x.get("alt_readings") or [] if t and not is_brand(t)] for x in rows]
    n_joined = 0
    for k, (first, second) in enumerate(zip(lines, lines[1:])):
        main = is_main_joined(rows[k:k + 2], own)
        for i, (a, b) in enumerate(itertools.product(first, second)):
            five_digits = re.fullmatch(r"\d{5}", c.norm(a))
            whole = c.norm(a) + c.norm(b)
            if not 7 <= len(whole) <= 14 or (i > 0 and (not five_digits or n_joined >= MAX_JOINED)):
                continue
            joined = {"role": "joined", "legibility": "joined", "note": "joined adjacent codes",
                      "is": "side code" if not main else "second guess" if i else "main"}
            if five_digits or main:
                joined["lines"] = (first[0], second[0])   # on eBay, it replaces these (see line_readings)
            if not main and i == 0 and may_be_joined(rows[k:k + 2], own):
                joined["maybe_lines"] = (a, b)   # the main number only if sellers write it as one (see verify)
            if main and has_end_letters(rows[k:k + 2]):
                joined["end_letters"] = True
            out.append((a + " " + b, joined))
            n_joined += 1
            m = HY_SUFFIX.match(whole)
            if m and five_digits:
                out.append((m.group(1)[:5] + "-" + m.group(1)[5:], dict(joined)))
                n_joined += 1
    res, order = {}, (*OWN, "side code")
    for t, cand in out:
        k = c.norm(t)
        if k not in res:
            res[k] = (t, cand)
            continue
        text, kept = res[k]
        if order.index(cand["is"]) < order.index(kept["is"]):   # read twice: the main number comes before a side code
            kept = {**cand, "lines": kept["lines"]} if kept.get("lines") else cand
        elif cand.get("lines"):   # also read on one line: remember which readings are its two lines
            kept = {**kept, "lines": cand["lines"]}
        if cand.get("maybe_lines"):
            kept = {**kept, "maybe_lines": cand["maybe_lines"]}
        res[k] = (text, kept)
    return list(res.values())


def main_number_only(s1, verified):
    """(the readings the part's number may come from, True when its own number is on eBay). On eBay as read, nothing
    replaces it. Next comes that number without its revision letters, then the photo read's second guesses at it. Half
    of a number printed over two lines is never used when eBay has the whole number. Side codes (a factory code such as Mazda's K5458 is on many different parts)
    are only used when no main number was read, and never joined to a number that is on eBay."""
    halves = line_readings([v for v in verified if v["listings"] and v["cand"]["is"] != "side code"])
    whole = [v for v in verified if v["cand"].get("lines") or v["cand"].get("text") not in halves]
    listed = next((kind for kind in OWN
                   if any(v["cand"]["is"] == kind and v["listings"] for v in whole)), None)

    def can_use(v):
        if v["cand"]["is"] == "side code":
            return not main_numbers(s1) and not (listed and v["cand"].get("role") == "joined")
        return listed in (None, v["cand"]["is"])
    return [v for v in whole if can_use(v)], bool(listed)


def own_search_failed(verified):
    """Whether eBay failed on a search for the part's own number, so it can't be called "not on eBay". A search for one
    kind of reading in OWN only matters when eBay has none of the kinds before it (what it has may be only one line of
    the number), and a failed search for part of a number eBay did find doesn't."""
    one_line = {t for v in verified if v["cand"]["is"] != "side code" for t in v["cand"].get("lines") or ()}
    so_far = []
    for kind in OWN:
        so_far += [v for v in verified if v["cand"]["is"] == kind]
        if any(v.get("error") and not any(o["listings"] and c.norm(v["text"]) in c.norm(o["text"]) for o in so_far)
               for v in so_far):
            return True
        if any(v["listings"] and (v["cand"].get("lines") or v["cand"].get("text") not in one_line) for v in so_far):
            return False
    return False


def line_readings(live):
    """The photo read's texts that are only one line of a number printed over two, now that the joined number is on
    eBay. Neither they, their other readings nor their look-alikes are the part's number."""
    return {t for v in live for t in v["cand"].get("lines") or ()}


def ebay_for(text, quick=False):
    """(the eBay listings that have this number, None), or (None, the error) when a search failed. A mark for the type of
    plastic has none: sellers do write PBT-GF30 in titles, and joining two readings (PBT, GF30), trying look-alikes
    (PBT-6F30) or dropping end letters can make one that the photo read never reported."""
    if c.is_plastic_mark(text):
        return [], None
    qs = query_variants(text)[:1] if quick else query_variants(text)

    def one(q):
        try:
            return c.ebay_search_raw(q), None
        except Exception as e:
            return None, f"{type(e).__name__}"

    batches = c.all_at_once(one, qs, workers=max(1, len(qs)))
    seen, out = {}, []
    needle = c.norm(text)
    for items, err in batches:
        if err:
            return None, err
        for it in items:
            iid = it.get("legacyItemId") or it.get("itemId")
            if iid in seen:
                continue
            seen[iid] = 1
            if needle in c.norm(c.match_text(it)):
                out.append(it)
    return out, None


def verify(s1, make="HYUNDAI"):
    """Returns list of dicts {text, cand, listings, make_hits} for every reading. Two lines that sellers write as one
    become the main number here; so do two whose search failed, as they may be."""
    cands = expand_candidates(s1)
    results = c.all_at_once(lambda tc: ebay_for(tc[0]), cands, workers=6)
    res = []
    found = {c.norm(text): items for (text, _), (items, _) in zip(cands, results)}   # None: the search failed
    for (text, cand), (items, err) in zip(cands, results):
        if cand.get("maybe_lines"):
            searches = {n: found[n] for n in (c.norm(text), *map(c.norm, cand["maybe_lines"])) if n in found}
            if err or None not in searches.values() and written_as_one(cand["maybe_lines"], searches):
                cand = {**cand, "is": "main", "lines": cand["maybe_lines"]}
        if err:
            res.append({"text": text, "cand": cand, "listings": [], "error": err, "make_hits": 0})
            continue
        if cand.get("end_letters"):
            items = [it for it in items if ends_there(text, it)]
        mh = sum(1 for it in items if make.upper() in (it.get("title") or "").upper())
        res.append({"text": text, "cand": cand, "listings": items, "make_hits": mh})
    return res
