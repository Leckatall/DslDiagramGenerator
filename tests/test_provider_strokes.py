"""G06 task 5: provider paint checks follow outline widths and radius, and
a transit line may not cross its own passages (rule 7)."""

from __future__ import annotations

import unittest

import test_layout
from test_lane_reach import FULFILMENT

from dsl_diagram import DiagramError
from dsl_diagram._diagnostics import Code
from dsl_diagram._provider_checks import check_commands
from dsl_diagram._scene import DrawLine, DrawRect, Paint, Rect
from dsl_diagram.elbow import ElbowTransit

BOUNDS = Rect(0, 0, 100, 100)


class PaintCheckTest(unittest.TestCase):
    """G06 rules 3 and 6 on provider rects and lines."""

    def reject(self, commands, outline=2):
        with self.assertRaises(DiagramError) as caught:
            check_commands("p", commands, BOUNDS, None, element="x", outline=outline)
        self.assertIs(caught.exception.diagnostics[0].code, Code.PLUGIN)
        return caught.exception.diagnostics[0].message

    def test_stroke_must_fit(self):
        self.assertIn("too small to paint its 3 px", self.reject((DrawRect(Rect(0, 0, 3, 40), width=3),)))
        self.assertIn("too small to paint its 4 px", self.reject((DrawRect(Rect(0, 0, 4, 40)),), outline=4))
        check_commands("p", (DrawRect(Rect(0, 0, 3, 40), stroke=Paint.NONE, width=3),), BOUNDS, None)
        check_commands("p", (DrawRect(Rect(0, 0, 1, 1)),), BOUNDS, None, outline=0)

    def test_radius_must_fit(self):
        self.assertIn("radius 40", self.reject((DrawRect(Rect(0, 0, 60, 60), radius=40),)))
        check_commands("p", (DrawRect(Rect(0, 0, 60, 60), radius=29),), BOUNDS, None)

    def test_width_domain(self):
        self.assertIn("width 9", self.reject((DrawLine(((0, 0), (9, 0)), width=9),)))
        self.assertIn("width -1", self.reject((DrawRect(Rect(0, 0, 9, 9), width=-1),)))


class Crossing(ElbowTransit):
    def paint(self, request):
        b = request.bounds
        return (*super().paint(request), DrawLine(((0, b.height - 4), (b.width, b.height - 4))))


class TransitLineTest(unittest.TestCase):
    """G06 rule 7: paint cannot mask a passage."""

    def test_line_across_passage_is_plugin(self):
        original = test_layout.registry
        test_layout.registry = lambda: {**original(), "elbow.transit": Crossing()}
        try:
            with self.assertRaises(DiagramError) as caught:
                test_layout.render(FULFILMENT, test_layout.config(693, False))
        finally:
            test_layout.registry = original
        d = caught.exception.diagnostics[0]
        self.assertIs(d.code, Code.PLUGIN)
        self.assertIn("line crosses passage e1", d.message)


if __name__ == "__main__":
    unittest.main()
