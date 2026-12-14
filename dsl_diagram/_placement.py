"""The static rule for ``child under anchor`` placements.

Resolution applies it to the root frame it builds; layout applies it
defensively to resolved diagrams built directly. Each caller reports the issue
with its own diagnostic.
"""

from __future__ import annotations

from typing import Literal, TypeAlias

from .model import Element, Frame

PlacementIssue: TypeAlias = Literal["first_leaf", "earlier", "anchored"]
"""The rule a placement breaks. These spellings are stable."""


def placement_issue(item: Element | Frame, child: str, item_index: int,
                    anchor_index: int, *, anchored: bool) -> PlacementIssue | None:
    """Name the first placement rule broken, or None when the placement holds.

    ``item`` is the child's root item, at ``item_index`` among the root's
    children; ``anchor_index`` is the root item holding the anchor;
    ``anchored`` says the child's root item already has an anchor. Rules, in
    order:

    * ``"first_leaf"``: ``child`` is not the ID of ``item``'s first leaf;
    * ``"earlier"``: the anchor is not in an earlier root item;
    * ``"anchored"``: the root item already has an anchor.
    """
    leaf = item
    while isinstance(leaf, Frame):
        leaf = leaf.children[0]
    if leaf.id != child:
        return "first_leaf"
    if anchor_index >= item_index:
        return "earlier"
    if anchored:
        return "anchored"
    return None
