"""Shared scene geometry: arrows, validation, bounds and assembly (spec F).

A layout places boxes and chooses routes, then hands a ``Draft`` to
``Draft.scene``. The draft holds placed leaves and frames, measured titles
and labels, and for each message its exterior runs, merged points and label
rectangle. ``scene`` checks every hard constraint, then the width cap, then
paints. Nothing here chooses a route, so every successful scene passes the
same checks whichever construction produced it.
"""

from __future__ import annotations

import itertools
from collections.abc import Callable
from dataclasses import dataclass, replace
from functools import cached_property

from . import _provider_calls as checked
from . import _strokes as strokes
from ._provider_api import NO_CONTENT, provider_capabilities
from ._strokes import Head, Line
from ._style import DASHED, TextRole
from .model import (
    Code,
    Command,
    Diagnostic,
    DiagramError,
    DrawLine,
    DrawPolygon,
    DrawRect,
    DrawText,
    Frame,
    Measure,
    Message,
    PaintRequest,
    Point,
    ProjectConfig,
    Rect,
    Registry,
    Related,
    ResolvedDiagram,
    Scene,
    SceneEdge,
    SceneFrame,
    SceneNode,
    Spacing,
    Span,
    Stage,
    TextBlock,
)

SP = Spacing()
LABEL_BASELINE = 15  # below the top of a 20 px label line
CLEAR = strokes.contact(SP.stroke, SP.stroke)  # frame contact at default strokes


class TooWide(DiagramError):
    """A routable layout over the width cap; ``width`` is what it measures."""

    def __init__(self, diagnostic: Diagnostic, width: int):
        super().__init__(diagnostic)
        self.width = width


class Blocked(DiagramError):
    """A ROUTE conflict found in placed geometry. ``edges`` names the
    messages involved so a layout can try another supported candidate."""

    def __init__(self, diagnostic: Diagnostic, edges: tuple[int, ...]):
        super().__init__(diagnostic)
        self.edges = edges


def fail(code: Code, message: str, span: Span | None, related=(), fix: str = "", edges=()) -> None:
    diagnostic = Diagnostic(code, message, Stage.LAYOUT, span, tuple(related), fix)
    if edges:
        raise Blocked(diagnostic, tuple(edges))
    raise DiagramError(diagnostic)


# ---------------------------------------------------------------------------
# Paths and arrows
# ---------------------------------------------------------------------------


def merge(points) -> tuple[Point, ...]:
    """Drop repeated points and merge collinear runs."""
    out: list[Point] = []
    for p in points:
        if out and out[-1] == p:
            continue
        if len(out) >= 2:
            (ax, ay), (bx, by) = out[-2], out[-1]
            if (ax == bx == p[0]) or (ay == by == p[1]):
                out[-1] = p
                continue
        out.append(p)
    return tuple(out)


def arrow(points: tuple[Point, ...], head: Head = strokes.DEFAULT_HEAD) -> tuple[tuple[Point, ...], tuple[Point, Point, Point]]:
    """The drawn shaft, ending at the head base, and the terminal head
    (tip, base corner, base corner). See ``_strokes.arrow``."""
    return strokes.arrow(points, head)


def ink(points: tuple[Point, ...], line: Line = strokes.DEFAULT_LINE, head: Head = strokes.DEFAULT_HEAD) -> list[Rect]:
    """Stroke rectangles of every segment plus the terminal head's bounds."""
    return strokes.ink(points, line, head)


def crossings(points: tuple[Point, ...], r: Rect, clear: int = CLEAR, corner: int = SP.corner) -> int | None:
    """Transverse crossings of the border of ``r`` by an orthogonal path.

    None when the path touches the border in any other way: travelling along
    it, turning or ending on it, or crossing it within ``corner`` of a
    corner. ``clear`` is the contact distance (``_strokes.contact``)."""
    count = 0
    for (x0, y0), (x1, y1) in itertools.pairwise(points):
        if y0 == y1:
            n = _cross(y0, sorted((x0, x1)), (r.top, r.bottom), (r.left, r.right), clear, corner)
        else:
            n = _cross(x0, sorted((y0, y1)), (r.left, r.right), (r.top, r.bottom), clear, corner)
        if n is None:
            return None
        count += n
    return count


