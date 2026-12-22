"""The diagram's key: the sample or term of each entry and the flow of the
entries, loose or in headed groups.

A sample copies the first item its entry stands for, so one that no item
matches shows its kind and style as they resolve outside every frame. The
room a sample takes comes from every item the entry stands for, whether or
not a setting shows, so neither a colour nor the order of the items changes
the size of the page. Lines come from the resolved ``EdgeStyle``. Shapes come
from the painted rectangle, because a provider decides which of its style's
settings it uses, and so need the finished scene.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, replace

from . import _strokes as strokes
from . import metrics
from ._diagnostics import Related, Span
from ._diagram import (
    DiagramKey,
    Direction,
    Element,
    Frame,
    KeyEntry,
    KeyGroup,
    Message,
    ResolvedDiagram,
    Role,
    Text,
)
from ._scene import (
    Command,
    DrawRect,
    DrawText,
    Paint,
    Rect,
    Scene,
    SceneKey,
    SceneKeyEntry,
    SceneKeyGroup,
    SceneKeyLine,
)
from ._style import NONE, EdgeStyle, ModeColour, ResolvedStyles, ShapeStyle, TextRole, TextStyle
from ._text_metrics import BOLD_WEIGHT, Fonts, TextBlock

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
"""Between a sample or term and its label."""
ENTRY_GAP = 24
"""Between entries of a row, and between ``down`` groups side by side."""
ROW_GAP = 8
HEADING_GAP = 8
"""Between a group's heading and its entries."""
BLOCK_GAP = 16
"""Between a run of loose entries, a group and a row of ``down`` groups."""
RULE = 1
RULE_GAP = 12

WORDS: Mapping[Role, str] = {Role.NODE: "box", Role.TRANSIT: "box", Role.CONTAINER: "frame"}

Item = Element | Frame | Message


def matches(entry: KeyEntry, diagram: ResolvedDiagram) -> tuple[Item, ...]:
    """The items ``entry`` stands for, in declaration order: the same kind,
    the same ``@style`` or none and, for messages, the same dash as written,
    with or without a head. None for a note or a term."""
    items: Sequence[Item]
    if entry.role is None:
        return ()
    if entry.role is Role.MESSAGE:
        items = diagram.messages
    elif entry.role is Role.CONTAINER:
        items = [frame for frame in diagram.frames() if not frame.is_root]
    else:
        items = diagram.elements
    name = entry.style.name if entry.style else None
    return tuple(item for item in items if item.kind == entry.kind
                 and (item.style.name if item.style else None) == name
                 and (not isinstance(item, Message) or item.dashed == entry.dashed))


# ---------------------------------------------------------------------------
# What shows
# ---------------------------------------------------------------------------


def _visible(colour: ModeColour) -> bool:
    """False when both modes are ``none`` or fully transparent."""
    return any(value != NONE and not (len(value) == 9 and value.endswith("00"))
               for value in (colour.light, colour.dark))


def _outline(command: DrawRect, look: ShapeStyle) -> int:
    if Paint(command.stroke) is Paint.NONE:
        return 0
    return look.stroke_width if command.width is None else command.width


def _shows(command: DrawRect, look: ShapeStyle, surface: ModeColour) -> tuple[bool, bool]:
    """Whether the fill and the outline show in either mode."""
    none = ModeColour(NONE, NONE)
    tokens = {Paint.PAPER: surface, Paint.FILL: look.fill, Paint.LINE: look.stroke,
              Paint.HEADER: look.header_fill, Paint.DIVIDER: look.divider,
              Paint.INK: look.texts[0][1].colour if look.texts else none, Paint.NONE: none}
    return (_visible(tokens[Paint(command.fill)]),
            _outline(command, look) > 0 and _visible(tokens[Paint(command.stroke)]))


