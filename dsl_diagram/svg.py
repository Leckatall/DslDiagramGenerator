"""Serialise a laid-out :class:`~dsl_diagram.model.Scene` as self-contained SVG.

Spec section M. This module is pure serialisation: it never moves geometry.
Every coordinate in the output comes from the scene unchanged, except that a
stroked ``DrawRect`` (whose ``rect`` is the outer bound including the stroke)
is drawn as an SVG ``rect`` inset by half the stroke width, so the painted
stroke ends exactly on the outer bound.

The XML follows the measured sketches in ``docs/examples``: one background
rectangle, frame and node commands as direct children in paint order, then
one ``<g data-edge="N">`` per message in ordinal order holding the shaft
``polyline``, the head ``polygon`` and a ``text`` of ``tspan`` label lines.

All IDs and selectors are derived from a prefix that injectively encodes the
host's instance key, so several diagrams can share one HTML page.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence

from .model import (
    Anchor,
    Code,
    Command,
    Diagnostic,
    DiagramError,
    DrawLine,
    DrawPolygon,
    DrawRect,
    DrawText,
    Paint,
    Palette,
    Point,
    ProjectConfig,
    Role,
    Scene,
    SceneEdge,
    Spacing,
    Stage,
)

__all__ = ["instance_prefix", "render_svg"]

SVG_NS = "http://www.w3.org/2000/svg"
STROKE = Spacing().stroke
_COLOUR = re.compile(r"#[0-9A-Fa-f]{6}")
_PALETTE_KEYS = ("paper", "fill", "ink", "line")
_ROLE_CLASS = {Role.NODE: "box", Role.TRANSIT: "port", Role.CONTAINER: "frame"}


# ---------------------------------------------------------------------------
# Escaping and validation
# ---------------------------------------------------------------------------


def _xml_char_ok(ch: str) -> bool:
    code = ord(ch)
    return (
        code in (0x9, 0xA, 0xD)
        or 0x20 <= code <= 0xD7FF
        or 0xE000 <= code <= 0xFFFD
        or 0x10000 <= code <= 0x10FFFF
    )


def _check_chars(text: str, what: str) -> str:
    if not isinstance(text, str):
        raise TypeError(f"{what} must be a string, not {type(text).__name__}")
    bad = next((c for c in text if not _xml_char_ok(c)), None)
    if bad is not None:
        raise ValueError(f"{what} contains U+{ord(bad):04X}, which XML cannot hold")
    return text


def _escape(text: str, what: str = "text") -> str:
    """XML-escape once, for both character data and quoted attributes."""
    _check_chars(text, what)
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&#39;")
    )


def _int(value: object, what: str) -> str:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{what} must be an int, not {value!r}")
    return str(value)


def _points(points: Sequence[Point], what: str, minimum: int) -> str:
    if len(points) < minimum:
        raise ValueError(f"{what} needs at least {minimum} points")
    return " ".join(f"{_int(x, what)},{_int(y, what)}" for x, y in points)


def _dash(dash: Sequence[int], what: str) -> str:
    if not dash:
        return ""
    for value in dash:
        _int(value, what)
        if value <= 0:
            raise ValueError(f"{what} dash lengths must be positive")
    return f' stroke-dasharray="{" ".join(str(v) for v in dash)}"'


def _paint(value: object) -> str:
    return Paint(value).value


def _css_string(text: str) -> str:
    """A double-quoted CSS string. Everything outside ``[A-Za-z0-9 _-]`` is a
    hex escape, so the result cannot close the string, the rule or the
    ``<style>`` element and needs no XML escaping."""
    _check_chars(text, "font family")
    out = []
    for ch in text:
        if ch.isascii() and (ch.isalnum() or ch in " _-"):
            out.append(ch)
        else:
            out.append(f"\\{ord(ch):x} ")
    return '"' + "".join(out) + '"'


def _palette(palette: Palette, name: str, config: ProjectConfig) -> Palette:
    for key in _PALETTE_KEYS:
        value = getattr(palette, key)
        if not isinstance(value, str) or not _COLOUR.fullmatch(value):
            dotted = f"{name}.{key}"
            raise DiagramError(
                Diagnostic(
                    Code.CONFIG,
                    f"{dotted} must be a colour written #RRGGBB, not {value!r}",
                    Stage.CONFIG,
                    span=config.value_spans.get(dotted),
                    fix="Write six hexadecimal digits after #.",
                    option=None if config.value_spans.get(dotted) else dotted,
                )
            )
    return palette


def instance_prefix(instance: str) -> str:
    """Encode an instance key injectively as an XML ID and CSS identifier.

    Only ``[a-z0-9]`` pass through; every other code point, including
    uppercase letters, ``-`` and ``_``, becomes ``_<hex>_``. The result never
    contains ``-`` after the leading ``dsl-``, so derived IDs such as
    ``<prefix>-title`` cannot equal another instance's prefix, and distinct
    keys stay distinct even under case-insensitive matching.
    """
    if not isinstance(instance, str):
        raise TypeError("instance must be a string")
    out = []
    for ch in instance:
        if ch.isascii() and (ch.islower() or ch.isdigit()):
            out.append(ch)
        else:
            out.append(f"_{ord(ch):x}_")
    return "dsl-" + "".join(out)


# ---------------------------------------------------------------------------
# Serialisation
# ---------------------------------------------------------------------------


def _style(prefix: str, config: ProjectConfig) -> str:
    light = _palette(config.light, "light", config)
    dark = _palette(config.dark, "dark", config)
    root = f"#{prefix}"

    def variables(palette: Palette) -> str:
        return ";".join(f"--{key}:{getattr(palette, key)}" for key in _PALETTE_KEYS)

    rules = [
        f"{root} {{{variables(light)}}}",
        f"@media (prefers-color-scheme:dark) {{{root} {{{variables(dark)}}}}}",
        (f"{root} text {{font-family:{_css_string(config.font)},sans-serif;"
        "font-kerning:none;font-variant-ligatures:none;"
        'font-feature-settings:"kern" 0,"liga" 0;fill:var(--ink)}'),
        (f"{root} rect, {root} path, {root} polyline "
        f"{{stroke:var(--line);stroke-width:{STROKE};fill:none}}"),
        f"{root} polygon {{stroke:none;fill:var(--line)}}",
    ]
    for token in Paint:
        value = "none" if token is Paint.NONE else f"var(--{token.value})"
        rules.append(f"{root} .fill-{token.value} {{fill:{value}}}")
        rules.append(f"{root} .stroke-{token.value} {{stroke:{value}}}")
    return "\n".join(rules)


def _rect(command: DrawRect, owner: str) -> str:
    r = command.rect
    for name in ("x", "y", "width", "height"):
        _int(getattr(r, name), f"rect {name}")
    stroke = _paint(command.stroke)
    inset = 0 if stroke == Paint.NONE else STROKE // 2
    width, height = r.width - 2 * inset, r.height - 2 * inset
    if width <= 0 or height <= 0:
        raise ValueError(f"rect {r} is too small for its stroke")
    radius = _int(command.radius, "radius")
    rx = f' rx="{radius}"' if command.radius else ""
    return (
        f'<rect class="{owner} fill-{_paint(command.fill)} stroke-{stroke}"'
        f' x="{r.x + inset}" y="{r.y + inset}" width="{width}" height="{height}"'
        f'{rx}{_dash(command.dash, "rect")}/>'
    )


def _path(points: Sequence[Point], what: str) -> str:
    if len(points) < 2:
        raise ValueError(f"{what} needs at least 2 points")
    head, *rest = points
    d = f"M{_int(head[0], what)} {_int(head[1], what)}" + "".join(
        f"L{_int(x, what)} {_int(y, what)}" for x, y in rest
    )
    return d


def _line(command: DrawLine) -> str:
    return (
        f'<path class="divider stroke-{_paint(command.stroke)}"'
        f' d="{_path(command.points, "line")}"{_dash(command.dash, "line")}/>'
    )


def _polygon(command: DrawPolygon) -> str:
    return (
        f'<polygon class="fill-{_paint(command.fill)}"'
        f' points="{_points(command.points, "polygon", 3)}"/>'
    )


def _text_attributes(command: DrawText) -> str:
    _int(command.width, "text width")
    if command.size_px <= 0:
        raise ValueError("text size must be positive")
    return (
        f' x="{_int(command.x, "text x")}" y="{_int(command.y, "text y")}"'
        f' text-anchor="{Anchor(command.anchor).value}"'
        f' font-size="{_int(command.size_px, "text size")}"'
        f' font-weight="{700 if command.bold else 400}"'
    )


def _text(command: DrawText) -> str:
    kind = "title" if command.bold else "text"
    return (
        f'<text class="{kind} fill-{_paint(command.fill)}"'
        f"{_text_attributes(command)}>{_escape(command.text)}</text>"
    )


def _command(command: Command, owner: str) -> str:
    if isinstance(command, DrawRect):
        return _rect(command, owner)
    if isinstance(command, DrawLine):
        return _line(command)
    if isinstance(command, DrawPolygon):
        return _polygon(command)
    if isinstance(command, DrawText):
        return _text(command)
    raise TypeError(f"unsupported paint command {type(command).__name__}")


def _edge(edge: SceneEdge) -> str:
    key = _int(edge.key, "edge key")
    attributes = [
        f'class="message" data-edge="{key}"',
        f'data-source="{_escape(edge.source, "edge source")}"',
        f'data-target="{_escape(edge.target, "edge target")}"',
    ]
    if edge.via is not None:
        attributes.append(f'data-via="{_escape(edge.via, "edge via")}"')
    shaft = (
        f'<polyline class="shaft stroke-line fill-none"'
        f' points="{_points(edge.shaft, "shaft", 2)}"{_dash(edge.dash, "shaft")}/>'
    )
    head = f'<polygon class="head fill-line" points="{_points(edge.head, "head", 3)}"/>'
    lines = " ".join(
        f'<tspan class="fill-{_paint(line.fill)}"{_text_attributes(line)}>'
        f"{_escape(line.text)}</tspan>"
        for line in edge.label
    )
    label = f'<text class="label">{lines}</text>' if edge.label else ""
    return f"<g {' '.join(attributes)}>{shaft}{head}{label}</g>"


def _commands(commands: Iterable[Command], owner: str) -> list[str]:
    return [_command(command, owner) for command in commands]


def render_svg(scene: Scene, config: ProjectConfig, *, alt: str, instance: str) -> str:
    """Serialise ``scene`` with ``config``'s family and palettes.

    ``alt`` becomes the accessible name; ``instance`` is the page-unique key
    from which every ID and selector is derived. Raises DiagramError (ALT)
    for blank alt text and (CONFIG) for a malformed colour.
    """
    if not isinstance(alt, str) or not alt.strip():
        raise DiagramError(
            Diagnostic(
                Code.ALT,
                "The diagram needs nonblank alt text describing its flow.",
                Stage.HOST,
                option="alt",
                fix="Supply alt text from the host.",
            )
        )
    bad = next((c for c in alt if not _xml_char_ok(c)), None)
    if bad is not None:
        raise DiagramError(
            Diagnostic(
                Code.ALT,
                f"The alt text contains U+{ord(bad):04X}, which SVG cannot hold.",
                Stage.HOST,
                option="alt",
                fix="Remove control characters from the alt text.",
            )
        )
    prefix = instance_prefix(instance)
    width = _int(scene.width, "scene width")
    height = _int(scene.height, "scene height")
    if scene.width <= 0 or scene.height <= 0:
        raise ValueError("scene size must be positive")
    title_id = f"{prefix}-title"
    out = [
        (f'<svg xmlns="{SVG_NS}" id="{prefix}" width="{width}" height="{height}"'
        f' viewBox="0 0 {width} {height}" role="img" aria-labelledby="{title_id}">'),
        f'<title id="{title_id}">{_escape(alt, "alt text")}</title>',
        f"<style>\n{_style(prefix, config)}\n</style>",
        f'<rect width="{width}" height="{height}" style="stroke:none;fill:var(--paper)"/>',
    ]
    for frame in scene.frames:
        out += _commands(frame.commands, "frame")
    for node in scene.nodes:
        out += _commands(node.commands, _ROLE_CLASS.get(Role(node.role), "box"))
    for edge in sorted(scene.edges, key=lambda e: e.key):
        out.append(_edge(edge))
    out.append("</svg>")
    return "\n".join(out) + "\n"
