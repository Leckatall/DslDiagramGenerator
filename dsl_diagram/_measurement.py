"""Measurement and label ownership (spec D, E, H).

``measure_items`` measures every label, title and content field with its
resolved text style, gives every item its effective spacing (C3), asks each
provider for its measure and slot plan, and stacks bypass attachments on box
sides, which can make a box taller. ``plan_labels`` gives each message label to its first leg
and sizes the gaps those labels widen or deepen. Both read only the topology
and their own inputs. Their records are frozen, but the maps inside are
plain dicts: later stages treat them as read-only by convention.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from enum import Enum

from . import _provider_calls as checked
from . import _stack, metrics
from ._causes import Causes, cite, union
from ._provider_api import NO_CONTENT, Content, provider_capabilities, supported_passage
from ._strokes import StrokeScope, effective_spacing, label_box, label_gap
from ._style import TEXT_ROLES, EdgeStyle, ResolvedStyles, ShapeStyle, TextRole, TextStyle
from ._style_resolution import fallback_styles
from ._topology import ItemKey, LegKind, PlannedLeg, Topology
from .model import (
    Code,
    Diagnostic,
    DiagramError,
    Element,
    Fonts,
    FrameKey,
    Incident,
    Measure,
    MeasureRequest,
    ProjectConfig,
    Registry,
    Related,
    Role,
    ResolvedDiagram,
    SlotPlan,
    Side,
    SlotRequest,
    Spacing,
    Stage,
    Text,
    TextBlock,
)

SP = Spacing()
NONE_MEASURE = Measure(0, 0)
Gap = tuple[FrameKey, int]  # an arrangement and the index of the slot or row before the gap


@dataclass(frozen=True)
class ResultBlock:
    """A message's measured result, its arrow on the first line. Every later
    line starts ``indent`` px further right, under the text."""

    block: TextBlock
    indent: int


_BACK = {Side.EAST: "←", Side.WEST: "→", Side.SOUTH: "↑", Side.NORTH: "↓"}


def result_arrows(topology: Topology) -> dict[int, str]:
    """By message ordinal, the arrow opposite to the segment beside its label:
    the one that leaves the source by ``source_side``."""
    return {leg.message.key: _BACK[leg.source_side] for leg in topology.legs if leg.owns_label}


@dataclass(frozen=True)
class Measurements:
    """``labels`` are the reserved label boxes: each measured block grown by
    its edge's ``label_padding`` on every side (C3 ``label_box``), with the
    lines, line widths, line height and baseline as measured; ``label_texts``
    keeps the unpadded blocks. A box with a result has room for its
    lines, which ``results`` holds, below the label. ``spacings`` holds every element's and
    non-root frame's effective spacing, and the diagram-wide value under the
    root key ``()``. ``contents`` holds the measured optional text of
    elements whose provider declares ``content``."""

    titles: dict[ItemKey, TextBlock]  # every element and non-root frame
    labels: dict[int, TextBlock]  # message ordinal -> its reserved label box
    measures: dict[ItemKey, Measure]  # the root frame measures NONE_MEASURE
    slot_plans: dict[str, SlotPlan]  # element id -> its slots
    min_heights: dict[str, int]  # element id -> least height, with room for bypass attachments
    attachment_offsets: dict[tuple[int, str], int]  # (bypass ordinal, element id) -> offset below the top
    contents: dict[ItemKey, Content] = field(default_factory=dict)
    spacings: dict[ItemKey, Spacing] = field(default_factory=dict)
    label_texts: dict[int, TextBlock] = field(default_factory=dict)  # message ordinal -> unpadded label
    results: dict[int, ResultBlock] = field(default_factory=dict)  # message ordinal -> its result, if it has one

    def spacing(self, key: ItemKey) -> Spacing:
        """``key``'s effective spacing, else the diagram-wide value."""
        return self.spacings.get(key) or self.spacings.get((), SP)

    def content(self, key: ItemKey) -> Content:
        return self.contents.get(key, NO_CONTENT)

    def label_causes(self, message) -> Causes:
        """What makes the message's label box as wide as it is."""
        result, label = self.results.get(message.key), self.label_texts.get(message.key)
        if result is not None and (label is None or result.block.width > label.width):
            return cite(message.result, "limiting result")
        return cite(message.label, "limiting label")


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
    gap: int = SP.gap  # the diagram-wide unlabelled gap

    def slot_gap(self, gap: Gap) -> int:
        return self.slot_gaps.get(gap, self.gap)


