"""Bands around a finished drawing: the title above it and the key below.

``check_bands`` runs before the layout search and raises what no layout can
cure. ``add_bands`` runs on the scene a search returned: each band is measured
against the drawing's own width, the page then takes the widest of the
drawing and its bands, and room is made once, so routes, labels and turns only
move together. Trial layouts for width advice get their bands too, so the
advised size is the finished page's. Nothing here starts a search or advises
a ``wrap_px``: text in a band never changes the drawing.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from . import metrics
from ._geometry import move
from ._key import check_entries, flow_key, move_key
from ._scene import Anchor, DrawText, Point, Rect, Scene, SceneEdge, SceneTitle
from ._style import ResolvedStyles, ShapeStyle, TextRole
from .model import (
    Code,
    Diagnostic,
    DiagramError,
    Fonts,
    ProjectConfig,
    Related,
    ResolvedDiagram,
    Span,
    Stage,
    Text,
    TextBlock,
)

TITLE_GAP = 16
"""Between the title's last line box and the drawing."""

KEY_GAP = 16
"""Between the drawing and the key's rule."""


def check_bands(diagram: ResolvedDiagram, config: ProjectConfig, fonts: Fonts,
                styles: ResolvedStyles) -> None:
    """Raise what no layout can cure, before any layout runs: GLYPH, and
    WIDTH when a word of the title or an entry of the key is wider than the
    project allows, and KIND when lines that share a key entry look different.
    A drawing within the width cap then always has room for its bands, so
    width advice about the drawing holds for the finished page."""
    if diagram.title is not None:
        _check_title(diagram.title, styles.title, config, fonts)
    if diagram.key is not None:
        size = config.value_spans.get("label_px")
        for entry, word, width in check_entries(diagram.key, diagram, styles, fonts):
            check_page(width, config, entry.span, f"the key entry with the word '{word}'",
                       f"shorten the word, or set a smaller label_px in {config.path.name}.",
                       (Related(size, "label size set here"),) if size is not None else ())


