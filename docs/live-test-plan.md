# Live test plan: getting BEAR back to 98% accuracy

A step-by-step plan to rebuild trust in BEAR from the ground up: a human-verified live test set, a back-to-basics review of [GLOSSARY.md](../GLOSSARY.md) and every `/run` step, head-to-head live scoring before any change goes live, and a clean path from today's ~40–55% back to **98% accuracy** (within the **6p a part** budget).

Any agent picking up this work should read this file together with [AGENTS.md](../AGENTS.md), [GLOSSARY.md](../GLOSSARY.md) and [docs/how-bear-works.md](how-bear-works.md).

---

## Why we are doing this

1. **Offline tests are not enough.** `tests/run_all.py` uses made-up data with no real photos and no live eBay listings. It checks that code runs, not that BEAR gets real car parts right.
2. **Live accuracy dropped and confidence broke.** Recent live folders landed around 40–55% right — far below the 98% goal — after a run of fast changes (title layouts, null part ID on by default, rotated re-reads, parallel eBay searches, row notes, side-code removal) went live without a whole-folder live test gate.
3. **Every answer in the test set must be 100% human-checked.** No AI guesses in the answer key. If the owner cannot trust the answer key, no score built on it can be trusted.
4. **Back to basics.** Slow down, freeze new features, review every `/run` step in plain English, and prove one clean change at a time.

---

## How many parts we need (and why)

Starting point: **77 boss-checked parts** (valid to test against right now).

77 parts is enough to start measuring today, but **not enough to trust a 98% target**:
- On 77 parts, **1 wrong part is 1.3%**, so a 97% score could easily be 91% in real life.
- Rare problem cases (cast-metal numbers, two-line labels, painted exterior panels, tricky switches, null parts) only have a handful of examples each — too few to tell if a fix really worked or just got lucky.
- If you keep fixing BEAR against the exact same parts, you can accidentally tune BEAR to pass those specific photos instead of real new folders.

### Target test set size: **300–400 human-verified parts total**, split into two sets

| Set | Target size | Cars | How it is used |
|---|---|---|---|
| **Working test set** | **200–250 parts** (starting with the 77 already checked, then adding 125–175 more) | At least **5–6 different cars/makes** | Run **head-to-head** on every accuracy change (`discord-bear` vs branch on the same day). 1 part = ~0.5%. Costs roughly £1–£2 per head-to-head run. |
| **Held-out exam set** | **100–150 parts** | **2–3 completely different cars** not in the working set | **Never looked at while writing fixes.** Only run at milestones (when the working set hits 95%+ and 98%) to prove BEAR truly gets 98% on brand-new cars and parts. |

### Target mix across the working set

Do not fill the set with only easy sticker photos. Aim for a realistic mix:
- **~45–50% clear printed or sticker part numbers** (the bread-and-butter parts that must be near 100%)
- **~25–30% hard reads** (cast metal, faded labels, upside-down/sideways photos, two-line labels, look-alike letter traps like `0/O`, `1/I`, `8/B`, short fragments)
- **~20–25% null parts** (parts with no usable part number on them at all)
- **All 4 kinds of part represented:** Engine, Suspension, Interior, Exterior (including painted panels with colour codes and long car strings that test the 80-character title limit)

---

## What every test case holds & what gets scored

Every part in the answer key is confirmed by a person (the owner or boss), never filled in by AI.

### Fields per part

| Field | What it holds |
|---|---|
| `photo` | Exact part photo file name (and photo hash so two folders with `IMG_0001.JPG` never collide) |
| `car` | The car string exactly as typed for the folder (make first) |
| `part_number` | The right part number(s) printed on the part, comma-separated if more than one is valid, or `none` for a null part |
| `part_name` | Plain-English name of what the part is (e.g. `interior door handle`, `headlight switch`) |
| `price` | The right UK eBay price checked by hand (e.g. `24.99`) |
| `kind_of_part` | `engine`, `suspension`, `interior`, or `exterior` (to check title layouts) |
| `right_listings` | Optional eBay item numbers known to be right (when checked by hand) |
| `right_words` / `wrong_words` | Words a right eBay listing title must have / must not have (same rule as [docs/null-part-answer-key.md](null-part-answer-key.md)) |
| `null_part` | `yes` or `no` |
| `set` | `working` or `exam` (never mix the held-out exam set into day-to-day tuning) |
| `confirmed` | `yes` only after a person has checked the row |

### What the scorer checks on every run

A finished row is **fully right** only when all four listing checks pass:
1. **Priced:** BEAR produced a priced line (a FAILED row or orange look-alike fallback is **not priced**; it is counted separately as *missing/fallback* so we track both accuracy of filled lines and overall coverage).
2. **Right part:** The chosen eBay listing and part name match the actual part in the photo for the same car model (not a different part, not a pair/set/bigger assembly).
3. **Right part number:** Matches the confirmed number on the part (colour suffix like `ED` allowed when valid; look-alike swaps, truncated fragments, missing numbers or extra numbers on a `none` part all fail).
4. **Clean title & layout:** Right title layout for the `kind_of_part`, within 80 characters, no junk words (e.g. no leftover `ENGINE CODE` / `COLOR CODE` labels, no notes stuffed into row cells).
5. **Cost & time (reported alongside accuracy):** Average cost per part (must stay within the **6p a part** budget) and total run time.

