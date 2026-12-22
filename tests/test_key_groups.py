"""Text in the key: notes, terms and their meanings, and headed groups with
their two layouts, errors and description."""

from __future__ import annotations

import pickle
import unittest
import xml.etree.ElementTree as ET
from unittest import mock

from dsl_diagram import DiagramError, _bands, _key, layout, metrics
from dsl_diagram._diagnostics import Code, Stage
from dsl_diagram._scene import DrawRect, Rect, SceneKeyLine
from dsl_diagram.language import load_config, parse, resolve
from dsl_diagram.model import Direction
from dsl_diagram.providers import load_registry
from dsl_diagram.svg import describe
from tests.test_key import BASE, PAIR, ROW, STYLES, key
from tests.test_key import Base as KeyBase
from tests.test_title import LONG, SVG, ink

WIDE = ROW + 'a -> b "x"\nb --> c "y"\n'
GAP = _key.SAMPLE_GAP


def group(heading: str, *entries: str) -> tuple[str, ...]:
    """The lines of a group; ``heading`` includes its quotes and direction."""
    return (heading + " {", *("  " + entry for entry in entries), "}")


class Base(KeyBase):
    def band(self, *entries: str, text: str = WIDE, extra: str = "", **options):
        return self.draw(text + key(*entries), extra, **options).geometry.key

    def flow(self, width: int, *entries: str, extra: str = ""):
        """The key alone, for a drawing ``width`` wide."""
        self.config.write_text(BASE + extra, encoding="utf-8")
        config = load_config(self.config)
        registry = load_registry((), config)
        diagram = resolve(parse(WIDE + key(*entries), "t.diagram"), config, registry)
        fonts = metrics.load_fonts(config)
        scene = layout.layout(diagram, config, fonts, registry)
        return _key.flow_key(scene, diagram, diagram.styles, fonts, width)

    def inside(self, band, overhang: int = 1) -> None:
        """Nothing overlaps, everything is within the key, samples are clear
        of their labels and every text is within its own box. A text's width
        counts its left ink too, up to ``overhang`` before its start."""
        boxes = [e.rect for e in band.entries]
        for part in band.groups:
            left = min(t.x for t in part.heading)
            boxes.append(Rect(left, part.heading[0].y - 14, max(t.width for t in part.heading), 16))
            for entry in band.entries[part.start:part.stop]:
                self.assertTrue(part.rect.contains(entry.rect), (part.rect, entry.rect))
        for n, box in enumerate(boxes):
            self.assertTrue(band.rect.contains(box), (band.rect, box))
            for other in boxes[:n]:
                self.assertFalse(box.overlaps(other), (box, other))
        for entry in band.entries:
            left = entry.rect.left
            if isinstance(entry.sample, DrawRect):
                left = entry.sample.rect.right + GAP
            elif isinstance(entry.sample, SceneKeyLine):
                left = entry.sample.shaft[1][0] + GAP
            elif entry.term is not None:
                left = entry.term.x + entry.term.width - overhang + GAP
            for line in entry.label:
                self.assertGreaterEqual(line.x, left)
                self.assertLessEqual(line.x + line.width, entry.rect.right + overhang)


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


