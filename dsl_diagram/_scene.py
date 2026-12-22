"""Geometry primitives, paint commands and the final scene."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING, TypeAlias

from ._diagnostics import Diagnostic, Span
from ._diagram import EdgeKey, FrameKey, Role

if TYPE_CHECKING:  # C1 records from G01's _style.py (language)
    from ._style import CanvasStyle, EdgeStyle, ShapeStyle, TextRole

Point: TypeAlias = tuple[int, int]


class Side(StrEnum):
    NORTH = "north"
    EAST = "east"
    SOUTH = "south"
    WEST = "west"


@dataclass(frozen=True)
class Rect:
    x: int
    y: int
    width: int
    height: int

    @property
    def left(self) -> int:
        return self.x

    @property
    def top(self) -> int:
        return self.y

    @property
    def right(self) -> int:
        return self.x + self.width

    @property
    def bottom(self) -> int:
        return self.y + self.height

    def translate(self, dx: int, dy: int) -> Rect:
        return Rect(self.x + dx, self.y + dy, self.width, self.height)

    def contains(self, other: Rect) -> bool:
        return (
            self.left <= other.left
            and self.top <= other.top
            and other.right <= self.right
            and other.bottom <= self.bottom
        )

    def overlaps(self, other: Rect) -> bool:
        """True when the interiors intersect."""
        return (
            self.left < other.right
            and other.left < self.right
            and self.top < other.bottom
            and other.top < self.bottom
        )


@dataclass(frozen=True)
class Insets:
    top: int = 0
    right: int = 0
    bottom: int = 0
    left: int = 0


class Paint(StrEnum):
    """Palette tokens. Paint never changes geometry."""

    PAPER = "paper"
    FILL = "fill"
    INK = "ink"
    LINE = "line"
    NONE = "none"
    HEADER = "header"
    DIVIDER = "divider"


class Anchor(StrEnum):
    START = "start"
    MIDDLE = "middle"
    END = "end"


@dataclass(frozen=True)
class DrawRect:
    """A rectangle. ``flat_bottom`` keeps the lower corners square whatever
    the radius: it is a heading band's outline."""

    rect: Rect
    fill: Paint = Paint.FILL
    stroke: Paint = Paint.LINE
    radius: int = 0
    dash: tuple[int, ...] = ()
    width: int | None = None  # outline width; None = the element's resolved style
    flat_bottom: bool = False


@dataclass(frozen=True)
class DrawLine:
    """An open polyline (dividers, edge shafts)."""

    points: tuple[Point, ...]
    stroke: Paint = Paint.LINE
    dash: tuple[int, ...] = ()
    width: int | None = None  # outline width; None = the element's resolved style


@dataclass(frozen=True)
class DrawPolygon:
    """A closed filled path (arrowheads)."""

    points: tuple[Point, ...]
    fill: Paint = Paint.LINE


@dataclass(frozen=True)
class DrawText:
    """One measured line. ``y`` is the baseline; ``x`` is the anchor point;
    ``width`` is the measured advance width. ``role`` None means TITLE for
    nodes and transits, HEADING for frames and LABEL for edge lines."""

    x: int
    y: int
    text: str
    width: int
    size_px: int
    bold: bool = False
    anchor: Anchor = Anchor.START
    fill: Paint = Paint.INK
    role: TextRole | None = None


Command: TypeAlias = DrawRect | DrawLine | DrawPolygon | DrawText


def command_key(c: Command) -> tuple:
    """A command's geometric fields: positions, sizes, radius, outline width
    and measured text. Paint tokens, dash patterns and text roles are left out."""
    if isinstance(c, DrawRect):
        return ("rect", c.rect, c.radius, c.width) + (("flat bottom",) if c.flat_bottom else ())
    if isinstance(c, DrawLine):
        return ("line", c.points, c.width)
    if isinstance(c, DrawPolygon):
        return ("polygon", c.points)
    if isinstance(c, DrawText):
        return ("text", c.x, c.y, c.text, c.width, c.size_px, c.bold, c.anchor)
    return ("other", c)


