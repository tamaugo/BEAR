#!/usr/bin/env python3
"""Offline checks for the number family (run_steps/retry_hard_reads.py family(), used by run.py). No
network, no cost: eBay and the three checks are faked.

When no number read is strongly listed and every number BEAR tried failed, the read number's family is
searched on eBay: its other revisions (Hyundai i40 window motor 82450-3Z000 -> 82450-3Z010), the number
without its letter revision (VW/Audi, Mazda, Ford), and a Ford number read with extra characters in front
(NOAA6T-18C815-DG -> AA6T-18C815-DG). Checked:
  1. which number formats have a family, and how family numbers are found in listing titles;
  2. a family number goes through all three checks (part type, photo, Jev's listing check), and any one
     of them saying no keeps the part unpriced;
  3. the line shows the number read off the part, not the family number;
  4. the family is never searched when a number read is strongly listed, or when a number read priced;
  5. a family is priced only from its own version (Ford's first revision letter), one listing per seller
     and price, and not at all when its prices spread over 2x or its listings name both sides;
  6. the BEAR_NUMBER_FAMILY switch: trial (the default) leaves every line as if the family were off and
     puts its answer in the run notes and the 'Number family trial' tab; off never searches the family.

usage: python3 tests/test_number_family_offline.py
"""
import json, os, subprocess, sys, tempfile, zipfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="bear-family-test-"))
os.environ["BEAR_SPEND_LEDGER"] = str(TMP / "spend.jsonl")   # never the real cost log
sys.path.insert(0, str(ROOT / "run_steps"))
import ebay_and_ai as c  # noqa: E402
import retry_hard_reads as s2b  # noqa: E402
import run as R  # noqa: E402

V = "HYUNDAI I40 MK1 SEDAN 2015 1.7 DIESEL"
FAILS = []


def check(what, got, want):
    if got != want:
        FAILS.append(f"{what}: got {got!r}, want {want!r}")


def listing(title, i, price="25.00"):
    return {"itemId": f"v1|{i}|0", "legacyItemId": str(i), "title": title, "price": {"value": price},
            "condition": "Used", "itemWebUrl": f"https://www.ebay.co.uk/itm/{i}", "categoryId": "174117"}


# ---- 1. formats ----
check("Hyundai 5+5", s2b.family_of("82450-3Z000"), ("824503Z", "82450 3Z", r"\d{3}", "82450-3Z"))
check("Hyundai colour suffix ignored", s2b.family_of("82450-3Z000RY")[0], "824503Z")
check("all-digit 10 is not Hyundai (PSA)", s2b.family_of("9653249480"), None)
check("Honda 5-3-3", s2b.family_of("39960-STK-A01")[:2], ("39960STK", "39960 STK"))
check("VW letter revision", s2b.family_of("4F0 820 521 A"), ("4F0820521", "4F0 820 521", None, "4F0 820 521"))
check("VW written together", s2b.family_of("4F0953549D")[3], "4F0 953 549")
check("Mazda letter revision", s2b.family_of("KD45-675S0-M")[0], "KD45675S0")
check("plain number has no family", s2b.family_of("K5T55771"), None)
check("short base has no family", s2b.family_of("12 AB"), None)
check("Ford read with extra characters", s2b.FORD_LONG_PREFIX.fullmatch("NOAA6T-18C815-DG").group(1), "AA6T-18C815-DG")
check("normal Ford is not trimmed", s2b.FORD_LONG_PREFIX.fullmatch("AA6T-18C815-DG"), None)

items = [listing("HYUNDAI I40 WINDOW MOTOR 82450-3Z010 2015", 1), listing("i40 motor 824503Z010", 2),
         listing("HYUNDAI I40 MOTOR 82450 3Z020", 3), listing("ODD 82450-3Z0105 THING", 4),
         listing("SPORTAGE 82450-2Y000", 5)]
fam = s2b.family_numbers("824503Z", r"\d{3}", items)
check("family numbers found in titles", {k: len(v) for k, v in fam.items()}, {"010": 2, "020": 1})
fam = s2b.family_numbers("8A6117E847", None, [listing("8A61-17E847 THE REFLECTOR", 1), listing("OTHER", 2)])
check("letter revision: the stem and its listings", {k: len(v) for k, v in fam.items()}, {"": 1})

