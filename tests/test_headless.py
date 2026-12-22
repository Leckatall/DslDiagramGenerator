"""``-`` and ``--``: relationships without an arrowhead. They keep the route,
label and room of ``->`` and ``-->``; only the shaft runs on to the box."""

from __future__ import annotations

import dataclasses
import math
import pickle
import re
import unittest
import xml.etree.ElementTree as ET

import dsl_diagram
from dsl_diagram import _bands, _key, _strokes
from dsl_diagram._diagnostics import Code
from dsl_diagram._strokes import reach
from dsl_diagram._style import DASHED
from dsl_diagram.language import parse
from dsl_diagram.svg import describe
from tests.test_key import BASE, key
from tests.test_key import Base as KeyBase
from tests.test_title import PAIR, SVG, shifted
from tests.test_turns import corpus

AB = 'a = job "A"\nb = job "B"\n'


def with_heads(text: str, head: str) -> str:
    """``text`` with ``head``, a ``>`` or nothing, on every relationship."""
    lines = text.split("\n")
    for message in parse(text, "t.diagram").messages:
        at = message.span.line - 1
        lines[at] = re.sub(r"^(\s*\w+\s*--?)>?", rf"\1{head}", lines[at])
    return "\n".join(lines)


class Base(KeyBase):
    pass


class GrammarTest(Base):
    def test_the_four_lines(self):
        document = parse(AB + 'a -> b "x"\na --> b "x"\na - b "x"\na -- b "x"\na-b "tight"\na--b "tight"\n'
                         'a - b "x" returns "y" notice via p @s\n', "t.diagram")
        self.assertEqual([(m.dashed, m.headless) for m in document.messages],
                         [(False, False), (True, False), (False, True), (True, True),
                          (False, True), (True, True), (False, True)])
        last = document.messages[-1]
        self.assertEqual((last.result.display, last.kind.value, last.via.value, last.style.value),
                         ("y", "notice", "p", "s"))

    def test_key_entries(self):
        entries = parse(PAIR + key('- "One"', '-- notice @s "Two"', '-notice "Three"'), "t.diagram").key.entries
        self.assertEqual([(e.arrow.value, e.kind and e.kind.value) for e in entries],
                         [("-", None), ("--", "notice"), ("-", "notice")])

    def test_hyphen_in_a_name_is_one_error_at_the_hyphen(self):
        for line, column, name in (
                ('my-service = component "X"', 3, "my_service"),
                ('my-service -> b "x"', 3, "my_service"),
                ('my-service - b "x"', 3, "my_service"),
                ('my-big-service = component "X"', 3, "my_big_service"),
                ('my--service = component "X"', 3, "my_service"),
                ('service-2 = component "X"', 8, "service_2"),
                ('a -> service-2b "x"', 13, "service_2b"),
                ('a -> my-service "x"', 8, "my_service"),
                ('a - my-service "x"', 7, "my_service"),
                ('a-b -> c "x"', 2, "a_b"),
                ('c = my-kind "X"', 7, "my_kind"),
                ('my-kind "X" {', 3, "my_kind"),
                ('my-kind "X" across {', 3, "my_kind"),
                ('a -> b "x" my-kind', 14, "my_kind"),
                ('a -> b "x" via my-port', 18, "my_port"),
                ('a -> b "x" @my-style', 15, "my_style"),
                ('my-service under b', 3, "my_service"),
                ('b under my-service', 11, "my_service"),
                ('my-service', 3, "my_service"),
                ('my-service->b "go"', 3, "my_service"),
                ('my-service-->b "go"', 3, "my_service"),
                ('a->my-service "go"', 6, "my_service"),
                ('a->service-2 "go"', 11, "service_2"),
                ('a- my-service "go"', 6, "my_service"),
                ('a -my-service "go"', 6, "my_service"),
                ('my-service -b "go"', 3, "my_service"),
                ('my-service- b "go"', 3, "my_service"),
                ('my- = component "X"', 3, "my")):
            with self.subTest(line):
                found = self.syntax(AB + line + "\n", 3, column, "ID", f"Write {name} instead")
                self.assertIn("cannot contain a hyphen", found.message)
        for entry, column in (('my-kind "X"', 5), ('-> my-kind "X"', 8), ('- my-kind "X"', 7),
                              ('- @my-style "X"', 8), ('job-2 "X"', 6)):
            with self.subTest(entry):
                found = self.syntax(PAIR + key(entry), 5, column, "ID")
                self.assertIn("cannot contain a hyphen", found.message)

    def test_arrow_with_a_space_is_one_error_at_the_hyphen(self):
        for line, column, fix in (('a - > b "x"', 3, "->"), ('a -- > b "x"', 3, "-->"),
                                  ('a -   > b "x"', 3, "->")):
            with self.subTest(line):
                self.syntax(AB + line + "\n", 3, column, "space", f"Write {fix} ")

    def test_other_stray_hyphens(self):
        for line, column in (('a ---> b "x"', 3), ('a --- b "x"', 3), ('a ->- b "x"', 5),
                             ('a -->- b "x"', 6), ("a ---- b", 3)):
            with self.subTest(line):
                self.syntax(AB + line + "\n", 3, column, "Unexpected character '-'", "-, --")
        self.syntax(AB + "a - b\n", 3, 1, "expected a quoted label")
        for line in ("a -b", "a- b", "a --b", "a-- b"):
            with self.subTest(line):
                self.syntax(AB + line + "\n", 3, 1, "expected a quoted label")
        self.syntax(AB + "a -b notice\n", 3, 6, "Expected a quoted label")
        self.syntax(AB + 'a - b - a "x"\n', 3, 7, "Expected a quoted label")
        self.syntax(AB + '- b "x"\n', 3, 1, "starts with an ID")
        self.syntax('stage "S" {\n  a = job "A"\n  a - a "x"\n}\n', 3, 3, "A message must be at root level")

    def test_key_entry_names_no_elements(self):
        for entry in ('a - b "x"', 'a -b "x"', 'a- b "x"'):
            self.syntax(PAIR + key(entry), 5, 3, "names no elements", '- "label"')

    def test_older_records_unpickle(self):
        old = parse(AB + 'a -> b "x"\n', "t.diagram").messages[0]
        del old.__dict__["headless"]
        self.assertFalse(pickle.loads(pickle.dumps(old)).headless)


