"""Builds the finished lines of the spreadsheet with fixed rules, no AI. The only AI jobs left are
turning the eBay title into a short part name and saying which kind of part it is (engine, suspension,
interior or exterior), which picks the layout of its eBay title (listing_title.py). Both are cheap calls to
the name model, JSON in and out. Everything else (the title's layout, car, part number, price, URL,
photo, order, FAILED rows) is plain code, so an AI can't get it wrong.

Why: when an AI wrote whole lines (live run r7, qwen3.8-flash), it blended the part number into
the link (itm/168603Z210) and dropped the photo. Copying the URL and photo is code's job.

Name models never fall back silently (issue 19): if the name model is unavailable or gives an
unusable answer, BEAR stops with no names written (the Discord bot then retries or reports
BEAR-N01 to N03). The old mechanical cleaner that wrote the messy names was deleted
(29 Nov 2026; it is in git history). The name model is BEAR_NAME_MODEL (one of NAME_MODELS), else MODEL.

usage: python3 run_steps/build_lines.py <run_dir> "<VEHICLE STRING>"
Writes <run_dir>/agent3_results.txt (5-field contract) and results.xlsx. Re-running it on a
saved run redoes only the names (the photo reads and eBay results are not paid for again).
"""
import json, os, re, subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import ebay_and_ai as c, null_part_id, final_check, listing_title, row_notes

MODEL = "qwen/qwen3.8-flash"   # default name model for every setup; update with the setups
NAME_MODELS = {MODEL: "Qwen 3.8 Flash",
               "google/gemini-3.1-flash-lite": "Gemini 3.1 Flash Lite",
               "anthropic/claude-haiku-5.5": "Claude Haiku 5.5"}
NAME_BATCH = 25                   # rows per name-model call: a big folder can't be cut off at max_tokens
NAME_RETRY_TEMPERATURE = 0.4      # the second ask for a name that couldn't be used (the first is at 0)
KIND_TOKENS_BASE, KIND_TOKENS_PER_ROW = 200, 20   # the kinds answer's max_tokens: a whole folder in one call is never cut off
OTHER_TITLES = 10                 # other sellers' titles sent with each part, for titles not in English

CLEAN_PROMPT = """You clean eBay listing titles into short part names for a UK car breaker's spreadsheet.
For each item, return ONLY the words that say what the component is. Remove:
- vehicle words: make, model, trim, generation (MK1, FACELIFT, FL, PRE FL), years/year ranges, engine size, fuel, power, body style (ESTATE, SALOON, CRDI, STYLE, BLUE DRIVE)
- every part number, SKU, seller code, stray symbols
- seller noise: GENUINE, OEM, FREE POSTAGE, condition words
- SIDE words: Left, Right, Driver Side, Passenger Side, Near Side, Off Side, N/S, O/S, NS, OS, LH, RH.
- Keep Front / Rear / Centre / Upper / Lower / Inner / Outer: they name which component it is (Front Roof Light, Rear Parking Sensors, Dashboard Centre Vent).
- quantity words when the photo shows one item (keep "Pair" only if the item is a pair).
Keep the seller's own component wording otherwise; do not invent or reword.
Capitalise The First Letter Of Every Word, lowercase the rest (acronyms like SRS, ECU, LDC become Srs, Ecu, Ldc). Replace & with & (keep it).
Return JSON: {"names": {"<id>": "<clean name>", ...}}"""

EXAMPLES = """Examples (other cars, for style only):
"MAZDA 6 2012 DRIVER SIDE FRONT BUMPER BRACKET GS1D500T1 GENUINE" -> "Bumper Bracket"
"2016 FORD FOCUS MK3 1.0 ECOBOOST REAR WIPER MOTOR 1234567 FREE POST" -> "Rear Wiper Motor"
"VW GOLF MK7 2015 N/S FRONT WINDOW CONTROL SWITCH 5G0959857 OEM" -> "Window Control Switch"
"Kia Ceed 2014 Front Right Seat Control Motor 88583-3S500 100kW" -> "Front Seat Control Motor"
"""

