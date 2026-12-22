"""Font metrics and measured text blocks (spec D).

Fields added after API 1 are trailing and defaulted, so records built
positionally by older code and providers keep their meaning."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from ._readonly import freeze_mapping_fields

if TYPE_CHECKING:  # C1: defined by language in ``_style``
    from ._style import TextRole

REGULAR_WEIGHT = 400
BOLD_WEIGHT = 700


@dataclass(frozen=True)
class Glyph:
    """Unhinted metrics in font units. ``y_min`` and ``y_max`` are the
    glyph's own ink extremes (0 when it has no outline or is unknown)."""

    advance: int
    x_min: int = 0
    x_max: int = 0
    y_min: int = 0
    y_max: int = 0


@dataclass(frozen=True)
class FontMetrics:
    """One exact face loaded with fontTools. ``glyphs`` maps code points.
    ``y_max`` and ``y_min`` are the face's ink extremes in font units.
    ``fs_type`` is the OS/2 embedding permission field (0 when absent);
    measurement ignores it, font delivery reads it."""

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
    fs_type: int = 0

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
    """The default family's faces, plus every registered face by
    ``(font key, weight)`` with weight 400 or 700 (C6). ``faces`` is empty
    when only the default pair is known; ``face`` then falls back to it."""

    regular: FontMetrics
    bold: FontMetrics
    faces: Mapping[tuple[str, int], FontMetrics] = field(default_factory=dict)

    def __post_init__(self) -> None:
        freeze_mapping_fields(self, "faces")

    def face(self, key: str = "default", weight: int = REGULAR_WEIGHT) -> FontMetrics:
        """The face registered for ``key`` at ``weight``. Raises KeyError
        for an unregistered key other than ``default``."""
        found = self.faces.get((key, weight))
        if found is not None:
            return found
        if key == "default":
            return self.bold if weight >= BOLD_WEIGHT else self.regular
        raise KeyError((key, weight))


@dataclass(frozen=True)
class TextBlock:
    """Measured lines, top to bottom. Item titles have one line; labels
    include the ``N. `` prefix when numbered. ``width`` is the widest line
    plus any ink overhang; ``height`` is ``line_height * len(lines)``.

    ``role`` is the text role it was measured for (``None``: inferred, as
    for API 1 blocks), ``family`` the measured face's family (``""``:
    unrecorded), ``weight`` 400 or 700 (``None`` derives it from ``bold``)
    and ``baseline`` the offset of each line's baseline from its line top
    (``None``: the API 1 rule of the painter)."""

    lines: tuple[str, ...]
    line_widths: tuple[int, ...]
    width: int
    height: int
    line_height: int
    size_px: int
    bold: bool
    role: TextRole | None = None
    family: str = ""
    weight: int | None = None
    baseline: int | None = None

    def __post_init__(self) -> None:
        if self.weight is None:
            object.__setattr__(self, "weight", BOLD_WEIGHT if self.bold else REGULAR_WEIGHT)
