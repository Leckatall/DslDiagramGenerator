"""Scoped SVG styles: colour slots, mode blocks, the host hook, forced
colours, the root reset and the contrast check (C5, G02; G15).

Paint comes only from ``Scene.looks`` (C4), one slot ``k<n>`` per look
index. With no looks, slot ``k0`` is built from the project's legacy
``light``/``dark`` palettes. Every colour is a custom property on the root
(``--k<n>-<property>``, ``--canvas``, ``--background``), so a mode change
swaps one declaration block. Element rules are static and map the paint
token on each element (``fill-<token>``/``stroke-<token>``) through the
element's slot class. No author string reaches a selector, property name
or ``url()``: colours are re-validated here and family names are CSS
strings with every unusual character hex-escaped.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from ._diagnostics import Code, Diagnostic, DiagramError, Span, Stage
from ._project import ProjectConfig
from ._scene import DrawRect, Paint, Scene, SceneKeyLine
from ._style import (
    DEFAULT_FONT,
    MODES,
    CanvasStyle,
    ColourMode,
    EdgeStyle,
    HeadStyle,
    ModeColour,
    ShapeStyle,
    TextRole,
)
from ._xml import check_text

DEFAULT_ATTRIBUTE = "data-dsl-color-scheme"
_ATTRIBUTE = re.compile(r"[a-z][a-z0-9-]*\Z")
_VALUE = re.compile(r"[A-Za-z0-9_-]+\Z")
_COLOUR = re.compile(r"#(?:[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})\Z")
_NONE = "none"

ROOT_RESET = (
    "max-width:none;letter-spacing:normal;word-spacing:normal;text-transform:none;"
    "font-style:normal;font-variant:normal;font-stretch:normal;direction:ltr;"
    "writing-mode:horizontal-tb;user-select:text"
)

# Slot properties that forced colours map to Canvas; all others are lines
# or text and map to CanvasText.
_SURFACES = frozenset({"fill", "header", "backing", "canvas", "background"})

# The element variable each paint token reads (PAPER reads --canvas).
TOKENS = ("paper", "fill", "ink", "line", "header", "divider", "none")


# ---------------------------------------------------------------------------
# Host hook (D16)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SchemeHook:
    """The host attribute whose values force light or dark on ``auto``
    figures. Values are matched exactly on any ancestor."""

    attribute: str = DEFAULT_ATTRIBUTE
    light: tuple[str, ...] = ("light",)
    dark: tuple[str, ...] = ("dark",)


DEFAULT_HOOK = SchemeHook()


def hook_problems(hook: SchemeHook) -> list[tuple[str, str]]:
    """``(field, message)`` for every invalid part of ``hook``: ``field`` is
    ``attribute``, ``light`` or ``dark``."""
    problems = []
    if not isinstance(hook.attribute, str) or not _ATTRIBUTE.match(hook.attribute):
        problems.append(("attribute", ("The scheme attribute must match [a-z][a-z0-9-]*, "
                                       f"got {hook.attribute!r}.")))
    for name in ("light", "dark"):
        values = getattr(hook, name)
        if (not isinstance(values, tuple) or not values
                or not all(isinstance(v, str) and _VALUE.match(v) for v in values)):
            problems.append((name, (f"The {name} scheme values must be one or more words "
                                    f"of [A-Za-z0-9_-], got {values!r}.")))
    if not problems and set(hook.light) & set(hook.dark):
        problems.append(("dark", "A scheme value cannot mean both light and dark."))
    return problems


# ---------------------------------------------------------------------------
# CSS values
# ---------------------------------------------------------------------------


def css_string(text: str, what: str = "font family") -> str:
    """A double-quoted CSS string. Everything outside ``[A-Za-z0-9 _-]`` is a
    hex escape, so the result cannot close the string, the rule or the
    ``<style>`` element and needs no XML escaping."""
    check_text(text, what)
    out = []
    for ch in text:
        if ch.isascii() and (ch.isalnum() or ch in " _-"):
            out.append(ch)
        else:
            out.append(f"\\{ord(ch):x} ")
    return '"' + "".join(out) + '"'


def _config_error(message: str, span: Span | None, dotted: str, fix: str) -> DiagramError:
    return DiagramError(Diagnostic(Code.CONFIG, message, Stage.CONFIG, span=span, fix=fix,
                                   option=None if span else dotted))


def colour(value: object, dotted: str, span: Span | None) -> str:
    """Re-validate one colour at output (G15): ``#RRGGBB``, ``#RRGGBBAA`` or
    ``none``. Raises DiagramError (CONFIG) at ``span``."""
    if isinstance(value, str) and (_COLOUR.match(value) or value == _NONE):
        return value
    raise _config_error(f"{dotted} must be a colour written #RRGGBB, #RRGGBBAA or none, "
                        f"not {value!r}", span, dotted,
                        "Write six or eight hexadecimal digits after #, or none.")


# ---------------------------------------------------------------------------
# Slots
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Slot:
    """One look's colours. ``colours`` is ``(property, ModeColour, key)``
    in emission order; ``key`` is the C1 key whose span locates the value.
    ``element`` maps element variables to slot properties. ``roles`` maps
    text roles other than the first to their property."""

    colours: tuple[tuple[str, ModeColour, str], ...]
    sources: Mapping[str, Span]
    element: tuple[tuple[str, str], ...]
    roles: tuple[tuple[TextRole, str], ...] = ()
    fonts: tuple[tuple[TextRole, str], ...] = ()


def _shape_slot(look: ShapeStyle) -> Slot:
    texts = look.texts
    colours = [("fill", look.fill, "fill"), ("outline", look.stroke, "stroke"),
               ("header", look.header_fill, "header_fill"),
               ("divider", look.divider, "divider")]
    colours += [(f"t-{role.value}", style.colour, f"{role.value}_colour")
                for role, style in texts]
    element = [("fill", "fill"), ("line", "outline"), ("header", "header"),
               ("divider", "divider")]
    if texts:
        element.append(("ink", f"t-{texts[0][0].value}"))
    return Slot(tuple(colours), look.sources, tuple(element),
                tuple((role, f"t-{role.value}") for role, _ in texts[1:]),
                tuple((role, style.font) for role, style in texts))


def _edge_slot(look: EdgeStyle) -> Slot:
    colours = (("shaft", look.stroke, "stroke"), ("head", look.head, "head"),
               ("backing", look.label_backing, "label_backing"),
               ("t-label", look.label.colour, "label_colour"))
    element = (("line", "shaft"), ("head", "head"), ("backing", "backing"),
               ("ink", "t-label"))
    if look.result is None:
        return Slot(colours, look.sources, element, (), ((TextRole.LABEL, look.label.font),))
    return Slot((*colours, ("t-result", look.result.colour, "result_colour")), look.sources, element,
                ((TextRole.RESULT, "t-result"),),
                ((TextRole.LABEL, look.label.font), (TextRole.RESULT, look.result.font)))


def _legacy_slot(config: ProjectConfig) -> Slot:
    light, dark = config.light, config.dark

    def pair(key: str) -> ModeColour:
        return ModeColour(getattr(light, key), getattr(dark, key))

    colours = (("fill", pair("fill"), "fill"), ("outline", pair("line"), "line"),
               ("header", ModeColour(_NONE, _NONE), "header"),
               ("divider", pair("line"), "line"), ("t-title", pair("ink"), "ink"),
               ("head", pair("line"), "line"), ("backing", pair("paper"), "paper"))
    element = (("fill", "fill"), ("line", "outline"), ("header", "header"),
               ("divider", "divider"), ("ink", "t-title"), ("head", "head"),
               ("backing", "backing"))
    return Slot(colours, {}, element)


def _legacy_span(config: ProjectConfig, mode: ColourMode, key: str) -> tuple[str, Span | None]:
    dotted = f"{mode.value}.{key}"
    return dotted, config.value_spans.get(dotted)


def _look_span(sources: Mapping[str, Span], mode: ColourMode, key: str) -> Span | None:
    """The setting that gave ``mode`` its value: its own, else the shared one."""
    return sources.get(f"{mode.value}.{key}") or sources.get(key)


def slots(scene: Scene, config: ProjectConfig) -> tuple[Slot, ...]:
    """One slot per look, or the legacy ``k0``."""
    if not scene.looks:
        return (_legacy_slot(config),)
    out = []
    for index, look in enumerate(scene.looks):
        if isinstance(look, ShapeStyle):
            out.append(_shape_slot(look))
        elif isinstance(look, EdgeStyle):
            out.append(_edge_slot(look))
        else:
            raise TypeError(f"Scene.looks[{index}] is a {type(look).__name__}, "
                            "not a ShapeStyle or EdgeStyle")
    return tuple(out)


def canvas(scene: Scene, config: ProjectConfig) -> CanvasStyle:
    """The scene's canvas, or the legacy palette's paper."""
    if scene.canvas is not None:
        return scene.canvas
    paper = ModeColour(config.light.paper, config.dark.paper)
    return CanvasStyle(paper, paper)


def _values(slots_: Sequence[Slot], canvas_: CanvasStyle, config: ProjectConfig,
            legacy: bool, mode: ColourMode) -> list[tuple[str, str]]:
    """Validated ``(variable, colour)`` for ``mode`` (G15 re-validation)."""
    out = []
    for name, pair, key in (("canvas", canvas_.surface, "surface"),
                            ("background", canvas_.background, "background")):
        if legacy:
            dotted, span = _legacy_span(config, mode, "paper")
        else:
            dotted, span = f"canvas.{key}", _look_span(canvas_.sources, mode, key)
        out.append((name, colour(pair.mode(mode), dotted, span)))
    for index, slot in enumerate(slots_):
        for prop, pair, key in slot.colours:
            if legacy:
                dotted, span = _legacy_span(config, mode, key)
                if key == "header":
                    span = None
            else:
                dotted, span = key, _look_span(slot.sources, mode, key)
            out.append((f"k{index}-{prop}", colour(pair.mode(mode), dotted, span)))
    return out


def _forced(values: Iterable[tuple[str, str]]) -> list[tuple[str, str]]:
    out = []
    for name, value in values:
        prop = name.split("-", 1)[-1]
        if value == _NONE:
            out.append((name, _NONE))
        else:
            out.append((name, "Canvas" if prop in _SURFACES else "CanvasText"))
    return out


def _block(selector: str, values: Iterable[tuple[str, str]]) -> str:
    return f"{selector}{{{';'.join(f'--{n}:{v}' for n, v in values)}}}"


def _where(hook: SchemeHook, values: tuple[str, ...]) -> str:
    attribute = hook.attribute
    return ",".join(f"[{attribute}={css_string(v, 'scheme value')}]" for v in values)


def _family(config: ProjectConfig, key: str, aliases: Mapping[str, str]) -> str:
    family = config.fonts.get(key)
    name = family.family if family is not None else config.font
    parts = [css_string(name), "sans-serif"]
    if key in aliases:
        parts.insert(0, css_string(aliases[key], "font alias"))
    return ",".join(parts)


@dataclass(frozen=True)
class Usage:
    """What the document draws, so only used classes get rules."""

    widths: frozenset[int] = frozenset()
    sizes: frozenset[int] = frozenset()
    weights: frozenset[int] = frozenset()
    paints: frozenset[str] | None = None


_Values = list[tuple[str, str]]


def _palette(root: str, looks: Sequence[Slot], light: _Values,
             dark: _Values) -> tuple[_Values, _Values, _Values, list[str]]:
    """Share a palette entry only when it agrees in all three colour modes.

    The first look using each token supplies its inherited default. A later
    look only needs a selector for tokens that differ from that default.
    Palette variables and token names are disjoint, avoiding CSS cycles.
    """
    names: dict[tuple[str, str, str], str] = {}
    refs: dict[str, str] = {}
    for (key, day), (_, night), (_, forced) in zip(light, dark, _forced(light), strict=True):
        triple = (day, night, forced)
        if triple == (_NONE, _NONE, _NONE):
            refs[key] = _NONE
        else:
            name = names.setdefault(triple, "canvas" if key == "canvas" else f"c{len(names)}")
            refs[key] = f"var(--{name})"

    defaults = {"background": refs["background"]}
    overrides = []
    for index, slot in enumerate(looks):
        k = f"k{index}"
        values = {var: refs[f"{k}-{prop}"] for var, prop in slot.element}
        changed = [(var, value) for var, value in values.items() if defaults.setdefault(var, value) != value]
        if changed:
            overrides.append(_block(f"{root} .{k}", changed))
        for role, prop in slot.roles:
            value = refs[f"{k}-{prop}"]
            if value != values["ink"]:
                overrides.append(_block(f"{root} .{k}.r-{role.value}", [("ink", value)]))
    modes = [[(name, triple[i]) for triple, name in names.items()] for i in range(3)]
    return modes[0], modes[1], modes[2], [_block(root, defaults.items()), *overrides]


def stylesheet(prefix: str, scene: Scene, config: ProjectConfig, *,
               mode: ColourMode, hook: SchemeHook = DEFAULT_HOOK,
               usage: Usage = Usage(), aliases: Mapping[str, str] | None = None,
               size: tuple[int, int] | None = None) -> str:
    """The figure's scoped ``<style>`` text, deterministic for equal input.
    ``size`` pins the natural width and height against host sizing rules."""
    aliases = dict(aliases or {})
    root = f"#{prefix}"
    legacy = not scene.looks
    slots_ = slots(scene, config)
    canvas_ = canvas(scene, config)
    light = _values(slots_, canvas_, config, legacy, ColourMode.LIGHT)
    dark = _values(slots_, canvas_, config, legacy, ColourMode.DARK)
    light, dark, forced, bindings = _palette(root, slots_, light, dark)
    rules = []
    if mode is ColourMode.AUTO:
        rules += [
            _block(root, light),
            f"@media (prefers-color-scheme:dark){{{_block(root, dark)}}}",
            _block(f":where({_where(hook, hook.light)}) {root}", light),
            _block(f":where({_where(hook, hook.dark)}) {root}", dark),
        ]
    else:
        rules.append(_block(root, dark if mode is ColourMode.DARK else light))
    rules.append(f"@media (forced-colors:active){{{_block(root, forced)}}}")
    rules.extend(bindings)
    synthesis = ";font-synthesis:none" if aliases else ""
    rules += [
        # Inherited properties are reset on the text elements too: a host
        # rule aimed at ``text`` would beat a reset inherited from the root.
        f"{root},{root} text,{root} tspan{{{ROOT_RESET}}}",
        *([f"{root}{{width:{size[0]}px;height:{size[1]}px}}"] if size else []),
        (f"{root} text{{font-family:{_family(config, DEFAULT_FONT, aliases)};"
         "font-kerning:none;font-variant-ligatures:none;"
         f'font-feature-settings:"kern" 0,"liga" 0;fill:var(--ink){synthesis}}}'),
        (f"{root} rect,{root} path,{root} polyline{{stroke:var(--line);fill:none;"
         "stroke-linecap:butt;stroke-linejoin:miter;stroke-miterlimit:2}"),
        f"{root} polygon{{stroke:none;fill:var(--line)}}",
    ]
    for index, slot in enumerate(slots_):
        k = f"k{index}"
        for role, key in slot.fonts:
            if key != DEFAULT_FONT:
                rules.append(f"{root} .{k}.r-{role.value}{{font-family:"
                             f"{_family(config, key, aliases)}}}")
    for token in TOKENS:
        if token == "none":
            value = "none"
        else:
            value = f"var(--{'canvas' if token == 'paper' else token})"
        for prop in ("fill", "stroke"):
            if usage.paints is None or f"{prop}-{token}" in usage.paints:
                rules.append(f"{root} .{prop}-{token}{{{prop}:{value}}}")
    rules += [
        f"{root} .head{{fill:var(--head);stroke:none}}",
        f"{root} .hollow{{fill-rule:evenodd}}",
        f"{root} .backing{{fill:var(--backing);stroke:none}}",
    ]
    rules += [f"{root} .w{w}{{stroke-width:{w}px}}" for w in sorted(usage.widths)]
    rules += [f"{root} .s{s}{{font-size:{s}px}}" for s in sorted(usage.sizes)]
    rules += [f"{root} .b{w}{{font-weight:{w}}}" for w in sorted(usage.weights)]
    return "\n".join(rules)


# ---------------------------------------------------------------------------
# Contrast (D15, G15)
# ---------------------------------------------------------------------------


def _rgba(value: str) -> tuple[float, float, float, float]:
    digits = value[1:]
    channels = [int(digits[i:i + 2], 16) / 255 for i in range(0, len(digits), 2)]
    return (*channels[:3], channels[3] if len(channels) == 4 else 1.0)


def _over(top: str, bottom: tuple[float, float, float]) -> tuple[float, float, float]:
    r, g, b, a = _rgba(top)
    return (r * a + bottom[0] * (1 - a), g * a + bottom[1] * (1 - a),
            b * a + bottom[2] * (1 - a))


def _luminance(rgb: tuple[float, float, float]) -> float:
    def linear(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = map(linear, rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(foreground: tuple[float, float, float], background: tuple[float, float, float]) -> float:
    """WCAG 2.x contrast ratio of two opaque sRGB colours (0-1 channels)."""
    high, low = sorted((_luminance(foreground), _luminance(background)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def _backdrop(surface: tuple[float, float, float], *layers: str) -> tuple[float, float, float]:
    out = surface
    for layer in layers:
        if layer != _NONE:
            out = _over(layer, out)
    return out


def text_minimum(size_px: int, weight: int) -> float:
    """4.5:1, or 3:1 for large text (≥ 24 px, or ≥ 18.66 px bold)."""
    return 3.0 if size_px >= 24 or (weight >= 700 and size_px * 100 >= 1866) else 4.5


@dataclass(frozen=True)
class _Check:
    """One colour to measure. ``key`` is its style key and ``token`` the
    palette colour it falls back to."""

    what: str
    fg: str
    layers: tuple[str, ...]
    minimum: float
    key: str
    token: str
    against: str


def _frame_bodies(scene: Scene, mode: ColourMode) -> dict[int, list[tuple[str, ...]]]:
    """What lies behind the heading band of the frames with each look: the
    fills of the frames around it, outermost first, then its own. Empty for a
    frame that paints the canvas, which covers what is around it."""
    bodies: dict[tuple[int, ...], tuple[str, ...]] = {}
    found: dict[int, list[tuple[str, ...]]] = {}
    for frame in scene.frames:  # each after the frame around it
        fills = {c.fill for c in frame.commands if isinstance(c, DrawRect)}
        if Paint.PAPER in fills and Paint.FILL not in fills:
            body = ()
        else:
            body = bodies.get(frame.key[:-1], ()) + (scene.looks[frame.look].fill.mode(mode),)
        bodies[frame.key] = body
        if body not in found.setdefault(frame.look, []):
            found[frame.look].append(body)
    return found


def _checks(look: ShapeStyle | EdgeStyle, mode: ColourMode,
            bodies: Sequence[tuple[str, ...]] = ()) -> list[_Check]:
    """``bodies`` holds what a frame's look is painted on; other shapes have
    only their own fill."""
    out = []
    if isinstance(look, ShapeStyle):
        header = look.header_fill.mode(mode)
        for body in bodies or [(look.fill.mode(mode),)]:
            for role, style in look.texts:
                strong = role in (TextRole.TITLE, TextRole.HEADING)
                banded = strong and header != _NONE
                out.append(_Check(f"{role.value} text", style.colour.mode(mode),
                                  (*body, header) if strong else body,
                                  text_minimum(style.size_px, style.weight),
                                  f"{role.value}_colour", "ink",
                                  "header" if banded else "fill" if body else "canvas surface"))
        return out
    backing = look.label_backing.mode(mode)
    out.append(_Check("label text", look.label.colour.mode(mode), (backing,),
                      text_minimum(look.label.size_px, look.label.weight), "label_colour", "ink",
                      "label backing" if backing != _NONE else "canvas surface"))
    if look.result is not None:
        out.append(_Check("result text", look.result.colour.mode(mode), (backing,),
                          text_minimum(look.result.size_px, look.result.weight), "result_colour", "line",
                          "label backing" if backing != _NONE else "canvas surface"))
    out.append(_Check("relationship line", look.stroke.mode(mode), (), 3.0, "stroke",
                      "line", "canvas surface"))
    out.append(_Check("arrowhead", look.head.mode(mode), (), 3.0, "head", "line",
                      "canvas surface"))
    return out


def _headless_looks(scene: Scene) -> frozenset[int]:
    """The looks, by index, that only lines without a head draw. Without
    ``Scene.looks`` every line has the palette's one edge look."""
    lines = [(edge.look, edge.head) for edge in scene.edges]
    if scene.key is not None:
        lines += [(entry.look, entry.sample.head) for entry in scene.key.entries
                  if isinstance(entry.sample, SceneKeyLine)]
    if not scene.looks:
        lines = [(_PALETTE_EDGE, head) for _, head in lines]
    return frozenset({look for look, _ in lines} - {look for look, head in lines if head is not None})


