"""Widths, x placement and lanes (spec C.1, C.2, E).

``place_horizontally`` sizes every item from the inside out, then places
the rows. An across frame is its slots and gaps. A down frame is measured
about its alignment axis: its subtree is placed provisionally about x = 0
and its lanes solved there, so its lane labels and bypass channels reserve
space before padding and ancestor placement. After vertical placement,
``place_lanes`` solves every down arrangement's lanes again at the final x;
failures among the root rows' lanes surface only then. ``width_limits``
names the spans that set the drawing's left and right ends.

Only this module's placer writes a ``HorizontalPlacement``'s maps, while it
sizes and places; the returned placement and ``Lanes`` are frozen records
of plain dicts, read-only by convention.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass

from . import _strokes as strokes
from ._causes import Causes, Reach, bounds, cite, union
from ._diagram import Role
from ._measurement import LabelPlan, Measurements
from ._provider_api import SlotPlan
from ._topology import ItemKey, LegKind, PlannedLeg, Topology, fail, item_key, slot_leg
from .model import (
    Code,
    Direction,
    Element,
    Frame,
    FrameKey,
    Related,
    ResolvedDiagram,
    Side,
    Spacing,
)

SP = Spacing()
WIDEN_ROUNDS = 4  # placements that may widen boxes to reach transit lanes


@dataclass(frozen=True)
class HorizontalPlacement:
    x: dict[ItemKey, int]  # left edge
    width: dict[ItemKey, int]
    width_causes: dict[ItemKey, Causes]

    def x_span(self, key: ItemKey) -> tuple[int, int]:
        return self.x[key], self.x[key] + self.width[key]


@dataclass(frozen=True)
class Lanes:
    lane_x: dict[PlannedLeg, int]  # lane legs: x of the vertical run
    lane_label_sides: dict[PlannedLeg, Side]  # label-owning lane legs: EAST or WEST of the lane
    channel_x: dict[PlannedLeg, int]  # bypass legs: x of the channel
    channel_causes: dict[PlannedLeg, Causes]  # bypass legs: the spans that set the channel's x


def place_horizontally(diagram: ResolvedDiagram, topology: Topology, measured: Measurements,
                       labels: LabelPlan) -> HorizontalPlacement:
    """Widths, then x for each row of root items (C.2): the first item at
    0, later unanchored items centred on it, anchored items centred under
    their anchors. Raises ``PLACEMENT`` when anchored items in a row
    would overlap or swap.

    A box at the far end of a transit lane widens symmetrically until the
    lane meets it clear of its corners (G07); placement then repeats with
    the wider box, a bounded number of times."""
    widen: dict[str, int] = {}
    for _ in range(WIDEN_ROUNDS):
        placer = _Placer(topology, measured, labels, diagram, widen)
        for item in diagram.root.children:
            placer.size(item)
        placer.place_rows(diagram.root.children)
        need = placer.lanes.lane_reach(diagram, placer.placement)
        if all(widen.get(e, 0) >= w for e, w in need.items()):
            break
        for e, w in need.items():
            widen[e] = max(widen.get(e, 0), w)
    return placer.placement


def place_lanes(diagram: ResolvedDiagram, topology: Topology, measured: Measurements, labels: LabelPlan,
                placed: HorizontalPlacement) -> Lanes:
    """Final lanes of every down arrangement, in preorder."""
    solver = _LaneSolver(topology, measured, labels, diagram)
    found = [solver.solve(f, placed) for f in diagram.frames() if f.direction is Direction.DOWN]
    return Lanes({k: v for lanes in found for k, v in lanes.lane_x.items()},
                 {k: v for lanes in found for k, v in lanes.lane_label_sides.items()},
                 {k: v for lanes in found for k, v in lanes.channel_x.items()},
                 {k: v for lanes in found for k, v in lanes.channel_causes.items()})


def width_limits(diagram: ResolvedDiagram, topology: Topology, measured: Measurements, labels: LabelPlan,
                 placed: HorizontalPlacement, lanes: Lanes) -> list[Related]:
    """The source spans that set the placed drawing's left and right
    ends: titles, labels and channels measured inside each root item,
    plus the anchors that offset the items reaching opposite ends."""
    children = diagram.root.children
    reach = _LaneSolver(topology, measured, labels, diagram).reach(diagram.root, placed, lanes)
    _, _, left, right = bounds(reach)
    _, _, first, last = bounds((*placed.x_span(item_key(c)), (i,)) for i, c in enumerate(children))
    offsets: list[Causes] = []
    if set(first) != set(last) or len(first) > 1:
        # Anchored items at the ends sit where their anchors' centres put
        # them, so whatever spaces those anchors also sets the width.
        anchors = topology.row_plan.anchors
        todo, seen = [*first, *last], set()
        while todo:
            i = todo.pop()
            if i in seen or i not in anchors:
                continue
            seen.add(i)
            host = topology.paths[anchors[i].anchor][0]
            offsets += [cite(anchors[i], "anchor"), placed.width_causes[item_key(children[host])]]
            todo.append(host)
    return list(union(left, right, *offsets))


class _Placer:
    """Sizes items from the inside out and places them, filling one
    ``HorizontalPlacement``."""

    def __init__(self, topology: Topology, measured: Measurements, labels: LabelPlan, diagram=None,
                 widen: dict[str, int] | None = None):
        self.measured, self.labels, self.topology = measured, labels, topology
        self.widen = widen or {}  # element id -> least width that reaches a transit lane
        self.lanes = _LaneSolver(topology, measured, labels, diagram)
        self.sp = self.lanes.sp
        self.placement = HorizontalPlacement({}, {}, {})
        self.axis: dict[FrameKey, int] = {}  # down frame -> its alignment axis, from its left edge

    def size(self, item: Element | Frame) -> int:
        key = item_key(item)
        measure = self.measured.measures[key]
        width, causes = self.placement.width, self.placement.width_causes
        if isinstance(item, Element):
            width[key] = max(measure.min_width, self.widen.get(key, 0))
            # the title limits only a box its text widens past the provider minimum
            titled = self.measured.titles[key].width + self.sp.box_padding >= measure.min_width - 1
            causes[key] = cite(item.title, "limiting box title") if titled else cite(item, "box at minimum width")
            if width[key] > measure.min_width:
                causes[key] = cite(item, "box widened to reach a transit lane")
            return width[key]
        widths = [self.size(c) for c in item.children]
        pad = measure.padding
        if item.direction is Direction.ACROSS:
            gaps = range(len(widths) - 1)
            inner = sum(widths) + sum(self.labels.slot_gap((key, i)) for i in gaps)
            inner_causes = union(*(causes[item_key(c)] for c in item.children),
                                 *(self.labels.slot_gap_causes.get((key, i), ()) for i in gaps))
            self._set_frame_width(item, inner + pad.left + pad.right, inner_causes)
            return width[key]
        left, right, left_causes, right_causes = self._extents(item)
        self._set_frame_width(item, left + right + pad.left + pad.right, union(left_causes, right_causes))
        content = width[key] - pad.left - pad.right
        self.axis[key] = pad.left + left + (content - left - right) // 2
        return width[key]

    def _set_frame_width(self, frame: Frame, need: int, causes: Causes) -> None:
        """A frame is as wide as its content needs or its title header,
        whichever is wider; record which set it."""
        least = self.measured.measures[frame.key].min_width
        self.placement.width[frame.key] = max(need, least)
        title = cite(frame.title, "limiting frame title") if frame.title else ()
        self.placement.width_causes[frame.key] = (title if least > need else union(causes, title)
                                                  if least == need else causes)

    def _extents(self, frame: Frame) -> tuple[int, int, Causes, Causes]:
        """Reach of a down frame's content left and right of its alignment
        axis, and the spans that set each: children, lane labels and bypass
        channels with their stroke. Places the subtree provisionally about
        x = 0 and solves its lanes there; final placement translates it."""
        for c in frame.children:
            self.place(c, -self._half(c))
        lanes = self.lanes.solve(frame, self.placement)
        lo, hi, left_causes, right_causes = bounds(self.lanes.reach(frame, self.placement, lanes))
        return -lo, hi, left_causes, right_causes

    def _half(self, item: Element | Frame) -> int:
        """Distance from a centred child's left edge to the axis."""
        return (self.placement.width[item_key(item)] + 1) // 2

    def place(self, item: Element | Frame, left: int) -> None:
        key = item_key(item)
        self.placement.x[key] = left
        if isinstance(item, Element):
            return
        pad = self.measured.measures[key].padding
        if item.direction is Direction.ACROSS:
            x = left + pad.left
            for i, c in enumerate(item.children):
                self.place(c, x)
                x += self.placement.width[item_key(c)] + self.labels.slot_gap((key, i))
        else:
            axis = left + self.axis[key]
            for c in item.children:
                self.place(c, axis - self._half(c))

    def _shift(self, item: Element | Frame, dx: int) -> None:
        self.placement.x[item_key(item)] += dx
        if isinstance(item, Frame):
            for c in item.children:
                self._shift(c, dx)

    def _centre2(self, key: ItemKey) -> int:
        return 2 * self.placement.x[key] + self.placement.width[key]

    def place_rows(self, children: tuple[Element | Frame, ...]) -> None:
        anchors = self.topology.row_plan.anchors
        axis = None
        for row in self.topology.row_plan.rows:
            for i in row:
                item = children[i]
                self.place(item, 0)
                if i in anchors:
                    p = anchors[i]
                    dx = (self._centre2(p.anchor) - self._centre2(p.child)) // 2
                elif axis is None:
                    dx = 0
                else:
                    dx = (axis - self._centre2(item_key(item))) // 2
                self._shift(item, dx)
                if axis is None:
                    axis = self._centre2(item_key(item))
            for a, b in itertools.pairwise(row):
                (_, a_right), (b_left, _) = (self.placement.x_span(item_key(children[n])) for n in (a, b))
                if b_left < a_right + self.sp.gap:
                    other = anchors[a].span if a in anchors else children[a].span
                    fail(Code.PLACEMENT, "anchored items in one row would overlap or reverse order; "
                         "more width cannot separate tied centres", anchors[b].span,
                         [Related(other, "competing item")], "Anchor the items to distinct, ordered columns.")


