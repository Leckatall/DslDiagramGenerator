"""Geometry primitives, paint commands and the final scene."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TypeAlias

from ._diagnostics import Diagnostic, Span
from ._diagram import EdgeKey, FrameKey, Role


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


class Anchor(StrEnum):
    START = "start"
    MIDDLE = "middle"
    END = "end"


@dataclass(frozen=True)
class DrawRect:
    rect: Rect
    fill: Paint = Paint.FILL
    stroke: Paint = Paint.LINE
    radius: int = 0
    dash: tuple[int, ...] = ()


@dataclass(frozen=True)
class DrawLine:
    """An open polyline (dividers, edge shafts)."""

    points: tuple[Point, ...]
    stroke: Paint = Paint.LINE
    dash: tuple[int, ...] = ()


@dataclass(frozen=True)
class DrawPolygon:
    """A closed filled path (arrowheads)."""

    points: tuple[Point, ...]
    fill: Paint = Paint.LINE


@dataclass(frozen=True)
class DrawText:
    """One measured line. ``y`` is the baseline; ``x`` is the anchor point;
    ``width`` is the measured advance width."""

    x: int
    y: int
    text: str
    width: int
    size_px: int
    bold: bool = False
    anchor: Anchor = Anchor.START
    fill: Paint = Paint.INK


Command: TypeAlias = DrawRect | DrawLine | DrawPolygon | DrawText


@dataclass(frozen=True)
class SceneFrame:
    """A frame's outer rectangle (strokes included) and paint commands in
    absolute coordinates. The root frame is not drawn and not listed."""

    key: FrameKey
    rect: Rect
    commands: tuple[Command, ...]
    span: Span | None = None


@dataclass(frozen=True)
class SceneNode:
    """A leaf's allocated rectangle and paint commands, absolute."""

    id: str
    role: Role
    provider: str
    rect: Rect
    commands: tuple[Command, ...]
    span: Span | None = None


@dataclass(frozen=True)
class SceneEdge:
    """A complete route. ``points`` run from the source attachment to the head
    tip with collinear points merged. ``shaft`` is the drawn polyline, ending
    at the head base. ``head`` is (tip, base corner, base corner). ``label``
    holds one DrawText per line inside ``label_rect``. ``dash`` is empty for a
    solid line."""

    key: EdgeKey
    source: str
    target: str
    points: tuple[Point, ...]
    shaft: tuple[Point, ...]
    head: tuple[Point, Point, Point]
    label: tuple[DrawText, ...]
    label_rect: Rect
    dash: tuple[int, ...] = ()
    via: str | None = None
    span: Span | None = None


@dataclass(frozen=True)
class Scene:
    """Final geometry by model key. Paint order: frames (preorder), nodes
    (declaration order), then edges (ordinal order) over the fills."""

    width: int
    height: int
    frames: tuple[SceneFrame, ...]
    nodes: tuple[SceneNode, ...]
    edges: tuple[SceneEdge, ...]

    def frame(self, key: FrameKey) -> SceneFrame:
        return next(f for f in self.frames if f.key == key)

    def node(self, id: str) -> SceneNode:
        return next(n for n in self.nodes if n.id == id)

    def edge(self, key: EdgeKey) -> SceneEdge:
        return next(e for e in self.edges if e.key == key)


@dataclass(frozen=True)
class RenderResult:
    svg: str
    geometry: Scene
    diagnostics: tuple[Diagnostic, ...] = ()
