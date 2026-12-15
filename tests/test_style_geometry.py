"""G06 · style-dependent geometry through the whole pipeline: paint-only
changes keep geometry, widths and heads change it validly, and impossible
heads fail as CONFIG at the winning TOML value."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import dsl_diagram
from dsl_diagram import DiagramError
from dsl_diagram._diagnostics import Code
from dsl_diagram._strokes import Head, inradius, min_final, reach

FONTS = (Path(dsl_diagram.__file__).parent / "starter_data" / "fonts").as_posix()

BASE = f"""width = 900
numbered = false
title_px = 16
label_px = 14
wrap_px = 140
font = "Lato"
regular = "{FONTS}/Lato-Regular.ttf"
bold = "{FONTS}/Lato-Bold.ttf"

[kinds]
stage = "frame"
group = "frame"
job = "box"
artifact = "box"
call = "solid"

[light]
paper = "#ffffff"
fill = "#eef2f7"
ink = "#1b2430"
line = "#4a5a70"

[dark]
paper = "#11151b"
fill = "#1e2631"
ink = "#e8edf4"
line = "#9fb3cc"
"""

DIAGRAM = """stage "Build" across {
    compile = job "Compile"
    output = artifact "Release" @release
}
group "Ship" down {
    sign = job "Sign"
    upload = job "Upload"
}
compile -> output "publishes" @release
sign -> upload "uploads"
"""

RELEASE = """
[styles.release]
stroke_width = {width}
head_size = {size}
head_style = "{head}"
label_padding = 3
label_backing = "{backing}"
stroke = "{colour}"
"""


def render(extra: str = "", text: str = DIAGRAM):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "diagram.toml"
        path.write_text(BASE + extra, encoding="utf-8")
        return dsl_diagram.render(text, config=path, alt="build flow")


def release(width=4, size=18, head="filled", backing="none", colour="#224466"):
    return RELEASE.format(width=width, size=size, head=head, backing=backing, colour=colour)


class PaintOnlyTest(unittest.TestCase):
    """G06 · paint-only style changes keep ``geometry_key``."""

    def test_paint_changes_keep_geometry(self):
        base = render(release()).geometry
        for variant in (release(head="hollow"), release(backing="#ffffff"), release(colour="#aa0000")):
            with self.subTest(variant=variant):
                scene = render(variant).geometry
                self.assertEqual(scene.geometry_key(), base.geometry_key())

    def test_hollow_and_backing_are_recorded(self):
        scene = render(release(head="hollow", backing="#ffffff")).geometry
        edge = scene.edges[0]
        self.assertEqual((edge.style, edge.width, edge.backing), ("release", 4, True))
        self.assertIsNotNone(edge.head_inner)
        self.assertIsNone(scene.edges[1].head_inner)
        self.assertEqual(scene.looks[edge.look].head_size, 18)


class WidthTest(unittest.TestCase):
    """G06 · edge and outline widths move geometry and stay valid."""

    def test_edge_widths_render_with_their_own_ink(self):
        for width in range(1, 9):
            with self.subTest(width=width):
                scene = render(release(width=width, size=12 + 2 * (width // 2))).geometry
                edge = scene.edges[0]
                self.assertEqual(edge.width, width)
                (x0, y0), (x1, y1) = edge.points[-2:]
                self.assertGreaterEqual(abs(x1 - x0) + abs(y1 - y0), min_final(Head(12, 12), width))

    def test_outline_widths_render(self):
        for width in range(0, 9):
            with self.subTest(width=width):
                extra = release() + f"\n[kind_styles.job]\nstroke_width = {width}\n"
                scene = render(extra).geometry
                self.assertTrue(scene.nodes)

    def test_wide_edge_widens_pitch_diagram_wide(self):
        thin = render(release(width=2, size=10)).geometry
        wide = render(release(width=8, size=24)).geometry
        self.assertGreater(wide.width + wide.height, thin.width + thin.height)
        self.assertNotEqual(wide.geometry_key(), thin.geometry_key())


class ConfigTest(unittest.TestCase):
    """G06 rule 9: impossible heads fail before layout at the TOML value."""

    def assertConfigAt(self, extra: str, line_text: str):
        with self.assertRaises(DiagramError) as caught:
            render(extra)
        (d,) = caught.exception.diagnostics
        self.assertIs(d.code, Code.CONFIG)
        lines = (BASE + extra).splitlines()
        self.assertEqual(lines[d.span.line - 1].strip(), line_text)
        return d

    def test_head_must_cover_shaft(self):
        d = self.assertConfigAt(release(width=3, size=6), "head_size = 6")
        self.assertIn("at least 8", d.fix)

    def test_hollow_head_needs_room(self):
        self.assertLess(inradius(Head(10, 10)) - 3, 1)
        d = self.assertConfigAt(release(width=3, size=10, head="hollow"), 'head_style = "hollow"')
        self.assertIn("at least 14", d.fix)

    def test_hollow_release_example_passes(self):
        self.assertGreaterEqual(inradius(Head(18, 18)) - 4, 1)
        render(release(head="hollow"))
        self.assertEqual(reach(4), 2)


if __name__ == "__main__":
    unittest.main()
