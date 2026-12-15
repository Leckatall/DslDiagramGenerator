"""G09/G11 · C8 search: canonical order, budget, outcome wording, provider
errors, width and passage growth."""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest import mock

import test_layout
from test_lane_reach import FULFILMENT

from dsl_diagram import DiagramError, layout
from dsl_diagram._diagnostics import Code, Diagnostic, Stage
from dsl_diagram._geometry import Blocked, TooWide
from dsl_diagram._provider_api import RouteConflict
from dsl_diagram._scene import Scene
from dsl_diagram.elbow import ElbowTransit

Choice = layout.Choice
SCENE = Scene(1, 1, (), (), ())


def fake_layout(outcome, groups=None, counts=None, seen=None):
    """A stand-in attempt: ``outcome(choice)`` returns a scene or raises."""

    class Fake:
        def __init__(self, diagram, config, fonts, providers, choice=None, counts_out=None):
            self.choice, self.topology = choice, SimpleNamespace(groups=groups or {})
            if counts_out is not None:
                counts_out.update(counts or {})

        def run(self):
            if seen is not None:
                seen.append(self.choice)
            return outcome(self.choice)

    return Fake


def blocked(*edges, growth=None):
    error = Blocked(Diagnostic(Code.ROUTE, "e1: path crosses e3", Stage.LAYOUT, None), edges)
    if growth:
        error.growth = growth
    return error


def search(outcome, budget=64, **kw):
    seen = []
    with mock.patch.object(layout, "_Layout", fake_layout(outcome, seen=seen, **kw)):
        s = layout._Search(None, None, None, None, budget)
        try:
            return s.run(), s, seen
        except DiagramError as error:
            return error, s, seen


class OrderTest(unittest.TestCase):
    """G09 · canonical cost order and phase 1."""

    def test_choice_cost_and_order(self):
        a, b = Choice((1,), ((5, 1),)), Choice((), ((5, 2),))
        self.assertEqual((a.cost, b.cost), (2, 2))
        self.assertLess(b.key(), a.key())

    def test_finds_flip_and_candidate_together(self):
        want = Choice((1,), ((5, 1),))

        def outcome(c):
            if c == want:
                return SCENE
            raise blocked(1)

        result, _s, seen = search(outcome, groups={1: 1, 3: 3}, counts={5: 2})
        self.assertIs(result, SCENE)
        self.assertEqual(seen[:2], [Choice(), Choice((1,))])  # phase 1 replays today's flip
        self.assertEqual(seen[-1], want)
        self.assertEqual(len(seen), len(set(seen)))


class OutcomeTest(unittest.TestCase):
    """G09 · proved, exhausted, provider and width outcomes."""

    def fail_always(self, c):
        raise blocked(1, 3)

    def test_proved_infeasible(self):
        error, s, _seen = search(self.fail_always, groups={1: 1, 3: 3}, counts={5: 2})
        (d,) = error.diagnostics
        self.assertEqual(d.code, Code.ROUTE)
        self.assertTrue(d.message.startswith("e1: path crosses e3. No supported alternative"))
        self.assertEqual(s.attempts, 8)

    def test_exhausted_budget(self):
        error, s, _ = search(self.fail_always, budget=4, groups={1: 1, 3: 3}, counts={5: 2})
        self.assertIn("Search stopped after 4 of 8 choices (budget 4)", error.diagnostics[0].message)
        self.assertEqual(s.attempts, 4)

    def test_single_choice_keeps_message(self):
        error, s, _ = search(self.fail_always)
        self.assertEqual(error.diagnostics[0].message, "e1: path crosses e3")
        self.assertEqual(s.attempts, 1)

    def test_provider_error_is_never_retried(self):
        def outcome(c):
            if c == Choice():
                raise blocked(1)
            raise DiagramError(Diagnostic(Code.PLUGIN, "boom", Stage.LAYOUT, None))

        error, s, _ = search(outcome, groups={1: 1})
        self.assertEqual(error.diagnostics[0].code, Code.PLUGIN)
        self.assertEqual(s.attempts, 2)

    def test_narrowest_width_when_none_fits(self):
        def outcome(c):
            raise TooWide(Diagnostic(Code.WIDTH, f"w{len(c.flipped)}", Stage.LAYOUT, None), 900 - 100 * len(c.flipped))

        error, _, _ = search(outcome, groups={1: 1})
        self.assertEqual(error.width, 800)

    def test_growth_is_granted_once(self):
        def outcome(c):
            if c.growth == (("gate", 0, 24),):
                return SCENE
            raise blocked(1, growth=("gate", 0, 24))

        result, _s, seen = search(outcome)
        self.assertIs(result, SCENE)
        self.assertEqual(seen, [Choice(), Choice(growth=(("gate", 0, 24),))])


