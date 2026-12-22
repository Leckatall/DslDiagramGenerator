"""The diagram key: its block and errors, which item an entry's sample
copies and what it shows without one, its place below the finished drawing (which only
shifts), its samples, description, colours and contrast findings."""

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
from dsl_diagram import DiagramError, _bands, _key, layout, metrics
from dsl_diagram._diagnostics import Code, Stage
from dsl_diagram._font_delivery import used_font_keys
from dsl_diagram._provider_builtins import MessageProvider
from dsl_diagram._scene import DrawRect, DrawText, Paint, Rect, SceneKeyLine
from dsl_diagram._strokes import reach
from dsl_diagram._style import DASHED, HeadStyle, ModeColour
from dsl_diagram.language import load_config, parse, resolve
from dsl_diagram.model import Measure, Role, SlotPlan
from dsl_diagram.providers import load_registry
from dsl_diagram.svg import describe
from tests.test_style_geometry import BASE as PLAIN
from tests.test_style_geometry import FONTS
from tests.test_title import INNER, LONG, PAIR, STARTER, SVG, bare, ink, shifted
from tests.test_title import Base as TitleBase
from tests.test_turns import corpus

BASE = PLAIN.replace('call = "solid"', 'call = "solid"\nnotice = "dashed"')
KEYED = PAIR + 'key {\n  -> "Request"\n  job "Service"\n}\n'
ROW = 'stage "S" across {\na = job "Alpha service"\nb = job "Beta service"\nc = job "Gamma service"\n}\n'


def key(*entries: str) -> str:
    return "key {\n" + "".join(f"  {entry}\n" for entry in entries) + "}\n"


class Base(TitleBase):
    def draw(self, text: str, extra: str = "", base: str = BASE, **options):
        return super().draw(text, extra, base, **options)

    def fault(self, text: str, extra: str = "", **options):
        found, = self.fails(text, extra, **options)
        self.assertTrue(found.fix)
        return found


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


class ParseTest(Base):
    def test_key_forms_parse(self):
        document = parse(PAIR + key('-> "Request"', '--> "Reply"', '-> notice @urgent "Alert"',
                                    'job "Our  service"', 'job @external "Third party"',
                                    'key "K"', 'title "T"'), "t.diagram")
        found = [(e.arrow and e.arrow.value, e.kind and e.kind.value, e.style and e.style.value,
                  e.label.display) for e in document.key.entries]
        self.assertEqual(found, [
            ("->", None, None, "Request"), ("-->", None, None, "Reply"),
            ("->", "notice", "urgent", "Alert"), (None, "job", None, "Our service"),
            (None, "job", "external", "Third party"), (None, "key", None, "K"),
            (None, "title", None, "T")])
        self.assertEqual((document.key.span.line, document.key.close_span.line), (4, 12))
        self.assertIsNone(document.title)
        self.assertIsNone(parse(PAIR, "t.diagram").key)

    def test_key_stays_legal_as_id_and_kind(self):
        scene = self.draw('key = job "K"\nb = job "B"\nkey -> b "go"\nb under key\n').geometry
        self.assertEqual(([n.id for n in scene.nodes], scene.key), (["key", "b"], None))
        alias = BASE.replace('job = "box"', 'job = "box"\nkey = "frame"')
        scene = self.draw('key "X" {\na = job "A"\n}\n' + key('key "Frames"'), base=alias).geometry
        self.assertEqual((scene.frames[0].kind, len(scene.key.entries)), ("key", 1))

    def test_key_parse_errors_and_locations(self):
        for entry, column, phrase, fix in (
                ('-> "R" notice', 10, "kind before the label", "notice"),
                ('-> "R" @urgent', 10, "@urgent before the label", "@urgent"),
                ('-> "R" "S"', 10, "one label", ""),
                ('a -> b "x"', 3, "names no elements", '-> "label"'),
                ('a = job "A"', 3, "names no elements", "outside the key"),
                ('-> notice', 3, "needs a quoted label", ""),
                ('job', 3, "needs a quoted label", ""),
                ('-> notice call "x"', 13, "Expected a quoted label", ""),
                ('-> @urgent notice "x"', 14, "kind before @urgent", ""),
                ('-> @one @two "x"', 11, "one style", ""),
                ('@urgent -> "x"', 3, "starts with an arrow, a kind or a quoted text", ""),
                ('-> via "x"', 6, "reserved", ""),
                ('job "X" {', 3, "holds entries only", '"Heading" {'),
                ('group "X" {', 3, "holds entries only", '"Heading" {')):
            with self.subTest(entry):
                self.syntax(PAIR + key(*([entry, "}"] if entry.endswith("{") else [entry])),
                            5, column, phrase, fix)

    def test_malformed_opener_reports_once(self):
        for opener, column in (("key @s {", 5), ("key across {", 5), ('key { -> "x"', 7)):
            with self.subTest(opener):
                self.syntax(f'{PAIR}{opener}\n -> "Request"\n}}\n', 4, column, "", "key {")
        self.syntax(PAIR + "key { }\n", 4, 7, "end of the line", "key {")

    def test_malformed_brace_lines_report_their_own_error(self):
        entry = '  job "Service"'
        for lines, line, column, phrase in (
                (["key {", entry, "} # end"], 6, 3, "Unexpected character '#'"),
                (["key {", entry, "},"], 6, 2, "Unexpected character ','"),
                (["key {", entry, "} b"], 6, 3, "end of statement"),
                (["key {", entry + " }"], 5, 17, "on its own line"),
                (["key {", entry + " } # end"], 5, 19, "Unexpected character '#'"),
                (["key { # shapes", entry, "}"], 4, 7, "Unexpected character '#'"),
                (["key {", ' stage "S" {', "  } # end", entry, "}"], 6, 5, None)):
            with self.subTest(lines):
                text = PAIR + "\n".join(lines) + '\nc = job "C"\n'  # parsed as a statement again
                if phrase is not None:
                    self.syntax(text, line, column, phrase)
                    continue
                with self.assertRaises(DiagramError) as caught:
                    parse(text, "t.diagram")
                self.assertEqual([(d.span.line, d.span.column) for d in caught.exception.diagnostics],
                                 [(5, 2), (line, column)])

    def test_unclosed_key_reports_only_the_brace(self):
        self.syntax('key {\n  -> "Request"\nstage "S" {\n  a = job "A"\n}\nb = job "B"\na -> b "go"\n',
                    1, 5, "Unmatched opening brace")

    def test_opening_line_with_more_on_it(self):
        after = 'c = job "C"\n'
        self.syntax(PAIR + 'key { job "A" } a = job "A"\n' + after, 4, 7, "end of the line")
        self.syntax(PAIR + 'key { stage "S" { }\n  -> "Request"\n}\n' + after, 4, 7, "end of the line")
        self.syntax(PAIR + 'key { stage "S" {\n  x = job "X"\n  }\n  -> "Request"\n}\n' + after,
                    4, 7, "end of the line")
        with self.assertRaises(DiagramError) as caught:
            parse(PAIR + 'key { stage "S" { }\n' + after, "t.diagram")
        self.assertEqual([(d.span.line, d.span.column) for d in caught.exception.diagnostics],
                         [(4, 5), (4, 7)])

    def test_unclosed_key_keeps_unexpected_characters(self):
        """They are errors whether or not the line was meant as an entry."""
        with self.assertRaises(DiagramError) as caught:
            parse(PAIR + 'key {\n  job "Service", }\nc = job "C"\n', "t.diagram")
        self.assertEqual([(d.span.line, d.span.column) for d in caught.exception.diagnostics],
                         [(4, 5), (5, 16)])

    def test_nested_block_reports_once(self):
        self.syntax(PAIR + 'key {\n  stage "S" {\n    x = job "X"\n    stage "T" {\n    }\n  }\n'
                    '  -> "Request"\n}\n', 5, 3, "holds entries only")

    def test_second_key_cites_first(self):
        found = self.syntax(KEYED + " " + key('-> "Again"'), 8, 2, "one key")
        self.assertEqual((found.related[0].span.line, found.related[0].span.column), (4, 1))

    def test_key_inside_frame(self):
        self.syntax('stage "S" {\n  a = job "A"\n  key {\n    job "J"\n  }\n}\n', 3, 3, "root level")

    def test_empty_key(self):
        self.syntax(PAIR + "key {\n}\n", 4, 1, "must contain an entry")

    def test_key_without_elements(self):
        self.syntax("\n" + key('job "J"'), 2, 1, "no elements")
        self.syntax('title "T"\n' + key('job "J"'), 1, 1, "no elements")

    def test_document_without_key_field_unpickles(self):
        old = parse(PAIR, "t.diagram")
        del old.__dict__["key"]
        self.assertIsNone(pickle.loads(pickle.dumps(old)).key)
        keyed = parse(KEYED, "t.diagram")
        self.assertEqual(pickle.loads(pickle.dumps(keyed)), keyed)


