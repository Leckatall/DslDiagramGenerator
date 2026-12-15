"""Painted text against measured text (G04 §3, C7)."""

from __future__ import annotations

import unittest

from dsl_diagram import _provider_calls as checked
from dsl_diagram._style import TextRole
from dsl_diagram.providers import (
    Anchor,
    BoxProvider,
    Code,
    Content,
    Corridor,
    DiagramError,
    DrawRect,
    DrawText,
    Measure,
    Paint,
    PaintRequest,
    Rect,
    Span,
    TextBlock,
)

SPAN = Span("t.diagram", 2, 5, 2, 9)
BOUNDS = Rect(0, 0, 160, 120)


def block(lines, role, size=15, bold=False, line_height=20, baseline=None):
    widths = tuple(8 * len(line) for line in lines)
    return TextBlock(tuple(lines), widths, max(widths), line_height * len(lines), line_height, size, bold,
                     role=role, family="F", baseline=baseline)


TITLE = block(["Compile"], TextRole.TITLE, 16, True, baseline=16)
DESCRIPTION = block(["Build the", "release"], TextRole.DESCRIPTION, baseline=15)
CONTENT = Content(((TextRole.DESCRIPTION, DESCRIPTION),))


def text(b: TextBlock, n: int, y: int, x: int = 80, **changes) -> DrawText:
    fields = dict(x=x, y=y, text=b.lines[n], width=b.line_widths[n], size_px=b.size_px, bold=b.bold,
                  anchor=Anchor.MIDDLE, role=b.role)
    fields.update(changes)
    return DrawText(**fields)


class Painter:
    """A provider painting fixed commands; ``capabilities`` per test."""

    role = "node"

    def __init__(self, commands, capabilities=frozenset({"content"})):
        self.commands, self.capabilities = commands, capabilities

    def measure(self, request): ...
    def slots(self, request): ...
    def route(self, request): ...

    def paint(self, request):
        return (DrawRect(request.bounds, Paint.FILL, Paint.LINE),) + tuple(self.commands)


GOOD = (text(TITLE, 0, 40), text(DESCRIPTION, 0, 65), text(DESCRIPTION, 1, 85))


def paint(commands, capabilities=frozenset({"content"}), measure=None, content=CONTENT):
    request = PaintRequest("a", SPAN, BOUNDS, TITLE, content=content)
    return checked.paint({"p": Painter(commands, capabilities)}, "p", request, measure=measure)


class ContentProviders(unittest.TestCase):
    def assert_plugin(self, contains, *args, **kwargs):
        with self.assertRaises(DiagramError) as caught:
            paint(*args, **kwargs)
        found = caught.exception.diagnostics[0]
        self.assertIs(found.code, Code.PLUGIN)
        self.assertIn(contains, found.message)
        self.assertEqual(found.span, SPAN)

    def test_every_line_once(self):
        self.assertEqual(len(paint(GOOD)), 4)

    def test_omitted_line(self):
        self.assert_plugin("description line 'release' is not painted", GOOD[:2])

    def test_line_painted_twice(self):
        self.assert_plugin("painted twice", GOOD + (text(DESCRIPTION, 1, 105),))

    def test_unsupplied_string(self):
        self.assert_plugin("'Build' at size 15 is not a supplied", GOOD + (text(DESCRIPTION, 0, 105, text="Build"),))

    def test_size_weight_width_role_mismatch(self):
        for changes in ({"size_px": 14}, {"bold": True}, {"width": 70}, {"role": TextRole.TYPE}):
            with self.subTest(**{k: str(v) for k, v in changes.items()}):
                self.assert_plugin("not a supplied", (GOOD[0], text(DESCRIPTION, 0, 65, **changes), GOOD[2]))

    def test_role_required(self):
        self.assert_plugin("has no role", (text(TITLE, 0, 40, role=None),) + GOOD[1:])

    def test_measured_line_box_in_bounds(self):
        # Baseline 116 + descent space of a 20 px line ends at 121 > 120.
        self.assert_plugin("outside", GOOD[:2] + (text(DESCRIPTION, 1, 116),))

    def test_clear_of_corridors_and_pockets(self):
        corridor = Corridor("e1", 1, Rect(0, 90, 160, 30), pocket=Rect(8, 60, 40, 20))
        measure = Measure(160, 120, corridors=(corridor,))
        self.assert_plugin("overlaps the label pocket of e1", GOOD, measure=measure)
        moved = Measure(160, 120, corridors=(Corridor("e1", 1, Rect(0, 100, 160, 20)),))
        self.assertEqual(len(paint(GOOD, measure=moved)), 4)


class OtherProviders(unittest.TestCase):
    def test_api1_provider_may_paint_any_text(self):
        commands = (text(TITLE, 0, 40), DrawText(10, 100, "extra", 40, 12))
        self.assertEqual(len(paint(commands, capabilities=frozenset(), content=Content())), 3)

    def test_matched_lines_keep_their_measured_box(self):
        with self.assertRaises(DiagramError):
            paint((text(TITLE, 0, 119),), capabilities=frozenset(), content=Content())


class Builtins(unittest.TestCase):
    def test_box_paints_supplied_content_exactly(self):
        request = PaintRequest("a", SPAN, BOUNDS, TITLE, content=CONTENT)
        commands = checked.paint({"box": BoxProvider()}, "box", request)
        self.assertEqual([c.text for c in commands if isinstance(c, DrawText)], ["Compile", "Build the", "release"])


if __name__ == "__main__":
    unittest.main()