def _sample_looks(scene: Scene) -> frozenset[int]:
    """The looks, by index, that only samples of the key draw."""
    if scene.key is None:
        return frozenset()
    drawn = {item.look for item in (*scene.frames, *scene.nodes, *scene.edges)}
    return frozenset({entry.look for entry in scene.key.entries if entry.sample is not None} - drawn)


def _title_check(look: ShapeStyle, mode: ColourMode) -> _Check:
    """The diagram title sits on the canvas, not on a shape's fill."""
    style = look.text(TextRole.TITLE)
    return _Check("diagram title", style.colour.mode(mode), (),
                  text_minimum(style.size_px, style.weight), "title_colour", "ink",
                  "canvas surface")


def _key_check(look: ShapeStyle, mode: ColourMode) -> _Check:
    """The key's labels sit on the canvas too."""
    style = look.text(TextRole.LABEL)
    return _Check("diagram key text", style.colour.mode(mode), (),
                  text_minimum(style.size_px, style.weight), "label_colour", "ink",
                  "canvas surface")


def _cited(look: ShapeStyle | EdgeStyle, config: ProjectConfig, mode: ColourMode,
           check: _Check) -> tuple[str, Span | None]:
    """The name and place of what gave ``mode`` the checked colour: the
    winning setting (even one that names a palette token), else the mode's
    palette value. A hand-built look's own colour has no place."""
    span = _look_span(look.sources, mode, check.key)
    palette = config.dark if mode is ColourMode.DARK else config.light
    if span is None and check.fg == getattr(palette, check.token):
        return _legacy_span(config, mode, check.token)
    return check.key, span


