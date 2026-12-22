"""Serialise a laid-out :class:`~dsl_diagram.model.Scene` as self-contained SVG.

Spec section M. This module is pure serialisation: it never moves geometry.
Every coordinate in the output comes from the scene unchanged, except that a
stroked ``DrawRect`` (whose ``rect`` is the outer bound including the stroke)
is drawn inset by half its stroke width (C3 ``inset``, possibly ``.5``), so
the painted stroke ends exactly on the outer bound.

The XML follows the measured sketches in ``docs/examples``: one background
rectangle, the diagram's title if it has one (a ``text`` per line),
frame and node commands as direct children in paint order, then
one ``<g data-edge="N">`` per message in ordinal order holding the shaft
(a ``polyline``, or a ``path`` of lines and circular arcs when a turn is
rounded), the head if the line has one (a ``polygon``, or an even-odd
``path`` ring when hollow), an optional label backing ``rect`` and a ``text``
of ``tspan`` label lines. Arcs come from the scene's ``radii``; turn ends stay
integers. The dashes of a line without a head are scaled to end at the box.
The diagram's key comes last: a thin rule, then per entry a sample (a ``rect``,
or a ``<g class="sample">`` without ``data-edge``) or a term, if it has one, and
a ``text`` per line. A group's heading comes before its first entry.

Colours come from ``_svg_style`` (C5): every painted element carries its
look's slot class ``k<n>`` and its paint-token classes. Stroke widths, font
sizes and weights are scoped classes as well as attributes, so host CSS
cannot change measured geometry (G15).

All IDs and selectors are derived from a prefix that injectively encodes the
host's instance key, so several diagrams can share one HTML page.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from . import _svg_style
from ._strokes import drawn_length, fitted_dash, inset, turn_arc, turn_room
from ._style import ColourMode, EdgeStyle, ShapeStyle, TextRole
from ._svg_style import DEFAULT_HOOK, SchemeHook, Usage
from ._xml import escape as _escape
from ._xml import number, xml_char_ok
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
    Point,
    ProjectConfig,
    Role,
    Scene,
    SceneEdge,
    SceneKey,
    SceneKeyLine,
    SceneTitle,
    Spacing,
    Span,
    Stage,
)

__all__ = ["SchemeHook", "instance_prefix", "render_svg", "with_faces"]

SVG_NS = "http://www.w3.org/2000/svg"
_DEFAULT_WIDTH = Spacing().stroke
_ROLE_CLASS = {Role.NODE: "box", Role.TRANSIT: "port", Role.CONTAINER: "frame"}
_OWNER_ROLE = {"frame": TextRole.HEADING, "box": TextRole.TITLE, "port": TextRole.TITLE}


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def _int(value: object, what: str) -> str:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{what} must be an int, not {value!r}")
    return str(value)


def _points(points: Sequence[Point], what: str, minimum: int) -> str:
    if len(points) < minimum:
        raise ValueError(f"{what} needs at least {minimum} points")
    return " ".join(f"{_int(x, what)},{_int(y, what)}" for x, y in points)


def _dash(dash: Sequence[int], what: str, fit: float | None = None) -> str:
    """The dash pattern, scaled to a line of length ``fit`` if there is one."""
    if not dash:
        return ""
    for value in dash:
        _int(value, what)
        if value <= 0:
            raise ValueError(f"{what} dash lengths must be positive")
    drawn = map(str, dash)
    if fit is not None:
        drawn = (f"{value:.6f}".rstrip("0").rstrip(".") for value in fitted_dash(dash, fit))
    return f' stroke-dasharray="{" ".join(drawn)}"'


def _paint(value: object) -> str:
    return Paint(value).value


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


@dataclass
class _Writer:
    scene: Scene
    span: Span | None = None  # the item being written, for ESCAPE
    widths: set[int] = field(default_factory=set)
    sizes: set[int] = field(default_factory=set)
    weights: set[int] = field(default_factory=set)
    paints: set[str] = field(default_factory=set)

    def look(self, index: int) -> ShapeStyle | EdgeStyle | None:
        _int(index, "look")
        looks = self.scene.looks
        if not looks:
            if index != 0:
                raise ValueError(f"look {index} given but the scene has no looks")
            return None
        if not 0 <= index < len(looks):
            raise ValueError(f"look {index} is outside Scene.looks")
        return looks[index]

    def width(self, explicit: int | None, look: int) -> int:
        if explicit is not None:
            value = explicit
        else:
            found = self.look(look)
            value = found.stroke_width if found is not None else _DEFAULT_WIDTH
        _int(value, "stroke width")
        if value < 0:
            raise ValueError("stroke width must not be negative")
        self.widths.add(value)
        return value

    def literal(self, text: str, what: str = "text") -> str:
        """Escape author text; text XML cannot hold is ESCAPE at the item."""
        try:
            return _escape(text, what)
        except ValueError:
            bad = next(c for c in text if not xml_char_ok(c))
            raise DiagramError(Diagnostic(
                Code.ESCAPE, f"The {what} contains U+{ord(bad):04X}, which SVG cannot hold.",
                Stage.RENDER, span=self.span, option=None if self.span else what,
                fix="Remove the control character from the text.")) from None

    def usage(self) -> Usage:
        return Usage(frozenset(self.widths), frozenset(self.sizes), frozenset(self.weights),
                     frozenset(self.paints))

    def paint_class(self, prop: str, token: object) -> str:
        name = f"{prop}-{_paint(token)}"
        self.paints.add(name)
        return name

    # -- commands ----------------------------------------------------------

    def rect(self, command: DrawRect, owner: str, look: int) -> str:
        r = command.rect
        for name in ("x", "y", "width", "height"):
            _int(getattr(r, name), f"rect {name}")
        classes = [owner, f"k{look}", self.paint_class("fill", command.fill),
                   self.paint_class("stroke", command.stroke)]
        if command.stroke == Paint.NONE:
            self.look(look)
            pad = 0
        else:
            w = self.width(command.width, look)
            classes.append(f"w{w}")
            pad = inset(w) if w else 0
        width, height = r.width - 2 * pad, r.height - 2 * pad
        if width <= 0 or height <= 0:
            raise ValueError(f"rect {r} is too small for its stroke")
        radius = _int(command.radius, "radius")
        if command.radius and command.flat_bottom:
            outline = _flat_bottom(r.x + pad, r.y + pad, width, height, command.radius)
            return f'<path class="{" ".join(classes)}" d="{outline}"{_dash(command.dash, "rect")}/>'
        rx = f' rx="{radius}"' if command.radius else ""
        return (
            f'<rect class="{" ".join(classes)}"'
            f' x="{number(r.x + pad)}" y="{number(r.y + pad)}"'
            f' width="{number(width)}" height="{number(height)}"'
            f'{rx}{_dash(command.dash, "rect")}/>'
        )

    def line(self, command: DrawLine, look: int) -> str:
        w = self.width(command.width, look)
        stroke = self.paint_class("stroke", command.stroke)
        return (
            f'<path class="divider k{look} {stroke} w{w}"'
            f' d="{_path(command.points, "line")}"{_dash(command.dash, "line")}/>'
        )

    def polygon(self, command: DrawPolygon, look: int) -> str:
        self.look(look)
        fill = self.paint_class("fill", command.fill)
        return (
            f'<polygon class="k{look} {fill}"'
            f' points="{_points(command.points, "polygon", 3)}"/>'
        )

    def text_attributes(self, command: DrawText, role: TextRole, look: int) -> tuple[str, str]:
        _int(command.width, "text width")
        size = int(_int(command.size_px, "text size"))
        if size <= 0:
            raise ValueError("text size must be positive")
        weight = 700 if command.bold else 400
        self.sizes.add(size)
        self.weights.add(weight)
        role = TextRole(command.role) if command.role is not None else role
        fill = self.paint_class("fill", command.fill)
        classes = f"k{look} r-{role.value} {fill} s{size} b{weight}"
        attributes = (
            f' x="{_int(command.x, "text x")}" y="{_int(command.y, "text y")}"'
            f' text-anchor="{Anchor(command.anchor).value}"'
            f' font-size="{size}" font-weight="{weight}"'
        )
        return classes, attributes

    def text(self, command: DrawText, owner: str, look: int) -> str:
        self.look(look)
        kind = "title" if command.bold else "text"
        classes, attributes = self.text_attributes(command, _OWNER_ROLE[owner], look)
        return f'<text class="{kind} {classes}"{attributes}>{self.literal(command.text)}</text>'

    def command(self, command: Command, owner: str, look: int) -> str:
        if isinstance(command, DrawRect):
            return self.rect(command, owner, look)
        if isinstance(command, DrawLine):
            return self.line(command, look)
        if isinstance(command, DrawPolygon):
            return self.polygon(command, look)
        if isinstance(command, DrawText):
            return self.text(command, owner, look)
        raise TypeError(f"unsupported paint command {type(command).__name__}")

    def title(self, title: SceneTitle) -> list[str]:
        """One ``text`` per line: a space between ``tspan`` lines would count
        towards a centred line's width and push it off centre."""
        self.look(title.look)
        out = []
        for line in title.lines:
            classes, attributes = self.text_attributes(line, TextRole.TITLE, title.look)
            out.append(f'<text class="diagram-title {classes}"{attributes}>{self.literal(line.text)}</text>')
        return out

    def key(self, key: SceneKey) -> list[str]:
        """The rule, then each entry's sample or term and its label, one
        ``text`` per line, after the heading of a group it starts. Samples take
        the look of what they stand for."""
        out = [self.rect(key.rule, "rule", key.look)]

        def text(lines: Sequence[DrawText]) -> None:
            for line in lines:
                classes, attributes = self.text_attributes(line, TextRole.LABEL, key.look)
                out.append(f'<text class="diagram-key {classes}"{attributes}>'
                           f"{self.literal(line.text)}</text>")

        groups = {group.start: group for group in key.groups}
        for n, entry in enumerate(key.entries):
            if n in groups:
                self.span = groups[n].span
                text(groups[n].heading)
            self.span = entry.span
            if isinstance(entry.sample, SceneKeyLine):
                out.append(self.line_sample(entry.sample, entry.look))
            elif entry.sample is not None:
                out.append(self.rect(entry.sample, "sample", entry.look))
            text(entry.label if entry.term is None else (entry.term, *entry.label))
        return out

    def line_sample(self, sample: SceneKeyLine, look: int) -> str:
        self.line_paints(sample.head is not None)
        w = self.width(sample.width, look)
        shaft = _shaft(sample.shaft, sample.dash, (), w, sample.head is not None)
        return f'<g class="sample k{look}">{shaft}{_head(sample.head, sample.head_inner)}</g>'

    def line_paints(self, headed: bool) -> None:
        self.paints.update(("stroke-line", "fill-none", *(("fill-line",) if headed else ())))

    def edge(self, edge: SceneEdge) -> str:
        self.line_paints(edge.head is not None)
        key = _int(edge.key, "edge key")
        look = edge.look
        self.look(look)
        attributes = [
            f'class="message k{look}" data-edge="{key}"',
            f'data-source="{_escape(edge.source, "edge source")}"',
            f'data-target="{_escape(edge.target, "edge target")}"',
        ]
        if edge.via is not None:
            attributes.append(f'data-via="{_escape(edge.via, "edge via")}"')
        w = self.width(edge.width, look)
        parts = [_shaft(edge.shaft, edge.dash, edge.radii, w, edge.head is not None),
                 _head(edge.head, edge.head_inner)]
        if edge.backing:
            r = edge.label_rect
            parts.append(f'<rect class="backing" x="{_int(r.x, "backing x")}"'
                         f' y="{_int(r.y, "backing y")}" width="{_int(r.width, "backing")}"'
                         f' height="{_int(r.height, "backing")}"/>')
        if edge.label:
            lines = []
            for line in edge.label:
                classes, attrs = self.text_attributes(line, TextRole.LABEL, look)
                lines.append(f'<tspan class="{classes}"{attrs}>{self.literal(line.text)}</tspan>')
            parts.append(f'<text class="label">{" ".join(lines)}</text>')
        return f"<g {' '.join(attributes)}>{''.join(parts)}</g>"


