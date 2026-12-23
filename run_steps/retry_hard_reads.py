"""The hard-read retry: another go at hard reads (etched/cast metal, faded labels) and guard weak matches.

Triggered only when the part's own number has no eBay listing at all (check_on_ebay.main_number_only).
1. Confusable-character variants of each possible number that wasn't read clearly (<= 2 swaps), e.g.
   0165-18 -> D165-1B (Bosch vacuum pump, IMG_3931), 9643895780 -> 9643695780 (IMG_3935).
2. Revision-suffix drop for suffixed formats (Ford 3M51-6030-BA -> 3M51-6030 family).
Every reading must pass a component gate before it can be used (it used
to be only rescued or weak ones): a better vision model looks at the photo and decides whether
the reading's listings sell that same kind of component. A number that merely exists on eBay is not enough (a misread 0165-18
matched a gold watch before the category filter).
"""
import itertools, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import ebay_and_ai as c
import check_on_ebay

STRONG = 3   # a number with fewer listings than this is weak: the search by photo is asked too
MAX_VARIANTS = 60
CONF = {"0": "OD8", "O": "0D", "D": "0O", "Q": "0O", "8": "B36", "B": "8", "3": "8",
        "6": "85G", "5": "6S", "S": "5", "G": "6C", "C": "G", "1": "I7L", "I": "1", "7": "1",
        "L": "1", "2": "Z", "Z": "2", "U": "V0", "V": "U"}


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
    """The numbers to try: look-alikes of each number the photo read wasn't sure of, never of one it read clearly, and
    any number without its revision letters."""
    cands = [x for x in check_on_ebay.own_numbers(s1) if len(c.norm(x["text"])) >= 6]
    out = []
    for x in cands:
        for t in [x["text"]] + list(x.get("alt_readings") or []):
            if check_on_ebay.is_brand(t):
                continue
            base = suffix_base(t)
            if base:
                out.append((base, {**x, "rescue": "suffix-family", "read_as": t}))
            for v in [] if check_on_ebay.read_clearly(x) else variants(t)[:MAX_VARIANTS]:
                out.append((v, {**x, "rescue": "confusable", "read_as": t}))
    seen, res = set(), []
    for t, cand in out:
        if c.norm(t) not in seen:
            seen.add(c.norm(t))
            res.append((t, cand))
    return res[:120]   # hard cap on eBay calls per photo (free tier 5,000/day)


RESCUE_WORKERS = 16   # look-alike eBay searches at once per hard-read part (candidate order kept)


def rescue(s1, make, errors=None):
    """Rescued readings that eBay lists, checked in parallel (keeping candidate order). An eBay
    search that failed (after its retries) is added to `errors` instead of being taken as
    "no listing", so the row can say eBay was unavailable. The number without its revision letters is still
    the part's own: look-alikes are left out when eBay lists it, or when its search failed."""
    cands = rescue_candidates(s1)
    results = c.all_at_once(lambda tc: check_on_ebay.ebay_for(tc[0], quick=True), cands, workers=RESCUE_WORKERS)
    found, own = [], False
    for (t, cand), (items, err) in zip(cands, results):
        own = own or cand["rescue"] == "suffix-family" and bool(items or err)
        if err and errors is not None:
            errors.append(f"{t}: {err}")
        if items:
            found.append({"text": t, "cand": cand, "listings": items,
                          "make_hits": sum(1 for it in items if make.upper() in (it.get("title") or "").upper())})
    return [v for v in found if v["cand"]["rescue"] == "suffix-family"] if own else found


GATE_MODEL = "tencent/hy4-flash"   # the component gate, on every number (default setup)
# Reasoning must be off: left on, HY4 Flash can spend its whole answer thinking and reply with nothing
# (docs/history/2026-12-09-openrouter-model-search.md).
GATE_REASONING = {"enabled": False}
GATE_ASKS = 2   # a reply that is not a clear YES or NO is asked again
# A clear answer is the word and nothing else, bold or with a full stop, or "The answer is YES". Anything
# longer may take the word back ("No, I can't see the photo"), so it is asked again.
GATE_ANSWER = re.compile(r"(?:(?:the |my )?answer(?: is)?:? *)?(yes|no)", re.I)


def gate_question(reading):
    titles = [(it.get("title") or "")[:100] for it in reading["listings"][:10]]
    return ("A vision model read a part number off this photo and eBay listings with that number are below. "
            "Look at the PHOTO. Is the part in the photo the same kind of component these listings sell? "
            "Judge by the physical part (shape, connector, ports, mounting), not by the number.",
            "\n".join(titles))


def gate_answer(reply):
    """True for a clear YES, False for a clear NO, None for anything else."""
    m = GATE_ANSWER.fullmatch(re.sub(r"[*_`\"']", "", reply).strip().rstrip(".!").strip())
    return m.group(1).lower() == "yes" if m else None


def visual_gate(photo_path, reading):
    """Photo + the reading's eBay titles -> does the photo show that kind of component? Runs on every
    number before it is used (HY4 Flash YES/NO, about 0.007p). No clear answer
    raises, so the part's row says Model Unavailable instead of the number being turned down."""
    instructions, titles = gate_question(reading)
    messages = [{"role": "user", "content": [
        {"type": "text", "text": instructions + " Reply with exactly one word: YES or NO.\nListings:\n" + titles},
        {"type": "image_url", "image_url": {"url": c.img_data_uri(photo_path, 1600)}}]}]
    for _ in range(GATE_ASKS):
        out, _ = c.chat(GATE_MODEL, messages, max_tokens=1500, extra={"reasoning": GATE_REASONING},
                        tag="visual_gate")
        answer = gate_answer(out)
        if answer is not None:
            return answer
    raise RuntimeError(f"OpenRouter: the photo check gave no clear YES or NO: {c.short(out, 80)!r}")