def contrast(scene: Scene, config: ProjectConfig) -> tuple[Diagnostic, ...]:
    """Contrast findings (CONFIG) for every look and mode, deduplicated by
    location and mode. Text is measured against its backdrop composited
    over the canvas surface, a frame's heading with the fills of the frames
    around it too; lines and the heads they have against the surface. Outlines
    are not checked. Legacy palettes are checked as one look. A finding is at
    the setting that gave its mode the colour, else at the mode's palette
    value. A diagram title in the default colour is reported at the title,
    and the key's text at the key if its palette ink has no location."""
    canvas_ = canvas(scene, config)
    found: dict[tuple, Diagnostic] = {}
    looks: Sequence[ShapeStyle | EdgeStyle] = scene.looks
    legacy = not looks
    if legacy:
        looks = _palette_looks(config)
    headless, samples = _headless_looks(scene), _sample_looks(scene)
    for mode in MODES:
        # The surface is opaque by contract (D17); composite over white if not.
        surface = _backdrop((1.0, 1.0, 1.0), canvas_.surface.mode(mode))
        bodies = {} if legacy else _frame_bodies(scene, mode)
        for index, look in enumerate(looks):
            titled = scene.title is not None and not legacy and index == scene.title.look
            keyed = scene.key is not None and not legacy and index == scene.key.look
            for check in ([_title_check(look, mode)] if titled else
                          [_key_check(look, mode)] if keyed else
                          _checks(look, mode, bodies.get(index, ()))):
                if check.fg == _NONE or (check.key == "head" and index in headless):
                    continue
                if index in samples and check.key not in ("stroke", "head"):
                    continue  # a sample has no text
                back = _backdrop(surface, *check.layers)
                measured = ratio(_over(check.fg, back), back)
                if measured + 1e-9 >= check.minimum:
                    continue
                dotted, span = _cited(look, config, mode, check)
                fix = "Choose a colour with more contrast, or set contrast_check."
                if titled:
                    span = _look_span(look.sources, mode, check.key) or scene.title.span
                    fix = ("Set colour under [title] to one with more contrast, or set "
                           "contrast_check.")
                elif keyed:
                    span = span or scene.key.span
                    fix = (f"Set ink under [{mode.value}] to one with more contrast, or set "
                           "contrast_check.")
                key = (dotted, span, mode, check.what)
                if key in found:
                    continue
                found[key] = Diagnostic(
                    Code.CONFIG,
                    f"{check.what.capitalize()} contrast is {measured:.2f}:1 against the "
                    f"{check.against} in {mode.value} mode; it needs {check.minimum:g}:1.",
                    Stage.CONFIG, span=span, option=None if span else dotted,
                    fix=fix)
    return tuple(found.values())


_PALETTE_EDGE = 1  # where ``_palette_looks`` has its edge look


def _palette_looks(config: ProjectConfig) -> list[ShapeStyle | EdgeStyle]:
    """The legacy palette as one shape and one edge look, for contrast."""
    from ._style import TextStyle

    def pair(key: str) -> ModeColour:
        return ModeColour(getattr(config.light, key), getattr(config.dark, key))

    none = ModeColour(_NONE, _NONE)
    title = TextStyle(DEFAULT_FONT, config.title_px, 700, pair("ink"))
    label = TextStyle(DEFAULT_FONT, config.label_px, 400, pair("ink"))
    shape = ShapeStyle(pair("fill"), pair("line"), none, pair("line"), 2, 0, (), None,
                       ((TextRole.TITLE, title),))
    edge = EdgeStyle(pair("line"), pair("line"), none, 2, (), 10, HeadStyle.FILLED, 0, label)
    return [shape, edge]


__all__ = ["DEFAULT_HOOK", "SchemeHook", "Slot", "Usage", "canvas", "colour",
           "contrast", "css_string", "hook_problems", "ratio", "slots", "stylesheet",
           "text_minimum"]
