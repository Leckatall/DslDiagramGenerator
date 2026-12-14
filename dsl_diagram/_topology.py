"""Row and leg topology for layout (spec C.2, C.3, E).

``plan_topology`` turns a resolved diagram into the facts that measurement
and placement only read: each leaf's path, the rows of root items with their
anchors, and every message leg classified by the arrangement containing both
ends, with its sides and, for a bypass, its row span, interleaving group and
lane depth. Each step takes what it needs as arguments, so the order of the
calculations is explicit. The plan depends only on the diagram and the
bypass groups flipped to their non-preferred side, so every layout retry
replans from the same inputs. Coordinates belong to ``layout``.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, replace

from . import _stack
from ._placement import placement_issue
from .model import (
    Code,
    Diagnostic,
    DiagramError,
    Direction,
    Element,
    Frame,
    FrameKey,
    Message,
    Placement,
    Related,
    ResolvedDiagram,
    Role,
    Side,
    Span,
    Stage,
)

LeafPath = tuple[int, ...]  # child indices from the root to a leaf


@dataclass(frozen=True)
class RowPlan:
    """Root items arranged in rows. An unanchored item starts a row; an
    anchored item starts the row after its anchor's row, or joins the last
    row when its anchor is in the row before."""

    rows: tuple[tuple[int, ...], ...]  # root item indices per row, in declaration order
    row_of: dict[int, int]  # root item index -> row index
    anchors: dict[int, Placement]  # anchored root item index -> its placement


@dataclass(frozen=True)
class PlannedLeg:
    """One stop-to-stop leg of a message, classified by the arrangement that
    contains both ends."""

    msg: Message
    src: str
    dst: str
    first: bool  # the message's first leg, which owns its label
    kind: str  # "h" adjacent slots, "v" adjacent rows, "b" bypass in a down arrangement
    frame: FrameKey  # the containing arrangement
    gap: int  # index of the upper or left slot of the crossed gap
    src_side: Side | None  # None only on a bypass before its stack's sides are assigned
    dst_side: Side | None
    span: tuple[int, int] = (0, 0)  # source and target row indices of a bypass
    depth: int = 0  # bypass lane index outward from the stack


@dataclass(frozen=True)
class Topology:
    paths: dict[str, LeafPath]  # leaf id -> its path
    row_plan: RowPlan
    legs: tuple[PlannedLeg, ...]  # message order, then stop order
    groups: dict[int, int]  # bypass ordinal -> earliest ordinal of its interleaving group


def plan_topology(diagram: ResolvedDiagram, flipped: frozenset[int] = frozenset()) -> Topology:
    """Plan rows and legs. ``flipped`` names bypass groups, by earliest
    ordinal, that take their non-preferred side. Raises ``PLACEMENT`` for
    an invalid anchor and ``ROUTE`` for a leg no routing rule joins."""
    elements = {e.id: e for e in diagram.elements}
    paths = leaf_paths(diagram.root)
    row_plan = plan_rows(diagram, paths, elements)
    legs = [classify_leg(diagram, elements, paths, row_plan, m, a, b, n == 0)
            for m in diagram.messages for n, (a, b) in enumerate(itertools.pairwise(_stops(m)))]
    legs, groups = assign_bypass_sides(legs, flipped)
    return Topology(paths, row_plan, tuple(legs), groups)


def _fail(code: Code, message: str, span: Span | None, related=(), fix: str = "") -> None:
    raise DiagramError(Diagnostic(code, message, Stage.LAYOUT, span, tuple(related), fix))


def _stops(m: Message) -> list[str]:
    return [m.source] + ([m.via] if m.via else []) + [m.target]


def leaf_paths(root: Frame) -> dict[str, LeafPath]:
    """Each leaf's child indices from ``root``, in preorder."""
    paths: dict[str, LeafPath] = {}

    def visit(frame: Frame) -> None:
        for i, child in enumerate(frame.children):
            if isinstance(child, Element):
                paths[child.id] = frame.key + (i,)
            else:
                visit(child)

    visit(root)
    return paths


