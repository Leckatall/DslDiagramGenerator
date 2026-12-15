"""Browser evidence for G02 (modes, host hook, forced colours) and G15
(hostile host CSS, isolation, narrow widths, focusable region).

Run once at acceptance, not per commit:

    uv run --locked --extra sphinx python tests/evidence/browser_output.py [OUT.json]

It renders the starter twice (``auto`` and forced ``dark``, embedded faces),
loads one page per scenario in headless Chrome (``--dump-dom``), reads
computed styles, text ``getBBox`` widths, sizes and focusability from a
script on the page, and checks them. Exit 0 when every check passes, 1 when
one fails, 77 when no Chrome is found (recorded as skipped, G18).
"""

from __future__ import annotations

import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from dsl_diagram import render, starter

CHROMES = (
    os.environ.get("CHROME", ""),
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    "google-chrome", "chromium", "chromium-browser",
)
HOSTILE = ("svg{max-width:100%;width:200px} text{font-size:11px;letter-spacing:3px;"
           "text-transform:uppercase;user-select:none} rect{stroke-width:6px}")
PROBE = """
<script>
function rgb(el, prop) { return el ? getComputedStyle(el)[prop] : null; }
async function probe() {
  await document.fonts.ready;
  const out = [];
  for (const wrap of document.querySelectorAll('.dsl-diagram')) {
    const svg = wrap.querySelector('svg');
    const title = svg.querySelector('text.r-title');
    out.push({
      id: svg.id,
      box_fill: rgb(svg.querySelector('rect.box'), 'fill'),
      title_fill: rgb(title, 'fill'),
      shaft: rgb(svg.querySelector('.shaft'), 'stroke'),
      head: rgb(svg.querySelector('.head'), 'fill'),
      title_size: rgb(title, 'fontSize'),
      letter_spacing: rgb(title, 'letterSpacing'),
      transform: rgb(title, 'textTransform'),
      select: rgb(title, 'userSelect'),
      widths: [...svg.querySelectorAll('text')].map(t => Math.round(t.getBBox().width * 10) / 10),
      svg_width: svg.getBoundingClientRect().width,
      natural: Number(svg.getAttribute('width')),
      scroll: wrap.scrollWidth, client: wrap.clientWidth,
      tab: wrap.tabIndex, named: document.getElementById(wrap.getAttribute('aria-labelledby')) !== null,
    });
  }
  document.getElementById('out').textContent = JSON.stringify(out);
}
probe();
</script>
"""


def chrome() -> str | None:
    for candidate in CHROMES:
        if candidate and (Path(candidate).is_file() or shutil.which(candidate)):
            return shutil.which(candidate) or candidate
    return None


def figures(directory: Path) -> tuple[str, str, dict]:
    starter.create(directory)
    body = (directory / starter.SOURCE).read_text(encoding="utf-8")
    common = {"source": str(directory / starter.SOURCE), "alt": starter.ALT, "fonts": "embed"}
    auto = render(body, instance="a", **common)
    dark = render(body, instance="b", mode="dark", **common)
    return auto.svg, dark.svg, {"looks": len(auto.geometry.looks)}


def page(svgs: list[str], host: str | None, hostile: bool) -> str:
    attribute = f' data-dsl-color-scheme="{host}"' if host else ""
    style = f"<style>{HOSTILE}</style>" if hostile else ""
    titles = [re.search(r'aria-labelledby="([^"]+)"', svg).group(1) for svg in svgs]
    wraps = "".join(
        f'<div class="dsl-diagram" role="region" tabindex="0" aria-labelledby="{title}" '
        f'style="overflow-x:auto">{svg}</div>' for svg, title in zip(svgs, titles))
    return (f"<!DOCTYPE html><html{attribute}><head><meta charset='utf-8'>{style}</head>"
            f"<body>{wraps}<pre id='out'></pre>{PROBE}</body></html>")


def run(browser: str, file: Path, *flags: str) -> list[dict]:
    done = subprocess.run(
        [browser, "--headless=new", "--disable-gpu", "--no-first-run",
         "--virtual-time-budget=4000", "--allow-file-access-from-files", *flags,
         "--dump-dom", file.as_uri()], capture_output=True, text=True, timeout=120, check=False)
    found = re.search(r"<pre id=\"out\">(.*?)</pre>", done.stdout, re.DOTALL)
    if not found or not found.group(1).strip():
        raise RuntimeError(f"no probe output: {done.stderr[-400:]}")
    return json.loads(html.unescape(found.group(1)))


