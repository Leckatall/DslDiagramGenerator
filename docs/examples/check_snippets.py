"""Exercise reviewed examples in a fresh copy. Run from the checkout with the Sphinx extra."""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import NamedTuple

from dsl_diagram import DiagramError, render

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
import reference_fonts
import site_coverage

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
    "narrow": "5a76d645031c182c", "development": "8e53d2b09fb12930",
    "flows": "3bdf61a78706a1ce", "site": "abc0bd7deab95fcf",
    "wheel": "f2913a300f994cdd", "pin": "bc93793501bee5ea",
    "editable": "a9ba25d59a8e181c", "examples": "e5c6de391499f2d5",
    "build": "4b5c14ce06f263b1", "synthetic": "2f74310724d21b0c",
    "focused": "02768e8740835f43", "diagnose": "dc2fd1f12ac19edc",
    "install": "2960346b87ef6508", "legacy": "8ecc7725e0159f9d",
    "rewrap": "7b95804879072787", "reference": "e5c6de391499f2d5",
    "api": "f3ee7055b8fcbeed", "cli": "7b9fe02f6b96eae5", "conf": "5091927b7e7c352b",
}
FENCE = re.compile(r"^```([^\n]*)\n(.*?)^```[ \t]*$", re.MULTILINE | re.DOTALL)
BODY, LOCATION = {}, {}

# The Sphinx site is consumed as data: check_snippets.py runs no site fence.
# Links, downloads, configs and commands are verified on the built site.
# Pages outside the gallery, their figures, features and expected
# observations are listed in site_inventory.toml (see site_coverage.py).
SITE = site_coverage.SITE
# Each detail page <slug>.md shows <slug>.diagram first, then only that source
# or its comparison variant, and has exactly one sh block.
GALLERY = {
    "core": "starter cache order import approval job library",
    "theme": "build package lab",
    "warehouse": "pickup returns",
}
VARIANTS = {"cache": "cache-flat", "library": "library-alt"}
# Gallery sources that reuse an original unchanged.
ORIGINS = {
    "gallery/core/starter.diagram": "dsl_diagram/starter_data/starter.diagram",
    "gallery/theme/build.diagram": "docs/examples/themed/styled.diagram",
    "gallery/theme/package.diagram": "docs/examples/themed/plain.diagram",
    "gallery/theme/lab.diagram": "docs/examples/themed/lab.diagram",
}
# Accepted MyST blocks: allowed directive options, or None for a language fence.
BLOCKS = {
    "{diagram}": {"alt", "numbered", "unnumbered", "width", "wrap-px", "mode", "fonts"},
    "{toctree}": {"hidden", "maxdepth", "caption", "titlesonly", "name"},
    "{literalinclude}": {"language", "caption", "name", "lines", "emphasize-lines",
                         "linenos", "lineno-start", "start-after", "end-before"},
    "{include}": {"start-after", "end-before", "heading-offset"},
    "{container}": set(),  # Colon fence only; its content is parsed as Markdown.
    "sh": None, "python": None, "text": None, "toml": None, "markdown": None,
}
OPENING = re.compile(r"^[ \t]*(`{3,}|~{3,}|:{3,})(.*)$")


class Block(NamedTuple):
    line: int
    name: str
    arg: str
    options: dict
    body: str
    end: int = 0  # line count through the closing fence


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
    BODY.clear()
    LOCATION.clear()
    # The Sphinx site has its own inventory below.
    paths = [Path("README.md"), *(p for p in Path("docs").rglob("*.md") if not p.is_relative_to(SITE))]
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
    path = Path("docs/examples/themed/theme.toml")
    try:
        tomllib.loads(read(path))
    except tomllib.TOMLDecodeError as exc:
        raise AssertionError(f"{path}: {exc}") from exc
    for name in ("styled", "plain", "lab"):
        assert BODY[name].split("\n\n", 1)[-1].strip() == read(path.with_name(name + ".diagram")).strip(), LOCATION[name]


