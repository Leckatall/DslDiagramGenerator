"""Layout: anchored rows, across sweeps, lanes, bypasses and transit routes
(spec C, E, F).

One pipeline lays out every diagram in five passes: rows and leg topology,
provider measurement, widths and x, the y sweep, then lanes and routes.
Legs are classified by their containing arrangement before measurement:
``h`` between adjacent across slots, ``v`` between adjacent rows and ``b``
bypassing rows between nonadjacent siblings of one ``down`` arrangement.
A down frame's width is measured from the inside out about its alignment
axis, so its lane labels and bypass channels reserve space before padding
and ancestor placement. Coordinates are computed unshifted;
``_geometry.Draft`` validates, checks the width cap, normalises and paints.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, replace

from . import _stack, metrics
from ._advice import advise
from ._geometry import Blocked, Draft, Route, Run, merge
from .model import (
    Code,
    Diagnostic,
    DiagramError,
    Direction,
    Element,
    Frame,
    Incident,
    Measure,
    MeasureRequest,
    Message,
    PassageCandidate,
    Point,
    Rect,
    Related,
    ResolvedDiagram,
    Role,
    RouteConflict,
    RouteRequest,
    Scene,
    Side,
    SlotPlan,
    SlotRequest,
    Spacing,
    Span,
    Stage,
)
from .providers import call, check_measure, check_passage, check_route, check_slots

SP = Spacing()
NONE_MEASURE = Measure(0, 0)


def layout(diagram: ResolvedDiagram, config, fonts, providers) -> Scene:
    """Lay out ``diagram``. A ``WIDTH`` failure gains verified ``wrap_px``
    advice when a trial layout fits; trials use ``_layout_once`` and never
    advise again."""
    try:
        return _layout_once(diagram, config, fonts, providers)
    except DiagramError as error:
        if not any(d.code is Code.WIDTH for d in error.diagnostics):
            raise
        advised = advise(error, diagram, config, fonts, providers, _layout_once)
        raise advised from advised.__cause__


def _layout_once(diagram: ResolvedDiagram, config, fonts, providers) -> Scene:
    """One complete layout of the given inputs, without width advice.

    Each group of interleaving bypasses in a stack starts with its earliest
    message in the right channel and alternates sides; an isolated bypass
    prefers the right. When the placed geometry blocks a bypass on either
    side, lay out again from scratch with that bypass's whole group flipped.
    The implicated group is chosen in ordinal order and each group flips at
    most once, so the search is bounded and depends on ordinals, never
    names; it may miss a fit that needs backtracking. If no flip helps,
    report the conflict of the preferred construction."""
    flipped: frozenset[int] = frozenset()
    first: Blocked | None = None
    while True:
        attempt = _Layout(diagram, config, fonts, providers, flipped)
        try:
            return attempt.run()
        except Blocked as err:
            first = first or err
            group = next((attempt.group[k] for k in sorted(err.edges)
                          if k in attempt.group and attempt.group[k] not in flipped), None)
            if group is None:
                raise first from None
            flipped |= {group}
        except DiagramError as error:
            if first is None or error.diagnostics[0].code != Code.ROUTE:
                raise
            raise first from None


def _fail(code: Code, message: str, span: Span | None, related=(), fix: str = "") -> None:
    raise DiagramError(Diagnostic(code, message, Stage.LAYOUT, span, tuple(related), fix))


def _key(item: Element | Frame):
    return item.id if isinstance(item, Element) else item.key


def _first_leaf(item: Element | Frame) -> Element:
    while isinstance(item, Frame):
        item = item.children[0]
    return item


def _union(*groups) -> tuple[Related, ...]:
    return tuple(dict.fromkeys(r for g in groups for r in g))


def _bounds(items) -> tuple[int, int, tuple, tuple]:
    """Horizontal reach of ``(left, right, causes)`` items, with the causes of
    the items that set each end."""
    lo = min(a for a, _, _ in items)
    hi = max(b for _, b, _ in items)
    return (lo, hi, _union(*(c for a, _, c in items if a == lo)),
            _union(*(c for _, b, c in items if b == hi)))


def _cite(text, why: str) -> tuple[Related, ...]:
    return (Related(text.span, why),)


@dataclass
class _Leg:
    msg: Message
    src: str
    dst: str
    first: bool
    kind: str = ""  # "h" adjacent slots, "v" adjacent rows, "b" bypass in a down arrangement
    frame: tuple = ()
    gap: int = 0  # index of the upper or left slot of the crossed gap
    src_side: Side | None = None
    dst_side: Side | None = None
    pos: int = 0  # track y for "h", lane x for "v" and "b"
    label: str = ""  # "gap", "pocket", "left", "right", "lead" or "" when not owned
    span: tuple[int, int] = (0, 0)  # source and target row indices of a bypass
    depth: int = 0  # bypass lane index outward from the stack


class _Layout:
    def __init__(self, diagram: ResolvedDiagram, config, fonts, providers, flipped=frozenset()):
        self.d, self.config, self.fonts, self.reg = diagram, config, fonts, providers
        self.flipped = flipped  # bypass groups, by earliest ordinal, on their non-preferred sides
        self.group: dict[int, int] = {}  # bypass ordinal -> earliest ordinal of its interleaving group
        self.el = {e.id: e for e in diagram.elements}
        self.path: dict[str, tuple[int, ...]] = {}
        self._paths(diagram.root)
        self.X: dict = {}
        self.Y: dict = {}
        self.W: dict = {}
        self.H: dict = {}
        self.axis: dict = {}  # down frame key -> axis offset from its left
        self.why: dict = {}  # item key -> source spans that set its width
        self.channel_why: dict[int, tuple] = {}  # bypass edge -> spans that set its lane
        self.measures: dict = {}
        self.plans: dict[str, SlotPlan] = {}
        self.titles: dict = {}
        self.gap_top: dict = {}
        self.offset: dict[tuple[int, str], int] = {}  # (edge, element) -> bypass attachment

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
        self._attachments()
        self._ownership()
        for item in self.d.root.children:
            self._width(item)
        self._place_rows_x()
        self._place_rows_y()
        self._lanes()
        return self._draft(self._routes()).scene(self.config, self.reg, self._limits)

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
            for n, (a, b) in enumerate(itertools.pairwise(stops)):
                self.legs.append(self._classify(_Leg(m, a, b, n == 0)))
        stacks: dict = {}
        for leg in self.legs:
            if leg.kind == "b":
                stacks.setdefault(leg.frame, []).append(leg)
        for legs in stacks.values():
            span = {l.msg.key: tuple(sorted(l.span)) for l in legs}
            group, right = _stack.sides([l.msg for l in legs], span)
            self.group.update(group)
            for leg in legs:
                k = leg.msg.key
                east = right[k] != (group[k] in self.flipped)
                leg.src_side = leg.dst_side = Side.EAST if east else Side.WEST
            for side in (Side.EAST, Side.WEST):
                same = [l for l in legs if l.src_side is side]
                depth = _stack._depths([l.msg for l in same], span)
                for leg in same:
                    leg.depth = depth[leg.msg.key]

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
        if abs(i - j) > 1 and not across and self._bypassable(leg, frame, p, q):
            # sides are assigned per stack in _topology
            leg.kind, leg.frame, leg.gap, leg.span = "b", frame.key, min(i, j), (i, j)
            return leg
        if abs(i - j) != 1:
            _fail(Code.ROUTE, f"e{leg.msg.key}: no routing rule joins {leg.src!r} and {leg.dst!r}",
                  leg.msg.span, [Related(self.el[leg.dst].span, "unreachable endpoint")],
                  "Make the endpoints adjacent slots or rows.")
        leg.kind = "h" if across else "v"
        sides = (Side.EAST, Side.WEST) if across else (Side.SOUTH, Side.NORTH)
        leg.src_side, leg.dst_side = sides if i < j else sides[::-1]
        leg.frame, leg.gap = frame.key, min(i, j)
        return leg

    def _bypassable(self, leg: _Leg, frame: Frame, p: tuple, q: tuple) -> bool:
        """Spec E: an exterior bypass joins two ordinary leaves that are
        direct children of one down arrangement, each alone in its row."""
        n = len(frame.key)
        if len(p) != n + 1 or len(q) != n + 1 or leg.msg.via:
            return False
        if any(self.el[e].role is Role.TRANSIT for e in (leg.src, leg.dst)):
            return False
        return not frame.is_root or all(len(self.rows[self.row_of[x[0]]]) == 1 for x in (p, q))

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
                                         MeasureRequest(e.id, e.span, title, SP, incidents), e.span, element=e.id),
                              e.span, element=e.id, incidents=incidents)
            plan = check_slots(name, call(name, prov, "slots", SlotRequest(e.id, e.span, m, incidents), e.span,
                                          element=e.id), incidents, e.span, element=e.id)
            self.measures[e.id], self.plans[e.id] = m, plan
        for f in self.d.frames():
            if f.is_root:
                self.measures[f.key] = NONE_MEASURE
                continue
            title = metrics.measure_title(f.title, cfg, fonts)
            self.titles[f.key] = title
            name = f.provider
            req = MeasureRequest(f.title.display, f.span, title, SP, ())
            self.measures[f.key] = check_measure(name, call(name, self.reg[name], "measure", req, f.span), f.span,
                                                 incidents=())

    def _attachments(self) -> None:
        """Bypass attachment offsets on each box side, and the box heights
        they need (spec E: reverse order on the lower box)."""
        self.minh = {e.id: self.measures[e.id].min_height for e in self.d.elements}
        ends: dict = {}
        for leg in self.legs:
            if leg.kind != "b":
                continue
            i, j = leg.span
            h = self.labels[leg.msg.key].height
            ends.setdefault((leg.src, leg.src_side), []).append((leg.msg.key, leg.depth, j > i, True, h))
            ends.setdefault((leg.dst, leg.dst_side), []).append((leg.msg.key, leg.depth, i > j, False, h))
        for (e, _side), found in ends.items():
            offsets, last = _stack.attachments(found)
            for k, offset in offsets.items():
                self.offset[(k, e)] = offset
            self.minh[e] = max(self.minh[e], last + SP.corner)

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
                leg.label = "lead" if leg.kind == "b" else "left"
        self.hgap: dict = {}
        self.hgap_why: dict = {}  # gap -> labels at its width
        self.vlabel: dict = {}
        for leg in self.legs:
            gap = (leg.frame, leg.gap)
            if leg.kind == "h":
                if leg.label != "gap":
                    self.hgap.setdefault(gap, SP.gap)
                    continue
                w, was = self.labels[leg.msg.key].width + SP.label_gap, self.hgap.get(gap, SP.gap)
                cite = _cite(leg.msg.label, "limiting label")
                if w > was:
                    self.hgap[gap], self.hgap_why[gap] = w, cite
                elif w == was:
                    self.hgap_why[gap] = _union(self.hgap_why.get(gap, ()), cite)
            elif leg.kind == "v":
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
            # the title limits only a box its text widens past the provider minimum
            titled = self.titles[k].width + SP.box_padding >= m.min_width - 1
            self.why[k] = _cite(item.title, "limiting box title") if titled else _cite(item, "box at minimum width")
            return m.min_width
        ws = [self._width(c) for c in item.children]
        pad = m.padding
        if item.direction is Direction.ACROSS:
            inner = sum(ws) + sum(self.hgap.get((k, i), SP.gap) for i in range(len(ws) - 1))
            why = _union(*(self.why[_key(c)] for c in item.children),
                         *(self.hgap_why.get((k, i), ()) for i in range(len(ws) - 1)))
            self._set_width(item, inner + pad.left + pad.right, why)
            return self.W[k]
        left, right, lwhy, rwhy = self._extents(item)
        self._set_width(item, left + right + pad.left + pad.right, _union(lwhy, rwhy))
        content = self.W[k] - pad.left - pad.right
        self.axis[k] = pad.left + left + (content - left - right) // 2
        return self.W[k]

    def _set_width(self, f: Frame, need: int, why: tuple) -> None:
        """A frame is as wide as its content needs or its title header,
        whichever is wider; record which set it."""
        least = self.measures[f.key].min_width
        self.W[f.key] = max(need, least)
        title = _cite(f.title, "limiting frame title") if f.title else ()
        self.why[f.key] = title if least > need else _union(why, title) if least == need else why

    def _extents(self, f: Frame) -> tuple[int, int, tuple, tuple]:
        """Reach of a down frame's content left and right of its alignment
        axis, and the spans that set each: children, lane labels and bypass
        channels with their stroke. Places the subtree provisionally about
        x = 0; final placement translates it."""
        for c in f.children:
            self._place_x(c, -self._half(c))
        self._lanes_in(f)
        lo, hi, lwhy, rwhy = _bounds(self._reach(f))
        return -lo, hi, lwhy, rwhy

    def _reach(self, f: Frame) -> list[tuple[int, int, tuple]]:
        """Everything a down arrangement places beside its axis."""
        half = SP.stroke // 2
        return self._content(f) + [(l.pos - half, l.pos + half, self.channel_why[l.msg.key]) for l in self.legs
                                   if l.kind == "b" and l.frame == f.key]

    def _half(self, item) -> int:
        """Distance from a centred child's left edge to the axis."""
        return (self.W[_key(item)] + 1) // 2

    def _content(self, f: Frame) -> list[tuple[int, int, tuple]]:
        """A down arrangement's children and the labels of its row-to-row
        lanes, as ``(left, right, causes)``."""
        items = [(*self._xspan(_key(c)), self.why[_key(c)]) for c in f.children]
        for leg in self.legs:
            if leg.kind == "v" and leg.frame == f.key and leg.label:
                items.append((*self._label_x(leg), _cite(leg.msg.label, "limiting label")))
        return items

    def _label_x(self, leg: _Leg) -> tuple[int, int]:
        w = self.labels[leg.msg.key].width
        if leg.label == "right":
            return leg.pos + SP.lane_text, leg.pos + SP.lane_text + w
        return leg.pos - SP.lane_text - w, leg.pos - SP.lane_text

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
            axis = left + self.axis[k]
            for c in item.children:
                self._place_x(c, axis - self._half(c))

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
            for a, b in itertools.pairwise(row):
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
            self.H[k] = self.minh[k]
            return top + self.minh[k]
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
            self.H[e] = max(self.minh[e], last.get(e, 0) + SP.corner - self.Y[e])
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

    def _xspan(self, k) -> tuple[int, int]:
        return self.X[k], self.X[k] + self.W[k]

    def _lanes(self) -> None:
        for f in self.d.frames():
            if f.direction is Direction.DOWN:
                self._lanes_in(f)

    def _lanes_in(self, f: Frame) -> None:
        """Lane x for the row-to-row legs and bypasses of one down
        arrangement. Uses x placement only."""
        groups: dict = {}
        for leg in self.legs:
            if leg.kind == "v" and leg.frame == f.key:
                groups.setdefault((leg.gap, frozenset((leg.src, leg.dst))), []).append(leg)
        for legs in groups.values():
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
            free.sort(key=lambda l: l.msg.key)
            if len(free) > 2:
                _fail(Code.ROUTE, f"e{free[2].msg.key} is a third message between the same adjacent rows; "
                      "v1 supports two parallel lanes per pair", free[2].msg.span,
                      [Related(l.msg.span, f"e{l.msg.key} here") for l in free[:2]],
                      "Route the message through another node or remove it.")
            (al, ar), (bl, br) = self._xspan(free[0].src), self._xspan(free[0].dst)
            lo, hi = max(al, bl) + SP.corner, min(ar, br) - SP.corner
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
        self._channels(f)

    def _channels(self, f: Frame) -> None:
        """Spec E: bypass lanes beyond the whole arrangement and its lane
        labels, past each source label, nested outward by depth on the side
        _topology assigned."""
        legs = [l for l in self.legs if l.kind == "b" and l.frame == f.key]
        if not legs:
            return
        lo, hi, lwhy, rwhy = _bounds(self._content(f))
        right, left = hi + SP.horizontal_lane, lo - SP.horizontal_lane
        for leg in legs:
            reach = self.labels[leg.msg.key].width + 2 * SP.lane_text
            x0, x1 = self._xspan(leg.src)
            cite = _union(self.why[leg.src], _cite(leg.msg.label, "limiting label"))
            if leg.src_side is Side.EAST:
                if x1 + reach >= right:
                    rwhy = cite if x1 + reach > right else _union(rwhy, cite)
                    right = x1 + reach
            elif x0 - reach <= left:
                lwhy = cite if x0 - reach < left else _union(lwhy, cite)
                left = x0 - reach
        for leg in legs:
            step = SP.vertical_lane * leg.depth
            east = leg.src_side is Side.EAST
            leg.pos = right + step if east else left - step
            self.channel_why[leg.msg.key] = _union(rwhy if east else lwhy, _cite(leg.msg, "bypass"))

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
        x0, x1 = self._xspan(other)
        if not x0 + SP.corner <= leg.pos <= x1 - SP.corner or self._header_clear(leg):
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
        if leg.label == "lead":
            (x, y), _ = self._bypass_points(leg)[:2]
            left = x + SP.lane_text if leg.src_side is Side.EAST else x - SP.lane_text - lab.width
            return Rect(left, y - SP.lane_text - lab.height, lab.width, lab.height)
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
            # Validate the whole result, unique and complete, before any
            # lookup; each edge's failure cites that edge's message.
            spans = {l.msg.key: l.msg.span for l in self.legs if t.id in (l.src, l.dst)}
            owned = sorted({s.edge for s in self.plans[t.id].slots})
            chosen: dict[int, PassageCandidate] = {}
            try:
                result = check_route(t.provider, call(t.provider, self.reg[t.provider], "route", req, first.span,
                                                      element=t.id), local, first.span, element=t.id,
                                     edges=spans, required=owned, spans=spans)
                if not isinstance(result, RouteConflict):
                    got = {p.edge: p for p in result}
                    for edge in owned:  # the first candidate is the chosen passage
                        chosen[edge] = got[edge].candidates[0]
                        check_passage(t.provider, edge, chosen[edge], req, self.plans[t.id], spans[edge])
            except DiagramError as err:
                if not any(d.code is Code.PLUGIN for d in err.diagnostics):
                    raise
                declared = Related(t.span, "transit declaration")
                cited = [replace(d, related=d.related + (declared,)) if d.code is Code.PLUGIN else d
                         for d in err.diagnostics]
                raise DiagramError(cited) from (err.__cause__ or err)
            if isinstance(result, RouteConflict):
                msg = next(m for m in self.d.messages if m.key == result.edges[0])
                side = f" on the {result.side.value} side" if result.side else ""
                _fail(Code.ROUTE, f"e{msg.key}: {t.id!r} blocks the passage{side}: {result.reason}", msg.span,
                      [Related(t.span, "transit declaration")],
                      f"Provide {result.needed_width} px more width or {result.needed_height} px more height, "
                      "or change the route.")
            for edge, candidate in chosen.items():
                found[edge] = tuple((x + r.left, y + r.top) for x, y in candidate.points)
        return found

    def _routes(self) -> list[Route]:
        passages = self._passages()
        routes = []
        for m in self.d.messages:
            legs = [l for l in self.legs if l.msg is m]
            pts: list[Point] = []
            runs = []
            for n, leg in enumerate(legs):
                if leg.kind == "b":
                    run = self._bypass_points(leg)
                else:
                    run = (self._attach(leg, leg.src, leg.src_side), self._attach(leg, leg.dst, leg.dst_side))
                runs.append(Run(leg.src, leg.dst, run))
                pts += run
                if n == 0 and m.via:
                    pts.extend(passages.get(m.key, ()))
            owner = next(l for l in legs if l.first)
            routes.append(Route(m, tuple(runs), merge(pts), self._label_rect(owner)))
        return routes

    def _bypass_points(self, leg: _Leg) -> tuple[Point, ...]:
        """Out from the source side, along the channel, in to the target."""
        ends = []
        for e in (leg.src, leg.dst):
            x0, x1 = self._xspan(e)
            ends.append((x1 if leg.src_side is Side.EAST else x0, self.Y[e] + self.offset[(leg.msg.key, e)]))
        (xs, ys), (xt, yt) = ends
        return ((xs, ys), (leg.pos, ys), (leg.pos, yt), (xt, yt))

    # -- scene --------------------------------------------------------------

    def _draft(self, routes: list[Route]) -> Draft:
        keys = [_key(f) for f in self.d.frames() if not f.is_root] + [e.id for e in self.d.elements]
        return Draft(self.d, {k: self._rect(k) for k in keys}, self.titles, self.measures, self.labels, routes)

    def _limits(self) -> list[Related]:
        """The source spans that set the placed drawing's left and right
        ends: titles, labels and channels measured inside each root item,
        plus the anchors that offset the items reaching opposite ends."""
        children = self.d.root.children
        _, _, left, right = _bounds(self._reach(self.d.root))
        items = [(*self._xspan(_key(c)), (i,)) for i, c in enumerate(children)]
        _, _, first, last = _bounds(items)
        offsets: list[tuple] = []
        if set(first) != set(last) or len(first) > 1:
            # Anchored items at the ends sit where their anchors' centres put
            # them, so whatever spaces those anchors also sets the width.
            todo, seen = [*first, *last], set()
            while todo:
                i = todo.pop()
                if i in seen or i not in self.anchor:
                    continue
                seen.add(i)
                p, anchor = self.anchor[i]
                host = self.path[anchor][0]
                offsets += [_cite(p, "anchor"), self.why[_key(children[host])]]
                todo.append(host)
        return list(_union(left, right, *offsets))
