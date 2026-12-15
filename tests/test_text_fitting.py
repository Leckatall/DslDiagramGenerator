"""G04 text records: defaulted glyph, face and block fields."""

from __future__ import annotations

import unittest
from pathlib import Path

import reference_fonts

from dsl_diagram import metrics
from dsl_diagram.model import FontMetrics, Fonts, Glyph, TextBlock

LATO_REGULAR = reference_fonts.LATO / "Lato-Regular.ttf"
LATO_BOLD = reference_fonts.LATO / "Lato-Bold.ttf"


def face(bold: bool = False) -> FontMetrics:
    return FontMetrics(Path("f.ttf"), "F", bold, "", 1000, 800, -200, 800, -200,
                       {ord("a"): Glyph(500, 0, 500)})


class Records(unittest.TestCase):
    def test_glyph_positional_and_y_bounds(self):
        self.assertEqual(Glyph(500, 1, 499), Glyph(500, 1, 499, 0, 0))
        self.assertEqual(Glyph(500, 1, 499, -10, 700).y_max, 700)

    def test_fs_type_defaults_to_installable(self):
        self.assertEqual(face().fs_type, 0)

    def test_block_api1_positional(self):
        title = TextBlock(("T",), (9,), 9, 20, 20, 16, True)
        label = TextBlock(("x",), (9,), 9, 20, 20, 15, False)
        self.assertEqual((title.role, title.family, title.weight, title.baseline), (None, "", 700, None))
        self.assertEqual(label.weight, 400)
        self.assertEqual(title, TextBlock(("T",), (9,), 9, 20, 20, 16, True, weight=700))
        self.assertEqual(hash(title), hash(TextBlock(("T",), (9,), 9, 20, 20, 16, True)))

    def test_block_new_fields_by_keyword(self):
        block = TextBlock(("Build",), (40,), 40, 22, 22, 17, True,
                          role="title", family="Lato", weight=700, baseline=17)
        self.assertEqual((block.role, block.family, block.baseline), ("title", "Lato", 17))

    def test_fonts_faces_default_to_the_pair(self):
        regular, bold = face(), face(True)
        fonts = Fonts(regular, bold)
        self.assertEqual(dict(fonts.faces), {})
        self.assertIs(fonts.face(), regular)
        self.assertIs(fonts.face("default", 700), bold)
        with self.assertRaises(KeyError):
            fonts.face("mono")

    def test_fonts_faces_by_key_and_weight(self):
        mono = face()
        fonts = Fonts(face(), face(True), {("mono", 400): mono})
        self.assertIs(fonts.face("mono", 400), mono)
        with self.assertRaises(TypeError):
            fonts.faces[("mono", 700)] = mono  # type: ignore[index]


@unittest.skipUnless(LATO_REGULAR.is_file() and LATO_BOLD.is_file(), "Lato faces not provisioned")
class LoadedFace(unittest.TestCase):
    def test_fs_type_read_from_os2(self):
        from fontTools.ttLib import TTFont

        loaded = metrics.load_face(LATO_REGULAR, family="Lato", bold=False)
        self.assertEqual(loaded.fs_type, TTFont(LATO_REGULAR)["OS/2"].fsType)

    def test_glyph_ink_bounds(self):
        loaded = metrics.load_face(LATO_REGULAR, family="Lato", bold=False)
        a, acute, ring, space = (loaded.glyphs[ord(c)] for c in "aÁǺ ")
        self.assertGreater(acute.y_max, a.y_max)
        self.assertGreater(ring.y_max, loaded.y_max)  # outside the face's ink ranges
        self.assertLess(loaded.glyphs[ord("g")].y_min, 0)
        self.assertEqual((space.y_min, space.y_max), (0, 0))


# ---------------------------------------------------------------------------
# Styled measurement (G04 tasks 2-3): measure_text and measure_items
# ---------------------------------------------------------------------------

import tempfile  # noqa: E402

from dsl_diagram import providers as _providers  # noqa: E402
from dsl_diagram._measurement import measure_items  # noqa: E402
from dsl_diagram._style import TextRole  # noqa: E402
from dsl_diagram._topology import plan_topology  # noqa: E402
from dsl_diagram.language import load_config, parse, resolve  # noqa: E402
from dsl_diagram.model import Code, DiagramError, NO_CONTENT, Spacing  # noqa: E402

PROJECT = f"""
width = 900
numbered = true
font = "Lato"
regular = "{LATO_REGULAR.as_posix()}"
bold = "{LATO_BOLD.as_posix()}"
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

[fonts.alt]
family = "Lato"
regular = "{LATO_REGULAR.as_posix()}"
bold = "{LATO_BOLD.as_posix()}"

[kinds]
zone = "frame"
job = "box"
port = "elbow.transit"
call = "solid"
"""

