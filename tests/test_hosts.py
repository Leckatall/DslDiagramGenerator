"""G13 t7: Python, CLI and Sphinx give identical SVG for the same body,
project and options, and the same diagnostics apart from location."""

from __future__ import annotations

import io
import re
import shutil
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

from dsl_diagram import cli, render, starter
from dsl_diagram._diagnostics import DiagramError

try:
    from sphinx.application import Sphinx
    HAVE_SPHINX = True
except ImportError:  # pragma: no cover
    HAVE_SPHINX = False

BAD = {
    "UNKNOWN": 'a = component "A"\na -> missing "go"\n',
    "SYNTAX": 'a = component "A\n',
    "DUPLICATE": 'a = component "A"\na = component "B"\n',
}


def _message(line: str) -> str:
    """A diagnostic's first line without its location."""
    return re.sub(r"^(\w+) \S+?:\d+:\d+:", r"\1:", line.strip())


@unittest.skipUnless(HAVE_SPHINX, "Sphinx is not installed")
class HostParityTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        starter.create(self.root)
        self.body = (self.root / starter.SOURCE).read_text(encoding="utf-8")

    def python(self, body: str, **options):
        return render(body, source=str(self.root / "page.diagram"), config=self.root / "diagram.toml",
                      alt=starter.ALT, instance="index#1", **options)

    def run_cli(self, body: str, *args: str) -> tuple[int, str, str]:
        source = self.root / "page.diagram"
        source.write_text(body, encoding="utf-8")
        out, err = io.BytesIO(), io.StringIO()
        with mock.patch.object(sys, "stdout", mock.Mock(buffer=out)), \
                mock.patch.object(sys, "stderr", err):
            code = cli.main([str(source), "--alt", starter.ALT, "--instance", "index#1",
                             "--fonts", "name", *args])
        return code, out.getvalue().decode("utf-8"), err.getvalue()

    def sphinx(self, body: str, options: str = "") -> tuple[str, str]:
        src = self.root / "site"
        if src.exists():
            shutil.rmtree(src)
        src.mkdir()
        for name in ("diagram.toml", "fonts"):
            target = self.root / name
            (shutil.copytree if target.is_dir() else shutil.copy)(target, src / name)
        (src / "conf.py").write_text('extensions = ["dsl_diagram.sphinx"]\n', encoding="utf-8")
        (src / "index.rst").write_text(
            f"Page\n====\n\n.. diagram::\n   :alt: {starter.ALT}\n   :fonts: name\n{options}\n"
            + textwrap.indent(body, "   "), encoding="utf-8")
        warnings = io.StringIO()
        Sphinx(str(src), str(src), str(src / "_out"), str(src / "_dt"), "html", status=None,
               warning=warnings, freshenv=True).build()
        html = (src / "_out" / "index.html").read_text(encoding="utf-8")
        return html, re.sub(r"\x1b\[[0-9;]*m", "", warnings.getvalue())

    def test_identical_svg_through_every_host(self):
        for mode in ("auto", "dark"):
            with self.subTest(mode=mode):
                expected = self.python(self.body, mode=mode, width=400).svg
                code, out, err = self.run_cli(self.body, "--mode", mode, "--width", "400")
                self.assertEqual((code, err), (0, ""))
                self.assertEqual(out, expected)
                html, _ = self.sphinx(self.body, f"   :mode: {mode}\n   :width: 400\n")
                self.assertEqual(html.count(expected), 1)

    def test_same_diagnostics_apart_from_location(self):
        for code, body in BAD.items():
            with self.subTest(code=code):
                with self.assertRaises(DiagramError) as caught:
                    self.python(body)
                expected = [_message(str(d).splitlines()[0]) for d in caught.exception.diagnostics]
                self.assertEqual(expected[0].split(":")[0], code)
                status, _, err = self.run_cli(body)
                self.assertEqual(status, caught.exception.exit_status)
                cli_lines = [_message(l) for l in err.splitlines() if not l.startswith("  ")]
                self.assertEqual(cli_lines, expected)
                _, log = self.sphinx(body)
                logged = [_message(m) for m in re.findall(r"ERROR: (.*)", log)]
                self.assertEqual(logged, expected)


if __name__ == "__main__":
    unittest.main()
