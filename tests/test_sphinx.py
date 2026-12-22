"""Tests for dsl_diagram.sphinx (spec L). The core ``_pipeline`` is replaced
by a fake so most tests exercise only the directive: options, instance keys,
config resolution, dependencies, builder support and source mapping.
``RealRenderTest`` builds the packaged starter project with the real renderer."""

from __future__ import annotations

import importlib.util
import io
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HAVE_SPHINX = importlib.util.find_spec("sphinx") is not None
HAVE_MYST = HAVE_SPHINX and importlib.util.find_spec("myst_parser") is not None

if HAVE_SPHINX:
    from sphinx.application import Sphinx
    from sphinx.errors import SphinxError

    import dsl_diagram
    from dsl_diagram import sphinx as ext

from dsl_diagram.model import (
    Anchor,
    Code,
    Diagnostic,
    DiagramError,
    DrawRect,
    DrawText,
    Palette,
    ProjectConfig,
    Rect,
    Related,
    RenderResult,
    Role,
    Scene,
    SceneNode,
    Span,
    Stage,
)
from dsl_diagram.svg import instance_prefix, render_svg

EXAMPLES = Path(__file__).resolve().parents[1] / "docs" / "examples"

CONFIG = ProjectConfig(
    path=Path("diagram.toml"), width=360, numbered=False, font="Arial",
    regular=Path("r.ttf"), bold=Path("b.ttf"), title_px=16, label_px=15, wrap_px=112,
    kinds={"component": "box"},
    light=Palette("#ffffff", "#e5f4ef", "#143e32", "#294e6d"),
    dark=Palette("#111923", "#193c37", "#e1fff2", "#a4d6ff"),
)
SCENE = Scene(100, 60, (), (SceneNode("a", Role.NODE, "box", Rect(0, 0, 100, 60), (
    DrawRect(Rect(0, 0, 100, 60)),
    DrawText(50, 36, "A", 10, 16, bold=True, anchor=Anchor.MIDDLE))),), ())


class FakeRender:
    """Stands in for dsl_diagram._pipeline, which the directive calls with its
    own option spellings."""

    def __init__(self, fail=None):
        self.calls = []
        self.fail = fail

    def __call__(self, text, *, source, config, providers, instance, alt,
                 width, numbered, wrap_px, options, **theme):
        self.calls.append({"text": text, "source": source, "config": config,
                           "providers": providers, "instance": instance, "alt": alt,
                           "width": width, "numbered": numbered, "wrap_px": wrap_px,
                           "options": options, "theme": theme})
        if self.fail:
            raise self.fail(source)
        return RenderResult(render_svg(SCENE, CONFIG, alt=alt, instance=instance), SCENE)


def unknown_at(line: int, column: int, end: int):
    def fail(source: str) -> DiagramError:
        return DiagramError(Diagnostic(
            Code.UNKNOWN, "No declaration for missing.", Stage.RESOLVE,
            span=Span(source, line, column, line, end),
            related=(Related(Span(source, 1, 1, 1, 6), "first element"),
                     Related(Span("chess.toml", 14, 1, 14, 5), "config")),
            fix="Declare it."))
    return fail


RST_PAGE = """\
Title
=====

.. diagram::
   :alt: A goes to B.
   :numbered:
   :width: 300

   a = component "A"
   b = component "B"
   a -> b "go"

.. diagram::
   :alt: A goes to B.
   :unnumbered:

   a = component "A"
   b = component "B"
   a -> b "go"
"""

TOML = """\
width = 360
regular = "fonts/r.ttf"
bold = "fonts/b.ttf"
"""


@unittest.skipUnless(HAVE_SPHINX, "Sphinx is not installed")
class SphinxCase(unittest.TestCase):
    def project(self, files: dict[str, str], conf: str = "") -> Path:
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        src = root / "src"
        base = 'extensions = ["dsl_diagram.sphinx"]\ndiagram_on_error = "raise"\n'
        for name, text in {"conf.py": base + conf,
                           **files}.items():
            path = src / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
        return src

    def build(self, src: Path, render: FakeRender, builder: str = "html"):
        out = src.parent / "out"
        app = Sphinx(str(src), str(src), str(out), str(src.parent / "doctrees"),
                     builder, status=None, warning=io.StringIO(), freshenv=True)
        with mock.patch.object(dsl_diagram, "_pipeline", render):
            app.build()
        return app, out

    def failure(self, src: Path, render: FakeRender, builder: str = "html"):
        with self.assertRaises(SphinxError) as caught:
            self.build(src, render, builder)
        return caught.exception


