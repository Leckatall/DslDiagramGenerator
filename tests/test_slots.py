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
        wide.separation = 40
        with self.assertRaises(DiagramError) as caught:
            render_with(wide)
        d = caught.exception.diagnostics[0]
        self.assertIs(d.code, Code.PLUGIN)
        self.assertIn("cannot keep 40 px apart", d.message)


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
