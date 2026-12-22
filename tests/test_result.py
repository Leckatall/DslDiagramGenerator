"""A message's result: ``a -> b "label" returns "result"``."""

from __future__ import annotations

import re
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import dsl_diagram
from dsl_diagram import _advice, metrics
from dsl_diagram._style import ModeColour, TextRole
from dsl_diagram.language import load_config, parse, resolve
from dsl_diagram.layout import layout
from dsl_diagram.model import Code, DiagramError, Fonts, Rect
from dsl_diagram.providers import load_registry

from reference_fonts import LATO
from test_style_resolution import BASE

ROOT = Path(__file__).resolve().parent.parent
HEAD = 'a = api "A"\nb = api "B"\n'
ACROSS = 'area "Area" across {\n  a = api "A"\n  b = api "B"\n}\n'
STACK = 'a = api "A"\nb = api "B"\nc = api "C"\nd = api "D"\n'


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "p.toml"

    def write(self, extra: str = "", **settings) -> Path:
        text = BASE.replace('"Lato-', f'"{LATO.as_posix()}/Lato-')
        for key, value in settings.items():
            text = re.sub(rf"(?m)^{key} = .*$", f"{key} = {value}", text)
        self.path.write_text(text + extra, encoding="utf-8")
        return self.path

    def resolved(self, text: str, extra: str = "", **settings):
        config = load_config(self.write(extra, **settings))
        registry = load_registry(["elbow"], config)
        return resolve(parse(text, "t.diagram"), config, registry), config, registry

    def scene(self, text: str, extra: str = "", **settings):
        diagram, config, registry = self.resolved(text, extra, **settings)
        return layout(diagram, config, metrics.load_fonts(config), registry)

    def render(self, text: str, extra: str = "", **settings):
        return dsl_diagram.render(text, source="t.diagram", config=self.write(extra, **settings),
                                  providers=["elbow"], alt="x", fonts="name")

    def failure(self, text: str, run=None):
        with self.assertRaises(DiagramError) as caught:
            (run or (lambda t: parse(t, "t.diagram")))(text)
        return caught.exception.diagnostics[0]


def results(edge) -> list[str]:
    return [line.text for line in edge.label if line.role is TextRole.RESULT]


def labels(edge) -> list[str]:
    return [line.text for line in edge.label if line.role is TextRole.LABEL]


class Grammar(Base):
    def test_result_follows_the_label(self):
        document = parse(HEAD + 'a -> b "go" returns "done"\nb --> a "x" returns "y" call @s\na -> b "z"\n',
                         "t.diagram")
        found = [m.result and m.result.display for m in document.messages]
        self.assertEqual(found, ["done", "y", None])
        self.assertEqual((document.messages[1].kind.value, document.messages[1].style.value), ("call", "s"))
        self.assertEqual(document.messages[0].result.span.column, 21)

    def test_result_reaches_the_resolved_message(self):
        diagram, *_ = self.resolved(HEAD + 'a -> b "go" returns "do  \\"it\\""\n')
        self.assertEqual(diagram.messages[0].result.display, 'do "it"')

    def test_returns_is_still_an_id_and_a_kind(self):
        text = 'returns = returns "R"\nb = api "B"\nreturns -> b "go" returns\nb -> returns "x" returns "y" returns\n'
        document = parse(text, "t.diagram")
        self.assertEqual([m.kind.value for m in document.messages], ["returns", "returns"])
        self.assertEqual([m.result and m.result.display for m in document.messages], [None, "y"])

    def test_misplaced_or_repeated_result(self):
        for line, column, message in (
            ('a -> b "x" call returns "y"', 17, "Put the result straight after the label."),
            ('a -> b "x" via g returns "y"', 18, "Put the result straight after the label."),
            ('a -> b "x" @s returns "y"', 15, "Put the result straight after the label."),
            ('a -> b "x" returns "y" returns "z"', 24, "A message takes one result."),
            ('a -> b "x" returns "y" "z"', 24, "A message takes one result."),
            ('a -> b returns "y"', 8, "Expected a quoted label."),
        ):
            with self.subTest(line=line):
                d = self.failure(HEAD + line + "\n")
                self.assertEqual((d.code, d.span.line, d.span.column, d.message),
                                 (Code.SYNTAX, 3, column, message))

    def test_missing_string_says_how_to_write_a_result(self):
        d = self.failure(HEAD + 'a -> b "x" returns\n', self.resolved)
        self.assertEqual((d.code, d.span.column), (Code.KIND, 12))
        self.assertIn('returns "text"', d.fix)

    def test_blank_result_is_rejected_like_a_blank_label(self):
        label = self.failure(HEAD + 'a -> b " "\n')
        result = self.failure(HEAD + 'a -> b "x" returns " "\n')
        self.assertEqual((result.code, result.message), (label.code, label.message))


