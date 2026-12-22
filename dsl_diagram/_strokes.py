"""Stroke, inset, radius and arrowhead geometry (C3, G06).

The single source for every stroke-dependent number: ink reach, outline
inset, frame contact, label offset and box, diagram-wide pitches, corner
clearance, final-segment length, the hollow head's inner ring and the room,
arc and ink of a rounded turn. Default arguments reproduce the fixed 2 px
stroke and 10 x 10 head exactly.

Lengths are integer px unless stated otherwise. Nothing here imports a
layout stage.
"""

from __future__ import annotations

import dataclasses
import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal
from fractions import Fraction
from typing import Protocol, TypeAlias

from ._provider_api import Spacing
from ._scene import Point, Rect
from ._style import DEFAULT_TURN_RADIUS

SP = Spacing()

FloatPoint: TypeAlias = tuple[float, float]
Triangle: TypeAlias = tuple[Point, Point, Point]
FloatTriangle: TypeAlias = tuple[FloatPoint, FloatPoint, FloatPoint]

_HUNDREDTH = Decimal("0.01")


@dataclass(frozen=True)
class Line:
    """Resolved geometric line settings for one edge or outline. Edges take
    1..8, shape outlines 0..8 (0 = no outline); G01 validates the range."""

    width: int = SP.stroke


@dataclass(frozen=True)
class Head:
    """A triangular head. G01's ``head_size`` sets ``length = width``; they
    stay separate so a later ``head_length`` key needs no geometry change.
    ``hollow`` is paint-only: it adds an inner ring and never moves geometry."""

    length: int = SP.head_length
    width: int = SP.head_width
    hollow: bool = False


DEFAULT_LINE = Line()
DEFAULT_HEAD = Head()


@dataclass(frozen=True)
class StrokeScope:
    """The stroke maxima a set of routes and outlines share. Pitches are
    diagram-wide, so a layout passes the maxima over every edge and shape
    in the diagram; ``outline`` is the element's own outline width."""

    outline: int = SP.stroke
    route_width: int = SP.stroke
    head_length: int = SP.head_length
    head_width: int = SP.head_width
    radius: int = 0


class _Sized(Protocol):
    width: int
    height: int


def _width(w: int) -> int:
    if not isinstance(w, int) or isinstance(w, bool) or w < 0:
        raise ValueError(f"stroke width {w!r} must be a nonnegative integer")
    return w


def reach(w: int) -> int:
    """Conservative ink half-extent about an integer centreline."""
    return -(-_width(w) // 2)


def inset(w: int) -> Fraction:
    """Exact SVG outline inset: half the width, possibly x.5."""
    return Fraction(_width(w), 2)


def segment_ink(p: Point, q: Point, w: int) -> Rect:
    """Bounds of a butt-capped orthogonal segment of width ``w``."""
    r = reach(w)
    (x0, y0), (x1, y1) = p, q
    return Rect(min(x0, x1) - r, min(y0, y1) - r, abs(x1 - x0) + 2 * r, abs(y1 - y0) + 2 * r)


def arrow(points: tuple[Point, ...], head: Head = Head()) -> tuple[tuple[Point, ...], Triangle]:
    """The drawn shaft, ending at the head base, and the terminal head
    (tip, base corner, base corner). ``points`` end at the tip."""
    (px, py), (tx, ty) = points[-2], points[-1]
    ux = (tx > px) - (tx < px)
    uy = (ty > py) - (ty < py)
    base = (tx - head.length * ux, ty - head.length * uy)
    half = head.width // 2
    shaft = points[:-1] + (base,)
    return shaft, ((tx, ty), (base[0] - half * uy, base[1] + half * ux),
                   (base[0] + half * uy, base[1] - half * ux))


def _bounds(points) -> Rect:
    xs, ys = [x for x, _ in points], [y for _, y in points]
    return Rect(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))


def ink(points: tuple[Point, ...], line: Line = Line(), head: Head = Head()) -> list[Rect]:
    """Ink rectangles of every segment plus the terminal head's bounds."""
    rects = [segment_ink(p, q, line.width) for p, q in itertools.pairwise(points)]
    _, tri = arrow(points, head)
    rects.append(_bounds(tri))
    return rects


