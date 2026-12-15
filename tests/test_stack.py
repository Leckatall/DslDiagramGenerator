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
    Rect,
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


def render(d, config=CONFIG, registry=None):
    with mock.patch.object(layout.metrics, "measure_title",
                           lambda t, c, f: block(t.display, True)), \
         mock.patch.object(layout.metrics, "measure_label",
                           lambda m, c, f: block(m.label.display, False)):
        return layout.layout(d, config, None, registry or providers.builtin_providers())


def trials(d, registry=None):
    """The flipped bypass groups of each fresh layout trial, and the scene
    or the error that ended the search."""
    seen = []
    real = layout._Layout

    def spy(*args):
        attempt = real(*args)
        seen.append(set(attempt.flipped))
        return attempt

    with mock.patch.object(layout, "_Layout", spy):
        try:
            return seen, render(d, registry=registry)
        except DiagramError as error:
            return seen, error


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


def stacked(names, indent="        "):
    return "".join(f'{indent}{n} = component "{n.upper()}"\n' for n in names)


def sides(scene):
    """``"right"`` or ``"left"`` for each bypass, from its first lead."""
    return {e.key: "right" if e.points[1][0] > e.points[0][0] else "left" for e in scene.edges}


def assert_clear(test, scene):
    """Independent checks on placed output: every edge has its own head at
    its last point, labels clear every box, label and other path, and paths
    clear unrelated boxes and each other."""
    boxes = {n.id: n.rect for n in scene.nodes}

    def segments(e):
        return [Rect(min(x0, x1), min(y0, y1), abs(x1 - x0) + 1, abs(y1 - y0) + 1)
                for (x0, y0), (x1, y1) in zip(e.points, e.points[1:])]

    test.assertEqual(len({e.key for e in scene.edges}), len(scene.edges))
    for e in scene.edges:
        test.assertEqual(e.head[0], e.points[-1], f"e{e.key} head")
        for k, r in boxes.items():
            test.assertFalse(e.label_rect.overlaps(r), f"e{e.key} label on {k}")
            if k not in (e.source, e.target):
                test.assertFalse(any(s.overlaps(r) for s in segments(e)), f"e{e.key} path through {k}")
        for o in scene.edges:
            if o.key != e.key:
                test.assertFalse(any(e.label_rect.overlaps(s) for s in segments(o)), f"e{e.key} label on e{o.key}")
                test.assertFalse(e.label_rect.overlaps(o.label_rect), f"e{e.key} label on e{o.key} label")
                test.assertFalse(any(a.overlaps(b) for a in segments(e) for b in segments(o)),
                                 f"e{e.key} path on e{o.key}")


class DepthTests(unittest.TestCase):
    def depths(self, *intervals):
        d = diagram([f"n{i}" for i in range(6)],
                    [(f"n{a}", f"n{b}") for a, b in intervals])
        spans = {m.key: tuple(sorted(iv)) for m, iv in zip(d.messages, intervals)}
        return _stack._depths(list(d.messages), spans)

    def sides(self, *intervals):
        d = diagram([f"n{i}" for i in range(8)],
                    [(f"n{a}", f"n{b}") for a, b in intervals])
        spans = {m.key: tuple(sorted(iv)) for m, iv in zip(d.messages, intervals)}
        return _stack.sides(list(d.messages), spans)

    def test_interleaving_groups_alternate_from_their_earliest_message(self):
        # e1-e2-e3 is a chain of strict alternations; e4 nests, e5 is a separate pair with e6
        group, right = self.sides((0, 2), (3, 1), (2, 4), (0, 4), (5, 7), (6, 4))
        self.assertEqual(group, {1: 1, 2: 1, 3: 1, 4: 4, 5: 5, 6: 5})
        self.assertEqual(right, {1: True, 2: False, 3: True, 4: True, 5: True, 6: False})

    def test_touching_and_nested_spans_do_not_interleave(self):
        group, right = self.sides((0, 2), (2, 4), (0, 4), (1, 2))
        self.assertEqual(group, {1: 1, 2: 2, 3: 3, 4: 4})
        self.assertTrue(all(right.values()))

    def test_equal_spans_put_the_earlier_message_outside(self):
        self.assertEqual(self.depths((0, 3), (3, 0)), {1: 1, 2: 0})

    def test_shorter_inside_longer_regardless_of_order(self):
        self.assertEqual(self.depths((0, 4), (1, 3)), {1: 1, 2: 0})
        self.assertEqual(self.depths((1, 3), (0, 4)), {1: 0, 2: 1})

    def test_disjoint_and_touching_intervals_share_a_lane(self):
        self.assertEqual(self.depths((0, 2), (3, 5)), {1: 0, 2: 0})
        self.assertEqual(self.depths((0, 2), (2, 4)), {1: 0, 2: 0})

    def test_odd_cycle_is_rejected_citing_all_three_spans(self):
        # A -> D, B -> E, C -> F: every pair alternates, so two sides cannot separate them
        d = diagram(list("abcdef"), [("a", "d"), ("b", "e"), ("c", "f")])
        diagnostic = failure(self, d)
        self.assertEqual((diagnostic.code, diagnostic.span.line), (Code.ROUTE, 9))
        self.assertEqual([r.span.line for r in diagnostic.related], [7, 8])
        self.assertIn("odd cycle", diagnostic.message)
        self.assertIn("(e1, e2, e3)", diagnostic.message)
        self.assertIn("route it through another node", diagnostic.fix)

    def test_odd_cycle_inside_a_containing_bypass_cites_only_the_cycle(self):
        d = diagram(list("abcdefgh"), [("g", "a"), ("a", "d"), ("b", "e"), ("c", "f")])
        diagnostic = failure(self, d)
        self.assertEqual((diagnostic.span.line, [r.span.line for r in diagnostic.related]), (12, [10, 11]))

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


