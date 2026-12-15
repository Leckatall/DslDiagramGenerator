"""G14: content fingerprints, render stamps and incremental Sphinx rebuilds."""

from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path
from unittest import mock

import dsl_diagram
from dsl_diagram import starter

try:
    from sphinx.application import Sphinx

    from dsl_diagram import sphinx as ext
    HAVE_SPHINX = True
except ImportError:  # pragma: no cover - core-only install
    HAVE_SPHINX = False

PACKAGE = Path(dsl_diagram.__file__).resolve().parent


@unittest.skipUnless(HAVE_SPHINX, "Sphinx is not installed")
class FingerprintTest(unittest.TestCase):
    def test_one_byte_changes_the_fingerprint(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        copy = root / "dsl_diagram"
        shutil.copytree(PACKAGE, copy, ignore=shutil.ignore_patterns("__pycache__"))
        before = ext.fingerprint_path(copy)
        self.assertEqual(before, ext.fingerprint_path(PACKAGE))
        svg = copy / "svg.py"
        svg.write_bytes(svg.read_bytes().replace(b"SVG_NS", b"SVG_NZ", 1))
        self.assertNotEqual(ext.fingerprint_path(copy), before)
        self.assertRegex(before, r"^[0-9a-f]{16}$")

    def test_stable_across_processes_and_hash_seeds(self):
        code = "from dsl_diagram import sphinx; print(sphinx.fingerprint('dsl_diagram'))"
        prints = {subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                                 check=True, env={**os.environ, "PYTHONHASHSEED": seed}
                                 ).stdout.strip() for seed in ("1", "2", "3")}
        self.assertEqual(prints, {ext.fingerprint("dsl_diagram")})

    def test_render_stamp_records_version_and_fingerprint(self):
        with mock.patch.object(ext, "provider_entry_points", return_value=()):
            stamp = ext.render_stamp(["elbow"])
        self.assertEqual(stamp[0], ("dsl-diagram", ext._own_version(),
                                    ext.fingerprint("dsl_diagram")))
        self.assertEqual(stamp[1], ("elbow", "missing", ""))


@unittest.skipUnless(HAVE_SPHINX, "Sphinx is not installed")
class RebuildTest(unittest.TestCase):
    def setUp(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        self.root, self.src = root, root / "src"
        starter.create(self.src)
        body = textwrap.indent((self.src / starter.SOURCE).read_text(encoding="utf-8"), "   ")
        (self.src / "index.rst").write_text(
            f"Starter\n=======\n\n.. toctree::\n\n   other\n\n.. diagram::\n"
            f"   :alt: {starter.ALT}\n\n{body}", encoding="utf-8")
        (self.src / "other.rst").write_text("Other\n=====\n\nText.\n", encoding="utf-8")
        (self.src / "conf.py").write_text('extensions = ["dsl_diagram.sphinx"]\n',
                                          encoding="utf-8")

    def build(self, fresh: bool = False, out: str = "out") -> tuple[set[str], str]:
        status = io.StringIO()
        app = Sphinx(str(self.src), str(self.src), str(self.root / out),
                     str(self.root / f"dt-{out}"), "html", status=status,
                     warning=io.StringIO(), freshenv=fresh)
        app.build()
        log = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", status.getvalue())
        read = set(re.findall(r"reading sources\.\.\. \[[ \d]+%\] (\S+)", log))
        return read, log

    def html(self, out: str = "out") -> str:
        return (self.root / out / "index.html").read_text(encoding="utf-8")

    def touch(self, path: Path, text: str) -> None:
        time.sleep(0.05)
        path.write_text(text, encoding="utf-8")
        stamp = time.time() + 2
        os.utime(path, (stamp, stamp))

    def test_toml_edit_rereads_only_diagram_pages_and_matches_fresh(self):
        read, log = self.build(fresh=True)
        self.assertEqual(read, {"index", "other"})
        self.assertRegex(log, r"dsl-diagram \S+ from .*dsl_diagram \(fp [0-9a-f]{16}\)")
        toml = self.src / "diagram.toml"
        self.touch(toml, toml.read_text(encoding="utf-8").replace("#e8f0fb", "#e8f0fa"))
        read, _ = self.build()
        self.assertEqual(read, {"index"})
        self.assertIn("#e8f0fa", self.html())
        self.build(fresh=True, out="fresh")
        self.assertEqual(self.html(), self.html("fresh"))

    def test_unrelated_page_edit_rereads_no_diagram_page(self):
        self.build(fresh=True)
        self.touch(self.src / "other.rst", "Other\n=====\n\nChanged.\n")
        read, _ = self.build()
        self.assertEqual(read, {"other"})

    def test_code_change_at_the_same_version_rereads(self):
        self.build(fresh=True)
        changed = (("dsl-diagram", ext._own_version(), "0" * 16),)
        with mock.patch.object(ext, "render_stamp", return_value=changed):
            read, _ = self.build()
        self.assertEqual(read, {"index"})

    def test_failed_page_is_reread_once_the_font_exists(self):
        fonts = self.src / "fonts"
        bold = fonts / "Lato-Bold.ttf"
        saved = bold.read_bytes()
        bold.unlink()
        self.build(fresh=True)
        self.assertIn("dsl-diagram-error", self.html())
        time.sleep(0.05)
        bold.write_bytes(saved)
        read, _ = self.build()
        self.assertIn("index", read)
        self.assertNotIn("dsl-diagram-error", self.html())
        self.assertIn("<svg", self.html())

    def test_replaced_face_gets_a_new_content_address(self):
        self.build(fresh=True)
        first = set(re.findall(r"fonts/([0-9a-f]{12})/Lato-Regular", self.html()))
        regular = self.src / "fonts" / "Lato-Regular.ttf"
        regular.write_bytes(regular.read_bytes() + b"\0" * 4)  # same face, new bytes
        os.utime(regular, (time.time() + 2,) * 2)
        self.build()
        second = set(re.findall(r"fonts/([0-9a-f]{12})/Lato-Regular", self.html()))
        self.assertTrue(first and second and first != second)
        for digest in second:
            self.assertTrue((self.root / "out" / "_static" / "dsl-diagram" / "fonts" / digest
                             / "Lato-Regular.ttf").is_file())


if __name__ == "__main__":
    unittest.main()
