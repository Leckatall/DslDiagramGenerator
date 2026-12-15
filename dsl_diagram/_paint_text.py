"""Painted text against measured text (G04 §3, C7).

A provider that declares ``content`` promises to paint every supplied line
(title and each ``Content`` block) exactly once, with the text, width, size,
weight and role it was measured with. For every provider, a painted line
that matches a supplied measured line must keep its whole measured line box
(``y - baseline`` to ``y - baseline + line_height``, which holds the glyphs'
ink) inside its bounds and, when the element's ``Measure`` is known, clear
of its corridors and label pockets. Other painted text keeps the API 1
``y - size_px`` rule checked in ``_provider_checks``.
"""

from __future__ import annotations

from ._provider_api import Measure, PaintRequest
from ._provider_checks import _rejecter
from ._scene import Anchor, Command, DrawText, Rect
from ._text_metrics import TextBlock

_STRONG_BASELINE = 16  # API 1 rule when a block records no baseline
_TEXT_BASELINE = 15


def supplied_lines(request: PaintRequest) -> list[tuple[str, TextBlock, int]]:
    """``(label, block, line index)`` for the title and every content line,
    in display order. ``label`` names the line in diagnostics."""
    found = [("title", request.title, n) for n in range(len(request.title.lines))]
    for role, block in request.content.blocks:
        found += [(getattr(role, "value", str(role)), block, n) for n in range(len(block.lines))]
    return found


def check_painted_text(name: str, commands: tuple[Command, ...], request: PaintRequest, *,
                       content: bool, measure: Measure | None = None) -> None:
    """Raise PLUGIN (paint) for text that breaks the measured contract."""
    invalid = _rejecter(name, "paint", request.span, request.element)
    lines = supplied_lines(request)
    painted = [0] * len(lines)
    for command in commands:
        if not isinstance(command, DrawText):
            continue
        index = _match(command, lines, painted)
        if index is None:
            if content:
                invalid(f"painted text {command.text!r} at size {command.size_px} is not a supplied "
                        "measured line (text, width, size, weight and role must match)")
            continue
        label, block, _n = lines[index]
        if content and command.role is None:
            invalid(f"painted {label} line {command.text!r} has no role")
        painted[index] += 1
        if content and painted[index] > 1:
            invalid(f"{label} line {command.text!r} is painted twice")
        box = _line_box(command, block)
        if not request.bounds.contains(box):
            invalid(f"{label} line {command.text!r} needs {box} for its measured line, outside {request.bounds}")
        if measure is not None:
            for corridor in measure.corridors:
                for rect, what in ((corridor.rect, "corridor"), (corridor.pocket, "label pocket")):
                    if rect is not None and box.overlaps(rect):
                        invalid(f"{label} line {command.text!r} overlaps the {what} of e{corridor.edge}")
    if content:
        for (label, block, n), count in zip(lines, painted):
            if count == 0:
                invalid(f"supplied {label} line {block.lines[n]!r} is not painted")


def _match(command: DrawText, lines, painted) -> int | None:
    """The first matching supplied line, preferring one not yet painted."""
    matches = [i for i, (_label, block, n) in enumerate(lines)
               if block.lines[n] == command.text and block.line_widths[n] == command.width
               and block.size_px == command.size_px and block.bold == command.bold
               and (command.role is None or block.role is None or command.role == block.role)]
    return next((i for i in matches if not painted[i]), matches[0] if matches else None)


def _baseline(block: TextBlock) -> int:
    if block.baseline is not None:
        return block.baseline
    legacy = _STRONG_BASELINE if block.bold else _TEXT_BASELINE
    return legacy + (block.line_height - 20) // 2


def _line_box(command: DrawText, block: TextBlock) -> Rect:
    """The measured line box of a painted line: its advance width around
    the anchor and its line height around the baseline."""
    left = {Anchor.START: 0, Anchor.MIDDLE: command.width // 2, Anchor.END: command.width}[Anchor(command.anchor)]
    return Rect(command.x - left, command.y - _baseline(block), command.width, block.line_height)
