"""Layout: anchored rows, across sweeps, lanes, bypasses and transit routes
(spec C, E, F).

Each attempt runs the same stages, passing each one's result explicitly to
the later ones. Results are frozen records of plain dicts, which later
stages only read, by convention:

1. ``_topology.plan_topology``: rows of root items and every message leg
   classified as a track between adjacent across slots, a lane between
   adjacent rows, or a bypass past rows of one ``down`` arrangement;
2. ``_measurement.measure_items`` and ``plan_labels``: provider measures and
   slot plans, bypass attachments, and the leg and place of each label;
3. ``_horizontal.place_horizontally``: widths from the inside out, with
   provisional lanes, then x;
4. ``_vertical.place_vertically``: y and the horizontal tracks;
5. ``_horizontal.place_lanes``: lane and channel x at the final placement;
6. ``_routing.route_messages``: transit passages, routes and label boxes.

Coordinates are computed unshifted; ``_geometry.Draft`` validates, checks
the width cap, normalises and paints. ``_bands.add_bands`` then puts the
diagram's title above the finished scene and its key below.
"""

from __future__ import annotations

import heapq
from dataclasses import dataclass, replace

from . import _provider_calls as checked
from . import metrics  # noqa: F401  (kept: callers patch text measurement through layout.metrics)
from ._advice import advise
from ._bands import add_bands, check_bands
from ._geometry import Blocked, Draft, TooWide
from ._horizontal import place_horizontally, place_lanes, width_limits
from ._measurement import (
    NONE_MEASURE,  # noqa: F401  (kept: former layout constant)
    _incidents,
    measure_items,
    plan_labels,
)
from ._key import arrow_samples
from ._provider_api import SlotRequest, provider_capabilities
from ._routing import item_rects, route_messages
from ._strokes import geometry_problems
from ._style_resolution import fallback_styles
from ._topology import Topology, plan_topology
from ._vertical import place_vertically
from .model import (
    Code,
    Diagnostic,
    DiagramError,
    ResolvedDiagram,
    Scene,
    Spacing,
    Stage,
)

SP = Spacing()


def layout(diagram: ResolvedDiagram, config, fonts, providers) -> Scene:
    """Lay out ``diagram``. A ``WIDTH`` failure gains verified ``wrap_px``
    advice when a trial layout fits; trials use ``_layout_once`` and never
    advise again. Style geometry no layout can satisfy fails first, as
    CONFIG at the winning TOML value, then a title or key no page can hold.
    Both are added to the scene a search returns, so they never cause one."""
    styles = render_styles(diagram, config, providers)
    problems = geometry_problems(styles,
                                 lambda key: next(m.span for m in diagram.messages if m.key == key),
                                 {m.key for m in diagram.messages if m.headless},
                                 arrow_samples(diagram, styles))
    if problems:
        raise DiagramError(problems)
    check_bands(diagram, config, fonts, styles)
    try:
        scene = _layout_once(diagram, config, fonts, providers)
    except DiagramError as error:
        if not any(d.code is Code.WIDTH for d in error.diagnostics):
            raise
        advised = advise(error, diagram, config, fonts, providers, _advice_layout)
        raise advised from advised.__cause__
    return add_bands(scene, diagram, fonts, styles)


SEARCH_ATTEMPTS = 64  # layouts per search (phases 1 and 2 together)
ADVICE_ATTEMPTS = 16  # layouts per width-advice trial


@dataclass(frozen=True, order=True)
class Choice:
    """Everything one attempt may vary (C8): flipped bypass groups by
    earliest ordinal, (edge, candidate index > 0) passages and (transit,
    +width, +height) growth, each sorted."""

    flipped: tuple[int, ...] = ()
    candidates: tuple[tuple[int, int], ...] = ()
    growth: tuple[tuple[str, int, int], ...] = ()

    @property
    def cost(self) -> int:
        return len(self.flipped) + sum(i for _, i in self.candidates) + len(self.growth)

    def key(self):
        return (self.cost, self.flipped, self.candidates, self.growth)


def _layout_once(diagram: ResolvedDiagram, config, fonts, providers, budget: int = SEARCH_ATTEMPTS) -> Scene:
    """One complete layout of the given inputs, without width advice: the
    first choice in C8 order that routes and fits the width cap."""
    return _Search(diagram, config, fonts, providers, budget).run()


