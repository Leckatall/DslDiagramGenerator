"""Rounded turns: each corner takes the largest radius up to ``turn_radius``
that fits its segments and keeps its bend clear of everything a route must
avoid. Rounding never moves geometry, never changes the page size and never
makes a valid diagram fail."""

from __future__ import annotations

import contextlib
import itertools
import re
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

from dsl_diagram import DiagramError, render
from dsl_diagram import _strokes as strokes
from dsl_diagram import _style_resolution
from dsl_diagram._geometry import fit_turns, grow
from dsl_diagram.model import DrawText, Rect, Role

ROOT = Path(__file__).resolve().parent.parent
ROUTING = ROOT / "docs" / "site" / "routing"
CORPUS_DIRS = (ROOT / "docs" / "site", ROOT / "tests" / "fixtures")


@contextlib.contextmanager
def turn_default(radius: int):
    """Render with a different fallback ``turn_radius`` (no project sets one)."""
    with mock.patch.object(_style_resolution, "DEFAULT_TURN_RADIUS", radius), \
            mock.patch.object(strokes, "DEFAULT_TURN_RADIUS", radius):
        yield


def _render(path: Path, config: Path, **kwargs):
    return render(path.read_text(encoding="utf-8"), source=str(path), config=config,
                  providers=["elbow"], alt="Turns", **kwargs)


def corpus():
    """(diagram, config) for every .diagram under the docs and fixtures that
    renders with the project beside it."""
    found = []
    for folder in CORPUS_DIRS:
        for path in sorted(folder.rglob("*.diagram")):
            configs = [path.with_name("diagram.toml"), *sorted(path.parent.glob("*.toml"))]
            for config in dict.fromkeys(c for c in configs if c.exists()):
                try:
                    _render(path, config)
                except DiagramError:
                    continue
                found.append((path, config))
                break
    return found


def bends(edge):
    """(prev, corner, next, radius) for every rounded corner of ``edge``."""
    shaft = edge.shaft
    return [(shaft[i - 1], shaft[i], shaft[i + 1], r) for i, r in enumerate(edge.radii, 1) if r]


def straight(edge) -> list[Rect]:
    xs, ys = zip(*edge.head)
    head = Rect(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))
    return [strokes.segment_ink(p, q, edge.width) for p, q in itertools.pairwise(edge.shaft)] + [head]


class FitTurnsTest(unittest.TestCase):
    """``fit_turns`` on hand-placed shafts and obstacles."""

    L = ((0, 0), (40, 0), (40, 40))  # east, then south at (40, 0)

    def test_no_obstacles_takes_the_radius_or_the_room(self):
        self.assertEqual(fit_turns(self.L, 6, 2), (6,))
        self.assertEqual(fit_turns(self.L, 50, 2), (40,))
        self.assertEqual(fit_turns(self.L, 0, 2), (0,))
        self.assertEqual(fit_turns(((0, 0), (40, 0)), 6, 2), ())

    def test_an_obstacle_inside_the_bend_shrinks_that_corner_only(self):
        u = ((0, 0), (40, 0), (40, 40), (80, 40))
        # x 30..34, y 5..9: inside the first bend from r = 6, clear at r = 5
        self.assertEqual(fit_turns(u, 6, 2, [Rect(30, 5, 4, 4)]), (5, 6))

    def test_an_obstacle_hugging_the_corner_leaves_it_square(self):
        # touches neither segment's ink, but every arc of r >= 1 would cross it
        self.assertEqual(fit_turns(self.L, 6, 2, [Rect(38, 1, 1, 1)]), (0,))

    def test_a_frame_border_near_the_turn_shrinks_it(self):
        frame = Rect(0, 10, 100, 100)  # the vertical segment crosses its top at y 10
        self.assertEqual(fit_turns(self.L, 6, 2, frames=[(frame, 1)]), (6,))
        self.assertEqual(fit_turns(self.L, 9, 2, frames=[(frame, 1)]), (8,))
        self.assertEqual(fit_turns(self.L, 9, 2, frames=[(Rect(-50, -50, 200, 200), 1)]), (9,))

    def test_own_non_adjacent_segment_and_earlier_bends_block(self):
        # The last turn (west to north at (10, 20)) rounds up and right
        # towards the first segment at y 8, which starts at x 14.
        spiral = ((14, 8), (40, 8), (40, 20), (10, 20), (10, 0))
        self.assertEqual(strokes.turn_room(spiral), (6, 6, 15))
        self.assertEqual(fit_turns(spiral, 15, 2), (6, 6, 10))
        settled = strokes.bend_ink((0, 0), (40, 0), (40, 40), 6, 2)  # another route's bend
        self.assertEqual(fit_turns(((20, 3), (35, 3), (35, 30)), 6, 2, [settled]), (0,))


