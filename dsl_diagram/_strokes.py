"""Stroke, inset, radius and arrowhead geometry (C3, G06).

The single source for every stroke-dependent number: ink reach, outline
inset, frame contact, label offset and box, diagram-wide pitches, corner
clearance, final-segment length and the hollow head's inner ring. Default
arguments reproduce the fixed 2 px stroke and 10 x 10 head exactly.

Lengths are integer px unless stated otherwise. Nothing here imports a
layout stage.
"""

from __future__ import annotations

import dataclasses
import itertools
import math
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal
from fractions import Fraction
from typing import Protocol, TypeAlias

from ._provider_api import Spacing
from ._scene import Point, Rect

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


def label_offset(w: int, pad: int = 0, spacing: Spacing = SP) -> int:
    """Distance from a line's centreline to its label box."""
    return max(spacing.lane_text + reach(w) - 1, pad + reach(w))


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
    )
