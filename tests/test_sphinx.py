"""Tests for dsl_diagram.sphinx (spec L). The core ``render`` is replaced by a
fake so these tests exercise only the directive: options, instance keys,
config resolution, dependencies, builder support and source mapping."""

from __future__ import annotations

import importlib.util
import io
import shutil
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
    """Stands in for dsl_diagram.render with the documented signature."""

    def __init__(self, fail=None):
        self.calls = []
        self.fail = fail

    def __call__(self, text, *, source, config, providers, instance, alt,
                 width=None, numbered=None):
        self.calls.append({"text": text, "source": source, "config": config,
                               "providers": providers, "instance": instance, "alt": alt,
                               "width": width, "numbered": numbered})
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
        for name, text in {"conf.py": 'extensions = ["dsl_diagram.sphinx"]\n' + conf,
                           **files}.items():
            path = src / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
        return src

    def build(self, src: Path, render: FakeRender, builder: str = "html"):
        out = src.parent / "out"
        app = Sphinx(str(src), str(src), str(out), str(src.parent / "doctrees"),
                     builder, status=None, warning=io.StringIO(), freshenv=True)
        with mock.patch.object(dsl_diagram, "render", render, create=True):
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
        stamp = dict(getattr(app.env, ext.ENV_STAMPS)["guide/page"])
        self.assertEqual(stamp["elbow"], "missing")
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

    def test_unsupported_builder_fails(self):
        error = self.failure(self.project({"index.rst": RST_PAGE, "diagram.toml": TOML}),
                             FakeRender(), builder="text")
        self.assertIsInstance(error, ext.DiagramBuildError)
        self.assertIn("HTML", str(error))


@unittest.skipUnless(HAVE_MYST, "myst_parser is not installed")
class MystTest(SphinxCase):
    CONF = 'extensions = ["myst_parser", "dsl_diagram.sphinx"]\n'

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

    def test_deleting_the_first_alt_reports_page_line_3(self):
        page = "\n".join(l for l in self.page().splitlines()
                         if not l.startswith(":alt: Session")) + "\n"
        error = self.failure(self.myst_project(page), FakeRender())
        self.assertIn("ALT page.md:3:1", str(error))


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
