"""Host behaviour of ``dsl_diagram.render`` and the CLI with stub stages.

Stage functions in the language, metrics, providers, layout and svg modules
are patched with recording fakes, so these tests need no fonts. The modules
themselves must exist (integrated tree).
Run: python -m unittest discover -s tests
"""

import contextlib
import io
import sys
import tempfile
import unittest

from dsl_diagram._style import FontDelivery
from pathlib import Path
from typing import ClassVar
from unittest import mock

import dsl_diagram
from dsl_diagram import cli
from dsl_diagram.model import (
    Code,
    Diagnostic,
    DiagramError,
    Palette,
    ProjectConfig,
    RenderResult,
    Scene,
    Span,
    Stage,
)

ALT = "A sends → B"
PALETTE = Palette("#ffffff", "#e5f4ef", "#143e32", "#294e6d")


def error(code, stage, source="demo.diagram", line=1, column=1):
    span = Span(source, line, column, line, column + 1)
    return DiagramError(Diagnostic(code, f"{code} problem", stage, span=span))


class FakeStages:
    """Records every stage call; ``fail[name]`` makes that stage raise."""

    def __init__(self):
        self.calls = {}
        self.fail = {}

    def _enter(self, name, *args, **kwargs):
        self.calls[name] = (args, kwargs)
        if name in self.fail:
            raise self.fail[name]

    def load_config(self, path):
        self._enter("load_config", path)
        return ProjectConfig(
            path=path, width=693, numbered=True, font="Arial",
            regular=path.parent / "arial.ttf", bold=path.parent / "arialbd.ttf",
            title_px=16, label_px=15, wrap_px=112,
            kinds={"component": "box", "call": "solid"},
            light=PALETTE, dark=PALETTE, font_delivery=FontDelivery.NAME,
        )

    def load_fonts(self, config):
        self._enter("load_fonts", config)
        return "fonts"

    def load_registry(self, names, config, *, option="providers"):
        self._enter("load_registry", names, config, option=option)
        return {"box": object()}

    def parse(self, text, source):
        self._enter("parse", text, source)
        return ("document", text)

    def resolve(self, document, config, providers):
        self._enter("resolve", document, config, providers)
        return "diagram"

    def layout(self, diagram, config, fonts, providers):
        self._enter("layout", diagram, config, fonts, providers)
        return Scene(config.width, 100, (), (), ())

    def render_svg(self, scene, config, *, alt, instance, **theme):
        self._enter("render_svg", scene, config, alt=alt, instance=instance)
        self.theme = theme
        return f'<svg width="{scene.width}" id="{instance}"><title>{alt}</title></svg>'

    TARGETS: ClassVar = {
        "language": ("load_config", "parse", "resolve"),
        "metrics": ("load_fonts",),
        "providers": ("load_registry",),
        "layout": ("layout",),
        "svg": ("render_svg",),
    }

    def patchers(self):
        for module, functions in self.TARGETS.items():
            for function in functions:
                yield mock.patch(f"dsl_diagram.{module}.{function}",
                                 new=getattr(self, function))


class HostTestCase(unittest.TestCase):
    def setUp(self):
        self.stages = FakeStages()
        for patcher in self.stages.patchers():
            patcher.start()
            self.addCleanup(patcher.stop)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        (self.root / "diagram.toml").write_text("width = 693\n", encoding="utf-8")
        self.source = self.root / "demo.diagram"
        self.source.write_bytes('a = component "A"\r\nb = component "B→"\n'.encode())
        cwd = contextlib.chdir(self.root)
        cwd.__enter__()
        self.addCleanup(cwd.__exit__, None, None, None)

    def run_cli(self, *argv, stdin=b""):
        out = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        err = io.StringIO()
        inp = io.TextIOWrapper(io.BytesIO(stdin), encoding="utf-8")
        with mock.patch.object(sys, "stdout", out), mock.patch.object(
            sys, "stderr", err
        ), mock.patch.object(sys, "stdin", inp):
            code = cli.main([str(a) for a in argv])
        out.flush()
        return code, out.buffer.getvalue(), err.getvalue()

    def run_cli_raw(self, *argv):
        """Run with the caller's stdin and stdout; capture only stderr."""
        err = io.StringIO()
        with mock.patch.object(sys, "stderr", err):
            code = cli.main([str(a) for a in argv])
        return code, b"", err.getvalue()

    def config_path(self):
        args, _ = self.stages.calls["load_config"]
        return args[0]

    def layout_config(self):
        args, _ = self.stages.calls["layout"]
        return args[1]


