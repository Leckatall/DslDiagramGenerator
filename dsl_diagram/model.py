"""Shared immutable records for every stage of the DslDiagramGenerator pipeline.

This module is the public home of the data model and holds no parsing, layout
or rendering logic. Records are defined by responsibility in private modules
and re-exported here, so ``from dsl_diagram.model import ...`` stays the
import: ``_diagnostics`` (spans, codes, errors), ``_project`` (TOML project),
``_diagram`` (resolved diagram), ``_style`` (C1 style records), ``_text_metrics`` (fonts and measured text),
``_scene`` (geometry, paint and scene) and ``_provider_api`` (provider API 1).

Every record is a frozen dataclass. Ordered collections are tuples. Lookup
tables are read-only mappings (``types.MappingProxyType``); records holding one
are immutable but not hashable.

Units are CSS px at 1:1. Coordinates are integers, origin top left, y down.
Source positions are 1-based lines and Unicode code-point columns with an
exclusive end, counting a tab as one character.

Model keys (spec section J):

* element key: the element ID string, e.g. ``"results"``;
* frame key: the tree index path, a tuple of ints; the invisible root is ``()``,
  the first root child ``(0,)``, its second child ``(0, 1)``;
* edge key: the relationship ordinal, an int starting at 1.

``dsl_diagram.render`` and ``dsl_diagram._pipeline`` (``__init__.py``) show
which stage produces and consumes each record.
"""

from __future__ import annotations

from ._diagnostics import (
    Code,
    Diagnostic,
    DiagramError,
    Related,
    Span,
    Stage,
    sort_diagnostics,
)
from ._diagram import (
    DiagramKey,
    Direction,
    EdgeKey,
    Element,
    Frame,
    FrameKey,
    KeyEntry,
    KeyGroup,
    Message,
    Placement,
    ResolvedDiagram,
    Role,
    StyleRef,
    Text,
)
from ._project import Palette, ProjectConfig
from ._style import (
    CanvasStyle,
    ColourMode,
    ContrastCheck,
    EdgeStyle,
    FontDelivery,
    FontFamily,
    HeadStyle,
    ModeColour,
    ResolvedStyles,
    ShapeStyle,
    TextRole,
    TextStyle,
)
from ._provider_api import (
    API_VERSION,
    CAPABILITIES,
    NO_CONTENT,
    Content,
    Corridor,
    ExternalLabel,
    Incident,
    Measure,
    MeasureRequest,
    PaintRequest,
    Passage,
    PassageCandidate,
    Provider,
    ProviderDescriptor,
    Registry,
    RouteConflict,
    RouteRequest,
    RouteResult,
    Slot,
    SlotPlan,
    SlotRequest,
    SlotUse,
    Spacing,
)
from ._scene import (
    Anchor,
    Command,
    DrawLine,
    DrawPolygon,
    DrawRect,
    DrawText,
    Insets,
    Paint,
    Point,
    Rect,
    RenderResult,
    Scene,
    SceneEdge,
    SceneFrame,
    SceneKey,
    SceneKeyEntry,
    SceneKeyGroup,
    SceneKeyLine,
    SceneNode,
    SceneTitle,
    Side,
)
from ._text_metrics import FontMetrics, Fonts, Glyph, TextBlock

__all__ = [
    "API_VERSION",
    "CAPABILITIES",
    "NO_CONTENT",
    "Anchor",
    "Code",
    "Command",
    "Content",
    "Corridor",
    "Diagnostic",
    "DiagramError",
    "DiagramKey",
    "Direction",
    "DrawLine",
    "DrawPolygon",
    "DrawRect",
    "DrawText",
    "EdgeKey",
    "Element",
    "ExternalLabel",
    "FontMetrics",
    "Fonts",
    "Frame",
    "FrameKey",
    "Glyph",
    "Incident",
    "Insets",
    "KeyEntry",
    "KeyGroup",
    "Measure",
    "MeasureRequest",
    "Message",
    "Paint",
    "PaintRequest",
    "Palette",
    "Passage",
    "PassageCandidate",
    "Placement",
    "Point",
    "ProjectConfig",
    "Provider",
    "ProviderDescriptor",
    "Rect",
    "Registry",
    "Related",
    "RenderResult",
    "ResolvedDiagram",
    "Role",
    "RouteConflict",
    "RouteRequest",
    "RouteResult",
    "Scene",
    "SceneEdge",
    "SceneFrame",
    "SceneKey",
    "SceneKeyEntry",
    "SceneKeyGroup",
    "SceneKeyLine",
    "SceneNode",
    "SceneTitle",
    "Side",
    "Slot",
    "SlotPlan",
    "SlotRequest",
    "SlotUse",
    "Spacing",
    "Span",
    "Stage",
    "Text",
    "TextBlock",
    "sort_diagnostics",
    "CanvasStyle",
    "ColourMode",
    "ContrastCheck",
    "EdgeStyle",
    "FontDelivery",
    "FontFamily",
    "HeadStyle",
    "ModeColour",
    "ResolvedStyles",
    "ShapeStyle",
    "StyleRef",
    "TextRole",
    "TextStyle",
]