class GeometryTest(Base):
    def test_only_the_shaft_and_head_change(self):
        """Every renderable example, with and without heads."""
        edges = 0
        for path, config in corpus():
            text = path.read_text(encoding="utf-8")
            text = text[:text.index("key {")] if "\nkey {" in text else text

            def draw(body):
                return dsl_diagram.render(body, source=str(path), config=config, providers=["elbow"],
                                          alt="T").geometry
            with self.subTest(path.name):
                one, two = draw(with_heads(text, ">")), draw(with_heads(text, ""))
                self.assertEqual((one.width, one.height, one.frames, one.nodes, one.looks),
                                 (two.width, two.height, two.frames, two.nodes, two.looks))
                for a, b in zip(one.edges, two.edges, strict=True):
                    self.assertIsNotNone(a.head)
                    self.assertEqual((b.head, b.head_inner, b.shaft), (None, None, b.points))
                    self.assertEqual(dataclasses.replace(a, shaft=(), head=None, head_inner=None, span=None),
                                     dataclasses.replace(b, shaft=(), span=None))
                    edges += 1
        self.assertGreater(edges, 40)

    def test_dash_follows_the_line(self):
        scene = self.draw(AB + 'c = job "C"\na - b "x"\na -- b "y"\nb - c "z" notice\n').geometry
        self.assertEqual([e.dash for e in scene.edges], [(), DASHED, DASHED])

    def test_shift_and_geometry_key(self):
        scene = self.draw('title "T"\n' + AB + 'a - b "x"\n' + key('- "Line"')).geometry
        moved = _bands.shift(scene, 3, 7)
        self.assertEqual(moved.edges[0].shaft, shifted(scene.edges[0].shaft, 3, 7))
        self.assertIsNone(moved.edges[0].head)
        self.assertEqual(moved.key.entries[0].sample.shaft, shifted(scene.key.entries[0].sample.shaft, 3, 7))
        self.assertEqual(_bands.shift(moved, -3, -7), scene)
        hash(scene.geometry_key())
        headed = self.draw('title "T"\n' + AB + 'a -> b "x"\n' + key('-> "Line"')).geometry
        self.assertNotEqual(scene.geometry_key(), headed.geometry_key())

    def test_result_keeps_its_arrow(self):
        one, two = (self.draw(AB + f'a {line} b "x" returns "Answer"\n').geometry.edges[0]
                    for line in ("->", "-"))
        self.assertEqual((one.label, one.result), (two.label, two.result))
        self.assertEqual(two.result, "Answer")


