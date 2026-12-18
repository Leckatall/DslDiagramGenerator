"""G02/G13/G14/G15 through the shared pipeline: styled end-to-end render,
mode and scheme-hook options, font delivery, contrast policy, dependencies."""

from __future__ import annotations

import re
import shutil
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

import dsl_diagram
from dsl_diagram import render
from dsl_diagram._diagnostics import Code, DiagramError

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "theming"
LATO = Path(dsl_diagram.__file__).resolve().parent / "starter_data" / "fonts"
TEXT = (FIXTURE / "styled.diagram").read_text(encoding="utf-8")


def project(directory: Path, head: str = "", tail: str = "") -> Path:
    """The C10 fixture with absolute font paths, extra top-level keys
    (``head``) and extra tables (``tail``)."""
    text = (FIXTURE / "pipeline.toml").read_text(encoding="utf-8")
    text = text.replace("../../../dsl_diagram/starter_data/fonts", LATO.as_posix())
    path = directory / "diagram.toml"
    path.write_text(head + "\n" + text + "\n" + tail, encoding="utf-8")
    return path


class HostThemingTest(unittest.TestCase):
    def setUp(self):
        self.directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.directory)

    def draw(self, config: Path | None = None, **options):
        return render(TEXT, config=config or project(self.directory), alt="Pipeline", **options)

    def test_resolved_looks_reach_the_svg(self):
        result = self.draw()
        self.assertGreater(len(result.geometry.looks), 1)
        self.assertIn("--canvas:#ffffff", result.svg)
        self.assertIn("--fill:var(--canvas)", result.svg)
        self.assertIn("#e3effc", result.svg)  # kind_styles.job fill
        self.assertEqual(result.diagnostics, ())

    def test_mode_and_hook_options(self):
        auto = self.draw(scheme_attribute="data-theme",
                         scheme_values={"light": ["light"], "dark": ["dark", "night"]})
        self.assertIn(':where([data-theme="dark"],[data-theme="night"])', auto.svg)
        dark = self.draw(mode="dark")
        self.assertEqual(ET.fromstring(dark.svg).get("data-mode"), "dark")
        self.assertNotIn("prefers-color-scheme", dark.svg)
        self.assertEqual(dark.geometry.geometry_key(), auto.geometry.geometry_key())

    def test_invalid_host_options_are_options_errors(self):
        cases = {"mode": {"mode": "dim"}, "scheme_attribute": {"scheme_attribute": "x y"},
                 "scheme_values": {"scheme_values": {"light": ["a;b"]}},
                 "fonts": {"fonts": "inline"}}
        for option, kwargs in cases.items():
            with self.subTest(option=option), self.assertRaises(DiagramError) as caught:
                self.draw(**kwargs)
            diagnostic = caught.exception.diagnostics[0]
            self.assertEqual((diagnostic.code, diagnostic.option), (Code.OPTIONS, option))
            self.assertEqual(caught.exception.exit_status, 2)

    def test_project_mode_applies_and_option_overrides_it(self):
        config = project(self.directory, head='mode = "dark"')
        self.assertEqual(ET.fromstring(self.draw(config).svg).get("data-mode"), "dark")
        self.assertEqual(ET.fromstring(self.draw(config, mode="light").svg).get("data-mode"),
                         "light")

    def test_link_delivery_with_font_base(self):
        out = self.directory / "out"
        out.mkdir()
        svg = self.draw(fonts="link", font_base=out).svg
        faces = re.findall(r'src:url\("([^"]+)"\)', svg)
        self.assertEqual(len(faces), 2)
        self.assertTrue(all(face.startswith("../") or ":" not in face for face in faces))
        alias = re.search(r'font-family:"(dsl-[0-9a-f]{12})"', svg).group(1)
        self.assertIn(f'font-family:"{alias}","Lato",sans-serif', svg)
        self.assertNotIn("url(", self.draw().svg)  # name delivery by default

    def test_contrast_policy(self):
        weak = '[kind_styles.job.light]\ntitle_colour = "#9a9a9a"\n'
        warn = self.draw(project(self.directory, tail=weak))
        self.assertEqual({d.code for d in warn.diagnostics}, {Code.CONFIG})
        self.assertRegex(str(warn.diagnostics[0]), r"diagram\.toml:\d+:\d+: Title text contrast")
        off = self.draw(project(self.directory, head='contrast_check = "off"', tail=weak))
        self.assertEqual(off.diagnostics, ())
        with self.assertRaises(DiagramError) as caught:
            self.draw(project(self.directory, head='contrast_check = "error"', tail=weak))
        self.assertEqual(caught.exception.exit_status, 2)

    def test_dependencies_on_success_and_failure(self):
        config = project(self.directory)
        result = self.draw(config)
        self.assertEqual(result.dependencies[0], config)
        self.assertTrue(any(p.name == "Lato-Bold.ttf" for p in result.dependencies))
        with self.assertRaises(DiagramError) as caught:
            render("x -> y", config=config, alt="Broken")
        self.assertEqual(caught.exception.dependencies, result.dependencies)
        missing = project(self.directory, tail='[fonts.mono]\nfamily = "M"\n'
                          'regular = "nope.ttf"\nbold = "nope-b.ttf"\n')
        with self.assertRaises(DiagramError) as caught:
            self.draw(missing)
        self.assertIn(missing, caught.exception.dependencies)


