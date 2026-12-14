"""The DSL identifier rule, shared by the source scanner and alias validation."""

from __future__ import annotations

RESERVED = frozenset({"via", "under", "across", "down"})

ID_START = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_")
ID_CHARS = ID_START | frozenset("0123456789")


def identifier_end(text: str, start: int) -> int:
    """End of the identifier that starts at ``text[start]`` (an ``ID_START``
    character)."""
    end = start + 1
    while end < len(text) and text[end] in ID_CHARS:
        end += 1
    return end


def is_identifier(text: str) -> bool:
    """True when all of ``text`` is one DSL ID and not a reserved word."""
    return (bool(text) and text[0] in ID_START
            and identifier_end(text, 0) == len(text) and text not in RESERVED)