def check_drift():
    """Prove the inventory rejects a typo, broken TOML and a stale fence in scratch."""
    for file, old, new, expected in (
        ("README.md", "--config", "--confgi", "README.md:"),
        ("docs/examples/themed/theme.toml", "480", "]", "line "),
        ("docs/examples/themed/page.md", "River water", "Changed", "page.md:"),
    ):
        original = read(file)
        try:
            write(file, original.replace(old, new, 1))
            inventory()
        except AssertionError as exc:
            assert expected in str(exc), exc
        else:
            raise AssertionError(f"{file}: undetected {old} -> {new}")
        finally:
            write(file, original)
    inventory()
    print(f"{len(BODY)} fences, {len(CASES)} Markdown files, three drift checks OK", flush=True)


def parse(path):
    """Split a MyST page into its fenced blocks. Code fence bodies stay opaque."""
    lines = read(path).splitlines()
    blocks, open_colons, i = [], [], 0
    while i < len(lines):
        match = OPENING.match(lines[i])
        i += 1
        if not match:
            continue
        marker, info = match[1], match[2].strip()
        name, _, arg = info.partition(" ")
        where = f"{path}:{i}"
        if marker[0] == ":":
            if not info:
                assert open_colons and len(marker) >= open_colons[-1], f"{where}: unmatched colon fence"
                open_colons.pop()
            else:
                assert name == "{container}", f"{where}: unclassified colon fence {name}"
                open_colons.append(len(marker))
                blocks.append(Block(i, name, arg.strip(), {}, ""))
            continue
        assert name != "{container}", f"{where}: use a colon fence for containers"
        close = re.compile(rf"^[ \t]*{re.escape(marker[0])}{{{len(marker)},}}[ \t]*$")
        start = i
        while i < len(lines) and not close.match(lines[i]):
            i += 1
        assert i < len(lines), f"{where}: unclosed fence"
        body = lines[start:i]
        i += 1
        options = {}
        if name.startswith("{"):
            assert not body or body[0].strip() != "---", f"{where}: write options as :key: lines"
            while body and (option := re.match(r"^:([\w-]+):(.*)$", body[0])):
                assert option[1] not in options, f"{where}: repeated :{option[1]}:"
                options[option[1]] = option[2].strip()
                body = body[1:]
            if options and body and not body[0].strip():
                body = body[1:]
        blocks.append(Block(start, name, arg.strip(), options, "\n".join(body), i))
    assert not open_colons, f"{path}: unclosed colon fence"
    return blocks


def target(page, ref, where):
    """Resolve a page-relative or site-absolute reference to an existing file."""
    path = (SITE / ref.lstrip("/") if ref.startswith("/") else page.parent / ref).resolve()
    assert ref and path.is_file() and path.is_relative_to(Path.cwd().resolve()), f"{where}: missing {ref}"
    return path


def check_block(page, block):
    """Classify one block and check what can be checked without running it."""
    where = f"{page}:{block.line}"
    assert block.name in BLOCKS, f"{where}: unclassified block {block.name or 'without a language'}"
    allowed = BLOCKS[block.name]
    if allowed is None:
        assert not block.arg, f"{where}: unexpected text after {block.name}"
    else:
        unknown = block.options.keys() - allowed
        assert not unknown, f"{where}: unsupported options {sorted(unknown)}"
    if block.name == "{diagram}":
        assert block.options.get("alt") and not block.arg and block.body.strip(), f"{where}: needs :alt: and a body"
    elif block.name == "{include}":
        text = read(target(page, block.arg, where))
        marks = [block.options.get(k) for k in ("start-after", "end-before")]
        assert all(marks) and all(text.count(m) == 1 for m in marks), f"{where}: give two unique markers"
        assert "```{diagram}" in text.split(marks[0])[1].split(marks[1])[0], f"{where}: no diagram between markers"
    elif block.name == "{literalinclude}":
        target(page, block.arg, where)
    elif block.name == "python":
        try:
            compile(block.body, where, "exec")
        except SyntaxError as exc:
            raise AssertionError(f"{where}: {exc}") from None
    elif block.name == "toml":
        try:
            tomllib.loads(block.body)
        except tomllib.TOMLDecodeError as exc:
            raise AssertionError(f"{where}: {exc}") from None


def toctrees(inv):
    """The root page shows one visible toctree per [toc] caption, in order."""
    page = SITE / "index.md"
    trees = [b for b in parse(page) if b.name == "{toctree}"]
    for block in trees:
        assert block.options == {"caption": block.options.get("caption"), "maxdepth": "1"}, \
            f"{page}:{block.line}: give a visible toctree :caption: and :maxdepth: 1 only"
    found = [(b.options["caption"], b.body.split()) for b in trees]
    assert found == list(inv["toc"].items()), f"{page}: toctrees differ from [toc] in {site_coverage.INVENTORY}"


