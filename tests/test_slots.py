"""G10 · slot plans: infeasible plans are PLUGIN before layout, and
separation and equalities are honoured or reported."""

from __future__ import annotations

import dataclasses
import unittest

import test_layout
from test_lane_reach import FULFILMENT

from dsl_diagram import DiagramError
from dsl_diagram._diagnostics import Code
from dsl_diagram._provider_api import Slot, SlotPlan, SlotUse
from dsl_diagram._provider_checks import slot_plan_problem
from dsl_diagram._scene import Side
from dsl_diagram.elbow import ElbowTransit

W, E, S = Side.WEST, Side.EAST, Side.SOUTH


def slot(name, side, low, high, use=SlotUse.ENTRY, edge=1):
    return Slot(name, edge, side, use, low, high)


class PlanProblemTest(unittest.TestCase):
    """G10 task 2: feasibility pre-check without geometry."""

    def test_feasible_plans_pass(self):
        plan = SlotPlan((slot("a", W, 16, 100), slot("b", W, 16, 100, edge=2), slot("c", E, 40, 90, SlotUse.EXIT)),
                        16, (("a", "c"),))
        self.assertIsNone(slot_plan_problem(plan))

    def test_equality_on_adjacent_sides(self):
        plan = SlotPlan((slot("a", W, 0, 9), slot("b", S, 0, 9, SlotUse.EXIT)), 16, (("a", "b"),))
        self.assertIn("only opposite sides", slot_plan_problem(plan))

    def test_equal_slots_without_common_range(self):
        plan = SlotPlan((slot("a", W, 0, 9), slot("b", E, 20, 30, SlotUse.EXIT)), 16, (("a", "b"),))
        self.assertIn("share no offset", slot_plan_problem(plan))

    def test_separation_beyond_range(self):
        plan = SlotPlan((slot("a", W, 16, 40), slot("b", W, 16, 40, edge=2)), 40)
        self.assertIn("cannot keep 40 px apart", slot_plan_problem(plan))


class Spread(ElbowTransit):
    separation = 24

    def slots(self, request):
        return dataclasses.replace(super().slots(request), min_separation=self.separation)


def render_with(provider):
    original = test_layout.registry
    test_layout.registry = lambda: {**original(), "elbow.transit": provider}
    try:
        return test_layout.render(FULFILMENT, test_layout.config(693, False))
    finally:
        test_layout.registry = original


class HonourTest(unittest.TestCase):
    """G10 task 3: a provider's wider separation moves the tracks."""

    def test_west_tracks_keep_min_separation(self):
        scene = render_with(Spread())
        gate = scene.node("gate").rect
        west = sorted(y0 for e in scene.edges for (x0, y0), (x1, y1) in zip(e.points, e.points[1:])
                      if y0 == y1 and min(x0, x1) < gate.left < max(x0, x1))
        self.assertEqual(len(west), 2)
        self.assertGreaterEqual(west[1] - west[0], 24)

    def test_infeasible_provider_plan_is_plugin(self):
        wide = Spread()
        wide.separation = 400
        with self.assertRaises(DiagramError) as caught:
            render_with(wide)
        d = caught.exception.diagnostics[0]
        self.assertIs(d.code, Code.PLUGIN)
        self.assertIn("cannot keep 400 px apart", d.message)


if __name__ == "__main__":
    unittest.main()


class LaneEqualityTest(unittest.TestCase):
    """G10 task 4: a north-south equal pair shares the larger low."""

    def test_equal_low(self):
        from types import SimpleNamespace

        from dsl_diagram._horizontal import _LaneSolver

        north, south = slot("n", Side.NORTH, 20, 90), slot("s", S, 36, 90, SlotUse.EXIT)
        plan = SlotPlan((north, south), 16, (("n", "s"),))
        solver = _LaneSolver(None, SimpleNamespace(slot_plans={"t": plan}), None)
        self.assertEqual((solver._equal_low("t", north), solver._equal_low("t", south)), (36, 36))
        alone = SlotPlan((north,))
        solver = _LaneSolver(None, SimpleNamespace(slot_plans={"t": alone}), None)
        self.assertEqual(solver._equal_low("t", north), 20)