def add_bands(scene: Scene, diagram: ResolvedDiagram, fonts: Fonts,
              styles: ResolvedStyles) -> Scene:
    """``scene`` with the diagram's title above it and its key below, or
    ``scene`` itself when it has neither. Both are measured against the
    drawing's own width, so neither changes the other. The page grows past the
    drawing only for a single word that does not fit it, which ``check_bands``
    has compared with the width cap. Raises KIND when shapes that share a key
    entry look different."""
    title = key = None
    page, above, below = scene.width, 0, 0
    if diagram.title is not None:
        title = measure_title(diagram.title, styles.title, fonts, scene.width)
        page, above = max(page, title.width), title.block.height + TITLE_GAP
    if diagram.key is not None:
        key = flow_key(scene, diagram, styles, fonts, scene.width)
        page, below = max(page, key.rect.width), KEY_GAP + key.rect.height
    scene = make_room(scene, page, above, below)
    if title is not None:
        scene = _place_title(scene, diagram.title, title, styles.title)
    if key is not None:
        key = move_key(key, (page - key.rect.width) // 2, scene.height - key.rect.height)
        scene = replace(scene, looks=(*scene.looks, styles.key),
                        key=replace(key, look=len(scene.looks)))
    return scene


# ---------------------------------------------------------------------------
# Moving and page size
# ---------------------------------------------------------------------------


def shift(scene: Scene, dx: int, dy: int) -> Scene:
    """Everything drawn, moved by whole pixels; the page size stays."""
    def commands(found):
        return tuple(move(c, dx, dy) for c in found)

    def points(found: tuple[Point, ...]) -> tuple[Point, ...]:
        return tuple((x + dx, y + dy) for x, y in found)

    def edge(e: SceneEdge) -> SceneEdge:
        inner = e.head_inner
        if inner is not None:  # multiples of 0.01: rounding drops the float noise
            inner = tuple((round(x + dx, 2), round(y + dy, 2)) for x, y in inner)
        return replace(e, points=points(e.points), shaft=points(e.shaft), head=points(e.head),
                       head_inner=inner, label=commands(e.label),
                       label_rect=e.label_rect.translate(dx, dy))

    title = scene.title
    if title is not None:
        title = replace(title, rect=title.rect.translate(dx, dy), lines=commands(title.lines))
    return replace(
        scene,
        frames=tuple(replace(f, rect=f.rect.translate(dx, dy), commands=commands(f.commands))
                     for f in scene.frames),
        nodes=tuple(replace(n, rect=n.rect.translate(dx, dy), commands=commands(n.commands))
                    for n in scene.nodes),
        edges=tuple(map(edge, scene.edges)),
        title=title,
        key=move_key(scene.key, dx, dy) if scene.key is not None else None,
    )


def make_room(scene: Scene, width: int, above: int = 0, below: int = 0) -> Scene:
    """A page at least ``width`` wide with the drawing centred, and empty
    space ``above`` and ``below`` it."""
    page = max(width, scene.width)
    dx = (page - scene.width) // 2
    if dx or above:
        scene = shift(scene, dx, above)
    if page == scene.width and not above and not below:
        return scene
    return replace(scene, width=page, height=scene.height + above + below)


def check_page(width: int, config: ProjectConfig, span: Span, what: str, fix: str,
               related: tuple[Related, ...] = ()) -> None:
    """Raise WIDTH at ``span`` when a band needs a page over the width cap.
    ``what`` names the text that sets ``width``."""
    cap = config.width
    if width <= cap:
        return
    option = config.overrides.get("width")
    if option is None and "width" in config.value_spans:
        related = (Related(config.value_spans["width"], "width cap"), *related)
    origin = f" set by {option}" if option else ""
    raise DiagramError(Diagnostic(
        Code.WIDTH, f"requested width {cap}{origin} is {width - cap} px short: "
        f"{what} measures {width} px", Stage.LAYOUT, span, related,
        f"Increase the width to {width}, {fix}", option))


# ---------------------------------------------------------------------------
# Title
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TitleBlock:
    """A measured title. ``sides`` holds, per line, the pixels it needs left
    and right of its anchor, ink overhang included."""

    block: TextBlock
    sides: tuple[tuple[int, int], ...]

    @property
    def width(self) -> int:
        """The narrowest page that holds every line."""
        return max(left + right for left, right in self.sides)


def measure_title(text: Text, look: ShapeStyle, fonts: Fonts, width: int) -> TitleBlock:
    """The title wrapped so that each centred line fits ``width``. A word
    wider than that stands alone on its line. Raises GLYPH."""
    style = look.text(TextRole.TITLE)
    block = metrics.measure_text(text, style, fonts, role=TextRole.TITLE, wrap=width,
                                 chosen=look.sources.get("title_font"), sides=metrics.centred_sides)
    face = fonts.face(style.font, style.weight)
    return TitleBlock(block, tuple(metrics.centred_sides(face, line, style.size_px)
                                   for line in block.lines))


def _check_title(text: Text, look: ShapeStyle, config: ProjectConfig, fonts: Fonts) -> None:
    words = measure_title(text, look, fonts, 0)  # every word on its own line
    needs = [left + right for left, right in words.sides]
    word = words.block.lines[needs.index(words.width)]
    size = look.sources.get("title_size")
    check_page(words.width, config, text.span, f"the title word '{word}'",
               f"shorten the word, or set a smaller size under [title] in {config.path.name}.",
               (Related(size, "title size set here"),) if size is not None else ())


def _place_title(scene: Scene, text: Text, title: TitleBlock, look: ShapeStyle) -> Scene:
    """Centre the measured title at the top of the page and add its look
    after the drawing's, so none of its slots is renumbered. A line whose ink would leave the
    page moves in by as much."""
    block, centre = title.block, scene.width // 2
    anchors = [min(max(centre, left), scene.width - right) for left, right in title.sides]
    lines = tuple(
        DrawText(x, n * block.line_height + block.baseline, line, width, block.size_px,
                 block.bold, Anchor.MIDDLE, role=TextRole.TITLE)
        for n, (x, line, width) in enumerate(zip(anchors, block.lines, block.line_widths))
    )
    left = min(x - side for x, (side, _) in zip(anchors, title.sides))
    right = max(x + side for x, (_, side) in zip(anchors, title.sides))
    rect = Rect(left, 0, right - left, block.height)
    return replace(scene, looks=(*scene.looks, look),
                   title=SceneTitle(text.display, rect, lines, text.span, len(scene.looks)))
