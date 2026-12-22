"""Style model: property table, validated theme blocks and resolved styles
(C1, C6 schema half; G01).

Every style property is listed once in ``PROPERTIES`` with its domain, the
roles it applies to and whether it is geometric (fixed before layout, shared
by both modes) or paint-only (may differ by mode, never changes geometry).
The project loader validates TOML tables into ``Theme`` blocks against that
table; ``_style_resolution`` turns a theme into frozen ``ResolvedStyles``.
Consumers read resolved styles, never the ``Theme``.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from enum import StrEnum
from pathlib import Path
from types import MappingProxyType

from ._diagnostics import Span
from ._diagram import EdgeKey, FrameKey, Role
from ._readonly import freeze_mapping_fields


class TextRole(StrEnum):
    """The part a run of text plays. Nodes: title, description, type.
    Transits: title, subtitle. Containers: heading. Messages: label,
    result."""

    TITLE = "title"
    HEADING = "heading"
    DESCRIPTION = "description"
    TYPE = "type"
    SUBTITLE = "subtitle"
    LABEL = "label"
    RESULT = "result"


class HeadStyle(StrEnum):
    FILLED = "filled"
    HOLLOW = "hollow"


class ColourMode(StrEnum):
    AUTO = "auto"
    LIGHT = "light"
    DARK = "dark"


class FontDelivery(StrEnum):
    """How a host delivers registered faces (semantics in G05)."""

    NAME = "name"
    LINK = "link"
    EMBED = "embed"


class ContrastCheck(StrEnum):
    """Contrast policy (D15; checks in G15)."""

    WARN = "warn"
    ERROR = "error"
    OFF = "off"


MODES = (ColourMode.LIGHT, ColourMode.DARK)
"""The concrete modes every colour resolves in."""

TEXT_ROLES: Mapping[Role, tuple[TextRole, ...]] = MappingProxyType({
    Role.NODE: (TextRole.TITLE, TextRole.DESCRIPTION, TextRole.TYPE),
    Role.TRANSIT: (TextRole.TITLE, TextRole.SUBTITLE),
    Role.CONTAINER: (TextRole.HEADING,),
    Role.MESSAGE: (TextRole.LABEL, TextRole.RESULT),
})
"""Text roles by item role, in the order ``ShapeStyle.texts`` keeps them."""

DEFAULT_CONTENT_WRAP_PX = 150
"""Fallback wrap target for description, type and subtitle (G04)."""

DEFAULT_TURN_RADIUS = 6
"""Fallback radius of a message's turns; each turn may shrink to fit."""

DEFAULT_FONT = "default"
"""Key of the family built from the top-level ``font``/``regular``/``bold``."""

SOLID: tuple[int, ...] = ()
DASHED: tuple[int, ...] = (7, 4)
PALETTE_TOKENS = ("paper", "fill", "ink", "line")
CANVAS_TOKEN = "canvas"
NONE = "none"


# ---------------------------------------------------------------------------
# Resolved values (the Python contract)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ModeColour:
    """One colour per mode: ``#rrggbb``, ``#rrggbbaa`` (case as written) or
    ``none``. Palette and ``canvas`` tokens are already resolved."""

    light: str
    dark: str

    def mode(self, mode: ColourMode) -> str:
        return self.dark if mode is ColourMode.DARK else self.light


@dataclass(frozen=True)
class TextStyle:
    """``font`` is a key of ``ProjectConfig.fonts``; ``weight`` is 400 or 700."""

    font: str
    size_px: int
    weight: int
    colour: ModeColour


def _freeze_sources(record: object) -> None:
    freeze_mapping_fields(record, "sources")


@dataclass(frozen=True)
class ShapeStyle:
    """Resolved look of a node, transit or container.

    ``sources`` maps each property a style layer set to the TOML value span
    of the winning setting; a key absent from it holds its fallback value.
    For a colour whose dark winner differs from its light winner, the dark
    winner is under ``"dark.<key>"``. A colour set for one mode only is under
    ``"light.<key>"`` or ``"dark.<key>"`` alone. ``sources`` is ignored by
    equality and hashing, so equal looks deduplicate by value."""

    fill: ModeColour
    stroke: ModeColour
    header_fill: ModeColour
    divider: ModeColour
    stroke_width: int
    radius: int
    dash: tuple[int, ...]
    content_wrap_px: int | None  # None for containers
    texts: tuple[tuple[TextRole, TextStyle], ...]
    sources: Mapping[str, Span] = field(default_factory=dict, compare=False, hash=False)

    def __post_init__(self) -> None:
        _freeze_sources(self)

    def text(self, role: TextRole) -> TextStyle:
        for found, style in self.texts:
            if found is role:
                return style
        raise KeyError(role)


