"""Source spans that explain a measured extent, for width diagnostics.

Each sized thing carries the ``Related`` spans that set it: the title, label
or channel that made a box, gap or arrangement as wide as it is. ``union``
and ``bounds`` also serve other hashable tags, such as root item indices.
"""

from __future__ import annotations

from collections.abc import Hashable, Iterable
from typing import TypeVar

from .model import Related

Tag = TypeVar("Tag", bound=Hashable)
Causes = tuple[Related, ...]
Reach = tuple[int, int, Causes]  # left, right and the causes of that horizontal extent


def union(*groups: Iterable[Tag]) -> tuple[Tag, ...]:
    """The tags of every group, once each, in first-seen order."""
    return tuple(dict.fromkeys(r for g in groups for r in g))


def cite(source, why: str) -> Causes:
    """``source``'s span as a cause."""
    return (Related(source.span, why),)


def bounds(items: Iterable[tuple[int, int, tuple[Tag, ...]]]
           ) -> tuple[int, int, tuple[Tag, ...], tuple[Tag, ...]]:
    """Horizontal reach of ``(left, right, tags)`` items, with the tags of
    the items that set each end."""
    items = list(items)
    lo = min(a for a, _, _ in items)
    hi = max(b for _, b, _ in items)
    return (lo, hi, union(*(c for a, _, c in items if a == lo)),
            union(*(c for _, b, c in items if b == hi)))
