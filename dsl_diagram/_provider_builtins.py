"""The built-in providers ``box``, ``frame``, ``solid`` and ``dashed`` and the
title helpers other providers share (spec H)."""

from __future__ import annotations

from ._strokes import reach
from ._style import is_transparent
from .model import (
    NO_CONTENT,
    Anchor,
    Command,
    Content,
    DrawRect,
    DrawText,
    Insets,
    Measure,
    MeasureRequest,
    Paint,
    PaintRequest,
    Provider,
    Rect,
    Role,
    RouteRequest,
    RouteResult,
    SlotPlan,
    SlotRequest,
    Spacing,
    TextBlock,
)

RADIUS = 8
FRAME_DASH = (4, 4)
NOTICE_DASH = (7, 4)
TITLE_BASELINE = 16  # below the top of a 20 px line
CONTENT_GAP = 4  # between stacked text blocks of one shape


def even(value: int) -> int:
    return value + (value & 1)


def baseline(line_top: int, line_height: int) -> int:
    """Baseline of a line whose top is ``line_top``: 16 below a 20 px line,
    centred within taller lines."""
    return line_top + (line_height - 20) // 2 + TITLE_BASELINE


def title_text(title: TextBlock, x: int, y: int, anchor: Anchor) -> DrawText:
    return DrawText(x, y, title.lines[0], title.line_widths[0], title.size_px, title.bold, anchor,
                    role=title.role)


def text_line(block: TextBlock, n: int, x: int, line_top: int, anchor: Anchor) -> DrawText:
    """Line ``n`` of ``block`` with its top at ``line_top``, painted with the
    block's role, size and weight on its measured baseline (the API 1 rule
    when the block has none)."""
    y = line_top + block.baseline if block.baseline is not None else baseline(line_top, block.line_height)
    return DrawText(x, y, block.lines[n], block.line_widths[n], block.size_px, block.bold, anchor,
                    role=block.role)


def text_lines(block: TextBlock, x: int, top: int, anchor: Anchor) -> tuple[DrawText, ...]:
    """Every line of ``block``, top to bottom from ``top``."""
    return tuple(text_line(block, n, x, top + n * block.line_height, anchor) for n in range(len(block.lines)))


def stack(title: TextBlock, content: Content = NO_CONTENT) -> tuple[TextBlock, ...]:
    """The title, then each content block in display order."""
    return (title,) + tuple(block for _role, block in content.blocks)


def stack_size(blocks: tuple[TextBlock, ...]) -> tuple[int, int]:
    """Width and height of blocks stacked with ``CONTENT_GAP`` between them."""
    return (max(b.width for b in blocks),
            sum(b.height for b in blocks) + CONTENT_GAP * (len(blocks) - 1))


def outline_extra(spacing: Spacing) -> int:
    """Padding growth for an outline wider than the default 2 px."""
    return max(0, reach(spacing.stroke) - 1)


def header_band(bounds: Rect, band: int, style, body: Paint) -> tuple[Command, ...]:
    """Fill the header band ``0..band`` with ``Paint.HEADER`` when the style
    gives it a colour; none by default (``header_fill = "none"``), so the band
    shows the body fill. The band sits inside the outline and follows the
    rounded top corners; a square strip of ``body`` under the divider hides
    the band's own lower corners, unless ``body`` is ``Paint.NONE``: nothing
    hides them, so the band is drawn without any. Paint only: geometry never
    changes."""
    if style is None or (style.header_fill.light, style.header_fill.dark) == ("none", "none"):
        return ()
    inset = style.stroke_width
    radius = max(0, style.radius - inset)
    width = bounds.width - 2 * inset
    if width <= 0 or band <= inset:
        return ()
    if body is Paint.NONE:
        return (DrawRect(Rect(inset, inset, width, band - inset), Paint.HEADER, Paint.NONE, radius,
                         flat_bottom=True),)
    below = min(radius, bounds.height - inset - band)
    commands: list[Command] = [DrawRect(Rect(inset, inset, width, band - inset + below), Paint.HEADER,
                                        Paint.NONE, radius if band - inset + below >= 2 * radius else 0)]
    if below > 0:
        commands.append(DrawRect(Rect(inset, band, width, below), body, Paint.NONE))
    return tuple(commands)


def _radius(request) -> int:
    return request.style.radius if request.style is not None else RADIUS


def _dash(request, fallback: tuple[int, ...]) -> tuple[int, ...]:
    return request.style.dash if request.style is not None else fallback


