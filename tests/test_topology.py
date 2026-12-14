"""Row and leg planning before measurement (spec C.2, C.3, E). The plan
reads only the diagram and the flipped bypass groups, so no fonts or
measurement are needed."""

import dataclasses
import unittest
from pathlib import Path

from dsl_diagram import _topology, language, layout, providers
from dsl_diagram.model import Code, DiagramError, Palette, Placement, ProjectConfig, Side, Span

PALETTE = Palette("#ffffff", "#e5f4ef", "#143e32", "#294e6d")
CONFIG = ProjectConfig(
    path=Path("t.toml"), width=2000, numbered=False, font="Test", regular=Path("r.ttf"), bold=Path("b.ttf"),
    title_px=16, label_px=15, wrap_px=112,
    kinds={"component": "box", "group": "frame", "call": "solid"}, light=PALETTE, dark=PALETTE,
)


def parse(source):
    return language.resolve(language.parse(source, "t.diagram"), CONFIG, providers.builtin_providers())


def legs(plan):
    return [(l.msg.key, l.src, l.dst, l.kind, l.src_side, l.dst_side, l.depth) for l in plan.legs]


STACK = ('a = component "A"\nb = component "B"\nc = component "C"\nd = component "D"\n'
         'a -> c "one"\nb -> d "two"\na -> b "three"\n')

ACROSS = 'group "G" across {\n    a = component "A"\n    b = component "B"\n}\na -> b "go"\nb -> a "back"\n'

# root items: a; group (x, y); z
NESTED = ('a = component "A"\ngroup "G" {\n    x = component "X"\n    y = component "Y"\n}\n'
          'z = component "Z"\n')


def placed(d, *pairs):
    """``d`` with direct placements, bypassing the resolver's checks."""
    return dataclasses.replace(d, placements=tuple(
        Placement(child, anchor, Span("t.diagram", 10 + n, 1, 10 + n, 2), Span("t.diagram", 10 + n, 1, 10 + n, 2),
                  Span("t.diagram", 10 + n, 9, 10 + n, 10))
        for n, (child, anchor) in enumerate(pairs)))


def failure(test, d):
    with test.assertRaises(DiagramError) as caught:
        _topology.plan_topology(d)
    (diagnostic,) = caught.exception.diagnostics
    return diagnostic


class RowPlanTests(unittest.TestCase):
    def test_paths_rows_and_anchors(self):
        d = parse('a = component "A"\nb = component "B"\nc = component "C"\nc under a\n')
        plan = _topology.plan_topology(d)
        self.assertEqual(plan.paths, {"a": (0,), "b": (1,), "c": (2,)})
        self.assertEqual(plan.row_plan.rows, ((0,), (1, 2)))
        self.assertEqual(plan.row_plan.row_of, {0: 0, 1: 1, 2: 1})
        self.assertEqual(list(plan.row_plan.anchors), [2])
        self.assertIs(plan.row_plan.anchors[2], d.placements[0])

    def test_nested_leaf_paths(self):
        plan = _topology.plan_topology(parse(NESTED))
        self.assertEqual(plan.paths, {"a": (0,), "x": (1, 0), "y": (1, 1), "z": (2,)})
        self.assertEqual(plan.row_plan.rows, ((0,), (1,), (2,)))


