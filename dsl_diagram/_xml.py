"""XML 1.0 character rules, shared by provider checks and SVG serialisation
so neither depends on the other."""

from __future__ import annotations


def xml_char_ok(ch: str) -> bool:
    """True when XML 1.0 can hold ``ch`` (production ``Char``)."""
    code = ord(ch)
    return (
        code in (0x9, 0xA, 0xD)
        or 0x20 <= code <= 0xD7FF
        or 0xE000 <= code <= 0xFFFD
        or 0x10000 <= code <= 0x10FFFF
    )