class DirectiveTest(SphinxCase):
    def test_renders_each_fence_with_its_own_instance(self):
        src = self.project({"index.rst": RST_PAGE, "diagram.toml": TOML})
        render = FakeRender()
        _, out = self.build(src, render)
        self.assertEqual([c["instance"] for c in render.calls], ["index#1", "index#2"])
        first, second = render.calls
        self.assertEqual(first["text"], 'a = component "A"\nb = component "B"\na -> b "go"')
        self.assertEqual(first["source"], "index.rst")
        self.assertEqual((first["numbered"], first["width"]), (True, 300))
        self.assertEqual((second["numbered"], second["width"]), (False, None))
        self.assertEqual((first["wrap_px"], second["wrap_px"]), (None, None))
        self.assertEqual(
            [(c["options"]["width"], c["options"]["wrap_px"], c["options"]["numbered"])
             for c in render.calls],
            [(":width:", ":wrap-px:", ":numbered:"), (":width:", ":wrap-px:", ":unnumbered:")])
        self.assertEqual(first["alt"], "A goes to B.")
        self.assertEqual(Path(first["config"]), (src / "diagram.toml").resolve())
        self.assertEqual(first["providers"], [])
        html = (out / "index.html").read_text(encoding="utf-8")
        for key in ("index#1", "index#2"):
            self.assertIn(f'id="{instance_prefix(key)}"', html)
        self.assertEqual(html.count('<div class="dsl-diagram"'), 2)

    def test_explicit_config_and_providers_from_conf(self):
        src = self.project(
            {"guide/page.rst": RST_PAGE, "cfg/project.toml": TOML, "index.rst": "Index\n=====\n"},
            conf='diagram_config = "cfg/project.toml"\ndiagram_providers = ["elbow"]\n')
        render = FakeRender()
        with mock.patch.object(ext, "provider_entry_points", return_value=()):
            app, _ = self.build(src, render)
        call = render.calls[0]
        self.assertEqual(Path(call["config"]), (src / "cfg" / "project.toml").resolve())
        self.assertEqual(call["providers"], ["elbow"])
        self.assertEqual(call["source"], "guide/page.rst")
        self.assertEqual(call["instance"], "guide/page#1")
        deps = {Path(str(d)).name for d in app.env.dependencies["guide/page"]}
        self.assertTrue({"project.toml", "r.ttf", "b.ttf"} <= deps, deps)
        stamp = {name: rest for name, *rest in getattr(app.env, ext.ENV_STAMPS)["guide/page"]}
        self.assertEqual(stamp["elbow"], ["missing", ""])
        self.assertIn("dsl-diagram", stamp)

    def test_missing_alt_points_at_the_directive(self):
        page = RST_PAGE.replace("   :alt: A goes to B.\n", "", 1)
        render = FakeRender()
        error = self.failure(self.project({"index.rst": page, "diagram.toml": TOML}), render)
        self.assertIsInstance(error, ext.DiagramBuildError)
        diagnostic, = error.error.diagnostics
        self.assertEqual(diagnostic.code, Code.ALT)
        self.assertEqual((str(diagnostic.span), diagnostic.span.line), ("index.rst:4:1", 4))
        self.assertEqual(render.calls, [])

    def test_contradictory_numbering(self):
        page = RST_PAGE.replace("   :numbered:\n", "   :numbered:\n   :unnumbered:\n", 1)
        error = self.failure(self.project({"index.rst": page, "diagram.toml": TOML}),
                             FakeRender())
        diagnostic, = error.error.diagnostics
        self.assertEqual(diagnostic.code, Code.OPTIONS)
        self.assertIn("numbered", diagnostic.option)
        self.assertIn("unnumbered", diagnostic.option)

    def test_invalid_width(self):
        for width in ("0", "-3", "wide", "1.5"):
            page = RST_PAGE.replace(":width: 300", f":width: {width}", 1)
            with self.subTest(width=width):
                error = self.failure(self.project({"index.rst": page, "diagram.toml": TOML}),
                                     FakeRender())
                self.assertEqual(error.error.diagnostics[0].code, Code.OPTIONS)

    def test_wrap_px_applies_to_its_own_fence_only(self):
        page = RST_PAGE.replace("   :width: 300\n", "   :width: 300\n   :wrap-px: 108\n", 1)
        render = FakeRender()
        self.build(self.project({"index.rst": page, "diagram.toml": TOML}), render)
        self.assertEqual([c["wrap_px"] for c in render.calls], [108, None])
        self.assertEqual([c["width"] for c in render.calls], [300, None])

    def test_invalid_wrap_px(self):
        for value in ("0", "-3", "wide", "1.5", "", "true", "１２"):
            page = RST_PAGE.replace("   :width: 300\n", f"   :wrap-px: {value}\n", 1)
            with self.subTest(value=value):
                render = FakeRender()
                error = self.failure(self.project({"index.rst": page, "diagram.toml": TOML}),
                                     render)
                diagnostic, = error.error.diagnostics
                self.assertEqual((diagnostic.code, diagnostic.option), (Code.OPTIONS, ":wrap-px:"))
                self.assertEqual(diagnostic.span.line, 4)
                self.assertEqual(error.error.exit_status, 2)
                self.assertEqual(render.calls, [])

    def test_digits_beyond_the_integer_limit_are_options_errors(self):
        limit = getattr(sys, "get_int_max_str_digits", lambda: 0)()
        if not limit:
            self.skipTest("this interpreter has no integer string digit limit")
        raw = "9" * (limit + 1)
        for option in ("width", "wrap-px"):
            page = RST_PAGE.replace("   :width: 300\n", f"   :{option}: {raw}\n", 1)
            with self.subTest(option=option):
                render = FakeRender()
                error = self.failure(self.project({"index.rst": page, "diagram.toml": TOML}),
                                     render)
                self.assertIsInstance(error, ext.DiagramBuildError)
                diagnostic, = error.error.diagnostics
                self.assertEqual((diagnostic.code, diagnostic.option), (Code.OPTIONS, f":{option}:"))
                self.assertTrue(diagnostic.message.startswith(f":{option}: must be a positive integer"))
                self.assertEqual(diagnostic.span.line, 4)
                self.assertEqual(render.calls, [])

    def test_render_error_maps_to_page_line_and_indentation(self):
        # Body line 2 is page line 10, indented by three spaces.
        render = FakeRender(unknown_at(2, 5, 12))
        error = self.failure(self.project({"index.rst": RST_PAGE, "diagram.toml": TOML}),
                             render)
        diagnostic, = error.error.diagnostics
        self.assertEqual(diagnostic.span, Span("index.rst", 10, 8, 10, 15))
        page_related, config_related = diagnostic.related
        self.assertEqual(page_related.span, Span("index.rst", 9, 4, 9, 9))
        self.assertEqual(config_related.span, Span("chess.toml", 14, 1, 14, 5))
        self.assertIn("UNKNOWN index.rst:10:8", str(error))
        self.assertIsInstance(error.__cause__, DiagramError)

    def test_rst_include_maps_to_the_included_file(self):
        part = ".. diagram::\n   :alt: A goes to B.\n\n   a = component \"A\"\n   a -> missing \"go\"\n"
        src = self.project({"index.rst": "Title\n=====\n\nIntro.\n\n.. include:: part.inc\n",
                            "part.inc": part, "diagram.toml": TOML})
        error = self.failure(src, FakeRender(unknown_at(2, 6, 13)))
        self.assertIn("UNKNOWN part.inc:5:9", str(error))

    def build_logged(self, src: Path, render, builder: str = "html"):
        out = src.parent / f"out-{builder}"
        warnings = io.StringIO()
        app = Sphinx(str(src), str(src), str(out), str(src.parent / f"dt-{builder}"),
                     builder, status=None, warning=warnings, freshenv=True)
        with mock.patch.object(dsl_diagram, "_pipeline", render):
            app.build()
        return app, out, warnings.getvalue()

    def test_non_html_builders_get_alt_text_and_one_warning(self):
        src = self.project({"index.rst": RST_PAGE, "diagram.toml": TOML})
        app, out, log = self.build_logged(src, FakeRender(), "text")
        self.assertEqual(app.statuscode, 0)
        self.assertEqual((out / "index.txt").read_text(encoding="utf-8").count("A goes to B."), 2)
        self.assertEqual(log.count("[dsl_diagram.builder]"), 1)
        for builder in ("dummy", "xml", "gettext"):
            with self.subTest(builder=builder):
                app, _, log = self.build_logged(src, FakeRender(), builder)
                self.assertEqual((app.statuscode, log.count("dsl_diagram")), (0, 0))

    def test_log_mode_keeps_errors_local_to_the_page(self):
        src = self.project({"index.rst": RST_PAGE, "other.rst": "Other\n=====\n",
                            "diagram.toml": TOML}, conf='diagram_on_error = "log"\n')
        app, out, log = self.build_logged(src, FakeRender(unknown_at(3, 1, 4)))
        self.assertEqual(app.statuscode, 0)
        self.assertRegex(log, r"index\.rst:11: ERROR: UNKNOWN index\.rst:11:4: "
                         r"No declaration for missing\.(?s:.*)\[dsl_diagram\.unknown\]")
        html = (out / "index.html").read_text(encoding="utf-8")
        self.assertEqual(html.count('<div class="dsl-diagram dsl-diagram-error" role="note">'
                                    '<p>A goes to B.</p><p>Diagram not rendered: UNKNOWN, '
                                    'see build log</p></div>'), 2)
        self.assertTrue((out / "other.html").is_file())

    def test_invalid_on_error_value_is_a_config_error(self):
        src = self.project({"index.rst": RST_PAGE, "diagram.toml": TOML},
                           conf='diagram_on_error = "ignore"\n')
        with self.assertRaises(SphinxError):
            self.build(src, FakeRender())


