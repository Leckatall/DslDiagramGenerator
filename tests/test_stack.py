"""Bypass lanes in vertical stacks through the common layout entry point
(spec E). Text measurement is stubbed, so no fonts are needed.
Run: python -m unittest discover -s tests"""

import dataclasses
import unittest
from pathlib import Path
from unittest import mock

from dsl_diagram import _stack, language, layout, providers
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
    kinds={"component": "box", "layer": "frame", "group": "frame", "call": "solid",
           "notification": "dashed"},
    light=PALETTE, dark=PALETTE,
)

SHARED = """explorer = component "ExplorerViewModel"
explore = component "ExplorePosition"
vm = component "BoardViewModel"
play = component "PlayOnBoard"
session = component "Session"
"""
SHARED_MESSAGES = """explorer -> explore "Play a listed move"
explore -> session "Play the move"
vm -> play "Undo"
play -> session "Undo the last move"
session -> play "positionChanged" notification
play -> vm "positionChanged" notification
session -> explore "positionChanged" notification
"""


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


def parse(source):
    return language.resolve(language.parse(source, "t.diagram"), CONFIG, providers.builtin_providers())


def block(value, bold):
    width = 10 * len(value)
    return TextBlock((value,), (width,), width, 20, 20, 16 if bold else 15, bold)


def render(d, config=CONFIG):
    with mock.patch.object(layout.metrics, "measure_title",
                           lambda t, c, f: block(t.display, True)), \
         mock.patch.object(layout.metrics, "measure_label",
                           lambda m, c, f: block(m.label.display, False)):
        return layout.layout(d, config, None, providers.builtin_providers())


def failure(test, d, config=CONFIG):
    with test.assertRaises(DiagramError) as caught:
        render(d, config)
    (diagnostic,) = caught.exception.diagnostics
    return diagnostic


def nest(body, depth):
    """Indent ``body`` inside ``depth`` enclosing down frames."""
    for n in range(depth):
        body = f'layer "Frame {n}" {{\n' + "".join("    " + line + "\n" for line in body.splitlines()) + "}\n"
    return body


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
        diagnostic = failure(self, d)
        self.assertEqual((diagnostic.code, diagnostic.span.line), (Code.ROUTE, 6))
        self.assertEqual([r.span.line for r in diagnostic.related], [5])

    def test_attachment_order_reverses_on_the_lower_box(self):
        # (edge, depth, upper, labelled, label height)
        upper, _ = _stack.attachments([(1, 1, True, True, 20), (2, 0, True, False, 20)])
        lower, _ = _stack.attachments([(1, 1, False, False, 20), (2, 0, False, True, 20)])
        self.assertLess(upper[1], upper[2])  # outer first on the upper box
        self.assertLess(lower[2], lower[1])  # inner first on the lower box
        self.assertEqual(upper[1], 28)  # room for the source label above its lead


class StackLayoutTests(unittest.TestCase):
    def test_equal_span_pair_reverses_attachment_order(self):
        scene = render(diagram(["a", "b", "c"], [("a", "c"), ("c", "a")]))
        out, back = scene.edge(1), scene.edge(2)
        self.assertGreater(out.points[1][0], back.points[1][0])  # e1 outer lane
        self.assertLess(out.points[0][1], back.points[-1][1])  # upper: outer on top
        self.assertLess(back.points[0][1], out.points[-1][1])  # lower: inner on top
        self.assertEqual(scene.width, out.points[1][0] + 1)  # the outer lane's stroke ends the drawing

    def test_shorter_bypass_nests_inside_longer(self):
        scene = render(diagram(["a", "b", "c", "d", "e"], [("b", "d"), ("a", "e")]))
        inner, outer = scene.edge(1), scene.edge(2)
        self.assertEqual(outer.points[1][0] - inner.points[1][0], 24)
        top, bottom = scene.node("b").rect, scene.node("d").rect
        self.assertTrue(outer.points[1][1] < top.top and outer.points[2][1] > bottom.bottom)

    def test_adjacent_pair_lanes_and_labels_outside(self):
        scene = render(diagram(["a", "b"], [("a", "b"), ("b", "a")]))
        down, up = scene.edge(1), scene.edge(2)
        self.assertEqual(up.points[0][0] - down.points[0][0], 24)
        self.assertLessEqual(down.label_rect.right, down.points[0][0] - 8)
        self.assertGreaterEqual(up.label_rect.left, up.points[0][0] + 8)
        self.assertEqual(scene.node("b").rect.top - scene.node("a").rect.bottom, 52)

    def test_third_parallel_lane_is_rejected(self):
        d = diagram(["a", "b"], [("a", "b"), ("b", "a"), ("a", "b")])
        diagnostic = failure(self, d)
        self.assertEqual((diagnostic.code, diagnostic.span.line), (Code.ROUTE, 5))
        self.assertEqual([r.span.line for r in diagnostic.related], [3, 4])



