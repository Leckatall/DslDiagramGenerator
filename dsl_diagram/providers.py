"""Built-in providers, the installed-provider registry and result checks
(spec H).

This module is the public face of three private parts: the built-ins
(``_provider_builtins``), entry-point discovery (``_provider_discovery``)
and result validation (``_provider_checks``). Layout and geometry call
providers through ``_provider_calls``, whose operations pair each call with
its check. The model records providers use stay importable from here, as
plugins written against earlier releases import them from this module.

Only names the host allowlists are loaded, from entry-point group
``dsl_diagram.providers``. Loading runs Python with host privileges, so only
trusted code belongs on the list. Nothing in a diagram or TOML file can
supply an import path.
"""

from __future__ import annotations

from collections.abc import Sequence

from ._provider_builtins import (
    CONTENT_GAP,
    FRAME_DASH,
    NOTICE_DASH,
    RADIUS,
    TITLE_BASELINE,
    BoxProvider,
    FrameProvider,
    MessageProvider,
    baseline,
    builtin_providers,
    even,
    text_line,
    text_lines,
    title_text,
)
from ._provider_api import provider_capabilities, supported_passage
from ._provider_calls import call
from ._provider_checks import (
    check_commands,
    check_dash,
    check_measure,
    check_passage,
    check_route,
    check_slots,
    plugin_error,
)
from ._provider_discovery import GROUP, EntryPoints, build_registry
from .model import (
    API_VERSION,
    CanvasStyle,
    EdgeStyle,
    HeadStyle,
    ModeColour,
    ShapeStyle,
    TextRole,
    TextStyle,
    CAPABILITIES,
    NO_CONTENT,
    Anchor,
    Code,
    Command,
    Content,
    Corridor,
    Diagnostic,
    DiagramError,
    DrawLine,
    DrawPolygon,
    DrawRect,
    DrawText,
    ExternalLabel,
    Incident,
    Insets,
    Measure,
    MeasureRequest,
    Paint,
    PaintRequest,
    Passage,
    PassageCandidate,
    ProjectConfig,
    Provider,
    ProviderDescriptor,
    Rect,
    Registry,
    Role,
    RouteConflict,
    RouteRequest,
    RouteResult,
    Side,
    Slot,
    SlotPlan,
    SlotRequest,
    SlotUse,
    Spacing,
    Span,
    Stage,
    TextBlock,
)

__all__ = [
    "API_VERSION",
    "CAPABILITIES",
    "FRAME_DASH",
    "GROUP",
    "NOTICE_DASH",
    "NO_CONTENT",
    "RADIUS",
    "TITLE_BASELINE",
    "Anchor",
    "BoxProvider",
    "Code",
    "Command",
    "Content",
    "Corridor",
    "Diagnostic",
    "DiagramError",
    "DrawLine",
    "DrawPolygon",
    "DrawRect",
    "DrawText",
    "EntryPoints",
    "ExternalLabel",
    "FrameProvider",
    "Incident",
    "Insets",
    "Measure",
    "MeasureRequest",
    "MessageProvider",
    "Paint",
    "PaintRequest",
    "Passage",
    "PassageCandidate",
    "ProjectConfig",
    "Provider",
    "ProviderDescriptor",
    "Rect",
    "Registry",
    "Role",
    "RouteConflict",
    "RouteRequest",
    "RouteResult",
    "Side",
    "Slot",
    "SlotPlan",
    "SlotRequest",
    "SlotUse",
    "Spacing",
    "Span",
    "Stage",
    "TextBlock",
    "baseline",
    "builtin_providers",
    "call",
    "check_commands",
    "check_dash",
    "check_measure",
    "check_passage",
    "check_route",
    "check_slots",
    "even",
    "load_registry",
    "plugin_error",
    "provider_capabilities",
    "supported_passage",
    "title_text",
    "CONTENT_GAP",
    "CanvasStyle",
    "EdgeStyle",
    "HeadStyle",
    "ModeColour",
    "ShapeStyle",
    "TextRole",
    "TextStyle",
    "text_line",
    "text_lines",
]


def load_registry(
    names: Sequence[str],
    config: ProjectConfig,
    *,
    option: str = "providers",
    entry_points: EntryPoints | None = None,
) -> Registry:
    """Built-ins plus each allowlisted entry point as ``entry.local``.

    Raises DiagramError (PROVIDER) for a missing or ambiguous entry, a failed
    load, an incompatible API, an invalid provider, a duplicate registration
    or a project alias naming an unregistered provider. ``entry_points``
    replaces installed discovery (tests)."""
    return build_registry(builtin_providers(), names, config, option=option, entry_points=entry_points)
