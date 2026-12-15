"""Checked provider operations, and the split of providers.py into
built-ins, discovery and validation behind an unchanged public module."""

from __future__ import annotations

import subprocess
import sys
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

from dsl_diagram import (
    _provider_builtins,
    _provider_checks,
    _provider_discovery,
    _xml,
    elbow,
    providers,
)
from dsl_diagram import _provider_calls as checked
from dsl_diagram.model import (
    Code,
    Corridor,
    Diagnostic,
    DiagramError,
    DrawRect,
    Incident,
    Measure,
    MeasureRequest,
    PaintRequest,
    Passage,
    PassageCandidate,
    ProviderDescriptor,
    Rect,
    Role,
    RouteConflict,
    RouteRequest,
    Side,
    SlotPlan,
    SlotRequest,
    Spacing,
    Span,
    Stage,
    TextBlock,
)


def span(line: int) -> Span:
    return Span("t.diagram", line, 1, line, 9)


def block(width: int = 66, lines: int = 2) -> TextBlock:
    return TextBlock(("x",) * lines, (width,) * lines, width, 20 * lines, 20, 15, False)


TITLE = TextBlock(("Port",), (130,), 130, 20, 20, 16, True)
PORT_SPAN, E3_SPAN, E4_SPAN = span(7), span(21), span(22)
E3 = Incident(3, Side.WEST, Side.SOUTH, block(66))
E4 = Incident(4, Side.SOUTH, Side.WEST, block(75))
BOUNDS = Rect(0, 0, 154, 232)
OFFSETS = {"e3.west.entry": 128, "e3.south.exit": 138, "e4.west.exit": 144, "e4.south.entry": 114}
REQUEST = RouteRequest("port", PORT_SPAN, BOUNDS, OFFSETS, {3: Rect(8, 80, 66, 40)}, (Rect(0, 0, 154, 40),))
SPANS = {3: E3_SPAN, 4: E4_SPAN}


def elbow_plan() -> SlotPlan:
    port = elbow.ElbowTransit()
    m = port.measure(MeasureRequest("port", PORT_SPAN, TITLE, Spacing(), (E3, E4)))
    return port.slots(SlotRequest("port", PORT_SPAN, m, (E3, E4)))


class Fixed:
    """A provider whose every operation returns ``result``, or raises it."""

    role = Role.TRANSIT

    def __init__(self, result, dash=None):
        self.result = result
        if dash is not None:
            self.dash = dash

    def _answer(self, request):
        if isinstance(self.result, BaseException):
            raise self.result
        return self.result

    measure = slots = route = paint = _answer


class PublicModuleTests(unittest.TestCase):
    def test_providers_reexports_the_private_parts(self):
        for name, part in [("BoxProvider", _provider_builtins), ("builtin_providers", _provider_builtins),
                           ("NOTICE_DASH", _provider_builtins), ("baseline", _provider_builtins),
                           ("check_route", _provider_checks), ("check_passage", _provider_checks),
                           ("plugin_error", _provider_checks), ("call", checked),
                           ("GROUP", _provider_discovery)]:
            with self.subTest(name=name):
                self.assertIs(getattr(providers, name), getattr(part, name))

    def test_former_module_names_remain(self):
        from dsl_diagram import model
        for name in ["API_VERSION", "Anchor", "Code", "Command", "Corridor", "Diagnostic", "DiagramError",
                     "DrawLine", "DrawPolygon", "DrawRect", "DrawText", "ExternalLabel", "Incident", "Insets",
                     "Measure", "MeasureRequest", "Paint", "PaintRequest", "Passage", "PassageCandidate",
                     "ProjectConfig", "Provider", "ProviderDescriptor", "Rect", "Registry", "Role",
                     "RouteConflict", "RouteRequest", "RouteResult", "Side", "Slot", "SlotPlan", "SlotRequest",
                     "SlotUse", "Spacing", "Span", "Stage", "TextBlock"]:
            with self.subTest(name=name):
                self.assertIs(getattr(providers, name), getattr(model, name))
        self.assertEqual([n for n in providers.__all__ if not hasattr(providers, n)], [])

    def test_plugin_importing_records_from_providers_registers(self):
        def register():
            from dsl_diagram.providers import (
                API_VERSION,
                BoxProvider,
                ProviderDescriptor,
            )
            return ProviderDescriptor(api=API_VERSION, providers={"node": BoxProvider()})

        entry = mock.Mock(group=providers.GROUP, value="legacy:register", dist=None, load=lambda: register)
        entry.name = "legacy"
        config = mock.Mock(kinds={}, value_spans={})
        registry = providers.load_registry(["legacy"], config, entry_points=lambda: [entry])
        self.assertIsInstance(registry["legacy.node"], providers.BoxProvider)

    def test_load_registry_takes_builtins_from_the_public_module(self):
        fake = {"box": _provider_builtins.BoxProvider()}
        config = mock.Mock(kinds={}, value_spans={})
        with mock.patch.object(providers, "builtin_providers", lambda: fake):
            registry = providers.load_registry([], config, entry_points=list)
        self.assertEqual(dict(registry), fake)


