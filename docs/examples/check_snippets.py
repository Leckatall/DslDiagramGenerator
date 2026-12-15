"""Exercise reviewed examples in a fresh copy. Run from the checkout with the Sphinx extra."""

from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import tomllib
import xml.etree.ElementTree as ET

from dsl_diagram import DiagramError, render

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
import reference_fonts

# In reading order. Only reviewed shell and Python bodies can be executed.
# Truncated SHA-256 over UTF-8 with LF and a final newline. Review the diff
# before changing a fingerprint. Other cases are consumed as data.
CASES = {
    "README.md": "starter python narrow development",
    "docs/authoring.md": "flows backing site wheel pin turn editable",
    "docs/chess-diagrams.md": "graphviz",
    "docs/examples/errors.md": "small cross cycle",
    "docs/examples/page.md": "opening pair",
    "docs/examples/README.md": "examples",
    "docs/examples/themed/page.md": "styled plain lab",
    "docs/handbook/changes.md": "build synthetic focused",
    "docs/handbook/decisions.md": "blocked",
    "docs/handbook/layout.md": "bypass sum",
    "docs/handbook/model.md": "forward tree",
    "docs/handbook/output.md": "placement diagnose",
    "docs/handbook/providers.md": "local install gateway legacy",
    "docs/handbook/README.md": "pipeline",
    "docs/handbook/walkthrough.md": "exchange sequence shapes rewrap options reference",
    "docs/spec.md": "lookup grammar compile api cli conf",
}
REVIEWED = {
    "starter": "62211ec008e7fd8f", "python": "a36d67a628f4cea8",
    "narrow": "4c1aff6495d0eca4", "development": "8e53d2b09fb12930",
    "flows": "3bdf61a78706a1ce", "site": "abc0bd7deab95fcf",
    "wheel": "f2913a300f994cdd", "pin": "bc93793501bee5ea",
    "editable": "a9ba25d59a8e181c", "examples": "e5c6de391499f2d5",
    "build": "4b5c14ce06f263b1", "synthetic": "2f74310724d21b0c",
    "focused": "02768e8740835f43", "diagnose": "dc2fd1f12ac19edc",
    "install": "2960346b87ef6508", "legacy": "8ecc7725e0159f9d",
    "rewrap": "7b95804879072787", "reference": "e5c6de391499f2d5",
    "api": "f3ee7055b8fcbeed", "cli": "7b9fe02f6b96eae5", "conf": "5091927b7e7c352b",
}
FENCE = re.compile(r"^```([^\n]*)\n(.*?)^```[ \t]*$", re.M | re.S)
BODY, LOCATION = {}, {}


def read(path):
    return Path(path).read_text(encoding="utf-8")


def write(path, text):
    Path(path).write_text(text, encoding="utf-8")


def links(file, text):
    for match in re.finditer(r"\]\(([^)\s]+)\)", text):
        url = match[1]
        if url.startswith(("https:", "http:")):
            continue
        path, _, anchor = url.partition("#")
        target = file.parent / path if path else file
        where = f"{file}:{text.count(chr(10), 0, match.start()) + 1}: {url}"
        assert target.exists(), where
        if not anchor:
            continue
        lines = read(target).splitlines()
        if anchor.startswith("L"):
            start, _, end = anchor[1:].partition("-L")
            assert 1 <= int(start) <= int(end or start) <= len(lines), where
            if target.suffix == ".py":
                assert lines[int(start)-1].startswith(("def ", "class ")), where
        else:
            assert anchor in {re.sub(r"[^\w -]", "", h.lower()).replace(" ", "-")
                              for h in lines if h.startswith("#") for h in [h.lstrip("# ")]}, where