class Arrow(Base):
    def arrow(self, text: str) -> str:
        (line,) = results(self.scene(text).edges[-1])
        self.assertEqual(line[1:], " r")
        return line[0]

    def test_points_back_along_the_first_segment(self):
        for text, arrow in ((ACROSS + 'a -> b "x" returns "r"\n', "←"),
                            (ACROSS + 'b -> a "x" returns "r"\n', "→"),
                            (HEAD + 'a -> b "x" returns "r"\n', "↑"),
                            (HEAD + 'b -> a "x" returns "r"\n', "↓")):
            with self.subTest(text=text):
                self.assertEqual(self.arrow(text), arrow)

    def test_bypass_uses_its_lead_not_its_target(self):
        self.assertEqual(self.arrow(STACK + 'a -> c "x" returns "r"\n'), "←")
        self.assertEqual(self.arrow(STACK + 'c -> a "x" returns "r"\n'), "←")
        self.assertEqual(self.arrow(STACK + 'a -> c "o"\nb -> d "x" returns "r"\n'), "→")

    def test_matches_the_drawn_segment_through_a_transit(self):
        text = ('area "App" across {\n  a = api "Client"\n  g = gw "Gateway"\n}\n'
                'b = api "Store"\nb under g\n')
        away = self.scene(text + 'a -> b "x" returns "r" via g\n').edges[0]
        self.assertEqual(results(away), ["← r"])
        self.assertLess(away.points[0][0], away.points[1][0])
        back = self.scene(text + 'b -> a "x" returns "r" via g\n').edges[0]
        self.assertEqual(results(back), ["↓ r"])
        self.assertGreater(back.points[0][1], back.points[1][1])


