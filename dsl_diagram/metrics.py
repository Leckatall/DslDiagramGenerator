"""Exact font measurement and label wrapping (spec D).

Faces are read with fontTools from the two configured files. Advances are
unhinted, summed in font units, scaled and rounded up once per line. Kerning,
ligatures and complex shaping are never applied. No metrics are substituted.
"""

from __future__ import annotations

import functools
import hashlib
import unicodedata
from pathlib import Path

from .model import (
    Code,
    Diagnostic,
    DiagramError,
    FontMetrics,
    Fonts,
    Glyph,
    Message,
    ProjectConfig,
    Related,
    Span,
    Stage,
    Text,
    TextBlock,
)

MIN_LINE_HEIGHT = 20
LINE_EXTRA = 2

# Code points whose ink sets the face's line height: Basic Latin, Latin-1,
# Latin Extended-A, General Punctuation through Arrows. Stacked diacritics in
# other blocks would otherwise inflate every line of the face.
_INK_RANGES = ((0x20, 0x17F), (0x2000, 0x21FF))

# Bidi classes that need right-to-left layout.
_RTL = frozenset({"R", "AL", "AN", "RLE", "RLO", "RLI", "PDF", "PDI", "FSI", "LRE", "LRO", "LRI"})


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------


def load_fonts(config: ProjectConfig) -> Fonts:
    """Load the regular and bold faces named by ``config``. Raises FONT."""
    errors: list[Diagnostic] = []
    faces: dict[str, FontMetrics] = {}
    cause: BaseException | None = None
    for key, bold in (("regular", False), ("bold", True)):
        path: Path = getattr(config, key)
        try:
            faces[key] = load_face(path, family=config.font, bold=bold)
        except _FaceError as exc:
            cause = cause or exc.__cause__
            errors.append(
                Diagnostic(
                    Code.FONT,
                    f"{key} face {path}: {exc}",
                    Stage.CONFIG,
                    span=config.key_spans.get(key),
                    related=_related(config, "font", "family declared here"),
                    fix=f"Provision the {key} face of {config.font!r} at {path}"
                    " or correct the path.",
                    option=None if config.key_spans.get(key) else key,
                )
            )
    if errors:
        raise DiagramError(errors) from cause
    return Fonts(regular=faces["regular"], bold=faces["bold"])


class _FaceError(Exception):
    pass


def load_face(path: Path, *, family: str, bold: bool) -> FontMetrics:
    """Read one exact face and check its family and weight."""
    try:
        data = Path(path).read_bytes()
    except OSError as exc:
        raise _FaceError(f"cannot read the file ({exc.strerror or exc})") from exc
    return _parse_face(data, str(path), family, bold)


@functools.lru_cache(maxsize=8)
def _parse_face(data: bytes, path: str, family: str, bold: bool) -> FontMetrics:
    """Parse and check a face. Keyed by the file's bytes, so a replaced file
    is parsed again; failures raise and are never cached."""
    try:
        from fontTools.ttLib import TTFont  # deferred: only real faces need it
    except ImportError as exc:  # pragma: no cover - environment dependent
        raise _FaceError("fontTools is not installed") from exc
    import io

    try:
        font = TTFont(io.BytesIO(data), lazy=True)
        name = font["name"]
        found = name.getDebugName(16) or name.getDebugName(1) or ""
        weight = font["OS/2"].usWeightClass if "OS/2" in font else 400
        fs_type = font["OS/2"].fsType if "OS/2" in font else 0
        is_bold = weight >= 600 or bool(font["head"].macStyle & 1)
        cmap = font.getBestCmap() or {}
        hmtx = font["hmtx"]
        units = font["head"].unitsPerEm
        hhea = font["hhea"]
        glyf = font.get("glyf", None)
        glyphs: dict[int, Glyph] = {}
        y_max = y_min = 0
        bounds_cache: dict[str, tuple[int, int, int, int] | None] = {}
        for code, glyph_name in cmap.items():
            advance, _lsb = hmtx[glyph_name]
            box = bounds_cache.get(glyph_name, ...)
            if box is ...:
                box = _bounds(font, glyf, glyph_name)
                bounds_cache[glyph_name] = box
            if box is None:
                glyphs[code] = Glyph(advance, 0, advance)
                continue
            x0, y0, x1, y1 = box
            glyphs[code] = Glyph(advance, x0, x1, y0, y1)
            if any(lo <= code <= hi for lo, hi in _INK_RANGES):
                y_max, y_min = max(y_max, y1), min(y_min, y0)
    except Exception as exc:
        raise _FaceError(f"not a readable TrueType/OpenType face ({exc})") from exc
    if found.casefold() != family.casefold():
        raise _FaceError(f"family is {found!r}, expected {family!r}")
    if is_bold != bold:
        expected = "bold" if bold else "regular"
        raise _FaceError(f"weight {weight} is not {expected}")
    return FontMetrics(
        path=Path(path),
        family=found,
        bold=is_bold,
        sha256=hashlib.sha256(data).hexdigest(),
        units_per_em=units,
        ascender=hhea.ascent,
        descender=hhea.descent,
        y_max=y_max,
        y_min=y_min,
        glyphs=glyphs,
        fs_type=fs_type,
    )


def _bounds(font, glyf, glyph_name: str) -> tuple[int, int, int, int] | None:
    if glyf is not None:
        glyph = glyf[glyph_name]
        if glyph.numberOfContours == 0:
            return None
        glyph.recalcBounds(glyf)
        return glyph.xMin, glyph.yMin, glyph.xMax, glyph.yMax
    from fontTools.pens.boundsPen import BoundsPen

    pen = BoundsPen(font.getGlyphSet())
    font.getGlyphSet()[glyph_name].draw(pen)
    if pen.bounds is None:
        return None
    return tuple(int(v) for v in pen.bounds)  # type: ignore[return-value]


