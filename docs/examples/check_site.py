"""Verify the HTML author site and replay the downloadable examples without a shell."""

from __future__ import annotations

import argparse
import contextlib
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

import site_coverage
from check_snippets import GALLERY as DETAILS
from check_snippets import ROOT, VARIANTS, parse, signature

from dsl_diagram import cli, render, starter

SITE = ROOT / "docs/site"
GALLERY = SITE / "gallery"
STARTER = ROOT / "dsl_diagram/starter_data"
BEHAVIOUR = ROOT / "docs/examples/check_behaviour.py"


class Page(HTMLParser):
    """Collect document targets, including the downloads a reader actually gets."""

    def __init__(self, path: Path):
        super().__init__()
        self.path = path
        self.links = []
        self.ids = set()
        self.downloads = {}
        self.regions = []
        self.text = path.read_text(encoding="utf-8")
        self.feed(self.text)
        self.close()
        self.figures = [ET.fromstring(svg) for svg in re.findall(
            r'<svg [^>]*data-mode="[^"]+".*?</svg>', self.text, re.DOTALL
        )]
        assert "dsl-diagram-error" not in self.text, path
        assert len(self.figures) == len(self.regions), path
        for figure, name in zip(self.figures, self.regions, strict=True):
            assert name == figure.get("aria-labelledby") == figure[0].get("id"), path
            assert figure[0].text and figure[0].text.strip(), path
            fonts = re.findall(r'url\("([^"]+\.ttf)"\)', ET.tostring(figure, encoding="unicode"))
            assert fonts, f"{path}: missing linked fonts"
            self.links.extend(fonts)

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        if "id" in attr:
            assert attr["id"] not in self.ids, (self.path, attr["id"])
            self.ids.add(attr["id"])
        if "dsl-diagram" in attr.get("class", "").split():
            assert attr.get("role") == "region" and attr.get("tabindex") == "0", self.path
            self.regions.append(attr["aria-labelledby"])
        for key in ("src", "href"):
            if attr.get(key):
                self.links.append(attr[key])

    def check_links(self, pages, root):
        for link in self.links:
            url = urlsplit(link)
            if url.scheme or url.netloc:
                continue
            target = (self.path.parent / unquote(url.path)).resolve() if url.path else self.path
            assert target.is_relative_to(root) and target.is_file(), (self.path, link)
            if url.fragment and target in pages:
                assert unquote(url.fragment) in pages[target].ids, (self.path, link)
            if "_downloads" in target.parts:
                self.downloads[target.name] = target


def replay(page: Page, source: Path, work: Path):
    """Use only the starter fonts and the two linked files to recreate a figure."""
    stem = source.stem
    project = work / "gallery"
    starter.create(project)
    for name in (source.name, "portable.toml"):
        download = page.downloads[name]
        assert download.read_bytes() == source.with_name(name).read_bytes(), download
        shutil.copyfile(download, project / name)

    config = tomllib.loads((project / "portable.toml").read_text(encoding="utf-8"))
    original = tomllib.loads(source.with_name("diagram.toml").read_text(encoding="utf-8"))
    for key in ("regular", "bold", "font_license"):
        assert config[key] == "fonts/" + Path(original[key]).name, source
        original[key] = config[key]
    assert config == original, f"{source}: portable settings differ"

    output = project / (stem + ".svg")
    alt = page.figures[0][0].text
    provider = ["--provider", "elbow"] if source.parent.name == "warehouse" else []
    mode = ["--mode", "light"] if stem == "build" else []
    first = next(b for b in parse(source.with_suffix(".md")) if b.name == "{diagram}")
    numbered = ["--numbered"] if "numbered" in first.options else []
    args = [f"gallery/{source.name}", "--config", "gallery/portable.toml",
            *provider, *mode, *numbered, "--alt", alt, "-o", f"gallery/{output.name}"]
    # Compare against the published command, but execute only these known arguments.
    command = 'uv run --locked --extra sphinx dsl-diagram ' + " ".join(
        f'"{arg}"' if arg == alt else arg for arg in args
    )
    commands = [b.body for b in parse(source.with_suffix(".md")) if b.name == "sh"]
    assert commands == [command], (source, commands)
    with contextlib.chdir(work):
        assert cli.main(args) == 0, source
    actual = ET.parse(output).getroot()
    assert actual.get("data-mode") == page.figures[0].get("data-mode"), source
    assert signature(actual) == signature(page.figures[0]), source
    if stem in VARIANTS:
        variant = VARIANTS[stem] + ".diagram"
        assert page.downloads[variant].read_bytes() == source.with_name(variant).read_bytes(), variant
        alt = page.figures[1][0].text
        other = render(page.downloads[variant].read_text(encoding="utf-8"),
                       config=project / "portable.toml", alt=alt)
        assert signature(ET.fromstring(other.svg)) == signature(page.figures[1]), variant


