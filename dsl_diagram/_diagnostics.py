"""Source spans and diagnostics shared by every stage (spec K)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import IntEnum, StrEnum


@dataclass(frozen=True)
class Span:
    """A source range. ``end_column`` is exclusive."""

    source: str
    line: int
    column: int
    end_line: int
    end_column: int

    def __str__(self) -> str:
        return f"{self.source}:{self.line}:{self.column}"

    @property
    def start(self) -> tuple[int, int]:
        return self.line, self.column


def line_span(source: str, line: int, start: int, end: int) -> Span:
    """Span over 0-based ``start``..``end`` code points of ``line``."""
    return Span(source, line, start + 1, line, end + 1)


class Code(StrEnum):
    """Stable diagnostic codes."""

    SYNTAX = "SYNTAX"
    ESCAPE = "ESCAPE"
    DUPLICATE = "DUPLICATE"
    KIND = "KIND"
    ROLE = "ROLE"
    UNKNOWN = "UNKNOWN"
    ENDPOINT = "ENDPOINT"
    TRANSIT = "TRANSIT"
    PLACEMENT = "PLACEMENT"
    WIDTH = "WIDTH"
    ROUTE = "ROUTE"
    PLUGIN = "PLUGIN"
    GLYPH = "GLYPH"
    CONFIG = "CONFIG"
    PROVIDER = "PROVIDER"
    FONT = "FONT"
    ALT = "ALT"
    OPTIONS = "OPTIONS"
    IO = "IO"

    @property
    def exit_status(self) -> int:
        """CLI exit status: 2 for usage, I/O or configuration, else 1."""
        return 2 if self in _USAGE_CODES else 1


_USAGE_CODES = frozenset(
    {Code.CONFIG, Code.PROVIDER, Code.FONT, Code.ALT, Code.OPTIONS, Code.IO}
)


class Stage(IntEnum):
    """Pipeline stage that produced a diagnostic; errors sort by stage first."""

    HOST = 0  # host options: ALT, OPTIONS, IO
    CONFIG = 1  # TOML project: CONFIG, FONT
    PROVIDER = 2  # registry: PROVIDER
    PARSE = 3  # SYNTAX, ESCAPE
    RESOLVE = 4  # DUPLICATE, KIND, ROLE, UNKNOWN, ENDPOINT, TRANSIT, PLACEMENT
    MEASURE = 5  # GLYPH
    LAYOUT = 6  # PLACEMENT, WIDTH, ROUTE, PLUGIN
    RENDER = 7


@dataclass(frozen=True)
class Related:
    """A secondary location cited by a diagnostic."""

    span: Span
    message: str


@dataclass(frozen=True)
class Diagnostic:
    """A fatal problem. ``span`` is None only for host-only settings, which
    name the ``option`` instead (e.g. ``"--width"``, ``"providers"``)."""

    code: Code
    message: str
    stage: Stage
    span: Span | None = None
    related: tuple[Related, ...] = ()
    fix: str = ""
    option: str | None = None

    @property
    def sort_key(self) -> tuple[Stage, str, int, int, str]:
        position = (
            (self.span.source, self.span.line, self.span.column)
            if self.span
            else ("", 0, 0)
        )
        return (self.stage, *position, self.code.value)

    def __str__(self) -> str:
        where = str(self.span) if self.span else (self.option or "")
        head = f"{self.code.value} {where}".rstrip()
        lines = [f"{head}: {self.message}"]
        lines += [f"  related {r.span}: {r.message}" for r in self.related]
        if self.fix:
            lines.append(f"  fix: {self.fix}")
        return "\n".join(lines)


def sort_diagnostics(diagnostics: Sequence[Diagnostic]) -> tuple[Diagnostic, ...]:
    """Order by stage, source position and code (spec K)."""
    return tuple(sorted(diagnostics, key=lambda d: d.sort_key))


class DiagramError(Exception):
    """Raised on any failure. Carries sorted diagnostics and no result.

    Provider exceptions are chained as ``__cause__``.
    """

    def __init__(self, diagnostics: Diagnostic | Sequence[Diagnostic]):
        if isinstance(diagnostics, Diagnostic):
            diagnostics = (diagnostics,)
        self.diagnostics: tuple[Diagnostic, ...] = sort_diagnostics(diagnostics)
        if not self.diagnostics:
            raise ValueError("DiagramError requires at least one diagnostic")
        super().__init__("\n".join(str(d) for d in self.diagnostics))

    @property
    def exit_status(self) -> int:
        return max(d.code.exit_status for d in self.diagnostics)