def painted(commands: Sequence[Command], look: ShapeStyle, surface: ModeColour) -> DrawRect:
    """The rectangle a shape's sample copies: the largest one it painted that
    shows in either mode, the first on a tie, or one drawn from ``look`` when
    there is none. ``surface`` is the canvas colour."""
    rects = [c for c in commands if isinstance(c, DrawRect) and any(_shows(c, look, surface))]
    if not rects:
        return DrawRect(Rect(0, 0, 0, 0), Paint.FILL, Paint.LINE, look.radius, look.dash)
    return max(rects, key=lambda c: c.rect.width * c.rect.height)


# ---------------------------------------------------------------------------
# Measuring
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _Label:
    """Measured text. ``sides`` holds, per line, the pixels it needs left
    and right of its start, ink overhang included."""

    block: TextBlock
    sides: tuple[tuple[int, int], ...]

    @property
    def width(self) -> int:
        return max(left + right for left, right in self.sides)

    @property
    def widest(self) -> str:
        return self.block.lines[[left + right for left, right in self.sides].index(self.width)]


def _bold(style: TextStyle) -> TextStyle:
    """The style of terms and headings: the labels' own, in the bold face."""
    return replace(style, weight=BOLD_WEIGHT)


def _measure(text: Text, style: TextStyle, fonts: Fonts, width: int | None = None,
             left: int | None = None) -> _Label:
    """``text`` wrapped to ``width``, or on one line without it; a word wider
    than that stands alone on its line. Every line keeps ``left`` before its
    start, or else what its own ink needs. Raises GLYPH."""
    def sides(face, line: str, size: int) -> tuple[int, int]:
        own, right = metrics.start_sides(face, line, size)
        return own if left is None else left, right

    block = metrics.measure_text(text, style, fonts, role=TextRole.LABEL, wrap=width, sides=sides)
    face = fonts.face(style.font, style.weight)
    return _Label(block, tuple(sides(face, line, style.size_px) for line in block.lines))


def _overhang(text: Text, style: TextStyle, fonts: Fonts) -> int:
    """The most that any word of ``text`` reaches left of its start, so what
    a line needs however the text wraps. Raises GLYPH."""
    return max(left for left, _ in _measure(text, style, fonts, 0).sides)


@dataclass(frozen=True)
class _Lead:
    """What stands before a label: a sample or a term, or nothing at all in
    front of a note. A sample copies the first of ``items``, or shows
    ``style`` when there are none."""

    items: tuple[Item, ...] = ()
    style: ShapeStyle | EdgeStyle | None = None
    term: _Label | None = None
    width: int = 0

    @property
    def room(self) -> int:
        """Where the label starts."""
        return self.width + SAMPLE_GAP if self.width else 0


def _leads(key: DiagramKey, diagram: ResolvedDiagram, styles: ResolvedStyles,
           fonts: Fonts) -> list[_Lead]:
    """The lead of every entry. Raises GLYPH for a term."""
    bold = _bold(styles.key.text(TextRole.LABEL))

    def lead(n: int, entry: KeyEntry) -> _Lead:
        if entry.role is None:
            term = _measure(entry.term, bold, fonts) if entry.term is not None else None
            return _Lead(term=term, width=term.width if term is not None else 0)
        items = matches(entry, diagram)
        style = None if items else styles.key_samples[n]
        if entry.role is not Role.MESSAGE:
            return _Lead(items, style, width=SHAPE_WIDTH)
        looks = [styles.messages[item.key] for item in items] or [style]
        return _Lead(items, style,
                     width=SHAFT + (0 if entry.headless else max(look.head_size for look in looks)))

    return [lead(n, entry) for n, entry in enumerate(key.entries)]


def _blocks(key: DiagramKey) -> Iterator[tuple[KeyGroup | None, range]]:
    """The groups and the runs of loose entries between them, in source
    order, each with the places of its entries."""
    at = 0
    for group in key.groups:
        if at < group.start:
            yield None, range(at, group.start)
        yield group, range(group.start, group.stop)
        at = group.stop
    if at < len(key.entries):
        yield None, range(at, len(key.entries))


