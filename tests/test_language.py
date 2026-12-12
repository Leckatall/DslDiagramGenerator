"""Grammar, resolution and project configuration (spec A, B, G, K)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from dsl_diagram.language import load_config, parse, resolve
from dsl_diagram.model import Code, DiagramError, Direction, Role, Span

EXAMPLES = Path(__file__).resolve().parent.parent / "docs" / "examples"
CHESS = EXAMPLES / "chess.toml"
BUILD = EXAMPLES / "build.toml"
SMALL = 'a = component "A"\nb = component "B"\na -> b "go"\n'


class _Fake:
    def __init__(self, role: Role):
        self.role = role


REGISTRY = {
    "box": _Fake(Role.NODE),
    "frame": _Fake(Role.CONTAINER),
    "solid": _Fake(Role.MESSAGE),
    "dashed": _Fake(Role.MESSAGE),
    "elbow.transit": _Fake(Role.TRANSIT),
}


def lines(text: str, replace: dict[int, str] | None = None,
          append: str | None = None) -> str:
    rows = text.splitlines()
    for number, row in (replace or {}).items():
        rows[number - 1] = row
    if append is not None:
        rows.append(append)
    return "\n".join(rows) + "\n"


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.chess = load_config(CHESS)

    def build(self, text: str, source: str = "small.diagram", config=None):
        return resolve(parse(text, source), config or self.chess, REGISTRY)

    def fails(self, text: str, source: str = "small.diagram", config=None):
        with self.assertRaises(DiagramError) as caught:
            self.build(text, source, config)
        return caught.exception.diagnostics

    def assertAt(self, diagnostics, code: Code, line: int, column: int):
        first = diagnostics[0]
        self.assertEqual((first.code, first.span.line, first.span.column),
                         (code, line, column), str(first))
        self.assertTrue(first.fix, "a diagnostic suggests a fix")
        return first


class PositiveSources(Base):
    def test_opening_example(self):
        text = (EXAMPLES / "opening.diagram").read_text(encoding="utf-8")
        diagram = self.build(text, "opening.diagram")
        self.assertEqual([e.id for e in diagram.elements],
                         ["explore", "session", "results", "port", "vm",
                          "table", "adapter"])
        app = diagram.frame((0,))
        self.assertEqual((app.direction, app.title.display, app.provider),
                         (Direction.ACROSS, "App", "frame"))
        self.assertEqual(diagram.frame((0, 1)).direction, Direction.DOWN)
        self.assertEqual(diagram.element("results").parent, (0, 1))
        self.assertEqual(diagram.element("port").role, Role.TRANSIT)
        e3 = diagram.messages[2]
        self.assertEqual((e3.key, e3.source, e3.target, e3.via, e3.kind, e3.provider),
                         (3, "results", "adapter", "port", "call", "solid"))
        self.assertEqual(e3.span.line, 21)
        self.assertEqual(e3.span.column, 1)
        self.assertIsNone(e3.kind_span)
        e4 = diagram.messages[3]
        self.assertEqual((e4.kind, e4.provider), ("notification", "dashed"))
        self.assertEqual([m.key for m in diagram.messages], list(range(1, 8)))
        self.assertEqual([(p.child, p.anchor) for p in diagram.placements],
                         [("vm", "explore"), ("adapter", "port")])

    def test_spans_exact(self):
        diagram = self.build('x = component "A  b "\nx -> y "go" via p\n'
                             'y = component "B"\np = port "P"\n')
        element = diagram.element("x")
        self.assertEqual(element.span, Span("small.diagram", 1, 1, 1, 22))
        self.assertEqual(element.id_span, Span("small.diagram", 1, 1, 1, 2))
        self.assertEqual(element.kind_span, Span("small.diagram", 1, 5, 1, 14))
        self.assertEqual(element.title.span, Span("small.diagram", 1, 15, 1, 22))
        self.assertEqual((element.title.raw, element.title.display), ("A  b ", "A b"))
        message = diagram.messages[0]
        self.assertEqual(message.target_span, Span("small.diagram", 2, 6, 2, 7))
        self.assertEqual(message.via_span, Span("small.diagram", 2, 17, 2, 18))

    def test_build_example(self):
        config = load_config(BUILD)
        text = (EXAMPLES / "build.diagram").read_text(encoding="utf-8")
        diagram = self.build(text, "build.diagram", config)
        self.assertEqual([e.provider for e in diagram.elements], ["box", "box"])

    def test_crlf_tabs_and_indentation_preserve_model(self):
        crlf = self.build(SMALL.replace("\n", "\r\n"))
        lf = self.build(SMALL)
        self.assertEqual(crlf, lf)
        indented = self.build("\t  " + SMALL.replace("\n", "\n\t \t").rstrip("\t "))
        self.assertEqual([m.label.raw for m in indented.messages], ["go"])
        self.assertEqual(indented.element("a").span.column, 4)

    def test_forward_reference_and_repeated_titles(self):
        diagram = self.build('a -> b "go"\na = component "A"\nb = component "A"\n')
        self.assertEqual([e.id for e in diagram.elements], ["a", "b"])
        self.assertEqual(diagram.messages[0].key, 1)

    def test_escapes(self):
        diagram = self.build(lines(SMALL, {3: r'a -> b "say \"hi\" at C:\\tmp"'}))
        self.assertEqual(diagram.messages[0].label.raw, 'say "hi" at C:\\tmp')

    def test_case_sensitive_rename(self):
        self.build('A = component "A"\nb = component "B"\nA -> b "go"\n')
        diagnostics = self.fails('A = component "A"\nb = component "B"\na -> b "go"\n')
        self.assertAt(diagnostics, Code.UNKNOWN, 3, 1)

    def test_kind_namespace_separate_from_ids(self):
        diagram = self.build('port = port "P"\nlayer = component "L"\n')
        self.assertEqual(diagram.element("port").role, Role.TRANSIT)

    def test_message_order_alone_assigns_ordinals(self):
        text = 'a = component "A"\nb = component "B"\na -> b "one"\nb -> a "two"\n'
        swapped_decls = 'b = component "B"\na = component "A"\na -> b "one"\nb -> a "two"\n'
        swapped_msgs = 'a = component "A"\nb = component "B"\nb -> a "two"\na -> b "one"\n'
        labels = lambda t: [(m.key, m.label.raw) for m in self.build(t).messages]
        self.assertEqual(labels(text), [(1, "one"), (2, "two")])
        self.assertEqual(labels(swapped_decls), [(1, "one"), (2, "two")])
        self.assertEqual(labels(swapped_msgs), [(1, "two"), (2, "one")])

    def test_alias_from_config(self):
        config = load_config(BUILD)
        aliased = type(config)(**{**config.__dict__,
                                  "kinds": {**config.kinds, "package": "box"}})
        diagram = self.build('source = job "Compile"\noutput = package "CLI & SDK"\n'
                             'source -> output "emit \\"a<b\\""\n', config=aliased)
        self.assertEqual(diagram.element("output").title.raw, "CLI & SDK")
        self.assertEqual(diagram.messages[0].label.raw, 'emit "a<b"')

    def test_valid_placement(self):
        text = ('layer "Top" across {\n a = component "A"\n p = port "P"\n}\n'
                'layer "Low" {\n b = component "B"\n}\nb under p\n')
        self.assertEqual(self.build(text).placements[0].anchor, "p")


class NegativeSources(Base):
    """errors.md, source and resolution table."""

    def test_id_starts_with_digit(self):
        self.assertAt(self.fails(lines(SMALL, {1: '1a = component "A"'})), Code.SYNTAX, 1, 1)

    def test_invalid_escape(self):
        self.assertAt(self.fails(lines(SMALL, {1: r'a = component "bad\q"'})), Code.ESCAPE, 1, 19)

    def test_duplicate(self):
        d = self.assertAt(self.fails(lines(SMALL, {2: 'a = component "B"'})), Code.DUPLICATE, 2, 1)
        self.assertEqual(d.related[0].span.start, (1, 1))

    def test_unknown_node_kind(self):
        self.assertAt(self.fails(lines(SMALL, {2: 'b = widget "B"'})), Code.KIND, 2, 5)

    def test_unknown_message_kind(self):
        self.assertAt(self.fails(lines(SMALL, {3: 'a -> b "go" bogus'})), Code.KIND, 3, 13)

    def test_frame_kind_as_element(self):
        self.assertAt(self.fails(lines(SMALL, {2: 'b = group "B"'})), Code.ROLE, 2, 5)

    def test_unknown_reference(self):
        self.assertAt(self.fails(lines(SMALL, {3: 'a -> c "go"'})), Code.UNKNOWN, 3, 6)

    def test_self_edge(self):
        self.assertAt(self.fails(lines(SMALL, {3: 'a -> a "go"'})), Code.ENDPOINT, 3, 6)

    def test_transit_endpoint(self):
        self.assertAt(self.fails(lines(SMALL, {2: 'b = port "B"'})), Code.ENDPOINT, 3, 6)

    def test_via_not_transit(self):
        self.assertAt(self.fails(lines(SMALL, {3: 'a -> b "go" via a'})), Code.TRANSIT, 3, 17)

    def test_anchor_not_earlier(self):
        d = self.assertAt(self.fails(lines(SMALL, append="a under b")), Code.PLACEMENT, 4, 1)
        self.assertEqual(d.related[0].span.start, (2, 1))

    def test_import_statement(self):
        self.assertAt(self.fails(lines(SMALL, append='import "plugin"')), Code.SYNTAX, 4, 1)

    def test_second_anchor(self):
        text = ('a = component "A"\nb = component "B"\nc = component "C"\n'
                'c under a\nc under b\n')
        d = self.assertAt(self.fails(text), Code.PLACEMENT, 5, 1)
        self.assertEqual(d.related[0].span.start, (4, 1))

    def test_child_not_first_leaf(self):
        text = 'a = component "A"\nlayer "L" {\n b = component "B"\n c = component "C"\n}\nc under a\n'
        self.assertAt(self.fails(text), Code.PLACEMENT, 6, 1)

    def test_child_in_across_item(self):
        text = 'a = component "A"\nlayer "L" across {\n b = component "B"\n}\nb under a\n'
        self.assertAt(self.fails(text), Code.PLACEMENT, 5, 1)

    def test_message_kind_used_as_element(self):
        self.assertAt(self.fails(lines(SMALL, {2: 'b = call "B"'})), Code.ROLE, 2, 5)

    def test_box_kind_cannot_open_frame(self):
        self.assertAt(self.fails('component "X" {\n a = component "A"\n}\n'), Code.ROLE, 1, 1)


class Malformed(Base):
    def assertSyntax(self, text, line, column):
        self.assertAt(self.fails(text), Code.SYNTAX, line, column)

    def test_unmatched_close(self):
        self.assertSyntax(SMALL + "}\n", 4, 1)

    def test_unclosed_opener(self):
        self.assertSyntax('layer "L" {\n a = component "A"\n', 1, 11)

    def test_empty_frame(self):
        self.assertSyntax('layer "L" {\n}\n', 1, 1)

    def test_message_inside_frame(self):
        self.assertSyntax('layer "L" {\n a = component "A"\n b = component "B"\n a -> b "x"\n}\n', 4, 2)

    def test_reserved_id(self):
        self.assertSyntax('via = component "A"\n', 1, 1)

    def test_blank_string(self):
        self.assertSyntax('a = component "   "\n', 1, 15)

    def test_unterminated_string(self):
        self.assertSyntax('a = component "A\n', 1, 15)

    def test_control_character(self):
        self.assertSyntax('a = component "A\x07"\n', 1, 17)

    def test_two_statements_on_one_line(self):
        self.assertSyntax('a = component "A" b = component "B"\n', 1, 19)

    def test_bad_punctuation(self):
        self.assertSyntax('a - b "go"\n', 1, 3)

    def test_empty_input(self):
        self.assertSyntax("\n\n", 1, 1)

    def test_errors_sorted_by_position(self):
        diagnostics = self.fails('a = component "\\x"\n1b = component "B"\n')
        self.assertEqual([(d.code, d.span.line) for d in diagnostics],
                         [(Code.ESCAPE, 1), (Code.SYNTAX, 2)])

    def test_parse_errors_suppress_resolution(self):
        diagnostics = self.fails('1a = component "A"\na -> zz "go"\n')
        self.assertEqual([d.code for d in diagnostics], [Code.SYNTAX])


class Config(unittest.TestCase):
    def load_text(self, text: str):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "chess.toml"
            path.write_text(text, encoding="utf-8")
            return load_config(path), path

    def fails(self, text: str):
        with self.assertRaises(DiagramError) as caught:
            self.load_text(text)
        return caught.exception.diagnostics[0]

    def original(self) -> list[str]:
        return CHESS.read_text(encoding="utf-8").splitlines()

    def mutate(self, replace=None, insert=None) -> str:
        rows = self.original()
        for number, row in (replace or {}).items():
            rows[number - 1] = row
        for number, row in sorted((insert or {}).items(), reverse=True):
            rows.insert(number - 1, row)
        return "\n".join(rows) + "\n"

    def test_chess_fixture(self):
        config = load_config(CHESS)
        self.assertEqual((config.width, config.numbered, config.font), (693, True, "Arial"))
        self.assertEqual(config.regular, CHESS.parent / "fonts" / "arial.ttf")
        self.assertEqual(config.bold, CHESS.parent / "fonts" / "arialbd.ttf")
        self.assertEqual(config.kinds["port"], "elbow.transit")
        self.assertEqual(config.light.paper, "#ffffff")
        self.assertEqual(config.dark.line, "#a4d6ff")
        self.assertEqual(config.key_spans["width"].start, (1, 1))
        self.assertEqual(config.key_spans["kinds.port"].start, (14, 1))
        self.assertEqual(config.value_spans["kinds.port"].start, (14, 9))
        self.assertEqual(config.value_spans["regular"].start, (4, 12))

    def test_build_fixture(self):
        config = load_config(BUILD)
        self.assertEqual((config.width, config.numbered, config.wrap_px), (360, False, 140))
        self.assertEqual(set(config.kinds), {"job", "artifact", "call"})

    def test_font_paths_relative_to_project(self):
        config, path = self.load_text(CHESS.read_text(encoding="utf-8"))
        self.assertEqual(config.regular, path.parent / "fonts" / "arial.ttf")

    def test_missing_file(self):
        with self.assertRaises(DiagramError) as caught:
            load_config(EXAMPLES / "absent.toml")
        d = caught.exception.diagnostics[0]
        self.assertEqual(d.code, Code.CONFIG)
        self.assertIn("absent.toml", d.message)
        self.assertEqual(caught.exception.exit_status, 2)

    def test_width_zero(self):
        d = self.fails(self.mutate({1: "width = 0"}))
        self.assertEqual((d.code, d.span.line, d.span.column), (Code.CONFIG, 1, 1))

    def test_duplicate_key(self):
        d = self.fails(self.mutate(insert={15: 'port = "box"'}))
        self.assertEqual((d.code, d.span.line, d.span.column), (Code.CONFIG, 15, 1))
        self.assertEqual(d.related[0].span.start, (14, 1))

    def assertConfigError(self, text: str, line: int):
        d = self.fails(text)
        self.assertEqual((d.code, d.span.line), (Code.CONFIG, line), str(d))

    def test_rejections(self):
        cases = {
            "unknown key": (self.mutate(insert={9: "extra = 1"}), 9),
            "bool width": (self.mutate({1: "width = true"}), 1),
            "float size": (self.mutate({6: "title_px = 16.0"}), 6),
            "string numbered": (self.mutate({2: 'numbered = "yes"'}), 2),
            "blank font": (self.mutate({3: 'font = "  "'}), 3),
            "bad colour": (self.mutate({19: 'paper = "#fff"'}), 19),
            "extra palette key": (self.mutate(insert={23: 'accent = "#000000"'}), 23),
            "missing palette key": (self.mutate({28: ""}), 24),
            "bad alias": (self.mutate({11: 'via = "frame"'}), 11),
            "blank provider": (self.mutate({11: 'layer = ""'}), 11),
            "invalid toml": (self.mutate({1: "width = = 3"}), 1),
        }
        for name, (text, line) in cases.items():
            with self.subTest(name):
                self.assertConfigError(text, line)

    def test_missing_scalar_and_tables(self):
        self.assertConfigError(self.mutate({8: ""}), 1)
        rows = self.original()
        no_dark = "\n".join(rows[:23]) + "\n"
        self.assertConfigError(no_dark, 1)
        empty_kinds = "\n".join(rows[:10] + rows[17:]) + "\n"
        self.assertConfigError(empty_kinds, 10)


if __name__ == "__main__":
    unittest.main()
