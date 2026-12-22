"""Starter copy-out: ``python -m dsl_diagram.starter DIR``.

Uses only the packaged Lato faces, so it needs no reference fonts and ignores
DSL_DIAGRAM_FONTS. Run: python -m unittest discover -s tests
"""

import contextlib
import hashlib
import io
import os
import re
import subprocess
import sys
import tempfile
import tomllib
import unittest
from importlib import resources
from pathlib import Path
from unittest import mock

import dsl_diagram
from dsl_diagram import cli, starter
from dsl_diagram.model import Code, DiagramError

ROOT = Path(__file__).resolve().parents[1]
DATA = resources.files("dsl_diagram").joinpath("starter_data")


def packaged(name):
    item = DATA
    for part in name.split("/"):
        item = item.joinpath(part)
    return item.read_bytes()


def run_main(func, argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        status = func(argv)
    return status, out.getvalue(), err.getvalue()


class TempDir(unittest.TestCase):
    def setUp(self):
        handle = tempfile.TemporaryDirectory(prefix="dsl starter ")
        self.addCleanup(handle.cleanup)
        self.base = Path(handle.name)
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("DSL_DIAGRAM_FONTS", None)


class Resources(unittest.TestCase):
    def test_every_starter_file_is_packaged(self):
        with open(ROOT / "pyproject.toml", "rb") as handle:
            project = tomllib.load(handle)
        data = project["tool"]["setuptools"]["package-data"]["dsl_diagram"]
        self.assertEqual(sorted(data), sorted(f"starter_data/{n}" for n in starter.FILES))

    def test_version_matches_project_metadata(self):
        with open(ROOT / "pyproject.toml", "rb") as handle:
            version = tomllib.load(handle)["project"]["version"]
        self.assertEqual(dsl_diagram.__version__, version)
        self.assertTrue(version.startswith("1.4.0"))

    def test_provenance_checksums_match_fonts(self):
        recorded = {}
        for line in packaged("fonts/SOURCE.txt").decode("utf-8").splitlines():
            match = re.fullmatch(r"([0-9a-f]{64})\s+(\S+)\s*", line)
            if match:
                recorded[match.group(2)] = match.group(1)
        self.assertEqual(set(recorded), {"Lato-Regular.ttf", "Lato-Bold.ttf"})
        for name, digest in recorded.items():
            self.assertEqual(hashlib.sha256(packaged(f"fonts/{name}")).hexdigest(), digest)

    def test_licence_is_ofl(self):
        licence = packaged("fonts/OFL.txt").decode("utf-8")
        self.assertIn("SIL OPEN FONT LICENSE Version 1.1", licence)


class Create(TempDir):
    def test_copies_every_file(self):
        target = self.base / "new dir" / "project"
        status, out, err = run_main(starter.main, [str(target)])
        self.assertEqual((status, err), (0, ""))
        self.assertEqual(
            sorted(p.relative_to(target).as_posix() for p in target.rglob("*") if p.is_file()),
            sorted(starter.FILES),
        )
        for name in starter.FILES:
            self.assertEqual(target.joinpath(*name.split("/")).read_bytes(), packaged(name))
        self.assertIn(starter.ALT, out)

    def test_refuses_to_overwrite_and_writes_nothing(self):
        (self.base / starter.CONFIG).write_text("mine", encoding="utf-8")
        status, out, err = run_main(starter.main, [str(self.base)])
        self.assertEqual((status, out), (2, ""))
        self.assertTrue(err.startswith("IO directory:"), err)
        self.assertEqual((self.base / starter.CONFIG).read_text(encoding="utf-8"), "mine")
        self.assertEqual([p.name for p in self.base.iterdir()], [starter.CONFIG])

    def test_failed_write_removes_partial_output(self):
        target = self.base / "fresh" / "project"
        real_open = open

        def failing_open(path, mode="r", *args, **kwargs):
            if Path(path).name == "Lato-Bold.ttf":
                raise OSError(28, "No space left on device", str(path))
            return real_open(path, mode, *args, **kwargs)

        with (
            mock.patch("dsl_diagram.starter.open", failing_open, create=True),
            self.assertRaises(DiagramError) as caught,
        ):
            starter.create(target)
        self.assertEqual([d.code for d in caught.exception.diagnostics], [Code.IO])
        self.assertFalse((self.base / "fresh").exists())


class Render(TempDir):
    """The copied project renders with its own fonts, without edits."""

    def setUp(self):
        super().setUp()
        self.project = self.base / "my diagrams"
        starter.create(self.project)
        self.source = self.project / starter.SOURCE

    def test_cli_render_from_another_directory(self):
        out_file = self.project / starter.OUTPUT
        cwd = os.getcwd()
        os.chdir(self.base)
        try:
            status, out, err = run_main(
                cli.main, [str(self.source), "--alt", starter.ALT, "-o", str(out_file)]
            )
        finally:
            os.chdir(cwd)
        self.assertEqual((status, out, err), (0, "", ""))
        svg = out_file.read_text(encoding="utf-8")
        self.assertIn('"Lato",sans-serif', svg)  # after the G05 alias under -o
        self.assertIn('font-weight="700"', svg)
        self.assertIn('font-weight="400"', svg)
        texts = " ".join(re.findall(r">([^<>]+)</t(?:ext|span)>", svg))
        for word in ("Starter", "Service", "Client", "Server", "request", "result"):
            self.assertIn(word, texts)
        # CLI -o links the faces relative to the output (G13 host default).
        self.assertIn('src:url("fonts/Lato-Regular.ttf")', svg)
        for embedded in ("base64", "data:"):
            self.assertNotIn(embedded, svg)

    def test_theme_sample_highlights_one_twin_and_passes_strict_contrast(self):
        from dsl_diagram.language import load_config, parse, resolve
        from dsl_diagram.providers import load_registry

        config_path = self.project / starter.CONFIG
        text = config_path.read_text(encoding="utf-8")
        config_path.write_text(text.replace('font_license =', 'contrast_check = "error"\nfont_license =', 1),
                               encoding="utf-8")
        config = load_config(config_path)
        self.assertEqual(config.contrast_check.value, "error")
        self.assertTrue(config.fonts["default"].license.is_file())
        self.assertIn(config.fonts["default"].license, config.files)
        body = self.source.read_text(encoding="utf-8")
        styles = resolve(parse(body, starter.SOURCE), config, load_registry([], config)).styles
        client, server = styles.elements["client"], styles.elements["server"]
        self.assertEqual((server.stroke.light, server.stroke.dark, server.stroke_width),
                         ("#c0392b", "#ff8a7a", 3))
        self.assertNotEqual((client.stroke, client.stroke_width), (server.stroke, server.stroke_width))
        self.assertEqual((client.radius, server.radius), (8, 8))
        result = dsl_diagram.render(body, source=str(self.source), alt=starter.ALT)
        self.assertEqual(result.diagnostics, ())

    def test_missing_copied_font_is_still_a_font_error(self):
        (self.project / "fonts" / "Lato-Bold.ttf").unlink()
        with self.assertRaises(DiagramError) as caught:
            dsl_diagram.render(
                self.source.read_text(encoding="utf-8"), source=str(self.source), alt="x"
            )
        self.assertEqual([d.code for d in caught.exception.diagnostics], [Code.FONT])


class Subprocess(TempDir):
    def test_module_commands_in_a_path_with_spaces(self):
        env = dict(os.environ, PYTHONPATH=str(ROOT))
        target = self.base / "fresh project"
        python = [sys.executable, "-B"]

        def run(*args):
            return subprocess.run(
                [*python, "-m", *args], check=False, cwd=self.base, env=env,
                capture_output=True, text=True, timeout=120,
            )

        made = run("dsl_diagram.starter", str(target))
        self.assertEqual(made.returncode, 0, made.stderr)
        output = target / starter.OUTPUT
        rendered = run("dsl_diagram.cli", str(target / starter.SOURCE),
                       "--alt", starter.ALT, "-o", str(output))
        self.assertEqual((rendered.returncode, rendered.stdout, rendered.stderr), (0, "", ""))
        self.assertIn('"Lato",sans-serif', output.read_text(encoding="utf-8"))
        self.assertEqual(run("dsl_diagram.starter", str(target)).returncode, 2)


if __name__ == "__main__":
    unittest.main()