class CorpusTest(unittest.TestCase):
    """Every renderable example: rounding changes only ``radii``."""

    @classmethod
    def setUpClass(cls):
        cls.cases = []
        for path, config in corpus():
            with turn_default(0):
                square = _render(path, config)
            cls.cases.append((path, config, _render(path, config), square))

    def test_corpus_has_turns(self):
        turns = sum(len(e.radii) for _, _, result, _ in self.cases for e in result.geometry.edges)
        self.assertGreaterEqual(len(self.cases), 30)
        self.assertGreaterEqual(turns, 15)

    def test_only_radii_differ_from_square_corners(self):
        for path, _, result, square in self.cases:
            with self.subTest(path.relative_to(ROOT).as_posix()):
                rounded, flat = result.geometry, square.geometry
                self.assertEqual((rounded.width, rounded.height), (flat.width, flat.height))
                self.assertEqual((rounded.frames, rounded.nodes), (flat.frames, flat.nodes))
                self.assertEqual([replace(e, radii=()) for e in rounded.edges],
                                 [replace(e, radii=()) for e in flat.edges])
                for edge in flat.edges:
                    self.assertEqual(edge.radii, (0,) * (len(edge.shaft) - 2))
                for edge in rounded.edges:
                    room = strokes.turn_room(edge.shaft)
                    self.assertEqual(len(edge.radii), len(room))
                    self.assertTrue(all(0 <= r <= min(6, k) for r, k in zip(edge.radii, room)),
                                    (edge.key, edge.radii, room))

    def test_default_turns_round_where_there_is_room(self):
        rounded = [r for _, _, result, _ in self.cases for e in result.geometry.edges for r in e.radii]
        self.assertGreater(rounded.count(6), len(rounded) // 2, rounded)

    def test_bends_clear_everything_a_route_avoids(self):
        for path, _, result, _ in self.cases:
            scene = result.geometry
            with self.subTest(path.relative_to(ROOT).as_posix()):
                self._check_bends(scene)

    def _check_bends(self, scene):
        boxes = {e.key: [strokes.bend_ink(p, c, n, r, e.width) for p, c, n, r in bends(e)]
                 for e in scene.edges}
        titles = []
        for frame in scene.frames:
            heading = next(c for c in frame.commands if isinstance(c, DrawText))
            titles.append(Rect(heading.x, frame.rect.top, heading.width, 40))
        for edge in scene.edges:
            others = [o for o in scene.edges if o.key != edge.key]
            for n, box in enumerate(boxes[edge.key]):
                where = f"e{edge.key} bend {n}"
                for node in scene.nodes:
                    if node.id != edge.via:
                        self.assertFalse(box.overlaps(node.rect), f"{where} touches {node.id}")
                for other in scene.edges:
                    self.assertFalse(box.overlaps(other.label_rect), f"{where} touches e{other.key} label")
                for other in others:
                    for ink in straight(other) + boxes[other.key]:
                        self.assertFalse(box.overlaps(ink), f"{where} touches e{other.key}")
                for frame, title in zip(scene.frames, titles):
                    look = scene.looks[frame.look] if scene.looks else None
                    clear = strokes.contact(strokes.outline(look), edge.width)
                    straddles = (grow(frame.rect, clear).overlaps(box)
                                 and not grow(frame.rect, -clear).contains(box))
                    self.assertFalse(straddles, f"{where} touches the border of frame {frame.key}")
                    self.assertFalse(box.overlaps(title), f"{where} touches the title of frame {frame.key}")

    def test_a_large_radius_still_renders_everything(self):
        with turn_default(32):
            for path, config, _, square in self.cases:
                with self.subTest(path.relative_to(ROOT).as_posix()):
                    large = _render(path, config).geometry
                    self.assertEqual([replace(e, radii=()) for e in large.edges],
                                     [replace(e, radii=()) for e in square.geometry.edges])
                    for edge in large.edges:
                        room = strokes.turn_room(edge.shaft)
                        self.assertTrue(all(r <= k for r, k in zip(edge.radii, room)))
                    self._check_bends(large)

    def test_geometry_key_sees_radii_but_not_mode(self):
        path = ROUTING / "via.diagram"
        config = ROUTING / "diagram.toml"
        rounded = _render(path, config)
        with turn_default(0):
            square = _render(path, config)
        self.assertNotEqual(rounded.geometry.geometry_key(), square.geometry.geometry_key())
        dark = _render(path, config, mode="dark")
        self.assertEqual(dark.geometry.geometry_key(), rounded.geometry.geometry_key())


class ProjectSettingTest(unittest.TestCase):
    """``turn_radius`` in the project file reaches the scene."""

    def project(self, extra: str) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        text = (ROUTING / "diagram.toml").read_text(encoding="utf-8")
        text = re.sub(r'"(\.\./[^"]+)"',
                      lambda m: '"' + (ROUTING / m.group(1)).resolve().as_posix() + '"', text)
        text = text.replace("[role_styles.message]\n", "[role_styles.message]\n" + extra, 1)
        path = Path(tmp.name) / "diagram.toml"
        path.write_text(text, encoding="utf-8")
        return path

    def radii(self, name: str, extra: str = ""):
        result = _render(ROUTING / name, self.project(extra))
        return {e.key: e.radii for e in result.geometry.edges}

    def test_via_and_bypass_round_by_default(self):
        self.assertEqual(self.radii("via.diagram"), {1: (6,)})
        self.assertEqual(self.radii("bypass.diagram"), {1: (6, 6)})

    def test_zero_squares_and_a_value_is_used(self):
        self.assertEqual(self.radii("via.diagram", "turn_radius = 0\n"), {1: (0,)})
        self.assertEqual(self.radii("bypass.diagram", "turn_radius = 0\n"), {1: (0, 0)})
        self.assertEqual(self.radii("bypass.diagram", "turn_radius = 20\n"), {1: (20, 20)})

    def test_svg_draws_arcs_only_when_rounded(self):
        rounded = _render(ROUTING / "bypass.diagram", self.project("")).svg
        square = _render(ROUTING / "bypass.diagram", self.project("turn_radius = 0\n")).svg
        self.assertRegex(rounded, r'<path class="shaft[^"]*" d="M[^"]*A6 6 0 0 [01] [^"]*A6 6 0 0 ')
        self.assertNotIn("<polyline", rounded)
        self.assertIn('<polyline class="shaft', square)
        self.assertNotIn('<path class="shaft', square)

    def test_room_caps_a_large_radius(self):
        result = _render(ROUTING / "bypass.diagram", self.project("turn_radius = 32\n"))
        edge = result.geometry.edge(1)
        self.assertEqual(edge.radii, tuple(min(32, k) for k in strokes.turn_room(edge.shaft)))


class RoleTest(unittest.TestCase):
    def test_transits_are_the_only_leaves_a_bend_may_enter(self):
        result = _render(ROUTING / "via.diagram", ROUTING / "diagram.toml")
        edge = result.geometry.edge(1)
        dock = result.geometry.node("dock")
        self.assertIs(dock.role, Role.TRANSIT)
        (prev, corner, after, r), = bends(edge)
        self.assertTrue(dock.rect.contains(strokes.bend_ink(prev, corner, after, r, edge.width)))


if __name__ == "__main__":
    unittest.main()