# ---------------------------------------------------------------------------
# Resolution
# ---------------------------------------------------------------------------

STYLES = '[styles.urgent]\nstroke = "#aa0000"\n[styles.pale]\nfill = "#dddddd"\n'


class MatchTest(Base):
    def at(self, found, code, line, column, stage=Stage.RESOLVE):
        self.assertEqual((found.code, found.stage, found.span.line, found.span.column),
                         (code, stage, line, column), str(found))
        return found

    def test_default_kind_matches_explicit_call(self):
        text = PAIR + 'b -> a "back" call\n'
        found = [self.draw(text + key(entry)).geometry.key.entries[0]
                 for entry in ('-> "Request"', '-> call "Request"')]
        self.assertEqual(found[0].sample, found[1].sample)
        found = self.fault('a = job "A"\n' + key('-> "One"'), base=BASE.replace('call = "solid"\n', ""))
        self.at(found, Code.KIND, 3, 3)

    def test_arrow_form_and_style_must_match(self):
        """The dash as written counts, not the one drawn."""
        text = PAIR + 'b --> a "back"\n'
        entries = self.draw(text + key('-> "Request"', '--> "Reply"')).geometry.key.entries
        self.assertEqual([e.sample.dash for e in entries], [(), DASHED])
        styled = 'a = job "A" @pale\nb = job "B"\n'
        scene = self.draw(styled + key('job "Plain"', 'job @pale "Pale"'), STYLES).geometry
        self.assertEqual([e.look for e in scene.key.entries], [scene.nodes[1].look, scene.nodes[0].look])
        extra = '[styles.thick]\nstroke_width = 5\n[kind_styles.stage.descendants]\nstroke_width = 3\n'
        inner = 'stage "S" {\na = job "A"\nb = job "B"\n}\na -> b "x" notice\n'
        scene = self.draw(inner + key('-> notice "In"', '--> notice "Out"'), extra).geometry
        self.assertEqual([(e.sample.width, e.sample.dash) for e in scene.key.entries],
                         [(3, DASHED), (2, DASHED)])

    def test_unknown_kind_role_and_style(self):
        for entry, code, column, fix in (
                ('-> nope "x"', Code.KIND, 6, "[kinds]"), ('nope "x"', Code.KIND, 3, "[kinds]"),
                ('-> job "x"', Code.ROLE, 6, "Remove the arrow"),
                ('notice "x"', Code.ROLE, 3, "-> notice"),
                ('job @nope "x"', Code.UNKNOWN, 7, "[styles.nope]"),
                ('-> @pale "x"', Code.KIND, 6, "[styles.pale]")):
            with self.subTest(entry):
                found = self.at(self.fault(PAIR + key(entry), STYLES), code, 5, column)
                self.assertIn(fix, found.fix)

    def test_default_kind_with_the_wrong_role(self):
        base = BASE.replace('call = "solid"', 'call = "box"')
        found = self.at(self.fault('a = job "A"\nb = job "B"\na -> b "x" notice\n' + key('-> "Alert"'),
                                   base=base), Code.ROLE, 5, 3)
        self.assertNotIn("ID =", found.fix)
        self.assertIn("message kind after the arrow", found.fix)
        self.assertIn("map call", found.fix)

    def test_repeated_entries_are_allowed(self):
        entries = self.draw(PAIR + key('job "One"', '-> "R"', 'job "Two"', '-> call "S"')).geometry.key.entries
        self.assertEqual(entries[0].sample.rect.width, entries[2].sample.rect.width)
        self.assertEqual([e.text for e in entries], ["One", "R", "Two", "S"])

    def test_every_role_can_be_shown(self):
        base = BASE.replace('job = "box"', 'job = "box"\nport = "elbow.transit"')
        text = 'stage "S" across {\na = job "A"\np = port "P"\n}\nb = job "B"\nb under p\na -> b "go" via p\n'
        scene = self.draw(text + key('stage "Frames"', 'job "Jobs"', 'port "Ports"', '-> "Go"'),
                          base=base, providers=["elbow"]).geometry
        self.assertEqual([e.words for e in scene.key.entries],
                         ["frame (stage)", "box (job)", "box (port)", "solid arrow"])


# ---------------------------------------------------------------------------
# Looks
# ---------------------------------------------------------------------------

TWO = 'stage "S" {\na = job "A"\n}\nb = job "B"\nc = job "C"\n'