@unittest.skipUnless(HAVE_MYST, "myst_parser is not installed")
class MystTest(SphinxCase):
    CONF = 'extensions = ["myst_parser", "dsl_diagram.sphinx"]\ndiagram_on_error = "raise"\n'

    def page(self) -> str:
        return (EXAMPLES / "page.md").read_text(encoding="utf-8")

    def myst_project(self, page: str) -> Path:
        src = self.project({"page.md": page, "diagram.toml": TOML}, conf='root_doc = "page"\n')
        (src / "conf.py").write_text(self.CONF + 'root_doc = "page"\n', encoding="utf-8")
        return src

    def test_spec_example_maps_body_line_21_to_page_line_28(self):
        render = FakeRender(unknown_at(21, 12, 19))
        error = self.failure(self.myst_project(self.page()), render)
        self.assertEqual(render.calls[0]["source"], "page.md")
        self.assertEqual(render.calls[0]["text"],
                         (EXAMPLES / "opening.diagram").read_text(encoding="utf-8").rstrip())
        self.assertIn("UNKNOWN page.md:28:12", str(error))

    def test_two_more_spaces_of_indentation_move_the_column_to_14(self):
        fence = self.page().split("## A request and reply")[0].split("\n", 2)[2]
        page = "# Indented\n\n- In a list item:\n\n" + textwrap.indent(fence, "  ")
        line = page.splitlines().index("  results -> adapter \"explore(position)\" via port") + 1
        error = self.failure(self.myst_project(page), FakeRender(unknown_at(21, 12, 19)))
        diagnostic, = error.error.diagnostics
        self.assertEqual((diagnostic.span.line, diagnostic.span.column), (line, 14))

    def test_both_fences_and_a_duplicate_get_distinct_ids(self):
        page = self.page()
        first = "```{diagram}" + page.split("```{diagram}")[1].split("```")[0] + "```\n"
        render = FakeRender()
        _, out = self.build(self.myst_project(page + "\n" + first), render)
        keys = [c["instance"] for c in render.calls]
        self.assertEqual(keys, ["page#1", "page#2", "page#3"])
        self.assertEqual([c["numbered"] for c in render.calls], [True, False, True])
        html = (out / "page.html").read_text(encoding="utf-8")
        for key in keys:
            self.assertEqual(html.count(f'id="{instance_prefix(key)}"'), 1)

    def test_wrap_px_option_in_a_fence(self):
        page = self.page().replace(":alt: Session", ":wrap-px: 98\n:alt: Session", 1)
        render = FakeRender()
        self.build(self.myst_project(page), render)
        self.assertEqual([c["wrap_px"] for c in render.calls], [98, None])

    BODY = 'a = component "A"\nb = component "B"\na -> missing "go"'

    def test_identical_text_block_above_does_not_capture_the_mapping(self):
        page = ("# Dup\n\n```text\n" + self.BODY + "\n```\n\n"
                "```{diagram}\n:alt: A goes to B.\n\n" + self.BODY + "\n```\n")
        error = self.failure(self.myst_project(page), FakeRender(unknown_at(3, 8, 15)))
        line = page.splitlines().index('a -> missing "go"', 6) + 1
        self.assertIn(f"UNKNOWN page.md:{line}:8", str(error))

    def test_nested_note_maps_to_the_inner_fence(self):
        page = ("# Nested\n\n```text\n" + self.BODY + "\n```\n\n"
                "````{note}\n```{diagram}\n:alt: A goes to B.\n\n" + self.BODY
                + "\n```\n````\n")
        error = self.failure(self.myst_project(page), FakeRender(unknown_at(3, 8, 15)))
        line = page.splitlines().index('a -> missing "go"', 6) + 1
        self.assertIn(f"UNKNOWN page.md:{line}:8", str(error))

    def test_deleting_the_first_alt_reports_page_line_3(self):
        page = "\n".join(l for l in self.page().splitlines()
                         if not l.startswith(":alt: Session")) + "\n"
        error = self.failure(self.myst_project(page), FakeRender())
        self.assertIn("ALT page.md:3:1", str(error))


