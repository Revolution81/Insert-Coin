"""
Small strict CBOR (RFC 8949) for the Coinkite card protocol: unsigned and
negative ints, byte and text strings, arrays, maps, true/false/null.
Indefinite lengths are read too (a real TAPSIGNER's first reply used one,
9 Dec); nesting and sizes capped: replies come from an NFC card, which isn't
trusted.
"""
from __future__ import annotations

MAX_ITEMS = 256
MAX_DEPTH = 8


class CBORError(ValueError):
    pass


def _head(major: int, n: int) -> bytes:
    if n < 24:
        return bytes([major << 5 | n])
    for ai, size in ((24, 1), (25, 2), (26, 4), (27, 8)):
        if n < 1 << (8 * size):
            return bytes([major << 5 | ai]) + n.to_bytes(size, "big")
    raise CBORError("value too big")


def encode(v) -> bytes:
    if v is False:
        return b"\xf4"
    if v is True:
        return b"\xf5"
    if v is None:
        return b"\xf6"
    if isinstance(v, int):
        return _head(0, v) if v >= 0 else _head(1, -1 - v)
    if isinstance(v, (bytes, bytearray)):
        return _head(2, len(v)) + bytes(v)
    if isinstance(v, str):
        raw = v.encode()
        return _head(3, len(raw)) + raw
    if isinstance(v, (list, tuple)):
        return _head(4, len(v)) + b"".join(encode(x) for x in v)
    if isinstance(v, dict):
        return _head(5, len(v)) + b"".join(encode(k) + encode(x) for k, x in v.items())
    raise CBORError(f"can't encode {type(v).__name__}")


BREAK = object()


def decode(data: bytes):
    data = bytes(data)
    try:
        v, pos = _dec(data, 0, 0)
    except CBORError as e:
        # where it went wrong, for the boot log: an offset and one byte,
        # never the reply itself
        at = getattr(e, "pos", None)
        if at is not None and not getattr(e, "placed", False):
            b = f" (0x{data[at]:02x})" if at < len(data) else ""
            e.args = (f"{e.args[0]} at byte {at} of {len(data)}{b}",)
            e.placed = True
        raise
    if v is BREAK:
        raise CBORError("stray break")
    if pos != len(data):
        raise CBORError(f"trailing bytes at byte {pos} of {len(data)}")
    return v


def _fail(msg: str, pos: int):
    e = CBORError(msg)
    e.pos = pos
    raise e


def _indefinite(data: bytes, pos: int, depth: int, major: int):
    """Items until the break byte (0xff)."""
    items, start = [], pos - 1
    while True:
        if len(items) > 2 * MAX_ITEMS:
            _fail("too many items", start)
        v, pos = _dec(data, pos, depth + 1)
        if v is BREAK:
            break
        items.append(v)
    if major in (2, 3):
        want = bytes if major == 2 else str
        if not all(isinstance(x, want) for x in items):
            _fail("bad string chunk", start)
        return (b"" if major == 2 else "").join(items), pos
    if major == 4:
        return items, pos
    if len(items) % 2:
        _fail("odd map", start)
    out = {}
    for k, v in zip(items[::2], items[1::2]):
        if not isinstance(k, (str, int)):
            _fail("bad map key", start)
        out[k] = v
    return out, pos


def _dec(data: bytes, pos: int, depth: int):
    if depth > MAX_DEPTH:
        _fail("nested too deep", pos)
    if pos >= len(data):
        _fail("truncated", pos)
    ib = data[pos]
    major, ai = ib >> 5, ib & 31
    pos += 1
    if major == 7:
        simple = {20: False, 21: True, 22: None}
        if ai in simple:
            return simple[ai], pos
        if ai == 31 and depth:
            return BREAK, pos
        _fail("unsupported simple value", pos - 1)
    if ai == 31 and major in (2, 3, 4, 5):
        return _indefinite(data, pos, depth, major)
    if ai < 24:
        n = ai
    elif ai in (24, 25, 26, 27):
        size = 1 << (ai - 24)
        if pos + size > len(data):
            _fail("truncated", pos)
        n = int.from_bytes(data[pos:pos + size], "big")
        pos += size
    else:
        _fail("bad length", pos - 1)
    if major == 0:
        return n, pos
    if major == 1:
        return -1 - n, pos
    if major in (2, 3):
        if pos + n > len(data):
            _fail("truncated", pos)
        raw = data[pos:pos + n]
        if major == 3:
            try:
                return raw.decode(), pos + n
            except UnicodeDecodeError:
                _fail("bad text", pos)
        return raw, pos + n
    if n > MAX_ITEMS:
        _fail("too many items", pos)
    if major == 4:
        out = []
        for _ in range(n):
            v, pos = _dec(data, pos, depth + 1)
            if v is BREAK:
                _fail("stray break", pos - 1)
            out.append(v)
        return out, pos
    if major == 5:
        out = {}
        for _ in range(n):
            k, pos = _dec(data, pos, depth + 1)
            if not isinstance(k, (str, int)):
                _fail("bad map key", pos - 1)
            v, pos = _dec(data, pos, depth + 1)
            if v is BREAK:
                _fail("stray break", pos - 1)
            out[k] = v
        return out, pos
    if major == 6:
        v, pos = _dec(data, pos, depth + 1)
        if v is BREAK:
            _fail("stray break", pos - 1)
        return v, pos
    _fail("unsupported", pos)