def check_site(root: Path):
    pages = {path: Page(path) for path in root.rglob("*.html") if "_static" not in path.parts}
    for page in pages.values():
        page.check_links(pages, root)
    for md in SITE.rglob("*.md"):
        assert root / md.relative_to(SITE).with_suffix(".html") in pages, md

    previews = pages[root / "gallery/index.html"].figures
    examples = sorted(GALLERY.glob("*/*.md"))
    assert len(previews) == len(examples) == 12, "Expected twelve gallery entries"
    expected = []
    for md in examples:
        source = md.with_suffix(".diagram")
        page = pages[root / md.relative_to(SITE).with_suffix(".html")]
        with tempfile.TemporaryDirectory() as temp:
            replay(page, source, Path(temp))
        expected.append(signature(page.figures[0]))
        if md.stem == "starter":
            assert [f.get("viewBox") for f in page.figures] == ["0 0 366 216", "0 0 324 256"]
            # Home and the quick start show only the canonical starter, at its default size.
            for other in ("index.html", "quickstart.html"):
                assert list(map(signature, pages[root / other].figures)) == [signature(page.figures[0])], other
        if md.stem == "build":
            assert {"light", "dark"} <= {f.get("data-mode") for f in page.figures}
    for preview in previews:
        expected.remove(signature(preview))
    with contextlib.chdir(ROOT):
        figures = check_reference(pages, root)

    source = STARTER / "starter.diagram"
    picture = render(source.read_text(encoding="utf-8"), source=str(source), alt=starter.ALT, fonts="name")
    assert (ROOT / "docs/examples/starter.svg").read_text(encoding="utf-8") == picture.svg, "README preview"
    print(f"Checked {len(pages)} pages, all gallery previews, 12 portable renders and the README preview")
    print(f"{figures} reference figures match independent renders; destinations, fragments, "
          "navigation and search OK", flush=True)


def paint(svg):
    """Every attribute and the scheme CSS, without the instance ID or font delivery."""
    ident = svg.get("id")
    css = "".join(s.text for s in svg.iter("{http://www.w3.org/2000/svg}style") if "@font-face" not in s.text)
    css = re.sub(r'"dsl-[0-9a-f]+",|;font-synthesis:none', "", css.replace(ident, "ID"))
    tree = [(n.tag, n.text, sorted((k, v.replace(ident, "ID")) for k, v in n.attrib.items()))
            for n in svg.iter() if not n.tag.endswith("style")]
    return css, tree


def check_reference(pages, root):
    """Check the pages outside the gallery against the inventory, independently of Sphinx."""
    inv = site_coverage.load()
    toc = site_coverage.toc_pages(inv)
    html = {name: pages[root / (name + ".html")] for name in ["index", *toc]}
    count = 0
    for name, page in html.items():
        md = SITE / (name + ".md")
        blocks = parse(md.relative_to(ROOT))
        figures = [b for b in blocks if b.name == "{diagram}"]
        sources = site_coverage.figure_sources(name, blocks, inv)
        # The gallery index shows its previews through {include}; they are checked above.
        shown = [] if name == "gallery/index" else page.figures
        assert len(shown) == len(figures), f"{page.path}: {len(shown)} of {len(figures)} figures"
        for block, source, figure in zip(figures, sources, shown, strict=True):
            # Render the canonical file, not the fence, with the page's own settings and options.
            text = source.read_text(encoding="utf-8") if source else block.body
            result = render(text, config=md.parent / "diagram.toml", providers=site_coverage.PROVIDERS,
                            scheme_attribute="data-theme", **site_coverage.directive_options(block))
            svg = ET.fromstring(result.svg)
            where = f"{md}:{block.line}"
            assert signature(svg) == signature(figure), f"{where}: built figure differs from {source or 'its fence'}"
            assert paint(svg) == paint(figure), f"{where}: built paint differs from {source or 'its fence'}"
            count += 1
        # Every root section and page stays one link away from every page.
        targets = {(page.path.parent / url.path).resolve() if url.path else page.path.resolve()
                   for url in map(urlsplit, page.links) if not (url.scheme or url.netloc)}
        for other in ["index", *toc]:
            assert (root / (other + ".html")).resolve() in targets, f"{page.path}: no link to {other}.html"
    for key, entry in inv.get("map", {}).items():
        if "anchor" in entry:
            assert entry["anchor"] in html[entry["page"]].ids, f"map.{key}: no #{entry['anchor']} in {entry['page']}.html"
    for fragment in inv["preserve"]["fragments"]:
        name, _, anchor = fragment.partition("#")
        assert anchor in pages[root / (name + ".html")].ids, f"preserve: #{anchor} missing from {name}.html"
    search = (root / "searchindex.js").read_text(encoding="utf-8")
    for name in ["index", *toc, *(f"gallery/{g}/{s}" for g, slugs in DETAILS.items() for s in slugs.split())]:
        assert f'"{name}"' in search, f"searchindex.js: {name} not indexed"
    return count


