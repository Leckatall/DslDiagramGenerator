"""The diagram title: its statement and errors, its place above the finished
drawing (which only shifts), its own colour, description, font delivery and
contrast findings."""

from __future__ import annotations

import dataclasses
import pickle
import re
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

import dsl_diagram
from dsl_diagram import DiagramError, _bands, layout, metrics
from dsl_diagram._diagnostics import Code, Stage
from dsl_diagram._scene import (
    Anchor,
    DrawLine,
    DrawPolygon,
    DrawRect,
    DrawText,
    Rect,
    Scene,
    SceneEdge,
    SceneFrame,
    SceneNode,
    SceneTitle,
)
from dsl_diagram.language import load_config, parse
from dsl_diagram.svg import describe
from tests.test_style_geometry import BASE, FONTS
from tests.test_style_geometry import DIAGRAM as STYLED
from tests.test_turns import corpus

DIAGRAM = STYLED.replace(" @release", "")
PAIR = 'a = job "A"\nb = job "B"\na -> b "go"\n'
STARTER = Path(dsl_diagram.__file__).parent / "starter_data"
LONG = "Supercalifragilisticexpialidocious"
SVG = "{http://www.w3.org/2000/svg}"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.config = Path(self.tmp.name) / "diagram.toml"

    def draw(self, text: str, extra: str = "", base: str = BASE, **options):
        self.config.write_text(base + extra, encoding="utf-8")
        options.setdefault("alt", "Flow")
        return dsl_diagram.render(text, source="t.diagram", config=self.config, **options)

    def fails(self, text: str, extra: str = "", **options):
        with self.assertRaises(DiagramError) as caught:
            self.draw(text, extra, **options)
        return caught.exception.diagnostics

    def syntax(self, text: str, line: int, column: int, phrase: str, fix: str = ""):
        """The only parse error of ``text``, at ``line`` and ``column``."""
        with self.assertRaises(DiagramError) as caught:
            parse(text, "t.diagram")
        found, = caught.exception.diagnostics
        self.assertEqual((found.code, found.stage, found.span.line, found.span.column),
                         (Code.SYNTAX, Stage.PARSE, line, column), str(found))
        self.assertIn(phrase, found.message)
        self.assertTrue(found.fix)
        self.assertIn(fix, found.fix)
        return found


class StatementTest(Base):
    def test_title_statement(self):
        for text in ('title "How  it works"\n' + PAIR, PAIR + 'title "How  it works"\n'):
            document = parse(text, "t.diagram")
            self.assertEqual(document.title.text.display, "How it works")
            self.assertEqual(document.title.span.column, 1)
        self.assertIsNone(parse(PAIR, "t.diagram").title)

    def test_title_with_brace_opens_frame(self):
        for line in ('title "X" {', 'title "X" across @release {'):
            document = parse(f'{line}\na = job "A"\n}}\n', "t.diagram")
            self.assertIsNone(document.title)
            self.assertEqual(document.root.children[0].kind.value, "title")

    def test_title_as_element_id_and_message_end(self):
        result = self.draw('title "Heading"\ntitle = job "T"\nb = job "B"\ntitle -> b "go"\n'
                           "b under title\n")
        self.assertEqual([n.id for n in result.geometry.nodes], ["title", "b"])
        self.assertEqual(result.geometry.title.text, "Heading")
        alias = BASE.replace('job = "box"', 'job = "box"\ntitle = "frame"')
        framed = self.draw('title "X" {\na = job "A"\n}\n', base=alias).geometry
        self.assertEqual((framed.title, framed.frames[0].kind), (None, "title"))

    def test_second_title_cites_first(self):
        found = self.syntax('title "One"\n' + PAIR + ' title "Two"\n', 5, 2, "one title")
        self.assertEqual((found.related[0].span.line, found.related[0].span.column), (1, 1))

    def test_title_inside_frame(self):
        self.syntax('stage "S" {\n  a = job "A"\n  title "X"\n}\n', 3, 3,
                    "A title must be at root level.", "add {")
        # A misplaced title does not count as the first one.
        self.syntax('stage "S" {\n  a = job "A"\n  title "X"\n}\ntitle "Y"\n', 3, 3, "root level")

    def test_extra_string(self):
        self.syntax('title "One" "Two"\n' + PAIR, 1, 13, "one string")

    def test_style_on_title(self):
        self.syntax('title "One" @release\n' + PAIR, 1, 13, "no style", "[title]")

    def test_trailing_direction_without_brace(self):
        self.syntax('title "One" across\n' + PAIR, 1, 13, "end of a title", "{")

    def test_title_without_elements(self):
        self.syntax('\ntitle "Alone"\n', 2, 1, "no elements")
        codes = [d.code for d in self.fails('title "T"\na -> b "go"\n')]
        self.assertEqual(codes, [Code.UNKNOWN, Code.UNKNOWN])

    def test_blank_and_bare_title(self):
        self.syntax('title " "\n' + PAIR, 1, 7, "must not be blank")
        self.syntax("title\n" + PAIR, 1, 1, "Unrecognised statement", 'title "text"')

    def test_document_without_title_field_unpickles(self):
        old = parse(PAIR, "t.diagram")
        del old.__dict__["title"]
        self.assertIsNone(pickle.loads(pickle.dumps(old)).title)


