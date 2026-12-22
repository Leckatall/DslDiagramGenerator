"""Coverage inventory for the Sphinx site: features, destinations, figures and observations.

Paths are relative to the working directory, a checkout or a disposable copy of one.
"""

from __future__ import annotations

import inspect
import re
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path

from docutils.nodes import make_id

import dsl_diagram
from dsl_diagram import DiagramError, cli, render
from dsl_diagram import _project_toml as project_toml
from dsl_diagram._lexical import RESERVED
from dsl_diagram._style import CANVAS_KEYS, PROPERTIES, TITLE_KEYS
from dsl_diagram.sphinx import DiagramDirective
from dsl_diagram.sphinx import setup as sphinx_setup

INVENTORY = Path("docs/examples/site_inventory.toml")
SITE = Path("docs/site")
PROVIDERS = ["elbow"]  # docs/site/conf.py diagram_providers
EXPECTATIONS = {"same_x", "same_y", "between_x", "left_of", "above", "text", "title_lines",
                "key_rows", "key_samples", "headless", "look", "error"}
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
LABEL = re.compile(r"^\(([^()\s]+)\)=\s*$")
DIAGNOSTIC = re.compile(r"^([A-Z]+) (\S+\.diagram):(\d+):(\d+): ")


def load():
    try:
        return tomllib.loads(INVENTORY.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise AssertionError(f"{INVENTORY}: {exc}") from None


def toc_pages(inv):
    return [page for pages in inv["toc"].values() for page in pages]


# -- Features -----------------------------------------------------------------

class _App:
    """Record the config values the Sphinx extension registers."""

    def __init__(self):
        self.values = []

    def add_config_value(self, name, *args, **kwargs):
        self.values.append(name)

    def __getattr__(self, name):
        return lambda *args, **kwargs: None


def discovered():
    """Names the code exposes, by inventory surface."""
    app = _App()
    sphinx_setup(app)
    actions = [a for a in cli._parser()._actions if a.dest != "help"]
    return {
        "diagnostics": [code.value for code in dsl_diagram.Code],
        "cli": [max(a.option_strings, key=len) if a.option_strings else a.dest for a in actions],
        "python": list(inspect.signature(render).parameters),
        "api": list(dsl_diagram.__all__),
        "directive": list(DiagramDirective.option_spec),
        "sphinx": app.values,
        "settings": list(project_toml._SCALARS + project_toml._TABLES + project_toml._OPTIONAL),
        "palette": list(project_toml._PALETTE),
        "font_table": list(project_toml._FONT_TABLE),
        "styles": (list(PROPERTIES) + [f"canvas.{key}" for key in CANVAS_KEYS]
                   + [f"title.{key}" for key in TITLE_KEYS]),
    }


def features(inv):
    """Check the independent feature list against the code and return every feature key."""
    listed = inv["features"]
    found = discovered()
    keys = []
    for surface, names in found.items():
        mine = listed.get(surface)
        assert isinstance(mine, list), f"{INVENTORY}: features.{surface} must list names"
        missing, extra = sorted(set(names) - set(mine)), sorted(set(mine) - set(names))
        assert not missing and not extra, f"{INVENTORY}: features.{surface} add {missing} remove {extra}"
        assert len(mine) == len(set(mine)), f"{INVENTORY}: features.{surface} repeats a name"
        keys += [f"{surface}.{name}" for name in mine]
    for surface, entries in listed.items():
        if surface in found:
            continue
        assert isinstance(entries, dict), f"{INVENTORY}: features.{surface} needs evidence"
        for name, evidence in entries.items():
            where = f"{INVENTORY}: features.{surface}.{name}"
            path, _, line = evidence.partition("#L")
            assert Path(path).is_file() and line.isdigit(), f"{where}: evidence {evidence}"
            count = len(Path(path).read_text(encoding="utf-8").splitlines())
            assert 1 <= int(line) <= count, f"{where}: evidence {evidence} past line {count}"
            keys.append(f"{surface}.{name}")
    reserved = set(RESERVED) - set(listed.get("grammar", {}))
    assert not reserved, f"{INVENTORY}: features.grammar lacks reserved words {sorted(reserved)}"
    return keys


# -- Pages ----------------------------------------------------------------------

def anchors(page):
    """HTML ids Sphinx gives the page's headings and explicit (label)= targets."""
    found = set()
    fence = None
    for line in Path(page).read_text(encoding="utf-8").splitlines():
        marker = re.match(r"^\s*(`{3,}|~{3,})(.*)$", line)
        if fence:
            if marker and marker[1][0] == fence[0] and len(marker[1]) >= len(fence) and not marker[2].strip():
                fence = None
            continue
        if marker:
            fence = marker[1]
        elif heading := HEADING.match(line):
            text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading[2])
            found.add(make_id(re.sub(r"[`*]", "", text)))
        elif label := LABEL.match(line):
            found.add(make_id(label[1]))
    return found


