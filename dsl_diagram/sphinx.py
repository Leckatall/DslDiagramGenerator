"""Sphinx extension providing the ``diagram`` directive (spec section L).

Enable it with ``extensions = ["myst_parser", "dsl_diagram.sphinx"]`` and set
``diagram_config`` (a project TOML path, relative to the configuration
directory) and ``diagram_providers`` (allowlisted provider entry points).
Without ``diagram_config`` each page uses ``diagram.toml`` beside it.

Directive options: ``:alt:`` (required, nonblank), ``:numbered:`` or
``:unnumbered:``, ``:width:`` and ``:wrap-px:`` (positive integers, for this
fence only), ``:mode:`` (auto, light or dark) and ``:fonts:`` (name, link or
embed; default link). Site options: ``diagram_scheme_attribute`` and
``diagram_scheme_values`` name the page attribute that forces a scheme on
``auto`` figures (C5, D16). Linked faces are copied to
``_static/dsl-diagram/fonts/<sha12>/`` when the build finishes (G05). The body is the diagram source. Diagnostics and advice name
the directive's options (``:width:``, ``:wrap-px:``) as their origin. Each fence renders with instance key ``<docname>#<ordinal>`` so
duplicate blocks on one page get distinct IDs.

Render failures stay local to their page (``diagram_on_error = "log"``, the
default): each diagnostic is logged as an error at its page location
(``type="dsl_diagram"``, ``subtype=<code>``), the fence becomes a visible
placeholder holding the alt text, and the build continues, so ``-W`` fails
it and ``--keep-going`` lists every error. ``"raise"`` aborts with
:class:`DiagramBuildError`. Non-HTML builders get the alt text as a
paragraph and one ``dsl_diagram.builder`` warning (none for analysis
builders). Diagnostics are re-anchored from body coordinates to the original
page line and column, including indentation the parser removed (e.g. inside
a list item).

Only this module imports Sphinx; the core and CLI never do.
"""

from __future__ import annotations

import hashlib
import html
import importlib.util
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import replace
from importlib import metadata
from pathlib import Path
from typing import Any, ClassVar

try:
    from docutils import nodes
    from docutils.parsers.rst import directives
    from sphinx.errors import ConfigError, ExtensionError, SphinxError
    from sphinx.util import logging as sphinx_logging
    from sphinx.util.docutils import SphinxDirective
except ModuleNotFoundError as missing:  # core-only install (G13 t6a)
    if (missing.name or "").split(".")[0] not in ("docutils", "sphinx"):
        raise
    raise ImportError(
        "dsl_diagram.sphinx needs the Sphinx extra: install dsl-diagram[sphinx]"
    ) from missing

import dsl_diagram

from . import _font_delivery, svg
from .model import Code, Diagnostic, DiagramError, Related, Span, Stage

__all__ = [
    "DiagramBuildError",
    "DiagramDirective",
    "LineMap",
    "diagram",
    "instance_key",
    "map_error",
    "setup",
]

ENV_STAMPS = "dsl_diagram_stamps"
ENV_CONFDIR = "dsl_diagram_confdir"
ENV_FACES = "dsl_diagram_faces"
_ORDINAL = "dsl_diagram:ordinal"
DEFAULT_CONFIG = "diagram.toml"
_LOGGER = sphinx_logging.getLogger(__name__)
SPHINX_OPTIONS: Mapping[str, str] = {
    **dsl_diagram.LIBRARY_OPTIONS,
    "alt": ":alt:",
    "width": ":width:",
    "wrap_px": ":wrap-px:",
    "numbered": ":numbered:",
    "mode": ":mode:",
    "fonts": ":fonts:",
    "scheme_attribute": "diagram_scheme_attribute",
    "scheme_light": "diagram_scheme_values",
    "scheme_dark": "diagram_scheme_values",
}


class DiagramBuildError(SphinxError):
    """A diagram failed to render; ``error`` holds the page-mapped
    DiagramError (or None for an unsupported builder)."""

    category = "Diagram error"

    def __init__(self, message: str, error: DiagramError | None = None):
        super().__init__(message)
        self.error = error


ON_ERROR = ("log", "raise")
ANALYSIS_BUILDERS = frozenset({"linkcheck", "gettext", "dummy", "xml", "pseudoxml", "changes"})


class diagram(nodes.General, nodes.Element):
    """Holds rendered SVG text in ``node["svg"]`` (without ``@font-face``)
    and the font delivery plan in ``node["delivery"]``. A placeholder for a
    failed render has ``node["error"]`` (the first code) and no SVG."""


