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

Starting point: **119 person-checked parts** (68 from the boss's listing sheet, 29 from the null part answer key and 22 Mazda 6 Mk2 from the Mac review app; see [hand-checked-answer-key.md](hand-checked-answer-key.md)).

119 parts is enough to start measuring today, but **not enough to trust a 98% target**:
- On 119 parts, **1 wrong part is 0.8%**, so a 97% score could still be several points off in real life.
- Rare problem cases (cast-metal numbers, two-line labels, painted exterior panels, tricky switches, null parts) only have a handful of examples each — too few to tell if a fix really worked or just got lucky.
- If you keep fixing BEAR against the exact same parts, you can accidentally tune BEAR to pass those specific photos instead of real new folders.

### Target test set size: **250–300 human-verified parts total**, split into three tiers to keep API cost low

Running 73 real parts on BEAR today costs about **20p (~$0.26)**, so 200 parts once is ~60p–£1. To avoid burning API credit while iterating, use **three tiers** instead of running all 200 parts on every tweak:

| Tier | Target size | Cars | Cost per run | How it is used |
|---|---|---|---|---|
| **Tier 1 — Fast check** | **30–40 parts** (subset of the working set) | Mix of all working cars | **~10–15p** | Used while tinkering on a fix: the nastiest failure cases (look-alike swaps, two-line labels, cast metal, bad seller titles, coloured parts, null parts) plus ~10 easy parts to catch regressions. |
| **Tier 2 — Full working set** | **150–200 parts** (starting with the 119 already verified) | At least **5–6 different cars/makes** | **~50p–£1** | Run **once** before approving & merging a change that already passed Tier 1. 1 part = ~0.5%. |
| **Tier 3 — Held-out exam set** | **80–100 parts** | **2–3 completely different cars** not in the working set | **~30–50p** | **Never looked at while writing fixes.** Only run 2–3 times total (e.g. when Tier 2 hits 95% and 98%) to prove BEAR truly works on brand-new cars. |

**Extra cost-savers built into the runner:**
- **Save one baseline per day:** Run `discord-bear` once for the day and compare branch runs against that saved baseline instead of re-running baseline on every branch (cuts cost in half).
- **Reuse cached earlier steps:** BEAR already caches eBay searches for 24 hours and saves photo reads. When testing a **naming, colour or title** change, reuse saved reads and eBay listings so testing all 200 parts costs **~2–5p**.
- **Hard spend cap:** The test runner prints the estimated cost first and stops automatically if a run ever hits the cap (e.g. £1).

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

Build a fast **local review app** so the owner can upload folders of part photos themselves and bang through parts in short, low-pressure sessions with **zero BEAR/AI guesses touching the answers**:

- **Platform:** **macOS** — use Apple Vision (built into macOS, fast, offline, free) for local OCR, and a native desktop split-window (e.g. Electron or `pywebview` with WKWebView) so both `ebay.co.uk` and `google.co.uk` run natively in tabs with zero `iframe` blocks.
- **Folder upload:** Owner uploads a folder of part photos themselves and enters the **car info once for the whole folder** (never touched per part).
- **Three-pane layout (no alt-tabbing):**
  1. **Left pane — Image viewer + local OCR:**
     - Large part photo with one-key **Rotate** (`R`, re-runs OCR automatically) and **Zoom/Pan** so small or cast numbers are easy to read.
     - **Automatic local OCR** (e.g. Apple Vision on Mac or Tesseract — no AI, zero cost) runs on each photo as it loads (and preloads the next photo in the background so switching is instant). Detected codes appear as **1-click chips** under the photo: click a chip to fill the Part Number box and trigger the eBay UK search. Also allow dragging a box over a label to OCR just that area. Never auto-saves unchecked text, so the answer key stays 100% human-verified.
  2. **Middle pane — Minimal 3-field form (never pre-filled with BEAR's guesses):**
     - **Part number(s)** — type it, click an OCR chip, or press `N` for **No number / null part**
     - **Part name** — plain part name only (no car info, no formatting by hand). Auto-formats to Title Case (`door lock switch` → `Door Lock Switch`, keeping acronyms like `ABS`, `ECU`, `MAF`, `EGR`, `LED` uppercase), with autocomplete + 1-click chips for recently used names in this folder (relays, door handles, window switches)
     - **Price** — checked UK eBay price, with quick-fill chips for common prices (`19.99`, `24.99`, `29.99`, `34.99`, `39.99`, `49.99`) and auto-`.99` shorthand when typing whole pounds (e.g. `24` → `24.99`)
     - **One-key helpers:** **Same as last part** (`D`) for duplicate parts in a folder, **Skip / unusable photo** (`S`), and **Back** (`←`) to fix the previous part anytime
  3. **Right pane — Built-in browser with two tabs: eBay UK + Google (no alt-tabbing):**
     - **eBay UK tab** and **Google tab** side by side inside the same window — switch with 1 click or a hotkey.
     - Both tabs auto-search `<car> <part number>` (or `<car> <part name>` for a null part) as soon as the number or name is entered — zero copy-pasting.
     - Because both `ebay.co.uk` and `google.co.uk` block being embedded inside a normal web page `<iframe>`, build this as a **desktop split-window app** (e.g. Electron or `pywebview`) with a real embedded browser pane.
- **Keyboard-first & instant:** `Tab` flows `Part Number → Part Name → Price → Enter` (saves and jumps straight to the preloaded next photo). Auto-saves after every part with a progress bar (`34 / 108 done`) and resume support.
- **Load the boss-checked parts first** as the starting core of the `working` set, then add more folders in chunks until:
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

**Decisions locked in during Step 2:**
- **Golden rule + fallback:** Never sneak a wrong trusted line into the master sheet, and always give shaded orange fallback info when BEAR isn't sure.
- **Models to test on the live set:** `tencent/hy4-flash` (reasoning off) for the photo check (gate) and naming, plus stronger vision readers for **the photo read**.
- **Hard-read retry timing:** Only run look-alike swaps when **0 eBay listings** are found for the directly-read number (not when 1–2 real listings already exist).
- **Pick and price + null part ID:** Keep the three checks, the `x.99` rounding / `19.99` floor, and **null part ID**.
- **Boss's 4 title layouts:** Keep them, and iron out any miscommunications once we see real scored examples.
- **Colours in part names:** Keep colours when they match the **part photo** (mirrors, handles, flaps, coloured trim affect price); only block wrong colours copied from a seller's listing. *(Do not merge PR `#202` as-is, because it strips all colours.)*

### Step 3: Build the head-to-head live runner & measure the true baseline

1. **Build on PR `#200`'s whole-folder scorer** (`run_steps/score_null_parts.py --all`) and extend it to also check title layout / 80-character rules and cost per part from `spend.jsonl`.
2. **Add a head-to-head live comparison runner** that runs two versions of BEAR on the **exact same working test set on the same day** (so day-to-day eBay listing drift cannot fake an improvement) and prints a plain-English **scorecard**:
   - Overall score: **Before → After** (% fully right, % priced, % right part, % right number, % clean title)
   - **Fixed:** exact list of parts that went from wrong/missing → right
   - **Regressions:** exact list of **every single part that got worse** (right → wrong/missing)
   - **Failure buckets:** remaining wrong/missing rows grouped by root cause (wrong read, look-alike swap, wrong eBay listing, bad part name, null part ID guess, title layout)
   - **Cost per part & run time:** before → after
3. **Run the first baseline comparison** (even starting with the 119 checked parts, then repeating once the working set hits 200+):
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

- [x] **Step 0:** Confirm `discord-bear` freeze with owner (no non-testing merges)
- [x] **Step 1a:** Build the local Mac split-window review app (`review_parts/`, PR `#206`)
- [x] **Step 1b:** Import the boss-checked parts alongside the 22 hand-checked Mazda 6 Mk2 parts (PR `#207`) into the `working` test set: 68 from the boss's listing sheet and 29 from the null part answer key, 119 parts in all ([hand-checked-answer-key.md](hand-checked-answer-key.md)). Five sheet photos with an open question wait for the Mac app.
- [ ] **Step 1c:** Owner hand-checks additional folders in ~20-part chunks to reach 150–200 `working` parts (5–6+ cars) + pick the 30–40 part **Tier 1 Fast check** subset
- [ ] **Step 1d:** Owner hand-checks 80–100 `exam` parts (2–3 separate cars, kept untouched)
- [x] **Step 2:** Walk through [GLOSSARY.md](../GLOSSARY.md) and every `/run` step with owner; update `GLOSSARY.md` (PR `#208`)
- [x] **Step 3a:** Review/merge PR `#200` and add the tiered head-to-head live runner + scorecard + spend cap (`run_steps/side_by_side.py`, [side-by-side-runs.md](side-by-side-runs.md))
- [x] **Step 3b:** Run baseline comparison: today's `discord-bear` vs before `#134` (title layouts) and before `#177` (null part ID) (results under "Scoreboard" below)
- [ ] **Step 4:** Prune parked PRs and work through failure buckets one at a time, proved on Tier 1 (~10–15p) then Tier 2 before merge
- [ ] **Step 5:** Pass the held-out Tier 3 exam set at target accuracy, then unfreeze other work

---

## Scoreboard

Side-by-side runs on the working test parts (`run_steps/side_by_side.py`, [side-by-side-runs.md](side-by-side-runs.md)), demo eBay key.

**First baseline, 17 Dec 2026:** 115 of the 119 working parts (4 photos weren't on the dev box: IMG_3104, IMG_3122, IMG_0176, IMG_0188), 9 cars. Model credit for all three runs: $1.04.

| Version | Fully right | Priced | Right part | Right number | Clean title | Cost per part |
|---|---|---|---|---|---|---|
| Before `#134` (title layouts), `a481266` | 42% | 96% | 70% | 80% | 78% | 0.24p |
| Before `#177` (null part ID on by default), `6120149` | 59% | 96% | 72% | 80% | 100% | 0.25p |
| `discord-bear`, `34917cd` | **58%** | 94% | 71% | 80% | 100% | 0.25p |

- **The title layouts (`#134`) didn't lower accuracy:** 19 parts went from not right to right, all but two through their titles (18 titles were over 80 characters), and none got worse.
- **Null part ID on by default (`#177`) changed almost nothing:** one part got worse (014.JPEG, a bumper bracket, now unpriced), none were fixed.
- **Neither change is behind the low accuracy:** right part and right number are about the same in all three versions. What is still wrong on `discord-bear`, biggest first: bad part name 14, wrong read 9, null part ID guess 7, right number read but another used 5, look-alike swap 3, wrong eBay listing 3, not priced 7. The part name check is strict (`Seat Heating Switch Button` counts as wrong for `Heated Seat Switch`), so some bad part names are wording only.

## Rules for any agent picking this up

- **Explain everything in plain English** using [GLOSSARY.md](../GLOSSARY.md)'s words (say "folder", "part photo", "null part", "the `/run` steps").
- **Never put AI-generated or unverified answers into the answer key.** Every row must be confirmed by the owner or boss.
- **Never look at the held-out `exam` set while debugging or writing fixes.** It is only for final milestone checks.
- **Never merge an accuracy, pricing, reading or naming change without a same-day head-to-head scorecard approved by the owner.**
- **Accuracy comes before cost** (up to **6p a part**, including null parts). Never make BEAR less accurate to save fractions of a penny.
- **Keep it simple and one step at a time.** Do not open five parallel PRs on top of each other.