@dataclass(frozen=True)
class _Columns:
    """Where the texts of a ``down`` group start. Labels follow the widest
    lead, that of the entries ``widest``; notes start at the group's left.
    ``label`` and ``note`` keep room there for the ink of any line."""

    widest: tuple[int, ...]
    label: int
    note: int


def _columns(key: DiagramKey, group: KeyGroup | None, places: range, leads: Sequence[_Lead],
             style: TextStyle, fonts: Fonts) -> _Columns | None:
    """None but for a ``down`` group: each label then follows its own lead."""
    if group is None or group.direction is not Direction.DOWN:
        return None

    def most(led: bool) -> int:
        return max((_overhang(key.entries[n].label, style, fonts) for n in places
                    if bool(leads[n].width) is led), default=0)

    widest = max(leads[n].width for n in places)
    return _Columns(tuple(n for n in places if leads[n].width == widest), most(True), most(False))


def _start(n: int, leads: Sequence[_Lead], columns: _Columns | None) -> tuple[int, int | None]:
    """Where the label of entry ``n`` starts, and the room for ink that its
    lines keep before them, if they share it."""
    if columns is None:
        return leads[n].room, None
    if not leads[n].width:
        return 0, columns.note
    return leads[columns.widest[0]].room, columns.label


@dataclass(frozen=True)
class Need:
    """The narrowest page that holds one entry or heading. ``what`` names it
    and ``shorten`` the text that sets its width."""

    span: Span
    what: str
    shorten: str
    width: int
    related: tuple[Related, ...] = ()


def check_entries(key: DiagramKey, diagram: ResolvedDiagram, styles: ResolvedStyles,
                  fonts: Fonts) -> Iterator[Need]:
    """What each heading and entry needs with every word on its own line,
    before any layout. Raises GLYPH."""
    regular = styles.key.text(TextRole.LABEL)
    leads = _leads(key, diagram, styles, fonts)
    for group, places in _blocks(key):
        if group is not None:
            words = _measure(group.heading, _bold(regular), fonts, 0)
            yield Need(group.heading.span, f"the key heading with the word '{words.widest}'",
                       "the word", words.width)
        columns = _columns(key, group, places, leads, regular, fonts)
        for n in places:
            entry, (room, left) = key.entries[n], _start(n, leads, columns)
            words = _measure(entry.label, regular, fonts, 0, left)
            what, shorten, related = f"word '{words.widest}'", "the word", ()
            setters = columns.widest if columns is not None and leads[n].width else (n,)
            if n not in setters:
                setter = key.entries[setters[0]]
                if setter.term is not None:
                    before = f"the term '{setter.term.display}'"
                    shorten = f"{before} or the word"
                else:
                    before = f"the sample of '{setter.label.display}'"
                what += f" after {before}"
            elif entry.term is not None:
                what, shorten = f"term '{entry.term.display}' and the {what}", "the term or the word"
            if len(setters) > 1:  # shortening one of them would not help
                shorten = "the word"
            if columns is not None:
                other = next((m for m in setters if m != n), None)
                if other is not None:
                    related = (Related(key.entries[other].span,
                                       "sets where the labels of this group start"),)
            yield Need(entry.span, f"the key entry with the {what}", shorten, room + words.width, related)


# ---------------------------------------------------------------------------
# Samples
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _Sample:
    """``drawn`` is at the origin with its middle at y 0. ``half`` is the
    half height it takes and ``words`` says what it is."""

    drawn: DrawRect | SceneKeyLine
    look: int
    half: int
    words: str


