"""C1 theme schema (G01): accepted values and one case per diagnostic row,
with exact code, line and column."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from dsl_diagram.language import load_config, parse, resolve
from dsl_diagram.model import Code, DiagramError, Role, Stage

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
gate = "acme.gate"
call = "solid"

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
BASE_LINES = BASE.count("\n")


class _Fake:
    def __init__(self, role: Role, capabilities=frozenset({"content", "styles"})):
        self.role = role
        self.capabilities = capabilities


REGISTRY = {
    "box": _Fake(Role.NODE),
    "frame": _Fake(Role.CONTAINER, frozenset({"styles"})),
    "solid": _Fake(Role.MESSAGE),
    "acme.gate": _Fake(Role.NODE, frozenset()),
}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def load(self, extra: str, top: str = ""):
        path = Path(self.tmp.name) / "p.toml"
        path.write_text(top + BASE + extra, encoding="utf-8")
        return load_config(path)

    def config_error(self, extra: str, line: int, column: int, phrase: str,
                     top: str = ""):
        """Assert the first diagnostic; ``line`` counts within ``extra``, or
        within ``top`` (top-level keys, before the tables) when given."""
        with self.assertRaises(DiagramError) as caught:
            self.load(extra, top)
        d = caught.exception.diagnostics[0]
        self.assertEqual((d.code, d.stage), (Code.CONFIG, Stage.CONFIG), d.message)
        self.assertEqual((d.span.line, d.span.column),
                         (line if top else BASE_LINES + line, column), d.message)
        self.assertIn(phrase, d.message)
        return d

    def resolve(self, extra: str, text: str):
        config = self.load(extra)
        return resolve(parse(text, "t.diagram"), config, REGISTRY)

    def resolve_error(self, extra: str, text: str, code: Code):
        with self.assertRaises(DiagramError) as caught:
            self.resolve(extra, text)
        return caught.exception.diagnostics[0]


class Accepted(Base):
    def test_old_project_loads_unchanged(self):
        config = self.load("")
        self.assertEqual(config.theme.styles, {})
        self.assertIsNone(config.theme.canvas)

    def test_value_forms(self):
        config = self.load('[styles.s]\nfill = "#AABBCC80"\nstroke = "none"\n'
                           'header_fill = "ink"\nlabel_backing = "canvas"\n'
                           'dash = "solid"\nstroke_width = 0\n'
                           '[styles.t]\ndash = [6, 3]\nhead_style = "hollow"\n'
                           'title_weight = 400\n')
        s = config.theme.styles["s"].own.values
        self.assertEqual(s["fill"], "#AABBCC80")  # case kept
        self.assertEqual((s["stroke"], s["header_fill"], s["label_backing"]),
                         ("none", "ink", "canvas"))
        self.assertEqual((s["dash"], s["stroke_width"]), ((), 0))
        self.assertEqual(config.theme.styles["t"].own.values["dash"], (6, 3))

    def test_top_level_choices_and_fonts(self):
        config = self.load('[fonts.serif]\nfamily = "Serif"\nregular = "s.ttf"\n'
                           'bold = "sb.ttf"\nlicense = "s.txt"\n'
                           '[fonts.alias]\nfamily = "lato"\nregular = "Lato-Regular.ttf"\n'
                           'bold = "Lato-Bold.ttf"\n'
                           '[role_styles.node]\ntitle_font = "serif"\n',
                           top='mode = "dark"\nfont_delivery = "embed"\n'
                               'contrast_check = "off"\nfont_license = "OFL.txt"\n')
        base = config.path.parent
        self.assertEqual((config.mode.value, config.font_delivery.value,
                          config.contrast_check.value), ("dark", "embed", "off"))
        self.assertEqual(list(config.fonts), ["default", "serif", "alias"])
        self.assertEqual(config.fonts["default"].license, base / "OFL.txt")
        self.assertEqual(config.files, (config.path, base / "Lato-Regular.ttf",
                                        base / "Lato-Bold.ttf", base / "OFL.txt",
                                        base / "s.ttf", base / "sb.ttf", base / "s.txt"))

    def test_transparent_canvas_with_surface(self):
        config = self.load('[canvas]\nbackground = "none"\nsurface = "#fafafa"\n'
                           '[canvas.dark]\nsurface = "paper"\n')
        self.assertEqual(config.theme.canvas.dark["surface"], "paper")

    def test_title_table(self):
        self.assertIsNone(self.load("").theme.title)
        config = self.load('[title]\nsize = 24\ncolour = "line"\nfont = "default"\n'
                           '[title.light]\ncolour = "canvas"\n[title.dark]\ncolour = "#AABBCC80"\n')
        title = config.theme.title
        self.assertEqual(title.values, {"size": 24, "colour": "line", "font": "default"})
        self.assertEqual((title.light, title.dark), ({"colour": "canvas"}, {"colour": "#AABBCC80"}))
        for size in (8, 72):
            self.assertEqual(self.load(f"[title]\nsize = {size}\n").theme.title.values, {"size": size})

    def test_descendants_on_named_and_container_kind(self):
        config = self.load('[kind_styles.area.descendants.node]\nfill = "#ffffff"\n'
                           '[styles.g.descendants]\nstroke = "line"\n')
        self.assertIn(Role.NODE, config.theme.kinds["area"].by_role)
        self.assertEqual(config.theme.styles["g"].descendants.values["stroke"], "line")


class Rejected(Base):
    def test_unknown_key_suggests(self):
        d = self.config_error('[styles.highlight]\ntitle_color = "#000000"\n', 2, 1,
                              "did you mean 'title_colour'?")
        self.assertIn("[styles.highlight]", d.message)

    def test_malformed_values(self):
        rows = [
            ('stroke_width = 12', 16,
             "must be an integer 1-8 for messages and 0-8 for shapes, got 12."),
            ('fill = "#12345"', 9, "#RRGGBB, #RRGGBBAA"),
            ('fill = "red"', 9, "#RRGGBB"),
            ('dash = [0, 3]', 8, "list of 2-8 integers 1-64"),
            ('dash = [4]', 8, "list of 2-8 integers 1-64"),
            ('head_size = 9', 13, "even integer 6-24"),
            ('head_size = 26', 13, "even integer 6-24"),
            ('radius = 33', 10, "integer 0-32"),
            ('turn_radius = 33', 15, "integer 0-32"),
            ('turn_radius = -1', 15, "integer 0-32"),
            ('turn_radius = "6"', 16, "integer 0-32"),
            ('title_weight = 500', 16, "400 or 700"),
            ('head_style = "open"', 15, '"filled" or "hollow"'),
            ('content_wrap_px = 20', 19, "integer 40-1000"),
            ('label_size = true', 14, "integer 8-72"),
        ]
        for line, column, phrase in rows:
            with self.subTest(line):
                self.config_error(f"[styles.x]\n{line}\n", 2, column, phrase)

    def test_role_bounds(self):
        self.config_error('[role_styles.message]\nstroke_width = 0\n', 2, 16,
                          "integer 1-8")
        self.load('[role_styles.node]\nstroke_width = 0\n')

    def test_mode_tables(self):
        d = self.config_error('[styles.x.dark]\nradius = 2\n', 2, 1, "changes geometry")
        self.assertIn("move it to [styles.x]", d.message)
        d = self.config_error('[styles.x.dark]\nturn_radius = 2\n', 2, 1, "changes geometry")
        self.assertIn("move it to [styles.x]", d.message)
        self.config_error('[styles.x.light]\ndash = "solid"\n', 2, 1, "cannot differ by mode")
        self.config_error('[styles.x.light]\nhead_style = "hollow"\n', 2, 1,
                          "cannot differ by mode")

    def test_descendants_misplaced(self):
        self.config_error('[role_styles.container.descendants]\nfill = "ink"\n', 1, 2,
                          "have no descendants")
        self.config_error('[styles.x.descendants.message.descendants]\nfill = "ink"\n', 1, 2,
                          "have no descendants")

    def test_key_not_applicable_to_role(self):
        self.config_error('[role_styles.node]\nhead_size = 10\n', 2, 1,
                          "'head_size' does not apply to nodes")
        self.config_error('[role_styles.node]\nturn_radius = 4\n', 2, 1,
                          "'turn_radius' does not apply to nodes")
        self.config_error('[styles.x.descendants.container]\ncontent_wrap_px = 100\n',
                          2, 1, "does not apply to containers")

    def test_unknown_role(self):
        self.config_error('[role_styles.edge]\nstroke = "ink"\n', 1, 2, "Unknown role 'edge'")

    def test_kind_styles_needs_alias(self):
        d = self.config_error('[kind_styles.box]\nfill = "ink"\n', 1, 2,
                              "'box' is not a kind alias")
        self.assertIn("[kinds]", d.message)

    def test_bad_style_name(self):
        self.config_error('[styles.via]\nfill = "ink"\n', 1, 2, "not a valid DSL ID")

    def test_duplicate_table(self):
        d = self.config_error('[styles.x]\nfill = "ink"\n[styles.x]\nstroke = "ink"\n', 3, 1,
                              "Duplicate key 'styles.x'")
        self.assertEqual(d.related[0].span.line, BASE_LINES + 1)

    def test_fonts(self):
        self.config_error('[role_styles.node]\ntitle_font = "serif"\n', 2, 15,
                          "Font 'serif' is not registered; add [fonts.serif] or use 'default'.")
        self.config_error('[fonts.default]\nfamily = "X"\nregular = "a"\nbold = "b"\n', 1, 2,
                          "reserved")
        d = self.config_error('[fonts.copy]\nfamily = "LATO"\nregular = "other.ttf"\n'
                              'bold = "Lato-Bold.ttf"\n', 2, 11,
                              "Family 'LATO' is already registered with other files")
        self.assertEqual(d.related[0].span.line, 3)
        self.config_error('[fonts.serif]\nfamily = "Serif"\nregular = "s.ttf"\n', 1, 2,
                          "lacks 'bold'")
        self.config_error('[fonts.serif]\nfamily = "S\\u0007"\nregular = "s.ttf"\n'
                          'bold = "b.ttf"\n', 2, 11, "control character")
        self.config_error('[fonts.serif]\nfamily = "S"\nregular = "s.ttf"\nbold = "b.ttf"\n'
                          'license = ""\n', 5, 12, "nonblank")
        self.config_error('[fonts.serif]\nfamily = "S"\nregular = "s.ttf"\nbold = "b.ttf"\n'
                          'url = "x"\n', 5, 1, "Unknown font key 'url'")

    def test_top_level_choices(self):
        self.config_error("", 1, 9, "'mode' must be one of", top='mode = "sepia"\n')
        self.config_error("", 1, 18, "'font_delivery' must be",
                          top='font_delivery = "inline"\n')
        self.config_error("", 1, 19, "'contrast_check' must be",
                          top='contrast_check = "strict"\n')
        self.config_error("", 1, 17, "nonblank", top='font_license = ""\n')

    def test_canvas(self):
        self.config_error('[canvas]\nbackground = "#ffffff00"\n', 2, 15,
                          "transparent canvas background needs a surface")
        self.config_error('[canvas.dark]\nbackground = "none"\n', 2, 15,
                          "needs a surface")
        self.config_error('[canvas]\nsurface = "none"\n', 2, 12, "must be an opaque colour")
        self.config_error('[canvas]\nbackground = "canvas"\n', 2, 15, "palette token")
        self.config_error('[canvas]\nforeground = "ink"\n', 2, 1, "Unknown canvas key")


    def test_title(self):
        rows = [
            ('[title]\ncolor = "ink"\n', 2, 1, "Unknown title key 'color'; did you mean 'colour'?"),
            ('[title]\nweight = 700\n', 2, 1, "Unknown title key 'weight'"),
            ('[title.dark]\nfill = "ink"\n', 2, 1, "Unknown title key 'fill'"),
            ("[title]\nsize = 7\n", 2, 8, "integer 8-72, got 7"),
            ("[title]\nsize = 73\n", 2, 8, "integer 8-72, got 73"),
            ("[title]\nsize = true\n", 2, 8, "integer 8-72"),
            ("[title]\nsize = 20.0\n", 2, 8, "integer 8-72"),
            ('[title]\ncolour = "red"\n', 2, 11, "#RRGGBB"),
            ('[title.light]\ncolour = "#12345"\n', 2, 11, "#RRGGBB"),
            ('[title]\nfont = "serif"\n', 2, 9, "Font 'serif' is not registered"),
            ("[title]\nfont = 3\n", 2, 8, "registered font key"),
            ("[title.dark]\nsize = 20\n", 2, 1, "cannot differ by mode; move it to [title]"),
            ('[title.light]\nfont = "default"\n', 2, 1, "cannot differ by mode"),
            ("[title]\ndark = 3\n", 2, 1, "'title.dark' must be a table"),
        ]
        for extra, line, column, phrase in rows:
            with self.subTest(extra):
                self.assertTrue(self.config_error(extra, line, column, phrase).fix)
        self.config_error("", 1, 1, "'title' must be a table", top='title = "Release"\n')
        d = self.config_error("[title]\nsize = 7\n", 2, 8, "'title.size'")
        self.assertNotIn("title_size", d.fix)


class ControlCharacters(Base):
    """Control characters in font names and paths are CONFIG at the value,
    never an unhandled ValueError (NUL breaks Path.resolve)."""

    def replaced(self, key: str, value: str) -> str:
        line = next(row for row in BASE.splitlines() if row.startswith(f"{key} = "))
        return BASE.replace(line, f"{key} = {value}")

    def assert_top_level(self, key: str, line: int):
        path = Path(self.tmp.name) / "p.toml"
        path.write_text(self.replaced(key, '"abc\\u0000ttf"'), encoding="utf-8")
        with self.assertRaises(DiagramError) as caught:
            load_config(path)
        d, = caught.exception.diagnostics
        self.assertEqual((d.code, d.span.line, d.span.column), (Code.CONFIG, line,
                                                                len(key) + 5))
        self.assertIn(f"'{key}' contains control character U+0000", d.message)
        return path

    def test_top_level_font_paths(self):
        for key, line in (("font", 3), ("regular", 4), ("bold", 5)):
            with self.subTest(key):
                self.assert_top_level(key, line)

    def test_render_reports_config(self):
        from dsl_diagram import render

        path = self.assert_top_level("regular", 4)
        with self.assertRaises(DiagramError) as caught:
            render('a = docs "A"\n', config=path, alt="A diagram")
        self.assertEqual([d.code for d in caught.exception.diagnostics], [Code.CONFIG])

    def test_font_license(self):
        self.config_error("", 1, 17, "'font_license' contains control character U+001F",
                          top='font_license = "OFL\\u001f.txt"\n')

    def test_font_tables(self):
        entry = {"family": '"S"', "regular": '"s.ttf"', "bold": '"b.ttf"',
                 "license": '"l.txt"'}
        for key in entry:
            with self.subTest(key):
                rows = dict(entry, **{key: '"x\\u0000y"'})
                extra = "[fonts.serif]\n" + "".join(f"{k} = {v}\n" for k, v in rows.items())
                line = list(entry).index(key) + 2
                self.config_error(extra, line, len(key) + 5,
                                  f"'fonts.serif.{key}' contains control character U+0000")

    def test_tab_in_family_rejected_escaped_quotes_kept(self):
        self.config_error('[fonts.serif]\nfamily = "A\\tB"\nregular = "s.ttf"\n'
                          'bold = "b.ttf"\n', 2, 11, "U+0009")
        config = self.load('[fonts.q]\nfamily = "Say \\"Hi\\" \\\\ Sans"\n'
                           'regular = "q.ttf"\nbold = "qb.ttf"\n')
        self.assertEqual(config.fonts["q"].family, 'Say "Hi" \\ Sans')


class RegistryChecks(Base):
    TEXT = 'area "A" @g {\n  a = docs "A"\n}\nb = api "B"\na -> b "go"\n'

    def test_kind_key_not_applicable(self):
        d = self.resolve_error('[kind_styles.docs]\nhead_size = 10\n', self.TEXT, Code.CONFIG)
        self.assertEqual((d.code, d.span.line, d.span.column), (Code.CONFIG, BASE_LINES + 2, 1))
        self.assertEqual(d.message, "'head_size' does not apply to node kind 'docs'.")
        d = self.resolve_error('[kind_styles.docs]\nturn_radius = 4\n', self.TEXT, Code.CONFIG)
        self.assertEqual(d.message, "'turn_radius' does not apply to node kind 'docs'.")

    def test_leaf_kind_descendants(self):
        d = self.resolve_error('[kind_styles.docs.descendants]\nfill = "ink"\n', self.TEXT,
                               Code.CONFIG)
        self.assertEqual((d.code, d.span.line), (Code.CONFIG, BASE_LINES + 1))
        self.assertIn("docs is a node kind and has no contents", d.message)

    def test_message_kind_zero_width(self):
        d = self.resolve_error('[kind_styles.call]\nstroke_width = 0\n', 'a = docs "A"\n',
                               Code.CONFIG)
        self.assertEqual((d.code, d.span.column), (Code.CONFIG, 16))

    def test_theme_errors_reported_alone(self):
        with self.assertRaises(DiagramError) as caught:
            self.resolve('[kind_styles.docs]\nhead = "ink"\n', 'a = nope "A"\n')
        self.assertEqual([d.code for d in caught.exception.diagnostics], [Code.CONFIG])

    def test_unknown_style(self):
        d = self.resolve_error('[styles.highlight]\nfill = "ink"\n',
                               'a = docs "A" @hilight\n', Code.UNKNOWN)
        self.assertEqual((d.code, d.stage, d.span.column, d.span.end_column),
                         (Code.UNKNOWN, Stage.RESOLVE, 14, 22))
        self.assertIn("did you mean 'highlight'?", d.message.lower())

    def test_style_sets_nothing_for_role(self):
        extra = '[styles.g]\nheading_colour = "ink"\n[styles.g.descendants]\nfill = "ink"\n'
        d = self.resolve_error(extra, 'a = docs "A"\nb = docs "B"\na -> b "go" @g\n',
                               Code.KIND)
        self.assertEqual((d.code, d.span.line), (Code.KIND, 3))
        self.assertIn("applies to a message", d.message)
        self.assertEqual(d.related[0].span.line, BASE_LINES + 1)
        d = self.resolve_error(extra, 'a = docs "A" @g\n', Code.KIND)
        self.assertEqual(d.code, Code.KIND)
        # A container takes a style that only has descendants.
        self.resolve('[styles.d.descendants]\nfill = "ink"\n', 'area "A" @d {\n a = docs "A"\n}\n')

    def test_zero_width_reaches_message(self):
        d = self.resolve_error('[styles.g.descendants]\nstroke_width = 0\n',
                               'area "A" @g {\n  a = docs "A"\n  b = docs "B"\n}\n'
                               'a -> b "go"\n', Code.CONFIG)
        self.assertEqual((d.code, d.span.line, d.span.column), (Code.CONFIG, BASE_LINES + 2, 16))
        self.assertEqual(d.related[0].span.line, 5)

    def test_geometric_key_needs_styles_capability(self):
        d = self.resolve_error('[kind_styles.gate]\nradius = 2\n', 'g = gate "G"\n',
                               Code.CONFIG)
        self.assertEqual((d.code, d.span.line, d.span.column), (Code.CONFIG, BASE_LINES + 2, 10))
        self.assertIn("provider 'acme.gate'", d.message)
        # Colours always apply; a fallback never triggers the check.
        self.resolve('[kind_styles.gate]\nfill = "ink"\n', 'g = gate "G"\n')


if __name__ == "__main__":
    unittest.main()
