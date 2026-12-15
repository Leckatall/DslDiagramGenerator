"""Side and interval ordering for exterior bypasses in one vertical stack
(spec E).

``layout`` classifies a message between nonadjacent siblings of one ``down``
arrangement as a bypass and asks these helpers for its side, lane and
attachment order. Each bypass projects onto its closed interval of row
indices. Bypasses whose endpoints strictly alternate would cross on one
side, so they take opposite sides: each connected group of them is
two-coloured in message order with its earliest message on the right, and
an odd cycle is rejected. On each side, contained intervals go inside
containing ones; equal spans put the earlier message outside; disjoint
intervals share a lane.
"""

from __future__ import annotations

from .model import Code, Diagnostic, DiagramError, Message, Related, Spacing, Stage

S = Spacing()
ATTACH_STEP = 24  # between horizontal attachments on one side


def _route_error(primary: Message, others: list[Message], message: str, fix: str) -> DiagramError:
    related = tuple(Related(o.span, f"e{o.key} here") for o in others)
    return DiagramError(Diagnostic(Code.ROUTE, message, Stage.LAYOUT, primary.span, related, fix))


def _interleave(a: tuple[int, int], b: tuple[int, int]) -> bool:
    (a0, a1), (b0, b1) = a, b
    return a0 < b0 < a1 < b1 or b0 < a0 < b1 < a1


def sides(bypasses: list[Message], span: dict[int, tuple[int, int]]) -> tuple[dict[int, int], dict[int, bool]]:
    """Each bypass's group, named by its earliest ordinal, and whether it
    takes the preferred right side before any group is flipped.

    Interleaving bypasses are linked; each connected group is two-coloured
    breadth first in message order from its earliest message, which goes
    right. An isolated bypass is its own group and goes right. Raises
    ``ROUTE`` citing the cycle when a group cannot use two sides."""
    order = sorted(bypasses, key=lambda m: m.key)
    links = {m.key: [o.key for o in order if o is not m and _interleave(span[m.key], span[o.key])] for m in order}
    group: dict[int, int] = {}
    right: dict[int, bool] = {}
    parent: dict[int, int | None] = {}
    for start in order:
        if start.key in group:
            continue
        group[start.key], right[start.key], parent[start.key] = start.key, True, None
        queue = [start.key]
        for k in queue:
            for o in links[k]:
                if o not in group:
                    group[o], right[o], parent[o] = start.key, not right[k], k
                    queue.append(o)
                elif right[o] == right[k]:
                    raise _odd_cycle({m.key: m for m in order}, parent, k, o)
    return group, right


def _odd_cycle(msgs: dict[int, Message], parent: dict[int, int | None], a: int, b: int) -> DiagramError:
    """``a`` and ``b`` interleave but got the same side: their tree paths and
    the link between them form an odd cycle."""
    def up(k: int | None) -> list[int]:
        path = []
        while k is not None:
            path.append(k)
            k = parent[k]
        return path

    pa, pb = up(a), up(b)
    while len(pa) > 1 and len(pb) > 1 and pa[-2] == pb[-2]:
        pa.pop()
        pb.pop()
    cycle = sorted(pa + pb[:-1])
    *others, last = (msgs[k] for k in cycle)
    names = ", ".join(f"e{k}" for k in cycle)
    return _route_error(
        last, others,
        f"e{last.key} closes an odd cycle of interleaving bypasses ({names}) in the stack; "
        "each pair must take opposite sides, but a stack has only two",
        f"Reorder the declarations so e{last.key} contains, sits inside or is adjacent to the other bypasses, "
        "or route it through another node.",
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


def attachments(ends: list[tuple[int, int, bool, bool, int]], spacing: Spacing = S,
                gaps: dict[int, int] | None = None) -> tuple[dict[int, int], int | None]:
    """Offsets from the top of one box side for its bypass ends.

    Each end is ``(edge, depth, upper, labelled, label_height)``: ``upper``
    when the other end lies below, ``labelled`` when this box is the source.
    Lower ends (inner first) sit above upper ends (outer first), so no lead
    crosses the nearer turn. A labelled lead reserves its label above it.
    ``spacing`` is the diagram-wide stage spacing (``_strokes.stage_spacing``)
    and ``gaps`` each edge's line-to-label distance (``_strokes.label_gap``),
    both defaulting to the reference profile.
    Returns the offsets and the lowest one, or None without ends."""
    offsets: dict[int, int] = {}
    previous = None
    order = sorted(ends, key=lambda e: (1, -e[1], e[0]) if e[2] else (0, e[1], e[0]))
    step = max(ATTACH_STEP, spacing.vertical_lane)  # pitch(24, ...) like a lane
    for edge, _depth, _upper, labelled, height in order:
        gap = (gaps or {}).get(edge, spacing.lane_text)
        need = height + 2 * gap if labelled else 0
        if previous is None:
            offset = max(spacing.corner, need - gap if labelled else 0)
        else:
            offset = previous + max(step, need)
        offsets[edge] = offset
        previous = offset
    return offsets, previous
