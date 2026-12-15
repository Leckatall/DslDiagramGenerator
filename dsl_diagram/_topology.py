"""Row and leg topology for layout (spec C.2, C.3, E).

``plan_topology`` turns a resolved diagram into the facts that measurement
and placement only read: each leaf's path, the rows of root items with their
anchors, and every message leg classified by the arrangement containing both
ends, with its sides and, for a bypass, its row span, interleaving group and
channel depth. Each step takes what it needs as arguments, so the order of
the calculations is explicit. The plan depends only on the diagram and the
bypass groups flipped to their non-preferred side, so every layout retry
replans from the same inputs. Coordinates belong to the later stages.
The records are frozen, but their maps are plain dicts that every later
stage treats as read-only by convention.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, replace
from enum import Enum
from typing import NoReturn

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
ItemKey = str | FrameKey  # an element id or a frame key


def item_key(item: Element | Frame) -> ItemKey:
    return item.id if isinstance(item, Element) else item.key


def slot_leg(slot, element: str, legs) -> PlannedLeg | None:
    """The leg a transit or endpoint slot serves (G10): an ENTRY slot the
    leg ending at ``element``, an EXIT slot the leg leaving it, an END slot
    the message's leg at that endpoint; the leg's side at ``element`` must
    be the slot's side."""
    for leg in legs:
        if leg.message.key != slot.edge or element not in (leg.source, leg.target):
            continue
        if slot.use == "entry" and leg.target != element or slot.use == "exit" and leg.source != element:
            continue
        side = leg.target_side if leg.target == element else leg.source_side
        if side is slot.side:
            return leg
    return None


def fail(code: Code, message: str, span: Span | None, related=(), fix: str = "") -> NoReturn:
    """Raise one layout diagnostic."""
    raise DiagramError(Diagnostic(code, message, Stage.LAYOUT, span, tuple(related), fix))


class LegKind(Enum):
    """How a leg crosses its containing arrangement (spec E)."""

    TRACK = "track"  # horizontal, between adjacent slots of an across arrangement
    LANE = "lane"  # vertical, between adjacent rows of a down arrangement
    BYPASS = "bypass"  # vertical channel outside a down arrangement, past the rows between


@dataclass(frozen=True)
class RowPlan:
    """Root items arranged in rows. An unanchored item starts a row; an
    anchored item starts the row after its anchor's row, or joins the last
    row when its anchor is in the row before."""

    rows: tuple[tuple[int, ...], ...]  # root item indices per row, in declaration order
    row_of: dict[int, int]  # root item index -> row index
    anchors: dict[int, Placement]  # anchored root item index -> its placement


@dataclass(frozen=True, eq=False)
class PlannedLeg:
    """One stop-to-stop leg of a message, classified by the arrangement that
    contains both ends. Legs compare by identity, so later stages key their
    coordinates by leg."""

    message: Message
    source: str
    target: str
    owns_label: bool  # the message's first leg carries its label
    kind: LegKind
    arrangement: FrameKey  # the frame containing both ends
    gap_index: int  # index of the upper or left slot of the crossed gap
    source_side: Side | None  # None only on a bypass before its stack's sides are assigned
    target_side: Side | None
    bypass_rows: tuple[int, int] = (0, 0)  # source and target row indices of a bypass
    channel_depth: int = 0  # bypass channel index outward from the stack