@dataclass(frozen=True)
class SceneFrame:
    """A frame's outer rectangle (strokes included) and paint commands in
    absolute coordinates. The root frame is not drawn and not listed."""

    key: FrameKey
    rect: Rect
    commands: tuple[Command, ...]
    span: Span | None = None
    kind: str = ""  # the DSL kind alias
    style: str | None = None  # the explicit @name, if any
    look: int = 0  # index into Scene.looks


@dataclass(frozen=True)
class SceneNode:
    """A leaf's allocated rectangle and paint commands, absolute."""

    id: str
    role: Role
    provider: str
    rect: Rect
    commands: tuple[Command, ...]
    span: Span | None = None
    kind: str = ""  # the DSL kind alias
    style: str | None = None  # the explicit @name, if any
    look: int = 0  # index into Scene.looks


@dataclass(frozen=True)
class SceneEdge:
    """A complete route. ``points`` run from the source attachment to the head
    tip with collinear points merged. ``shaft`` is the drawn polyline, ending
    at the head base. ``head`` is (tip, base corner, base corner), or None for
    a line without one, whose shaft runs to the last of ``points``. ``label``
    holds one DrawText per line inside ``label_rect``, those of the message's
    result last with role RESULT; ``result`` is its whole text, without the
    arrow, or None. ``dash`` is empty for a
    solid line. ``width`` is the shaft width (``_strokes.Line`` default).
    ``head_inner`` is a hollow head's inner ring and ``backing`` marks a
    painted label backing; both are paint-only. ``radii`` holds the drawn
    radius of each turn, one per interior vertex of ``shaft`` (the same
    turns as ``points``) in path order; 0 draws a square corner and an empty
    tuple squares every corner. Rounding never moves ``points``."""

    key: EdgeKey
    source: str
    target: str
    points: tuple[Point, ...]
    shaft: tuple[Point, ...]
    head: tuple[Point, Point, Point] | None
    label: tuple[DrawText, ...]
    label_rect: Rect
    dash: tuple[int, ...] = ()
    via: str | None = None
    span: Span | None = None
    kind: str = ""  # the DSL kind alias
    style: str | None = None  # the explicit @name, if any
    look: int = 0  # index into Scene.looks
    width: int = 2
    head_inner: tuple[tuple[float, float], ...] | None = None
    backing: bool = False
    radii: tuple[int, ...] = ()
    result: str | None = None


@dataclass(frozen=True)
class SceneTitle:
    """The diagram's title above the drawing. ``rect`` holds its lines,
    ink overhang included, ``lines`` one DrawText per wrapped line and ``text`` the
    whole title, for the accessible description."""

    text: str
    rect: Rect
    lines: tuple[DrawText, ...]
    span: Span | None = None
    look: int = 0  # index into Scene.looks


@dataclass(frozen=True)
class SceneKeyLine:
    """A key's sample of a message: a straight shaft and its head, if it has
    one, with the fields of ``SceneEdge``."""

    shaft: tuple[Point, Point]
    head: tuple[Point, Point, Point] | None
    width: int
    dash: tuple[int, ...] = ()
    head_inner: tuple[tuple[float, float], ...] | None = None


@dataclass(frozen=True)
class SceneKeyEntry:
    """One entry of the key. ``sample`` is painted with ``look``, the look of
    the first item it stands for; ``label`` has one DrawText per wrapped line
    and is painted with the key's own look, as is ``term``, which some entries
    have in place of a sample. A note has neither. ``rect`` holds them all, ink
    included. ``words`` and ``text`` are the sample and the whole label, for
    the accessible description."""

    rect: Rect
    sample: DrawRect | SceneKeyLine | None
    look: int  # index into Scene.looks; unused without a sample
    label: tuple[DrawText, ...]
    words: str
    text: str
    span: Span | None = None
    term: DrawText | None = None