def _advice_layout(diagram: ResolvedDiagram, config, fonts, providers) -> Scene:
    """One advice trial: the finished page, so the advised size counts the
    title and the key."""
    scene = _layout_once(diagram, config, fonts, providers, ADVICE_ATTEMPTS)
    return add_bands(scene, diagram, fonts, render_styles(diagram, config, providers))


class _Search:
    """C8 search. Phase 1 replays the greedy flips: after a blocked route,
    flip the first implicated unflipped bypass group. Phase 2 visits the
    remaining choices by cost, then flips, candidates and growth, within
    ``budget`` attempts. PLUGIN and choice-independent failures are raised
    at once; blocked routes, provider conflicts and slot failures move on.
    A routable choice over the width cap is kept in case none fits."""

    def __init__(self, diagram, config, fonts, providers, budget: int = SEARCH_ATTEMPTS):
        self.diagram, self.config, self.fonts, self.providers = diagram, config, fonts, providers
        self.budget = budget
        self.attempts = 0
        self.tried: set[Choice] = set()
        self.groups: set[int] = set()
        self.counts: dict[int, int] = {}  # via edge -> its passage candidates
        self.first: DiagramError | None = None
        self.wide: tuple[int, int, TooWide] | None = None  # (width, order, error)
        self.growths: dict[Choice, tuple[str, int, int]] = {}  # choice -> extra space its conflict asked for

    def attempt(self, choice: Choice) -> Scene | Blocked | None:
        """Run one choice: a scene that fits, or the Blocked failure, or
        None when routable but too wide."""
        self.tried.add(choice)
        self.attempts += 1
        attempt = _Layout(self.diagram, self.config, self.fonts, self.providers, choice, self.counts)
        try:
            return attempt.run()
        except TooWide as error:
            if self.wide is None or error.width < self.wide[0]:
                self.wide = (error.width, self.attempts, error)
            return None
        except Blocked as error:
            self.first = self.first or error
            if getattr(error, "growth", None):
                self.growths[choice] = error.growth
            return error
        except DiagramError as error:
            if self.first is None or error.diagnostics[0].code is not Code.ROUTE:
                raise
            return Blocked(error.diagnostics[0], ())  # choice-dependent outside the preferred construction
        finally:
            if attempt.topology is not None:
                self.last_groups = attempt.topology.groups
                self.groups.update(attempt.topology.groups.values())

    def run(self) -> Scene:
        choice = Choice()
        while True:  # phase 1: today's greedy sequence
            result = self.attempt(choice)
            if isinstance(result, Scene):
                return result
            if not isinstance(result, Blocked):
                break
            groups = _groups_of(self, result)
            group = next((g for g in groups if g not in choice.flipped), None)
            if group is None or self.attempts >= self.budget:
                break
            choice = replace(choice, flipped=tuple(sorted({*choice.flipped, group})))
        return self.phase_two(result if isinstance(result, Blocked) else None)

    def phase_two(self, last) -> Scene:
        heap: list = []
        seen: set[Choice] = set()

        def push(c: Choice) -> None:
            if c not in seen:
                seen.add(c)
                heapq.heappush(heap, (c.key(), c))

        push(Choice())
        growth_seen = set()
        exhausted = False
        while heap:
            _, choice = heapq.heappop(heap)
            for c in self._successors(choice, growth_seen):
                push(c)
            if choice not in self.tried:
                if self.attempts >= self.budget:
                    exhausted = True
                    break
                result = self.attempt(choice)
                if isinstance(result, Scene):
                    return result
            grown = self.growths.get(choice)
            if grown and all(t != grown[0] for t, _, _ in choice.growth):  # each transit grows once
                growth_seen.add(grown)
                push(replace(choice, growth=tuple(sorted({*choice.growth, grown}))))
        if self.wide is not None:
            raise self.wide[2]
        if self.first is None:
            raise DiagramError(Diagnostic(Code.ROUTE, "no layout was attempted", Stage.LAYOUT, None))
        total = self._space(growth_seen)
        if total <= 1:
            raise self.first from None
        if exhausted:
            note = (f"Search stopped after {self.attempts} of {total} choices (budget {self.budget}); "
                    "a fit may exist.")
            fix = "Reorder the bypass declarations, route through a node, or split the diagram."
        else:
            note = f"No supported alternative avoids it: tried all {self.attempts} side and passage choices."
            fix = "Change the cited statements: regroup, reorder or reroute them."
        d = self.first.diagnostics[0]
        d = replace(d, message=f"{d.message}. {note}", fix=d.fix or fix)
        raise Blocked(d, self.first.edges) from None

    def _successors(self, choice: Choice, growth_seen) -> list[Choice]:
        out = [replace(choice, flipped=tuple(sorted({*choice.flipped, g})))
               for g in sorted(self.groups) if g not in choice.flipped]
        picked = dict(choice.candidates)
        for edge, n in sorted(self.counts.items()):
            index = picked.get(edge, 0) + 1
            if index < n:
                out.append(replace(choice, candidates=tuple(sorted({**picked, edge: index}.items()))))
        return out

    def _space(self, growth_seen) -> int:
        total = 2 ** len(self.groups) * 2 ** len({t for t, _, _ in growth_seen})
        for n in self.counts.values():
            total *= max(n, 1)
        return total