if __name__ == "__main__":
    unittest.main()


class CliThemingTest(unittest.TestCase):
    def setUp(self):
        self.directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.directory)
        self.source = self.directory / "styled.diagram"
        self.source.write_text(TEXT, encoding="utf-8")

    def run_cli(self, *args: str, env: dict | None = None):
        import io
        import os
        from unittest import mock

        from dsl_diagram import cli

        err = io.StringIO()
        with mock.patch.object(sys, "stderr", err), mock.patch.dict(os.environ, env or {}):
            code = cli.main([str(self.source), "--alt", "Pipeline", *args])
        return code, err.getvalue()

    def test_mode_hook_and_link_fonts_to_output(self):
        project(self.directory)
        out = self.directory / "figure.svg"
        code, err = self.run_cli("-o", str(out), "--mode", "auto", "--scheme-attribute",
                                 "data-theme", "--scheme-dark", "dark", "--scheme-dark", "dim")
        self.assertEqual((code, err), (0, ""))
        svg = out.read_text(encoding="utf-8")
        self.assertIn(':where([data-theme="dark"],[data-theme="dim"])', svg)
        self.assertIn("@font-face", svg)
        self.assertNotIn('url("/', svg)

    def test_invalid_mode_is_options_exit_two(self):
        project(self.directory)
        code, err = self.run_cli("--mode", "dim")
        self.assertEqual(code, 2)
        self.assertTrue(err.startswith("OPTIONS --mode: "), err)

    def test_contrast_warning_goes_to_stderr_with_exit_zero(self):
        project(self.directory, tail='[kind_styles.job.light]\ntitle_colour = "#9a9a9a"\n')
        code, err = self.run_cli("-o", str(self.directory / "f.svg"))
        self.assertEqual(code, 0)
        self.assertRegex(err, r"^warning: CONFIG .*diagram\.toml:\d+:\d+: Title text contrast")

    def test_internal_errors_exit_one_with_one_line(self):
        from unittest import mock

        project(self.directory)
        with mock.patch("dsl_diagram.svg.render_svg", side_effect=ValueError("bad\nthing")):
            code, err = self.run_cli()
            self.assertEqual((code, err), (1, "INTERNAL: ValueError: bad thing\n"))
            code, err = self.run_cli(env={"DSL_DIAGRAM_TRACEBACK": "1"})
        self.assertEqual(code, 1)
        self.assertIn("Traceback (most recent call last)", err)


class ParityFixtureTest(unittest.TestCase):
    """G02 t5 / G15: the layered parity fixture and the starter pass under
    contrast_check = "error" and keep non-colour cues per relationship kind."""

    def render_layered(self, **options):
        text = (FIXTURE / "layered.diagram").read_text(encoding="utf-8")
        return render(text, source=str(FIXTURE / "layered.diagram"),
                      config=FIXTURE / "layered.toml", providers=["elbow"],
                      alt="Checkout flow", **options)

    def test_every_distinction_reaches_the_figure(self):
        result = self.render_layered()  # contrast_check = "error" in the fixture
        svg = result.svg
        for value in ("#f3f8ff", "#f5fbf6", "#fff8ef", "#e6f0ec", "#7a4fa3", "#2f6b4f",
                      "#141d2a", "#c3a2e6", "#7cc49f"):
            self.assertIn(value, svg)
        root = ET.fromstring(svg)
        ns = "{http://www.w3.org/2000/svg}"
        groups = root.findall(f"{ns}g")
        kinds = {e.key: e.kind for e in result.geometry.edges}
        cues = {}
        for g in groups:
            shaft, = [e for e in g if "shaft" in e.get("class", "").split()]
            head, = [e for e in g if "head" in e.get("class", "").split()]
            cues[kinds[int(g.get("data-edge"))]] = (shaft.get("stroke-dasharray"), head.tag,
                                                    g.find(f"{ns}rect") is not None)
        self.assertEqual(cues["notification"][0], "7 4")
        self.assertEqual(cues["implements"], (None, f"{ns}path", True))
        self.assertEqual(cues["call"], (None, f"{ns}polygon", False))
        dark = self.render_layered(mode="dark")
        self.assertEqual(dark.geometry.geometry_key(), result.geometry.geometry_key())

    def test_starter_and_contract_fixture_pass_under_error(self):
        from dsl_diagram import starter
        from dsl_diagram._svg_style import contrast

        directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, directory)
        starter.create(directory)
        body = (directory / starter.SOURCE).read_text(encoding="utf-8")
        result = render(body, source=str(directory / starter.SOURCE), alt=starter.ALT)
        config = dsl_diagram.language.load_config(directory / "diagram.toml")
        self.assertEqual(contrast(result.geometry, config), ())
        styled = render(TEXT, config=project(directory), alt="Pipeline")
        self.assertEqual(contrast(styled.geometry, dsl_diagram.language.load_config(
            directory / "diagram.toml")), ())
