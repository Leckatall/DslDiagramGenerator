"""Behaviour checks for the reference site: every diagnostic code with its real
location and a corrected control, the pulse provider registered through
package metadata, and the starter rendered identically by Python, the CLI and
MyST.

Run from anywhere in the checkout with the docs environment's Python:

    python docs/examples/check_behaviour.py [--json PATH]

Everything happens in a temporary directory. The starter input, settings and
bundled Lato faces come from ``dsl_diagram/starter_data``; the placement
inputs from ``docs/site/layout``; the provider from ``docs/site/extensions/
pulse``. Subprocesses run fixed argument lists (no shell, no network). Checks
cover codes, locations, exit statuses and key details rather than wording;
``--json`` writes the observed messages and fixes. Exit status 0 means every
check passed.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dsl_diagram import DiagramError, render  # noqa: E402
from dsl_diagram._diagnostics import Code  # noqa: E402

STARTER = ROOT / "dsl_diagram" / "starter_data"
LAYOUT = ROOT / "docs" / "site" / "layout"
PULSE = ROOT / "docs" / "site" / "extensions" / "pulse"
FONTS = ("Lato-Regular.ttf", "Lato-Bold.ttf", "OFL.txt")
ALT = "Client sends a request to Server, which returns a result."
CLI = "import sys\nfrom dsl_diagram.cli import main\nsys.exit(main())"
BAD_DASH = (0, 4)
BODY_LINE = 6  # first fence body line in a generated MyST page


def text(path: Path) -> str:
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


SOURCE = text(STARTER / "starter.diagram")
TOML = text(STARTER / "diagram.toml")
LINES = SOURCE.splitlines()


def edit(line: int | None = None, new: str | None = None, append: str | None = None) -> str:
    lines = list(LINES)
    if line:
        lines[line - 1] = new
    if append:
        lines.append(append)
    return "\n".join(lines) + "\n"


def kinds(extra: str) -> str:
    anchor = 'notification = "dashed"\n'
    assert TOML.count(anchor) == 1
    return TOML.replace(anchor, anchor + extra)


SKIP = ('group "Starter" across {\n    client = component "Client"\n    cache = component "Cache"\n'
        '    server = component "Server"\n}\nclient -> server "Sends request"\n')
ADJACENT = SKIP.replace('    cache = component "Cache"\n    server = component "Server"\n',
                        '    server = component "Server"\n    cache = component "Cache"\n')
PULSE_SOURCE = edit(8, 'server -> client "Returns result" signal')


@dataclass
class Case:
    id: str
    code: str
    change: str
    where: str  # file:line:column for content and project files, else "option"
    detail: str | None  # a name or number the report must mention
    correction: str
    source: str | None = SOURCE
    name: str = "starter.diagram"
    toml: str = TOML
    options: dict = field(default_factory=dict)
    related: tuple[str, ...] = ()  # file:line:column of each related span
    fixed_source: str | None = None
    fixed_toml: str | None = None
    fixed_options: dict = field(default_factory=dict)
    cli: list[str] | None = None  # extra CLI arguments
    hosts: tuple[str, ...] = ("python", "cli")
    observed: dict = field(default_factory=dict)


MYST = ("python", "cli", "myst")
CASES = [
    Case("syntax-id", "SYNTAX", 'Replace line 2 with `    1client = component "Client"`', "starter.diagram:2:5",
         None, "Restore `client`.", edit(2, '    1client = component "Client"'), hosts=MYST),
    Case("syntax-import", "SYNTAX", 'Append `import "plugin"`', "starter.diagram:9:1", "Imports",
         "Delete the import line.", edit(append='import "plugin"'), hosts=MYST),
    Case("escape", "ESCAPE", 'Replace line 2 with `    client = component "bad\\q"`', "starter.diagram:2:28",
         None, 'Escape the backslash: `"bad\\\\q"` renders the title bad\\q.', edit(2, '    client = component "bad\\q"'),
         fixed_source=edit(2, '    client = component "bad\\\\q"'), hosts=MYST),
    Case("duplicate", "DUPLICATE", 'Append `server = component "Server"`', "starter.diagram:9:1", "'server'",
         'Use a fresh ID: `worker = component "Server"`.', edit(append='server = component "Server"'),
         related=("starter.diagram:4:9",), fixed_source=edit(append='worker = component "Server"'), hosts=MYST),
    Case("kind-node", "KIND", 'Replace line 2 with `    client = widget "Client"`', "starter.diagram:2:14",
         "'widget'", 'Add `widget = "box"` under [kinds].', edit(2, '    client = widget "Client"'),
         fixed_toml=kinds('widget = "box"\n'), hosts=MYST),
    Case("kind-message", "KIND", "Replace `notification` on line 8 with `bogus`", "starter.diagram:8:35",
         "'bogus'", "Restore `notification`.", edit(8, 'server -> client "Returns result" bogus')),
    Case("role", "ROLE", 'Replace line 2 with `    client = group "Client"`', "starter.diagram:2:14", "'group'",
         "Restore `component`.", edit(2, '    client = group "Client"'), hosts=MYST),
    Case("unknown", "UNKNOWN", "Replace `server` on line 7 with `missing`", "starter.diagram:7:11", "'missing'",
         "Restore `server`.", edit(7, 'client -> missing "Sends request"'), hosts=MYST),
    Case("unknown-style", "UNKNOWN", "Replace `@highlight` on line 4 with `@missing`", "starter.diagram:4:37",
         "'missing'", "Restore `@highlight`.", edit(4, '        server = component "Server" @missing')),
    Case("endpoint", "ENDPOINT", "Replace `client` on line 8 with `server`", "starter.diagram:8:11", None,
         "Restore `client`.", edit(8, 'server -> server "Returns result" notification'), hosts=MYST),
    Case("transit", "TRANSIT", "Append ` via client` to line 7", "starter.diagram:7:38", "'client'",
         "Remove `via client`.", edit(7, 'client -> server "Sends request" via client'),
         related=("starter.diagram:2:5",), hosts=MYST),
    Case("placement", "PLACEMENT", "Replace `cache under api` with `db under api`", "under-invalid.diagram:9:1",
         "'db'", "Anchor the first child: `cache under api` (Cache and Database centre at x=172).",
         text(LAYOUT / "under-invalid.diagram"), name="under-invalid.diagram",
         related=("under-invalid.diagram:7:5",), fixed_source=text(LAYOUT / "under-api.diagram"), hosts=MYST),
    Case("width", "WIDTH", "Render the starter with width 360", "starter.diagram:1:1", "108",
         "Keep width 360 and add wrap_px 108: the starter renders at 340 x 256.", options={"width": 360},
         related=("starter.diagram:2:5", "starter.diagram:4:9", "starter.diagram:7:18", "diagram.toml:8:11"),
         fixed_options={"width": 360, "wrap_px": 108}),
    Case("route", "ROUTE", "Across frame Client, Cache, Server with `client -> server` skipping Cache",
         "starter.diagram:6:1", "'server'", "Declare Server next to Client (Cache last).", SKIP,
         related=("starter.diagram:4:5",), fixed_source=ADJACENT, hosts=MYST),
    Case("glyph", "GLYPH", 'Replace the line 7 label with `"Sends ✓"`', "starter.diagram:7:25", "U+2713",
         "Remove the check mark.", edit(7, 'client -> server "Sends ✓"'), related=("starter.diagram:7:18",),
         hosts=MYST),
    Case("plugin", "PLUGIN", f"Map `bad` to a provider whose dash is {list(BAD_DASH)}; use it on line 8",
         "starter.diagram:8:1", "badpulse.signal", "Use the pulse provider (dash [2, 6]).",
         edit(8, 'server -> client "Returns result" bad'), toml=kinds('bad = "badpulse.signal"\n'),
         options={"providers": ["badpulse"]}, fixed_source=PULSE_SOURCE,
         fixed_toml=kinds('signal = "pulse.signal"\n'), fixed_options={"providers": ["pulse"]}),
    Case("config-width", "CONFIG", "Set `width = 0` in diagram.toml", "diagram.toml:1:1", "'width'",
         "Restore `width = 480`.", toml=TOML.replace("width = 480", "width = 0")),
    Case("config-duplicate", "CONFIG", 'Repeat `call = "solid"` on the next line', "diagram.toml:15:1",
         "kinds.call", "Delete the repeated line.",
         toml=TOML.replace('call = "solid"\n', 'call = "solid"\ncall = "solid"\n'), related=("diagram.toml:14:1",)),
    Case("config-missing", "CONFIG", "Pass `--config missing.toml`", "option", "missing.toml",
         "Point --config at diagram.toml.", cli=["--config", "missing.toml"], hosts=("cli",)),
    Case("provider-unregistered", "PROVIDER", 'Add `gate = "elbow.transit"` without enabling elbow',
         "diagram.toml:16:9", "elbow.transit", "Enable the elbow provider.", toml=kinds('gate = "elbow.transit"\n'),
         fixed_toml=kinds('gate = "elbow.transit"\n'), fixed_options={"providers": ["elbow"]}),
    Case("provider-missing", "PROVIDER", "Enable a provider named `nosuch`", "option", "'nosuch'",
         "Remove `nosuch`.", options={"providers": ["nosuch"]}),
    Case("font", "FONT", "Point `regular` at fonts/Missing.ttf", "diagram.toml:4:1", "Missing.ttf",
         "Restore fonts/Lato-Regular.ttf.", toml=TOML.replace("fonts/Lato-Regular.ttf", "fonts/Missing.ttf"),
         related=("diagram.toml:3:1",)),
    Case("alt", "ALT", "Give blank alternative text", "option", None, "Describe the flow.",
         options={"alt": ""}, hosts=MYST),
    Case("options-wrap", "OPTIONS", "Pass wrap width 0", "option", None, "Use a positive wrap width such as 108.",
         options={"wrap_px": 0}, fixed_options={"wrap_px": 108}),
    Case("options-numbering", "OPTIONS", "Pass both --numbered and --unnumbered", "option", "--unnumbered",
         "Pass only one numbering flag.", cli=["--numbered", "--unnumbered"], hosts=("cli",)),
    Case("io", "IO", "Name a source file that does not exist", "option", "missing.diagram",
         "Name the existing starter.diagram.", source=None, cli=["missing.diagram"], hosts=("cli",)),
]


# ----------------------------------------------------------------------------- helpers

def project(folder: Path, toml: str = TOML) -> Path:
    (folder / "fonts").mkdir(parents=True, exist_ok=True)
    for face in FONTS:
        shutil.copy2(STARTER / "fonts" / face, folder / "fonts" / face)
    (folder / "diagram.toml").write_text(toml, encoding="utf-8", newline="\n")
    return folder


def packages(folder: Path) -> Path:
    """Simulated installed distributions: pulse (from its pyproject) and badpulse."""
    meta = tomllib.loads(text(PULSE / "pyproject.toml"))["project"]
    folder.mkdir(parents=True)
    shutil.copy2(PULSE / "pulse.py", folder / "pulse.py")
    (folder / "badpulse.py").write_text(
        "from dsl_diagram.providers import MessageProvider, ProviderDescriptor\n\n\n"
        "def register():\n"
        f"    return ProviderDescriptor(1, {{\"signal\": MessageProvider({BAD_DASH!r})}})\n", encoding="utf-8")
    dists = [(meta["name"], meta["version"], meta["dependencies"], meta["entry-points"]["dsl_diagram.providers"]),
             ("badpulse", "0.1.0", ["dsl-diagram"], {"badpulse": "badpulse:register"})]
    for name, version, requires, entries in dists:
        info = folder / f"{name}-{version}.dist-info"
        info.mkdir()
        head = f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n"
        (info / "METADATA").write_text(head + "".join(f"Requires-Dist: {r}\n" for r in requires), encoding="utf-8")
        body = "".join(f"{k} = {v}\n" for k, v in entries.items())
        (info / "entry_points.txt").write_text(f"[dsl_diagram.providers]\n{body}", encoding="utf-8")
    return folder


def environment(pkgs: Path) -> dict:
    env = {k: v for k, v in os.environ.items() if k not in {"PYTHONPATH", "PYTHONHOME"}}
    env["PYTHONPATH"] = os.pathsep.join([str(pkgs), str(ROOT)])
    env["PYTHONUTF8"] = "1"
    return env


def run(args: list, cwd: Path, env: dict) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, *map(str, args)], cwd=cwd, env=env, capture_output=True,
                          encoding="utf-8", errors="replace", check=False)


def cli_args(options: dict) -> list[str]:
    args = []
    for key, value in options.items():
        if key == "providers":
            for name in value:
                args += ["--provider", name]
        elif key != "alt":
            args += ["--" + key.replace("_", "-"), str(value)]
    return args


def where(span) -> str:
    return "option" if span is None else f"{Path(span.source).name}:{span.line}:{span.column}"


def local(value: str, folder: Path) -> str:
    """Strip the temporary project folder and use / for the fonts folder."""
    for prefix in {str(folder.resolve()) + os.sep, str(folder) + os.sep}:
        value = value.replace(prefix, "")
    return value.replace("fonts" + os.sep, "fonts/")


def parse_report(report: str) -> dict:
    """The first diagnostic a CLI printed: location, message, related and fix."""
    head = re.match(r"(\w+) (.+?): (.*)", report)
    fix = re.search(r"^  fix: (.*)$", report, re.MULTILINE)
    return {"where": head.group(2), "message": head.group(3), "fix": fix.group(1) if fix else "",
            "related": re.findall(r"^  related (\S+): ", report, re.MULTILINE)}


def signature(svg):
    """Geometry and text, ignoring host IDs, delivery CSS and other instance details."""
    return ((svg.get("width"), svg.get("height")),
            [(node.tag.split("}")[-1], node.text,
              tuple((key, node.get(key)) for key in ("data-edge", "points", "d", "x", "y", "width", "height",
                                                     "rx")))
             for node in svg.iter() if node.tag.split("}")[-1] in {"rect", "polyline", "polygon", "tspan", "path"}])


def svgs(html: str) -> list:
    return [ET.fromstring(s) for s in re.findall(r"<svg .*?</svg>", html, re.DOTALL)]


def python_render(source: str, folder: Path, name: str, options: dict):
    return render(source, source=str(folder / name), config=folder / "diagram.toml", **{"alt": ALT, **options})


# ----------------------------------------------------------------------------- checks

def check_case(case: Case, base: Path, env: dict) -> None:
    folder = project(base / case.id, case.toml)
    if case.source is not None:
        (folder / case.name).write_text(case.source, encoding="utf-8", newline="\n")
    seen = case.observed
    seen.update(code=case.code, exit_status=Code(case.code).exit_status, change=case.change,
                input=case.name if case.source is not None else None, correction=case.correction,
                hosts=list(case.hosts))

    def expect(found: dict, host: str) -> None:
        assert found["where"] == case.where, (case.id, host, found["where"])
        assert tuple(found["related"]) == case.related, (case.id, host, found["related"])
        assert case.detail is None or case.detail in found["message"] + found["fix"], (case.id, host, found)
        assert found["fix"] or case.code in {"OPTIONS", "IO"}, (case.id, host, "no fix")

    if "python" in case.hosts:
        try:
            python_render(case.source, folder, case.name, case.options)
        except DiagramError as error:
            first = error.diagnostics[0]
        else:
            raise AssertionError(f"{case.id}: expected {case.code}, rendered")
        assert first.code.value == case.code, (case.id, str(first))
        found = {"where": where(first.span), "message": local(first.message, folder),
                 "fix": local(first.fix, folder), "related": [where(r.span) for r in first.related]}
        expect(found, "python")
        seen.update(where=found["where"] if first.span else f"option {first.option}", message=found["message"],
                    fix=found["fix"], related=[f"{where(r.span)} {r.message}" for r in first.related])

    if "cli" in case.hosts:
        out = folder / "out.svg"
        out.write_text("previous", encoding="utf-8")
        args = [] if case.source is None else [case.name]
        if not (case.cli and "--config" in case.cli):
            args += ["--config", "diagram.toml"]
        args += [*cli_args(case.options), "--alt", case.options.get("alt", ALT), "-o", out.name, *(case.cli or [])]
        result = run(["-c", CLI, *args], folder, env)
        stderr = local(result.stderr, folder)
        assert result.returncode == Code(case.code).exit_status, (case.id, result.returncode, stderr)
        assert stderr.startswith(case.code + " "), (case.id, stderr)
        assert not result.stdout and out.read_text(encoding="utf-8") == "previous", (case.id, "output replaced")
        found = parse_report(stderr)
        cli_where = found["where"]
        if case.where == "option":
            found["where"] = "option"
        expect(found, "cli")
        seen["cli"] = {"status": result.returncode, "where": cli_where}
        if "python" not in case.hosts:
            seen.update(where=f"option {cli_where}", message=found["message"], fix=found["fix"], related=[])

    # The corrected control renders cleanly.
    fixed_source = case.fixed_source or SOURCE
    fixed = project(base / (case.id + "-fixed"), case.fixed_toml or TOML)
    name = "under-api.diagram" if case.id == "placement" else "starter.diagram"
    (fixed / name).write_text(fixed_source, encoding="utf-8", newline="\n")
    result = python_render(fixed_source, fixed, name, case.fixed_options)
    assert not result.diagnostics, (case.id, result.diagnostics)
    scene = result.geometry
    if case.id == "placement":
        centres = {n: scene.node(n).rect.x + scene.node(n).rect.width / 2 for n in ("ui", "api", "cache", "db")}
        assert centres == {"ui": 64, "api": 172, "cache": 172, "db": 172}, centres
    if case.id == "width":
        assert (scene.width, scene.height) == (340, 256)
        seen["corrected_size"] = [340, 256]
    if case.id == "escape":
        assert "bad\\q" in result.svg
    if case.id == "plugin":
        assert [list(e.dash) for e in scene.edges] == [[], [2, 6]], [e.dash for e in scene.edges]
    if case.id == "route":
        assert [(e.source, e.target) for e in scene.edges] == [("client", "server")]


def check_myst(base: Path, env: dict, cases: list[Case]) -> list:
    """A strict build for the starter and pulse; a logged build for failures."""
    conf = ('extensions = ["myst_parser", "dsl_diagram.sphinx"]\nroot_doc = "index"\n'
            'diagram_providers = ["elbow", "pulse"]\ndiagram_on_error = "log"\n'
            'html_theme = "basic"\nexclude_patterns = ["_build"]\n')

    def page(title: str, body: str, alt: str | None = ALT) -> str:
        option = f":alt: {alt}\n" if alt is not None else ""
        return f"# {title}\n\n```{{diagram}}\n{option}\n{body}```\n"

    def build(src: Path, out: str, strict: bool) -> subprocess.CompletedProcess:
        return run(["-m", "sphinx", "-E", "-q", *(["-W"] if strict else []), "-b", "html", src, base / out], base, env)

    good = project(base / "myst-good")
    (good / "conf.py").write_text(conf, encoding="utf-8")
    (good / "index.md").write_text(page("Starter", SOURCE) + "\n```{toctree}\npulse/index\n```\n", encoding="utf-8")
    project(good / "pulse", kinds('signal = "pulse.signal"\n'))
    (good / "pulse" / "index.md").write_text(page("Pulse", PULSE_SOURCE), encoding="utf-8")
    result = build(good, "good-html", strict=True)
    assert result.returncode == 0, result.stderr
    starter = svgs((base / "good-html" / "index.html").read_text(encoding="utf-8"))
    pulse = svgs((base / "good-html" / "pulse" / "index.html").read_text(encoding="utf-8"))
    assert len(starter) == len(pulse) == 1
    assert 'stroke-dasharray="2 6"' in ET.tostring(pulse[0], encoding="unicode")

    bad = project(base / "myst-bad")
    (bad / "conf.py").write_text(conf, encoding="utf-8")
    (bad / "index.md").write_text("# Failures\n\n```{toctree}\n" + "\n".join(c.id for c in cases) + "\n```\n",
                                  encoding="utf-8")
    for case in cases:
        (bad / f"{case.id}.md").write_text(page(case.id, case.source, None if case.code == "ALT" else ALT),
                                           encoding="utf-8")
    result = build(bad, "bad-html", strict=False)
    assert result.returncode == 0, result.stderr
    assert build(bad, "bad-strict", strict=True).returncode != 0, "strict build accepted failing fences"
    log = result.stderr.replace(os.sep, "/")
    for case in cases:
        if case.code == "ALT":
            expected = f"{case.id}.md:3"  # the directive line
            assert re.search(rf"{case.id}\.md:3:.*\bALT\b", log), (case.id, log)
        else:
            _, line, column = case.where.rsplit(":", 2)
            expected = f"{case.id}.md:{BODY_LINE + int(line) - 1}:{column}"
            assert re.search(rf"{case.code} \S*{re.escape(expected)}\b", log), (case.id, expected, log)
        case.observed["myst"] = expected
        html = (base / "bad-html" / f"{case.id}.html").read_text(encoding="utf-8")
        assert not svgs(html), (case.id, "failed fence produced an SVG")
    return starter


def check_pulse(base: Path, env: dict) -> dict:
    from importlib import metadata
    entries = {e.name: e.value for e in metadata.entry_points(group="dsl_diagram.providers")}
    assert entries.get("pulse") == "pulse:register", entries
    assert metadata.requires("pulse") == ["dsl-diagram"] and metadata.distribution("dsl-diagram")
    folder = project(base / "pulse", kinds('signal = "pulse.signal"\n'))
    (folder / "starter.diagram").write_text(PULSE_SOURCE, encoding="utf-8", newline="\n")
    result = python_render(PULSE_SOURCE, folder, "starter.diagram", {"providers": ["pulse"]})
    dashes = [list(e.dash) for e in result.geometry.edges]
    assert dashes == [[], [2, 6]] and 'stroke-dasharray="2 6"' in result.svg, dashes
    out = run(["-c", CLI, "starter.diagram", "--provider", "pulse", "--alt", ALT, "-o", "pulse.svg"], folder, env)
    assert out.returncode == 0, out.stderr
    assert signature(ET.parse(folder / "pulse.svg").getroot()) == signature(ET.fromstring(result.svg))
    missing = run(["-c", CLI, "starter.diagram", "--alt", ALT], folder, env)
    assert missing.returncode == 2 and parse_report(local(missing.stderr, folder))["where"] == "diagram.toml:16:11"
    return {"entry_point": "pulse = pulse:register", "requires": ["dsl-diagram"], "kind": 'signal = "pulse.signal"',
            "dashes": dashes, "without_provider": "PROVIDER diagram.toml:16:11, CLI 2"}


def check_starter(base: Path, env: dict, myst_svg) -> dict:
    folder = project(base / "starter")
    (folder / "starter.diagram").write_text(SOURCE, encoding="utf-8", newline="\n")
    python_svg = ET.fromstring(python_render(SOURCE, folder, "starter.diagram", {}).svg)
    out = run(["-c", CLI, "starter.diagram", "--alt", ALT, "-o", "starter.svg"], folder, env)
    assert out.returncode == 0, out.stderr
    cli_svg = ET.parse(folder / "starter.svg").getroot()
    assert signature(python_svg) == signature(cli_svg) == signature(myst_svg)
    assert (python_svg.get("width"), python_svg.get("height")) == ("382", "216")
    return {"alt": ALT, "size": [382, 216], "hosts": ["python", "cli", "myst"]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", type=Path, help="write the observed cases to this file")
    args = parser.parse_args()
    missing = {c.value for c in Code} - {c.code for c in CASES}
    assert not missing, missing
    with tempfile.TemporaryDirectory(prefix="dsl-behaviour-") as temp:
        base = Path(temp)
        pkgs = packages(base / "site-packages")
        sys.path.insert(0, str(pkgs))
        env = environment(pkgs)
        for case in CASES:
            check_case(case, base, env)
        print(f"{len(CASES)} cases cover all {len(Code)} diagnostic codes with corrected controls", flush=True)
        starter_svg = check_myst(base, env, [c for c in CASES if "myst" in c.hosts])[0]
        print("MyST failure locations and strict-build rejection OK", flush=True)
        pulse = check_pulse(base, env)
        print("Pulse provider registration and rendering OK (Python, CLI, MyST)", flush=True)
        starter = check_starter(base, env, starter_svg)
        print("Starter identical across Python, CLI and MyST OK", flush=True)
    # check_site compares these keys against the inventory after all hosts pass.
    for code in sorted({case.code for case in CASES}):
        print(f"OK diagnostics.{code}")
    print("OK providers.entry_points")
    print("OK providers.custom")
    if args.json:
        data = {"cases": {c.id: c.observed for c in CASES}, "pulse": pulse, "starter": starter}
        args.json.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
