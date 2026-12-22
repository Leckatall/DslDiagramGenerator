"""``-->`` messages and the style ``dash`` of message shafts."""

from __future__ import annotations

import dataclasses
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import dsl_diagram
from dsl_diagram import _geometry, layout, providers
from dsl_diagram._provider_builtins import MessageProvider
from dsl_diagram._style import DASHED
from dsl_diagram._style_resolution import fallback_styles
from dsl_diagram.language import load_config, parse, resolve
from dsl_diagram.model import Code, DiagramError

from reference_fonts import LATO
from test_layout import FONTS
from test_style_resolution import BASE

HEAD = 'a = api "A"\nb = api "B"\n'


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "p.toml"

    def config(self, extra: str = ""):
        # elbow is left out, so the registry is the built-ins only.
        base = BASE.replace('gw = "elbow.transit"\n', "")
        base = base.replace('"Lato-', f'"{LATO.as_posix()}/Lato-')
        self.path.write_text(base + extra, encoding="utf-8")
        return load_config(self.path)

    def diagram(self, text: str, extra: str = "", registry=None):
        config = self.config(extra)
        registry = registry or providers.builtin_providers()
        return resolve(parse(HEAD + text, "t.diagram"), config, registry), config, registry

    def scene(self, text: str, extra: str = "", registry=None):
        diagram, config, registry = self.diagram(text, extra, registry)
        return layout.layout(diagram, config, FONTS, registry)

    def dashes(self, text: str, extra: str = "") -> list:
        return [edge.dash for edge in self.scene(text, extra).edges]


class Grammar(unittest.TestCase):
    def test_dashed_arrow_sets_message_flag(self):
        document = parse(HEAD + 'a -> b "go"\na --> b "back"\nb-->a "tight" call\n', "t.diagram")
        self.assertEqual([m.dashed for m in document.messages], [False, True, True])

    def failure(self, line: str):
        with self.assertRaises(DiagramError) as caught:
            parse(HEAD + line + "\n", "t.diagram")
        d = caught.exception.diagnostics[0]
        self.assertEqual((d.code, d.span.line), (Code.SYNTAX, 3))
        return d

    def test_stray_hyphens_keep_their_error_and_column(self):
        for line, column in (('a ---> b "x"', 3), ('a -- b "x"', 3), ('a - > b "x"', 3),
                             ('a ->- b "x"', 5)):
            with self.subTest(line=line):
                d = self.failure(line)
                self.assertEqual((d.message, d.span.column), ("Unexpected character '-'.", column))
                self.assertEqual(d.fix, "Remove it; only IDs, strings, =, ->, -->, { and } "
                                        "are allowed.")

    def test_dashed_arrow_needs_a_label(self):
        self.assertIn("expected a quoted label", self.failure("a --> b").message)

    def test_dashed_message_inside_frame_is_rejected(self):
        with self.assertRaises(DiagramError) as caught:
            parse('area "A" {\n  a = api "A"\n  a --> a "x"\n}\n', "t.diagram")
        self.assertEqual(caught.exception.diagnostics[0].message,
                         "A message must be at root level.")


