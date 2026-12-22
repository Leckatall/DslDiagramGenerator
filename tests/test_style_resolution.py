"""C1 style resolution (G01): one test per precedence boundary on an
unrelated vocabulary, cross-group relationships, shared providers, message
dash, determinism and the compatibility sweep."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from dsl_diagram._style import ModeColour, TextRole
from dsl_diagram._style_resolution import fallback_styles
from dsl_diagram.language import load_config, parse, resolve
from dsl_diagram.model import Role
from dsl_diagram.providers import load_registry

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "docs" / "examples"

BASE = """width = 480
numbered = false
font = "Lato"
regular = "Lato-Regular.ttf"
bold = "Lato-Bold.ttf"
title_px = 16
label_px = 14
wrap_px = 140

[kinds]
area = "frame"
docs = "box"
api = "box"
queue = "box"
gw = "elbow.transit"
call = "solid"
notify = "dashed"

[light]
paper = "#ffffff"
fill = "#eeeeee"
ink = "#111111"
line = "#444444"

[dark]
paper = "#000000"
fill = "#222222"
ink = "#eeeeee"
line = "#aaaaaa"
"""


def c(value: str) -> ModeColour:
    return ModeColour(value, value)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def styles(self, extra: str, text: str):
        path = Path(self.tmp.name) / "p.toml"
        path.write_text(BASE + extra, encoding="utf-8")
        config = load_config(path)
        registry = load_registry(["elbow"], config)
        return resolve(parse(text, "t.diagram"), config, registry).styles


class Precedence(Base):
    LAYERS = """