class ParseTest(Base):
    def entries(self, *lines: str):
        return parse(PAIR + key(*lines), "t.diagram").key

    def test_text_entries(self):
        block = self.entries('"All calls  use HTTPS"', '"PGN" "Portable Game Notation"', '-> "Request"')
        self.assertEqual([(e.term and e.term.display, e.label.display, e.arrow is None, e.kind)
                          for e in block.entries],
                         [(None, "All calls use HTTPS", True, None),
                          ("PGN", "Portable Game Notation", True, None), (None, "Request", False, None)])
        self.assertEqual(block.groups, ())

    def test_groups_keep_source_order(self):
        block = self.entries('-> "One"', *group('"Terms"', '"A" "B"', '"C" "D"'), '"Loose"',
                             *group('"Lines" down', '- "Two"'), *group('"More" across', 'job "Three"'))
        self.assertEqual([e.label.display for e in block.entries],
                         ["One", "B", "D", "Loose", "Two", "Three"])
        self.assertEqual([(g.heading.display, g.direction, g.start, g.stop) for g in block.groups],
                         [("Terms", Direction.ACROSS, 1, 3), ("Lines", Direction.DOWN, 4, 5),
                          ("More", Direction.ACROSS, 5, 6)])
        self.assertEqual((block.groups[0].span.line, block.groups[0].span.column), (6, 3))
        self.assertEqual(block.close_span.line, 17)

    def test_text_entry_errors(self):
        for entry, column, phrase, fix in (
                ('"A" "B" "C"', 11, "at most two", ""),
                ('"A" "B" "C" "D"', 11, "at most two", ""),
                ('"A" @s', 7, "takes no style", ""), ('"A" "B" @s', 11, "takes no style", ""),
                ('@s "A"', 3, "takes no style", ""), ('@s "A" "B"', 3, "takes no style", ""),
                ('"A" job', 7, "kind before the label", 'job "label"'),
                ('"A" ->', 7, "arrow before the label", '-> "label"'),
                ('"A" down', 7, "Expected {", '"Heading" down {'),
                ('-> "A" "B"', 10, "one label", ""), ('job "A" "B"', 11, "one label", ""),
                ('"" "B"', 3, "must not be blank", "")):
            with self.subTest(entry):
                self.syntax(PAIR + key(entry), 5, column, phrase, fix)

    def test_group_errors(self):
        for lines, line, column, phrase, fix in (
                (group('"A"'), 5, 3, "group must contain an entry", ""),
                (group('"A" @s', '"x"'), 5, 7, "takes no style", ""),
                (group('"A" down @s', '"x"'), 5, 12, "takes no style", ""),
                (group('"A" "B"', '"x"'), 5, 7, "one heading", ""),
                (group('"A" sideways', '"x"'), 5, 7, "across, down or {", ""),
                (('"A" { "x" }',), 5, 9, "end of the line after {", '"Heading" {'),
                (('"A" { "x"', '"y"', "}"), 5, 9, "end of the line after {", '"Heading" {'),
                (('"A" { }',), 5, 9, "end of the line after {", ""),
                (group('"A"', *group('"B"', '"x"'), '"y"'), 6, 5, "cannot hold another group", "}"),
                (group('group "A"', '"x"'), 5, 3, "holds entries only", '"Heading" {'),
                (group('"A"', *group('stage "S"', 'a = job "x"')), 6, 5, "holds entries only", ""),
                (group('"A"', '"x"', '"y" @s'), 7, 9, "takes no style", ""),
                (('"A" {', '"x" }'), 6, 7, "of a group goes on its own line", ""),
                (('"A" {', '"x"', "} }"), 7, 5, "end of statement", "")):
            with self.subTest(lines):
                text = PAIR + key(*lines)
                if lines[-1] == "} }":
                    text = text.removesuffix("}\n")
                self.syntax(text + 'c = job "C"\n', line, column, phrase, fix)

    def test_malformed_lines_keep_the_braces_paired(self):
        after = '}\nc = job "C"\n'
        self.syntax(PAIR + 'key {\n"A" { # one\n"x"\n}\n' + after, 5, 7, "Unexpected character '#'")
        self.syntax(PAIR + 'key {\n"A" {\n"x"\n} # end\n' + after, 7, 3, "Unexpected character '#'")

    def test_missing_brace_is_one_error(self):
        found = self.syntax(PAIR + 'key {\n"A" {\n"x"\n}\nc = job "C"\n', 4, 5, "Unmatched opening brace")
        self.assertIn("last group", found.fix)
        self.syntax(PAIR + 'key {\n"A" {\n"x"\n"B" {\n"y"\n}\n}\nc = job "C"\n', 7, 1,
                    "cannot hold another group", "}")

    def test_key_with_only_groups(self):
        self.assertEqual(len(self.band(*group('"A"', '"x"')).entries), 1)

    def test_older_records_unpickle(self):
        old = parse(PAIR + key('-> "x"'), "t.diagram").key
        del old.__dict__["groups"], old.entries[0].__dict__["term"]
        found = pickle.loads(pickle.dumps(old))
        self.assertEqual((found.groups, found.entries[0].term), ((), None))


# ---------------------------------------------------------------------------
# Layout
# ---------------------------------------------------------------------------