class DependencyTests(unittest.TestCase):
    def test_provider_modules_do_not_load_the_serialiser(self):
        code = ("import sys, dsl_diagram.providers, dsl_diagram._provider_calls; "
                "print('dsl_diagram.svg' in sys.modules)")
        root = Path(__file__).resolve().parents[1]
        out = subprocess.run([sys.executable, "-B", "-c", code], cwd=root, capture_output=True, text=True,
                             check=True)
        self.assertEqual(out.stdout.strip(), "False")

    def test_xml_char_boundaries(self):
        allowed = [0x9, 0xA, 0xD, 0x20, 0xD7FF, 0xE000, 0xFFFD, 0x10000, 0x10FFFF]
        refused = [0x0, 0x8, 0xB, 0xC, 0x1F, 0xD800, 0xDFFF, 0xFFFE, 0xFFFF]
        self.assertEqual([c for c in allowed if not _xml.xml_char_ok(chr(c))], [])
        self.assertEqual([c for c in refused if _xml.xml_char_ok(chr(c))], [])


class DiscoveryTests(unittest.TestCase):
    def test_build_registry_copies_builtins(self):
        builtins = _provider_builtins.builtin_providers()
        box = builtins["box"]
        registry = _provider_discovery.build_registry(builtins, [], mock.Mock(kinds={}, value_spans={}),
                                                      option="providers", entry_points=list)
        self.assertEqual(dict(registry), builtins)
        builtins.pop("box")  # a later change to the input must not reach the registry
        self.assertIs(registry["box"], box)
        with self.assertRaises(TypeError):
            registry["box"] = None

    def test_installed_entry_points_query_the_group(self):
        with mock.patch.object(_provider_discovery.metadata, "entry_points", return_value=["e"]) as found:
            self.assertEqual(_provider_discovery.installed_entry_points(), ["e"])
        found.assert_called_once_with(group="dsl_diagram.providers")

    def test_descriptor_problems(self):
        transit = elbow.ElbowTransit()
        unpainted = type("Unpainted", (), {"role": Role.NODE, "measure": Fixed._answer,
                                           "slots": Fixed._answer, "route": Fixed._answer})()
        cases = [
            (object(), "not a ProviderDescriptor"),
            (ProviderDescriptor(api=True, providers={"t": transit}), "API True"),
            (ProviderDescriptor(api=1, providers={}), "no providers"),
            (ProviderDescriptor(api=1, providers={"9t": transit}), "not an identifier"),
            (ProviderDescriptor(api=1, providers={"t": unpainted}), "does not implement paint"),
            (ProviderDescriptor(api=1, providers={"m": _provider_builtins.MessageProvider(None)}), "dash tuple"),
        ]
        for descriptor, contains in cases:
            with self.subTest(contains=contains):
                self.assertIn(contains, _provider_discovery.descriptor_problem(descriptor))
        self.assertIsNone(_provider_discovery.descriptor_problem(elbow.register()))


