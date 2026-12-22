"""G02 C5 and G15: scoped styles, mode blocks, hook, forced colours,
value re-validation and the contrast check (_svg_style.py)."""

from __future__ import annotations

import re
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import dsl_diagram
from dsl_diagram._diagnostics import Code, DiagramError, Span
from dsl_diagram._scene import Scene
from dsl_diagram._style import (
    CanvasStyle,
    ColourMode,
    EdgeStyle,
    HeadStyle,
    ModeColour,
    ShapeStyle,
    TextRole,
    TextStyle,
)
from dsl_diagram._svg_style import (
    SchemeHook,
    Usage,
    contrast,
    hook_problems,
    ratio,
    stylesheet,
    text_minimum,
)
from tests.test_style_geometry import BASE
from tests.test_svg import config

WHITE = ModeColour("#ffffff", "#000000")
INK = ModeColour("#111111", "#eeeeee")
NONE = ModeColour("none", "none")
SPAN = Span("theme.toml", 7, 9, 7, 18)


def text(colour: ModeColour = INK, size: int = 16, weight: int = 400) -> TextStyle:
    return TextStyle("default", size, weight, colour)


def shape(fill: ModeColour = WHITE, title: TextStyle | None = None, **changes) -> ShapeStyle:
    base = ShapeStyle(fill, INK, NONE, INK, 2, 8, (), 150,
                      ((TextRole.TITLE, title or text(weight=700)),
                       (TextRole.DESCRIPTION, text())))
    return replace(base, **changes)


def edge(stroke: ModeColour = INK, **changes) -> EdgeStyle:
    base = EdgeStyle(stroke, stroke, NONE, 2, (), 10, HeadStyle.FILLED, 0, text())
    return replace(base, **changes)


PLAIN_CANVAS = CanvasStyle(WHITE, WHITE)


def scene(*looks, canvas: CanvasStyle | None = PLAIN_CANVAS) -> Scene:
    return Scene(10, 10, (), (), (), looks=looks, canvas=canvas)


def sheet(sc: Scene, mode: ColourMode = ColourMode.AUTO, **kwargs) -> str:
    return stylesheet("dsl-p", sc, config(), mode=mode, **kwargs)


