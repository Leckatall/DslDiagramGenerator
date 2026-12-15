"""Integration checks for generated diagrams with the reference font profile."""

import subprocess
import sys
import unittest
from itertools import combinations, pairwise
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from xml.etree import ElementTree as ET

import reference_fonts

from dsl_diagram import DiagramError, _advice, render
from dsl_diagram.elbow import ElbowTransit
from dsl_diagram.model import Passage, PassageCandidate, Rect, RouteConflict, Side

EXAMPLES = Path(__file__).resolve().parents[1] / "docs" / "examples"


def source(name):
    return (EXAMPLES / f"{name}.diagram").read_text(encoding="utf-8")


def bounds(points):
    xs, ys = zip(*points)
    return Rect(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))


def separate(a, b):
    return (a.right < b.left or b.right < a.left or
            a.bottom < b.top or b.bottom < a.top)


CONFIGS = (("Arial", "chess.toml"), ("Consolas", "build.toml"))


class ExampleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.directory = Path(tmp.name)
        cls.unavailable = {}
        for family, name in CONFIGS:
            try:
                fonts = reference_fonts.locate(family)
            except reference_fonts.Unavailable as exc:
                cls.unavailable[family] = str(exc)
                continue
            config = (EXAMPLES / name).read_text(encoding="utf-8")
            (cls.directory / name).write_text(
                config.replace("fonts/", fonts.as_posix() + "/"), encoding="utf-8"
            )
        lato = reference_fonts.LATO.as_posix()
        (cls.directory / "lato.toml").write_text(
            (EXAMPLES / "chess.toml").read_text(encoding="utf-8")
            .replace('"Arial"', '"Lato"').replace("fonts/arial.ttf", f"{lato}/Lato-Regular.ttf")
            .replace("fonts/arialbd.ttf", f"{lato}/Lato-Bold.ttf"), encoding="utf-8"
        )

    def require(self, family):
        """Skip unless the family's reference faces were found; call before direct config use."""
        if family in self.unavailable:
            self.skipTest(self.unavailable[family])

    def draw(self, name, *, text=None, **options):
        build = name == "build"
        self.require("Consolas" if build else "Arial")
        return render(
            text if text is not None else source(name), source=f"{name}.diagram",
            config=self.directory / ("build.toml" if build else "chess.toml"),
            providers=[] if build else ["elbow"], instance=name, alt="Check < & >",
            numbered=name in ("opening", "board-move"), **options,
        )

    def check_routes(self, scene):
        page = Rect(0, 0, scene.width, scene.height)
        boxes = {node.id: node.rect for node in scene.nodes}
        labels = [edge.label_rect for edge in scene.edges]
        routes = []
        for rect in [*boxes.values(), *labels]:
            self.assertTrue(page.contains(rect), rect)
        for a, b in combinations(labels, 2):
            self.assertTrue(separate(a, b), (a, b))
        for edge in scene.edges:
            self.assertEqual(edge.head[0], edge.points[-1])
            for key, (x, y) in [(edge.source, edge.points[0]), (edge.target, edge.points[-1])]:
                box = boxes[key]
                self.assertTrue(
                    (x in (box.left, box.right) and box.top < y < box.bottom)
                    or (y in (box.top, box.bottom) and box.left < x < box.right), edge
                )
            first = bounds(edge.points[:2])
            label = edge.label_rect
            if first.width:
                self.assertTrue(first.left <= label.left < label.right <= first.right)
            else:
                self.assertTrue(first.top <= label.top < label.bottom <= first.bottom)
            for key, box in boxes.items():
                if key != edge.via:
                    self.assertTrue(separate(label, box), (label, box))
            route = [bounds(edge.head)]
            for segment in pairwise(edge.points):
                line = bounds(segment)
                self.assertNotEqual(line.width == 0, line.height == 0)
                for key, box in boxes.items():
                    if key != edge.via:
                        self.assertFalse(line.overlaps(box), (line, box))
                route.append(line)
            for part in route:
                for other in [*labels, *routes]:
                    self.assertTrue(separate(part, other), (part, other))
            routes.extend(route)

    def check_example(self, result, count):
        scene = result.geometry
        self.assertEqual([e.key for e in scene.edges], list(range(1, count + 1)))
        self.check_routes(scene)
        svg = ET.fromstring(result.svg)
        self.assertEqual(svg.find("{*}title").text, "Check < & >")
        self.assertEqual(len(svg.findall(".//{*}polygon")), count)
        return svg

    def test_build_example(self):
        text = "".join(self.check_example(self.draw("build"), 1).itertext())
        self.assertIn("CLI & SDK", text)
        self.assertIn('emit "a<b"', text)

    def test_examples(self):
        self.require("Arial")
        for name, count in [("flat", 2), ("pair", 2), ("board-move", 6), ("shared", 7), ("opening", 7)]:
            with self.subTest(name=name):
                self.check_example(self.draw(name), count)

    def test_portable_examples_with_packaged_lato(self):
        """Render and route checks that need no reference fonts."""
        for name, count in [("flat", 2), ("pair", 2), ("board-move", 6), ("shared", 7), ("opening", 7)]:
            with self.subTest(name=name):
                options = {"source": f"{name}.diagram", "config": self.directory / "lato.toml",
                           "providers": ["elbow"], "instance": name, "alt": "Check < & >",
                           "numbered": name in ("opening", "board-move")}
                result = render(source(name), **options)
                self.check_example(result, count)
                self.assertIn('font-family:"Lato"', result.svg)
                self.assertEqual(render(source(name), **options).svg, result.svg)

    def test_opening_width_and_reflow(self):
        with patch.object(_advice, "search", side_effect=AssertionError("advice on success")):
            scene = self.draw("opening", width=692).geometry
        self.assertEqual((scene.width, scene.height), (692, 755))
        self.assertEqual(scene, self.draw("opening", width=693).geometry)
        with self.assertRaises(DiagramError) as caught:
            self.draw("opening", width=691)
        diagnostic = caught.exception.diagnostics[0]
        self.assertEqual(diagnostic.code, "WIDTH")
        self.assertIn("692", str(caught.exception))
        self.assertIn(19, [r.span.line for r in diagnostic.related if r.span.source == "opening.diagram"])
        self.assertIn("wrap_px = 105 (now 112) in chess.toml, this diagram fits at 683 x 775 px", diagnostic.fix)
        self.assertIn("Use wrap_px=105 to rewrap only this diagram; chess.toml applies", diagnostic.fix)
        suggested = self.directory / "suggested.toml"
        suggested.write_text((self.directory / "chess.toml").read_text(encoding="utf-8")
                             .replace("wrap_px = 112", "wrap_px = 105"), encoding="utf-8")
        fitted = render(source("opening"), source="opening.diagram", config=suggested, providers=["elbow"],
                        instance="opening", alt="Check < & >", numbered=True, width=691).geometry
        self.assertEqual((fitted.width, fitted.height), (683, 775))
        local = self.draw("opening", width=691, wrap_px=105).geometry
        self.check_routes(local)
        self.assertEqual(local, fitted)
        self.assertEqual(self.draw("opening", width=692).geometry, scene)
        with self.assertRaises(DiagramError) as caught:
            self.draw("opening", width=691, wrap_px=112)
        explicit = caught.exception.diagnostics[0]
        self.assertIn("wrap_px = 105 (now 112) set by wrap_px, this diagram fits at 683 x 775 px",
                      explicit.fix)
        self.assertNotIn("chess.toml", explicit.fix)
        self.assertNotIn(str(self.directory / "chess.toml"), [r.span.source for r in explicit.related])
        changed = source("opening").replace("Announces position", "Announces a new position")
        longer = self.draw("opening", text=changed, width=691).geometry
        self.check_routes(longer)
        self.assertEqual(len(longer.edge(1).label), 3)
        self.assertGreater(longer.height, scene.height)

    def test_opening_transit_and_identity(self):
        scene = self.draw("opening").geometry
        port = scene.node("port").rect
        for key in (3, 4):
            edge = scene.edge(key)
            self.assertEqual(edge.via, "port")
            self.assertEqual(len(edge.points), 3)
            x, y = edge.points[1]
            self.assertTrue(port.left < x < port.right and port.top + 40 < y < port.bottom)
        self.assertGreater(scene.edge(3).points[1][0], scene.edge(4).points[1][0])
        self.assertLess(scene.edge(3).points[1][1], scene.edge(4).points[1][1])
        # Change element IDs only, keeping the provider alias in "port = port".
        renamed = source("opening")
        for node in scene.nodes:
            for pattern in ("{} = ", "{} under ", "under {}\n", "{} -> ", "-> {} ", "via {}\n"):
                renamed = renamed.replace(pattern.format(node.id), pattern.format("x_" + node.id))
        other = self.draw("opening", text=renamed).geometry
        self.assertEqual([n.id for n in other.nodes], ["x_" + n.id for n in scene.nodes])
        self.assertEqual([e.points for e in scene.edges], [e.points for e in other.edges])
        self.assertEqual([n.rect for n in scene.nodes], [n.rect for n in other.nodes])

    def test_interleaved_bypasses_take_opposite_sides(self):
        crossed = '\n'.join([f'{k} = component "{k.upper()}"' for k in "abcd"]
                            + ['a -> c "first"', 'b -> d "second"'])
        result = self.draw("opening", text=crossed)
        scene = result.geometry
        self.check_routes(scene)
        boxes = [node.rect for node in scene.nodes]
        self.assertGreater(scene.edge(1).points[1][0], max(r.right for r in boxes))
        self.assertLess(scene.edge(2).points[1][0], min(r.left for r in boxes))
        self.assertEqual(len(ET.fromstring(result.svg).findall(".//{*}polygon")), 2)
        self.assertEqual(self.draw("opening", text=crossed).svg, result.svg)

    def test_invalid_placement_and_bypass_cycle(self):
        conflict = source("opening").replace("adapter under port", "adapter under explore")
        cycle = '\n'.join([f'{k} = component "{k.upper()}"' for k in "abcdef"]
                          + ['a -> d "first"', 'b -> e "second"', 'c -> f "third"'])
        for body, code, line, related in [(conflict, "PLACEMENT", 17, [16]), (cycle, "ROUTE", 9, [7, 8])]:
            with self.subTest(code=code):
                with self.assertRaises(DiagramError) as caught:
                    self.draw("opening", text=body)
                diagnostic = caught.exception.diagnostics[0]
                self.assertEqual((diagnostic.code, diagnostic.span.start), (code, (line, 1)))
                lines = [ref.span.line for ref in diagnostic.related]
                self.assertTrue(set(related) <= set(lines), lines)

    def test_transit_failure_points_at_the_message(self):
        def outside(request):
            return (Passage(3, (PassageCandidate(((0, 128), (request.bounds.right + 1, 128))),)),)

        def blocked(request):
            return RouteConflict((3,), "blocked west corridor", Side.WEST)

        for problem, code in [(blocked, "ROUTE"), (outside, "PLUGIN"), (RuntimeError("oops"), "PLUGIN")]:
            with self.subTest(problem=problem), patch.object(ElbowTransit, "route", side_effect=problem):
                with self.assertRaises(DiagramError) as caught:
                    self.draw("opening")
                diagnostic = caught.exception.diagnostics[0]
                self.assertEqual((diagnostic.code, diagnostic.span.start), (code, (21, 1)))
                if code == "ROUTE":
                    self.assertIn(7, [ref.span.line for ref in diagnostic.related])
                    self.assertIn("west", diagnostic.message.lower())
                if isinstance(problem, Exception):
                    self.assertIs(caught.exception.__cause__, problem)

    def test_cli_matches_library_and_preserves_output(self):
        self.require("Arial")
        output = self.directory / "result.svg"
        args = [
            sys.executable, "-m", "dsl_diagram.cli", "-", "--config", str(self.directory / "chess.toml"),
            "--alt", "Check < & >", "--instance", "opening", "--provider", "elbow", "-o", str(output),
        ]
        body = source("opening").encode()
        subprocess.run(args + ["--width", "692"], input=body, capture_output=True, check=True)
        # CLI -o links faces relative to the output directory (G05/G13).
        expected = self.draw("opening", width=692, fonts="link", font_base=output.parent).svg
        self.assertEqual(output.read_text(encoding="utf-8"), expected)
        failure = subprocess.run(args + ["--width", "691"], input=body, capture_output=True, check=False)
        self.assertEqual(failure.returncode, 1)
        self.assertEqual(failure.stdout, b"")
        self.assertIn(b"WIDTH", failure.stderr)
        self.assertIn(b"wrap_px = 105 (now 112) in chess.toml", failure.stderr)
        self.assertIn(b"Use --wrap-px 105 to rewrap only this diagram", failure.stderr)
        self.assertEqual(output.read_text(encoding="utf-8"), expected)
        for value in ("0", "x"):
            invalid = subprocess.run(args + ["--width", "691", "--wrap-px", value], input=body,
                                     capture_output=True, check=False)
            self.assertEqual((invalid.returncode, invalid.stdout), (2, b""))
            self.assertIn(b"--wrap-px", invalid.stderr)
            self.assertEqual(output.read_text(encoding="utf-8"), expected)
        subprocess.run(args + ["--width", "691", "--wrap-px", "105"], input=body,
                       capture_output=True, check=True)
        self.assertEqual(output.read_text(encoding="utf-8"),
                         self.draw("opening", width=691, wrap_px=105, fonts="link",
                                   font_base=output.parent).svg)
