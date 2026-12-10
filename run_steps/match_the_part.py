"""Whether an eBay listing is this part for this car, shared by no-number pricing and null part ID.

Both steps search the same way: the car's make and model, the part words, and dropping a listing
that names another model, generation, year, fuel or engine size. The two steps judge "is this the
same kind of part?" separately (null part ID is stricter). Change the shared rules here. A second
copy will fail tests/test_no_number_offline.py.
"""
import base64, io, json, os, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import ebay_and_ai as c  # noqa: E402

MIN_KEPT = 3        # listings kept from the text search before the search by photo is needed
KEEP_FROM = 0.5     # Jev's yes-probability for a listing to count as this kind of part
CAP = 60            # listings sent to Jev in one call
SEARCH_LIMIT = 100  # eBay results per text search

SIDES = {"NSF": "Near Side Front", "OSF": "Off Side Front", "NSR": "Near Side Rear", "OSR": "Off Side Rear",
         "NS": "Near Side", "OS": "Off Side"}
MARKER = re.compile(r"^(N|O)S?(F|R)?$")   # NF, NSF, OR, OSR, NS, OS ... as the yard writes them
TWO_WORD_MAKES = {"LAND", "ALFA", "ASTON", "ROLLS"}
STOP_WORDS = re.compile(r"^(MK\d*|\d{4}|\d\.\d|\d{2,4}CC|SALOON|SEDAN|HATCHBACK|ESTATE|DIESEL|PETROL)$")
FILLER = {"a", "an", "the", "of", "car", "used", "assembly", "unit", "complete", "genuine", "oem", "part"}

ROMAN = {"I": "1", "II": "2", "III": "3", "IV": "4", "V": "5", "VI": "6", "VII": "7", "VIII": "8"}
MARK = re.compile(r"\bMK\s?([1-9]|VIII|VII|VI|IV|V|III|II|I)\b")
YEARS = re.compile(r"(?<![\w.])((?:19|20)?\d{2})\s?(?:-|to)\s?((?:19|20)?\d{2})(?![\w.])")
DIESEL = re.compile(r"\b(DIESEL|TDCI|TDI|CRDI|HDI|DCI|CDTI|D4D|SKYACTIV-D|BLUEHDI|DID)\b")
PETROL = re.compile(r"\b(PETROL|ECOBOOST|VTEC|TSI|TFSI|GDI|SKYACTIV-G|VVT-?I)\b")
SIZE = re.compile(r"(?<![\d.])([0-6]\.\d)(?![\d.])")


def side_marker(s1):
    """The side the yard wrote on the part (NF -> NSF, OR -> OSR, NS -> NS), or None."""
    for x in (s1 or {}).get("candidates") or []:
        m = MARKER.match(c.norm(x.get("text") or ""))
        if m:
            return f"{m.group(1)}S{m.group(2) or ''}"
    return None


def car_words(vehicle):
    """Make and model from the channel's car: "MAZDA CX-5 MK1 2014 2.2 DIESEL" -> "MAZDA CX-5",
    "MITSUBISHI SHOGUN/PAJERO GLS 1998" -> "MITSUBISHI SHOGUN", "LAND ROVER DISCOVERY 3" ->
    "LAND ROVER DISCOVERY". None when the car is unknown."""
    words = (vehicle or "").upper().split()
    if not words or words[0] == "UNKNOWN":
        return None
    make = words[:2] if words[0] in TWO_WORD_MAKES and len(words) > 1 else words[:1]
    rest = words[len(make):]
    if not rest or STOP_WORDS.match(rest[0]):
        return None
    return " ".join(make + [rest[0].split("/")[0]])


def part_queries(desc, vehicle=""):
    """The part words to search, most specific first: "exterior door handle assembly with lock
    mechanism" -> ["exterior door handle", "door handle", "exterior door"]; "crankshaft pulley harmonic
    balancer" -> [..., "harmonic balancer", "crankshaft pulley"]. Words of the car itself (a description
    like "Mazda CX-5 MK1 climate control panel") and engine/fuel words are left out: the car is
    added to every search from the channel."""
    car = {w.lower() for w in re.findall(r"[A-Za-z0-9\-]+", vehicle or "")}
    d = re.sub(r"\(.*?\)", " ", (desc or "").lower())
    d = re.split(r"\s/\s|/| with | for | and | or |,|;", d)[0]
    words = [w for w in re.findall(r"[a-z0-9\-]+", d)
             if w not in FILLER and w not in car and not STOP_WORDS.match(w.upper())][:5]
    out = []
    for q in [words, words[-3:], words[-2:], words[:2]]:   # all, then the end (the part's name), then the start
        q = " ".join(q)
        if q and q not in out and (len(q.split()) >= 2 or not out):
            out.append(q)
    return out[:4]


