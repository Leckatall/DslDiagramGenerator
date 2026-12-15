"""``elbow.transit``: a turning passthrough (spec I, G08).

Each message enters from one horizontal side, west or east, and leaves
south, or the reverse. All messages through one transit use the same
horizontal side; the east mode mirrors the west mode in x, without label
pockets (an east entry's label stays in the gap outside).

Register the entry point ``elbow = "dsl_diagram.elbow:register"`` in group
``dsl_diagram.providers``. The provider uses only the title block, incident
directions, measured labels and its allocated bounds. Tracks are ranked by
ordinal: rank ``k`` uses the k-th west track from the top and the south slot
``min_width - corner - vertical_lane*k`` (16 and 24 at default spacing), so
the upper track takes the outer turn; in the east mode the turns are
``corner + vertical_lane*k`` from the left. It declares ``content`` (a subtitle
under the title in its band) and ``styles`` (outline width, radius and the
request's spacing).
"""

from __future__ import annotations

from dataclasses import dataclass

from ._provider_builtins import CONTENT_GAP, header_band, outline_extra, text_lines
from ._style import TextRole
from .model import (
    API_VERSION,
    NO_CONTENT,
    Anchor,
    Command,
    Content,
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
)
from .providers import RADIUS, Code, Diagnostic, DiagramError, Stage, even

TRACK_GAP = 16  # between horizontal tracks
TURN_GAP = 24  # between vertical runs
OPEN = 2**31 - 1  # west slots may move down as the core grows the box


@dataclass(frozen=True)
class _Track:
    rank: int
    incident: Incident
    y: int  # minimum track offset from the top
    pocket: Rect | None  # west-entry label pocket at the minimum track


def band_height(title: TextBlock, spacing: Spacing, content: Content = NO_CONTENT) -> int:
    """Title band including its bottom divider: the title and any subtitle,
    padded, grown for the outline."""
    text = title.height
    subtitle = content.get(TextRole.SUBTITLE)
    if subtitle is not None:
        text += CONTENT_GAP + subtitle.height
    return max(spacing.frame_header, text + spacing.frame_title_padding) + outline_extra(spacing)


def _band_width(title: TextBlock, content: Content) -> int:
    subtitle = content.get(TextRole.SUBTITLE)
    return max(title.width, subtitle.width if subtitle is not None else 0)


def slot_name(edge: int, side: Side, use: SlotUse) -> str:
    """``e3.west.entry``: names carry the direction of travel."""
    return f"e{edge}.{side.value}.{use.value}"


def _parse(name: str) -> tuple[int, Side, SlotUse]:
    edge, side, use = name.split(".")
    return int(edge[1:]), Side(side), SlotUse(use)


TURNS = frozenset({(Side.WEST, Side.SOUTH), (Side.SOUTH, Side.WEST),
                   (Side.EAST, Side.SOUTH), (Side.SOUTH, Side.EAST)})
STRAIGHT = frozenset({(Side.WEST, Side.EAST), (Side.EAST, Side.WEST)})
PASSAGES = TURNS | STRAIGHT


def _sides(incident: Incident) -> tuple[Side, Side]:
    pair = (incident.entry, incident.exit)
    if pair not in PASSAGES:
        raise ValueError(
            f"e{incident.edge}: elbow supports west or east to south, the reverse and west to east, "
            f"got {incident.entry} to {incident.exit}"
        )
    return pair  # type: ignore[return-value]


def _horizontal(incident: Incident) -> Side | None:
    """The side a turning passage uses, or None for a straight one."""
    entry, leave = _sides(incident)
    if (entry, leave) in STRAIGHT:
        return None
    return leave if entry is Side.SOUTH else entry


def _mode(element: str, span, incidents: tuple[Incident, ...]) -> Side | None:
    """The one mode every passage uses: turning through WEST or EAST, or
    straight across (None)."""
    sides = {_horizontal(i) for i in incidents}
    if len(sides) > 1:
        used = ", ".join(f"e{i.edge} {i.entry.value} to {i.exit.value}" for i in incidents)
        raise DiagramError(Diagnostic(
            Code.ROUTE,
            f"Messages pass '{element}' in different ways ({used}); one transit turns every "
            "message through the same side, or passes every message straight across.",
            Stage.LAYOUT, span=span,
            fix="Use a second transit for the messages on the other side, or arrange both "
                "neighbours on the same side of this one."))
    return sides.pop() if sides else Side.WEST