class CliTests(HostTestCase):
    def test_file_to_stdout(self):
        code, out, err = self.run_cli("demo.diagram", "--alt", ALT)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(
            out.decode("utf-8"),
            '<svg width="693" id="diagram"><title>A sends → B</title></svg>',
        )

    def test_source_bytes_are_passed_unchanged(self):
        self.run_cli("demo.diagram", "--alt", ALT)
        args, _ = self.stages.calls["parse"]
        self.assertEqual(args, ('a = component "A"\r\nb = component "B→"\n',
                                "demo.diagram"))

    def test_stdio_errors_exit_two_without_traceback(self):
        broken = mock.Mock()
        broken.read.side_effect = OSError("closed")
        with mock.patch.object(sys, "stdin", mock.Mock(buffer=broken)):
            code, out, err = self.run_cli_raw("-", "--alt", ALT)
        self.assertEqual((code, out), (2, b""))
        self.assertIn("IO", err)
        sink = mock.Mock()
        sink.write.side_effect = BrokenPipeError(32, "Broken pipe")
        with mock.patch.object(sys, "stdout", mock.Mock(buffer=sink)):
            code, _, err = self.run_cli_raw("demo.diagram", "--alt", ALT)
        self.assertEqual(code, 2)
        self.assertIn("IO --output", err)

    def test_stdin_reads_utf8_and_uses_working_directory_config(self):
        code, out, _ = self.run_cli("-", "--alt", ALT, stdin='x = box "é"\r\n'.encode())
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith(b"<svg"))
        args, _ = self.stages.calls["parse"]
        self.assertEqual(args, ('x = box "é"\r\n', "<stdin>"))
        self.assertEqual(self.config_path(), self.root / "diagram.toml")

    def test_config_beside_named_source(self):
        nested = self.root / "nested"
        nested.mkdir()
        (nested / "diagram.toml").write_text("", encoding="utf-8")
        (nested / "x.diagram").write_text('x = box "X"\n', encoding="utf-8")
        code, _, _ = self.run_cli(nested / "x.diagram", "--alt", ALT)
        self.assertEqual(code, 0)
        self.assertEqual(self.config_path(), nested / "diagram.toml")

    def test_config_lookup_does_not_walk_parents(self):
        nested = self.root / "nested"
        nested.mkdir()
        (nested / "x.diagram").write_text('x = box "X"\n', encoding="utf-8")
        code, out, err = self.run_cli("nested/x.diagram", "--alt", ALT)
        self.assertEqual((code, out), (2, b""))
        self.assertIn("CONFIG", err)
        self.assertIn(str(nested / "diagram.toml"), err)
        self.assertNotIn("load_config", self.stages.calls)

    def test_explicit_config_resolves_from_working_directory(self):
        (self.root / "conf").mkdir()
        (self.root / "conf" / "chess.toml").write_text("", encoding="utf-8")
        code, _, _ = self.run_cli("demo.diagram", "--config", "conf/chess.toml", "--alt", ALT)
        self.assertEqual(code, 0)
        self.assertEqual(self.config_path(), self.root / "conf" / "chess.toml")

    def test_missing_explicit_config_is_a_configuration_failure(self):
        code, out, err = self.run_cli("demo.diagram", "--config", "nope.toml", "--alt", ALT)
        self.assertEqual((code, out), (2, b""))
        self.assertIn("CONFIG --config", err)
        self.assertIn("nope.toml", err)

    def test_output_file_is_replaced_on_success(self):
        target = self.root / "out.svg"
        target.write_text("old", encoding="utf-8")
        code, out, err = self.run_cli("demo.diagram", "--alt", ALT, "-o", target)
        self.assertEqual((code, out, err), (0, b"", ""))
        self.assertIn("A sends → B", target.read_text(encoding="utf-8"))
        self.assertEqual(sorted(p.name for p in self.root.glob(".out.svg*")), [])

    def test_failure_leaves_existing_output_untouched(self):
        self.stages.fail["parse"] = error(Code.SYNTAX, Stage.PARSE)
        target = self.root / "out.svg"
        target.write_text("old", encoding="utf-8")
        code, out, err = self.run_cli("demo.diagram", "--alt", ALT, "-o", target)
        self.assertEqual((code, out), (1, b""))
        self.assertIn("SYNTAX demo.diagram:1:1", err)
        self.assertEqual(target.read_text(encoding="utf-8"), "old")
        self.assertEqual(list(self.root.glob(".out.svg*")), [])

    def test_diagram_and_plugin_failures_exit_one(self):
        for stage, code in (("resolve", Code.UNKNOWN), ("layout", Code.PLUGIN),
                            ("layout", Code.WIDTH)):
            with self.subTest(code=code):
                self.stages.fail = {stage: error(code, Stage.LAYOUT)}
                status, out, err = self.run_cli("demo.diagram", "--alt", ALT)
                self.assertEqual((status, out), (1, b""))
                self.assertIn(code.value, err)

    def test_project_failures_exit_two(self):
        for stage, code in (("load_config", Code.CONFIG), ("load_fonts", Code.FONT),
                            ("load_registry", Code.PROVIDER)):
            with self.subTest(code=code):
                self.stages.fail = {stage: error(code, Stage.CONFIG, "diagram.toml")}
                status, out, err = self.run_cli("demo.diagram", "--alt", ALT)
                self.assertEqual((status, out), (2, b""))
                self.assertIn(code.value, err)
                self.assertNotIn("parse", self.stages.calls)

    def test_contradictory_numbering_flags(self):
        code, out, err = self.run_cli("demo.diagram", "--alt", ALT,
                                      "--numbered", "--unnumbered")
        self.assertEqual((code, out), (2, b""))
        self.assertIn("OPTIONS", err)
        self.assertIn("--numbered", err)
        self.assertIn("--unnumbered", err)
        self.assertEqual(self.stages.calls, {})

    def test_missing_or_blank_alt(self):
        for argv in (("demo.diagram",), ("demo.diagram", "--alt", "  ")):
            with self.subTest(argv=argv):
                code, out, err = self.run_cli(*argv)
                self.assertEqual((code, out), (2, b""))
                self.assertIn("ALT --alt", err)

    def test_overrides_reach_layout_and_record_their_option(self):
        code, out, _ = self.run_cli("demo.diagram", "--alt", ALT,
                                    "--width", "691", "--unnumbered")
        self.assertEqual(code, 0)
        config = self.layout_config()
        self.assertEqual((config.width, config.numbered), (691, False))
        self.assertEqual(dict(config.overrides),
                         {"width": "--width", "numbered": "--unnumbered"})
        self.assertIn(b'width="691"', out)

    def test_project_values_apply_without_overrides(self):
        self.run_cli("demo.diagram", "--alt", ALT)
        config = self.layout_config()
        self.assertEqual((config.width, config.numbered, dict(config.overrides)),
                         (693, True, {}))

    def test_wrap_px_override_reaches_layout_and_records_its_option(self):
        code, _, err = self.run_cli("demo.diagram", "--alt", ALT, "--wrap-px", "108")
        self.assertEqual((code, err), (0, ""))
        config = self.layout_config()
        self.assertEqual((config.wrap_px, config.width), (108, 693))
        self.assertEqual(dict(config.overrides), {"wrap_px": "--wrap-px"})
        self.assertEqual(config.host_options["wrap_px"], "--wrap-px")
        self.run_cli("demo.diagram", "--alt", ALT)
        config = self.layout_config()
        self.assertEqual((config.wrap_px, dict(config.overrides)), (112, {}))
        self.assertEqual(config.host_options["wrap_px"], "--wrap-px")

    def test_invalid_wrap_px_exits_two_and_keeps_output(self):
        target = self.root / "out.svg"
        target.write_text("old", encoding="utf-8")
        for value, kind in (("0", "OPTIONS --wrap-px"), ("-3", "OPTIONS --wrap-px"),
                            ("x", "--wrap-px"), ("1.5", "--wrap-px"), ("", "--wrap-px"),
                            ("true", "--wrap-px")):
            with self.subTest(value=value):
                self.stages.calls.clear()
                code, out, err = self.run_cli("demo.diagram", "--alt", ALT, "-o", target,
                                              f"--wrap-px={value}")
                self.assertEqual((code, out), (2, b""))
                self.assertIn(kind, err)
                self.assertEqual(self.stages.calls, {})
                self.assertEqual(target.read_text(encoding="utf-8"), "old")

    def test_render_failure_with_wrap_px_exits_one_and_keeps_output(self):
        self.stages.fail["layout"] = error(Code.WIDTH, Stage.LAYOUT)
        target = self.root / "out.svg"
        target.write_text("old", encoding="utf-8")
        code, out, err = self.run_cli("demo.diagram", "--alt", ALT, "--wrap-px", "108",
                                      "-o", target)
        self.assertEqual((code, out), (1, b""))
        self.assertIn("WIDTH", err)
        self.assertEqual(target.read_text(encoding="utf-8"), "old")

    def test_nonpositive_width_is_rejected(self):
        code, _, err = self.run_cli("demo.diagram", "--alt", ALT, "--width", "0")
        self.assertEqual(code, 2)
        self.assertIn("OPTIONS --width", err)

    def test_providers_and_instance_are_host_settings(self):
        self.run_cli("demo.diagram", "--alt", ALT, "--provider", "elbow",
                     "--provider", "other", "--instance", "lookup")
        args, kwargs = self.stages.calls["load_registry"]
        self.assertEqual((args[0], kwargs), (("elbow", "other"), {"option": "--provider"}))
        _, kwargs = self.stages.calls["render_svg"]
        self.assertEqual(kwargs, {"alt": ALT, "instance": "lookup"})

    def test_usage_errors_exit_two(self):
        for argv in ((), ("demo.diagram", "--bogus"), ("demo.diagram", "--width", "x")):
            with self.subTest(argv=argv):
                code, out, _ = self.run_cli(*argv)
                self.assertEqual((code, out), (2, b""))

    def test_unreadable_or_invalid_source(self):
        code, out, err = self.run_cli("absent.diagram", "--alt", ALT)
        self.assertEqual((code, out), (2, b""))
        self.assertIn("IO", err)
        code, out, err = self.run_cli("-", "--alt", ALT, stdin=b"\xff\xfe")
        self.assertEqual((code, out), (2, b""))
        self.assertIn("UTF-8", err)


