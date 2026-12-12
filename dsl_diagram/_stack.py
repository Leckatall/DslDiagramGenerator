"""Layout of a single vertical stack of ordinary root nodes (spec C, E, F).

Supported: a ``down`` root holding only ordinary nodes, no frames, transits,
``via`` or placements. Messages between adjacent nodes use one or two vertical
lanes in the gap; messages between nonadjacent nodes use the exterior channel
on the right, nested by row interval. Use ``supports`` to choose this path.
"""

from __future__ import annotations

import dataclasses
from collections import defaultdict

from . import metrics
from . import providers as registry_api
from .model import (
    Code,
    Command,
    Diagnostic,
    DiagramError,
    DrawLine,
    DrawRect,
    DrawText,
    Element,
    Fonts,
    Incident,
    MeasureRequest,
    Message,
    PaintRequest,
    Point,
    ProjectConfig,
    Rect,
    Registry,
    Related,
    ResolvedDiagram,
    Role,
    Scene,
    SceneEdge,
    SceneNode,
    Side,
    Spacing,
    Span,
    Stage,
    TextBlock,
)

S = Spacing()
LABEL_BASELINE = 15  # below the top of a 20 px label line
ATTACH_STEP = 24  # between horizontal attachments on one side


def supports(diagram: ResolvedDiagram) -> bool:
    root = diagram.root
    return (
        not diagram.placements
        and all(isinstance(c, Element) and c.role is Role.NODE for c in root.children)
        and all(m.via is None for m in diagram.messages)
    )


