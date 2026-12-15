"""Transit passages: precheck guidance and the east/south mode (G08).

Fixtures use an unrelated networking vocabulary. Assertions check structure
(codes, spans, one edge per message, sides), not recorded coordinates."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import reference_fonts

from dsl_diagram import elbow, layout, metrics, providers
from dsl_diagram.language import load_config, parse, resolve
from dsl_diagram.model import Code, DiagramError, Role, Side

LATO = reference_fonts.LATO
PROJECT = f"""
width = 693
numbered = true
font = "Lato"
regular = "{(LATO / 'Lato-Regular.ttf').as_posix()}"
bold = "{(LATO / 'Lato-Bold.ttf').as_posix()}"
title_px = 16
label_px = 15
wrap_px = 120

[light]
paper = "#ffffff"
fill = "#eef2f7"
ink = "#1b2430"
line = "#4a5a70"

[dark]
paper = "#11151b"
fill = "#1e2631"
ink = "#e8edf4"
line = "#9fb3cc"

[kinds]
zone = "frame"
client = "box"
service = "box"
gateway = "elbow.transit"
request = "solid"
reply = "dashed"
"""

VERTICAL = """zone "Clients" {
  browser = client "Browser"
}
zone "Edge" {
  gw = gateway "API gateway"
}
zone "Services" {
  orders = service "Orders"
}
browser -> orders "POST /orders" request via gw
orders -> browser "201 Created" reply via gw
"""


def beside(left: str, right: str) -> str:
    return (f'zone "Edge" across {{\n  {left}\n  {right}\n}}\n'
            'orders = service "Order management"\norders under gw\n'
            'browser -> orders "POST /orders" request via gw\n'
            'orders -> browser "201 Created" reply via gw\n')


BROWSER, GATEWAY = 'browser = client "Browser"', 'gw = gateway "API gateway"'


class Legacy(elbow.ElbowTransit):
    """An API 1 transit that declares no passages."""

    passages = None


@unittest.skipUnless((LATO / "Lato-Regular.ttf").is_file(), "Lato faces not provisioned")
class Base(unittest.TestCase):
    def render(self, text: str, transit=None):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "net.toml"
            path.write_text(PROJECT, encoding="utf-8")
            config = load_config(path)
        registry = dict(providers.load_registry(["elbow"], config))
        if transit is not None:
            registry["elbow.transit"] = transit
        diagram = resolve(parse(text, "net.diagram"), config, registry)
        return layout.layout(diagram, config, metrics.load_fonts(config), registry)

    def failure(self, text: str):
        with self.assertRaises(DiagramError) as caught:
            self.render(text)
        return caught.exception.diagnostics


class Guidance(Base):
    def test_vertical_pass_is_route_with_a_rewrite(self):
        found = self.failure(VERTICAL)
        self.assertEqual([d.code for d in found], [Code.ROUTE, Code.ROUTE])
        first, reverse = found
        self.assertEqual((first.span.line, reverse.span.line), (10, 11))
        self.assertIn("enters 'gw' from the north because 'browser' is above it", first.message)
        self.assertIn("passes west to south, south to west, east to south and south to east", first.message)
        self.assertEqual([r.span.line for r in first.related], [5, 2, 8])
        for d in found:
            self.assertIn("across frame directly right of 'browser'", d.fix)
            self.assertIn('"orders under gw"', d.fix)
            self.assertNotIn("maintainer", d.fix)

    def test_straight_pass_names_the_frame(self):
        text = ('zone "Ingest" across {\n  sensor = client "Sensor"\n  bus = gateway "Bus"\n'
                '  archive = service "Archive"\n}\nsensor -> archive "store" request via bus\n')
        (found,) = self.failure(text)
        self.assertIs(found.code, Code.ROUTE)
        self.assertIn('left of it in across frame "Ingest"', found.message)
        self.assertIn("leaves east toward 'archive'", found.message)

    def test_undeclared_provider_keeps_plugin(self):
        with self.assertRaises(DiagramError) as caught:
            self.render(VERTICAL, Legacy())
        found = caught.exception.diagnostics
        self.assertEqual({d.code for d in found}, {Code.PLUGIN})

    def test_mixed_sides_ask_for_a_second_transit(self):
        text = ('zone "Edge" across {\n  a = client "Left"\n  gw = gateway "Hub"\n  b = client "Right"\n}\n'
                'c = service "Below"\nc under gw\na -> c "one" request via gw\nb -> c "two" request via gw\n')
        (found,) = self.failure(text)
        self.assertIs(found.code, Code.ROUTE)
        self.assertIn("second transit", found.fix)
        swapped = text.replace('a -> c "one" request via gw\nb -> c "two" request via gw',
                               'b -> c "two" request via gw\na -> c "one" request via gw')
        (again,) = self.failure(swapped)
        self.assertIs(again.code, Code.ROUTE)


class Directions(Base):
    def check_through(self, scene, mode: Side):
        gw = next(n for n in scene.nodes if n.id == "gw")
        self.assertEqual(len(scene.edges), 2)
        for edge in scene.edges:
            with self.subTest(edge=edge.key):
                self.assertEqual(edge.via, "gw")
                self.assertEqual(len(edge.head), 3)
                wall = gw.rect.x if mode is Side.WEST else gw.rect.right
                tracks = [(p, q) for p, q in zip(edge.points, edge.points[1:]) if p[1] == q[1]]
                self.assertTrue(any(min(p[0], q[0]) < wall < max(p[0], q[0]) for p, q in tracks),
                                (wall, edge.points))  # the track crosses the transit's own wall

    def test_west_south_unchanged(self):
        self.check_through(self.render(beside(BROWSER, GATEWAY)), Side.WEST)

    def test_east_south_mirror(self):
        scene = self.render(beside(GATEWAY, BROWSER))
        self.check_through(scene, Side.EAST)
        gw = next(n for n in scene.nodes if n.id == "gw")
        upper, lower = sorted(scene.edges, key=lambda e: min(y for _, y in e.points if gw.rect.y < y))
        turn = lambda e: min(x for x, y in e.points if gw.rect.x < x < gw.rect.right)  # noqa: E731
        self.assertLess(turn(upper), turn(lower))  # upper track takes the outer (left) turn

    def test_elbow_declares_turning_passages(self):
        self.assertEqual(providers.provider_capabilities(elbow.ElbowTransit()), {"content", "styles"})
        self.assertTrue(providers.supported_passage(elbow.ElbowTransit(), Side.EAST, Side.SOUTH))
        self.assertFalse(providers.supported_passage(elbow.ElbowTransit(), Side.WEST, Side.EAST))
        self.assertIs(elbow.ElbowTransit.role, Role.TRANSIT)


if __name__ == "__main__":
    unittest.main()
