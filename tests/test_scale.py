"""G18 scale and repeatability (opt-in: DSL_DIAGRAM_SCALE=1, needs Sphinx).

A many-figure site (10 pages x 30 fences: F-nested, F-reuse and F-scale over
two projects) must build byte-identically twice from clean and with -j 4,
and a no-op incremental rebuild must rewrite no page. F-scale at N=40 must
render under a ceiling set well above the first candidate measurement
(47.5 ms median on the reference machine; see integration-report).
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import dsl_diagram

ROOT = Path(__file__).resolve().parents[1]
ACC = ROOT / "tests" / "fixtures" / "acceptance"
FONTS = ROOT / "dsl_diagram" / "starter_data" / "fonts"
ENABLED = os.environ.get("DSL_DIAGRAM_SCALE") == "1"
CEILING_MS = 1000
sys.path.insert(0, str(ROOT / "tests" / "acceptance"))
from generate import scale  # noqa: E402


def fence(body: str, alt: str) -> str:
    lines = "\n".join("   " + line if line else "" for line in body.splitlines())
    return f".. diagram::\n   :alt: {alt}\n\n{lines}\n"


def project(directory: Path, recolour: bool) -> None:
    text = (ACC / "fulfilment.toml").read_text(encoding="utf-8")
    for key, name in (("regular", "Lato-Regular.ttf"), ("bold", "Lato-Bold.ttf"),
                      ("font_license", "OFL.txt")):
        text = re.sub(rf'^{key} = ".*"$', f'{key} = "{(FONTS / name).as_posix()}"', text, flags=re.M)
    if recolour:
        text = text.replace('fill = "#e4efe0"', 'fill = "#dcebf7"')
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "diagram.toml").write_text(text, encoding="utf-8")


def site(src: Path) -> None:
    bodies = [(ACC / "fulfilment.diagram").read_text(encoding="utf-8"),
              (ACC / "returns.diagram").read_text(encoding="utf-8"), scale(10)]
    (src / "conf.py").write_text("extensions = ['dsl_diagram.sphinx']\n"
                                 "diagram_providers = ['elbow']\n", encoding="utf-8")
    names = []
    for group, recolour in (("north", False), ("south", True)):
        project(src / group, recolour)
        for page in range(5):
            name = f"{group}/page{page}"
            names.append(name)
            fences = [fence(bodies[i % 3], f"Figure {i}") for i in range(30)]
            (src / f"{name}.rst").write_text(f"Page {name}\n{'=' * 20}\n\n" + "\n".join(fences),
                                             encoding="utf-8")
    toc = "\n".join(f"   {n}" for n in names)
    (src / "index.rst").write_text(f"Scale\n=====\n\n.. toctree::\n\n{toc}\n", encoding="utf-8")


def build(src: Path, out: Path, jobs: int) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "sphinx", "-b", "html", "-W", "--keep-going",
                           "-q", "-j", str(jobs), str(src), str(out)],
                          capture_output=True, text=True)


def pages(out: Path) -> dict[str, str]:
    return {p.relative_to(out).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(out.rglob("*.html"))}


@unittest.skipUnless(ENABLED, "set DSL_DIAGRAM_SCALE=1 to run the scale checks")
class Scale(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="dsl-scale-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_render_time_at_forty_is_bounded(self):
        body = scale(40)
        options = dict(source="scale40.diagram", config=ACC / "fulfilment.toml",
                       providers=["elbow"], alt="scale", instance="s")
        dsl_diagram.render(body, **options)
        times = []
        for _ in range(10):
            start = time.perf_counter()
            dsl_diagram.render(body, **options)
            times.append((time.perf_counter() - start) * 1000)
        self.assertLess(statistics.median(times), CEILING_MS)

    def test_many_figure_site_is_repeatable(self):
        try:
            import sphinx  # noqa: F401
        except ImportError:  # pragma: no cover - core-only environment
            self.skipTest("Sphinx is not installed")
        src = self.tmp / "src"
        src.mkdir()
        site(src)
        builds = {}
        for label, jobs in (("first", 1), ("second", 1), ("parallel", 4)):
            out = self.tmp / label
            result = build(src, out, jobs)
            self.assertEqual(result.returncode, 0, result.stderr[-2000:])
            builds[label] = pages(out)
        self.assertEqual(len(builds["first"]), 13)  # index, 10 pages, genindex, search
        self.assertEqual(builds["first"], builds["second"])
        self.assertEqual(builds["first"], builds["parallel"])
        html = (self.tmp / "first" / "north" / "page0.html").read_text(encoding="utf-8")
        self.assertEqual(html.count("<svg"), 30)
        out = self.tmp / "first"
        stamps = {p: p.stat().st_mtime_ns for p in out.rglob("*.html")}
        result = build(src, out, 1)
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])
        rewritten = sorted(p.relative_to(out).as_posix() for p in out.rglob("*.html")
                           if p.stat().st_mtime_ns != stamps.get(p))
        # Sphinx writes genindex and search on every build; no content page may change.
        self.assertEqual([p for p in rewritten if p not in ("genindex.html", "search.html")], [])


if __name__ == "__main__":
    unittest.main()