class Pattern(Base):
    def test_dashed_arrow_dashes_a_solid_kind(self):
        self.assertEqual(self.dashes('a -> b "go"\na --> b "back"\n'), [(), DASHED])

    def test_dashed_arrow_keeps_provider_and_style_patterns(self):
        self.assertEqual(self.dashes('a --> b "n" notify\n'), [(7, 4)])
        self.assertEqual(self.dashes('a --> b "s" @dots\n', "[styles.dots]\ndash = [2, 3]\n"),
                         [(2, 3)])

    def test_dashed_arrow_overrides_explicit_solid(self):
        self.assertEqual(self.dashes('a --> b "back" @e\n', '[styles.e]\ndash = "solid"\n'),
                         [DASHED])

    def test_style_dash_reaches_the_shaft(self):
        cases = {
            "role": ("[role_styles.message]\ndash = [2, 3]\n", 'a -> b "go"\n'),
            "kind": ("[kind_styles.call]\ndash = [2, 3]\n", 'a -> b "go"\n'),
            "named": ("[styles.e]\ndash = [2, 3]\n", 'a -> b "go" @e\n'),
            "group": ("[styles.g.descendants.message]\ndash = [2, 3]\n",
                      'area "G" @g {\n  c = api "C"\n  d = api "D"\n}\nc -> d "go"\n'),
        }
        for name, (extra, text) in cases.items():
            with self.subTest(name):
                self.assertEqual(self.dashes(text, extra), [(2, 3)])
                self.config(extra)
                svg = dsl_diagram.render(HEAD + text, config=self.path, alt="x").svg
                self.assertIn('stroke-dasharray="2 3"', svg)

    def test_explicit_solid_makes_a_dashed_kind_solid(self):
        self.assertEqual(self.dashes('a -> b "n" notify\n',
                                     '[kind_styles.notify]\ndash = "solid"\n'), [()])

    def test_dash_leaves_geometry_key_unchanged(self):
        solid = self.scene('a -> b "go"\nb -> a "back"\n')
        dashed = self.scene('a -> b "go"\nb --> a "back"\n')
        self.assertEqual(dashed.geometry_key(), solid.geometry_key())


class HandBuilt(Base):
    def test_hand_built_diagram_without_styles_is_dashed(self):
        diagram, config, registry = self.diagram('a --> b "back"\na -> b "n" notify\n')
        bare = dataclasses.replace(diagram, styles=None)
        self.assertEqual(fallback_styles(bare, config).messages[1].dash, DASHED)
        scene = layout.layout(bare, config, FONTS, registry)
        self.assertEqual([e.dash for e in scene.edges], [DASHED, (7, 4)])
        # A draft with no EdgeStyle at all falls back to the provider's pattern.
        with mock.patch.object(_geometry.Draft, "edge_style", return_value=None):
            scene = layout.layout(bare, config, FONTS, registry)
        self.assertEqual([e.dash for e in scene.edges], [DASHED, (7, 4)])

    def third_party(self, pattern: tuple, registryless: bool) -> list:
        """Dashes drawn for ``->`` then ``-->`` on a provider outside the built-ins."""
        registry = {**providers.builtin_providers(), "dots": MessageProvider(pattern)}
        config = self.config()
        config = dataclasses.replace(config, kinds={**config.kinds, "trace": "dots"})
        text = HEAD + 'a -> b "t" trace\nb --> a "u" trace\n'
        diagram = resolve(parse(text, "t.diagram"), config, registry)
        if registryless:
            diagram = dataclasses.replace(diagram, styles=None)
            diagram = dataclasses.replace(diagram, styles=fallback_styles(diagram, config))
        scene = layout.layout(diagram, config, FONTS, registry)
        dashes = [e.dash for e in scene.edges]
        self.assertEqual([scene.looks[e.look].dash for e in scene.edges], dashes)
        return dashes

    def test_third_party_pattern_is_kept(self):
        for registryless in (False, True):
            with self.subTest(registryless=registryless):
                self.assertEqual(self.third_party((2, 2), registryless), [(2, 2), (2, 2)])

    def test_third_party_solid_provider_is_dashed_by_the_arrow(self):
        for registryless in (False, True):
            with self.subTest(registryless=registryless):
                self.assertEqual(self.third_party((), registryless), [(), DASHED])

    def test_malformed_provider_dash_still_reported_for_dashed_arrow(self):
        registry = {**providers.builtin_providers(), "solid": MessageProvider((0,))}
        with self.assertRaises(DiagramError) as caught:
            self.scene('a --> b "back"\n', registry=registry)
        d = caught.exception.diagnostics[0]
        self.assertEqual((d.code, d.span.line), (Code.PLUGIN, 3))


if __name__ == "__main__":
    unittest.main()
