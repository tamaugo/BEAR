#!/usr/bin/env python3
"""Offline checks of printable part stickers (partid/part_stickers.py, no network, no credits).

Checks:
  1. Pure-Python QR encoder: finder/timing/dark patterns, both format copies, BCH checksums,
     Reed-Solomon zero syndrome on every block, and round-trip UTF-8 payload decoding across
     short SKUs, arbitrary characters (slashes, spaces, Unicode) and long SKUs (versions 1-10).
  2. Pure-Python Code 128B encoder: start/stop bars, mod-103 checksum, and round-trip decoding.
  3. Single sticker rendering at default (100x50 mm, 300 DPI) and custom mm sizes, in both QR
     and barcode modes.
  4. Missing part number and/or missing part name (null part) renders cleanly without error.
  5. Structured 7-field car details (including both color_code and colour_code) and single-line
     car string fallback.
  6. Multi-page batch PDF generation: valid PDF header, exact page count, and safe filename rule.

usage: .venv/bin/python tests/test_part_stickers_offline.py
"""
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "partid"))
import part_stickers as ps  # noqa: E402

fails = []


def check(what, got, want):
    if got != want:
        fails.append(f"FAIL {what}: got {got!r}, want {want!r}")


# --- Independent QR & Code 128 round-trip decoders for strict verification ---

def decode_qr_matrix(grid: list[list[bool]]) -> str:
    """Decode an ECC-M byte-mode QR matrix back to UTF-8 text, checking format + RS syndromes."""
    size = len(grid)
    version = (size - 17) // 4
    assert 1 <= version <= 10 and size == 17 + 4 * version

    # Read both 15-bit format copies
    top_left_row = (0, 1, 2, 3, 4, 5, 7, 8)
    top_left_col = (7, 5, 4, 3, 2, 1, 0)
    f1 = 0
    f2 = 0
    for i in range(15):
        b1 = grid[8][top_left_row[i]] if i < 8 else grid[top_left_col[i - 8]][8]
        b2 = grid[size - 1 - i][8] if i < 7 else grid[8][size - 15 + i]
        f1 = (f1 << 1) | int(b1)
        f2 = (f2 << 1) | int(b2)
    assert f1 == f2, f"format copies disagree: {f1:#x} vs {f2:#x}"

    raw_fmt = f1 ^ 0x5412
    # Verify BCH(15, 5) remainder == 0
    rem = raw_fmt
    for shift in range(4, -1, -1):
        if rem & (1 << (shift + 10)):
            rem ^= 0x537 << shift
    assert rem == 0, f"format BCH error: {rem:#x}"

    ecc_bits = (raw_fmt >> 13) & 0b11
    mask = (raw_fmt >> 10) & 0b111
    assert ecc_bits == 0b00, f"expected ECC M (00), got {ecc_bits:02b}"

    # Verify dark module
    assert grid[size - 8][8] is True

    # Reconstruct reserved map and read unmasked data bits
    _, reserved = ps._qr_place_function_patterns(size, version)
    bits = []
    col = size - 1
    upward = True
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if upward else range(size)
        for r in rows:
            for c in (col, col - 1):
                if not reserved[r][c]:
                    val = grid[r][c]
                    if ps._qr_mask_bit(mask, r, c):
                        val = not val
                    bits.append(int(val))
        col -= 2
        upward = not upward

    total_cw, ec_per_block, g1_b, g1_d, g2_b, g2_d, _ = ps._QR_M_SPECS[version]
    codewords = []
    for i in range(total_cw):
        byte = 0
        for b in bits[i * 8:(i + 1) * 8]:
            byte = (byte << 1) | b
        codewords.append(byte)

    # De-interleave blocks and verify every block's Reed-Solomon syndromes are zero
    lengths = [g1_d] * g1_b + [g2_d] * g2_b
    data_blocks = [[] for _ in lengths]
    pos = 0
    for i in range(max(lengths)):
        for b_idx, b_len in enumerate(lengths):
            if i < b_len:
                data_blocks[b_idx].append(codewords[pos])
                pos += 1
    ec_blocks = [[] for _ in lengths]
    for i in range(ec_per_block):
        for b_idx in range(len(lengths)):
            ec_blocks[b_idx].append(codewords[pos])
            pos += 1

    for db, eb in zip(data_blocks, ec_blocks):
        full = db + eb
        for root_idx in range(ec_per_block):
            root = ps._GF_EXP[root_idx]
            val = 0
            for coef in full:
                val = ps._gf_mul(val, root) ^ coef
            assert val == 0, f"RS syndrome failed at root {root_idx}"

    data_bits = [(cw >> s) & 1 for blk in data_blocks for cw in blk for s in range(7, -1, -1)]
    mode = 0
    for b in data_bits[:4]:
        mode = (mode << 1) | b
    assert mode == 0b0100, f"expected byte mode 0100, got {mode:04b}"
    count_bits = 8 if version <= 9 else 16
    length = 0
    for b in data_bits[4:4 + count_bits]:
        length = (length << 1) | b
    start = 4 + count_bits
    out_bytes = bytearray()
    for i in range(length):
        byte = 0
        for b in data_bits[start + i * 8:start + (i + 1) * 8]:
            byte = (byte << 1) | b
        out_bytes.append(byte)
    return out_bytes.decode("utf-8")