def measure_items(diagram: ResolvedDiagram, topology: Topology, config: ProjectConfig, fonts: Fonts,
                  registry: Registry) -> Measurements:
    """Measure labels, then each element in declaration order, then each
    frame in preorder; provider failures surface in that order. Each text
    uses its role's resolved face, size and weight. Passages through
    transits that declare ``passages`` are checked first (G08)."""
    check_passages(diagram, topology, registry)
    styles = diagram.styles or fallback_styles(diagram, config, registry)
    scope = _diagram_scope(styles)
    spacings: dict[ItemKey, Spacing] = {(): effective_spacing(scope)}
    label_texts = {m.key: measure_message_label(m, styles.messages[m.key], config, fonts) for m in diagram.messages}
    arrows = result_arrows(topology)
    results = {m.key: measure_message_result(m, styles.messages[m.key], arrows[m.key], config, fonts)
               for m in diagram.messages if m.result is not None}
    labels = {k: _padded(_with_result(block, results.get(k)), styles.messages[k].label_padding)
              for k, block in label_texts.items()}
    titles: dict[ItemKey, TextBlock] = {}
    contents: dict[ItemKey, Content] = {}
    measures: dict[ItemKey, Measure] = {}
    slot_plans: dict[str, SlotPlan] = {}
    for e in diagram.elements:
        shape = styles.elements[e.id]
        able = provider_capabilities(registry[e.provider]) if e.provider in registry else frozenset()
        spacing = spacings[e.id] = _shape_spacing(scope, shape)
        title = titles[e.id] = measure_item_title(e.title, shape, TextRole.TITLE, config, fonts)
        content = NO_CONTENT
        if "content" in able:
            content = _measure_content(e, shape, fonts)
            if content.blocks:
                contents[e.id] = content
        style = shape if "styles" in able else None
        incidents = _incidents(e.id, topology, labels)
        measure = checked.measure(registry, e.provider, MeasureRequest(
            e.id, e.span, title, spacing, incidents, content=content, style=style))
        slot_plans[e.id] = checked.slots(registry, e.provider,
                                         SlotRequest(e.id, e.span, measure, incidents, style=style,
                                                     spacing=spacing))
        measures[e.id] = measure
    for f in diagram.frames():
        if f.is_root:
            measures[f.key] = NONE_MEASURE
            continue
        shape = styles.frames[f.key]
        able = provider_capabilities(registry[f.provider]) if f.provider in registry else frozenset()
        spacing = spacings[f.key] = _shape_spacing(scope, shape)
        title = titles[f.key] = measure_item_title(f.title, shape, TextRole.HEADING, config, fonts)
        measures[f.key] = checked.measure_frame(registry, f.provider, MeasureRequest(
            f.title.display, f.span, title, spacing, (), style=shape if "styles" in able else None))
    min_heights, offsets = _bypass_attachments(diagram, topology, labels, measures, spacings)
    return Measurements(titles, labels, measures, slot_plans, min_heights, offsets,
                        contents, spacings, label_texts, results)


def _diagram_scope(styles: ResolvedStyles) -> StrokeScope:
    """Diagram-wide stroke maxima: pitches and gaps are shared (C3)."""
    edges = tuple(styles.messages.values())
    shapes = tuple(styles.elements.values()) + tuple(styles.frames.values())
    head = max((e.head_size for e in edges), default=SP.head_length)
    return StrokeScope(outline=max((s.stroke_width for s in shapes), default=SP.stroke),
                       route_width=max((e.stroke_width for e in edges), default=SP.stroke),
                       head_length=head, head_width=head)


def _shape_spacing(scope: StrokeScope, shape: ShapeStyle) -> Spacing:
    return effective_spacing(replace(scope, outline=shape.stroke_width, radius=shape.radius))


def _is_default(style: TextStyle, config: ProjectConfig, role: TextRole) -> bool:
    fallback = metrics.default_text_style(config, role)
    return (style.font, style.size_px, style.weight) == (fallback.font, fallback.size_px, fallback.weight)


def _with_role(block: TextBlock, role: TextRole) -> TextBlock:
    return block if block.role is role else replace(block, role=role)


