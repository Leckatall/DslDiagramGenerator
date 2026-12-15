"""G18 contact sheet for the lead's human review (opt-in, not discovered).

    uv run --locked python tests/evidence/contact_sheet.py [OUT_DIR]

Renders every fixture (acceptance F-nested, F-reuse, F-mixed, F-scale 10, the
C10 contract figure, the starter and the six documentation examples with
Lato) in forced light and dark with embedded faces, and screenshots each at
natural size in headless Chrome at 1440 and 390 px wide (narrow figures scroll
in their region, never shrink). Writes PNGs, ``index.html`` (the sheet) and
``review.md`` (the main plan §4 checklist per fixture) to OUT_DIR, default
``build/evidence/<revision>/contact``. A fixture that fails to render is listed
with its diagnostic. Exit 0 when the sheet is written, 77 without Chrome.
"""

from __future__ import annotations

import html
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT / "tests" / "acceptance")]

from browser_output import chrome  # noqa: E402  (t65's harness)
from generate import scale  # noqa: E402
from run import EXAMPLES, lato_toml, revision  # noqa: E402

from dsl_diagram import render, starter  # noqa: E402
from dsl_diagram.model import DiagramError  # noqa: E402

ACC = ROOT / "tests" / "fixtures" / "acceptance"
THEMING = ROOT / "tests" / "fixtures" / "theming"
WIDTHS = (1440, 390)
PAPER = {"light": "#ffffff", "dark": "#14171c"}
CHECKLIST = ("hierarchy", "contrast", "label ownership", "clear endpoints", "wasted space",
             "font selection", "clipping", "crossings")


def fixtures(work: Path) -> list[tuple[str, str, Path, list[str]]]:
    """(name, body, config, providers)."""
    read = lambda p: p.read_text(encoding="utf-8")  # noqa: E731
    chess, build = (lato_toml(ROOT, n, work) for n in ("chess", "build"))
    starter.create(work / "starter")
    cases = [("F-nested", read(ACC / "fulfilment.diagram"), ACC / "fulfilment.toml", ["elbow"]),
             ("F-reuse", read(ACC / "returns.diagram"), ACC / "fulfilment.toml", ["elbow"]),
             ("F-mixed-flat", read(ACC / "mixed-flat.diagram"), ACC / "mixed.toml", ["elbow"]),
             ("F-mixed-pair", read(ACC / "mixed-pair.diagram"), ACC / "mixed.toml", ["elbow"]),
             ("F-scale-10", scale(10), ACC / "fulfilment.toml", ["elbow"]),
             ("C10-contract", read(THEMING / "styled.diagram"), THEMING / "pipeline.toml", []),
             ("starter", read(work / "starter" / starter.SOURCE), work / "starter" / starter.CONFIG, [])]
    for name, project, _ in EXAMPLES:
        cases.append((name, read(ROOT / "docs" / "examples" / f"{name}.diagram"),
                      chess if project == "chess" else build,
                      ["elbow"] if project == "chess" else []))
    return cases


def shoot(browser: str, page: Path, png: Path, width: int, height: int) -> None:
    subprocess.run([browser, "--headless=new", "--disable-gpu", "--no-first-run",
                    "--allow-file-access-from-files", "--virtual-time-budget=3000",
                    f"--window-size={width},{height}", f"--screenshot={png}", page.as_uri()],
                   capture_output=True, timeout=120, check=True)


def main(argv: list[str]) -> int:
    browser = chrome()
    if browser is None:
        print("SKIP: no Chrome or Edge found (set CHROME)")
        return 77
    out = Path(argv[1]) if len(argv) > 1 else ROOT / "build" / "evidence" / revision(ROOT) / "contact"
    out.mkdir(parents=True, exist_ok=True)
    rows, review = [], [f"# Review at natural size ({revision(ROOT)})", "",
                        "Mark each item ok or describe the finding; attach before/after images.", ""]
    with tempfile.TemporaryDirectory(prefix="dsl-contact-") as tmp:
        work = Path(tmp)
        numbering = {name: numbered for name, _, numbered in EXAMPLES}
        for name, body, config, providers in fixtures(work):
            cells = []
            for mode in ("light", "dark"):
                try:
                    result = render(body, source=f"{name}.diagram", config=config,
                                    providers=providers, numbered=numbering.get(name), alt=f"{name} ({mode})",
                                    instance=f"{name}-{mode}".lower(), mode=mode, fonts="embed")
                except DiagramError as exc:
                    cells.append(f"<td colspan=2><pre>{html.escape(str(exc))}</pre></td>")
                    continue
                height = result.geometry.height + 60
                page = work / f"{name}-{mode}.html"
                page.write_text(f"<!DOCTYPE html><html><meta charset='utf-8'><body style='margin:16px;background:"
                                f"{PAPER[mode]}'><div style='overflow-x:auto'>{result.svg}</div>"
                                "</body></html>", encoding="utf-8")
                for width in WIDTHS:
                    png = out / f"{name}-{mode}-{width}.png"
                    shoot(browser, page, png, width, height)
                    cells.append(f"<td><img src='{png.name}' alt='{name} {mode} {width}px' "
                                 f"loading='lazy'><br>{mode} · {width} px</td>")
            rows.append(f"<tr><th>{html.escape(name)}</th>{''.join(cells)}</tr>")
            review += [f"## {name}", ""] + [f"- [ ] {item}:" for item in CHECKLIST] + [""]
    (out / "index.html").write_text(
        "<!DOCTYPE html><html><head><meta charset='utf-8'><title>Contact sheet</title><style>"
        "td{vertical-align:top;font:12px sans-serif}img{max-width:none}</style></head><body>"
        f"<table>{''.join(rows)}</table></body></html>", encoding="utf-8")
    (out / "review.md").write_text("\n".join(review), encoding="utf-8")
    print(f"{len(rows)} fixtures, sheet: {out / 'index.html'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