def name_part(photo_path, s1, vehicle, tag):
    """(part description, side): BEAR_NO_NUMBER_NAMER's model when set, else the photo read's description.
    tag is the cost-log name for this call, so each step's spend stays under its own name."""
    model = (os.environ.get("BEAR_NO_NUMBER_NAMER") or "").strip()
    side = side_marker(s1)
    if not model or not photo_path:
        return (s1 or {}).get("part_description"), side
    prompt = ("This used car part has no part number. Car: " + vehicle + ". The yard may write the side on "
              "the part: NF/OF/NR/OR = near/off side front/rear. Reply with JSON only: {\"part\": \"what UK eBay "
              "sellers call this part, 2-5 words, no car, no side\", \"side\": \"NSF|OSF|NSR|OSR|NS|OS|NONE\"}")
    txt, _ = c.chat(model, [{"role": "user", "content": [
        {"type": "text", "text": prompt},
        {"type": "image_url", "image_url": {"url": c.img_data_uri(photo_path, 1024)}}]}],
        max_tokens=600, tag=tag, extra={"reasoning": {"effort": "low"}})
    try:
        d = json.loads(re.search(r"\{.*\}", txt, re.S).group(0))
    except (AttributeError, ValueError):
        return (s1 or {}).get("part_description"), side
    s = str(d.get("side") or "").upper()
    return d.get("part") or (s1 or {}).get("part_description"), side or (s if s in SIDES else None)


def names_part(title, words):
    """Does the listing title name the part? One of the search's last two words (the part's own name:
    "pulley", "connector housing") must be in it, so a long search that also finds a whole engine or a
    bumper does not send those on. Free; Jev still judges every listing that passes."""
    t = re.findall(r"[a-z0-9]+", (title or "").lower())
    for w in words.split()[-2:]:
        stem = w.replace("-", "")[:5]
        if len(stem) >= 3 and any(x.startswith(stem) for x in t):
            return True
    return False


def marks(text):
    """The car generations a text names: "FORD FOCUS MK3" -> {"3"}, "Mk II / MK3" -> {"2", "3"}."""
    return {ROMAN.get(m, m) for m in MARK.findall((text or "").upper())}


def car_year(vehicle):
    m = re.search(r"\b(19[5-9]\d|20[0-4]\d)\b", vehicle or "")
    return int(m.group(1)) if m else None


def _year(y):
    y = int(y)
    return y if y > 100 else (2000 + y if y <= 50 else 1900 + y)


def fits_car(title, vehicle):
    """False when the title is for another version of the channel's car: another generation (a Focus MK2
    part for a MK3), a year range the car's year is outside ("03-07" for a 2012 car), the other fuel (a
    diesel throttle body for a petrol car) or only other engine sizes (2.2 for a 2.5). A different
    model is a wrong line. A title that says none of these counts as fitting. Free.
    A Focus MK2, a Mazda 6 MK3 and a 2.2 diesel listing were priced for the wrong car before this."""
    t, v = (title or "").upper(), (vehicle or "").upper()
    want, got = marks(v), marks(t)
    if want and got and not (want & got):
        return False
    for mine, other in ((DIESEL, PETROL), (PETROL, DIESEL)):
        if mine.search(v) and other.search(t) and not mine.search(t):
            return False
    sizes = {s for s in SIZE.findall(t) if 0.6 <= float(s) <= 6.9}
    car_size = SIZE.search(v)
    if car_size and sizes and car_size.group(1) not in sizes:
        return False
    year = car_year(vehicle)
    if year:
        ranges = [(_year(a), _year(b)) for a, b in YEARS.findall((title or "").upper())]
        ranges = [(a, b) for a, b in ranges if 1950 <= a <= b <= 2049]
        if ranges and not any(a <= year <= b for a, b in ranges):
            return False
    return True


def names_car(title, car):
    """Does the listing title name the channel's car? car is car_words(): "MAZDA CX-5" needs CX5 (any
    spelling) in the title; a short model ("MAZDA 6", "FORD KA") needs the make right before it."""
    t = c.norm(title or "")
    make, model = car.rsplit(" ", 1)
    m = c.norm(model)
    return (c.norm(make) + m) in t if len(m) < 3 else m in t


def _id(it):
    return it.get("legacyItemId") or it.get("itemId")


def search(car, desc, vehicle=""):  # car: car_words(vehicle)
    """eBay UK listings for car + part whose titles name the part and the car (eBay's search also finds
    other models: a Mazda MX-5 bin for a Mazda 6) and fit its version (fits_car), trying
    shorter part words until a search finds at least MIN_KEPT. When none does, the biggest find (it may
    be 1 or 2 listings)."""
    tried, best = [], []
    for words in part_queries(desc, car):
        q = f"{car} {words}"
        tried.append(q)
        items = [it for it in c.ebay_search_raw(q, limit=SEARCH_LIMIT) if names_part(it.get("title"), words)
                 and names_car(it.get("title"), car) and fits_car(it.get("title"), vehicle)]
        if len(items) >= MIN_KEPT:
            return items, tried
        if len(items) > len(best):
            best = items
    return best, tried


def judged_listings(scored):
    """[[listing id, title, Jev's yes]] for the run notes, so a scoring of the run can tell whether
    the right listing was found (score_null_parts.py)."""
    return [[_id(it), it.get("title"), round(p, 2)] for it, p in scored]


def _photo_b64(photo_path):
    from PIL import Image, ImageOps
    im = ImageOps.exif_transpose(Image.open(photo_path)).convert("RGB")
    im.thumbnail((1024, 1024))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode()
