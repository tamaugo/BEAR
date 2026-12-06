"""The hard-read retry: another go at hard reads (etched/cast metal, faded labels) and guard weak matches.

Triggered only when no directly-read number has a strong eBay presence (>= STRONG listings).
1. Confusable-character variants of each directly-read possible (<= 2 swaps), e.g.
   0165-18 -> D165-1B (Bosch vacuum pump, IMG_3931), 9643895780 -> 9643695780 (IMG_3935).
2. Revision-suffix drop for suffixed formats (Ford 3M51-6030-BA -> 3M51-6030 family).
Every reading must pass a component gate before it can be used (owner, 28 Nov 2026; it used
to be only rescued or weak ones): a better vision model looks at the photo and decides whether
the reading's listings sell that same kind of component. A number that merely exists on eBay is not enough (a misread 0165-18
matched a gold watch before the category filter).
"""
import itertools, json, os, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import ebay_and_ai as c
import check_on_ebay as s2
import pick_and_price as s3

STRONG = 3
MAX_VARIANTS = 60
CONF = {"0": "OD8", "O": "0D", "D": "0O", "Q": "0O", "8": "B36", "B": "8", "3": "8",
        "6": "85G", "5": "6S", "S": "5", "G": "6C", "C": "G", "1": "I7L", "I": "1", "7": "1",
        "L": "1", "2": "Z", "Z": "2", "U": "V0", "V": "U"}
DESC_MODEL = "google/gemini-3.5-flash"


def variants(text):
    chars = list(text)
    pos = [i for i, ch in enumerate(chars) if ch.upper() in CONF]
    out = []
    for k in (1, 2):
        for combo in itertools.combinations(pos, k):
            for subs in itertools.product(*[CONF[chars[i].upper()] for i in combo]):
                v = chars[:]
                for i, ch in zip(combo, subs):
                    v[i] = ch
                out.append("".join(v))
    return list(dict.fromkeys(out))


def suffix_base(text):
    m = re.fullmatch(r"([A-Z0-9]{3,5}[- ][A-Z0-9]{3,6})[- ]([A-Z]{1,2})", text.strip().upper())
    return m.group(1) if m else None


def rescue_candidates(s1):
    cands = [x for x in (s1.get("candidates") or []) if x.get("role") in ("primary", "unclear")
             and len(c.norm(x.get("text") or "")) >= 6 and not s2.is_brand(x.get("text"))]
    out = []
    for x in cands:
        for t in [x["text"]] + list(x.get("alt_readings") or []):
            if s2.is_brand(t):
                continue
            base = suffix_base(t)
            if base:
                out.append((base, {**x, "rescue": "suffix-family", "read_as": t}))
            for v in variants(t)[:MAX_VARIANTS]:
                out.append((v, {**x, "rescue": "confusable", "read_as": t}))
    seen, res = set(), []
    for t, cand in out:
        if c.norm(t) not in seen:
            seen.add(c.norm(t))
            res.append((t, cand))
    return res[:120]   # hard cap on eBay calls per photo (free tier 5,000/day)


def rescue(s1, make, errors=None):
    """Rescued readings that eBay lists. An eBay search that failed (after its retries) is added
    to `errors` instead of being taken as "no listing", so the row can say eBay was unavailable."""
    found = []
    for t, cand in rescue_candidates(s1):
        items, err = s2.ebay_for(t, quick=True)
        if err and errors is not None:
            errors.append(f"{t}: {err}")
        if items:
            found.append({"text": t, "cand": cand, "listings": items,
                          "make_hits": sum(1 for it in items if make.upper() in (it.get("title") or "").upper())})
    return found


GATE_MODEL = "google/gemini-3.5-flash"   # the component gate, on every number (default setup)


def gate_question(reading):
    titles = [(it.get("title") or "")[:100] for it in reading["listings"][:10]]
    return ("A vision model read a part number off this photo and eBay listings with that number are below. "
            "Look at the PHOTO. Is the part in the photo the same kind of component these listings sell? "
            "Judge by the physical part (shape, connector, ports, mounting), not by the number.",
            "\n".join(titles))


def visual_gate(photo_path, reading):
    """Photo + the reading's eBay titles -> does the photo show that kind of component?
    Runs on every number before it is used (gemini-3.5-flash YES/NO, about 0.28p)."""
    return visual_gate_chat(photo_path, reading)


def visual_gate_chat(photo_path, reading):
    """The gate: gemini-3.5-flash answers YES/NO after seeing the photo and the listings."""
    instructions, titles = gate_question(reading)
    out, _ = c.chat(GATE_MODEL, [{"role": "user", "content": [
        {"type": "text", "text": instructions + " Reply with exactly one word: YES or NO.\nListings:\n" + titles},
        {"type": "image_url", "image_url": {"url": c.img_data_uri(photo_path, 1600)}}]}],
        max_tokens=1500, extra={"reasoning": {"effort": "low", "exclude": True}}, tag="visual_gate")
    return out.strip().upper().startswith("YES")


