"""Answer key helper for the local Mac part-review app.

Handles:
  - Auto-capitalising part names (Title Case with car-part acronyms kept uppercase)
  - Formatting UK eBay prices with .99 shorthand (e.g. "24" -> "24.99")
  - Ranking local OCR lines so part-number-looking strings appear first
  - Saving, loading, updating and exporting human-verified answers (JSONL + Markdown)

Zero external dependencies; runs on any Python 3.
"""
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

PHOTO_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif"}

UPPER_WORDS = {
    "ABS", "AC", "A/C", "AUX", "AWD", "BCM", "CAN", "CD", "CVT", "DC", "DPF",
    "DSC", "DSG", "ECU", "EGR", "EPS", "ESP", "FWD", "GPS", "HID", "HVAC",
    "ISG", "LED", "LHS", "LSD", "MAF", "MAP", "MP3", "NSF", "NSR", "OBD",
    "OEM", "OSF", "OSR", "PCM", "PDC", "RHS", "RWD", "SRS", "TCM", "TPMS",
    "USB", "VVT", "2WD", "4WD", "4X4",
}

SMALL_WORDS = {"a", "an", "and", "at", "by", "for", "in", "of", "on", "or", "the", "to", "with"}

PART_NUMBER_RE = re.compile(r"^[A-Z0-9][A-Z0-9\-./ ]{2,28}[A-Z0-9]$")
NOISE_PREFIX_RE = re.compile(r"^(?:LOT|DATE|REV|BATCH|SN|S/N|QTY)\b")


def _cap_piece(word, first_word=False):
    clean = word.strip()
    if not clean:
        return ""
    upper = clean.upper()
    if upper in UPPER_WORDS:
        return upper
    if not first_word and clean.lower() in SMALL_WORDS:
        return clean.lower()
    if re.search(r"\d", clean) and re.search(r"[A-Za-z]", clean):
        # Codes like "Mk3" or "12V" keep uppercase letters if short, else capitalise
        if len(clean) <= 4:
            return upper
    return clean[0].upper() + clean[1:].lower()


def format_part_name(text):
    """Turn a typed part name into Title Case, keeping car acronyms uppercase.

    Examples:
        "door lock switch"      -> "Door Lock Switch"
        "abs pump module"       -> "ABS Pump Module"
        "stop/start switch"     -> "Stop/Start Switch"
        "anti-roll bar link"    -> "Anti-Roll Bar Link"
        "brake light switch"    -> "Brake Light Switch"
    """
    raw = " ".join((text or "").split())
    if not raw:
        return ""
    tokens = raw.split(" ")
    out = []
    for i, token in enumerate(tokens):
        is_first = i == 0
        if token.upper() in UPPER_WORDS:
            out.append(token.upper())
            continue
        if "/" in token:
            parts = token.split("/")
            out.append("/".join(_cap_piece(p, first_word=(is_first and j == 0) or True) for j, p in enumerate(parts)))
        elif "-" in token:
            parts = token.split("-")
            out.append("-".join(_cap_piece(p, first_word=True) for p in parts))
        else:
            out.append(_cap_piece(token, first_word=is_first))
    return " ".join(out)


def format_price(text):
    """Format a typed UK eBay price with .99 shorthand for whole pounds.

    Examples:
        "24"      -> "24.99"
        "£24"     -> "24.99"
        "24.99"   -> "24.99"
        "24.5"    -> "24.50"
        "19.99"   -> "19.99"
        ""        -> ""
    """
    cleaned = re.sub(r"[£$,\s]", "", (text or "").strip())
    if not cleaned:
        return ""
    if re.fullmatch(r"\d+", cleaned):
        return f"{int(cleaned)}.99"
    if re.fullmatch(r"\d+\.\d{1,2}", cleaned):
        return f"{float(cleaned):.2f}"
    return cleaned


def clean_part_number(text):
    """Tidy a typed or OCR part number without altering its characters."""
    return " ".join((text or "").strip().split()).upper()