def figure_sources(name, blocks, inv):
    """The canonical source of each {diagram} on a non-gallery page, in order.

    A figure takes the {literalinclude} block that ends directly before it,
    separated only by blank lines. [figures] lists the exceptions.
    """
    page = SITE / (name + ".md")
    figures = [b for b in blocks if b.name == "{diagram}"]
    if name in inv["figures"]:
        sources = inv["figures"][name]
        assert len(sources) == len(figures), f"{page}:1: expected {len(sources)} diagrams"
        return [None if s == "-" else (SITE / s).resolve() for s in sources]
    lines = page.read_text(encoding="utf-8").splitlines()
    sources = []
    for block in figures:
        index = blocks.index(block)
        before = blocks[index - 1] if index else None
        where = f"{page}:{block.line}"
        assert before and before.name == "{literalinclude}", \
            f"{where}: put a literalinclude of the source directly before the diagram"
        gap = lines[before.end:block.line - 1]
        assert not any(line.strip() for line in gap), f"{where}: only blank lines may separate it from its literalinclude"
        assert before.options.get("language") == "text", f"{page}:{before.line}: literalinclude needs :language: text"
        sources.append((page.parent / before.arg).resolve())
    return sources


def directive_options(block):
    """render() keywords for a {diagram} block's own options."""
    opts = {"alt": block.options["alt"]}
    for key, cast in (("width", int), ("wrap-px", int), ("mode", str), ("fonts", str)):
        if key in block.options:
            opts[key.replace("-", "_")] = cast(block.options[key])
    if "numbered" in block.options:
        opts["numbered"] = True
    if "unnumbered" in block.options:
        opts["numbered"] = False
    return opts


def example_id(path):
    return Path(path).resolve().relative_to(SITE.resolve()).with_suffix("").as_posix()


# -- Examples ---------------------------------------------------------------------

def _centre(rect, axis):
    return rect.x + rect.width / 2 if axis == "x" else rect.y + rect.height / 2


def _look(scene, target, path):
    item = scene.edge(int(target)) if target.isdigit() else scene.node(target)
    value = scene.looks[item.look]
    parts = path.split(".")
    dark = parts[-1] == "dark"
    for part in parts[:-1] if dark else parts:
        texts = dict((role.value, style) for role, style in getattr(value, "texts", ()))
        value = texts[part] if part in texts else getattr(value, part)
    if hasattr(value, "light"):
        value = value.dark if dark else value.light
    if hasattr(value, "value"):
        value = value.value
    return list(value) if isinstance(value, tuple) else value


_RENDERS = {}


def cached(text, *, config, **options):
    """render() once per input, settings text and options; drift checks reuse the rest."""
    config = Path(config)
    key = (text, str(config), config.read_text(encoding="utf-8") if config.is_file() else None,
           tuple(sorted(options.items())))
    if key not in _RENDERS:
        try:
            _RENDERS[key] = render(text, config=config, providers=PROVIDERS, **options)
        except DiagramError as error:
            _RENDERS[key] = error
    if isinstance(_RENDERS[key], DiagramError):
        raise _RENDERS[key]
    return _RENDERS[key]