def inventory():
    paths = [Path("README.md"), *Path("docs").rglob("*.md")]
    assert set(CASES) == {p.as_posix() for p in paths}, "update Markdown inventory"
    for path in paths:
        text = read(path)
        links(path, text)
        names = CASES[path.as_posix()].split()
        matches = list(FENCE.finditer(text))
        assert len(names) == len(matches) == text.count("```") / 2, f"{path}:1: check fences"
        for name, match in zip(names, matches, strict=True):
            language, body = match.groups()
            where = f"{path}:{text.count(chr(10), 0, match.start()) + 1}: {name}"
            assert name not in BODY, where
            LOCATION[name], BODY[name] = where, body
            expected = ("python" if name in {"python", "synthetic", "diagnose", "api", "conf"}
                        else "sh" if name in REVIEWED else
                        "{diagram}" if name in {"styled", "plain", "lab", "opening", "pair", "lookup"}
                        else "mermaid" if name in {"pipeline", "sequence", "tree"} else
                        {"graphviz": "dot", "shapes": "xml", "backing": "toml"}.get(name, "text"))
            assert language == expected, f"{where}: expected {expected}"
            if name in REVIEWED:
                digest = hashlib.sha256(body.encode()).hexdigest()[:16]
                assert digest == REVIEWED[name], f"{where}: review changed commands ({digest})"
    assert REVIEWED.keys() <= BODY.keys()
    print(f"{len(BODY)} fences, {len(paths)} Markdown files", flush=True)


def run(args, cwd=".", status=0, stdin=None):
    env = os.environ.copy()
    for key in ("VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT", "UV_PROJECT", "PYTHONPATH"):
        env.pop(key, None)
    env["PYTHONUTF8"] = "1"
    binary = Path(".venv/Scripts" if os.name == "nt" else ".venv/bin").absolute()
    env["PATH"] = str(binary) + os.pathsep + env["PATH"]
    if args[0] in {"dsl-diagram", "sphinx-build"}:
        args = [shutil.which(args[0], path=str(binary)) or args[0], *args[1:]]
    result = subprocess.run(args, cwd=cwd, env=env, input=stdin, capture_output=True,
                            encoding="utf-8", errors="replace")
    assert result.returncode == status, (args, result.returncode, result.stdout[-500:], result.stderr[-1500:])
    return result.stdout, result.stderr


def commands(name):
    assert name in REVIEWED
    return [shlex.split(line) for line in BODY[name].splitlines()]


def execute(name, cwd="."):
    for args in commands(name):
        run(args, cwd)


def python(name, cwd="."):
    assert name in REVIEWED
    return run([sys.executable, "-c", BODY[name]], cwd)[0]


def dimensions(svg):
    return tuple(int(svg.get(key)) for key in ("width", "height"))


def signature(svg):
    # Ignore host IDs, delivery CSS and other instance-specific attributes.
    return (dimensions(svg), svg[0].text,
            [(node.tag, node.text, tuple((key, node.get(key)) for key in
              ("data-edge", "points", "x", "y", "width", "height", "rx", "class")))
             for node in svg.iter() if node.tag.split("}")[-1] in
             {"rect", "polyline", "polygon", "tspan", "g", "path"}])


def figures(path):
    page = read(path)
    roots = [ET.fromstring(s) for s in re.findall(r"<svg .*?</svg>", page, re.S)]
    assert len({r.get("aria-labelledby") for r in roots}) == len(roots) > 0
    assert page.count('role="region" tabindex="0"') >= len(roots)
    return roots