class ModeBlockTest(unittest.TestCase):
    def test_auto_has_os_hook_and_forced_blocks_in_order(self):
        css = sheet(scene(shape(), edge()))
        order = [css.index(part) for part in (
            "#dsl-p{--canvas:#ffffff", "@media (prefers-color-scheme:dark){#dsl-p{--canvas:#000000",
            ':where([data-dsl-color-scheme="light"]) #dsl-p{--canvas:#ffffff',
            ':where([data-dsl-color-scheme="dark"]) #dsl-p{--canvas:#000000',
            "@media (forced-colors:active){#dsl-p{--canvas:Canvas")]
        self.assertEqual(order, sorted(order))

    def test_forced_modes_emit_one_block(self):
        for mode, value in ((ColourMode.LIGHT, "#ffffff"), (ColourMode.DARK, "#000000")):
            with self.subTest(mode=mode):
                css = sheet(scene(shape()), mode)
                self.assertNotIn("prefers-color-scheme", css)
                self.assertNotIn(":where(", css)
                self.assertIn(f"#dsl-p{{--canvas:{value}", css)
                self.assertIn("forced-colors:active", css)

    def test_custom_hook_values(self):
        hook = SchemeHook("data-theme", ("light", "day"), ("dark",))
        css = sheet(scene(shape()), hook=hook)
        self.assertIn(':where([data-theme="light"],[data-theme="day"]) #dsl-p{', css)
        self.assertIn(':where([data-theme="dark"]) #dsl-p{', css)

    def test_forced_colours_map_surfaces_and_lines(self):
        css = sheet(scene(shape(), edge()))
        forced = re.search(r"forced-colors:active\)\{#dsl-p\{([^}]*)\}", css).group(1)
        values = dict(part[2:].split(":") for part in forced.split(";"))
        self.assertEqual(values, {"canvas": "Canvas", "c1": "CanvasText"})
        self.assertIn("--fill:var(--canvas)", css)
        self.assertIn("--header:none", css)
        for token in ("line", "ink", "head"):
            self.assertIn(f"--{token}:var(--c1)", css)

    def test_same_rgb_with_different_forced_colours_cannot_share(self):
        css = sheet(scene(shape(fill=INK), edge()))
        self.assertIn("--c1:#111111;--c2:#111111", css)
        self.assertIn("--c1:Canvas;--c2:CanvasText", css)
        self.assertIn("--fill:var(--c1);--line:var(--c2)", css)

    def test_slots_differing_only_in_dark_mode_keep_their_own_fill(self):
        css = sheet(scene(shape(), shape(fill=ModeColour("#ffffff", "#345678"))))
        self.assertIn("--c2:#345678", css)
        self.assertIn("#dsl-p .k1{--fill:var(--c2)}", css)
        self.assertNotIn("#dsl-p .k0{", css)

    def test_shaft_and_head_use_separate_variables(self):
        css = sheet(scene(edge(head=ModeColour("#222222", "#dddddd"))))
        self.assertIn("--line:var(--c1);--head:var(--c2)", css)
        self.assertIn("--c2:#222222", css)

    def test_secondary_text_roles_get_their_own_colour(self):
        css = sheet(scene(shape(title=text(ModeColour("#222222", "#dddddd")))))
        self.assertIn("--ink:var(--c2)", css)
        self.assertIn("#dsl-p .k0.r-description{--ink:var(--c1)}", css)

    def test_legacy_slot_from_palettes(self):
        css = sheet(scene(canvas=None))
        self.assertIn("#dsl-p{--canvas:#fffaf0;--c1:#ffebc2;--c2:#83400a;--c3:#422306}", css)
        self.assertIn("--ink:var(--c3)", css)

    def test_root_reset_and_usage_classes(self):
        css = sheet(scene(shape()), usage=Usage(frozenset({3, 2}), frozenset({16}),
                                                frozenset({700})))
        self.assertIn("#dsl-p,#dsl-p text,#dsl-p tspan{max-width:none;letter-spacing:normal;", css)
        self.assertIn("#dsl-p{width:10px;height:10px}", sheet(scene(shape()), size=(10, 10)))
        self.assertIn("user-select:text}", css)
        self.assertLess(css.index(".w2{stroke-width:2px}"), css.index(".w3{stroke-width:3px}"))
        self.assertIn("#dsl-p .s16{font-size:16px}", css)
        self.assertIn("#dsl-p .b700{font-weight:700}", css)

    def test_font_aliases_lead_the_family_list(self):
        css = sheet(scene(shape()), aliases={"default": "dsl-0123456789ab"})
        self.assertIn('font-family:"dsl-0123456789ab","Consolas",sans-serif', css)
        self.assertIn("font-synthesis:none", css)
        self.assertNotIn("font-synthesis", sheet(scene(shape())))

    def test_every_selector_is_scoped_or_a_documented_form(self):
        css = sheet(scene(shape(), edge()))
        for rule in re.findall(r"([^{}]+)\{[^{}]*\}", css):
            for at in ("@media (prefers-color-scheme:dark)", "@media (forced-colors:active)"):
                rule = rule.replace(at, "")
            rule = re.sub(r"^\s*:where\([^)]*\)\s*", "", rule)
            for selector in rule.split(","):
                self.assertRegex(selector.strip(), r"^#dsl-p(\s|$)")

    def test_deterministic(self):
        looks = (shape(), edge(), shape(fill=ModeColour("#fafafa", "#101010")))
        self.assertEqual({sheet(scene(*looks)) for _ in range(20)}, {sheet(scene(*looks))})


