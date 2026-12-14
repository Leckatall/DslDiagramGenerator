"""Provider API 1 (spec H, I). Local coordinates: origin at the element's
top-left outer corner. Offsets along a side run from top or left."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol, TypeAlias, runtime_checkable

from ._diagnostics import Span
from ._diagram import EdgeKey, Role
from ._readonly import freeze_mapping_fields
from ._scene import Command, Insets, Point, Rect, Side
from ._text_metrics import TextBlock

API_VERSION = 1

_NO_PADDING = Insets()  # frozen, so one shared default is safe


@dataclass(frozen=True)
class Spacing:
    """Reference-profile minima (spec F). All lengths include strokes."""

    box_min_width: int = 96
    box_min_height: int = 60
    box_padding: int = 24
    frame_padding: int = 16
    frame_header: int = 40
    frame_title_padding: int = 20
    frame_title_extra: int = 32
    gap: int = 12
    label_gap: int = 16
    stack_gap: int = 32
    stack_gap_slot: int = 16
    lane_text: int = 8
    pocket_end: int = 8
    horizontal_lane: int = 16
    vertical_lane: int = 24
    corner: int = 16
    stroke: int = 2
    head_length: int = 10
    head_width: int = 10


@dataclass(frozen=True)
class Incident:
    """An edge touching an element. An endpoint has ``entry`` (incoming) or
    ``exit`` (outgoing); a transit has both. Sides are on this element."""

    edge: EdgeKey
    entry: Side | None
    exit: Side | None
    label: TextBlock


@dataclass(frozen=True)
class MeasureRequest:
    element: str
    span: Span
    title: TextBlock
    spacing: Spacing
    incidents: tuple[Incident, ...]  # ordinal order


@dataclass(frozen=True)
class Corridor:
    """A named passage through a shape, with an optional first-segment label
    pocket."""

    name: str
    edge: EdgeKey
    rect: Rect
    pocket: Rect | None = None


@dataclass(frozen=True)
class ExternalLabel:
    """Ask the core to reserve ``edge``'s label on ``side`` of its exterior
    approach."""

    edge: EdgeKey
    side: Side


@dataclass(frozen=True)
class Measure:
    min_width: int
    min_height: int
    padding: Insets = _NO_PADDING
    protected: tuple[Rect, ...] = ()
    corridors: tuple[Corridor, ...] = ()
    external_labels: tuple[ExternalLabel, ...] = ()


class SlotUse(StrEnum):
    END = "end"  # terminal slot of an endpoint
    ENTRY = "entry"
    EXIT = "exit"


@dataclass(frozen=True)
class SlotRequest:
    element: str
    span: Span
    measure: Measure
    incidents: tuple[Incident, ...]


@dataclass(frozen=True)
class Slot:
    """Boundary slot: allowed offset range ``low..high`` from top or left."""

    name: str
    edge: EdgeKey
    side: Side
    use: SlotUse
    low: int
    high: int


@dataclass(frozen=True)
class SlotPlan:
    """Ordered slots, separation and shared-axis equalities between slot
    names."""

    slots: tuple[Slot, ...]
    min_separation: int = 16
    equalities: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class RouteRequest:
    """``bounds`` is the allocated local box at (0, 0). ``slots`` maps slot
    name to its resolved offset; ``labels`` maps edge to its reserved label
    rectangle."""

    element: str
    span: Span
    bounds: Rect
    slots: Mapping[str, int]
    labels: Mapping[EdgeKey, Rect]
    forbidden: tuple[Rect, ...] = ()

    def __post_init__(self) -> None:
        freeze_mapping_fields(self, "slots", "labels")


@dataclass(frozen=True)
class PassageCandidate:
    points: tuple[Point, ...]
    label: Rect | None = None


@dataclass(frozen=True)
class Passage:
    """Ordered candidates for one edge's owned passage."""

    edge: EdgeKey
    candidates: tuple[PassageCandidate, ...]


@dataclass(frozen=True)
class RouteConflict:
    """A declared geometric conflict (not an exception)."""

    edges: tuple[EdgeKey, ...]
    reason: str
    side: Side | None = None
    needed_width: int = 0
    needed_height: int = 0


RouteResult: TypeAlias = tuple[Passage, ...] | RouteConflict


@dataclass(frozen=True)
class PaintRequest:
    element: str
    span: Span
    bounds: Rect  # local, at (0, 0)
    title: TextBlock


@runtime_checkable
class Provider(Protocol):
    """API 1 provider. Node, transit and container providers implement the
    four operations. Message providers also expose ``dash: tuple[int, ...]``
    (empty for solid) and may inherit core routing by returning empty
    results. Results must be deterministic."""

    role: Role

    def measure(self, request: MeasureRequest) -> Measure: ...

    def slots(self, request: SlotRequest) -> SlotPlan: ...

    def route(self, request: RouteRequest) -> RouteResult: ...

    def paint(self, request: PaintRequest) -> tuple[Command, ...]: ...


@dataclass(frozen=True)
class ProviderDescriptor:
    """What an entry point in group ``dsl_diagram.providers`` returns."""

    api: int
    providers: Mapping[str, Provider]

    def __post_init__(self) -> None:
        freeze_mapping_fields(self, "providers")


Registry: TypeAlias = Mapping[str, Provider]
"""Registered providers by qualified name: ``box``, ``elbow.transit``."""