def portable():
    sync, create, cli = commands("starter")
    run(sync)
    output, _ = run(create)
    assert len(list(p for p in Path("demo").rglob("*") if p.is_file())) == 6
    run(create, status=2)
    printed = shlex.split(output.split("Render: ")[1].strip())
    run(printed)
    run(cli)
    original = read("demo/starter.svg")
    assert dimensions(ET.fromstring(original)) == (382, 216) and "Lato-Regular.ttf" in original
    _, error = run(cli + ["--width", "360"], status=1)
    assert "WIDTH" in error and "108" in error and read("demo/starter.svg") == original
    python("python")
    assert "base64," in read("demo/starter.svg")
    execute("narrow")
    assert dimensions(ET.parse("demo/narrow.svg").getroot()) == (340, 256)
    shutil.copytree("docs/examples/themed", "demo", dirs_exist_ok=True)
    execute("flows")
    execute("site")
    pages = figures("site/page.html")
    assert len(pages) == 3 and "data-theme" in read("site/page.html")
    theme = Path("demo/theme.toml")
    config = read(theme)
    tomllib.loads(BODY["backing"])
    for name, size, page in zip(("styled", "plain", "lab"), ((362, 148), (158, 228), (108, 172)), pages):
        header, body = BODY[name].split("\n\n", 1)
        assert body.strip() == read(f"demo/{name}.diagram").strip(), LOCATION[name]
        alt = header.removeprefix(":alt: ")

        def draw():
            return render(body, alt=alt, config=theme, scheme_attribute="data-theme")

        write(theme, config)
        result = draw()
        assert not result.diagnostics and dimensions(page) == size, LOCATION[name]
        cli = ET.parse(f"demo/{name}.svg").getroot()
        assert signature(page) == signature(cli) == signature(ET.fromstring(result.svg)), LOCATION[name]
        scene = result.geometry
        edge = scene.looks[scene.edge(1).look]
        if name == "styled":
            release = scene.looks[scene.node("output").look]
            assert (release.radius, release.stroke_width, edge.head_size) == (0, 3, 12)
            assert edge.label.colour.light == "#4b3a80"
        write(theme, config + "\n" + BODY["backing"])
        changed = draw().geometry
        backing = changed.looks[changed.edge(1).look].label_backing
        assert backing.light == "#eef2f7" and backing.dark == edge.label_backing.dark
        assert changed.geometry_key() == scene.geometry_key()
        write(theme, config.replace("[kind_styles.job]", "[kind_styles.job]\ntitle_size = 22"))
        assert (draw().geometry.geometry_key() == scene.geometry_key()) == (name == "lab")
    write(theme, config)
    print("Starter, width advice, theme edits and three hosts OK", flush=True)


def failure(text, config, code, position=None, **opts):
    try:
        render(text, config=config, alt="Failure example", **opts)
    except DiagramError as error:
        problem = error.diagnostics[0]
        assert problem.code == code and problem.fix, problem
        if position:
            assert (problem.span.line, problem.span.column) == position, problem
        return str(problem)
    raise AssertionError(f"expected {code} for {text}")


def diagnostics():
    config = Path("demo/check.toml")
    original = read("demo/diagram.toml").replace("[kinds]", '[kinds]\ngateway = "elbow.transit"\nport = "elbow.transit"\nlayer = "frame"')
    write(config, 'contrast_check = "error"\n' + original)
    opts = dict(config=config, providers=["elbow"])
    for name in ("small", "forward", "cross", "bypass", "turn"):
        result = render(BODY[name], alt=name, **opts)
        assert not result.diagnostics, LOCATION[name]
        if name == "turn":
            assert result.svg.count("data-edge=") == result.svg.count('class="head ') == 2
    failure(BODY["cycle"], code="ROUTE", position=(9, 1), **opts)
    failure(BODY["blocked"], code="ROUTE", **opts)
    failure(BODY["turn"].replace('"Public"', '"Public" type "Bad"'), code="ROLE", **opts)
    rows = re.findall(r"^\| (Replace line (\d+) with|Append) `(.+?)` \| `(\w+) (\d+):(\d+)`",
                      read("docs/examples/errors.md"), re.M)
    assert len(rows) == 12
    for _, line, edit, code, row, col in rows:
        lines = BODY["small"].splitlines()
        if line:
            lines[int(line)-1] = edit
        else:
            lines.append(edit)
        failure("\n".join(lines), code=code, position=(int(row), int(col)), **opts)
    t = read("demo/theme.toml")
    body = read("demo/styled.diagram")
    write(config, t + '\n[styles.caption]\nlabel_colour = "ink"\n')
    failure(body.replace("@highlight", "@missing", 1), config, "UNKNOWN")
    failure(body.replace("@highlight", "@caption", 1), config, "KIND")
    write(config, t.replace("radius = 0", "radius = 33"))
    failure(body, config, "CONFIG", (t.splitlines().index("radius = 0") + 1, 10))
    write(config, t.replace("OFL.txt", "missing.txt"))
    failure(body, config, "FONT", fonts="embed")
    low = t + '\n[role_styles.message.light]\nlabel_colour = "#ffffff"\n'
    write(config, low)
    lab = read("demo/lab.diagram")
    failure(lab, config, "CONFIG")
    args = ["dsl-diagram", "demo/lab.diagram", "--config", str(config), "--alt", "Lab", "-o", "warning.svg"]
    write("warning.svg", "old")
    _, err = run(args, status=2)
    assert "CONFIG" in err and read("warning.svg") == "old"
    write(config, low.replace('"error"', '"warn"'))
    _, err = run(args)
    assert "CONFIG" in err and ET.parse("warning.svg").getroot().get("width") == "108"
    print("Source and theme diagnostics OK", flush=True)