# Titles not in English (a seller abroad: run 2026-11-15 named a Mazda wiper stalk "Wischergriff").
# Only the titles LANG_PROMPT finds are named with these: every English title gets exactly the
# instructions above, unchanged (a version that sent everyone the other titles reworded ~50 of
# 257 English names in a test on the saved server runs).
FOREIGN_PROMPT = CLEAN_PROMPT.replace("Keep the seller's own component wording otherwise; do not invent or reword.\n",
    "These titles are not in English: give the English name UK sellers use for the component instead. "
    "Take it from \"other_titles\" (other UK listings of the same part number) when they name it, "
    "otherwise translate it to the usual UK trade name. Do not invent anything beyond that.\n")
FOREIGN_EXAMPLES = EXAMPLES + """"VW GOLF 7 Blinkerschalter 5Q0953513 Original" with other_titles ["VW GOLF MK7 INDICATOR STALK SWITCH 5Q0953513"] -> "Indicator Stalk Switch"
"""
LANG_PROMPT = """Each item is an eBay listing title for a used car part. Look only at the words that name the component; ignore car makes and models, model codes, part numbers, engine and fuel words (Diesel, TDI, kW) and seller codes.
List the ids of the titles whose component words are NOT in English (German, French, Italian, Spanish, Polish and so on). A title with an English component name, even with a typo or a trade abbreviation, is English.
Return JSON: {"not_english": ["<id>", ...]} (an empty list when every title is English)."""

# Which kind of part each one is, for the layout of its eBay title (listing_title.py). Its own call:
# the name instructions above are left exactly as they are.
KIND_PROMPT = """Each item is a used car part for a UK car breaker's eBay listings: its short name and the eBay listing title it was priced from. Say which kind of part each one is. The kind sets the layout of the part's eBay title.
- "engine": the engine and gearbox and the parts that serve them: engine parts and covers, fuel system, air intake, turbo, exhaust, engine cooling (radiator, cooling fan, thermostat, water pump), engine electrics (starter motor, alternator, ignition, engine ECU, engine sensors), clutch, gearbox, driveshafts.
- "suspension": brakes, suspension and steering: brake calipers, discs, pads, drums, brake pipes and servo, ABS pump, shock absorbers, springs, struts, control arms, wishbones, hubs, wheel bearings, anti-roll bars, drop links, subframes, steering rack, power steering pump, track rod ends.
- "exterior": body panels and other outside parts painted in the car's colour, matched to the car by paint colour: wings, doors, bonnet, boot lid, tailgate, bumpers, spoilers, sills, wing mirror covers, fuel flaps.
- "interior": every other part: parts inside the car (dashboard, vents, seats, trim, switches, stereo, heater controls, airbags) and parts that are not engine, suspension or painted bodywork (lights, mirror glass, windows, wipers, locks, body electrics).
If you are not sure a part is painted bodywork, do not answer "exterior".
Return JSON: {"kinds": {"<id>": "engine" | "suspension" | "interior" | "exterior", ...}}"""


def image_no(fn):
    m = re.search(r"\d+", fn)
    return int(m.group()) if m else -1


class Stop(Exception):
    """The run stops here with a message for the log. Nothing is written in place of names."""


class NamesFailed(Exception):
    """The name model was unavailable, errored or gave an unusable answer."""


def label(model):
    return NAME_MODELS.get(model, model)


def clean_names(rows, model=MODEL, attempts=c.CHAT_ATTEMPTS, others=None, tag="clean_names"):
    """{id: agent2 row fields} -> {id: tidy name} for every row, or NamesFailed. Never partial,
    never a mechanical stand-in: a name that can't be used stops the run like an outage does.
    Sent NAME_BATCH rows per call, so a very large folder can't run past max_tokens, and the calls
    go at the same time, so a big folder waits about as long as a small one.
    others: {id: other UK sellers' titles for that part number} (market_titles), so a title in
    another language gets the English name (run 2026-11-15: a German seller's "Wischergriff")."""
    items, tidy = list(rows.items()), {}
    groups = [dict(items[i:i + NAME_BATCH]) for i in range(0, len(items), NAME_BATCH)]
    for got in c.all_at_once(lambda g: clean_batch(g, model, attempts, others, tag=tag), groups):
        tidy.update(got)
    return tidy