# The number family: the last try for a part whose own numbers all failed (none on eBay, or every
# one rejected by the checks), and only when no number read is strongly listed. A maker's number says
# which characters are its revision, and a later revision of the same part is often the one sellers
# list: Hyundai i40 window motor 82450-3Z000 has no UK listing, 82450-3Z010 (same motor, later
# revision) has dozens. eBay searches cost nothing, so the family is searched; every family number
# still goes through every check before it is used.
REV_5_5 = re.compile(r"(\d{5})([0-9A-Z]{2})(\d{3})")         # Hyundai/Kia/Toyota: part, car code, revision
REV_HONDA = re.compile(r"(\d{5})([A-Z]{3})([A-Z0-9]{3,4})")  # Honda 39960-STK-A01: part, car code, revision
REV_VW = re.compile(r"(\d[A-Z0-9]{2}\d{6})([A-Z]{1,3})")      # VW/Audi written together: 4F0953549D
REV_LETTERS = re.compile(r"(.*\d.*?)[- .]+([A-Z]{1,3})")     # VW/Audi 4F0 907 279 A, Mazda KD45-675S0-M
# A Ford number has a 4-character prefix. One read with 5 or 6 has picked up something printed in
# front of it: NOAA6T-18C815-DG is the Fiesta radio AA6T-18C815-DG.
FORD_LONG_PREFIX = re.compile(r"[A-Z0-9]{1,2}([A-Z0-9]{4}[- ][A-Z0-9]{4,6}[- ][A-Z]{1,3})")
FAMILY_MAX = 2        # family numbers checked per photo, most listed first
FAMILY_MODES = ("off", "trial", "on")
TRIAL_FILE = "number_family_trial.json"   # the run's 'Number family trial' tab rows
# Letters at the end that say where the part goes, not its revision: Honda's SWA-E1 RH-RR is the rear right
# lock, and dropping RR found the front right one at twice the price.
POSITIONS = {"L", "R", "LH", "RH", "FL", "FR", "RL", "RR", "LF", "RF", "LR", "NS", "OS", "NSF", "NSR", "OSF", "OSR"}


def family_of(text):
    """(stem, eBay search, how a family number ends, how it starts when written out) for a number whose
    format says which characters are its revision, else None. The stem is the number without its
    revision, normalised. A revision of letters has no fixed ending (None): titles put words straight
    after it ("8A61-17E847 THE"), so that family is the stem itself, as with Ford's suffix-family."""
    raw = (text or "").strip().upper()
    n = c.norm(raw)
    m = s2.HY_SUFFIX.match(n)     # a Hyundai colour suffix (82450-3Z000RY) is not part of the family
    if m and REV_5_5.fullmatch(m.group(1)):
        n = m.group(1)
    m = REV_5_5.fullmatch(n)
    if m and not m.group(2).isdigit():   # all digits is another maker's number (PSA 9653249480, Denso)
        return m.group(1) + m.group(2), f"{m.group(1)} {m.group(2)}", r"\d{3}", f"{m.group(1)}-{m.group(2)}"
    m = REV_HONDA.fullmatch(n)
    if m:   # a family revision as long as the one read: "32131-SWA-E00 2" in a title is not revision E00
        return (m.group(1) + m.group(2), f"{m.group(1)} {m.group(2)}", f"[A-Z0-9]{{{len(m.group(3))}}}",
                f"{m.group(1)}-{m.group(2)}-")
    m = REV_VW.fullmatch(n)
    if m:
        spaced = f"{m.group(1)[:3]} {m.group(1)[3:6]} {m.group(1)[6:]}"
        return m.group(1), spaced, None, spaced
    m = REV_LETTERS.fullmatch(raw)
    if m and len(c.norm(m.group(1))) >= 7 and m.group(2) not in POSITIONS:
        return c.norm(m.group(1)), m.group(1).strip(), None, m.group(1).strip()
    return None


def family_numbers(stem, ending, items):
    """{revision: listings} in eBay results, for the numbers that start with the stem and end with a
    revision (with no fixed ending, revision "": every listing that carries the stem)."""
    if ending is None:
        hits = [it for it in items if stem in c.norm(c.match_text(it))]
        return {"": hits} if hits else {}
    pat = re.compile("(?<![A-Z0-9])" + "[-. ]?".join(map(re.escape, stem)) + "[-. ]?(" + ending + ")(?![A-Z0-9])")
    found = {}
    for it in items:
        for m in pat.finditer(c.match_text(it).upper()):
            found.setdefault(m.group(1), {})[it.get("legacyItemId") or it.get("itemId")] = it
    return {k: list(v.values()) for k, v in found.items()}