class DashTest(Base):
    """The drawn dashes of a line without a head: a full one at each end."""

    def ends(self, dash, length: float, pattern) -> None:
        """The line is the chosen number of periods and one first dash more,
        but for a drift no one can see."""
        pattern = pattern * (1 + len(pattern) % 2)
        self.assertEqual(len(dash), len(pattern))
        count = (length - pattern[0]) / sum(pattern)
        nearest = 0 if count <= 0 else max(1, round(count))
        self.assertAlmostEqual(nearest * sum(dash) + dash[0], length, delta=0.02, msg=f"{pattern} on {length}")
        for value, wanted in zip(dash, pattern):  # every length by the same factor
            self.assertAlmostEqual(value / dash[0], wanted / pattern[0], delta=0.001)

    def test_pattern_is_scaled_to_the_length(self):
        for dash, length, wanted in (
                ((12, 16), 52, (15.6, 20.8)), ((12, 16), 40, (12, 16)), ((7, 4), 40, (7, 4)),
                ((8, 64), 52, (5.2, 41.6)), ((8, 8), 24, (8, 8)), ((3, 3, 3), 21, (3,) * 6),
                ((40, 10), 20, (20, 5)), ((40, 10), 40, (40, 10)), ((40, 10), 41, (18.222222, 4.555556)),
                ((1, 3), 534.849556, (1.00347, 3.01041))):
            with self.subTest((dash, length)):
                self.assertEqual(_strokes.fitted_dash(dash, length), wanted)

    def test_every_line_ends_in_a_dash(self):
        arcs = 6 * math.pi - 24
        for dash in ((2, 2), (1, 1), (1, 3), (1, 27), (1, 64), (7, 4), (12, 16), (8, 64), (64, 1),
                     (6, 2, 2, 2), (3, 5, 4), (4,) * 8):
            for length in (*range(20, 200), *range(200, 9000, 37), 333 + arcs, 546 + arcs, 5054 + arcs):
                self.ends(_strokes.fitted_dash(dash, length), length, dash)

    def test_length_counts_the_arcs(self):
        points = ((0, 0), (100, 0), (100, 50))
        self.assertEqual(_strokes.drawn_length(points, ()), 150)
        self.assertAlmostEqual(_strokes.drawn_length(points, (10,)), 150 - 20 + 5 * math.pi)

    def test_svg_dashes_reach_the_box(self):
        poll = "[styles.poll]\ndash = [12, 16]\n"
        result = self.draw(AB + 'c = job "C"\na -- b "Sync" @poll\na -- c "Past" @poll\n'
                           + key('-- @poll "Sync"'), poll)
        shafts = [g[0] for g in ET.fromstring(result.svg).iter(f"{SVG}g")]
        self.assertEqual(len(shafts), 3)
        lengths = [_strokes.drawn_length(e.shaft, e.radii) for e in result.geometry.edges] + [_key.SHAFT]
        self.assertNotEqual(lengths[1], int(lengths[1]))  # rounded turns
        for shaft, length in zip(shafts, lengths):
            self.ends([float(v) for v in shaft.get("stroke-dasharray").split()], length, (12, 16))
            self.assertIsNone(shaft.get("pathLength"))
        self.assertEqual([e.dash for e in result.geometry.edges], [(12, 16)] * 2)
        self.assertEqual(result.geometry.key.entries[0].sample.dash, (12, 16))

    def test_long_routes_end_in_a_dash(self):
        for last, dash, count in ((5, (1, 3), 133), (54, (1, 27), 180)):
            with self.subTest(dash):
                jobs = "".join(f'n{n} = job "Task {n}"\n' for n in range(last + 1))
                result = self.draw(f'{jobs}n0 -- n{last} "Sync" @poll\n',
                                   f"[styles.poll]\ndash = {list(dash)}\n")
                edge, = result.geometry.edges
                drawn = [float(v) for v in re.search('stroke-dasharray="([^"]*)"', result.svg)[1].split()]
                length = _strokes.drawn_length(edge.shaft, edge.radii)
                self.ends(drawn, length, dash)
                self.assertEqual(round((length - drawn[0]) / sum(drawn)), count)

    def test_lengths_are_written_without_trailing_zeros(self):
        svg = self.draw(AB + key('-- @x "a"', '-- @y "b"', '-- @z "c"'),
                        "[styles.x]\ndash = [7, 4]\n[styles.y]\ndash = [6, 4]\n[styles.z]\ndash = [9, 9]\n").svg
        self.assertEqual(re.findall('stroke-dasharray="([^"]*)"', svg),
                         ["7 4", "6.666667 4.444444", "8 8"])

    def test_arrows_keep_the_pattern_as_set(self):
        svg = self.draw(AB + 'a --> b "Sync" @poll\n' + key('--> @poll "Sync"'),
                        "[styles.poll]\ndash = [12, 16]\n").svg
        self.assertEqual(re.findall('stroke-dasharray="([^"]*)"', svg), ["12 16"] * 2)


