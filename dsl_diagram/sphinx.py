"""Sphinx extension providing the ``diagram`` directive (spec section L).

Enable it with ``extensions = ["myst_parser", "dsl_diagram.sphinx"]`` and set
``diagram_config`` (a project TOML path, relative to the configuration
directory) and ``diagram_providers`` (allowlisted provider entry points).
Without ``diagram_config`` each page uses ``diagram.toml`` beside it.

Directive options: ``:alt:`` (required, nonblank), ``:numbered:`` or
``:unnumbered:``, ``:width:`` and ``:wrap-px:`` (positive integers, for this
fence only). The body is the diagram source. Diagnostics and advice name
the directive's options (``:width:``, ``:wrap-px:``) as their origin. Each fence renders with instance key ``<docname>#<ordinal>`` so
duplicate blocks on one page get distinct IDs.

Render failures and unsupported builders fail the build with
:class:`DiagramBuildError`. Diagnostics are re-anchored from body coordinates
to the original page line and column, including indentation the parser
removed (e.g. inside a list item).

Only this module imports Sphinx; the core and CLI never do.
"""

from __future__ import annotations

import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import replace
from importlib import metadata
from pathlib import Path
from typing import Any, ClassVar

from docutils import nodes
from docutils.parsers.rst import directives
from sphinx.errors import SphinxError
from sphinx.util.docutils import SphinxDirective

import dsl_diagram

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
_ORDINAL = "dsl_diagram:ordinal"
DEFAULT_CONFIG = "diagram.toml"
SPHINX_OPTIONS: Mapping[str, str] = {
    **dsl_diagram.LIBRARY_OPTIONS,
    "alt": ":alt:",
    "width": ":width:",
    "wrap_px": ":wrap-px:",
    "numbered": ":numbered:",
}


class DiagramBuildError(SphinxError):
    """A diagram failed to render; ``error`` holds the page-mapped
    DiagramError (or None for an unsupported builder)."""

    category = "Diagram error"

    def __init__(self, message: str, error: DiagramError | None = None):
        super().__init__(message)
        self.error = error


class diagram(nodes.General, nodes.Element):
    """Holds rendered SVG text in ``node["svg"]``."""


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
        cls, page: Sequence[str], body: Sequence[str], *, hints: Sequence[int] = ()
    ) -> LineMap:
        """Find ``body`` as consecutive lines of ``page``.

        ``hints`` are 0-based page indices to try first (e.g. the parser's
        content offset), then the page is scanned from the first hint (or
        the top). A page line matches a body line when they agree after
        stripping surrounding whitespace. Falls back to the first hint with
        no removed indentation when the body cannot be found.
        """
        body = list(body) or [""]
        starts = [h for h in hints if h >= 0]
        first = min(starts) if starts else 0
        starts += range(first, len(page) - len(body) + 1)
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
        return cls([(first + i + 1, 0) for i in range(len(body))])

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
    """Versions of the package and the distributions behind each provider."""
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
    }

    def run(self) -> list[nodes.Node]:
        env = self.env
        docname = env.docname
        page_name = Path(env.doc2path(docname, False)).as_posix()
        source_path, _ = self.get_source_info()
        page_lines = _read_lines(source_path)
        directive_span = self._directive_span(page_name, page_lines)

        ordinal = env.temp_data.get(_ORDINAL, 0) + 1
        env.temp_data[_ORDINAL] = ordinal

        alt, numbered, width, wrap_px = self._options(directive_span)
        body = list(self.content)
        lines = LineMap.locate(page_lines, body, hints=self._hints())
        config = self._config_path(source_path)
        providers = list(self.config.diagram_providers or ())

        env.note_dependency(str(config))
        for font in font_paths(config):
            env.note_dependency(str(font))
        if not hasattr(env, ENV_STAMPS):
            setattr(env, ENV_STAMPS, {})
        getattr(env, ENV_STAMPS)[docname] = version_stamp(providers)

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
            )
        except DiagramError as error:
            mapped = map_error(error, page_name, lines, page_name)
            raise DiagramBuildError(str(mapped), mapped) from error

        node = diagram(svg=result.svg, instance=instance_key(docname, ordinal))
        self.set_source_info(node)
        return [node]

    # -- helpers ----------------------------------------------------------

    def _hints(self) -> list[int]:
        hints = []
        if isinstance(self.content_offset, int):
            hints.append(self.content_offset)
        if isinstance(self.lineno, int):
            hints.append(self.lineno)  # 0-based index of the line after
        return hints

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
    translator.body.append(
        f'<div class="dsl-diagram" style="overflow-x:auto">{node["svg"]}</div>\n'
    )
    raise nodes.SkipNode


def visit_diagram_unsupported(translator: Any, node: diagram) -> None:
    raise DiagramBuildError(
        f"The diagram directive needs an HTML builder, not {type(translator).__name__}."
    )


def _check_builder(app: Any, doctree: nodes.document, docname: str) -> None:
    if app.builder.format != "html" and any(doctree.findall(diagram)):
        raise DiagramBuildError(
            f"{docname}: the diagram directive supports HTML builders only, "
            f"not {app.builder.name!r}."
        )


def _purge(app: Any, env: Any, docname: str) -> None:
    getattr(env, ENV_STAMPS, {}).pop(docname, None)


def _merge(app: Any, env: Any, docnames: set[str], other: Any) -> None:
    stamps = getattr(env, ENV_STAMPS, None)
    if stamps is None:
        stamps = {}
        setattr(env, ENV_STAMPS, stamps)
    for docname, stamp in getattr(other, ENV_STAMPS, {}).items():
        if docname in docnames:
            stamps[docname] = stamp


def _outdated(app: Any, env: Any, added: set, changed: set, removed: set) -> list[str]:
    """Reread pages whose provider or package versions changed."""
    stamps: Mapping[str, tuple] = getattr(env, ENV_STAMPS, {})
    current = version_stamp(app.config.diagram_providers or ())
    return sorted(
        docname
        for docname, stamp in stamps.items()
        if stamp != current and docname not in removed
    )


def _builder_inited(app: Any) -> None:
    setattr(app.env, ENV_CONFDIR, str(app.confdir))


def setup(app: Any) -> dict[str, Any]:
    app.add_config_value("diagram_config", None, "env", [str])
    app.add_config_value("diagram_providers", [], "env", [list, tuple])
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
    app.connect("builder-inited", _builder_inited)
    app.connect("doctree-resolved", _check_builder)
    app.connect("env-purge-doc", _purge)
    app.connect("env-merge-info", _merge)
    app.connect("env-get-outdated", _outdated)
    return {
        "version": _own_version(),
        "env_version": 1,
        "parallel_read_safe": True,
        "parallel_write_safe": True,
    }


def _own_version() -> str:
    try:
        return metadata.version("dsl-diagram")
    except metadata.PackageNotFoundError:
        return "0"
