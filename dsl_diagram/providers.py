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
from collections.abc import Callable, Iterable, Sequence
from importlib import metadata
from types import MappingProxyType

from .model import (
    API_VERSION,
    Anchor,
    Code,
    Command,
    Diagnostic,
    DiagramError,
    DrawLine,
    DrawPolygon,
    DrawRect,
    DrawText,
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
    SlotPlan,
    SlotRequest,
    SlotUse,
    Spacing,
    Span,
    Stage,
    TextBlock,
)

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


def check_measure(name: str, result: object, span: Span | None) -> Measure:
    if not isinstance(result, Measure):
        raise DiagramError(plugin_error(name, "measure", span, "result is not a Measure"))
    ints = (result.min_width, result.min_height, *vars(result.padding).values())
    if any(type(v) is not int or v < 0 for v in ints):
        raise DiagramError(plugin_error(name, "measure", span, "sizes must be nonnegative integers"))
    bounds = Rect(0, 0, result.min_width, result.min_height)
    rects = [*result.protected, *(c.rect for c in result.corridors), *(c.pocket for c in result.corridors if c.pocket)]
    if any(not bounds.contains(r) for r in rects):
        raise DiagramError(plugin_error(name, "measure", span, "a region lies outside the minimum box"))
    return result


def check_route(name: str, result: object, bounds: Rect, span: Span | None) -> RouteResult:
    """Validate a route result in local coordinates. Conflicts pass through."""
    if isinstance(result, RouteConflict):
        return result
    if not isinstance(result, tuple) or not all(isinstance(p, Passage) for p in result):
        raise DiagramError(plugin_error(name, "route", span, "result is not passages or a conflict"))
    for passage in result:
        for candidate in passage.candidates:
            pts = candidate.points
            if len(pts) < 2:
                raise DiagramError(plugin_error(name, "route", span, f"e{passage.edge} path has fewer than two points"))
            for (x0, y0), (x1, y1) in itertools.pairwise(pts):
                if (x0 != x1) == (y0 != y1):
                    raise DiagramError(
                        plugin_error(name, "route", span, f"e{passage.edge} segment {(x0, y0)}→{(x1, y1)} is not orthogonal")
                    )
            for x, y in pts:
                if not (bounds.left <= x <= bounds.right and bounds.top <= y <= bounds.bottom):
                    raise DiagramError(
                        plugin_error(name, "route", span, f"e{passage.edge} point {(x, y)} lies outside {bounds}")
                    )
            if candidate.label and not bounds.contains(candidate.label):
                raise DiagramError(plugin_error(name, "route", span, f"e{passage.edge} label lies outside {bounds}"))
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


def check_commands(name: str, commands: object, bounds: Rect, span: Span | None) -> tuple[Command, ...]:
    """Paint results: known commands only, wholly inside ``bounds`` (outer
    bounds including stroke), no arrowheads."""
    if not isinstance(commands, tuple):
        raise DiagramError(plugin_error(name, "paint", span, "result is not a tuple of commands"))
    for command in commands:
        if isinstance(command, DrawPolygon):
            raise DiagramError(plugin_error(name, "paint", span, "providers may not draw arrowheads"))
        if isinstance(command, DrawRect):
            ok = bounds.contains(command.rect)
        elif isinstance(command, DrawLine):
            ok = len(command.points) >= 2 and all(
                bounds.left <= x <= bounds.right and bounds.top <= y <= bounds.bottom for x, y in command.points
            )
        elif isinstance(command, DrawText):
            left = {Anchor.START: 0, Anchor.MIDDLE: command.width // 2, Anchor.END: command.width}[command.anchor]
            ok = (
                command.text != ""
                and bounds.left <= command.x - left
                and command.x - left + command.width <= bounds.right
                and bounds.top <= command.y - command.size_px
                and command.y <= bounds.bottom
            )
        else:
            raise DiagramError(plugin_error(name, "paint", span, f"unknown command {type(command).__name__}"))
        if not ok:
            raise DiagramError(plugin_error(name, "paint", span, f"{type(command).__name__} lies outside {bounds}"))
    return commands