# ---------------------------------------------------------------------------
# Pure helpers
# ---------------------------------------------------------------------------


def instance_key(docname: str, ordinal: int) -> str:
    """Document identity and 1-based fence ordinal."""
    return f"{docname}#{ordinal}"


class LineMap:
    """Maps body line ``k`` (1-based) to its page line and the number of
    leading characters the parser removed from it."""

    def __init__(self, entries: Sequence[tuple[int, int]]):
        if not entries:
            raise ValueError("a line map needs at least one line")
        self.entries = tuple(entries)

    @classmethod
    def locate(
        cls,
        page: Sequence[str],
        body: Sequence[str],
        *,
        hints: Sequence[int] = (),
        floor: int | None = None,
    ) -> LineMap:
        """Find ``body`` as consecutive lines of ``page``.

        ``hints`` are 0-based page indices to try first, in order (the
        directive's exact first body line). Then the page is scanned forward
        from ``floor`` (the directive's own line; default: the smallest
        hint), never from above it, so an identical block earlier on the
        page cannot match. A page line matches a body line when they agree
        after stripping surrounding whitespace. Falls back to the first hint
        with no removed indentation when the body cannot be found.
        """
        body = list(body) or [""]
        starts = [h for h in hints if h >= 0]
        if floor is None:
            floor = min(starts) if starts else 0
        fallback = starts[0] if starts else max(floor, 0)
        starts += range(max(floor, 0), len(page) - len(body) + 1)
        for start in starts:
            window = page[start : start + len(body)]
            if len(window) == len(body) and all(
                p.strip() == b.strip() for p, b in zip(window, body)
            ):
                return cls(
                    [
                        (start + i + 1, _indent(p) - _indent(b) if b.strip() else 0)
                        for i, (p, b) in enumerate(zip(window, body))
                    ]
                )
        return cls([(fallback + i + 1, 0) for i in range(len(body))])

    def line(self, k: int) -> tuple[int, int]:
        if 1 <= k <= len(self.entries):
            return self.entries[k - 1]
        last_line, _ = self.entries[-1]
        if k > len(self.entries):
            return last_line + k - len(self.entries), 0
        first_line, _ = self.entries[0]
        return first_line, 0

    def span(self, span: Span, source: str) -> Span:
        line, shift = self.line(span.line)
        end_line, end_shift = self.line(span.end_line)
        return Span(source, line, span.column + shift, end_line, span.end_column + end_shift)


def _indent(text: str) -> int:
    return len(text) - len(text.lstrip())


def map_error(error: DiagramError, body_source: str, lines: LineMap, page: str) -> DiagramError:
    """Re-anchor spans whose source is the fence body onto the page. Codes,
    messages, fixes and other sources are unchanged."""

    def move(span: Span | None) -> Span | None:
        if span is None or span.source != body_source:
            return span
        return lines.span(span, page)

    mapped = [
        replace(
            d,
            span=move(d.span),
            related=tuple(Related(move(r.span), r.message) for r in d.related),
        )
        for d in error.diagnostics
    ]
    result = DiagramError(mapped)
    result.__cause__ = error.__cause__ or error
    return result


