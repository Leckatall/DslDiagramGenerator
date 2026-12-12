"""Layout: anchored rows, across sweeps, lanes and transit routes (spec C, E, F).

Plain vertical stacks (only ordinary root leaves, no placements) are delegated
to ``_stack``. Everything else is built here in five passes: rows and leg
topology, provider measurement, widths and x, the y sweep, then lanes, routes
and paint. Coordinates are computed unshifted and normalised at the end.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from . import metrics
from .model import (
    Code,
    Command,
    Diagnostic,
    DiagramError,
    Direction,
    DrawLine,
    DrawRect,
    DrawText,
    Element,
    Frame,
    Measure,
    MeasureRequest,
    Message,
    PaintRequest,
    Point,
    Rect,
    Related,
    ResolvedDiagram,
    Role,
    RouteConflict,
    RouteRequest,
    Scene,
    SceneEdge,
    SceneFrame,
    SceneNode,
    Side,
    SlotPlan,
    SlotRequest,
    Span,
    Spacing,
    Stage,
    TextBlock,
    Incident,
)
from .providers import call, check_commands, check_measure, check_route, plugin_error

SP = Spacing()
NONE_MEASURE = Measure(0, 0)


def layout(diagram: ResolvedDiagram, config, fonts, providers) -> Scene:
    from . import _stack

    if _stack.supports(diagram):
        return _stack.layout(diagram, config, fonts, providers)
    return _Layout(diagram, config, fonts, providers).run()


def _fail(code: Code, message: str, span: Span | None, related=(), fix: str = "") -> None:
    raise DiagramError(Diagnostic(code, message, Stage.LAYOUT, span, tuple(related), fix))


def _key(item: Element | Frame):
    return item.id if isinstance(item, Element) else item.key


def _first_leaf(item: Element | Frame) -> Element:
    while isinstance(item, Frame):
        item = item.children[0]
    return item


def _merge(points: list[Point]) -> tuple[Point, ...]:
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


@dataclass
class _Leg:
    msg: Message
    src: str
    dst: str
    first: bool
    kind: str = ""  # "h" across adjacent slots, "v" across adjacent rows
    frame: tuple = ()
    gap: int = 0  # index of the upper or left slot of the crossed gap
    src_side: Side | None = None
    dst_side: Side | None = None
    pos: int = 0  # track y for "h", lane x for "v"
    label: str = ""  # "gap", "pocket", "left", "right" or "" when not owned


class _Layout:
    def __init__(self, diagram: ResolvedDiagram, config, fonts, providers):
        self.d, self.config, self.fonts, self.reg = diagram, config, fonts, providers
        self.el = {e.id: e for e in diagram.elements}
        self.path: dict[str, tuple[int, ...]] = {}
        self._paths(diagram.root)
        self.X: dict = {}
        self.Y: dict = {}
        self.W: dict = {}
        self.H: dict = {}
        self.measures: dict = {}
        self.plans: dict[str, SlotPlan] = {}
        self.titles: dict = {}
        self.gap_top: dict = {}
        self.label_rects: dict[int, Rect] = {}

    def _paths(self, frame: Frame) -> None:
        for i, child in enumerate(frame.children):
            if isinstance(child, Element):
                self.path[child.id] = frame.key + (i,)
            else:
                self._paths(child)

    # -- pipeline ---------------------------------------------------------

    def run(self) -> Scene:
        self._rows()
        self._topology()
        self._measure()
        self._ownership()
        self._width(self.d.root)
        self._place_rows_x()
        self._place_rows_y()
        self._lanes()
        edges = self._routes()
        return self._scene(edges)

    # -- rows (C.2, C.3) --------------------------------------------------

    def _rows(self) -> None:
        children = self.d.root.children
        self.anchor: dict[int, tuple] = {}  # item -> (placement, anchor id)
        for p in self.d.placements:
            if p.child not in self.path or p.anchor not in self.path:
                _fail(Code.PLACEMENT, "placement must name leaves", p.span)
            item = self.path[p.child][0]
            if item in self.anchor:
                prev = self.anchor[item][0]
                _fail(Code.PLACEMENT, f"{p.child!r} already has an anchor", p.span,
                      [Related(prev.span, "first anchor")], "Keep one anchor per root item.")
            if _first_leaf(children[item]).id != p.child:
                _fail(Code.PLACEMENT, f"{p.child!r} is not the first leaf of its root item", p.child_span)
            if self.path[p.anchor][0] >= item:
                _fail(Code.PLACEMENT, f"anchor {p.anchor!r} must be in an earlier root item", p.span,
                      [Related(self.el[p.anchor].span, "anchor declaration")],
                      "Anchor to an element declared in an earlier root item.")
            self.anchor[item] = (p, p.anchor)
        self.rows: list[list[int]] = []
        self.row_of: dict[int, int] = {}
        for i in range(len(children)):
            if i not in self.anchor:
                self.rows.append([i])
            else:
                p, anchor = self.anchor[i]
                ar = self.row_of[self.path[anchor][0]]
                if ar == len(self.rows) - 1:
                    self.rows.append([i])
                elif ar == len(self.rows) - 2:
                    self.rows[-1].append(i)
                else:
                    _fail(Code.PLACEMENT, f"{p.child!r} cannot return to the row after {p.anchor!r}",
                          p.span, fix="Reorder the root items or the anchor.")
            self.row_of[i] = len(self.rows) - 1

    # -- topology (E) -----------------------------------------------------

    def _topology(self) -> None:
        self.legs: list[_Leg] = []
        for m in self.d.messages:
            stops = [m.source] + ([m.via] if m.via else []) + [m.target]
            for n, (a, b) in enumerate(zip(stops, stops[1:])):
                self.legs.append(self._classify(_Leg(m, a, b, n == 0)))

    def _classify(self, leg: _Leg) -> _Leg:
        p, q = self.path[leg.src], self.path[leg.dst]
        n = 0
        while p[n] == q[n]:
            n += 1
        frame = self.d.frame(p[:n])
        if frame.is_root:
            i, j, across = self.row_of[p[0]], self.row_of[q[0]], False
        else:
            i, j, across = p[n], q[n], frame.direction is Direction.ACROSS
        if abs(i - j) != 1:
            _fail(Code.ROUTE, f"e{leg.msg.key}: no routing rule joins {leg.src!r} and {leg.dst!r}",
                  leg.msg.span, [Related(self.el[leg.dst].span, "unreachable endpoint")],
                  "Make the endpoints adjacent slots or rows.")
        forward = i < j
        if across:
            leg.kind, leg.src_side, leg.dst_side = "h", *((Side.EAST, Side.WEST) if forward else (Side.WEST, Side.EAST))
        else:
            leg.kind, leg.src_side, leg.dst_side = "v", *((Side.SOUTH, Side.NORTH) if forward else (Side.NORTH, Side.SOUTH))
        leg.frame, leg.gap = frame.key, min(i, j)
        return leg

    # -- measurement (D, H) -----------------------------------------------

    def _measure(self) -> None:
        cfg, fonts = self.config, self.fonts
        self.labels = {m.key: metrics.measure_label(m, cfg, fonts) for m in self.d.messages}
        for e in self.d.elements:
            title = metrics.measure_title(e.title, cfg, fonts)
            self.titles[e.id] = title
            sides: dict[int, list] = {}
            for leg in self.legs:
                if leg.dst == e.id:
                    sides.setdefault(leg.msg.key, [None, None])[0] = leg.dst_side
                if leg.src == e.id:
                    sides.setdefault(leg.msg.key, [None, None])[1] = leg.src_side
            incidents = tuple(Incident(k, en, ex, self.labels[k]) for k, (en, ex) in sorted(sides.items()))
            name, prov = e.provider, self.reg[e.provider]
            m = check_measure(name, call(name, prov, "measure",
                                         MeasureRequest(e.id, e.span, title, SP, incidents), e.span, element=e.id), e.span)
            plan = call(name, prov, "slots", SlotRequest(e.id, e.span, m, incidents), e.span, element=e.id)
            if not isinstance(plan, SlotPlan):
                raise DiagramError(plugin_error(name, "slots", e.span, "result is not a SlotPlan", element=e.id))
            self.measures[e.id], self.plans[e.id] = m, plan
        for f in self.d.frames():
            if f.is_root:
                self.measures[f.key] = NONE_MEASURE
                continue
            title = metrics.measure_title(f.title, cfg, fonts)
            self.titles[f.key] = title
            name = f.provider
            req = MeasureRequest(f.title.display, f.span, title, SP, ())
            self.measures[f.key] = check_measure(name, call(name, self.reg[name], "measure", req, f.span), f.span)

    def _ownership(self) -> None:
        """Assign each label to its first leg: gap, transit pocket or lane side."""
        for leg in self.legs:
            if not leg.first:
                continue
            k = leg.msg.key
            if leg.kind == "h":
                m = self.measures[leg.dst]
                pocket = any(c.edge == k and c.pocket for c in m.corridors)
                leg.label = "pocket" if pocket else "gap"
            else:
                leg.label = "left"
        self.hgap: dict = {}
        self.vlabel: dict = {}
        for leg in self.legs:
            gap = (leg.frame, leg.gap)
            if leg.kind == "h":
                w = self.labels[leg.msg.key].width + SP.label_gap if leg.label == "gap" else SP.gap
                self.hgap[gap] = max(self.hgap.get(gap, SP.gap), w)
            else:
                h = self.labels[leg.msg.key].height if leg.label else 0
                self.vlabel[gap] = max(self.vlabel.get(gap, 0), h)

    def _vgap(self, key: tuple, i: int, in_across: bool) -> int:
        if (key, i) in self.vlabel:
            return SP.stack_gap + self.vlabel[(key, i)]
        return SP.stack_gap_slot if in_across else SP.stack_gap

    # -- widths and x (C.1, C.2) ------------------------------------------

    def _width(self, item) -> int:
        k = _key(item)
        m = self.measures[k]
        if isinstance(item, Element):
            self.W[k] = m.min_width
            return m.min_width
        ws = [self._width(c) for c in item.children]
        if item.direction is Direction.ACROSS:
            inner = sum(ws) + sum(self.hgap.get((k, i), SP.gap) for i in range(len(ws) - 1))
        else:
            inner = max(ws)
        self.W[k] = max(inner + m.padding.left + m.padding.right, m.min_width)
        return self.W[k]

    def _place_x(self, item, left: int) -> None:
        k = _key(item)
        self.X[k] = left
        if isinstance(item, Element):
            return
        pad = self.measures[k].padding
        if item.direction is Direction.ACROSS:
            x = left + pad.left
            for i, c in enumerate(item.children):
                self._place_x(c, x)
                x += self.W[_key(c)] + self.hgap.get((k, i), SP.gap)
        else:
            twice = 2 * (left + pad.left) + self.W[k] - pad.left - pad.right
            for c in item.children:
                self._place_x(c, (twice - self.W[_key(c)]) // 2)

    def _shift_x(self, item, dx: int) -> None:
        self.X[_key(item)] += dx
        if isinstance(item, Frame):
            for c in item.children:
                self._shift_x(c, dx)

    def _centre2(self, k) -> int:
        return 2 * self.X[k] + self.W[k]

    def _place_rows_x(self) -> None:
        children = self.d.root.children
        axis = None
        for row in self.rows:
            for i in row:
                item = children[i]
                self._place_x(item, 0)
                if i in self.anchor:
                    p, anchor = self.anchor[i]
                    dx = (self._centre2(anchor) - self._centre2(p.child)) // 2
                elif axis is None:
                    dx = 0
                else:
                    dx = (axis - self._centre2(_key(item))) // 2
                self._shift_x(item, dx)
                if axis is None:
                    axis = self._centre2(_key(item))
            for a, b in zip(row, row[1:]):
                ka, kb = _key(children[a]), _key(children[b])
                if self.X[kb] < self.X[ka] + self.W[ka] + SP.gap:
                    p = self.anchor[b][0]
                    other = self.anchor[a][0].span if a in self.anchor else children[a].span
                    _fail(Code.PLACEMENT, "anchored items in one row would overlap or reverse order; "
                          "more width cannot separate tied centres", p.span,
                          [Related(other, "competing item")], "Anchor the items to distinct, ordered columns.")

    # -- y (C.3, C.4) -----------------------------------------------------

    def _place_rows_y(self) -> None:
        children = self.d.root.children
        y = 0
        for r, row in enumerate(self.rows):
            bottom = max(self._place_y(children[i], y) for i in row)
            self.gap_top[((), r)] = bottom
            y = bottom + self._vgap((), r, False)

    def _place_y(self, item, top: int, in_across: bool = False) -> int:
        k = _key(item)
        m = self.measures[k]
        self.Y[k] = top
        if isinstance(item, Element):
            self.H[k] = m.min_height
            return top + m.min_height
        if item.direction is Direction.ACROSS:
            bottom = self._sweep(item, top + m.padding.top)
        else:
            y = top + m.padding.top
            for i, c in enumerate(item.children):
                bottom = self._place_y(c, y)
                self.gap_top[(k, i)] = bottom
                y = bottom + self._vgap(k, i, in_across)
        bottom = max(bottom + m.padding.bottom, top + m.min_height)
        self.H[k] = bottom - top
        return bottom

    def _sweep(self, f: Frame, top: int) -> int:
        """Place an across frame's slots, assigning horizontal tracks by
        stack member then ordinal (E, first row)."""
        loc: dict[str, tuple[int, int | None]] = {}
        stacks: dict[int, Frame] = {}
        bottoms: list[int] = []
        for si, c in enumerate(f.children):
            if isinstance(c, Element):
                loc[c.id] = (si, None)
            elif c.direction is Direction.DOWN and all(isinstance(x, Element) for x in c.children):
                stacks[si] = c
                self.Y[c.key] = top
                for mi, x in enumerate(c.children):
                    loc[x.id] = (si, mi)
                self.Y[c.children[0].id] = top + self.measures[c.key].padding.top
            else:
                bottoms.append(self._place_y(c, top, True))
        legs = [l for l in self.legs if l.kind == "h" and l.frame == f.key]
        for leg in legs:
            for e in (leg.src, leg.dst):
                if e not in loc:
                    _fail(Code.ROUTE, f"e{leg.msg.key}: {e!r} is nested too deeply for a horizontal route",
                          leg.msg.span, [Related(self.el[e].span, "endpoint")])
        partners: dict[str, list[str]] = {}
        for leg in legs:
            partners.setdefault(leg.src, []).append(leg.dst)
            partners.setdefault(leg.dst, []).append(leg.src)
        legs.sort(key=lambda l: (max(loc[l.src][1] or 0, loc[l.dst][1] or 0), l.msg.key))
        cur = {si: 0 for si in stacks}
        last: dict[str, int] = {}

        def close(e: str) -> int:
            self.H[e] = max(self.measures[e].min_height, last.get(e, 0) + SP.corner - self.Y[e])
            return self.Y[e] + self.H[e]

        def advance(si: int, mi: int) -> None:
            st = stacks[si]
            while cur[si] < mi:
                c = cur[si]
                b = close(st.children[c].id)
                self.gap_top[(st.key, c)] = b
                self.Y[st.children[c + 1].id] = b + self._vgap(st.key, c, True)
                cur[si] = c + 1

        prev = None
        for leg in legs:
            for e in (leg.src, leg.dst):
                si, mi = loc[e]
                if mi is not None:
                    advance(si, mi)
            for e, other in ((leg.src, leg.dst), (leg.dst, leg.src)):
                if e not in self.Y:  # a leaf slot aligns to a single stacked neighbour
                    single = len(set(partners[e])) == 1 and loc[other][1] is not None
                    self.Y[e] = self.Y[other] if single else top
            base = max(self.Y[leg.src], self.Y[leg.dst]) + SP.corner
            if prev is not None:
                base = max(base, prev + SP.horizontal_lane)
            lowest = max((self.Y[t] + self._track_low(t, leg.msg.key) for t in (leg.src, leg.dst)
                          if self.el[t].role is Role.TRANSIT), default=base)
            if leg.label in ("gap", "pocket"):
                y = max(base + self.labels[leg.msg.key].height + SP.lane_text, lowest)
            else:
                y = max(base, lowest)
            leg.pos = last[leg.src] = last[leg.dst] = prev = y
        for si, st in stacks.items():
            advance(si, len(st.children) - 1)
        for e, (si, mi) in loc.items():
            if mi is None and e not in self.Y:
                self.Y[e] = top
        final = {e: close(e) for e in loc}
        for _ in range(2):  # stretch boxes to span the rows they serve
            for e, (si, mi) in loc.items():
                if mi is None or mi == len(stacks[si].children) - 1:
                    for p in partners.get(e, ()):
                        if final[p] > final[e]:
                            final[e] = final[p]
                            self.H[e] = final[e] - self.Y[e]
        for e, (si, mi) in loc.items():
            if mi is None:
                bottoms.append(final[e])
        for si, st in stacks.items():
            m = self.measures[st.key]
            b = max(final[st.children[-1].id] + m.padding.bottom, top + m.min_height)
            self.H[st.key] = b - top
            bottoms.append(b)
        return max(bottoms)

    def _track_low(self, t: str, edge: int) -> int:
        lows = [s.low for s in self.plans[t].slots if s.edge == edge and s.side in (Side.WEST, Side.EAST)]
        return max(lows, default=SP.corner)

    # -- vertical lanes (E, second row) ------------------------------------

    def _rect(self, k) -> Rect:
        return Rect(self.X[k], self.Y[k], self.W[k], self.H[k])

    def _lanes(self) -> None:
        groups: dict = {}
        for leg in self.legs:
            if leg.kind == "v":
                groups.setdefault((leg.frame, leg.gap, frozenset((leg.src, leg.dst))), []).append(leg)
        for (fkey, gap, _), legs in groups.items():
            fixed = [l for l in legs if self._transit_of(l)]
            free = [l for l in legs if not self._transit_of(l)]
            for leg in fixed:
                t = self._transit_of(leg)
                side = leg.src_side if leg.src == t else leg.dst_side
                slot = next((s for s in self.plans[t].slots if s.edge == leg.msg.key and s.side is side), None)
                if slot is None:
                    _fail(Code.ROUTE, f"e{leg.msg.key}: transit {t!r} offers no {side.value} slot",
                          leg.msg.span, [Related(self.el[t].span, "transit declaration")])
                leg.pos = self.X[t] + slot.low
                ext = next((x for x in self.measures[t].external_labels if x.edge == leg.msg.key), None)
                if leg.label and ext is not None:
                    leg.label = "right" if ext.side is Side.EAST else "left"
                self._check_lane(leg, fixed=True)
            if not free:
                continue
            if len(free) > 2:
                _fail(Code.ROUTE, "more than two parallel lanes between one pair", free[2].msg.span)
            free.sort(key=lambda l: l.msg.key)
            a, b = self._rect(free[0].src), self._rect(free[0].dst)
            lo, hi = max(a.left, b.left) + SP.corner, min(a.right, b.right) - SP.corner
            span = SP.vertical_lane * (len(free) - 1)
            start = (lo + hi - span) // 2
            for n, leg in enumerate(free):
                leg.pos = start + n * SP.vertical_lane
                if leg.label and len(free) == 2:
                    leg.label = "left" if n == 0 else "right"
            need = max((self._header_clear(l) for l in free), default=0)
            for leg in free:
                leg.pos += need
            for leg in free:
                if not lo <= leg.pos <= hi:
                    _fail(Code.ROUTE, f"e{leg.msg.key}: no lane clears the frame titles within the shared span",
                          leg.msg.span, fix="Widen the boxes or shorten the frame title.")

    def _transit_of(self, leg: _Leg) -> str | None:
        for e in (leg.src, leg.dst):
            if self.el[e].role is Role.TRANSIT:
                return e
        return None

    def _entered_frames(self, leg: _Leg) -> list[tuple]:
        """Frames whose header the vertical leg enters from above."""
        lower = leg.dst if leg.dst_side is Side.NORTH else leg.src
        parent = self.el[lower].parent
        return [parent[:n] for n in range(len(leg.frame) + 1, len(parent) + 1)]

    def _header_clear(self, leg: _Leg) -> int:
        shift = 0
        for fk in self._entered_frames(leg):
            for pr in self.measures[fk].protected:
                left, right = self.X[fk] + pr.left, self.X[fk] + pr.right
                if left - SP.lane_text <= leg.pos + shift <= right + SP.lane_text:
                    shift = right + SP.lane_text - leg.pos
        return shift

    def _check_lane(self, leg: _Leg, fixed: bool) -> None:
        other = leg.dst if self.el[leg.src].role is Role.TRANSIT else leg.src
        r = self._rect(other)
        if not r.left + SP.corner <= leg.pos <= r.right - SP.corner or self._header_clear(leg):
            _fail(Code.ROUTE, f"e{leg.msg.key}: transit lane x {leg.pos} does not reach {other!r} clear of corners "
                  "and frame titles", leg.msg.span, [Related(self.el[other].span, "endpoint")],
                  "Anchor the endpoint's item under the transit.")

    # -- routes and labels (E, F, I) ---------------------------------------

    def _attach(self, leg: _Leg, e: str, side: Side) -> Point:
        r = self._rect(e)
        return {
            Side.EAST: (r.right, leg.pos),
            Side.WEST: (r.left, leg.pos),
            Side.NORTH: (leg.pos, r.top),
            Side.SOUTH: (leg.pos, r.bottom),
        }[side]

    def _label_rect(self, leg: _Leg) -> Rect:
        lab = self.labels[leg.msg.key]
        if leg.label == "gap":
            left_slot = self.d.frame(leg.frame).children[leg.gap]
            k = _key(left_slot)
            return Rect(self.X[k] + self.W[k] + SP.lane_text, leg.pos - SP.lane_text - lab.height, lab.width, lab.height)
        if leg.label == "pocket":
            return Rect(self.X[leg.dst] + SP.pocket_end, leg.pos - SP.lane_text - lab.height, lab.width, lab.height)
        top = self.gap_top[(leg.frame, leg.gap)] + SP.corner
        if leg.label == "right":
            return Rect(leg.pos + SP.lane_text, top, lab.width, lab.height)
        return Rect(leg.pos - SP.lane_text - lab.width, top, lab.width, lab.height)

    def _passages(self) -> dict[int, tuple[Point, ...]]:
        found: dict[int, tuple[Point, ...]] = {}
        for t in (e for e in self.d.elements if e.role is Role.TRANSIT):
            r = self._rect(t.id)
            offsets: dict[str, int] = {}
            labels: dict[int, Rect] = {}
            for slot in self.plans[t.id].slots:
                kind = "h" if slot.side in (Side.WEST, Side.EAST) else "v"
                leg = next((l for l in self.legs if l.msg.key == slot.edge and l.kind == kind
                            and t.id in (l.src, l.dst)), None)
                if leg is None:
                    _fail(Code.ROUTE, f"e{slot.edge}: slot {slot.name} has no matching leg", t.span)
                value = leg.pos - (r.top if leg.kind == "h" else r.left)
                if not slot.low <= value <= slot.high:
                    _fail(Code.ROUTE, f"e{slot.edge}: slot {slot.name} offset {value} outside {slot.low}..{slot.high}",
                          leg.msg.span, [Related(t.span, "transit declaration")])
                offsets[slot.name] = value
                if leg.label == "pocket":
                    labels[slot.edge] = self._label_rect(leg).translate(-r.left, -r.top)
            local = Rect(0, 0, r.width, r.height)
            req = RouteRequest(t.id, t.span, local, offsets, labels, self.measures[t.id].protected)
            first = next((m for m in self.d.messages if m.via == t.id), None)
            if first is None:
                continue  # an unused transit owns no passage
            try:
                result = check_route(t.provider, call(t.provider, self.reg[t.provider], "route", req, first.span,
                                                      element=t.id), local, first.span)
                if not isinstance(result, RouteConflict):
                    got = {p.edge: p for p in result}
                    for edge in sorted({s.edge for s in self.plans[t.id].slots}):
                        if edge not in got or not got[edge].candidates:
                            raise DiagramError(plugin_error(t.provider, "route", first.span,
                                                            f"no passage candidate for e{edge}", element=t.id))
            except DiagramError as err:
                d = err.diagnostics[0]
                if d.code is not Code.PLUGIN:
                    raise
                cited = replace(d, related=d.related + (Related(t.span, "transit declaration"),))
                raise DiagramError(cited) from (err.__cause__ or err)
            if isinstance(result, RouteConflict):
                msg = next(m for m in self.d.messages if m.key == result.edges[0])
                side = f" on the {result.side.value} side" if result.side else ""
                _fail(Code.ROUTE, f"e{msg.key}: {t.id!r} blocks the passage{side}: {result.reason}", msg.span,
                      [Related(t.span, "transit declaration")],
                      f"Provide {result.needed_width} px more width or {result.needed_height} px more height, "
                      "or change the route.")
            for passage in result:
                if passage.edge not in {s.edge for s in self.plans[t.id].slots}:
                    continue
                pts = passage.candidates[0].points
                found[passage.edge] = tuple((x + r.left, y + r.top) for x, y in pts)
        return found

    def _routes(self) -> list[SceneEdge]:
        passages = self._passages()
        edges = []
        for m in self.d.messages:
            legs = [l for l in self.legs if l.msg is m]
            pts: list[Point] = []
            for n, leg in enumerate(legs):
                pts.append(self._attach(leg, leg.src, leg.src_side))
                if n == 0 and m.via:
                    pts.append(self._attach(leg, leg.dst, leg.dst_side))
                    pts.extend(passages.get(m.key, ()))
                    continue
                pts.append(self._attach(leg, leg.dst, leg.dst_side))
            points = _merge(pts)
            owner = next(l for l in legs if l.first)
            rect = self._label_rect(owner)
            self.label_rects[m.key] = rect
            edges.append((m, points, rect))
        self._validate(edges)
        return edges

    def _validate(self, edges) -> None:
        leaves = {e.id: self._rect(e.id) for e in self.d.elements}
        for m, points, rect in edges:
            own = {m.source, m.target, m.via}
            for e, r in leaves.items():
                if e != m.via and rect.overlaps(r):
                    _fail(Code.ROUTE, f"e{m.key}: label overlaps {e!r}", m.span, [Related(self.el[e].span, "box")])
                if e in own:
                    continue
                if any(seg.overlaps(r) for seg in _ink(points)):
                    _fail(Code.ROUTE, f"e{m.key}: path enters unrelated box {e!r}", m.span,
                          [Related(self.el[e].span, "obstruction")])
            for m2, points2, r2 in edges:
                if any(rect.overlaps(seg) for seg in _ink(points2)):
                    _fail(Code.ROUTE, f"e{m.key}: label touches the path of e{m2.key}", m.span,
                          [Related(m2.span, "other message")])
                if m2.key <= m.key:
                    continue
                if rect.overlaps(r2):
                    _fail(Code.ROUTE, f"e{m.key}: label overlaps the label of e{m2.key}", m.span,
                          [Related(m2.span, "other message")])
                if any(a.overlaps(b) for a in _ink(points) for b in _ink(points2)):
                    _fail(Code.ROUTE, f"e{m.key}: path crosses or touches e{m2.key}", m.span,
                          [Related(m2.span, "other message")])

    # -- scene --------------------------------------------------------------

    def _scene(self, edges) -> Scene:
        rects = [self._rect(_key(f)) for f in self.d.frames() if not f.is_root]
        rects += [self._rect(e.id) for e in self.d.elements] + [r for _, _, r in edges]
        xs = [x for _, pts, _ in edges for x, _ in pts]
        min_x = min([r.left for r in rects] + xs)
        min_y = min([r.top for r in rects])
        width = max([r.right for r in rects] + xs) - min_x
        height = max(r.bottom for r in rects) - min_y
        self._check_width(width)
        dx, dy = -min_x, -min_y

        def paint(name: str, element: str, span, k, title: TextBlock) -> tuple[Command, ...]:
            local = Rect(0, 0, self.W[k], self.H[k])
            cmds = check_commands(name, call(name, self.reg[name], "paint",
                                             PaintRequest(element, span, local, title), span, element=element),
                                  local, span)
            ox, oy = self.X[k] + dx, self.Y[k] + dy
            return tuple(_move(c, ox, oy) for c in cmds)

        frames = tuple(
            SceneFrame(f.key, self._rect(f.key).translate(dx, dy),
                       paint(f.provider, f.title.display, f.span, f.key, self.titles[f.key]), f.span)
            for f in self.d.frames() if not f.is_root
        )
        nodes = tuple(
            SceneNode(e.id, e.role, e.provider, self._rect(e.id).translate(dx, dy),
                      paint(e.provider, e.id, e.span, e.id, self.titles[e.id]), e.span)
            for e in self.d.elements
        )
        scene_edges = []
        for m, points, rect in edges:
            pts = tuple((x + dx, y + dy) for x, y in points)
            shaft, head = _head(pts)
            label = self.labels[m.key]
            r = rect.translate(dx, dy)
            texts = tuple(
                DrawText(r.left, r.top + n * label.line_height + (label.line_height - 20) // 2 + 15,
                         line, w, label.size_px, label.bold)
                for n, (line, w) in enumerate(zip(label.lines, label.line_widths))
            )
            dash = tuple(getattr(self.reg[m.provider], "dash", ()))
            scene_edges.append(SceneEdge(m.key, m.source, m.target, pts, shaft, head, texts, r, dash, m.via, m.span))
        return Scene(width, height, frames, nodes, tuple(scene_edges))

    def _check_width(self, width: int) -> None:
        cap = self.config.width
        if width <= cap:
            return
        first = self.d.root.children[0]
        option = self.config.overrides.get("width")
        related = [Related(self.d.root.children[i].span, "item in a limiting row") for row in self.rows for i in row
                   if len(row) > 1 or i == 0]
        related += [Related(l.msg.label.span, "label corridor") for l in self.legs if l.label == "gap"]
        if option is None and "width" in self.config.value_spans:
            related.append(Related(self.config.value_spans["width"], "width cap"))
        origin = f" set by {option}" if option else ""
        span = first.span
        raise DiagramError(Diagnostic(
            Code.WIDTH, f"requested width {cap}{origin} is below the minimum {width}", Stage.LAYOUT,
            Span(span.source, span.line, span.column, span.line, span.column + 1) if span else None,
            tuple(related), f"Increase the width to {width} or shorten the limiting text.", option))


def _move(c: Command, dx: int, dy: int) -> Command:
    if isinstance(c, DrawRect):
        return DrawRect(c.rect.translate(dx, dy), c.fill, c.stroke, c.radius, c.dash)
    if isinstance(c, DrawLine):
        return DrawLine(tuple((x + dx, y + dy) for x, y in c.points), c.stroke, c.dash)
    if isinstance(c, DrawText):
        return DrawText(c.x + dx, c.y + dy, c.text, c.width, c.size_px, c.bold, c.anchor, c.fill)
    return c


def _ink(points: tuple[Point, ...]) -> list[Rect]:
    """Stroke rectangles of every segment plus the terminal head's bounds."""
    rects = [Rect(min(x0, x1) - 1, min(y0, y1) - 1, abs(x1 - x0) + 2, abs(y1 - y0) + 2)
             for (x0, y0), (x1, y1) in zip(points, points[1:])]
    _, head = _head(points)
    xs, ys = [x for x, _ in head], [y for _, y in head]
    rects.append(Rect(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)))
    return rects


def _head(points: tuple[Point, ...]):
    (px, py), (tx, ty) = points[-2], points[-1]
    ux = (tx > px) - (tx < px)
    uy = (ty > py) - (ty < py)
    base = (tx - SP.head_length * ux, ty - SP.head_length * uy)
    half = SP.head_width // 2
    shaft = points[:-1] + (base,)
    return shaft, ((tx, ty), (base[0] - half * uy, base[1] + half * ux), (base[0] + half * uy, base[1] - half * ux))
