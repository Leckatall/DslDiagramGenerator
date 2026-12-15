"""G02 C5 in the writer: modes, looks, hollow heads, backings, widths."""

from __future__ import annotations

import unittest
import xml.etree.ElementTree as ET
from dataclasses import replace
from pathlib import Path

from dsl_diagram._strokes import head_inner
from dsl_diagram._style import CanvasStyle, ColourMode
from dsl_diagram.model import DrawRect, Rect
from dsl_diagram.svg import SchemeHook, render_svg, with_faces
from tests.test_svg import ALT, build_scene, config, parse
from tests.test_svg_style import WHITE, edge, shape

ROOT = Path(__file__).resolve().parents[1]


def themed_scene():
    scene = build_scene()
    nodes = tuple(replace(n, look=0) for n in scene.nodes)
    edges = tuple(replace(e, look=1) for e in scene.edges)
    return replace(scene, nodes=nodes, edges=edges, looks=(shape(), edge()),
                   canvas=CanvasStyle(WHITE, WHITE))


def render(scene=None, **kwargs) -> str:
    return render_svg(scene or themed_scene(), config(), alt=ALT, instance="m", **kwargs)


def body(svg: str) -> list[bytes]:
    return [ET.tostring(e) for e in parse(svg) if e.tag not in ("style", "title")]


class ModeTest(unittest.TestCase):
    def test_modes_differ_only_in_style_and_data_mode(self):
        outputs = {mode: render(mode=mode) for mode in ColourMode}
        self.assertEqual(len({tuple(body(svg)) for svg in outputs.values()}), 1)
        for mode, svg in outputs.items():
            self.assertEqual(parse(svg).get("data-mode"), mode.value)

    def test_project_mode_is_the_default(self):
        svg = render_svg(themed_scene(), config(mode=ColourMode.DARK), alt=ALT, instance="m")
        self.assertEqual(parse(svg).get("data-mode"), "dark")

    def test_invalid_hook_is_rejected(self):
        with self.assertRaises(ValueError):
            render(hook=SchemeHook("bad attr"))

    def test_elements_carry_their_look_slot(self):
        root = parse(render())
        self.assertIn("k0", root.find("rect[@class]").get("class").split())
        self.assertIn("k1", root.find("g").get("class").split())


class EdgePaintTest(unittest.TestCase):
    def edge_scene(self, **changes):
        scene = themed_scene()
        return replace(scene, edges=(replace(scene.edges[0], **changes),))

    def test_hollow_head_is_one_even_odd_ring_with_the_filled_outline(self):
        filled = parse(render()).find("g/polygon")
        tri = themed_scene().edges[0].head
        root = parse(render(self.edge_scene(head_inner=head_inner(tri, 2))))
        ring = root.find("g/path")
        self.assertIsNone(root.find("g/polygon"))
        self.assertIn("hollow", ring.get("class").split())
        outer = ring.get("d").split("Z")[0]
        self.assertEqual(outer, "M" + "L".join(p.replace(",", " ")
                                               for p in filled.get("points").split()))

    def test_backing_rect_equals_label_rect_and_precedes_text(self):
        root = parse(render(self.edge_scene(backing=True)))
        group = list(root.find("g"))
        self.assertEqual([e.tag for e in group], ["polyline", "polygon", "rect", "text"])
        r = themed_scene().edges[0].label_rect
        self.assertEqual(tuple(int(group[2].get(k)) for k in ("x", "y", "width", "height")),
                         (r.x, r.y, r.width, r.height))

    def test_shaft_width_class(self):
        root = parse(render(self.edge_scene(width=3)))
        self.assertIn("w3", root.find("g/polyline").get("class").split())
        self.assertIn(".w3{stroke-width:3px}", root.find("style").text)


class WidthTest(unittest.TestCase):
    def test_odd_width_insets_by_half_and_paints_the_outer_bound(self):
        scene = themed_scene()
        node = scene.nodes[0]
        rect = Rect(10, 20, 50, 30)
        scene = replace(scene, nodes=(replace(node, commands=(DrawRect(rect, width=3),)),))
        drawn = parse(render(scene)).find("rect[@class]")
        x, y, w, h = (float(drawn.get(k)) for k in ("x", "y", "width", "height"))
        self.assertEqual((x, y, w, h), (11.5, 21.5, 47.0, 27.0))
        self.assertEqual((x - 1.5, y - 1.5, x + w + 1.5, y + h + 1.5), (10, 20, 60, 50))

    def test_no_stroke_constant_remains(self):
        self.assertNotIn("STROKE", (ROOT / "dsl_diagram" / "svg.py").read_text(encoding="utf-8"))


class DescriptionTest(unittest.TestCase):
    def test_desc_lists_relationships_literally_and_is_referenced(self):
        root = parse(render())
        desc = root.find("desc")
        self.assertEqual(root.get("aria-describedby"), desc.get("id"))
        self.assertEqual(desc.text, '1. Compile to CLI & SDK: emit "a<b".')

    def test_titles_come_from_title_text_and_numbering_is_not_repeated(self):
        from dsl_diagram.model import DrawText
        from dsl_diagram.svg import describe

        scene = themed_scene()
        edge = replace(scene.edges[0], label=(DrawText(8, 91, "1. Sends", 88, 16),))
        self.assertEqual(describe(replace(scene, edges=(edge,))),
                         "1. Compile to CLI & SDK: Sends.")

    def test_no_edges_no_desc(self):
        root = parse(render(replace(themed_scene(), edges=())))
        self.assertIsNone(root.find("desc"))
        self.assertIsNone(root.get("aria-describedby"))


class FacesTest(unittest.TestCase):
    def test_with_faces_inserts_a_style_after_title(self):
        svg = with_faces(render(), '@font-face{font-family:"dsl-0123456789ab"}')
        root = parse(svg)
        self.assertEqual([e.tag for e in root][:2], ["title", "style"])
        self.assertTrue(root.findall("style")[0].text.strip().startswith("@font-face"))
        self.assertEqual(with_faces(render(), ""), render())
        with self.assertRaises(ValueError):
            with_faces(render(), "</style>")


if __name__ == "__main__":
    unittest.main()
