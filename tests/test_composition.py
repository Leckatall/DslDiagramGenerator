"""Stage 2: vertical bypasses work at the root and inside frames (spec E)."""

import re
import unittest

import test_frame_safety as fs
import test_layout as base

from dsl_diagram.model import Code, DiagramError

STACK = '        a = component "A"\n        b = component "B"\n        c = component "C"\n'
ROW = 'group "Row" across {\n    left = component "Left"\n    group "Stack" down {\n' + STACK + '    }\n}\na -> c "skip"\n'
MIRROR = 'group "Row" across {\n    group "Stack" down {\n' + STACK + '    }\n    e = component "East"\n}\na -> c "skip"\nb -> e "out"\n'
ANCHOR = 'top = component "Top"\nlayer "L" {\n' + STACK + '}\na under top\ntop -> a "down"\na -> c "skip"\n'


def wrapped(depth, text=fs.SHARED, nodes=5):
    lines = text.splitlines()
    return "\n".join([f'layer "F{i}" {{' for i in range(depth)] + lines[:nodes] + ["}"] * depth + lines[nodes:]) + "\n"


def lane(e):
    return e.points[1][0]


class CompositionTests(unittest.TestCase):
    def test_shared_flow_at_root_and_under_frames(self):
        for depth in (0, 1, 2):
            with self.subTest(depth=depth):
                d, scene = fs.build(wrapped(depth))
                fs.check(self, d, scene)
                self.assertEqual([e.key for e in scene.edges], list(range(1, 8)))
                tops = [n.rect.top for n in scene.nodes]
                self.assertEqual(tops, sorted(set(tops)))
                outer, inner = scene.edge(2), scene.edge(7)
                self.assertEqual((len(outer.points), len(inner.points)), (4, 4))
                self.assertGreaterEqual(lane(outer) - lane(inner), 24)
                reach = max([n.rect.right for n in scene.nodes] + [e.label_rect.right for e in scene.edges
                                                                    if e.key not in (2, 7)])
                self.assertGreater(lane(inner), reach)
                self.assertLess(outer.points[0][1], inner.points[-1][1])  # upper box: outer on top
                self.assertLess(inner.points[0][1], outer.points[-1][1])  # lower box: inner on top

    def test_wrapped_flow_keeps_its_label_inside_the_frame(self):
        for depth in (0, 1):
            d, scene = fs.build(wrapped(depth, 'a = component "A"\nb = component "B"\na -> b "a long label here"', 2))
            fs.check(self, d, scene)
            self.assertEqual(scene.edge(1).label_rect.right, scene.edge(1).points[0][0] - 8)

    def test_stack_beside_a_sibling_and_mirrored_channel(self):
        d, scene = fs.build(ROW)
        fs.check(self, d, scene)
        self.assertGreater(lane(scene.edge(1)), max(scene.node(k).rect.right for k in "abc"))
        d, scene = fs.build(MIRROR)
        fs.check(self, d, scene)
        self.assertLess(lane(scene.edge(1)), min(scene.node(k).rect.left for k in "abc"))

    def test_anchored_centre_survives_a_bypass(self):
        d, scene = fs.build(ANCHOR)
        fs.check(self, d, scene)
        centre = lambda k: 2 * scene.node(k).rect.left + scene.node(k).rect.width
        self.assertEqual(centre("a"), centre("top"))

    def test_valid_mirror_at_a_narrow_cap_reports_width(self):
        _, scene = fs.build(MIRROR)
        with self.assertRaises(DiagramError) as caught:
            fs.build(MIRROR, base.config(scene.width - 1))
        self.assertEqual(caught.exception.diagnostics[0].code, Code.WIDTH)

    def test_repeatable_and_rename_invariant(self):
        text = wrapped(1)
        renamed = re.sub(r"\b(explorer|explore|vm|play|session)\b", r"x_\1", text)
        a, b = fs.build(text)[1], fs.build(renamed)[1]
        self.assertEqual(a, fs.build(text)[1])
        self.assertEqual([e.points for e in a.edges], [e.points for e in b.edges])

    def test_unsupported_arrangements_still_fail(self):
        layer = 'layer "L" {\n    a = component "A"\n    b = component "B"\n    c = component "C"\n    d = component "D"\n}\n'
        blocked = MIRROR.replace('group "Stack"', 'w = component "West"\n    group "Stack"') + 'w -> b "in"\n'
        cases = [(layer + 'a -> c "first"\nb -> d "second"\n', 8, 7),
                 (layer + 'a -> b "1"\nb -> a "2"\na -> b "3"\n', 9, 8),
                 ('group "G" across {\n a = component "A"\n b = component "B"\n c = component "C"\n}\na -> c "skip"\n', 6, None),
                 (blocked, 10, None)]
        for text, line, related in cases:
            with self.subTest(text=text), self.assertRaises(DiagramError) as caught:
                fs.build(text)
            diag = caught.exception.diagnostics[0]
            self.assertEqual(diag.code, Code.ROUTE)
            self.assertIn(line, [diag.span.line] + [r.span.line for r in diag.related])
            if related:
                self.assertEqual(diag.span.line, line)
                self.assertIn(related, [r.span.line for r in diag.related])


if __name__ == "__main__":
    unittest.main()