# ---------------------------------------------------------------------------
# Measurement
# ---------------------------------------------------------------------------


def line_height(face: FontMetrics, size_px: int) -> int:
    """At least 20, at least size + 2, enlarged for the face's ink."""
    ink = max(face.y_max, face.ascender) - min(face.y_min, face.descender)
    ink_px = -(-ink * size_px // face.units_per_em)
    return max(MIN_LINE_HEIGHT, size_px + LINE_EXTRA, ink_px)


def line_width(face: FontMetrics, text: str, size_px: int) -> int:
    """Advance width of one line plus any left or right ink overhang, summed
    in font units and rounded up once for the whole line."""
    if not text:
        return 0
    first, last = face.glyphs[ord(text[0])], face.glyphs[ord(text[-1])]
    units = sum(face.glyphs[ord(c)].advance for c in text)
    units += max(0, -first.x_min) + max(0, last.x_max - last.advance)
    return -(-units * size_px // face.units_per_em)


def measure_title(text: Text, config: ProjectConfig, fonts: Fonts) -> TextBlock:
    """One bold line at ``title_px``. Raises GLYPH."""
    face, size = fonts.bold, config.title_px
    _check_text(text, face)
    line = text.display
    width = line_width(face, line, size)
    height = line_height(face, size)
    return TextBlock((line,), (width,), width, height, height, size, True)


def measure_label(message: Message, config: ProjectConfig, fonts: Fonts) -> TextBlock:
    """Wrap a message label at ``wrap_px``, numbered when configured."""
    face, size = fonts.regular, config.label_px
    _check_text(message.label, face)
    prefix = f"{message.key}. " if config.numbered else ""
    missing = face.missing(prefix)
    if missing is not None:
        raise DiagramError(
            Diagnostic(
                Code.GLYPH,
                f"U+{ord(missing):04X} in the number prefix {prefix.strip()!r} has no glyph"
                f" in {face.family} ({face.path.name})",
                Stage.MEASURE,
                span=message.label.span,
                fix="Use a face that covers digits, '.' and space, or disable numbering.",
            )
        )
    lines = wrap(prefix, message.label.display, config.wrap_px, lambda s: line_width(face, s, size))
    widths = tuple(line_width(face, line, size) for line in lines)
    height = line_height(face, size)
    return TextBlock(lines, widths, max(widths), height * len(lines), height, size, False)


def wrap(prefix: str, text: str, target: int, measure) -> tuple[str, ...]:
    """Greedy longest prefix fitting ``target``. Break at a space (dropped)
    or before ``(`` that follows a letter (kept). ``prefix`` binds to the
    first fragment. An indivisible fragment wider than the target stands
    alone."""
    full = prefix + text
    lines: list[str] = []
    line_start = line_end = None  # current line as a slice of ``full``
    for begin, end in _fragments(full, len(prefix)):
        if line_start is None:
            line_start, line_end = begin, end
        elif measure(full[line_start:end]) <= target:
            line_end = end
        else:  # overflow: close the line, the fragment opens the next one
            lines.append(full[line_start:line_end])
            line_start, line_end = begin, end
    if line_start is not None:
        lines.append(full[line_start:line_end])
    return tuple(lines)


def _fragments(full: str, start: int):
    """Yield ``(begin, end)`` of each unbreakable fragment, in order. A space
    break is dropped; a ``(`` break after a letter opens the next fragment.
    No break occurs before ``start`` (the number prefix)."""
    begin = 0
    for i in range(start, len(full)):
        char = full[i]
        if char == " " or (char == "(" and i > start and full[i - 1].isalpha()):
            if i > begin:
                yield begin, i
            begin = i + 1 if char == " " else i
    if len(full) > begin:
        yield begin, len(full)


def _check_text(text: Text, face: FontMetrics) -> None:
    for index, char in enumerate(text.raw):
        problem = _unsupported(char) or (
            "has no glyph" if ord(char) not in face.glyphs else None
        )
        if problem is None:
            continue
        span = _char_span(text, index)
        raise DiagramError(
            Diagnostic(
                Code.GLYPH,
                f"U+{ord(char):04X} {unicodedata.name(char, '')} {problem} in "
                f"{face.family}{' Bold' if face.bold else ''} ({face.path.name})".replace("  ", " "),
                Stage.MEASURE,
                span=span,
                related=(Related(text.span, "in this string"),),
                fix="Use a face that covers the character or remove it.",
            )
        )


def _unsupported(char: str) -> str | None:
    if unicodedata.combining(char) or unicodedata.category(char) in ("Mn", "Me", "Cf"):
        return "needs unsupported shaping"
    if unicodedata.bidirectional(char) in _RTL:
        return "needs right-to-left shaping"
    return None


def _char_span(text: Text, index: int) -> Span:
    """Source span of decoded character ``index``. Only ``\\"`` and ``\\\\``
    escape, each taking two source columns."""
    column = text.span.column + 1 + sum(2 if c in '"\\' else 1 for c in text.raw[:index])
    width = 2 if text.raw[index] in '"\\' else 1
    return Span(text.span.source, text.span.line, column, text.span.line, column + width)


def _related(config: ProjectConfig, key: str, message: str) -> tuple[Related, ...]:
    span = config.key_spans.get(key)
    return (Related(span, message),) if span else ()
