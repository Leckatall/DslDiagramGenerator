"""Built-in providers, the installed-provider registry and result checks
(spec H).

Only names the host allowlists are loaded, from entry-point group
``dsl_diagram.providers``. Loading runs Python with host privileges, so only
trusted code belongs on the list. Nothing in a diagram or TOML file can
supply an import path.
"""

from __future__ import annotations

import itertools
import re
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from enum import Enum
from importlib import metadata
from types import MappingProxyType
from typing import NoReturn

from .model import (
    API_VERSION,
    Anchor,
    Code,
    Command,
    Corridor,
    Diagnostic,
    DiagramError,
    DrawLine,
    DrawPolygon,
    DrawRect,
    DrawText,
    ExternalLabel,
    Incident,
    Insets,
    Measure,
    MeasureRequest,
    Paint,
    PaintRequest,
    Passage,
    PassageCandidate,
    ProjectConfig,
    Provider,
    ProviderDescriptor,
    Rect,
    Registry,
    Role,
    RouteConflict,
    RouteRequest,
    RouteResult,
    Side,
    Slot,
    SlotPlan,
    SlotRequest,
    SlotUse,
    Spacing,
    Span,
    Stage,
    TextBlock,
)
from .svg import _xml_char_ok

GROUP = "dsl_diagram.providers"
RADIUS = 8
FRAME_DASH = (4, 4)
NOTICE_DASH = (7, 4)
TITLE_BASELINE = 16  # below the top of a 20 px line
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
_OPERATIONS = ("measure", "slots", "route", "paint")


# ---------------------------------------------------------------------------
# Built-ins
# ---------------------------------------------------------------------------


def even(value: int) -> int:
    return value + (value & 1)


def baseline(line_top: int, line_height: int) -> int:
    """Baseline of a line whose top is ``line_top``: 16 below a 20 px line,
    centred within taller lines."""
    return line_top + (line_height - 20) // 2 + TITLE_BASELINE


def title_text(title: TextBlock, x: int, y: int, anchor: Anchor) -> DrawText:
    return DrawText(x, y, title.lines[0], title.line_widths[0], title.size_px, title.bold, anchor)