class _LaneSolver:
    """Lane and channel x for the legs of one down arrangement, from x
    placement only (E, second row)."""

    def __init__(self, topology: Topology, measured: Measurements, labels: LabelPlan, diagram=None):
        self.topology, self.measured, self.labels = topology, measured, labels
        self.diagram = diagram
        self.sp = strokes.stage_spacing(diagram, measured) if diagram is not None else SP

    def gap(self, ordinal: int) -> int:
        """Line-to-label distance of one message."""
        return strokes.label_gap(self.diagram, ordinal, self.sp)

    def stroke_reach(self, ordinal: int) -> int:
        return strokes.reach(strokes.edge_line(strokes.message_style(self.diagram, ordinal)).width)

    def solve(self, frame: Frame, placed: HorizontalPlacement) -> Lanes:
        """Lanes between each pair of adjacent rows: a lane at a transit
        uses the transit's slot; up to two free lanes centre in the span the
        two boxes share, shifted right past entered frame titles. Then the
        arrangement's bypass channels."""
        lane_x: dict[PlannedLeg, int] = {}
        sides: dict[PlannedLeg, Side] = {}
        pairs: dict[tuple, list[PlannedLeg]] = {}
        for leg in self.topology.legs_in(LegKind.LANE, frame.key):
            if leg in self.labels.places:
                sides[leg] = Side.WEST
            pairs.setdefault((leg.gap_index, frozenset((leg.source, leg.target))), []).append(leg)
        for legs in pairs.values():
            free: list[PlannedLeg] = []
            for leg in legs:
                if self.topology.transit_of(leg):
                    self._transit_lane(leg, placed, lane_x, sides)
                else:
                    free.append(leg)
            if not free:
                continue
            free.sort(key=lambda leg: leg.message.key)
            if len(free) > 2:
                fail(Code.ROUTE, f"e{free[2].message.key} is a third message between the same adjacent rows; "
                     "v1 supports two parallel lanes per pair", free[2].message.span,
                     [Related(leg.message.span, f"e{leg.message.key} here") for leg in free[:2]],
                     "Route the message through another node or remove it.")
            (a_left, a_right), (b_left, b_right) = placed.x_span(free[0].source), placed.x_span(free[0].target)
            lo, hi = max(a_left, b_left) + self.sp.corner, min(a_right, b_right) - self.sp.corner
            start = (lo + hi - self.sp.vertical_lane * (len(free) - 1)) // 2
            for n, leg in enumerate(free):
                lane_x[leg] = start + n * self.sp.vertical_lane
                if leg in sides and len(free) == 2:
                    sides[leg] = Side.WEST if n == 0 else Side.EAST
            shift = max(self._title_clearance(leg, lane_x[leg], placed) for leg in free)
            for leg in free:
                lane_x[leg] += shift
                for end in (leg.source, leg.target):  # G10: a free lane meets an END slot within range
                    for s in self.measured.slot_plans.get(end, SlotPlan(())).slots:
                        if s.side in (Side.NORTH, Side.SOUTH) and slot_leg(s, end, (leg,)) is leg:
                            low = placed.x[end] + self._equal_low(end, s)
                            lane_x[leg] = min(max(lane_x[leg], low), placed.x[end] + s.high)
            for leg in free:
                if not lo <= lane_x[leg] <= hi:
                    fail(Code.ROUTE, f"e{leg.message.key}: no lane clears the frame titles within the shared span",
                         leg.message.span, fix="Widen the boxes or shorten the frame title.")
        channel_x, channel_causes = self._channels(frame, placed, lane_x, sides)
        return Lanes(lane_x, sides, channel_x, channel_causes)

    def _transit_slot(self, leg: PlannedLeg):
        transit = self.topology.transit_of(leg)
        side = leg.source_side if leg.source == transit else leg.target_side
        return next((s for s in self.measured.slot_plans[transit].slots
                     if s.side is side and slot_leg(s, transit, (leg,)) is leg), None)

    def transit_lanes(self, transit: str, placed: HorizontalPlacement) -> dict[PlannedLeg, int]:
        """G10 (D21): x of every lane at ``transit``, chosen per side inside
        each slot's range, the reach of the box at the lane's other end and
        the plan's separation, keeping slot order. A passage that turns from
        a west or east slot prefers the turn farthest from that side (the
        elbow's outer turn); other lanes prefer ``low``. A lane moves from its
        preferred end only as far as reaching its box requires; an
        unreachable box keeps the nearest in-range value for G07 widening
        or the diagnostic."""
        plan = self.measured.slot_plans[transit]
        x0, corner = placed.x[transit], self.sp.corner
        lanes = [leg for leg in self.topology.legs
                 if leg.kind is LegKind.LANE and self.topology.transit_of(leg) == transit]
        found: dict[PlannedLeg, int] = {}
        for side in (Side.NORTH, Side.SOUTH):
            items = []
            for leg in lanes:
                slot = self._transit_slot(leg)
                if slot is None or slot.side is not side:
                    continue
                turn = next((s.side for s in plan.slots if s.edge == slot.edge and s.side in (Side.WEST, Side.EAST)),
                            None)
                other = leg.target if leg.source == transit else leg.source
                left, right = placed.x_span(other)
                lo, hi = x0 + self._equal_low(transit, slot), x0 + slot.high
                items.append((turn is Side.WEST, lo, hi, left + corner, right - corner, leg))
            high_first = [i for i in items if i[0]]
            low_first = [i for i in items if not i[0]]
            previous = None
            for _, lo, hi, reach_lo, reach_hi, leg in sorted(high_first, key=lambda i: (-i[2], i[5].message.key)):
                x = min(hi, reach_hi, previous - plan.min_separation if previous is not None else hi)
                found[leg] = previous = max(x, lo)
            previous = None
            for _, lo, hi, reach_lo, reach_hi, leg in sorted(low_first, key=lambda i: (i[1], i[5].message.key)):
                x = max(lo, reach_lo, previous + plan.min_separation if previous is not None else lo)
                found[leg] = previous = min(x, hi)
        return found

    def _equal_low(self, transit: str, slot) -> int:
        """A lane's offset: its slot's low, or the largest low of the
        north-south slots it must equal (G10)."""
        plan = self.measured.slot_plans[transit]
        lows = {s.name: s.low for s in plan.slots}
        partners = [b if a == slot.name else a for a, b in plan.equalities if slot.name in (a, b)]
        return max([slot.low, *(lows[n] for n in partners if n in lows)])

    def lane_reach(self, diagram, placed: HorizontalPlacement) -> dict[str, int]:
        """Boxes a transit lane misses: element id -> the least width, of the
        box's parity, that keeps its centre and meets the lane clear of
        its corners."""
        need: dict[str, int] = {}
        for leg in self.topology.legs:
            transit = self.topology.transit_of(leg) if leg.kind is LegKind.LANE else None
            slot = self._transit_slot(leg) if transit else None
            if slot is None:
                continue
            other = leg.target if leg.source == transit else leg.source
            if self.topology.elements[other].role is Role.TRANSIT:
                continue
            x = self.transit_lanes(transit, placed)[leg]
            left, right = placed.x_span(other)
            if left + self.sp.corner <= x <= right - self.sp.corner:
                continue
            width = right - left
            least = max(width, abs(2 * x - (left + right)) + 2 * self.sp.corner)
            least += (least - width) % 2
            need[other] = max(need.get(other, 0), least)
        return need

    def _transit_lane(self, leg: PlannedLeg, placed: HorizontalPlacement, lane_x: dict[PlannedLeg, int],
                      sides: dict[PlannedLeg, Side]) -> None:
        """A lane at the transit's slot; its label takes the side of the
        transit's external label. Raises ``ROUTE`` when the slot is missing
        or the lane misses the other box's corners or a frame title."""
        transit = self.topology.transit_of(leg)
        side = leg.source_side if leg.source == transit else leg.target_side
        edge = leg.message.key
        slot = self._transit_slot(leg)
        if slot is None:
            fail(Code.ROUTE, f"e{edge}: transit {transit!r} offers no {side.value} slot",
                 leg.message.span, [Related(self.topology.elements[transit].span, "transit declaration")])
        x = lane_x[leg] = self.transit_lanes(transit, placed)[leg]
        external = next((e for e in self.measured.measures[transit].external_labels if e.edge == edge), None)
        if leg in sides and external is not None:
            sides[leg] = Side.EAST if external.side is Side.EAST else Side.WEST
        other = leg.target if leg.source == transit else leg.source
        left, right = placed.x_span(other)
        related = [Related(self.topology.elements[other].span, "endpoint")]
        if not left + self.sp.corner <= x <= right - self.sp.corner:
            width = right - left
            least = max(width, abs(2 * x - (left + right)) + 2 * self.sp.corner)
            fail(Code.ROUTE, f"e{edge}: transit lane x {x} does not reach {other!r} clear of its corners",
                 leg.message.span, related,
                 f"Give {other!r} room to widen to {least + (least - width) % 2} px, or place it under the transit.")
        if self._title_clearance(leg, x, placed):
            fail(Code.ROUTE, f"e{edge}: transit lane x {x} crosses a frame title above {other!r}",
                 leg.message.span, related, "Shorten the frame title, or widen the transit so its lanes clear it.")

    def _title_clearance(self, leg: PlannedLeg, x: int, placed: HorizontalPlacement) -> int:
        """How far right the lane at ``x`` must move to clear the protected
        title spans of the frames it enters from above."""
        lower = leg.target if leg.target_side is Side.NORTH else leg.source
        parent = self.topology.elements[lower].parent
        shift = 0
        for frame_key in (parent[:n] for n in range(len(leg.arrangement) + 1, len(parent) + 1)):
            for protected in self.measured.measures[frame_key].protected:
                left, right = placed.x[frame_key] + protected.left, placed.x[frame_key] + protected.right
                gap = self.gap(leg.message.key)
                if left - gap <= x + shift <= right + gap:
                    shift = right + gap - x
        return shift

    def _channels(self, frame: Frame, placed: HorizontalPlacement, lane_x: dict[PlannedLeg, int],
                  sides: dict[PlannedLeg, Side]) -> tuple[dict[PlannedLeg, int], dict[PlannedLeg, Causes]]:
        """Spec E: bypass channels beyond the whole arrangement and its lane
        labels, past each source label, nested outward by depth on the side
        the topology assigned."""
        legs = self.topology.legs_in(LegKind.BYPASS, frame.key)
        if not legs:
            return {}, {}
        lo, hi, left_causes, right_causes = bounds(self.content(frame, placed, lane_x, sides))
        right, left = hi + self.sp.horizontal_lane, lo - self.sp.horizontal_lane
        for leg in legs:
            reach = self.measured.labels[leg.message.key].width + 2 * self.gap(leg.message.key)
            x0, x1 = placed.x_span(leg.source)
            cause = union(placed.width_causes[leg.source], cite(leg.message.label, "limiting label"))
            if leg.source_side is Side.EAST:
                if x1 + reach >= right:
                    right_causes = cause if x1 + reach > right else union(right_causes, cause)
                    right = x1 + reach
            elif x0 - reach <= left:
                left_causes = cause if x0 - reach < left else union(left_causes, cause)
                left = x0 - reach
        channel_x: dict[PlannedLeg, int] = {}
        channel_causes: dict[PlannedLeg, Causes] = {}
        for leg in legs:
            step = self.sp.vertical_lane * leg.channel_depth
            east = leg.source_side is Side.EAST
            channel_x[leg] = right + step if east else left - step
            channel_causes[leg] = union(right_causes if east else left_causes, cite(leg.message, "bypass"))
        return channel_x, channel_causes

    def content(self, frame: Frame, placed: HorizontalPlacement, lane_x: dict[PlannedLeg, int],
                sides: dict[PlannedLeg, Side]) -> list[Reach]:
        """A down arrangement's children and the labels of its lanes."""
        items = [(*placed.x_span(item_key(c)), placed.width_causes[item_key(c)]) for c in frame.children]
        for leg in self.topology.legs_in(LegKind.LANE, frame.key):
            if leg in sides:
                width, x = self.measured.labels[leg.message.key].width, lane_x[leg]
                gap = self.gap(leg.message.key)
                left = x + gap if sides[leg] is Side.EAST else x - gap - width
                items.append((left, left + width, cite(leg.message.label, "limiting label")))
        return items

    def reach(self, frame: Frame, placed: HorizontalPlacement, lanes: Lanes) -> list[Reach]:
        """Everything a down arrangement places beside its axis: its
        content and its channels' strokes."""
        channels = [(lanes.channel_x[leg] - self.stroke_reach(leg.message.key),
                     lanes.channel_x[leg] + self.stroke_reach(leg.message.key), lanes.channel_causes[leg])
                    for leg in self.topology.legs_in(LegKind.BYPASS, frame.key)]
        return self.content(frame, placed, lanes.lane_x, lanes.lane_label_sides) + channels