class Placement(Base):
    def edge(self, text='a -> b "Go" returns "Done"\n', extra="", head=HEAD, **settings):
        return self.scene(head + text, extra, **settings).edges[0]

    def assertInside(self, edge, pad=0):
        r = edge.label_rect
        for line in edge.label:
            self.assertGreaterEqual(line.x, r.left + pad)
            self.assertLessEqual(line.x + line.width, r.right - pad)
            self.assertGreaterEqual(line.y - line.size_px, r.top + pad - 4)
            self.assertLess(line.y, r.bottom - pad)

    def test_result_sits_on_its_own_line_below_the_label(self):
        edge = self.edge()
        self.assertEqual([line.text for line in edge.label], ["Go", "↑ Done"])
        self.assertEqual(edge.label[1].y - edge.label[0].y, 20)
        self.assertEqual(edge.label[1].x, edge.label[0].x)
        self.assertEqual(edge.label_rect.height, 40)
        self.assertInside(edge)

    def test_only_the_label_is_numbered(self):
        edge = self.edge(numbered="true")
        self.assertEqual([line.text for line in edge.label], ["1. Go", "↑ Done"])

    def test_long_result_wraps_with_later_lines_under_its_text(self):
        edge = self.edge('a -> b "Go" returns "A rather long result that wraps twice over"\n')
        lines = [line for line in edge.label if line.role is TextRole.RESULT]
        self.assertGreater(len(lines), 2)
        self.assertTrue(lines[0].text.startswith("↑ A rather"))
        self.assertTrue(all(not line.text.startswith("↑") for line in lines[1:]))
        self.assertEqual(len({line.x for line in lines[1:]}), 1)
        self.assertGreater(lines[1].x, lines[0].x)
        for line in lines:
            self.assertLessEqual(line.x + line.width, lines[0].x + 140)
        self.assertInside(edge)

    def test_larger_result_gets_its_own_line_height(self):
        edge = self.edge(extra="[role_styles.message]\nresult_size = 30\n")
        self.assertEqual([line.size_px for line in edge.label], [14, 30])
        self.assertGreater(edge.label_rect.height, 20 + 30)
        self.assertInside(edge)

    def test_padding_and_backing_cover_both(self):
        extra = '[role_styles.message]\nlabel_padding = 6\nlabel_backing = "fill"\n'
        edge = self.edge(extra=extra)
        self.assertEqual(edge.label_rect.height, 52)
        self.assertInside(edge, pad=6)
        svg = self.render(HEAD + 'a -> b "Go" returns "Done"\n', extra).svg
        r = edge.label_rect
        self.assertIn(f'<rect class="backing" x="{r.x}" y="{r.y}" width="{r.width}" height="{r.height}"/>', svg)

    def test_rows_make_room_for_results(self):
        text = 'a -> b "One" returns "First"\nb -> a "Two" returns "Second"\na -> b "Three"\n'
        edges = self.scene(ACROSS + text).edges
        rects = [e.label_rect for e in edges]
        for n, rect in enumerate(rects):
            self.assertFalse(any(rect.overlaps(other) for other in rects[n + 1:]))
            self.assertFalse(any(rect.contains(Rect(rect.x, e.points[0][1], 1, 1)) for e in edges))

    def test_wide_result_is_cited_when_the_diagram_is_too_wide(self):
        text = ACROSS + 'a -> b "Go" returns "Incomprehensibilities"\n'
        d = self.failure(text, lambda t: self.scene(t, width="300"))
        self.assertEqual(d.code, Code.WIDTH)
        self.assertIn(("limiting result", 5, 21), [(r.message, r.span.line, r.span.column) for r in d.related])

    def test_wrap_advice_rewraps_results(self):
        text = ACROSS + 'a -> b "Go" returns "Several short words here"\n'
        wide = self.scene(text, wrap_px="400").width
        d = self.failure(text, lambda t: self.render(t, wrap_px="400", width=str(wide - 40)))
        self.assertEqual(d.code, Code.WIDTH)
        advised = re.search(r"With wrap_px = (\d+)", d.fix)
        self.assertIsNotNone(advised, d.fix)
        self.assertLessEqual(self.scene(text, wrap_px=advised[1]).width, wide - 40)

    def test_unbreakable_result_counts_as_the_widest_text(self):
        diagram, config, _ = self.resolved(ACROSS + 'a -> b "Go now" returns "Incomprehensibilities"\n')
        width, text, kind, span = _advice._widest(diagram, config, metrics.load_fonts(config))
        self.assertEqual((text, kind, span.column), ("← Incomprehensibilities", "result", 25))
        self.assertGreater(width, 100)