# A Honda family revision is as long as the one read: "32131-SWA-E00 2" is not a revision E00 (it priced
# a £692.99 loom).
stem, _, ending, _ = s2b.family_of("32131-SWA-E002")
fam = s2b.family_numbers(stem, ending, [listing("CR-V LOOM 32131-SWA-E010", 1), listing("Sub Cord 32131SWAE00", 2),
                                        listing("CRV 32131-SWA-E00 2 LOOM", 3)])
check("Honda: family revisions as long as the one read", sorted(fam), ["E010"])
# Letters that say where the part goes are not a revision: the rear right lock is not the front right one.
check("position letters are not a revision", s2b.family_of("SWA-E1 RH-RR"), None)
check("side letters are not a revision", s2b.family_of("KD53 T8314 RH"), None)

# ---- same version: Ford's first revision letter marks the version (A? left wiper motor, B? right) ----
wipers = [listing("FOCUS WIPER MOTOR LEFT BM51-17504-AJ", 1), listing("FOCUS WIPER MOTOR RIGHT BM51-17504-BJ", 2),
          listing("FOCUS WIPER MOTOR BM51-17504-BK DRIVER", 3), listing("FOCUS WIPER MOTOR BM5117504", 4)]
check("listing revision read off a title", [s2b.listing_revision("BM5117504", it) for it in wipers], ["AJ", "BJ", "BK", ""])
check("same version: only B? for a B? number read",
      [it["legacyItemId"] for it in s2b.same_version("BM51-17504-BH", wipers)], ["2", "3"])
check("same version: all when none shares the letter",
      len(s2b.same_version("BM51-17504-CA", wipers)), 4)
check("same version: a one-letter revision keeps all", len(s2b.same_version("4F0 820 521 A", wipers)), 4)
check("same version: digit revisions keep all", len(s2b.same_version("82450-3Z000", wipers)), 4)


# ---- family_pool: a family's listings are priced only when they agree ----
def sold(price, seller, title="I40 WINDOW MOTOR 82450-3Z010", i=None):
    it = listing(title, i if i is not None else hash((price, seller, title)) % 10**6, f"{price:.2f}")
    it["seller"] = {"username": seller}
    return (it, 0.9)


pool, why = s2b.family_pool([sold(25, "a"), sold(26, "b"), sold(24, "c"), sold(27, "d")])
check("family pool: listings that agree are priced", (len(pool), why), (4, None))
pool, why = s2b.family_pool([sold(89.99, "x", i=1), sold(89.99, "x", i=2), sold(89.99, "x", i=3), sold(24, "a")])
check("family pool: one seller's repeats count once", len(pool), 2)
pool, why = s2b.family_pool([sold(p, s) for p, s in [(20, "a"), (24, "b"), (25, "c"), (60, "d"), (89, "e"), (95, "f")]])
check("family pool: prices spread over 2x are refused", (why or "").startswith("prices spread"), True)
pool, why = s2b.family_pool([sold(25, s, t) for s, t in [("a", "MOTOR LEFT"), ("b", "MOTOR N/S"), ("c", "MOTOR RIGHT"),
                                                          ("d", "MOTOR O/S"), ("e", "MOTOR")]])
check("family pool: both sides in numbers are refused", (why or "").startswith("both sides"), True)
pool, why = s2b.family_pool([sold(25, s, t) for s, t in [("a", "MOTOR RIGHT"), ("b", "MOTOR O/S"), ("c", "MOTOR RIGHT"),
                                                          ("d", "MOTOR O/S"), ("e", "MOTOR LEFT")]])
check("family pool: one odd side is not refused", why, None)
check("title side", [s2b.title_side(t) for t in ["NSF WINDOW", "DRIVER SIDE", "LEFT OR RIGHT", "MOTOR"]], ["L", "R", "", ""])


