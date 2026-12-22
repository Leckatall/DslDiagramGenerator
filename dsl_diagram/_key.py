"""The diagram's key: which items an entry stands for, their sample and the
flow of the entries.

A sample copies what the diagram draws, so what is drawn is compared rather
than the styles: two items look different only when their samples would. The
room a sample takes is the reverse: it comes from every item an entry stands
for, whether or not a setting shows, so neither a colour nor the order of the
items changes the size of the page. Lines come
from the resolved ``EdgeStyle`` and are compared before any layout. Shapes
come from the painted rectangle, because a provider decides which of its
style's settings it uses, and so need the finished scene.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, replace

from . import _strokes as strokes
from . import metrics
from ._diagnostics import Code, Diagnostic, DiagramError, Related, Stage
from ._diagram import DiagramKey, Element, Frame, KeyEntry, Message, ResolvedDiagram, Role
from ._scene import (
    Command,
    DrawRect,
    DrawText,
    Paint,
    Rect,
    Scene,
    SceneKey,
    SceneKeyEntry,
    SceneKeyLine,
)
from ._style import NONE, EdgeStyle, HeadStyle, ModeColour, ResolvedStyles, ShapeStyle, TextRole
from ._text_metrics import Fonts, TextBlock

SHAFT = 40
"""Length of a line sample's shaft. Fixed: a dash is paint, so it may not
change the size of anything."""
SHAPE_WIDTH = 32
SHAPE_HEIGHT = 20
SHAPE_INSIDE = 8
"""Least fill height left inside a sample's outline."""
SHAPE_RADIUS = 6
"""Largest corner radius of a shape sample."""
SAMPLE_GAP = 8
ENTRY_GAP = 24
ROW_GAP = 8
RULE = 1
RULE_GAP = 12

WORDS: Mapping[Role, str] = {Role.NODE: "box", Role.TRANSIT: "box", Role.CONTAINER: "frame"}

Item = Element | Frame | Message


# ---------------------------------------------------------------------------
# Matching
# ---------------------------------------------------------------------------


def matches(entry: KeyEntry, diagram: ResolvedDiagram, exact: bool = True) -> tuple[Item, ...]:
    """The items ``entry`` stands for, in declaration order: the same kind,
    the same ``@style`` or none and, for messages, the same arrow as written.
    Without ``exact``, every item of the kind."""
    items: Sequence[Item]
    if entry.role is Role.MESSAGE:
        items = diagram.messages
    elif entry.role is Role.CONTAINER:
        items = [frame for frame in diagram.frames() if not frame.is_root]
    else:
        items = diagram.elements
    name = entry.style.name if entry.style else None
    return tuple(item for item in items if item.kind == entry.kind and (not exact or (
        (item.style.name if item.style else None) == name
        and (not isinstance(item, Message) or item.dashed == entry.dashed))))


def entry_form(item: Item) -> str:
    """How an entry for ``item`` is written, without its label."""
    parts = [("-->" if item.dashed else "->") if isinstance(item, Message) else None, item.kind,
             f"@{item.style.name}" if item.style else None]
    return " ".join(part for part in parts if part)


# ---------------------------------------------------------------------------
# Looks
# ---------------------------------------------------------------------------


Facts = tuple[dict[str, object], dict[str, object]]
"""Per mode, light then dark, the settings that show in a sample. One that
does not show, such as the dash of an invisible outline, is left out."""


def _colour(value: str) -> str:
    """One spelling per colour, ``none`` for a fully transparent one."""
    value = value.lower()
    if len(value) == 9 and value.endswith("00"):
        return NONE
    return value[:7] if len(value) == 9 and value.endswith("ff") else value


