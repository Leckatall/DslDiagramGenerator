"""Layout of across groups, nested frames, anchored rows and the elbow transit."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from dsl_diagram import language, layout, providers
from dsl_diagram.elbow import ElbowTransit
from dsl_diagram.model import (
    Code,
    DiagramError,
    FontMetrics,
    Fonts,
    Glyph,
    Palette,
    ProjectConfig,
)

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "docs" / "examples"
PALETTE = Palette("#ffffff", "#e5f4ef", "#143e32", "#294e6d")
KINDS = {
    "layer": "frame", "group": "frame", "component": "box", "port": "elbow.transit",
    "call": "solid", "notification": "dashed",
}
CODES = [*range(0x20, 0x7F), 0x2192]


def _face(name: str, bold: bool) -> FontMetrics:
    data = json.loads((EXAMPLES / "metrics.json").read_text(encoding="utf-8"))[name]
    glyphs = {c: Glyph(a, 0, a) for c, a in zip(CODES, data["advances"])}
    return FontMetrics(Path(name), "Arial", bold, "", data["em"], 0, 0, 0, 0, glyphs)


FONTS = Fonts(_face("arial", False), _face("arialbd", True))


def config(width: int = 693, numbered: bool = False) -> ProjectConfig:
    return ProjectConfig(
        path=EXAMPLES / "chess.toml", width=width, numbered=numbered, font="Arial",
        regular=Path("arial.ttf"), bold=Path("arialbd.ttf"), title_px=16, label_px=15,
        wrap_px=112, kinds=KINDS, light=PALETTE, dark=PALETTE,
    )


def registry():
    return {**providers.builtin_providers(), "elbow.transit": ElbowTransit()}


def render(text: str, cfg: ProjectConfig | None = None, source: str = "t.diagram"):
    cfg = cfg or config()
    reg = registry()
    diagram = language.resolve(language.parse(text, source), cfg, reg)
    return layout.layout(diagram, cfg, FONTS, reg)


def code_of(test: unittest.TestCase, text: str, cfg=None) -> DiagramError:
    with test.assertRaises(DiagramError) as caught:
        render(text, cfg)
    return caught.exception


OPENING = (EXAMPLES / "opening.diagram").read_text(encoding="utf-8")

FLAT = """group "Exchange" across {
    a = component "A"
    b = component "B"
}
a -> b "2: request"
b -> a "5: result"
"""

PAIR = """group "Exchange" across {
    a = component "A"
    group "Receiver" {
        b = component "B"
    }
}
a -> b "2: request"
b -> a "5: result"
"""


class ExchangeTests(unittest.TestCase):
    def test_flat_tracks_and_size(self):
        scene = render(FLAT)
        a, b = scene.node("a").rect, scene.node("b").rect
        e1, e2 = scene.edge(1), scene.edge(2)
        self.assertEqual((e1.points[0], e1.points[-1]), ((a.right, 84), (b.left, 84)))
        self.assertEqual((e2.points[0], e2.points[-1]), ((b.left, 128), (a.right, 128)))
        self.assertEqual(e1.label_rect.left, a.right + 8)
        self.assertEqual(e1.label_rect.bottom, 84 - 8)
        self.assertEqual((a.top, a.bottom), (b.top, b.bottom))
        self.assertEqual(a.bottom, 144)
        self.assertEqual((scene.width, scene.height), (307, 160))

    def test_nested_frame_aligns_single_neighbour(self):
        scene = render(PAIR)
        a, b = scene.node("a").rect, scene.node("b").rect
        self.assertEqual(a.top, b.top)
        self.assertEqual([e.points[0][1] for e in scene.edges], [124, 168])
        self.assertEqual((scene.width, scene.height), (339, 216))
        receiver = scene.frame((0, 1)).rect
        self.assertTrue(receiver.left < b.left and receiver.right > b.right)

    def test_heads_point_at_destinations(self):
        scene = render(FLAT)
        tip, c1, c2 = scene.edge(2).head
        self.assertEqual(tip, scene.edge(2).points[-1])
        self.assertEqual({c1[0], c2[0]}, {tip[0] + 10})
        self.assertEqual(scene.edge(2).shaft[-1], (tip[0] + 10, tip[1]))
        self.assertEqual(scene.edge(2).dash, ())

    def test_nonadjacent_skip_is_rejected(self):
        text = 'group "G" across {\n a = component "A"\n b = component "B"\n c = component "C"\n}\na -> c "skip"\n'
        error = code_of(self, text)
        self.assertEqual(error.diagnostics[0].code, Code.ROUTE)
        self.assertEqual(error.diagnostics[0].span.line, 6)


class OpeningTests(unittest.TestCase):
    def test_fits_692_exactly(self):
        scene = render(OPENING, config(692, True))
        self.assertEqual(scene.width, 692)

    def test_691_reports_width(self):
        error = code_of(self, OPENING, config(691, True))
        d = error.diagnostics[0]
        self.assertEqual((d.code, d.span.line, d.span.column), (Code.WIDTH, 1, 1))
        self.assertIn("692", d.message)

    def test_lower_frames_centre_on_anchors(self):
        scene = render(OPENING, config(693, True))
        centre = lambda r: r.left + r.width // 2
        self.assertEqual(centre(scene.frame((1,)).rect), centre(scene.node("explore").rect))
        self.assertEqual(centre(scene.frame((2,)).rect), centre(scene.node("port").rect))
        self.assertEqual(scene.frame((1,)).rect.top, scene.frame((2,)).rect.top)

    def test_transit_routes(self):
        scene = render(OPENING, config(693, True))
        port, adapter, results = (scene.node(k).rect for k in ("port", "adapter", "results"))
        e3, e4 = scene.edge(3), scene.edge(4)
        y3 = e3.points[0][1]
        self.assertEqual(e3.points, ((results.right, y3), (port.right - 16, y3), (port.right - 16, adapter.top)))
        y4 = e4.points[-1][1]
        self.assertEqual(e4.points, ((port.right - 40, adapter.top), (port.right - 40, y4), (results.right, y4)))
        self.assertGreater(y4, y3)
        self.assertTrue(port.contains(e3.label_rect))
        self.assertEqual(e4.label_rect.right, port.right - 48)
        self.assertLessEqual(e4.label_rect.bottom, scene.frame((2,)).rect.top)

    def test_left_gap_order(self):
        scene = render(OPENING, config(693, True))
        explore = scene.node("explore").rect
        ys = [scene.edge(k).points[-1 if k != 2 else 0][1] for k in (1, 2, 5)]
        self.assertEqual(ys, sorted(ys))
        for k in (1, 2, 5):
            self.assertEqual(scene.edge(k).label_rect.left, explore.right + 8)

    def test_vertical_lane_clears_frame_title(self):
        scene = render(OPENING, config(693, True))
        presentation = scene.frame((1,)).rect
        x = scene.edge(6).points[0][0]
        title = next(c for c in scene.frame((1,)).commands if hasattr(c, "text"))
        self.assertGreater(x, title.x + title.width)
        self.assertLess(x, presentation.right)

    def test_competing_anchor_is_rejected(self):
        text = OPENING.replace("adapter under port", "adapter under explore")
        d = code_of(self, text).diagnostics[0]
        self.assertEqual((d.code, d.span.line), (Code.PLACEMENT, 17))
        self.assertEqual(d.related[0].span.line, 16)

    def test_rename_preserves_geometry(self):
        import re

        renamed = re.sub(r"\b(explore|session|results|port|vm|table|adapter)\b(?!\")", r"x_\1", OPENING)
        renamed = renamed.replace('x_port "', 'port "')
        a, b = render(OPENING, config(693, True)), render(renamed, config(693, True))
        self.assertEqual([e.points for e in a.edges], [e.points for e in b.edges])
        self.assertEqual([n.rect for n in a.nodes], [n.rect for n in b.nodes])

    def test_repeatable(self):
        self.assertEqual(render(OPENING, config(693, True)), render(OPENING, config(693, True)))


class _Faulty(ElbowTransit):
    def __init__(self, mode: str):
        self.mode = mode

    def route(self, request):
        from dsl_diagram.model import Passage, PassageCandidate

        if self.mode == "raise":
            raise RuntimeError("boom")
        if self.mode == "outside":
            return (Passage(3, (PassageCandidate(((0, 0), (9999, 0))),)),)
        if self.mode in ("detached", "divider", "reverse", "pocket"):
            request_path, reply = super().route(request)
            original, = request_path.candidates
            entry, (x, y), end = original.points
            points = {
                "detached": ((1, y), (x, y), end),
                "divider": (entry, (8, y), (8, 5), (x, 5), end),
                "reverse": (entry, (12, y), (6, y), (x, y), end),
                "pocket": original.points,
            }[self.mode]
            label = original.label.translate(1, 0) if self.mode == "pocket" else original.label
            return Passage(3, (PassageCandidate(points, label),)), reply
        return (Passage(3, ()), Passage(4, ()))


class ProviderFailureTests(unittest.TestCase):
    def failure(self, mode: str):
        cfg = config(693, True)
        reg = {**registry(), "elbow.transit": _Faulty(mode)}
        diagram = language.resolve(language.parse(OPENING, "opening.diagram"), cfg, reg)
        with self.assertRaises(DiagramError) as caught:
            layout.layout(diagram, cfg, FONTS, reg)
        d = caught.exception.diagnostics[0]
        self.assertEqual((d.code, str(d.span)), (Code.PLUGIN, "opening.diagram:21:1"))
        self.assertIn("elbow.transit", d.message)
        self.assertIn("route", d.message)
        self.assertEqual(d.related[-1].span.line, 7)
        return caught.exception

    def test_exception_keeps_cause(self):
        self.assertIsInstance(self.failure("raise").__cause__, RuntimeError)

    def test_out_of_bounds_path(self):
        self.failure("outside")

    def test_empty_candidates(self):
        self.failure("empty")

    def test_in_bounds_passage_must_respect_allocated_geometry(self):
        for mode in ("detached", "divider", "reverse", "pocket"):
            with self.subTest(mode=mode):
                self.failure(mode)


class RowTests(unittest.TestCase):
    def test_second_anchor_rejected(self):
        text = 'a = component "A"\nb = component "B"\nc = component "C"\nc under a\nc under b\n'
        d = code_of(self, text).diagnostics[0]
        self.assertEqual((d.code, d.span.line), (Code.PLACEMENT, 5))

    def test_unused_transit_is_not_routed(self):
        for text in ('p = port "unused"\n',
                     'group "G" across {\n a = component "A"\n p = port "unused"\n}\n'):
            with self.subTest(text=text):
                scene = render(text)
                self.assertEqual(scene.edges, ())
                self.assertGreater(scene.node("p").rect.width, 0)

    def test_anchored_leaf_row(self):
        text = ('group "G" across {\n a = component "A"\n b = component "Bbbbbbbbbbbbbbbbbbbbbb"\n}\n'
                'c = component "C"\nc under b\nb -> c "down"\n')
        scene = render(text)
        b, c = scene.node("b").rect, scene.node("c").rect
        self.assertEqual(b.left + b.width // 2, c.left + c.width // 2)
        e = scene.edge(1)
        self.assertEqual((e.points[0][1], e.points[-1][1]), (b.bottom, c.top))
        self.assertEqual(c.top - scene.frame((0,)).rect.bottom, 32 + e.label_rect.height)


if __name__ == "__main__":
    unittest.main()