# ---- 2-4. through run.py, with the family on ----
os.environ["BEAR_NUMBER_FAMILY"] = "on"
class Fake:
    """eBay and the three checks. listed: {query or number: titles}; the checks answer yes unless told."""

    def __init__(self, listed, type_ok=True, photo_ok=True, veto_all=False):
        self.listed, self.type_ok, self.photo_ok, self.veto_all = listed, type_ok, photo_ok, veto_all
        self.searches, self.checked = [], []

    def search_raw(self, q, *a, **k):
        self.searches.append(q)
        return [listing(t, i) for i, t in enumerate(self.listed.get(q, []))]

    def ebay_for(self, text, quick=False):
        self.searches.append(text)
        needle = c.norm(text)
        return [listing(t, i) for k, ts in self.listed.items() for i, t in enumerate(ts)
                if needle in c.norm(t)][:20], None

    def type_check(self, s1, listings, vehicle):
        self.checked.append(("type", listings[0]["title"]))
        return self.type_ok, {"ok": self.type_ok}

    def gate(self, photo, reading):
        self.checked.append(("photo", reading["text"]))
        return self.photo_ok

    def listing_match(self, s1, listings, vehicle):
        self.checked.append(("veto", len(listings)))
        return [(it, 0.0 if self.veto_all else 0.9) for it in listings]


def best_title_only(state, questions, tag="", assets=None):
    """Jev, for the listing title only: the three checks are faked above."""
    if tag != "best_title":
        raise AssertionError(f"unexpected Jev call {tag}")
    return {"answers": {"title": {"type": "choice", "choice": "T1", "confidence": 0.9}}}


def run(s1, fake):
    saved = (c.ebay_search_raw, R.s2.ebay_for, R.s3.type_check, R.s2b.visual_gate, R.s3.listing_match,
             R.possible_matches.corroborate, R.s3.choose_number, c.jev)
    c.ebay_search_raw, R.s2.ebay_for, c.jev = fake.search_raw, fake.ebay_for, best_title_only
    R.s3.type_check, R.s2b.visual_gate, R.s3.listing_match = fake.type_check, fake.gate, fake.listing_match
    R.possible_matches.corroborate = lambda *a, **k: ("none", None)
    R.s3.choose_number = lambda s1, live, vehicle: (live[0], {"method": "single"})
    try:
        return R.process_number("018.jpeg", s1, V, "HYUNDAI", TMP / "018.jpeg")
    finally:
        (c.ebay_search_raw, R.s2.ebay_for, R.s3.type_check, R.s2b.visual_gate, R.s3.listing_match,
         R.possible_matches.corroborate, R.s3.choose_number, c.jev) = saved


MOTOR = {"82450 3Z": ["HYUNDAI I40 FRONT LEFT WINDOW MOTOR 82450-3Z010"] * 3 + ["I40 WINDOW MOTOR 82450-3Z020"]}
S1 = {"part_description": "window regulator motor",
      "candidates": [{"text": "82450-3Z000", "role": "primary", "legibility": "clear"}]}

f = Fake(MOTOR)
line, tr = run(S1, f)
fields = [x.strip() for x in line.split("|")]
check("i40: priced from its family", fields[1] != "FAILED" and float(fields[4]) >= 19.99, True)
check("i40: the line shows the number read", fields[1], "82450-3Z000")
check("i40: the title is the family listing", "82450-3Z010" in fields[2], True)
check("i40: most listed family number tried first", tr["family"][0]["text"], "82450-3Z010")
check("i40: run notes say how", tr["choose"]["method"], "number-family")
check("i40: all three checks ran on the family number",
      [k for k, _ in f.checked], ["type", "photo", "veto"])
check("i40: the photo check saw the family number", ("photo", "82450-3Z010") in f.checked, True)

for what, fake in [("part-type check says no", Fake(MOTOR, type_ok=False)),
                   ("photo check says no", Fake(MOTOR, photo_ok=False)),
                   ("Jev's listing check vetoes all", Fake(MOTOR, veto_all=True))]:
    line, tr = run(S1, fake)
    check(f"i40, {what}: not priced", line, "018.jpeg | " + R.FAIL_NF)
    check(f"i40, {what}: both family numbers tried", len(tr["family"]), 2)