class LookTest(Base):
    def test_first_item_in_declaration_order_gives_the_sample(self):
        """However different the others look."""
        extra = ('[kind_styles.stage.descendants]\nfill = "#ff0000"\ndash = "dashed"\nradius = 1\n'
                 'stroke_width = 5\n[kind_styles.stage.descendants.dark]\nstroke = "#00ff00"\n')
        shapes = 'stage "S" {\na = job "A"\n}\n', 'c = job "C"\n'
        for order in (shapes, shapes[::-1]):
            scene = self.draw("".join(order) + key('job "Service"'), extra).geometry
            entry, first = scene.key.entries[0], scene.nodes[0]
            self.assertEqual((entry.look, entry.sample.dash, entry.sample.radius),
                             (first.look, first.commands[0].dash, min(first.commands[0].radius, 6)))
        inner = 'stage "S" {\na = job "A"\nb = job "B"\n}\nc = job "C"\n'
        lines = 'a -> b "x"\n', 'b -> c "y"\n'
        for order in (lines, lines[::-1]):
            scene = self.draw(inner + "".join(order) + key('-> "Go"'), extra).geometry
            entry, first = scene.key.entries[0], scene.edges[0]
            self.assertEqual((entry.look, entry.sample.dash, entry.sample.width),
                             (first.look, first.dash, first.width))
            self.assertEqual(entry.words, "dashed arrow" if first.dash else "solid arrow")

    def test_head_is_the_entrys_own(self):
        """The item is found by its kind, style and dash; the entry says
        whether its sample has a head."""
        extra = '[styles.red]\nstroke = "#ff0000"\nhead_size = 18\n'
        for line, form in (("-", "->"), ("->", "-"), ("--", "-->"), ("-->", "--")):
            with self.subTest(line=line, form=form):
                scene = self.draw(f'a = job "A"\nb = job "B"\na {line} b "x" @red\n'
                                  + key(f'{form} @red "R"'), extra).geometry
                entry, = scene.key.entries
                self.assertEqual((entry.look, entry.sample.dash), (scene.edges[0].look, scene.edges[0].dash))
                self.assertEqual(entry.sample.head is None, scene.edges[0].head is not None)
        both = self.draw(PAIR + 'b - a "y"\n' + key('- "Line"', '-> "Arrow"')).geometry
        self.assertEqual([e.look for e in both.key.entries], [both.edges[0].look] * 2)

    def test_colour_never_changes_sizes(self):
        """It may change which rectangle a sample copies, not its room."""
        base = BASE.replace('job = "box"', 'job = "box"\nport = "elbow.transit"')
        for text, extra, hidden in (
                ('p = port "P"\n' + key('port "Ports"'),
                 '[kind_styles.port]\nfill = "none"\nheader_fill = "#ff0000"\nstroke_width = 8\n',
                 'stroke = "none"\n'),
                (PAIR + key('job "S"'), "[kind_styles.job]\nstroke_width = 8\nradius = 3\n",
                 'stroke = "none"\nfill = "none"\n'),
                (PAIR + key('-> "R"'), "[role_styles.message]\nhead_size = 24\nstroke_width = 6\n",
                 'stroke = "none"\nhead = "none"\n')):
            with self.subTest(extra):
                one, two = (self.draw(text, e, base, providers=["elbow"]).geometry
                            for e in (extra, extra + hidden))
                self.assertEqual((one.width, one.height), (two.width, two.height))
                self.assertEqual(one.geometry_key(), two.geometry_key())

    def test_provider_that_drops_its_outline_keeps_the_room(self):
        """An explicit width counts even where the provider paints no stroke."""
        class Choosy:
            role = Role.NODE
            capabilities = frozenset({"styles"})

            def measure(self, request):
                return Measure(120, 60)

            def slots(self, request):
                return SlotPlan(())

            def route(self, request):
                return ()

            def paint(self, request):
                t, hidden = request.title, request.style.stroke.light == "none"
                return (DrawRect(request.bounds, Paint.FILL, Paint.NONE if hidden else Paint.LINE, width=8),
                        DrawText(10, 30, t.lines[0], t.line_widths[0], t.size_px, t.bold))

        scenes = []
        for stroke in ("line", "none"):
            self.config.write_text(f'{BASE}[kind_styles.job]\nstroke = "{stroke}"\n', encoding="utf-8")
            config = load_config(self.config)
            registry = {**load_registry((), config), "box": Choosy()}
            diagram = resolve(parse('a = job "A"\n' + key('job "Jobs"'), "t.diagram"), config, registry)
            scenes.append(layout.layout(diagram, config, metrics.load_fonts(config), registry))
        one, two = scenes
        self.assertEqual((one.width, one.height), (two.width, two.height))
        self.assertEqual(one.key.entries[0].sample.rect, two.key.entries[0].sample.rect)

    def test_order_never_changes_a_sample(self):
        """Hidden settings may differ within an entry. The largest sets the
        room, whichever item comes first."""
        def sample(entry):
            s = entry.sample
            shows = (s.rect.width, s.rect.height, s.width) if hasattr(s, "rect") else s.shaft[1][0]
            return shows, entry.rect.width, entry.rect.height, entry.words

        inner = 'stage "S" {\na = job "A"\nb = job "B"\n}\n'
        lines = 'a -> b "x"\n', 'b -> c "y"\n'
        shapes = 'stage "S" {\na = job "A"\n}\n', 'c = job "C"\n'
        within = "[kind_styles.stage.descendants.%s]\n"
        for before, items, entry, extra, room in (
                (inner + 'c = job "C"\n', lines, '-> "Go"', '[role_styles.message]\nhead = "none"\n'
                 + within % "message" + "head_size = 24\n", None),
                (inner + 'c = job "C"\n', lines, '-> "Go"', '[role_styles.message]\nstroke = "none"\n'
                 + within % "message" + "dash = [4, 4]\nstroke_width = 5\n", None),
                ("", shapes, 'job "Go"', '[role_styles.node]\nstroke = "none"\n'
                 + within % "node" + "stroke_width = 8\n", 24)):
            with self.subTest(extra):
                one, two = (self.draw(before + "".join(order) + key(entry), extra).geometry.key.entries[0]
                            for order in (items, items[::-1]))
                self.assertEqual(sample(one), sample(two))
                if room is not None:
                    self.assertEqual(one.sample.rect.height, room)

    def test_order_never_changes_the_width_check(self):
        extra = ('[role_styles.message]\nhead = "none"\n'
                 "[kind_styles.stage.descendants.message]\nhead_size = 24\n")
        for order in (('a -> b "x"\n', 'b -> c "y"\n'), ('b -> c "y"\n', 'a -> b "x"\n')):
            found = self.fault('stage "S" {\na = job "A"\nb = job "B"\n}\nc = job "C"\n'
                               + "".join(order) + key('-> "WWWWWWWW"'), extra, width=180)
            self.assertEqual((found.code, found.span.line), (Code.WIDTH, 9))
            self.assertIn("measures 188 px", found.message)

    def test_frame_sample_uses_the_painted_fill(self):
        """A frame paints its ``fill`` once set, else the canvas colour."""
        text = 'stage "S" @red {\na = job "A"\n}\nstage "T" {\nb = job "B"\n}\n'
        extra = '[styles.red]\nfill = "#ff0000"\n'
        scene = self.draw(text + key('stage @red "Red"', 'stage "Plain"'), extra).geometry
        for entry, frame, fill in zip(scene.key.entries, scene.frames, (Paint.FILL, Paint.PAPER)):
            painted = frame.commands[0]
            self.assertEqual((entry.sample.fill, entry.sample.dash, entry.look),
                             (painted.fill, painted.dash, frame.look))
            self.assertEqual(entry.sample.fill, fill)

    def test_provider_without_a_rectangle_uses_its_look(self):
        scene = self.draw(PAIR, "[role_styles.node]\nradius = 3\ndash = [5, 2]\n").geometry
        node = scene.nodes[0]
        texts = tuple(c for c in node.commands if isinstance(c, DrawText))
        look = scene.looks[node.look]
        surface = scene.canvas.surface
        found = _key.painted(texts, look, surface)
        self.assertEqual((found.fill, found.stroke, found.radius, found.dash, found.width),
                         (Paint.FILL, Paint.LINE, 3, (5, 2), None))
        ghost = DrawRect(Rect(0, 0, 500, 500), Paint.NONE, Paint.NONE)
        small, body = DrawRect(Rect(0, 0, 9, 9), Paint.HEADER), DrawRect(Rect(0, 0, 90, 90), Paint.INK)
        self.assertIs(_key.painted((ghost, small, body, *texts), look, surface), body)
        none = ModeColour("none", "none")
        for hidden, style in ((dataclasses.replace(ghost, stroke=Paint.LINE, width=0), look),
                              (dataclasses.replace(ghost, stroke=Paint.LINE),
                               dataclasses.replace(look, stroke_width=0)),
                              (dataclasses.replace(ghost, stroke=Paint.LINE),
                               dataclasses.replace(look, stroke=none)),
                              (dataclasses.replace(ghost, fill=Paint.HEADER), look)):
            self.assertIs(_key.painted((hidden, body), style, surface), body)
        outlined = dataclasses.replace(ghost, stroke=Paint.LINE, width=1)
        self.assertIs(_key.painted((outlined, body), look, surface), outlined)

    def test_provider_that_ignores_styles(self):
        """What it paints counts, not the dash its style asks for; and a
        diagram without resolved styles still gets its key."""
        class Plain:
            role = Role.NODE

            def measure(self, request):
                return Measure(120, 60)

            def slots(self, request):
                return SlotPlan(())

            def route(self, request):
                return ()

            def paint(self, request):
                t = request.title
                return (DrawRect(request.bounds, dash=(3, 3)),
                        DrawText(10, 30, t.lines[0], t.line_widths[0], t.size_px, t.bold))

        self.config.write_text(BASE + '[kind_styles.stage.descendants]\ndash = "dashed"\n',
                               encoding="utf-8")
        config = load_config(self.config)
        registry = {**load_registry((), config), "box": Plain()}
        diagram = resolve(parse(TWO + key('job "Service"'), "t.diagram"), config, registry)
        for given in (diagram, dataclasses.replace(diagram, styles=None)):
            scene = layout.layout(given, config, metrics.load_fonts(config), registry)
            self.assertEqual(scene.key.entries[0].sample.dash, (3, 3))


