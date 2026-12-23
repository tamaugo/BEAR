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


def expand_candidates(s1):
    """All readings worth checking, normalised-deduped, in vision's priority order."""
    out = []
    cands = s1.get("candidates") or []
    for cand in cands:
        for t in [cand.get("text")] + list(cand.get("alt_readings") or []):
            if not t or len(c.norm(t)) < 5 or JUNK.match(c.norm(t)) or is_brand(t):
                continue
            out.append((t, cand))
            m = HY_SUFFIX.match(c.norm(t))       # Hyundai revision/colour suffix
            if m:
                out.append((m.group(1), cand))
    # A number printed over two label lines: join neighbouring possible numbers. When the first line is 5 digits
    # (Hyundai/Kia "84775" over "1P0001S", Honda "39794" over "SDA-A03") the joined number is treated like one read
    # on one line: every reading of each line, each searched in full and without its suffix.
    rows = [x for x in cands if x.get("text") and not is_brand(x["text"])]
    lines = [[x["text"]] + [t for t in x.get("alt_readings") or [] if t and not is_brand(t)] for x in rows]
    n_joined = 0
    for pair, first, second in zip(zip(rows, rows[1:]), lines, lines[1:]):
        for i, (a, b) in enumerate(itertools.product(first, second)):
            five_digits = re.fullmatch(r"\d{5}", c.norm(a))
            whole = c.norm(a) + c.norm(b)
            if not 7 <= len(whole) <= 14 or (i > 0 and (not five_digits or n_joined >= MAX_JOINED)):
                continue
            joined = {"role": "joined", "legibility": "joined", "note": "joined adjacent codes",
                      "side": all(x.get("role") == "secondary" for x in pair)}
            if five_digits:
                joined["lines"] = (first[0], second[0])   # on eBay, it replaces these (see line_readings)
            out.append((a + " " + b, joined))
            n_joined += 1
            m = HY_SUFFIX.match(whole)
            if m and five_digits:
                out.append((m.group(1)[:5] + "-" + m.group(1)[5:], dict(joined)))
                n_joined += 1
    res = {}
    for t, cand in out:
        k = c.norm(t)
        if k not in res:
            res[k] = (t, cand)
            continue
        first_text, first_cand = res[k]
        if cand.get("lines"):   # also read on one line: remember which readings are its two lines
            res[k] = (first_text, {**first_cand, "lines": cand["lines"]})
        elif cand.get("role") == "primary" and first_cand.get("role") != "primary":   # the main number, also read as a side code
            res[k] = (first_text, {**first_cand, **cand})
    return list(res.values())


def main_number_only(s1, verified):
    """(the readings the part's number may come from, True when its main number is on eBay). The main number is
    what the photo read calls primary, on one label line or over two. On eBay, nothing replaces it. Not on eBay,
    the part's side codes (secondary numbers, or two of them joined) are never used in its place: a factory code
    such as Mazda's K5458 is on many different parts. A part with no main number keeps every reading."""
    printed = {x.get("text") for x in s1.get("candidates") or [] if x.get("role") == "primary"}

    def is_main(v):
        return v["cand"].get("role") == "primary" or bool(printed & set(v["cand"].get("lines") or ()))
    if not any(is_main(v) for v in verified):
        return verified, False
    if any(is_main(v) and v["listings"] for v in verified):
        return [v for v in verified if is_main(v)], True
    return [v for v in verified if is_main(v) or not (v["cand"].get("role") == "secondary" or v["cand"].get("side"))], False


def line_readings(live):
    """The photo read's texts that are only one line of a number printed over two, now that the joined number is on
    eBay. Neither they, their other readings nor their look-alikes are the part's number."""
    return {t for v in live for t in v["cand"].get("lines") or ()}


def ebay_for(text, quick=False):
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
    """Returns list of dicts {text, cand, listings, make_hits} for every reading."""
    cands = expand_candidates(s1)
    results = c.all_at_once(lambda tc: ebay_for(tc[0]), cands, workers=6)
    res = []
    for (text, cand), (items, err) in zip(cands, results):
        if err:
            res.append({"text": text, "cand": cand, "listings": [], "error": err, "make_hits": 0})
            continue
        mh = sum(1 for it in items if make.upper() in (it.get("title") or "").upper())
        res.append({"text": text, "cand": cand, "listings": items, "make_hits": mh})
    return res