class TextTest(Base):
    def test_note_and_term(self):
        band = self.band('"PGN" "Portable Game Notation"', '"All calls use HTTPS"')
        term, note = band.entries
        self.assertEqual((term.sample, term.term.text, term.term.bold, term.term.size_px),
                         (None, "PGN", True, 14))
        self.assertEqual([(t.text, t.bold) for t in term.label], [("Portable Game Notation", False)])
        self.assertEqual(term.term.y, term.label[0].y)
        self.assertLessEqual(0, term.label[0].x - (term.term.x + term.term.width) - GAP, 2)
        self.assertEqual((note.sample, note.term, note.label[0].text), (None, None, "All calls use HTTPS"))
        self.assertEqual(note.rect.left - term.rect.right, _key.ENTRY_GAP)
        self.inside(band)

    def test_term_stays_on_one_line(self):
        band = self.flow(200, '"Portable Game Notation" "a text format for games"')
        entry, = band.entries
        self.assertEqual(entry.term.text, "Portable Game Notation")
        self.assertGreater(len(entry.label), 1)
        self.assertEqual(entry.term.y, entry.label[0].y)
        self.inside(band)

    def test_baselines_agree_with_tall_glyphs(self):
        base = BASE.replace("label_px = 14", "label_px = 72").replace("width = 900", "width = 3000")
        entry, = self.band('"\u00c5" "xxx"', base=base, text='a = job "A"\n').entries
        self.assertEqual(entry.term.y, entry.label[0].y)
        self.assertGreaterEqual(entry.rect.top, 0)
        entry, = self.band('"xxx" "\u00c5"', base=base, text='a = job "A"\n').entries
        self.assertEqual(entry.term.y, entry.label[0].y)

    def test_ink_stays_inside(self):
        """Bold glyphs that reach outside their advance too."""
        for size in (14, 72):
            base = BASE.replace("label_px = 14", f"label_px = {size}").replace("width = 900", "width = 3000")
            for term in ("jobs", "j", "f"):
                scene = self.draw('a = job "A"\n' + key(f'"{term}" "jolly"', *group('"jaw"', '"j"')),
                                  base=base).geometry
                fonts = metrics.load_fonts(load_config(self.config))
                entry = scene.key.entries[0]
                before, after = ink(fonts.bold, term, size)
                self.assertGreaterEqual(entry.term.x - before, entry.rect.left)
                early, _ = ink(fonts.regular, entry.label[0].text, size)
                self.assertGreaterEqual(entry.label[0].x - early, entry.term.x + after + GAP - 2)
                heading, = scene.key.groups[0].heading
                self.assertGreaterEqual(heading.x - ink(fonts.bold, "jaw", size)[0], 0)
                self.assertLessEqual(entry.label[0].x + ink(fonts.regular, "jolly", size)[1], entry.rect.right)
                self.inside(scene.key, overhang=3)