def measure_item_title(text: Text, shape: ShapeStyle, role: TextRole, config: ProjectConfig,
                   fonts: Fonts) -> TextBlock:
    """A title or heading: one line, never wrapped (spec D). Unstyled text
    goes through the API 1 wrapper, so its result is today's."""
    style = shape.text(role)
    if _is_default(style, config, role):
        return _with_role(metrics.measure_title(text, config, fonts), role)
    return metrics.measure_text(text, style, fonts, role=role, chosen=_chosen(shape.sources, role))


def measure_message_label(message, edge: EdgeStyle, config: ProjectConfig, fonts: Fonts) -> TextBlock:
    """A label wrapped at the project or host ``wrap_px``, numbered when
    configured, in the edge's label face."""
    if _is_default(edge.label, config, TextRole.LABEL):
        return _with_role(metrics.measure_label(message, config, fonts), TextRole.LABEL)
    return metrics.measure_text(message.label, edge.label, fonts, role=TextRole.LABEL,
                                prefix=metrics.label_prefix(message, config), wrap=config.wrap_px,
                                chosen=_chosen(edge.sources, TextRole.LABEL))


def measure_message_result(message, edge: EdgeStyle, arrow: str, config: ProjectConfig, fonts: Fonts) -> ResultBlock:
    """The message's result behind ``arrow``, wrapped like its label."""
    return ResultBlock(*metrics.measure_result(message.result, edge.result or edge.label, arrow, config.wrap_px, fonts,
                                               _chosen(edge.sources, TextRole.RESULT)))


def _with_result(label: TextBlock, result: ResultBlock | None) -> TextBlock:
    """The label's block grown to hold the result below it."""
    if result is None:
        return label
    return replace(label, width=max(label.width, result.block.width), height=label.height + result.block.height)


_CONTENT_FIELDS = {TextRole.DESCRIPTION: "description", TextRole.TYPE: "type",
                   TextRole.SUBTITLE: "subtitle"}


def _measure_content(element: Element, shape: ShapeStyle, fonts: Fonts) -> Content:
    """The element's optional text in display order, each block wrapped at
    the shape's ``content_wrap_px`` in its role's face."""
    blocks = []
    for role in TEXT_ROLES[element.role]:
        text = getattr(element, _CONTENT_FIELDS[role]) if role in _CONTENT_FIELDS else None
        if text is not None:
            blocks.append((role, metrics.measure_text(text, shape.text(role), fonts, role=role,
                                                      wrap=shape.content_wrap_px,
                                                      chosen=_chosen(shape.sources, role))))
    return Content(tuple(blocks))


def _chosen(sources, role: TextRole):
    """The setting that picked the role's face, else its weight."""
    return sources.get(f"{role.value}_font") or sources.get(f"{role.value}_weight")


def _padded(block: TextBlock, pad: int) -> TextBlock:
    if not pad:
        return block
    width, height = label_box(block, pad)
    return replace(block, width=width, height=height)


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
                        measures: dict[ItemKey, Measure], spacings: dict[ItemKey, Spacing],
                        ) -> tuple[dict[str, int], dict[tuple[int, str], int]]:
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
        spacing = spacings[element]
        gaps = {k: label_gap(diagram, k, spacing) for k, *_rest in found}
        side_offsets, lowest = _stack.attachments(found, spacing, gaps)
        for k, offset in side_offsets.items():
            offsets[(k, element)] = offset
        min_heights[element] = max(min_heights[element], lowest + spacings[element].corner)
    return min_heights, offsets


def plan_labels(topology: Topology, measured: Measurements) -> LabelPlan:
    """Give each label to its message's first leg: a track label sits in
    the gap, or in the target transit's pocket when it offers one; a lane
    label sits beside the lane; a bypass label above its lead. Gap labels
    widen their gap and lane labels deepen theirs."""
    sp = measured.spacing(())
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
                slot_gaps.setdefault(gap, sp.gap)
                continue
            width, was = label.width + sp.label_gap, slot_gaps.get(gap, sp.gap)
            cause = measured.label_causes(leg.message)
            if width > was:
                slot_gaps[gap], slot_gap_causes[gap] = width, cause
            elif width == was:
                slot_gap_causes[gap] = union(slot_gap_causes.get(gap, ()), cause)
        elif leg.kind is LegKind.LANE:
            height = label.height if leg in places else 0
            lane_label_heights[gap] = max(lane_label_heights.get(gap, 0), height)
    return LabelPlan(places, slot_gaps, slot_gap_causes, lane_label_heights, sp.gap)


# ---------------------------------------------------------------------------
# Passage precheck (G08): unsupported directions are the author's to fix
# ---------------------------------------------------------------------------