def _turn_range(mode: Side, width: int, spacing: Spacing, rank: int, n: int, pocket) -> tuple[int, int]:
    """Feasible turn x of rank ``rank`` among ``n``: from today's outer turn
    (``_turn``) inward, leaving each inner rank its corner and lane pitch
    and keeping a west entry's label pocket left of the turn. The core picks
    the outer end when the box below is reachable (G10, D21)."""
    outer = _turn(mode, width, spacing, rank)
    inner = spacing.corner + spacing.vertical_lane * (n - 1 - rank)
    if mode is Side.WEST:
        least = max(inner, pocket.right + spacing.pocket_end) if pocket is not None else inner
        return min(least, outer), outer
    return outer, max(outer, width - inner)


def _turn(mode: Side, width: int, spacing: Spacing, rank: int) -> int:
    """Turn x of rank ``rank``: the upper track takes the outer turn."""
    offset = spacing.corner + spacing.vertical_lane * rank
    return width - offset if mode is Side.WEST else offset


def _tracks(title: TextBlock, spacing: Spacing, incidents: tuple[Incident, ...],
            content: Content = NO_CONTENT) -> list[_Track]:
    tracks: list[_Track] = []
    above = band_height(title, spacing, content)
    for rank, incident in enumerate(incidents):
        _sides(incident)
        if incident.entry is Side.WEST:  # only a west entry has a pocket
            label = incident.label
            y = above + spacing.lane_text + label.height + spacing.lane_text
            pocket = Rect(spacing.pocket_end, y - spacing.lane_text - label.height, label.width, label.height)
        else:
            y, pocket = above + spacing.horizontal_lane, None
        tracks.append(_Track(rank, incident, y, pocket))
        above = y
    return tracks


