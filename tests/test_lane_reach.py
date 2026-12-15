"""G07 · an anchored endpoint below a transit lane widens to meet it."""

from __future__ import annotations

import unittest

from test_layout import config, render

from dsl_diagram import DiagramError

FULFILMENT = """layer "Warehouse" across {
    station = component "Packing station"
    gate = port "Dispatch"
}
layer "Road" {
    courier = component "Courier"
}
courier under gate
station -> courier "Collect parcel" via gate
courier -> station "Collected" notification via gate
"""


class LaneReachTest(unittest.TestCase):
    """G07 · endpoint widening for transit lanes (consumer self-test)."""

    def test_courier_widens_to_reach_the_gate_lane(self):
        scene = render(FULFILMENT, config(693, False))
        courier = scene.node("courier").rect
        for edge in scene.edges:
            lane_x = next(x for (x, y), (x2, y2) in zip(edge.points, edge.points[1:]) if x == x2)
            self.assertLessEqual(courier.left + 16, lane_x)
            self.assertLessEqual(lane_x, courier.right - 16)
        gate = scene.node("gate").rect
        self.assertEqual(courier.left + courier.right, gate.left + gate.right)

    def test_lane_over_frame_title_names_the_title(self):
        with self.assertRaises(DiagramError) as caught:
            render(FULFILMENT.replace('"Road"', '"Transport"'), config(693, False))
        d = caught.exception.diagnostics[0]
        self.assertIn("crosses a frame title", d.message)
        self.assertNotIn("Anchor", d.fix)


if __name__ == "__main__":
    unittest.main()