def arrow_samples(diagram: ResolvedDiagram, styles: ResolvedStyles) -> list[tuple[EdgeStyle, Span]]:
    """The look and span of every key entry whose sample has a head."""
    def look(n: int, entry: KeyEntry) -> EdgeStyle:
        items = matches(entry, diagram)
        return styles.messages[items[0].key] if items else styles.key_samples[n]

    return [(look(n, entry), entry.span)
            for n, entry in enumerate(diagram.key.entries if diagram.key is not None else ())
            if entry.role is Role.MESSAGE and not entry.headless]


def with_sample_looks(scene: Scene, diagram: ResolvedDiagram, styles: ResolvedStyles) -> Scene:
    """``scene`` with the looks of the samples that copy no item. A look that
    only samples draw with a head cites the first one's settings for it."""
    looks = {look: look for look in scene.looks}
    for sample in styles.key_samples:
        if sample is not None:  # an equal look of the drawing keeps its own settings
            looks.setdefault(sample, sample)
    headed = {scene.looks[edge.look] for edge in scene.edges if edge.head is not None and scene.looks}
    for style, _ in arrow_samples(diagram, styles):
        if style in looks and style not in headed:
            looks[style] = looks[style].with_head_from(style)
            headed.add(style)
    return replace(scene, looks=tuple(looks.values()))