class RevalidationTest(unittest.TestCase):
    def test_invalid_look_colour_is_config_at_its_span(self):
        bad = shape(fill=ModeColour("#ffffff", "red;}"), sources={"fill": SPAN})
        with self.assertRaises(DiagramError) as caught:
            sheet(scene(bad))
        diagnostic = caught.exception.diagnostics[0]
        self.assertEqual((diagnostic.code, diagnostic.span), (Code.CONFIG, SPAN))

    def test_dark_winner_span_is_cited(self):
        dark = Span("theme.toml", 9, 1, 9, 5)
        bad = shape(fill=ModeColour("#ffffff", "url(x)"), sources={"fill": SPAN, "dark.fill": dark})
        with self.assertRaises(DiagramError) as caught:
            sheet(scene(bad))
        self.assertEqual(caught.exception.diagnostics[0].span, dark)

    def test_the_other_modes_span_is_not_cited(self):
        for mode, pair in (("light", ("url(x)", "#ffffff")), ("dark", ("#ffffff", "url(x)"))):
            other = "dark" if mode == "light" else "light"
            for cited, span in ((mode, SPAN), (other, None)):
                bad = shape(fill=ModeColour(*pair), sources={f"{cited}.fill": SPAN})
                with self.subTest(mode=mode, cited=cited), self.assertRaises(DiagramError) as caught:
                    sheet(scene(bad))
                self.assertEqual(caught.exception.diagnostics[0].span, span)

    def test_fuzzed_values_never_reach_the_stylesheet(self):
        for bad in ("<", "}", "url(a)", "@import", "expression(x)", "#fff", "", "transparent;"):
            with self.subTest(bad=bad), self.assertRaises(DiagramError):
                sheet(scene(edge(stroke=ModeColour(bad, "#000000"))))

    def test_invalid_hook_values_are_reported(self):
        self.assertEqual(hook_problems(SchemeHook()), [])
        fields = [f for f, _ in hook_problems(SchemeHook("Data-X", ("a b",), ()))]
        self.assertEqual(fields, ["attribute", "light", "dark"])
        self.assertEqual([f for f, _ in hook_problems(SchemeHook("data-x", ("a",), ("a",)))],
                         ["dark"])


