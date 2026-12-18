"""G06 · C3 stroke geometry: defaults reproduce the fixed 2 px profile and
every width 0..8 keeps ink, inset and heads consistent."""

from __future__ import annotations

import math
import unittest
from fractions import Fraction

from dsl_diagram import _geometry
from dsl_diagram._provider_api import Spacing
from dsl_diagram._scene import Rect
from dsl_diagram._strokes import (
    Head,
    Line,
    StrokeScope,
    arrow,
    bend_ink,
    contact,
    corner_clear,
    covers_shaft,
    edge_turn,
    effective_spacing,
    gap_min,
    head_inner,
    hollow_fits,
    ink,
    inradius,
    inset,
    label_box,
    label_offset,
    min_final,
    pitch,
    reach,
    segment_ink,
    turn_arc,
    turn_room,
)

PATHS = (
    ((0, 0), (40, 0)),
    ((10, 10), (10, 60), (80, 60)),
    ((100, 50), (20, 50), (20, 0)),
    ((5, 90), (5, 30), (70, 30), (70, 10)),
)


class DefaultsTest(unittest.TestCase):
    """G06 · C3 defaults equal today's constants."""

    def test_default_numbers(self):
        sp = Spacing()
        self.assertEqual(reach(sp.stroke), 1)
        self.assertEqual(contact(2, 2), _geometry.CLEAR)
        self.assertEqual(pitch(sp.horizontal_lane, 2, 10), sp.horizontal_lane)
        self.assertEqual(pitch(sp.vertical_lane, 2, 10), sp.vertical_lane)
        self.assertEqual(gap_min(10, 2), sp.gap)
        self.assertEqual(corner_clear(8, 2, 2, 10), sp.corner)
        self.assertEqual(label_offset(2), sp.lane_text)
        self.assertEqual(effective_spacing(), sp)
        self.assertEqual((Line().width, Head().length, Head().width), (2, 10, 10))

    def test_arrow_and_ink_match_legacy(self):
        for points in PATHS:
            with self.subTest(points=points):
                self.assertEqual(arrow(points), _geometry.arrow(points))
                self.assertEqual(ink(points), _geometry.ink(points))


class WidthTest(unittest.TestCase):
    """G06 · C3 widths 0..8 (odd included) bound their ink."""

    def test_reach_and_inset(self):
        self.assertEqual([reach(w) for w in range(9)], [0, 1, 1, 2, 2, 3, 3, 4, 4])
        self.assertEqual(inset(0), 0)
        self.assertEqual(inset(3), Fraction(3, 2))
        for w in range(9):
            self.assertGreaterEqual(reach(w), inset(w))
            self.assertLess(reach(w) - inset(w), 1)
        for bad in (-1, 1.5, True):
            with self.assertRaises(ValueError):
                reach(bad)

    def test_segment_ink_covers_exact_stroke(self):
        for w in range(1, 9):
            r = segment_ink((10, 20), (10, 50), w)
            self.assertLessEqual(r.left, 10 - w / 2)
            self.assertGreaterEqual(r.right, 10 + w / 2)
            self.assertEqual((r.top, r.bottom), (20 - reach(w), 50 + reach(w)))

    def test_ink_uses_line_width_and_head(self):
        head = Head(18, 18)
        rects = ink(((0, 0), (0, 100)), Line(5), head)
        self.assertEqual(rects[0], Rect(-3, -3, 6, 106))
        self.assertEqual(rects[1], Rect(-9, 82, 18, 18))

    def test_contact_label_and_pitch_grow(self):
        self.assertEqual(contact(0, 3), reach(3))
        self.assertEqual(contact(8, 1), 8)
        self.assertEqual(label_offset(6, 8), 11)
        self.assertEqual(pitch(16, 6, 10), 20)
        self.assertEqual(pitch(16, 2, 24), 26)
        self.assertEqual(gap_min(24, 2), 26)
        self.assertEqual(corner_clear(32, 2, 2, 10), 38)
        self.assertEqual(min_final(Head(24, 24), 3), 26)

    def test_label_box(self):
        class Block:
            width, height = 40, 20

        self.assertEqual(label_box(Block()), (40, 20))
        self.assertEqual(label_box(Block(), 3), (46, 26))

    def test_effective_spacing_applies_maxima(self):
        sp = effective_spacing(StrokeScope(outline=0, route_width=6, head_length=18, head_width=18, radius=32))
        self.assertEqual((sp.stroke, sp.head_length, sp.head_width), (0, 18, 18))
        self.assertEqual(sp.horizontal_lane, pitch(16, 6, 18))
        self.assertEqual(sp.vertical_lane, pitch(24, 6, 18))
        self.assertEqual(sp.gap, gap_min(18, 6))
        self.assertEqual(sp.corner, corner_clear(32, 0, 6, 18))
        self.assertEqual(sp.box_padding, Spacing().box_padding)

    def test_frame_padding_holds_a_head(self):
        sp = effective_spacing(StrokeScope(outline=1, route_width=4, head_length=18, head_width=18))
        self.assertEqual(sp.frame_padding, 18 + contact(1, 4))  # mixed-pair acceptance regression
        self.assertEqual(effective_spacing().frame_padding, Spacing().frame_padding)


