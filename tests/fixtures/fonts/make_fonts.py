"""Test-time fonts (G05, G18): small printable-ASCII TrueType faces built with
fontTools, so tests get extra families, a different-file "Lato" and an
``fsType`` restricted face without committing binaries or licences.

``build_face`` writes one face; ``build_family`` writes a 400/700 pair and
returns their paths. Output is deterministic for the same arguments.
"""

from __future__ import annotations

from pathlib import Path

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen

CODES = range(0x20, 0x7F)


def build_face(path: Path, family: str, *, bold: bool = False, advance: int = 500,
               fs_type: int = 0) -> Path:
    """Write a face whose every printable ASCII glyph is a box with the
    same ``advance`` (units per em 1000; bold adds 60)."""
    names = [".notdef"] + [f"uni{code:04X}" for code in CODES]
    builder = FontBuilder(1000, isTTF=True)
    builder.setupGlyphOrder(names)
    builder.setupCharacterMap({code: f"uni{code:04X}" for code in CODES})
    width = advance + (60 if bold else 0)
    pen = TTGlyphPen(None)
    pen.moveTo((40, 0))
    pen.lineTo((40, 700))
    pen.lineTo((width - 40, 700))
    pen.lineTo((width - 40, 0))
    pen.closePath()
    box = pen.glyph()
    glyphs = {name: (TTGlyphPen(None).glyph() if name == "uni0020" else box) for name in names}
    builder.setupGlyf(glyphs)
    builder.setupHorizontalMetrics({name: (width, 40) for name in names})
    builder.setupHorizontalHeader(ascent=800, descent=-200)
    style = "Bold" if bold else "Regular"
    builder.setupNameTable({"familyName": family, "styleName": style})
    builder.setupOS2(usWeightClass=700 if bold else 400, fsType=fs_type,
                     fsSelection=0x20 if bold else 0x40, sTypoAscender=800,
                     sTypoDescender=-200, usWinAscent=800, usWinDescent=200)
    builder.updateHead(macStyle=1 if bold else 0)
    builder.setupPost()
    path.parent.mkdir(parents=True, exist_ok=True)
    builder.save(str(path))
    return path


def build_family(directory: Path, family: str, *, advance: int = 500,
                 fs_type: int = 0) -> tuple[Path, Path]:
    """Write ``<Family>-Regular.ttf`` and ``<Family>-Bold.ttf``."""
    stem = family.replace(" ", "")
    return (build_face(directory / f"{stem}-Regular.ttf", family, advance=advance,
                       fs_type=fs_type),
            build_face(directory / f"{stem}-Bold.ttf", family, bold=True, advance=advance,
                       fs_type=fs_type))