class LibraryTests(HostTestCase):
    def test_render_returns_svg_and_geometry(self):
        result = dsl_diagram.render("text", source="demo.diagram", alt=ALT,
                                    providers=["elbow"], instance="lookup", width=700)
        self.assertIsInstance(result, RenderResult)
        self.assertEqual(result.geometry.width, 700)
        self.assertIn('id="lookup"', result.svg)
        self.assertEqual(result.diagnostics, ())
        self.assertEqual(dict(self.layout_config().overrides), {"width": "width"})
        args, kwargs = self.stages.calls["load_registry"]
        self.assertEqual((args[0], kwargs), (("elbow",), {"option": "providers"}))

    def test_wrap_px_override_is_local_to_one_call(self):
        dsl_diagram.render("text", source="demo.diagram", alt=ALT, wrap_px=108)
        config = self.layout_config()
        self.assertEqual((config.wrap_px, dict(config.overrides)), (108, {"wrap_px": "wrap_px"}))
        self.assertEqual(config.host_options["wrap_px"], "wrap_px")
        dsl_diagram.render("text", source="demo.diagram", alt=ALT)
        config = self.layout_config()
        self.assertEqual((config.wrap_px, dict(config.overrides)), (112, {}))

    def test_invalid_wrap_px_is_an_options_error(self):
        for value in (True, False, 0, -1, 1.5, "108", ""):
            with self.subTest(value=value):
                with self.assertRaises(DiagramError) as caught:
                    dsl_diagram.render("text", source="demo.diagram", alt=ALT, wrap_px=value)
                diagnostic, = caught.exception.diagnostics
                self.assertEqual((diagnostic.code, diagnostic.option), (Code.OPTIONS, "wrap_px"))
                self.assertIn(repr(value), diagnostic.message)
                self.assertEqual(caught.exception.exit_status, 2)
                self.assertEqual(self.stages.calls, {})

    def test_anonymous_text_uses_working_directory_config(self):
        dsl_diagram.render("text", alt=ALT)
        self.assertEqual(self.config_path(), self.root / "diagram.toml")
        args, _ = self.stages.calls["parse"]
        self.assertEqual(args, ("text", "<string>"))

    def test_render_raises_diagram_error_with_diagnostics(self):
        self.stages.fail["layout"] = error(Code.ROUTE, Stage.LAYOUT, line=21)
        with self.assertRaises(DiagramError) as caught:
            dsl_diagram.render("text", source="demo.diagram", alt=ALT)
        (diagnostic,) = caught.exception.diagnostics
        self.assertEqual((diagnostic.code, str(diagnostic.span)),
                         (Code.ROUTE, "demo.diagram:21:1"))
        self.assertNotIn("render_svg", self.stages.calls)

    def test_host_errors_are_reported_together(self):
        with self.assertRaises(DiagramError) as caught:
            dsl_diagram.render("text", alt="", width=-1, numbered="yes")
        codes = [(d.code, d.option) for d in caught.exception.diagnostics]
        self.assertEqual(sorted(codes), [(Code.ALT, "alt"), (Code.OPTIONS, "numbered"),
                                         (Code.OPTIONS, "width")])
        self.assertEqual(caught.exception.exit_status, 2)
        self.assertEqual(self.stages.calls, {})

    def test_diagnostics_sort_by_stage_position_and_code(self):
        late = Diagnostic(Code.ROUTE, "r", Stage.LAYOUT, span=Span("a", 1, 1, 1, 2))
        second = Diagnostic(Code.UNKNOWN, "u", Stage.RESOLVE, span=Span("a", 9, 1, 9, 2))
        first = Diagnostic(Code.DUPLICATE, "d", Stage.RESOLVE, span=Span("a", 2, 5, 2, 6))
        self.assertEqual(DiagramError([late, second, first]).diagnostics,
                         (first, second, late))


if __name__ == "__main__":
    unittest.main()