@dataclass(frozen=True)
class EdgeStyle:
    """Resolved look of a relationship; ``sources`` as on ``ShapeStyle``.
    ``turn_radius`` is the largest radius a turn is drawn with; 0 draws
    square corners. ``result`` is None for a message without a result."""

    stroke: ModeColour
    head: ModeColour
    label_backing: ModeColour
    stroke_width: int
    dash: tuple[int, ...]
    head_size: int
    head_style: HeadStyle
    label_padding: int
    label: TextStyle
    turn_radius: int = DEFAULT_TURN_RADIUS
    sources: Mapping[str, Span] = field(default_factory=dict, compare=False, hash=False)
    result: TextStyle | None = None

    def __post_init__(self) -> None:
        _freeze_sources(self)

    def with_head_from(self, other: EdgeStyle) -> EdgeStyle:
        """This look, citing the settings that gave ``other``, an equal one,
        its head: a line without a head does not use its own."""
        def head(name: str) -> bool:
            return name.rpartition(".")[2] == "head"

        return replace(self, sources={
            **{name: span for name, span in self.sources.items() if not head(name)},
            **{name: span for name, span in other.sources.items() if head(name)}})


@dataclass(frozen=True)
class CanvasStyle:
    """``surface`` is the opaque colour assumed behind the figure, for contrast
    checks and the ``canvas`` token."""

    background: ModeColour
    surface: ModeColour
    sources: Mapping[str, Span] = field(default_factory=dict, compare=False, hash=False)

    def __post_init__(self) -> None:
        _freeze_sources(self)


@dataclass(frozen=True)
class ResolvedStyles:
    """Every item's resolved look, for one render: non-root frames by key,
    elements by ID and messages by ordinal. ``title`` is the diagram title's
    look, a shape with nothing but one TITLE text, and ``key`` the look of the
    key's own text and rule, with one LABEL text; None without them.
    ``key_samples`` has an item per key entry: the look of its sample when no
    item of the diagram has its kind and style, else None."""

    canvas: CanvasStyle
    frames: Mapping[FrameKey, ShapeStyle]
    elements: Mapping[str, ShapeStyle]
    messages: Mapping[EdgeKey, EdgeStyle]
    title: ShapeStyle | None = None
    key: ShapeStyle | None = None
    key_samples: tuple[ShapeStyle | EdgeStyle | None, ...] = ()

    def __post_init__(self) -> None:
        freeze_mapping_fields(self, "frames", "elements", "messages")


# ---------------------------------------------------------------------------
# Fonts (C6 schema half)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FontFamily:
    """A registered family: exactly a regular (400) and a bold (700) face.
    Paths are resolved relative to the project file."""

    key: str
    family: str
    regular: Path
    bold: Path
    license: Path | None = None


# ---------------------------------------------------------------------------
# Property table
# ---------------------------------------------------------------------------


class Domain(StrEnum):
    COLOUR = "colour"
    INT = "int"
    EVEN = "even int"
    DASH = "dash"
    HEAD_STYLE = "head style"
    FONT = "font key"
    WEIGHT = "weight"


SHAPES = frozenset({Role.NODE, Role.TRANSIT, Role.CONTAINER})
LEAVES = frozenset({Role.NODE, Role.TRANSIT})
MESSAGES = frozenset({Role.MESSAGE})


@dataclass(frozen=True)
class Property:
    """One style key. ``low``/``high`` bound integers; ``message_low``
    overrides ``low`` on messages (``stroke_width``). ``text_role`` is set
    for the per-role text keys ``<role>_colour|font|size|weight``."""

    key: str
    domain: Domain
    roles: frozenset[Role]
    geometric: bool
    low: int = 0
    high: int = 0
    message_low: int | None = None
    text_role: TextRole | None = None

    def bounds(self, role: Role | None) -> tuple[int, int]:
        if role is Role.MESSAGE and self.message_low is not None:
            return self.message_low, self.high
        return self.low, self.high


