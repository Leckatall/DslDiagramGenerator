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
from dataclasses import dataclass, field

from .model import (
    Code,
    Command,
    Diagnostic,
    DiagramError,
    DrawLine,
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
from .providers import call, check_commands

SP = Spacing()
LABEL_BASELINE = 15  # below the top of a 20 px label line
CLEAR = SP.stroke  # nearer than this to a frame border counts as contact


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


def arrow(points: tuple[Point, ...]) -> tuple[tuple[Point, ...], tuple[Point, Point, Point]]:
    """The drawn shaft, ending at the head base, and the terminal head
    (tip, base corner, base corner)."""
    (px, py), (tx, ty) = points[-2], points[-1]
    ux = (tx > px) - (tx < px)
    uy = (ty > py) - (ty < py)
    base = (tx - SP.head_length * ux, ty - SP.head_length * uy)
    half = SP.head_width // 2
    shaft = points[:-1] + (base,)
    return shaft, ((tx, ty), (base[0] - half * uy, base[1] + half * ux), (base[0] + half * uy, base[1] - half * ux))


def ink(points: tuple[Point, ...]) -> list[Rect]:
    """Stroke rectangles of every segment plus the terminal head's bounds."""
    rects = [Rect(min(x0, x1) - 1, min(y0, y1) - 1, abs(x1 - x0) + 2, abs(y1 - y0) + 2)
             for (x0, y0), (x1, y1) in itertools.pairwise(points)]
    _, head = arrow(points)
    xs, ys = [x for x, _ in head], [y for _, y in head]
    rects.append(Rect(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)))
    return rects


def crossings(points: tuple[Point, ...], r: Rect) -> int | None:
    """Transverse crossings of the border of ``r`` by an orthogonal path.

    None when the path touches the border in any other way: travelling along
    it, turning or ending on it, or crossing it within a corner's reach."""
    count = 0
    for (x0, y0), (x1, y1) in itertools.pairwise(points):
        if y0 == y1:
            n = _cross(y0, sorted((x0, x1)), (r.top, r.bottom), (r.left, r.right))
        else:
            n = _cross(x0, sorted((y0, y1)), (r.left, r.right), (r.top, r.bottom))
        if n is None:
            return None
        count += n
    return count


def _cross(at: int, extent, parallel: tuple[int, int], perpendicular: tuple[int, int]) -> int | None:
    """One segment at fixed coordinate ``at`` spanning ``extent``.
    ``parallel`` holds the border lines parallel to it, ``perpendicular``
    those it may cross; each pair also bounds the other pair's span."""
    lo, hi = extent
    p0, p1 = perpendicular
    if hi >= p0 - CLEAR and lo <= p1 + CLEAR and any(abs(at - b) <= CLEAR for b in parallel):
        return None
    if not parallel[0] < at < parallel[1]:
        return 0
    n = 0
    for edge in perpendicular:
        if hi < edge - CLEAR or lo > edge + CLEAR:
            continue
        clean = lo < edge - CLEAR and hi > edge + CLEAR
        if not clean or not parallel[0] + SP.corner <= at <= parallel[1] - SP.corner:
            return None
        n += 1
    return n


def grow(r: Rect, by: int) -> Rect:
    return Rect(r.x - by, r.y - by, r.width + 2 * by, r.height + 2 * by)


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
    """A message's runs, merged complete path and reserved label."""

    msg: Message
    runs: tuple[Run, ...]
    points: tuple[Point, ...]
    label: Rect


