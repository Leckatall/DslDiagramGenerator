"""Malformed provider results become PLUGIN diagnostics (spec H).

Renders go through the public renderer with the packaged Lato faces, so no
reference fonts are needed. Each case substitutes one provider operation and
checks the provider, operation, reason, cited source span and cause."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import shutil
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock
from xml.etree import ElementTree as ET

from dsl_diagram import DiagramError, cli, providers, render
from dsl_diagram.elbow import ElbowTransit
from dsl_diagram.model import (
    Code,
    Diagnostic,
    DrawLine,
    DrawRect,
    DrawText,
    Measure,
    Paint,
    Passage,
    PassageCandidate,
    Rect,
    RouteConflict,
    Side,
    Slot,
    SlotPlan,
    SlotUse,
    Stage,
)
from dsl_diagram.providers import BoxProvider, MessageProvider

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "docs" / "examples"
LATO = (ROOT / "dsl_diagram" / "starter_data" / "fonts").as_posix()
OPENING = (EXAMPLES / "opening.diagram").read_text(encoding="utf-8")
HAVE_SPHINX = importlib.util.find_spec("sphinx") is not None

# opening.diagram: explore (first box) on line 2, port on line 7, e3 on
# line 21 and e4 on line 22 both pass through port.
BOX, PORT, E3, E4 = 2, 7, 21, 22

route = ElbowTransit.route
slots = ElbowTransit.slots
paint = ElbowTransit.paint


def project(directory: Path) -> Path:
    toml = (EXAMPLES / "chess.toml").read_text(encoding="utf-8")
    toml = (toml.replace('"Arial"', '"Lato"').replace("width = 693", "width = 2000")
            .replace("fonts/arialbd.ttf", f"{LATO}/Lato-Bold.ttf")
            .replace("fonts/arial.ttf", f"{LATO}/Lato-Regular.ttf"))
    path = directory / "diagram.toml"
    path.write_text(toml, encoding="utf-8")
    return path


def replaced(result, edge: int, points):
    """``result`` with ``edge``'s only candidate taking ``points``."""
    return tuple(Passage(p.edge, (PassageCandidate(points),)) if p.edge == edge else p for p in result)


class PublicRenderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.config = project(Path(tmp.name))

    def draw(self, text: str = OPENING):
        return render(text, source="opening.diagram", config=self.config, providers=["elbow"],
                      instance="opening", alt="Opening explorer")

    def failure(self, cls, operation: str, fake, *, line: int, contains: str = "") -> DiagramError:
        with mock.patch.object(cls, operation, fake), self.assertRaises(DiagramError) as caught:
            self.draw()
        error = caught.exception
        d = error.diagnostics[0]
        provider = "box" if cls is BoxProvider else "elbow.transit"
        self.assertEqual((d.code, d.span.source, d.span.line), (Code.PLUGIN, "opening.diagram", line), d)
        self.assertIn(f"provider {provider!r} failed in {operation}", d.message)
        self.assertIn(contains, d.message)
        self.assertEqual(error.exit_status, 1)
        if cls is ElbowTransit and operation == "route":
            self.assertEqual(d.related[-1].span.line, PORT)
            self.assertEqual(d.related[-1].message, "transit declaration")
        return error

    # -- valid results ------------------------------------------------------

    def test_valid_elbow_render(self):
        result = self.draw()
        scene = result.geometry
        self.assertEqual([e.via for e in scene.edges], [None, None, "port", "port", None, None, None])
        port = scene.node("port").rect
        for key in (3, 4):
            self.assertEqual(len(scene.edge(key).points), 3)
            x, y = scene.edge(key).points[1]
            self.assertTrue(port.left < x < port.right and port.top < y < port.bottom)
        self.assertEqual(len(ET.fromstring(result.svg).findall(".//{*}polygon")), 7)
        self.assertEqual(self.draw().svg, result.svg)

    def test_unstroked_two_pixel_rect_paints(self):
        def thin(self, request):
            return (DrawRect(Rect(0, 0, 2, request.bounds.height), Paint.FILL, Paint.NONE),)

        # Painting no title is allowed only without the content capability (G04 §3).
        with mock.patch.object(BoxProvider, "paint", thin), \
                mock.patch.object(BoxProvider, "capabilities", frozenset({"styles"})):
            self.assertIn('width="2"', self.draw().svg)

    # -- measure and slots --------------------------------------------------

    def test_null_padding(self):
        def measure(self, request):
            return Measure(96, 56, padding=None)

        self.failure(BoxProvider, "measure", measure, line=BOX, contains="padding")

    def test_malformed_measure_fields(self):
        cases = {
            "boolean width": Measure(True, 56),
            "rect field": Measure(96, 56, protected=(Rect(0, 0, 10.5, 10),)),
            "protected list": Measure(96, 56, protected=[Rect(0, 0, 10, 10)]),
        }
        for why, result in cases.items():
            with self.subTest(why=why):
                self.failure(BoxProvider, "measure", lambda self, request, r=result: r, line=BOX)

    def test_duplicate_slots(self):
        def duplicated(self, request):
            plan = slots(self, request)
            return replace(plan, slots=plan.slots + plan.slots[:1])

        self.failure(ElbowTransit, "slots", duplicated, line=PORT, contains="duplicate slot 'e3.west.entry'")

    def test_transit_slots_must_cover_each_passage(self):
        def without(test):
            def fake(self, request):
                plan = slots(self, request)
                return replace(plan, slots=tuple(s for s in plan.slots if not test(s)))
            return fake

        cases = [
            (lambda s: s.edge == 4 and s.use is SlotUse.ENTRY, "e4 has no entry slot"),
            (lambda s: s.edge == 3, "e3 has no entry or exit slot"),
            (lambda s: True, "e3 has no entry or exit slot"),
        ]
        for test, contains in cases:
            with self.subTest(contains=contains):
                self.failure(ElbowTransit, "slots", without(test), line=PORT, contains=contains)

    def test_slot_ranges_sides_and_edges(self):
        def changed(**fields):
            def fake(self, request):
                plan = slots(self, request)
                return replace(plan, slots=(replace(plan.slots[0], **fields),) + plan.slots[1:])
            return fake

        for fields, contains in [({"low": -1}, "range"), ({"low": 5, "high": 4}, "range"),
                                 ({"high": 2.0}, "range"), ({"edge": 1}, "not incident"),
                                 ({"side": Side.EAST}, "east side"), ({"name": ""}, "slot name")]:
            with self.subTest(fields=fields):
                self.failure(ElbowTransit, "slots", changed(**fields), line=PORT, contains=contains)

    def test_slot_uses_match_passage_or_endpoint(self):
        def end_slot(use):
            def fake(self, request):
                i = request.incidents[0]
                # G10 honours END ranges, so this valid plan leaves placement free
                return SlotPlan((Slot(f"e{i.edge}.end", i.edge, i.entry or i.exit, use, 16, 10_000),))
            return fake

        self.assertEqual(len(self.draw().geometry.edges), 7)
        with mock.patch.object(BoxProvider, "slots", end_slot(SlotUse.END)):
            self.assertEqual(len(self.draw().geometry.edges), 7)  # a valid endpoint plan
        for use in (SlotUse.ENTRY, SlotUse.EXIT):
            with self.subTest(use=use):
                self.failure(BoxProvider, "slots", end_slot(use), line=BOX, contains="needs one end slot")

        def extra_end(self, request):
            plan = slots(self, request)
            first = plan.slots[0]
            return replace(plan, slots=plan.slots + (replace(first, name="e3.end", use=SlotUse.END),))

        self.failure(ElbowTransit, "slots", extra_end, line=PORT, contains="needs entry and exit slots")

    def test_message_dash_is_checked_where_edges_use_it(self):
        builtins = providers.builtin_providers
        self.assertIn('stroke-dasharray="7 4"', self.draw().svg)  # valid built-ins
        for dash in [(0,), (4, -1), [4, 4], (4.0,), None]:
            def fake(d=dash):
                return {**builtins(), "solid": MessageProvider(d)}

            with self.subTest(dash=dash), mock.patch.object(providers, "builtin_providers", fake), \
                    self.assertRaises(DiagramError) as caught:
                self.draw()
            d = caught.exception.diagnostics[0]
            self.assertEqual((d.code, d.span.line), (Code.PLUGIN, 20))  # e2, the first solid message
            self.assertIn("provider 'solid' failed in dash for 'e2'", d.message)

    def test_slot_failure_keeps_cause(self):
        boom = RuntimeError("boom")
        error = self.failure(ElbowTransit, "slots", mock.Mock(side_effect=boom), line=PORT, contains="boom")
        self.assertIs(error.__cause__, boom)

    def test_slot_plan_type(self):
        self.failure(BoxProvider, "slots", lambda self, request: SlotPlan([]), line=BOX, contains="tuple")

    # -- route --------------------------------------------------------------

    def test_duplicate_passages_with_empty_first_candidate(self):
        def doubled(self, request):
            return (Passage(3, ()),) + route(self, request)

        self.failure(ElbowTransit, "route", doubled, line=E3, contains="more than one passage for e3")

    def test_missing_candidate_for_second_edge(self):
        def empty(self, request):
            return tuple(Passage(p.edge, ()) if p.edge == 4 else p for p in route(self, request))

        self.failure(ElbowTransit, "route", empty, line=E4, contains="no passage candidate for e4")

    def test_passage_for_unrelated_edge(self):
        def extra(self, request):
            return route(self, request) + (Passage(1, (PassageCandidate(((0, 50), (10, 50))),)),)

        self.failure(ElbowTransit, "route", extra, line=E3, contains="edge 1")

    def test_invalid_conflicts(self):
        for conflict, line, contains in [
            (RouteConflict((), "blocked"), E3, "names no edges"),
            (RouteConflict(("3",), "blocked"), E3, "names no edges"),
            (RouteConflict((1,), "blocked"), E3, "e1, which does not pass"),
            (RouteConflict((4,), " "), E4, "gives no reason"),
            (RouteConflict((4,), "blocked", "west"), E4, "is not a Side"),
            (RouteConflict((4,), "blocked", Side.WEST, needed_width=-1), E4, "nonnegative"),
            (RouteConflict((3, 4), "blocked", needed_height=1.5), E3, "nonnegative"),
        ]:
            with self.subTest(conflict=conflict):
                self.failure(ElbowTransit, "route", lambda self, request, c=conflict: c, line=line,
                             contains=contains)

    def test_route_error_keeps_every_diagnostic_and_cause(self):
        boom = RuntimeError("boom")
        reported = [providers.plugin_error("elbow.transit", "route", None, "first problem"),
                    providers.plugin_error("elbow.transit", "route", None, "second problem"),
                    Diagnostic(Code.ROUTE, "a geometric note", Stage.LAYOUT)]

        def raising(self, request):
            raise DiagramError(reported) from boom

        with mock.patch.object(ElbowTransit, "route", raising), self.assertRaises(DiagramError) as caught:
            self.draw()
        error = caught.exception
        self.assertIs(error.__cause__, boom)
        self.assertEqual([d.message for d in error.diagnostics], [d.message for d in DiagramError(reported).diagnostics])
        for d in error.diagnostics:
            cited = [(r.span.line, r.message) for r in d.related]
            self.assertEqual(cited, [(PORT, "transit declaration")] if d.code is Code.PLUGIN else [])

    def test_valid_conflict_is_a_route_error(self):
        conflict = RouteConflict((4,), "blocked turn", Side.SOUTH, needed_width=8)
        with mock.patch.object(ElbowTransit, "route", lambda self, request: conflict), \
                self.assertRaises(DiagramError) as caught:
            self.draw()
        d = caught.exception.diagnostics[0]
        self.assertEqual((d.code, d.span.line), (Code.ROUTE, E4))
        self.assertIn("south side: blocked turn", d.message)
        self.assertIn(PORT, [r.span.line for r in d.related])

    def test_malformed_points(self):
        for points in [((0, 1.5), (10, 1.5)), [(0, 10), (10, 10)], ((0, 10, 0), (10, 10, 0)),
                       ([0, 10], [10, 10]), ((True, 10), (10, 10)), ((0, 10),)]:
            with self.subTest(points=points):
                self.failure(ElbowTransit, "route", lambda self, request, p=points: replaced(
                    route(self, request), 3, p), line=E3, contains="e3 path")

    def test_second_edge_failure_cites_its_message(self):
        def bad_second(self, request):
            return replaced(route(self, request), 4, ((0, 1.5), (10, 1.5)))

        def bad_label(self, request):
            e3, e4 = route(self, request)
            return e3, Passage(4, (replace(e4.candidates[0], label=Rect(0, 0, -1, 4)),))

        for fake in (bad_second, bad_label):
            with self.subTest(fake=fake.__name__):
                error = self.failure(ElbowTransit, "route", fake, line=E4, contains="e4")
                self.assertNotIn("e3", error.diagnostics[0].message)

    # -- paint --------------------------------------------------------------

    def test_malformed_text_anchor(self):
        def centred(self, request):
            return paint(self, request)[:1] + (DrawText(10, 30, "Port", 30, 16, True, "centre"),)

        self.failure(ElbowTransit, "paint", centred, line=PORT, contains="anchor 'centre'")

    def test_stroked_rect_too_narrow_to_paint(self):
        def narrow(self, request):
            return (DrawRect(Rect(0, 0, 2, request.bounds.height)),)

        error = self.failure(BoxProvider, "paint", narrow, line=BOX, contains="too small to paint its 2 px stroke")
        self.assertIn("'explore'", error.diagnostics[0].message)

    def test_malformed_paint_fields(self):
        for command in [DrawLine(((0, 0), (10.0, 0))), DrawLine([(0, 0), (10, 0)]),
                        DrawLine(((0, 0), (10, 0)), dash=(4, 0)), DrawRect(Rect(0, 0, 10, 10), "teal"),
                        DrawRect(Rect(0, 0, 10, 10), radius=-1), DrawText(10, 30, "a\x00", 8, 16),
                        DrawText(10, 30, "a", 8, 0), DrawText(10, 30, "a", 8, 16, "no"),
                        DrawText(10, 30, "a", 8, 16, 1)]:
            with self.subTest(command=command):
                self.failure(BoxProvider, "paint", lambda self, request, c=command: (c,), line=BOX)


