"""Exact font measurement and label wrapping (spec D).

Faces are read with fontTools from every registered family's two files.
Advances are unhinted, summed in font units, scaled and rounded up once per
line. Kerning, ligatures and complex shaping are never applied. No metrics
are substituted. ``measure_text`` measures any text role with the face,
size and weight its resolved ``TextStyle`` names (G04).
"""

from __future__ import annotations

import functools
import hashlib
import unicodedata
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import TypeAlias

from ._style import DEFAULT_FONT, TextRole, TextStyle
from ._text_metrics import BOLD_WEIGHT, REGULAR_WEIGHT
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

# API 1 baselines below the top of a 20 px line, centred in taller lines.
STRONG_BASELINE = 16  # titles and headings
TEXT_BASELINE = 15  # every other role
_STRONG = frozenset({TextRole.TITLE, TextRole.HEADING})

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
    loaded: dict[tuple[str, int], FontMetrics] = {}
    for key, family in config.fonts.items():
        if key == DEFAULT_FONT:
            continue
        for kind, bold in (("regular", False), ("bold", True)):
            path, dotted = getattr(family, kind), f"fonts.{key}.{kind}"
            span = config.value_spans.get(dotted) or config.key_spans.get(dotted)
            try:
                loaded[(key, BOLD_WEIGHT if bold else REGULAR_WEIGHT)] = load_face(
                    path, family=family.family, bold=bold)
            except _FaceError as exc:
                cause = cause or exc.__cause__
                errors.append(
                    Diagnostic(
                        Code.FONT,
                        f"{kind} face of font {key!r} {path}: {exc}",
                        Stage.CONFIG,
                        span=span,
                        related=_related(config, f"fonts.{key}.family", "family declared here"),
                        fix=f"Provision the {kind} face of {family.family!r} at {path}"
                        " or correct the path.",
                        option=None if span else dotted,
                    )
                )
    if errors:
        raise DiagramError(errors) from cause
    if "regular" in faces and "bold" in faces:
        loaded[(DEFAULT_FONT, REGULAR_WEIGHT)] = faces["regular"]
        loaded[(DEFAULT_FONT, BOLD_WEIGHT)] = faces["bold"]
    return Fonts(regular=faces["regular"], bold=faces["bold"], faces=loaded)


class _FaceError(Exception):
    pass


def load_face(path: Path, *, family: str, bold: bool) -> FontMetrics:
    """Read one exact face and check its family and weight."""
    try:
        data = Path(path).read_bytes()
    except OSError as exc:
        raise _FaceError(f"cannot read the file ({exc.strerror or exc})") from exc
    return _parse_face(data, str(path), family, bold)


@functools.lru_cache(maxsize=32)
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


def _reach(face: FontMetrics, text: str) -> tuple[int, int, int]:
    """``(left, advance, right)`` in font units: how far the ink of ``text``
    reaches before its start, its advance width, and how far advance and ink
    reach after the start. Every glyph counts, not only the first and last: a
    wide one can reach past a narrow last one."""
    at = left = right = 0
    for glyph in (face.glyphs[ord(c)] for c in text):
        left, right = min(left, at + glyph.x_min), max(right, at + glyph.x_max)
        at += glyph.advance
    return -left, at, max(right, at)


