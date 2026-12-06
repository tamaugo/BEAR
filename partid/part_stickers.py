"""Printable part stickers for BEAR: one sticker image per part, and a multi-page PDF for a folder.

Layout (landscape, default 100x50 mm at 300 DPI):
  - Top-left: framed box with a QR code (default) or Code 128 barcode encoding the SKU.
  - Bottom-left: SKU, part number and part name (left blank if missing).
  - Right column: car details (Make, Model, Year, Fuel, Engine Code, Gearbox, Color Code),
    or a single-line car string wrapped cleanly when separate fields are not given.

Dependencies: Pillow only (already in requirements.txt). Both the QR code (ISO/IEC 18004,
byte mode, ECC level M, versions 1-10) and Code 128B barcode are built in with no extra packages,
and Pillow writes the multi-page PDF directly.
"""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

DEFAULT_WIDTH_MM = 100.0
DEFAULT_HEIGHT_MM = 50.0
DEFAULT_DPI = 300

CAR_FIELDS = (
    ("make", "Make"),
    ("model", "Model"),
    ("year", "Year"),
    ("fuel", "Fuel"),
    ("engine_code", "Engine Code"),
    ("gearbox", "Gearbox"),
    ("color_code", "Color Code"),
)

# Characters no file name can hold become their look-alikes (same rule as discordbot/rename_photos.py).
_LOOK_ALIKE = str.maketrans({
    "/": "\uff0f", "\\": "\uff3c", ":": "\uff1a", "*": "\uff0a", "?": "\uff1f",
    '"': "\uff02", "<": "\uff1c", ">": "\uff1e", "|": "\uff5c",
})

_FONT_REGULAR = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
)
_FONT_BOLD = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
)


def stickers_pdf_name(folder_name: str) -> str:
    """The folder's sticker PDF filename: <folder name>-stickers.pdf, keeping the folder name as typed."""
    safe = "".join(ch for ch in str(folder_name).translate(_LOOK_ALIKE) if ch.isprintable())
    return f"{safe}-stickers.pdf"


# ---------------------------------------------------------------------------
# QR code encoder (ISO/IEC 18004, byte mode, ECC level M, versions 1-10)
# ---------------------------------------------------------------------------

# GF(256) with primitive polynomial x^8 + x^4 + x^3 + x^2 + 1 (0x11D).
_GF_EXP = [0] * 512
_GF_LOG = [0] * 256


def _init_gf():
    x = 1
    for i in range(255):
        _GF_EXP[i] = x
        _GF_LOG[x] = i
        x <<= 1
        if x & 0x100:
            x ^= 0x11D
    for i in range(255, 512):
        _GF_EXP[i] = _GF_EXP[i - 255]


_init_gf()


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


def _rs_generator(ec_count: int) -> list[int]:
    poly = [1]
    for i in range(ec_count):
        factor = [1, _GF_EXP[i]]
        nxt = [0] * (len(poly) + 1)
        for j, p in enumerate(poly):
            nxt[j] ^= _gf_mul(p, factor[0])
            nxt[j + 1] ^= _gf_mul(p, factor[1])
        poly = nxt
    return poly


def _rs_encode(data: list[int], ec_count: int) -> list[int]:
    gen = _rs_generator(ec_count)
    rem = list(data) + [0] * ec_count
    for i in range(len(data)):
        coef = rem[i]
        if coef != 0:
            for j in range(1, len(gen)):
                rem[i + j] ^= _gf_mul(gen[j], coef)
    return rem[len(data):]


# Version 1-10 ECC Level M:
# version: (total_codewords, ec_per_block, g1_blocks, g1_data, g2_blocks, g2_data, alignment_centers)
_QR_M_SPECS = {
    1:  (26,  10, 1, 16, 0, 0,  ()),
    2:  (44,  16, 1, 28, 0, 0,  (6, 18)),
    3:  (70,  26, 1, 44, 0, 0,  (6, 22)),
    4:  (100, 18, 2, 32, 0, 0,  (6, 26)),
    5:  (134, 24, 2, 43, 0, 0,  (6, 30)),
    6:  (172, 16, 4, 27, 0, 0,  (6, 34)),
    7:  (196, 18, 4, 31, 0, 0,  (6, 22, 38)),
    8:  (242, 22, 2, 38, 2, 39, (6, 24, 42)),
    9:  (292, 22, 3, 36, 2, 37, (6, 26, 46)),
    10: (346, 26, 4, 43, 1, 44, (6, 28, 50)),
}