def _properties() -> Mapping[str, Property]:
    table = [
        Property("fill", Domain.COLOUR, SHAPES, False),
        Property("stroke", Domain.COLOUR, SHAPES | MESSAGES, False),
        Property("stroke_width", Domain.INT, SHAPES | MESSAGES, True, 0, 8, message_low=1),
        Property("radius", Domain.INT, SHAPES, True, 0, 32),
        Property("dash", Domain.DASH, SHAPES | MESSAGES, False),
        Property("header_fill", Domain.COLOUR, SHAPES, False),
        Property("divider", Domain.COLOUR, SHAPES, False),
        Property("content_wrap_px", Domain.INT, LEAVES, True, 40, 1000),
        Property("head", Domain.COLOUR, MESSAGES, False),
        Property("head_size", Domain.EVEN, MESSAGES, True, 6, 24),
        Property("head_style", Domain.HEAD_STYLE, MESSAGES, False),
        Property("label_padding", Domain.INT, MESSAGES, True, 0, 8),
        Property("label_backing", Domain.COLOUR, MESSAGES, False),
        Property("turn_radius", Domain.INT, MESSAGES, True, 0, 32),
    ]
    for text_role in TextRole:
        roles = frozenset(r for r, found in TEXT_ROLES.items() if text_role in found)
        for suffix, domain, geometric, low, high in (
            ("colour", Domain.COLOUR, False, 0, 0),
            ("font", Domain.FONT, True, 0, 0),
            ("size", Domain.INT, True, 8, 72),
            ("weight", Domain.WEIGHT, True, 0, 0),
        ):
            table.append(Property(f"{text_role.value}_{suffix}", domain, roles,
                                  geometric, low, high, text_role=text_role))
    return MappingProxyType({p.key: p for p in table})


PROPERTIES: Mapping[str, Property] = _properties()
"""Every style key: domain, roles, geometric or paint, bounds."""

CANVAS_KEYS = ("background", "surface")
"""Keys of the ``[canvas]`` block; colours, paint-only."""

TITLE_PROPERTIES: Mapping[str, Property] = MappingProxyType({p.key: p for p in (
    Property("size", Domain.INT, frozenset(), True, 8, 72),
    Property("colour", Domain.COLOUR, frozenset(), False),
    Property("font", Domain.FONT, frozenset(), True),
)})
"""Keys of the ``[title]`` block. They style the diagram's title, not an
item, so no role takes them and they are not style keys."""

TITLE_KEYS = tuple(TITLE_PROPERTIES)
TITLE_STEP_PX = 4
"""How much larger than ``title_px`` an unsized diagram title is."""


def keys_for(role: Role) -> frozenset[str]:
    """Style keys that apply to ``role``."""
    return frozenset(k for k, p in PROPERTIES.items() if role in p.roles)


# ---------------------------------------------------------------------------
# Value validation
# ---------------------------------------------------------------------------

_HEX = re.compile(r"#(?:[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})\Z")


class StyleValueError(ValueError):
    """A malformed style value: ``message`` and ``fix`` for a diagnostic."""

    def __init__(self, message: str, fix: str):
        super().__init__(message)
        self.message, self.fix = message, fix


def is_transparent(colour: str) -> bool:
    """True for ``none`` or a ``#rrggbbaa`` with alpha below ff."""
    if colour == NONE:
        return True
    return len(colour) == 9 and colour[7:].lower() != "ff"


def parse_colour(name: str, value: object, *, allow_canvas: bool = True) -> str:
    """Validate a colour as written: hex, ``none`` or a token."""
    tokens = PALETTE_TOKENS + ((CANVAS_TOKEN,) if allow_canvas else ())
    if isinstance(value, str) and (_HEX.match(value) or value == NONE or value in tokens):
        return value
    listed = ", ".join(f'"{t}"' for t in tokens)
    raise StyleValueError(
        f"'{name}' must be #RRGGBB, #RRGGBBAA, \"none\" or a palette token, got {value!r}.",
        f"Write a hexadecimal colour or one of {listed}.")


