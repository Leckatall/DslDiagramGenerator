"""Bypass lanes in a single vertical stack (spec E). Text measurement is
stubbed, so no fonts are needed. Run: python -m unittest discover -s tests"""

import dataclasses
import unittest
from pathlib import Path
from unittest import mock

from dsl_diagram import _stack, providers
from dsl_diagram.model import (
    Code,
    DiagramError,
    Direction,
    Element,
    Frame,
    Message,
    Palette,
    ProjectConfig,
    ResolvedDiagram,
    Role,
    Span,
    Text,
    TextBlock,
)

PALETTE = Palette("#ffffff", "#e5f4ef", "#143e32", "#294e6d")
CONFIG = ProjectConfig(
    path=Path("t.toml"), width=2000, numbered=False, font="Test",
    regular=Path("r.ttf"), bold=Path("b.ttf"), title_px=16, label_px=15, wrap_px=112,
    kinds={"component": "box", "call": "solid"}, light=PALETTE, dark=PALETTE,
)


def span(line):
    return Span("t.diagram", line, 1, line, 2)


def text(value, line):
    return Text(value, value, span(line))


def diagram(names, edges):
    """``names`` in declaration order; ``edges`` as (source, target) pairs."""
    elements = tuple(
        Element(n, "component", "box", Role.NODE, text(n.upper(), i), (), span(i), span(i), span(i))
        for i, n in enumerate(names, 1)
    )
    first = len(names) + 1
    messages = tuple(
        Message(k, s, t, text(f"m{k}", first + k - 1), "call", "solid",
                span(first + k - 1), span(first + k - 1), span(first + k - 1))
        for k, (s, t) in enumerate(edges, 1)
    )
    root = Frame((), Direction.DOWN, elements)
    return ResolvedDiagram("t.diagram", root, elements, messages, ())


def block(value, bold):
    width = 10 * len(value)
    return TextBlock((value,), (width,), width, 20, 20, 16 if bold else 15, bold)


def layout(d, config=CONFIG):
    with mock.patch.object(_stack.metrics, "measure_title",
                           lambda t, c, f: block(t.display, True)), \
         mock.patch.object(_stack.metrics, "measure_label",
                           lambda m, c, f: block(m.label.display, False)):
        return _stack.layout(d, config, None, providers.builtin_providers())


class DepthTests(unittest.TestCase):
    def depths(self, *intervals):
        d = diagram([f"n{i}" for i in range(6)],
                    [(f"n{a}", f"n{b}") for a, b in intervals])
        spans = {m.key: tuple(sorted(iv)) for m, iv in zip(d.messages, intervals)}
        _stack._check_interleaving(list(d.messages), spans)
        return _stack._depths(list(d.messages), spans)

    def test_equal_spans_put_the_earlier_message_outside(self):
        self.assertEqual(self.depths((0, 3), (3, 0)), {1: 1, 2: 0})

    def test_shorter_inside_longer_regardless_of_order(self):
        self.assertEqual(self.depths((0, 4), (1, 3)), {1: 1, 2: 0})
        self.assertEqual(self.depths((1, 3), (0, 4)), {1: 0, 2: 1})

    def test_disjoint_and_touching_intervals_share_a_lane(self):
        self.assertEqual(self.depths((0, 2), (3, 5)), {1: 0, 2: 0})
        self.assertEqual(self.depths((0, 2), (2, 4)), {1: 0, 2: 0})

    def test_interleaving_is_rejected_citing_both_edges(self):
        d = diagram(["a", "b", "c", "d"], [("a", "c"), ("b", "d")])
        with self.assertRaises(DiagramError) as caught:
            layout(d)
        (diagnostic,) = caught.exception.diagnostics
        self.assertEqual((diagnostic.code, diagnostic.span.line), (Code.ROUTE, 6))
        self.assertEqual([r.span.line for r in diagnostic.related], [5])


class StackLayoutTests(unittest.TestCase):
    def test_equal_span_pair_reverses_attachment_order(self):
        scene = layout(diagram(["a", "b", "c"], [("a", "c"), ("c", "a")]))
        out, back = scene.edge(1), scene.edge(2)
        self.assertGreater(out.points[1][0], back.points[1][0])  # e1 outer lane
        self.assertLess(out.points[0][1], back.points[-1][1])  # upper: outer on top
        self.assertLess(back.points[0][1], out.points[-1][1])  # lower: inner on top
        self.assertEqual(scene.width, out.points[1][0] + 16)

    def test_shorter_bypass_nests_inside_longer(self):
        scene = layout(diagram(["a", "b", "c", "d", "e"], [("b", "d"), ("a", "e")]))
        inner, outer = scene.edge(1), scene.edge(2)
        self.assertEqual(outer.points[1][0] - inner.points[1][0], 24)
        top, bottom = scene.node("b").rect, scene.node("d").rect
        self.assertTrue(outer.points[1][1] < top.top and outer.points[2][1] > bottom.bottom)

    def test_adjacent_pair_lanes_and_labels_outside(self):
        scene = layout(diagram(["a", "b"], [("a", "b"), ("b", "a")]))
        down, up = scene.edge(1), scene.edge(2)
        self.assertEqual(up.points[0][0] - down.points[0][0], 24)
        self.assertLessEqual(down.label_rect.right, down.points[0][0] - 8)
        self.assertGreaterEqual(up.label_rect.left, up.points[0][0] + 8)
        self.assertEqual(scene.node("b").rect.top - scene.node("a").rect.bottom, 52)

    def test_width_cap_reports_minimum(self):
        d = diagram(["a", "b"], [("a", "b")])
        minimum = layout(d).width
        with self.assertRaises(DiagramError) as caught:
            layout(d, dataclasses.replace(CONFIG, width=minimum - 1))
        (diagnostic,) = caught.exception.diagnostics
        self.assertEqual(diagnostic.code, Code.WIDTH)
        self.assertIn(f"minimum {minimum}", diagnostic.message)


if __name__ == "__main__":
    unittest.main()