class WidthBoundaryTests(unittest.TestCase):
    """Hand-calculated widths with stubbed text: 10 px a character, box
    titles plus 24 px but at least 96, frame titles plus 32, 16 px frame
    padding. Each drawing fits its width exactly, is unchanged one pixel
    wider and fails one pixel narrower, citing the text that sets it."""

    def boundary(self, d, width, lines):
        scene = render(d, dataclasses.replace(CONFIG, width=width))
        self.assertEqual(scene.width, width)
        self.assertEqual(render(d, dataclasses.replace(CONFIG, width=width + 1)), scene)
        diagnostic = failure(self, d, dataclasses.replace(CONFIG, width=width - 1))
        self.assertEqual(diagnostic.code, Code.WIDTH)
        self.assertIn("1 px short", diagnostic.message)
        self.assertIn(f"measures {width} px", diagnostic.message)
        self.assertTrue(set(lines) <= {r.span.line for r in diagnostic.related}, diagnostic.related)
        return scene, diagnostic

    def test_bypass_ends_at_its_lane_stroke(self):
        # boxes span -48..48; the lane clears the source label "m1" (20 px)
        # by 8 px each side: 48 + 20 + 16 = 84, and its stroke reaches 85
        scene, diagnostic = self.boundary(diagram(["a", "b", "c"], [("a", "c")]), 133, [4])
        self.assertEqual(scene.edge(1).points[1][0] + 1, scene.width)
        cited = {r.span.line: r.message for r in diagnostic.related}
        self.assertEqual(cited[1], "box at minimum width")  # "A" is 10 px: the minimum holds the box

    def test_asymmetric_lane_labels_reach_each_side(self):
        # two lanes at -12 and +12 about the axis; labels 8 px off them:
        # left 12 + 8 + 100 = 120, right 12 + 8 + 150 = 170
        source = ('a = component "A"\nb = component "B"\n'
                  'a -> b "aaaaaaaaaa"\nb -> a "bbbbbbbbbbbbbbb"\n')
        scene, _ = self.boundary(parse(source), 290, [3, 4])
        self.assertEqual(scene.node("a").rect.left, 120 - 48)

    def test_wide_frame_title_sets_the_width(self):
        # a 20 character title is 200 px; its header needs 200 + 32
        source = ('layer "WWWWWWWWWWWWWWWWWWWW" {\n    a = component "A"\n'
                  '    b = component "B"\n}\na -> b "m"\n')
        _, diagnostic = self.boundary(parse(source), 232, [1])
        self.assertNotIn(5, {r.span.line for r in diagnostic.related})

    def test_anchored_row_cites_the_gap_between_its_anchors(self):
        # a and b sit 96 + (120 + 16) = 232 apart, centre to centre; the
        # 204 px boxes under them reach 102 past each centre
        source = ('layer "Top" across {\n    a = component "A"\n    b = component "B"\n}\n'
                  'c = component "CCCCCCCCCCCCCCCCCC"\nd = component "DDDDDDDDDDDDDDDDDD"\n'
                  'c under a\nd under b\na -> b "xxxxxxxxxxxx"\n')
        scene, _ = self.boundary(parse(source), 436, [5, 6, 7, 8, 9])
        centre = lambda r: r.left + r.width // 2
        self.assertEqual(centre(scene.node("c").rect), centre(scene.node("a").rect))
        self.assertEqual(centre(scene.node("d").rect), centre(scene.node("b").rect))