def observe(key, expect):
    """Render one example and compare it with its expected observations."""
    where = f"{INVENTORY}: examples.{key}"
    unknown = expect.keys() - EXPECTATIONS
    assert not unknown, f"{where}: unknown expectations {sorted(unknown)}"
    assert expect, f"{where}: state an expected observation"
    source = SITE / (key + ".diagram")
    assert source.is_file(), f"{where}: missing {source}"
    text = source.read_text(encoding="utf-8")
    try:
        result = cached(text, source=str(source), config=source.parent / "diagram.toml", alt="Example")
    except DiagramError as error:
        first = error.diagnostics[0]
        actual = f"{first.code} {first.span.line}:{first.span.column}" if first.span else str(first.code)
        assert expect.get("error") == actual, f"{where}: render fails with {actual}"
        return None
    assert "error" not in expect, f"{where}: expected {expect['error']} but it renders"
    scene = result.geometry
    rect = {node.id: node.rect for node in scene.nodes}
    for axis in "xy":
        for group in expect.get(f"same_{axis}", []):
            centres = {i: _centre(rect[i], axis) for i in group}
            assert len(set(centres.values())) == 1, f"{where}: same_{axis} {centres}"
    for item, left, right in expect.get("between_x", []):
        mid = (_centre(rect[left], "x") + _centre(rect[right], "x")) / 2
        assert abs(_centre(rect[item], "x") - mid) <= 0.5, f"{where}: {item} not between {left} and {right}"
    for a, b in expect.get("left_of", []):
        assert rect[a].x + rect[a].width <= rect[b].x, f"{where}: {a} not left of {b}"
    for a, b in expect.get("above", []):
        assert rect[a].y + rect[a].height <= rect[b].y, f"{where}: {a} not above {b}"
    shown = " ".join(re.sub(r"<[^>]+>", " ", t) for t in re.findall(r"<text\b.*?</text>", result.svg, re.S))
    shown = " ".join(shown.replace("&quot;", '"').replace("&amp;", "&").split())
    for wanted in expect.get("text", []):
        assert wanted in shown, f"{where}: no text {wanted!r}"
    if "title_lines" in expect:
        root = ET.fromstring(result.svg)
        lines = [node.text for node in root.findall("{*}text") if "diagram-title" in node.get("class", "").split()]
        assert lines == expect["title_lines"], f"{where}: unexpected diagram title lines {lines}"
        assert root.findtext("{*}title") == "Example", f"{where}: diagram title replaced the alt text"
        desc = root.findtext("{*}desc") or ""
        assert desc.startswith(scene.title.text), f"{where}: description omits the diagram title"
    if "headless" in expect:
        root = ET.fromstring(result.svg)
        assert [edge.key for edge in scene.edges if edge.head is None] == expect["headless"], \
            f"{where}: unexpected lines without heads"
        for target in expect["headless"]:
            edge = scene.edge(target)
            group = root.find(f".//{{*}}g[@data-edge='{target}']")
            assert group is not None, f"{where}: missing message {target}"
            assert edge.shaft == edge.points, f"{where}: shaft {target} stops short"
            assert not any("head" in child.get("class", "").split() for child in group), \
                f"{where}: unexpected head on message {target}"
            shafts = [child for child in group if "shaft" in child.get("class", "").split()]
            assert len(shafts) == 1 and bool(shafts[0].get("stroke-dasharray")) == bool(edge.dash), \
                f"{where}: unexpected shaft for message {target}"
    if "key_samples" in expect:
        assert "key_rows" in expect, f"{where}: key_samples needs key_rows"
    if "key_rows" in expect:
        assert scene.key is not None, f"{where}: missing diagram key"
        rows = {}
        for entry in scene.key.entries:
            rows.setdefault(entry.label[0].y, []).append(entry.text)
        assert list(rows.values()) == expect["key_rows"], f"{where}: unexpected key rows {rows}"
        root = ET.fromstring(result.svg)
        labels = [entry.text for entry in scene.key.entries]
        samples = [entry.text for entry in scene.key.entries if entry.sample is not None]
        assert samples == expect.get("key_samples", labels), f"{where}: unexpected samples {samples}"
        headings = {group.start: group.heading for group in scene.key.groups}
        expected = []
        for index, entry in enumerate(scene.key.entries):
            expected.extend((line.text, "700") for line in headings.get(index, ()))
            if entry.sample is not None:
                expected.append(("sample", None))
            if entry.term is not None:
                expected.append((entry.term.text, "700"))
            expected.extend((line.text, "400") for line in entry.label)
        actual = []
        for node in root:
            classes = node.get("class", "").split()
            if "sample" in classes:
                assert "data-edge" not in node.attrib, f"{where}: sample marked as a message"
                actual.append(("sample", None))
            if "diagram-key" in classes:
                assert node.tag.endswith("}text"), f"{where}: expected key text"
                actual.append((node.text, node.get("font-weight")))
        assert actual == expected, f"{where}: unexpected key samples or text {actual}"
    for target, attrs in expect.get("look", {}).items():
        for path, wanted in attrs.items():
            actual = _look(scene, target, path)
            assert actual == wanted, f"{where}: look {target}.{path} is {actual!r}, expected {wanted!r}"
        if target.isdigit() and "dash" in attrs:
            group = ET.fromstring(result.svg).find(f".//{{*}}g[@data-edge='{target}']")
            assert group is not None, f"{where}: missing message {target}"
            shafts = [child for child in group if "shaft" in child.get("class", "").split()]
            assert len(shafts) == 1, f"{where}: expected one shaft for message {target}"
            pattern = shafts[0].get("stroke-dasharray")
            expected = " ".join(map(str, attrs["dash"])) or None
            assert pattern == expected, f"{where}: shaft {target} dash is {pattern!r}, expected {expected!r}"
    return result


