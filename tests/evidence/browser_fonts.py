"""Browser evidence for G05 font delivery (opt-in, not discovered).

    uv run --locked --extra sphinx python tests/evidence/browser_fonts.py [OUT.json]

Headless Chrome (``browser_output.chrome``) loads, at 1440 and 390 px:

- ``standalone``: the starter inline in a page beside ``fonts/`` (``link``);
- ``two-projects``: two figures on one page whose projects both call their
  family "Lato" with different files (the second is generated);
- ``sphinx-depth-0`` and ``sphinx-depth-2``: pages of a built Sphinx site.

For every ``<text>`` it compares ``getComputedTextLength()`` with the advance
sum of the measured face (alias in the computed family -> project face by
weight) within 0.1 px. It also checks that ``document.fonts`` has each figure's
alias ``loaded`` at 400 and 700, and that every ``url()`` file's SHA-256 equals
the measured face. ``fallback`` removes the fonts: widths must change and the
text must stay visible. Exit 0 pass, 1 fail, 77 no Chrome (skipped, G18).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT / "tests" / "fixtures" / "fonts")]

from browser_output import chrome, run  # noqa: E402  (t65's harness)
from make_fonts import build_family  # noqa: E402

from dsl_diagram import render, starter  # noqa: E402
from dsl_diagram._font_delivery import face_alias  # noqa: E402
from dsl_diagram.metrics import load_face  # noqa: E402

TOLERANCE = 0.1
VIEWPORTS = (1440, 390)
PROBE = """
<pre id="out"></pre>
<script>
async function probe() {
  await document.fonts.ready;
  const faces = [...document.fonts].map(f => ({family: f.family.replace(/"/g, ''),
                                               weight: String(f.weight), status: f.status}));
  const figures = [...document.querySelectorAll('svg[id^="dsl-"]')].map(svg => ({
    id: svg.id,
    texts: [...svg.querySelectorAll('text')].flatMap(t => {
      const walker = document.createTreeWalker(t, NodeFilter.SHOW_TEXT);
      const runs = []; let offset = 0;
      for (let node = walker.nextNode(); node; node = walker.nextNode()) {
        const n = node.data.length, cs = getComputedStyle(node.parentElement);
        if (n) runs.push({text: node.data, length: t.getSubStringLength(offset, n),
                          size: parseFloat(cs.fontSize), weight: cs.fontWeight,
                          family: cs.fontFamily, visible: t.getBBox().width > 0});
        offset += n;
      }
      return runs;
    })}));
  document.getElementById('out').textContent = JSON.stringify({faces, figures});
}
probe();
</script>
"""


def faces_of(regular: Path, bold: Path, family: str) -> tuple[str, dict]:
    r, b = load_face(regular, family=family, bold=False), load_face(bold, family=family, bold=True)
    return face_alias(r.sha256, b.sha256), {400: r, 700: b}


def page(directory: Path, svgs: list[str]) -> Path:
    file = directory / "page.html"
    file.write_text("<!DOCTYPE html><html><head><meta charset='utf-8'></head><body>"
                    + "".join(f"<div class='dsl-diagram'>{s}</div>" for s in svgs)
                    + PROBE + "</body></html>", encoding="utf-8")
    return file


def other_lato(directory: Path) -> Path:
    """A project whose family is also "Lato", with different (generated) files."""
    starter.create(directory)
    build_family(directory / "fonts", "Lato", advance=540)
    return directory / starter.CONFIG


def sphinx_site(work: Path) -> tuple[Path, Path]:
    from sphinx.application import Sphinx

    src = work / "site-src"
    starter.create(src)
    body = (src / starter.SOURCE).read_text(encoding="utf-8")
    fence = (".. diagram::\n   :alt: Starter\n\n"
             + "\n".join("   " + line if line else "" for line in body.splitlines())
             + "\n\n.. raw:: html\n\n" + "\n".join("   " + line for line in PROBE.splitlines()))
    deep = src / "guide" / "deep"
    deep.mkdir(parents=True)
    shutil.copy(src / starter.CONFIG, deep / starter.CONFIG)
    text = (deep / starter.CONFIG).read_text(encoding="utf-8").replace('"fonts/', '"../../fonts/')
    (deep / starter.CONFIG).write_text(text, encoding="utf-8")
    (src / "conf.py").write_text("extensions = ['dsl_diagram.sphinx']\n", encoding="utf-8")
    (src / "index.rst").write_text("Home\n====\n\n.. toctree::\n\n   guide/deep/page\n\n" + fence,
                                   encoding="utf-8")
    (deep / "page.rst").write_text("Deep\n====\n\n" + fence, encoding="utf-8")
    out = work / "site"
    Sphinx(str(src), str(src), str(out), str(work / "doctrees"), "html", status=None,
           warning=None, freshenv=True).build()
    return out / "index.html", out / "guide" / "deep" / "page.html"


def urls_match(file: Path, known: dict) -> list[str]:
    """Every url() in the page resolves to a file whose digest is a measured face."""
    measured = {face.sha256 for faces in known.values() for face in faces.values()}
    problems = []
    for url in re.findall(r'url\("([^"]+)"\)', file.read_text(encoding="utf-8")):
        target = (file.parent / unquote(url)).resolve()
        if not target.is_file() or hashlib.sha256(target.read_bytes()).hexdigest() not in measured:
            problems.append(url)
    return problems


def check_widths(data: dict, known: dict) -> tuple[bool, dict]:
    worst, unmatched, aliases, worst_text = 0.0, [], set(), None
    for figure in data["figures"]:
        for t in figure["texts"]:
            alias = t["family"].split(",")[0].strip().strip('"')
            faces = known.get(alias)
            if faces is None:
                unmatched.append(t["text"])
                continue
            aliases.add(alias)
            face = faces[700 if int(t["weight"]) >= 600 else 400]
            expected = sum(face.glyphs[ord(c)].advance for c in t["text"]) * t["size"] / face.units_per_em
            if abs(expected - t["length"]) > worst:
                worst, worst_text = abs(expected - t["length"]), (t["text"], round(expected, 2),
                                                                  round(t["length"], 2), t["size"])
    loaded = {(f["family"], f["weight"]) for f in data["faces"] if f["status"] == "loaded"}
    missing = [(a, w) for a in aliases for w in ("400", "700") if (a, w) not in loaded]
    ok = not unmatched and worst <= TOLERANCE and not missing and aliases
    return bool(ok), {"worst_px": round(worst, 4), "worst_text": worst_text, "aliases": sorted(aliases),
                      "unmatched": unmatched[:3], "not_loaded": missing}


def main(argv: list[str]) -> int:
    browser = chrome()
    if browser is None:
        print("SKIP: no Chrome or Edge found (set CHROME)")
        return 77
    windir = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    system_lato = sorted(p.name for p in windir.glob("Lato*")) if windir.is_dir() else []
    work = Path(tempfile.mkdtemp(prefix="dsl-fonts-"))
    checks: list[tuple[str, bool, object]] = [("no system Lato installed", not system_lato,
                                                system_lato)]
    results: dict[str, object] = {"browser": browser}
    try:
        one = work / "standalone"
        starter.create(one)
        body = (one / starter.SOURCE).read_text(encoding="utf-8")
        known = dict([faces_of(one / "fonts/Lato-Regular.ttf", one / "fonts/Lato-Bold.ttf", "Lato")])
        standalone = page(one, [render(body, source=str(one / starter.SOURCE), alt="Starter",
                                       instance="s", fonts="link", font_base=one).svg])
        two = work / "two"
        vendor = other_lato(two / "b")
        starter.create(two / "a")
        known.update([faces_of(two / "b/fonts/Lato-Regular.ttf", two / "b/fonts/Lato-Bold.ttf", "Lato")])
        pair = page(two, [render(body, source=str(two / d / starter.SOURCE), alt="Starter",
                                 instance=d, fonts="link", font_base=two).svg for d in ("a", "b")])
        scenarios = {"standalone": standalone, "two-projects": pair}
        try:
            scenarios["sphinx-depth-0"], scenarios["sphinx-depth-2"] = sphinx_site(work)
        except ImportError:
            checks.append(("Sphinx pages (skipped: Sphinx not installed)", True, None))
        for name, file in scenarios.items():
            problems = urls_match(file, known)
            checks.append((f"{name}: every url() is a measured face", not problems, problems))
            for width in VIEWPORTS:
                data = run(browser, file, f"--window-size={width},1000")
                ok, seen = check_widths(data, known)
                results[f"{name}@{width}"] = seen
                checks.append((f"{name} @{width}px: widths within {TOLERANCE} px, aliases loaded",
                               ok, seen))
                if name == "two-projects":
                    per_figure = [{t["family"].split(",")[0] for t in f["texts"]}
                                  for f in data["figures"]]
                    checks.append((f"{name} @{width}px: each figure names its own alias",
                                   len(per_figure) == 2 and all(len(a) == 1 for a in per_figure)
                                   and per_figure[0] != per_figure[1], per_figure))
        shutil.rmtree(one / "fonts")
        data = run(browser, standalone, "--window-size=1440,1000")
        texts = [t for f in data["figures"] for t in f["texts"]]
        ok, seen = check_widths(data, known)
        results["fallback"] = seen
        checks.append(("fallback without fonts: widths change, text stays visible",
                       not ok and seen["worst_px"] > TOLERANCE and all(t["visible"] for t in texts),
                       seen))
        results["checks"] = [{"check": c, "pass": ok, "seen": s} for c, ok, s in checks]
        if len(argv) > 1:
            Path(argv[1]).write_text(json.dumps(results, indent=1, default=str), encoding="utf-8")
        failed = [c for c, ok, _ in checks if not ok]
        for check, ok, seen in checks:
            print("PASS" if ok else "FAIL", check, "" if ok else seen)
        print(f"{len(checks) - len(failed)}/{len(checks)} checks passed")
        return 1 if failed else 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