@dataclass(frozen=True)
class SceneKeyGroup:
    """A headed group of the key: ``entries[start:stop]`` below ``heading``,
    one DrawText per wrapped line. ``rect`` holds them all and ``text`` is the
    whole heading, for the accessible description."""

    rect: Rect
    heading: tuple[DrawText, ...]
    text: str
    start: int
    stop: int
    span: Span | None = None


@dataclass(frozen=True)
class SceneKey:
    """The key below the drawing: a thin ``rule``, then the entries in source
    order, some of them in ``groups``. It is not part of the diagram's edges or
    nodes."""

    rect: Rect
    rule: DrawRect
    entries: tuple[SceneKeyEntry, ...]
    span: Span | None = None
    look: int = 0  # index into Scene.looks
    groups: tuple[SceneKeyGroup, ...] = ()


@dataclass(frozen=True)
class Scene:
    """Final geometry by model key. Paint order: frames (preorder), nodes
    (declaration order), then edges (ordinal order) over the fills.

    ``looks`` holds the resolved ShapeStyle/EdgeStyle records, deduplicated by
    value in first-use paint order, and ``canvas`` the CanvasStyle. Empty and
    None fall back to the project palette. ``title`` is painted before the
    frames and ``key`` after the edges; their looks are last, in that order,
    after those of key samples that copy nothing drawn.
    Equality compares everything; ``geometry_key``
    compares geometry only."""

    width: int
    height: int
    frames: tuple[SceneFrame, ...]
    nodes: tuple[SceneNode, ...]
    edges: tuple[SceneEdge, ...]
    looks: tuple[ShapeStyle | EdgeStyle, ...] = ()
    canvas: CanvasStyle | None = None
    title: SceneTitle | None = None
    key: SceneKey | None = None

    def geometry_key(self) -> tuple:
        """The geometric fields only. Two renders that differ only in paint
        (colours, hollow heads, backing colour, dash) have equal keys. A
        title or a key adds an entry, so scenes without one keep their former
        key."""
        title = () if self.title is None else (
            (self.title.rect, tuple(map(command_key, self.title.lines))),)
        return (
            self.width,
            self.height,
            tuple((f.key, f.rect, tuple(map(command_key, f.commands))) for f in self.frames),
            tuple((n.id, n.rect, tuple(map(command_key, n.commands))) for n in self.nodes),
            tuple((e.key, e.source, e.target, e.via, e.points, e.shaft, e.head,
                   tuple(map(command_key, e.label)), e.label_rect, e.width, e.radii)
                  for e in self.edges),
            *title,
            *(() if self.key is None else (_band_key(self.key),)),
        )

    def frame(self, key: FrameKey) -> SceneFrame:
        return next(f for f in self.frames if f.key == key)

    def node(self, id: str) -> SceneNode:
        return next(n for n in self.nodes if n.id == id)

    def edge(self, key: EdgeKey) -> SceneEdge:
        return next(e for e in self.edges if e.key == key)


def _band_key(key: SceneKey) -> tuple:
    """A key's geometric fields, marked so that they never equal a title's.
    A shape sample counts as its rectangle only: colours decide which of an
    item's outlines and corners it copies."""
    def sample(e: SceneKeyEntry) -> tuple:
        s = e.sample
        if s is None:
            return () if e.term is None else command_key(e.term)
        return (s.rect,) if isinstance(s, DrawRect) else (s.shaft, s.head, s.width)

    groups = tuple((g.start, g.stop, g.rect, tuple(map(command_key, g.heading))) for g in key.groups)
    return ("key", key.rect, command_key(key.rule),
            tuple((e.rect, sample(e), tuple(map(command_key, e.label))) for e in key.entries),
            *((groups,) if groups else ()))


@dataclass(frozen=True)
class RenderResult:
    """``diagnostics`` holds nonfatal findings. ``dependencies`` lists the
    files the render read (TOML, font faces, licences) for host rebuilds."""

    svg: str
    geometry: Scene
    diagnostics: tuple[Diagnostic, ...] = ()
    dependencies: tuple[Path, ...] = ()