DOWN = '''group "G" down {
    a = component "Alpha"
    b = component "Bravo"
}
a -> b "go"
'''


def end_slots(low, high):
    def fake(self, request):
        return SlotPlan(tuple(Slot(f"e{i.edge}.end", i.edge, i.entry or i.exit, SlotUse.END, low, high)
                              for i in request.incidents))
    return fake


class EndSlotTest(unittest.TestCase):
    """G10: END slots of external providers are honoured and validated."""

    def test_free_lane_is_clamped_into_end_slots(self):
        from unittest import mock

        from dsl_diagram._provider_builtins import BoxProvider

        with mock.patch.object(BoxProvider, "slots", end_slots(20, 30)):
            scene = test_layout.render(DOWN, test_layout.config(693, False))
        x = scene.edges[0].points[0][0]
        for n in scene.nodes:
            self.assertLessEqual(n.rect.left + 20, x)
            self.assertLessEqual(x, n.rect.left + 30)

    def test_unreachable_end_slot_is_explicit_route(self):
        from unittest import mock

        from dsl_diagram._provider_builtins import BoxProvider

        with mock.patch.object(BoxProvider, "slots", end_slots(0, 0)), self.assertRaises(DiagramError) as caught:
            test_layout.render(DOWN, test_layout.config(693, False))
        d = caught.exception.diagnostics[0]
        self.assertIs(d.code, Code.ROUTE)


class TransitBorderTest(unittest.TestCase):
    """G08 rule: a route never runs along its transit's border."""

    def check(self, points):
        from types import SimpleNamespace

        from dsl_diagram._geometry import Draft
        from dsl_diagram._scene import Rect

        me = SimpleNamespace(diagram=SimpleNamespace(element=lambda e: SimpleNamespace(span=None)))
        route = SimpleNamespace(msg=SimpleNamespace(key=1, via="g", span=None), points=points)
        Draft._check_transit_border(me, route, Rect(100, 100, 50, 80))

    def test_crossing_passes_and_running_along_fails(self):
        self.check(((0, 120), (125, 120), (125, 300)))
        with self.assertRaises(DiagramError) as caught:
            self.check(((0, 120), (150, 120), (150, 140), (300, 140)))
        self.assertIn("runs along the border of transit 'g'", caught.exception.diagnostics[0].message)


class LaneRangeTest(unittest.TestCase):
    """G10 (D21) with G08(c): elbow publishes south ranges and the core
    moves a turn inward only as far as a narrow box below needs."""

    def render(self, title: str):
        import test_transit_directions as td

        text = td.beside(td.BROWSER, td.GATEWAY).replace('"Order management"', f'"{title}"')
        return td.Directions.render(td.Directions(), text)

    def test_narrow_box_is_reached_without_widening(self):
        scene = self.render("Orders")
        orders, gw = scene.node("orders").rect, scene.node("gw").rect
        for edge in scene.edges:
            turn = next(x for (x, y), (x2, y2) in zip(edge.points, edge.points[1:]) if x == x2 and y != y2
                        and gw.top < max(y, y2))
            self.assertLessEqual(orders.left + 16, turn)
            self.assertLessEqual(turn, orders.right - 16)
            self.assertLess(turn, gw.right - 16)  # moved inward from the outer turn
        self.assertLess(orders.width, gw.width)  # reached by moving the lane, not by G07 widening

    def test_wide_box_keeps_outer_turns(self):
        scene = self.render("Order management service")
        gw = scene.node("gw").rect
        turns = sorted({x for e in scene.edges for (x, y), (x2, y2) in zip(e.points, e.points[1:])
                        if x == x2 and gw.left < x < gw.right})
        self.assertEqual(turns, [gw.right - 16 - 24, gw.right - 16])
