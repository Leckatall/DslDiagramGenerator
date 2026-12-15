"""C2 content fields and @style grammar (G03): accepted forms, spans,
contextual words, diagnostics and the D22 parse fixes."""

from __future__ import annotations

import pickle
import unittest
from pathlib import Path

from dsl_diagram.language import load_config, parse, resolve
from dsl_diagram.model import Code, DiagramError, Role, Span, Stage

BUILD = Path(__file__).resolve().parent.parent / "docs" / "examples" / "build.toml"


class _Fake:
    def __init__(self, role: Role, capabilities=frozenset({"content", "styles"})):
        self.role = role
        self.capabilities = capabilities


REGISTRY = {
    "box": _Fake(Role.NODE),
    "frame": _Fake(Role.CONTAINER, frozenset({"styles"})),
    "solid": _Fake(Role.MESSAGE),
    "dashed": _Fake(Role.MESSAGE),
    "elbow.transit": _Fake(Role.TRANSIT),
    "acme.gate": _Fake(Role.TRANSIT, frozenset()),
}


def sp(line: int, column: int, end: int, source: str = "t.diagram") -> Span:
    return Span(source, line, column, line, end)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base = load_config(BUILD)
        kinds = {**base.kinds, "port": "elbow.transit", "gate": "acme.gate", "s": "frame",
                 "type": "box"}
        cls.config = type(base)(**{**base.__dict__, "kinds": kinds})

    def resolved(self, text: str):
        return resolve(parse(text, "t.diagram"), self.config, REGISTRY)

    def fails(self, text: str, code: Code, span: Span, resolve_stage: bool = False):
        with self.assertRaises(DiagramError) as caught:
            if resolve_stage:
                self.resolved(text)
            else:
                parse(text, "t.diagram")
        d = caught.exception.diagnostics[0]
        self.assertEqual((d.code, d.span), (code, span), d.message)
        return d


class AcceptedForms(Base):
    def element(self, line: str):
        return self.resolved(line + "\n").elements[0]

    def test_five_node_spellings(self):
        cases = [
            ('x = job "T"', None, None),
            ('x = job "T" "D"', ("D", 13, 16), None),
            ('x = job "T" "D" "Ty"', ("D", 13, 16), ("Ty", 17, 21)),
            ('x = job "T" type "Ty"', None, ("Ty", 18, 22)),
            ('x = job "T" "D" type "Ty"', ("D", 13, 16), ("Ty", 22, 26)),
        ]
        for line, description, type_ in cases:
            with self.subTest(line):
                e = self.element(line)
                self.assertIsNone(e.subtitle)
                self.assertEqual(e.span, sp(1, 1, len(line) + 1))
                for got, want in ((e.description, description), (e.type, type_)):
                    if want is None:
                        self.assertIsNone(got)
                    else:
                        self.assertEqual((got.raw, got.span), (want[0], sp(1, want[1], want[2])))

    def test_transit_subtitle(self):
        e = self.element('p = port "Explorer" "App-owned port"')
        self.assertEqual(e.role, Role.TRANSIT)
        self.assertEqual((e.subtitle.display, e.subtitle.span),
                         ("App-owned port", sp(1, 21, 37)))
        self.assertIsNone(e.description)

    def test_style_tokens_and_spans(self):
        doc = parse('stage "S" across @grp {\n  a = job "A" "D" type "T" @hi\n}\n'
                    'a -> b "go" call via q @edge\n', "t.diagram")
        block = doc.root.children[0]
        self.assertEqual((block.style.value, block.style.span), ("grp", sp(1, 18, 22)))
        decl = block.children[0]
        self.assertEqual((decl.style.value, decl.style.span), ("hi", sp(2, 28, 31)))
        self.assertEqual(decl.type_span, sp(2, 19, 27))
        message = doc.messages[0]
        self.assertEqual((message.kind.value, message.via.value), ("call", "q"))
        self.assertEqual((message.style.value, message.style.span), ("edge", sp(4, 24, 29)))
        self.assertEqual(message.span, sp(4, 1, 29))

    def test_crlf_tabs_keep_columns(self):
        lf = parse('x = job "T" "D" @hi\n', "t.diagram").root.children[0]
        crlf = parse('\tx = job "T" "D" @hi\r\n', "t.diagram").root.children[0]
        self.assertEqual(crlf.extra[0].span, sp(1, 14, 17))
        self.assertEqual(lf.extra[0].span, sp(1, 13, 16))
        self.assertEqual(crlf.style.span, sp(1, 18, 21))

    def test_contextual_words_keep_meaning(self):
        d = self.resolved('type = job "T"\nx = type "U"\ny = job "user@host"\n'
                          'x -> y "l" call\n')
        self.assertEqual([e.id for e in d.elements], ["type", "x", "y"])
        self.assertEqual(d.elements[1].kind, "type")
        self.assertEqual(d.elements[2].title.raw, "user@host")
        doc = parse('a = job "A"\nb = job "B"\na -> b "l" type\n', "t.diagram")
        self.assertEqual(doc.messages[0].kind.value, "type")

    def test_escapes_in_description(self):
        e = self.element('x = job "T" "a \\"b\\" \\\\ c"')
        self.assertEqual(e.description.raw, 'a "b" \\ c')

    def test_old_inputs_have_no_new_fields(self):
        d = self.resolved('s "S" {\n  a = job "A"\n}\nb = job "B"\na -> b "go"\n')
        self.assertIsNone(d.root.children[0].style)
        a = d.elements[0]
        self.assertEqual((a.description, a.type, a.subtitle, a.style), (None,) * 4)
        self.assertIsNone(d.messages[0].style)

    def test_document_with_new_fields_pickles(self):
        doc = parse('s "S" @a {\n  x = job "T" "D" type "Ty" @b\n}\n', "t.diagram")
        self.assertEqual(pickle.loads(pickle.dumps(doc)), doc)