def site():
    """Inventory the site pages and tie every displayed diagram to its canonical source."""
    inv = site_coverage.load()
    keys = site_coverage.features(inv)
    examples = inv.get("examples", {})
    details = {f"gallery/{group}/{slug}.md" for group, slugs in GALLERY.items() for slug in slugs.split()}
    toc = site_coverage.toc_pages(inv)
    assert len(toc) == len(set(toc)), f"{site_coverage.INVENTORY}: a page appears twice in [toc]"
    pages = {p.relative_to(SITE).as_posix() for p in SITE.rglob("*.md")}
    expected = {"index.md"} | {name + ".md" for name in toc} | details
    assert pages == expected, f"{SITE}: update site inventory {sorted(pages ^ expected)}"
    assert inv["figures"].keys() <= {"index", *toc}, f"{site_coverage.INVENTORY}: [figures] names an unknown page"
    toctrees(inv)
    previews, shown, live = [], set(), set()
    for name in sorted(pages):
        page = SITE / name
        blocks = parse(page)
        for block in blocks:
            check_block(page, block)
        figures = [block for block in blocks if block.name == "{diagram}"]
        if name in details:
            gallery(page, blocks, figures)
            continue
        if name == "gallery/index.md":
            previews = [target(page, b.arg, page) for b in blocks if b.name == "{include}"]
        sources = site_coverage.figure_sources(name.removesuffix(".md"), blocks, inv)
        if figures:
            assert (page.parent / "diagram.toml").is_file(), f"{page}:1: add diagram.toml beside the page"
            live.add(page.parent)
        for source, block in zip(sources, figures, strict=True):
            where = f"{page}:{block.line}"
            if source is None:
                continue
            assert block.body.strip() == read(source).strip(), f"{where}: differs from {source.name}"
            if "gallery" in source.relative_to(SITE.resolve()).parts:
                continue
            key = site_coverage.example_id(source)
            assert key in examples, f"{where}: add examples.{key} to {site_coverage.INVENTORY}"
            assert "error" not in examples[key], f"{where}: {key} is a failing example, show it as text"
            shown.add(key)
        included = {target(page, b.arg, page) for b in blocks if b.name == "{literalinclude}"}
        for block in blocks:
            if block.name == "text" and (failing := site_coverage.negative(page, block)):
                key = site_coverage.example_id(failing)
                where = f"{page}:{block.line}"
                assert failing in included, f"{where}: literalinclude {failing.name} on the page"
                assert examples.get(key, {}).get("error"), f"{where}: add examples.{key} with its error"
                shown.add(key)
    for key, expect in examples.items():
        site_coverage.observe(key, expect)
    for folder in sorted(live):
        site_coverage.parity(folder)
    gaps = site_coverage.coverage(inv, keys, shown, examples)
    assert not gaps, f"{site_coverage.INVENTORY}: unmapped {', '.join(gaps)}"
    wanted = sorted((SITE / name).resolve() for name in details)
    assert sorted(previews) == wanted, f"{SITE}/gallery/index.md: include each example once"
    for group, slugs in GALLERY.items():
        names = slugs.split() + [VARIANTS[s] for s in slugs.split() if s in VARIANTS]
        found = [p.stem for p in (SITE / "gallery" / group).glob("*.diagram")]
        assert sorted(found) == sorted(names), f"{SITE}/gallery/{group}: update gallery sources"
    for copy, original in ORIGINS.items():
        assert read(SITE / copy).strip() == read(original).strip(), f"{SITE / copy}: differs from {original}"
    print(f"{len(pages)} site pages, {len(details)} gallery examples, {len(examples)} observed examples, "
          f"{len(keys)} features mapped OK", flush=True)


