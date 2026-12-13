"""Interval ordering for exterior bypasses in one vertical stack (spec E).

``layout`` classifies a message between nonadjacent siblings of one ``down``
arrangement as a bypass and asks these helpers for its lane and attachment
order. Each bypass projects onto its closed interval of row indices.
Contained intervals go inside containing ones; equal spans put the earlier
message outside; disjoint intervals share a lane; interleaving intervals on
one side are rejected.
"""

from __future__ import annotations

from .model import Code, Diagnostic, DiagramError, Message, Related, Spacing, Stage

S = Spacing()
ATTACH_STEP = 24  # between horizontal attachments on one side


def _route_error(primary: Message, others: list[Message], message: str, fix: str) -> DiagramError:
    related = tuple(Related(o.span, f"e{o.key} here") for o in others)
    return DiagramError(Diagnostic(Code.ROUTE, message, Stage.LAYOUT, primary.span, related, fix))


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


def attachments(ends: list[tuple[int, int, bool, bool, int]]) -> tuple[dict[int, int], int | None]:
    """Offsets from the top of one box side for its bypass ends.

    Each end is ``(edge, depth, upper, labelled, label_height)``: ``upper``
    when the other end lies below, ``labelled`` when this box is the source.
    Lower ends (inner first) sit above upper ends (outer first), so no lead
    crosses the nearer turn. A labelled lead reserves its label above it.
    Returns the offsets and the lowest one, or None without ends."""
    offsets: dict[int, int] = {}
    previous = None
    order = sorted(ends, key=lambda e: (1, -e[1], e[0]) if e[2] else (0, e[1], e[0]))
    for edge, _depth, _upper, labelled, height in order:
        need = height + 2 * S.lane_text if labelled else 0
        if previous is None:
            offset = max(S.corner, need - S.lane_text if labelled else 0)
        else:
            offset = previous + max(ATTACH_STEP, need)
        offsets[edge] = offset
        previous = offset
    return offsets, previous
