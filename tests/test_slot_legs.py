"""G10 · D13: each transit slot maps to the leg it serves, not the
message's first track leg."""

from __future__ import annotations

import unittest
from types import SimpleNamespace

from dsl_diagram._provider_api import Slot, SlotUse
from dsl_diagram._scene import Side
from dsl_diagram._topology import slot_leg


def leg(source, target, source_side, target_side, key=1):
    return SimpleNamespace(message=SimpleNamespace(key=key), source=source, target=target,
                           source_side=source_side, target_side=target_side)


class SlotLegTest(unittest.TestCase):
    """G10 · D13 same-track slot offset defect."""

    def setUp(self):
        self.entry = leg("a", "g", Side.EAST, Side.WEST)
        self.exit = leg("g", "b", Side.EAST, Side.WEST)
        self.legs = (self.entry, self.exit)

    def test_passthrough_exit_slot_gets_exit_leg(self):
        west = Slot("e1.west", 1, Side.WEST, SlotUse.ENTRY, 16, 40)
        east = Slot("e1.east", 1, Side.EAST, SlotUse.EXIT, 16, 40)
        self.assertIs(slot_leg(west, "g", self.legs), self.entry)
        self.assertIs(slot_leg(east, "g", self.legs), self.exit)

    def test_side_and_use_must_match(self):
        wrong_side = Slot("x", 1, Side.SOUTH, SlotUse.EXIT, 0, 9)
        wrong_use = Slot("y", 1, Side.WEST, SlotUse.EXIT, 0, 9)
        other_edge = Slot("z", 2, Side.WEST, SlotUse.ENTRY, 0, 9)
        for slot in (wrong_side, wrong_use, other_edge):
            self.assertIsNone(slot_leg(slot, "g", self.legs))

    def test_end_slot_at_endpoint(self):
        end = Slot("e1.end", 1, Side.EAST, SlotUse.END, 0, 9)
        self.assertIs(slot_leg(end, "a", self.legs), self.entry)


if __name__ == "__main__":
    unittest.main()
