"""Shared immutable records for every stage of the DslDiagramGenerator pipeline.

This module holds data only: no parsing, layout or rendering logic. Every record
is a frozen dataclass. Ordered collections are tuples. Lookup tables are
read-only mappings (``types.MappingProxyType``); records holding one are
immutable but not hashable.

Units are CSS px at 1:1. Coordinates are integers, origin top left, y down.
Source positions are 1-based lines and Unicode code-point columns with an
exclusive end, counting a tab as one character.

Model keys (spec section J):

* element key: the element ID string, e.g. ``"results"``;
* frame key: the tree index path, a tuple of ints; the invisible root is ``()``,
  the first root child ``(0,)``, its second child ``(0, 1)``;
* edge key: the relationship ordinal, an int starting at 1.

Pipeline and module ownership (expected signatures; ``...`` marks keyword-only
options a module may add with defaults):

* ``dsl_diagram.language.parse(text: str, source: str) -> Document``
  Raises DiagramError (SYNTAX, ESCAPE). ``Document`` is private to language.py.
* ``dsl_diagram.language.resolve(document, config: ProjectConfig,
  providers: Registry) -> ResolvedDiagram``
  Raises DiagramError (DUPLICATE, KIND, ROLE, UNKNOWN, ENDPOINT, TRANSIT,
  PLACEMENT for statically invalid placements).
* ``dsl_diagram.providers.load_registry(names: Sequence[str], config:
  ProjectConfig, *, option: str = "providers") -> Registry``
  Built-ins ``box``, ``frame``, ``solid``, ``dashed`` plus allowlisted entry
  points registered as ``entry.local``. Raises DiagramError (PROVIDER).
* ``dsl_diagram.layout.layout(diagram: ResolvedDiagram, config: ProjectConfig,
  fonts: Fonts, providers: Registry) -> Scene``
  Measures text (GLYPH), places, routes and validates. ``config`` already
  carries host overrides (see ``ProjectConfig.overrides``). Raises
  DiagramError (GLYPH, PLACEMENT, WIDTH, ROUTE, PLUGIN).
* ``dsl_diagram.svg.render_svg(scene: Scene, config: ProjectConfig, *,
  alt: str, instance: str) -> str``
  Pure serialisation; never moves geometry.
* ``dsl_diagram.render(text, *, source, config, providers, instance, alt,
  width=None, numbered=None) -> RenderResult`` (core, __init__.py) loads the
  project and fonts and chains the stages above.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import IntEnum, StrEnum
from pathlib import Path
from types import MappingProxyType
from typing import Protocol, TypeAlias, runtime_checkable


def _frozen(mapping: Mapping) -> Mapping:
    """Return a read-only copy of ``mapping``."""
    return MappingProxyType(dict(mapping))


def _freeze_fields(record: object, *names: str) -> None:
    for name in names:
        object.__setattr__(record, name, _frozen(getattr(record, name)))


# ---------------------------------------------------------------------------
# Source locations and diagnostics (spec K)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Span:
    """A source range. ``end_column`` is exclusive."""

    source: str
    line: int
    column: int
    end_line: int
    end_column: int

    def __str__(self) -> str:
        return f"{self.source}:{self.line}:{self.column}"

    @property
    def start(self) -> tuple[int, int]:
        return self.line, self.column


class Code(StrEnum):
    """Stable diagnostic codes."""

    SYNTAX = "SYNTAX"
    ESCAPE = "ESCAPE"
    DUPLICATE = "DUPLICATE"
    KIND = "KIND"
    ROLE = "ROLE"
    UNKNOWN = "UNKNOWN"
    ENDPOINT = "ENDPOINT"
    TRANSIT = "TRANSIT"
    PLACEMENT = "PLACEMENT"
    WIDTH = "WIDTH"
    ROUTE = "ROUTE"
    PLUGIN = "PLUGIN"
    GLYPH = "GLYPH"
    CONFIG = "CONFIG"
    PROVIDER = "PROVIDER"
    FONT = "FONT"
    ALT = "ALT"
    OPTIONS = "OPTIONS"
    IO = "IO"

    @property
    def exit_status(self) -> int:
        """CLI exit status: 2 for usage, I/O or configuration, else 1."""
        return 2 if self in _USAGE_CODES else 1


_USAGE_CODES = frozenset(
    {Code.CONFIG, Code.PROVIDER, Code.FONT, Code.ALT, Code.OPTIONS, Code.IO}
)


class Stage(IntEnum):
    """Pipeline stage that produced a diagnostic; errors sort by stage first."""

    HOST = 0  # host options: ALT, OPTIONS, IO
    CONFIG = 1  # TOML project: CONFIG, FONT
    PROVIDER = 2  # registry: PROVIDER
    PARSE = 3  # SYNTAX, ESCAPE
    RESOLVE = 4  # DUPLICATE, KIND, ROLE, UNKNOWN, ENDPOINT, TRANSIT, PLACEMENT
    MEASURE = 5  # GLYPH
    LAYOUT = 6  # PLACEMENT, WIDTH, ROUTE, PLUGIN
    RENDER = 7


@dataclass(frozen=True)
class Related:
    """A secondary location cited by a diagnostic."""

    span: Span
    message: str


@dataclass(frozen=True)
class Diagnostic:
    """A fatal problem. ``span`` is None only for host-only settings, which
    name the ``option`` instead (e.g. ``"--width"``, ``"providers"``)."""

    code: Code
    message: str
    stage: Stage
    span: Span | None = None
    related: tuple[Related, ...] = ()
    fix: str = ""
    option: str | None = None

    @property
    def sort_key(self) -> tuple:
        position = (
            (self.span.source, self.span.line, self.span.column)
            if self.span
            else ("", 0, 0)
        )
        return (self.stage, *position, self.code.value)

    def __str__(self) -> str:
        where = str(self.span) if self.span else (self.option or "")
        head = f"{self.code.value} {where}".rstrip()
        lines = [f"{head}: {self.message}"]
        lines += [f"  related {r.span}: {r.message}" for r in self.related]
        if self.fix:
            lines.append(f"  fix: {self.fix}")
        return "\n".join(lines)


def sort_diagnostics(diagnostics: Sequence[Diagnostic]) -> tuple[Diagnostic, ...]:
    """Order by stage, source position and code (spec K)."""
    return tuple(sorted(diagnostics, key=lambda d: d.sort_key))


class DiagramError(Exception):
    """Raised on any failure. Carries sorted diagnostics and no result.

    Provider exceptions are chained as ``__cause__``.
    """

    def __init__(self, diagnostics: Diagnostic | Sequence[Diagnostic]):
        if isinstance(diagnostics, Diagnostic):
            diagnostics = (diagnostics,)
        self.diagnostics: tuple[Diagnostic, ...] = sort_diagnostics(diagnostics)
        if not self.diagnostics:
            raise ValueError("DiagramError requires at least one diagnostic")
        super().__init__("\n".join(str(d) for d in self.diagnostics))

    @property
    def exit_status(self) -> int:
        return max(d.code.exit_status for d in self.diagnostics)


# ---------------------------------------------------------------------------
# Project configuration (spec G)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Palette:
    """Colours as ``#RRGGBB``. paper behind frames, fill in shapes, ink for
    text, line for strokes and heads."""

    paper: str
    fill: str
    ink: str
    line: str


@dataclass(frozen=True)
class ProjectConfig:
    """A validated TOML project with host overrides applied.

    ``kinds`` maps a DSL alias to a registered provider name, e.g.
    ``{"component": "box", "port": "elbow.transit"}``.
    ``key_spans`` locates each key statement and ``value_spans`` each value,
    by dotted name: ``"width"``, ``"kinds.port"``, ``"light.paper"``.
    ``overrides`` maps an overridden setting (``"width"``, ``"numbered"``,
    ``"wrap_px"``) to the host option that set it (``"--width"``,
    ``":wrap-px:"``); cite the option, not the TOML span, as the origin of an
    overridden value. Overrides apply to one render call only.
    ``host_options`` spells each option the way the calling host does
    (``"wrap_px"``, ``"--wrap-px"``, ``":wrap-px:"``), so advice can name
    the local override; it is empty outside a host.
    Font paths are resolved relative to the project file.
    """

    path: Path
    width: int
    numbered: bool
    font: str
    regular: Path
    bold: Path
    title_px: int
    label_px: int
    wrap_px: int
    kinds: Mapping[str, str]
    light: Palette
    dark: Palette
    key_spans: Mapping[str, Span] = field(default_factory=dict)
    value_spans: Mapping[str, Span] = field(default_factory=dict)
    overrides: Mapping[str, str] = field(default_factory=dict)
    host_options: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _freeze_fields(self, "kinds", "key_spans", "value_spans", "overrides", "host_options")


# ---------------------------------------------------------------------------
# Resolved diagram (spec A, B)
# ---------------------------------------------------------------------------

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


# ---------------------------------------------------------------------------
# Fonts and measured text (spec D)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Glyph:
    """Unhinted horizontal metrics in font units."""

    advance: int
    x_min: int = 0
    x_max: int = 0


@dataclass(frozen=True)
class FontMetrics:
    """One exact face loaded with fontTools. ``glyphs`` maps code points.
    ``y_max`` and ``y_min`` are the face's ink extremes in font units."""

    path: Path
    family: str
    bold: bool
    sha256: str
    units_per_em: int
    ascender: int
    descender: int
    y_max: int
    y_min: int
    glyphs: Mapping[int, Glyph]

    def __post_init__(self) -> None:
        _freeze_fields(self, "glyphs")

    def missing(self, text: str) -> str | None:
        """The first character without a glyph, or None."""
        return next((c for c in text if ord(c) not in self.glyphs), None)

    def width(self, text: str, size_px: int) -> int:
        """Sum advances, scale and round the line up once. No kerning."""
        units = sum(self.glyphs[ord(c)].advance for c in text)
        return -(-units * size_px // self.units_per_em)


@dataclass(frozen=True)
class Fonts:
    regular: FontMetrics
    bold: FontMetrics


@dataclass(frozen=True)
class TextBlock:
    """Measured lines, top to bottom. Titles have one line; labels include
    the ``N. `` prefix when numbered. ``width`` is the widest line plus any
    ink overhang; ``height`` is ``line_height * len(lines)``."""

    lines: tuple[str, ...]
    line_widths: tuple[int, ...]
    width: int
    height: int
    line_height: int
    size_px: int
    bold: bool


# ---------------------------------------------------------------------------
# Geometry and scene primitives
# ---------------------------------------------------------------------------

Point: TypeAlias = tuple[int, int]


class Side(StrEnum):
    NORTH = "north"
    EAST = "east"
    SOUTH = "south"
    WEST = "west"


@dataclass(frozen=True)
class Rect:
    x: int
    y: int
    width: int
    height: int

    @property
    def left(self) -> int:
        return self.x

    @property
    def top(self) -> int:
        return self.y

    @property
    def right(self) -> int:
        return self.x + self.width

    @property
    def bottom(self) -> int:
        return self.y + self.height

    def translate(self, dx: int, dy: int) -> Rect:
        return Rect(self.x + dx, self.y + dy, self.width, self.height)

    def contains(self, other: Rect) -> bool:
        return (
            self.left <= other.left
            and self.top <= other.top
            and other.right <= self.right
            and other.bottom <= self.bottom
        )

    def overlaps(self, other: Rect) -> bool:
        """True when the interiors intersect."""
        return (
            self.left < other.right
            and other.left < self.right
            and self.top < other.bottom
            and other.top < self.bottom
        )


@dataclass(frozen=True)
class Insets:
    top: int = 0
    right: int = 0
    bottom: int = 0
    left: int = 0


class Paint(StrEnum):
    """Palette tokens. Paint never changes geometry."""

    PAPER = "paper"
    FILL = "fill"
    INK = "ink"
    LINE = "line"
    NONE = "none"


class Anchor(StrEnum):
    START = "start"
    MIDDLE = "middle"
    END = "end"


@dataclass(frozen=True)
class DrawRect:
    rect: Rect
    fill: Paint = Paint.FILL
    stroke: Paint = Paint.LINE
    radius: int = 0
    dash: tuple[int, ...] = ()


@dataclass(frozen=True)
class DrawLine:
    """An open polyline (dividers, edge shafts)."""

    points: tuple[Point, ...]
    stroke: Paint = Paint.LINE
    dash: tuple[int, ...] = ()


@dataclass(frozen=True)
class DrawPolygon:
    """A closed filled path (arrowheads)."""

    points: tuple[Point, ...]
    fill: Paint = Paint.LINE


@dataclass(frozen=True)
class DrawText:
    """One measured line. ``y`` is the baseline; ``x`` is the anchor point;
    ``width`` is the measured advance width."""

    x: int
    y: int
    text: str
    width: int
    size_px: int
    bold: bool = False
    anchor: Anchor = Anchor.START
    fill: Paint = Paint.INK


Command: TypeAlias = DrawRect | DrawLine | DrawPolygon | DrawText


@dataclass(frozen=True)
class SceneFrame:
    """A frame's outer rectangle (strokes included) and paint commands in
    absolute coordinates. The root frame is not drawn and not listed."""

    key: FrameKey
    rect: Rect
    commands: tuple[Command, ...]
    span: Span | None = None


@dataclass(frozen=True)
class SceneNode:
    """A leaf's allocated rectangle and paint commands, absolute."""

    id: str
    role: Role
    provider: str
    rect: Rect
    commands: tuple[Command, ...]
    span: Span | None = None


@dataclass(frozen=True)
class SceneEdge:
    """A complete route. ``points`` run from the source attachment to the head
    tip with collinear points merged. ``shaft`` is the drawn polyline, ending
    at the head base. ``head`` is (tip, base corner, base corner). ``label``
    holds one DrawText per line inside ``label_rect``. ``dash`` is empty for a
    solid line."""

    key: EdgeKey
    source: str
    target: str
    points: tuple[Point, ...]
    shaft: tuple[Point, ...]
    head: tuple[Point, Point, Point]
    label: tuple[DrawText, ...]
    label_rect: Rect
    dash: tuple[int, ...] = ()
    via: str | None = None
    span: Span | None = None


@dataclass(frozen=True)
class Scene:
    """Final geometry by model key. Paint order: frames (preorder), nodes
    (declaration order), then edges (ordinal order) over the fills."""

    width: int
    height: int
    frames: tuple[SceneFrame, ...]
    nodes: tuple[SceneNode, ...]
    edges: tuple[SceneEdge, ...]

    def frame(self, key: FrameKey) -> SceneFrame:
        return next(f for f in self.frames if f.key == key)

    def node(self, id: str) -> SceneNode:
        return next(n for n in self.nodes if n.id == id)

    def edge(self, key: EdgeKey) -> SceneEdge:
        return next(e for e in self.edges if e.key == key)


@dataclass(frozen=True)
class RenderResult:
    svg: str
    geometry: Scene
    diagnostics: tuple[Diagnostic, ...] = ()


# ---------------------------------------------------------------------------
# Provider API 1 (spec H, I). Local coordinates: origin at the element's
# top-left outer corner. Offsets along a side run from top or left.
# ---------------------------------------------------------------------------

API_VERSION = 1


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
    padding: Insets = Insets()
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
        _freeze_fields(self, "slots", "labels")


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
        _freeze_fields(self, "providers")


Registry: TypeAlias = Mapping[str, Provider]
"""Registered providers by qualified name: ``box``, ``elbow.transit``."""
