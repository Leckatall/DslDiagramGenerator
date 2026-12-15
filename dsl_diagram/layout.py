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
the width cap, normalises and paints.
"""

from __future__ import annotations

from . import metrics  # noqa: F401  (kept: callers patch text measurement through layout.metrics)
from ._advice import advise
from ._geometry import Blocked, Draft
from ._horizontal import place_horizontally, place_lanes, width_limits
from ._measurement import (
    NONE_MEASURE,  # noqa: F401  (kept: former layout constant)
    measure_items,
    plan_labels,
)
from ._routing import item_rects, route_messages
from ._strokes import geometry_problems
from ._style_resolution import fallback_styles
from ._topology import Topology, plan_topology
from ._vertical import place_vertically
from .model import Code, DiagramError, ResolvedDiagram, Scene, Spacing

SP = Spacing()


def layout(diagram: ResolvedDiagram, config, fonts, providers) -> Scene:
    """Lay out ``diagram``. A ``WIDTH`` failure gains verified ``wrap_px``
    advice when a trial layout fits; trials use ``_layout_once`` and never
    advise again. Style geometry no layout can satisfy fails first, as
    CONFIG at the winning TOML value."""
    problems = geometry_problems(render_styles(diagram, config, providers),
                                 lambda key: next(m.span for m in diagram.messages if m.key == key))
    if problems:
        raise DiagramError(problems)
    try:
        return _layout_once(diagram, config, fonts, providers)
    except DiagramError as error:
        if not any(d.code is Code.WIDTH for d in error.diagnostics):
            raise
        advised = advise(error, diagram, config, fonts, providers, _layout_once)
        raise advised from advised.__cause__


def _layout_once(diagram: ResolvedDiagram, config, fonts, providers) -> Scene:
    """One complete layout of the given inputs, without width advice.

    Each group of interleaving bypasses in a stack starts with its earliest
    message in the right channel and alternates sides; an isolated bypass
    prefers the right. When the placed geometry blocks a bypass on either
    side, lay out again from scratch with that bypass's whole group flipped.
    The implicated group is chosen in ordinal order and each group flips at
    most once, so the search is bounded and depends on ordinals, never
    names; it may miss a fit that needs backtracking. If no flip helps,
    report the conflict of the preferred construction."""
    flipped: frozenset[int] = frozenset()
    first: Blocked | None = None
    while True:
        attempt = _Layout(diagram, config, fonts, providers, flipped)
        try:
            return attempt.run()
        except Blocked as err:
            first = first or err
            groups = attempt.topology.groups
            group = next((groups[k] for k in sorted(err.edges)
                          if k in groups and groups[k] not in flipped), None)
            if group is None:
                raise first from None
            flipped |= {group}
        except DiagramError as error:
            if first is None or error.diagnostics[0].code != Code.ROUTE:
                raise
            raise first from None


def render_styles(diagram: ResolvedDiagram, config, providers):
    """The render's resolved styles; the fallback layer for hand-built
    diagrams whose ``styles`` is None."""
    return diagram.styles if diagram.styles is not None else fallback_styles(diagram, config, providers)


class _Layout:
    """One attempt with fixed flipped bypass groups. ``run`` plans afresh
    from the diagram; it keeps only the topology, whose bypass groups the
    retry search reads after a blocked route."""

    def __init__(self, diagram: ResolvedDiagram, config, fonts, providers, flipped=frozenset()):
        self.diagram, self.config, self.fonts, self.providers = diagram, config, fonts, providers
        self.flipped = flipped  # bypass groups, by earliest ordinal, on their non-preferred sides
        self.topology: Topology | None = None

    def run(self) -> Scene:
        diagram, providers = self.diagram, self.providers
        styles = render_styles(diagram, self.config, providers)
        topology = self.topology = plan_topology(diagram, self.flipped)
        measured = measure_items(diagram, topology, self.config, self.fonts, providers)
        labels = plan_labels(topology, measured)
        placed = place_horizontally(diagram, topology, measured, labels)
        vertical = place_vertically(diagram, topology, measured, labels)
        lanes = place_lanes(diagram, topology, measured, labels, placed)
        rects = item_rects(diagram, placed, vertical)
        routes = route_messages(diagram, topology, measured, labels, rects, vertical, lanes, providers)
        draft = Draft(diagram, rects, measured.titles, measured.measures, measured.labels, routes, styles,
                      getattr(measured, "contents", None), getattr(measured, "spacings", None))
        return draft.scene(self.config, providers,
                           lambda: width_limits(diagram, topology, measured, labels, placed, lanes))
