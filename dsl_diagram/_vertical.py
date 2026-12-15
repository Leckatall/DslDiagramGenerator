"""Vertical placement and horizontal tracks (spec C.3, C.4, E).

``place_vertically`` places rows top to bottom. A down frame stacks its
children with gaps deepened by lane labels; an across frame sweeps its
tracks in order, so each track sits below the corners of the boxes it joins
and below the track before, and boxes grow to reach the rows they serve.
It needs no x coordinates. Only this module's placer writes the maps of a
``VerticalPlacement``; the returned record is frozen but its maps are plain
dicts, read-only by convention.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import _strokes as strokes
from ._measurement import Gap, LabelPlace, LabelPlan, Measurements
from ._topology import ItemKey, LegKind, PlannedLeg, Topology, fail, item_key, slot_leg
from .model import (
    Code,
    Direction,
    Element,
    Frame,
    FrameKey,
    Related,
    ResolvedDiagram,
    Role,
    Side,
    Spacing,
)

SP = Spacing()
EQUALITY_ROUNDS = 4  # placements that may raise tracks to meet equal slots


@dataclass(frozen=True)
class VerticalPlacement:
    y: dict[ItemKey, int]  # top edge
    height: dict[ItemKey, int]
    track_y: dict[PlannedLeg, int]  # track legs: y of the horizontal run
    gap_tops: dict[Gap, int]  # down gaps: bottom of the item above, where lane labels start


def place_vertically(diagram: ResolvedDiagram, topology: Topology, measured: Measurements,
                     labels: LabelPlan) -> VerticalPlacement:
    """Rows top-down. Equal transit slots (G10) whose tracks the sweep
    placed apart raise the lower one to the other's y and place again, a
    bounded number of times; validation reports any that still differ."""
    floors: dict = {}
    for _ in range(EQUALITY_ROUNDS):
        placer = _VerticalPlacer(topology, measured, labels, diagram, floors)
        top = 0
        for r, row in enumerate(topology.row_plan.rows):
            bottom = max(placer.place(diagram.root.children[i], top) for i in row)
            placer.placement.gap_tops[((), r)] = bottom
            top = bottom + placer.row_gap((), r, False)
        raised = placer.equality_floors()
        if all(floors.get(k, y - 1) >= y for k, y in raised.items()):
            break
        for k, y in raised.items():
            floors[k] = max(floors.get(k, y), y)
    return placer.placement


class _VerticalPlacer:
    """Places items top-down, filling one ``VerticalPlacement``."""

    def __init__(self, topology: Topology, measured: Measurements, labels: LabelPlan, diagram=None,
                 floors=None):
        self.topology, self.measured, self.labels = topology, measured, labels
        self.diagram = diagram
        self.floors = floors or {}  # (transit, slot name) -> least track y, from equal slots
        self.placed_slot: dict = {}  # (transit, slot name) -> its track's y
        self.sp = strokes.stage_spacing(diagram, measured) if diagram is not None else SP
        self.placement = VerticalPlacement({}, {}, {}, {})

    def row_gap(self, key: FrameKey, i: int, in_across: bool) -> int:
        """Space below row ``i``: lane labels deepen it; a stack in an
        across slot is tighter."""
        if (key, i) in self.labels.lane_label_heights:
            return self.sp.stack_gap + self.labels.lane_label_heights[(key, i)]
        return self.sp.stack_gap_slot if in_across else self.sp.stack_gap

    def place(self, item: Element | Frame, top: int, in_across: bool = False) -> int:
        """Place ``item`` with its top at ``top``; return its bottom."""
        key = item_key(item)
        measure = self.measured.measures[key]
        y, height = self.placement.y, self.placement.height
        y[key] = top
        if isinstance(item, Element):
            height[key] = self.measured.min_heights[key]
            return top + height[key]
        if item.direction is Direction.ACROSS:
            bottom = self._sweep(item, top + measure.padding.top)
        else:
            row_top = top + measure.padding.top
            for i, c in enumerate(item.children):
                bottom = self.place(c, row_top)
                self.placement.gap_tops[(key, i)] = bottom
                row_top = bottom + self.row_gap(key, i, in_across)
        bottom = max(bottom + measure.padding.bottom, top + measure.min_height)
        height[key] = bottom - top
        return bottom

    def _sweep(self, frame: Frame, top: int) -> int:
        """Place an across frame's slots, assigning horizontal tracks by
        stack member then ordinal (E, first row); return the lowest bottom."""
        y, height, track_y = self.placement.y, self.placement.height, self.placement.track_y
        elements = self.topology.elements
        slot_of: dict[str, tuple[int, int | None]] = {}  # leaf -> (slot, stack member or None)
        stacks: dict[int, Frame] = {}  # slot -> a down frame of leaves
        bottoms: list[int] = []
        for slot, c in enumerate(frame.children):
            if isinstance(c, Element):
                slot_of[c.id] = (slot, None)
            elif c.direction is Direction.DOWN and all(isinstance(x, Element) for x in c.children):
                stacks[slot] = c
                y[c.key] = top
                for member, x in enumerate(c.children):
                    slot_of[x.id] = (slot, member)
                y[c.children[0].id] = top + self.measured.measures[c.key].padding.top
            else:
                bottoms.append(self.place(c, top, True))
        legs = self.topology.legs_in(LegKind.TRACK, frame.key)
        for leg in legs:
            for e in (leg.source, leg.target):
                if e not in slot_of:
                    fail(Code.ROUTE, f"e{leg.message.key}: {e!r} is nested too deeply for a horizontal route",
                         leg.message.span, [Related(elements[e].span, "endpoint")])
        partners: dict[str, list[str]] = {}
        for leg in legs:
            partners.setdefault(leg.source, []).append(leg.target)
            partners.setdefault(leg.target, []).append(leg.source)
        legs.sort(key=lambda leg: (max(slot_of[leg.source][1] or 0, slot_of[leg.target][1] or 0), leg.message.key))
        current = {slot: 0 for slot in stacks}  # slot -> the stack member placed last
        lowest_track: dict[str, int] = {}  # leaf -> its lowest track so far

        def close(e: str) -> int:
            height[e] = max(self.measured.min_heights[e], lowest_track.get(e, 0) + self.sp.corner - y[e])
            return y[e] + height[e]

        def advance(slot: int, member: int) -> None:
            stack = stacks[slot]
            while current[slot] < member:
                m = current[slot]
                bottom = close(stack.children[m].id)
                self.placement.gap_tops[(stack.key, m)] = bottom
                y[stack.children[m + 1].id] = bottom + self.row_gap(stack.key, m, True)
                current[slot] = m + 1

        previous = None
        last_on_side: dict = {}  # (transit, side) -> the last track's y there
        placed_slot = self.placed_slot
        for leg in legs:
            for e in (leg.source, leg.target):
                slot, member = slot_of[e]
                if member is not None:
                    advance(slot, member)
            for e, other in ((leg.source, leg.target), (leg.target, leg.source)):
                if e not in y:  # a leaf slot aligns to a single stacked neighbour
                    single = len(set(partners[e])) == 1 and slot_of[other][1] is not None
                    y[e] = y[other] if single else top
            partner = max((self.placed_slot[(t, other)] for t, slot, plan in self._transit_slots(leg)
                           for a, b in plan.equalities
                           for other in ((b,) if a == slot.name else (a,) if b == slot.name else ())
                           if (t, other) in self.placed_slot), default=None)
            base = max(y[leg.source], y[leg.target]) + self.sp.corner
            if previous is not None and partner is None:  # an equal pair counts as one track
                base = max(base, previous + self.sp.horizontal_lane)
            lowest = max((y[t] + self._lowest_slot(t, leg) for t in (leg.source, leg.target)
                          if elements[t].role is Role.TRANSIT), default=base)
            for t, slot, plan in self._transit_slots(leg):
                # G10: keep the side's separation and meet an already placed equal slot
                lowest = max(lowest, self.floors.get((t, slot.name), lowest), y[t] + slot.low)
                last = last_on_side.get((t, slot.side))
                if last is not None:
                    lowest = max(lowest, last + plan.min_separation)
                for a, b in plan.equalities:
                    other = b if a == slot.name else a if b == slot.name else None
                    if (t, other) in placed_slot:
                        lowest = max(lowest, placed_slot[(t, other)])
            if self.labels.places.get(leg) in (LabelPlace.GAP, LabelPlace.POCKET):
                track = max(base + self.measured.labels[leg.message.key].height
                            + strokes.label_gap(self.diagram, leg.message.key, self.sp), lowest)
            else:
                track = max(base, lowest)
            track_y[leg] = lowest_track[leg.source] = lowest_track[leg.target] = previous = track
            for t, slot, _plan in self._transit_slots(leg):
                last_on_side[(t, slot.side)] = placed_slot[(t, slot.name)] = track
        for slot, stack in stacks.items():
            advance(slot, len(stack.children) - 1)
        for e, (_slot, member) in slot_of.items():
            if member is None and e not in y:
                y[e] = top
        final = {e: close(e) for e in slot_of}
        for _ in range(2):  # stretch boxes to span the rows they serve
            for e, (slot, member) in slot_of.items():
                if member is None or member == len(stacks[slot].children) - 1:
                    for p in partners.get(e, ()):
                        if final[p] > final[e]:
                            final[e] = final[p]
                            height[e] = final[e] - y[e]
        for e, (_slot, member) in slot_of.items():
            if member is None:
                bottoms.append(final[e])
        for stack in stacks.values():
            measure = self.measured.measures[stack.key]
            bottom = max(final[stack.children[-1].id] + measure.padding.bottom, top + measure.min_height)
            height[stack.key] = bottom - top
            bottoms.append(bottom)
        return max(bottoms)

    def equality_floors(self) -> dict:
        """For each equal pair placed apart, the lower slot's needed y."""
        need: dict = {}
        for t in {t for t, _ in self.placed_slot}:
            for a, b in self.measured.slot_plans[t].equalities:
                ya, yb = self.placed_slot.get((t, a)), self.placed_slot.get((t, b))
                if ya is not None and yb is not None and ya != yb:
                    low = (t, a) if ya < yb else (t, b)
                    need[low] = max(ya, yb)
        return need

    def _transit_slots(self, leg):
        """The west or east slots this track leg uses at either end, with
        plans: transit entry and exit slots and endpoint END slots."""
        for t in (leg.source, leg.target):
            plan = self.measured.slot_plans.get(t)
            if plan is None:
                continue
            for slot in plan.slots:
                if slot.side in (Side.WEST, Side.EAST) and slot_leg(slot, t, (leg,)) is leg:
                    yield t, slot, plan

    def _lowest_slot(self, transit: str, leg) -> int:
        """The least offset below the transit's top for this track leg: the
        low end of the slot it uses (``slot_leg``)."""
        lows = [s.low for s in self.measured.slot_plans[transit].slots
                if s.side in (Side.WEST, Side.EAST) and slot_leg(s, transit, (leg,)) is leg]
        return max(lows, default=self.sp.corner)