def clean_batch(rows, model, attempts, others=None, tag="clean_names"):
    """The names for up to NAME_BATCH rows (clean_names). A row whose name can't be used (missing,
    a year or number left in it, too long) is asked for once more on its own, a little less
    strictly: the first ask is at temperature 0, where asking again gives the same answer, so one
    bad name used to cost the whole folder its spreadsheet however often it was retried. Still
    never partial: a name that can't be used after the second ask stops the run as before."""
    if not rows:
        return {}
    lang_tag = "null_part_id_title_language" if tag.startswith("null_part_id") else "title_language"
    foreign = not_english(rows, model, attempts, tag=lang_tag)
    if foreign:
        print(f"{len(foreign)} listing title(s) not in English: naming them in English ...", file=sys.stderr, flush=True)

    def ask(part, temperature=0):
        eng = {k: f for k, f in part.items() if k not in foreign}
        frn = {k: f for k, f in part.items() if k in foreign}
        got = ask_names(eng, model, attempts, temperature, tag=tag) if eng else {}
        if frn:
            got.update(ask_names(frn, model, attempts, temperature, others or {}, tag=tag))
        return got
    names = ask_twice(rows, ask, lambda name, f: tidy_name(name, f[1]), f"part name(s) {label(model)}")
    tidy = {}
    for k, f in rows.items():
        tidy[k] = tidy_name(names.get(k), f[1])
        if not tidy[k]:
            raise NamesFailed(f"{label(model)} gave a name BEAR can't use for {f[0]}: {names.get(k)!r}")
    return tidy


def ask_twice(rows, ask, usable, what):
    """ask(rows, temperature) -> {id: answer}; a row whose answer isn't usable(answer, row) is asked for once
    more on its own, a little less strictly (at temperature 0, asking again gives the same answer). The
    caller decides what an answer still unusable after that means."""
    got = ask(rows, 0)
    again = {k: f for k, f in rows.items() if not usable(got.get(k), f)}
    if again:
        print(f"Asking again for {len(again)} {what} got wrong ...", file=sys.stderr, flush=True)
        got.update(ask(again, NAME_RETRY_TEMPERATURE))
    return got


def ask_json(model, system, user, key, want, what, max_tokens, attempts, temperature=0, tag="clean_names"):
    """One name-model call answered in JSON: the value at key, which must be a want (dict or list).
    NamesFailed if the model is unavailable or the answer has no such value (what says which answer).
    Not held back by the folder's spend cap (BEAR_RUN_CAP_USD): these answers cost a fraction of a
    penny and are what turns the parts already read and priced into a spreadsheet. With the cap
    applied here, a folder that reached it lost every part it had paid for, not just the rest."""
    try:
        out, raw = c.chat(model, [{"role": "system", "content": system}, {"role": "user", "content": user}],
                          max_tokens=max_tokens, response_format={"type": "json_object"},
                          extra={"reasoning": {"effort": "none", "exclude": True}}, tag=tag,
                          attempts=attempts, capped=False, temperature=temperature)
    except Exception as e:
        raise NamesFailed(f"{label(model)} is unavailable: {str(e)[:160]}") from None
    m = re.search(r"\{.*\}|\[.*\]" if want is list else r"\{.*\}", out or "", re.S)
    try:
        got = json.loads(m.group(0))
        value = got.get(key) if isinstance(got, dict) else got   # Qwen sometimes answers a bare list
    except Exception:
        value = None
    if not isinstance(value, want):
        raise NamesFailed(f"{label(model)} gave an unusable answer ({what})")
    return value


def not_english(rows, model, attempts, tag="title_language"):
    """The ids of the rows whose listing title is not in English (one call, same model as the
    names). Like the names, it never falls back silently: no usable answer stops the run."""
    titles = json.dumps({k: f[2] for k, f in rows.items()}, indent=0)
    ids = ask_json(model, LANG_PROMPT, "Items:\n" + titles, "not_english", list, "title languages",
                   500, attempts, tag=tag)
    return {k for k in ids if k in rows}