def gallery(page, blocks, figures):
    """A detail page shows its source first, then only it or its variant, with one sh block."""
    slug = page.stem
    allowed = {read(page.with_name(name + ".diagram")).strip()
               for name in (slug, VARIANTS.get(slug)) if name}
    first = read(page.with_suffix(".diagram")).strip()
    assert figures and figures[0].body.strip() == first, f"{page}:1: show {slug}.diagram first"
    for block in figures:
        assert block.body.strip() in allowed, f"{page}:{block.line}: differs from {slug}.diagram"
    if slug in VARIANTS:
        variant = read(page.with_name(VARIANTS[slug] + ".diagram")).strip()
        assert any(b.body.strip() == variant for b in figures), f"{page}:1: show {VARIANTS[slug]}.diagram"
    assert [b.name for b in blocks].count("sh") == 1, f"{page}:1: expected one sh block"
    included = {target(page, b.arg, page) for b in blocks if b.name == "{literalinclude}"}
    assert page.with_suffix(".diagram").resolve() in included, f"{page}:1: literalinclude {slug}.diagram"


def swap(old, new):
    def change(text):
        assert text.count(old) == 1, f"drift fixture {old!r} must occur once"
        return text.replace(old, new)
    return change


def check_site_drift():
    """Prove the site checks reject each kind of drift they exist to catch."""
    inventory = site_coverage.INVENTORY
    under = SITE / "layout/under.md"
    cases = (
        (SITE / "extra.md", lambda t: "# Extra\n", "extra.md"),
        (SITE / "gallery/core/starter.diagram", lambda t: t.replace("Server", "Changed", 1), ".md:"),
        (SITE / "index.md", lambda t: t + "\n```js\nx\n```\n", "index.md:"),
        (SITE / "gallery/warehouse/pickup.md", lambda t: t + "\n```sh\necho\n```\n", "pickup.md:"),
        # A stale example: the canonical file changed, the live fence did not.
        (SITE / "layout/under-api.diagram", swap('"API"', '"Gateway"'), "under.md:"),
        # A heading that a mapped feature names as its anchor disappears.
        (under, swap("## Invalid child", "## Invalid"), "map.layout.first_leaf"),
        # An incorrect expectation about the rendered geometry.
        (inventory, swap('same_x = [["cache", "db", "api"]]', 'same_x = [["cache", "db", "ui"]]'),
         "examples.layout/under-api"),
        # A shown figure without an inventory entry.
        (inventory, swap('[examples."layout/under-ui"]', '[examples."layout/other"]'), "add examples.layout/under-ui"),
        # An option the directive does not accept.
        (under, swap(":alt: Cache and Database both", ":scale: 2\n:alt: Cache and Database both"), "unsupported"),
        # A stale negative example: the quoted diagnostic no longer matches.
        (under, swap("under-invalid.diagram:9:1:", "under-invalid.diagram:8:1:"), "stale diagnostic"),
        (SITE / "layout/under-invalid.diagram", swap("db under api", "cache under api"), "now renders"),
        # Prose between a figure and the source it is inferred from.
        (under, swap("```\n\n```{diagram}\n:alt: Cache and Database both", "```\n\nText.\n\n```{diagram}\n:alt: Cache and Database both"),
         "only blank lines"),
        # The feature list no longer matches the code.
        (inventory, swap('"OPTIONS", "IO"]', '"OPTIONS"]'), "features.diagnostics add ['IO']"),
        # A root toctree that differs from the inventory.
        (SITE / "index.md", swap("layout/under\n", "layout/under\nquickstart\n"), "toctrees differ"),
        # A feature whose mapping was deleted, and an example file nobody listed.
        (inventory, lambda t: re.sub(r'^"routing\.limits" = .*\n', "", t, flags=re.M), "feature routing.limits"),
        # Evidence that names a unit test which does not exist.
        (inventory, swap("OutcomeTest.test_exhausted_budget", "OutcomeTest.test_missing"), "no test"),
        (SITE / "layout/extra.diagram", lambda t: 'a = component "A"\n', "example layout/extra"),
    )
    for file, change, expected in cases:
        original = read(file) if file.exists() else None
        try:
            write(file, change(original))
            site()
        except AssertionError as exc:
            assert expected in str(exc), exc
        else:
            raise AssertionError(f"{file}: undetected drift ({expected})")
        finally:
            if original is None:
                file.unlink()
            else:
                write(file, original)
    site()
    print(f"{len(cases)} site drift checks OK", flush=True)