class OutputTest(Base):
    def test_svg_has_a_shaft_and_no_head(self):
        for extra in ("", '[role_styles.message]\nhead_style = "hollow"\nhead_size = 18\n'):
            svg = self.draw(AB + 'a - b "x"\n' + key('- "Line"'), extra).svg
            groups = [g for g in ET.fromstring(svg).iter(f"{SVG}g")]
            self.assertEqual([[e.tag.removeprefix(SVG) for e in g] for g in groups],
                             [["polyline", "text"], ["polyline"]])
            self.assertNotIn('class="head', svg)
            self.assertNotIn("fill-line", self.draw(AB + 'a - b "x"\n', extra).svg)

    def test_description(self):
        base = BASE.replace('job = "box"', 'job = "box"\nport = "elbow.transit"')
        text = ('stage "S" across {\na = job "Client"\np = port "Port"\n}\nb = job "API"\nb under p\n'
                'a - b "Read" via p\n')
        scene = self.draw(text, base=base, providers=["elbow"]).geometry
        self.assertEqual(describe(scene), "1. Client and API via Port: Read.")
        scene = self.draw(AB + 'a - b "x" returns "y"\nb --> a "z"\n' + key('- "One"', '--> "Two"')).geometry
        self.assertEqual(describe(scene), "1. A and B: x. Returns y. 2. B to A: z. Key: solid line: One. "
                                          "Dashed arrow: Two.")
        scene = self.draw(AB + 'a -- b "x" notice\n' + key('-- notice "One"')).geometry
        self.assertIn("Key: dashed line (notice): One.", describe(scene))


class KeyTest(Base):
    def test_sample_is_a_bare_shaft(self):
        scene = self.draw(AB + 'a - b "x"\n' + key('- "Line"'),
                          "[role_styles.message]\nstroke_width = 4\nhead_size = 24\n").geometry
        entry, = scene.key.entries
        (x0, y0), (x1, y1) = entry.sample.shaft
        self.assertEqual((x0, x1, y0), (0, _key.SHAFT, y1))
        self.assertEqual((entry.sample.head, entry.sample.head_inner, entry.sample.width), (None, None, 4))
        self.assertLess(entry.label[0].x, _key.SHAFT + _key.SAMPLE_GAP + 2)
        self.assertGreaterEqual(y0 - reach(4), entry.rect.top)

    def test_arrow_and_line_are_separate_entries(self):
        scene = self.draw(AB + 'a -> b "x"\na - b "y"\n' + key('-> "Arrow"', '- "Line"')).geometry
        self.assertEqual([e.sample.head is None for e in scene.key.entries], [False, True])