def ask_names(rows, model, attempts, temperature=0, others=None, tag="clean_names"):
    """One name-model call: {id: the model's name, as it gave it}. NamesFailed if the model is
    unavailable or its answer has no names at all. others (a dict, even empty) means these titles
    are not in English: they are named with FOREIGN_PROMPT and each item carries the other UK
    sellers' titles. Without it, the request is exactly what it always was."""
    if others is None:
        system, user = CLEAN_PROMPT, EXAMPLES + "\nItems:\n" + json.dumps({k: title_item(f) for k, f in rows.items()}, indent=0)
    else:
        system, user = FOREIGN_PROMPT, FOREIGN_EXAMPLES + "\nItems:\n" + json.dumps(
            {k: title_item(f, others.get(k)) for k, f in rows.items()}, indent=0)
    return ask_json(model, system, user, "names", dict, "no names", 3000, attempts, temperature, tag)


def part_kinds(rows, names, model=MODEL, attempts=c.CHAT_ATTEMPTS, tag="part_kinds"):
    """{id: "engine" | "suspension" | "interior" | "exterior"} for every row ({id: agent2 row fields}), from its part name
    (names: {id: tidy name}) and listing title: which layout its eBay title gets. The whole folder goes in one
    call, so a run waits for one answer whatever its size (ask_kinds sizes max_tokens to the folder).
    Like the names, never partial and never a guess: a row with no usable answer is asked for once more,
    and if it still has none, NamesFailed stops the run (the bot retries the names, then reports)."""
    if not rows:
        return {}
    got = ask_twice(rows, lambda part, temperature: ask_kinds(part, names, model, attempts, temperature, tag),
                    lambda kind, f: kind in listing_title.KINDS, f"kind(s) of part {label(model)}")
    for k, f in rows.items():
        if got.get(k) not in listing_title.KINDS:
            raise NamesFailed(f"{label(model)} gave an unusable answer (kind of part for {f[0]}: {got.get(k)!r})")
    return {k: got[k] for k in rows}


def ask_kinds(rows, names, model, attempts, temperature=0, tag="part_kinds"):
    """One call: {id: kind, as the model gave it, in small letters}. NamesFailed if the model is unavailable
    or its answer has no kinds at all."""
    items = {k: {"name": names[k], "title": f[2]} for k, f in rows.items()}
    kinds = ask_json(model, KIND_PROMPT, "Items:\n" + json.dumps(items, indent=0), "kinds", dict,
                     "no kinds of part", KIND_TOKENS_BASE + KIND_TOKENS_PER_ROW * len(rows), attempts, temperature, tag)
    return {k: v.strip().lower() for k, v in kinds.items() if isinstance(v, str)}


def tidy_name(name, pn):
    """The model's part name in the approved layout ("Fog Light"), or None if it can't be used.
    The code adds the part number after the name, so a copy the model left in is removed."""
    if not isinstance(name, str):
        return None
    pnn = c.norm(pn)
    words = [w for w in name.replace("|", " ").split() if not (len(c.norm(w)) >= 4 and c.norm(w) in pnn)]
    name = " ".join(w[:1].upper() + w[1:].lower() for w in words)
    if not name or len(name) > 90 or re.search(r"\d{4,}", name) or (pnn and pnn in c.norm(name)):
        return None
    return name


def parse_row(line):
    """One agent2_results.md line -> its fields, or None for a blank/short line."""
    f = [s.strip() for s in line.split("|")]
    return f if len(f) >= 2 else None


def title_item(f, others=None):
    item = {"title": f[2]}
    own = " ".join(f[2].split()).lower()
    rest = []
    for t in others or []:
        t = " ".join(str(t).replace("|", " ").split())
        if t and t.lower() != own and t not in rest:
            rest.append(t)
    if rest:
        item["other_titles"] = rest[:OTHER_TITLES]
    return item