[role_styles.node]
fill = "#000001"
stroke = "#000001"
divider = "#000001"
header_fill = "#000001"
title_colour = "#000001"
[kind_styles.api]
fill = "#000002"
stroke = "#000002"
divider = "#000002"
header_fill = "#000002"
[styles.o.descendants]
fill = "#000003"
stroke = "#000003"
divider = "#000003"
[styles.i.descendants]
fill = "#000004"
stroke = "#000004"
[styles.e]
fill = "#000005"
"""
    TEXT = 'area "Outer" @o {\n  area "Inner" @i {\n    x = api "X" @e\n  }\n}\n'

    def test_role_kind_outer_inner_explicit(self):
        x = self.styles(self.LAYERS, self.TEXT).elements["x"]
        self.assertEqual((x.fill, x.stroke, x.divider, x.header_fill,
                          x.text(TextRole.TITLE).colour),
                         (c("#000005"), c("#000004"), c("#000003"), c("#000002"),
                          c("#000001")))

    def test_mode_table_beats_shared_in_one_block(self):
        x = self.styles('[styles.e]\nfill = "#0000aa"\n[styles.e.dark]\nfill = "#0000bb"\n',
                        'x = api "X" @e\n').elements["x"]
        self.assertEqual(x.fill, ModeColour("#0000aa", "#0000bb"))

    def test_higher_shared_beats_lower_mode(self):
        x = self.styles('[kind_styles.api.dark]\nfill = "#00000a"\n'
                        '[styles.e]\nfill = "#00000e"\n', 'x = api "X" @e\n').elements["x"]
        self.assertEqual(x.fill, c("#00000e"))
        y = self.styles('[kind_styles.api.dark]\nfill = "#00000a"\n',
                        'x = api "X"\n').elements["x"]
        self.assertEqual(y.fill, ModeColour("#eeeeee", "#00000a"))

    def test_sources_keep_one_mode_settings_apart(self):
        first = BASE.count("\n")
        for extra, want in (
                ('[styles.e]\nfill = "#0000aa"\n', {"fill": 2}),
                ('[styles.e.light]\nfill = "#0000aa"\n', {"light.fill": 2}),
                ('[styles.e.dark]\nfill = "#0000aa"\n', {"dark.fill": 2}),
                ('[styles.e.light]\nfill = "#0000aa"\n[styles.e.dark]\nfill = "#0000bb"\n',
                 {"fill": 2, "dark.fill": 4}),
                ('[role_styles.node]\nfill = "#0000aa"\n[styles.e.light]\nfill = "#0000bb"\n',
                 {"fill": 4, "dark.fill": 2})):
            with self.subTest(extra):
                x = self.styles(extra, 'x = api "X" @e\n').elements["x"]
                self.assertEqual({k: v.line - first for k, v in x.sources.items()}, want)

    def test_canvas_sources_keep_one_mode_settings_apart(self):
        s = self.styles('[canvas.dark]\nsurface = "#050505"\n', 'x = api "X"\n')
        self.assertEqual(set(s.canvas.sources), {"dark.surface"})

    def test_group_own_properties_do_not_cascade(self):
        s = self.styles('[styles.o]\nfill = "#0000aa"\nstroke_width = 4\n',
                        'area "A" @o {\n  x = api "X"\n}\n')
        self.assertEqual((s.frames[(0,)].fill, s.frames[(0,)].stroke_width), (c("#0000aa"), 4))
        self.assertEqual((s.elements["x"].fill, s.elements["x"].stroke_width),
                         (ModeColour("#eeeeee", "#222222"), 2))

    def test_role_descendants_beat_general(self):
        x = self.styles('[styles.o.descendants]\nfill = "#000001"\n'
                        '[styles.o.descendants.node]\nfill = "#000002"\n',
                        'area "A" @o {\n  x = api "X"\n}\n').elements["x"]
        self.assertEqual(x.fill, c("#000002"))

    def test_named_group_beats_kind_group_and_group_beats_kind(self):
        s = self.styles('[kind_styles.area.descendants]\nstroke = "#00000a"\n'
                        'divider = "#00000a"\n'
                        '[styles.o.descendants]\nstroke = "#00000b"\n'
                        '[kind_styles.api]\nstroke = "#00000c"\nfill = "#00000c"\n',
                        'area "A" @o {\n  x = api "X"\n}\n')
        x = s.elements["x"]
        self.assertEqual((x.stroke, x.divider, x.fill),
                         (c("#00000b"), c("#00000a"), c("#00000c")))

    def test_nested_container_order(self):
        s = self.styles('[role_styles.container]\nfill = "#000001"\nstroke = "#000001"\n'
                        'divider = "#000001"\n'
                        '[kind_styles.area]\nfill = "#000002"\nstroke = "#000002"\n'
                        '[styles.o.descendants.container]\nfill = "#000003"\n'
                        '[styles.i]\nheading_colour = "#000004"\n',
                        'area "O" @o {\n  area "I" @i {\n    x = api "X"\n  }\n}\n')
        outer, inner = s.frames[(0,)], s.frames[(0, 0)]
        self.assertEqual((outer.fill, outer.stroke), (c("#000002"), c("#000002")))
        self.assertEqual((inner.fill, inner.stroke, inner.divider,
                          inner.text(TextRole.HEADING).colour),
                         (c("#000003"), c("#000002"), c("#000001"), c("#000004")))

    def test_explicit_zero_kept(self):
        x = self.styles('[role_styles.node]\nstroke_width = 3\nradius = 5\n'
                        '[styles.e]\nstroke_width = 0\nradius = 0\n',
                        'x = api "X" @e\n').elements["x"]
        self.assertEqual((x.stroke_width, x.radius), (0, 0))


class Relationships(Base):
    GROUPS = ('[styles.g.descendants.message]\nstroke = "#00000a"\n'
              '[styles.h.descendants.message]\nstroke = "#00000b"\n')

    def test_cross_group_takes_no_group_defaults(self):
        s = self.styles(self.GROUPS,
                        'area "A" @g {\n  a = api "A"\n  b = api "B"\n}\n'
                        'area "C" @h {\n  d = api "D"\n}\n'
                        'a -> b "inside"\na -> d "across"\n')
        self.assertEqual(s.messages[1].stroke, c("#00000a"))
        self.assertEqual(s.messages[2].stroke, ModeColour("#444444", "#aaaaaa"))

    def test_common_ancestor_of_nested_endpoints(self):
        s = self.styles(self.GROUPS,
                        'area "A" @g {\n  area "B" @h {\n    a = api "A"\n  }\n'
                        '  b = api "B"\n}\na -> b "up"\n')
        self.assertEqual(s.messages[1].stroke, c("#00000a"))

    def test_via_outside_group(self):
        s = self.styles(self.GROUPS,
                        'p = gw "P"\narea "A" @g {\n  a = api "A"\n  b = api "B"\n}\n'
                        'a -> b "around" via p\n')
        self.assertEqual(s.messages[1].stroke, ModeColour("#444444", "#aaaaaa"))

    def test_message_dash(self):
        text = 'a = api "A"\nb = api "B"\na -> b "n" notify\na -> b "c"\n'
        s = self.styles("", text)
        self.assertEqual((s.messages[1].dash, s.messages[2].dash), ((7, 4), ()))
        s = self.styles('[kind_styles.notify]\ndash = "solid"\n', text)
        self.assertEqual(s.messages[1].dash, ())

    def test_label_backing_canvas_token_follows_surface(self):
        s = self.styles('[canvas]\nbackground = "none"\nsurface = "#fafafa"\n'
                        '[canvas.dark]\nsurface = "#050505"\n'
                        '[role_styles.message]\nlabel_backing = "canvas"\n',
                        'a = api "A"\nb = api "B"\na -> b "go"\n')
        self.assertEqual(s.canvas.background, c("none"))
        self.assertEqual(s.messages[1].label_backing, ModeColour("#fafafa", "#050505"))


class TurnRadius(Base):
    """``turn_radius`` is a message key: default 6, zero is a real setting."""

    TEXT = 'a = api "A"\nb = api "B"\na -> b "go"\na -> b "back" @e\n'

    def test_default_is_six(self):
        s = self.styles('[styles.e]\nlabel_padding = 2\n', self.TEXT)
        self.assertEqual((s.messages[1].turn_radius, s.messages[2].turn_radius), (6, 6))

    def test_role_zero_and_named_style_wins(self):
        s = self.styles('[role_styles.message]\nturn_radius = 0\n[styles.e]\nturn_radius = 12\n',
                        self.TEXT)
        self.assertEqual((s.messages[1].turn_radius, s.messages[2].turn_radius), (0, 12))
        self.assertEqual(s.messages[1].sources["turn_radius"].line, BASE.count("\n") + 2)

    def test_frame_descendants_reach_messages(self):
        s = self.styles('[styles.g.descendants]\nturn_radius = 10\n',
                        'area "A" @g {\n  a = api "A"\n  b = api "B"\n}\na -> b "go"\n')
        self.assertEqual(s.messages[1].turn_radius, 10)

    def test_mixed_named_style_rounds_only_messages(self):
        s = self.styles('[styles.e]\nradius = 3\nturn_radius = 0\n',
                        'a = api "A" @e\nb = api "B"\na -> b "go" @e\n')
        self.assertEqual((s.elements["a"].radius, s.messages[1].turn_radius), (3, 0))
        self.assertFalse(hasattr(s.elements["a"], "turn_radius"))


class Identity(Base):
    THEME =('[kind_styles.docs]\nfill = "#00000d"\n[kind_styles.api]\nfill = "#00000a"\n')

    def test_shared_provider_aliases_differ(self):
        s = self.styles(self.THEME, 'a = docs "Same"\nb = api "Same"\n')
        self.assertEqual((s.elements["a"].fill, s.elements["b"].fill),
                         (c("#00000d"), c("#00000a")))

    def test_titles_and_ids_do_not_select(self):
        one = self.styles(self.THEME, 'a = docs "One"\nb = api "Two"\n')
        two = self.styles(self.THEME, 'renamed = docs "Other"\nb2 = api "Title"\n')
        self.assertEqual(list(one.elements.values()), list(two.elements.values()))

    def test_table_order_does_not_matter(self):
        text = 'area "A" @o {\n  x = api "X" @e\n}\n'
        forward = ('[styles.o.descendants]\nfill = "#000001"\n[styles.e]\nstroke = "#000002"\n'
                   '[kind_styles.api]\nfill = "#000003"\n')
        backward = ('[kind_styles.api]\nfill = "#000003"\n[styles.e]\nstroke = "#000002"\n'
                    '[styles.o.descendants]\nfill = "#000001"\n')
        self.assertEqual(self.styles(forward, text), self.styles(backward, text))


class Compatibility(unittest.TestCase):
    """Old projects resolve to their fallback values: today's constants."""

    def pairs(self):
        for diagram in sorted(EXAMPLES.glob("*.diagram")):
            toml = EXAMPLES / ("build.toml" if diagram.stem == "build" else "chess.toml")
            yield diagram, toml
        # The 1.0 starter, unthemed (the packaged starter carries a G16 theme sample).
        legacy = ROOT / "tests" / "fixtures" / "legacy"
        yield legacy / "starter.diagram", legacy / "diagram.toml"

    def test_examples_resolve_to_fallback(self):
        for diagram, toml in self.pairs():
            with self.subTest(diagram.name):
                config = load_config(toml)
                registry = load_registry(["elbow"], config)
                d = resolve(parse(diagram.read_text(encoding="utf-8"), diagram.name),
                            config, registry)
                self.assertEqual(d.styles, fallback_styles(d, config, registry))
                for element in d.elements:
                    style = d.styles.elements[element.id]
                    self.assertEqual((style.stroke_width, style.radius, style.dash,
                                      style.sources), (2, 8, (), {}))
                    self.assertEqual(style.fill, ModeColour(config.light.fill, config.dark.fill))
                for frame in d.frames()[1:]:
                    style = d.styles.frames[frame.key]
                    self.assertEqual((style.fill.light, style.dash), (config.light.paper, (4, 4)))
                for message in d.messages:
                    edge = d.styles.messages[message.key]
                    self.assertEqual((edge.stroke_width, edge.head_size, edge.label_padding,
                                      edge.dash, edge.turn_radius),
                                     (2, 10, 0, tuple(registry[message.provider].dash), 6))
                    self.assertEqual(edge.label.size_px, config.label_px)

    def test_fallback_without_registry_uses_builtin_dash(self):
        config = load_config(EXAMPLES / "build.toml")
        registry = load_registry([], config)
        text = (EXAMPLES / "build.diagram").read_text(encoding="utf-8")
        d = resolve(parse(text, "build.diagram"), config, registry)
        self.assertEqual(fallback_styles(d, config), d.styles)

    def test_role_text_table(self):
        config = load_config(EXAMPLES / "build.toml")
        registry = load_registry([], config)
        d = resolve(parse('j = job "J"\n', "t.diagram"), config, registry)
        title = d.styles.elements["j"].text(TextRole.TITLE)
        self.assertEqual((title.size_px, title.weight), (config.title_px, 700))
        self.assertEqual(d.element("j").role, Role.NODE)