class HeadTest(unittest.TestCase):
    """G06 · C3 heads: shaft cover, hollow ring and paint-only inner ring."""

    def test_inradius_of_square_head(self):
        for s in range(6, 25, 2):
            self.assertAlmostEqual(inradius(Head(s, s)), s / (1 + math.sqrt(5)))

    def test_hollow_and_cover_limits(self):
        self.assertTrue(hollow_fits(Head(10, 10), 2))
        self.assertFalse(hollow_fits(Head(10, 10), 3))
        self.assertTrue(hollow_fits(Head(24, 24), 6))
        self.assertFalse(hollow_fits(Head(16, 16), 4))  # D18b
        self.assertTrue(hollow_fits(Head(18, 18), 4))
        self.assertTrue(covers_shaft(Head(10, 10), 6))
        self.assertFalse(covers_shaft(Head(6, 6), 3))

    def test_head_inner_is_inset_by_width(self):
        _, tri = arrow(((0, 0), (100, 0)), Head(18, 18))
        inner = head_inner(tri, 4)
        self.assertIsNotNone(inner)
        rho = inradius(Head(18, 18))
        # Each inner side lies w inside the outer side: inner inradius = rho - w.
        (ax, ay), (bx, by), (cx, cy) = inner
        a, b, c = math.dist((bx, by), (cx, cy)), math.dist((ax, ay), (cx, cy)), math.dist((ax, ay), (bx, by))
        area = abs((bx - ax) * (cy - ay) - (cx - ax) * (by - ay)) / 2
        self.assertAlmostEqual(2 * area / (a + b + c), rho - 4, delta=0.02)
        xs = [x for x, _ in inner]
        self.assertTrue(all(82 < x < 100 for x in xs))
        for x, y in inner:
            self.assertEqual((x, y), (round(x, 2), round(y, 2)))

    def test_head_inner_rejects_thin_hole_and_is_deterministic(self):
        _, tri = arrow(((0, 0), (0, 50)))
        self.assertIsNone(head_inner(tri, 3))
        self.assertEqual(head_inner(tri, 2), head_inner(tri, 2))

    def test_hollow_never_moves_geometry(self):
        points = ((0, 0), (0, 60), (40, 60))
        self.assertEqual(arrow(points, Head(10, 10, True)), arrow(points, Head(10, 10)))
        self.assertEqual(ink(points, Line(), Head(10, 10, True)), ink(points))


# Each heading turning right (clockwise on screen, sweep 1) and left (sweep 0)
# at the corner (20, 20), approached from 20 px away and left for 20 px.
_HEADINGS = {"east": (1, 0), "south": (0, 1), "west": (-1, 0), "north": (0, -1)}
_TURNS = [(a, b, sweep) for a, b, sweep in (
    ("east", "south", 1), ("south", "west", 1), ("west", "north", 1), ("north", "east", 1),
    ("east", "north", 0), ("north", "west", 0), ("west", "south", 0), ("south", "east", 0))]


def _turn(a: str, b: str, corner=(20, 20), length=20):
    (ux, uy), (vx, vy) = _HEADINGS[a], _HEADINGS[b]
    cx, cy = corner
    return (cx - length * ux, cy - length * uy), corner, (cx + length * vx, cy + length * vy)


