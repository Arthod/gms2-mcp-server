"""GameMaker font metadata and input validation."""

from __future__ import annotations

import math
from itertools import pairwise


def font_family(value: str) -> str:
    if not isinstance(value, str) or not value.strip() or any(ord(char) < 32 for char in value):
        raise ValueError("Font family must be a nonempty name without control characters")
    return value.strip()


def font_size(value: float) -> float:
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value) or not 1 <= value <= 512):
        raise ValueError("Font size must be a finite number from 1 to 512 points")
    return float(value)


def font_ranges(values: list[dict[str, int]]) -> list[dict[str, int]]:
    if not isinstance(values, list) or not 1 <= len(values) <= 32:
        raise ValueError("Provide 1 to 32 character ranges")
    ranges = []
    for value in values:
        if not isinstance(value, dict) or set(value) != {"lower", "upper"}:
            raise ValueError("Each range needs only lower and upper")
        lower, upper = value["lower"], value["upper"]
        if (type(lower) is not int or type(upper) is not int
                or not 0 <= lower <= upper <= 0x10FFFF
                or lower <= 0xDFFF and upper >= 0xD800):
            raise ValueError("Character ranges need valid Unicode code points")
        ranges.append({"lower": lower, "upper": upper})
    ranges.sort(key=lambda item: item["lower"])
    if any(left["upper"] >= right["lower"] for left, right in pairwise(ranges)):
        raise ValueError("Character ranges must not overlap")
    if sum(item["upper"] - item["lower"] + 1 for item in ranges) > 4096:
        raise ValueError("Character ranges may contain at most 4096 code points")
    return ranges


def font_metadata(name: str, family: str, size: float) -> dict:
    """A new font with printable ASCII and GameMaker's missing-glyph character."""
    return {
        "$GMFont": "", "%Name": name, "AntiAlias": 1, "TTFName": "",
        "applyKerning": 0, "ascender": 0, "ascenderOffset": 0, "bold": False,
        "canGenerateBitmap": True, "charset": 0, "first": 0,
        "fontName": family, "glyphOperations": 0, "glyphs": {},
        "hinting": 0, "includeTTF": False, "interpreter": 0,
        "italic": False, "kerningPairs": [], "last": 0, "lineHeight": 0,
        "maintainGms1Font": False, "name": name,
        "parent": {"name": "Fonts", "path": "folders/Fonts.yy"},
        "pointRounding": 0,
        "ranges": [{"lower": 32, "upper": 127}, {"lower": 9647, "upper": 9647}],
        "regenerateBitmap": True, "resourceType": "GMFont",
        "resourceVersion": "2.0", "sampleText": "The quick brown fox 0123456789",
        "sdfSpread": 0, "size": size, "styleName": "Regular", "tags": [],
        "textureGroupId": {"name": "Default", "path": "texturegroups/Default"},
        "usesSDF": False,
    }