@dataclass(frozen=True)
class Topology:
    elements: dict[str, Element]  # leaf id -> element
    paths: dict[str, LeafPath]  # leaf id -> its path
    row_plan: RowPlan
    legs: tuple[PlannedLeg, ...]  # message order, then stop order
    groups: dict[int, int]  # bypass ordinal -> earliest ordinal of its interleaving group

    def legs_in(self, kind: LegKind, arrangement: FrameKey) -> list[PlannedLeg]:
        return [leg for leg in self.legs if leg.kind is kind and leg.arrangement == arrangement]

    def transit_of(self, leg: PlannedLeg) -> str | None:
        """The leg's transit end, if either end is a transit."""
        return next((e for e in (leg.source, leg.target) if self.elements[e].role is Role.TRANSIT), None)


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
    return Topology(elements, paths, row_plan, tuple(legs), groups)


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
            fail(Code.PLACEMENT, "placement must name leaves", p.span)
        item = paths[p.child][0]
        if item in anchors:  # layout reports a second anchor before the shared rule's issues
            fail(Code.PLACEMENT, f"{p.child!r} already has an anchor", p.span,
                 [Related(anchors[item].span, "first anchor")], "Keep one anchor per root item.")
        issue = placement_issue(children[item], p.child, item, paths[p.anchor][0], anchored=False)
        if issue == "first_leaf":
            fail(Code.PLACEMENT, f"{p.child!r} is not the first leaf of its root item", p.child_span)
        if issue == "earlier":
            fail(Code.PLACEMENT, f"anchor {p.anchor!r} must be in an earlier root item", p.span,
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
            anchor_row = row_of[paths[p.anchor][0]]
            if anchor_row == len(rows) - 1:
                rows.append([i])
            elif anchor_row == len(rows) - 2:
                rows[-1].append(i)
            else:
                fail(Code.PLACEMENT, f"{p.child!r} cannot return to the row after {p.anchor!r}",
                     p.span, fix="Reorder the root items or the anchor.")
        row_of[i] = len(rows) - 1
    return RowPlan(tuple(tuple(row) for row in rows), row_of, anchors)


def classify_leg(diagram: ResolvedDiagram, elements: dict[str, Element], paths: dict[str, LeafPath],
                 row_plan: RowPlan, message: Message, source: str, target: str, owns_label: bool) -> PlannedLeg:
    """Classify one leg by its containing arrangement (E). A bypass's sides
    are left for ``assign_bypass_sides``."""
    p, q = paths[source], paths[target]
    n = 0
    while p[n] == q[n]:
        n += 1
    frame = diagram.frame(p[:n])
    if frame.is_root:
        i, j, across = row_plan.row_of[p[0]], row_plan.row_of[q[0]], False
    else:
        i, j, across = p[n], q[n], frame.direction is Direction.ACROSS
    if abs(i - j) > 1 and not across and _bypassable(message, source, target, frame, p, q, elements, row_plan):
        return PlannedLeg(message, source, target, owns_label, LegKind.BYPASS, frame.key, min(i, j),
                          None, None, (i, j))
    if abs(i - j) != 1:
        fail(Code.ROUTE, f"e{message.key}: no routing rule joins {source!r} and {target!r}",
             message.span, [Related(elements[target].span, "unreachable endpoint")],
             "Make the endpoints adjacent slots or rows.")
    sides = (Side.EAST, Side.WEST) if across else (Side.SOUTH, Side.NORTH)
    source_side, target_side = sides if i < j else sides[::-1]
    return PlannedLeg(message, source, target, owns_label, LegKind.TRACK if across else LegKind.LANE,
                      frame.key, min(i, j), source_side, target_side)


def _bypassable(message: Message, source: str, target: str, frame: Frame, p: LeafPath, q: LeafPath,
                elements: dict[str, Element], row_plan: RowPlan) -> bool:
    """Spec E: an exterior bypass joins two ordinary leaves that are
    direct children of one down arrangement, each alone in its row."""
    n = len(frame.key)
    if len(p) != n + 1 or len(q) != n + 1 or message.via:
        return False
    if any(elements[e].role is Role.TRANSIT for e in (source, target)):
        return False
    rows, row_of = row_plan.rows, row_plan.row_of
    return not frame.is_root or all(len(rows[row_of[x[0]]]) == 1 for x in (p, q))


def assign_bypass_sides(legs: list[PlannedLeg], flipped: frozenset[int]
                        ) -> tuple[list[PlannedLeg], dict[int, int]]:
    """Give each stack's bypasses their sides and channel depths (E): each
    interleaving group starts with its earliest message on the right and
    alternates; a flipped group swaps sides. Returns the legs, in the same
    order, and each bypass's group."""
    stacks: dict[FrameKey, list[int]] = {}  # down arrangement -> indices of its bypass legs
    for n, leg in enumerate(legs):
        if leg.kind is LegKind.BYPASS:
            stacks.setdefault(leg.arrangement, []).append(n)
    placed = list(legs)
    groups: dict[int, int] = {}
    for members in stacks.values():
        bypasses = [legs[n] for n in members]
        rows = {leg.message.key: tuple(sorted(leg.bypass_rows)) for leg in bypasses}
        group, right = _stack.sides([leg.message for leg in bypasses], rows)
        groups.update(group)
        side = {k: Side.EAST if right[k] != (group[k] in flipped) else Side.WEST for k in rows}
        depth: dict[int, int] = {}
        for s in (Side.EAST, Side.WEST):
            depth.update(_stack._depths([leg.message for leg in bypasses if side[leg.message.key] is s], rows))
        for n in members:
            k = legs[n].message.key
            placed[n] = replace(legs[n], source_side=side[k], target_side=side[k], channel_depth=depth[k])
    return placed, groups