def _read_trace(run):
    """The run's trace.json dict, or {} when absent or unreadable."""
    try:
        data = json.loads((Path(run) / "trace.json").read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def market_titles(run, trace=None):
    """{photo name: every UK title BEAR saw for its part number} from the run's trace.json, or {}
    for a run saved without one (the names are then made from the chosen title alone, as before)."""
    tr = _read_trace(run) if trace is None else trace
    return {img: t.get("market_titles") or [] for img, t in tr.items() if isinstance(t, dict)}


FRONT_REAR_WORDS = {"front", "rear"}
POSITION_WORDS = FRONT_REAR_WORDS | {"left", "right", "near", "off", "side", "nearside", "offside", "n/s", "o/s",
                                     "ns", "os", "nsf", "osf", "nsr", "osr", "lh", "rh", "driver", "passenger"}


# A part's colour comes from the photo read, never from an eBay title: sellers call a green relay blue.
COLOUR_WORDS = listing_title.COLOURS | {"CHROME"}
SAME_COLOUR = {"BEIGE": "BROWN", "GRAY": "GREY"}
# A colour just before one of these words is the colour of a mark, label or fitting, not of the part.
NOT_THE_PART = {"marker", "mark", "marks", "pen", "pens", "writing", "lettering", "text", "print", "printing",
                "label", "sticker", "ink", "dot", "dots", "line", "lines", "stripe", "connector", "plug", "wire",
                "wires", "wiring", "clip", "clips", "seal"}
# What a painted outside part's name ends in. The exterior layout also holds unpainted parts (a bumper reflector or
# bracket, a mirror trim), and those get no colour.
PAINTED_PARTS = {"flap", "cover", "cap", "casing", "handle", "door", "wing", "fender", "bonnet", "tailgate", "lid",
                 "bumper", "spoiler", "sill", "panel"}


def _colours_in(word):
    """The colours a word of a part name stands for ("Black/Grey" is two), or [] when it isn't a colour."""
    parts = [p for p in re.split(r"[/&-]", word.strip("()[],.").upper()) if p]
    return parts if parts and all(p in COLOUR_WORDS for p in parts) else []


def photo_colour(read):
    """The colour of the part itself as the photo read describes it ("Green"), or None."""
    for field in ("visual_features", "part_description"):
        words = re.findall(r"[a-z]+|[,.;:]", str(read.get(field) or "").lower())
        for i, word in enumerate(words):
            if word.upper() not in COLOUR_WORDS:
                continue
            after = []   # the words this colour describes: "blue paint mark", "red and blue paint pens"
            for j in range(i + 1, len(words)):
                w = words[j]
                joined = words[j - 1] == "and" and w.upper() in COLOUR_WORDS
                if not w.isalpha() or w in ("with", "on") or (w.upper() in COLOUR_WORDS and not joined):
                    break
                if w != "and" and not joined:
                    after.append(w)
            if not NOT_THE_PART.intersection(after[:3]):
                return word.capitalize()
    return None


def without_colour(name):
    """The name with its colour words (and a Light or Dark before them) taken out."""
    words = name.split()
    drop = {i for i, w in enumerate(words) if _colours_in(w)}
    drop |= {i - 1 for i in drop if i and words[i - 1].lower() in ("light", "dark")}
    return " ".join(w for i, w in enumerate(words) if i not in drop)


def photo_coloured_name(name, read, kind):
    """The part name with the colour the photo read saw. A colour the name already has is swapped for it, or
    left out when the photo read gives none. A name with no colour gets one only for a relay or a painted
    outside part (kind "exterior" and a name ending in one of PAINTED_PARTS), where the colour tells one part from another. read: the photo's read,
    or None when there is none, which leaves the name as it is."""
    if not read:
        return name
    colour = photo_colour(read)
    words = name.split()
    had = [i for i, w in enumerate(words) if _colours_in(w)]
    if had:
        family = {SAME_COLOUR.get(c_, c_) for i in had for c_ in _colours_in(words[i])}
        if colour and SAME_COLOUR.get(colour.upper(), colour.upper()) in family:
            return name
        kept = without_colour(name).split()
        if colour:
            at = had[0] - (had[0] > 0 and words[had[0] - 1].lower() in ("light", "dark"))
            kept.insert(at, colour)
        return " ".join(kept) or name
    lower = [w.lower() for w in words]
    # What the part is: the last word, whatever use or position is written after it ("Relay Multi-use").
    named = [w for w in lower if w != "multi-use" and w not in POSITION_WORDS and not w.startswith("(")]
    if not colour or not named:
        return name
    if named[-1] == "relay":   # "Fusebox With Relays" is a fuse box, not a relay
        at = max(i for i, w in enumerate(lower) if w == "relay")
    elif kind == "exterior" and named[-1] in PAINTED_PARTS:
        at = 0
    else:
        return name
    return " ".join(words[:at] + [colour] + words[at:])


def photo_reads(run):
    """{photo name: its photo read} from the run's stage1.json, or {} when absent or unreadable."""
    try:
        data = json.loads((Path(run) / "stage1.json").read_text())
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, dict)} if isinstance(data, dict) else {}