def _flat_bottom(x: float, y: float, width: float, height: float, radius: int) -> str:
    """The path of a rectangle whose upper corners alone are rounded."""
    left, right, bottom, turn = map(number, (x, x + width, y + height, y + radius))
    arc = f"A{radius} {radius} 0 0 1"
    return (f"M{left} {bottom}V{turn}{arc} {number(x + radius)} {number(y)}"
            f"H{number(x + width - radius)}{arc} {right} {turn}V{bottom}Z")


def _path(points: Sequence[Point], what: str) -> str:
    if len(points) < 2:
        raise ValueError(f"{what} needs at least 2 points")
    head, *rest = points
    return f"M{_int(head[0], what)} {_int(head[1], what)}" + "".join(
        f"L{_int(x, what)} {_int(y, what)}" for x, y in rest
    )


def _shaft(shaft: Sequence[Point], dash: Sequence[int], radii: Sequence[int], w: int,
           headed: bool) -> str:
    """The shaft: a polyline, or a path when a turn is rounded. Without a
    head to end it, its last dash does."""
    points = _points(shaft, "shaft", 2)
    radii = _radii(shaft, radii)
    dashes = _dash(dash, "shaft", None if headed else drawn_length(shaft, radii))
    if not any(radii):
        return f'<polyline class="shaft stroke-line fill-none w{w}" points="{points}"{dashes}/>'
    return (f'<path class="shaft stroke-line fill-none w{w}"'
            f' d="{_shaft_d(shaft, radii)}"{dashes}/>')