def family(s1, tried, errors=None):
    """The family numbers eBay lists for the photo's primary and unclear readings, as readings for the
    checks: most listed first, at most FAMILY_MAX, none already tried. `read_as` on each is the number
    its line shows: the number read (or, for a Ford number read with extra characters in front, that
    number without them)."""
    out, tried = [], {c.norm(t) for t in tried}

    def add(num, n_listings, cand, shown, rank=1):
        if n_listings and c.norm(num) not in tried:
            tried.add(c.norm(num))
            out.append((rank, -n_listings, num, {**cand, "rescue": "number-family", "read_as": shown}))

    def search(q):
        try:
            return c.ebay_search_raw(q)
        except Exception as e:
            if errors is not None:
                errors.append(f"{q}: {type(e).__name__}")
            return []
    for x in s1.get("candidates") or []:
        if x.get("role") not in ("primary", "unclear"):
            continue
        for t in [x.get("text")] + list(x.get("alt_readings") or []):
            if not t or s2.is_brand(t):
                continue
            shown = t
            m = FORD_LONG_PREFIX.fullmatch(t.strip().upper())
            if m:
                shown = m.group(1)
                add(shown, sum(c.norm(shown) in c.norm(c.match_text(it)) for it in search(shown)), x, shown, rank=0)
            fam = family_of(shown)
            if not fam:
                continue
            stem, query, ending, prefix = fam
            for rev, listings in family_numbers(stem, ending, search(query)).items():
                add(prefix + rev, len(listings), x, shown)
    res = []
    for _, _, num, cand in sorted(out, key=lambda o: o[:2])[:FAMILY_MAX]:   # the number read without its extra characters first
        items, err = s2.ebay_for(num)
        if err and errors is not None:
            errors.append(f"{num}: {err}")
        items = same_version(cand["read_as"], items or [])
        if items:
            res.append({"text": num, "cand": cand, "listings": items, "make_hits": 0})
    return res


def read_revision(read):
    """(stem, revision) of a number read: ("BM5117504", "BH") for BM51-17504-BH; None without a family."""
    fam = family_of(read)
    if not fam:
        return None
    n = c.norm(read)
    m = s2.HY_SUFFIX.match(n)
    if m and REV_5_5.fullmatch(m.group(1)):
        n = m.group(1)
    return fam[0], n[len(fam[0]):] if n.startswith(fam[0]) else ""


def listing_revision(stem, item):
    """The revision written after the stem in a listing: "AJ" in "WIPER MOTOR BM51-17504-AJ", "" when the
    listing gives none, None when the stem isn't in it."""
    pat = "(?<![A-Z0-9])" + "[-. ]?".join(map(re.escape, stem)) + r"[-. ]?([A-Z0-9]{1,4})?(?![A-Z0-9])"
    m = re.search(pat, c.match_text(item).upper())
    return (m.group(1) or "") if m else None


def same_version(read, items):
    """A family's listings of the read number's own version. In a revision of two or more characters that
    starts with a letter (Ford BH, Honda E002), the first letter marks the version and the rest the update:
    Focus wiper motors BM51-17504-A? are the left one and -B? the right, Fiesta belts 8V51-A611B68-A? are
    rear right and -BL rear centre. So only listings whose revision starts with the same letter are kept,
    unless none does. In the saved runs this cut listings naming the other side from 30% to 4%."""
    rr = read_revision(read)
    if not rr or len(rr[1]) < 2 or not rr[1][0].isalpha():
        return items
    stem, rev = rr
    same = [it for it in items if (listing_revision(stem, it) or "")[:1] == rev[0]]
    return same or items


FAMILY_SPREAD = 2.0   # family listings whose prices spread wider than this mix different versions of the part
LEFT = re.compile(r"\b(LH|LEFT|L/H|N/?S|NSF|NSR|NEAR ?SIDE|PASSENGER)\b")
RIGHT = re.compile(r"\b(RH|RIGHT|R/H|O/?S|OSF|OSR|OFF ?SIDE|DRIVER)\b")


def title_side(title):
    """"L" or "R" when a listing title names one side only, else ""."""
    t = (title or "").upper()
    left, right = bool(LEFT.search(t)), bool(RIGHT.search(t))
    return "L" if left and not right else "R" if right and not left else ""