class GrammarDiagnostics(Base):
    def test_rows(self):
        rows = [
            ('x = job "T" "D" "Ty" "more"', sp(1, 22, 28), "at most a title"),
            ('x = job "T" type', sp(1, 13, 17), "Expected a quoted type"),
            ('x = job "T" type "A" "B"', sp(1, 22, 25), "type comes last"),
            ('x = job "T" type "A" type "B"', sp(1, 22, 26), "type comes last"),
            ('x = job "T" "D" "Ty" type "U"', sp(1, 22, 26), "already has a type"),
            ('x = job "T" other', sp(1, 13, 18), "Only type or @style"),
            ('layer "App" "Desc" {', sp(1, 13, 19), "one title"),
            ('a -> b "l" "more"', sp(1, 12, 18), "one label"),
            ('x = job "T" @ x', sp(1, 13, 14), "right after @"),
            ('x = job "T" @1x', sp(1, 13, 14), "right after @"),
            ('x = job "T" @', sp(1, 13, 14), "right after @"),
            ('x = job "T" @via', sp(1, 14, 17), "'via' is reserved"),
            ('x = job "T" @a @b', sp(1, 16, 18), "one style"),
            ('x = job @a "T"', sp(1, 9, 11), "Put @a after the strings"),
            ('x = job "T" @a "D"', sp(1, 13, 15), "Put @a after the strings"),
            ('s "B" @a across {', sp(1, 10, 16), "direction before @a"),
            ('s "B" { @a', sp(1, 9, 11), "Put @a before {"),
            ('@a', sp(1, 1, 3), "follows the item"),
            ('a under b @s', sp(1, 11, 13), "Placements have no style"),
            ('a -> b "l" @s via p', sp(1, 15, 18), "kind and via before @s"),
            ('align a b', sp(1, 1, 6), "align is not supported"),
        ]
        for text, span, phrase in rows:
            with self.subTest(text):
                d = self.fails(text + "\n", Code.SYNTAX, span)
                self.assertIn(phrase, d.message)
                self.assertEqual(d.stage, Stage.PARSE)

    def test_third_string_related(self):
        d = self.fails('x = job "T" "D" "Ty" type "U"\n', Code.SYNTAX, sp(1, 22, 26))
        self.assertEqual(d.related[0].span, sp(1, 17, 21))

    def test_align_stays_a_valid_id(self):
        d = self.resolved('align = job "A"\nb = job "B"\nalign -> b "go"\n')
        self.assertEqual(d.elements[0].id, "align")


class RoleDiagnostics(Base):
    def test_transit_rejects_type(self):
        for text, span in (('p = port "P" "S" "X"\n', sp(1, 18, 21)),
                           ('p = port "P" type "X"\n', sp(1, 14, 22))):
            with self.subTest(text):
                d = self.fails(text, Code.ROLE, span, resolve_stage=True)
                self.assertIn("is a transit", d.message)
                self.assertEqual(d.related[0].span, sp(1, 5, 9))

    def test_provider_without_content(self):
        d = self.fails('g = gate "Edge" "public"\n', Code.KIND, sp(1, 17, 25),
                       resolve_stage=True)
        self.assertIn("shows only a title", d.message)
        self.assertIn('"public"', d.fix)
        self.assertEqual(self.resolved('g = gate "Edge"\n').elements[0].provider, "acme.gate")

    def test_across_root_placement_fix(self):
        d = self.fails('a = job "A"\ns "S" across {\n  b = job "B"\n}\nb under a\n',
                       Code.PLACEMENT, sp(5, 1, 10), resolve_stage=True)
        self.assertEqual(d.fix, "Anchor a down wrapper or leave it unanchored.")


if __name__ == "__main__":
    unittest.main()


class RepeatedTitlesAndMyst(Base):
    def test_repeated_titles_take_their_own_styles(self):
        d = self.resolved('a = job "Compile"\nb = job "Compile"\n')
        self.assertEqual(d.styles.elements["a"], d.styles.elements["b"])
        self.assertIsNone(d.elements[0].style)

    def test_nested_fence_maps_style_and_description_errors(self):
        try:
            from dsl_diagram.sphinx import LineMap
        except ImportError:  # pragma: no cover - core-only install
            self.skipTest("Sphinx extra not installed")
        body = ['x = job "T" "D"', 'y = job "U" @ y']
        page = ["- item", "", "  ```{diagram}", "     " + body[0], "     " + body[1],
                "  ```"]
        lines = LineMap.locate(page, body, hints=(3,))
        with self.assertRaises(DiagramError) as caught:
            parse("\n".join(body) + "\n", "body")
        d = caught.exception.diagnostics[0]
        self.assertEqual(d.span, sp(2, 13, 14, "body"))
        self.assertEqual(lines.span(d.span, "page.md"), Span("page.md", 5, 18, 5, 19))
        description = parse('x = job "T" "D"\n', "body").root.children[0].extra[0]
        self.assertEqual(lines.span(description.span, "page.md"),
                         Span("page.md", 4, 18, 4, 21))
