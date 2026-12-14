"""Shared immutable records for every stage of the DslDiagramGenerator pipeline.

This module is the public home of the data model and holds no parsing, layout
or rendering logic. Records are defined by responsibility in private modules
and re-exported here, so ``from dsl_diagram.model import ...`` stays the
import: ``_diagnostics`` (spans, codes, errors), ``_project`` (TOML project),
``_diagram`` (resolved diagram), ``_text_metrics`` (fonts and measured text),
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
    Direction,
    EdgeKey,
    Element,
    Frame,
    FrameKey,
    Message,
    Placement,
    ResolvedDiagram,
    Role,
    Text,
)
from ._project import Palette, ProjectConfig
from ._provider_api import (
    API_VERSION,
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
    SceneNode,
    Side,
)
from ._text_metrics import FontMetrics, Fonts, Glyph, TextBlock

__all__ = [
    # Source locations and diagnostics (spec K)
    "Span", "Code", "Stage", "Related", "Diagnostic", "sort_diagnostics",
    "DiagramError",
    # Project configuration (spec G)
    "Palette", "ProjectConfig",
    # Resolved diagram (spec A, B)
    "FrameKey", "EdgeKey", "Direction", "Role", "Text", "Element", "Frame",
    "Message", "Placement", "ResolvedDiagram",
    # Fonts and measured text (spec D)
    "Glyph", "FontMetrics", "Fonts", "TextBlock",
    # Geometry and scene primitives
    "Point", "Side", "Rect", "Insets", "Paint", "Anchor", "DrawRect",
    "DrawLine", "DrawPolygon", "DrawText", "Command", "SceneFrame", "SceneNode",
    "SceneEdge", "Scene", "RenderResult",
    # Provider API 1 (spec H, I)
    "API_VERSION", "Spacing", "Incident", "MeasureRequest", "Corridor",
    "ExternalLabel", "Measure", "SlotUse", "SlotRequest", "Slot", "SlotPlan",
    "RouteRequest", "PassageCandidate", "Passage", "RouteConflict",
    "RouteResult", "PaintRequest", "Provider", "ProviderDescriptor", "Registry",
]