# ---------------------------------------------------------------------------
# Placement
# ---------------------------------------------------------------------------


def label_width(entry) -> int:
    return max(t.x + t.width for t in entry.label) - entry.rect.left


class PlacementTest(Base):
    def rows(self, scene) -> list[list]:
        found: dict[int, list] = {}
        for entry in scene.key.entries:
            sample = entry.sample
            middle = (sample.shaft[0][1] if isinstance(sample, SceneKeyLine)
                      else sample.rect.top + sample.rect.height // 2)
            found.setdefault(middle, []).append(entry)
        return [found[y] for y in sorted(found)]

    def test_key_sits_below_the_drawing(self):
        plain, keyed = self.draw(ROW).geometry, self.draw(ROW + key('job "Service"')).geometry
        band = keyed.key
        self.assertEqual(keyed.width, plain.width)
        self.assertEqual(band.rule.rect, Rect(0, plain.height + _bands.KEY_GAP, plain.width, 1))
        self.assertEqual((band.rule.fill, band.rule.stroke), (Paint.LINE, Paint.NONE))
        self.assertEqual((band.rect.top, band.rect.bottom), (band.rule.rect.top, keyed.height))
        self.assertEqual(band.entries[0].rect.left, 0)
        self.assertEqual(keyed.nodes, plain.nodes)

    def test_routes_only_shift(self):
        """Every renderable example, with and without a key."""
        own = Path(self.tmp.name) / "own.diagram"  # examples may have both already
        own.write_text('title "Its own"\n' + KEYED, encoding="utf-8")
        self.config.write_text(BASE, encoding="utf-8")
        shown = set()
        for path, config in [*corpus(), (own, self.config)]:
            with self.subTest(path.name):
                text = bare(path.read_text(encoding="utf-8")).rstrip("\n") + "\n"
                document = parse(text, "t.diagram")

                def draw(body):
                    return dsl_diagram.render(body, source=str(path), config=config,
                                              providers=["elbow"], alt="T").geometry
                plain = draw(text)
                self.assertIsNone(plain.key)
                forms = [("-->" if m.dashed else "->", m.kind and m.kind.value,
                          m.style and f"@{m.style.value}") for m in document.messages]
                forms += [(n.kind, n.style and f"@{n.style}") for n in plain.nodes]
                keyed = draw(text + key(*(" ".join(filter(None, form)) + ' "A sample of it"'
                                          for form in dict.fromkeys(forms))))
                shown.add(path.name)
                dx = (keyed.width - plain.width) // 2
                self.assertEqual(keyed.height, plain.height + _bands.KEY_GAP + keyed.key.rect.height)
                for a, b in zip(plain.edges, keyed.edges, strict=True):
                    self.assertEqual(b.points, shifted(a.points, dx, 0))
                    self.assertEqual((b.radii, b.look), (a.radii, a.look))
                self.assertEqual(keyed.looks[:-1], plain.looks)
                back = dataclasses.replace(_bands.shift(keyed, -dx, 0), width=plain.width,
                                           height=plain.height, looks=plain.looks, key=None)
                self.assertEqual(back.geometry_key(), plain.geometry_key())
        self.assertGreater(len(shown), 15)
        self.assertLessEqual({"pickup.diagram", "fulfilment.diagram"}, shown)

    def test_entries_flow_and_long_labels_wrap(self):
        text = ROW + 'a -> b "x"\nb --> c "y"\n'
        scene = self.draw(text + key('-> "Request"', '--> "Reply"', 'job "Service"',
                                     f'stage "{"many words " * 12}"')).geometry
        rows = self.rows(scene)
        self.assertEqual([len(r) for r in rows], [3, 1])
        self.assertGreater(len(rows[1][0].label), 1)
        for a, b in zip(rows[0], rows[0][1:]):
            self.assertEqual(b.rect.left - a.rect.right, _key.ENTRY_GAP)
        for entry in scene.key.entries:
            self.assertLessEqual(entry.rect.right, scene.width)
            self.assertLessEqual(label_width(entry), entry.rect.width)
        self.assertGreaterEqual(min(e.rect.top for e in rows[1]) - max(e.rect.bottom for e in rows[0]),
                                _key.ROW_GAP)

    def test_entry_ending_exactly_at_the_edge_stays_on_its_row(self):
        entries = key('job "First jolly wolf"', 'stage "Second jaw"')
        wide = self.draw(ROW + entries).geometry
        needs = wide.key.entries[-1].rect.right
        diagram, config, fonts, styles = self.resolved(ROW + entries)
        for width, rows in ((needs, 1), (needs - 1, 2)):
            with self.subTest(width):
                found = _key.flow_key(wide, diagram, styles, fonts, width)
                self.assertEqual((found.rect.width, len(self.rows(dataclasses.replace(wide, key=found)))),
                                 (width, rows))

    def resolved(self, text, extra=""):
        self.config.write_text(BASE + extra, encoding="utf-8")
        config = load_config(self.config)
        registry = load_registry((), config)
        diagram = resolve(parse(text, "t.diagram"), config, registry)
        return diagram, config, metrics.load_fonts(config), diagram.styles

    def test_wide_entry_widens_and_centres(self):
        one = 'a = job "A"\n'
        plain = self.draw(one).geometry
        scene = self.draw(one + key(f'job "is {LONG} so"')).geometry
        entry, = scene.key.entries
        self.assertEqual([t.text for t in entry.label], ["is", LONG, "so"])
        self.assertEqual((scene.width, scene.key.rect.left), (entry.rect.width, 0))
        dx = (scene.width - plain.width) // 2
        self.assertGreater(dx, 0)
        self.assertEqual(scene.nodes[0].rect, plain.nodes[0].rect.translate(dx, 0))
        self.assertEqual(scene.key.rule.rect.width, scene.width)

    def test_rows_fit_the_largest_head_and_stroke(self):
        extra = ("[role_styles.message]\nhead_size = 24\nstroke_width = 8\n"
                 "[role_styles.node]\nstroke_width = 8\nradius = 32\n")
        scene = self.draw(PAIR + key('-> "R"', 'job "S"'), extra).geometry
        line, shape = scene.key.entries
        xs, ys = zip(*line.sample.head)
        self.assertEqual((max(xs) - min(xs), max(ys) - min(ys)), (24, 24))
        self.assertEqual(line.sample.width, 8)
        self.assertEqual(line.sample.shaft[1][0] - line.sample.shaft[0][0], _key.SHAFT)
        self.assertGreaterEqual(min(ys), line.rect.top)
        self.assertLessEqual(max(ys), line.rect.bottom)
        self.assertGreaterEqual(line.sample.shaft[0][1] - reach(8), line.rect.top)
        self.assertTrue(shape.rect.contains(shape.sample.rect))
        self.assertGreaterEqual(shape.sample.rect.height - 2 * 8, 8)
        self.assertEqual((shape.sample.radius, shape.sample.width), (_key.SHAPE_RADIUS, 8))
        for entry in scene.key.entries:
            self.assertTrue(scene.key.rect.contains(entry.rect))
        self.assertEqual(max(e.rect.bottom for e in scene.key.entries), scene.height)

    def test_title_and_key_share_one_page(self):
        one = 'a = job "A"\n'
        plain = self.draw(one).geometry
        for title, label in ((LONG, "Short"), ("Hi", LONG), (LONG, LONG), ("Hi", "Short")):
            with self.subTest(title=title, label=label), \
                    mock.patch.object(_bands, "make_room", wraps=_bands.make_room) as room:
                scene = self.draw(f'title "{title}"\n' + one + key(f'job "{label}"')).geometry
                self.assertEqual(room.call_count, 1)
                band = scene.key
                self.assertEqual(scene.width, max(plain.width, scene.title.rect.width, band.rect.width))
                dx = (scene.width - plain.width) // 2
                dy = scene.title.rect.height + _bands.TITLE_GAP
                self.assertEqual(scene.nodes[0].rect, plain.nodes[0].rect.translate(dx, dy))
                self.assertEqual(band.rect.left, (scene.width - band.rect.width) // 2)
                self.assertEqual(scene.height, dy + plain.height + _bands.KEY_GAP + band.rect.height)
                self.assertEqual((scene.title.look, band.look),
                                 (len(scene.looks) - 2, len(scene.looks) - 1))

    def test_title_does_not_rewrap_the_key(self):
        text = 'a = job "A"\n' + key('job "A label of several words"')
        alone, titled = self.draw(text).geometry, self.draw(f'title "{LONG}"\n' + text).geometry
        self.assertGreater(titled.width, alone.width)
        self.assertEqual([t.text for t in titled.key.entries[0].label],
                         [t.text for t in alone.key.entries[0].label])

    def test_paint_changes_keep_geometry_key(self):
        text = PAIR + key('-> "R"', 'job "S"')
        one = self.draw(text).geometry
        for extra in ('[role_styles.message]\ndash = [30, 30]\nstroke = "#224466"\n',
                      '[role_styles.node]\ndash = "dashed"\nfill = "#224466"\n'):
            self.assertEqual(self.draw(text, extra).geometry.geometry_key(), one.geometry_key())
        self.assertNotEqual(self.draw(PAIR + key('-> "R"', 'job "T"')).geometry.geometry_key(),
                            one.geometry_key())
        self.assertEqual(len(self.draw(PAIR).geometry.geometry_key()), 5)
        hash(one.geometry_key())

    def test_shift_moves_the_key(self):
        extra = '[role_styles.message]\nhead_style = "hollow"\nhead_size = 18\n'
        scene = self.draw('title "T"\n' + PAIR + key('-> "R"', 'job "S"'), extra).geometry
        moved = _bands.shift(scene, 3, 7)
        self.assertEqual(_bands.shift(moved, -3, -7), scene)
        for a, b in zip(scene.key.entries, moved.key.entries):
            self.assertEqual(b.rect, a.rect.translate(3, 7))
            self.assertEqual([(t.x, t.y) for t in b.label], [(t.x + 3, t.y + 7) for t in a.label])
        line, there = scene.key.entries[0].sample, moved.key.entries[0].sample
        self.assertEqual((there.shaft, there.head), (shifted(line.shaft, 3, 7), shifted(line.head, 3, 7)))
        self.assertAlmostEqual(there.head_inner[0][0], line.head_inner[0][0] + 3)
        self.assertEqual(moved.key.entries[1].sample.rect,
                         scene.key.entries[1].sample.rect.translate(3, 7))
        self.assertEqual((moved.key.rect, moved.key.rule.rect),
                         (scene.key.rect.translate(3, 7), scene.key.rule.rect.translate(3, 7)))


# ---------------------------------------------------------------------------
# Width and ink
# ---------------------------------------------------------------------------


class WidthTest(Base):
    def test_width_error_at_entry_before_any_layout(self):
        text = PAIR + key('-> "Ok"', f'job "is {LONG}"')
        with mock.patch.object(layout, "_layout_once", side_effect=AssertionError("laid out")), \
                mock.patch.object(layout, "advise", side_effect=AssertionError("advised")):
            found = self.fault(text, width=200)
        self.assertEqual((found.code, found.stage, found.span.line, found.span.column, found.option),
                         (Code.WIDTH, Stage.LAYOUT, 6, 3, "width"))
        self.assertIn(LONG, found.message)
        self.assertIn("label_px", found.fix)
        self.assertNotIn("wrap", str(found))
        found = self.fault(text, base=BASE.replace("width = 900", "width = 200"))
        self.assertEqual([(r.span.line, r.message) for r in found.related],
                         [(1, "width cap"), (4, "label size set here")])

    def test_page_exactly_at_the_cap_is_accepted(self):
        text = 'a = job "A"\n' + key(f'job "is {LONG} so"')
        needs = self.draw(text).geometry.width
        self.assertEqual(self.draw(text, width=needs).geometry.width, needs)
        found = self.fault(text, width=needs - 1)
        self.assertIn("is 1 px short", found.message)
        self.assertIn(f"Increase the width to {needs},", found.fix)

    def starter(self, entries: str, **options):
        text = (STARTER / "starter.diagram").read_text(encoding="utf-8")
        return dsl_diagram.render(bare(text).rstrip("\n") + "\n" + entries, source="t.diagram",
                                  alt="Starter", config=STARTER / "diagram.toml", **options)

    def test_advised_size_includes_the_key(self):
        for title in ("", 'title "How a request travels to the server and back again"\n'):
            entries = title + key('component "Something that runs on its own"')
            with self.subTest(title), self.assertRaises(DiagramError) as caught:
                self.starter(entries, width=360)
            found, = caught.exception.diagnostics
            wrap, width, height = map(int, re.search(
                r"With wrap_px = (\d+) .* fits at (\d+) x (\d+) px", found.fix).groups())
            scene = self.starter(entries, width=360, wrap_px=wrap).geometry
            self.assertEqual((scene.width, scene.height), (width, height))
            self.assertIsNotNone(scene.key)

    def test_no_wrap_advice_when_an_entry_cannot_fit(self):
        with self.assertRaises(DiagramError) as caught:
            self.starter(key(f'component "{"W" * 25}"'), width=360)
        found, = caught.exception.diagnostics
        self.assertEqual(found.code, Code.WIDTH)
        self.assertNotIn("wrap_px", str(found))

    def test_missing_glyph_points_at_character(self):
        with mock.patch.object(layout, "_layout_once", side_effect=AssertionError("laid out")):
            found = self.fault(PAIR + key('-> "A \u4e2d"'))
        self.assertEqual((found.code, found.span.line, found.span.column), (Code.GLYPH, 5, 9))


class InkTest(Base):
    def test_page_contains_all_key_ink(self):
        """Glyphs that reach outside their advance, such as Lato's ``j``, stay
        in their entry, clear of the sample and on the page."""
        moved = 0
        for size in (8, 14, 40, 72):
            base = BASE.replace("label_px = 14", f"label_px = {size}").replace("width = 900", "width = 3000")
            for words in ("jobs", "j", "f", "jobs in jeopardy off", "jjjjjjjjjj ffff", LONG, INNER):
                scene = self.draw('a = job "A"\n' + key(f'job "{words}"'), base=base).geometry
                face = metrics.load_fonts(load_config(self.config)).face("default", 400)
                entry, = scene.key.entries
                for line in entry.label:
                    before, after = ink(face, line.text, size)
                    left, right = line.x - before, line.x + after
                    with self.subTest(size=size, line=line.text):
                        self.assertGreaterEqual(left, entry.sample.rect.right + _key.SAMPLE_GAP)
                        self.assertLessEqual(right, entry.rect.right)
                        self.assertLessEqual(entry.rect.right, scene.width)
                    moved += line.x != entry.sample.rect.right + _key.SAMPLE_GAP
        self.assertTrue(moved)

    def test_sides_hold_every_glyph(self):
        """Not only the first and last: any glyph may reach outside the text."""
        self.config.write_text(BASE, encoding="utf-8")
        fonts = metrics.load_fonts(load_config(self.config))
        for face in (fonts.regular, fonts.bold):
            for text in (INNER, INNER[::-1], "jobs", "a\u02de.", ".j.", "x"):
                for size in (8, 15, 72):
                    before, after = ink(face, text, size)
                    half = sum(face.glyphs[ord(c)].advance for c in text) * size / face.units_per_em / 2
                    with self.subTest(text=text, size=size, bold=face.bold):
                        left, right = metrics.start_sides(face, text, size)
                        self.assertTrue(before <= left < before + 1 and after <= right < after + 1)
                        left, right = metrics.centred_sides(face, text, size)
                        self.assertTrue(before + half <= left < before + half + 1
                                        and after - half <= right < after - half + 1)


# ---------------------------------------------------------------------------
# SVG
# ---------------------------------------------------------------------------


class OutputTest(Base):
    def test_samples_are_not_messages(self):
        result = self.draw(KEYED)
        root = ET.fromstring(result.svg)
        self.assertEqual([g.get("data-edge") for g in root.iter(f"{SVG}g") if g.get("data-edge")], ["1"])
        samples = [g for g in root.iter(f"{SVG}g") if "sample" in g.get("class").split()]
        self.assertEqual(len(samples), 1)
        self.assertEqual(samples[0].get("class"), f"sample k{result.geometry.edges[0].look}")
        self.assertEqual([e.tag.removeprefix(SVG) for e in samples[0]], ["polyline", "polygon"])
        self.assertEqual(len(result.geometry.edges), 1)
        labels = [e.text for e in root.iter(f"{SVG}text") if "diagram-key" in e.get("class", "").split()]
        self.assertEqual(labels, ["Request", "Service"])

    def test_drawing_markup_is_unchanged(self):
        text = ROW + 'a -> b "x"\nb --> c "y"\n'
        plain, keyed = (self.draw(t).svg.partition("</style>")[2].splitlines()[2:-1]
                        for t in (text, text + key('-> "Request"', 'job "Service"')))
        self.assertGreater(len(plain), 5)
        self.assertEqual(keyed[:len(plain)], plain)  # after the background
        self.assertTrue(keyed[len(plain)].startswith('<rect class="rule '), keyed[len(plain)])

    def test_hollow_head_and_dash_in_sample(self):
        extra = ('[kind_styles.notice]\nhead_style = "hollow"\nhead_size = 18\nstroke_width = 3\n'
                 'stroke = "#224466"\n')
        text = PAIR + 'c = job "C"\nb -> a "n" notice\nb --> c "d"\n'
        result = self.draw(text + key('-> notice "N"', '--> "D"'), extra)
        hollow, dashed = (e.sample for e in result.geometry.key.entries)
        edges = result.geometry.edges
        self.assertEqual((hollow.dash, hollow.width), (edges[1].dash, 3))
        self.assertIsNotNone(hollow.head_inner)
        self.assertEqual((dashed.dash, dashed.head_inner), (DASHED, None))
        look = result.geometry.looks[result.geometry.key.entries[0].look]
        self.assertEqual(look.head_style, HeadStyle.HOLLOW)
        self.assertEqual(result.svg.count('class="head hollow fill-line"'), 2)

    def ink(self, svg: str, slot: int, name: str = "ink") -> str:
        return re.search(rf"#dsl-diagram \.k{slot}\{{[^}}]*--{name}:var\(--(c\d+)\)", svg).group(1)

    def test_label_uses_palette_ink(self):
        extra = '[role_styles.node]\ntitle_colour = "#cc0000"\n'
        for mode, colour in (("light", "#1b2430"), ("dark", "#e8edf4")):
            result = self.draw(KEYED, extra, mode=mode)
            self.assertIn(f"--{self.ink(result.svg, result.geometry.key.look)}:{colour}", result.svg)

    def test_key_text_font_is_delivered(self):
        extra = (f'[fonts.body]\nfamily = "Lato"\nregular = "{FONTS}/Lato-Regular.ttf"\n'
                 f'bold = "{FONTS}/Lato-Bold.ttf"\n[role_styles.node]\ntitle_font = "body"\n')
        one = 'a = job "A"\n'
        self.assertNotIn("label", str(self.draw(one, extra).geometry.looks[0].texts[0][0]))
        result = self.draw(one + key('job "J"'), extra)
        self.assertIn("default", used_font_keys(result.geometry.looks))
        self.assertEqual(result.geometry.looks[result.geometry.key.look].texts[0][1].font, "default")

    def test_forced_colours_cover_the_key(self):
        extra = '[role_styles.node]\ntitle_colour = "#cc0000"\n'
        result = self.draw(KEYED, extra)
        forced = re.search(r"@media \(forced-colors:active\)\{(.*?)\}\}", result.svg).group(1)
        self.assertRegex(forced, rf"--{self.ink(result.svg, result.geometry.key.look)}:CanvasText(;|$)")

    def test_description_ends_with_the_key(self):
        text = ('title "Release"\nstage "S" {\na = job "A"\n}\nb = job "B" @pale\n'
                'a -> b "go"\nb --> a "back" notice @urgent\n')
        scene = self.draw(text + key('-> "Request"', '--> notice @urgent "Alert!"', 'job "Service"',
                                     'job @pale "Third  party"', 'stage "Stage"'), STYLES).geometry
        self.assertEqual(describe(scene),
                         "Release. 1. A to B: go. 2. B to A: back. Key: solid arrow: Request. "
                         "Dashed arrow (notice, urgent): Alert! Box (job): Service. "
                         "Box (job, pale): Third party. Frame (stage): Stage.")

    def test_label_text_is_escaped(self):
        svg = self.draw(PAIR + key('-> "A <b> & \\"c\\""')).svg
        labels = [e.text for e in ET.fromstring(svg).iter(f"{SVG}text")
                  if "diagram-key" in e.get("class").split()]
        self.assertEqual(" ".join(labels), 'A <b> & "c"')


class ContrastTest(Base):
    def findings(self, base: str, extra: str = "", text: str = KEYED):
        return [d for d in self.draw(text, extra, base=base).diagnostics
                if d.message.startswith("Diagram key")]

    def test_each_mode_points_at_its_own_ink(self):
        for mode, old, weak in (("light", 'ink = "#1b2430"', 'ink = "#e0e0e0"'),
                                ("dark", 'ink = "#e8edf4"', 'ink = "#222222"')):
            pale = BASE.replace(old, weak)
            line = pale[:pale.index(weak)].count("\n") + 1
            found, = self.findings(pale)
            with self.subTest(mode):
                self.assertIn(f"in {mode} mode; it needs 4.5:1", found.message)
                self.assertIn("against the canvas surface", found.message)
                self.assertEqual((found.span.line, found.span.column), (line, 8))  # inside the quotes
                self.assertTrue(found.span.source.endswith("diagram.toml"))
                self.assertIn(f"[{mode}]", found.fix)
        self.assertEqual(self.findings(BASE), [])

    def test_unlocated_ink_points_at_the_key(self):
        pale = BASE.replace('ink = "#1b2430"', '"ink" = "#e0e0e0"')
        found, = self.findings(pale)
        self.assertEqual((found.span.source, found.span.line, found.span.column), ("t.diagram", 4, 1))

    def test_title_node_and_key_findings_are_all_reported(self):
        pale = BASE.replace('ink = "#1b2430"', 'ink = "#e0e0e0"')
        found = [d.message.split(" contrast")[0] for d in
                 self.draw('title "T"\n' + KEYED, base=pale).diagnostics]
        for what in ("Diagram title", "Diagram key text", "Title text", "Label text"):
            self.assertIn(what, found)


class UnmatchedTest(Base):
    """An entry for nothing in the diagram shows its kind and style alone."""

    def entry(self, form: str, extra: str = "", text: str = PAIR, **options):
        scene = self.draw(text + key(f'{form} "Label"'), extra, **options).geometry
        found, = scene.key.entries
        return found, scene.looks[found.look], scene

    def test_line_of_a_kind_and_style(self):
        extra = ('[kind_styles.notice]\nstroke = "#aa0000"\nstroke_width = 3\nhead_size = 14\n'
                 '[styles.blue]\nstroke = "#0000aa"\nhead_style = "hollow"\nhead_size = 18\n')
        entry, look, scene = self.entry("-> notice", extra)
        self.assertEqual((look.stroke.light, entry.sample.width, entry.sample.dash, entry.words),
                         ("#aa0000", 3, DASHED, "dashed arrow (notice)"))
        self.assertEqual((entry.sample.shaft, entry.sample.head[0][0]), (((0, entry.sample.shaft[0][1]),
                         (_key.SHAFT, entry.sample.shaft[0][1])), _key.SHAFT + 14))
        entry, look, scene = self.entry("--> @blue", extra)
        self.assertEqual((look.stroke.light, entry.sample.dash, entry.words),
                         ("#0000aa", DASHED, "dashed arrow (blue)"))
        self.assertIsNotNone(entry.sample.head_inner)
        entry, _, _ = self.entry("- notice", extra)
        self.assertEqual((entry.sample.head, entry.words), (None, "dashed line (notice)"))

    def test_shape_of_a_kind_and_style(self):
        extra = ('[styles.pale]\nfill = "#dddddd"\nradius = 3\ndash = [5, 2]\nstroke_width = 4\n'
                 '[kind_styles.stage]\nfill = "#ffeeee"\n')
        entry, look, _ = self.entry("job @pale", extra)
        self.assertEqual((look.fill.light, entry.sample.radius, entry.sample.dash, entry.sample.width,
                          entry.sample.fill, entry.sample.stroke, entry.words),
                         ("#dddddd", 3, (5, 2), 4, Paint.FILL, Paint.LINE, "box (job, pale)"))
        self.assertEqual((entry.sample.rect.width, entry.sample.rect.height), (32, 20))
        entry, look, _ = self.entry("stage", extra)
        self.assertEqual((look.fill.light, entry.sample.dash, entry.words), ("#ffeeee", (4, 4), "frame (stage)"))
        base = BASE.replace('job = "box"', 'job = "box"\nport = "elbow.transit"')
        self.assertEqual(self.entry("port", base=base, providers=["elbow"])[0].words, "box (port)")

    def test_frame_without_a_fill_shows_the_canvas(self):
        surface = '[canvas]\nsurface = "#ffeedd"\n'
        self.assertEqual(self.entry("stage", surface)[1].fill.light, "#ffeedd")

    def test_no_enclosing_frame_applies(self):
        extra = '[kind_styles.stage.descendants]\nfill = "#ff0000"\nstroke = "#ff0000"\n[styles.pale]\nradius = 3\n'
        text = 'stage "S" {\na = job "A"\nb = job "B"\n}\na -> b "x"\n'
        for form in ("job @pale", "--> call"):
            self.assertNotIn("#ff0000", str(self.entry(form, extra, text)[1]))

    def test_sample_looks_come_before_the_title_and_key(self):
        scene = self.draw('title "T"\n' + PAIR + key('--> "One"', 'stage "Two"', '--> "Three"')).geometry
        plain = self.draw(PAIR).geometry
        self.assertEqual(scene.looks[:len(plain.looks)], plain.looks)
        self.assertEqual(len(scene.looks), len(plain.looks) + 4)
        self.assertEqual((scene.title.look, scene.key.look), (len(scene.looks) - 2, len(scene.looks) - 1))
        self.assertEqual(scene.key.entries[0].look, scene.key.entries[2].look)

    def test_unused_fonts_are_not_delivered(self):
        extra = (f'[fonts.body]\nfamily = "Lato"\nregular = "{FONTS}/Lato-Regular.ttf"\n'
                 f'bold = "{FONTS}/Lato-Bold.ttf"\n[styles.body]\ntitle_font = "body"\nlabel_font = "body"\n')
        for form in ("job @body", "-> @body"):
            scene = self.entry(form, extra)[2]
            self.assertEqual(used_font_keys(scene.looks), {"default"})

    def test_only_what_a_sample_shows_is_checked_for_contrast(self):
        extra = ('[styles.pale]\nstroke = "#eeeeee"\nhead = "#eeeeee"\nlabel_colour = "#eeeeee"\n'
                 'title_colour = "#eeeeee"\n')

        def what(form):
            found = self.draw(PAIR + key(f'{form} "x"'), extra).diagnostics
            return sorted({d.message.split(" contrast")[0] for d in found})
        self.assertEqual(what("-> @pale"), ["Arrowhead", "Relationship line"])
        self.assertEqual(what("- @pale"), ["Relationship line"])
        self.assertEqual(what("job @pale"), [])

    def test_a_shared_look_keeps_its_own_checks(self):
        extra = '[styles.pale]\nhead = "#eeeeee"\nlabel_colour = "#eeeeee"\n'
        text = 'a = job "A"\nb = job "B"\na - b "x" @pale\n'
        for form, heads in (("-", 0), ("->", 1)):
            found = [d.message for d in self.draw(text + key(f'{form} @pale "x"'), extra).diagnostics]
            self.assertEqual(sum(m.startswith("Arrowhead") for m in found) > 0, bool(heads))
            self.assertTrue(any(m.startswith("Label text") for m in found))

    def test_a_line_needs_a_width(self):
        found = self.fault(PAIR + key('-> @thin "x"'), "[styles.thin]\nstroke_width = 0\n")
        self.assertEqual((found.code, found.span.source.endswith("diagram.toml"), found.related[0].span.line),
                         (Code.CONFIG, True, 5))

    def test_malformed_provider_dash_is_reported(self):
        self.config.write_text(BASE, encoding="utf-8")
        config = load_config(self.config)
        registry = {**load_registry((), config), "dashed": MessageProvider((0,))}
        with self.assertRaises(DiagramError) as caught:
            resolve(parse(PAIR + key('-> notice "x"'), "t.diagram"), config, registry)
        found, = caught.exception.diagnostics
        self.assertEqual((found.code, found.span.line), (Code.PLUGIN, 5))

    def test_hand_built_diagram_without_styles(self):
        self.config.write_text(BASE, encoding="utf-8")
        config = load_config(self.config)
        registry = load_registry((), config)
        diagram = resolve(parse(PAIR + key('--> "x"', 'stage "y"'), "t.diagram"), config, registry)
        scene = layout.layout(dataclasses.replace(diagram, styles=None), config,
                              metrics.load_fonts(config), registry)
        self.assertEqual([e.words for e in scene.key.entries], ["dashed arrow", "frame (stage)"])

    def test_width_is_checked_before_layout(self):
        extra = "[styles.big]\nhead_size = 24\n"
        needs = self.draw('a = job "A"\n' + key(f'-> @big "{LONG}"'), extra).geometry.width
        with mock.patch.object(layout, "_layout_once", side_effect=AssertionError("laid out")):
            found = self.fault('a = job "A"\n' + key(f'-> @big "{LONG}"'), extra, width=needs - 1)
        self.assertEqual((found.code, found.span.line), (Code.WIDTH, 3))
        self.assertIn(f"measures {needs} px", found.message)


class SceneTest(unittest.TestCase):
    def test_roles_have_words(self):
        self.assertEqual(set(_key.WORDS), {Role.NODE, Role.TRANSIT, Role.CONTAINER})


del TitleBase  # not a test class of this module

if __name__ == "__main__":
    unittest.main()
