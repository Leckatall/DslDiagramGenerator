"""Older and opted-in providers through real entry points (G12, C7).

The fixture distribution ``tests/fixtures/provider_pkg`` is importable
in-process here; G16 installs it with the built wheel for the installed
matrix. Entry points are real ``importlib.metadata.EntryPoint`` objects, so
loading imports the fixture modules exactly as an installed package would."""

from __future__ import annotations

import sys
import tempfile
import unittest
from importlib import metadata
from pathlib import Path

from test_transit_directions import LATO, PROJECT

from dsl_diagram import layout, metrics, providers
from dsl_diagram.language import load_config, parse, resolve
from dsl_diagram.model import Code, DiagramError, DrawText, TextRole

SRC = Path(__file__).resolve().parent / "fixtures" / "provider_pkg" / "src"
ENTRIES = {
    "legacy_gateway": "gateway_fixtures.legacy:register",
    "rich_gateway": "gateway_fixtures.rich:register",
    "broken_capabilities": "gateway_fixtures.broken:bad_capabilities",
    "broken_api": "gateway_fixtures.broken:api_two",
    "broken_factory": "gateway_fixtures.broken:raising",
    "elbow": "dsl_diagram.elbow:register",
}

DIAGRAM = ('zone "Edge" across {\n  browser = client "Browser"\n  gw = gateway "API gateway"\n}\n'
           'orders = service "Order management"\norders under gw\n'
           'browser -> orders "POST /orders" request via gw\n'
           'orders -> browser "201 Created" reply via gw\n')


def entry_points():
    return [metadata.EntryPoint(name, value, providers.GROUP) for name, value in ENTRIES.items()]


@unittest.skipUnless((LATO / "Lato-Regular.ttf").is_file(), "Lato faces not provisioned")
class Fixtures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(SRC))
        cls.addClassCleanup(sys.path.remove, str(SRC))

    def render(self, entry: str, text: str = DIAGRAM, extra: str = ""):
        project = PROJECT.replace('gateway = "elbow.transit"', f'gateway = "{entry}.transit"') + extra
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "net.toml"
            path.write_text(project, encoding="utf-8")
            config = load_config(path)
        registry = providers.load_registry([entry], config, entry_points=entry_points)
        diagram = resolve(parse(text, "net.diagram"), config, registry)
        return layout.layout(diagram, config, metrics.load_fonts(config), registry)

    def failure(self, *args, **kwargs):
        with self.assertRaises(DiagramError) as caught:
            self.render(*args, **kwargs)
        return caught.exception

    def test_legacy_matches_today(self):
        self.assertEqual(self.render("legacy_gateway").geometry_key(), self.render("elbow").geometry_key())
        self.assertEqual(providers.provider_capabilities(
            providers.load_registry(["legacy_gateway"], load_config_from(PROJECT), entry_points=entry_points)
            ["legacy_gateway.transit"]), frozenset())

    def test_legacy_rejects_content_at_the_string(self):
        error = self.failure("legacy_gateway", DIAGRAM.replace('"API gateway"', '"API gateway" "public"'))
        (found,) = error.diagnostics
        self.assertIs(found.code, Code.KIND)
        self.assertEqual((found.span.line, found.span.column), (3, 30))

    def test_legacy_rejects_geometric_style_at_the_value(self):
        error = self.failure("legacy_gateway", extra="\n[kind_styles.gateway]\nradius = 2\n")
        found = error.diagnostics[0]
        self.assertIs(found.code, Code.CONFIG)
        self.assertIn("radius", found.message)
        self.assertTrue(found.span.source.endswith("net.toml"))

    def test_legacy_takes_colour_only_styles(self):
        plain = self.render("legacy_gateway")
        coloured = self.render("legacy_gateway", extra='\n[kind_styles.gateway]\nfill = "#ffe8cc"\n')
        self.assertEqual(plain.geometry_key(), coloured.geometry_key())

    def test_rich_paints_its_subtitle(self):
        scene = self.render("rich_gateway", DIAGRAM.replace('"API gateway"', '"API gateway" "public"'))
        gw = next(n for n in scene.nodes if n.id == "gw")
        texts = [c for c in gw.commands if isinstance(c, DrawText)]
        self.assertEqual([(t.text, t.role) for t in texts], [("API gateway", TextRole.TITLE),
                                                             ("public", TextRole.SUBTITLE)])

    def test_broken_entries_fail_at_load(self):
        for entry, contains in (("broken_capabilities", "capabilities"), ("broken_api", "API 2"),
                                ("broken_factory", "broken_factory")):
            with self.subTest(entry):
                with self.assertRaises(DiagramError) as caught:
                    providers.load_registry([entry], load_config_from(PROJECT), entry_points=entry_points)
                found = caught.exception.diagnostics[0]
                self.assertIs(found.code, Code.PROVIDER)
                self.assertIn(entry, found.message + (found.fix or ""))
                self.assertIn(contains, found.message + (found.fix or ""))
        self.assertIsInstance(caught.exception.__cause__, RuntimeError)


def load_config_from(project: str):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "net.toml"
        path.write_text(project.replace('gateway = "elbow.transit"', 'gateway = "box"'), encoding="utf-8")
        return load_config(path)


if __name__ == "__main__":
    unittest.main()