def centred_sides(face: FontMetrics, text: str, size_px: int) -> tuple[int, int]:
    """Whole pixels a line needs left and right of its centre when its
    advance width is centred there: half the advance plus that side's ink
    overhang."""
    left, advance, right = _reach(face, text)

    def side(doubled: int) -> int:
        return -(-doubled * size_px // (2 * face.units_per_em))

    return side(advance + 2 * left), side(2 * right - advance)


def start_sides(face: FontMetrics, text: str, size_px: int) -> tuple[int, int]:
    """Whole pixels a line needs left and right of its start: its left ink
    overhang, then the advance and the right one."""
    left, _, right = _reach(face, text)

    def pixels(units: int) -> int:
        return -(-units * size_px // face.units_per_em)

    return pixels(left), pixels(right)


Sides: TypeAlias = Callable[[FontMetrics, str, int], tuple[int, int]]
"""The room a placed line needs either side of its anchor point."""


def default_text_style(config: ProjectConfig, role: TextRole) -> TextStyle:
    """The fallback style of ``role``: the default family, ``title_px`` bold
    for titles and headings, ``label_px`` regular otherwise. Colour is not
    used by measurement."""
    from ._style import ModeColour

    strong = role in _STRONG
    return TextStyle(DEFAULT_FONT, config.title_px if strong else config.label_px,
                     BOLD_WEIGHT if strong else REGULAR_WEIGHT, ModeColour("none", "none"))


def measure_title(text: Text, config: ProjectConfig, fonts: Fonts) -> TextBlock:
    """One bold line at ``title_px``. Raises GLYPH."""
    return measure_text(text, default_text_style(config, TextRole.TITLE), fonts, role=TextRole.TITLE)


def measure_label(message: Message, config: ProjectConfig, fonts: Fonts) -> TextBlock:
    """Wrap a message label at ``wrap_px``, numbered when configured."""
    return measure_text(message.label, default_text_style(config, TextRole.LABEL), fonts,
                        role=TextRole.LABEL, prefix=label_prefix(message, config),
                        wrap=config.wrap_px)


def label_prefix(message: Message, config: ProjectConfig) -> str:
    return f"{message.key}. " if config.numbered else ""


def measure_text(text: Text, style: TextStyle, fonts: Fonts, *, role: TextRole,
                 prefix: str = "", wrap: int | None = None,
                 chosen: Span | None = None, sides: Sides | None = None) -> TextBlock:
    """Measure ``prefix`` + ``text`` with the face, size and weight of
    ``style``: one line, or wrapped greedily at ``wrap``. Each line's ink,
    from the glyphs it uses, lies inside its line box. ``chosen`` is the
    style setting that picked the face, cited by GLYPH. ``sides`` wraps by
    the room a line needs once placed (``centred_sides`` or ``start_sides``)
    instead of its width. Raises GLYPH."""
    face, size = fonts.face(style.font, style.weight), style.size_px
    _check_text(text, face, role, chosen)
    missing = face.missing(prefix)
    if missing is not None:
        raise DiagramError(
            Diagnostic(
                Code.GLYPH,
                f"U+{ord(missing):04X} in the number prefix {prefix.strip()!r} has no glyph"
                f" in {_face_name(face)} ({face.path.name}), used for the {role.value} text",
                Stage.MEASURE,
                span=text.span,
                related=_chosen(chosen),
                fix="Use a face that covers digits, '.' and space, or disable numbering.",
            )
        )
    measure = functools.partial(line_width, face, size_px=size)
    if wrap is None:
        lines = (prefix + text.display,)
    else:
        room = measure if sides is None else lambda line: sum(sides(face, line, size))
        lines = _greedy(prefix, text.display, wrap, room)
    widths = tuple(measure(line) for line in lines)
    height, baseline = line_box(face, size, lines, role)
    return TextBlock(lines, widths, max(widths, default=0), height * len(lines), height, size,
                     style.weight >= BOLD_WEIGHT, role=role, family=face.family,
                     weight=style.weight, baseline=baseline)


def measure_result(text: Text, style: TextStyle, arrow: str, wrap: int, fonts: Fonts,
                   chosen: Span | None = None) -> tuple[TextBlock, int]:
    """Measure a message's result behind ``arrow`` and wrap it at ``wrap``,
    arrow included. Also returns the indent of every line after the first,
    which puts it under the text. ``chosen`` as in ``measure_text``. Raises
    GLYPH."""
    face, size = fonts.face(style.font, style.weight), style.size_px
    prefix = f"{arrow} "
    missing = face.missing(prefix)
    if missing is not None:
        raise DiagramError(Diagnostic(
            Code.GLYPH,
            f"U+{ord(missing):04X} in the result's arrow has no glyph in {_face_name(face)} "
            f"({face.path.name}), used for the {TextRole.RESULT.value} text",
            Stage.MEASURE, span=text.span, related=_chosen(chosen),
            fix="Set result_font to a font that has arrows, or draw the result as its own message."))
    indent = line_width(face, prefix, size)
    block = measure_text(text, style, fonts, role=TextRole.RESULT, wrap=max(0, wrap - indent), chosen=chosen)
    lines = (prefix + block.lines[0], *block.lines[1:])
    widths = (line_width(face, lines[0], size), *block.line_widths[1:])
    height, baseline = line_box(face, size, lines, TextRole.RESULT)
    return replace(block, lines=lines, line_widths=widths,
                   width=max(widths[0], *(indent + w for w in widths[1:]), 0), height=height * len(lines),
                   line_height=height, baseline=baseline), indent


def line_box(face: FontMetrics, size_px: int, lines: tuple[str, ...], role: TextRole) -> tuple[int, int]:
    """``(line_height, baseline)`` for lines of ``role`` set in ``face``.
    The baseline keeps the API 1 offset (16 for titles and headings, 15
    otherwise, centred in taller lines) unless a glyph's ink rises above
    the line top; the line grows when a glyph's ink would fall below it."""
    base_height = line_height(face, size_px)
    legacy = (STRONG_BASELINE if role in _STRONG else TEXT_BASELINE)
    legacy += (base_height - MIN_LINE_HEIGHT) // 2
    glyphs = [face.glyphs[ord(c)] for line in lines for c in line]
    top = max((g.y_max for g in glyphs), default=0)
    bottom = min((g.y_min for g in glyphs), default=0)
    ascent = -(-top * size_px // face.units_per_em)
    descent = -(-(-bottom) * size_px // face.units_per_em)
    baseline = max(legacy, ascent)
    return max(base_height, baseline + descent), baseline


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


_greedy = wrap  # ``measure_text`` names its target ``wrap``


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


def _face_name(face: FontMetrics) -> str:
    return f"{face.family}{' Bold' if face.bold else ''}"


def _chosen(span: Span | None) -> tuple[Related, ...]:
    return (Related(span, "face chosen here"),) if span is not None else ()


def _check_text(text: Text, face: FontMetrics, role: TextRole = TextRole.TITLE,
                chosen: Span | None = None) -> None:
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
                f"{_face_name(face)} ({face.path.name}), used for the {role.value} text"
                .replace("  ", " "),
                Stage.MEASURE,
                span=span,
                related=(Related(text.span, "in this string"),) + _chosen(chosen),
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