class Title(Base):
    TEXT = 'title "T"\nx = api "X"\n'

    def test_title_defaults_and_size_limits(self):
        self.assertIsNone(self.styles("", 'x = api "X"\n').title)
        look = self.styles("", self.TEXT).title
        (role, text), = look.texts
        self.assertEqual((role, text.font, text.size_px, text.weight, text.colour),
                         (TextRole.TITLE, "default", 20, 700, ModeColour("#111111", "#eeeeee")))
        self.assertEqual({look.fill, look.stroke, look.header_fill, look.divider}, {c("none")})
        self.assertEqual(look.sources, {})
        for title_px, size in ((2, 8), (68, 72), (90, 72)):
            with mock.patch(f"{__name__}.BASE", BASE.replace("title_px = 16", f"title_px = {title_px}")):
                self.assertEqual(self.styles("", self.TEXT).title.texts[0][1].size_px, size)

    def test_title_mode_colours(self):
        look = self.styles('[title]\ncolour = "line"\nsize = 30\n[title.dark]\ncolour = "canvas"\n',
                           self.TEXT).title
        self.assertEqual(look.texts[0][1].colour, ModeColour("#444444", "#000000"))
        self.assertEqual(look.texts[0][1].size_px, 30)
        first = BASE.count("\n")
        self.assertEqual({k: v.line - first for k, v in look.sources.items()},
                         {"title_colour": 2, "title_size": 3, "dark.title_colour": 5})

    def test_role_styles_leave_the_title_alone(self):
        look = self.styles('[role_styles.node]\ntitle_colour = "#ff0000"\ntitle_size = 40\n',
                           self.TEXT).title
        self.assertEqual((look.texts[0][1].size_px, look.texts[0][1].colour.light), (20, "#111111"))


if __name__ == "__main__":
    unittest.main()