class TurnTest(unittest.TestCase):
    """Rounded turns: room per corner, arc ends, sweep and conservative ink."""

    def test_room_takes_whole_end_segments_and_halves_shared_ones(self):
        self.assertEqual(turn_room(((0, 0), (40, 0))), ())
        self.assertEqual(turn_room(((10, 10), (10, 60), (80, 60))), (50,))
        # A bypass U with an odd channel: each turn takes 33 // 2.
        self.assertEqual(turn_room(((0, 0), (30, 0), (30, 33), (12, 33))), (16, 16))
        self.assertEqual(turn_room(((0, 0), (20, 0), (20, 40), (60, 40), (60, 47))), (20, 20, 7))

    def test_arc_ends_and_sweep_for_all_eight_turns(self):
        for a, b, sweep in _TURNS:
            with self.subTest(turn=f"{a}->{b}"):
                prev, corner, nxt = _turn(a, b)
                (ux, uy), (vx, vy) = _HEADINGS[a], _HEADINGS[b]
                start, end, found = turn_arc(prev, corner, nxt, 6)
                self.assertEqual(start, (20 - 6 * ux, 20 - 6 * uy))
                self.assertEqual(end, (20 + 6 * vx, 20 + 6 * vy))
                self.assertEqual(found, sweep)

    def test_turn_arc_rejects_anything_but_a_right_angle(self):
        for points in (((0, 0), (10, 0), (20, 0)), ((0, 0), (10, 10), (20, 10)),
                       ((0, 0), (0, 0), (0, 10)), ((0, 0), (10, 0), (0, 0))):
            with self.subTest(points=points), self.assertRaises(ValueError):
                turn_arc(*points, 4)

    def test_bend_ink_exact_rectangles(self):
        prev, corner, nxt = _turn("east", "south")  # arc from (14, 20) to (20, 26)
        self.assertEqual(bend_ink(prev, corner, nxt, 6, 2), Rect(13, 19, 8, 8))
        self.assertEqual(bend_ink(prev, corner, nxt, 6, 3), Rect(12, 18, 10, 10))
        self.assertEqual(bend_ink(prev, corner, nxt, 0, 2), Rect(19, 19, 2, 2))
        prev, corner, nxt = _turn("north", "west")  # the same L reversed: the same box
        self.assertEqual(bend_ink(prev, corner, nxt, 6, 2), Rect(13, 19, 8, 8))
        prev, corner, nxt = _turn("west", "north")  # arc from (26, 20) to (20, 14)
        self.assertEqual(bend_ink(prev, corner, nxt, 6, 2), Rect(19, 13, 8, 8))

    def test_bend_ink_holds_the_drawn_arc_inside_the_segments_bounds(self):
        for a, b, _ in _TURNS:
            for r in (1, 6, 20):
                for w in (1, 2, 3, 8):
                    with self.subTest(turn=f"{a}->{b}", r=r, w=w):
                        prev, corner, nxt = _turn(a, b)
                        box = bend_ink(prev, corner, nxt, r, w)
                        (ux, uy), (vx, vy) = _HEADINGS[a], _HEADINGS[b]
                        cx, cy = corner[0] - r * ux + r * vx, corner[1] - r * uy + r * vy
                        for step in range(91):  # the quarter circle, and half the stroke beside it
                            t = math.radians(step)
                            # from the start (along -v from the centre) to the end (along +u)
                            px = cx - r * vx * math.cos(t) + r * ux * math.sin(t)
                            py = cy - r * vy * math.cos(t) + r * uy * math.sin(t)
                            for dx, dy in ((0, 0), (w / 2, 0), (-w / 2, 0), (0, w / 2), (0, -w / 2)):
                                self.assertTrue(box.left <= px + dx <= box.right
                                                and box.top <= py + dy <= box.bottom)
                        a_ink, b_ink = segment_ink(prev, corner, w), segment_ink(corner, nxt, w)
                        left, top = min(a_ink.left, b_ink.left), min(a_ink.top, b_ink.top)
                        right, bottom = max(a_ink.right, b_ink.right), max(a_ink.bottom, b_ink.bottom)
                        self.assertTrue(Rect(left, top, right - left, bottom - top).contains(box))

    def test_edge_turn_reads_the_style_or_the_default(self):
        class Style:
            turn_radius = 0

        self.assertEqual((edge_turn(None), edge_turn(Style())), (6, 0))


if __name__ == "__main__":
    unittest.main()
