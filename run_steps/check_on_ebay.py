"""The eBay check: turn the possible numbers the photo read found into eBay-verified part numbers.

For every possible reading (text + alt readings + joined split codes) search eBay
UK with several punctuation variants and keep the exact-match listings. A reading
that no UK seller lists is not a sellable part number. Jev only arbitrates when
more than one reading survives.
"""
import os, re, sys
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


def keep_only_numbers_not_on_ebay():
    """BEAR_KEEP_ONLY_NUMBERS_NOT_ON_EBAY=on: a null part keeps its number only when eBay had no listing for any
    number read off it (nothing reached the checks). Off (default): it also keeps a number the checks said no to."""
    return (os.environ.get("BEAR_KEEP_ONLY_NUMBERS_NOT_ON_EBAY") or "off").strip().lower() == "on"


def kept_number(entry):
    """The number at the end of the title of a part priced with no part number (null part ID or no-number
    pricing), from its run notes: the first number read clearly off the part (the main number, read clearly,
    at least 7 letters or digits, not a maker's name), else None. It is kept even when eBay has no listing for
    it or the photo check said no to its listings (they can sell a bigger part that carries the same number),
    unless BEAR_KEEP_ONLY_NUMBERS_NOT_ON_EBAY is on. Never kept: a code the part-type check said no to (printed
    on many kinds of part), or a #part-id card's answer nobody picked (how "default")."""
    entry = entry if isinstance(entry, dict) else {}
    if keep_only_numbers_not_on_ebay() and "choose" in entry:
        return None
    codes = {c.norm(t.get("text") or "") for t in entry.get("type_check") or [] if not t.get("ok")}
    for x in (entry.get("s1") or {}).get("candidates") or []:
        text = x.get("text") or ""
        if (x.get("role") == "primary" and x.get("legibility") == "clear" and x.get("card") != "default"
                and len(c.norm(text)) >= 7 and not is_brand(text) and c.norm(text) not in codes):
            return text
    return None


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
    # split codes printed on two lines: join adjacent short possible numbers
    texts = [x.get("text") for x in cands if x.get("text") and not is_brand(x.get("text"))]
    for a, b in zip(texts, texts[1:]):
        ja = c.norm(a) + c.norm(b)
        if 7 <= len(ja) <= 14:
            joined = {"role": "joined", "legibility": "joined", "note": "joined adjacent codes"}
            out.append((a + " " + b, joined))
            m = HY_SUFFIX.match(ja)
            if m and re.fullmatch(r"\d{5}", c.norm(a)):   # Hyundai/Kia "84775" over "1P0001S": 84775-1P000
                out.append((m.group(1)[:5] + "-" + m.group(1)[5:], joined))
    seen, res = set(), []
    for t, cand in out:
        k = c.norm(t)
        if k not in seen:
            seen.add(k)
            res.append((t, cand))
    return res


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