---

## Step-by-step plan of attack

Work through these steps **in order**. Do not jump ahead to new features or merge parked pull requests until the earlier steps are done.

### Step 0: Freeze `discord-bear` (clear the deck)

- **No feature, speed-up or accuracy merges to `discord-bear`** until the live test system is running and proves each change.
- Only test tools, answer keys, and docs may be merged during Steps 1–3.
- Keep the 11 open pull requests parked for now:
  - **Testing foundation (review first in Step 3):** `#200` (whole-folder scorer)
  - **Accuracy / naming PRs (hold until Step 4):** `#195`, `#197`, `#198`, `#201`, `#202`, `#204`
  - **Non-accuracy work (hold until Step 5):** `#181` (speed up runs), `#175` (Google Drive watcher), `#168` (one setting reader), `#163` (call log check)

### Step 1: Build the local hand-review tool & grow the test set

Build a fast **local review app** so the owner can upload folders of part photos themselves and verify parts by hand in short, low-pressure sessions with **zero BEAR/AI guesses touching the answers**:

- **Folder upload:** Owner picks or drags in a folder of part photos themselves and enters the car info once for the folder.
- **Three-pane layout (no alt-tabbing):**
  1. **Left pane — Image viewer + OCR helper:**
     - Large part photo with one-key **Rotate** (`R`) and **Zoom/Pan** so small or cast numbers are easy to read.
     - **Built-in OCR helper** (local OCR such as Apple Vision on Mac or Tesseract — or drag a selection over the label to read just that part number) that shows the detected text with 1-click copy into the part number field. Never auto-saves unchecked text, so the answer key stays 100% human-verified.
  2. **Middle pane — Clean entry form (never pre-filled with BEAR's guesses):**
     - **Car info** (pre-filled for the folder, editable)
     - **Part number(s)** — type it, copy from OCR, or press one key (`N`) for **No number / null part**
     - **Part name** — plain English with autocomplete from names already typed in this session (so repeat relays/switches/handles take 1 second)
     - **Price** — the checked UK eBay price
     - **Kind of part** — 1-key tap (`1` Engine, `2` Suspension, `3` Interior, `4` Exterior)
     - **Skip / unusable photo** (`S`) — marks blurry or non-part photos out of the test set
  3. **Right pane — Built-in eBay UK panel (no alt-tabbing):**
     - eBay UK (`ebay.co.uk`) blocks being embedded inside a normal browser `<iframe>`, so build this as either:
       - a **desktop split-window app** (e.g. `pywebview` / Electron) with a real embedded `ebay.co.uk` browser pane right next to the form that auto-searches `<car> <part number or name>`, **or**
       - a **live eBay UK results pane** inside the page (using eBay UK search) showing listing photos, titles and prices with 1-click fill for price + listing link.
     - Confirm which style the owner prefers before coding Step 1 (recommended: desktop split-window with real `ebay.co.uk` embedded, since it gives the exact eBay UK page with zero alt-tabbing).
- **Auto-saves after every part** (Enter saves and jumps straight to the next photo) with a clear progress counter (`34 / 108 done`) and resume support.
- **Load the 77 boss-checked parts first** as the starting core of the `working` set, then add more folders in chunks until:
  - `working` set reaches **200–250 parts** (5–6+ cars)
  - `exam` set reaches **100–150 parts** (2–3 separate cars, kept untouched)
- **Where the photos live:** Outside git (photos are too big for git), stored in a dedicated local/server test-set folder backed up safely, with only the answer key file and photo hashes tracked in git.

### Step 2: Deep review of `GLOSSARY.md` & every `/run` step (back to basics)

Before writing any accuracy fixes, walk through [GLOSSARY.md](../GLOSSARY.md) and [docs/how-bear-works.md](how-bear-works.md) with the owner, **one step at a time**, in plain English:

1. **The photo read** (`run_steps/read_photos.py`) — what are we asking the photo reader to return, and has the prompt grown too complicated?
2. **The eBay check & hard-read retry** (`run_steps/check_on_ebay.py`, `run_steps/retry_hard_reads.py`) — when should look-alike rescues run, and when are they swapping a real number for a wrong one?
3. **Pick and price** (`run_steps/pick_and_price.py`) — what are the part-type check, photo check (gate) and listing check (veto) actually doing? Are they catching mistakes or throwing away good numbers?
4. **Null part ID & no-number pricing** (`run_steps/null_part_id.py`, `run_steps/price_without_number.py`, `run_steps/possible_matches.py`) — when a part has no usable number, is null part ID helping or guessing wrong?
5. **Building the lines & titles** (`run_steps/build_lines.py`, `run_steps/listing_title.py`) — review the naming rules, kind-of-part layouts and 80-character shortening (where things started feeling messy).
6. **Final check** (`run_steps/final_check.py`) — what should it catch, and should it ever silently repair vs flag?

For each step, answer two questions with the owner:
- *"Is this still what I actually want BEAR to do?"*
- *"Can we make this simpler?"*

Update [GLOSSARY.md](../GLOSSARY.md) and [docs/how-bear-works.md](how-bear-works.md) so the rules are simple, clear and agreed before touching code.

### Step 3: Build the head-to-head live runner & measure the true baseline

1. **Build on PR `#200`'s whole-folder scorer** (`run_steps/score_null_parts.py --all`) and extend it to also check title layout / 80-character rules and cost per part from `spend.jsonl`.
2. **Add a head-to-head live comparison runner** that runs two versions of BEAR on the **exact same working test set on the same day** (so day-to-day eBay listing drift cannot fake an improvement) and prints a plain-English **scorecard**:
   - Overall score: **Before → After** (% fully right, % priced, % right part, % right number, % clean title)
   - **Fixed:** exact list of parts that went from wrong/missing → right
   - **Regressions:** exact list of **every single part that got worse** (right → wrong/missing)
   - **Failure buckets:** remaining wrong/missing rows grouped by root cause (wrong read, look-alike swap, wrong eBay listing, bad part name, null part ID guess, title layout)
   - **Cost per part & run time:** before → after
3. **Run the first baseline comparison** (even starting with the 77 boss-checked parts, then repeating once the working set hits 200+):
   - **Today's `discord-bear`** vs **the commit right before `#134` (title layouts)** — and vs **before `#177` (null part ID on by default)** if helpful.
   - This proves with hard numbers whether accuracy dropped at the naming rules, at null part ID, or earlier, and gives us the ranked list of failure buckets to fix.

### Step 4: Prune open PRs & fix one failure bucket at a time

1. **Audit the 6 open accuracy PRs** (`#195`, `#197`, `#198`, `#201`, `#202`, `#204`) against the Step 3 failure buckets and Step 2's simplified rules. Close anything obsolete or that clashes with the simplified design.
2. **Fix one failure bucket at a time, biggest first:**
   - Make one focused, simple change on a branch from `origin/discord-bear`.
   - Run the offline tests (`python3 tests/run_all.py`).
   - Run the **head-to-head live test** on the working set (`discord-bear` vs branch, same day).
   - Post the plain-English scorecard on the PR.
   - **Approval rule:** Never merge unless the live score improves cleanly, every regression is explained or fixed, cost stays under 6p/part, and the **owner approves the scorecard**.
3. **Interaction check:** Whenever two or more changes touch the same `/run` steps, test them **combined together** on the full working set before merging — never assume two separate wins add up cleanly.
4. **Keep a simple scoreboard** (e.g. a table at the bottom of this file or in the test-set folder) recording each merged change's score (`45% → 62% → 78% → 91% → 98%`) so progress is visible.

### Step 5: Run the held-out exam set & unfreeze new features

1. Only when the working set hits **95%+** (and again at **98%**) run BEAR on the **untouched 100–150 part held-out exam set**.
2. If the exam set matches the working set (within ~1–2%), the accuracy is real — not over-tuned.
3. Only after trust is back, unfreeze `#181` (speed-ups), `#175` (Google Drive watcher), `#168`, `#163`, and new features — one at a time, each still required to pass the live test set without dropping accuracy.

---

## Progress checklist (for the next agent)

- [ ] **Step 0:** Confirm `discord-bear` freeze with owner (no non-testing merges)
- [ ] **Step 1a:** Build the offline local browser hand-review tool
- [ ] **Step 1b:** Import the 77 boss-checked parts into the `working` test set
- [ ] **Step 1c:** Owner hand-checks additional folders to reach 200–250 `working` parts (5–6+ cars)
- [ ] **Step 1d:** Owner hand-checks 100–150 `exam` parts (2–3 separate cars, kept untouched)
- [ ] **Step 2:** Walk through [GLOSSARY.md](../GLOSSARY.md) and every `/run` step with owner; simplify & update docs
- [ ] **Step 3a:** Review/merge PR `#200` and add head-to-head live comparison + scorecard output
- [ ] **Step 3b:** Run baseline comparison: today's `discord-bear` vs before `#134` (title layouts) and before `#177` (null part ID)
- [ ] **Step 4:** Prune parked PRs and work through failure buckets one at a time, head-to-head proved
- [ ] **Step 5:** Pass the held-out exam set at target accuracy, then unfreeze other work

---

## Rules for any agent picking this up

- **Explain everything in plain English** using [GLOSSARY.md](../GLOSSARY.md)'s words (say "folder", "part photo", "null part", "the `/run` steps").
- **Never put AI-generated or unverified answers into the answer key.** Every row must be confirmed by the owner or boss.
- **Never look at the held-out `exam` set while debugging or writing fixes.** It is only for final milestone checks.
- **Never merge an accuracy, pricing, reading or naming change without a same-day head-to-head scorecard approved by the owner.**
- **Accuracy comes before cost** (up to **6p a part**, including null parts). Never make BEAR less accurate to save fractions of a penny.
- **Keep it simple and one step at a time.** Do not open five parallel PRs on top of each other.
