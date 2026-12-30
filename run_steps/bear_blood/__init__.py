"""Optional Blood routines. Load the local build once, only when explicitly enabled."""
import os
from pathlib import Path

enabled = os.environ.get("BEAR_BLOOD") == "on"
if enabled:
    import ctypes

    try:
        lib = ctypes.CDLL(str(Path(__file__).with_name("bear.so")))
    except OSError as error:
        raise RuntimeError("Build BEAR's Blood library first (docs/blood.md) or unset BEAR_BLOOD") from error
    lib.blood_last_trap_code.argtypes = []
    lib.blood_last_trap_code.restype = ctypes.c_int32


def routine(name):
    if not enabled:
        return None
    fn = getattr(lib, "bear_" + name)
    fn.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t]
    fn.restype = ctypes.c_uint64
    return fn


def call(fn, data, size):
    """Blood borrows the input. Each caller owns its output, even across threads."""
    buf = bytearray(size)
    written = fn(data, len(data), ctypes.addressof(ctypes.c_char.from_buffer(buf)), size)
    if lib.blood_last_trap_code() or written > size:
        raise RuntimeError(f"Blood failed in {fn.__name__}")
    if not written:
        return None
    del buf[written:]
    return buf


_matches = routine("matches")
_prices = routine("prices")


def matches(needle, texts):
    # Python's upper() can expand a letter into several characters.
    if not needle or not needle.isascii() or not all(map(str.isascii, texts)):
        return None
    data = (needle + "\0" + "\0".join(texts) + "\0").encode()
    return call(_matches, data, len(texts))


def price_group(pool):
    values = [item["price"]["value"] for item, _ in pool]
    if not all(isinstance(v, str) and v.isascii() for v in values):
        return None
    result = call(_prices, "\0".join(values).encode(), 8 + len(pool))
    if result is None:
        return None
    return int.from_bytes(result[:8], "little") / 100, [
        item for (item, _), keep in zip(pool, result[8:], strict=True) if keep]


_fit = routine("fit")
_split_titles = routine("split_titles")


def fit(car, part, limit, ranks):
    if len(ranks) > 9:  # each field starts with a single digit
        return None
    fields = [str(limit), part]
    fields.extend(ranks.get(name, "0") + value for name, value in car)
    if any("\0" in field or not field for field in fields):
        return None
    data = "\0".join(fields).encode()
    result = call(_fit, data, len(data))
    return result.decode() if result else None


def split_titles(titles, fallback):
    """Keep remarks, copy numbers and unusual spacing with the full parser."""
    data = "\0".join(titles).encode()
    if data.count(b"\0") != len(titles) - 1:
        return [fallback(s) for s in titles]
    result = call(_split_titles, data, len(data) + 3 * len(titles))
    if not result:
        return [fallback(s) for s in titles]
    words = result.decode().split("\0")
    if len(words) != 3 * len(titles) + 1:
        return [fallback(s) for s in titles]
    return [(words[i], words[i+1], words[i+2]) if words[i] else fallback(title)
            for i, title in zip(range(0, len(words)-1, 3), titles, strict=True)]


_sheet = routine("sheet")


def sheet(lines):
    data = "".join(lines).encode()
    if data.count(b"\0") != len(lines) * 5:
        return None
    # Excessive XML escaping can exceed the estimate. Use the Python writer then.
    result = call(_sheet, data, len(data) + 425 * len(lines))
    return result.decode() if result else None