def run(args, cwd=".", status=0, stdin=None):
    env = os.environ.copy()
    for key in ("VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT", "UV_PROJECT", "PYTHONPATH"):
        env.pop(key, None)
    env["PYTHONUTF8"] = "1"
    binary = Path(".venv/Scripts" if os.name == "nt" else ".venv/bin").absolute()
    env["PATH"] = str(binary) + os.pathsep + env["PATH"]
    if args[0] in {"dsl-diagram", "sphinx-build"}:
        executable = shutil.which(args[0], path=str(binary))
        assert executable, f"Missing {args[0]} under {binary}"
        args = [executable, *args[1:]]
    result = subprocess.run(args, check=False, cwd=cwd, env=env, input=stdin, capture_output=True,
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
              ("data-edge", "points", "d", "x", "y", "width", "height", "rx", "class")))
             for node in svg.iter() if node.tag.split("}")[-1] in
             {"rect", "polyline", "polygon", "tspan", "g", "path"}])


def figures(path):
    page = read(path)
    roots = [ET.fromstring(s) for s in re.findall(r"<svg .*?</svg>", page, re.DOTALL)]
    assert len({r.get("aria-labelledby") for r in roots}) == len(roots) > 0
    assert page.count('role="region" tabindex="0"') >= len(roots)
    return roots


def portable():
    sync, create, cli = commands("starter")
    run(sync)
    for name, sha in (("Regular", "d636e4683231f931eda222d588e944d082bfd3bdba02f928bee461c0f185b251"),
                      ("Bold", "8a0aace75d33794eece4b28187bfc1df0bbd2888b5d8a56e01788c8d65d16be1")):
        face = Path(f"dsl_diagram/starter_data/fonts/Lato-{name}.ttf")
        assert hashlib.sha256(face.read_bytes()).hexdigest() == sha and sha in read("docs/examples/README.md")
    output, _ = run(create)
    assert sum(p.is_file() for p in Path("demo").rglob("*")) == 6
    run(create, status=2)
    printed = shlex.split(output.split("Render: ")[1].strip())
    run(printed)
    run(cli)
    original = read("demo/starter.svg")
    assert dimensions(ET.fromstring(original)) == (366, 216) and "Lato-Regular.ttf" in original
    _, error = run(cli + ["--width", "360"], status=1)
    assert "WIDTH" in error and "wrap_px = 92" in error and read("demo/starter.svg") == original
    python("python")
    assert "base64," in read("demo/starter.svg")
    execute("narrow")
    assert dimensions(ET.parse("demo/narrow.svg").getroot()) == (324, 256)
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

        def draw(body=body, alt=alt):
            return render(body, alt=alt, config=theme, scheme_attribute="data-theme")

        write(theme, config)
        result = draw()
        assert not result.diagnostics and dimensions(page) == size, LOCATION[name]
        cli = ET.parse(f"demo/{name}.svg").getroot()
        assert cli.get("data-mode") == ("light" if name == "plain" else "auto")
        assert "data-theme" in result.svg
        if name == "lab":
            dark = render(body, alt=alt, config=theme, mode="dark", scheme_attribute="data-theme")
            assert "data-theme" not in dark.svg and dark.geometry.geometry_key() == result.geometry.geometry_key()
        if name == "styled":
            assert "data-theme" in read("demo/styled.svg")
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
    page = read("demo/page.md")
    write("demo/page.md", page.replace("@highlight", "@missing", 1))
    _, err = run(commands("site")[0], status=1)
    assert "UNKNOWN" in err and "page.md" in err and "dsl-diagram-error" in read("site/page.html")
    assert len(figures("site/page.html")) == 2
    write("demo/page.md", page)
    execute("site")
    assert len(figures("site/page.html")) == 3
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
    opts = {"config": config, "providers": ["elbow"]}
    controls = [
        'a = component "Old title"',
        'a = component "New title" type "[Job]"',
        'a = component "New title" "Summary" "Job"',
        r'a = component "Quote \" and backslash \\"',
    ]
    for text in controls:
        render(text, alt="Fields", **opts)
    for name in ("small", "forward", "cross", "bypass", "turn"):
        result = render(BODY[name], alt=name, **opts)
        assert not result.diagnostics, LOCATION[name]
        if name == "turn":
            assert result.svg.count("data-edge=") == result.svg.count('class="head ') == 2
    failure(BODY["cycle"], code="ROUTE", position=(9, 1), **opts)
    failure(BODY["blocked"], code="ROUTE", **opts)
    failure(BODY["turn"].replace('"Public"', '"Public" type "Bad"'), code="ROLE", **opts)
    rows = re.findall(r"^\| (Replace line (\d+) with|Append) `(.+?)` \| `(\w+) (\d+):(\d+)`",
                      read("docs/examples/errors.md"), re.MULTILINE)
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
    write(config, low.replace('"error"', '"off"'))
    assert not render(lab, alt="Lab", config=config).diagnostics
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
    assert list(map(int, re.findall(r"\d+", BODY["sum"]))) == [16, 96, 83, 128, 16, 339]
    assert hashlib.sha256(BODY["grammar"].encode()).hexdigest().startswith("dc03217986b216bf"), LOCATION["grammar"]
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
        lines = opening.splitlines(keepends=True)
        moved = "".join(lines[8:12] + lines[:8] + lines[12:15] + lines[17:])
        moved = moved.replace('"Presentation" {', '"Presentation" across {')
        for variant, size in ((opening, (692, 755)), (opening.replace('"Sessions"', '"UI"'), (692, 755)),
                              (moved, (650, 832))):
            result = render(variant, config=config, providers=["elbow"], alt="Lookup")
            assert dimensions(ET.fromstring(result.svg)) == size and result.svg.count("data-edge=") == 7
        python("api", d)
        svg = read(d / "lookup.svg")
        assert all(line in svg for line in BODY["shapes"].splitlines()), LOCATION["shapes"]
        assert BODY["placement"].strip() in python("diagnose"), LOCATION["placement"]
        execute("cli", d)
        assert signature(ET.fromstring(svg)) == signature(ET.parse(d / "lookup.svg").getroot())
        execute("rewrap", d)
        assert dimensions(ET.parse(d / "lookup.svg").getroot()) == (683, 775)
        run(commands("development")[0])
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
            assert f"{points[1][0]},{points[1][1]}" in group or points[1] in arc_corners(group), LOCATION["local"]
    print("Handbook and available reference renders OK", flush=True)