class DirectPlacementTests(unittest.TestCase):
    """The resolver rejects these first; a ResolvedDiagram built directly
    still gets layout's own diagnostics, in layout's original order."""

    def test_second_anchor_is_reported_before_the_shared_rule(self):
        # y is not the first leaf either, but its item already has an anchor
        d = failure(self, placed(parse(NESTED), ("x", "a"), ("y", "a")))
        self.assertEqual((d.code, d.message, d.span.line), (Code.PLACEMENT, "'y' already has an anchor", 11))
        self.assertEqual([(r.span.line, r.message) for r in d.related], [(10, "first anchor")])

    def test_first_leaf_is_reported_before_earlier(self):
        d = failure(self, placed(parse(NESTED), ("y", "z")))
        self.assertEqual((d.code, d.message, d.span.column), (Code.PLACEMENT, "'y' is not the first leaf of its root item", 1))

    def test_anchor_must_be_earlier(self):
        d = failure(self, placed(parse(NESTED), ("x", "z")))
        self.assertEqual(d.message, "anchor 'z' must be in an earlier root item")
        self.assertEqual(d.related[0].message, "anchor declaration")

    def test_placement_must_name_leaves(self):
        self.assertEqual(failure(self, placed(parse(NESTED), ("x", "nowhere"))).message, "placement must name leaves")

    def test_cannot_return_to_an_earlier_row(self):
        d = failure(self, placed(parse(STACK), ("d", "a")))
        self.assertEqual(d.message, "'d' cannot return to the row after 'a'")

    def test_layout_reports_the_planning_failure(self):
        with self.assertRaises(DiagramError) as caught:
            layout.layout(placed(parse(NESTED), ("x", "a"), ("y", "a")), CONFIG, None, providers.builtin_providers())
        self.assertEqual(caught.exception.diagnostics[0].message, "'y' already has an anchor")


class LegPlanTests(unittest.TestCase):
    def test_across_legs_cross_slots(self):
        plan = _topology.plan_topology(parse(ACROSS))
        self.assertEqual(legs(plan), [(1, "a", "b", "h", Side.EAST, Side.WEST, 0),
                                      (2, "b", "a", "h", Side.WEST, Side.EAST, 0)])
        self.assertEqual({(l.frame, l.gap, l.first) for l in plan.legs}, {((0,), 0, True)})
        self.assertEqual(plan.groups, {})

    def test_interleaving_bypasses_alternate_and_flip_together(self):
        preferred = _topology.plan_topology(parse(STACK))
        self.assertEqual(legs(preferred), [(1, "a", "c", "b", Side.EAST, Side.EAST, 0),
                                           (2, "b", "d", "b", Side.WEST, Side.WEST, 0),
                                           (3, "a", "b", "v", Side.SOUTH, Side.NORTH, 0)])
        self.assertEqual([l.span for l in preferred.legs[:2]], [(0, 2), (1, 3)])
        self.assertEqual(preferred.groups, {1: 1, 2: 1})
        flipped = _topology.plan_topology(parse(STACK), frozenset({1}))
        self.assertEqual([l.src_side for l in flipped.legs], [Side.WEST, Side.EAST, Side.SOUTH])
        self.assertEqual(flipped.groups, preferred.groups)
        self.assertEqual(flipped.legs[2], preferred.legs[2])

    def test_nested_bypasses_take_depths(self):
        d = parse('a = component "A"\nb = component "B"\nc = component "C"\nd = component "D"\n'
                  'a -> d "outer"\na -> c "inner"\n')
        self.assertEqual([(l.src_side, l.depth) for l in _topology.plan_topology(d).legs],
                         [(Side.EAST, 1), (Side.EAST, 0)])

    def test_unreachable_leg_is_a_route_error(self):
        d = failure(self, parse('group "G" across {\n a = component "A"\n b = component "B"\n'
                                ' c = component "C"\n}\na -> c "skip"\n'))
        self.assertEqual((d.code, d.message), (Code.ROUTE, "e1: no routing rule joins 'a' and 'c'"))

    def test_planned_facts_are_read_only(self):
        plan = _topology.plan_topology(parse(STACK))
        with self.assertRaises(dataclasses.FrozenInstanceError):
            plan.legs[0].kind = "v"
        leg = layout._Leg(plan.legs[0])
        leg.pos, leg.label = 40, "lead"
        self.assertEqual((leg.kind, leg.src_side, leg.pos, leg.label), ("b", Side.EAST, 40, "lead"))
        with self.assertRaises(AttributeError):
            leg.src_side = Side.WEST

    def test_plan_is_repeatable(self):
        self.assertEqual(_topology.plan_topology(parse(STACK)), _topology.plan_topology(parse(STACK)))


if __name__ == "__main__":
    unittest.main()
