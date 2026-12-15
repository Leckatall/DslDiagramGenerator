"""G18 evidence harness (not discovered by unittest).

Measures render time and SVG size for the six documentation examples with
bundled Lato, by the method of ``baseline-9e38107.json``, plus the acceptance
fixtures and F-scale when the measured tree supports them. The measured tree is
imported in a subprocess with ``PYTHONPATH`` set to it, so an exported old
revision (``git archive 9e38107 | tar -x -C DIR``) is measured on the same
machine as the candidate. Studies in ``docs/examples`` are only read.

    uv run --locked python tests/evidence/run.py [--source DIR] [--out DIR]
        [--baseline JSON] [--repeats 30] [--strict]

Writes ``<out>/perf.json``, ``<out>/manifest.json``, ``<out>/compare.json`` and
one SVG per case (default out: ``build/evidence/<revision>``). Threshold
breaches are reported, never re-baselined; ``--strict`` makes them exit 1.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import statistics
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
ACC = REPO / "tests" / "fixtures" / "acceptance"
# name, project, providers, numbered: as recorded in the baseline.
EXAMPLES = (("opening", "chess", True), ("board-move", "chess", True), ("shared", "chess", False),
            ("pair", "chess", False), ("flat", "chess", False), ("build", "build", False))
FACE = re.compile(r"<style>\s*@font-face.*?</style>\n?", re.S)


def lato_toml(source: Path, name: str, out: Path) -> Path:
    fonts = (source / "dsl_diagram" / "starter_data" / "fonts").as_posix()
    text = (REPO / "docs" / "examples" / f"{name}.toml").read_text(encoding="utf-8")
    text = re.sub(r'^font = ".*"$', 'font = "Lato"', text, flags=re.M)
    text = re.sub(r'^regular = ".*"$', f'regular = "{fonts}/Lato-Regular.ttf"', text, flags=re.M)
    text = re.sub(r'^bold = ".*"$', f'bold = "{fonts}/Lato-Bold.ttf"', text, flags=re.M)
    path = out / f"{name}-lato.toml"
    path.write_text(text, encoding="utf-8")
    return path


def measure(render, body: str, repeats: int, **options) -> tuple[dict, str]:
    start = time.perf_counter()
    first = render(body, **options)
    cold = time.perf_counter() - start
    times, hashes = [], set()
    for _ in range(repeats):
        start = time.perf_counter()
        result = render(body, **options)
        times.append(time.perf_counter() - start)
        hashes.add(hashlib.sha256(result.svg.encode()).hexdigest())
    svg = first.svg
    styles = "".join(re.findall(r"<style>(.*?)</style>", FACE.sub("", svg), re.S))
    faces = sum(len(m.encode()) for m in FACE.findall(svg))
    size = re.search(r'width="(\d+)" height="(\d+)"', svg)
    return dict(
        size=f"{size.group(1)} x {size.group(2)}", svg_bytes=len(svg.encode()),
        style_bytes=len(styles.encode()), face_bytes=faces, heads=len(first.geometry.edges)
        if hasattr(first, "geometry") else svg.count("<polygon"),
        first_ms=round(cold * 1000, 2), median_ms=round(statistics.median(times) * 1000, 2),
        min_ms=round(min(times) * 1000, 2), max_ms=round(max(times) * 1000, 2),
        repeat_hashes=len(hashes), sha256=hashlib.sha256(svg.encode()).hexdigest()[:16]), svg


def worker(source: Path, out: Path, repeats: int) -> dict:
    import dsl_diagram
    from dsl_diagram import render

    module = Path(dsl_diagram.__file__).resolve()
    if not module.is_relative_to(source.resolve()):
        raise SystemExit(f"measured {module}, not the tree {source}")
    configs = {name: lato_toml(source, name, out) for name in ("chess", "build")}
    rows = []
    for name, project, numbered in EXAMPLES:
        body = (REPO / "docs" / "examples" / f"{name}.diagram").read_text(encoding="utf-8")
        row, svg = measure(render, body, repeats, source=f"{name}.diagram",
                           config=configs[project], providers=["elbow"] if project == "chess" else [],
                           alt=f"{name} baseline", numbered=numbered, instance=name)
        rows.append({"name": name, **row})
        (out / f"{name}.svg").write_text(svg, encoding="utf-8")
    sys.path.insert(0, str(REPO / "tests" / "acceptance"))
    from generate import scale

    extra = [("fulfilment", (ACC / "fulfilment.diagram").read_text(encoding="utf-8")),
             ("returns", (ACC / "returns.diagram").read_text(encoding="utf-8"))]
    extra += [(f"scale-{n}", scale(n)) for n in (10, 20, 40)]
    for name, body in extra:
        try:
            row, svg = measure(render, body, repeats, source=f"{name}.diagram",
                               config=ACC / "fulfilment.toml", providers=["elbow"],
                               alt=f"{name} evidence", instance=name)
        except Exception as exc:  # the old tree has no theming: record, do not fail
            rows.append({"name": name, "error": f"{type(exc).__name__}: {str(exc)[:300]}"})
            continue
        rows.append({"name": name, **row})
        (out / f"{name}.svg").write_text(svg, encoding="utf-8")
    return dict(python=sys.version.split()[0], version=getattr(dsl_diagram, "__version__", "?"),
                repeats=repeats, rows=rows)


def compare(perf: dict, baseline: dict) -> list[dict]:
    """G18 thresholds for the unstyled examples, against the same-machine baseline."""
    base = {row["name"]: row for row in baseline["rows"]}
    findings = []
    for row in perf["rows"]:
        old = base.get(row["name"])
        # A baseline export records errors for features it predates. Those
        # cases have no timing or size limits, but still check repeatability.
        if "error" in row:
            if old is not None and "error" not in old:
                findings.append(dict(case=row["name"], check="render", value=row["error"],
                                     limit="success", ok=False))
            continue
        if old is None or "error" in old:
            findings.append(dict(case=row["name"], check="repeat_hashes", value=row["repeat_hashes"],
                                 limit=1, ok=row["repeat_hashes"] == 1))
            continue
        growth = row["style_bytes"] - old["style_bytes"]
        checks = {
            "median_ms": (row["median_ms"], round(1.5 * old["median_ms"] + 5, 2)),
            "style_bytes": (row["style_bytes"], 2048),
            "svg_bytes": (row["svg_bytes"], old["svg_bytes"] + max(growth, 0) + row["face_bytes"]),
            "repeat_hashes": (row["repeat_hashes"], 1),
        }
        for name, (value, limit) in checks.items():
            findings.append(dict(case=row["name"], check=name, value=value, limit=limit,
                                 ok=value <= limit))
        findings.append(dict(case=row["name"], check="size", value=row["size"],
                             limit=old["size"], ok=row["size"] == old["size"], informative=True))
    return findings


def revision(source: Path) -> str:
    try:
        found = subprocess.run(["git", "-C", str(source), "rev-parse", "--short=7", "HEAD"],
                               capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    top = subprocess.run(["git", "-C", str(source), "rev-parse", "--show-toplevel"],
                         capture_output=True, text=True).stdout.strip()
    return found if top and Path(top).resolve() == source.resolve() else "unknown"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--source", type=Path, default=REPO)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--baseline", type=Path, default=HERE / "baseline-9e38107.json")
    parser.add_argument("--repeats", type=int, default=30)
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    source = args.source.resolve()
    if args.worker:
        args.out.mkdir(parents=True, exist_ok=True)
        perf = worker(source, args.out, args.repeats)
        (args.out / "perf.json").write_text(json.dumps(perf, indent=2) + "\n", encoding="utf-8")
        return 0
    rev = revision(source)
    out = (args.out or REPO / "build" / "evidence" / rev).resolve()
    out.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "PYTHONPATH": str(source)}
    subprocess.run([sys.executable, str(Path(__file__).resolve()), "--worker", "--source",
                    str(source), "--out", str(out), "--repeats", str(args.repeats)],
                   env=env, check=True)
    perf = json.loads((out / "perf.json").read_text(encoding="utf-8"))
    baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
    findings = compare(perf, baseline)
    fonts = source / "dsl_diagram" / "starter_data" / "fonts"
    manifest = dict(
        revision=rev, source=str(source), version=perf["version"], python=perf["python"],
        machine=f"{platform.processor() or platform.machine()}, {platform.platform()}",
        baseline=args.baseline.name, repeats=args.repeats,
        fixtures={p.name: sha(p) for p in sorted(ACC.iterdir()) if p.is_file()},
        fonts={p.name: sha(p) for p in sorted(fonts.glob("*.ttf"))},
        svgs={row["name"]: row.get("sha256") for row in perf["rows"]})
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (out / "compare.json").write_text(json.dumps(findings, indent=2) + "\n", encoding="utf-8")
    failed = [f for f in findings if not f["ok"] and not f.get("informative")]
    for f in findings:
        if not f["ok"]:
            note = "note" if f.get("informative") else "OVER"
            print(f"{note} {f['case']} {f['check']}: {f['value']} (limit {f['limit']})")
    print(f"{len(failed)} threshold breach(es); evidence in {out}")
    return 1 if failed and args.strict else 0


if __name__ == "__main__":
    sys.exit(main())