def _cross(at: int, extent, parallel: tuple[int, int], perpendicular: tuple[int, int],
           clear: int, corner: int) -> int | None:
    """One segment at fixed coordinate ``at`` spanning ``extent``.
    ``parallel`` holds the border lines parallel to it, ``perpendicular``
    those it may cross; each pair also bounds the other pair's span."""
    lo, hi = extent
    p0, p1 = perpendicular
    if hi >= p0 - clear and lo <= p1 + clear and any(abs(at - b) <= clear for b in parallel):
        return None
    if not parallel[0] < at < parallel[1]:
        return 0
    n = 0
    for edge in perpendicular:
        if hi < edge - clear or lo > edge + clear:
            continue
        clean = lo < edge - clear and hi > edge + clear
        if not clean or not parallel[0] + corner <= at <= parallel[1] - corner:
            return None
        n += 1
    return n


def grow(r: Rect, by: int) -> Rect:
    return Rect(r.x - by, r.y - by, r.width + 2 * by, r.height + 2 * by)


def _straddles(box: Rect, frame: Rect, clear: int) -> bool:
    """The arrowhead test: ``box`` touches the border band of ``frame``."""
    return grow(frame, clear).overlaps(box) and not grow(frame, -clear).contains(box)


def fit_turns(shaft: tuple[Point, ...], radius: int, width: int, obstacles=(),
              frames=()) -> tuple[int, ...]:
    """The drawn radius of each turn of ``shaft``, in path order.

    Each turn starts at ``min(radius, room)`` (``_strokes.turn_room``) and
    shrinks by 1 px while its bend (``_strokes.bend_ink``) overlaps one of
    ``obstacles``, straddles the border band of a ``(rect, clear)`` pair in
    ``frames``, or overlaps this shaft's own ink away from the turn: segments
    other than the two meeting there, and bends other than the previous one,
    which shares a segment with it but stops at its midpoint. Radius 0 is the
    square corner the route was validated with, so it needs no check."""
    obstacles = list(obstacles)
    own = [strokes.segment_ink(p, q, width) for p, q in itertools.pairwise(shaft)]
    bends: dict[int, Rect] = {}
    radii = []
    for i, room in enumerate(strokes.turn_room(shaft), 1):
        near = [ink for n, ink in enumerate(own) if n not in (i - 1, i)]
        near += [box for n, box in bends.items() if n != i - 1]
        r = min(radius, room)
        while r > 0:
            box = strokes.bend_ink(shaft[i - 1], shaft[i], shaft[i + 1], r, width)
            if not (any(box.overlaps(o) for o in itertools.chain(obstacles, near))
                    or any(_straddles(box, rect, clear) for rect, clear in frames)):
                bends[i] = box
                break
            r -= 1
        radii.append(r)
    return tuple(radii)


# ---------------------------------------------------------------------------
# Drafts
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Run:
    """One exterior leg between two leaves: source attachment to target
    attachment, before merging with neighbouring legs or passages."""

    src: str
    dst: str
    points: tuple[Point, ...]


@dataclass(frozen=True)
class Route:
    """A message's runs, merged complete path and reserved label (padding
    included), with the shaft line and head of its resolved style."""

    msg: Message
    runs: tuple[Run, ...]
    points: tuple[Point, ...]
    label: Rect
    line: Line = strokes.DEFAULT_LINE
    head: Head = strokes.DEFAULT_HEAD

    @cached_property
    def painted(self) -> list[Rect]:
        """The same stroke and head bounds drive collision checks and page size."""
        return ink(self.points, self.line, self.head)