_WHERE = {Side.NORTH: "above", Side.SOUTH: "below", Side.WEST: "left of", Side.EAST: "right of"}
_PAIR_ORDER = ((Side.WEST, Side.SOUTH), (Side.SOUTH, Side.WEST), (Side.EAST, Side.SOUTH),
               (Side.SOUTH, Side.EAST), (Side.WEST, Side.EAST), (Side.EAST, Side.WEST))


def check_passages(diagram: ResolvedDiagram, topology: Topology, registry: Registry) -> None:
    """Raise ROUTE for every message whose entry and exit sides through a
    transit are outside the passages its provider declares. Transits that
    declare none are left to their provider, as in API 1."""
    problems: list[Diagnostic] = []
    for e in diagram.elements:
        provider = registry.get(e.provider)
        if e.role is not Role.TRANSIT or provider is None or getattr(provider, "passages", None) is None:
            continue
        entries = {leg.message.key: leg for leg in topology.legs if leg.target == e.id}
        exits = {leg.message.key: leg for leg in topology.legs if leg.source == e.id}
        for k in sorted(entries.keys() & exits.keys()):
            entry, leave = entries[k], exits[k]
            if supported_passage(provider, entry.target_side, leave.source_side):
                continue
            problems.append(_passage_problem(diagram, e, e.provider, provider, entry, leave))
    if problems:
        raise DiagramError(problems)


def _side_of(leg: PlannedLeg, transit: str) -> Side:
    return leg.target_side if leg.target == transit else leg.source_side


def _placed(diagram: ResolvedDiagram, leg: PlannedLeg) -> str:
    if leg.arrangement == ():
        return " at the root"
    frame = diagram.frame(leg.arrangement)
    title = frame.title.display if frame.title is not None else ""
    return f" in {frame.direction.value} frame \"{title}\""


def _passage_problem(diagram: ResolvedDiagram, transit: Element, name: str, provider: object,
                     entry: PlannedLeg, leave: PlannedLeg) -> Diagnostic:
    message, t = entry.message, transit.id
    upstream, downstream = entry.source, leave.target
    into, out = entry.target_side, leave.source_side
    declared = [pair for pair in _PAIR_ORDER if supported_passage(provider, *pair)]
    declared += sorted((pair for pair in getattr(provider, "passages", ()) if pair not in declared),
                       key=lambda pair: (pair[0].value, pair[1].value))
    names = [f"{a.value} to {b.value}" for a, b in declared]
    supported = (", ".join(names[:-1]) + " and " + names[-1]) if len(names) > 1 else (names or ["no passages"])[0]
    reason = (f"e{message.key} enters '{t}' from the {into.value} because '{upstream}' is "
              f"{_WHERE[into]} it{_placed(diagram, entry)}, and leaves {out.value} toward "
              f"'{downstream}', which is {_WHERE[out]} it{_placed(diagram, leave)}. "
              f"{name} passes {supported}.")
    related = [Related(transit.span, f"transit '{t}' declared here")]
    for neighbour in dict.fromkeys((upstream, downstream)):
        related.append(Related(diagram.element(neighbour).span, f"'{neighbour}' sets a side here"))
    return Diagnostic(Code.ROUTE, reason, Stage.LAYOUT, span=message.span, related=tuple(related),
                      fix=_passage_fix(declared, t, upstream, downstream, into, out))


def _passage_fix(declared: list[tuple[Side, Side]], t: str, upstream: str, downstream: str,
                 into: Side, out: Side) -> str:
    """A rewrite using a declared turning passage: the neighbour that sits
    above or left of the transit now stays beside it in an across frame,
    the other goes under it."""
    first = (Side.NORTH, Side.WEST, Side.EAST, Side.SOUTH)
    beside_is_upstream = first.index(into) <= first.index(out)
    beside, under = (upstream, downstream) if beside_is_upstream else (downstream, upstream)
    for horizontal, words in ((Side.WEST, "right of"), (Side.EAST, "left of")):
        pair = (horizontal, Side.SOUTH) if beside_is_upstream else (Side.SOUTH, horizontal)
        if pair in declared:
            return (f"Put '{t}' in an across frame directly {words} '{beside}' and anchor "
                    f"'{under}' with \"{under} under {t}\".")
    return f"Arrange '{upstream}' and '{downstream}' so the message uses a supported passage, or use another transit."