def _incircle(tri) -> tuple[FloatPoint, float]:
    (ax, ay), (bx, by), (cx, cy) = tri
    a = math.dist((bx, by), (cx, cy))
    b = math.dist((ax, ay), (cx, cy))
    c = math.dist((ax, ay), (bx, by))
    perimeter = a + b + c
    area = abs((bx - ax) * (cy - ay) - (cx - ax) * (by - ay)) / 2
    centre = ((a * ax + b * bx + c * cx) / perimeter, (a * ay + b * by + c * cy) / perimeter)
    return centre, 2 * area / perimeter


def inradius(head: Head) -> float:
    """Inradius of the head triangle (``s / (1 + sqrt 5)`` for a square head)."""
    return _incircle(((0, 0), (head.length, head.width / 2), (head.length, -head.width / 2)))[1]


def hollow_fits(head: Head, w: int) -> bool:
    """A hollow head leaves at least 1 px of hole inside a ring of width ``w``."""
    return inradius(head) - _width(w) >= 1


def covers_shaft(head: Head, w: int) -> bool:
    """The head base covers the shaft end: ``head width >= w + 4``."""
    return head.width >= _width(w) + 4


def _round(v: float) -> float:
    return float(Decimal(v).quantize(_HUNDREDTH, rounding=ROUND_HALF_EVEN))


def head_inner(tri: Triangle, w: int) -> FloatTriangle | None:
    """The hollow ring's hole: the head scaled about its incentre so every
    side moves inward by ``w``, rounded half-even to 0.01. None when the
    hole would be thinner than 1 px (``inradius - w < 1``)."""
    (ix, iy), rho = _incircle(tri)
    if rho - _width(w) < 1:
        return None
    k = (rho - w) / rho
    p0, p1, p2 = ((_round(ix + (x - ix) * k), _round(iy + (y - iy) * k)) for x, y in tri)
    return p0, p1, p2


def contact(frame_w: int, route_w: int) -> int:
    """A route centreline nearer than this to a frame border touches it."""
    return max(frame_w + reach(route_w) - 1, reach(route_w))