def _qr_pick_version(byte_len: int) -> int:
    for v, (_, _, g1_b, g1_d, g2_b, g2_d, _) in _QR_M_SPECS.items():
        data_codewords = g1_b * g1_d + g2_b * g2_d
        count_bits = 8 if v <= 9 else 16
        capacity = (data_codewords * 8 - 4 - count_bits) // 8
        if byte_len <= capacity:
            return v
    raise ValueError(f"QR payload too long ({byte_len} bytes; max 213 bytes)")


def _qr_data_codewords(payload: bytes, version: int) -> list[int]:
    _, _, g1_b, g1_d, g2_b, g2_d, _ = _QR_M_SPECS[version]
    total_data = g1_b * g1_d + g2_b * g2_d
    count_bits = 8 if version <= 9 else 16

    bits: list[int] = []

    def push(val: int, nbits: int):
        for shift in range(nbits - 1, -1, -1):
            bits.append((val >> shift) & 1)

    push(0b0100, 4)  # Byte mode
    push(len(payload), count_bits)
    for b in payload:
        push(b, 8)

    # Terminator (up to 4 zero bits) and pad to byte boundary
    max_bits = total_data * 8
    term = min(4, max_bits - len(bits))
    bits.extend([0] * term)
    while len(bits) % 8 != 0:
        bits.append(0)

    codewords = []
    for i in range(0, len(bits), 8):
        byte = 0
        for b in bits[i:i + 8]:
            byte = (byte << 1) | b
        codewords.append(byte)

    pad = (0xEC, 0x11)
    idx = 0
    while len(codewords) < total_data:
        codewords.append(pad[idx & 1])
        idx += 1
    return codewords


def _qr_interleave(data: list[int], version: int) -> list[int]:
    _, ec_per_block, g1_b, g1_d, g2_b, g2_d, _ = _QR_M_SPECS[version]
    data_blocks = []
    ec_blocks = []
    pos = 0
    for count, size in ((g1_b, g1_d), (g2_b, g2_d)):
        for _ in range(count):
            block = data[pos:pos + size]
            pos += size
            data_blocks.append(block)
            ec_blocks.append(_rs_encode(block, ec_per_block))

    out = []
    max_data = max(len(b) for b in data_blocks)
    for i in range(max_data):
        for b in data_blocks:
            if i < len(b):
                out.append(b[i])
    for i in range(ec_per_block):
        for b in ec_blocks:
            out.append(b[i])
    return out


def _qr_format_bits(mask: int) -> int:
    # ECC Level M = 0b00; 5-bit format data = (ecc << 3) | mask.
    data = mask & 0b111
    rem = data << 10
    for shift in range(4, -1, -1):
        if rem & (1 << (shift + 10)):
            rem ^= 0x537 << shift
    return ((data << 10) | rem) ^ 0x5412


def _qr_version_bits(version: int) -> int:
    rem = version << 12
    for shift in range(5, -1, -1):
        if rem & (1 << (shift + 12)):
            rem ^= 0x1F25 << shift
    return (version << 12) | rem