class BoxProvider:
    """``box``: an ordinary node with core perimeter slots and straight leads."""

    role = Role.NODE

    def measure(self, request: MeasureRequest) -> Measure:
        s, t = request.spacing, request.title
        return Measure(
            min_width=even(max(s.box_min_width, t.width + s.box_padding)),
            min_height=max(s.box_min_height, t.height + s.box_padding),
        )

    def slots(self, request: SlotRequest) -> SlotPlan:
        return SlotPlan(())  # core perimeter slots

    def route(self, request: RouteRequest) -> RouteResult:
        return ()  # core straight leads

    def paint(self, request: PaintRequest) -> tuple[Command, ...]:
        b, t = request.bounds, request.title
        top = (b.height - t.line_height) // 2
        return (
            DrawRect(b, Paint.FILL, Paint.LINE, RADIUS),
            title_text(t, b.width // 2, baseline(top, t.line_height), Anchor.MIDDLE),
        )


class FrameProvider:
    """``frame``: a container with padding and a protected title header."""

    role = Role.CONTAINER

    def measure(self, request: MeasureRequest) -> Measure:
        s, t = request.spacing, request.title
        header = max(s.frame_header, t.height + s.frame_title_padding)
        width = t.width + s.frame_title_extra
        pad = s.frame_padding
        return Measure(
            min_width=width,
            min_height=header + pad,
            padding=Insets(header, pad, pad, pad),
            protected=(Rect(0, 0, width, header),),
        )

    def slots(self, request: SlotRequest) -> SlotPlan:
        return SlotPlan(())

    def route(self, request: RouteRequest) -> RouteResult:
        return ()

    def paint(self, request: PaintRequest) -> tuple[Command, ...]:
        b, t = request.bounds, request.title
        header = max(40, t.height + 20)
        top = (header - t.line_height) // 2
        return (
            DrawRect(b, Paint.PAPER, Paint.LINE, RADIUS, FRAME_DASH),
            title_text(t, 16, baseline(top, t.line_height), Anchor.START),
        )


class MessageProvider:
    """``solid`` and ``dashed``: inherit core routing; only the dash differs."""

    role = Role.MESSAGE

    def __init__(self, dash: tuple[int, ...] = ()) -> None:
        self.dash = dash

    def measure(self, request: MeasureRequest) -> Measure:
        return Measure(0, 0)

    def slots(self, request: SlotRequest) -> SlotPlan:
        return SlotPlan(())

    def route(self, request: RouteRequest) -> RouteResult:
        return ()

    def paint(self, request: PaintRequest) -> tuple[Command, ...]:
        return ()


def builtin_providers() -> dict[str, Provider]:
    return {
        "box": BoxProvider(),
        "frame": FrameProvider(),
        "solid": MessageProvider(()),
        "dashed": MessageProvider(NOTICE_DASH),
    }


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

EntryPoints = Callable[[], Iterable[metadata.EntryPoint]]


def _installed() -> Iterable[metadata.EntryPoint]:
    return metadata.entry_points(group=GROUP)


def load_registry(
    names: Sequence[str],
    config: ProjectConfig,
    *,
    option: str = "providers",
    entry_points: EntryPoints | None = None,
) -> Registry:
    """Built-ins plus each allowlisted entry point as ``entry.local``.

    Raises DiagramError (PROVIDER) for a missing or ambiguous entry, a failed
    load, an incompatible API, an invalid provider, a duplicate registration
    or a project alias naming an unregistered provider. ``entry_points``
    replaces installed discovery (tests)."""
    registry: dict[str, Provider] = builtin_providers()
    errors: list[Diagnostic] = []
    cause: BaseException | None = None

    def fail(name: str, reason: str, fix: str) -> None:
        errors.append(
            Diagnostic(
                Code.PROVIDER,
                f"provider {name!r}: {reason}",
                Stage.PROVIDER,
                fix=fix,
                option=option,
            )
        )

    available = list((entry_points or _installed)())
    seen: set[str] = set()
    for name in names:
        if name in seen:
            fail(name, "listed more than once", f"List {name!r} once.")
            continue
        seen.add(name)
        if not _NAME.match(name):
            fail(name, "is not a valid entry-point name", "Use an identifier.")
            continue
        matches = [ep for ep in available if ep.name == name and ep.group == GROUP]
        # One owner is one (distribution, target): the same distribution
        # discovered twice is one entry; two distributions are ambiguous even
        # when their import strings are identical.
        distinct = {(_dist_name(ep), ep.value) for ep in matches}
        if not matches:
            fail(
                name,
                f"no installed entry point in group {GROUP!r}",
                f"Install the package providing {name!r} or remove it from {option}.",
            )
            continue
        if len(distinct) > 1:
            owners = ", ".join(sorted(_owner(ep) for ep in matches))
            fail(name, f"ambiguous: claimed by {owners}", "Uninstall all but one package.")
            continue
        try:
            loaded = matches[0].load()
            descriptor = loaded() if callable(loaded) else loaded
        except Exception as exc:  # noqa: BLE001 - plugin factories can raise arbitrary exceptions
            cause = cause or exc
            fail(name, f"failed to load: {type(exc).__name__}: {exc}", "Fix or reinstall the package.")
            continue
        problem = _check_descriptor(descriptor)
        if problem:
            fail(name, problem, f"Install a version of {name!r} supporting API {API_VERSION}.")
            continue
        for local, provider in descriptor.providers.items():
            qualified = f"{name}.{local}"
            if qualified in registry:
                fail(name, f"duplicate registration {qualified!r}", "Rename the local provider.")
                continue
            registry[qualified] = provider

    if not errors:
        for alias, target in config.kinds.items():
            if target in registry:
                continue
            entry = target.split(".", 1)[0]
            errors.append(
                Diagnostic(
                    Code.PROVIDER,
                    f"kind {alias!r} maps to {target!r}, which is not registered",
                    Stage.PROVIDER,
                    span=config.value_spans.get(f"kinds.{alias}"),
                    fix=f"Enable the installed entry point {entry!r} in {option}"
                    " or remove the mapping.",
                    option=None if config.value_spans.get(f"kinds.{alias}") else option,
                )
            )
    if errors:
        raise DiagramError(errors) from cause
    return MappingProxyType(registry)


def _dist_name(ep: metadata.EntryPoint) -> str | None:
    dist = getattr(ep, "dist", None)
    return None if dist is None else str(dist.name)


def _owner(ep: metadata.EntryPoint) -> str:
    dist = _dist_name(ep)
    return f"{dist} ({ep.value})" if dist is not None else ep.value


def _check_descriptor(descriptor: object) -> str | None:
    if not isinstance(descriptor, ProviderDescriptor):
        return f"returned {type(descriptor).__name__}, not a ProviderDescriptor"
    api = descriptor.api
    if type(api) is not int or api != API_VERSION:
        return f"declares API {api!r}; this host supports API {API_VERSION}"
    if not descriptor.providers:
        return "declares no providers"
    for local, provider in descriptor.providers.items():
        if not isinstance(local, str) or not _NAME.match(local):
            return f"local name {local!r} is not an identifier"
        role = getattr(provider, "role", None)
        if not isinstance(role, Role):
            return f"{local!r} declares no valid role"
        missing = [op for op in _OPERATIONS if not callable(getattr(provider, op, None))]
        if missing:
            return f"{local!r} does not implement {', '.join(missing)}"
        if role is Role.MESSAGE and not isinstance(getattr(provider, "dash", None), tuple):
            return f"message provider {local!r} declares no dash tuple"
    return None


# ---------------------------------------------------------------------------
# Calling providers and checking results (for layout)
# ---------------------------------------------------------------------------


def plugin_error(
    provider: str, operation: str, span: Span | None, reason: str, *, element: str = ""
) -> Diagnostic:
    subject = f" for {element!r}" if element else ""
    return Diagnostic(
        Code.PLUGIN,
        f"provider {provider!r} failed in {operation}{subject}: {reason}",
        Stage.LAYOUT,
        span=span,
        fix=f"Report this to the maintainer of {provider!r} or disable it.",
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


def _rejecter(name: str, operation: str, span: Span | None, element: str = "") -> Callable[..., NoReturn]:
    """``invalid(reason, where=span)`` raises PLUGIN for this call."""
    def invalid(reason: str, where: Span | None = span) -> NoReturn:
        raise DiagramError(plugin_error(name, operation, where, reason, element=element))
    return invalid


def _is_int(value: object, least: int | None = None) -> bool:
    """An exact ``int`` (not ``bool``), at least ``least`` when given."""
    return type(value) is int and (least is None or value >= least)


def _all(value: object, test: Callable[[object], bool]) -> bool:
    """A tuple whose every item passes ``test``."""
    return isinstance(value, tuple) and all(test(v) for v in value)


def _is_rect(value: object) -> bool:
    return (isinstance(value, Rect) and _is_int(value.x) and _is_int(value.y)
            and _is_int(value.width, 0) and _is_int(value.height, 0))


def _is_point(value: object) -> bool:
    return isinstance(value, tuple) and len(value) == 2 and all(_is_int(v) for v in value)


def _is_dash(value: object) -> bool:
    """A dash pattern: a tuple of positive integers, empty for solid."""
    return _all(value, lambda v: _is_int(v, 1))


def check_dash(name: str, dash: object, span: Span | None, *, element: str = "") -> tuple[int, ...]:
    """A message provider's ``dash``, checked where an edge consumes it."""
    if not _is_dash(dash):
        _rejecter(name, "dash", span, element)(f"dash {dash!r} must be a tuple of positive integers")
    return dash


def _is_member(enum: type[Enum], value: object) -> bool:
    """True when ``value`` names a member, as serialisation accepts."""
    try:
        enum(value)
    except (TypeError, ValueError):
        return False
    return True


def check_measure(name: str, result: object, span: Span | None, *, element: str = "",
                  incidents: Iterable[Incident] | None = None) -> Measure:
    """Validate every field a measurement carries before layout reads it.
    With ``incidents``, corridors and external labels must name one of them."""
    invalid = _rejecter(name, "measure", span, element)
    if not isinstance(result, Measure):
        invalid("result is not a Measure")
    if not (_is_int(result.min_width, 0) and _is_int(result.min_height, 0)):
        invalid("minimum width and height must be nonnegative integers")
    padding = result.padding
    if not isinstance(padding, Insets) or not all(_is_int(v, 0) for v in vars(padding).values()):
        invalid(f"padding must be Insets of nonnegative integers, not {padding!r}")
    if not _all(result.protected, _is_rect):
        invalid("protected regions must be a tuple of integer rectangles")
    if not _all(result.corridors, lambda c: isinstance(c, Corridor)):
        invalid("corridors must be a tuple of Corridor records")
    if not _all(result.external_labels, lambda x: isinstance(x, ExternalLabel)):
        invalid("external labels must be a tuple of ExternalLabel records")
    edges = None if incidents is None else {i.edge for i in incidents}

    def incident(edge: object) -> bool:
        return _is_int(edge) and (edges is None or edge in edges)

    for c in result.corridors:
        if not isinstance(c.name, str) or not c.name:
            invalid(f"corridor name {c.name!r} is not a nonempty string")
        if not incident(c.edge):
            invalid(f"corridor {c.name!r} names edge {c.edge!r}, which is not incident here")
        if not _is_rect(c.rect) or (c.pocket is not None and not _is_rect(c.pocket)):
            invalid(f"corridor {c.name!r} needs integer rectangles")
    for x in result.external_labels:
        if not incident(x.edge):
            invalid(f"external label names edge {x.edge!r}, which is not incident here")
        if not isinstance(x.side, Side):
            invalid(f"external label for e{x.edge} has no valid side")
    bounds = Rect(0, 0, result.min_width, result.min_height)
    rects = [*result.protected, *(c.rect for c in result.corridors), *(c.pocket for c in result.corridors if c.pocket)]
    if any(not bounds.contains(r) for r in rects):
        invalid("a region lies outside the minimum box")
    return result


def check_slots(name: str, plan: object, incidents: Iterable[Incident], span: Span | None, *,
                element: str = "") -> SlotPlan:
    """Validate a slot plan: unique names, incident edges, a side matching
    each slot's use, ordered nonnegative ranges, and an entry and an exit
    slot for every passage (an incident with both sides). An ordinary empty
    plan (core perimeter slots) and an open-ended ``high`` are valid."""
    invalid = _rejecter(name, "slots", span, element)
    if not isinstance(plan, SlotPlan):
        invalid("result is not a SlotPlan")
    if not _all(plan.slots, lambda s: isinstance(s, Slot)):
        invalid("slots must be a tuple of Slot records")
    if not _is_int(plan.min_separation, 0):
        invalid(f"minimum separation {plan.min_separation!r} is not a nonnegative integer")
    by_edge = {i.edge: i for i in incidents}
    names: set[str] = set()
    uses: set[tuple[int, SlotUse]] = set()
    for slot in plan.slots:
        if not isinstance(slot.name, str) or not slot.name:
            invalid(f"slot name {slot.name!r} is not a nonempty string")
        if slot.name in names:
            invalid(f"duplicate slot {slot.name!r}")
        names.add(slot.name)
        incident = by_edge.get(slot.edge) if _is_int(slot.edge) else None
        if incident is None:
            invalid(f"slot {slot.name!r} names edge {slot.edge!r}, which is not incident here")
        if not isinstance(slot.side, Side) or not isinstance(slot.use, SlotUse):
            invalid(f"slot {slot.name!r} needs a Side and a SlotUse")
        if (slot.edge, slot.use) in uses:
            invalid(f"duplicate {slot.use.value} slot for e{slot.edge}")
        uses.add((slot.edge, slot.use))
        # A passage (entry and exit sides) takes entry/exit slots; an endpoint
        # (one side) takes a single end slot.
        passage = incident.entry is not None and incident.exit is not None
        if passage != (slot.use is not SlotUse.END):
            want = "entry and exit slots" if passage else "one end slot"
            invalid(f"slot {slot.name!r} uses {slot.use.value}, but e{slot.edge} needs {want} here")
        side = {SlotUse.ENTRY: incident.entry, SlotUse.EXIT: incident.exit,
                SlotUse.END: incident.entry or incident.exit}[slot.use]
        if slot.side is not side:
            invalid(f"slot {slot.name!r} puts the {slot.use.value} of e{slot.edge} on the {slot.side.value} side")
        if not (_is_int(slot.low, 0) and _is_int(slot.high) and slot.low <= slot.high):
            invalid(f"slot {slot.name!r} range {slot.low!r}..{slot.high!r} is not 0 <= low <= high")
    for edge, incident in sorted(by_edge.items()):
        if incident.entry is not None and incident.exit is not None:
            missing = [u.value for u in (SlotUse.ENTRY, SlotUse.EXIT) if (edge, u) not in uses]
            if missing:
                invalid(f"the passage of e{edge} has no {' or '.join(missing)} slot")
    if not _all(plan.equalities, lambda pair: isinstance(pair, tuple) and len(pair) == 2
                and all(isinstance(n, str) and n in names for n in pair)):
        invalid("equalities must be pairs of slot names from the plan")
    return plan


def check_route(name: str, result: object, bounds: Rect, span: Span | None, *, element: str = "",
                edges: Collection[int] | None = None, required: Iterable[int] = (),
                spans: Mapping[int, Span] | None = None) -> RouteResult:
    """Validate a route result in local coordinates.

    With ``edges`` (the edges passing through the element), a conflict must
    name only those edges and passages must be unique, belong to them and
    give every ``required`` edge a candidate. A failure tied to a known edge
    cites that edge's span from ``spans``; others cite ``span``. A valid
    conflict is returned for the caller to report."""
    fail = _rejecter(name, "route", span, element)

    def invalid(reason: str, edge: object = None) -> NoReturn:
        fail(reason, (spans or {}).get(edge, span) if _is_int(edge) else span)

    if isinstance(result, RouteConflict):
        found = result.edges
        if not isinstance(found, tuple) or not found or not all(_is_int(e) for e in found):
            invalid(f"conflict names no edges: {found!r}")
        unrelated = [e for e in found if edges is not None and e not in edges]
        if unrelated:
            invalid(f"conflict names e{unrelated[0]}, which does not pass through this element")
        if not isinstance(result.reason, str) or not result.reason.strip():
            invalid(f"conflict for e{found[0]} gives no reason", found[0])
        if result.side is not None and not isinstance(result.side, Side):
            invalid(f"conflict side {result.side!r} for e{found[0]} is not a Side", found[0])
        if not (_is_int(result.needed_width, 0) and _is_int(result.needed_height, 0)):
            invalid(f"conflict for e{found[0]} needs nonnegative integer width and height", found[0])
        return result
    if not _all(result, lambda p: isinstance(p, Passage)):
        invalid("result is not passages or a conflict")
    by_edge: dict[int, Passage] = {}
    for passage in result:
        edge = passage.edge
        if not _is_int(edge) or (edges is not None and edge not in edges):
            invalid(f"passage names edge {edge!r}, which does not pass through this element")
        if edge in by_edge:
            invalid(f"more than one passage for e{edge}", edge)
        by_edge[edge] = passage
        if not _all(passage.candidates, lambda c: isinstance(c, PassageCandidate)):
            invalid(f"e{edge} candidates must be a tuple of PassageCandidate records", edge)
        for candidate in passage.candidates:
            pts = candidate.points
            if not _all(pts, _is_point) or len(pts) < 2:
                invalid(f"e{edge} path must be a tuple of two or more integer (x, y) points, not {pts!r}", edge)
            for (x0, y0), (x1, y1) in itertools.pairwise(pts):
                if (x0 != x1) == (y0 != y1):
                    invalid(f"e{edge} segment {(x0, y0)}→{(x1, y1)} is not orthogonal", edge)
            for x, y in pts:
                if not (bounds.left <= x <= bounds.right and bounds.top <= y <= bounds.bottom):
                    invalid(f"e{edge} point {(x, y)} lies outside {bounds}", edge)
            if candidate.label is not None and not (_is_rect(candidate.label) and bounds.contains(candidate.label)):
                invalid(f"e{edge} label {candidate.label!r} is not an integer rectangle inside {bounds}", edge)
    for edge in sorted(set(required)):
        if edge not in by_edge or not by_edge[edge].candidates:
            invalid(f"no passage candidate for e{edge}", edge)
    return result


def check_passage(name: str, edge: int, candidate: PassageCandidate, request: RouteRequest,
                  plan: SlotPlan, span: Span) -> None:
    """Check the chosen passage against its allocated entry, exit and label pocket."""
    def invalid(detail: str) -> None:
        raise DiagramError(plugin_error(name, "route", span, f"e{edge} {detail}", element=request.element))

    bounds, points = request.bounds, candidate.points
    ends = {}
    for slot in plan.slots:
        if slot.edge == edge:
            offset = request.slots[slot.name]
            ends[slot.use] = {
                Side.WEST: (0, offset), Side.EAST: (bounds.width, offset),
                Side.NORTH: (offset, 0), Side.SOUTH: (offset, bounds.height),
            }[slot.side]
    if points[0] != ends.get(SlotUse.ENTRY) or points[-1] != ends.get(SlotUse.EXIT):
        invalid("passage does not join its assigned entry and exit")
    label = request.labels.get(edge)
    if candidate.label is not None and candidate.label != label:
        invalid("passage moves the reserved label")
    if label and any(label.overlaps(r) for r in request.forbidden):
        invalid("label overlaps a protected region")
    stroke = Spacing().stroke
    for (x, y), (u, v) in itertools.pairwise(points):
        segment = Rect(min(x, u) - stroke // 2, min(y, v) - stroke // 2,
                       abs(x - u) + stroke, abs(y - v) + stroke)
        if any(segment.overlaps(r) for r in request.forbidden):
            invalid("passage crosses a protected region")
    for (x, y), (u, v), (a, b) in zip(points, points[1:], points[2:]):
        if (u - x) * (a - u) + (v - y) * (b - v) < 0:
            invalid("passage doubles back")


def _paint_fields(command: Command) -> str | None:
    """Why a known command's fields cannot be serialised, or None."""
    kind = type(command).__name__
    if not isinstance(command, DrawText) and not _is_dash(command.dash):
        return f"{kind} dash {command.dash!r} must be a tuple of positive integers"
    if isinstance(command, DrawRect):
        if not _is_rect(command.rect):
            return f"{kind} rect {command.rect!r} is not an integer rectangle"
        if not (_is_member(Paint, command.fill) and _is_member(Paint, command.stroke)):
            return f"{kind} fill and stroke must be Paint tokens"
        if not _is_int(command.radius, 0):
            return f"{kind} radius {command.radius!r} is not a nonnegative integer"
        inset = 0 if Paint(command.stroke) is Paint.NONE else Spacing().stroke // 2
        r = command.rect
        if r.width - 2 * inset <= 0 or r.height - 2 * inset <= 0:
            return f"{kind} {r.width} x {r.height} is too small to paint its {2 * inset} px stroke"
    elif isinstance(command, DrawLine):
        if not _all(command.points, _is_point) or len(command.points) < 2:
            return f"{kind} points must be a tuple of two or more integer (x, y) points, not {command.points!r}"
        if not _is_member(Paint, command.stroke):
            return f"{kind} stroke must be a Paint token"
    else:
        text = command.text
        if not isinstance(text, str) or not text or not all(_xml_char_ok(c) for c in text):
            return f"{kind} text must be a nonempty string of XML characters"
        if not (_is_int(command.x) and _is_int(command.y) and _is_int(command.width, 0)
                and _is_int(command.size_px, 1)):
            return f"{kind} position, width and size must be integers"
        if not _is_member(Anchor, command.anchor):
            return f"{kind} anchor {command.anchor!r} is not start, middle or end"
        if type(command.bold) is not bool:
            return f"{kind} bold {command.bold!r} must be True or False"
        if not _is_member(Paint, command.fill):
            return f"{kind} fill must be a Paint token"
    return None


def check_commands(name: str, commands: object, bounds: Rect, span: Span | None, *,
                   element: str = "") -> tuple[Command, ...]:
    """Paint results: known commands only, with serialisable fields, wholly
    inside ``bounds`` (outer bounds including stroke), no arrowheads."""
    invalid = _rejecter(name, "paint", span, element)
    if not isinstance(commands, tuple):
        invalid("result is not a tuple of commands")
    for command in commands:
        if isinstance(command, DrawPolygon):
            invalid("providers may not draw arrowheads")
        if not isinstance(command, (DrawRect, DrawLine, DrawText)):
            invalid(f"unknown command {type(command).__name__}")
        problem = _paint_fields(command)
        if problem:
            invalid(problem)
        if isinstance(command, DrawRect):
            ok = bounds.contains(command.rect)
        elif isinstance(command, DrawLine):
            ok = all(bounds.left <= x <= bounds.right and bounds.top <= y <= bounds.bottom for x, y in command.points)
        else:
            anchor = Anchor(command.anchor)
            left = {Anchor.START: 0, Anchor.MIDDLE: command.width // 2, Anchor.END: command.width}[anchor]
            ok = (
                bounds.left <= command.x - left
                and command.x - left + command.width <= bounds.right
                and bounds.top <= command.y - command.size_px
                and command.y <= bounds.bottom
            )
        if not ok:
            invalid(f"{type(command).__name__} lies outside {bounds}")
    return commands
