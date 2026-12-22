"""The resolved diagram: elements, frames, messages and placements
(spec A, B, J)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, TypeAlias

from ._diagnostics import Span

if TYPE_CHECKING:
    from ._style import ResolvedStyles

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
class StyleRef:
    """An ``@name`` reference to a project style; ``span`` covers ``@name``."""

    name: str
    span: Span


@dataclass(frozen=True)
class Element:
    """A leaf: an ordinary node or a transit.

    Content by role (C2): a node may carry ``description`` and ``type``, a
    transit ``subtitle``; the others stay None. ``style`` is the item's
    ``@name``."""

    id: str
    kind: str
    provider: str
    role: Role
    title: Text
    parent: FrameKey
    span: Span
    id_span: Span
    kind_span: Span
    description: Text | None = None
    type: Text | None = None
    subtitle: Text | None = None
    style: StyleRef | None = None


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
    style: StyleRef | None = None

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
    style: StyleRef | None = None
    dashed: bool = False
    """Written with ``-->``: the line is drawn dashed whatever its kind and style."""
    result: Text | None = None
    """What the message returns, drawn under its label with an arrow back to the source."""
    headless: bool = False
    """Written with ``-`` or ``--``: the line ends at the target without an arrowhead."""


@dataclass(frozen=True)
class Placement:
    """``child under anchor``."""

    child: str
    anchor: str
    span: Span
    child_span: Span
    anchor_span: Span


@dataclass(frozen=True)
class KeyEntry:
    """One line of the key: the items it stands for and their label, or text
    alone, with no ``kind`` or ``role``: a note in ``label``, or a ``term`` whose
    meaning is ``label``. A message entry matches the arrow as written (``dashed``), whether or not either has
    a head; its sample has one unless ``headless``. ``kind`` is resolved, and
    ``kind_span`` is None when the default ``call`` applies."""

    kind: str  # empty for text
    role: Role | None
    label: Text
    span: Span
    dashed: bool = False
    style: StyleRef | None = None
    kind_span: Span | None = None
    headless: bool = False
    term: Text | None = None


@dataclass(frozen=True)
class KeyGroup:
    """A headed group of the key: ``entries[start:stop]`` under ``heading``,
    flowing ``across`` or one below the other. ``span`` covers its opening
    line."""

    heading: Text
    direction: Direction
    start: int
    stop: int
    span: Span


@dataclass(frozen=True)
class DiagramKey:
    """The diagram's key; ``span`` covers its opening line. ``entries`` has
    every entry in source order and ``groups`` says which stand in a group."""

    entries: tuple[KeyEntry, ...]
    span: Span
    groups: tuple[KeyGroup, ...] = ()


@dataclass(frozen=True)
class ResolvedDiagram:
    """``styles`` is filled by ``language.resolve`` and serves the whole
    render; it is None only in hand-built diagrams, whose consumers call
    ``fallback_styles(diagram, config)``. ``title`` is the diagram's own
    title and ``key`` its key, if it has them."""

    source: str
    root: Frame
    elements: tuple[Element, ...]  # declaration order
    messages: tuple[Message, ...]  # ordinal order
    placements: tuple[Placement, ...]  # statement order
    styles: ResolvedStyles | None = None
    title: Text | None = None
    key: DiagramKey | None = None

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