STYLED = """
[kind_styles.job]
title_size = 17
description_size = 16
type_size = 13
type_font = "alt"
stroke_width = 4
radius = 12

[kind_styles.port]
subtitle_size = 13

[kind_styles.zone]
heading_size = 24

[role_styles.message]
label_size = 18
label_padding = 4
stroke_width = 3
head_size = 14
"""


@unittest.skipUnless(LATO_REGULAR.is_file() and LATO_BOLD.is_file(), "Lato faces not provisioned")
class StyledMeasurement(unittest.TestCase):
    def measure(self, extra: str, text: str):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.toml"
            path.write_text(PROJECT + extra, encoding="utf-8")
            config = load_config(path)
            registry = _providers.load_registry(["elbow"], config)
            diagram = resolve(parse(text, "t.diagram"), config, registry)
            fonts = metrics.load_fonts(config)
            return measure_items(diagram, plan_topology(diagram), config, fonts, registry), fonts

    def test_default_project_keeps_api1_values(self):
        measured, _ = self.measure("", 'a = job "A"\nb = job "B"\na -> b "go" call\n')
        self.assertEqual(measured.spacings[()], Spacing())
        self.assertEqual(measured.spacing("a"), Spacing())
        self.assertEqual(measured.labels, measured.label_texts)
        self.assertEqual(measured.contents, {})
        self.assertIs(measured.content("a"), NO_CONTENT)
        title = measured.titles["a"]
        self.assertEqual((title.role, title.size_px, title.weight, title.baseline), (TextRole.TITLE, 16, 700, 16))

    def test_registered_families_load_by_key(self):
        _, fonts = self.measure("", 'a = job "A"\n')
        self.assertEqual(fonts.face("alt", 700).family, "Lato")
        self.assertTrue(fonts.face("alt", 700).bold)
        self.assertIs(fonts.face("default", 400), fonts.regular)

    def test_mixed_roles(self):
        text = ('a = job "Compile" "Build the distributable for every supported platform" "CI job"\n'
                'b = job "Release"\n'
                'a -> b "publishes" call\n')
        measured, _ = self.measure(STYLED, text)
        title, content = measured.titles["a"], measured.content("a")
        self.assertEqual((title.size_px, title.weight, title.role), (17, 700, TextRole.TITLE))
        self.assertEqual([role for role, _ in content.blocks], [TextRole.DESCRIPTION, TextRole.TYPE])
        description, kind = content.get(TextRole.DESCRIPTION), content.get(TextRole.TYPE)
        self.assertEqual((description.size_px, description.weight), (16, 400))
        self.assertGreater(len(description.lines), 1)
        self.assertTrue(all(w <= 150 for w in description.line_widths[:-1]))
        self.assertEqual(description.height, description.line_height * len(description.lines))
        self.assertEqual((kind.size_px, kind.lines), (13, ("CI job",)))
        self.assertNotIn("b", measured.contents)

    def test_label_box_includes_padding(self):
        measured, _ = self.measure(STYLED, 'a = job "A"\nb = job "B"\na -> b "publishes" call\n')
        text, box = measured.label_texts[1], measured.labels[1]
        self.assertEqual((text.size_px, text.lines[0][:3]), (18, "1. "))
        self.assertEqual((box.width, box.height), (text.width + 8, text.height + 8))
        self.assertEqual((box.lines, box.line_height, box.baseline), (text.lines, text.line_height, text.baseline))

    def test_spacing_grows_with_strokes(self):
        measured, _ = self.measure(STYLED, 'a = job "A"\nb = job "B"\na -> b "go" call\n')
        root, a = measured.spacings[()], measured.spacing("a")
        self.assertEqual((root.head_length, root.head_width), (14, 14))
        self.assertGreater(root.horizontal_lane, Spacing().horizontal_lane)
        self.assertEqual(a.stroke, 4)
        self.assertGreaterEqual(a.corner, Spacing().corner)

    def test_subtitle_and_heading(self):
        text = ('zone "Edge Zone" {\n    gw = port "Gateway" "public"\n}\n')
        measured, _ = self.measure(STYLED, text)
        self.assertEqual(measured.content("gw").get(TextRole.SUBTITLE).lines, ("public",))
        heading = measured.titles[(0,)]
        self.assertEqual((heading.role, heading.size_px), (TextRole.HEADING, 24))
        self.assertGreater(heading.baseline, 16)

    def test_missing_glyph_names_the_role(self):
        with self.assertRaises(DiagramError) as caught:
            self.measure(STYLED, 'a = job "A" "fine" "typé́"\n')
        found = caught.exception.diagnostics[0]
        self.assertIs(found.code, Code.GLYPH)
        self.assertIn("type text", found.message)


