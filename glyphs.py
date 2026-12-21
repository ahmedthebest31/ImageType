"""Which characters a font file actually contains.

Pillow draws a character the font does not have as an empty box and says
nothing, so a Latin-only font turns Arabic into a row of boxes and the program
cannot tell the difference between that and a real drawing. This reads the
character map (the cmap table) that every TrueType and OpenType file carries and
answers whether a character is in it.

The table is read once per file and kept, because the answer is asked for every
character of every render.
"""

from __future__ import annotations

import struct
from functools import lru_cache
from pathlib import Path

# A format 4 segment maps every code in [start, end]; a segment that claims the
# whole plane would make the table huge, so a range longer than this is skipped
# rather than trusted.
_MAX_RANGE = 0x10000


class FontFormatError(ValueError):
    """The file is not a font this module can read."""


@lru_cache(maxsize=64)
def _font_bytes(path: str, size: int, mtime: int) -> bytes:
    """The file itself, read once and kept."""
    return Path(path).read_bytes()


@lru_cache(maxsize=64)
def _tables(path: str, size: int, mtime: int) -> dict:
    data = _font_bytes(path, size, mtime)
    base = 0
    if data[:4] == b"ttcf":
        if len(data) < 16:
            raise FontFormatError("truncated collection")
        base = struct.unpack(">I", data[12:16])[0]
    if len(data) < base + 12:
        raise FontFormatError("truncated header")
    count = struct.unpack(">H", data[base + 4:base + 6])[0]
    tables = {}
    for index in range(count):
        record = base + 12 + index * 16
        if record + 16 > len(data):
            break
        tag = data[record:record + 4].decode("latin-1")
        offset, length = struct.unpack(">II", data[record + 8:record + 16])
        tables[tag] = (offset, length)
    if "cmap" not in tables:
        raise FontFormatError("no cmap table")
    return tables


def _subtable_offsets(data: bytes, cmap: int) -> list[tuple[int, int]]:
    """Every character map in the font, as (format, offset)."""
    if len(data) < cmap + 4:
        return []
    count = struct.unpack(">H", data[cmap + 2:cmap + 4])[0]
    found = []
    for index in range(count):
        record = cmap + 4 + index * 8
        if record + 8 > len(data):
            break
        offset = struct.unpack(">I", data[record + 4:record + 8])[0]
        start = cmap + offset
        if start + 2 > len(data):
            continue
        found.append((struct.unpack(">H", data[start:start + 2])[0], start))
    return found


def _format4_lookup(data: bytes, start: int, code: int) -> bool:
    if start + 14 > len(data):
        return False
    segment_count = struct.unpack(">H", data[start + 6:start + 8])[0] // 2
    ends = start + 14
    starts = ends + segment_count * 2 + 2
    deltas = starts + segment_count * 2
    ranges = deltas + segment_count * 2
    if ranges + segment_count * 2 > len(data):
        return False
    # The segments are sorted by end code, so a binary search finds the one
    # that could hold this character.
    low, high = 0, segment_count - 1
    found = -1
    while low <= high:
        middle = (low + high) // 2
        end = struct.unpack(">H", data[ends + middle * 2:ends + middle * 2 + 2])[0]
        if code <= end:
            found = middle
            high = middle - 1
        else:
            low = middle + 1
    if found < 0:
        return False
    begin = struct.unpack(">H", data[starts + found * 2:starts + found * 2 + 2])[0]
    end = struct.unpack(">H", data[ends + found * 2:ends + found * 2 + 2])[0]
    if not (begin <= code <= end):
        return False
    delta = struct.unpack(">h", data[deltas + found * 2:deltas + found * 2 + 2])[0]
    range_offset = struct.unpack(">H", data[ranges + found * 2:ranges + found * 2 + 2])[0]
    if range_offset == 0:
        return ((code + delta) & 0xFFFF) != 0
    address = ranges + found * 2 + range_offset + (code - begin) * 2
    if address + 2 > len(data):
        return False
    glyph = struct.unpack(">H", data[address:address + 2])[0]
    if glyph == 0:
        return False
    return ((glyph + delta) & 0xFFFF) != 0


def _format12_lookup(data: bytes, start: int, code: int) -> bool:
    if start + 16 > len(data):
        return False
    group_count = struct.unpack(">I", data[start + 12:start + 16])[0]
    low, high = 0, group_count - 1
    while low <= high:
        middle = (low + high) // 2
        group = start + 16 + middle * 12
        if group + 12 > len(data):
            return False
        first, last, glyph = struct.unpack(">III", data[group:group + 12])
        if code < first:
            high = middle - 1
        elif code > last:
            low = middle + 1
        else:
            return glyph + (code - first) != 0
    return False


def _has_character(path: str, code: int) -> bool:
    try:
        stat = Path(path).stat()
        tables = _tables(path, stat.st_size, int(stat.st_mtime))
    except (OSError, FontFormatError, struct.error):
        return False
    offset = tables["cmap"][0]
    try:
        data = _font_bytes(path, stat.st_size, int(stat.st_mtime))
        subtables = _subtable_offsets(data, offset)
        for fmt, start in subtables:
            if fmt == 4 and code <= 0xFFFF and _format4_lookup(data, start, code):
                return True
            if fmt == 12 and _format12_lookup(data, start, code):
                return True
            if fmt == 6 and start + 10 <= len(data):
                first = struct.unpack(">H", data[start + 6:start + 8])[0]
                count = struct.unpack(">H", data[start + 8:start + 10])[0]
                if first <= code < first + count:
                    glyph = struct.unpack(
                        ">H", data[start + 10 + (code - first) * 2:start + 12 + (code - first) * 2]
                    )[0]
                    if glyph:
                        return True
            if fmt == 0 and code < 256 and start + 6 + 256 <= len(data):
                if data[start + 6 + code]:
                    return True
    except (OSError, struct.error):
        return False
    return False


def covers(path: str, character: str) -> bool:
    """True when this font file has a glyph for this character."""
    if not character:
        return True
    return _has_character(path, ord(character[0]))


def missing_characters(path: str, text: str) -> list[str]:
    """The characters of the text this font has no glyph for, without repeats.

    Whitespace and control characters are never reported: a font without a
    glyph for a tab still draws the text correctly.
    """
    missing: list[str] = []
    seen: set[str] = set()
    for character in text or "":
        if character in seen:
            continue
        seen.add(character)
        if character.isspace() or ord(character) < 0x20:
            continue
        if not covers(path, character):
            missing.append(character)
    return missing