class OppositeSideTests(unittest.TestCase):
    """A -> C and B -> D alternate in one stack, so declaration order holds
    with the earlier message on the right and the later on the left."""

    def check_pair(self, scene, right, left):
        stack = [n.rect for n in scene.nodes]
        self.assertEqual(sides(scene), {right: "right", left: "left"})
        for key, side in ((right, "right"), (left, "left")):
            e = scene.edge(key)
            self.assertEqual(len(e.points), 4)
            src, dst = scene.node(e.source).rect, scene.node(e.target).rect
            ends = (src.right, dst.right) if side == "right" else (src.left, dst.left)
            self.assertEqual((e.points[0][0], e.points[-1][0]), ends)
            lane = e.points[1][0]
            if side == "right":
                self.assertGreater(lane, max(b.right for b in stack))
                self.assertGreater(lane, e.label_rect.right)
            else:
                self.assertLess(lane, min(b.left for b in stack))
                self.assertLess(lane, e.label_rect.left)
        assert_clear(self, scene)

    def test_four_nodes_route_on_opposite_sides(self):
        d = diagram(list("abcd"), [("a", "c"), ("b", "d")])
        scene = render(d)
        self.check_pair(scene, 1, 2)
        self.assertEqual(render(d), scene)

    def test_directions_and_message_order(self):
        cases = [([("a", "c"), ("b", "d")], 1, 2), ([("c", "a"), ("b", "d")], 1, 2),
                 ([("a", "c"), ("d", "b")], 1, 2), ([("c", "a"), ("d", "b")], 1, 2),
                 ([("b", "d"), ("a", "c")], 1, 2), ([("d", "b"), ("c", "a")], 1, 2)]
        for edges, right, left in cases:
            with self.subTest(edges=edges):
                self.check_pair(render(diagram(list("abcd"), edges)), right, left)

    def test_geometry_ignores_names(self):
        a = render(diagram(list("abcd"), [("a", "c"), ("b", "d")]))
        b = render(diagram(["zz", "y", "xxx", "w"], [("zz", "xxx"), ("y", "w")]))
        self.assertEqual([e.points for e in a.edges], [e.points for e in b.edges])
        self.assertEqual([e.label_rect for e in a.edges], [e.label_rect for e in b.edges])

    def test_root_and_enclosing_down_frames(self):
        messages = 'a -> c "first"\nb -> d "second"\n'
        scenes = [render(parse(nest(stacked("abcd", ""), depth) + messages)) for depth in (0, 1, 2)]
        relative = []
        for depth, scene in enumerate(scenes):
            with self.subTest(depth=depth):
                self.check_pair(scene, 1, 2)
                for frame in scene.frames:
                    for e in scene.edges:
                        self.assertTrue(frame.rect.contains(e.label_rect))
                        self.assertTrue(all(frame.rect.left < x < frame.rect.right for x, _ in e.points))
                origin = scene.node("a").rect
                relative.append([[(x - origin.x, y - origin.y) for x, y in e.points] for e in scene.edges])
        self.assertEqual(relative[1], relative[0])
        self.assertEqual(relative[2], relative[0])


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

    def test_opposite_bypasses_end_at_both_lane_strokes(self):
        # each lane sits 84 px from the axis, past its source label, and its
        # stroke reaches 85 on each side: 2 * 85 = 170
        scene, _ = self.boundary(diagram(list("abcd"), [("a", "c"), ("b", "d")]), 170, [5, 6])
        self.assertEqual(scene.edge(1).points[1][0] + 1, scene.width)
        self.assertEqual(scene.edge(2).points[1][0] - 1, 0)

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

    def row(self, west, stack, east, messages):
        """An across group of an optional west box, one stack and an
        optional east box, then the messages."""
        body = ('group "G" across {\n' + ('    w = component "W"\n' if west else "")
                + '    group "S" {\n' + stacked(stack) + "    }\n"
                + ('    y = component "Y"\n' if east else "") + "}\n")
        return parse(body + messages)

    PAIR = 'a -> c "one"\nb -> d "two"\n'

    def test_blocked_left_route_flips_the_pair(self):
        # w -> c crosses the left channel of b -> d; flipped, a -> c ends at c
        seen, scene = trials(self.row(True, "abcd", False, self.PAIR + 'w -> c "in"\n'))
        self.assertEqual(seen, [set(), {1}])
        self.assertEqual({k: v for k, v in sides(scene).items() if k < 3}, {1: "left", 2: "right"})
        assert_clear(self, scene)

    def test_blocked_right_route_flips_the_pair(self):
        seen, scene = trials(self.row(False, "abcd", True, self.PAIR + 'a -> y "out"\n'))
        self.assertEqual(seen, [set(), {1}])
        self.assertEqual({k: v for k, v in sides(scene).items() if k < 3}, {1: "left", 2: "right"})
        assert_clear(self, scene)

    def test_unblocked_pair_keeps_its_preferred_sides(self):
        seen, scene = trials(self.row(True, "abcd", True, self.PAIR + 'w -> d "in"\nc -> y "out"\n'))
        self.assertEqual(seen, [set()])
        self.assertEqual({k: v for k, v in sides(scene).items() if k < 3}, {1: "right", 2: "left"})

    def test_two_independent_groups_flip_in_ordinal_order(self):
        messages = 'a -> c "one"\nb -> d "two"\ne -> g "three"\nf -> h "four"\nw -> c "in"\ne -> y "out"\n'
        seen, scene = trials(self.row(True, "abcdefgh", True, messages))
        self.assertEqual(seen, [set(), {1}, {1, 3}])
        self.assertEqual({k: v for k, v in sides(scene).items() if k < 5},
                         {1: "left", 2: "right", 3: "left", 4: "right"})
        assert_clear(self, scene)

    def test_both_sides_blocked_reports_the_first_obstruction(self):
        d = self.row(True, "abcd", True, self.PAIR + 'w -> a "in"\nb -> y "out"\n')
        seen, error = trials(d)
        self.assertEqual(seen, [set(), {1}])  # one flip of the group, then give up
        with mock.patch.object(layout.metrics, "measure_title", lambda t, c, f: block(t.display, True)), \
             mock.patch.object(layout.metrics, "measure_label", lambda m, c, f: block(m.label.display, False)), \
             self.assertRaises(DiagramError) as preferred:
            layout._Layout(d, CONFIG, None, providers.builtin_providers()).run()
        (first,) = preferred.exception.diagnostics
        (diagnostic,) = error.diagnostics  # G09: the preferred failure plus the search outcome
        self.assertEqual(diagnostic.message, f"{first.message}. No supported alternative avoids it: "
                         "tried all 2 side and passage choices.")
        self.assertEqual((diagnostic.span, diagnostic.related), (first.span, first.related))
        self.assertEqual((diagnostic.code, diagnostic.span.line), (Code.ROUTE, 11))
        self.assertEqual([r.span.line for r in diagnostic.related], [14])

    def test_provider_error_in_a_retry_propagates(self):
        registry = providers.builtin_providers()
        problem = RuntimeError("paint failed")
        with mock.patch.object(registry["box"], "paint", side_effect=problem):
            seen, error = trials(self.row(True, "abcd", False, self.PAIR + 'w -> c "in"\n'), registry)
        self.assertEqual(seen, [set(), {1}])  # the blocked first trial never paints
        self.assertEqual(error.diagnostics[0].code, Code.PLUGIN)
        self.assertIs(error.__cause__, problem)

    def test_flipped_pair_at_its_exact_width(self):
        d = self.row(True, "abcd", False, self.PAIR + 'w -> c "in"\n')
        scene = render(d)
        self.assertEqual(render(d, dataclasses.replace(CONFIG, width=scene.width)), scene)
        diagnostic = failure(self, d, dataclasses.replace(CONFIG, width=scene.width - 1))
        self.assertEqual(diagnostic.code, Code.WIDTH)
        self.assertIn("1 px short", diagnostic.message)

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