def _head(head: Sequence[Point] | None, inner: Sequence[tuple[float, float]] | None) -> str:
    """The arrowhead: a polygon, or an even-odd ring when hollow. Nothing for
    a line without one."""
    if head is None:
        return ""
    if inner is not None:
        return f'<path class="head hollow fill-line" d="{_ring(head)} {_ring(inner)}"/>'
    return f'<polygon class="head fill-line" points="{_points(head, "head", 3)}"/>'


def _radii(shaft: Sequence[Point], radii: Sequence[int]) -> tuple[int, ...]:
    """Checked turn radii, one per interior vertex; empty squares them all.
    Each radius fits its turn's room (``_strokes.turn_room``)."""
    room = turn_room(tuple(shaft))
    if not radii:
        return (0,) * len(room)
    if len(radii) != len(room):
        raise ValueError(f"shaft has {len(room)} turns but {len(radii)} radii")
    for r, most in zip(radii, room):
        _int(r, "turn radius")
        if not 0 <= r <= most:
            raise ValueError(f"turn radius {r} is outside 0..{most}")
    return tuple(radii)


def _shaft_d(shaft: Sequence[Point], radii: Sequence[int]) -> str:
    """Lines to each turn and a circular arc around each rounded one. A
    line that would not move is left out."""
    out = [f"M{shaft[0][0]} {shaft[0][1]}"]
    at = shaft[0]

    def line(p: Point) -> None:
        nonlocal at
        if p != at:
            out.append(f"L{p[0]} {p[1]}")
            at = p

    for i, r in enumerate(radii, 1):
        if not r:
            line(shaft[i])
            continue
        start, end, sweep = turn_arc(shaft[i - 1], shaft[i], shaft[i + 1], r)
        line(start)
        out.append(f"A{r} {r} 0 0 {sweep} {end[0]} {end[1]}")
        at = end
    line(shaft[-1])
    return "".join(out)