@unittest.skipUnless(LATO_REGULAR.is_file() and LATO_BOLD.is_file(), "Lato faces not provisioned")
class InkInsideLines(unittest.TestCase):
    def test_lato_ink_stays_in_the_line_box(self):
        from dsl_diagram._style import ModeColour, TextStyle
        from dsl_diagram.model import Span, Text

        regular = metrics.load_face(LATO_REGULAR, family="Lato", bold=False)
        fonts = Fonts(regular, metrics.load_face(LATO_BOLD, family="Lato", bold=True))
        colour = ModeColour("#000000", "#000000")
        for weight in (400, 700):
            face = fonts.face(weight=weight)
            for size in range(13, 37):
                for value in ("ÁgǺ", "Ag", "x"):
                    text = Text(value, value, Span("t", 1, 1, 1, 2 + len(value)))
                    block = metrics.measure_text(text, TextStyle("default", size, weight, colour), fonts,
                                                 role=TextRole.DESCRIPTION)
                    glyphs = [face.glyphs[ord(c)] for c in value]
                    top = -(-max(g.y_max for g in glyphs) * size // face.units_per_em)
                    bottom = -(-(-min(g.y_min for g in glyphs)) * size // face.units_per_em)
                    with self.subTest(weight=weight, size=size, value=value):
                        self.assertGreaterEqual(block.baseline, top)
                        self.assertLessEqual(block.baseline + bottom, block.line_height)

    def test_default_sizes_keep_api1_baselines(self):
        fonts = Fonts(metrics.load_face(LATO_REGULAR, family="Lato", bold=False),
                      metrics.load_face(LATO_BOLD, family="Lato", bold=True))
        from dsl_diagram.model import Span, Text

        text = Text("Ágg", "Ágg", Span("t", 1, 1, 1, 6))
        for size, base in ((15, 15), (16, 15)):
            from dsl_diagram._style import ModeColour, TextStyle

            block = metrics.measure_text(text, TextStyle("default", size, 400, ModeColour("none", "none")),
                                         fonts, role=TextRole.LABEL)
            self.assertEqual((block.baseline, block.line_height), (base, 20))



@unittest.skipUnless(LATO_REGULAR.is_file() and LATO_BOLD.is_file(), "Lato faces not provisioned")
class StyledAdvice(unittest.TestCase):
    """Advice measures labels in their own style and explains infeasible caps (G04 §4)."""

    def setup(self, extra: str, text: str, width: int):
        from dsl_diagram import layout

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "p.toml"
        path.write_text(PROJECT.replace("width = 900", f"width = {width}") + extra, encoding="utf-8")
        config = load_config(path)
        registry = _providers.load_registry(["elbow"], config)
        diagram = resolve(parse(text, "t.diagram"), config, registry)
        return layout, diagram, config, metrics.load_fonts(config), registry

    def test_thresholds_use_the_label_style(self):
        from dsl_diagram import _advice

        text = 'a = job "A"\nb = job "B"\na -> b "Announces every position change" call\n'
        _, diagram, config, fonts, _ = self.setup(STYLED, text, 900)
        message = diagram.messages[0]
        styled = _advice.thresholds(message, config, fonts, diagram.styles)
        plain = _advice.thresholds(message, config, fonts)
        self.assertNotEqual(styled, plain)
        block = metrics.measure_text(message.label, diagram.styles.messages[1].label, fonts,
                                     role=TextRole.LABEL, prefix="1. ", wrap=config.wrap_px)
        self.assertEqual(styled[0], max(block.line_widths) - 1)

    def test_narrowest_wrapping_note(self):
        text = ('zone "Pipeline" across {\n  a = job "Compile every platform"\n'
                '  b = job "Publish signed archives"\n}\na -> b "uploads the signed release" call\n')
        layout, diagram, config, fonts, registry = self.setup("", text, 300)
        with self.assertRaises(DiagramError) as caught:
            layout.layout(diagram, config, fonts, registry)
        (width,) = [d for d in caught.exception.diagnostics if d.code is Code.WIDTH]
        self.assertIn("With every label broken at each opportunity this arrangement still needs", width.fix)
        self.assertIn("(title,", width.fix)
        self.assertIn("titles and headings are not wrapped", width.fix)
        self.assertNotIn("minimum", width.fix)
        self.assertNotIn("optimal", width.fix)


if __name__ == "__main__":
    unittest.main()