def arc_corners(group):
    """The square corners a rounded shaft's arcs replace. Each quarter arc
    could round (end x, start y) or (start x, end y); its sweep flag
    (1 = clockwise on screen) picks the one whose turn matches."""
    shaft = re.search(r'class="shaft[^"]*" d="([^"]*)"', group)
    found, at = [], None
    for command, args in re.findall(r"([MLA])([^MLA]*)", shaft.group(1) if shaft else ""):
        n = list(map(int, args.split()))
        end = (n[-2], n[-1])
        if command == "A":
            for corner in ((end[0], at[1]), (at[0], end[1])):
                ux, uy = (corner[0] > at[0]) - (corner[0] < at[0]), (corner[1] > at[1]) - (corner[1] < at[1])
                vx, vy = (end[0] > corner[0]) - (end[0] < corner[0]), (end[1] > corner[1]) - (end[1] < corner[1])
                if (ux * vy - uy * vx > 0) == bool(n[4]):
                    found.append(corner)
                    break
        at = end
    return found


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
        print(tool, names, "OK", flush=True)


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
        setup, sync = args[:-1], args[-1]
        if name == "pin":
            setup, sync = args[:-2], args[-2]
        for line in setup:
            run(line, scratch)
        project = scratch.with_name(name)
        project.mkdir()
        for filename in ("uv.lock", "pyproject.toml"):
            shutil.copy2(scratch / filename, project)
        if name == "wheel":
            shutil.copytree(scratch / "vendor", project / "vendor")
        run(sync, project)
        run(commands("pin")[-1], project)
        run(["uv", "run", "--locked", "dsl-diagram", "demo/starter.diagram",
             "--alt", "Client requests a result", "-o", "demo/result.svg"], project)
        assert dimensions(ET.parse(project / "demo/result.svg").getroot()) == (366, 216)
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
    parser.add_argument("--static", action="store_true", help="only the inventory and drift checks")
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
            check_drift()
            check_site_drift()
            print(site_coverage.evidence(site_coverage.load(), work), "OK", flush=True)
            if args.static:
                return
            execute("build")
            if args.consumer:
                consumer()
            else:
                print("SKIP network consumer rehearsal (opt in with --consumer)")
            portable()
            diagnostics()
            providers()
            execute("focused")
            assert commands("examples") == commands("reference")
            execute("examples")
            run(commands("development")[2])
            reference()
            historical()
        finally:
            os.chdir(ROOT)


if __name__ == "__main__":
    main()
