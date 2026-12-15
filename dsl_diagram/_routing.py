"""Routes and label boxes (spec E, F, I).

``route_messages`` asks each used transit's provider for its passages, then
joins every message's legs into one route: a track or lane runs straight
between box sides at its y or x, a bypass leaves its source, runs along its
channel and enters its target. Each label box sits where its owning leg's
place puts it.
"""

from __future__ import annotations

from . import _provider_calls as checked
from . import _strokes as strokes
from ._geometry import Route, Run, merge
from ._horizontal import HorizontalPlacement, Lanes
from ._measurement import LabelPlace, LabelPlan, Measurements
from ._provider_api import provider_capabilities
from ._topology import ItemKey, LegKind, PlannedLeg, Topology, fail, item_key
from ._vertical import VerticalPlacement
from .model import (
    Code,
    Point,
    Rect,
    Registry,
    Related,
    ResolvedDiagram,
    Role,
    RouteConflict,
    RouteRequest,
    Side,
)


def item_rects(diagram: ResolvedDiagram, placed: HorizontalPlacement,
               vertical: VerticalPlacement) -> dict[ItemKey, Rect]:
    """Every non-root frame, in preorder, then every element."""
    keys = [item_key(f) for f in diagram.frames() if not f.is_root] + [e.id for e in diagram.elements]
    return {k: Rect(placed.x[k], vertical.y[k], placed.width[k], vertical.height[k]) for k in keys}


def route_messages(diagram: ResolvedDiagram, topology: Topology, measured: Measurements, labels: LabelPlan,
                   rects: dict[ItemKey, Rect], vertical: VerticalPlacement, lanes: Lanes,
                   registry: Registry) -> list[Route]:
    """Routes in message order, after every transit's passages."""
    return _Router(diagram, topology, measured, labels, rects, vertical, lanes).routes(registry)


class _Router:
    def __init__(self, diagram: ResolvedDiagram, topology: Topology, measured: Measurements, labels: LabelPlan,
                 rects: dict[ItemKey, Rect], vertical: VerticalPlacement, lanes: Lanes):
        self.diagram, self.topology, self.measured, self.labels = diagram, topology, measured, labels
        self.rects, self.vertical, self.lanes = rects, vertical, lanes
        self.sp = strokes.stage_spacing(diagram, measured)

    def routes(self, registry: Registry) -> list[Route]:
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

    def _passages(self, registry: Registry) -> dict[int, tuple[Point, ...]]:
        """Each used transit's chosen passages, by message ordinal, in
        diagram coordinates. Raises ``ROUTE`` when a slot's leg is missing
        or out of its range, or when the provider reports a conflict."""
        found: dict[int, tuple[Point, ...]] = {}
        for t in (e for e in self.diagram.elements if e.role is Role.TRANSIT):
            r = self.rects[t.id]
            offsets: dict[str, int] = {}
            pockets: dict[int, Rect] = {}
            for slot in self.measured.slot_plans[t.id].slots:
                kind = LegKind.TRACK if slot.side in (Side.WEST, Side.EAST) else LegKind.LANE
                leg = next((leg for leg in self.topology.legs if leg.message.key == slot.edge and leg.kind is kind
                            and t.id in (leg.source, leg.target)), None)
                if leg is None:
                    fail(Code.ROUTE, f"e{slot.edge}: slot {slot.name} has no matching leg", t.span)
                if kind is LegKind.TRACK:
                    offset = self.vertical.track_y[leg] - r.top
                else:
                    offset = self.lanes.lane_x[leg] - r.left
                if not slot.low <= offset <= slot.high:
                    fail(Code.ROUTE, f"e{slot.edge}: slot {slot.name} offset {offset} outside {slot.low}..{slot.high}",
                         leg.message.span, [Related(t.span, "transit declaration")])
                offsets[slot.name] = offset
                if self.labels.places.get(leg) is LabelPlace.POCKET:
                    pockets[slot.edge] = self._label_rect(leg).translate(-r.left, -r.top)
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
                                              span=first.span, spans=spans)
            if isinstance(result, RouteConflict):
                m = next(m for m in self.diagram.messages if m.key == result.edges[0])
                side = f" on the {result.side.value} side" if result.side else ""
                fail(Code.ROUTE, f"e{m.key}: {t.id!r} blocks the passage{side}: {result.reason}", m.span,
                     [Related(t.span, "transit declaration")],
                     f"Provide {result.needed_width} px more width or {result.needed_height} px more height, "
                     "or change the route.")
            for edge, candidate in result.items():
                found[edge] = tuple((x + r.left, y + r.top) for x, y in candidate.points)
        return found