@unittest.skipUnless(HAVE_SPHINX, "Sphinx is not installed")
class RealRenderTest(SphinxCase):
    """The packaged starter (Lato) through the real renderer: a :wrap-px:
    override changes only its own fence, and width advice names it."""

    ALT = "Client sends a request to Server, which returns the result."

    def starter_project(self, *fences: str) -> tuple[Path, str]:
        from dsl_diagram import starter

        src = self.project({})
        starter.create(src)
        body = (src / starter.SOURCE).read_text(encoding="utf-8").rstrip("\n")
        indented = textwrap.indent(body, "   ")
        blocks = [f".. diagram::\n   :alt: {self.ALT}\n{options}\n{indented}\n"
                  for options in fences]
        (src / "index.rst").write_text("Starter\n=======\n\n" + "\n".join(blocks),
                                       encoding="utf-8", newline="\n")
        return src, body

    def direct(self, src: Path, body: str, instance: str, **options):
        return dsl_diagram.render(body, source="index.rst", config=src / "diagram.toml",
                                  instance=instance, alt=self.ALT, **options)

    def as_page(self, src: Path, body: str, instance: str, **options) -> str:
        """The SVG Sphinx writes into index.html: link delivery, faces
        resolved against the page (G05)."""
        from dsl_diagram import _font_delivery, svg

        result = dsl_diagram._pipeline(
            body, source="index.rst", config=src / "diagram.toml", providers=(),
            instance=instance, alt=self.ALT, width=options.get("width"), numbered=None,
            wrap_px=options.get("wrap_px"), options=ext.SPHINX_OPTIONS,
            font_default="link", defer_faces=True)
        return svg.with_faces(result.svg, _font_delivery.face_css(result.delivery,
                                                                  page_uri="index.html"))

    def test_override_changes_only_its_fence(self):
        src, body = self.starter_project("   :width: 360\n   :wrap-px: 92\n", "")
        _, out = self.build(src, dsl_diagram._pipeline)
        html = (out / "index.html").read_text(encoding="utf-8")
        first = self.direct(src, body, "index#1", width=360, wrap_px=92)
        second = self.direct(src, body, "index#2")
        self.assertEqual((first.geometry.width, first.geometry.height), (324, 256))
        self.assertEqual((second.geometry.width, second.geometry.height), (366, 216))
        self.assertEqual(html.count(self.as_page(src, body, "index#1", width=360,
                                                 wrap_px=92)), 1)
        self.assertEqual(html.count(self.as_page(src, body, "index#2")), 1)
        self.assertEqual(len(list((out / "_static" / "dsl-diagram" / "fonts").glob("*/*.ttf"))),
                         2)

    def test_only_a_numbered_fence_shows_numbers(self):
        src, _ = self.starter_project("", "   :numbered:\n")
        self.assertNotIn("numbered", (src / "diagram.toml").read_text(encoding="utf-8"))
        _, out = self.build(src, dsl_diagram._pipeline)
        plain, numbered = re.findall(r"<svg\b.*?</svg>", (out / "index.html").read_text(encoding="utf-8"),
                                     re.DOTALL)
        self.assertNotIn(">1. Sends", plain)
        self.assertIn(">1. Sends", numbered)
        self.assertIn(">2. Returns", numbered)

    def test_width_failure_names_the_directive_option(self):
        for options, origin in (("   :width: 360\n", ") in diagram.toml,"),
                                ("   :width: 360\n   :wrap-px: 118\n", "(now 118) set by :wrap-px:,")):
            with self.subTest(options=options):
                src, body = self.starter_project(options)
                error = self.failure(src, dsl_diagram._pipeline)
                self.assertIsInstance(error, ext.DiagramBuildError)
                diagnostic = error.error.diagnostics[0]
                self.assertEqual(diagnostic.code, Code.WIDTH)
                page = (src / "index.rst").read_text(encoding="utf-8").splitlines()
                line = page.index("   " + body.splitlines()[0]) + 1
                self.assertEqual(diagnostic.span, Span("index.rst", line, 4, line, 5))
                self.assertIn("requested width 360 set by :width:", diagnostic.message)
                self.assertIn("wrap_px = 92 (now 1", diagnostic.fix)
                self.assertIn(origin, diagnostic.fix)
                self.assertIn("at 324 x 256 px", diagnostic.fix)
                self.assertIn("Use :wrap-px: 92 to rewrap only this diagram", diagnostic.fix)
                self.assertNotIn("wrap_px=", diagnostic.fix)
                self.assertEqual(error.error.exit_status, 1)
                cited = [r.span.source for r in diagnostic.related]
                self.assertEqual(str(src / "diagram.toml") in cited, "118" not in options)