def main(argv: list[str]) -> int:
    browser = chrome()
    if browser is None:
        print("SKIP: no Chrome or Edge found (set CHROME)")
        return 77
    work = Path(tempfile.mkdtemp())
    try:
        auto, dark, info = figures(work / "project")
        light_fill, dark_fill = "rgb(232, 240, 251)", "rgb(29, 46, 69)"  # starter box fill
        checks: list[tuple[str, bool, object]] = []
        results: dict[str, object] = {"browser": browser, **info}

        def scenario(name: str, host: str | None, os_dark: bool, *flags: str,
                     hostile: bool = False, svgs: list[str] | None = None) -> list[dict]:
            file = work / f"{name}.html"
            file.write_text(page(svgs or [auto, dark], host, hostile), encoding="utf-8")
            # Blink's PreferredColorScheme enum: 0 = dark, 1 = light.
            scheme = f"--blink-settings=preferredColorScheme={0 if os_dark else 1}"
            data = run(browser, file, scheme, *flags)
            results[name] = data
            return data

        # G02: 2 figures x {OS light, OS dark} x {no attribute, host light, host dark}
        for os_dark in (False, True):
            for host in (None, "light", "dark"):
                name = f"os-{'dark' if os_dark else 'light'}-host-{host or 'none'}"
                first, second = scenario(name, host, os_dark)
                want = dark_fill if (host == "dark" or (host is None and os_dark)) else light_fill
                checks.append((f"{name}: auto figure follows host, then OS",
                               first["box_fill"] == want, first["box_fill"]))
                checks.append((f"{name}: forced-dark neighbour unchanged",
                               second["box_fill"] == dark_fill, second["box_fill"]))
        forced = scenario("forced-colours", None, False, "--force-high-contrast")
        checks.append(("forced colours: text and lines use system colours",
                       all(f["title_fill"] == f["shaft"] for f in forced), forced[0]["title_fill"]))
        # G15: hostile host CSS leaves measured geometry alone
        plain = scenario("plain", None, False)
        hostile = scenario("hostile", None, False, hostile=True)
        for p, h in zip(plain, hostile):
            checks.append((f"hostile {h['id']}: text widths within 0.5 px",
                           all(abs(a - b) <= 0.5 for a, b in zip(p["widths"], h["widths"])),
                           (p["widths"][:3], h["widths"][:3])))
            checks.append((f"hostile {h['id']}: natural size, our font size and spacing",
                           h["svg_width"] == h["natural"] and h["title_size"] == p["title_size"]
                           and h["letter_spacing"] == "normal" and h["transform"] == "none",
                           (h["svg_width"], h["title_size"], h["letter_spacing"])))
            checks.append((f"hostile {h['id']}: text stays selectable", h["select"] != "none",
                           h["select"]))
        narrow = scenario("narrow-390", None, False, "--window-size=390,900")
        zoom = scenario("zoom-200", None, False, "--window-size=780,900",
                        "--force-device-scale-factor=2")
        for name, data in (("390 px", narrow), ("200% zoom", zoom)):
            for f in data:
                checks.append((f"{name} {f['id']}: scrolls at natural size, focusable, named",
                               f["scroll"] >= f["natural"] and f["svg_width"] == f["natural"]
                               and f["tab"] == 0 and f["named"],
                               (f["scroll"], f["client"], f["svg_width"])))
        results["checks"] = [{"check": c, "pass": ok, "seen": seen} for c, ok, seen in checks]
        failed = [c for c, ok, _ in checks if not ok]
        text = json.dumps(results, indent=1, default=str)
        if len(argv) > 1:
            Path(argv[1]).write_text(text, encoding="utf-8")
        for check, ok, seen in checks:
            print(("PASS" if ok else "FAIL"), check, "" if ok else seen)
        print(f"{len(checks) - len(failed)}/{len(checks)} checks passed")
        return 1 if failed else 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
