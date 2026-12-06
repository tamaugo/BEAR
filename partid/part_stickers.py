"""Draw a printable sticker for each part and write one PDF for a folder."""

from pathlib import Path
from tempfile import NamedTemporaryFile

from PIL import Image, ImageDraw, ImageFont, features
import segno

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
    ("colour_code", "Colour Code"),
)

# Use the same portable filename look-alikes as the photo downloads.
_LOOK_ALIKE = str.maketrans({
    "\0": "\u2400", "/": "\uff0f", "\\": "\uff3c", ":": "\uff1a", "*": "\uff0a", "?": "\uff1f",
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
    safe = folder_name.translate(_LOOK_ALIKE)
    return f"{safe}-stickers.pdf"


def encode_qr(text: str) -> list[list[bool]]:
    """Encode the original SKU, with a UTF-8 indicator for non-ASCII text."""
    code = segno.make_qr(text, error="m", encoding="utf-8", eci=not text.isascii())
    return [[bool(module) for module in row] for row in code.matrix]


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
    """Encode printable ASCII as Code 128B."""
    if any(not 32 <= ord(char) <= 126 for char in text):
        raise ValueError("Code 128B cannot hold this SKU exactly. Use a QR code.")
    codes = [_CODE128_START_B, *(ord(char) - 32 for char in text)]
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


def _wrap_text(draw, text, font, width):
    """Wrap at spaces where possible, preserving every character."""
    for line in text.split("\n"):
        while _text_width(draw, line, font) > width:
            end = 1
            while end < len(line) and _text_width(draw, line[:end + 1], font) <= width:
                end += 1
            space = line.rfind(" ", 1, end)
            if space != -1:
                end = space + 1
            yield line[:end]
            line = line[end:]
        yield line


def _draw_text(draw, text, bounds, start_size, *, bold=False):
    if not text:
        return
    left, top, right, bottom = bounds
    for size in range(max(8, start_size), 7, -1):
        font = _load_font(size, bold=bold)
        rows = list(_wrap_text(draw, text, font, right - left))
        step = sum(font.getmetrics())
        if len(rows) * step > bottom - top:
            continue
        if any(_text_width(draw, row, font) > right - left for row in rows):
            continue
        for index, row in enumerate(rows):
            # Account for overhanging glyphs so neither edge is clipped.
            offset = font.getbbox(row)[0]
            draw.text((left - offset, top + index * step), row, fill="black", font=font)
        return
    raise ValueError("The sticker text does not fit. Use a larger label.")


def _barcode_image(payload, width, height):
    if any(not 32 <= ord(char) <= 126 for char in payload):
        return None
    modules = encode_code128(payload)
    quiet = 10
    scale = width // (len(modules) + 2 * quiet)
    if scale == 0:
        return None
    image = Image.new("RGB", ((len(modules) + 2 * quiet) * scale, height), "white")
    draw = ImageDraw.Draw(image)
    for index, dark in enumerate(modules, start=quiet):
        if dark:
            x = index * scale
            draw.rectangle((x, 0, x + scale - 1, height - 1), fill="black")
    return image


def _qr_image(payload, max_side):
    matrix = encode_qr(payload)
    quiet = 4
    modules = len(matrix) + 2 * quiet
    scale = max_side // modules
    if scale == 0:
        raise ValueError("The QR code does not fit. Use a larger label or higher printer resolution.")
    side = modules * scale
    image = Image.new("RGB", (side, side), "white")
    draw = ImageDraw.Draw(image)
    for row, values in enumerate(matrix, start=quiet):
        for column, dark in enumerate(values, start=quiet):
            if dark:
                x, y = column * scale, row * scale
                draw.rectangle((x, y, x + scale - 1, y + scale - 1), fill="black")
    return image


def _draw_code_in_box(image, draw, box, payload, code_type, border):
    left, top, right, bottom = box
    draw.rectangle(box, outline="black", width=border)
    if not payload:
        return

    padding = border + 1
    width, height = right - left - 2 * padding, bottom - top - 2 * padding
    code = _barcode_image(payload, width, height * 4 // 5) if code_type == "barcode" else None
    if code is None:
        code = _qr_image(payload, min(width, height))
    image.paste(code, (left + (right - left - code.width) // 2,
                       top + (bottom - top - code.height) // 2))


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
            if val is None and key == "colour_code":
                val = car.get("color_code")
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
) -> Image.Image:
    """Render one sticker. Barcode mode uses QR if Code 128B cannot hold the SKU."""
    if code_type not in ("qr", "barcode"):
        raise ValueError(f"Unknown code_type {code_type!r}: expected 'qr' or 'barcode'")
    if width_mm <= 0 or height_mm <= 0 or dpi <= 0:
        raise ValueError("width_mm, height_mm and dpi must be positive")

    width = round(width_mm / 25.4 * dpi)
    height = round(height_mm / 25.4 * dpi)
    if width < 100 or height < 60:
        raise ValueError("Use a label size and printer resolution of at least 100 × 60 pixels.")

    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    sku = "" if part.get("sku") is None else str(part["sku"])
    part_number = " ".join(str(part.get("part_number") or "").split())
    part_name = " ".join(str(part.get("part_name") or "").split())

    left = round(width * 0.04)
    left_edge = round(width * 0.43)
    right = round(width * 0.46)
    right_edge = width - left
    top = round(height * 0.07)
    border = max(1, round(min(width, height) * 0.008))
    _draw_code_in_box(image, draw, (left, top, round(width * 0.41), round(height * 0.48)),
                      sku, code_type, border)

    car_rows, car_line = _normalize_car(part.get("car"))
    if car_rows:
        for index, (label, value) in enumerate(car_rows):
            row_top = top + round(height * 0.12 * index)
            row_bottom = top + round(height * 0.12 * (index + 1))
            _draw_text(draw, f"{label}: {value}", (right, row_top, right_edge, row_bottom),
                       round(height * 0.056))
    elif car_line:
        _draw_text(draw, car_line, (right, top, right_edge, round(height * 0.93)),
                   round(height * 0.068), bold=True)

    sku_top, number_top, name_top, bottom = (round(height * share) for share in (0.51, 0.72, 0.82, 0.96))
    _draw_text(draw, f"SKU: {sku}" if sku else "SKU:", (left, sku_top, left_edge, number_top),
               round(height * 0.070), bold=True)
    _draw_text(draw, part_number, (left, number_top, left_edge, name_top), round(height * 0.066))
    _draw_text(draw, part_name, (left, name_top, left_edge, bottom), round(height * 0.064), bold=True)
    return image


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
    pages = []
    for part in parts:
        image = render_sticker(part, width_mm=width_mm, height_mm=height_mm, dpi=dpi, code_type=code_type)
        # Keep narrow bars and QR modules lossless through the PDF writer.
        page = image.convert("1", dither=Image.Dither.NONE)
        if not features.check("libtiff"):
            page = page.convert("RGB").quantize(colors=2, dither=Image.Dither.NONE)
        pages.append(page)

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    first, *rest = pages
    exact_dpi = (first.width * 25.4 / width_mm, first.height * 25.4 / height_mm)
    with NamedTemporaryFile(dir=out.parent, suffix=".pdf", delete=False) as temporary:
        temporary_path = Path(temporary.name)
    try:
        first.save(temporary_path, format="PDF", dpi=exact_dpi, save_all=True, append_images=rest,
                   title=out.stem)
        temporary_path.replace(out)
    finally:
        temporary_path.unlink(missing_ok=True)
    return out