def rank_ocr_readings(lines):
    """Split local OCR lines into likely part numbers first, then other text.

    A likely part number has at least 4 characters and contains digits (preferring
    strings that mix letters and digits or have hyphens, like 93700-1P950).
    """
    numbers = []
    other = []
    seen = set()

    def add_item(target, value):
        key = re.sub(r"[\s\-./]", "", value).upper()
        if not key or key in seen:
            return
        seen.add(key)
        target.append(value)

    scored = []
    for raw in lines or []:
        text = " ".join(str(raw).split()).strip()
        if not text:
            continue
        upper = text.upper()
        digits = sum(ch.isdigit() for ch in upper)
        letters = sum(ch.isalpha() for ch in upper)
        compact = re.sub(r"[\s\-./]", "", upper)
        # Skip obvious lot/date stamps or pure 1-3 char noise
        if len(compact) >= 4 and digits >= 2 and PART_NUMBER_RE.match(upper) and not NOISE_PREFIX_RE.match(upper):
            # Higher score for letter+digit part numbers of realistic length (6-16 chars)
            score = 0
            if letters >= 1 and digits >= 2:
                score += 4
            if 6 <= len(compact) <= 16:
                score += 3
            if "-" in upper:
                score += 1
            if letters == 0 and len(compact) >= 5:
                score += 2
            scored.append((score, len(compact), upper))
        else:
            other.append(text)

    scored.sort(key=lambda item: (-item[0], -item[1], item[2]))
    for _, _, value in scored:
        add_item(numbers, value)

    clean_other = []
    for text in other:
        if len(text) >= 2:
            add_item(clean_other, text)

    return {"numbers": numbers[:12], "other": clean_other[:8]}


def photo_sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_answers(jsonl_path):
    """Load saved answers from JSONL, preserving order. Skips blank or broken lines."""
    path = Path(jsonl_path)
    if not path.is_file():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict) and item.get("photo"):
            rows.append(item)
    return rows


def save_answer(jsonl_path, record):
    """Insert or update one answer by (photo_sha256 or photo+car) and rewrite atomically."""
    path = Path(jsonl_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = load_answers(path)

    cleaned = dict(record)
    cleaned["photo"] = str(cleaned.get("photo") or "").strip()
    cleaned["car"] = " ".join(str(cleaned.get("car") or "").split())
    cleaned["part_name"] = format_part_name(cleaned.get("part_name") or "")
    cleaned["price"] = format_price(cleaned.get("price") or "")
    is_null = bool(cleaned.get("null_part"))
    cleaned["null_part"] = is_null
    cleaned["part_number"] = "none" if is_null else clean_part_number(cleaned.get("part_number") or "")
    cleaned["skipped"] = bool(cleaned.get("skipped"))
    cleaned["set"] = cleaned.get("set") if cleaned.get("set") in ("working", "exam") else "working"
    cleaned["confirmed"] = "yes" if not cleaned["skipped"] else "skip"
    cleaned["saved_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")

    match_sha = cleaned.get("photo_sha256")
    replaced = False
    for idx, existing in enumerate(rows):
        same_sha = match_sha and existing.get("photo_sha256") == match_sha
        same_name = existing.get("photo") == cleaned["photo"] and existing.get("car") == cleaned["car"]
        if same_sha or same_name:
            rows[idx] = cleaned
            replaced = True
            break
    if not replaced:
        rows.append(cleaned)

    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    tmp.replace(path)
    return cleaned


def export_markdown(jsonl_path, md_path):
    """Write a readable Markdown answer-key table from the saved JSONL answers."""
    rows = [r for r in load_answers(jsonl_path) if not r.get("skipped")]
    lines = [
        "# Hand-checked part answers",
        "",
        "Created by hand with the local Mac review app (zero AI guesses).",
        "",
        "| Photo | Car | Part | Right number | Price | Null part | Set | Confirmed |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        cells = [
            r.get("photo", ""),
            r.get("car", ""),
            r.get("part_name", ""),
            r.get("part_number", "none") or "none",
            r.get("price", ""),
            "yes" if r.get("null_part") else "no",
            r.get("set", "working"),
            "yes",
        ]
        safe = [str(c).replace("|", "/") for c in cells]
        lines.append("| " + " | ".join(safe) + " |")
    out = Path(md_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return len(rows)