@dataclass
class Draft:
    """Unshifted geometry. ``rects``, ``titles``, ``measures``, ``contents``
    and ``spacings`` are keyed by element ID and non-root frame key.
    ``styles`` is the render's ResolvedStyles; None paints default strokes
    and leaves ``Scene.looks`` empty."""

    diagram: ResolvedDiagram
    rects: dict
    titles: dict
    measures: dict[object, Measure]
    labels: dict[int, TextBlock]
    routes: list[Route]
    styles: object = None
    contents: dict = None
    spacings: dict = None
    results: dict = None  # message ordinal -> its measured result

    def __post_init__(self) -> None:
        self.frames: list[Frame] = [f for f in self.diagram.frames() if not f.is_root]
        self.parent = {e.id: e.parent for e in self.diagram.elements}
        self.contents = self.contents or {}
        self.spacings = self.spacings or {}
        self.results = self.results or {}

    def shape_style(self, key):
        """The resolved ShapeStyle of an element ID or frame key, or None."""
        if self.styles is None:
            return None
        table = self.styles.frames if isinstance(key, tuple) else self.styles.elements
        return table.get(key)

    def edge_style(self, ordinal: int):
        return self.styles.messages.get(ordinal) if self.styles is not None else None

    def _clear(self, f: Frame, route: Route) -> int:
        return strokes.contact(strokes.outline(self.shape_style(f.key)), route.line.width)

    def _corner(self, f: Frame, route: Route) -> int:
        style = self.shape_style(f.key)
        return strokes.corner_clear(style.radius if style else 0, strokes.outline(style),
                                    route.line.width, route.head.width)

    # -- validation ---------------------------------------------------------

    def protected(self, f: Frame) -> list[Rect]:
        r = self.rects[f.key]
        return [p.translate(r.left, r.top) for p in self.measures[f.key].protected]

    def _within(self, e: str, f: Frame) -> bool:
        return self.parent[e][:len(f.key)] == f.key

    def validate(self) -> None:
        leaves = {e.id: self.rects[e.id] for e in self.diagram.elements}
        for frame in self.diagram.frames():
            children = [(c, self.rects[c.key if isinstance(c, Frame) else c.id]) for c in frame.children]
            if not frame.is_root:
                for child, rect in children:
                    if not self.rects[frame.key].contains(rect):
                        fail(Code.ROUTE, "Item extends outside its frame", child.span,
                             [Related(frame.span, "containing frame")])
            for (a, first), (b, second) in itertools.combinations(children, 2):
                if first.overlaps(second):
                    fail(Code.ROUTE, "Sibling items overlap", b.span, [Related(a.span, "other item")])
        for route in self.routes:
            m = route.msg
            (x0, y0), (x1, y1) = route.points[-2:]
            final, least = abs(x1 - x0) + abs(y1 - y0), strokes.min_final(route.head, route.line.width)
            if final < least:
                needs = f"the {least} px kept for" if m.headless else f"its {least} px"
                fail(Code.ROUTE, f"e{m.key}: final segment is {final} px, shorter than {needs} "
                     "head and shaft", m.span,
                     fix="Use a smaller head_size or a thinner stroke_width, or move the endpoints apart.",
                     edges=(m.key,))
            if m.via is not None:
                self._check_transit_border(route, leaves[m.via])
            self._check_frames(route)
            self._check_label(route, leaves)
            own = {m.source, m.target, m.via}
            for e, r in leaves.items():
                if e not in own and any(seg.overlaps(r) for seg in route.painted):
                    fail(Code.ROUTE, f"e{m.key}: path enters unrelated box {e!r}", m.span,
                         [Related(self.diagram.element(e).span, "obstruction")], edges=(m.key,))
            for other in self.routes:
                m2 = other.msg
                pair = (m.key, m2.key) if m2.key != m.key else (m.key,)
                if any(route.label.overlaps(seg) for seg in other.painted):
                    fail(Code.ROUTE, f"e{m.key}: label touches the path of e{m2.key}", m.span,
                         [Related(m2.span, "other message")], edges=pair)
                if m2.key <= m.key:
                    continue
                if route.label.overlaps(other.label):
                    fail(Code.ROUTE, f"e{m.key}: label overlaps the label of e{m2.key}", m.span,
                         [Related(m2.span, "other message")], edges=pair)
                if any(a.overlaps(b) for a in route.painted for b in other.painted):
                    fail(Code.ROUTE, f"e{m.key}: path crosses or touches e{m2.key}", m.span,
                         [Related(m2.span, "other message")], edges=pair)

    def _check_transit_border(self, route: Route, r: Rect) -> None:
        """G08: a route may cross its transit's border but never run along it."""
        m = route.msg
        for (x0, y0), (x1, y1) in itertools.pairwise(route.points):
            along = ((x0 == x1 and x0 in (r.left, r.right) and min(y1, y0) < r.bottom and max(y0, y1) > r.top)
                     or (y0 == y1 and y0 in (r.top, r.bottom) and min(x0, x1) < r.right and max(x0, x1) > r.left))
            if along:
                fail(Code.ROUTE, f"e{m.key}: path runs along the border of transit {m.via!r}", m.span,
                     [Related(self.diagram.element(m.via).span, "transit declaration")],
                     "Use slots whose offsets meet across the transit, or route through another side.",
                     edges=(m.key,))

    def _check_frames(self, route: Route) -> None:
        """Spec F: each run crosses a frame border only to leave an ancestor of
        its source or enter an ancestor of its target, once and transversely,
        and never touches an unrelated frame or any frame title."""
        m = route.msg
        for f in self.frames:
            r, title = self.rects[f.key], f.title.display
            head = route.painted[-1]
            clear = self._clear(f, route)
            if _straddles(head, r, clear):
                fail(Code.ROUTE, f"e{m.key}: {'end of the line' if m.headless else 'arrowhead'} touches "
                     f"frame {title!r}", m.span,
                     [Related(f.span, "frame")], edges=(m.key,))
            for run in route.runs:
                leaves, enters = self._within(run.src, f), self._within(run.dst, f)
                n = crossings(run.points, r, clear, self._corner(f, route))
                if n == (leaves != enters):
                    continue
                if not leaves and not enters:
                    contact = "touches" if n is None else "crosses"
                    fail(Code.ROUTE, f"e{m.key}: path {contact} unrelated frame {title!r}", m.span,
                         [Related(f.span, "obstruction")],
                         "Move the endpoints so a supported route avoids the frame, or regroup the elements.",
                         edges=(m.key,))
                why = "touches" if n is None else f"crosses {n} times"
                rule = ("must stay inside it" if leaves and enters
                        else f"may only {'leave' if leaves else 'enter'} it once, transversely")
                fail(Code.ROUTE, f"e{m.key}: path {why} the border of frame {title!r} and {rule}", m.span,
                     [Related(f.span, "frame")], edges=(m.key,))
            for p in self.protected(f):
                if any(seg.overlaps(p) for seg in route.painted):
                    fail(Code.ROUTE, f"e{m.key}: path touches the title of frame {title!r}", m.span,
                         [Related(f.span, "frame title")], "Widen the boxes or shorten the frame title.",
                         edges=(m.key,))

    def _check_label(self, route: Route, leaves: dict) -> None:
        m, label = route.msg, route.label
        for e, r in leaves.items():
            if e != m.via and label.overlaps(r):
                fail(Code.ROUTE, f"e{m.key}: label overlaps {e!r}", m.span,
                     [Related(self.diagram.element(e).span, "box")], edges=(m.key,))
        for f in self.frames:
            r = self.rects[f.key]
            clear = self._clear(f, route)
            inside = grow(r, -clear).contains(label)
            if not inside and grow(r, clear).overlaps(label):
                fail(Code.ROUTE, f"e{m.key}: label crosses the border of frame {f.title.display!r}", m.span,
                     [Related(f.span, "frame")], edges=(m.key,))
            if any(label.overlaps(p) for p in self.protected(f)):
                fail(Code.ROUTE, f"e{m.key}: label overlaps the title of frame {f.title.display!r}", m.span,
                     [Related(f.span, "frame title")], edges=(m.key,))
        (x0, y0), (x1, y1) = route.points[:2]
        if y0 == y1:
            ok = min(x0, x1) <= label.left and label.right <= max(x0, x1)
        else:
            ok = min(y0, y1) <= label.top and label.bottom <= max(y0, y1)
        if not ok:
            fail(Code.ROUTE, f"e{m.key}: label does not project onto the first segment of its path", m.span,
                 edges=(m.key,))

    # -- assembly -------------------------------------------------------------

    def scene(self, config: ProjectConfig, providers: Registry,
              related: Callable[[], list[Related]] = list) -> Scene:
        """Validate, check the width cap, translate to the origin and paint."""
        self.validate()
        d = self.diagram
        rects = list(self.rects.values())
        for route in self.routes:
            rects.append(route.label)
            rects.extend(route.painted)
        min_x = min(r.left for r in rects)
        min_y = min(r.top for r in rects)
        width = max(r.right for r in rects) - min_x
        height = max(r.bottom for r in rects) - min_y
        check_width(d, config, width, related)
        dx, dy = -min_x, -min_y

        looks: dict = {}

        def look(style) -> int:
            return looks.setdefault(style, len(looks)) if style is not None else 0

        def paint(name: str, element: str, span, k, title: TextBlock, role: TextRole) -> tuple[Command, ...]:
            """Checked commands in the local box, moved into place. Text
            without a role takes the item's default role."""
            r = self.rects[k]
            local = Rect(0, 0, r.width, r.height)
            styled = "styles" in provider_capabilities(providers.get(name))
            request = PaintRequest(element, span, local, title, spacing=self.spacings.get(k, SP),
                                   content=self.contents.get(k, NO_CONTENT),
                                   style=self.shape_style(k) if styled else None)
            cmds = checked.paint(providers, name, request, measure=self.measures.get(k))  # G04 §3
            return tuple(_with_role(move(c, r.x + dx, r.y + dy), role) for c in cmds)

        frames = tuple(
            SceneFrame(f.key, self.rects[f.key].translate(dx, dy),
                       paint(f.provider, f.title.display, f.span, f.key, self.titles[f.key], TextRole.HEADING),
                       f.span, f.kind or "", f.style.name if f.style else None, look(self.shape_style(f.key)))
            for f in self.frames
        )
        nodes = tuple(
            SceneNode(e.id, e.role, e.provider, self.rects[e.id].translate(dx, dy),
                      paint(e.provider, e.id, e.span, e.id, self.titles[e.id], TextRole.TITLE), e.span,
                      e.kind, e.style.name if e.style else None, look(self.shape_style(e.id)))
            for e in d.elements
        )
        for node in nodes:
            self._check_transit_lines(node, dx, dy)
        radii = self._turns(dx, dy, nodes)
        edges = tuple(self._edge(r, dx, dy, providers, look, radii[r.msg.key]) for r in self.routes)
        canvas = self.styles.canvas if self.styles is not None else None
        heads: dict = {}  # equal looks cite the first message that draws a head
        for route in self.routes:
            if looks and not route.msg.headless:
                heads.setdefault(style := self.edge_style(route.msg.key), style)
        return Scene(width, height, frames, nodes, edges,
                     tuple(s.with_head_from(heads[s]) if s in heads else s for s in looks), canvas)

    def _line_ink(self, node: SceneNode) -> list[Rect]:
        """Ink of the lines ``node`` painted, in scene coordinates."""
        outline = strokes.outline(self.shape_style(node.id))
        found = []
        for line in (c for c in node.commands if isinstance(c, DrawLine)):
            w = outline if line.width is None else line.width
            found += [strokes.segment_ink(p, q, w) for p, q in itertools.pairwise(line.points)]
        return found

    def _check_transit_lines(self, node: SceneNode, dx: int, dy: int) -> None:
        """G06 rule 7: a line a transit paints stays clear of the ink of
        every passage through it, so paint never masks a route."""
        ink = self._line_ink(node)
        for route in self.routes:
            if route.msg.via != node.id:
                continue
            if any(a.overlaps(b.translate(dx, dy)) for a in ink for b in route.painted):
                raise DiagramError(checked.plugin_error(
                    node.provider, "paint", node.span, f"line crosses passage e{route.msg.key}",
                    element=node.id))

    def _turns(self, dx: int, dy: int, nodes: tuple[SceneNode, ...]) -> dict[int, tuple[int, ...]]:
        """Each route's drawn turn radii (``fit_turns``), in message order.
        A bend stays clear of every leaf but the route's own transit, every
        label, other routes' ink and fitted bends, frame borders and titles,
        and the lines its transit painted. Fitting never moves geometry."""
        labels = [route.label for route in self.routes]
        titles = [p for f in self.frames for p in self.protected(f)]
        lines = {n.id: [r.translate(-dx, -dy) for r in self._line_ink(n)] for n in nodes}
        settled: list[Rect] = []
        found: dict[int, tuple[int, ...]] = {}
        for route in sorted(self.routes, key=lambda r: r.msg.key):
            m, w = route.msg, route.line.width
            shaft, _ = arrow(route.points, route.head)
            obstacles = [self.rects[e.id] for e in self.diagram.elements if e.id != m.via]
            obstacles += labels + titles + settled + lines.get(m.via, [])
            obstacles += [ink for other in self.routes if other is not route for ink in other.painted]
            frames = [(self.rects[f.key], self._clear(f, route)) for f in self.frames]
            radii = fit_turns(shaft, strokes.edge_turn(self.edge_style(m.key)), w, obstacles, frames)
            settled += [strokes.bend_ink(shaft[i - 1], shaft[i], shaft[i + 1], r, w)
                        for i, r in enumerate(radii, 1) if r]
            found[m.key] = radii
        return found

    def _edge(self, route: Route, dx: int, dy: int, providers: Registry, look,
              radii: tuple[int, ...] = ()) -> SceneEdge:
        m = route.msg
        style = self.edge_style(m.key)
        pad = style.label_padding if style is not None else 0
        pts = tuple((x + dx, y + dy) for x, y in route.points)
        # A line without a head keeps the room of one: only the paint differs.
        shaft, head = (pts, None) if m.headless else arrow(pts, route.head)
        block = self.labels[m.key]
        r = route.label.translate(dx, dy)
        baseline = (block.baseline if getattr(block, "baseline", None) is not None
                    else (block.line_height - 20) // 2 + LABEL_BASELINE)
        texts = tuple(
            DrawText(r.left + pad, r.top + pad + n * block.line_height + baseline,
                     line, w, block.size_px, block.bold, role=TextRole.LABEL)
            for n, (line, w) in enumerate(zip(block.lines, block.line_widths))
        )
        result = self.results.get(m.key)
        if result is not None:
            below = r.top + pad + len(block.lines) * block.line_height
            texts += tuple(
                DrawText(r.left + pad + (result.indent if n else 0),
                         below + n * result.block.line_height + result.block.baseline,
                         line, w, result.block.size_px, result.block.bold, role=TextRole.RESULT)
                for n, (line, w) in enumerate(zip(result.block.lines, result.block.line_widths)))
        dash = checked.message_dash(providers, m.provider, m.span, element=f"e{m.key}")
        # The resolved pattern wins. A solid one that nothing set may come from
        # styles resolved without the registry, so the provider's still applies.
        if style is not None and (style.dash or "dash" in style.sources):
            dash = style.dash
        if m.dashed and not dash:
            dash = DASHED
        if style is not None and style.dash != dash:
            style = replace(style, dash=dash)  # the recorded look says what is drawn
        inner = strokes.head_inner(head, route.line.width) if head and route.head.hollow else None
        backing = style is not None and any(c != "none" for c in (style.label_backing.light,
                                                                   style.label_backing.dark))
        return SceneEdge(m.key, m.source, m.target, pts, shaft, head, texts, r, dash, m.via, m.span,
                         m.kind, m.style.name if m.style else None, look(style), route.line.width,
                         inner, backing, radii, m.result.display if m.result is not None else None)


def check_width(d: ResolvedDiagram, config: ProjectConfig, width: int,
                related: Callable[[], list[Related]] = list) -> None:
    cap = config.width
    if width <= cap:
        return
    option = config.overrides.get("width")
    cited = list(related())
    if option is None and "width" in config.value_spans:
        cited.append(Related(config.value_spans["width"], "width cap"))
    origin = f" set by {option}" if option else ""
    first = d.root.children[0].span if d.root.children else None
    span = (Span(first.source, first.line, first.column, first.line, first.column + 1) if first
            else Span(d.source, 1, 1, 1, 2))
    raise TooWide(Diagnostic(
        Code.WIDTH, f"requested width {cap}{origin} is {width - cap} px short: "
        f"this arrangement measures {width} px", Stage.LAYOUT,
        span, tuple(cited), f"Increase the width to {width}, or shorten or rewrap the cited text.", option), width)


def _with_role(c: Command, role: TextRole) -> Command:
    return replace(c, role=role) if isinstance(c, DrawText) and c.role is None else c


def move(c: Command, dx: int, dy: int) -> Command:
    """Translate a paint command, keeping every other field."""
    if isinstance(c, DrawRect):
        return replace(c, rect=c.rect.translate(dx, dy))
    if isinstance(c, (DrawLine, DrawPolygon)):
        return replace(c, points=tuple((x + dx, y + dy) for x, y in c.points))
    if isinstance(c, DrawText):
        return replace(c, x=c.x + dx, y=c.y + dy)
    return c
