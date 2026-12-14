"""The validated TOML project and its palettes (spec G)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from ._diagnostics import Span
from ._readonly import freeze_mapping_fields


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
    ``key_spans`` and ``value_spans`` are best-effort maps, by dotted name
    (``"width"``, ``"kinds.port"``, ``"light.paper"``), of the key statements
    and values on lines the loader recognises; a quoted key has no entry.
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
        freeze_mapping_fields(self, "kinds", "key_spans", "value_spans", "overrides", "host_options")