def _ring(points: Sequence[tuple[float, float]]) -> str:
    if len(points) != 3:
        raise ValueError("a head ring needs 3 points")
    first, *rest = points
    return (f"M{number(first[0], 'head')} {number(first[1], 'head')}"
            + "".join(f"L{number(x, 'head')} {number(y, 'head')}" for x, y in rest) + "Z")


def _title(node_or_id: object, scene: Scene) -> str:
    node = next((n for n in scene.nodes if n.id == node_or_id), None)
    if node is None:
        return str(node_or_id)
    texts = [c for c in node.commands if isinstance(c, DrawText)]
    titled = [c.text for c in texts if (c.role or TextRole.TITLE) is TextRole.TITLE]
    return " ".join(titled or [c.text for c in texts[:1]]) or node.id


def _sentence(text: str) -> str:
    return text if text.endswith((".", "!", "?")) else text + "."


def describe(scene: Scene) -> str:
    """The diagram's title, then the relationships in ordinal order, from
    literal titles and labels: ``Login. 1. Client to Server: Sends request.``
    (G15, for ``aria-describedby``). A numbered label's own ``N.`` prefix is
    not repeated. A line without a head has no direction: ``1. Client and
    Server: Shares a cache.`` A result follows its message: ``Returns Order
    ID.`` The key comes last: ``Key: solid arrow: Request.`` In it a heading
    is a sentence, a term is ``PGN: Portable Game Notation.`` and a note
    stands alone."""
    parts = [_sentence(scene.title.text)] if scene.title is not None else []
    for edge in sorted(scene.edges, key=lambda e: e.key):
        label = " ".join(line.text for line in edge.label if line.role is not TextRole.RESULT).strip()
        label = label.removeprefix(f"{edge.key}. ").strip()
        via = f" via {_title(edge.via, scene)}" if edge.via is not None else ""
        joint = "to" if edge.head is not None else "and"
        sentence = f"{edge.key}. {_title(edge.source, scene)} {joint} {_title(edge.target, scene)}{via}"
        sentence += f": {label}" if label else ""
        parts.append(_sentence(sentence))
        if edge.result is not None:
            parts.append(_sentence(f"Returns {edge.result}"))
    if scene.key is not None:
        parts += _describe_key(scene.key)
    return " ".join(parts)


