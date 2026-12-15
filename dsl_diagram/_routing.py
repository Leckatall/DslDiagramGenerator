"""Routes and label boxes (spec E, F, I).

``route_messages`` asks each used transit's provider for its passages, then
joins every message's legs into one route: a track or lane runs straight
between box sides at its y or x, a bypass leaves its source, runs along its
channel and enters its target. Each label box sits where its owning leg's
place puts it.
"""

from __future__ import annotations

import itertools

from . import _provider_calls as checked
from . import _strokes as strokes
from ._geometry import Blocked, Route, Run, merge
from ._geometry import fail as blocked
from ._horizontal import HorizontalPlacement, Lanes
from ._measurement import LabelPlace, LabelPlan, Measurements
from ._provider_api import provider_capabilities
from ._topology import ItemKey, LegKind, PlannedLeg, Topology, fail, item_key, slot_leg
from ._vertical import VerticalPlacement
from .model import (
    Code,
    Diagnostic,
    Point,
    Rect,
    Registry,
    Related,
    ResolvedDiagram,
    Role,
    RouteConflict,
    RouteRequest,
    Side,
    Stage,
)


def item_rects(diagram: ResolvedDiagram, placed: HorizontalPlacement,
               vertical: VerticalPlacement) -> dict[ItemKey, Rect]:
    """Every non-root frame, in preorder, then every element."""
    keys = [item_key(f) for f in diagram.frames() if not f.is_root] + [e.id for e in diagram.elements]
    return {k: Rect(placed.x[k], vertical.y[k], placed.width[k], vertical.height[k]) for k in keys}


def route_messages(diagram: ResolvedDiagram, topology: Topology, measured: Measurements, labels: LabelPlan,
                   rects: dict[ItemKey, Rect], vertical: VerticalPlacement, lanes: Lanes,
                   registry: Registry, *, pick=None, counts=None) -> list[Route]:
    """Routes in message order, after every transit's passages. ``pick``
    selects a passage candidate by edge (default 0); ``counts`` receives
    each via edge's number of candidates for the search (C8, G11)."""
    router = _Router(diagram, topology, measured, labels, rects, vertical, lanes)
    router.pick, router.counts = pick or {}, counts if counts is not None else {}
    return router.routes(registry)