class GroupLayoutTest(Base):
    def test_blocks_stack_in_source_order(self):
        band = self.band('-> "One"', *group('"Terms"', '"A" "B"', '"C" "D"'), '"Loose"', '--> "Two"')
        one, a, c, loose, two = band.entries
        terms, = band.groups
        self.assertEqual(one.rect.top, band.rule.rect.bottom + _key.RULE_GAP)
        self.assertEqual(terms.rect.top - one.rect.bottom, _key.BLOCK_GAP)
        self.assertEqual(loose.rect.top - terms.rect.bottom, _key.BLOCK_GAP)
        self.assertEqual((a.rect.top, c.rect.left - a.rect.right), (c.rect.top, _key.ENTRY_GAP))
        self.assertEqual((loose.label[0].y, two.rect.left - loose.rect.right), (two.label[0].y, _key.ENTRY_GAP))
        line, = terms.heading
        self.assertEqual((line.text, line.bold, line.size_px, terms.text), ("Terms", True, 14, "Terms"))
        self.assertEqual(a.rect.top - terms.rect.top, 20 + _key.HEADING_GAP)
        self.assertEqual(band.rect.bottom, max(loose.rect.bottom, two.rect.bottom))
        self.assertEqual((_key.BLOCK_GAP, _key.HEADING_GAP, _key.ROW_GAP, _key.ENTRY_GAP), (16, 8, 8, 24))
        self.inside(band)

    def test_across_entries_flow_like_loose_ones(self):
        entries = [f'"T{n}" "meaning number {n}"' for n in range(6)] + ['-> "x"', 'job "y"']
        for width in (900, 400, 250):
            loose, grouped = self.flow(width, *entries), self.flow(width, *group('"H" across', *entries))
            dy = 20 + _key.HEADING_GAP
            self.assertEqual([e.rect.translate(0, dy) for e in loose.entries], [e.rect for e in grouped.entries])
            self.inside(grouped)

    def test_down_labels_line_up(self):
        band = self.band(*group('"Lines" down', '-> "Request"', 'job "Service"', '"PGN" "Notation"', '"A note"'))
        line, box, term, note = band.entries
        self.assertEqual({e.rect.left for e in band.entries}, {0})
        self.assertEqual(len({e.label[0].x for e in (line, box, term)}), 1)
        self.assertEqual(line.label[0].x, _key.SHAFT + 10 + GAP)  # after the widest sample
        self.assertEqual((note.label[0].x, box.sample.rect.left, term.term.x), (0, 0, term.term.x))
        for a, b in zip(band.entries, band.entries[1:]):
            self.assertEqual(b.rect.top - a.rect.bottom, _key.ROW_GAP)
        self.inside(band)

    def test_down_lines_share_one_start(self):
        """Letters that reach left of their start move the column, not a line."""
        many = "jaw Data " * 12
        for size in (14, 60):
            base = BASE.replace("label_px = 14", f"label_px = {size}").replace("width = 900", "width = 3000")
            band = self.band(*group('"T" down', '"X" "Data"', '"Y" "jobs"', f'-> "{many}"', '"jam"', '"Tea"'),
                             base=base)
            x, y, line, jam, tea = band.entries
            starts = {t.x for e in (x, y, line) for t in e.label}
            self.assertEqual(len(starts), 1, starts)
            self.assertGreater(len(line.label), 1)
            self.assertEqual(jam.label[0].x, tea.label[0].x)
            fonts = metrics.load_fonts(load_config(self.config))
            for entry in band.entries:
                clear = entry.rect.left
                if entry.term is not None:
                    clear = entry.term.x + ink(fonts.bold, entry.term.text, size)[1] + GAP
                elif entry.sample is not None:
                    clear = entry.sample.head[0][0] + GAP
                for text in entry.label:
                    before, after = ink(fonts.regular, text.text, size)
                    self.assertGreaterEqual(text.x - before, clear)
                    self.assertLessEqual(text.x + after, entry.rect.right)
            self.inside(band, overhang=4)

    def test_width_counts_the_shared_start(self):
        """A page as wide as the check asks for holds the group unchanged."""
        lines = group('"H" down', f'"T" "{LONG}"', '"Y" "jaw"')
        text = 'a = job "A"\n' + key(*lines)
        needs = self.draw(text).geometry.width
        self.assertEqual(self.draw(text, width=needs).geometry.width, needs)
        self.assertIn(f"measures {needs} px", self.fault(text, width=needs - 1).message)

    def test_a_wide_term_moves_every_label(self):
        band = self.band(*group('"T" down', '"Portable Game Notation" "x"', '-> "y"'))
        term, line = band.entries
        self.assertEqual(term.label[0].x, line.label[0].x)
        self.assertGreater(line.label[0].x, term.term.x + term.term.width)
        self.inside(band)

    def test_neighbouring_down_groups_share_a_row(self):
        groups = [group(f'"G{n}" down', '-> "one"', '-> "two"') for n in range(3)]
        lines = [line for g in groups for line in g]
        band = self.flow(900, *lines)
        for a, b in zip(band.groups, band.groups[1:]):
            self.assertEqual((b.rect.top, b.rect.left - a.rect.right), (a.rect.top, _key.ENTRY_GAP))
        self.inside(band)
        needs = band.groups[2].rect.right
        self.assertEqual(len({g.rect.top for g in self.flow(needs, *lines).groups}), 1)
        one, two, three = self.flow(needs - 1, *lines).groups
        self.assertEqual((one.rect.top, three.rect.left), (two.rect.top, 0))
        self.assertEqual(three.rect.top - max(one.rect.bottom, two.rect.bottom), _key.BLOCK_GAP)

    def test_a_row_is_as_tall_as_its_tallest_group(self):
        band = self.flow(900, *group('"A" down', '"1"', '"2"', '"3"'), *group('"B" down', '"1"'), '"Loose"')
        self.assertEqual(band.groups[0].rect.top, band.groups[1].rect.top)
        self.assertEqual(band.entries[-1].rect.top - band.groups[0].rect.bottom, _key.BLOCK_GAP)
        self.inside(band)

    def test_only_neighbours_share_a_row(self):
        down = group('"D" down', '"x"')
        for between in (('"Loose"',), group('"Across"', '"y"')):
            band = self.flow(900, *down, *between, *down)
            tops = [e.rect.top for e in band.entries]
            self.assertEqual(tops, sorted(set(tops)))
            self.assertEqual({e.rect.left for e in band.entries}, {0})
            self.inside(band)

    def test_a_wide_down_group_wraps_and_stands_alone(self):
        many = "several words " * 12
        band = self.flow(300, *group('"A" down', '"x"'), *group('"B" down', f'-> "{many}"', f'"{many}"'),
                         *group('"C" down', '"x"'))
        self.assertEqual([g.rect.left for g in band.groups], [0, 0, 0])
        self.assertEqual(len({g.rect.top for g in band.groups}), 3)
        self.assertGreater(len(band.entries[1].label), 1)
        self.assertEqual(len({t.x for t in band.entries[1].label}), 1)
        self.assertEqual(band.rect.width, 300)
        self.inside(band)

    def test_a_wrapped_down_group_fills_its_row(self):
        """Even when its lines end up much narrower than the page."""
        for lines in (group('"API" down', '"Process Process"'), group('"Process Process" down', '"X"')):
            band = self.flow(96, *lines, *group('"B" down', '"X"'))
            first, second = band.groups
            self.assertLess(first.rect.right + _key.ENTRY_GAP + second.rect.width, 96)
            self.assertEqual((second.rect.left, second.rect.top - first.rect.bottom), (0, _key.BLOCK_GAP))
            self.inside(band)

    def test_long_heading_wraps(self):
        many = "Several Words " * 6
        for direction in ("across", "down"):
            band = self.flow(200, *group(f'"{many}" {direction}', '"x"'))
            part, = band.groups
            self.assertGreater(len(part.heading), 1)
            last = part.heading[-1]
            self.assertEqual(band.entries[0].rect.top, part.rect.top + 20 * len(part.heading) + 8)
            self.assertLess(last.y, band.entries[0].rect.top)
            self.assertEqual(band.rect.width, 200)
            self.inside(band)

    def test_a_long_word_widens_the_page(self):
        for lines in (group(f'"is {LONG} so"', '"x"'), group('"H" down', f'"is {LONG} so"'),
                      group('"H" down', f'"{LONG}" "x"', '-> "y"'), (f'"{LONG}" "x"',)):
            with self.subTest(lines):
                text = 'a = job "A"\n' + key(*lines)
                scene = self.draw(text).geometry
                needs = scene.width
                self.assertGreater(needs, self.draw('a = job "A"\n').geometry.width)
                self.assertEqual((scene.key.rect.width, scene.key.rule.rect.width), (needs, needs))
                self.inside(scene.key)
                self.assertEqual(self.draw(text, width=needs).geometry.width, needs)
                with mock.patch.object(layout, "_layout_once", side_effect=AssertionError("laid out")):
                    self.assertIn(f"measures {needs} px", self.fault(text, width=needs - 1).message)

    def test_shift_and_geometry_key(self):
        scene = self.draw(PAIR + key('"PGN" "Notation"', *group('"H" down', '"x"', '- "y"'))).geometry
        moved = _bands.shift(scene, 3, 7)
        self.assertEqual(_bands.shift(moved, -3, -7), scene)
        self.assertEqual((moved.key.entries[0].term.x, moved.key.entries[0].term.y),
                         (scene.key.entries[0].term.x + 3, scene.key.entries[0].term.y + 7))
        self.assertEqual(moved.key.groups[0].rect, scene.key.groups[0].rect.translate(3, 7))
        self.assertEqual(moved.key.groups[0].heading[0].x, scene.key.groups[0].heading[0].x + 3)
        hash(scene.geometry_key())
        keys = {self.draw(PAIR + key(*lines)).geometry.geometry_key()
                for lines in (('"A" "x"',), ('"B" "x"',), group('"A"', '"x"'), group('"B"', '"x"'))}
        self.assertEqual(len(keys), 4)


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class ErrorTest(Base):
    def at(self, lines, code, line, column, **options):
        with mock.patch.object(layout, "_layout_once", side_effect=AssertionError("laid out")):
            found = self.fault(PAIR + key(*lines), **options)
        self.assertEqual((found.code, found.span.line, found.span.column), (code, line, column), str(found))
        return found

    def test_missing_glyph_points_at_the_character(self):
        for lines, line, column, face in (
                (('"A \u4e2d"',), 5, 6, "Lato ("), (('"A \u4e2d" "x"',), 5, 6, "Lato Bold"),
                (('"A" "x \u4e2d"',), 5, 10, "Lato ("), (group('"A \u4e2d"', '"x"'), 5, 6, "Lato Bold"),
                (group('"A" down', '"x"', '"y \u4e2d" "z"'), 7, 8, "Lato Bold")):
            with self.subTest(lines):
                self.assertIn(face, self.at(lines, Code.GLYPH, line, column).message)

    def test_width_points_at_the_entry_or_heading(self):
        found = self.at(group(f'"is {LONG}"', '"x"'), Code.WIDTH, 5, 3, width=200)
        self.assertEqual(found.stage, Stage.LAYOUT)
        self.assertIn(f"the key heading with the word '{LONG}'", found.message)
        self.assertIn("label_px", found.fix)
        found = self.at((f'"{LONG}" "x"',), Code.WIDTH, 5, 3, width=200)
        self.assertIn(f"the term '{LONG}'", found.message)
        self.assertIn("shorten the term", found.fix)
        self.at(('"Ok"', f'"is {LONG}"'), Code.WIDTH, 6, 3, width=150)

    def test_width_counts_the_aligned_labels(self):
        lines = group('"H" down', '-> "WWWWWWWWWW"', '"Portable Game" "x"')
        self.draw(PAIR + key(*lines[1:-1]), width=220)
        found = self.at(lines, Code.WIDTH, 6, 5, width=220)
        self.assertEqual([r.span.line for r in found.related if r.span.source == "t.diagram"], [7])

    def test_width_advice_names_what_sets_the_column(self):
        def fault(*entries, width=155):
            return self.fault(PAIR + key(*group('"H" down', *entries)), width=width)

        found = fault('"Very long term" "i"', '"Q" "WiderWord"')
        self.assertIn("the word 'WiderWord' after the term 'Very long term' measures", found.message)
        self.assertNotIn("'Q'", str(found))
        self.assertIn("shorten the term 'Very long term' or the word", found.fix)
        found = fault('"Q" "i"', '"Very long term" "WiderWord"')
        self.assertIn("the term 'Very long term' and the word 'WiderWord' measures", found.message)
        self.assertIn("shorten the term or the word", found.fix)
        found = fault('-> "Go"', '"Q" "WiderWordHere"')
        self.assertIn("the word 'WiderWordHere' after the sample of 'Go' measures", found.message)
        self.assertIn("shorten the word,", found.fix)
        self.assertNotIn("term", found.fix)
        # Shortening one of two equally wide terms would not help.
        found = fault('"Very long term" "i"', '"Very long term" "WiderWord"')
        self.assertIn("shorten the word,", found.fix)
        self.assertEqual([r.span.line for r in found.related if r.span.source == "t.diagram"], [6])

    def test_kinds_and_styles_are_checked_in_groups(self):
        for entry, code, column in (('nope "x"', Code.KIND, 5), ('job @nope "x"', Code.UNKNOWN, 9),
                                    ('-> job "x"', Code.ROLE, 8)):
            self.at(group('"H"', entry), code, 6, column)


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------