def _qr_place_function_patterns(size: int, version: int):
    grid = [[False] * size for _ in range(size)]
    reserved = [[False] * size for _ in range(size)]

    def set_mod(r: int, c: int, dark: bool):
        if 0 <= r < size and 0 <= c < size:
            grid[r][c] = dark
            reserved[r][c] = True

    # Finder patterns + separators
    for top, left in ((0, 0), (0, size - 7), (size - 7, 0)):
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = top + dr, left + dc
                if not (0 <= r < size and 0 <= c < size):
                    continue
                if dr in (-1, 7) or dc in (-1, 7):
                    set_mod(r, c, False)
                elif dr in (0, 6) or dc in (0, 6) or (2 <= dr <= 4 and 2 <= dc <= 4):
                    set_mod(r, c, True)
                else:
                    set_mod(r, c, False)

    # Alignment patterns
    centers = _QR_M_SPECS[version][6]
    for r0 in centers:
        for c0 in centers:
            if reserved[r0][c0]:
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    dark = max(abs(dr), abs(dc)) != 1
                    set_mod(r0 + dr, c0 + dc, dark)

    # Timing patterns
    for i in range(8, size - 8):
        dark = (i % 2 == 0)
        set_mod(6, i, dark)
        set_mod(i, 6, dark)

    # Dark module
    set_mod(size - 8, 8, True)

    # Reserve format info strips
    for i in range(9):
        if i != 6:
            reserved[8][i] = True
            reserved[i][8] = True
    for i in range(8):
        reserved[8][size - 1 - i] = True
        reserved[size - 1 - i][8] = True

    # Version info (versions 7+)
    if version >= 7:
        vbits = _qr_version_bits(version)
        for i in range(18):
            bit = bool((vbits >> i) & 1)
            r = i // 3
            c = size - 11 + (i % 3)
            set_mod(r, c, bit)
            set_mod(c, r, bit)

    return grid, reserved


def _qr_write_format(grid: list[list[bool]], mask: int):
    size = len(grid)
    fbits = _qr_format_bits(mask)
    # MSB (bit 14) -> LSB (bit 0)
    top_left_row = (0, 1, 2, 3, 4, 5, 7, 8)
    top_left_col = (7, 5, 4, 3, 2, 1, 0)
    for i in range(15):
        bit = bool((fbits >> (14 - i)) & 1)
        if i < 8:
            grid[8][top_left_row[i]] = bit
        else:
            grid[top_left_col[i - 8]][8] = bit
        if i < 7:
            grid[size - 1 - i][8] = bit
        else:
            grid[8][size - 15 + i] = bit


