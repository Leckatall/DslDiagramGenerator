"""Verified ``wrap_px`` advice for width failures.

On ``WIDTH``, ``advise`` tries a bounded, deterministic set of smaller
``wrap_px`` values, each changing the measured line breaks, starting with the
labels the diagnostic cites. Every trial lays out the same resolved diagram
with the same fonts, providers and width cap, so all geometry checks run
again. The first fit is reported in the diagnostic's ``fix`` with the
effective value and where it came from, the verified dimensions, the line
changes and the per-diagram override in each host's spelling; the project
file is cited only when it supplied the value. Nothing is written and the
caller still raises. Without a fit the original error is returned unchanged.

``try_layout(diagram, config, fonts, providers) -> Scene`` must build a fresh
layout and must not give advice itself.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace

from . import metrics
from .model import (
    Code,
    Diagnostic,
    DiagramError,
    Fonts,
    Message,
    ProjectConfig,
    Registry,
    Related,
    ResolvedDiagram,
    Scene,
    Span,
)

TryLayout = Callable[[ResolvedDiagram, ProjectConfig, Fonts, Registry], Scene]

MAX_TRIALS = 8
"""Most layouts one failure may try."""


@dataclass(frozen=True)
class Advice:
    """A verified alternative: the diagram fits ``config.width`` at ``wrap_px``."""

    wrap_px: int
    width: int
    height: int
    labels_changed: int
    lines_before: int
    lines_after: int


def advise(
    error: DiagramError,
    diagram: ResolvedDiagram,
    config: ProjectConfig,
    fonts: Fonts,
    providers: Registry,
    try_layout: TryLayout,
) -> DiagramError:
    """Return ``error`` with verified ``wrap_px`` advice on its WIDTH
    diagnostic, or ``error`` itself when it is not a width failure or no
    trial fits."""
    index = next((i for i, d in enumerate(error.diagnostics) if d.code == Code.WIDTH), None)
    if index is None:
        return error
    found = search(error.diagnostics[index], diagram, config, fonts, providers, try_layout)
    if found is None:
        return error
    diagnostics = list(error.diagnostics)
    diagnostics[index] = _annotate(diagnostics[index], found, config)
    result = DiagramError(diagnostics)
    result.__cause__ = error.__cause__
    return result


def search(
    diagnostic: Diagnostic,
    diagram: ResolvedDiagram,
    config: ProjectConfig,
    fonts: Fonts,
    providers: Registry,
    try_layout: TryLayout,
) -> Advice | None:
    """Try smaller ``wrap_px`` values in candidate order and return the first
    that lays out within ``config.width``. At most ``MAX_TRIALS`` layouts;
    values giving the current or an already tried set of line breaks are
    skipped without a layout."""
    before = _breaks(diagram.messages, config, fonts)
    seen = {before}
    trials = 0
    for wrap_px in candidates(diagnostic, diagram, config, fonts):
        trial = replace(config, wrap_px=wrap_px)
        after = _breaks(diagram.messages, trial, fonts)
        if after in seen:
            continue
        seen.add(after)
        trials += 1
        try:
            scene = try_layout(diagram, trial, fonts, providers)
        except DiagramError:
            scene = None
        if scene is not None and scene.width <= config.width:
            return Advice(
                wrap_px, scene.width, scene.height,
                sum(a != b for a, b in zip(before, after)),
                sum(map(len, before)), sum(map(len, after)),
            )
        if trials >= MAX_TRIALS:
            break
    return None


def candidates(
    diagnostic: Diagnostic, diagram: ResolvedDiagram, config: ProjectConfig, fonts: Fonts
) -> list[int]:
    """Smaller ``wrap_px`` values at which some label's breaks change: those
    of the labels the diagnostic cites first, then the rest, each group
    largest first."""
    cited = [diagnostic.span, *(r.span for r in diagnostic.related)]
    limiting = [m for m in diagram.messages if any(_overlaps(s, m.span) for s in cited if s)]
    others = [m for m in diagram.messages if m not in limiting]
    order: list[int] = []
    for group in (limiting, others):
        found = {w for m in group for w in thresholds(m, config, fonts)}
        order += sorted(found - set(order), reverse=True)
    return order


def thresholds(message: Message, config: ProjectConfig, fonts: Fonts) -> list[int]:
    """Each ``wrap_px`` below the configured one at which this label gains a
    break, largest first: one less than its widest breakable line."""
    prefix = f"{message.key}. " if config.numbered else ""
    found: list[int] = []
    target = config.wrap_px
    while len(found) < MAX_TRIALS:
        block = metrics.measure_label(message, replace(config, wrap_px=target), fonts)
        widths = [w for n, (line, w) in enumerate(zip(block.lines, block.line_widths))
                  if _breakable(line, prefix if n == 0 else "")]
        if not widths or max(widths) <= 1:
            break
        target = max(widths) - 1
        found.append(target)
    return found


def _breakable(line: str, prefix: str) -> bool:
    """True when ``line`` holds more than one unbreakable fragment."""
    return len(metrics.wrap(prefix, line[len(prefix):], 0, lambda _text: 1)) > 1


def _breaks(messages, config: ProjectConfig, fonts: Fonts) -> tuple[tuple[str, ...], ...]:
    return tuple(metrics.measure_label(m, config, fonts).lines for m in messages)


def _overlaps(a: Span, b: Span) -> bool:
    return a.source == b.source and a.start < (b.end_line, b.end_column) and b.start < (a.end_line, a.end_column)


def local_override(option: str | None, wrap_px: int) -> str:
    """The per-diagram override in the calling host's spelling: ``wrap_px=98``
    (Python), ``--wrap-px 98`` (CLI) or ``:wrap-px: 98`` (Sphinx)."""
    if not option:
        return f"a wrap_px override of {wrap_px}"
    return f"{option} {wrap_px}" if option.startswith(("-", ":")) else f"{option}={wrap_px}"


def _annotate(diagnostic: Diagnostic, advice: Advice, config: ProjectConfig) -> Diagnostic:
    plural = "" if advice.labels_changed == 1 else "s"
    overridden = config.overrides.get("wrap_px")
    span = None if overridden else config.value_spans.get("wrap_px")
    origin = (f" set by {overridden}" if overridden
              else f" in {config.path.name}" if span is not None else "")
    local = local_override(config.host_options.get("wrap_px"), advice.wrap_px)
    note = (
        f"With wrap_px = {advice.wrap_px} (now {config.wrap_px}){origin}, "
        f"this diagram fits at {advice.width} x {advice.height} px. "
        f"Rewrapping {advice.labels_changed} label{plural} changes the total label lines "
        f"from {advice.lines_before} to {advice.lines_after}. "
        f"Use {local} to rewrap only this diagram"
    )
    note += (f"; {config.path.name} applies to every diagram in the project, "
             f"and only this one was checked." if span is not None else ".")
    related = diagnostic.related
    if span is not None:
        related += (Related(span, f"wrap_px {config.wrap_px} set here"),)
    fix = f"{diagnostic.fix} {note}" if diagnostic.fix else note
    return replace(diagnostic, related=related, fix=fix)
