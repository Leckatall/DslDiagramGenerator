"""Built-in providers, the installed-provider registry and result checks
(spec H).

This module is the public face of three private parts, re-exported here
unchanged: the built-ins (``_provider_builtins``), entry-point discovery
(``_provider_discovery``) and result validation (``_provider_checks``).
Layout and geometry call providers through ``_provider_calls``, whose
operations pair each call with its check.

Only names the host allowlists are loaded, from entry-point group
``dsl_diagram.providers``. Loading runs Python with host privileges, so only
trusted code belongs on the list. Nothing in a diagram or TOML file can
supply an import path.
"""

from __future__ import annotations

from collections.abc import Sequence
from importlib import metadata  # noqa: F401 - former module attribute

# Every model record this module has exposed stays importable from it, as
# plugins written against earlier releases import them from here.
from .model import (  # noqa: F401
    API_VERSION,
    Anchor,
    Code,
    Command,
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
from ._provider_builtins import (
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
    title_text,
)
from ._provider_calls import call
from ._provider_checks import (  # noqa: F401 - private names kept for compatibility
    _all,
    _is_dash,
    _is_int,
    _is_member,
    _is_point,
    _is_rect,
    _paint_fields,
    _rejecter,
    _xml_char_ok,
    check_commands,
    check_dash,
    check_measure,
    check_passage,
    check_route,
    check_slots,
    plugin_error,
)
from ._provider_discovery import (  # noqa: F401 - private names kept for compatibility
    GROUP,
    NAME as _NAME,
    OPERATIONS as _OPERATIONS,
    EntryPoints,
    _dist_name,
    _owner,
    build_registry,
    descriptor_problem as _check_descriptor,
    installed_entry_points as _installed,
)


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
    return build_registry(builtin_providers(), names, config, option=option,
                          entry_points=entry_points or _installed)