CARD_LOCATIONS = "locations.json"
SIDES = {"NSF": "Near Side Front", "OSF": "Off Side Front", "NSR": "Near Side Rear", "OSR": "Off Side Rear"}
FRONT_REAR = {"FRONT": "Front", "REAR": "Rear"}


def location_name(code):
    """The words put at the start of a part name for a location code (side or Front/Rear), or ''."""
    return SIDES.get(code or "") or FRONT_REAR.get(code or "", "")


def card_locations(run):
    """{photo name: location code} for the parts whose location on the car was picked on their #part-id card
    (locations.json, written by the bot before the run; {} for a car channel's run, which has none)."""
    try:
        data = json.loads((Path(run) / CARD_LOCATIONS).read_text())
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(k): v for k, v in data.items() if isinstance(v, str) and location_name(v)}


NULL_PART_FAILURES = {
    ("Agent 1", "Could Not Produce Clear Part Number"): "no usable part number",
    ("Agent 2", "No eBay Listing Found"): "no eBay listing found",
}


def failed_info(f, trace):
    """Part-info text for an unpriced row: an unpriced null part says it failed and that the
    fallback follows, with the reason; outages and switched-off runs keep their FAILED message."""
    img, who, why = f[0], f[2], f[3]
    if (who, why) not in NULL_PART_FAILURES:
        return f"FAILED - {who} - {why}"
    entry = trace.get(img) if isinstance(trace, dict) else None
    if not isinstance(entry, dict):
        return f"FAILED - {who} - {why}"
    nn = entry.get("no_number")
    if isinstance(nn, dict):
        if nn.get("error") or not nn.get("not_sure"):
            return f"FAILED - {who} - {why}"
        reason = nn["not_sure"]
    else:
        np = entry.get("null_part_id")
        if (not isinstance(np, dict) or np.get("mode") == "test"
                or np.get("outcome") != "fallback" or not np.get("reason")):
            return f"FAILED - {who} - {why}"
        reason = np["reason"]
    clean_reason = " ".join(str(reason).replace("|", " ").split())
    if not clean_reason:
        return f"FAILED - {who} - {why}"
    return f"FAILED - Null part ID failed (fallback below) - {clean_reason}"


def no_number_name(name, location=None):
    """The name of a part priced with no part number, or of any part whose location on the car was picked on
    its #part-id card (location: the card's code, else None). Its listing can be for another side or position
    of the same part (a door handle is a door handle), so every position word is dropped and the card's
    location, if any, goes first ("Near Side Front Door Handle"). For Front or Rear on its own, only front and
    rear words are dropped so Left, Right and other side words stay ("Front Left Door Handle", "Front
    Headlight Right")."""
    drop = FRONT_REAR_WORDS if location in FRONT_REAR else POSITION_WORDS
    words = [w for w in name.split() if w.lower() not in drop] or name.split()
    lead = location_name(location)
    return " ".join(([lead] if lead else []) + words)


def part_line(car, f, name, kind):
    """The finished results line for a priced row, exactly as it is written to the results. Its part info is
    the eBay listing title in the layout for this kind of part (listing_title.py); car is the folder's car
    details (listing_title.car_details).
    A run saved before the category field (5 fields, no category) gets a blank category.
    A part priced with no part number (no-number pricing) has a blank number: the title ends at the name."""
    img, pn, price, url = f[0], f[1], f[-2], f[-1]
    category = f[3] if len(f) >= 6 else ""
    info = listing_title.listing_title(car, kind, name, c.norm(pn))
    return f"{info} | {price} | {category} | {url} | {img}"


def start_model():
    """The name model to start with: BEAR_NAME_MODEL (set in .env on the Discord server), else the default."""
    m = (os.environ.get("BEAR_NAME_MODEL") or "").strip()
    if m and m not in NAME_MODELS:   # a typo used to be ignored without a word
        print(f"BEAR_NAME_MODEL {m!r} is not a name model BEAR knows ({', '.join(NAME_MODELS)}): "
              f"using {label(MODEL)}", file=sys.stderr, flush=True)
    return m if m in NAME_MODELS else MODEL