def parse_dash(name: str, value: object) -> tuple[int, ...]:
    if value == "solid":
        return SOLID
    if value == "dashed":
        return DASHED
    if (isinstance(value, list) and 2 <= len(value) <= 8
            and all(type(v) is int and 1 <= v <= 64 for v in value)):
        return tuple(value)
    raise StyleValueError(
        f"'{name}' must be \"solid\", \"dashed\" or a list of 2-8 integers 1-64, "
        f"got {value!r}.",
        'Write dash = "solid", dash = "dashed" or dash = [6, 3].')


def parse_value(prop: Property, name: str, value: object,
                role: Role | None = None) -> object:
    """Validate one property value. ``role`` narrows role-dependent bounds
    when the block's role is known. Raises ``StyleValueError``."""
    domain = prop.domain
    if domain is Domain.COLOUR:
        return parse_colour(name, value)
    if domain is Domain.DASH:
        return parse_dash(name, value)
    if domain is Domain.HEAD_STYLE:
        if value in (HeadStyle.FILLED.value, HeadStyle.HOLLOW.value):
            return HeadStyle(value)
        raise StyleValueError(f"'{name}' must be \"filled\" or \"hollow\", got {value!r}.",
                              'Write head_style = "filled" or "hollow".')
    if domain is Domain.FONT:
        if isinstance(value, str) and value.strip():
            return value
        raise StyleValueError(f"'{name}' must name a registered font key, got {value!r}.",
                              'Write "default" or a key from [fonts].')
    if domain is Domain.WEIGHT:
        if type(value) is int and value in (400, 700):
            return value
        raise StyleValueError(f"'{name}' must be 400 or 700, got {value!r}.",
                              "Use 400 (regular) or 700 (bold).")
    low, high = prop.bounds(role)
    if prop.message_low is not None and role is None:
        span = (f"an integer {prop.message_low}-{high} for messages and "
                f"{low}-{high} for shapes")
    else:
        span = f"an integer {low}-{high}"
    even = domain is Domain.EVEN
    if (type(value) is int and low <= value <= high
            and (not even or value % 2 == 0)):
        return value
    what = f"an even integer {low}-{high}" if even else span
    raise StyleValueError(f"'{name}' must be {what}, got {value!r}.",
                          f"Set {prop.key} within the allowed range.")


# ---------------------------------------------------------------------------
# Validated theme (what the loader builds; read only by resolution)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class StyleBlock:
    """One validated table: shared values plus colour overrides per mode.
    ``table`` is its dotted TOML name, used to locate spans."""

    table: str
    values: Mapping[str, object] = field(default_factory=dict)
    light: Mapping[str, object] = field(default_factory=dict)
    dark: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        freeze_mapping_fields(self, "values", "light", "dark")

    def mode(self, mode: ColourMode) -> Mapping[str, object]:
        return self.dark if mode is ColourMode.DARK else self.light

    def keys(self) -> frozenset[str]:
        return frozenset(self.values) | frozenset(self.light) | frozenset(self.dark)


@dataclass(frozen=True)
class StyleRule:
    """A ``kind_styles`` or ``styles`` entry: the item's own block, and the
    defaults it gives the contents of a container that uses it."""

    own: StyleBlock
    descendants: StyleBlock | None = None
    by_role: Mapping[Role, StyleBlock] = field(default_factory=dict)

    def __post_init__(self) -> None:
        freeze_mapping_fields(self, "by_role")

    @property
    def has_descendants(self) -> bool:
        return self.descendants is not None or bool(self.by_role)


@dataclass(frozen=True)
class Theme:
    """The validated optional style tables of a project."""

    canvas: StyleBlock | None = None
    roles: Mapping[Role, StyleBlock] = field(default_factory=dict)
    kinds: Mapping[str, StyleRule] = field(default_factory=dict)
    styles: Mapping[str, StyleRule] = field(default_factory=dict)
    title: StyleBlock | None = None

    def __post_init__(self) -> None:
        freeze_mapping_fields(self, "roles", "kinds", "styles")
