"""Style resolution (C1; G01): from a project's validated theme to the frozen
``ResolvedStyles`` that serve one render.

Each property resolves independently, per mode, last writer wins:

1. fallback: the project palettes, ``font``, ``title_px``/``label_px``,
   the provider ``dash`` and the constants in ``_style``;
2. ``role_styles.<role>``;
3. ``kind_styles.<alias>``;
4. enclosing groups, outermost first: the group kind's ``descendants`` and
   ``descendants.<role>``, then its ``@name``'s. Messages take these only
   from frames that hold their source, target and ``via`` transit;
5. the item's own ``@name``.

Within one block a ``light``/``dark`` value beats the shared value for that
mode; across layers the higher layer wins.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from ._diagram import KeyEntry
from ._key import matches
from ._provider_api import provider_capabilities
from ._style import (
    CANVAS_TOKEN,
    DASHED,
    DEFAULT_CONTENT_WRAP_PX,
    DEFAULT_TURN_RADIUS,
    DEFAULT_FONT,
    MODES,
    PALETTE_TOKENS,
    SOLID,
    TEXT_ROLES,
    TITLE_KEYS,
    TITLE_PROPERTIES,
    TITLE_STEP_PX,
    CanvasStyle,
    ColourMode,
    EdgeStyle,
    HeadStyle,
    ModeColour,
    ResolvedStyles,
    ShapeStyle,
    StyleBlock,
    StyleRule,
    TextRole,
    TextStyle,
    Theme,
    keys_for,
)
from .model import (
    Code,
    Diagnostic,
    Element,
    Frame,
    FrameKey,
    Message,
    ProjectConfig,
    Registry,
    Related,
    ResolvedDiagram,
    Role,
    Span,
    Stage,
)

GEOMETRIC_SHAPE_KEYS = ("stroke_width", "radius")
"""Author-set shape keys a provider must declare ``styles`` to accept."""

_BUILTIN_DASH: Mapping[str, tuple[int, ...]] = {"solid": (), "dashed": (7, 4)}
_BUILTIN_FRAME = "frame"


def _config_error(span: Span | None, message: str, fix: str,
                  related: tuple[Related, ...] = ()) -> Diagnostic:
    return Diagnostic(code=Code.CONFIG, message=message, stage=Stage.CONFIG, span=span,
                      related=related, fix=fix)


def setting_span(config: ProjectConfig, dotted: str) -> Span:
    """The TOML value span of ``dotted``; else its key span; else the
    nearest located enclosing table; else the file start."""
    if dotted in config.value_spans:
        return config.value_spans[dotted]
    name = dotted
    while name:
        if name in config.key_spans:
            return config.key_spans[name]
        name = name.rpartition(".")[0]
    return Span(str(config.path), 1, 1, 1, 1)


def _key_span(config: ProjectConfig, dotted: str) -> Span:
    name = dotted
    while name:
        if name in config.key_spans:
            return config.key_spans[name]
        name = name.rpartition(".")[0]
    return Span(str(config.path), 1, 1, 1, 1)


def _block_entries(block: StyleBlock) -> Iterable[tuple[str, str, object]]:
    """(key, dotted name, value) for every setting in a block."""
    for key, value in block.values.items():
        yield key, f"{block.table}.{key}", value
    for mode in MODES:
        for key, value in block.mode(mode).items():
            yield key, f"{block.table}.{mode.value}.{key}", value


# ---------------------------------------------------------------------------
# Registry-dependent theme checks
# ---------------------------------------------------------------------------


def check_theme(config: ProjectConfig, registry: Registry) -> list[Diagnostic]:
    """Check ``kind_styles`` against each alias's provider role: keys that do
    not apply, ``descendants`` on a leaf kind and a message width below 1.
    Aliases with unregistered providers are skipped (resolution reports
    them)."""
    errors: list[Diagnostic] = []
    for alias, rule in config.theme.kinds.items():
        provider = registry.get(config.kinds.get(alias, ""))
        if provider is None:
            continue
        role = provider.role
        applicable = keys_for(role)
        for key, dotted, value in _block_entries(rule.own):
            if key not in applicable:
                errors.append(_config_error(
                    _key_span(config, dotted),
                    f"'{key}' does not apply to {role.value} kind '{alias}'.",
                    f"Remove it from [kind_styles.{alias}], or set it on a kind it "
                    "applies to."))
            elif key == "stroke_width" and role is Role.MESSAGE and value == 0:
                errors.append(_width_error(setting_span(config, dotted), dotted))
        if rule.has_descendants and role is not Role.CONTAINER:
            table = (rule.descendants.table if rule.descendants is not None
                     else next(iter(rule.by_role.values())).table)
            errors.append(_config_error(
                _key_span(config, table),
                f"[{table}]: {alias} is a {role.value} kind and has no contents.",
                "Remove the descendants table, or move it to a container kind."))
    return errors


def _width_error(span: Span, dotted: str) -> Diagnostic:
    return _config_error(span, f"'{dotted}' must be an integer 1-8 for messages, got 0.",
                         "Relationships always draw a line; set stroke_width 1-8.")


# ---------------------------------------------------------------------------
# Resolution
# ---------------------------------------------------------------------------


@dataclass
class _Winner:
    value: object
    dotted: str | None  # None: fallback


class _Layers:
    """Per-mode last-writer-wins accumulator for one item."""

    def __init__(self, keys: frozenset[str]):
        self.keys = keys
        self.won: dict[ColourMode, dict[str, _Winner]] = {mode: {} for mode in MODES}

    def apply(self, block: StyleBlock | None) -> None:
        if block is None:
            return
        for key, value in block.values.items():
            if key in self.keys:
                for mode in MODES:
                    self.won[mode][key] = _Winner(value, f"{block.table}.{key}")
        for mode in MODES:
            for key, value in block.mode(mode).items():
                if key in self.keys:
                    self.won[mode][key] = _Winner(value, f"{block.table}.{mode.value}.{key}")

    def descendants(self, rule: StyleRule | None, role: Role) -> None:
        if rule is not None:
            self.apply(rule.descendants)
            self.apply(rule.by_role.get(role))

    def get(self, key: str, mode: ColourMode, fallback: object) -> object:
        winner = self.won[mode].get(key)
        return fallback if winner is None else winner.value

    def sources(self, config: ProjectConfig) -> dict[str, Span]:
        """The winners' spans, keyed as ``ShapeStyle.sources`` describes: a
        mode left at its fallback never cites the other mode's setting."""
        found: dict[str, Span] = {}
        light, dark = self.won[ColourMode.LIGHT], self.won[ColourMode.DARK]
        for key in sorted(set(light) | set(dark)):
            day, night = light.get(key), dark.get(key)
            if day is not None:
                found[key if night is not None else f"light.{key}"] = setting_span(
                    config, day.dotted)
            if night is not None and (day is None or night.dotted != day.dotted):
                found[f"dark.{key}"] = setting_span(config, night.dotted)
        return found