class Taller(ElbowTransit):
    """Asks once for 24 px more height than its first allocation."""

    first = None

    def route(self, request):
        if self.first is None:
            self.first = request.bounds.height
        if request.bounds.height < self.first + 24:
            return RouteConflict((1,), "needs a taller band", needed_height=24)
        return super().route(request)


class GrowthTest(unittest.TestCase):
    """G11 · a transit's reported extra height is granted and routed."""

    def test_transit_grows_by_needed_height(self):
        original = test_layout.registry
        plain = test_layout.render(FULFILMENT, test_layout.config(693, False))
        test_layout.registry = lambda: {**original(), "elbow.transit": Taller()}
        try:
            grown = test_layout.render(FULFILMENT, test_layout.config(693, False))
        finally:
            test_layout.registry = original
        self.assertGreaterEqual(grown.node("gate").rect.height, plain.node("gate").rect.height + 24)


if __name__ == "__main__":
    unittest.main()


class BudgetAndDeterminismTest(unittest.TestCase):
    """G09 · default budget, ordinal-only choices and fixed line breaks."""

    def test_seven_groups_stop_at_the_default_budget(self):
        groups = {k: k for k in range(1, 8)}

        def outcome(c):
            raise blocked(*groups)

        error, s, _ = search(outcome, groups=groups)
        self.assertEqual(s.attempts, layout.SEARCH_ATTEMPTS)
        self.assertIn(f"Search stopped after 64 of {2 ** 7} choices (budget 64)", error.diagnostics[0].message)

    def test_renaming_ids_keeps_the_chosen_choice(self):
        import re

        from test_layout import OPENING

        renamed = re.sub(r"\b(explore|session|results|port|vm|table|adapter)\b(?!\")", r"x_\1", OPENING)
        renamed = renamed.replace('x_port "', 'port "')
        chosen = []
        original = layout._Search.attempt

        def spy(self, choice):
            result = original(self, choice)
            if isinstance(result, Scene):
                chosen.append(choice)
            return result

        with mock.patch.object(layout._Search, "attempt", spy):
            test_layout.render(OPENING, test_layout.config(693, True))
            test_layout.render(renamed, test_layout.config(693, True))
        self.assertEqual(len(chosen), 2)
        self.assertEqual(chosen[0], chosen[1])

    def test_line_breaks_stay_fixed_across_attempts(self):
        calls = []
        original = layout.measure_items

        def spy(diagram, topology, config, fonts, providers):
            calls.append(config.wrap_px)
            return original(diagram, topology, config, fonts, providers)

        registry = test_layout.registry
        test_layout.registry = lambda: {**registry(), "elbow.transit": Taller()}
        try:
            with mock.patch.object(layout, "measure_items", spy):
                test_layout.render(FULFILMENT, test_layout.config(693, False))
        finally:
            test_layout.registry = registry
        self.assertEqual(len(calls), 2)  # the preferred attempt, then the grown one
        self.assertEqual(len(set(calls)), 1)