class ContrastTest(unittest.TestCase):
    def grey(self, target: float) -> str:
        """The darkest grey on white whose ratio is at least ``target``."""
        for level in range(255, -1, -1):
            value = f"#{level:02x}{level:02x}{level:02x}"
            if ratio((level / 255,) * 3, (1.0, 1.0, 1.0)) >= target:
                return value
        raise AssertionError

    def findings(self, *looks) -> tuple:
        return contrast(scene(*looks, canvas=CanvasStyle(ModeColour("#ffffff", "#ffffff"),
                                                         ModeColour("#ffffff", "#ffffff"))),
                        config())

    def test_thresholds(self):
        self.assertEqual(text_minimum(16, 400), 4.5)
        self.assertEqual(text_minimum(24, 400), 3.0)
        self.assertEqual(text_minimum(19, 700), 3.0)
        self.assertEqual(text_minimum(18, 700), 4.5)

    def test_text_below_4_5_fails_and_cites_the_span_and_ratio(self):
        weak = ModeColour(self.grey(4.3), self.grey(4.3))
        look = shape(title=text(weak), sources={"title_colour": SPAN})
        found = self.findings(look)
        self.assertEqual(len(found), 1)  # light only: the dark fill is black
        diagnostic = found[0]
        self.assertEqual((diagnostic.code, diagnostic.span), (Code.CONFIG, SPAN))
        self.assertRegex(diagnostic.message, r"Title text contrast is 4\.\d\d:1 .* needs 4\.5:1")

    def test_text_at_4_5_passes_and_large_text_needs_3(self):
        ok = ModeColour(self.grey(4.5), self.grey(4.5))
        self.assertEqual(self.findings(shape(title=text(ok))), ())
        three = ModeColour(self.grey(3.0), self.grey(3.0))
        self.assertEqual(self.findings(shape(title=text(three, size=24))), ())

    def test_lines_below_3_fail_and_outlines_are_not_checked(self):
        faint = ModeColour(self.grey(2.0), self.grey(2.0))
        self.assertEqual(self.findings(shape(stroke=faint)), ())
        black = ModeColour("#111111", "#111111")
        found = self.findings(edge(stroke=faint, head=black, label=text(black)))
        self.assertEqual({d.message.split(" contrast")[0] for d in found}, {"Relationship line"})

    def test_alpha_is_composited_and_backing_is_the_backdrop(self):
        clear = ModeColour("#11111122", "#11111122")
        self.assertTrue(self.findings(shape(title=text(clear))))
        dark_backing = ModeColour("#000000", "#000000")
        self.assertTrue(self.findings(edge(label_backing=dark_backing)))

    def test_legacy_palette_is_checked(self):
        self.assertEqual(contrast(scene(canvas=None), config()), ())
        weak = replace(config().light, ink="#ffeecc")
        found = contrast(scene(canvas=None), config(light=weak))
        self.assertTrue(found)
        self.assertEqual(found[0].option, "light.ink")

    def test_unlocated_palette_value_is_named(self):
        weak = replace(config().light, ink="#eeeeee")
        ink = ModeColour("#eeeeee", "#eeeeee")
        found = contrast(scene(shape(title=text(ink), sources={"dark.title_colour": SPAN})),
                         config(light=weak))
        self.assertEqual([(d.span, d.option) for d in found], [(None, "light.ink")])

    def test_unlocated_colour_from_elsewhere_names_its_key(self):
        """A hand-built look need not take its colours from the palette."""
        found = self.findings(shape(title=text(ModeColour("#eeeeee", "#eeeeee"))))
        self.assertEqual([(d.span, d.option) for d in found], [(None, "title_colour")])


