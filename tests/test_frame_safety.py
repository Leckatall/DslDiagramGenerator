"""Stage 1: every successful scene respects frame boundaries (spec F).

The oracle samples routes pixel by pixel against frame rectangles and is
independent of production collision helpers. Synthetic metrics; no fonts."""

import itertools
import re
import unittest
from xml.etree import ElementTree as ET

import test_layout as base

from dsl_diagram import language, layout, svg
from dsl_diagram.model import Code, DiagramError, DrawText, Rect

SHARED = (base.EXAMPLES / "shared.diagram").read_text(encoding="utf-8")
REPRO = ('a = component "A"\nlayer "L" {\n    group "G" across {\n        n = component "N"\n'
         '        m = component "M"\n    }\n    b = component "B"\n}\na -> b "go"\n')
WRAPPED = 'layer "L" {\n    a = component "A"\n    b = component "B"\n}\na -> b "a long label here"\n'


def build(text, cfg=None, fonts=base.FONTS):
    cfg, reg = cfg or base.config(4000), base.registry()
    d = language.resolve(language.parse(text, "t.diagram"), cfg, reg)
    return d, layout.layout(d, cfg, fonts, reg)


def samples(points):
    for (x0, y0), (x1, y1) in itertools.pairwise(points):
        n = max(abs(x1 - x0), abs(y1 - y0), 1)
        yield from ((x0 + (x1 - x0) * i // n, y0 + (y1 - y0) * i // n) for i in range(n + 1))


def state(r, x, y):  # the 2 px frame stroke lies on the outer bound
    if x < r.left or x > r.right or y < r.top or y > r.bottom:
        return "out"
    return "in" if r.left + 2 < x < r.right - 2 and r.top + 2 < y < r.bottom - 2 else "edge"


def rect_state(r, q):
    if q.right < r.left or q.left > r.right or q.bottom < r.top or q.top > r.bottom:
        return "out"
    return "in" if Rect(r.left + 3, r.top + 3, r.width - 6, r.height - 6).contains(q) else "edge"


def check(test, d, scene):
    page = Rect(0, 0, scene.width, scene.height)
    parent = {e.id: e.parent for e in d.elements}
    for e in scene.edges:
        tip, c1, c2 = e.head
        foot = ((c1[0] + c2[0]) // 2, (c1[1] + c2[1]) // 2)
        test.assertEqual(tip, e.points[-1])
        test.assertEqual(abs(tip[0] - foot[0]) + abs(tip[1] - foot[1]), 10, f"e{e.key} head length")
        test.assertEqual(e.shaft, e.points[:-1] + (foot,), f"e{e.key} shaft must end at the head base")
        test.assertTrue(all(page.contains(Rect(x, y, 0, 0)) for x, y in [*e.points, *e.head]))
        (x0, y0), (x1, y1) = e.points[:2]
        lab = e.label_rect
        lo, hi = ((lab.left, lab.right), sorted((x0, x1))) if y0 == y1 else ((lab.top, lab.bottom), sorted((y0, y1)))
        test.assertTrue(hi[0] <= lo[0] < lo[1] <= hi[1], f"e{e.key} label projects onto its first segment")
    for f in scene.frames:
        r, t = f.rect, next(c for c in f.commands if isinstance(c, DrawText))
        title = Rect(t.x, r.top, t.width, 40)
        test.assertTrue(page.contains(r))
        for e in scene.edges:
            where = f"e{e.key} vs frame {f.key}"
            stops = [s for s in (e.source, e.via, e.target) if s]
            inside = [parent[s][:len(f.key)] == f.key for s in stops]
            runs = [(k, len(list(g))) for k, g in itertools.groupby(state(r, x, y) for x, y in samples(e.points))]
            sides = [k for k, _ in runs if k != "edge"]
            want = sum(a != b for a, b in itertools.pairwise(inside))
            test.assertEqual(sum(a != b for a, b in itertools.pairwise(sides)), want, where + ": crossings")
            test.assertEqual([n <= 3 for k, n in runs if k == "edge"], [True] * want, where + ": grazes border")
            test.assertFalse(any(title.contains(Rect(x, y, 0, 0)) for x, y in samples(e.points)), where + ": title")
            test.assertNotEqual(rect_state(r, e.label_rect), "edge", where + ": label on border")
            test.assertFalse(e.label_rect.overlaps(title), where + ": label on title")
            xs, ys = zip(*e.head)
            head = Rect(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))
            test.assertNotEqual(rect_state(r, head), "edge", where + ": head on border")
    doc = ET.fromstring(svg.render_svg(scene, base.config(), alt="a", instance="t"))
    for g in doc.iter("{http://www.w3.org/2000/svg}g"):
        e = scene.edge(int(g.get("data-edge")))
        shaft, = [s for s in g if "shaft" in s.get("class", "").split()]
        head, = [s for s in g if "head" in s.get("class", "").split()]
        test.assertEqual(shaft_shape(shaft), (list(e.shaft), list(e.radii or (0,) * (len(e.shaft) - 2))))
        test.assertEqual(_ints(head.get("points")), list(e.head))


def _ints(points: str) -> list[tuple[int, int]]:
    return [tuple(map(int, p.split(","))) for p in points.split()]


def _sign(v: int) -> int:
    return (v > 0) - (v < 0)


def shaft_shape(element) -> tuple[list[tuple[int, int]], list[int]]:
    """A drawn shaft's orthogonal vertices and per-turn radii: a polyline's
    points with square turns, or a path whose arcs are replaced by the corner
    they round. Of the two corners a quarter arc could round, the sweep flag
    (1 = clockwise on screen) picks one."""
    if element.tag.endswith("polyline"):
        points = _ints(element.get("points"))
        return points, [0] * (len(points) - 2)
    points, arcs = [], {}
    for command, args in re.findall(r"([MLA])([^MLA]*)", element.get("d")):
        n = list(map(int, args.split()))
        if command != "A":
            points.append((n[0], n[1]))
            continue
        r, sweep, end, start = n[0], n[4], (n[5], n[6]), points[-1]
        for corner in ((end[0], start[1]), (start[0], end[1])):
            ux, uy = _sign(corner[0] - start[0]), _sign(corner[1] - start[1])
            vx, vy = _sign(end[0] - corner[0]), _sign(end[1] - corner[1])
            if (ux * vy - uy * vx > 0) == bool(sweep):
                break
        arcs[corner] = r
        points += [corner, end]
    vertices = []
    for p in points:  # drop repeats and the arc ends lying along a segment
        if vertices and vertices[-1] == p:
            continue
        if len(vertices) >= 2 and (vertices[-2][0] == vertices[-1][0] == p[0]
                                   or vertices[-2][1] == vertices[-1][1] == p[1]):
            vertices[-1] = p
            continue
        vertices.append(p)
    return vertices, [arcs.get(v, 0) for v in vertices[1:-1]]


def safe_or_route(test, text, line, obstruction, cfg=None):
    try:
        d, scene = build(text, cfg)
    except DiagramError as err:
        diag = err.diagnostics[0]
        test.assertEqual((diag.code, diag.span.line), (Code.ROUTE, line))
        test.assertIn(obstruction, [r.span.line for r in diag.related])
    else:
        check(test, d, scene)


class FrameSafetyTests(unittest.TestCase):
    def test_unrelated_frame_crossing_is_rejected_or_avoided(self):
        for cap in (693, 4000):
            with self.subTest(cap=cap):
                safe_or_route(self, REPRO, 9, 3, base.config(cap))

    def test_label_never_straddles_its_frame(self):
        safe_or_route(self, WRAPPED, 5, 1)

    def test_legal_exits_and_entries_pass(self):
        enter = 'a = component "A"\nlayer "L" {\n    b = component "B"\n}\na -> b "go"\n'
        both = 'layer "P" {\n    a = component "A"\n}\nlayer "Q" {\n    b = component "B"\n}\na -> b "go"\n'
        for text in (enter, both, base.FLAT, base.PAIR, base.OPENING):
            with self.subTest(text=text[:20]):
                check(self, *build(text, base.config(4000, text is base.OPENING)))

    def test_plain_stack_uses_the_shared_arrow_and_checks(self):
        check(self, *build(SHARED))


if __name__ == "__main__":
    unittest.main()