def font_paths(config: Path) -> tuple[Path, ...]:
    """The font files named by a project file, for dependency tracking only.
    Unreadable or malformed files yield nothing; render reports them."""
    try:
        data = tomllib.loads(config.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return ()
    return tuple(
        (config.parent / data[key]).resolve()
        for key in ("regular", "bold")
        if isinstance(data.get(key), str) and data[key].strip()
    )


def provider_entry_points() -> Sequence[Any]:
    """Installed entry points in group ``dsl_diagram.providers``."""
    return tuple(metadata.entry_points(group="dsl_diagram.providers"))


def version_stamp(providers: Sequence[str]) -> tuple[tuple[str, str], ...]:
    """Versions of the package and the distributions behind each provider.
    Deprecated: the env records :func:`render_stamp`, which adds code
    fingerprints; kept for one minor version."""
    try:
        own = metadata.version("dsl-diagram")
    except metadata.PackageNotFoundError:
        own = "unknown"
    stamp = [("dsl-diagram", own)]
    entries = provider_entry_points()
    for name in sorted(set(providers)):
        found = [e for e in entries if e.name == name]
        versions = sorted(
            f"{e.dist.name}=={e.dist.version}" if e.dist else e.value for e in found
        )
        stamp.append((name, ",".join(versions) or "missing"))
    return tuple(stamp)


_FINGERPRINTS: dict[str, str] = {}
UNAVAILABLE = "unavailable"


def fingerprint_path(directory: Path) -> str:
    """SHA-256 (16 hex) over the sorted ``(relative path, bytes)`` of every
    ``*.py`` below ``directory`` (``__pycache__`` excluded), or of one file."""
    directory = Path(directory)
    files = ([directory] if directory.is_file() else
             sorted(p for p in directory.rglob("*.py") if "__pycache__" not in p.parts))
    digest = hashlib.sha256()
    for path in files:
        relative = path.name if path == directory else path.relative_to(directory).as_posix()
        data = path.read_bytes()
        digest.update(f"{relative}\0{len(data)}\0".encode())
        digest.update(data)
    return digest.hexdigest()[:16]


def package_dir(package: str) -> Path | None:
    """Where ``package`` is imported from: its directory, or its file."""
    try:
        spec = importlib.util.find_spec(package)
    except (ImportError, ValueError):
        return None
    if spec is None:
        return None
    locations = list(spec.submodule_search_locations or ())
    if locations:
        return Path(locations[0])
    return Path(spec.origin) if spec.origin and spec.origin.endswith(".py") else None


def fingerprint(package: str) -> str:
    """The package's code fingerprint, computed once per process (G14).
    ``unavailable`` for zip or frozen imports: use ``-E`` after code changes."""
    if package not in _FINGERPRINTS:
        where = package_dir(package)
        try:
            _FINGERPRINTS[package] = fingerprint_path(where) if where else UNAVAILABLE
        except OSError:
            _FINGERPRINTS[package] = UNAVAILABLE
    return _FINGERPRINTS[package]


def render_stamp(providers: Sequence[str]) -> tuple[tuple[str, str, str], ...]:
    """Version and code fingerprint of this package and of the top-level
    package behind each provider: any code change, even at the same version
    (editable or hand-patched installs), rereads every diagram page (G14)."""
    stamp = [("dsl-diagram", _own_version(), fingerprint("dsl_diagram"))]
    entries = provider_entry_points()
    for name in sorted(set(providers)):
        found = [e for e in entries if e.name == name]
        versions = ",".join(sorted(
            f"{e.dist.name}=={e.dist.version}" if e.dist else e.value for e in found))
        prints = ",".join(sorted({fingerprint(e.value.split(":")[0].split(".")[0])
                                  for e in found}))
        stamp.append((name, versions or "missing", prints))
    return tuple(stamp)


def _flag(argument: str | None) -> bool:
    if argument and argument.strip():
        raise ValueError("takes no value")
    return True


# ---------------------------------------------------------------------------
# Directive
# ---------------------------------------------------------------------------


class DiagramDirective(SphinxDirective):
    has_content = True
    required_arguments = 0
    optional_arguments = 0
    final_argument_whitespace = False
    option_spec: ClassVar = {
        "alt": directives.unchanged,
        "numbered": directives.unchanged,
        "unnumbered": directives.unchanged,
        "width": directives.unchanged,
        "wrap-px": directives.unchanged,
        "mode": directives.unchanged,
        "fonts": directives.unchanged,
    }

    def run(self) -> list[nodes.Node]:
        try:
            return self._run()
        except DiagramBuildError as failure:
            if self.config.diagram_on_error == "raise" or failure.error is None:
                raise
            return [self._placeholder(failure.error)]

    def _placeholder(self, error: DiagramError) -> nodes.Node:
        """Log every diagnostic at its page location; stand in for the figure."""
        docname = self.env.docname
        page_name = Path(self.env.doc2path(docname, False)).as_posix()
        for diagnostic in error.diagnostics:
            span = diagnostic.span
            line = span.line if span is not None and span.source == page_name else self.lineno
            _LOGGER.error(str(diagnostic), location=(docname, line), type="dsl_diagram",
                          subtype=diagnostic.code.value.lower())
        alt = (self.options.get("alt") or "").strip()
        node = diagram(alt=alt, error=error.diagnostics[0].code.value,
                       instance=instance_key(docname, self.env.temp_data.get(_ORDINAL, 0)))
        self.set_source_info(node)
        return node

    def _run(self) -> list[nodes.Node]:
        env = self.env
        docname = env.docname
        page_name = Path(env.doc2path(docname, False)).as_posix()
        source_path, file_line = self.get_source_info()
        page_lines = _read_lines(source_path)
        directive_span = self._directive_span(page_name, page_lines)

        ordinal = env.temp_data.get(_ORDINAL, 0) + 1
        env.temp_data[_ORDINAL] = ordinal

        alt, numbered, width, wrap_px = self._options(directive_span)
        body = list(self.content)
        # lineno and content_offset count the combined input (includes
        # shift them); rebase onto the line within the file holding them.
        here = file_line if isinstance(file_line, int) and file_line > 0 else self.lineno
        shift = here - self.lineno
        lines = LineMap.locate(page_lines, body, hints=[h + shift for h in self._hints()],
                               floor=max(here - 1, 0))
        holder = self._holder(source_path, page_name)
        config = self._config_path(source_path)
        providers = list(self.config.diagram_providers or ())

        env.note_dependency(str(config))
        for font in font_paths(config):
            env.note_dependency(str(font))
        if not hasattr(env, ENV_STAMPS):
            setattr(env, ENV_STAMPS, {})
        getattr(env, ENV_STAMPS)[docname] = render_stamp(providers)
        theme = {key: self.options[key].strip() if self.options.get(key) else None
                 for key in ("mode", "fonts")}

        try:
            result = dsl_diagram._pipeline(
                "\n".join(body),
                source=page_name,
                config=str(config),
                providers=providers,
                instance=instance_key(docname, ordinal),
                alt=alt,
                width=width,
                numbered=numbered,
                wrap_px=wrap_px,
                options={
                    **SPHINX_OPTIONS,
                    "numbered": ":unnumbered:" if numbered is False else ":numbered:",
                },
                mode=theme["mode"],
                fonts=theme["fonts"],
                scheme_attribute=self.config.diagram_scheme_attribute,
                scheme_values=self.config.diagram_scheme_values,
                font_default="link",
                defer_faces=True,
            )
        except DiagramError as error:
            self._note(error.dependencies)
            mapped = map_error(error, page_name, lines, holder)
            raise DiagramBuildError(str(mapped), mapped) from error

        self._note(result.dependencies)
        for finding in result.diagnostics:
            mapped = map_error(DiagramError(finding), page_name, lines, holder)
            _LOGGER.warning(str(mapped), location=(docname, self.lineno),
                            type="dsl_diagram", subtype=finding.code.value.lower())
        delivery = getattr(result, "delivery", None)
        if delivery is not None and delivery.faces:
            if not hasattr(env, ENV_FACES):
                setattr(env, ENV_FACES, {})
            faces = getattr(env, ENV_FACES).setdefault(docname, [])
            faces += [face for face in delivery.faces if face not in faces]
        node = diagram(svg=result.svg, instance=instance_key(docname, ordinal),
                       delivery=delivery, alt=alt)
        self.set_source_info(node)
        return [node]

    def _note(self, paths: Sequence[Path]) -> None:
        for path in paths:
            self.env.note_dependency(str(path))

    # -- helpers ----------------------------------------------------------

    def _hints(self) -> list[int]:
        """The exact 0-based index of the first body line. MyST's mock
        state gives a content offset relative to the directive line;
        docutils gives an absolute 0-based input offset."""
        if not isinstance(self.content_offset, int):
            return []
        if type(self.state).__module__.startswith("myst_parser"):
            return [self.lineno + self.content_offset]
        return [self.content_offset]

    def _holder(self, source_path: str | None, page_name: str) -> str:
        """The srcdir-relative file that actually holds the lines (an
        included file, not the page that includes it)."""
        if not source_path:
            return page_name
        try:
            return Path(source_path).resolve().relative_to(
                Path(self.env.srcdir).resolve()).as_posix()
        except ValueError:
            return page_name

    def _directive_span(self, page_name: str, page_lines: Sequence[str]) -> Span:
        line = self.lineno
        text = page_lines[line - 1] if 0 < line <= len(page_lines) else ""
        column = _indent(text) + 1
        return Span(page_name, line, column, line, max(len(text) + 1, column + 1))

    def _fail(self, code: Code, message: str, span: Span, option: str, fix: str):
        error = DiagramError(
            Diagnostic(code, message, Stage.HOST, span=span, fix=fix, option=option)
        )
        raise DiagramBuildError(str(error), error)

    def _options(self, span: Span) -> tuple[str, bool | None, int | None, int | None]:
        options = self.options
        alt = options.get("alt")
        if not isinstance(alt, str) or not alt.strip():
            self._fail(
                Code.ALT,
                "The diagram directive needs nonblank alt text.",
                span,
                ":alt:",
                "Add an :alt: option describing the flow.",
            )
        flags = {}
        for name in ("numbered", "unnumbered"):
            if name in options:
                try:
                    flags[name] = _flag(options[name])
                except ValueError:
                    self._fail(
                        Code.OPTIONS,
                        f":{name}: takes no value.",
                        span,
                        f":{name}:",
                        f"Write :{name}: on its own.",
                    )
        if len(flags) == 2:
            self._fail(
                Code.OPTIONS,
                ":numbered: and :unnumbered: contradict each other.",
                span,
                ":numbered:, :unnumbered:",
                "Keep at most one numbering option.",
            )
        numbered = True if "numbered" in flags else False if "unnumbered" in flags else None
        width = self._positive(span, "width", "Give the maximum width in CSS px.")
        wrap_px = self._positive(span, "wrap-px", "Give the label wrap width in CSS px.")
        return alt.strip(), numbered, width, wrap_px

    def _positive(self, span: Span, name: str, fix: str) -> int | None:
        if name not in self.options:
            return None
        raw = (self.options[name] or "").strip()
        value = None
        if raw.isascii() and raw.isdigit():
            try:
                value = int(raw)
            except ValueError:  # beyond the interpreter's integer digit limit
                value = None
        if value is None or value <= 0:
            self._fail(
                Code.OPTIONS,
                f":{name}: must be a positive integer, not {raw!r}.",
                span,
                f":{name}:",
                fix,
            )
        return value

    def _config_path(self, source_path: str | None) -> Path:
        explicit = self.config.diagram_config
        if explicit:
            confdir = getattr(self.env, ENV_CONFDIR, None) or self.env.srcdir
            return (Path(confdir) / explicit).resolve()
        page_dir = Path(source_path).parent if source_path else Path(self.env.srcdir)
        return (page_dir / DEFAULT_CONFIG).resolve()


def _read_lines(path: str | None) -> list[str]:
    if not path:
        return []
    try:
        return Path(path).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return []


# ---------------------------------------------------------------------------
# Writers and environment events
# ---------------------------------------------------------------------------


def visit_diagram_html(translator: Any, node: diagram) -> None:
    """A keyboard-scrollable region named by the figure's title (G15), with
    the ``@font-face`` block resolved against this page's URI (G05). A failed
    render becomes a note holding the alt text (G13)."""
    if node.get("error"):
        translator.body.append(
            '<div class="dsl-diagram dsl-diagram-error" role="note">'
            f'<p>{html.escape(node.get("alt", ""))}</p>'
            f'<p>Diagram not rendered: {html.escape(node["error"])}, see build log</p></div>\n')
        raise nodes.SkipNode
    markup = node["svg"]
    delivery = node.get("delivery")
    if delivery is not None:
        builder = translator.builder
        page = builder.get_target_uri(builder.current_docname)
        markup = svg.with_faces(markup, _font_delivery.face_css(delivery, page_uri=page))
    title = f"{svg.instance_prefix(node['instance'])}-title"
    translator.body.append(
        f'<div class="dsl-diagram" role="region" tabindex="0" aria-labelledby="{title}"'
        f' style="overflow-x:auto">{markup}</div>\n'
    )
    raise nodes.SkipNode


def visit_diagram_unsupported(translator: Any, node: diagram) -> None:
    """Fallback for writers that still meet a figure: draw nothing (the
    doctree-resolved handler has already put the alt text in its place)."""
    raise nodes.SkipNode


_WARNED = "_dsl_diagram_builder_warned"


def _check_builder(app: Any, doctree: nodes.document, docname: str) -> None:
    """Replace figures with their alt text for non-HTML builders, warning
    once per build and builder (not for analysis builders)."""
    if app.builder.format == "html":
        return
    found = list(doctree.findall(diagram))
    for node in found:
        node.replace_self(nodes.paragraph(text=node.get("alt", "")))
    if found and app.builder.name not in ANALYSIS_BUILDERS:
        warned = getattr(app, _WARNED, set())
        if app.builder.name not in warned:
            warned.add(app.builder.name)
            setattr(app, _WARNED, warned)
            _LOGGER.warning(f"the diagram directive draws figures for HTML builders only; "
                            f"{app.builder.name!r} gets their alt text", type="dsl_diagram",
                            subtype="builder")


def _purge(app: Any, env: Any, docname: str) -> None:
    for name in (ENV_STAMPS, ENV_FACES):
        getattr(env, name, {}).pop(docname, None)


def _merge(app: Any, env: Any, docnames: set[str], other: Any) -> None:
    for name in (ENV_STAMPS, ENV_FACES):
        records = getattr(env, name, None)
        if records is None:
            records = {}
            setattr(env, name, records)
        for docname, record in getattr(other, name, {}).items():
            if docname in docnames:
                records[docname] = record


def _copy_faces(app: Any, exception: BaseException | None) -> None:
    """Copy every linked face (and licence) the env records into
    ``_static`` once per build, content-addressed (G05, G14)."""
    if exception is not None or app.builder.format != "html":
        return
    faces: dict = {}
    for docname in sorted(getattr(app.env, ENV_FACES, {})):
        for face in getattr(app.env, ENV_FACES)[docname]:
            faces.setdefault(face, None)
    if not faces:
        return
    try:
        _font_delivery.copy_faces(faces, Path(app.outdir) / "_static")
    except DiagramError as error:
        if app.config.diagram_on_error == "raise":
            raise DiagramBuildError(str(error), error) from error
        for diagnostic in error.diagnostics:
            _LOGGER.error(str(diagnostic), type="dsl_diagram",
                          subtype=diagnostic.code.value.lower())


def _outdated(app: Any, env: Any, added: set, changed: set, removed: set) -> list[str]:
    """Reread pages whose provider or package versions changed."""
    stamps: Mapping[str, tuple] = getattr(env, ENV_STAMPS, {})
    current = render_stamp(app.config.diagram_providers or ())
    return sorted(
        docname
        for docname, stamp in stamps.items()
        if stamp != current and docname not in removed
    )


def _builder_inited(app: Any) -> None:
    if app.config.diagram_on_error not in ON_ERROR:
        raise ConfigError(f"diagram_on_error must be 'log' or 'raise', "
                          f"not {app.config.diagram_on_error!r}")
    setattr(app.env, ENV_CONFDIR, str(app.confdir))
    for name, version, prints in render_stamp(app.config.diagram_providers or ()):
        if name == "dsl-diagram":
            _LOGGER.info(f"dsl-diagram {version} from {package_dir('dsl_diagram')} (fp {prints})")
        else:
            _LOGGER.info(f"dsl-diagram provider {name}: {version} (fp {prints or '-'})")


def _registered() -> Any:
    """The class docutils currently runs for ``diagram``, if any."""
    return getattr(directives, "_directives", {}).get("diagram")


def _is_ours(cls: Any) -> bool:
    return cls is not None and (cls is DiagramDirective or (
        getattr(cls, "__module__", None) == __name__
        and getattr(cls, "__qualname__", None) == DiagramDirective.__qualname__))


def _conflict(cls: Any) -> ExtensionError:
    owner = f"{getattr(cls, '__module__', '?')}.{getattr(cls, '__qualname__', cls)}"
    return ExtensionError(
        f"directive 'diagram' is already registered by {owner}; remove that extension "
        "from extensions before enabling dsl_diagram.sphinx")


def _check_registration(app: Any, config: Any) -> None:
    """A later extension that forced its own ``diagram`` would silently
    replace ours (G13): refuse instead."""
    current = _registered()
    if not _is_ours(current):
        raise _conflict(current)


def setup(app: Any) -> dict[str, Any]:
    current = _registered()
    if current is not None and not _is_ours(current):
        raise _conflict(current)
    app.add_config_value("diagram_config", None, "env", [str])
    app.add_config_value("diagram_providers", [], "env", [list, tuple])
    app.add_config_value("diagram_scheme_attribute", None, "env", [str])
    app.add_config_value("diagram_scheme_values", None, "env", [dict])
    app.add_config_value("diagram_on_error", "log", "env", [str])
    unsupported = (visit_diagram_unsupported, None)
    app.add_node(
        diagram,
        override=True,
        html=(visit_diagram_html, None),
        latex=unsupported,
        text=unsupported,
        man=unsupported,
        texinfo=unsupported,
    )
    app.add_directive("diagram", DiagramDirective, override=True)
    app.connect("config-inited", _check_registration)
    app.connect("builder-inited", _builder_inited)
    app.connect("doctree-resolved", _check_builder)
    app.connect("env-purge-doc", _purge)
    app.connect("env-merge-info", _merge)
    app.connect("env-get-outdated", _outdated)
    app.connect("build-finished", _copy_faces)
    return {
        "version": _own_version(),
        "env_version": 2,
        "parallel_read_safe": True,
        "parallel_write_safe": True,
    }


def _own_version() -> str:
    try:
        return metadata.version("dsl-diagram")
    except metadata.PackageNotFoundError:
        return "0"
