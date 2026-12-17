# BEAR Part Review (Mac app)

A fast, local macOS app for hand-checking part photos and building a 100%-human-verified test set — with zero AI guesses, built-in Apple Vision OCR, and eBay UK + Google open right next to the photo so you never have to alt-tab.

## How to open it on your Mac

Double-click `review_parts/start_mac.command` (or run `bash review_parts/start_mac.command` in Terminal).

- **First run only:** it installs the desktop window (`npm install`, ~30 seconds) and builds the local Apple Vision OCR helper.
- **Every run after that:** opens straight away.

## How to use it

1. Click **Open Folder** (or drag a folder of part photos straight onto the window).
2. Type the **Car** info once at the top (e.g. `KIA VENGA MK1 2012 1.4 PETROL`). Pick **Working** or **Exam (held-out)**.
3. For each part photo:
   - Click a blue **OCR chip** under the photo to fill the **Part Number** and auto-search both **eBay UK** and **Google** — or press `Alt+N` for a **null part** (no number).
   - Type the **Part Name** in plain lowercase (`door lock switch` → auto-capitalises to `Door Lock Switch`, keeping `ABS`, `ECU`, `MAF`, `EGR`, `LED` uppercase), or click a recent name chip.
   - Type the **Price** (`24` → `24.99`) or click a quick price chip.
   - Press **Enter** to save and jump straight to the next photo.

## Useful shortcuts

| Shortcut | What it does |
|---|---|
| `Enter` | Save and jump to the next photo |
| `Alt+N` | Mark as **No Number (null part)** |
| `Alt+D` | **Same as Last** (copies part number, name and price from the previous part) |
| `Alt+S` | **Skip Photo** (blurry or unusable photo) |
| `Alt+R` | Rotate photo 90° and re-run OCR |
| `Alt+C` | **Crop OCR** (drag a box over a label to OCR just that area) |
| `Alt+1` / `Alt+2` | Switch between **eBay UK** and **Google** tabs |
| `Alt+←` / `Alt+→` | Previous / next photo |

## Where answers are saved

Every save writes straight to `~/Documents/BEAR-Review/`:
- `answers.jsonl` — full saved data (with each photo's hash, so you can stop and resume any folder anytime)
- `answers.md` — clean Markdown table ready to score runs against

Click **Show Saved File** in the top-right corner at any time to open it in Finder.