class OutputTest(Base):
    def test_description(self):
        def said(*lines):
            return describe(self.draw('a = job "A"\n' + key(*lines), STYLES).geometry)
        self.assertEqual(said(*group('"Terms"', '"PGN" "Portable Game Notation"'), '"All calls use HTTPS."'),
                         "Key: Terms. PGN: Portable Game Notation. All calls use HTTPS.")
        self.assertEqual(said('"PGN" "Notation"', *group('"Lines" down', '-> "Request"', '-- "Shared"')),
                         "Key: PGN: Notation. Lines. Solid arrow: Request. Dashed line: Shared.")
        self.assertEqual(said('"Is it?"', 'job "Service"'), "Key: Is it? Box (job): Service.")
        self.assertEqual(said('-> "Request"'), "Key: solid arrow: Request.")

    def test_svg_text_in_reading_order(self):
        result = self.draw('a = job "A"\n' + key('"Note & <b>"', *group('"Terms"', '"PGN" "Portable"', 'job "Job"')))
        found = [e for e in ET.fromstring(result.svg).iter(f"{SVG}text")
                 if "diagram-key" in e.get("class").split()]
        self.assertEqual([(e.text, e.get("font-weight")) for e in found],
                         [("Note & <b>", "400"), ("Terms", "700"), ("PGN", "700"), ("Portable", "400"),
                          ("Job", "400")])
        look = result.geometry.key.look
        self.assertTrue(all(f"k{look}" in e.get("class").split() for e in found))

    def test_text_only_key(self):
        scene = self.draw('a = job "A"\n' + key('"Note"')).geometry
        self.assertEqual(len(scene.looks), 2)
        self.assertEqual(scene.key.rect.bottom, scene.height)


del KeyBase  # not a test class of this module

if __name__ == "__main__":
    unittest.main()