def stop_exit(e):
    sys.exit(f"\n{e}")


def resume_hint(run, vehicle):
    return (f"The photo reads and eBay results are saved in {run}.\n"
            f"To finish only the names later, run in Terminal:\n"
            f"  python3 run_steps/build_lines.py \"{run}\" \"{vehicle}\"")


def main(run_dir, vehicle):
    """Names, agent3_results.txt, the final check and results.xlsx for a run whose photos are read
    and priced (agent2_results.md). A name model that fails stops with Stop: no names are written."""
    run = Path(run_dir)
    rows = [f for f in map(parse_row, (run / "agent2_results.md").read_text().splitlines()) if f]
    priced = {f"i{k}": f for k, f in enumerate(rows) if f[1] != "FAILED"}
    trace = _read_trace(run)
    seen = market_titles(run, trace)
    others = {k: seen.get(f[0], []) for k, f in priced.items()}
    model = start_model()
    print(f"Cleaning part names ({label(model)}) ...", file=sys.stderr, flush=True)
    try:
        names = clean_names(priced, model, others=others)
        kinds = part_kinds(priced, names, model)
    except NamesFailed as e:
        raise Stop(f"{e}. No names were written.\n" + resume_hint(run, vehicle)) from None
    placed = card_locations(run)
    car = listing_title.car_details(vehicle)
    reads = photo_reads(run)
    out, part_names = [], {}
    for k, f in enumerate(rows):
        img = f[0]
        if f[1] == "FAILED":
            out.append((image_no(img), f"{failed_info(f, trace)} | | | | {img}"))
            continue
        kind = kinds[f"i{k}"]
        name = photo_coloured_name(names[f"i{k}"], reads.get(img), kind)

        def placed_name(n):
            return no_number_name(n, placed.get(img)) if img in placed or not f[1] else n

        def too_long(n):
            return len(listing_title.listing_title(car, kind, placed_name(n), c.norm(f[1]))) > \
                listing_title.EBAY_TITLE_LIMIT
        if too_long(name) and not too_long(without_colour(name)):   # a colour never costs a title its fit
            name = without_colour(name)
        name = placed_name(name)
        part_names[img] = name
        out.append((image_no(img), part_line(car, f, name, kind)))
    out.sort(key=lambda x: x[0])                      # stable: same number keeps arrival order
    text = "\n".join(l for _, l in out) + "\n"
    (run / "agent3_results.txt").write_text(text)
    test_tab = run / "null_part_id_test.json"
    if null_part_id.mode() == "test":
        null_part_id.build_test_tab(run, rows, [l for _, l in out], part_names, trace)
    elif test_tab.exists():
        test_tab.unlink()
    print("Writing results.xlsx ...", file=sys.stderr, flush=True)
    # Record any lines the final check repairs or flags before final_check.py overwrites agent3_results.txt in place.
    pre_flagged = final_check.flagged_photos(run / "agent3_results.txt", run / "agent2_results.md")
    (run / "final_check.json").write_text(json.dumps({
        "file_issues": pre_flagged is None,
        "flagged": sorted(pre_flagged or []),
    }))
    v = subprocess.run([sys.executable, str(c.ROOT / "run_steps/final_check.py"), str(run / "agent3_results.txt"),
                        str(run / "agent2_results.md")], capture_output=True, text=True)
    x = subprocess.run([sys.executable, str(c.ROOT / "run_steps/write_spreadsheet.py"), str(run / "agent3_results.txt"),
                        str(run / "results.xlsx")], capture_output=True, text=True)
    print(f"validator exit {v.returncode} | {(x.stdout or x.stderr).strip()[-120:]}")
    try:
        row_notes.write(run, rows, trace)
    except Exception as e:   # the notes are an extra: they never stop a run that has its spreadsheet
        print(f"Row notes not written: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
    if v.returncode == 2:   # rows flagged: the whole report, so the bot's BEAR-V01 can list every one
        print(v.stdout)
    elif v.returncode:      # the check itself broke
        print((v.stderr or v.stdout)[-1200:])
    return text


if __name__ == "__main__":
    try:
        print(main(sys.argv[1], sys.argv[2]))
    except Stop as e:
        stop_exit(e)
