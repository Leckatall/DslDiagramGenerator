"""Font metrics and measured text blocks (spec D)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from ._readonly import freeze_mapping_fields


@dataclass(frozen=True)
class Glyph:
    """Unhinted horizontal metrics in font units."""

    advance: int
    x_min: int = 0
    x_max: int = 0


@dataclass(frozen=True)
class FontMetrics:
    """One exact face loaded with fontTools. ``glyphs`` maps code points.
    ``y_max`` and ``y_min`` are the face's ink extremes in font units."""

    path: Path
    family: str
    bold: bool
    sha256: str
    units_per_em: int
    ascender: int
    descender: int
    y_max: int
    y_min: int
    glyphs: Mapping[int, Glyph]

    def __post_init__(self) -> None:
        freeze_mapping_fields(self, "glyphs")

    def missing(self, text: str) -> str | None:
        """The first character without a glyph, or None."""
        return next((c for c in text if ord(c) not in self.glyphs), None)

    def width(self, text: str, size_px: int) -> int:
        """Sum advances, scale and round the line up once. No kerning."""
        units = sum(self.glyphs[ord(c)].advance for c in text)
        return -(-units * size_px // self.units_per_em)


@dataclass(frozen=True)
class Fonts:
    regular: FontMetrics
    bold: FontMetrics


@dataclass(frozen=True)
class TextBlock:
    """Measured lines, top to bottom. Titles have one line; labels include
    the ``N. `` prefix when numbered. ``width`` is the widest line plus any
    ink overhang; ``height`` is ``line_height * len(lines)``."""

    lines: tuple[str, ...]
    line_widths: tuple[int, ...]
    width: int
    height: int
    line_height: int
    size_px: int
    bold: bool
