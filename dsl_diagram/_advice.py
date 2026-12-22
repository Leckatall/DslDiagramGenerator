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
from ._measurement import (
    ResultBlock,
    measure_item_title,
    measure_message_label,
    measure_message_result,
    result_arrows,
)
from ._style import ResolvedStyles, TextRole
from ._style_resolution import fallback_styles
from ._topology import plan_topology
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

UNCAPPED = 1_000_000
"""Width cap of the narrowest-wrapping trial: it measures, it is not fitted."""


@dataclass(frozen=True)
class Advice:
    """A verified alternative: the diagram fits ``config.width`` at ``wrap_px``."""

    wrap_px: int
    width: int
    height: int
    labels_changed: int
    lines_before: int
    lines_after: int


@dataclass(frozen=True)
class Narrowest:
    """The narrowest-wrapping trial did not fit: ``width`` is what it needs,
    or None when the trial budget ran out before it."""

    width: int | None


def _styles(diagram: ResolvedDiagram, config: ProjectConfig) -> ResolvedStyles:
    return diagram.styles or fallback_styles(diagram, config)


def _arrows(diagram: ResolvedDiagram) -> dict[int, str]:
    """The arrows of the diagram's results, with every bypass on its preferred
    side: flipping one only turns a left arrow into a right one."""
    if all(m.result is None for m in diagram.messages):
        return {}
    return result_arrows(plan_topology(diagram))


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
    if isinstance(found, Narrowest):
        diagnostics[index] = _explain(diagnostics[index], found, diagram, config, fonts)
    else:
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
) -> Advice | Narrowest | None:
    """Try smaller ``wrap_px`` values in candidate order and return the first
    that lays out within ``config.width``. At most ``MAX_TRIALS`` layouts;
    values giving the current or an already tried set of line breaks are
    skipped without a layout. Every label is measured in its own edge's
    label face, size and weight. When no candidate fits and the budget
    allows, one last trial breaks every label at each opportunity, without
    the width cap so it measures what that wrapping needs; if it is still
    too wide, the result is ``Narrowest``. Returns None
    when nothing was measured."""
    styles = _styles(diagram, config)
    arrows = _arrows(diagram)
    before = _breaks(diagram.messages, config, fonts, styles, arrows)
    seen = {before}
    trials, measured = 0, False
    order = candidates(diagnostic, diagram, config, fonts)
    narrowest = _narrowest_wrap(diagram, config, fonts, styles, arrows)
    for wrap_px in [*order, narrowest]:
        if trials >= MAX_TRIALS:
            return Narrowest(None) if measured else None
        last = wrap_px == narrowest
        trial = replace(config, wrap_px=wrap_px, width=UNCAPPED) if last else replace(config, wrap_px=wrap_px)
        after = _breaks(diagram.messages, trial, fonts, styles, arrows)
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
        measured = measured or scene is not None
        if last and scene is not None:
            return Narrowest(scene.width)
    return None


def _narrowest_wrap(diagram: ResolvedDiagram, config: ProjectConfig, fonts: Fonts,
                    styles: ResolvedStyles, arrows: dict[int, str]) -> int:
    """A ``wrap_px`` that puts each label or result fragment on its own line:
    the widest single fragment (a smaller target cannot break further)."""
    widest = 1
    unwrapped = replace(config, wrap_px=0)
    for m in diagram.messages:
        block = measure_message_label(m, styles.messages[m.key], unwrapped, fonts)
        result = _result(m, unwrapped, fonts, styles, arrows)
        widest = max(widest, *block.line_widths, *(_reaches(result) if result else ()))
    return min(widest, config.wrap_px - 1) if config.wrap_px > 1 else 1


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
    styles, arrows = _styles(diagram, config), _arrows(diagram)
    for group in (limiting, others):
        found = {w for m in group for w in thresholds(m, config, fonts, styles, arrows)}
        order += sorted(found - set(order), reverse=True)
    return order


def thresholds(message: Message, config: ProjectConfig, fonts: Fonts,
               styles: ResolvedStyles | None = None, arrows: dict[int, str] | None = None) -> list[int]:
    """Each ``wrap_px`` below the configured one at which this label, or the
    result below it, gains a break, largest first: one less than its widest
    breakable line, measured in the text's own style."""
    def label(trial: ProjectConfig):
        block = _label(message, trial, fonts, styles)
        return block.lines, block.line_widths

    def result(trial: ProjectConfig):
        found = _result(message, trial, fonts, styles, arrows)
        return found.block.lines, _reaches(found)

    found = _thresholds(label, f"{message.key}. " if config.numbered else "", config)
    if styles is not None and arrows and message.result is not None:
        both = {*found, *_thresholds(result, f"{arrows[message.key]} ", config)}
        found = sorted(both, reverse=True)[:MAX_TRIALS]
    return found


