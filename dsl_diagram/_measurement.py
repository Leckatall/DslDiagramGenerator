"""Measurement and label ownership (spec D, E, H).

``measure_items`` measures every label and title, asks each provider for its
measure and slot plan, and stacks bypass attachments on box sides, which can
make a box taller. ``plan_labels`` gives each message label to its first leg
and sizes the gaps those labels widen or deepen. Both read only the topology
and their own inputs. Their records are frozen, but the maps inside are
plain dicts: later stages treat them as read-only by convention.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from . import _provider_calls as checked
from . import _stack, metrics
from ._causes import Causes, cite, union
from ._topology import ItemKey, LegKind, PlannedLeg, Topology
from .model import (
    Fonts,
    FrameKey,
    Incident,
    Measure,
    MeasureRequest,
    ProjectConfig,
    Registry,
    ResolvedDiagram,
    SlotPlan,
    SlotRequest,
    Spacing,
    TextBlock,
)

SP = Spacing()
NONE_MEASURE = Measure(0, 0)
Gap = tuple[FrameKey, int]  # an arrangement and the index of the slot or row before the gap


@dataclass(frozen=True)
class Measurements:
    titles: dict[ItemKey, TextBlock]  # every element and non-root frame
    labels: dict[int, TextBlock]  # message ordinal -> its label
    measures: dict[ItemKey, Measure]  # the root frame measures NONE_MEASURE
    slot_plans: dict[str, SlotPlan]  # element id -> its slots
    min_heights: dict[str, int]  # element id -> least height, with room for bypass attachments
    attachment_offsets: dict[tuple[int, str], int]  # (bypass ordinal, element id) -> offset below the top


class LabelPlace(Enum):
    """Where a message's label goes, beside the leg that owns it."""

    GAP = "gap"  # above a track, in the gap right of the left slot
    POCKET = "pocket"  # above a track, inside the target transit's pocket
    LANE = "lane"  # beside a lane, below the upper row; the lane stage picks the side
    LEAD = "lead"  # above a bypass's lead out of its source


@dataclass(frozen=True)
class LabelPlan:
    places: dict[PlannedLeg, LabelPlace]  # each owning leg
    slot_gaps: dict[Gap, int]  # across gaps with a track: width
    slot_gap_causes: dict[Gap, Causes]  # across gaps a label widens: the labels at that width
    lane_label_heights: dict[Gap, int]  # down gaps with a lane: the tallest lane label, or 0

    def slot_gap(self, gap: Gap) -> int:
        return self.slot_gaps.get(gap, SP.gap)


def measure_items(diagram: ResolvedDiagram, topology: Topology, config: ProjectConfig, fonts: Fonts,
                  registry: Registry) -> Measurements:
    """Measure labels, then each element in declaration order, then each
    frame in preorder; provider failures surface in that order."""
    labels = {m.key: metrics.measure_label(m, config, fonts) for m in diagram.messages}
    titles: dict[ItemKey, TextBlock] = {}
    measures: dict[ItemKey, Measure] = {}
    slot_plans: dict[str, SlotPlan] = {}
    for e in diagram.elements:
        title = titles[e.id] = metrics.measure_title(e.title, config, fonts)
        incidents = _incidents(e.id, topology, labels)
        measure = checked.measure(registry, e.provider, MeasureRequest(e.id, e.span, title, SP, incidents))
        slot_plans[e.id] = checked.slots(registry, e.provider, SlotRequest(e.id, e.span, measure, incidents))
        measures[e.id] = measure
    for f in diagram.frames():
        if f.is_root:
            measures[f.key] = NONE_MEASURE
            continue
        title = titles[f.key] = metrics.measure_title(f.title, config, fonts)
        measures[f.key] = checked.measure_frame(registry, f.provider,
                                                MeasureRequest(f.title.display, f.span, title, SP, ()))
    min_heights, offsets = _bypass_attachments(diagram, topology, labels, measures)
    return Measurements(titles, labels, measures, slot_plans, min_heights, offsets)


def _incidents(element: str, topology: Topology, labels: dict[int, TextBlock]) -> tuple[Incident, ...]:
    """The element's legs, by message ordinal, with their entry and exit sides."""
    sides: dict[int, list] = {}
    for leg in topology.legs:
        if leg.target == element:
            sides.setdefault(leg.message.key, [None, None])[0] = leg.target_side
        if leg.source == element:
            sides.setdefault(leg.message.key, [None, None])[1] = leg.source_side
    return tuple(Incident(k, entry, leave, labels[k]) for k, (entry, leave) in sorted(sides.items()))


def _bypass_attachments(diagram: ResolvedDiagram, topology: Topology, labels: dict[int, TextBlock],
                        measures: dict[ItemKey, Measure]) -> tuple[dict[str, int], dict[tuple[int, str], int]]:
    """Bypass attachment offsets on each box side, and the box heights
    they need (spec E: reverse order on the lower box)."""
    min_heights = {e.id: measures[e.id].min_height for e in diagram.elements}
    ends: dict = {}
    for leg in topology.legs:
        if leg.kind is not LegKind.BYPASS:
            continue
        i, j = leg.bypass_rows
        height = labels[leg.message.key].height
        k, depth = leg.message.key, leg.channel_depth
        ends.setdefault((leg.source, leg.source_side), []).append((k, depth, j > i, True, height))
        ends.setdefault((leg.target, leg.target_side), []).append((k, depth, i > j, False, height))
    offsets: dict[tuple[int, str], int] = {}
    for (element, _side), found in ends.items():
        side_offsets, lowest = _stack.attachments(found)
        for k, offset in side_offsets.items():
            offsets[(k, element)] = offset
        min_heights[element] = max(min_heights[element], lowest + SP.corner)
    return min_heights, offsets


def plan_labels(topology: Topology, measured: Measurements) -> LabelPlan:
    """Give each label to its message's first leg: a track label sits in
    the gap, or in the target transit's pocket when it offers one; a lane
    label sits beside the lane; a bypass label above its lead. Gap labels
    widen their gap and lane labels deepen theirs."""
    places: dict[PlannedLeg, LabelPlace] = {}
    for leg in topology.legs:
        if not leg.owns_label:
            continue
        if leg.kind is LegKind.TRACK:
            corridors = measured.measures[leg.target].corridors
            pocket = any(c.edge == leg.message.key and c.pocket for c in corridors)
            places[leg] = LabelPlace.POCKET if pocket else LabelPlace.GAP
        else:
            places[leg] = LabelPlace.LEAD if leg.kind is LegKind.BYPASS else LabelPlace.LANE
    slot_gaps: dict[Gap, int] = {}
    slot_gap_causes: dict[Gap, Causes] = {}
    lane_label_heights: dict[Gap, int] = {}
    for leg in topology.legs:
        gap = (leg.arrangement, leg.gap_index)
        label = measured.labels[leg.message.key]
        if leg.kind is LegKind.TRACK:
            if places.get(leg) is not LabelPlace.GAP:
                slot_gaps.setdefault(gap, SP.gap)
                continue
            width, was = label.width + SP.label_gap, slot_gaps.get(gap, SP.gap)
            cause = cite(leg.message.label, "limiting label")
            if width > was:
                slot_gaps[gap], slot_gap_causes[gap] = width, cause
            elif width == was:
                slot_gap_causes[gap] = union(slot_gap_causes.get(gap, ()), cause)
        elif leg.kind is LegKind.LANE:
            height = label.height if leg in places else 0
            lane_label_heights[gap] = max(lane_label_heights.get(gap, 0), height)
    return LabelPlan(places, slot_gaps, slot_gap_causes, lane_label_heights)
