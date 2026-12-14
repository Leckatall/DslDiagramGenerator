"""The layout stages, run one by one: each takes earlier results as
arguments, leaves them unchanged, and hands later stages coordinates they
agree on. Text measurement is stubbed, so no fonts are needed."""

import unittest
from pathlib import Path
from unittest import mock

from dsl_diagram import (
    _horizontal,
    _measurement,
    _routing,
    _topology,
    _vertical,
    language,
    metrics,
    providers,
)
from dsl_diagram.model import Palette, ProjectConfig, Side, TextBlock

PALETTE = Palette("#ffffff", "#e5f4ef", "#143e32", "#294e6d")
CONFIG = ProjectConfig(
    path=Path("t.toml"), width=2000, numbered=False, font="Test", regular=Path("r.ttf"), bold=Path("b.ttf"),
    title_px=16, label_px=15, wrap_px=112,
    kinds={"component": "box", "group": "frame", "call": "solid"}, light=PALETTE, dark=PALETTE,
)
LANE, BYPASS = _topology.LegKind.LANE, _topology.LegKind.BYPASS

# two lanes between a and b, a bypass from a to c, and a frame around them
SOURCE = ('group "Stack" {\n    a = component "A"\n    b = component "B"\n    c = component "C"\n}\n'
          'a -> b "down"\nb -> a "up"\na -> c "around"\n')


def block(value, bold):
    width = 10 * len(value)
    return TextBlock((value,), (width,), width, 20, 20, 16 if bold else 15, bold)


def placed_horizontally():
    """The diagram, the registry and every stage result through horizontal
    placement, before any later stage has run."""
    registry = providers.builtin_providers()
    with mock.patch.object(metrics, "measure_title", lambda t, c, f: block(t.display, True)), \
         mock.patch.object(metrics, "measure_label", lambda m, c, f: block(m.label.display, False)):
        d = language.resolve(language.parse(SOURCE, "t.diagram"), CONFIG, registry)
        topology = _topology.plan_topology(d)
        measured = _measurement.measure_items(d, topology, CONFIG, None, registry)
    labels = _measurement.plan_labels(topology, measured)
    placed = _horizontal.place_horizontally(d, topology, measured, labels)
    return d, registry, topology, measured, labels, placed


def later_stages(d, registry, topology, measured, labels, placed):
    vertical = _vertical.place_vertically(d, topology, measured, labels)
    lanes = _horizontal.place_lanes(d, topology, measured, labels, placed)
    rects = _routing.item_rects(d, placed, vertical)
    routes = _routing.route_messages(d, topology, measured, labels, rects, vertical, lanes, registry)
    return vertical, lanes, rects, routes


def stages():
    """Every stage result, in order."""
    d, registry, topology, measured, labels, placed = placed_horizontally()
    return (d, topology, measured, labels, placed,
            *later_stages(d, registry, topology, measured, labels, placed))


class StageTests(unittest.TestCase):
    def test_later_stages_leave_earlier_results_unchanged(self):
        earlier = placed_horizontally()
        before = repr(earlier)
        later_stages(*earlier)
        self.assertEqual(repr(earlier), before)

    def test_routes_follow_the_final_lanes_and_channel(self):
        _, topology, _, _, _, _, lanes, rects, routes = stages()
        down, up, around = topology.legs
        self.assertEqual((down.kind, up.kind, around.kind), (LANE, LANE, BYPASS))
        a, b = rects["a"], rects["b"]
        self.assertEqual(routes[0].points, ((lanes.lane_x[down], a.bottom), (lanes.lane_x[down], b.top)))
        self.assertEqual(routes[1].points, ((lanes.lane_x[up], b.top), (lanes.lane_x[up], a.bottom)))
        self.assertEqual([x for x, _ in routes[2].points[1:3]], [lanes.channel_x[around]] * 2)

    def test_paired_lanes_label_outward(self):
        _, topology, _, _, _, _, lanes, _, routes = stages()
        down, up, _ = topology.legs
        self.assertEqual((lanes.lane_label_sides[down], lanes.lane_label_sides[up]), (Side.WEST, Side.EAST))
        self.assertEqual(routes[0].label.right, lanes.lane_x[down] - 8)
        self.assertEqual(routes[1].label.left, lanes.lane_x[up] + 8)

    def test_provisional_lanes_reserve_the_frame_width(self):
        _, topology, _, _, placed, _, lanes, rects, routes = stages()
        around = topology.legs[2]
        frame = rects[(0,)]
        self.assertGreater(lanes.channel_x[around], max(rects[k].right for k in "abc"))
        self.assertLess(lanes.channel_x[around], frame.right)
        self.assertGreater(routes[0].label.left, frame.left)
        self.assertIn("bypass", [r.message for r in placed.width_causes[(0,)]])


if __name__ == "__main__":
    unittest.main()
