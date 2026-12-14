"""The resolved diagram: elements, frames, messages and placements
(spec A, B, J)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TypeAlias

from ._diagnostics import Span


FrameKey: TypeAlias = tuple[int, ...]
EdgeKey: TypeAlias = int


class Direction(StrEnum):
    DOWN = "down"
    ACROSS = "across"


class Role(StrEnum):
    """Provider roles. Node and transit providers make leaves, container
    providers make frames, message providers make edges."""

    NODE = "node"
    TRANSIT = "transit"
    CONTAINER = "container"
    MESSAGE = "message"


@dataclass(frozen=True)
class Text:
    """A decoded string literal. ``display`` collapses runs of ASCII spaces
    and trims them; ``raw`` is the decoded original; ``span`` covers the
    quoted token."""

    raw: str
    display: str
    span: Span


@dataclass(frozen=True)
class Element:
    """A leaf: an ordinary node or a transit."""

    id: str
    kind: str
    provider: str
    role: Role
    title: Text
    parent: FrameKey
    span: Span
    id_span: Span
    kind_span: Span


@dataclass(frozen=True)
class Frame:
    """A container. The invisible root has key ``()`` and no kind, title or
    span. ``children`` are in declaration order."""

    key: FrameKey
    direction: Direction
    children: tuple[Element | Frame, ...]
    kind: str | None = None
    provider: str | None = None
    title: Text | None = None
    span: Span | None = None
    kind_span: Span | None = None

    @property
    def is_root(self) -> bool:
        return self.key == ()


@dataclass(frozen=True)
class Message:
    """One relationship. ``key`` is its ordinal from statement order.
    ``kind_span`` is None when the default ``call`` applies."""

    key: EdgeKey
    source: str
    target: str
    label: Text
    kind: str
    provider: str
    span: Span
    source_span: Span
    target_span: Span
    kind_span: Span | None = None
    via: str | None = None
    via_span: Span | None = None


@dataclass(frozen=True)
class Placement:
    """``child under anchor``."""

    child: str
    anchor: str
    span: Span
    child_span: Span
    anchor_span: Span


@dataclass(frozen=True)
class ResolvedDiagram:
    source: str
    root: Frame
    elements: tuple[Element, ...]  # declaration order
    messages: tuple[Message, ...]  # ordinal order
    placements: tuple[Placement, ...]  # statement order

    def element(self, id: str) -> Element:
        for element in self.elements:
            if element.id == id:
                return element
        raise KeyError(id)

    def frames(self) -> tuple[Frame, ...]:
        """All frames including the root, in preorder."""
        found: list[Frame] = []

        def visit(frame: Frame) -> None:
            found.append(frame)
            for child in frame.children:
                if isinstance(child, Frame):
                    visit(child)

        visit(self.root)
        return tuple(found)

    def frame(self, key: FrameKey) -> Frame:
        frame = self.root
        for index in key:
            child = frame.children[index]
            if not isinstance(child, Frame):
                raise KeyError(key)
            frame = child
        return frame