class ThemeHostTest(RealRenderTest):
    """G02/G13/G15: Sphinx mode, scheme hook, warnings, wrapper and faces."""

    def test_mode_option_and_scheme_config_reach_the_pipeline(self):
        page = RST_PAGE.replace("   :width: 300\n", "   :mode: dark\n   :fonts: name\n")
        src = self.project({"index.rst": page, "diagram.toml": TOML},
                           conf='diagram_scheme_attribute = "data-theme"\n'
                                'diagram_scheme_values = {"light": ["light"], "dark": ["dark"]}\n')
        render = FakeRender()
        self.build(src, render)
        first, second = (call["theme"] for call in render.calls)
        self.assertEqual((first["mode"], first["fonts"]), ("dark", "name"))
        self.assertEqual((second["mode"], second["fonts"]), (None, None))
        self.assertEqual(first["scheme_attribute"], "data-theme")
        self.assertEqual(first["scheme_values"], {"light": ["light"], "dark": ["dark"]})
        self.assertEqual((first["font_default"], first["defer_faces"]), ("link", True))

    def test_real_render_hook_and_focusable_region(self):
        src, _ = self.starter_project("   :mode: auto\n")
        (src / "conf.py").write_text('extensions = ["dsl_diagram.sphinx"]\n'
                                     'diagram_scheme_attribute = "data-theme"\n',
                                     encoding="utf-8")
        _, out = self.build(src, dsl_diagram._pipeline)
        html = (out / "index.html").read_text(encoding="utf-8")
        self.assertIn(':where([data-theme="dark"]) #dsl-index_23_1{', html)
        self.assertIn('<div class="dsl-diagram" role="region" tabindex="0" '
                      'aria-labelledby="dsl-index_23_1-title"', html)
        self.assertIn('src:url("_static/dsl-diagram/fonts/', html)

    def test_contrast_warning_is_logged_and_build_continues(self):
        src, _ = self.starter_project("")
        toml = src / "diagram.toml"
        toml.write_text(toml.read_text(encoding="utf-8")
                        + '\n[role_styles.message.light]\nlabel_colour = "#dddddd"\n',
                        encoding="utf-8")
        out = src.parent / "out"
        warnings = io.StringIO()
        app = Sphinx(str(src), str(src), str(out), str(src.parent / "doctrees"), "html",
                     status=None, warning=warnings, freshenv=True)
        app.build()
        self.assertEqual(app.statuscode, 0)
        self.assertRegex(warnings.getvalue(), r"(?s)index\.rst:\d+: WARNING: CONFIG .*"
                         r"Label text contrast.*\[dsl_diagram\.config\]")
        self.assertTrue((out / "index.html").is_file())