class _Resolver:
    def __init__(self, config: ProjectConfig, registry: Registry | None):
        self.config, self.registry, self.theme = config, registry, config.theme
        self.canvas = self._canvas()

    # -- colours ---------------------------------------------------------

    def _token(self, value: str, mode: ColourMode) -> str:
        palette = self.config.dark if mode is ColourMode.DARK else self.config.light
        if value in PALETTE_TOKENS:
            return getattr(palette, value)
        if value == CANVAS_TOKEN:
            return self.canvas.surface.mode(mode)
        return value

    def _colour(self, layers: _Layers, key: str, fallback: str) -> ModeColour:
        light, dark = (self._token(str(layers.get(key, mode, fallback)), mode)
                       for mode in MODES)
        return ModeColour(light, dark)

    def _canvas(self) -> CanvasStyle:
        layers = _Layers(frozenset({"background", "surface"}))
        layers.apply(self.theme.canvas)
        background = ModeColour(*(self._token(str(layers.get("background", mode, "paper")),
                                              mode) for mode in MODES))
        surface = ModeColour(*(
            self._token(str(layers.get("surface", mode, background.mode(mode))), mode)
            for mode in MODES))
        return CanvasStyle(background, surface, layers.sources(self.config))

    def title(self) -> ShapeStyle:
        """The diagram title's look: one TITLE text and no shape. Only
        ``[title]`` sets it, not role, kind or named styles."""
        layers = _Layers(frozenset(TITLE_KEYS))
        layers.apply(self.theme.title)
        size, light = TITLE_PROPERTIES["size"], ColourMode.LIGHT
        text = TextStyle(
            font=str(layers.get("font", light, DEFAULT_FONT)),
            size_px=int(layers.get("size", light, min(size.high, max(
                size.low, self.config.title_px + TITLE_STEP_PX)))),
            weight=700,
            colour=self._colour(layers, "colour", "ink"),
        )
        # Consumers look text settings up as ``title_<key>``.
        sources = {}
        for name, span in layers.sources(self.config).items():
            mode, dot, key = name.rpartition(".")
            sources[f"{mode}{dot}title_{key}"] = span
        none = ModeColour("none", "none")
        return ShapeStyle(none, none, none, none, 0, 0, SOLID, None,
                          ((TextRole.TITLE, text),), sources)

    def key(self) -> ShapeStyle:
        """The look of the key's labels and rule, from the palette alone."""
        text = TextStyle(DEFAULT_FONT, self.config.label_px, 400,
                         ModeColour(self.config.light.ink, self.config.dark.ink))
        line = ModeColour(self.config.light.line, self.config.dark.line)
        none = ModeColour("none", "none")
        return ShapeStyle(none, line, none, none, 0, 0, SOLID, None, ((TextRole.LABEL, text),))

    def key_sample(self, entry: KeyEntry) -> ShapeStyle | EdgeStyle:
        """The look of ``entry``'s kind and style outside every frame. It has
        no text of its own, so no font or colour that only text would use."""
        provider = self.config.kinds.get(entry.kind, "")
        if entry.role is Role.MESSAGE:
            none = ModeColour("none", "none")
            return dataclasses.replace(self.edge(entry, provider, ()), label_backing=none, label_padding=0,
                                       label=self.key().text(TextRole.LABEL))
        look = self.shape(entry.role, entry.kind, (), entry.style.name if entry.style else None, provider)
        if provider == _BUILTIN_FRAME and not {"fill", "light.fill", "dark.fill"} & look.sources.keys():
            look = dataclasses.replace(look, fill=self.canvas.surface)  # what it paints without one
        return dataclasses.replace(look, texts=())

    # -- layers ------------------------------------------------------------

    def layers(self, role: Role, kind: str | None, groups: Iterable[Frame],
               style: str | None) -> _Layers:
        layers = _Layers(keys_for(role))
        layers.apply(self.theme.roles.get(role))
        if kind is not None and kind in self.theme.kinds:
            layers.apply(self.theme.kinds[kind].own)
        for group in groups:
            layers.descendants(self.theme.kinds.get(group.kind or ""), role)
            if group.style is not None:
                layers.descendants(self.theme.styles.get(group.style.name), role)
        if style is not None and style in self.theme.styles:
            layers.apply(self.theme.styles[style].own)
        return layers

    def _text(self, layers: _Layers, text_role: TextRole, font: str = DEFAULT_FONT,
              size_px: int | None = None, colour: str = "ink") -> TextStyle:
        """The style of ``text_role``; ``font``, ``size_px`` (else the
        project's size for the role) and ``colour`` are its fallbacks."""
        strong = text_role in (TextRole.TITLE, TextRole.HEADING)
        if size_px is None:
            size_px = self.config.title_px if strong else self.config.label_px
        name = text_role.value
        mode = ColourMode.LIGHT
        return TextStyle(
            font=str(layers.get(f"{name}_font", mode, font)),
            size_px=int(layers.get(f"{name}_size", mode, size_px)),
            weight=int(layers.get(f"{name}_weight", mode, 700 if strong else 400)),
            colour=self._colour(layers, f"{name}_colour", colour),
        )

    def _texts(self, layers: _Layers, role: Role) -> tuple[tuple[TextRole, TextStyle], ...]:
        return tuple((text_role, self._text(layers, text_role)) for text_role in TEXT_ROLES[role])

    def shape(self, role: Role, kind: str | None, groups: Iterable[Frame],
              style: str | None, provider: str | None = None) -> ShapeStyle:
        layers = self.layers(role, kind, groups, style)
        light = ColourMode.LIGHT
        container = role is Role.CONTAINER
        fill = "paper" if container else "fill"
        if provider == _BUILTIN_FRAME and any("fill" in layers.won[mode] for mode in MODES):
            # It paints the canvas when no mode sets a fill, so a mode without
            # one shows the canvas too.
            fill = CANVAS_TOKEN
        return ShapeStyle(
            fill=self._colour(layers, "fill", fill),
            stroke=self._colour(layers, "stroke", "line"),
            header_fill=self._colour(layers, "header_fill", "none"),
            divider=self._colour(layers, "divider", "line"),
            stroke_width=int(layers.get("stroke_width", light, 2)),
            radius=int(layers.get("radius", light, 8)),
            dash=tuple(layers.get("dash", light, (4, 4) if container else SOLID)),
            content_wrap_px=(None if container else
                             int(layers.get("content_wrap_px", light,
                                            DEFAULT_CONTENT_WRAP_PX))),
            texts=self._texts(layers, role),
            sources=layers.sources(self.config),
        )

    def provider_dash(self, name: str) -> tuple[int, ...] | None:
        """The pattern of the provider ``name``; None when it cannot be known,
        for a provider other than the built-ins resolved without the registry."""
        provider = self.registry.get(name) if self.registry else None
        if provider is None:
            return _BUILTIN_DASH.get(name)
        dash = getattr(provider, "dash", SOLID)
        # A malformed dash is reported where edges use it (provider checks);
        # here it only stands in as the fallback value.
        return tuple(dash) if isinstance(dash, (tuple, list)) else SOLID

    def edge(self, item: Message | KeyEntry, provider: str, groups: Iterable[Frame],
             returns: bool = False) -> EdgeStyle:
        """The look of a message, or of a key entry for one. ``returns`` says
        that it has a result."""
        layers = self.layers(Role.MESSAGE, item.kind, groups,
                             item.style.name if item.style else None)
        light = ColourMode.LIGHT
        label = self._text(layers, TextRole.LABEL)
        # A result keeps to the label's face and size unless it has its own.
        # Only a message with one carries it, so no other look, colour or
        # contrast finding depends on ``result_*``.
        result = None if not returns else self._text(
            layers, TextRole.RESULT, label.font, label.size_px, "line")
        dash = layers.get("dash", light, self.provider_dash(provider))
        if dash is None:  # unknown: left solid, so the edge takes the provider's
            dash = SOLID
        elif item.dashed and not dash:
            dash = DASHED
        return EdgeStyle(
            stroke=self._colour(layers, "stroke", "line"),
            head=self._colour(layers, "head", "line"),
            label_backing=self._colour(layers, "label_backing", "none"),
            stroke_width=int(layers.get("stroke_width", light, 2)),
            dash=tuple(dash),
            head_size=int(layers.get("head_size", light, 10)),
            head_style=HeadStyle(layers.get("head_style", light, HeadStyle.FILLED)),
            label_padding=int(layers.get("label_padding", light, 0)),
            label=label,
            turn_radius=int(layers.get("turn_radius", light, DEFAULT_TURN_RADIUS)),
            sources=layers.sources(self.config),
            result=result,
        )