class Spread(Fake):
    """A family whose listings sell for very different money (other versions of the part)."""

    def search_raw(self, q, *a, **k):
        return [{**it, "price": {"value": f"{20 + 30 * it_i:.2f}"}, "seller": {"username": f"s{it_i}"}}
                for it_i, it in enumerate(super().search_raw(q))]

    def ebay_for(self, text, quick=False):
        items, err = super().ebay_for(text)
        return [{**it, "price": {"value": f"{20 + 30 * i:.2f}"}, "seller": {"username": f"s{i}"}}
                for i, it in enumerate(items)], err


line, tr = run(S1, Spread({"82450 3Z": ["HYUNDAI I40 FRONT LEFT WINDOW MOTOR 82450-3Z010"] * 6}))
check("family prices spread: not priced", line, "018.jpeg | " + R.FAIL_NF)
check("family prices spread: run notes say why", (tr.get("family_refused") or [{}])[0].get("why", "")[:13], "prices spread")

line, tr = run(S1, Fake({}))
check("no family listed: unpriced as before", line, "018.jpeg | " + R.FAIL_NF)
check("no family listed: run notes say none", tr["family"], [])

# Ford read with extra characters in front: the trimmed number first, and the line shows it.
radio = {"AA6T-18C815-DG": ["FORD FIESTA MK7 RADIO CD HEAD UNIT AA6T-18C815-DG"] * 2}
f = Fake(radio)
line, tr = run({"part_description": "radio head unit",
                "candidates": [{"text": "NOAA6T-18C815-DG", "role": "primary", "legibility": "clear"}]}, f)
check("Ford extra characters: priced", line.split(" | ")[1], "AA6T-18C815-DG")

# A number read strongly listed (here, one every check rejects): the family is never searched.
strong = {"82450-3Z000": ["HYUNDAI I40 FRONT LEFT WINDOW MOTOR 82450-3Z000"] * 5, **MOTOR}
f = Fake(strong, photo_ok=False)
line, tr = run(S1, f)
check("strong number rejected: no family search", "82450 3Z" in f.searches, False)
check("strong number rejected: no family in run notes", "family" in tr, False)

# A weakly listed number that prices: nothing changes and the family is never searched.
weak = {"82450-3Z000": ["HYUNDAI I40 FRONT LEFT WINDOW MOTOR 82450-3Z000"], **MOTOR}
f = Fake(weak)
line, tr = run(S1, f)
check("weak number priced: its own listing", "82450-3Z000" in line.split(" | ")[2], True)
check("weak number priced: no family search", "82450 3Z" in f.searches, False)

# ---- 6. the switch: trial and off ----
os.environ.pop("BEAR_NUMBER_FAMILY")
check("switch: trial by default", s2b.family_mode(), "trial")
os.environ["BEAR_NUMBER_FAMILY"] = "maybe"
check("switch: an unknown value means trial", s2b.family_mode(), "trial")
os.environ["BEAR_NUMBER_FAMILY"] = "trial"

f = Fake(MOTOR)
line, tr = run(S1, f)
check("trial: the line is as if the family were off", line, "018.jpeg | " + R.FAIL_NF)
check("trial: all three checks still ran on the family number", [k for k, _ in f.checked], ["type", "photo", "veto"])
ft = tr.get("family_trial") or {}
check("trial: run notes say what the family would have priced",
      (ft.get("outcome"), ft.get("number"), ft.get("read")), ("priced", "82450-3Z010", "82450-3Z000"))
check("trial: its price and link", (float(ft.get("price") or 0) >= 19.99, ft.get("url", "").startswith("https://")), (True, True))
check("trial: the main run notes keep no family pick", ("choose" in tr, "pick" in tr), (False, False))

line, tr = run(S1, Fake(MOTOR, photo_ok=False))
ft = tr.get("family_trial") or {}
check("trial, photo check says no: not priced, and why",
      (line, ft.get("outcome"), "photo check said no" in ft.get("why", "")), ("018.jpeg | " + R.FAIL_NF, "not priced", True))

line, tr = run(S1, Fake({}))
check("trial, no family listed: nothing in the run notes", "family_trial" in tr, False)