class FindingsTest(Base):
    PALE = '[role_styles.message]\nhead = "#eeeeee"\n'

    def heads(self, text: str, extra: str = PALE):
        return [d for d in self.draw(text, extra).diagnostics if d.message.startswith("Arrowhead")]

    def test_no_arrowhead_contrast_without_heads(self):
        self.assertTrue(self.heads(AB + 'a -> b "x"\n'))
        self.assertEqual(self.heads(AB + 'a - b "x"\na -- b "y"\n'), [])
        self.draw(AB + 'a - b "x"\n', self.PALE, base='contrast_check = "error"\n' + BASE)

    def test_shared_look_is_still_checked(self):
        for text in ('a - b "x"\na -> b "y"\n', 'a -> b "y"\na - b "x"\n'):
            scene = self.draw(AB + text, self.PALE).geometry
            self.assertEqual(len({e.look for e in scene.edges}), 1)
            self.assertTrue(self.heads(AB + text))

    def test_finding_cites_the_setting_a_head_uses(self):
        extra = '[styles.off.light]\nhead = "#eeeeee"\n[styles.on.light]\nhead = "#eeeeee"\n'
        line = (BASE + extra).split("\n").index("[styles.on.light]") + 2
        c = 'c = job "C"\n'
        for text in ('a - b "x" @off\nb -> a "y" @on\n', 'b -> a "y" @on\na - b "x" @off\n',
                     'a - b "x" @off\n' + key('-> @on "y"'),
                     'a - b "x" @off\nb - c "y" @on\n' + key('-> @on "y"'),
                     'a - b "x" @off\n' + key('- @off "x"', '-> @on "y"'),
                     'a -> b "x" @on\n' + key('- @off "y"'),
                     'a -> b "x" @on\n' + key('- @off "y"', '-> @on "z"'),
                     key('- @off "x"', '-> @on "y"'), key('-> @on "y"', '- @off "x"'),
                     'a - b "x" @off\nb -> a "y" @on\n' + key('- @off "x"', '-> @on "y"')):
            with self.subTest(text):
                found, = self.heads(AB + c + text, extra)
                self.assertEqual(found.span.line, line)
        self.assertEqual(self.heads(AB + 'a - b "x" @off\n' + key('-> @on "y"'),
                                    extra.replace('[styles.on.light]\nhead = "#eeeeee"',
                                                  '[styles.on.light]\nhead = "#333333"')), [])

    def test_other_findings_keep_their_setting(self):
        """Only the head's setting comes from the headed line."""
        extra = '[styles.off]\nstroke = "#eeeeee"\n[styles.on]\nstroke = "#eeeeee"\n'
        line = (BASE + extra).split("\n").index("[styles.off]") + 2
        found = self.draw(AB + 'a - b "x" @off\nb -> a "y" @on\n', extra).diagnostics
        self.assertEqual({d.span.line for d in found if d.message.startswith("Relationship line")}, {line})

    def test_headed_sample_needs_a_possible_head(self):
        for setting, column in (('stroke_width = 8\nhead_size = 6\nhead_style = "hollow"', "cover"),
                                ("stroke_width = 8\nhead_size = 8", "cover"),
                                ('stroke_width = 4\nhead_size = 12\nhead_style = "hollow"', "hollow")):
            extra = f"[styles.p]\n{setting}\n"
            for text in (AB, AB + 'a - b "x" @p\n'):
                with self.subTest((setting, text)):
                    found = self.fault(text + key('- @p "x"', '-> @p "y"'), extra)
                    self.assertEqual((found.code, found.span.source.endswith(".toml")), (Code.CONFIG, True))
                    self.assertIn(column, found.message)
                    self.assertEqual([r.span.line for r in found.related], [text.count("\n") + 3])
                    self.draw(text + key('- @p "x"', '-- @p "y"'), extra)
            both = self.fault(AB + 'a -> b "x" @p\n' + key('-> @p "y"'), extra)
            self.assertEqual((both.code, both.related), (Code.CONFIG, ()))

    def test_other_line_checks_stay(self):
        found = self.draw(AB + 'a - b "x"\n', '[role_styles.message]\nstroke = "#eeeeee"\n').diagnostics
        self.assertTrue(any(d.message.startswith("Relationship line") for d in found))

    def test_head_size_is_not_checked_without_heads(self):
        for extra in ("stroke_width = 8\n", 'head_style = "hollow"\nstroke_width = 5\n'):
            extra = "[role_styles.message]\n" + extra
            with self.subTest(extra):
                self.assertEqual(self.fault(AB + 'a -> b "x"\n', extra).code, Code.CONFIG)
                self.draw(AB + 'a - b "x"\n', extra)
                for text in ('a - b "x"\na -> b "y"\n', 'a -> b "y"\na - b "x"\n'):
                    self.assertEqual(self.fault(AB + text, extra).code, Code.CONFIG)


del KeyBase  # not a test class of this module

if __name__ == "__main__":
    unittest.main()