def providers():
    execute("install")
    args, = commands("legacy")
    base = read("demo/diagram.toml").replace("[kinds]", '[kinds]\ngateway = "legacy_gateway.transit"')
    base += '\n[kind_styles.gateway]\nstroke = "ink"\n'
    rich = BODY["gateway"].replace('"API gateway"', '"API gateway" "Public"')
    for source, radius, provider, code, status in (
        (BODY["gateway"], "", "legacy_gateway", "", 0),
        (rich, "", "legacy_gateway", "KIND", 1),
        (BODY["gateway"], "radius = 16", "legacy_gateway", "CONFIG", 2),
        (rich, "radius = 16", "rich_gateway", "", 0),
    ):
        write("demo/gateway.diagram", source)
        write("demo/gateway.toml", (base + radius).replace("legacy_gateway", provider))
        _, error = run([provider if arg == "legacy_gateway" else arg for arg in args], status=status)
        assert code in error, error
        if not status:
            assert ("Public" in read("demo/gateway.svg")) == bool(radius)
    print("Installed legacy and rich providers OK", flush=True)


def reference():
    d = Path("docs/examples")
    assert BODY["compile"].strip() == read(d / "build.diagram").strip()
    assert BODY["opening"] == BODY["lookup"]
    opening = read(d / "opening.diagram")
    assert BODY["exchange"].splitlines() == opening.splitlines()[20:22]
    for name in ("opening", "pair"):
        assert BODY[name].split("\n\n", 1)[1].strip() == read(d / (name + ".diagram")).strip()
    assert "692 752" in python("synthetic")
    assert "16       + 96 + 83  +    128     +     16        = 339 px" in BODY["sum"]
    assert 'style     = "@" id' in BODY["grammar"]
    for family, project in (("Consolas", "build"), ("Arial", "chess")):
        try:
            folder = reference_fonts.locate(family)
        except reference_fonts.Unavailable as err:
            print("SKIP", err)
            continue
        config = d / (project + ".toml")
        write(config, read(config).replace("fonts/", folder.as_posix() + "/"))
        if family == "Consolas":
            scene = render(BODY["compile"], config=config, alt="Build").geometry
            assert (scene.width, scene.height) == (153, 172)
            write(config, read(config).replace("[kinds]", '[kinds]\npackage = "box"'))
            other = render(BODY["compile"].replace("artifact", "package"), config=config, alt="Build")
            assert scene.geometry_key() == other.geometry.geometry_key()
            continue
        python("api", d)
        svg = read(d / "lookup.svg")
        assert all(line in svg for line in BODY["shapes"].splitlines()), LOCATION["shapes"]
        assert BODY["placement"].strip() in python("diagnose"), LOCATION["placement"]
        execute("cli", d)
        assert signature(ET.fromstring(svg)) == signature(ET.parse(d / "lookup.svg").getroot())
        execute("rewrap", d)
        assert dimensions(ET.parse(d / "lookup.svg").getroot()) == (683, 775)
        site = Path("chess")
        site.mkdir()
        write(site / "conf.py", BODY["conf"])
        shutil.copy2(config, site)
        page = read(d / "page.md")
        for width, height, text in [(692, 755, page), (683, 775, page.replace(":width: 693", BODY["options"].strip()))]:
            write(site / "page.md", text)
            run(["sphinx-build", "-E", "-W", "-b", "html", "chess", "lookup"])
            roots = figures("lookup/page.html")
            assert [dimensions(root) for root in roots] == [(width, height), (339, 218)]
        for i, line in enumerate(BODY["local"].splitlines(), 3):
            group = svg.split(f'data-edge="{i}"')[1].split("</g>")[0]
            points = [(int(x)+496, int(y)+178) for x, y in re.findall(r"\((\d+), (\d+)\)", line)]
            assert f"{points[1][0]},{points[1][1]}" in group
    print("Handbook and available reference renders OK", flush=True)