def negative(page, block):
    """A text block quoting a diagnostic must match what rendering its file reports."""
    first = block.body.splitlines()[0] if block.body else ""
    match = DIAGNOSTIC.match(first)
    if not match:
        return None
    where = f"{page}:{block.line}"
    path = page.parent / match[2]
    assert path.is_file(), f"{where}: missing {match[2]}"
    try:
        cached(path.read_text(encoding="utf-8"), source=match[2], config=page.parent / "diagram.toml",
               alt="Example")
    except DiagramError as error:
        actual = str(error.diagnostics[0]).splitlines()[0]
        assert actual == first, f"{where}: stale diagnostic, now {actual}"
        return path.resolve()
    raise AssertionError(f"{where}: {match[2]} now renders")


FONT_KEYS = ("regular", "bold", "font_license")


def _contains(base, local, where):
    for key, value in base.items():
        assert key in local, f"{where}: missing {key} from {SITE / 'diagram.toml'}"
        if isinstance(value, dict):
            _contains(value, local[key], f"{where}.{key}" if "." in where else f"{where} [{key}]")
        else:
            assert local[key] == value, f"{where}: {key} = {local[key]!r}, starter has {value!r}"


def parity(folder):
    """A page directory's settings extend the starter's and use the same font files.

    A portable.toml beside it must equal them with the fonts under fonts/.
    """
    def settings(path):
        try:
            return tomllib.loads(path.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as exc:
            raise AssertionError(f"{path}: {exc}") from None

    folder = Path(folder)
    path = folder / "diagram.toml"
    base, local = settings(SITE / "diagram.toml"), settings(path)
    for key in FONT_KEYS:
        resolved = [(p.parent / c[key]).resolve() for p, c in ((SITE / "diagram.toml", base), (path, local))]
        assert resolved[0] == resolved[1], f"{path}: {key} names {resolved[1]}"
    _contains({k: v for k, v in base.items() if k not in FONT_KEYS}, local, str(path))
    portable = folder / "portable.toml"
    if portable.is_file():
        moved = {**local, **{key: "fonts/" + Path(local[key]).name for key in FONT_KEYS}}
        assert settings(portable) == moved, f"{portable}: differs from diagram.toml beyond font paths"


PROBE = """group "App" across{node_frame} {{
    a = component "Client" "Handles requests" type "Service"{node}
    dock = gate "Port" "Shared loading dock"{transit}
}}
b = component "API"
b under dock
a -> b "Read" returns "Rows" via dock{message}
"""


def _toml(value):
    return f'"{value}"' if isinstance(value, str) else str(value).replace("'", '"')


def probe(work, known):
    """Every style key, on every role it applies to, changes the resolved look and the SVG.

    Font keys change the look only: the second family reuses the Lato faces.
    ``known`` maps "key.role" to a recorded discrepancy, which must still occur.
    Returns the number of key and role pairs checked.
    """
    import dataclasses

    from dsl_diagram._style import Domain, Role, TextRole, keys_for

    folder = SITE / "layout"
    base = (folder / "diagram.toml").read_text(encoding="utf-8")
    settings = tomllib.loads(base)
    for key in FONT_KEYS:
        base = base.replace(f'"{settings[key]}"', _toml((folder / settings[key]).resolve().as_posix()))
    faces = {k: (folder / settings[k]).resolve().as_posix() for k in ("regular", "bold")}
    base = base.replace("[kinds]\n", '[kinds]\ngate = "elbow.transit"\n', 1)
    base += '\n[fonts.alt]\nfamily = "Lato"\nregular = "{regular}"\nbold = "{bold}"\n'.format(**faces)
    config = Path(work) / "probe.toml"
    target = {Role.NODE: "a", Role.TRANSIT: "dock", Role.MESSAGE: 1, Role.CONTAINER: None}

    def draw(role, style):
        config.write_text(base + "\n[styles.probe]\n" + style, encoding="utf-8")
        slots = {"node_frame" if r is Role.CONTAINER else r.value: " @probe" if r is role and style else ""
                 for r in target}
        result = render(PROBE.format(**slots), config=config, providers=PROVIDERS, alt="Probe")
        scene = result.geometry
        item = target[role]
        item = (scene.frames[0] if item is None else scene.edge(item) if isinstance(item, int)
                else scene.node(item))
        look = scene.looks[item.look]
        return result.svg, {f.name: getattr(look, f.name) for f in dataclasses.fields(look) if f.name != "sources"}

    count = 0
    for role in target:
        for key in sorted(keys_for(role)):
            prop = PROPERTIES[key]
            low, high = prop.bounds(role)
            values = {Domain.COLOUR: ["#123456"], Domain.INT: [low, high], Domain.EVEN: [low, high],
                      Domain.DASH: [[3, 3]], Domain.HEAD_STYLE: ["hollow"], Domain.FONT: ["alt"],
                      Domain.WEIGHT: [400, 700]}[prop.domain]
            extra = "head_size = 24\n" if key == "head_style" else ""
            before = draw(role, extra)
            changed = []
            for value in values:
                try:
                    after = draw(role, extra + f"{key} = {_toml(value)}\n")
                except DiagramError:
                    continue
                changed.append((after[1] != before[1], after[0] != before[0] or prop.domain is Domain.FONT))
            name = f"{key}.{role.value}"
            assert ((True, True) in changed) != (name in known), \
                f"{INVENTORY}: styles.{key} on a {role.value}: " + \
                (f"recorded discrepancy no longer occurs ({known[name]})" if name in known else
                 f"no visible effect {changed}")
            count += 1
    for key in CANVAS_KEYS:
        config.write_text(base + "\n[styles.probe]\n", encoding="utf-8")
        before = render(PROBE.format(node_frame="", node="", transit="", message=""), config=config,
                        providers=PROVIDERS, alt="Probe").svg
        config.write_text(base + f'\n[canvas]\n{key} = "#123456"\n[styles.probe]\n', encoding="utf-8")
        after = render(PROBE.format(node_frame="", node="", transit="", message=""), config=config,
                       providers=PROVIDERS, alt="Probe").svg
        assert after != before, f"canvas.{key} has no visible effect"
        count += 1

    def draw_title(style):
        config.write_text(base + "\n[title]\n" + style, encoding="utf-8")
        result = render('title "Build"\na = component "Client"', config=config,
                        providers=PROVIDERS, alt="Probe")
        scene = result.geometry
        return scene.looks[scene.title.look].text(TextRole.TITLE), result.svg

    original, svg = draw_title("")
    for key in TITLE_KEYS:
        value = {"size": 24, "colour": "#123456", "font": "alt"}[key]
        changed, output = draw_title(f"{key} = {_toml(value)}\n")
        assert changed != original, f"title.{key} has no effect on the title style"
        if key != "font":  # alt reuses the same faces
            assert output != svg, f"title.{key} has no visible effect"
        count += 1
    return count


def host_options(work):
    """Each CLI flag and render() keyword without a unit test changes the output it governs."""
    import contextlib
    import io

    source = SITE / "layout/wrap.diagram"
    config = source.parent / "diagram.toml"
    text = source.read_text(encoding="utf-8")
    base = render(text, config=config, alt="Options").svg
    for option in ({"instance": "other"}, {"width": 300}, {"numbered": True}, {"wrap_px": 65},
                   {"mode": "dark"}, {"scheme_attribute": "data-theme"},
                   {"scheme_values": {"light": ["day"], "dark": ["night"]}}):
        try:
            changed = render(text, config=config, alt="Options", **option).svg != base
        except DiagramError as error:
            changed = error.diagnostics[0].code == "WIDTH"
        assert changed, f"render({option}) has no effect"
    out = Path(work) / "options.svg"
    args = [str(source), "--config", str(config), "--alt", "Options", "-o", str(out)]
    drawn = {}
    for flag, value, wanted in (("--numbered", None, None), ("--unnumbered", None, None),
                                ("--scheme-light", "day", '="day"'), ("--fonts", "embed", "base64,")):
        assert cli.main(args + [flag, *([value] if value else [])]) == 0, flag
        drawn[flag] = out.read_text(encoding="utf-8")
        assert wanted is None or wanted in drawn[flag], flag
    assert drawn["--numbered"] != drawn["--unnumbered"], "--numbered and --unnumbered draw the same"
    with contextlib.redirect_stdout(io.StringIO()) as printed:
        try:
            cli.main(["--version"])
        except SystemExit as done:
            assert done.code == 0
    assert dsl_diagram.__version__ in printed.getvalue(), "--version"


CHECKS = {"host_options": host_options}


def test_exists(ref, where):
    path, _, name = ref.partition("::")
    cls, _, method = name.partition(".")
    text = Path(path).read_text(encoding="utf-8") if Path(path).is_file() else ""
    body = re.search(rf"^class {cls}\b.*?(?=^class |\Z)", text, re.M | re.S)
    assert body and re.search(rf"^    def {method}\(", body[0], re.M), f"{where}: no test {ref}"


def evidence(inv, work):
    """Run the probe and the inventory's own checks once. Return a summary."""
    known = {}
    for key, note in inv.get("discrepancies", {}).items():
        page, _, anchor = note.split(":", 1)[0].partition("#")
        assert anchor in anchors(SITE / (page + ".md")), f"{INVENTORY}: discrepancies.{key} needs #{anchor} in {page}.md"
        known[key] = note
    pairs = probe(work, known)
    for name in sorted({e["check"] for e in inv["map"].values() if "check" in e}):
        CHECKS[name](work)
    return f"{pairs} style key and role pairs probed, {len(known)} recorded discrepancy"


def behaviours(inv):
    """Feature keys that check_behaviour.py must report as OK."""
    return {key for key, entry in inv.get("map", {}).items() if entry.get("behaviour")}


def coverage(inv, keys, shown, examples):
    """Check the destinations of mapped features. Return the coverage gaps."""
    pages = set(toc_pages(inv))
    mapped = inv.get("map", {})
    for key, entry in mapped.items():
        where = f"{INVENTORY}: map.{key}"
        assert key in keys, f"{where}: unknown feature"
        assert entry.keys() <= {"page", "anchor", "examples", "behaviour", "tests", "probe", "check"}, \
            f"{where}: unknown fields"
        for ref in entry.get("tests", []):
            test_exists(ref, where)
        assert entry.get("probe", True) is True and (key.startswith("styles.") or "probe" not in entry), \
            f"{where}: probe covers style keys only"
        assert entry.get("check", "host_options") in CHECKS, f"{where}: unknown check"
        assert entry.get("page") in pages, f"{where}: page {entry.get('page')} is not in the toctree"
        if "anchor" in entry:
            assert entry["anchor"] in anchors(SITE / (entry["page"] + ".md")), \
                f"{where}: no #{entry['anchor']} in {entry['page']}.md"
        demos = entry.get("examples", [])
        assert entry.get("behaviour", True) is True, f"{where}: behaviour is true or absent"
        assert entry.keys() & {"examples", "behaviour", "tests", "probe", "check"}, f"{where}: give evidence"
        for demo in demos:
            assert demo in examples, f"{where}: unknown example {demo}"
            assert demo in shown, f"{where}: example {demo} is not shown on any page"
    gaps = [f"feature {key}" for key in keys if key not in mapped]
    listed = {(SITE / (key + ".diagram")).resolve() for key in examples}
    for path in sorted(SITE.rglob("*.diagram")):
        if "gallery" not in path.relative_to(SITE).parts and path.resolve() not in listed:
            gaps.append(f"example {example_id(path)}")
    gaps += [f"example {key} not shown" for key in examples if key not in shown]
    return gaps