def family_pool(scored):
    """Jev's scored listings for a family number, made fit to price, and why not (None when they are).
    The family's listings sell other versions of the part, so:
      one listing per seller and price: a seller listing the same £89.99 cluster under three car models is
        one price, not three votes (in the saved runs, one seller's repeats priced a £19.99 cluster at £89.99);
      no price when the kept listings' prices spread more than FAMILY_SPREAD (top quarter against bottom
        quarter): the family mixes versions that sell for different money (petrol and diesel clusters);
      no price when they name both sides in numbers: the family mixes left and right parts."""
    seen, pool = set(), []
    for it, p in scored:
        key = ((it.get("seller") or {}).get("username") or it.get("itemId"), str((it.get("price") or {}).get("value")))
        if key not in seen:
            seen.add(key)
            pool.append((it, p))
    kept = [it for it, p in pool if p >= s3.EXCLUDE_BELOW]
    used = [it for it in kept if s3.is_used(it)] or kept
    prices = sorted(float(it["price"]["value"]) for it in used)
    if len(prices) >= 4 and prices[3 * len(prices) // 4] > FAMILY_SPREAD * max(1.0, prices[len(prices) // 4]):
        return pool, f"prices spread {prices[len(prices) // 4]:.2f}-{prices[3 * len(prices) // 4]:.2f}"
    sides = [title_side(it.get("title")) for it in used]
    few = min(sides.count("L"), sides.count("R"))
    if few >= 2 and few >= 0.25 * (sides.count("L") + sides.count("R")):
        return pool, f"both sides ({sides.count('L')} left, {sides.count('R')} right)"
    return pool, None


def family_mode():
    """BEAR_NUMBER_FAMILY: 'trial' (default), 'on' or 'off'. trial runs the number family on every part it
    reaches and writes what it would have priced to the 'Number family trial' tab, leaving the main tab as
    if it were off; on prices the main tab from it; off skips it. An unknown value warns and uses 'trial'."""
    raw = (os.environ.get("BEAR_NUMBER_FAMILY") or "trial").strip().lower()
    if raw in FAMILY_MODES:
        return raw
    print(f"BEAR_NUMBER_FAMILY {raw!r} is not one of {', '.join(FAMILY_MODES)}: using 'trial'", file=sys.stderr, flush=True)
    return "trial"


def trial_answer(fam, got, tr):
    """What the number family would have put on the line, for the run notes ('family_trial'): its number and
    listing when a family number passed every check, else which check stopped it."""
    out = {"read": fam[0]["cand"].get("read_as"), "tried": [v["text"] for v in fam]}
    if got:
        v, item, pinfo = got
        s = c.summarize(item)
        out.update(outcome="priced", number=v["text"], title=s["title"] or "", price=f"{pinfo['sell_price']:.2f}",
                   url=s["url"] or "")
        return out
    why = []
    for t in tr.get("type_check") or []:
        if not t.get("ok", True):
            why.append(f"{t.get('text')}: not the same kind of part")
    for text, ok in (tr.get("gate") or {}).get("tried") or []:
        if not ok:
            why.append(f"{text}: photo check said no")
    for r in tr.get("family_refused") or []:
        why.append(f"{r['text']}: {r['why']}")
    for text in tr.get("veto_all") or []:
        why.append(f"{text}: Jev turned down every listing")
    out.update(outcome="not priced", why="; ".join(why) or "no listing passed the checks")
    return out


def build_trial_tab(run_dir, vehicle, a2_rows, a3_lines, trace):
    """Write number_family_trial.json: one row per part whose number family found listings in trial mode,
    the family's answer beside what the main tab says for that part. No such part, no file and no tab."""
    import build_lines
    run = Path(run_dir)
    a2_by_img = {f[0]: f for f in a2_rows if f}
    a3_by_img = {}
    for line in a3_lines:
        f = [x.strip() for x in line.split("|")]
        if len(f) == 5:
            a3_by_img[f[4]] = f
    rows = []
    for img in sorted((i for i, e in (trace or {}).items() if isinstance(e, dict) and e.get("family_trial")),
                      key=build_lines.image_no):
        ft, a2, a3 = trace[img]["family_trial"], a2_by_img.get(img), a3_by_img.get(img)
        if a3:
            prefix = f"{vehicle} - "
            today = a3[0][len(prefix):] if a3[0].startswith(prefix) else a3[0]
            today_price, today_link = a3[1], a3[3]
        else:
            today = f"FAILED: {a2[3]}" if a2 and len(a2) > 3 else "FAILED"
            today_price = today_link = ""
        priced = ft.get("outcome") == "priced"
        rows.append({
            "photo": img,
            "number_read": ft.get("read") or "",
            "today_answer": today,
            "today_price": today_price,
            "today_link": today_link,
            "family_number": ft.get("number") or ", ".join(ft.get("tried") or []),
            "family_answer": ft.get("title") if priced else f"not priced: {ft.get('why')}",
            "family_price": ft.get("price") if priced else "",
            "family_link": ft.get("url") if priced else "",
        })
    if rows:
        (run / TRIAL_FILE).write_text(json.dumps({"rows": rows}, indent=1))
    else:   # nothing for the family in this folder: no empty tab
        (run / TRIAL_FILE).unlink(missing_ok=True)
    return rows