class ElbowTransit:
    role = Role.TRANSIT
    capabilities = frozenset({"content", "styles"})
    passages = PASSAGES

    def measure(self, request: MeasureRequest) -> Measure:
        s, title, content = request.spacing, request.title, request.content
        mode = _mode(request.element, request.span, request.incidents)
        if mode is None:
            return _straight_measure(request)
        tracks = _tracks(title, s, request.incidents, content)
        n = len(tracks)
        radius = request.style.radius if request.style is not None else RADIUS
        width = max(s.box_min_width, _band_width(title, content) + s.box_padding + 2 * outline_extra(s),
                    2 * s.corner + s.vertical_lane * max(0, n - 1), 2 * radius + s.stroke)
        for t in tracks:
            if t.pocket is not None:
                turn_from_right = s.corner + s.vertical_lane * t.rank
                width = max(width, t.pocket.right + s.pocket_end + turn_from_right)
        width = even(width)
        band = band_height(title, s, content)
        height = max(s.box_min_height, (tracks[-1].y if tracks else band) + s.corner, 2 * radius + s.stroke)
        corridors = []
        for t in tracks:
            x = _turn(mode, width, s, t.rank)
            rect = Rect(0, t.y, x, height - t.y) if mode is Side.WEST else Rect(x, t.y, width - x, height - t.y)
            corridors.append(Corridor(f"e{t.incident.edge}", t.incident.edge, rect, t.pocket))
        return Measure(
            min_width=width,
            min_height=height,
            protected=(Rect(0, 0, width, band + outline_extra(s)),),
            corridors=tuple(corridors),
            external_labels=tuple(
                ExternalLabel(t.incident.edge, mode) for t in tracks if t.incident.entry is Side.SOUTH
            ),
        )

    def slots(self, request: SlotRequest) -> SlotPlan:
        m, s = request.measure, request.spacing
        mode = _mode(request.element, request.span, request.incidents)
        if mode is None:
            return _straight_slots(request)
        lows = {c.edge: c.rect.y for c in m.corridors}
        pockets = {c.edge: c.pocket for c in m.corridors if c.pocket is not None}
        slots: list[Slot] = []
        n = len(request.incidents)
        for rank, incident in enumerate(request.incidents):
            entry, _exit = _sides(incident)
            side_use, south_use = (SlotUse.ENTRY, SlotUse.EXIT) if entry is mode else (SlotUse.EXIT, SlotUse.ENTRY)
            low = lows.get(incident.edge, 0)
            slots.append(Slot(slot_name(incident.edge, mode, side_use), incident.edge, mode, side_use, low, OPEN))
            turn_low, turn_high = _turn_range(mode, m.min_width, s, rank, n, pockets.get(incident.edge))
            slots.append(Slot(slot_name(incident.edge, Side.SOUTH, south_use), incident.edge, Side.SOUTH, south_use,
                              turn_low, turn_high))
        return SlotPlan(tuple(slots), min_separation=s.horizontal_lane)

    def route(self, request: RouteRequest) -> RouteResult:
        w, h, corner = request.bounds.width, request.bounds.height, request.spacing.corner
        found: dict[int, dict[Side, int]] = {}
        inbound: set[int] = set()
        mode = Side.WEST
        if {_parse(name)[1] for name in request.slots} == {Side.WEST, Side.EAST}:
            return _straight_route(request)
        for name, offset in request.slots.items():
            edge, side, use = _parse(name)
            found.setdefault(edge, {})[side] = offset
            if side is not Side.SOUTH:
                mode = side
                if use is SlotUse.ENTRY:
                    inbound.add(edge)
        legs: list[tuple[int, int, int]] = []
        for edge in sorted(found):
            y = found[edge].get(mode)
            x = found[edge].get(Side.SOUTH)
            if x is None or y is None:
                return RouteConflict((edge,), f"missing {mode.value} or south slot",
                                     mode if y is None else Side.SOUTH)
            if not (corner <= x <= w - corner):
                return RouteConflict((edge,), f"turn x {x} leaves no {corner} px corner", Side.SOUTH,
                                     needed_width=max(0, x + corner - w))
            if not (corner <= y <= h - corner):
                return RouteConflict((edge,), f"track y {y} leaves no {corner} px corner", Side.WEST,
                                     needed_height=max(0, y + corner - h))
            legs.append((edge, x, y))
        # Upper tracks must take outer turns, else two legs cross.
        for i, (e1, x1, y1) in enumerate(legs):
            for e2, x2, y2 in legs[i + 1:]:
                if y1 == y2 or x1 == x2 or (y1 < y2) != ((x1 > x2) if mode is Side.WEST else (x1 < x2)):
                    return RouteConflict((e1, e2), "tracks cross or share a line", mode)
        passages = []
        for edge, x, y in legs:
            label = request.labels.get(edge) if mode is Side.WEST else None  # pockets: west entries only
            entering = edge in inbound
            if label is not None and entering:
                if label.bottom + 8 > y or label.right + 8 > x or label.left < 8:
                    return RouteConflict((edge,), "label pocket does not fit before the turn", Side.WEST,
                                         needed_width=max(0, label.right + 8 - x))
                if any(label.overlaps(p) for p in request.forbidden):
                    return RouteConflict((edge,), "label pocket collides with the title band", Side.WEST,
                                         needed_height=max(p.bottom for p in request.forbidden) - label.top + 8)
            start = 0 if mode is Side.WEST else w
            for rect in request.forbidden:
                if _hits(rect, start, x, y, h):
                    return RouteConflict((edge,), "passage crosses the divider or an obstruction", Side.WEST,
                                         needed_height=max(0, rect.bottom - y + 16))
            points = ((start, y), (x, y), (x, h))
            if not entering:
                points = tuple(reversed(points))
            passages.append(Passage(edge, (PassageCandidate(points, label if entering else None),)))
        return tuple(passages)

    def paint(self, request: PaintRequest) -> tuple[Command, ...]:
        b, t, s, content = request.bounds, request.title, request.spacing, request.content
        style = request.style
        band = band_height(t, s, content)
        subtitle = content.get(TextRole.SUBTITLE)
        text = t.height + (CONTENT_GAP + subtitle.height if subtitle is not None else 0)
        top = (band - outline_extra(s) - text) // 2
        commands: list[Command] = [
            DrawRect(b, Paint.FILL, Paint.LINE, style.radius if style is not None else RADIUS,
                     style.dash if style is not None else ()),
            *header_band(b, band, style, Paint.FILL),
            *text_lines(t, b.width // 2, top, Anchor.MIDDLE),
        ]
        if subtitle is not None:
            commands.extend(text_lines(subtitle, b.width // 2, top + t.height + CONTENT_GAP, Anchor.MIDDLE))
        commands.append(DrawLine(((0, band), (b.width, band)), Paint.DIVIDER))
        return tuple(commands)


def _hits(rect: Rect, start: int, x: int, y: int, h: int) -> bool:
    left = min(start, x)
    horizontal = Rect(left, y - 1, max(start, x) - left + 1, 2)
    vertical = Rect(x - 1, y - 1, 2, h - y + 1)
    return rect.overlaps(horizontal) or rect.overlaps(vertical)


def register() -> ProviderDescriptor:
    return ProviderDescriptor(api=API_VERSION, providers={"transit": ElbowTransit()})


# ---------------------------------------------------------------------------
# Straight mode: west to east or east to west, tracks below the band
# ---------------------------------------------------------------------------


def _straight_measure(request: MeasureRequest) -> Measure:
    """Tracks one lane apart below the band, no pockets (labels stay in the
    gap before the transit). Each passage runs straight along its track."""
    s, title, content = request.spacing, request.title, request.content
    band = band_height(title, s, content)
    n = len(request.incidents)
    radius = request.style.radius if request.style is not None else RADIUS
    width = even(max(s.box_min_width, _band_width(title, content) + s.box_padding + 2 * outline_extra(s),
                     2 * s.corner + s.vertical_lane * max(0, n - 1), 2 * radius + s.stroke))
    ys = [band + s.horizontal_lane * (rank + 1) for rank in range(n)]
    height = max(s.box_min_height, (ys[-1] if ys else band) + s.corner, 2 * radius + s.stroke)
    corridors = tuple(Corridor(f"e{i.edge}", i.edge, Rect(0, y, width, height - y))
                      for i, y in zip(request.incidents, ys))
    return Measure(min_width=width, min_height=height,
                   protected=(Rect(0, 0, width, band + outline_extra(s)),), corridors=corridors)


def _straight_slots(request: SlotRequest) -> SlotPlan:
    """West and east slots per message from its track down, each pair
    declared equal so the core places both legs on one track and the
    passage is straight."""
    m, s = request.measure, request.spacing
    lows = {c.edge: c.rect.y for c in m.corridors}
    slots: list[Slot] = []
    equal: list[tuple[str, str]] = []
    for incident in request.incidents:
        low, k = lows.get(incident.edge, 0), incident.edge
        names = []
        for side in (Side.WEST, Side.EAST):
            use = SlotUse.ENTRY if side is incident.entry else SlotUse.EXIT
            names.append(slot_name(k, side, use))
            slots.append(Slot(names[-1], k, side, use, low, OPEN))
        equal.append((names[0], names[1]))
    return SlotPlan(tuple(slots), min_separation=s.horizontal_lane, equalities=tuple(equal))


def _straight_route(request: RouteRequest) -> RouteResult:
    """One straight line per message. Offsets that differ break the declared
    equality and are a conflict, as are passages that share a line."""
    w, h, s = request.bounds.width, request.bounds.height, request.spacing
    found: dict[int, dict[Side, int]] = {}
    entering: dict[int, Side] = {}
    for name, offset in request.slots.items():
        edge, side, use = _parse(name)
        found.setdefault(edge, {})[side] = offset
        if use is SlotUse.ENTRY:
            entering[edge] = side
    passages, segments = [], []
    for edge in sorted(found):
        west, east = found[edge].get(Side.WEST), found[edge].get(Side.EAST)
        if west is None or east is None:
            return RouteConflict((edge,), "missing west or east slot", Side.WEST if west is None else Side.EAST)
        for y, side in ((west, Side.WEST), (east, Side.EAST)):
            if not (s.corner <= y <= h - s.corner):
                return RouteConflict((edge,), f"track y {y} leaves no {s.corner} px corner", side,
                                     needed_height=max(0, y + s.corner - h))
        if west != east:
            return RouteConflict((edge,), f"west offset {west} and east offset {east} differ; "
                                 "the passage is straight", Side.EAST,
                                 needed_height=abs(east - west))
        points = ((0, west), (w, west))
        for rect in request.forbidden:
            if any(rect.overlaps(_segment(p, q)) for p, q in zip(points, points[1:])):
                return RouteConflict((edge,), "passage crosses the divider or an obstruction", Side.WEST,
                                     needed_height=max(0, rect.bottom - west + s.corner))
        mine = list(zip(points, points[1:]))
        for other, theirs in segments:
            if any(_segment(a, b).overlaps(_segment(c, d)) for a, b in mine for c, d in theirs):
                return RouteConflict((other, edge), "straight passages cross or share a line", Side.WEST)
        segments.append((edge, mine))
        if entering.get(edge) is Side.EAST:
            points = tuple(reversed(points))
        passages.append(Passage(edge, (PassageCandidate(points),)))
    return tuple(passages)


def _segment(p: tuple[int, int], q: tuple[int, int]) -> Rect:
    left, top = min(p[0], q[0]), min(p[1], q[1])
    return Rect(left - 1, top - 1, abs(p[0] - q[0]) + 2, abs(p[1] - q[1]) + 2)