def label_offset(w: int, pad: int = 0, spacing: Spacing = SP, head_w: int = 0) -> int:
    """Distance from a line's centreline to its label box. A label may sit
    beside the final segment, so it also clears half the head's width."""
    return max(spacing.lane_text + reach(w) - 1, pad + reach(w), head_w // 2 + 1)


def label_box(block: _Sized, pad: int = 0) -> tuple[int, int]:
    """The reserved label box (width, height): the text block plus ``pad``
    on every side. A backing paints exactly this box."""
    return block.width + 2 * pad, block.height + 2 * pad


def pitch(base: int, w_max: int, head_w_max: int) -> int:
    """Centreline spacing between neighbouring tracks or lanes."""
    return max(base + 2 * (reach(w_max) - 1), head_w_max + 2 * reach(w_max))


def gap_min(head_len_max: int, w_max: int, spacing: Spacing = SP) -> int:
    """The unlabelled gap: room for a head and its shaft before a turn."""
    return max(spacing.gap, head_len_max + reach(w_max) + 1)


def corner_clear(radius: int, outline_w: int, route_w: int, head_w: int, spacing: Spacing = SP) -> int:
    """Distance an attachment centreline keeps from the corner of the box
    it meets."""
    return max(spacing.corner, radius + reach(outline_w) + max(reach(route_w), head_w // 2))


def min_final(head: Head, w: int) -> int:
    """Shortest final segment that fits the head and its shaft."""
    return head.length + reach(w)


# ---------------------------------------------------------------------------
# Rounded turns
# ---------------------------------------------------------------------------


def _length(p: Point, q: Point) -> int:
    return abs(q[0] - p[0]) + abs(q[1] - p[1])


def turn_room(shaft: tuple[Point, ...]) -> tuple[int, ...]:
    """The largest radius each interior vertex of ``shaft`` can take: the
    whole first or last segment, and half of a segment shared with another
    turn, so neighbouring arcs never overlap. The last segment ends at the
    head base, so an arc always finishes before the head."""
    lengths = [_length(p, q) for p, q in itertools.pairwise(shaft)]
    last = len(lengths) - 1
    return tuple(
        min(lengths[i - 1] if i == 1 else lengths[i - 1] // 2,
            lengths[i] if i == last else lengths[i] // 2)
        for i in range(1, len(lengths))
    )


def _unit(p: Point, q: Point) -> Point:
    dx, dy = q[0] - p[0], q[1] - p[1]
    if (dx == 0) == (dy == 0):
        raise ValueError(f"segment {p} -> {q} must be horizontal or vertical and nonzero")
    return (dx > 0) - (dx < 0), (dy > 0) - (dy < 0)


def turn_arc(prev: Point, corner: Point, after: Point, r: int) -> tuple[Point, Point, int]:
    """The arc that rounds ``corner`` with radius ``r``: its start on the
    incoming segment, its end on the outgoing one and the SVG sweep flag
    (1 for a clockwise turn on screen, where y grows downwards). Raises
    ValueError unless the two segments meet at a right angle."""
    (ux, uy), (vx, vy) = _unit(prev, corner), _unit(corner, after)
    cross = ux * vy - uy * vx
    if cross == 0:
        raise ValueError(f"vertex {corner} is not a right-angled turn")
    cx, cy = corner
    return (cx - r * ux, cy - r * uy), (cx + r * vx, cy + r * vy), int(cross > 0)


def drawn_length(points: Sequence[Point], radii: Sequence[int]) -> float:
    """The length of a line whose turns are rounded with ``radii``; none
    leaves them square."""
    straight = sum(abs(x1 - x0) + abs(y1 - y0) for (x0, y0), (x1, y1) in itertools.pairwise(points))
    turns = sum(radii)
    return straight - 2 * turns + math.pi * turns / 2 if turns else straight


def fitted_dash(dash: Sequence[int], length: float) -> tuple[float, ...]:
    """``dash`` scaled so that a line of ``length`` starts and ends with its
    first dash. The number of periods is the one that scales it least. Six
    decimals keep the rounding of a thousand periods far below a pixel."""
    pattern = tuple(dash) * (1 + len(dash) % 2)
    period, first = sum(pattern), pattern[0]
    periods = 0 if length <= first else max(1, round((length - first) / period))
    scale = length / (periods * period + first)
    return tuple(round(value * scale, 6) for value in pattern)


def bend_ink(prev: Point, corner: Point, after: Point, r: int, w: int) -> Rect:
    """Conservative ink of the arc rounding ``corner``: the square between
    the corner and the arc's centre, grown by the stroke's reach. At ``r``
    0 it is the corner's own reach square."""
    start, end, _ = turn_arc(prev, corner, after, r)
    centre = (start[0] + end[0] - corner[0], start[1] + end[1] - corner[1])
    xs = [p[0] for p in (corner, start, end, centre)]
    ys = [p[1] for p in (corner, start, end, centre)]
    k = reach(w)
    return Rect(min(xs) - k, min(ys) - k, max(xs) - min(xs) + 2 * k, max(ys) - min(ys) + 2 * k)


def effective_spacing(scope: StrokeScope = StrokeScope(), base: Spacing = SP) -> Spacing:
    """``base`` with the scope's stroke and head and the pitches, gap and
    corner clearance they need. ``effective_spacing() == Spacing()``."""
    w, hl, hw = scope.route_width, scope.head_length, scope.head_width
    return dataclasses.replace(
        base,
        stroke=scope.outline,
        head_length=hl,
        head_width=hw,
        horizontal_lane=pitch(base.horizontal_lane, w, hw),
        vertical_lane=pitch(base.vertical_lane, w, hw),
        gap=gap_min(hl, w, base),
        corner=corner_clear(scope.radius, scope.outline, w, hw, base),
        # a head ending at a child must stay inside its frame: padding >= head + contact
        frame_padding=max(base.frame_padding, hl + contact(scope.outline, w)),
    )


# ---------------------------------------------------------------------------
# Resolved styles (C1 records, read by attribute)
# ---------------------------------------------------------------------------


def edge_line(style) -> Line:
    """The shaft line of an ``EdgeStyle``; defaults for None."""
    return Line(style.stroke_width) if style is not None else Line()


def edge_head(style) -> Head:
    """The head of an ``EdgeStyle``: ``head_size`` sets length and width."""
    if style is None:
        return Head()
    return Head(style.head_size, style.head_size, str(style.head_style) == "hollow")


def edge_turn(style) -> int:
    """The turn radius of an ``EdgeStyle``; the default for None."""
    return style.turn_radius if style is not None else DEFAULT_TURN_RADIUS


def outline(style) -> int:
    """A ``ShapeStyle``'s outline width; the default for None."""
    return style.stroke_width if style is not None else SP.stroke


def message_style(diagram, ordinal: int):
    """A message's resolved EdgeStyle, or None for a hand-built diagram."""
    styles = getattr(diagram, "styles", None)
    return styles.messages.get(ordinal) if styles is not None else None


def stage_spacing(diagram, measured=None) -> Spacing:
    """The diagram-wide spacing every layout stage reads: measurement's root
    entry when it provides one, else the effective spacing of the diagram's
    stroke maxima. ``Spacing()`` at default styles."""
    spacings = getattr(measured, "spacings", None) or {}
    found = spacings.get(diagram.root.key)
    return found if found is not None else effective_spacing(diagram_scope(getattr(diagram, "styles", None)))


def label_gap(diagram, ordinal: int, spacing: Spacing = SP) -> int:
    """Distance from a message's line to its reserved label box."""
    style = message_style(diagram, ordinal)
    return label_offset(edge_line(style).width, style.label_padding if style is not None else 0, spacing,
                        edge_head(style).width)


def diagram_scope(styles) -> StrokeScope:
    """Diagram-wide maxima over every resolved shape and edge style."""
    if styles is None:
        return StrokeScope()
    shapes = [*styles.frames.values(), *styles.elements.values()]
    edges = list(styles.messages.values())
    return StrokeScope(
        outline=max((s.stroke_width for s in shapes), default=SP.stroke),
        route_width=max((e.stroke_width for e in edges), default=SP.stroke),
        head_length=max((e.head_size for e in edges), default=SP.head_length),
        head_width=max((e.head_size for e in edges), default=SP.head_width),
        radius=max((s.radius for s in shapes), default=0),
    )


def geometry_problems(styles, message_span=lambda key: None, headless=frozenset(), samples=()) -> list:
    """Style geometry that no layout can satisfy (G06 rule 9), as CONFIG
    diagnostics at the winning TOML value, one per distinct style. Every rule
    is about the head, so messages in ``headless`` have none to break.
    ``samples`` has the style and span of every arrow in the key."""
    from ._diagnostics import Code, Diagnostic, Related, Stage

    found: dict = {}
    heads = [(style, message_span(key), ()) for key, style in
             (styles.messages.items() if styles is not None else ()) if key not in headless]
    heads += [(style, span, (Related(span, "key entry"),)) for style, span in samples]
    for style, drawn, related in heads:
        line, head = edge_line(style), edge_head(style)
        sources = style.sources

        def cite(*names, sources=sources, drawn=drawn):
            return next((sources[n] for n in names if n in sources), None) or drawn

        if not covers_shaft(head, line.width):
            span = cite("head_size", "stroke_width")
            found.setdefault(("cover", span, head, line), Diagnostic(
                Code.CONFIG, f"head_size {head.width} cannot cover a {line.width} px shaft",
                Stage.CONFIG, span, related, f"Set head_size to at least {line.width + 4 + line.width % 2}, "
                "or a thinner stroke_width."))
        elif head.hollow and not hollow_fits(head, line.width):
            span = cite("head_style", "head_size", "stroke_width")
            least = next((s for s in range(head.width, 25, 2) if hollow_fits(Head(s, s), line.width)), None)
            bigger = f"Set head_size to at least {least}, a" if least else "Use a"
            found.setdefault(("hollow", span, head, line), Diagnostic(
                Code.CONFIG, f"a hollow head_size {head.width} has no room inside a {line.width} px ring",
                Stage.CONFIG, span, related, f"{bigger} filled head_style, or a thinner stroke_width."))
    return list(found.values())
