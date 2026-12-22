"""Grammar, resolution and project configuration (spec A, B, G, K)."""

from __future__ import annotations

import pickle
import tempfile
import unittest
from pathlib import Path

from dsl_diagram import language
from dsl_diagram._lexical import is_identifier
from dsl_diagram._placement import placement_issue
from dsl_diagram.language import load_config, parse, resolve
from dsl_diagram.model import (
    Code,
    DiagramError,
    Direction,
    Element,
    Frame,
    Role,
    Span,
    Text,
)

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


class PlacementPrecedence(Base):
    """Resolution reports one PLACEMENT per statement: across, then the shared
    rule's first_leaf, earlier and anchored."""

    def placement(self, text: str):
        found = [d for d in self.fails(text) if d.code is Code.PLACEMENT]
        self.assertEqual(len(found), 1, found)
        return found[0]

    def test_across_before_first_leaf(self):
        d = self.placement('a = component "A"\nlayer "L" across {\n b = component "B"\n'
                           ' c = component "C"\n}\nc under a\n')
        self.assertIn("across frame", d.message)

    def test_first_leaf_before_earlier(self):
        d = self.placement('layer "L" {\n a = component "A"\n c = component "C"\n}\n'
                           'b = component "B"\nc under b\n')
        self.assertIn("not the first leaf", d.message)
        self.assertEqual(d.related[0].span.start, (3, 2))

    def test_earlier_before_anchored(self):
        d = self.placement('a = component "A"\nb = component "B"\nb under a\nb under b\n')
        self.assertEqual((d.span.line, d.message),
                         (4, "The anchor must be in an earlier root item."))

    def test_duplicate_child_uses_first_declaration(self):
        diagnostics = self.fails('a = component "A"\nb = component "B"\nlayer "L" {\n'
                                 ' a = component "Again"\n c = component "C"\n}\na under b\n')
        self.assertEqual([(d.code, d.span.line) for d in diagnostics],
                         [(Code.DUPLICATE, 4), (Code.PLACEMENT, 7)])
        self.assertIn("earlier root item", diagnostics[1].message)

    def test_duplicate_first_leaf_of_later_item(self):
        diagnostics = self.fails('a = component "A"\nlayer "L" {\n b = component "B"\n'
                                 ' c = component "C"\n}\nlayer "M" {\n b = component "Again"\n'
                                 ' d = component "D"\n}\nb under a\n')
        self.assertEqual([d.code for d in diagnostics], [Code.DUPLICATE])


def _leaf(ident: str) -> Element:
    span = Span("t.diagram", 1, 1, 1, 2)
    return Element(ident, "component", "box", Role.NODE, Text("T", "T", span), (),
                   span, span, span)


class PlacementRule(unittest.TestCase):
    """The shared rule layout also applies to directly built diagrams."""

    def test_leaf_item(self):
        self.assertIsNone(placement_issue(_leaf("b"), "b", 1, 0, anchored=False))
        self.assertEqual(placement_issue(_leaf("b"), "c", 1, 0, anchored=False), "first_leaf")

    def test_walks_nested_frames_to_first_leaf(self):
        inner = Frame((1, 0), Direction.DOWN, (_leaf("b"), _leaf("c")))
        item = Frame((1,), Direction.DOWN, (inner, _leaf("d")))
        self.assertIsNone(placement_issue(item, "b", 1, 0, anchored=False))
        for child in ("c", "d"):
            self.assertEqual(placement_issue(item, child, 1, 0, anchored=False), "first_leaf")

    def test_precedence(self):
        item = Frame((1,), Direction.DOWN, (_leaf("b"), _leaf("c")))
        cases = [
            ("c", 1, True, "first_leaf"),  # every rule broken
            ("b", 1, True, "earlier"),  # same item, already anchored
            ("b", 2, True, "earlier"),  # later item, already anchored
            ("b", 0, True, "anchored"),
            ("b", 0, False, None),
        ]
        for child, anchor_index, anchored, issue in cases:
            with self.subTest(child=child, anchor_index=anchor_index, anchored=anchored):
                self.assertEqual(placement_issue(item, child, 1, anchor_index,
                                                 anchored=anchored), issue)


class LanguageApi(unittest.TestCase):
    def test_public_names(self):
        self.assertEqual(sorted(language.__all__),
                         ["Document", "RESERVED", "load_config", "parse", "resolve"])
        self.assertEqual(language.RESERVED, frozenset({"via", "under", "across", "down"}))
        self.assertEqual(language.DEFAULT_MESSAGE_KIND, "call")

    def test_document_keeps_parsed_record_names(self):
        document = parse(SMALL + "b under a\n", "small.diagram")
        self.assertEqual(language.Document.__annotations__["root"], "_Block")
        self.assertIsInstance(document.root, language._Block)
        self.assertIsInstance(document.root.children[0], language._Decl)
        self.assertIsInstance(document.root.children[0].id, language._Token)
        self.assertIsInstance(document.messages[0], language._MessageStmt)
        self.assertIsInstance(document.placements[0], language._PlacementStmt)

    def test_document_pickles(self):
        document = parse(SMALL, "small.diagram")
        self.assertEqual(pickle.loads(pickle.dumps(document)), document)

    def test_identifier_rule_matches_scanner(self):
        for text in ("a", "_a1", "A_b9", "1a", "a-b", "é", "via", "a b"):
            with self.subTest(text=text):
                try:
                    parse(f'{text} = component "A"\n', "id.diagram")
                    parsed = True
                except DiagramError:
                    parsed = False
                self.assertEqual(is_identifier(text), parsed)
        self.assertFalse(is_identifier(""))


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
        self.assertSyntax('a + b "go"\n', 1, 3)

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

    def test_quoted_key_loads_without_spans(self):
        config, _ = self.load_text(self.mutate({14: '"port" = "elbow.transit"'}))
        self.assertEqual(config.kinds["port"], "elbow.transit")
        self.assertNotIn("kinds.port", config.key_spans)
        self.assertNotIn("kinds.port", config.value_spans)
        self.assertIn("kinds.layer", config.key_spans)

    def test_build_fixture(self):
        config = load_config(BUILD)
        self.assertEqual((config.width, config.numbered, config.wrap_px), (360, False, 140))
        self.assertEqual(set(config.kinds), {"job", "artifact", "call"})

    def test_numbering_is_optional_and_off_by_default(self):
        rows = self.original()
        self.assertEqual(rows[1], "numbered = true")
        del rows[1]
        config, _ = self.load_text("\n".join(rows) + "\n")
        self.assertIs(config.numbered, False)
        self.assertNotIn("numbered", config.key_spans)
        config, _ = self.load_text(self.mutate())
        self.assertIs(config.numbered, True)

    def test_other_scalars_stay_required(self):
        d = self.fails("\n".join(self.original()[1:]) + "\n")
        self.assertEqual((d.code, d.message), (Code.CONFIG, "Missing required key 'width'."))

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