class Style(Base):
    def style(self, extra="", text='a -> b "Go" returns "Done"\n'):
        diagram, *_ = self.resolved(HEAD + text, extra)
        return diagram.styles.messages[1]

    def test_defaults_to_line_colour_regular_weight_and_the_label_face(self):
        extra = "[role_styles.message]\nlabel_size = 12\nlabel_weight = 700\nlabel_colour = \"#123456\"\n"
        result = self.style(extra).result
        self.assertEqual((result.font, result.size_px, result.weight), ("default", 12, 400))
        self.assertEqual(result.colour, ModeColour("#444444", "#aaaaaa"))

    def test_result_follows_the_label_font(self):
        extra = (f'[fonts.other]\nfamily = "Lato"\nregular = "{LATO.as_posix()}/Lato-Bold.ttf"\n'
                 f'bold = "{LATO.as_posix()}/Lato-Bold.ttf"\n[role_styles.message]\nlabel_font = "other"\n')
        extra = extra.replace("Lato-Bold.ttf\"\nbold", "Lato-Regular.ttf\"\nbold")
        self.assertEqual(self.style(extra).result.font, "other")
        self.assertEqual(self.style(extra + 'result_font = "default"\n').result.font, "default")

    def test_own_settings_win_at_every_layer(self):
        extra = ('[role_styles.message]\nresult_size = 10\nresult_weight = 700\n'
                 '[kind_styles.call.light]\nresult_colour = "#010101"\n'
                 '[styles.loud]\nresult_size = 20\n')
        result = self.style(extra, 'a -> b "Go" returns "Done" @loud\n').result
        self.assertEqual((result.size_px, result.weight), (20, 700))
        self.assertEqual(result.colour, ModeColour("#010101", "#aaaaaa"))

    def test_messages_without_a_result_carry_no_result_style(self):
        extra = '[role_styles.message]\nresult_colour = "#fefefe"\nresult_size = 40\n'
        self.assertIsNone(self.style(extra, 'a -> b "Go"\n').result)
        plain, styled = (self.render(HEAD + 'a -> b "Go"\n', e) for e in ("", extra))
        self.assertEqual(plain.svg, styled.svg)
        self.assertEqual(styled.diagnostics, ())

    def test_result_keys_apply_to_messages_only(self):
        d = self.failure(HEAD, lambda t: self.resolved(t, "[role_styles.node]\nresult_size = 12\n"))
        self.assertEqual(d.code, Code.CONFIG)

    def test_low_contrast_result_is_reported_at_its_setting(self):
        extra = '[role_styles.message]\nresult_colour = "#eeeeee"\n'
        found = self.render(HEAD + 'a -> b "Go" returns "Done"\n', extra).diagnostics
        self.assertEqual(len(found), 1)
        self.assertTrue(found[0].message.startswith("Result text contrast is"))
        self.assertIsNotNone(found[0].span)


class Output(Base):
    def test_svg_draws_the_result_in_its_own_role(self):
        svg = self.render(HEAD + 'a -> b "Go" returns "Done & dusted"\n').svg
        self.assertRegex(svg, r'<tspan class="k\d r-result fill-ink s14 b400"[^>]*>↑ Done &amp; dusted</tspan></text>')
        self.assertRegex(svg, r"\.k\d\.r-result\{--ink:var\(--c\d\)\}")

    def test_description_says_what_is_returned_without_the_arrow(self):
        svg = self.render(HEAD + 'a -> b "Go now" returns "A long result that has to wrap twice"\nb -> a "Bye"\n',
                          numbered="true").svg
        self.assertIn("1. A to B: Go now. Returns A long result that has to wrap twice. 2. B to A: Bye.", svg)

    def test_font_without_the_arrow_names_the_setting(self):
        diagram, config, registry = self.resolved(HEAD + 'a -> b "Go" returns "Done"\n')
        loaded = metrics.load_fonts(config)

        def without(face):
            return replace(face, glyphs={k: v for k, v in face.glyphs.items() if k != ord("↑")})

        fonts = Fonts(without(loaded.regular), without(loaded.bold))
        with self.assertRaises(DiagramError) as caught:
            layout(diagram, config, fonts, registry)
        d = caught.exception.diagnostics[0]
        self.assertEqual((d.code, d.span.line, d.span.column), (Code.GLYPH, 3, 21))
        self.assertIn("U+2191", d.message)
        self.assertIn("result_font", d.fix)

    def test_key_entry_covers_messages_with_and_without_a_result(self):
        text = HEAD + 'a -> b "Go" returns "Done"\nb -> a "Bye"\nkey {\n-> "Call"\n}\n'
        scene = self.scene(text)
        self.assertEqual(len(scene.key.entries), 1)

    def test_title_moves_the_result_with_its_label(self):
        text = HEAD + 'a -> b "Go" returns "Done"\n'
        plain, titled = self.scene(text).edges[0], self.scene('title "T"\n' + text).edges[0]
        dy = titled.label_rect.y - plain.label_rect.y
        self.assertGreater(dy, 0)
        self.assertEqual([t.y - p.y for p, t in zip(plain.label, titled.label)], [dy, dy])


if __name__ == "__main__":
    unittest.main()
