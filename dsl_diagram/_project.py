"""The validated TOML project and its palettes (spec G)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from ._diagnostics import Span
from ._readonly import freeze_mapping_fields
from ._style import (
    DEFAULT_FONT,
    ColourMode,
    ContrastCheck,
    FontDelivery,
    FontFamily,
    Theme,
)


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

    Theming (C1, C6): ``mode`` is the project's colour mode, ``font_delivery``
    its default font delivery (None: the host decides) and ``contrast_check``
    its contrast policy. ``fonts`` holds every registered family by key and
    always has ``"default"``, rebuilt from ``font``/``regular``/``bold`` (it
    keeps that entry's licence). ``theme`` holds the validated style tables;
    only style resolution reads it. ``files`` is derived, not a TOML key: the
    project file, then each family's faces and licence, deduplicated in
    first-use order, for host dependency tracking.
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
    mode: ColourMode = ColourMode.AUTO
    font_delivery: FontDelivery | None = None
    contrast_check: ContrastCheck = ContrastCheck.WARN
    fonts: Mapping[str, FontFamily] = field(default_factory=dict)
    theme: Theme = field(default_factory=Theme)
    files: tuple[Path, ...] = ()  # derived: always recomputed

    def __post_init__(self) -> None:
        fonts = dict(self.fonts)
        previous = fonts.get(DEFAULT_FONT)
        fonts[DEFAULT_FONT] = FontFamily(DEFAULT_FONT, self.font, self.regular, self.bold,
                                         previous.license if previous else None)
        fonts = {DEFAULT_FONT: fonts.pop(DEFAULT_FONT), **fonts}
        object.__setattr__(self, "fonts", fonts)
        files: list[Path] = [self.path]
        for family in fonts.values():
            for file in (family.regular, family.bold, family.license):
                if file is not None and file not in files:
                    files.append(file)
        object.__setattr__(self, "files", tuple(files))
        freeze_mapping_fields(self, "kinds", "key_spans", "value_spans", "overrides",
                              "host_options", "fonts")