def _chain(diagram: ResolvedDiagram, key: FrameKey) -> tuple[Frame, ...]:
    """The non-root frames from the root's child down to ``key``, inclusive."""
    return tuple(diagram.frame(key[:depth]) for depth in range(1, len(key) + 1))


def _common(*keys: FrameKey) -> FrameKey:
    common: list[int] = []
    for parts in zip(*keys):
        if any(part != parts[0] for part in parts):
            break
        common.append(parts[0])
    return tuple(common)


def _resolve(diagram: ResolvedDiagram, config: ProjectConfig,
             registry: Registry | None, use_theme: bool) -> ResolvedStyles:
    if not use_theme:
        config = dataclasses.replace(config, theme=Theme())
    resolver = _Resolver(config, registry)
    frames: dict[FrameKey, ShapeStyle] = {}
    for frame in diagram.frames():
        if frame.is_root:
            continue
        frames[frame.key] = resolver.shape(
            Role.CONTAINER, frame.kind, _chain(diagram, frame.key[:-1]),
            frame.style.name if frame.style else None, frame.provider)
    elements: dict[str, ShapeStyle] = {}
    for element in diagram.elements:
        elements[element.id] = resolver.shape(
            element.role, element.kind, _chain(diagram, element.parent),
            element.style.name if element.style else None)
    parents = {element.id: element.parent for element in diagram.elements}
    messages: dict[int, EdgeStyle] = {}
    for message in diagram.messages:
        ends = [message.source, message.target] + ([message.via] if message.via else [])
        common = _common(*(parents.get(end, ()) for end in ends))
        messages[message.key] = resolver.edge(message, message.provider, _chain(diagram, common),
                                              message.result is not None)
    title = resolver.title() if diagram.title is not None else None
    key = resolver.key() if diagram.key is not None else None
    samples = tuple(None if entry.role is None or matches(entry, diagram) else resolver.key_sample(entry)
                    for entry in (diagram.key.entries if diagram.key is not None else ()))
    return ResolvedStyles(resolver.canvas, frames, elements, messages, title, key, samples)


