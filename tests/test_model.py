"""The model facade and its record modules."""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

from dsl_diagram import model
from dsl_diagram.model import Code, Diagnostic, Span, Stage

ROOT = Path(__file__).resolve().parent.parent
RECORDS = ("_diagnostics", "_project", "_diagram", "_text_metrics", "_scene",
           "_provider_api", "_readonly", "_style")
STAGES = ("_lexical", "_placement", "_parser", "_resolution", "_project_toml",
          "_style_resolution")
PRIVATE = RECORDS + STAGES


class Facade(unittest.TestCase):
    def test_every_export_resolves(self):
        missing = [name for name in model.__all__ if not hasattr(model, name)]
        self.assertEqual(missing, [])

    def test_each_module_imports_first_without_cycles(self):
        for name in PRIVATE + ("model", "language"):
            with self.subTest(name):
                done = subprocess.run([sys.executable, "-B", "-c", f"import dsl_diagram.{name}"],
                                      cwd=ROOT, capture_output=True, text=True, check=False)
                self.assertEqual(done.returncode, 0, done.stderr)

    def test_model_imports_only_records(self):
        code = ("import json, sys, dsl_diagram.model; "
                "print(json.dumps(sorted(m for m in sys.modules if m.startswith('dsl_diagram'))))")
        done = subprocess.run([sys.executable, "-B", "-c", code], cwd=ROOT,
                              capture_output=True, text=True, check=True)
        loaded = set(json.loads(done.stdout))
        allowed = {"dsl_diagram", "dsl_diagram.model"} | {f"dsl_diagram.{m}" for m in RECORDS}
        self.assertLessEqual(loaded, allowed, sorted(loaded - allowed))

    def test_sort_key_shape(self):
        located = Diagnostic(Code.SYNTAX, "m", Stage.PARSE, Span("a.diagram", 3, 4, 3, 5))
        self.assertEqual(located.sort_key, (Stage.PARSE, "a.diagram", 3, 4, "SYNTAX"))
        hosted = Diagnostic(Code.ALT, "m", Stage.HOST, option="alt")
        self.assertEqual(hosted.sort_key, (Stage.HOST, "", 0, 0, "ALT"))


if __name__ == "__main__":
    unittest.main()