def check_behaviour():
    """Run the intentional failures and provider checks in their own process.

    It must print "OK <feature key>" for every [map] entry with behaviour = true.
    """
    with contextlib.chdir(ROOT):
        wanted = site_coverage.behaviours(site_coverage.load())
    assert BEHAVIOUR.is_file(), f"missing {BEHAVIOUR}"
    process = subprocess.run([sys.executable, BEHAVIOUR], cwd=ROOT, check=False, capture_output=True,
                             text=True, encoding="utf-8", errors="replace")
    assert process.returncode == 0, process.stdout[-2000:] + process.stderr[-3000:]
    reported = set(re.findall(r"^OK (\S+)$", process.stdout, re.MULTILINE))
    assert wanted <= reported, f"{BEHAVIOUR.name} does not report {sorted(wanted - reported)}"
    print(f"{len(wanted)} behaviour features reported by {BEHAVIOUR.name} OK", flush=True)


def check_rebuild(work: Path):
    """Exercise changes, failures and recovery away from the checkout."""
    src = work / "docs/site"
    out = work / "html"
    shutil.copytree(SITE, src)
    shutil.copytree(STARTER, work / "dsl_diagram/starter_data")

    def build(error=None):
        process = subprocess.run(
            [sys.executable, "-m", "sphinx", "-q", "-W", "--keep-going", "-b", "html", src, out],
            check=False, capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        log = process.stdout + process.stderr
        if error:
            assert process.returncode and error in log, (error, log)
        else:
            assert process.returncode == 0, log

    build()
    broken = Page(out / "index.html")
    broken.links.append("missing.html")
    try:
        broken.check_links({}, out.resolve())
    except AssertionError as exc:
        assert "missing.html" in str(exc), exc
    else:
        raise AssertionError("Broken link passed verification")

    theme = src / "gallery/core/diagram.toml"
    before = theme.read_text(encoding="utf-8")
    changed = before.replace("#c0392b", "#ad2531")
    assert before != changed
    theme.write_text(changed, encoding="utf-8")
    build()
    for path in ("gallery/core/starter.html", "gallery/index.html"):
        assert "#ad2531" in (out / path).read_text(encoding="utf-8"), path
    theme.write_text(before + "\n[broken\n", encoding="utf-8")
    build("CONFIG")
    theme.write_text(before, encoding="utf-8")
    page = src / "quickstart.md"
    valid = page.read_text(encoding="utf-8")
    page.write_text(valid.replace("@highlight", "@missing", 1), encoding="utf-8")
    build("UNKNOWN")
    page.write_text(valid, encoding="utf-8")
    build()
    assert Page(out / "quickstart.html").figures

    # The same cycle on a feature page with its own settings and three live figures.
    theme = src / "layout/diagram.toml"
    before = theme.read_text(encoding="utf-8")
    theme.write_text(before.replace("radius = 8", "radius = 20", 1), encoding="utf-8")
    build()
    corners = {f.get("rx") for f in Page(out / "layout/under.html").figures[0].iter()
               if f.get("class", "").startswith("box ")}
    assert corners == {"20"}, corners
    theme.write_text(before + "\n[broken\n", encoding="utf-8")
    build("CONFIG")
    theme.write_text(before, encoding="utf-8")
    page = src / "layout/under.md"
    valid = page.read_text(encoding="utf-8")
    assert valid.count("\ncache under ui\n```") == 1
    page.write_text(valid.replace("\ncache under ui\n```", "\ncache under api\n```"), encoding="utf-8")
    build()
    moved = Page(out / "layout/under.html").figures
    assert signature(moved[2])[2:] == signature(moved[1])[2:], "source change not rebuilt"
    page.write_text(valid.replace('cache = component "Cache"', 'cache = component "Cache" @missing', 1),
                    encoding="utf-8")
    build("UNKNOWN")
    page.write_text(valid, encoding="utf-8")
    build()
    restored = Page(out / "layout/under.html").figures
    assert len(restored) == 3 and signature(restored[2]) != signature(moved[2])
    print("Incremental theme change, invalid configuration, broken fence and recovery OK, "
          "on the quick start and the placement page")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("html", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("run without -O")
    check_site(args.html.resolve())
    check_behaviour()
    with tempfile.TemporaryDirectory() as temp:
        check_rebuild(Path(temp))