class BoxProvider:
    """``box``: an ordinary node with core perimeter slots and straight leads."""

    role = Role.NODE
    capabilities = frozenset({"content", "styles"})

    def measure(self, request: MeasureRequest) -> Measure:
        s = request.spacing
        width, height = stack_size(stack(request.title, request.content))
        pad, curve = s.box_padding + 2 * outline_extra(s), 2 * _radius(request) + s.stroke
        return Measure(
            min_width=even(max(s.box_min_width, width + pad, curve)),
            min_height=max(s.box_min_height, height + pad, curve),
        )

    def slots(self, request: SlotRequest) -> SlotPlan:
        return SlotPlan(())  # core perimeter slots

    def route(self, request: RouteRequest) -> RouteResult:
        return ()  # core straight leads

    def paint(self, request: PaintRequest) -> tuple[Command, ...]:
        b = request.bounds
        blocks = stack(request.title, request.content)
        top = (b.height - stack_size(blocks)[1]) // 2
        commands: list[Command] = [DrawRect(b, Paint.FILL, Paint.LINE, _radius(request), _dash(request, ()))]
        for block in blocks:
            commands.extend(text_lines(block, b.width // 2, top, Anchor.MIDDLE))
            top += block.height + CONTENT_GAP
        return tuple(commands)


class FrameProvider:
    """``frame``: a container with padding and a protected title header."""

    role = Role.CONTAINER
    capabilities = frozenset({"styles"})

    def measure(self, request: MeasureRequest) -> Measure:
        s, t = request.spacing, request.title
        header = frame_header(t, s)
        inset = frame_title_x(s)
        width = max(t.width + s.frame_title_extra + 2 * (inset - s.frame_padding),
                    2 * _radius(request) + s.stroke)
        pad = s.frame_padding + outline_extra(s)
        return Measure(
            min_width=width,
            min_height=max(header + pad, 2 * _radius(request) + s.stroke),
            padding=Insets(header, pad, pad, pad),
            protected=(Rect(0, 0, width, header),),
        )

    def slots(self, request: SlotRequest) -> SlotPlan:
        return SlotPlan(())

    def route(self, request: RouteRequest) -> RouteResult:
        return ()

    def paint(self, request: PaintRequest) -> tuple[Command, ...]:
        b, t, s = request.bounds, request.title, request.spacing
        header = frame_header(t, s)
        top = (header - t.height) // 2
        body = _frame_body(request.style)
        clear = body is Paint.FILL and any(map(is_transparent, (request.style.fill.light,
                                                                request.style.fill.dark)))
        return (
            DrawRect(b, body, Paint.LINE, _radius(request), _dash(request, FRAME_DASH)),
            *header_band(b, header, request.style, Paint.NONE if clear else body),
            *text_lines(t, frame_title_x(s), top, Anchor.START),
        )


def _frame_body(style) -> Paint:
    """``FILL`` once a style layer sets the frame's fill in either mode, else
    the canvas."""
    keys = ("fill", "light.fill", "dark.fill")
    return Paint.FILL if style is not None and any(k in style.sources for k in keys) else Paint.PAPER


def frame_header(title: TextBlock, spacing: Spacing) -> int:
    """Header height: the heading plus its padding, grown for the outline."""
    return max(spacing.frame_header, title.height + spacing.frame_title_padding) + outline_extra(spacing)


def frame_title_x(spacing: Spacing) -> int:
    """Heading inset: clear of the rounded corner and its attachments."""
    return max(spacing.frame_padding, spacing.corner) + outline_extra(spacing)


class MessageProvider:
    """``solid`` and ``dashed``: inherit core routing; only the dash differs."""

    role = Role.MESSAGE

    def __init__(self, dash: tuple[int, ...] = ()) -> None:
        self.dash = dash

    def measure(self, request: MeasureRequest) -> Measure:
        return Measure(0, 0)

    def slots(self, request: SlotRequest) -> SlotPlan:
        return SlotPlan(())

    def route(self, request: RouteRequest) -> RouteResult:
        return ()

    def paint(self, request: PaintRequest) -> tuple[Command, ...]:
        return ()


def builtin_providers() -> dict[str, Provider]:
    return {
        "box": BoxProvider(),
        "frame": FrameProvider(),
        "solid": MessageProvider(()),
        "dashed": MessageProvider(NOTICE_DASH),
    }
