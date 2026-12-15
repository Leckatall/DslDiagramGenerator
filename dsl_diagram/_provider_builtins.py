"""The built-in providers ``box``, ``frame``, ``solid`` and ``dashed`` and the
title helpers other providers share (spec H)."""

from __future__ import annotations

from .model import (
    Anchor,
    Command,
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
    TextBlock,
)

RADIUS = 8
FRAME_DASH = (4, 4)
NOTICE_DASH = (7, 4)
TITLE_BASELINE = 16  # below the top of a 20 px line


def even(value: int) -> int:
    return value + (value & 1)


def baseline(line_top: int, line_height: int) -> int:
    """Baseline of a line whose top is ``line_top``: 16 below a 20 px line,
    centred within taller lines."""
    return line_top + (line_height - 20) // 2 + TITLE_BASELINE


def title_text(title: TextBlock, x: int, y: int, anchor: Anchor) -> DrawText:
    return DrawText(x, y, title.lines[0], title.line_widths[0], title.size_px, title.bold, anchor)


class BoxProvider:
    """``box``: an ordinary node with core perimeter slots and straight leads."""

    role = Role.NODE
    capabilities = frozenset({"content", "styles"})

    def measure(self, request: MeasureRequest) -> Measure:
        s, t = request.spacing, request.title
        return Measure(
            min_width=even(max(s.box_min_width, t.width + s.box_padding)),
            min_height=max(s.box_min_height, t.height + s.box_padding),
        )

    def slots(self, request: SlotRequest) -> SlotPlan:
        return SlotPlan(())  # core perimeter slots

    def route(self, request: RouteRequest) -> RouteResult:
        return ()  # core straight leads

    def paint(self, request: PaintRequest) -> tuple[Command, ...]:
        b, t = request.bounds, request.title
        top = (b.height - t.line_height) // 2
        return (
            DrawRect(b, Paint.FILL, Paint.LINE, RADIUS),
            title_text(t, b.width // 2, baseline(top, t.line_height), Anchor.MIDDLE),
        )


class FrameProvider:
    """``frame``: a container with padding and a protected title header."""

    role = Role.CONTAINER
    capabilities = frozenset({"styles"})

    def measure(self, request: MeasureRequest) -> Measure:
        s, t = request.spacing, request.title
        header = max(s.frame_header, t.height + s.frame_title_padding)
        width = t.width + s.frame_title_extra
        pad = s.frame_padding
        return Measure(
            min_width=width,
            min_height=header + pad,
            padding=Insets(header, pad, pad, pad),
            protected=(Rect(0, 0, width, header),),
        )

    def slots(self, request: SlotRequest) -> SlotPlan:
        return SlotPlan(())

    def route(self, request: RouteRequest) -> RouteResult:
        return ()

    def paint(self, request: PaintRequest) -> tuple[Command, ...]:
        b, t = request.bounds, request.title
        header = max(40, t.height + 20)
        top = (header - t.line_height) // 2
        return (
            DrawRect(b, Paint.PAPER, Paint.LINE, RADIUS, FRAME_DASH),
            title_text(t, 16, baseline(top, t.line_height), Anchor.START),
        )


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