def _qr_mask_bit(mask: int, r: int, c: int) -> bool:
    if mask == 0:
        return (r + c) % 2 == 0
    if mask == 1:
        return r % 2 == 0
    if mask == 2:
        return c % 3 == 0
    if mask == 3:
        return (r + c) % 3 == 0
    if mask == 4:
        return (r // 2 + c // 3) % 2 == 0
    if mask == 5:
        return (r * c) % 2 + (r * c) % 3 == 0
    if mask == 6:
        return ((r * c) % 2 + (r * c) % 3) % 2 == 0
    return ((r + c) % 2 + (r * c) % 3) % 2 == 0


def _qr_penalty(grid: list[list[bool]]) -> int:
    size = len(grid)
    score = 0

    # Rule 1: runs of 5+ same-colour modules in rows and columns
    for r in range(size):
        run = 1
        for c in range(1, size):
            if grid[r][c] == grid[r][c - 1]:
                run += 1
                if run == 5:
                    score += 3
                elif run > 5:
                    score += 1
            else:
                run = 1
    for c in range(size):
        run = 1
        for r in range(1, size):
            if grid[r][c] == grid[r - 1][c]:
                run += 1
                if run == 5:
                    score += 3
                elif run > 5:
                    score += 1
            else:
                run = 1

    # Rule 2: 2x2 same-colour blocks
    for r in range(size - 1):
        for c in range(size - 1):
            v = grid[r][c]
            if v == grid[r][c + 1] == grid[r + 1][c] == grid[r + 1][c + 1]:
                score += 3

    # Rule 3: finder-like 1:1:3:1:1 patterns
    p1 = [True, False, True, True, True, False, True, False, False, False, False]
    p2 = [False, False, False, False, True, False, True, True, True, False, True]
    for r in range(size):
        row = grid[r]
        for c in range(size - 10):
            seg = row[c:c + 11]
            if seg == p1 or seg == p2:
                score += 40
    for c in range(size):
        col = [grid[r][c] for r in range(size)]
        for r in range(size - 10):
            seg = col[r:r + 11]
            if seg == p1 or seg == p2:
                score += 40

    # Rule 4: dark/light balance
    dark = sum(cell for row in grid for cell in row)
    pct = (dark * 100) // (size * size)
    prev5 = abs(pct - (pct % 5) - 50) // 5
    next5 = abs(pct - (pct % 5) + 5 - 50) // 5
    score += min(prev5, next5) * 10
    return score


def encode_qr(text: str) -> list[list[bool]]:
    """Return a QR code matrix (list of rows of bool, True = dark) encoding text as UTF-8."""
    payload = text.encode("utf-8")
    version = _qr_pick_version(len(payload))
    size = 17 + 4 * version
    codewords = _qr_interleave(_qr_data_codewords(payload, version), version)
    bits = [(cw >> s) & 1 for cw in codewords for s in range(7, -1, -1)]

    base_grid, reserved = _qr_place_function_patterns(size, version)

    # Place data bits in 2-column zig-zag strips from right to left
    bit_idx = 0
    col = size - 1
    upward = True
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if upward else range(size)
        for r in rows:
            for c in (col, col - 1):
                if not reserved[r][c]:
                    base_grid[r][c] = bool(bits[bit_idx]) if bit_idx < len(bits) else False
                    bit_idx += 1
        col -= 2
        upward = not upward

    best_grid = None
    best_penalty = None
    for mask in range(8):
        cand = [row[:] for row in base_grid]
        for r in range(size):
            for c in range(size):
                if not reserved[r][c] and _qr_mask_bit(mask, r, c):
                    cand[r][c] = not cand[r][c]
        _qr_write_format(cand, mask)
        pen = _qr_penalty(cand)
        if best_penalty is None or pen < best_penalty:
            best_penalty = pen
            best_grid = cand
    return best_grid


# ---------------------------------------------------------------------------
# Code 128B barcode encoder (ISO/IEC 15417)
# ---------------------------------------------------------------------------

# Bar/space widths for Code 128 symbols 0..106 (each 11 modules; Stop 106 is 13 modules).
_CODE128_PATTERNS = (
    "212222", "222122", "222221", "121223", "121322", "131222", "122213", "122312",
    "132212", "221213", "221312", "231212", "112232", "122132", "122231", "113222",
    "123122", "123221", "223211", "221132", "221231", "213212", "223112", "312131",
    "311222", "321122", "321221", "312212", "322112", "322211", "212123", "212321",
    "232121", "111323", "131123", "131321", "112313", "132113", "132311", "211313",
    "231113", "231311", "112133", "112331", "132131", "113123", "113321", "133121",
    "313121", "211331", "231131", "213113", "213311", "213131", "311123", "311321",
    "331121", "312113", "312311", "332111", "314111", "221411", "431111", "111224",
    "111422", "121124", "121421", "141122", "141221", "112214", "112412", "122114",
    "122411", "142112", "142211", "241211", "221114", "413111", "241112", "134111",
    "111242", "121142", "121241", "114212", "124112", "124211", "411212", "421112",
    "421211", "212141", "214121", "412121", "111143", "111341", "131141", "114113",
    "114311", "411113", "411311", "113141", "114131", "311141", "411131", "211412",
    "211214", "211232", "2331112",
)
_CODE128_START_B = 104
_CODE128_STOP = 106


def encode_code128(text: str) -> list[bool]:
    """Return a 1D Code 128B module list (True = black bar, False = white space).

    Printable ASCII 32..126 is encoded directly; any non-ASCII character is encoded as '?'
    so arbitrary SKU strings never fail (use QR mode for full Unicode SKUs).
    """
    codes = [_CODE128_START_B]
    for ch in text:
        o = ord(ch)
        codes.append(o - 32 if 32 <= o <= 126 else ord("?") - 32)
    checksum = codes[0]
    for idx, val in enumerate(codes[1:], start=1):
        checksum += idx * val
    codes.append(checksum % 103)
    codes.append(_CODE128_STOP)

    modules: list[bool] = []
    for code in codes:
        dark = True
        for w in _CODE128_PATTERNS[code]:
            modules.extend([dark] * int(w))
            dark = not dark
    return modules


# ---------------------------------------------------------------------------
# Font & text helpers
# ---------------------------------------------------------------------------

def _load_font(size: int, *, bold: bool = False) -> ImageFont.FreeTypeFont:
    size = max(8, int(round(size)))
    paths = _FONT_BOLD if bold else _FONT_REGULAR
    for path in paths:
        if Path(path).is_file():
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default(size=size)


def _text_width(draw: ImageDraw.ImageDraw, text: str, font) -> float:
    if not text:
        return 0.0
    box = draw.textbbox((0, 0), text, font=font)
    return float(box[2] - box[0])


def _fit_font_size(draw: ImageDraw.ImageDraw, text: str, max_width: float,
                   start_size: int, min_size: int, *, bold: bool = False):
    size = start_size
    while size > min_size:
        font = _load_font(size, bold=bold)
        if _text_width(draw, text, font) <= max_width:
            return font
        size -= 1
    return _load_font(min_size, bold=bold)


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font, max_width: float,
               max_lines: int) -> list[str]:
    """Word-wrap text into at most max_lines lines, breaking long tokens if needed."""
    words = text.split()
    if not words:
        return []
    lines: list[str] = []
    current = ""

    def flush(line: str):
        if line:
            lines.append(line)

    for word in words:
        candidate = f"{current} {word}".strip()
        if _text_width(draw, candidate, font) <= max_width:
            current = candidate
            continue
        if current:
            flush(current)
            current = ""
            if len(lines) >= max_lines:
                break
        if _text_width(draw, word, font) <= max_width:
            current = word
        else:
            # Break a single overlong token across characters
            chunk = ""
            for ch in word:
                if _text_width(draw, chunk + ch, font) <= max_width or not chunk:
                    chunk += ch
                else:
                    flush(chunk)
                    chunk = ch
                    if len(lines) >= max_lines:
                        chunk = ""
                        break
            current = chunk
        if len(lines) >= max_lines:
            current = ""
            break
    if current and len(lines) < max_lines:
        flush(current)

    # If text was truncated and the last line overflows, trim with an ellipsis
    joined = " ".join(lines)
    if len(joined) < len(" ".join(words)) and lines:
        last = lines[-1]
        while last and _text_width(draw, last + "…", font) > max_width:
            last = last[:-1].rstrip()
        if last:
            lines[-1] = last + "…"
    return lines[:max_lines]


