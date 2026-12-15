"""XML 1.0 character rules, escaping and number formatting, shared by
provider checks and SVG serialisation so neither depends on the other.
No CSS lives here (``_svg_style`` holds it)."""

from __future__ import annotations

import math
from fractions import Fraction


def xml_char_ok(ch: str) -> bool:
    """True when XML 1.0 can hold ``ch`` (production ``Char``)."""
    code = ord(ch)
    return (
        code in (0x9, 0xA, 0xD)
        or 0x20 <= code <= 0xD7FF
        or 0xE000 <= code <= 0xFFFD
        or 0x10000 <= code <= 0x10FFFF
    )


def check_text(text: str, what: str = "text") -> str:
    """Return ``text`` unchanged, or raise TypeError for a non-string and
    ValueError naming the first code point XML cannot hold."""
    if not isinstance(text, str):
        raise TypeError(f"{what} must be a string, not {type(text).__name__}")
    bad = next((c for c in text if not xml_char_ok(c)), None)
    if bad is not None:
        raise ValueError(f"{what} contains U+{ord(bad):04X}, which XML cannot hold")
    return text


def escape(text: str, what: str = "text") -> str:
    """XML-escape once, for both character data and quoted attributes."""
    check_text(text, what)
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&#39;")
    )


def number(value: object, what: str = "number") -> str:
    """Format an int, or an exact multiple of 0.01 (a ``Fraction`` or a
    finite float within 1e-9 of one), deterministically: no exponent, no
    trailing zeros. Rejects bool, NaN, infinities and finer values."""
    if isinstance(value, bool) or not isinstance(value, (int, float, Fraction)):
        raise TypeError(f"{what} must be a number, not {value!r}")
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f"{what} must be finite, not {value!r}")
    hundredths = round(value * 100)
    if abs(value * 100 - hundredths) > (0 if isinstance(value, Fraction) else 1e-9):
        raise ValueError(f"{what} must be a multiple of 0.01, not {value!r}")
    sign = "-" if hundredths < 0 else ""
    whole, part = divmod(abs(hundredths), 100)
    return f"{sign}{whole}" + (f".{part:02d}".rstrip("0") if part else "")