def _groups_of(search: _Search, err: Blocked) -> list[int]:
    """The bypass groups an error implicates, in ordinal order."""
    groups = getattr(search, "last_groups", {})
    return [groups[k] for k in sorted(err.edges) if k in groups]


def render_styles(diagram: ResolvedDiagram, config, providers):
    """The render's resolved styles; the fallback layer for hand-built
    diagrams whose ``styles`` is None."""
    return diagram.styles if diagram.styles is not None else fallback_styles(diagram, config, providers)


class _Layout:
    """One attempt with fixed flipped bypass groups. ``run`` plans afresh
    from the diagram; it keeps only the topology, whose bypass groups the
    retry search reads after a blocked route."""

    def __init__(self, diagram: ResolvedDiagram, config, fonts, providers, choice=None, counts=None):
        self.diagram, self.config, self.fonts, self.providers = diagram, config, fonts, providers
        if isinstance(choice, (set, frozenset)):  # the former ``flipped`` argument
            choice = Choice(tuple(sorted(choice)))
        self.choice = choice or Choice()
        self.flipped = frozenset(self.choice.flipped)  # bypass groups on their non-preferred sides
        self.counts = counts if counts is not None else {}  # filled: via edge -> passage candidates
        self.topology: Topology | None = None

    def run(self) -> Scene:
        diagram, providers = self.diagram, self.providers
        styles = render_styles(diagram, self.config, providers)
        topology = self.topology = plan_topology(diagram, self.flipped)
        measured = measure_items(diagram, topology, self.config, self.fonts, providers)
        for transit, dw, dh in self.choice.growth:
            _grow(diagram, topology, measured, providers, transit, dw, dh)
        labels = plan_labels(topology, measured)
        placed = place_horizontally(diagram, topology, measured, labels)
        vertical = place_vertically(diagram, topology, measured, labels)
        lanes = place_lanes(diagram, topology, measured, labels, placed)
        rects = item_rects(diagram, placed, vertical)
        routes = route_messages(diagram, topology, measured, labels, rects, vertical, lanes, providers,
                                pick=dict(self.choice.candidates), counts=self.counts)
        draft = Draft(diagram, rects, measured.titles, measured.measures, measured.labels, routes, styles,
                      getattr(measured, "contents", None), getattr(measured, "spacings", None),
                      getattr(measured, "results", None))
        return draft.scene(self.config, providers,
                           lambda: width_limits(diagram, topology, measured, labels, placed, lanes))


def _grow(diagram, topology, measured, providers, transit: str, dw: int, dh: int) -> None:
    """G11: grant a transit's reported extra space once, before placement,
    and ask its provider for slots on the grown measure."""
    element = diagram.element(transit)
    grown = replace(measured.measures[transit], min_width=measured.measures[transit].min_width + dw,
                    min_height=measured.measures[transit].min_height + dh)
    measured.measures[transit] = grown
    measured.min_heights[transit] = measured.min_heights.get(transit, 0) + dh
    styles = diagram.styles
    styled = "styles" in provider_capabilities(providers.get(element.provider))
    style = styles.elements.get(transit) if styled and styles is not None else None
    spacing = (getattr(measured, "spacings", None) or {}).get(transit, SP)
    measured.slot_plans[transit] = checked.slots(providers, element.provider, SlotRequest(
        transit, element.span, grown, _incidents(transit, topology, measured.labels), style=style,
        spacing=spacing))