def resolve_styles(diagram: ResolvedDiagram, config: ProjectConfig,
                   registry: Registry | None = None) -> ResolvedStyles:
    """Resolve every item's style through all five layers. ``@name``
    references must already be checked (``check_style_refs``)."""
    return _resolve(diagram, config, registry, use_theme=True)


def fallback_styles(diagram: ResolvedDiagram, config: ProjectConfig,
                    registry: Registry | None = None) -> ResolvedStyles:
    """Resolve the fallback layer only: today's look, for hand-built
    diagrams whose ``styles`` is None. Without a registry, message dashes
    come from the built-in ``solid``/``dashed`` names."""
    return _resolve(diagram, config, registry, use_theme=False)


# ---------------------------------------------------------------------------
# Item checks
# ---------------------------------------------------------------------------


def contributes(rule: StyleRule, role: Role) -> bool:
    """True when a named style sets something for an item of ``role``."""
    if rule.own.keys() & keys_for(role):
        return True
    return role is Role.CONTAINER and rule.has_descendants


def check_styles(diagram: ResolvedDiagram, styles: ResolvedStyles,
                 config: ProjectConfig, registry: Registry) -> list[Diagnostic]:
    """CONFIG checks on resolved values: a message width below 1, and an
    author-set geometric shape key on a provider without ``styles`` (D1)."""
    errors: list[Diagnostic] = []
    seen: set[Span] = set()
    for message in diagram.messages:
        style = styles.messages[message.key]
        if style.stroke_width < 1:
            span = style.sources.get("stroke_width")
            if span not in seen:
                seen.add(span)
                errors.append(_config_error(
                    span, f"'stroke_width' {style.stroke_width} applies to relationship "
                    f"{message.key}; relationships need 1-8.",
                    "Set stroke_width 1-8 for relationships, e.g. in a "
                    "descendants.message block.",
                    (Related(message.span, "relationship"),)))
    for entry, style in zip(diagram.key.entries if diagram.key is not None else (), styles.key_samples):
        if isinstance(style, EdgeStyle) and style.stroke_width < 1:
            span = style.sources.get("stroke_width")
            if span not in seen:
                seen.add(span)
                errors.append(_config_error(
                    span, f"'stroke_width' {style.stroke_width} applies to a key entry for a "
                    "relationship; relationships need 1-8.", "Set stroke_width 1-8 for relationships.",
                    (Related(entry.span, "key entry"),)))
    items: list[tuple[Element | Frame, ShapeStyle]] = [
        (element, styles.elements[element.id]) for element in diagram.elements]
    items += [(frame, styles.frames[frame.key])
              for frame in diagram.frames() if not frame.is_root]
    for item, style in items:
        provider_name = item.provider or ""
        provider = registry.get(provider_name)
        if provider is None or "styles" in provider_capabilities(provider):
            continue
        for key in GEOMETRIC_SHAPE_KEYS:
            span = style.sources.get(key)
            if span is None or (span, provider_name) in seen:
                continue
            seen.add((span, provider_name))
            errors.append(_config_error(
                span, f"'{key}' changes geometry, which provider '{provider_name}' "
                f"(kind '{item.kind}') does not support.",
                "Set it on kinds that use built-in or style-aware providers.",
                (Related(item.span, f"{item.kind} used here"),)))
    return errors
