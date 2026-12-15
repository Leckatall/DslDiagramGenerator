"""Fixture ``legacy_gateway``: elbow.py as released at 9e38107 (API 1, no
capabilities), changed only to import from ``dsl_diagram.providers``.

``elbow.transit``: a west/south turning passthrough (spec I).

Register the entry point ``elbow = "dsl_diagram.elbow:register"`` in group
``dsl_diagram.providers``. The provider uses only the title block, incident
directions, measured labels and its allocated bounds. Tracks are ranked by
ordinal: rank ``k`` uses the k-th west track from the top and the south slot
``min_width - 16 - 24*k``, so the upper track takes the outer turn.
"""

from __future__ import annotations

from dataclasses import dataclass

from dsl_diagram.providers import (
    API_VERSION,
    Anchor,
    Command,
    Corridor,
    DrawLine,
    DrawRect,
    ExternalLabel,
    Incident,
    Measure,
    MeasureRequest,
    Paint,
    PaintRequest,
    Passage,
    PassageCandidate,
    ProviderDescriptor,
    Rect,
    Role,
    RouteConflict,
    RouteRequest,
    RouteResult,
    Side,
    Slot,
    SlotPlan,
    SlotRequest,
    SlotUse,
    Spacing,
    TextBlock,
    RADIUS,
    baseline,
    even,
    title_text,
)

TRACK_GAP = 16  # between horizontal tracks
TURN_GAP = 24  # between vertical runs
OPEN = 2**31 - 1  # west slots may move down as the core grows the box


@dataclass(frozen=True)
class _Track:
    rank: int
    incident: Incident
    y: int  # minimum track offset from the top
    pocket: Rect | None  # west-entry label pocket at the minimum track


def band_height(title: TextBlock, spacing: Spacing) -> int:
    """Title band including its bottom divider."""
    return max(spacing.frame_header, title.height + spacing.frame_title_padding)


def slot_name(edge: int, side: Side, use: SlotUse) -> str:
    """``e3.west.entry``: names carry the direction of travel."""
    return f"e{edge}.{side.value}.{use.value}"


def _parse(name: str) -> tuple[int, Side, SlotUse]:
    edge, side, use = name.split(".")
    return int(edge[1:]), Side(side), SlotUse(use)


def _sides(incident: Incident) -> tuple[Side, Side]:
    pair = (incident.entry, incident.exit)
    if pair not in ((Side.WEST, Side.SOUTH), (Side.SOUTH, Side.WEST)):
        raise ValueError(
            f"e{incident.edge}: elbow supports west/south passages only, got "
            f"{incident.entry} to {incident.exit}"
        )
    return pair  # type: ignore[return-value]


def _tracks(title: TextBlock, spacing: Spacing, incidents: tuple[Incident, ...]) -> list[_Track]:
    tracks: list[_Track] = []
    above = band_height(title, spacing)
    for rank, incident in enumerate(incidents):
        _sides(incident)
        if incident.entry is Side.WEST:
            label = incident.label
            y = above + spacing.lane_text + label.height + spacing.lane_text
            pocket = Rect(spacing.pocket_end, y - spacing.lane_text - label.height, label.width, label.height)
        else:
            y, pocket = above + TRACK_GAP, None
        tracks.append(_Track(rank, incident, y, pocket))
        above = y
    return tracks


