#!/usr/bin/env python3
"""Offline checks for the two-check photo check in run_steps/retry_hard_reads.py.

No network, no credits: Jev and OpenRouter chat calls are faked. Checks that:
  1. Jev and Flash Lite agreeing on YES or NO skips Gemini 3.5 Flash;
  2. Jev unsure skips Flash Lite and goes straight to Gemini 3.5 Flash;
  3. Jev and Flash Lite disagreeing escalates to Gemini 3.5 Flash;
  4. transient Jev or Flash Lite errors fall back cleanly to Gemini 3.5 Flash;
  5. spend-cap, 402 and 401 errors are never swallowed by fallback;
  6. each check passes the photo and uses its own cost-log tag.

usage: python3 tests/test_photo_check_offline.py
"""
import os, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="bear-photo-check-test-"))
os.environ["BEAR_SPEND_LEDGER"] = str(TMP / "spend.jsonl")
sys.path.insert(0, str(ROOT / "run_steps"))

import ebay_and_ai as c  # noqa: E402
import retry_hard_reads as s2b  # noqa: E402

FAILS = []


def check(what, got, want):
    if got != want:
        FAILS.append(f"{what}: got {got!r}, want {want!r}")


def main():
    from PIL import Image
    photo = TMP / "part.jpg"
    Image.new("RGB", (64, 64), (80, 80, 80)).save(photo)
    reading = {"text": "97420-3Z000", "listings": [
        {"title": "HYUNDAI I40 2015 DASHBOARD AIR VENT 97420-3Z000"},
        {"title": "HYUNDAI I40 MK1 AIR VENT 97420-3Z000"},
    ]}

    calls = []
    plan = {"jev": 0.85, "lite": "YES", "flash": "YES"}

    def fake_jev(state, questions, tag="", assets=None):
        calls.append(("jev", tag, bool(assets and "@part" in assets), state.get("photo_of_the_part")))
        val = plan["jev"]
        if isinstance(val, Exception):
            raise val
        return {"answers": {"same_component": {"type": "noul", "noul": val}}}

    def fake_chat(model, messages, **kw):
        tag = kw.get("tag", "")
        calls.append(("chat", model, tag, kw.get("extra")))
        if model == s2b.GATE_FAST_MODEL:
            val = plan["lite"]
        elif model == s2b.GATE_MODEL:
            val = plan["flash"]
        else:
            raise AssertionError(f"unexpected model {model}")
        if isinstance(val, Exception):
            raise val
        return val, {"usage": {"cost": 0}}

    saved = (c.jev, c.chat)
    c.jev, c.chat = fake_jev, fake_chat
    try:
        # 1. Both agree YES -> returns True, Gemini 3.5 Flash is never called
        calls.clear()
        plan.update(jev=0.80, lite="YES", flash="NO")
        check("agree YES result", s2b.visual_gate(str(photo), reading), True)
        check("agree YES calls", [x[1] for x in calls], ["visual_gate_jev", s2b.GATE_FAST_MODEL])
        check("Jev received @part image", (calls[0][2], calls[0][3]), (True, "@part"))
        check("Flash Lite tag and low reasoning",
              (calls[1][2], calls[1][3]), ("visual_gate_lite", {"reasoning": {"effort": "low", "exclude": True}}))

        # 2. Both agree NO -> returns False, Gemini 3.5 Flash is never called
        calls.clear()
        plan.update(jev=0.10, lite="NO", flash="YES")
        check("agree NO result", s2b.visual_gate(str(photo), reading), False)
        check("agree NO calls", [x[1] for x in calls], ["visual_gate_jev", s2b.GATE_FAST_MODEL])

        # 3. Threshold boundaries: 0.60 is clear YES, 0.20 is clear NO
        calls.clear()
        plan.update(jev=0.60, lite="YES", flash="NO")
        check("boundary 0.60 agrees YES", s2b.visual_gate(str(photo), reading), True)
        check("boundary 0.60 skips Gemini", len(calls), 2)
        calls.clear()
        plan.update(jev=0.20, lite="NO", flash="YES")
        check("boundary 0.20 agrees NO", s2b.visual_gate(str(photo), reading), False)
        check("boundary 0.20 skips Gemini", len(calls), 2)

        # 4. Jev unsure (0.20 < p < 0.60) -> skips Flash Lite, goes straight to Gemini 3.5 Flash
        calls.clear()
        plan.update(jev=0.45, lite="YES", flash="NO")
        check("Jev unsure follows Gemini NO", s2b.visual_gate(str(photo), reading), False)
        check("Jev unsure skips Flash Lite", [x[1] for x in calls], ["visual_gate_jev", s2b.GATE_MODEL])
        check("Gemini fallback tag", calls[1][2], "visual_gate")

        calls.clear()
        plan.update(jev=0.45, lite="NO", flash="YES")
        check("Jev unsure follows Gemini YES", s2b.visual_gate(str(photo), reading), True)
        check("Jev unsure YES skips Flash Lite", [x[1] for x in calls], ["visual_gate_jev", s2b.GATE_MODEL])

        # 5. Disagreement: Jev YES + Flash Lite NO -> Gemini 3.5 Flash decides
        calls.clear()
        plan.update(jev=0.75, lite="NO", flash="NO")
        check("disagree (Jev YES, Lite NO) -> Gemini NO", s2b.visual_gate(str(photo), reading), False)
        check("disagree calls all three",
              [x[1] for x in calls], ["visual_gate_jev", s2b.GATE_FAST_MODEL, s2b.GATE_MODEL])

        # 6. Disagreement: Jev NO + Flash Lite YES -> Gemini 3.5 Flash decides
        calls.clear()
        plan.update(jev=0.15, lite="YES", flash="YES")
        check("disagree (Jev NO, Lite YES) -> Gemini YES", s2b.visual_gate(str(photo), reading), True)
        check("disagree NO/YES calls all three",
              [x[1] for x in calls], ["visual_gate_jev", s2b.GATE_FAST_MODEL, s2b.GATE_MODEL])

        # 7. Transient Jev error -> falls back to Gemini 3.5 Flash
        calls.clear()
        plan.update(jev=c.JevFailed("Jev failed: TimeoutError"), lite="NO", flash="YES")
        check("Jev transient error falls back to Gemini", s2b.visual_gate(str(photo), reading), True)
        check("Jev error calls", [x[1] for x in calls], ["visual_gate_jev", s2b.GATE_MODEL])

        # 8. Transient Flash Lite error -> falls back to Gemini 3.5 Flash
        calls.clear()
        plan.update(jev=0.80, lite=RuntimeError("OpenRouter HTTP 503: busy"), flash="NO")
        check("Flash Lite transient error falls back to Gemini", s2b.visual_gate(str(photo), reading), False)
        check("Flash Lite error calls",
              [x[1] for x in calls], ["visual_gate_jev", s2b.GATE_FAST_MODEL, s2b.GATE_MODEL])

        # 8b. Unclear or empty Flash Lite reply -> never silently treated as NO; escalates to Gemini 3.5 Flash
        for weird in ("", "   ", "MAYBE", "I think so"):
            calls.clear()
            plan.update(jev=0.10, lite=weird, flash="YES")
            check(f"unclear Flash Lite reply {weird!r} escalates to Gemini",
                  s2b.visual_gate(str(photo), reading), True)
            check(f"unclear Flash Lite reply {weird!r} calls all three",
                  [x[1] for x in calls], ["visual_gate_jev", s2b.GATE_FAST_MODEL, s2b.GATE_MODEL])

        # Punctuated YES/NO replies still parse cleanly
        calls.clear()
        plan.update(jev=0.85, lite="YES.", flash="NO")
        check("punctuated YES. agrees", s2b.visual_gate(str(photo), reading), True)
        check("punctuated YES. skips Gemini", len(calls), 2)
        calls.clear()
        plan.update(jev=0.10, lite="No!", flash="YES")
        check("punctuated No! agrees", s2b.visual_gate(str(photo), reading), False)
        check("punctuated No! skips Gemini", len(calls), 2)

        # 8c. NaN or out-of-range Jev probability -> skips Flash Lite and escalates to Gemini 3.5 Flash
        for bad_p in (float("nan"), -0.1, 1.5):
            calls.clear()
            plan.update(jev=bad_p, lite="YES", flash="NO")
            check(f"invalid Jev prob {bad_p!r} escalates to Gemini",
                  s2b.visual_gate(str(photo), reading), False)
            check(f"invalid Jev prob {bad_p!r} skips Flash Lite",
                  [x[1] for x in calls], ["visual_gate_jev", s2b.GATE_MODEL])

        # 8d. Photo is encoded once when both fast checks run
        orig_b64 = s2b._photo_b64
        encodes = [0]

        def count_b64(p):
            encodes[0] += 1
            return orig_b64(p)

        s2b._photo_b64 = count_b64
        try:
            calls.clear()
            plan.update(jev=0.85, lite="YES", flash="NO")
            check("single encode result", s2b.visual_gate(str(photo), reading), True)
            check("photo encoded only once for Jev + Flash Lite", encodes[0], 1)
        finally:
            s2b._photo_b64 = orig_b64

        # 9. Spend cap / 402 / 401 errors are NEVER swallowed
        for err in (
            RuntimeError("spend cap reached: $1.00 this run"),
            c.JevFailed("OpenRouter HTTP 402 (Jev): out of credit"),
            RuntimeError("OpenRouter HTTP 401: invalid key"),
        ):
            calls.clear()
            plan.update(jev=err, lite="YES", flash="YES")
            raised = False
            try:
                s2b.visual_gate(str(photo), reading)
            except Exception as e:
                raised = e is err
            check(f"Jev stop error propagated ({err})", raised, True)
            check(f"Jev stop error did not call Gemini ({err})", len(calls), 1)

            calls.clear()
            plan.update(jev=0.80, lite=err, flash="YES")
            raised = False
            try:
                s2b.visual_gate(str(photo), reading)
            except Exception as e:
                raised = e is err
            check(f"Lite stop error propagated ({err})", raised, True)
            check(f"Lite stop error did not call Gemini ({err})", len(calls), 2)
    finally:
        c.jev, c.chat = saved


if __name__ == "__main__":
    main()
    if FAILS:
        print("\n".join(FAILS))
        sys.exit(f"photo-check tests: {len(FAILS)} failed")
    print("photo-check tests: all passed")