class PlacementTest(Base):
    def test_title_is_centred_above_drawing(self):
        plain = self.draw(DIAGRAM).geometry
        titled = self.draw('title "Release"\n' + DIAGRAM).geometry
        title = titled.title
        self.assertEqual(titled.width, plain.width)
        self.assertEqual(titled.height, plain.height + title.rect.height + _bands.TITLE_GAP)
        line, = title.lines
        self.assertEqual((line.text, line.size_px, line.bold, line.anchor, line.x),
                         ("Release", 20, True, Anchor.MIDDLE, plain.width // 2))
        self.assertEqual(title.rect.y, 0)
        self.assertLessEqual(abs(2 * title.rect.x + title.rect.width - plain.width), 1)
        self.assertTrue(title.rect.top < line.y < title.rect.bottom)
        self.assertEqual(min(f.rect.top for f in titled.frames),
                         title.rect.bottom + _bands.TITLE_GAP
                         + min(f.rect.top for f in plain.frames))

    def test_wraps_to_drawing_width(self):
        plain = self.draw(PAIR).geometry
        titled = self.draw('title "How a very long release title wraps"\n' + PAIR).geometry
        self.assertEqual(titled.width, plain.width)
        lines = titled.title.lines
        self.assertGreater(len(lines), 1)
        self.assertEqual(" ".join(t.text for t in lines), "How a very long release title wraps")
        self.assertTrue(all(t.width <= plain.width for t in lines))
        steps = {b.y - a.y for a, b in zip(lines, lines[1:])}
        self.assertEqual(steps, {titled.title.rect.height // len(lines)})

    def test_long_word_widens_page_and_centres_drawing(self):
        plain = self.draw(PAIR).geometry
        titled = self.draw(f'title "Some of {LONG} here"\n' + PAIR).geometry
        widest = max(titled.title.lines, key=lambda t: t.width)
        self.assertEqual(widest.text, LONG)
        self.assertEqual(titled.width, widest.width)
        self.assertGreater(titled.width, plain.width)
        dx = (titled.width - plain.width) // 2
        self.assertEqual(titled.nodes[0].rect.x, plain.nodes[0].rect.x + dx)
        # The other lines still wrap to the drawing's own width.
        self.assertTrue(all(t.width <= plain.width for t in titled.title.lines if t is not widest))
        self.assertEqual({t.x for t in titled.title.lines}, {titled.width // 2})

    def test_word_past_limit_is_width_error_at_title(self):
        needs = self.draw(f'title "{LONG}"\n' + PAIR).geometry.width
        fits = BASE.replace("width = 900", f"width = {needs}")
        self.assertEqual(self.draw(f'title "{LONG}"\n' + PAIR, base=fits).geometry.width, needs)
        short = BASE.replace("width = 900", f"width = {needs - 40}")
        found, = self.fails(f'title "{LONG}"\n' + PAIR, "[title]\nsize = 20\n", base=short)
        self.assertEqual((found.code, found.stage, found.span.source, found.span.line,
                          found.span.column),
                         (Code.WIDTH, Stage.LAYOUT, "t.diagram", 1, 7))
        self.assertIn(f"requested width {needs - 40} is 40 px short", found.message)
        self.assertIn(LONG, found.message)
        self.assertIn(f"Increase the width to {needs}", found.fix)
        self.assertIn("[title]", found.fix)
        self.assertNotIn("wrap", str(found))
        self.assertEqual([(r.span.line, r.message) for r in found.related],
                         [(1, "width cap"),
                          (BASE.count("\n") + 2, "title size set here")])

    def test_width_error_names_host_option(self):
        found, = self.fails(f'title "{LONG}"\n' + PAIR, width=200)
        self.assertEqual(found.option, "width")
        self.assertIn("requested width 200 set by width is", found.message)
        self.assertEqual(found.related, ())

    def test_title_never_runs_search_or_advice(self):
        with mock.patch.object(layout, "advise", side_effect=AssertionError("advised")), \
                mock.patch.object(layout, "_layout_once", wraps=layout._layout_once) as once:
            self.fails(f'title "{LONG}"\n' + PAIR, width=200)
            self.assertEqual(once.call_count, 0)  # reported before any layout
            self.draw(f'title "{LONG}"\n' + PAIR)
            self.assertEqual(once.call_count, 1)

    def test_missing_glyph_points_at_character(self):
        found, = self.fails('title "A \u4e2d"\n' + PAIR, '[title]\nfont = "default"\n')
        self.assertEqual((found.code, found.span.line, found.span.column), (Code.GLYPH, 1, 10))
        self.assertIn((BASE.count("\n") + 2, "face chosen here"),
                      [(r.span.line, r.message) for r in found.related])


class AdviceTest(unittest.TestCase):
    """Width advice for a drawing that is too wide describes the finished
    page, title included."""

    def draw(self, title: str, **options):
        text = (STARTER / "starter.diagram").read_text(encoding="utf-8")
        return dsl_diagram.render(f'title "{title}"\n{text}', source="t.diagram", alt="Starter",
                                  config=STARTER / "diagram.toml", **options)

    def test_advised_size_includes_the_title(self):
        for title in ("Hello", "How a request travels to the server and back again"):
            with self.subTest(title), self.assertRaises(DiagramError) as caught:
                self.draw(title, width=360)
            found, = caught.exception.diagnostics
            wrap, width, height = map(int, re.search(
                r"With wrap_px = (\d+) .* fits at (\d+) x (\d+) px", found.fix).groups())
            scene = self.draw(title, width=360, wrap_px=wrap).geometry
            self.assertEqual((scene.width, scene.height), (width, height))

    def test_no_wrap_advice_when_the_title_cannot_fit(self):
        with self.assertRaises(DiagramError) as caught:
            self.draw("W" * 25, width=360)
        found, = caught.exception.diagnostics
        self.assertEqual((found.code, found.span.line, found.span.column), (Code.WIDTH, 1, 7))
        self.assertNotIn("wrap_px", str(found))
        width = int(re.search(r"Increase the width to (\d+)", found.fix).group(1))
        self.assertEqual(self.draw("W" * 25, width=width).geometry.width, width)


def ink(face, text: str, size: int) -> tuple[float, float]:
    """How far the glyphs of ``text`` reach left and right of its start, each
    where its advance puts it."""
    at, left, right = 0, 0, 0
    for glyph in (face.glyphs[ord(c)] for c in text):
        left, right = min(left, at + glyph.x_min), max(right, at + glyph.x_max)
        at += glyph.advance
    return -left * size / face.units_per_em, max(right, at) * size / face.units_per_em


INNER = "[k\u0251\u02de]"
"""Its second to last glyph reaches past the end of the text."""


class InkTest(Base):
    def test_page_contains_all_title_ink(self):
        """Glyphs that reach outside their advance, such as Lato's ``j``, stay
        on the page and inside the title's rectangle."""
        moved, wide = 0, BASE.replace("width = 900", "width = 2000")
        for size in (8, 21, 40, 72):
            extra = f"[title]\nsize = {size}\n"
            for words in ("jobs", "j", "f", "jobs in jeopardy", "Wolf jaw", "jjjjjjjjjj ffff", LONG, INNER):
                scene = self.draw(f'title "{words}"\na = job "A"\n', extra, base=wide).geometry
                face = metrics.load_fonts(load_config(self.config)).face("default", 700)
                for line in scene.title.lines:
                    half = sum(face.glyphs[ord(c)].advance for c in line.text) * size / face.units_per_em / 2
                    before, after = ink(face, line.text, size)
                    left, right = line.x - half - before, line.x - half + after
                    with self.subTest(size=size, line=line.text):
                        self.assertGreaterEqual(left, 0)
                        self.assertLessEqual(right, scene.width)
                        self.assertGreaterEqual(left, scene.title.rect.left)
                        self.assertLessEqual(right, scene.title.rect.right)
                        self.assertLessEqual(abs(line.x - scene.width // 2), size // 8 + 1)
                    moved += line.x != scene.width // 2
        self.assertTrue(moved)

    def test_line_that_just_fits_is_not_wrapped(self):
        """48 px each side of the anchor, on a 96 px drawing."""
        scene = dsl_diagram.render('title "data check"\na = component "A"\n', alt="A",
                                   config=STARTER / "diagram.toml").geometry
        self.assertEqual((scene.width, scene.title.rect.width), (96, 96))
        self.assertEqual([t.text for t in scene.title.lines], ["data check"])

    def test_title_at_every_width_near_its_own(self):
        """Rounding never needs a pixel the limit does not have."""
        text = 'title "jobs for a jolly wolf"\na = job "A long name here"\n'
        for size in range(8, 73, 3):
            extra = f"[title]\nsize = {size}\n"
            scene = self.draw(text, extra).geometry
            fits = BASE.replace("width = 900", f"width = {scene.width}")
            with self.subTest(size):
                self.assertEqual(self.draw(text, extra, base=fits).geometry, scene)


def bare(text: str) -> str:
    """``text`` with the lines of its title and key, if any, left blank."""
    document, lines = parse(text, "t.diagram"), text.split("\n")
    if document.title is not None:
        lines[document.title.span.line - 1] = ""
    if document.key is not None:
        for number in range(document.key.span.line, document.key.close_span.line + 1):
            lines[number - 1] = ""
    return "\n".join(lines)


def shifted(p, dx, dy):
    return tuple((x + dx, y + dy) for x, y in p)


class UnchangedGeometryTest(Base):
    def test_routes_only_shift(self):
        """Every renderable example, with and without a title."""
        own = Path(self.tmp.name) / "own.diagram"  # examples may have a title or key already
        own.write_text('title "Its own"\n' + PAIR + 'key {\n  job "Service"\n}\n',
                       encoding="utf-8")
        self.config.write_text(BASE, encoding="utf-8")
        found = [*corpus(), (own, self.config)]
        self.assertGreater(len(found), 20)
        hollow = turns = 0
        for path, config in found:
            with self.subTest(path.name):
                text = bare(path.read_text(encoding="utf-8")).rstrip("\n") + "\n"
                plain, titled = (
                    dsl_diagram.render(body, source=str(path), config=config,
                                       providers=["elbow"], alt="T").geometry
                    for body in (text, text + 'title "A title of several words"\n'))
                self.assertIsNone(plain.title)
                self.assertIsNone(plain.key)
                dx = (titled.width - plain.width) // 2
                dy = titled.title.rect.height + _bands.TITLE_GAP
                self.assertEqual(titled.height, plain.height + dy)
                for a, b in zip(plain.edges, titled.edges, strict=True):
                    self.assertEqual(b.points, shifted(a.points, dx, dy))
                    self.assertEqual(b.shaft, shifted(a.shaft, dx, dy))
                    self.assertEqual(b.head, a.head and shifted(a.head, dx, dy))
                    self.assertEqual(b.radii, a.radii)
                    self.assertEqual(b.label_rect, a.label_rect.translate(dx, dy))
                    self.assertEqual([(t.x, t.y, t.text) for t in b.label],
                                     [(t.x + dx, t.y + dy, t.text) for t in a.label])
                    turns += any(a.radii)
                    if a.head_inner is not None:
                        hollow += 1
                        for (x, y), (u, v) in zip(a.head_inner, b.head_inner):
                            self.assertAlmostEqual(u, x + dx)
                            self.assertAlmostEqual(v, y + dy)
                for a, b in zip((*plain.frames, *plain.nodes), (*titled.frames, *titled.nodes),
                                strict=True):
                    self.assertEqual(b.rect, a.rect.translate(dx, dy))
                self.assertEqual(titled.looks[:-1], plain.looks)
                # Moving back gives the plain drawing, field by field.
                back = dataclasses.replace(
                    _bands.shift(titled, -dx, -dy), width=plain.width, height=plain.height,
                    looks=plain.looks, title=None)
                self.assertEqual(back.geometry_key(), plain.geometry_key())
        self.assertTrue(hollow and turns, (hollow, turns))

    def test_shift_moves_every_command_type(self):
        commands = (DrawRect(Rect(0, 0, 9, 9)), DrawLine(((0, 0), (5, 0))),
                    DrawPolygon(((0, 0), (4, 0), (0, 4))), DrawText(1, 2, "t", 3, 15))
        moved = (DrawRect(Rect(3, 7, 9, 9)), DrawLine(((3, 7), (8, 7))),
                 DrawPolygon(((3, 7), (7, 7), (3, 11))), DrawText(4, 9, "t", 3, 15))
        box, there = Rect(0, 0, 9, 9), Rect(3, 7, 9, 9)

        def scene(cmds, rect, points, head, inner):
            return Scene(20, 30, (SceneFrame((0,), rect, cmds),),
                         (SceneNode("a", None, "box", rect, cmds),),
                         (SceneEdge(1, "a", "b", points, points, head, cmds[3:], rect,
                                    head_inner=inner, radii=()),),
                         title=SceneTitle("t", rect, cmds[3:]))

        before = scene(commands, box, ((0, 0), (0, 9)), ((0, 9), (-2, 5), (2, 5)),
                       ((0.0, 8.25), (-1.0, 6.0), (1.0, 6.0)))
        after = scene(moved, there, ((3, 7), (3, 16)), ((3, 16), (1, 12), (5, 12)),
                      ((3.0, 15.25), (2.0, 13.0), (4.0, 13.0)))
        self.assertEqual(_bands.shift(before, 3, 7), after)

    def test_make_room_below(self):
        plain = self.draw(PAIR).geometry
        room = _bands.make_room(plain, plain.width + 10, below=40)
        self.assertEqual((room.width, room.height), (plain.width + 10, plain.height + 40))
        self.assertEqual(room.nodes[0].rect, plain.nodes[0].rect.translate(5, 0))
        self.assertIs(_bands.make_room(plain, plain.width), plain)

    def test_geometry_key_without_title_is_unchanged(self):
        self.assertEqual(len(self.draw(PAIR).geometry.geometry_key()), 5)

    def test_geometry_key_sees_title(self):
        text = 'title "Release"\n' + PAIR
        one = self.draw(text).geometry
        self.assertEqual(one.geometry_key(),
                         self.draw(text, '[title]\ncolour = "line"\n').geometry.geometry_key())
        self.assertNotEqual(one.geometry_key(),
                            self.draw('title "Relaxes"\n' + PAIR).geometry.geometry_key())
        hash(one.geometry_key())


RED = '[role_styles.container]\nheading_colour = "#cc0000"\n'


class OutputTest(Base):
    def title_lines(self, svg: str) -> list[ET.Element]:
        return [e for e in ET.fromstring(svg) if e.tag == f"{SVG}text"
                and "diagram-title" in e.get("class").split()]

    def test_title_uses_own_colour_not_first_look(self):
        plain = self.draw(DIAGRAM, RED).svg
        for extra, day, night in (("", "#1b2430", "#e8edf4"),
                                  ('[title]\ncolour = "#224466"\n[title.dark]\ncolour = "#99bbdd"\n',
                                   "#224466", "#99bbdd")):
            for mode, colour in (("light", day), ("dark", night)):
                svg = self.draw('title "Release"\n' + DIAGRAM, RED + extra, mode=mode).svg
                line, = self.title_lines(svg)
                slot = re.search(r"\bk\d+\b", line.get("class")).group()
                ink = re.search(rf"#dsl-diagram \.{slot}\{{[^}}]*--ink:var\(--(c\d+)\)", svg).group(1)
                self.assertIn(f"--{ink}:{colour}", svg)
                self.assertIn("fill-ink", line.get("class"))
                self.assertNotIn(f".{slot}{{", plain)

    def test_title_is_painted_first_one_text_per_line(self):
        """Lines are separate elements holding only their own text: a space
        between tspans would count as part of a line and push it off centre."""
        result = self.draw('title "How a very long release title wraps"\n' + PAIR)
        lines = self.title_lines(result.svg)
        self.assertGreater(len(lines), 1)
        shapes = [e for e in ET.fromstring(result.svg)
                  if e.tag in (f"{SVG}text", f"{SVG}rect", f"{SVG}g")]
        self.assertEqual([e.attrib for e in shapes[1:1 + len(lines)]],  # after the background
                         [e.attrib for e in lines])
        self.assertEqual([(e.text, len(e), int(e.get("x")), int(e.get("y"))) for e in lines],
                         [(t.text, 0, t.x, t.y) for t in result.geometry.title.lines])
        self.assertEqual({(e.get("font-size"), e.get("font-weight"), e.get("text-anchor"))
                          for e in lines}, {("20", "700", "middle")})

    def test_title_leads_description(self):
        self.assertEqual(describe(self.draw('title "Release"\n' + PAIR).geometry),
                         "Release. 1. A to B: go.")
        self.assertEqual(describe(self.draw('title "Ready?"\n' + PAIR).geometry),
                         "Ready? 1. A to B: go.")

    def test_description_without_relationships(self):
        svg = self.draw('title "Release"\na = job "A"\n').svg
        self.assertIn('<desc id="dsl-diagram-desc">Release.</desc>', svg)
        self.assertIn('aria-describedby="dsl-diagram-desc"', svg)
        self.assertNotIn("<desc", self.draw('a = job "A"\n').svg)

    def test_alt_stays_accessible_name(self):
        svg = self.draw('title "Release"\n' + PAIR, alt="A to B").svg
        self.assertIn('<title id="dsl-diagram-title">A to B</title>', svg)
        codes = [d.code for d in self.fails('title "Release"\n' + PAIR, alt=None)]
        self.assertEqual(codes, [Code.ALT])

    def test_title_font_is_delivered(self):
        # The same files under a second key: every other text uses it.
        extra = (f'[fonts.body]\nfamily = "Lato"\nregular = "{FONTS}/Lato-Regular.ttf"\n'
                 f'bold = "{FONTS}/Lato-Bold.ttf"\n[title]\nfont = "body"\n')
        result = self.draw('title "Release"\n' + PAIR, extra)
        look = result.geometry.looks[result.geometry.title.look]
        self.assertEqual(look.texts[0][1].font, "body")
        from dsl_diagram._font_delivery import used_font_keys
        self.assertEqual(used_font_keys(result.geometry.looks), {"default", "body"})
        self.assertEqual(used_font_keys(self.draw(PAIR, extra).geometry.looks), {"default"})
        slot = result.geometry.title.look
        self.assertIn(f"#dsl-diagram .k{slot}.r-title{{font-family:", result.svg)

    def test_forced_colours(self):
        svg = self.draw('title "Release"\n' + PAIR, '[title]\ncolour = "#224466"\n').svg
        ink = re.search(r"--(c\d+):#224466", svg).group(1)
        forced = re.search(r"@media \(forced-colors:active\)\{(.*?)\}\}", svg).group(1)
        self.assertRegex(forced, rf"--{ink}:CanvasText(;|$)")

    def test_title_text_is_escaped(self):
        svg = self.draw('title "A <b> & \\"c\\""\n' + PAIR).svg
        self.assertEqual(" ".join(s.text for s in self.title_lines(svg)), 'A <b> & "c"')


class ContrastTest(Base):
    def findings(self, extra: str, base: str = BASE):
        return [d for d in self.draw('title "Release"\n' + PAIR, extra, base=base).diagnostics
                if "title" in d.message.lower()]

    def test_contrast_points_at_title_colour(self):
        light, dark = self.findings('[title]\ncolour = "#808080"\nsize = 12\n[title.dark]\n'
                                    'colour = "#222222"\n')
        line = BASE.count("\n")
        self.assertEqual((light.code, light.span.line, light.span.column),
                         (Code.CONFIG, line + 2, 11))
        self.assertRegex(light.message, r"^Diagram title contrast is 3\.\d\d:1 against the "
                                        r"canvas surface in light mode; it needs 4\.5:1\.$")
        self.assertEqual((dark.span.line, dark.span.column), (line + 5, 11))
        self.assertIn("in dark mode", dark.message)

    def test_large_bold_title_needs_three(self):
        self.assertEqual(self.findings('[title]\ncolour = "#808080"\n'), [])

    def test_default_colour_contrast_points_at_title(self):
        pale = BASE.replace('ink = "#1b2430"', 'ink = "#e0e0e0"')
        found, = [d for d in self.findings("", pale) if d.message.startswith("Diagram title")]
        self.assertEqual((found.span.source, found.span.line, found.span.column),
                         ("t.diagram", 1, 7))
        self.assertIn("[title]", found.fix)

    def test_each_mode_points_at_its_own_colour(self):
        """A mode left at the default never cites the other mode's setting."""
        line = BASE.count("\n")
        for mode, other, old, ink, weak in (  # on white and on #11151b
                ("light", "dark", 'ink = "#1b2430"', "#eeeeee", "#222222"),
                ("dark", "light", 'ink = "#e8edf4"', "#222222", "#eeeeee")):
            pale = BASE.replace(old, f'ink = "{ink}"')
            for colour, others in (("#808080", 0), (weak, 1)):
                found = [d for d in self.findings(f'[title.{other}]\ncolour = "{colour}"\n', pale)
                         if d.message.startswith("Diagram title")]
                with self.subTest(mode=mode, colour=colour):
                    mine, = [d for d in found if f"in {mode} mode" in d.message]
                    self.assertEqual((mine.span.source, mine.span.line), ("t.diagram", 1))
                    theirs = [d for d in found if f"in {other} mode" in d.message]
                    self.assertEqual([d.span.line for d in theirs], [line + 2] * others)

    def test_node_and_title_findings_both_reported(self):
        pale = BASE.replace('ink = "#1b2430"', 'ink = "#e0e0e0"')
        starts = [d.message.split(" contrast")[0] for d in self.findings("", pale)]
        self.assertCountEqual(starts, ["Diagram title", "Title text"])

    def test_title_look_in_custom_surface(self):
        found = self.findings('[title]\ncolour = "#ffffff"\n[canvas]\nsurface = "#000000"\n')
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