class ElbowTransit:
    role = Role.TRANSIT

    def measure(self, request: MeasureRequest) -> Measure:
        s, title = request.spacing, request.title
        tracks = _tracks(title, s, request.incidents)
        n = len(tracks)
        width = max(s.box_min_width, title.width + s.box_padding, 2 * s.corner + TURN_GAP * max(0, n - 1))
        for t in tracks:
            if t.pocket is not None:
                turn_from_right = s.corner + TURN_GAP * t.rank
                width = max(width, t.pocket.right + s.pocket_end + turn_from_right)
        width = even(width)
        height = max(s.box_min_height, (tracks[-1].y if tracks else band_height(title, s)) + s.corner)
        band = band_height(title, s)
        corridors = []
        for t in tracks:
            x = width - s.corner - TURN_GAP * t.rank
            corridors.append(Corridor(f"e{t.incident.edge}", t.incident.edge,
                                      Rect(0, t.y, x, height - t.y), t.pocket))
        return Measure(
            min_width=width,
            min_height=height,
            protected=(Rect(0, 0, width, band),),
            corridors=tuple(corridors),
            external_labels=tuple(
                ExternalLabel(t.incident.edge, Side.WEST) for t in tracks if t.incident.entry is Side.SOUTH
            ),
        )

    def slots(self, request: SlotRequest) -> SlotPlan:
        m = request.measure
        lows = {c.edge: c.rect.y for c in m.corridors}
        slots: list[Slot] = []
        for rank, incident in enumerate(request.incidents):
            entry, _exit = _sides(incident)
            west_use, south_use = (SlotUse.ENTRY, SlotUse.EXIT) if entry is Side.WEST else (SlotUse.EXIT, SlotUse.ENTRY)
            x = m.min_width - 16 - TURN_GAP * rank
            low = lows.get(incident.edge, 0)
            slots.append(Slot(slot_name(incident.edge, Side.WEST, west_use), incident.edge, Side.WEST, west_use, low, OPEN))
            slots.append(Slot(slot_name(incident.edge, Side.SOUTH, south_use), incident.edge, Side.SOUTH, south_use, x, x))
        return SlotPlan(tuple(slots), min_separation=TRACK_GAP)

    def route(self, request: RouteRequest) -> RouteResult:
        w, h = request.bounds.width, request.bounds.height
        found: dict[int, dict[Side, int]] = {}
        inbound_west: set[int] = set()
        for name, offset in request.slots.items():
            edge, side, use = _parse(name)
            found.setdefault(edge, {})[side] = offset
            if side is Side.WEST and use is SlotUse.ENTRY:
                inbound_west.add(edge)
        legs: list[tuple[int, int, int]] = []
        for edge in sorted(found):
            y = found[edge].get(Side.WEST)
            x = found[edge].get(Side.SOUTH)
            if x is None or y is None:
                return RouteConflict((edge,), "missing west or south slot", Side.WEST if y is None else Side.SOUTH)
            if not (16 <= x <= w - 16):
                return RouteConflict((edge,), f"turn x {x} leaves no 16 px corner", Side.SOUTH,
                                     needed_width=max(0, x + 16 - w))
            if not (16 <= y <= h - 16):
                return RouteConflict((edge,), f"track y {y} leaves no 16 px corner", Side.WEST,
                                     needed_height=max(0, y + 16 - h))
            legs.append((edge, x, y))
        # Upper tracks must take outer turns, else two legs cross.
        for i, (e1, x1, y1) in enumerate(legs):
            for e2, x2, y2 in legs[i + 1:]:
                if y1 == y2 or x1 == x2 or (y1 < y2) != (x1 > x2):
                    return RouteConflict((e1, e2), "tracks cross or share a line", Side.WEST)
        passages = []
        for edge, x, y in legs:
            label = request.labels.get(edge)
            inbound = edge in inbound_west
            if label is not None and inbound:
                if label.bottom + 8 > y or label.right + 8 > x or label.left < 8:
                    return RouteConflict((edge,), "label pocket does not fit before the turn", Side.WEST,
                                         needed_width=max(0, label.right + 8 - x))
                if any(label.overlaps(p) for p in request.forbidden):
                    return RouteConflict((edge,), "label pocket collides with the title band", Side.WEST,
                                         needed_height=max(p.bottom for p in request.forbidden) - label.top + 8)
            for rect in request.forbidden:
                if _hits(rect, x, y, h):
                    return RouteConflict((edge,), "passage crosses the divider or an obstruction", Side.WEST,
                                         needed_height=max(0, rect.bottom - y + 16))
            points = ((0, y), (x, y), (x, h))
            if not inbound:
                points = tuple(reversed(points))
            passages.append(Passage(edge, (PassageCandidate(points, label if inbound else None),)))
        return tuple(passages)

    def paint(self, request: PaintRequest) -> tuple[Command, ...]:
        b, t = request.bounds, request.title
        band = band_height(t, Spacing())
        top = (band - t.line_height) // 2
        return (
            DrawRect(b, Paint.FILL, Paint.LINE, RADIUS),
            title_text(t, b.width // 2, baseline(top, t.line_height), Anchor.MIDDLE),
            DrawLine(((0, band), (b.width, band))),
        )


def _hits(rect: Rect, x: int, y: int, h: int) -> bool:
    horizontal = Rect(0, y - 1, x + 1, 2)
    vertical = Rect(x - 1, y - 1, 2, h - y + 1)
    return rect.overlaps(horizontal) or rect.overlaps(vertical)


def register() -> ProviderDescriptor:
    return ProviderDescriptor(api=API_VERSION, providers={"transit": ElbowTransit()})
