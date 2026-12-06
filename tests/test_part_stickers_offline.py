#!/usr/bin/env python3
"""Offline checks for the sticker layout, SKU preservation and printable PDF."""

import re
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "partid"))
sys.path.insert(0, str(ROOT / "discordbot"))
import folders as fo  # noqa: E402
import part_stickers as ps  # noqa: E402


def read_code128(row):
    """The text held by a Code 128B barcode, read back from one row of pixels across it."""
    widths, dark, run = [], row[0] < 128, 0
    for pixel in row:
        if (pixel < 128) == dark:
            run += 1
        else:
            widths.append((dark, run))
            dark, run = not dark, 1
    widths.append((dark, run))
    bars = [run for _, run in widths[1:-1]]  # drop the white quiet zones at both ends
    assert widths[0][0] is False and widths[-1][0] is False and widths[1][0] is True
    module = min(bars)
    assert all(run % module == 0 for run in bars), "bars are not whole modules"
    digits = "".join(str(run // module) for run in bars)
    symbols, i = [], 0
    while i < len(digits):
        if digits[i:] == ps._CODE128_PATTERNS[ps._CODE128_STOP]:
            symbols.append(ps._CODE128_STOP)
            break
        symbols.append(ps._CODE128_PATTERNS.index(digits[i:i + 6]))
        i += 6
    start, *data, check, stop = symbols
    assert start == ps._CODE128_START_B and stop == ps._CODE128_STOP
    assert (start + sum(k * v for k, v in enumerate(data, start=1))) % 103 == check
    return "".join(chr(v + 32) for v in data)


def read_qr(image, box):
    """The QR code's modules, read back from the middle of each module drawn inside box."""
    gray = image.convert("L").crop(box)
    width, height = gray.size
    dark = [(x, y) for y in range(height) for x in range(width) if gray.getpixel((x, y)) < 128]
    left, top = min(x for x, _ in dark), min(y for _, y in dark)
    right, bottom = max(x for x, _ in dark) + 1, max(y for _, y in dark) + 1
    count = None
    for size in range(21, 178, 4):
        if (right - left) % size == 0 and (bottom - top) % size == 0:
            count = size
            break
    assert count, "the QR code is not drawn on a whole-module grid"
    scale = (right - left) // count
    return [[gray.getpixel((left + c * scale + scale // 2, top + r * scale + scale // 2)) < 128
             for c in range(count)] for r in range(count)]


def main():
    part = {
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
            "colour_code": "NH700M",
        },
    }
    sticker = ps.render_sticker(part)
    assert sticker.size == (1181, 591)
    assert sticker.mode == "RGB"
    assert sticker.crop((65, 60, 460, 270)).convert("L").getextrema() == (0, 255)
    assert sticker.crop((540, 44, 1100, 540)).convert("L").getextrema() == (0, 255)

    # The codes scan back to the SKU exactly, spaces and symbols included.
    for sku in ("CRV-0042", "  Q184  /  A*B  ", "SKU-£5 / 日本語"):
        qr_sticker = ps.render_sticker(dict(part, sku=sku))
        assert read_qr(qr_sticker, (70, 50, 470, 275)) == ps.encode_qr(sku)
    for sku in ("CRV-0042", " a b~c{}| "):
        bar_sticker = ps.render_sticker(dict(part, sku=sku), code_type="barcode")
        row = [bar_sticker.getpixel((x, 160))[0] for x in range(60, 480)]
        assert read_code128(row) == sku

    width, height = 62, 40
    dpi = 203
    barcode = ps.render_sticker(part, width_mm=width, height_mm=height, dpi=dpi, code_type="barcode")
    assert barcode.size == (496, 320)
    # CRV-0042 has ten 3-bar symbols (start, eight characters and checksum), plus a 4-bar stop.
    scanline = [barcode.getpixel((x, 87))[0] for x in range(26, 195)]
    assert sum(left == 255 and right == 0 for left, right in zip(scanline, scanline[1:])) == 34

    # A linear barcode cannot fit the long SKU or encode the Unicode SKU at this size.
    # Both labels must use the same lossless QR image as explicitly requesting QR.
    for sku in ("ABCDEFGHIJ" * 10, "  SKU-£5 / 日本語  ", "A" * 220):
        changed = dict(part, sku=sku)
        options = {"width_mm": width, "height_mm": height, "dpi": dpi} if len(sku) < 200 else {}
        qr = ps.render_sticker(changed, **options)
        fallback = ps.render_sticker(changed, code_type="barcode", **options)
        assert fallback.tobytes() == qr.tobytes()
    with patch.object(ps, "encode_qr", wraps=ps.encode_qr) as qr:
        sku = "  Q184  /  A*B  "
        ps.render_sticker({"sku": sku})
        qr.assert_called_once_with(sku)

    # The reference layout keeps each field on its original line. Long text
    # shrinks within that line and the other fields stay in the same place.
    sku_bounds = (59, 325, 520, 393)
    name_bounds = (59, 461, 1134, 529)
    assert sticker.crop((520, 461, 620, 510)).convert("L").getextrema() == (0, 255)
    assert sticker.crop((545, 345, 1100, 460)).convert("L").getextrema() == (255, 255)
    long_sku = ps.render_sticker(dict(part, sku="W" * 70))
    long_name = ps.render_sticker(dict(part, part_name=part["part_name"] * 4))
    assert long_sku.crop(sku_bounds).convert("L").getextrema()[0] < 128
    assert long_name.crop(name_bounds).convert("L").getextrema()[0] < 128
    assert long_sku.crop((0, 393, 1181, 591)).tobytes() == sticker.crop((0, 393, 1181, 591)).tobytes()
    assert long_name.crop((0, 0, 1181, 461)).tobytes() == sticker.crop((0, 0, 1181, 461)).tobytes()

    null_part = {"sku": "EXPSKU-2", "car": "HONDA CR-V MK3 2008 2.2 DIESEL"}
    assert ps.render_sticker(null_part).size == sticker.size
    assert ps.render_sticker({}).size == sticker.size
    with patch.object(ps, "_FONT_REGULAR", ()), patch.object(ps, "_FONT_BOLD", ()):
        assert ps.render_sticker(null_part).size == sticker.size

    assert ps.stickers_pdf_name("Q1/2") == "Q1／2-stickers.pdf"
    assert ps.stickers_pdf_name(" Q 184 ") == " Q 184 -stickers.pdf"
    # The sticker PDF carries the folder name exactly as the spreadsheet's name does.
    for name in ("Q184", "Q1/2", " A\u00a0B\u200d ", "a:b*c?\"<>|\\", "SKU-£5 日本語", "x\ny"):
        assert ps.stickers_pdf_name(name) == fo.xlsx_name(name)[:-len(".xlsx")] + "-stickers.pdf"

    with tempfile.TemporaryDirectory(prefix="bear-stickers-test-") as folder:
        pdf_path = Path(folder) / ps.stickers_pdf_name("Q184")
        assert ps.write_stickers_pdf([part, null_part], pdf_path, width_mm=width, height_mm=height,
                                     dpi=dpi, code_type="barcode") == pdf_path
        pdf = pdf_path.read_bytes()
        assert pdf.startswith(b"%PDF-")
        dimensions = re.findall(rb"/MediaBox\s*\[\s*0\s+0\s+([\d.]+)\s+([\d.]+)\s*\]", pdf)
        assert len(dimensions) == 2
        for pdf_width, pdf_height in dimensions:
            assert abs(float(pdf_width) * 25.4 / 72 - width) < 0.01
            assert abs(float(pdf_height) * 25.4 / 72 - height) < 0.01
        assert b"/DCTDecode" not in pdf

        for parts, options in (([], {}), ([part], {"width_mm": 10, "dpi": 203}),
                               ([{}], {"code_type": "ean"})):
            try:
                ps.write_stickers_pdf(parts, pdf_path, **options)
            except ValueError:
                pass
            else:
                raise AssertionError("Invalid sticker request did not raise ValueError")
            assert pdf_path.read_bytes() == pdf
        with patch.object(Image.Image, "save", side_effect=OSError("disk full")):
            try:
                ps.write_stickers_pdf([part], pdf_path)
            except OSError:
                pass
            else:
                raise AssertionError("PDF write failure was swallowed")
            assert pdf_path.read_bytes() == pdf
            assert list(Path(folder).iterdir()) == [pdf_path]

    print("part stickers: all passed")


if __name__ == "__main__":
    main()