def _pattern(dash: Sequence[int]) -> tuple[int, ...]:
    """The shortest dash pattern that draws as ``dash``. SVG repeats an odd
    one, so that its dashes and gaps swap every other time."""
    dash = tuple(dash) * (1 + len(dash) % 2)
    return next((dash[:n] for n in range(2, len(dash), 2)
                 if len(dash) % n == 0 and dash == dash[:n] * (len(dash) // n)), dash)


def _line_facts(style: EdgeStyle) -> Facts:
    def mode(stroke: str, head: str) -> dict[str, object]:
        stroke, head = _colour(stroke), _colour(head)
        shows: dict[str, object] = {"stroke": stroke, "head": head}
        if stroke != NONE or (head != NONE and style.head_style is HeadStyle.HOLLOW):
            shows["stroke_width"] = style.stroke_width  # of the shaft and a hollow head's ring
        if stroke != NONE:
            shows["dash"] = _pattern(style.dash)
        if head != NONE:
            shows |= {"head_size": style.head_size, "head_style": style.head_style}
        return shows

    return mode(style.stroke.light, style.head.light), mode(style.stroke.dark, style.head.dark)


def painted(commands: Sequence[Command], look: ShapeStyle, surface: ModeColour) -> DrawRect:
    """The rectangle a shape's sample copies: the largest one it painted that
    shows in either mode, the first on a tie, or one drawn from ``look`` when
    there is none. ``surface`` is the canvas colour."""
    rects = [c for c in commands if isinstance(c, DrawRect) and any(
        (shows["fill"], shows["stroke"]) != (NONE, NONE) for shows in _shape_facts(c, look, surface))]
    if not rects:
        return DrawRect(Rect(0, 0, 0, 0), Paint.FILL, Paint.LINE, look.radius, look.dash)
    return max(rects, key=lambda c: c.rect.width * c.rect.height)


def _outline(command: DrawRect, look: ShapeStyle) -> int:
    if Paint(command.stroke) is Paint.NONE:
        return 0
    return look.stroke_width if command.width is None else command.width


def _shape_facts(command: DrawRect, look: ShapeStyle, surface: ModeColour) -> Facts:
    none = ModeColour(NONE, NONE)
    tokens = {Paint.PAPER: surface, Paint.FILL: look.fill, Paint.LINE: look.stroke,
              Paint.HEADER: look.header_fill, Paint.DIVIDER: look.divider,
              Paint.INK: look.texts[0][1].colour, Paint.NONE: none}
    width = _outline(command, look)

    def mode(fill: str, stroke: str) -> dict[str, object]:
        fill, stroke = _colour(fill), _colour(stroke) if width else NONE
        shows: dict[str, object] = {"fill": fill, "stroke": stroke}
        if stroke != NONE:
            shows |= {"stroke_width": width, "dash": _pattern(command.dash)}
        if (fill, stroke) != (NONE, NONE):
            shows["radius"] = min(command.radius, SHAPE_RADIUS)
        return shows

    fill, stroke = tokens[Paint(command.fill)], tokens[Paint(command.stroke)]
    return mode(fill.light, stroke.light), mode(fill.dark, stroke.dark)


def _check_alike(entry: KeyEntry, found: Sequence[tuple[Item, Facts]]) -> None:
    """Raise KIND at ``entry`` when one sample cannot stand for every item. A
    setting that shows for one item only follows from the colour that hides
    it for the other, which is the one named."""
    (first, facts), *others = found
    for item, other in others:
        names = list(dict.fromkeys(
            name for mine, theirs in zip(facts, other) for name in mine
            if name in theirs and mine[name] != theirs[name]))
        if names:
            listed = " and ".join(filter(None, (", ".join(names[:-1]), names[-1])))
            raise DiagramError(Diagnostic(
                Code.KIND, f"The items this key entry stands for differ in {listed}, so one "
                "sample cannot show them all.", Stage.LAYOUT, entry.span,
                (Related(first.span, "one of them"), Related(item.span, "looks different")),
                "Give one of them an @style and its own entry, or give them the same look."))


# ---------------------------------------------------------------------------
# Measuring
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _Label:
    """A wrapped label. ``sides`` holds, per line, the pixels it needs left
    and right of its start, ink overhang included."""

    block: TextBlock
    sides: tuple[tuple[int, int], ...]

    @property
    def width(self) -> int:
        return max(left + right for left, right in self.sides)


def _measure(entry: KeyEntry, look: ShapeStyle, fonts: Fonts, width: int) -> _Label:
    """The label wrapped to ``width``; a word wider than that stands alone on
    its line. Raises GLYPH."""
    style = look.text(TextRole.LABEL)
    block = metrics.measure_text(entry.label, style, fonts, role=TextRole.LABEL, wrap=width,
                                 sides=metrics.start_sides)
    face = fonts.face(style.font, style.weight)
    return _Label(block, tuple(metrics.start_sides(face, line, style.size_px)
                               for line in block.lines))


def _sample_width(entry: KeyEntry, items: Sequence[Item], styles: ResolvedStyles) -> int:
    if entry.role is not Role.MESSAGE:
        return SHAPE_WIDTH
    return SHAFT + max(styles.messages[item.key].head_size for item in items)


def check_entries(key: DiagramKey, diagram: ResolvedDiagram, styles: ResolvedStyles,
                  fonts: Fonts) -> Iterator[tuple[KeyEntry, str, int]]:
    """Raise, before any layout, KIND for lines that look different and
    GLYPH. Yields each entry with its widest word and the narrowest page
    that holds it."""
    for entry in key.entries:
        items = matches(entry, diagram)
        if entry.role is Role.MESSAGE:
            _check_alike(entry, [(m, _line_facts(styles.messages[m.key])) for m in items])
        words = _measure(entry, styles.key, fonts, 0)  # every word on its own line
        needs = [left + right for left, right in words.sides]
        yield (entry, words.block.lines[needs.index(words.width)],
               _sample_width(entry, items, styles) + SAMPLE_GAP + words.width)


# ---------------------------------------------------------------------------
# Placing
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _Planned:
    """An entry before it has a place. ``above`` and ``below`` are its extent
    from the middle of its label's first line, where its sample sits."""

    entry: KeyEntry
    drawn: DrawRect | SceneKeyLine  # at the origin, middle at y 0
    look: int
    words: str
    label: _Label
    sample_width: int
    above: int
    below: int

    @property
    def width(self) -> int:
        return self.sample_width + SAMPLE_GAP + self.label.width


def _line_sample(scene: Scene, messages: Sequence[Message]) -> tuple[SceneKeyLine, int, int, str]:
    """The sample, its look, the half height it takes and what it is."""
    edges = [scene.edge(message.key) for message in messages]
    heads = [strokes.edge_head(scene.looks[edge.look]) for edge in edges]
    half = max(max(strokes.reach(edge.width), head.width // 2) for edge, head in zip(edges, heads))
    edge, head = edges[0], heads[0]
    shaft, tri = strokes.arrow(((0, 0), (SHAFT + head.length, 0)), head)
    inner = strokes.head_inner(tri, edge.width) if head.hollow else None
    return (SceneKeyLine(shaft, tri, edge.width, edge.dash, inner), edge.look, half,
            f"{'dashed' if any(edge.dash for edge in edges) else 'solid'} arrow")


def _shape_sample(scene: Scene, entry: KeyEntry,
                  items: Sequence[Element | Frame]) -> tuple[DrawRect, int, int, str]:
    """As ``_line_sample``, once every item is known to look the same."""
    found = []
    width = 0  # the widest outline, visible or not
    surface = scene.canvas.surface if scene.canvas is not None else ModeColour(NONE, NONE)
    for item in items:
        drawn = scene.frame(item.key) if isinstance(item, Frame) else scene.node(item.id)
        look = scene.looks[drawn.look]
        width = max(width, look.stroke_width, *(c.width or 0 for c in drawn.commands
                                                if isinstance(c, DrawRect)))
        command = painted(drawn.commands, look, surface)
        found.append((drawn.look, command, _shape_facts(command, look, surface)))
    _check_alike(entry, [(item, facts) for item, (_, _, facts) in zip(items, found)])
    half = max(SHAPE_HEIGHT, 2 * width + SHAPE_INSIDE) // 2
    slot, command, facts = found[0]
    # An outline that never shows must not inset the fill.
    outline = next((shows["stroke_width"] for shows in facts if "stroke_width" in shows), 0)
    return (replace(command, rect=Rect(0, -half, SHAPE_WIDTH, 2 * half), width=outline,
                    radius=min(command.radius, SHAPE_RADIUS)), slot, half, WORDS[entry.role])


def _plan(entry: KeyEntry, scene: Scene, diagram: ResolvedDiagram, styles: ResolvedStyles,
          fonts: Fonts, width: int) -> _Planned:
    items = matches(entry, diagram)
    drawn: DrawRect | SceneKeyLine
    if entry.role is Role.MESSAGE:
        drawn, look, half, words = _line_sample(scene, items)
    else:
        drawn, look, half, words = _shape_sample(scene, entry, items)
    names = [entry.kind] if entry.role is not Role.MESSAGE or entry.kind_span is not None else []
    names += [entry.style.name] if entry.style else []
    if names:
        words += f" ({', '.join(names)})"
    sample = _sample_width(entry, items, styles)
    label = _measure(entry, styles.key, fonts, width - sample - SAMPLE_GAP)
    middle = label.block.line_height // 2
    return _Planned(entry, drawn, look, words, label, sample, max(half, middle),
                    max(half, label.block.height - middle))


def _rows(planned: Sequence[_Planned], width: int) -> list[list[tuple[int, _Planned]]]:
    """The entries left to right with their x, a new row when one would pass
    ``width``. An entry wider than that has a row to itself."""
    rows: list[list[tuple[int, _Planned]]] = []
    x = 0
    for plan in planned:
        if not rows or x + plan.width > width:
            rows.append([])
            x = 0
        rows[-1].append((x, plan))
        x += plan.width + ENTRY_GAP
    return rows


def _place(plan: _Planned, x: int, middle: int) -> SceneKeyEntry:
    block = plan.label.block
    left, top = x + plan.sample_width + SAMPLE_GAP, middle - block.line_height // 2
    label = tuple(
        DrawText(left + side, top + n * block.line_height + block.baseline, line, width,
                 block.size_px, block.bold, role=TextRole.LABEL)
        for n, (line, width, (side, _)) in enumerate(zip(block.lines, block.line_widths,
                                                         plan.label.sides)))
    return SceneKeyEntry(Rect(x, middle - plan.above, plan.width, plan.above + plan.below),
                         move_sample(plan.drawn, x, middle), plan.look, label, plan.words,
                         plan.entry.label.display, plan.entry.span)


def flow_key(scene: Scene, diagram: ResolvedDiagram, styles: ResolvedStyles, fonts: Fonts,
             width: int) -> SceneKey:
    """The key laid out at the origin for a drawing ``width`` wide: its rule,
    then rows of entries. It is wider only when a word does not fit. Raises
    KIND for shapes that look different."""
    planned = [_plan(entry, scene, diagram, styles, fonts, width) for entry in diagram.key.entries]
    entries: list[SceneKeyEntry] = []
    y = RULE + RULE_GAP
    for row in _rows(planned, width):
        above = max(plan.above for _, plan in row)
        entries += [_place(plan, x, y + above) for x, plan in row]
        y += above + max(plan.below for _, plan in row) + ROW_GAP
    wide = max(width, *(entry.rect.right for entry in entries))
    return SceneKey(Rect(0, 0, wide, y - ROW_GAP),
                    DrawRect(Rect(0, 0, wide, RULE), Paint.LINE, Paint.NONE),
                    tuple(entries), diagram.key.span)


def move_sample(sample: DrawRect | SceneKeyLine, dx: int, dy: int) -> DrawRect | SceneKeyLine:
    if isinstance(sample, DrawRect):
        return replace(sample, rect=sample.rect.translate(dx, dy))
    inner = sample.head_inner
    if inner is not None:  # multiples of 0.01: rounding drops the float noise
        inner = tuple((round(x + dx, 2), round(y + dy, 2)) for x, y in inner)
    return replace(sample, shaft=tuple((x + dx, y + dy) for x, y in sample.shaft),
                   head=tuple((x + dx, y + dy) for x, y in sample.head), head_inner=inner)


def move_key(key: SceneKey, dx: int, dy: int) -> SceneKey:
    """The whole key, moved by whole pixels."""
    entries = tuple(
        replace(e, rect=e.rect.translate(dx, dy), sample=move_sample(e.sample, dx, dy),
                label=tuple(replace(t, x=t.x + dx, y=t.y + dy) for t in e.label))
        for e in key.entries)
    return replace(key, rect=key.rect.translate(dx, dy),
                   rule=replace(key.rule, rect=key.rule.rect.translate(dx, dy)), entries=entries)