class HostFailureTests(unittest.TestCase):
    """The same diagnostics through the CLI and a Sphinx build."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.config = project(self.root)

    def test_cli_reports_plugin_and_keeps_output(self):
        source = self.root / "opening.diagram"
        source.write_text(OPENING, encoding="utf-8")
        output = self.root / "out.svg"
        output.write_text("previous", encoding="utf-8")
        out, err = io.TextIOWrapper(io.BytesIO(), encoding="utf-8"), io.StringIO()
        with mock.patch.object(BoxProvider, "measure", lambda self, request: Measure(96, 56, padding=None)), \
                mock.patch.object(sys, "stdout", out), mock.patch.object(sys, "stderr", err), \
                contextlib.chdir(self.root):
            status = cli.main(["opening.diagram", "--provider", "elbow", "--alt", "x", "-o", str(output)])
        out.flush()
        self.assertEqual(status, 1)
        self.assertEqual(out.buffer.getvalue(), b"")
        self.assertIn("PLUGIN opening.diagram:2:", err.getvalue())
        self.assertIn("'box' failed in measure", err.getvalue())
        self.assertEqual(output.read_text(encoding="utf-8"), "previous")

    @unittest.skipUnless(HAVE_SPHINX, "Sphinx is not installed")
    def test_sphinx_maps_plugin_to_the_page(self):
        from sphinx.application import Sphinx

        from dsl_diagram import sphinx as ext

        src = self.root / "src"
        src.mkdir()
        (src / "conf.py").write_text('extensions = ["dsl_diagram.sphinx"]\ndiagram_providers = ["elbow"]\ndiagram_on_error = "raise"\n',
                                     encoding="utf-8")
        shutil.copy(self.config, src / "diagram.toml")
        (src / "index.rst").write_text(
            "Title\n=====\n\n.. diagram::\n   :alt: A goes to B.\n\n"
            '   a = component "A"\n   b = component "B"\n   a -> b "go"\n', encoding="utf-8")

        def narrow(self, request):
            return (DrawRect(Rect(0, 0, request.bounds.width, 1)),)

        app = Sphinx(str(src), str(src), str(self.root / "out"), str(self.root / "doctrees"), "html",
                     status=None, warning=io.StringIO(), freshenv=True)
        with mock.patch.object(BoxProvider, "paint", narrow), self.assertRaises(ext.DiagramBuildError) as caught:
            app.build()
        d = caught.exception.error.diagnostics[0]
        self.assertEqual((d.code, d.span.source, d.span.line), (Code.PLUGIN, "index.rst", 7))
        self.assertIn("too small to paint", d.message)


if __name__ == "__main__":
    unittest.main()