class MeasureAndSlotTests(unittest.TestCase):
    def test_measure_failure_cites_the_leaf_and_keeps_the_cause(self):
        boom = RuntimeError("boom")
        request = MeasureRequest("port", PORT_SPAN, TITLE, Spacing(), (E3,))
        with self.assertRaises(DiagramError) as caught:
            checked.measure({"t": Fixed(boom)}, "t", request)
        d = caught.exception.diagnostics[0]
        self.assertEqual((d.code, d.span), (Code.PLUGIN, PORT_SPAN))
        self.assertIn("provider 't' failed in measure for 'port': RuntimeError: boom", d.message)
        self.assertIs(caught.exception.__cause__, boom)

    def test_measure_checks_corridors_against_the_request_incidents(self):
        corridor = Measure(20, 20, corridors=(Corridor("c", 4, Rect(0, 0, 10, 10)),))
        request = MeasureRequest("port", PORT_SPAN, TITLE, Spacing(), (E3,))
        with self.assertRaises(DiagramError) as caught:
            checked.measure({"t": Fixed(corridor)}, "t", request)
        self.assertIn("names edge 4, which is not incident", caught.exception.diagnostics[0].message)
        with_e4 = replace(request, incidents=(E3, E4))
        self.assertIs(checked.measure({"t": Fixed(corridor)}, "t", with_e4), corridor)

    def test_frame_measure_names_no_element(self):
        request = MeasureRequest("Layer", PORT_SPAN, TITLE, Spacing(), ())
        with self.assertRaises(DiagramError) as caught:
            checked.measure_frame({"f": Fixed(None)}, "f", request)
        d = caught.exception.diagnostics[0]
        self.assertEqual(d.message, "provider 'f' failed in measure: result is not a Measure")
        self.assertEqual(d.span, PORT_SPAN)

    def test_slots_are_checked_against_the_request_incidents(self):
        plan = elbow_plan()
        request = SlotRequest("port", PORT_SPAN, Measure(154, 128), (E3, E4))
        self.assertIs(checked.slots({"t": Fixed(plan)}, "t", request), plan)
        with self.assertRaises(DiagramError) as caught:
            checked.slots({"t": Fixed(plan)}, "t", replace(request, incidents=(E3,)))
        self.assertIn("failed in slots for 'port'", caught.exception.diagnostics[0].message)