def _line_sample(scene: Scene, entry: KeyEntry, lead: _Lead) -> _Sample:
    if lead.items:
        edges = [scene.edge(message.key) for message in lead.items]
        lines = [(edge.look, edge.width, edge.dash) for edge in edges]
    else:
        lines = [(scene.looks.index(lead.style), lead.style.stroke_width, lead.style.dash)]
    look, width, dash = lines[0]
    # The first line says whether the sample is dashed, unless its shaft is invisible.
    dashed = dash if _visible(scene.looks[look].stroke) else any(line[2] for line in lines)
    words = f"{'dashed' if dashed else 'solid'} {'line' if entry.headless else 'arrow'}"
    half = max(strokes.reach(line[1]) for line in lines)
    if entry.headless:
        return _Sample(SceneKeyLine(((0, 0), (SHAFT, 0)), None, width, dash), look, half, words)
    heads = [strokes.edge_head(scene.looks[line[0]]) for line in lines]
    head, half = heads[0], max(half, *(head.width // 2 for head in heads))
    shaft, tri = strokes.arrow(((0, 0), (SHAFT + head.length, 0)), head)
    inner = strokes.head_inner(tri, width) if head.hollow else None
    return _Sample(SceneKeyLine(shaft, tri, width, dash, inner), look, half, words)


def _shape_sample(scene: Scene, entry: KeyEntry, lead: _Lead) -> _Sample:
    surface = scene.canvas.surface if scene.canvas is not None else ModeColour(NONE, NONE)
    found = [scene.frame(item.key) if isinstance(item, Frame) else scene.node(item.id)
             for item in lead.items]
    drawn = [(item.look, item.commands) for item in found] or [(scene.looks.index(lead.style), ())]
    width = 0  # the widest outline, visible or not
    for slot, commands in drawn:
        width = max(width, scene.looks[slot].stroke_width,
                    *(c.width or 0 for c in commands if isinstance(c, DrawRect)))
    half = max(SHAPE_HEIGHT, 2 * width + SHAPE_INSIDE) // 2
    slot, commands = drawn[0]
    look = scene.looks[slot]
    command = painted(commands, look, surface)
    # An outline that never shows must not inset the fill.
    outline = _outline(command, look) if _shows(command, look, surface)[1] else 0
    return _Sample(replace(command, rect=Rect(0, -half, SHAPE_WIDTH, 2 * half), width=outline,
                           radius=min(command.radius, SHAPE_RADIUS)), slot, half, WORDS[entry.role])


def _sample(scene: Scene, entry: KeyEntry, lead: _Lead) -> _Sample:
    sample = (_line_sample if entry.role is Role.MESSAGE else _shape_sample)(scene, entry, lead)
    names = [entry.kind] if entry.role is not Role.MESSAGE or entry.kind_span is not None else []
    names += [entry.style.name] if entry.style else []
    return replace(sample, words=f"{sample.words} ({', '.join(names)})") if names else sample


# ---------------------------------------------------------------------------
# Placing
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _Planned:
    """An entry before it has a place. ``above`` and ``below`` are its extent
    from the middle of its label's first line, where its sample sits; a term
    shares that line's baseline. ``room`` is where the label starts."""

    entry: KeyEntry
    sample: _Sample | None
    term: _Label | None
    label: _Label
    room: int
    above: int
    below: int

    @property
    def width(self) -> int:
        return self.room + self.label.width


def _draw(text: _Label, x: int, baseline: int) -> tuple[DrawText, ...]:
    """The lines of ``text`` from ``x``, the first one on ``baseline``."""
    block = text.block
    return tuple(DrawText(x + side, baseline + n * block.line_height, line, width, block.size_px,
                          block.bold, role=TextRole.LABEL)
                 for n, (line, width, (side, _)) in enumerate(zip(block.lines, block.line_widths,
                                                                  text.sides)))


def _baseline(label: _Label) -> int:
    """The first baseline, from the middle of the first line."""
    return label.block.baseline - label.block.line_height // 2


def _place(plan: _Planned, x: int, middle: int) -> SceneKeyEntry:
    baseline, sample, entry = middle + _baseline(plan.label), plan.sample, plan.entry
    return SceneKeyEntry(Rect(x, middle - plan.above, plan.width, plan.above + plan.below),
                         move_sample(sample.drawn, x, middle) if sample is not None else None,
                         sample.look if sample is not None else 0,
                         _draw(plan.label, x + plan.room, baseline),
                         sample.words if sample is not None else "", entry.label.display, entry.span,
                         _draw(plan.term, x, baseline)[0] if plan.term is not None else None)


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


class _Flow:
    """Lays out the blocks of one key for a drawing ``width`` wide."""

    def __init__(self, scene: Scene, diagram: ResolvedDiagram, styles: ResolvedStyles, fonts: Fonts,
                 width: int):
        self.scene, self.key, self.fonts, self.width = scene, diagram.key, fonts, width
        self.regular = styles.key.text(TextRole.LABEL)
        self.leads = _leads(diagram.key, diagram, styles, fonts)
        self.entries: list[SceneKeyEntry] = []
        self.groups: list[SceneKeyGroup] = []

    def run(self) -> int:
        """Place every block below the rule. Returns the lowest edge."""
        top, bottom = RULE + RULE_GAP, 0
        beside = None  # where a ``down`` group ends that the next one may join
        for group, places in _blocks(self.key):
            columns = _columns(self.key, group, places, self.leads, self.regular, self.fonts)
            natural = self.natural(group, places, columns) if columns is not None else 0
            joins = (beside is not None and columns is not None
                     and beside + ENTRY_GAP + natural <= self.width)
            if not joins and bottom:
                top = bottom + BLOCK_GAP
            x = beside + ENTRY_GAP if joins else 0
            low = self.block(group, places, columns, x, top)
            bottom = max(bottom, low) if joins else low
            # A group that wraps has the whole row, however narrow its lines are.
            beside = x + min(natural, self.width) if columns is not None else None
        return bottom

    def natural(self, group: KeyGroup, places: range, columns: _Columns) -> int:
        """The width of a ``down`` group with nothing wrapped."""
        def entry(n: int) -> int:
            room, left = _start(n, self.leads, columns)
            return room + _measure(self.key.entries[n].label, self.regular, self.fonts, left=left).width

        return max(_measure(group.heading, _bold(self.regular), self.fonts).width, *map(entry, places))

    def plan(self, n: int, columns: _Columns | None) -> _Planned:
        entry, lead, (room, left) = self.key.entries[n], self.leads[n], _start(n, self.leads, columns)
        sample = _sample(self.scene, entry, lead) if entry.role is not None else None
        label = _measure(entry.label, self.regular, self.fonts, self.width - room, left)
        middle = label.block.line_height // 2
        above, below = middle, label.block.height - middle
        if sample is not None:
            above, below = max(above, sample.half), max(below, sample.half)
        if lead.term is not None:
            rise, block = lead.term.block.baseline - _baseline(label), lead.term.block
            above, below = max(above, rise), max(below, block.height - rise)
        return _Planned(entry, sample, lead.term, label, room, above, below)

    def block(self, group: KeyGroup | None, places: range, columns: _Columns | None, x: int,
              top: int) -> int:
        """Place a group or a run of loose entries. Returns its lower edge."""
        y, first, right = top, len(self.entries), x
        heading = None
        if group is not None:
            heading = _measure(group.heading, _bold(self.regular), self.fonts, self.width)
            y, right = y + heading.block.height + HEADING_GAP, x + heading.width
        planned = [self.plan(n, columns) for n in places]
        rows = _rows(planned, self.width) if columns is None else [[(0, plan)] for plan in planned]
        for row in rows:
            above = max(plan.above for _, plan in row)
            self.entries += [_place(plan, x + dx, y + above) for dx, plan in row]
            y += above + max(plan.below for _, plan in row) + ROW_GAP
        bottom = y - ROW_GAP
        if group is not None:
            right = max(right, *(entry.rect.right for entry in self.entries[first:]))
            self.groups.append(SceneKeyGroup(
                Rect(x, top, right - x, bottom - top), _draw(heading, x, top + heading.block.baseline),
                group.heading.display, group.start, group.stop, group.span))
        return bottom


def flow_key(scene: Scene, diagram: ResolvedDiagram, styles: ResolvedStyles, fonts: Fonts,
             width: int) -> SceneKey:
    """The key laid out at the origin for a drawing ``width`` wide: its rule,
    then its blocks. It is wider only when a word does not fit. ``scene`` has
    the looks of every sample (``with_sample_looks``)."""
    flow = _Flow(scene, diagram, styles, fonts, width)
    bottom = flow.run()
    wide = max(width, *(part.rect.right for part in (*flow.entries, *flow.groups)))
    return SceneKey(Rect(0, 0, wide, bottom), DrawRect(Rect(0, 0, wide, RULE), Paint.LINE, Paint.NONE),
                    tuple(flow.entries), diagram.key.span, groups=tuple(flow.groups))


def move_sample(sample: DrawRect | SceneKeyLine, dx: int, dy: int) -> DrawRect | SceneKeyLine:
    if isinstance(sample, DrawRect):
        return replace(sample, rect=sample.rect.translate(dx, dy))
    inner = sample.head_inner
    if inner is not None:  # multiples of 0.01: rounding drops the float noise
        inner = tuple((round(x + dx, 2), round(y + dy, 2)) for x, y in inner)
    return replace(sample, shaft=tuple((x + dx, y + dy) for x, y in sample.shaft),
                   head=None if sample.head is None else tuple((x + dx, y + dy) for x, y in sample.head),
                   head_inner=inner)


def move_key(key: SceneKey, dx: int, dy: int) -> SceneKey:
    """The whole key, moved by whole pixels."""
    def text(line: DrawText) -> DrawText:
        return replace(line, x=line.x + dx, y=line.y + dy)

    entries = tuple(
        replace(e, rect=e.rect.translate(dx, dy), label=tuple(map(text, e.label)),
                sample=move_sample(e.sample, dx, dy) if e.sample is not None else None,
                term=text(e.term) if e.term is not None else None)
        for e in key.entries)
    groups = tuple(replace(g, rect=g.rect.translate(dx, dy), heading=tuple(map(text, g.heading)))
                   for g in key.groups)
    return replace(key, rect=key.rect.translate(dx, dy),
                   rule=replace(key.rule, rect=key.rule.rect.translate(dx, dy)), entries=entries,
                   groups=groups)