@dataclass
class Draft:
    """Unshifted geometry. ``rects``, ``titles`` and ``measures`` are keyed
    by element ID and non-root frame key. ``reserved`` lists spaces a route
    construction keeps clear that count toward the bounds."""

    diagram: ResolvedDiagram
    rects: dict
    titles: dict
    measures: dict[object, Measure]
    labels: dict[int, TextBlock]
    routes: list[Route]
    reserved: list[Rect] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.frames: list[Frame] = [f for f in self.diagram.frames() if not f.is_root]
        self.parent = {e.id: e.parent for e in self.diagram.elements}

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
        painted = {r.msg.key: ink(r.points) for r in self.routes}
        for route in self.routes:
            m = route.msg
            parts = painted[m.key]
            self._check_frames(route, parts)
            self._check_label(route, leaves)
            own = {m.source, m.target, m.via}
            for e, r in leaves.items():
                if e not in own and any(seg.overlaps(r) for seg in parts):
                    fail(Code.ROUTE, f"e{m.key}: path enters unrelated box {e!r}", m.span,
                         [Related(self.diagram.element(e).span, "obstruction")], edges=(m.key,))
            for other in self.routes:
                m2 = other.msg
                pair = (m.key, m2.key) if m2.key != m.key else (m.key,)
                if any(route.label.overlaps(seg) for seg in painted[m2.key]):
                    fail(Code.ROUTE, f"e{m.key}: label touches the path of e{m2.key}", m.span,
                         [Related(m2.span, "other message")], edges=pair)
                if m2.key <= m.key:
                    continue
                if route.label.overlaps(other.label):
                    fail(Code.ROUTE, f"e{m.key}: label overlaps the label of e{m2.key}", m.span,
                         [Related(m2.span, "other message")], edges=pair)
                if any(a.overlaps(b) for a in parts for b in painted[m2.key]):
                    fail(Code.ROUTE, f"e{m.key}: path crosses or touches e{m2.key}", m.span,
                         [Related(m2.span, "other message")], edges=pair)

    def _check_frames(self, route: Route, parts: list[Rect]) -> None:
        """Spec F: each run crosses a frame border only to leave an ancestor of
        its source or enter an ancestor of its target, once and transversely,
        and never touches an unrelated frame or any frame title."""
        m = route.msg
        for f in self.frames:
            r, title = self.rects[f.key], f.title.display
            head = parts[-1]
            if grow(r, CLEAR).overlaps(head) and not grow(r, -CLEAR).contains(head):
                fail(Code.ROUTE, f"e{m.key}: arrowhead touches frame {title!r}", m.span,
                     [Related(f.span, "frame")], edges=(m.key,))
            for run in route.runs:
                leaves, enters = self._within(run.src, f), self._within(run.dst, f)
                n = crossings(run.points, r)
                if n == (leaves != enters):
                    continue
                if not leaves and not enters:
                    fail(Code.ROUTE, f"e{m.key}: path crosses unrelated frame {title!r}", m.span,
                         [Related(f.span, "obstruction")],
                         "Move the endpoints so a supported route avoids the frame, or regroup the elements.",
                         edges=(m.key,))
                why = "touches" if n is None else f"crosses {n} times"
                rule = ("must stay inside it" if leaves and enters
                        else f"may only {'leave' if leaves else 'enter'} it once, transversely")
                fail(Code.ROUTE, f"e{m.key}: path {why} the border of frame {title!r} and {rule}", m.span,
                     [Related(f.span, "frame")], edges=(m.key,))
            for p in self.protected(f):
                if any(seg.overlaps(p) for seg in parts):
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
            inside = grow(r, -CLEAR).contains(label)
            if not inside and grow(r, CLEAR).overlaps(label):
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
        rects = [self.rects[f.key] for f in self.frames] + [self.rects[e.id] for e in d.elements]
        rects += [r.label for r in self.routes] + self.reserved
        points = [p for r in self.routes for p in (*r.points, *arrow(r.points)[1])]
        min_x = min([r.left for r in rects] + [x for x, _ in points])
        min_y = min([r.top for r in rects] + [y for _, y in points])
        width = max([r.right for r in rects] + [x for x, _ in points]) - min_x
        height = max([r.bottom for r in rects] + [y for _, y in points]) - min_y
        check_width(d, config, width, related)
        dx, dy = -min_x, -min_y

        def paint(name: str, element: str, span, k, title: TextBlock) -> tuple[Command, ...]:
            r = self.rects[k]
            local = Rect(0, 0, r.width, r.height)
            cmds = check_commands(name, call(name, providers[name], "paint",
                                             PaintRequest(element, span, local, title), span, element=element),
                                  local, span)
            return tuple(move(c, r.x + dx, r.y + dy) for c in cmds)

        frames = tuple(
            SceneFrame(f.key, self.rects[f.key].translate(dx, dy),
                       paint(f.provider, f.title.display, f.span, f.key, self.titles[f.key]), f.span)
            for f in self.frames
        )
        nodes = tuple(
            SceneNode(e.id, e.role, e.provider, self.rects[e.id].translate(dx, dy),
                      paint(e.provider, e.id, e.span, e.id, self.titles[e.id]), e.span)
            for e in d.elements
        )
        edges = tuple(self._edge(r, dx, dy, providers) for r in self.routes)
        return Scene(width, height, frames, nodes, edges)

    def _edge(self, route: Route, dx: int, dy: int, providers: Registry) -> SceneEdge:
        m = route.msg
        pts = tuple((x + dx, y + dy) for x, y in route.points)
        shaft, head = arrow(pts)
        block = self.labels[m.key]
        r = route.label.translate(dx, dy)
        texts = tuple(
            DrawText(r.left, r.top + n * block.line_height + (block.line_height - 20) // 2 + LABEL_BASELINE,
                     line, w, block.size_px, block.bold)
            for n, (line, w) in enumerate(zip(block.lines, block.line_widths))
        )
        dash = tuple(getattr(providers[m.provider], "dash", ()))
        return SceneEdge(m.key, m.source, m.target, pts, shaft, head, texts, r, dash, m.via, m.span)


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
    raise DiagramError(Diagnostic(
        Code.WIDTH, f"requested width {cap}{origin} is {width - cap} px short: "
        f"this arrangement measures {width} px", Stage.LAYOUT,
        span, tuple(cited), f"Increase the width to {width}, or shorten or rewrap the cited text.", option))


def move(c: Command, dx: int, dy: int) -> Command:
    if isinstance(c, DrawRect):
        return DrawRect(c.rect.translate(dx, dy), c.fill, c.stroke, c.radius, c.dash)
    if isinstance(c, DrawLine):
        return DrawLine(tuple((x + dx, y + dy) for x, y in c.points), c.stroke, c.dash)
    if isinstance(c, DrawText):
        return DrawText(c.x + dx, c.y + dy, c.text, c.width, c.size_px, c.bold, c.anchor, c.fill)
    return c