os.environ["BEAR_NUMBER_FAMILY"] = "off"
f = Fake(MOTOR)
line, tr = run(S1, f)
check("off: unpriced as before", line, "018.jpeg | " + R.FAIL_NF)
check("off: the family is never searched", ("82450 3Z" in f.searches, "family" in tr), (False, False))

# The 'Number family trial' tab: the family's answer beside the main tab's, for each part it reached.
os.environ["BEAR_NUMBER_FAMILY"] = "trial"
run_dir = TMP / "trial-run"
run_dir.mkdir()
trace = {
    "018.jpeg": {"family_trial": {"read": "82450-3Z000", "tried": ["82450-3Z010"], "outcome": "priced",
                                  "number": "82450-3Z010", "title": "I40 WINDOW MOTOR 82450-3Z010",
                                  "price": "24.99", "url": "https://www.ebay.co.uk/itm/1"}},
    "019.jpeg": {"family_trial": {"read": "95400-3Z422", "tried": ["95400-3Z438"], "outcome": "not priced",
                                  "why": "95400-3Z438: photo check said no"}},
    "020.jpeg": {"s1": {}},
}
a2 = [["018.jpeg", "FAILED", "Agent 2", "No eBay Listing Found"], ["019.jpeg", "FAILED", "Agent 2", "No eBay Listing Found"],
      ["020.jpeg", "", "x", "1", "19.99", "https://www.ebay.co.uk/itm/2"]]
a3 = [f"{V} - Window Motor | 29.99 | 174117 | https://www.ebay.co.uk/itm/3 | 018.jpeg"]
rows = s2b.build_trial_tab(run_dir, V, a2, a3, trace)
check("trial tab: one row per part the family reached", [r["photo"] for r in rows], ["018.jpeg", "019.jpeg"])
check("trial tab: today's answer beside the family's",
      (rows[0]["today_answer"], rows[0]["today_price"], rows[0]["family_answer"], rows[0]["family_price"]),
      ("Window Motor", "29.99", "I40 WINDOW MOTOR 82450-3Z010", "24.99"))
check("trial tab: a family not priced says why",
      (rows[1]["today_answer"], rows[1]["family_answer"]),
      ("FAILED: No eBay Listing Found", "not priced: 95400-3Z438: photo check said no"))
(run_dir / "agent3_results.txt").write_text("\n".join(a3) + "\n")
subprocess.run([sys.executable, str(ROOT / "run_steps/write_spreadsheet.py"), str(run_dir / "agent3_results.txt"),
                str(run_dir / "results.xlsx")], check=True, capture_output=True)
with zipfile.ZipFile(run_dir / "results.xlsx") as z:
    book = z.read("xl/workbook.xml").decode()
    tab = z.read("xl/worksheets/sheet2.xml").decode()
check("trial tab: in the workbook after Parts", ("Number family trial" in book, "82450-3Z010" in tab), (True, True))
(run_dir / "null_part_id_test.json").write_text(json.dumps({"rows": [{"photo": "020.jpeg", "today_answer": "x"}]}))
subprocess.run([sys.executable, str(ROOT / "run_steps/write_spreadsheet.py"), str(run_dir / "agent3_results.txt"),
                str(run_dir / "results.xlsx")], check=True, capture_output=True)
with zipfile.ZipFile(run_dir / "results.xlsx") as z:
    book, names = z.read("xl/workbook.xml").decode(), z.namelist()
    tab3 = z.read("xl/worksheets/sheet3.xml").decode()
order = [book.index(t) for t in ('name="Parts"', 'name="Null part ID test"', 'name="Number family trial"')]
check("both side-by-side tabs: Parts, Null part ID test, Number family trial", order == sorted(order), True)
check("both side-by-side tabs: the trial is the third sheet", ("82450-3Z010" in tab3, "xl/worksheets/_rels/sheet3.xml.rels" in names),
      (True, True))
check("trial tab: no part reached, no file", (s2b.build_trial_tab(run_dir, V, a2, a3, {"020.jpeg": {}}),
                                               (run_dir / s2b.TRIAL_FILE).exists()), ([], False))

if FAILS:
    print("\n".join(FAILS))
    print(f"{len(FAILS)} failed")
    sys.exit(1)
print("number family: all checks passed")