def _thresholds(measure, prefix: str, config: ProjectConfig) -> list[int]:
    """``thresholds`` of one text: ``measure`` gives its lines and their
    widths for a trial project, and ``prefix`` stays on its first line."""
    found: list[int] = []
    target = config.wrap_px
    while len(found) < MAX_TRIALS:
        lines, line_widths = measure(replace(config, wrap_px=target))
        widths = [w for n, (line, w) in enumerate(zip(lines, line_widths))
                  if _breakable(line, prefix if n == 0 else "")]
        if not widths or max(widths) <= 1:
            break
        target = max(widths) - 1
        found.append(target)
    return found


def _breakable(line: str, prefix: str) -> bool:
    """True when ``line`` holds more than one unbreakable fragment."""
    return len(metrics.wrap(prefix, line[len(prefix):], 0, lambda _text: 1)) > 1


def _label(message: Message, config: ProjectConfig, fonts: Fonts, styles: ResolvedStyles | None):
    if styles is None:
        return metrics.measure_label(message, config, fonts)
    return measure_message_label(message, styles.messages[message.key], config, fonts)


def _result(message: Message, config: ProjectConfig, fonts: Fonts, styles: ResolvedStyles,
            arrows: dict[int, str]) -> ResultBlock | None:
    if message.result is None:
        return None
    return measure_message_result(message, styles.messages[message.key], arrows[message.key], config, fonts)


def _reaches(result: ResultBlock) -> tuple[int, ...]:
    """How far each line reaches from the left of the label box."""
    return tuple(w + (result.indent if n else 0) for n, w in enumerate(result.block.line_widths))


def _breaks(messages, config: ProjectConfig, fonts: Fonts, styles: ResolvedStyles | None = None,
            arrows: dict[int, str] | None = None) -> tuple[tuple[str, ...], ...]:
    """Each message's lines, those of its result included."""
    def lines(m: Message) -> tuple[str, ...]:
        result = _result(m, config, fonts, styles, arrows) if styles is not None and arrows else None
        return _label(m, config, fonts, styles).lines + (result.block.lines if result else ())

    return tuple(map(lines, messages))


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


def _widest(diagram: ResolvedDiagram, config: ProjectConfig, fonts: Fonts) -> tuple[int, str, str, Span]:
    """The widest text no wrapping can narrow: a title, a heading or one
    unbreakable label or result fragment, each in its own style."""
    styles, arrows = _styles(diagram, config), _arrows(diagram)
    found: list[tuple[int, str, str, Span]] = []
    for e in diagram.elements:
        block = measure_item_title(e.title, styles.elements[e.id], TextRole.TITLE, config, fonts)
        found.append((block.width, block.lines[0], "title", e.title.span))
    for f in diagram.frames():
        if not f.is_root:
            block = measure_item_title(f.title, styles.frames[f.key], TextRole.HEADING, config, fonts)
            found.append((block.width, block.lines[0], "heading", f.title.span))
    for m in diagram.messages:
        block = measure_message_label(m, styles.messages[m.key], replace(config, wrap_px=0), fonts)
        found += [(w, line, "label", m.label.span) for line, w in zip(block.lines, block.line_widths)]
        result = _result(m, replace(config, wrap_px=0), fonts, styles, arrows)
        if result is not None:
            found += [(w, line, "result", m.result.span) for line, w in zip(result.block.lines, _reaches(result))]
    return max(found, key=lambda item: item[0])


def _explain(diagnostic: Diagnostic, narrowest: Narrowest, diagram: ResolvedDiagram,
             config: ProjectConfig, fonts: Fonts) -> Diagnostic:
    """Say what the narrowest wrapping needs, or that it was not tried. Never
    claims a minimum: other arrangements may need less."""
    if narrowest.width is None:
        note = (f"No wrap_px tried within the {MAX_TRIALS}-layout budget fits, and breaking every "
                "label at each opportunity was not tried.")
    else:
        width, text, kind, span = _widest(diagram, config, fonts)
        titles = "; titles and headings are not wrapped" if kind in ("title", "heading") else ""
        note = (f"With every label broken at each opportunity this arrangement still needs "
                f"{narrowest.width} px. Widest unbroken text: '{text}' ({kind}, {width} px, "
                f"{span.line}:{span.column}){titles}. Shorten that text, raise the width or "
                "change the arrangement.")
    fix = f"{diagnostic.fix} {note}" if diagnostic.fix else note
    return replace(diagnostic, fix=fix)