def plan_rows(diagram: ResolvedDiagram, paths: dict[str, LeafPath], elements: dict[str, Element]) -> RowPlan:
    """Check the placements defensively (the resolver already rejects
    these) and arrange the root items in rows (C.2, C.3)."""
    children = diagram.root.children
    anchors: dict[int, Placement] = {}
    for p in diagram.placements:
        if p.child not in paths or p.anchor not in paths:
            _fail(Code.PLACEMENT, "placement must name leaves", p.span)
        item = paths[p.child][0]
        if item in anchors:  # layout reports a second anchor before the shared rule's issues
            _fail(Code.PLACEMENT, f"{p.child!r} already has an anchor", p.span,
                  [Related(anchors[item].span, "first anchor")], "Keep one anchor per root item.")
        issue = placement_issue(children[item], p.child, item, paths[p.anchor][0], anchored=False)
        if issue == "first_leaf":
            _fail(Code.PLACEMENT, f"{p.child!r} is not the first leaf of its root item", p.child_span)
        if issue == "earlier":
            _fail(Code.PLACEMENT, f"anchor {p.anchor!r} must be in an earlier root item", p.span,
                  [Related(elements[p.anchor].span, "anchor declaration")],
                  "Anchor to an element declared in an earlier root item.")
        anchors[item] = p
    rows: list[list[int]] = []
    row_of: dict[int, int] = {}
    for i in range(len(children)):
        if i not in anchors:
            rows.append([i])
        else:
            p = anchors[i]
            ar = row_of[paths[p.anchor][0]]
            if ar == len(rows) - 1:
                rows.append([i])
            elif ar == len(rows) - 2:
                rows[-1].append(i)
            else:
                _fail(Code.PLACEMENT, f"{p.child!r} cannot return to the row after {p.anchor!r}",
                      p.span, fix="Reorder the root items or the anchor.")
        row_of[i] = len(rows) - 1
    return RowPlan(tuple(tuple(row) for row in rows), row_of, anchors)


def classify_leg(diagram: ResolvedDiagram, elements: dict[str, Element], paths: dict[str, LeafPath],
                 row_plan: RowPlan, msg: Message, src: str, dst: str, first: bool) -> PlannedLeg:
    """Classify one leg by its containing arrangement (E): ``h`` between
    adjacent across slots, ``v`` between adjacent rows, ``b`` bypassing rows
    of one down arrangement. A bypass's sides are left for
    ``assign_bypass_sides``."""
    p, q = paths[src], paths[dst]
    n = 0
    while p[n] == q[n]:
        n += 1
    frame = diagram.frame(p[:n])
    if frame.is_root:
        i, j, across = row_plan.row_of[p[0]], row_plan.row_of[q[0]], False
    else:
        i, j, across = p[n], q[n], frame.direction is Direction.ACROSS
    if abs(i - j) > 1 and not across and _bypassable(msg, src, dst, frame, p, q, elements, row_plan):
        return PlannedLeg(msg, src, dst, first, "b", frame.key, min(i, j), None, None, (i, j))
    if abs(i - j) != 1:
        _fail(Code.ROUTE, f"e{msg.key}: no routing rule joins {src!r} and {dst!r}",
              msg.span, [Related(elements[dst].span, "unreachable endpoint")],
              "Make the endpoints adjacent slots or rows.")
    sides = (Side.EAST, Side.WEST) if across else (Side.SOUTH, Side.NORTH)
    src_side, dst_side = sides if i < j else sides[::-1]
    return PlannedLeg(msg, src, dst, first, "h" if across else "v", frame.key, min(i, j), src_side, dst_side)


def _bypassable(msg: Message, src: str, dst: str, frame: Frame, p: LeafPath, q: LeafPath,
                elements: dict[str, Element], row_plan: RowPlan) -> bool:
    """Spec E: an exterior bypass joins two ordinary leaves that are
    direct children of one down arrangement, each alone in its row."""
    n = len(frame.key)
    if len(p) != n + 1 or len(q) != n + 1 or msg.via:
        return False
    if any(elements[e].role is Role.TRANSIT for e in (src, dst)):
        return False
    rows, row_of = row_plan.rows, row_plan.row_of
    return not frame.is_root or all(len(rows[row_of[x[0]]]) == 1 for x in (p, q))


def assign_bypass_sides(legs: list[PlannedLeg], flipped: frozenset[int]
                        ) -> tuple[list[PlannedLeg], dict[int, int]]:
    """Give each stack's bypasses their sides and lane depths (E): each
    interleaving group starts with its earliest message on the right and
    alternates; a flipped group swaps sides. Returns the legs, in the same
    order, and each bypass's group."""
    stacks: dict[FrameKey, list[int]] = {}  # down arrangement -> indices of its bypass legs
    for n, leg in enumerate(legs):
        if leg.kind == "b":
            stacks.setdefault(leg.frame, []).append(n)
    placed = list(legs)
    groups: dict[int, int] = {}
    for members in stacks.values():
        bypasses = [legs[n] for n in members]
        span = {l.msg.key: tuple(sorted(l.span)) for l in bypasses}
        group, right = _stack.sides([l.msg for l in bypasses], span)
        groups.update(group)
        side = {k: Side.EAST if right[k] != (group[k] in flipped) else Side.WEST for k in span}
        depth: dict[int, int] = {}
        for s in (Side.EAST, Side.WEST):
            depth.update(_stack._depths([l.msg for l in bypasses if side[l.msg.key] is s], span))
        for n in members:
            k = legs[n].msg.key
            placed[n] = replace(legs[n], src_side=side[k], dst_side=side[k], depth=depth[k])
    return placed, groups