class GroupedBypassTests(unittest.TestCase):
    """Spec E bypasses inside frames use the same construction as at the root."""

    def relative(self, scene):
        origin = scene.node("explorer").rect
        shift = lambda p: (p[0] - origin.x, p[1] - origin.y)
        return ([[shift(p) for p in e.points] for e in scene.edges],
                [e.label_rect.translate(-origin.x, -origin.y) for e in scene.edges],
                [n.rect.translate(-origin.x, -origin.y) for n in scene.nodes])

    def test_shared_flow_survives_grouping(self):
        scenes = [render(parse(nest(SHARED, depth) + SHARED_MESSAGES)) for depth in (0, 1, 2)]
        for depth, scene in enumerate(scenes):
            with self.subTest(depth=depth):
                self.assertEqual([e.key for e in scene.edges], list(range(1, 8)))
                boxes = [n.rect for n in scene.nodes]
                for key in (2, 7):
                    lane = scene.edge(key).points[1][0]
                    self.assertEqual(len(scene.edge(key).points), 4)
                    self.assertGreater(lane, max(b.right for b in boxes))
                    self.assertGreater(lane, max(e.label_rect.right for e in scene.edges))
                self.assertGreater(scene.edge(2).points[1][0], scene.edge(7).points[1][0])
                for frame in scene.frames:
                    for edge in scene.edges:
                        self.assertTrue(frame.rect.contains(edge.label_rect))
                        self.assertTrue(all(frame.rect.left < x < frame.rect.right for x, _ in edge.points))
                self.assertEqual(self.relative(scene), self.relative(scenes[0]))

    def test_right_channel_blocked_by_a_neighbour_mirrors_left(self):
        source = ('group "G" across {\n    group "S" {\n        a = component "A"\n'
                  '        b = component "B"\n        c = component "C"\n    }\n'
                  '    y = component "Y"\n}\na -> c "skip"\nb -> y "call"\n')
        scene = render(parse(source))
        lane = scene.edge(1).points[1][0]
        stack = [scene.node(k).rect for k in "abc"]
        self.assertLess(lane, min(r.left for r in stack))
        self.assertLess(scene.frame((0, 0)).rect.left, lane)
        self.assertEqual(scene.edge(1).points[0][0], scene.node("a").rect.left)
        self.assertLessEqual(scene.edge(1).label_rect.right, scene.node("a").rect.left - 8)

    def test_both_channels_blocked_reports_the_preferred_conflict(self):
        source = ('group "G" across {\n    x = component "X"\n    group "S" {\n'
                  '        a = component "A"\n        b = component "B"\n        c = component "C"\n'
                  '    }\n    y = component "Y"\n}\na -> c "skip"\nx -> b "in"\nb -> y "out"\n')
        diagnostic = failure(self, parse(source))
        self.assertEqual((diagnostic.code, diagnostic.span.line), (Code.ROUTE, 10))
        self.assertIn(12, [r.span.line for r in diagnostic.related])

    def test_bypass_ignores_element_names(self):
        original = nest(SHARED, 1) + SHARED_MESSAGES
        renamed = original
        for name in ("explorer", "explore", "vm", "play", "session"):
            renamed = renamed.replace(f"{name} ", f"z{name} ")
        a = render(parse(original))
        b = render(parse(renamed))
        self.assertEqual([e.points for e in a.edges], [e.points for e in b.edges])


if __name__ == "__main__":
    unittest.main()