@unittest.skipUnless(HAVE_SPHINX, "Sphinx is not installed")
class HelperTest(unittest.TestCase):
    def test_instance_key(self):
        self.assertEqual(ext.instance_key("guide/page", 2), "guide/page#2")

    def test_locate_prefers_matching_hint_and_records_indentation(self):
        page = ["x", "", "  a = b", "", "    c", "  a = b", "    c"]
        lines = ext.LineMap.locate(page, ["a = b", "", "  c"], hints=[2])
        self.assertEqual(lines.entries, ((3, 2), (4, 0), (5, 2)))

    def test_locate_scans_when_hint_is_wrong(self):
        page = ["head", "body 1", "body 2"]
        lines = ext.LineMap.locate(page, ["body 1", "body 2"], hints=[0])
        self.assertEqual(lines.entries, ((2, 0), (3, 0)))

    def test_locate_falls_back_without_shift(self):
        lines = ext.LineMap.locate([], ["a", "b"], hints=[7])
        self.assertEqual(lines.entries, ((8, 0), (9, 0)))

    def test_map_error_keeps_codes_and_other_sources(self):
        lines = ext.LineMap([(8, 0), (9, 2)])
        error = unknown_at(2, 3, 5)("body")
        mapped = ext.map_error(error, "body", lines, "page.md")
        diagnostic, = mapped.diagnostics
        self.assertEqual(diagnostic.code, Code.UNKNOWN)
        self.assertEqual(diagnostic.fix, "Declare it.")
        self.assertEqual(diagnostic.span, Span("page.md", 9, 5, 9, 7))
        self.assertEqual(diagnostic.related[0].span, Span("page.md", 8, 1, 8, 6))
        self.assertEqual(diagnostic.related[1].span.source, "chess.toml")

    def stamp(self, entries, own="1.0.0"):
        version = mock.patch.object(ext.metadata, "version", return_value=own)
        points = mock.patch.object(ext, "provider_entry_points", return_value=tuple(entries))
        with version, points:
            return dict(ext.version_stamp(["elbow"]))

    def test_provider_entry_points_queries_the_provider_group(self):
        with mock.patch.object(ext.metadata, "entry_points", return_value=["e"]) as found:
            self.assertEqual(ext.provider_entry_points(), ("e",))
        found.assert_called_once_with(group="dsl_diagram.providers")

    def test_version_stamp_with_provider_installed(self):
        entry = SimpleNamespace(name="elbow", value="diagram_elbow:providers",
                                dist=SimpleNamespace(name="diagram-elbow", version="1.0.0"))
        other = SimpleNamespace(name="other", value="x:y",
                                dist=SimpleNamespace(name="other", version="9"))
        stamp = self.stamp([entry, other])
        self.assertEqual(stamp, {"dsl-diagram": "1.0.0", "elbow": "diagram-elbow==1.0.0"})

    def test_version_stamp_with_provider_absent(self):
        self.assertEqual(self.stamp([]), {"dsl-diagram": "1.0.0", "elbow": "missing"})

    def test_version_stamp_changes_with_provider_version(self):
        def entry(version):
            return SimpleNamespace(name="elbow", value="e:p",
                                   dist=SimpleNamespace(name="diagram-elbow", version=version))
        self.assertNotEqual(self.stamp([entry("1.0.0")]), self.stamp([entry("1.0.1")]))

    def test_version_stamp_without_installed_package(self):
        with mock.patch.object(ext.metadata, "version",
                               side_effect=ext.metadata.PackageNotFoundError("dsl-diagram")), \
                mock.patch.object(ext, "provider_entry_points", return_value=()):
            self.assertEqual(dict(ext.version_stamp([]))["dsl-diagram"], "unknown")

    def test_font_paths_resolve_beside_config(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        config = root / "p.toml"
        config.write_text(TOML, encoding="utf-8")
        self.assertEqual(ext.font_paths(config),
                         ((root / "fonts/r.ttf").resolve(), (root / "fonts/b.ttf").resolve()))
        self.assertEqual(ext.font_paths(root / "absent.toml"), ())


if __name__ == "__main__":
    unittest.main()


LEGACY = '''from docutils.parsers.rst import Directive


class LegacyDiagram(Directive):
    has_content = True

    def run(self):
        return []


def setup(app):
    app.add_directive("diagram", LegacyDiagram, override=OVERRIDE)
    return {"parallel_read_safe": True}
'''


@unittest.skipUnless(HAVE_SPHINX, "Sphinx is not installed")
class RegistrationTest(SphinxCase):
    """G13 t4: a second ``diagram`` directive never silently wins."""

    def app(self, order: list[str], override: bool):
        from sphinx.util.docutils import docutils_namespace

        src = self.project({"index.rst": "Index\n=====\n", "diagram.toml": TOML,
                            "legacy_ext.py": LEGACY.replace("OVERRIDE", str(override))})
        (src / "conf.py").write_text(
            f"import sys\nsys.path.insert(0, {str(src)!r})\nextensions = {order!r}\n",
            encoding="utf-8")
        warnings = io.StringIO()
        self.addCleanup(sys.modules.pop, "legacy_ext", None)
        with docutils_namespace():
            Sphinx(str(src), str(src), str(src.parent / "out"), str(src.parent / "dt"), "html",
                   status=None, warning=warnings, freshenv=True)
        return warnings.getvalue()

    def test_legacy_first_is_refused(self):
        with self.assertRaisesRegex(SphinxError, "already registered by legacy_ext.LegacyDiagram"):
            self.app(["legacy_ext", "dsl_diagram.sphinx"], override=False)

    def test_later_forced_override_is_refused(self):
        with self.assertRaisesRegex(SphinxError, "remove that extension"):
            self.app(["dsl_diagram.sphinx", "legacy_ext"], override=True)

    def test_later_plain_registration_is_refused(self):
        # Sphinx warns "will be overridden" and replaces ours; config-inited refuses.
        with self.assertRaisesRegex(SphinxError, "already registered by legacy_ext"):
            self.app(["dsl_diagram.sphinx", "legacy_ext"], override=False)

    def test_repeated_apps_reregister_quietly(self):
        self.app(["dsl_diagram.sphinx"], override=False)
        self.app(["dsl_diagram.sphinx"], override=False)


class CoreOnlyImportTest(unittest.TestCase):
    def test_missing_sphinx_names_the_extra(self):
        code = ("import sys\nsys.modules['docutils'] = None\nsys.modules['sphinx'] = None\n"
                "try:\n    import dsl_diagram.sphinx\nexcept ImportError as e:\n"
                "    print(type(e).__name__, e, type(e.__cause__).__name__)\n")
        done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                              check=True)
        self.assertEqual(done.stdout.strip(), "ImportError dsl_diagram.sphinx needs the Sphinx "
                         "extra: install dsl-diagram[sphinx] ModuleNotFoundError")