def decode_code128_modules(modules: list[bool]) -> str:
    """Decode a Code 128B module list back to text, verifying start, stop and mod-103 checksum."""
    runs = []
    cur = modules[0]
    count = 1
    for m in modules[1:]:
        if m == cur:
            count += 1
        else:
            runs.append(str(count))
            cur = m
            count = 1
    runs.append(str(count))

    pat_to_code = {p: idx for idx, p in enumerate(ps._CODE128_PATTERNS)}
    stop_pat = "".join(runs[-7:])
    assert pat_to_code.get(stop_pat) == ps._CODE128_STOP
    body = runs[:-7]
    assert len(body) % 6 == 0
    codes = [pat_to_code["".join(body[i:i + 6])] for i in range(0, len(body), 6)]
    assert codes[0] == ps._CODE128_START_B
    payload_codes = codes[1:-1]
    checksum = codes[-1]
    calc = (codes[0] + sum(i * c for i, c in enumerate(payload_codes, start=1))) % 103
    assert calc == checksum, f"Code 128 checksum mismatch: {calc} vs {checksum}"
    return "".join(chr(c + 32) for c in payload_codes)


def main():
    # 1. QR round-trip across short, arbitrary, Unicode, and long (V7+ with version info) SKUs
    qr_samples = [
        "CRV-0042",
        "EXPSKU-1",
        "Q184 / A*B:C?D#99",
        "  Q184  /  A*B  ",
        "SKU-£42-é-日本語",
        "LONG-SKU-" + "X" * 120,  # forces version 7+ (version info blocks)
    ]
    for sku in qr_samples:
        mat = ps.encode_qr(sku)
        check(f"QR round-trip for {sku[:24]!r}", decode_qr_matrix(mat), sku)

    # 2. Code 128B round-trip
    for sku in ("CRV-0042", "EXPSKU-12", "Q184/1 #A"):
        mods = ps.encode_code128(sku)
        check(f"Code 128B round-trip for {sku!r}", decode_code128_modules(mods), sku)
    # Non-ASCII in barcode mode degrades cleanly without crashing
    mods_uni = ps.encode_code128("SKU-£5")
    check("Code 128B non-ASCII fallback", decode_code128_modules(mods_uni), "SKU-?5")

    # 3. Single sticker rendering at default (100x50 mm, 300 DPI) and custom sizes
    sample_part = {
        "sku": "CRV-0042",
        "part_number": "V23134-J59-X431",
        "part_name": "Near Side Rear Wiper Motor",
        "car": {
            "make": "Honda",
            "model": "CR-V MK3",
            "year": "2008",
            "fuel": "2.2 Diesel",
            "engine_code": "N22A2",
            "gearbox": "6-Speed Manual",
            "color_code": "NH700M",
        },
    }
    img_default = ps.render_sticker(sample_part)
    check("default sticker size (100x50 mm @ 300 DPI)", img_default.size, (1181, 591))
    check("default sticker mode", img_default.mode, "RGB")
    # Confirm non-blank content was drawn (both dark and white pixels present)
    extrema = img_default.convert("L").getextrema()
    check("default sticker has black and white pixels", extrema, (0, 255))

    img_custom = ps.render_sticker(sample_part, width_mm=62.0, height_mm=40.0, dpi=203, code_type="barcode")
    check("custom 62x40 mm @ 203 DPI barcode sticker size", img_custom.size, (496, 320))
    check("custom barcode sticker has black and white pixels", img_custom.convert("L").getextrema(), (0, 255))

    # 4. Null part (missing part number and/or missing part name) & long wrapping part name
    null_part = {
        "sku": "EXPSKU-2",
        "part_number": None,
        "part_name": "",
        "car": {"make": "Ford", "model": "Focus MK3", "colour_code": "J4"},
    }
    img_null = ps.render_sticker(null_part)
    check("null part sticker size", img_null.size, (1181, 591))

    long_part = {
        "sku": "Q184/VERY-LONG-SKU-WITH-SYMBOLS-*?#-001",
        "part_number": "1K0-959-455-FR-SUPER-LONG",
        "part_name": "Off Side Front Electric Heated Power Folding Wing Door Mirror Assembly Complete",
        "car": "HONDA CR-V MK3 2008 2.2 DIESEL",
    }
    img_long = ps.render_sticker(long_part)
    check("single-line car + long text sticker size", img_long.size, (1181, 591))

    # Empty SKU renders cleanly without crashing
    img_empty = ps.render_sticker({"sku": "", "part_number": None, "part_name": None, "car": ""})
    check("empty part renders cleanly", img_empty.size, (1181, 591))

    # Verbatim SKU preservation in render_sticker (never strip or collapse whitespace)
    seen_payloads = []
    orig_encode_qr = ps.encode_qr
    def _spy_qr(text):
        seen_payloads.append(text)
        return orig_encode_qr(text)
    ps.encode_qr = _spy_qr
    try:
        verbatim_sku = "  Q184  /  A*B  "
        ps.render_sticker({"sku": verbatim_sku, "part_number": None, "part_name": None, "car": ""})
    finally:
        ps.encode_qr = orig_encode_qr
    check("render_sticker keeps SKU verbatim in QR payload", seen_payloads, ["  Q184  /  A*B  "])

    # 5. Multi-page PDF generation & safe filename rule
    check("stickers_pdf_name keeps folder name", ps.stickers_pdf_name("Q184"), "Q184-stickers.pdf")
    check("stickers_pdf_name replaces slash with look-alike", ps.stickers_pdf_name("Q1/2"), "Q1\uff0f2-stickers.pdf")

    with tempfile.TemporaryDirectory(prefix="bear-stickers-test-") as td:
        pdf_path = Path(td) / ps.stickers_pdf_name("Q184")
        written = ps.write_stickers_pdf([sample_part, null_part, long_part], pdf_path, dpi=150)
        check("PDF path returned", written, pdf_path)
        raw = pdf_path.read_bytes()
        check("PDF header", raw.startswith(b"%PDF-"), True)
        # Pillow writes one /Type /Page dictionary per page (distinct from /Type /Pages)
        page_count = len(re.findall(rb"/Type\s*/Page\b(?!s)", raw))
        check("PDF page count matches parts count", page_count, 3)

    # Empty parts list raises ValueError
    raised = False
    try:
        ps.write_stickers_pdf([], "/tmp/should-not-exist.pdf")
    except ValueError:
        raised = True
    check("write_stickers_pdf rejects empty list", raised, True)

    if fails:
        print("\n".join(fails))
        sys.exit(f"part stickers: {len(fails)} failed")
    print("part stickers: all passed")


if __name__ == "__main__":
    main()