class TransitPassageTests(unittest.TestCase):
    def passages(self, result, plan=None):
        return checked.transit_passages({"t": Fixed(result)}, "t", REQUEST, plan or elbow_plan(),
                                        span=E3_SPAN, spans=SPANS)

    def failure(self, result) -> DiagramError:
        with self.assertRaises(DiagramError) as caught:
            self.passages(result)
        return caught.exception

    def test_chooses_each_first_candidate_in_edge_order(self):
        e3 = PassageCandidate(((0, 128), (138, 128), (138, 232)), Rect(8, 80, 66, 40))
        e4 = PassageCandidate(((114, 232), (114, 144), (0, 144)))
        later = PassageCandidate(((114, 232), (114, 180), (40, 180), (40, 144), (0, 144)))  # G11: valid, unused
        chosen = self.passages((Passage(4, (e4, later)), Passage(3, (e3,))))
        self.assertEqual(list(chosen.items()), [(3, e3), (4, e4)])

    def test_every_candidate_is_checked(self):
        unjoined = PassageCandidate(((0, 128), (10, 128)))  # G11: invalid even though never chosen
        e3 = PassageCandidate(((0, 128), (138, 128), (138, 232)), Rect(8, 80, 66, 40))
        e4 = PassageCandidate(((114, 232), (114, 144), (0, 144)))
        d = self.failure((Passage(4, (e4, unjoined)), Passage(3, (e3,)))).diagnostics[0]
        self.assertEqual(d.code, Code.PLUGIN)
        self.assertIn("candidate 1 of e4 passage does not join", d.message)

    def test_matches_the_elbow_route(self):
        result = elbow.ElbowTransit().route(REQUEST)
        chosen = self.passages(result)
        self.assertEqual(chosen, {p.edge: p.candidates[0] for p in result})

    def test_a_valid_conflict_is_returned_for_layout(self):
        conflict = RouteConflict((4,), "blocked", Side.SOUTH)
        self.assertIs(self.passages(conflict), conflict)

    def test_check_failures_cite_the_edge_and_the_transit(self):
        result = elbow.ElbowTransit().route(REQUEST)
        bad = tuple(Passage(4, (PassageCandidate(((114, 232), (114, 150), (0, 150))),)) if p.edge == 4 else p
                    for p in result)
        d = self.failure(bad).diagnostics[0]
        self.assertEqual((d.code, d.span), (Code.PLUGIN, E4_SPAN))
        self.assertIn("provider 't' failed in route for 'port': e4 passage does not join", d.message)
        self.assertEqual([(r.span, r.message) for r in d.related], [(PORT_SPAN, "transit declaration")])

    def test_malformed_result_cites_the_first_message(self):
        d = self.failure([]).diagnostics[0]
        self.assertEqual((d.span, d.related[-1].message), (E3_SPAN, "transit declaration"))

    def test_exception_keeps_its_cause(self):
        boom = RuntimeError("boom")
        error = self.failure(boom)
        self.assertIs(error.__cause__, boom)
        self.assertEqual(error.diagnostics[0].related[-1].span, PORT_SPAN)

    def test_provider_diagnostics_keep_order_and_only_plugin_gains_the_transit(self):
        reported = [providers.plugin_error("t", "route", None, "first"),
                    Diagnostic(Code.ROUTE, "a note", Stage.LAYOUT),
                    providers.plugin_error("t", "route", None, "second")]
        error = self.failure(DiagramError(reported))
        self.assertEqual([d.message for d in error.diagnostics],
                         [d.message for d in DiagramError(reported).diagnostics])
        for d in error.diagnostics:
            self.assertEqual(len(d.related), 1 if d.code is Code.PLUGIN else 0, d)

    def test_diagnostics_without_plugin_pass_through_unchanged(self):
        raised = DiagramError(Diagnostic(Code.ROUTE, "geometric", Stage.LAYOUT))
        self.assertIs(self.failure(raised), raised)


class PaintAndDashTests(unittest.TestCase):
    def test_paint_checks_against_the_request_bounds(self):
        request = PaintRequest("box", PORT_SPAN, Rect(0, 0, 100, 60), TITLE)
        inside = (DrawRect(Rect(0, 0, 100, 60)),)
        self.assertIs(checked.paint({"b": Fixed(inside)}, "b", request), inside)
        with self.assertRaises(DiagramError) as caught:
            checked.paint({"b": Fixed((DrawRect(Rect(0, 0, 101, 60)),))}, "b", request)
        d = caught.exception.diagnostics[0]
        self.assertEqual(d.span, PORT_SPAN)
        self.assertIn("failed in paint for 'box': DrawRect lies outside", d.message)

    def test_message_dash(self):
        self.assertEqual(checked.message_dash({"m": Fixed(())}, "m", E3_SPAN, element="e3"), ())
        self.assertEqual(checked.message_dash({"m": Fixed((), dash=(7, 4))}, "m", E3_SPAN, element="e3"), (7, 4))
        with self.assertRaises(DiagramError) as caught:
            checked.message_dash({"m": Fixed((), dash=(0,))}, "m", E3_SPAN, element="e3")
        d = caught.exception.diagnostics[0]
        self.assertEqual(d.span, E3_SPAN)
        self.assertIn("provider 'm' failed in dash for 'e3'", d.message)


if __name__ == "__main__":
    unittest.main()