class ContrastSourceTest(unittest.TestCase):
    """Each finding points at what gave its mode the colour: the mode's own
    setting, else the shared one, else that mode's palette value."""

    PLAIN = BASE.replace('call = "solid"', 'call = "solid"\ngate = "elbow.transit"')
    PALETTE = {("light", "ink"): "#1b2430", ("dark", "ink"): "#e8edf4",
               ("light", "line"): "#4a5a70", ("dark", "line"): "#9fb3cc"}
    WEAK = {"light": "#eeeeee", "dark": "#222222"}
    # role: its alias, then (key, finding, palette token) per checked colour
    ROLES = {
        "node": ("job", (("title_colour", "Title text", "ink"),
                         ("description_colour", "Description text", "ink"),
                         ("type_colour", "Type text", "ink"))),
        "transit": ("gate", (("title_colour", "Title text", "ink"),
                             ("subtitle_colour", "Subtitle text", "ink"))),
        "container": ("group", (("heading_colour", "Heading text", "ink"),)),
        "message": ("call", (("label_colour", "Label text", "ink"),
                             ("stroke", "Relationship line", "line"),
                             ("head", "Arrowhead", "line"))),
    }

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def findings(self, base: str, extra: str, text: str,
                 what: str) -> list[tuple[str, str, str]]:
        """``(finding, mode, cited text)`` of every warning about ``what``."""
        path = Path(self.tmp.name) / "diagram.toml"
        path.write_text(base + extra, encoding="utf-8")
        lines = (base + extra).split("\n")
        found = []
        for d in dsl_diagram.render(text, source="t.diagram", config=path,
                                    providers=["elbow"], alt="Flow").diagnostics:
            if not d.message.startswith(f"{what} contrast"):
                continue
            self.assertIsNotNone(d.span, str(d))
            table = [line for line in lines[:d.span.line] if line.startswith("[")][-1]
            found.append((what, re.search(r"in (\w+) mode", d.message).group(1),
                          f"{table} {lines[d.span.line - 1]}"))
        return found

    def pale(self, mode: str, token: str) -> str:
        old = f'{token} = "{self.PALETTE[mode, token]}"'
        self.assertIn(old, self.PLAIN)
        return self.PLAIN.replace(old, f'{token} = "{self.WEAK[mode]}"')

    @staticmethod
    def text(styled: str = "", group: str = "") -> str:
        at = {role: " @e" if role == styled else "" for role in ContrastSourceTest.ROLES}
        return (f'stage "Outer"{group} {{\n  group "Inner" across{at["container"]} {{\n'
                f'    a = job "A" "Does" "Job"{at["node"]}\n'
                f'    p = gate "P" "Port"{at["transit"]}\n'
                f'    b = job "B" "Does" "Job"{at["node"]}\n  }}\n}}\n'
                f'a -> b "go" via p{at["message"]}\n')

    def test_one_mode_setting_is_cited_for_that_mode_only(self):
        for role, (alias, colours) in self.ROLES.items():
            for table, text in ((f"role_styles.{role}", self.text()),
                                (f"kind_styles.{alias}", self.text()),
                                ("styles.e", self.text(role)),
                                ("kind_styles.stage.descendants", self.text()),
                                (f"styles.g.descendants.{role}", self.text(group=" @g"))):
                for key, what, token in colours:
                    for mode, other in (("light", "dark"), ("dark", "light")):
                        setting = f'[{table}.{other}]\n{key} = "{self.WEAK[other]}"\n'
                        with self.subTest(table=table, key=key, mode=mode):
                            found = self.findings(self.pale(mode, token), setting, text, what)
                            self.assertCountEqual(found, [
                                (what, mode, f'[{mode}] {token} = "{self.WEAK[mode]}"'),
                                (what, other, setting.strip().replace("\n", " "))])

    def test_shared_setting_is_cited_where_the_mode_has_none(self):
        grey = '"#808080"'
        for mode, other in (("light", "dark"), ("dark", "light")):
            for shared, own in (("role_styles.node", f"role_styles.node.{mode}"),
                                ("role_styles.node", f"styles.e.{mode}")):
                extra = (f'[{shared}]\ndescription_colour = {grey}\n'
                         f'[{own}]\ndescription_colour = "{self.WEAK[mode]}"\n')
                text = 'a = job "A" "Does"' + (" @e\n" if "styles.e" in own else "\n")
                with self.subTest(own=own):
                    found = self.findings(self.PLAIN, extra, text, "Description text")
                    self.assertCountEqual(found, [
                        ("Description text", mode,
                         f'[{own}] description_colour = "{self.WEAK[mode]}"'),
                        ("Description text", other, f"[{shared}] description_colour = {grey}")])

    def test_a_setting_that_names_a_token_is_cited_itself(self):
        found = self.findings(self.pale("light", "ink"),
                              '[role_styles.node.light]\ntitle_colour = "ink"\n', 'a = job "A"\n',
                              "Title text")
        self.assertEqual(found, [("Title text", "light",
                                  '[role_styles.node.light] title_colour = "ink"')])

    def test_shared_palette_finding_is_reported_once(self):
        """Two looks set for dark alone still share light's palette ink."""
        extra = ('[styles.x.dark]\ntitle_colour = "#222222"\n'
                 '[styles.y.dark]\ntitle_colour = "#232323"\n')
        found = self.findings(self.pale("light", "ink"), extra,
                              'a = job "A" @x\nb = job "B" @y\n', "Title text")
        self.assertCountEqual(found, [
            ("Title text", "light", '[light] ink = "#eeeeee"'),
            ("Title text", "dark", '[styles.x.dark] title_colour = "#222222"'),
            ("Title text", "dark", '[styles.y.dark] title_colour = "#232323"')])


if __name__ == "__main__":
    unittest.main()
