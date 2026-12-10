# OpenRouter model search (outside Jev): what the 9 Dec 2026 tests found

**Status: findings saved, no live model changed yet.** Three candidate models look promising enough for thorough testing (tracked under issue #146 and its sub-issues) before switching anything in live BEAR. Open [`2026-12-09-openrouter-model-tradeoffs.html`](2026-12-09-openrouter-model-tradeoffs.html) in a browser to explore all the trade-offs in an interactive 3D chart, cost/speed simulator, and per-photo accuracy matrix.

## Why we looked

BEAR uses three OpenRouter chat models outside of Jev (Decisions):

- **The photo check** (`run_steps/retry_hard_reads.py`): `google/gemini-3.5-flash` (~0.30p/call, ~2.3s median) — makes up roughly **60% of the total cost** of a numbered part.
- **The name model** (`run_steps/build_lines.py` and `partid/find_part_name.py`): `qwen/qwen3.8-flash` (already very cheap, ~6.15s total across its three calls on a 25-part folder, with occasional upstream 429 busy spells).
- **The photo reader** (`run_steps/read_photos.py` and `partid/read_numbers.py`): `google/gemini-3.1-flash-lite` (~0.056p/photo, ~2.1s median).

Goal: find models on OpenRouter that are **meaningfully cheaper or faster at the same (or better) accuracy** — not slight or minor tweaks. Accuracy stays first ("every line is right, or it is not there").

## How it was tested

All 524 OpenRouter calls ran on the test key (`beartestkey.env`, never the live key) for a total spend of **$0.331 (~26.2p)** across 10 candidate models and all 3 current baselines:

- **The photo check — 40 real cases:** 20 matching part photos + 20 hard same-car mismatches from saved folders (`Q266` Hyundai i40, `Q184`/`Q199` Ford Focus Mk3, Shogun relays, and Honda CR-V / i40 null parts). Mismatches paired real photos with eBay UK titles for a different part from the same car (e.g. SRS module vs audio amp, high-pressure fuel pump vs engine oil pump, intercooler hose vs fuel feed pipe, crash sensor vs alarm sensor).
- **The name model — 25 real eBay titles:** 22 English titles from saved folders + 3 German/French titles, run twice through all three name calls (title language, clean names, kind of part) plus a foreign-title translation pass.
- **The photo reader — 16 real part photos:** 4 clear labels, 8 hard cast-metal/etched/rotated photos (including the 90-degree-rotated i40 wiring loom `IMG_4866.JPEG`), and 4 confirmed null parts from `docs/null-part-answer-key.md` (including `IMG_6546.JPEG`, the Focus oil level sensor).

## 1. The photo check — biggest win

| Model | Score (40 cases) | Matches kept (of 20) | Mismatches caught (of 20) | Wrong parts let through (FP) | Median speed | p95 speed | Avg cost / call |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Current: `google/gemini-3.5-flash` (low)** | **38/40 (95.0%)** | 19 | 19 | 1 | 2.30s | 2.92s | 0.302p ($0.00382) |
| **`tencent/hy4-flash` (reasoning off)** | **40/40 (100.0%)** | **20** | **20** | **0** | **1.05s** | **1.67s** | **0.007p ($0.00009)** |
| **`qwen/qwen4-35b-a3b` (reasoning off)** | **39/40 (97.5%)** | **20** | 19 | 1 | 2.17s | 3.16s | **0.010p ($0.00013)** |
| `google/gemini-3.8-flash` (low) | 38/40 (95.0%) | 19 | 19 | 1 | 3.24s | 3.95s | 0.123p ($0.00156) |
| `z-ai/glm-5.3-flash` (low) | 36/40 (90.0%) | 18 | 18 | 2 | 1.42s | 2.13s | 0.026p ($0.00033) |

- **`tencent/hy4-flash` with `reasoning: {"enabled": false}`** was the clear standout: **40/40 (0 wrong parts let through)**, **43× cheaper** (cutting ~60% off a numbered part's total cost), and **2.2× faster** (1.05s vs 2.30s).
- **Important setting finding:** calling `tencent/hy4-flash` without disabling reasoning caused it to spend its output budget thinking and return 2 blank answers in Round 1. Turning reasoning off fixed both immediately and doubled its speed.
- **`qwen/qwen4-35b-a3b` with `reasoning: {"effort": "none", "exclude": true}`** (released 4 Dec 2026) scored **39/40** (1 wrong part let through: `N04` indicator stalk vs accelerator pedal) at **30× lower cost** and similar speed, backed by 12 OpenRouter endpoints — worth evaluating as a second option alongside HY4 Flash.
- Other models tested on Round 1 (20 cases) and ruled out: `deepseek/deepseek-v4.1-flash-1017` (18/20, 2 FP, 2.82s), `openai/gpt-6-luna` (18/20, 2 FP, 1.99s), `meta/muse-ember` (18/20, 6.81s), `anthropic/claude-haiku-5.5` (17/20, 1 FP / 2 FN), and `google/gemini-3.1-flash-lite` (missed the first smoke-test photo).

## 2. The name model — 2× faster per folder

| Model | Total time (lang + clean + kind) | Foreign detect (of 3) | Clean names (of 22) | Kind of part (of 22) | Foreign translation (of 4) | Cost / batch |
|---|---:|---:|---:|---:|---:|---:|
| **Current: `qwen/qwen3.8-flash`** | 6.15s | 3/3 | 22/22 | 22/22 | 4/4 (1.27s) | $0.00077 |
| **`tencent/hy4-flash` (reasoning off)** | **2.92s (2.1× faster)** | **3/3** | **22/22** | 21/22 | **4/4 (0.70s)** | **$0.00017** |
| **`openai/gpt-6-luna` (reasoning off)** | **3.16s (2.0× faster)** | **3/3** | **22/22 (0 diffs vs Qwen)** | 21/22 | **4/4 (0.94s)** | **$0.00046** |
| `deepseek/deepseek-v4.1-flash-1017` | 3.40s | 3/3 | 22/22 | 21/22 | 4/4 (1.02s) | $0.00056 |
| `upstage/solar-mini-4-5` | 3.45s | 3/3 | 22/22 (dropped "Turbo") | 22/22 | — | $0.00006 |
| `anthropic/claude-haiku-5.5` | 3.81s | 3/3 | 22/22 (left "Painted Black") | 21/22 | — | $0.00097 |
| `z-ai/glm-5.3-flash` (low) | 4.53s | 3/3 | 22/22 (left "Painted Black") | 22/22 | — | $0.00061 |
| `qwen/qwen4-35b-a3b` (none) | 4.92s (spiked to 6.55s) | 3/3 | 22/22 | 22/22 | 4/4 (0.65s) | $0.00036 |

- **`tencent/hy4-flash` (reasoning off)** cut the 3-step naming finish from **6.15s → 2.92s** (4.5× cheaper) and followed the "Keep Front" rule strictly.
- **`openai/gpt-6-luna` (reasoning off)** finished in a rock-steady **3.13s–3.18s** (2.0× faster), matched `qwen/qwen3.8-flash` word-for-word on all 22 English names, and runs on OpenAI/Google/Bedrock (avoiding Qwen's 429 busy spells).
- Both differed from Qwen on the same single part kind (`Ford Focus Brake Vacuum Pump`: labelled `engine` instead of `suspension`).
- Side discovery: `google/gemini-3.1-flash-lite` (currently listed as a fallback in `build_lines.NAME_MODELS`) failed to return usable JSON on the first pass when sent `reasoning: {"effort": "none", "exclude": true}`.

## 3. The photo reader — keep current (`google/gemini-3.1-flash-lite`)

| Model | Part numbers found (of 12) | Part descriptions right (of 16) | Valid JSON | Median speed | Avg cost / photo |
|---|---:|---:|---:|---:|---:|
| **Current: `google/gemini-3.1-flash-lite`** | **11/12** | **13/16** | **16/16** | **2.14s** | **0.056p** |
| `qwen/qwen4-35b-a3b` (none) | 11/12 | 9/16 | 16/16 | 2.83s (p95 7.53s) | 0.015p |
| `deepseek/deepseek-v4.1-flash-1017` (none) | 10/12 | 13/16 | 16/16 | 2.62s | 0.025p |
| `anthropic/claude-haiku-5.5` (none) | 10/12 | 14/16 | 16/16 | 3.31s | 0.043p |
| `openai/gpt-6-luna` (none) | 8/12 | 11/16 | 16/16 | 1.97s | 0.034p |
| `tencent/hy4-flash` (off) | 6/12 | 9/16 | 16/16 | 2.75s | 0.012p |

(`meta/muse-ember` and `z-ai/glm-5.3-flash` returned HTTP 400 when sent `reasoning: none` because reasoning is mandatory on their endpoints.)

None of the cheaper models matched `google/gemini-3.1-flash-lite` on OCR + part descriptions + speed. `qwen/qwen4-35b-a3b` matched OCR (11/12) but was slower and misdescribed parts (e.g. calling a Honda CR-V windscreen washer pump a diesel fuel filter), which would hurt null part ID.

## Lessons and what comes next

1. **Always check reasoning settings explicitly.** Leaving reasoning at default on `tencent/hy4-flash` broke 2 of 20 photo checks with empty responses; turning it off gave 40/40 in 1.05s. Conversely, `meta/muse-ember` and `z-ai/glm-5.3-flash` reject `effort: "none"` outright with HTTP 400.
2. **A 40-case check is promising, not proof.** Before switching any live model, build a deeper testing rig (for the photo check, name model, and photo reader) and test `tencent/hy4-flash`, `qwen/qwen4-35b-a3b`, and `openai/gpt-6-luna` individually on the full 120-part test set, past wrong-line photos, and 200+ saved server titles so we see exactly where each one fails.