def _describe_key(key: SceneKey) -> list[str]:
    headings = {group.start: group.text for group in key.groups}
    parts: list[str] = []
    for n, entry in enumerate(key.entries):
        if n in headings:
            parts.append(_sentence(headings[n]))
        lead = entry.term.text if entry.term is not None else entry.words
        if entry.sample is not None and parts:  # after "Key: " it is no sentence start
            lead = lead[0].upper() + lead[1:]
        parts.append(_sentence(f"{lead}: {entry.text}" if lead else entry.text))
    return [f"Key: {parts[0]}", *parts[1:]]


def _alt_error(message: str, fix: str) -> DiagramError:
    return DiagramError(Diagnostic(Code.ALT, message, Stage.HOST, option="alt", fix=fix))


def render_svg(
    scene: Scene,
    config: ProjectConfig,
    *,
    alt: str,
    instance: str,
    mode: ColourMode | str | None = None,
    hook: SchemeHook = DEFAULT_HOOK,
    aliases: Mapping[str, str] | None = None,
) -> str:
    """Serialise ``scene`` with its looks (or ``config``'s palettes).

    ``alt`` becomes the accessible name; ``instance`` is the page-unique key
    from which every ID and selector is derived. ``mode`` (default: the
    project's) selects auto, light or dark colours; ``hook`` names the host
    attribute that forces a scheme on ``auto`` figures; ``aliases`` maps font
    keys to delivered ``@font-face`` aliases (G05). Raises DiagramError (ALT)
    for blank alt text and (CONFIG) for a malformed colour.
    """
    if not isinstance(alt, str) or not alt.strip():
        raise _alt_error("The diagram needs nonblank alt text describing its flow.",
                         "Supply alt text from the host.")
    bad = next((c for c in alt if not xml_char_ok(c)), None)
    if bad is not None:
        raise _alt_error(f"The alt text contains U+{ord(bad):04X}, which SVG cannot hold.",
                         "Remove control characters from the alt text.")
    mode = ColourMode(config.mode if mode is None else mode)
    problems = _svg_style.hook_problems(hook)
    if problems:
        raise ValueError("; ".join(message for _, message in problems))
    prefix = instance_prefix(instance)
    width = _int(scene.width, "scene width")
    height = _int(scene.height, "scene height")
    if scene.width <= 0 or scene.height <= 0:
        raise ValueError("scene size must be positive")
    writer = _Writer(scene)
    body = []
    if scene.title is not None:
        writer.span = scene.title.span
        body += writer.title(scene.title)
    for frame in scene.frames:
        writer.span = frame.span
        body += [writer.command(c, "frame", frame.look) for c in frame.commands]
    for node in scene.nodes:
        writer.span = node.span
        owner = _ROLE_CLASS.get(Role(node.role), "box")
        body += [writer.command(c, owner, node.look) for c in node.commands]
    for edge in sorted(scene.edges, key=lambda e: e.key):
        writer.span = edge.span
        body.append(writer.edge(edge))
    if scene.key is not None:
        writer.span = scene.key.span
        body += writer.key(scene.key)
    writer.span = None
    description = describe(scene)
    desc_id = f"{prefix}-desc"
    style = _svg_style.stylesheet(prefix, scene, config, mode=mode, hook=hook,
                                  usage=writer.usage(), aliases=aliases,
                                  size=(scene.width, scene.height))
    title_id = f"{prefix}-title"
    out = [
        (f'<svg xmlns="{SVG_NS}" id="{prefix}" width="{width}" height="{height}"'
         f' viewBox="0 0 {width} {height}" role="img" aria-labelledby="{title_id}"'
         + (f' aria-describedby="{desc_id}"' if description else "")
         + f' data-mode="{mode.value}">'),
        f'<title id="{title_id}">{_escape(alt, "alt text")}</title>',
        *([f'<desc id="{desc_id}">{writer.literal(description, "description")}</desc>']
          if description else []),
        f"<style>\n{style}\n</style>",
        (f'<rect width="{width}" height="{height}"'
         ' style="stroke:none;fill:var(--background)"/>'),
        *body,
        "</svg>",
    ]
    return "\n".join(out) + "\n"


def with_faces(svg: str, face_css: str) -> str:
    """Insert a delivered ``@font-face`` block (G05 ``face_css``) as its own
    ``<style>`` directly after ``<title>``. An empty block leaves ``svg``
    unchanged. ``face_css`` must contain no ``<`` (G05 guarantees this)."""
    if not face_css:
        return svg
    if "<" in face_css or ">" in face_css:
        raise ValueError("face CSS must not contain markup")
    marker = "</title>\n"
    index = svg.index(marker) + len(marker)
    return f"{svg[:index]}<style>\n{face_css}\n</style>\n{svg[index:]}"