def _draw_code_in_box(img: Image.Image, draw: ImageDraw.ImageDraw,
                      box: tuple[int, int, int, int], payload: str,
                      code_type: str, border_px: int):
    x0, y0, x1, y1 = box
    draw.rectangle([x0, y0, x1, y1], outline=(0, 0, 0), width=border_px)
    if not payload:
        return

    inner_pad = max(border_px * 2, int(round((y1 - y0) * 0.08)))
    ix0, iy0 = x0 + inner_pad, y0 + inner_pad
    ix1, iy1 = x1 - inner_pad, y1 - inner_pad
    avail_w = max(1, ix1 - ix0)
    avail_h = max(1, iy1 - iy0)

    if code_type == "barcode":
        modules = encode_code128(payload)
        quiet = 10
        total_w = len(modules) + 2 * quiet
        scale = max(1, avail_w // total_w)
        bar_w = total_w * scale
        bar_h = max(1, int(round(avail_h * 0.85)))
        if bar_w <= avail_w:
            # Crisp integer-width bars
            bar_img = Image.new("RGB", (bar_w, bar_h), (255, 255, 255))
            bdraw = ImageDraw.Draw(bar_img)
            for idx, dark in enumerate(modules):
                if dark:
                    bx = (quiet + idx) * scale
                    bdraw.rectangle([bx, 0, bx + scale - 1, bar_h - 1], fill=(0, 0, 0))
        else:
            # Very long SKU: draw at 1px/module then nearest-neighbor fit into box
            raw = Image.new("RGB", (total_w, bar_h), (255, 255, 255))
            rdraw = ImageDraw.Draw(raw)
            for idx, dark in enumerate(modules):
                if dark:
                    rdraw.line([(quiet + idx, 0), (quiet + idx, bar_h - 1)], fill=(0, 0, 0))
            bar_img = raw.resize((avail_w, bar_h), Image.Resampling.NEAREST)
        px = ix0 + (avail_w - bar_img.width) // 2
        py = iy0 + (avail_h - bar_img.height) // 2
        img.paste(bar_img, (px, py))
        return

    if code_type != "qr":
        raise ValueError(f"Unknown code_type {code_type!r}: expected 'qr' or 'barcode'")

    matrix = encode_qr(payload)
    n = len(matrix)
    quiet = 2  # Box padding already provides generous white quiet zone around the QR
    total = n + 2 * quiet
    side_avail = min(avail_w, avail_h)
    scale = max(1, side_avail // total)
    qr_side = total * scale
    qr_img = Image.new("RGB", (qr_side, qr_side), (255, 255, 255))
    qdraw = ImageDraw.Draw(qr_img)
    for r, row in enumerate(matrix):
        y = (quiet + r) * scale
        for c, dark in enumerate(row):
            if dark:
                x = (quiet + c) * scale
                qdraw.rectangle([x, y, x + scale - 1, y + scale - 1], fill=(0, 0, 0))
    if qr_side > side_avail:
        qr_img = qr_img.resize((side_avail, side_avail), Image.Resampling.NEAREST)
    px = ix0 + (avail_w - qr_img.width) // 2
    py = iy0 + (avail_h - qr_img.height) // 2
    img.paste(qr_img, (px, py))


# ---------------------------------------------------------------------------
# Public sticker & PDF rendering API
# ---------------------------------------------------------------------------

def _normalize_car(car) -> tuple[list[tuple[str, str]], str]:
    """Return (structured_rows, fallback_line) from a car dict or single-line string."""
    if not car:
        return [], ""
    if isinstance(car, str):
        cleaned = " ".join(car.split())
        return [], cleaned
    if isinstance(car, dict):
        rows = []
        for key, label in CAR_FIELDS:
            val = car.get(key)
            if val is None and key == "color_code":
                val = car.get("colour_code")
            val_str = " ".join(str(val).split()) if val is not None else ""
            if val_str:
                rows.append((label, val_str))
        return rows, ""
    return [], " ".join(str(car).split())


def render_sticker(
    part: dict,
    *,
    width_mm: float = DEFAULT_WIDTH_MM,
    height_mm: float = DEFAULT_HEIGHT_MM,
    dpi: int = DEFAULT_DPI,
    code_type: str = "qr",
    code_payload: str | None = None,
) -> Image.Image:
    """Render one part sticker as a Pillow RGB Image matching the owner's layout."""
    if width_mm <= 0 or height_mm <= 0 or dpi <= 0:
        raise ValueError("width_mm, height_mm and dpi must be positive")

    w = max(100, int(round(width_mm / 25.4 * dpi)))
    h = max(60, int(round(height_mm / 25.4 * dpi)))

    img = Image.new("RGB", (w, h), (255, 255, 255))
    draw = ImageDraw.Draw(img)

    sku = "" if part.get("sku") is None else str(part.get("sku"))
    part_number = " ".join(str(part.get("part_number") or "").split())
    part_name = " ".join(str(part.get("part_name") or "").split())
    payload = sku if code_payload is None else str(code_payload)

    # Proportions matching the owner's uploaded template
    margin_x = int(round(w * 0.04))
    margin_y = int(round(h * 0.07))
    border_px = max(2, int(round(min(w, h) * 0.008)))

    # Top-left QR / Barcode box
    box_x0 = margin_x
    box_y0 = margin_y
    box_x1 = int(round(w * 0.41))
    box_y1 = int(round(h * 0.48))
    _draw_code_in_box(img, draw, (box_x0, box_y0, box_x1, box_y1), payload, code_type, border_px)

    # Right column: car details (top to bottom)
    right_x = int(round(w * 0.46))
    right_w = w - right_x - margin_x
    right_y = margin_y + int(round(h * 0.01))
    car_rows, car_line = _normalize_car(part.get("car"))

    car_font_size = max(10, int(round(h * 0.056)))
    car_min_size = max(8, int(round(h * 0.036)))
    car_line_step = int(round(h * 0.074))

    if car_rows:
        y = right_y
        for label, value in car_rows:
            line = f"{label}: {value}"
            font = _fit_font_size(draw, line, right_w, car_font_size, car_min_size, bold=False)
            label_font = _load_font(font.size, bold=True)
            prefix = f"{label}: "
            pw = _text_width(draw, prefix, label_font)
            if pw + _text_width(draw, value, font) <= right_w:
                draw.text((right_x, y), prefix, fill=(0, 0, 0), font=label_font)
                draw.text((right_x + pw, y), value, fill=(0, 0, 0), font=font)
            else:
                draw.text((right_x, y), line, fill=(0, 0, 0), font=font)
            y += car_line_step
        car_bottom_y = y
    elif car_line:
        font = _load_font(max(10, int(round(h * 0.068))), bold=True)
        wrapped = _wrap_text(draw, car_line, font, right_w, max_lines=5)
        y = right_y
        step = int(round(font.size * 1.32))
        for line in wrapped:
            draw.text((right_x, y), line, fill=(0, 0, 0), font=font)
            y += step
        car_bottom_y = y
    else:
        car_bottom_y = right_y

    # Bottom-left block: SKU, Part Number, Part Name (below the QR/Barcode box)
    left_x = box_x0 + int(round(w * 0.01))
    # SKU and Part Number stay cleanly in the left column unless the right column ends above them.
    sku_y = box_y1 + int(round(h * 0.07))
    sku_max_w = (right_x - left_x - int(round(w * 0.02))) if car_bottom_y > sku_y else (w - left_x - margin_x)

    sku_font_start = max(11, int(round(h * 0.070)))
    sku_font_min = max(9, int(round(h * 0.040)))
    sku_text = f"SKU: {sku}" if sku else "SKU:"
    sku_font = _fit_font_size(draw, sku_text, sku_max_w, sku_font_start, sku_font_min, bold=True)
    draw.text((left_x, sku_y), sku_text, fill=(0, 0, 0), font=sku_font)

    # Part Number line (blank if missing)
    pn_y = sku_y + int(round(h * 0.115))
    pn_max_w = (right_x - left_x - int(round(w * 0.02))) if car_bottom_y > pn_y else (w - left_x - margin_x)
    if part_number:
        pn_font = _fit_font_size(
            draw, part_number, pn_max_w,
            max(10, int(round(h * 0.066))), max(9, int(round(h * 0.040))), bold=False,
        )
        draw.text((left_x, pn_y), part_number, fill=(0, 0, 0), font=pn_font)

    # Part Name line (wraps up to 2 lines cleanly across the bottom; blank if missing)
    name_y = pn_y + int(round(h * 0.115))
    name_max_w = (right_x - left_x - int(round(w * 0.02))) if car_bottom_y > name_y else (w - left_x - margin_x)
    if part_name:
        name_font = _load_font(max(10, int(round(h * 0.064))), bold=True)
        lines = _wrap_text(draw, part_name, name_font, name_max_w, max_lines=2)
        if len(lines) == 2 and name_y + int(round(name_font.size * 2.2)) > h - margin_y // 2:
            name_font = _load_font(max(9, int(round(h * 0.052))), bold=True)
            lines = _wrap_text(draw, part_name, name_font, name_max_w, max_lines=2)
        step = int(round(name_font.size * 1.22))
        for i, line in enumerate(lines):
            draw.text((left_x, name_y + i * step), line, fill=(0, 0, 0), font=name_font)

    return img


def write_stickers_pdf(
    parts: list[dict],
    output_path,
    *,
    width_mm: float = DEFAULT_WIDTH_MM,
    height_mm: float = DEFAULT_HEIGHT_MM,
    dpi: int = DEFAULT_DPI,
    code_type: str = "qr",
) -> Path:
    """Render every part in parts (in order) into a multi-page PDF, one sticker per page."""
    if not parts:
        raise ValueError("Cannot write a sticker PDF with no parts")
    pages = [
        render_sticker(
            part,
            width_mm=width_mm,
            height_mm=height_mm,
            dpi=dpi,
            code_type=code_type,
        )
        for part in parts
    ]
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    pages[0].save(
        out,
        format="PDF",
        resolution=float(dpi),
        save_all=True,
        append_images=pages[1:],
    )
    return out