class _Router:
    def __init__(self, diagram: ResolvedDiagram, topology: Topology, measured: Measurements, labels: LabelPlan,
                 rects: dict[ItemKey, Rect], vertical: VerticalPlacement, lanes: Lanes):
        self.diagram, self.topology, self.measured, self.labels = diagram, topology, measured, labels
        self.rects, self.vertical, self.lanes = rects, vertical, lanes
        self.sp = strokes.stage_spacing(diagram, measured)

    def routes(self, registry: Registry) -> list[Route]:
        for e in self.diagram.elements:  # G10: actual offsets of every element's slots
            if e.role is not Role.TRANSIT and self.measured.slot_plans.get(e.id, None) is not None:
                self._check_offsets(e, self._slot_offsets(e))
        passages = self._passages(registry)
        legs_of: dict[int, list[PlannedLeg]] = {}
        for leg in self.topology.legs:
            legs_of.setdefault(leg.message.key, []).append(leg)
        routes = []
        for m in self.diagram.messages:
            points: list[Point] = []
            runs = []
            for n, leg in enumerate(legs_of[m.key]):
                if leg.kind is LegKind.BYPASS:
                    run = self._bypass_points(leg)
                else:
                    run = (self._attach(leg, leg.source, leg.source_side), self._attach(leg, leg.target, leg.target_side))
                runs.append(Run(leg.source, leg.target, run))
                points += run
                if n == 0 and m.via:
                    points.extend(passages.get(m.key, ()))
            owner = next(leg for leg in legs_of[m.key] if leg.owns_label)
            style = strokes.message_style(self.diagram, m.key)
            routes.append(Route(m, tuple(runs), merge(points), self._label_rect(owner),
                                strokes.edge_line(style), strokes.edge_head(style)))
        return routes

    def _attach(self, leg: PlannedLeg, element: str, side: Side) -> Point:
        """Where a track or lane meets the element's side."""
        r = self.rects[element]
        if side in (Side.EAST, Side.WEST):
            return (r.right if side is Side.EAST else r.left), self.vertical.track_y[leg]
        return self.lanes.lane_x[leg], (r.bottom if side is Side.SOUTH else r.top)

    def _bypass_points(self, leg: PlannedLeg) -> tuple[Point, ...]:
        """Out from the source side, along the channel, in to the target."""
        ends = []
        for e in (leg.source, leg.target):
            r = self.rects[e]
            offset = self.measured.attachment_offsets[(leg.message.key, e)]
            ends.append((r.right if leg.source_side is Side.EAST else r.left, r.top + offset))
        (xs, ys), (xt, yt) = ends
        x = self.lanes.channel_x[leg]
        return ((xs, ys), (x, ys), (x, yt), (xt, yt))

    def _label_rect(self, leg: PlannedLeg) -> Rect:
        label = self.measured.labels[leg.message.key]
        place = self.labels.places[leg]
        gap = strokes.label_gap(self.diagram, leg.message.key, self.sp)
        if place is LabelPlace.GAP:
            left_slot = self.diagram.frame(leg.arrangement).children[leg.gap_index]
            left = self.rects[item_key(left_slot)].right + gap
            return Rect(left, self.vertical.track_y[leg] - gap - label.height, label.width, label.height)
        if place is LabelPlace.POCKET:
            left = self.rects[leg.target].left + self.sp.pocket_end
            return Rect(left, self.vertical.track_y[leg] - gap - label.height, label.width, label.height)
        if place is LabelPlace.LEAD:
            (x, y), _ = self._bypass_points(leg)[:2]
            left = x + gap if leg.source_side is Side.EAST else x - gap - label.width
            return Rect(left, y - gap - label.height, label.width, label.height)
        top = self.vertical.gap_tops[(leg.arrangement, leg.gap_index)] + self.sp.corner
        x = self.lanes.lane_x[leg]
        if self.lanes.lane_label_sides[leg] is Side.EAST:
            return Rect(x + gap, top, label.width, label.height)
        return Rect(x - gap - label.width, top, label.width, label.height)

    def _slot_offsets(self, e) -> dict[str, int]:
        """Each slot's actual offset on ``e``: its track's or bypass lead's
        y below the top, or its lane's x from the left. A missing leg is a
        provider defect; an offset outside ``low..high`` is choice-dependent."""
        r = self.rects[e.id]
        offsets: dict[str, int] = {}
        for slot in self.measured.slot_plans[e.id].slots:
            leg = slot_leg(slot, e.id, self.topology.legs)
            if leg is None:
                fail(Code.ROUTE, f"e{slot.edge}: slot {slot.name} has no matching leg", e.span)
            if leg.kind is LegKind.BYPASS:
                offset = self.measured.attachment_offsets[(leg.message.key, e.id)]
            elif slot.side in (Side.WEST, Side.EAST):
                offset = self.vertical.track_y[leg] - r.top
            else:
                offset = self.lanes.lane_x[leg] - r.left
            if not slot.low <= offset <= slot.high:
                blocked(Code.ROUTE, f"e{slot.edge}: slot {slot.name} offset {offset} outside {slot.low}..{slot.high}",
                        leg.message.span, [Related(e.span, "declaration")],
                        "Give the element more room, or change its provider's slot range.", edges=(slot.edge,))
            offsets[slot.name] = offset
        return offsets

    def _check_offsets(self, t, offsets: dict[str, int]) -> None:
        """G10: actual offsets keep the plan's same-side separation and
        equalities, else a choice-dependent ROUTE naming both slots."""
        plan = self.measured.slot_plans[t.id]
        by_name = {s.name: s for s in plan.slots}
        spans = {m.key: m.span for m in self.diagram.messages}
        for side in Side:
            used = sorted((offsets[s.name], s.name) for s in plan.slots if s.side is side and s.name in offsets)
            for (o1, n1), (o2, n2) in itertools.pairwise(used):
                if o2 - o1 < plan.min_separation:
                    a, b = by_name[n1], by_name[n2]
                    blocked(Code.ROUTE, f"e{b.edge}: slot {n2} at {o2} is {o2 - o1} px from {n1}; "
                            f"{t.id!r} requires {plan.min_separation}", spans[b.edge],
                            [Related(t.span, "transit declaration")],
                            "Move the messages apart, or give the transit more room.", edges=(a.edge, b.edge))
        for n1, n2 in plan.equalities:
            if n1 in offsets and n2 in offsets and offsets[n1] != offsets[n2]:
                a, b = by_name[n1], by_name[n2]
                blocked(Code.ROUTE, f"e{b.edge}: slot {n2} at {offsets[n2]} must equal {n1} at {offsets[n1]} "
                        f"for {t.id!r}", spans[b.edge], [Related(t.span, "transit declaration")],
                        "Align the rows on both sides of the transit, or use a provider without the equality.",
                        edges=(a.edge, b.edge))

    def _passages(self, registry: Registry) -> dict[int, tuple[Point, ...]]:
        """Each used transit's chosen passages, by message ordinal, in
        diagram coordinates. Raises ``ROUTE`` when a slot's leg is missing
        or out of its range, or when the provider reports a conflict."""
        found: dict[int, tuple[Point, ...]] = {}
        for t in (e for e in self.diagram.elements if e.role is Role.TRANSIT):
            r = self.rects[t.id]
            offsets: dict[str, int] = {}
            pockets: dict[int, Rect] = {}
            offsets.update(self._slot_offsets(t))
            for slot in self.measured.slot_plans[t.id].slots:
                leg = slot_leg(slot, t.id, self.topology.legs)
                if self.labels.places.get(leg) is LabelPlace.POCKET:
                    pockets[slot.edge] = self._label_rect(leg).translate(-r.left, -r.top)
            self._check_offsets(t, offsets)
            local = Rect(0, 0, r.width, r.height)
            spacings = getattr(self.measured, "spacings", None) or {}
            styled = "styles" in provider_capabilities(registry.get(t.provider))
            style = self.diagram.styles.elements.get(t.id) if styled and self.diagram.styles else None
            request = RouteRequest(t.id, t.span, local, offsets, pockets, self.measured.measures[t.id].protected,
                                   spacing=spacings.get(t.id, self.sp), style=style)
            first = next((m for m in self.diagram.messages if m.via == t.id), None)
            if first is None:
                continue  # an unused transit owns no passage
            # Each edge's provider failure cites that edge's message.
            spans = {leg.message.key: leg.message.span for leg in self.topology.legs
                     if t.id in (leg.source, leg.target)}
            result = checked.transit_passages(registry, t.provider, request, self.measured.slot_plans[t.id],
                                              span=first.span, spans=spans,
                                              widths={k: strokes.edge_line(strokes.message_style(self.diagram, k)).width
                                                      for k in spans},
                                              pick=getattr(self, "pick", {}), counts=getattr(self, "counts", None))
            if isinstance(result, RouteConflict):
                m = next(m for m in self.diagram.messages if m.key == result.edges[0])
                side = f" on the {result.side.value} side" if result.side else ""
                error = Blocked(Diagnostic(
                    Code.ROUTE, f"e{m.key}: {t.id!r} blocks the passage{side}: {result.reason}", Stage.LAYOUT,
                    m.span, (Related(t.span, "transit declaration"),),
                    f"Provide {result.needed_width} px more width or {result.needed_height} px more height, "
                    "or change the route."), tuple(result.edges))
                if result.needed_width > 0 or result.needed_height > 0:
                    error.growth = (t.id, result.needed_width, result.needed_height)  # G11: one grant per transit
                raise error
            for edge, candidate in result.items():
                found[edge] = tuple((x + r.left, y + r.top) for x, y in candidate.points)
        return found