def layout(
    diagram: ResolvedDiagram, config: ProjectConfig, fonts: Fonts, providers: Registry
) -> Scene:
    nodes: list[Element] = list(diagram.root.children)  # type: ignore[arg-type]
    row = {n.id: i for i, n in enumerate(nodes)}
    messages = diagram.messages
    titles = {n.id: metrics.measure_title(n.title, config, fonts) for n in nodes}
    labels = {m.key: metrics.measure_label(m, config, fonts) for m in messages}

    # Topology: adjacent gaps and exterior bypasses.
    gaps: dict[int, list[Message]] = defaultdict(list)
    bypasses: list[Message] = []
    for m in messages:
        a, b = row[m.source], row[m.target]
        if abs(a - b) == 1:
            gaps[min(a, b)].append(m)
        else:
            bypasses.append(m)
    _check_gaps(gaps)
    span = {m.key: (min(row[m.source], row[m.target]), max(row[m.source], row[m.target])) for m in bypasses}
    _check_interleaving(bypasses, span)
    depth = _depths(bypasses, span)

    # Measure boxes through their providers.
    sizes: dict[str, tuple[int, int]] = {}
    for n in nodes:
        provider = providers[n.provider]
        request = MeasureRequest(n.id, n.span, titles[n.id], S, _incidents(n.id, messages, row, labels))
        result = registry_api.call(n.provider, provider, "measure", request, n.span, element=n.id)
        result = registry_api.check_measure(n.provider, result, n.span)
        sizes[n.id] = (result.min_width + (result.min_width & 1), result.min_height)

    # East attachments: lower ends (inner first) above upper ends (outer first).
    attach: dict[str, list[tuple[int, int]]] = {}  # id -> [(edge, offset from top)]
    heights: dict[str, int] = {}
    for n in nodes:
        ends = []
        for m in bypasses:
            if n.id in (m.source, m.target):
                other = m.target if m.source == n.id else m.source
                upper = row[other] > row[n.id]
                key = (1, -depth[m.key], m.key) if upper else (0, depth[m.key], m.key)
                ends.append((key, m, m.source == n.id))
        offsets, previous = [], None
        for _, m, labelled in sorted(ends, key=lambda e: e[0]):
            need = labels[m.key].height + 2 * S.lane_text if labelled else 0
            if previous is None:
                offset = max(S.corner, need - S.lane_text if labelled else 0)
            else:
                offset = previous + max(ATTACH_STEP, need)
            offsets.append((m.key, offset))
            previous = offset
        attach[n.id] = offsets
        heights[n.id] = max(sizes[n.id][1], previous + S.corner if previous is not None else 0)

    # Rows.
    tops: list[int] = []
    y = 0
    for i, n in enumerate(nodes):
        tops.append(y)
        tallest = max((labels[m.key].height for m in gaps.get(i, ())), default=0)
        y += heights[n.id] + S.stack_gap + tallest
    height = tops[-1] + heights[nodes[-1].id]

    # Columns: a band symmetric about the common centre line.
    lane_offsets: dict[int, int] = {}
    radius = max(sizes[n.id][0] // 2 for n in nodes)
    for group in gaps.values():
        group.sort(key=lambda m: m.key)
        offsets = (0,) if len(group) == 1 else (-S.vertical_lane // 2, S.vertical_lane // 2)
        for m, offset in zip(group, offsets):
            lane_offsets[m.key] = offset
            radius = max(radius, abs(offset) + 2 * S.lane_text + labels[m.key].width)
    centre = radius
    rects = {
        n.id: Rect(centre - sizes[n.id][0] // 2, tops[i], sizes[n.id][0], heights[n.id])
        for i, n in enumerate(nodes)
    }

    width = 2 * radius
    lane_x: dict[int, int] = {}
    if bypasses:
        channel = max(
            2 * radius + S.horizontal_lane,
            *(rects[m.source].right + labels[m.key].width + 2 * S.lane_text for m in bypasses),
        )
        for m in bypasses:
            lane_x[m.key] = channel + S.vertical_lane * depth[m.key]
        width = max(lane_x.values()) + S.horizontal_lane
    if width > config.width:
        witnesses = [Related(max(nodes, key=lambda n: (sizes[n.id][0], -row[n.id])).span, "widest box")]
        if messages:
            m = max(messages, key=lambda m: (labels[m.key].width, -m.key))
            witnesses.append(Related(m.span, f"widest label, e{m.key}"))
        _width_error(diagram, config, width, witnesses)

    # Scene.
    scene_nodes = []
    for n in nodes:
        rect = rects[n.id]
        request = PaintRequest(n.id, n.span, Rect(0, 0, rect.width, rect.height), titles[n.id])
        commands = registry_api.call(n.provider, providers[n.provider], "paint", request, n.span, element=n.id)
        commands = registry_api.check_commands(n.provider, commands, request.bounds, n.span)
        scene_nodes.append(
            SceneNode(n.id, n.role, n.provider, rect, tuple(_move(c, rect.x, rect.y) for c in commands), n.span)
        )

    edges = []
    for m in messages:
        block = labels[m.key]
        source, target = rects[m.source], rects[m.target]
        if m.key in lane_offsets:
            x = centre + lane_offsets[m.key]
            down = row[m.target] > row[m.source]
            start = (x, source.bottom if down else source.top)
            tip = (x, target.top if down else target.bottom)
            gap_top, gap_bottom = sorted((start[1], tip[1]))
            top = gap_top + (gap_bottom - gap_top - block.height) // 2
            left = x - S.lane_text - block.width if lane_offsets[m.key] <= 0 else x + S.lane_text
            points = (start, tip)
        else:
            ys = dict(attach[m.source])[m.key], dict(attach[m.target])[m.key]
            lane = lane_x[m.key]
            start = (source.right, source.top + ys[0])
            tip = (target.right, target.top + ys[1])
            points = (start, (lane, start[1]), (lane, tip[1]), tip)
            left, top = source.right + S.lane_text, start[1] - S.lane_text - block.height
        edges.append(_edge(m, points, block, left, top, providers))

    return Scene(width, height, (), tuple(scene_nodes), tuple(edges))


# ---------------------------------------------------------------------------
# Topology checks
# ---------------------------------------------------------------------------


def _route_error(primary: Message, others: list[Message], message: str, fix: str) -> DiagramError:
    related = tuple(Related(o.span, f"e{o.key} here") for o in others)
    return DiagramError(Diagnostic(Code.ROUTE, message, Stage.LAYOUT, primary.span, related, fix))


def _check_gaps(gaps: dict[int, list[Message]]) -> None:
    for group in gaps.values():
        if len(group) > 2:
            ordered = sorted(group, key=lambda m: m.key)
            raise _route_error(
                ordered[2], ordered[:2],
                f"e{ordered[2].key} is a third message between the same adjacent nodes; v1 supports two lanes per gap",
                "Route the message through another node or remove it.",
            )


def _check_interleaving(bypasses: list[Message], span: dict[int, tuple[int, int]]) -> None:
    for i, a in enumerate(bypasses):
        for b in bypasses[i + 1:]:
            (a0, a1), (b0, b1) = span[a.key], span[b.key]
            if a0 < b0 < a1 < b1 or b0 < a0 < b1 < a1:
                raise _route_error(
                    b, [a],
                    f"e{a.key} and e{b.key} interleave in the stack; their exterior paths on one side would cross",
                    "Reorder the declarations so one bypass contains the other or they are adjacent.",
                )


def _depths(bypasses: list[Message], span: dict[int, tuple[int, int]]) -> dict[int, int]:
    """Lane index: contained intervals go inside; equal spans put the earlier
    message outside. Disjoint intervals share lanes."""
    def inside(b: Message, a: Message) -> bool:
        (a0, a1), (b0, b1) = span[a.key], span[b.key]
        if (a0, a1) == (b0, b1):
            return b.key > a.key
        return a0 <= b0 and b1 <= a1

    depth: dict[int, int] = {}
    for m in sorted(bypasses, key=lambda m: (span[m.key][1] - span[m.key][0], -m.key)):
        depth[m.key] = 1 + max((depth[o.key] for o in bypasses if o.key in depth and inside(o, m)), default=-1)
    return depth


def _width_error(diagram: ResolvedDiagram, config: ProjectConfig, width: int, witnesses: list[Related]) -> None:
    option = config.overrides.get("width")
    origin = config.value_spans.get("width")
    related = [] if option or origin is None else [Related(origin, f"cap {config.width} set here")]
    raise DiagramError(
        Diagnostic(
            Code.WIDTH,
            f"requested width {config.width}, minimum {width} for this stack and its labels",
            Stage.LAYOUT,
            Span(diagram.source, 1, 1, 1, 2),
            tuple(related + witnesses),
            f"Increase the width to {width} or shorten the limiting text.",
            option,
        )
    )


# ---------------------------------------------------------------------------
# Geometry helpers
# ---------------------------------------------------------------------------


def _incidents(id: str, messages, row, labels) -> tuple[Incident, ...]:
    found = []
    for m in messages:
        if id not in (m.source, m.target):
            continue
        a, b = row[m.source], row[m.target]
        if abs(a - b) > 1:
            side = Side.EAST
        elif (b > a) == (m.source == id):
            side = Side.SOUTH
        else:
            side = Side.NORTH
        found.append(
            Incident(m.key, side if m.target == id else None, side if m.source == id else None, labels[m.key])
        )
    return tuple(found)


def _move(command: Command, dx: int, dy: int) -> Command:
    if isinstance(command, DrawRect):
        return dataclasses.replace(command, rect=command.rect.translate(dx, dy))
    if isinstance(command, DrawLine):
        return dataclasses.replace(command, points=tuple((x + dx, y + dy) for x, y in command.points))
    if isinstance(command, DrawText):
        return dataclasses.replace(command, x=command.x + dx, y=command.y + dy)
    raise TypeError(type(command).__name__)


def _edge(m: Message, points: tuple[Point, ...], block: TextBlock, left: int, top: int, providers: Registry) -> SceneEdge:
    (px, py), (tx, ty) = points[-2], points[-1]
    dx, dy = (tx > px) - (tx < px), (ty > py) - (ty < py)
    base = (tx - dx * S.head_length, ty - dy * S.head_length)
    half = S.head_width // 2
    head = (
        (tx, ty),
        (base[0] - dy * half, base[1] - dx * half),
        (base[0] + dy * half, base[1] + dx * half),
    )
    end = (tx - dx * (S.head_length - S.stroke), ty - dy * (S.head_length - S.stroke))
    shaft = points[:-1] + (end,)
    lines = tuple(
        DrawText(
            left,
            top + i * block.line_height + (block.line_height - 20) // 2 + LABEL_BASELINE,
            line,
            block.line_widths[i],
            block.size_px,
        )
        for i, line in enumerate(block.lines)
    )
    return SceneEdge(
        key=m.key,
        source=m.source,
        target=m.target,
        points=points,
        shaft=shaft,
        head=head,
        label=lines,
        label_rect=Rect(left, top, block.width, block.height),
        dash=getattr(providers[m.provider], "dash", ()),
        via=None,
        span=m.span,
    )
