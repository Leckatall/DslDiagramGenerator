"""Checked provider operations for layout and geometry (spec H).

Each operation looks the provider up by its registry name, calls it, turns
an exception into PLUGIN with the provider, operation and span (keeping the
cause), and validates the result before returning it. Callers only ever see
well-formed records, so they never pair a call with its check or inspect a
malformed result themselves.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace

from ._provider_checks import (
    check_commands,
    check_dash,
    check_measure,
    check_passage,
    check_route,
    check_slots,
    plugin_error,
)
from .model import (
    Code,
    Command,
    DiagramError,
    Measure,
    MeasureRequest,
    PaintRequest,
    PassageCandidate,
    Provider,
    Registry,
    Related,
    RouteConflict,
    RouteRequest,
    SlotPlan,
    SlotRequest,
    Span,
)


def call(name: str, provider: Provider, operation: str, request, span: Span | None, *, element: str = ""):
    """Call ``provider.<operation>(request)``; an exception becomes PLUGIN with
    the provider, operation and span, chaining the cause."""
    try:
        return getattr(provider, operation)(request)
    except DiagramError:
        raise
    except Exception as exc:
        raise DiagramError(
            plugin_error(name, operation, span, f"{type(exc).__name__}: {exc}", element=element)
        ) from exc


def measure(registry: Registry, name: str, request: MeasureRequest) -> Measure:
    """A leaf's measurement. Corridors and external labels must name one of
    ``request.incidents``; failures cite the leaf and its span."""
    result = call(name, registry[name], "measure", request, request.span, element=request.element)
    return check_measure(name, result, request.span, element=request.element, incidents=request.incidents)


def measure_frame(registry: Registry, name: str, request: MeasureRequest) -> Measure:
    """A frame's measurement. Failures cite the frame's span without naming
    an element."""
    result = call(name, registry[name], "measure", request, request.span)
    return check_measure(name, result, request.span, incidents=request.incidents)


def slots(registry: Registry, name: str, request: SlotRequest) -> SlotPlan:
    """A leaf's slot plan, checked against ``request.incidents``."""
    plan = call(name, registry[name], "slots", request, request.span, element=request.element)
    return check_slots(name, plan, request.incidents, request.span, element=request.element)


def transit_passages(registry: Registry, name: str, request: RouteRequest, plan: SlotPlan, *,
                     span: Span, spans: Mapping[int, Span],
                     widths: Mapping[int, int] | None = None, pick: Mapping[int, int] | None = None,
                     counts: dict[int, int] | None = None) -> RouteConflict | dict[int, PassageCandidate]:
    """Route a transit's passages in its local box.

    ``spans`` maps each edge passing through the transit to its message's
    span and ``span`` is the first such message. The result is either a
    valid conflict for layout to report, or, for each edge with a slot in
    ``plan`` in edge order, its first candidate (the chosen passage) checked
    against its assigned entry, exit and label pocket.

    A failure tied to one edge cites that edge's message, others ``span``.
    Every PLUGIN diagnostic, raised by the provider or by a check, also
    cites the transit declaration; diagnostics, their order and the
    original cause are kept."""
    owned = sorted({s.edge for s in plan.slots})
    try:
        result = check_route(name, call(name, registry[name], "route", request, span, element=request.element),
                             request.bounds, span, element=request.element,
                             edges=spans, required=owned, spans=spans)
        if isinstance(result, RouteConflict):
            return result
        found = {p.edge: p for p in result}
        chosen: dict[int, PassageCandidate] = {}
        for edge in owned:
            candidates = found[edge].candidates
            for k, candidate in enumerate(candidates):  # G11: every candidate must be valid
                check_passage(name, edge, candidate, request, plan, spans[edge],
                              width=(widths or {}).get(edge, 2), index=k)
            if counts is not None:
                counts[edge] = max(counts.get(edge, 0), len(candidates))
            index = (pick or {}).get(edge, 0)
            if index >= len(candidates):  # inapplicable in this attempt: another choice is tried
                from ._diagnostics import Diagnostic, Stage
                from ._geometry import Blocked
                raise Blocked(Diagnostic(Code.ROUTE, f"e{edge}: no passage candidate {index}", Stage.LAYOUT,
                                         spans[edge]), (edge,))
            chosen[edge] = candidates[index]
        return chosen
    except DiagramError as err:
        if not any(d.code is Code.PLUGIN for d in err.diagnostics):
            raise
        declared = Related(request.span, "transit declaration")
        cited = [replace(d, related=d.related + (declared,)) if d.code is Code.PLUGIN else d
                 for d in err.diagnostics]
        raise DiagramError(cited) from (err.__cause__ or err)


def paint(registry: Registry, name: str, request: PaintRequest, *,
          measure: Measure | None = None) -> tuple[Command, ...]:
    """Paint commands in ``request.bounds``, each field and its stroke
    checked against the local box, and painted text against the measured
    lines (``_paint_text``): exactly once each for ``content`` providers,
    measured line boxes in bounds and, given ``measure``, clear of its
    corridors and pockets."""
    from ._paint_text import check_painted_text
    from ._provider_api import provider_capabilities

    provider = registry[name]
    commands = call(name, provider, "paint", request, request.span, element=request.element)
    commands = check_commands(name, commands, request.bounds, request.span, element=request.element,
                              outline=request.spacing.stroke)
    check_painted_text(name, commands, request, content="content" in provider_capabilities(provider),
                       measure=measure)
    return commands


def message_dash(registry: Registry, name: str, span: Span, *, element: str) -> tuple[int, ...]:
    """A message provider's dash pattern, checked where an edge uses it."""
    return check_dash(name, getattr(registry[name], "dash", ()), span, element=element)