def historical():
    for tool, names in [("dot", ["graphviz"]), ("mmdc", ["tree", "pipeline", "sequence"])]:
        exe = shutil.which(tool)
        if not exe:
            print("SKIP", tool, names)
            continue
        for name in names:
            write(name + ".txt", BODY[name])
            args = ["-Tsvg", name + ".txt"] if tool == "dot" else ["-i", name + ".txt"]
            run([exe, *args, "-o", name + ".svg"])
            assert ET.parse(name + ".svg").getroot().tag.endswith("svg")


def consumer():
    # Keep both dependency styles relocatable. Never move the venv.
    for name in ("pin", "wheel"):
        scratch = Path("..") / (name + "-scratch")
        scratch.mkdir()
        write(scratch / "pyproject.toml", '[project]\nname = "consumer"\nversion = "0.1"\nrequires-python = ">=3.11"\n')
        args = commands(name)
        if name == "wheel":
            wheel, = Path("dist").glob("*.whl")
            (scratch / "vendor").mkdir()
            shutil.copy2(wheel, scratch / "vendor")
            args[0][-1] = args[0][-1].replace("candidate.whl", wheel.name)
        for line in args[:args.index(["uv", "sync", "--locked"])]:
            run(line, scratch)
        project = scratch.with_name(name)
        project.mkdir()
        for filename in ("uv.lock", "pyproject.toml"):
            shutil.copy2(scratch / filename, project)
        if name == "wheel":
            shutil.copytree(scratch / "vendor", project / "vendor")
        run(["uv", "sync", "--locked"], project)
        run(commands("pin")[-1], project)
        run(["uv", "run", "--locked", "dsl-diagram", "demo/starter.diagram",
             "--alt", "Client requests a result", "-o", "demo/result.svg"], project)
        assert dimensions(ET.parse(project / "demo/result.svg").getroot()) == (382, 216)
        if name == "wheel":
            shutil.copytree(project / "demo/fonts", project / "docs/fonts")
            shutil.copytree("docs/examples/themed", project / "docs", dirs_exist_ok=True)
            edit, inspect, strict = commands("editable")
            run(strict, project)
            assert len(figures(project / "out/page.html")) == 3
            run(edit, project)
            assert Path(run(inspect, project)[0].strip()).resolve().is_relative_to(Path.cwd())
            run(strict, project)
            assert len(figures(project / "out/page.html")) == 3
        print(name, "relocation OK", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--consumer", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("run without -O")
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp) / "generator"
        work.mkdir()
        for file in ("pyproject.toml", "uv.lock", "README.md"):
            shutil.copy2(ROOT / file, work)
        for folder in ("docs", "tests", "dsl_diagram"):
            shutil.copytree(ROOT / folder, work / folder,
                            ignore=shutil.ignore_patterns("__pycache__", "*.egg-info", ".venv", "build"))
        os.chdir(work)
        try:
            inventory()
            execute("build")
            if args.consumer:
                consumer()
            else:
                print("SKIP network consumer rehearsal (opt in with --consumer)")
            portable()
            diagnostics()
            providers()
            reference()
            historical()
        finally:
            os.chdir(ROOT)


if __name__ == "__main__":
    main()
