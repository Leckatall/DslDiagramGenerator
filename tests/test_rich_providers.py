"""Built-in and elbow providers lay out and paint rich content with roles (G04, G12)."""

from __future__ import annotations

import unittest
from types import SimpleNamespace

from dsl_diagram import elbow
from dsl_diagram._strokes import StrokeScope, effective_spacing
from dsl_diagram._style import TextRole
from dsl_diagram.providers import (
    CONTENT_GAP,
    BoxProvider,
    Content,
    DrawText,
    FrameProvider,
    Incident,
    MeasureRequest,
    PaintRequest,
    Rect,
    Side,
    SlotRequest,
    Spacing,
    Span,
    TextBlock,
    provider_capabilities,
)

SPAN = Span("t.diagram", 1, 1, 1, 2)


def block(lines, role, size=15, weight=400, line_height=20, baseline=None, width=None):
    widths = tuple(width or 8 * len(line) for line in lines)
    return TextBlock(tuple(lines), widths, max(widths), line_height * len(lines), line_height, size,
                     weight >= 700, role=role, family="F", weight=weight, baseline=baseline)


TITLE = block(["Compile"], TextRole.TITLE, 17, 700, 22, 17)
DESCRIPTION = block(["Build the", "distributable"], TextRole.DESCRIPTION, 16, 400, 21, 16)
TYPE = block(["CI job"], TextRole.TYPE, 13)
CONTENT = Content(((TextRole.DESCRIPTION, DESCRIPTION), (TextRole.TYPE, TYPE)))


def texts(commands):
    return [c for c in commands if isinstance(c, DrawText)]


class Declarations(unittest.TestCase):
    def test_capabilities(self):
        self.assertEqual(provider_capabilities(BoxProvider()), {"content", "styles"})
        self.assertEqual(provider_capabilities(FrameProvider()), {"styles"})
        self.assertEqual(provider_capabilities(elbow.ElbowTransit()), {"content", "styles"})


class Box(unittest.TestCase):
    def test_stacked_content_grows_the_box(self):
        plain = BoxProvider().measure(MeasureRequest("a", SPAN, TITLE, Spacing(), ()))
        rich = BoxProvider().measure(MeasureRequest("a", SPAN, TITLE, Spacing(), (), content=CONTENT))
        height = TITLE.height + DESCRIPTION.height + TYPE.height + 2 * CONTENT_GAP
        self.assertEqual(rich.min_height, max(60, height + 24))
        self.assertGreater(rich.min_height, plain.min_height)

    def test_every_line_painted_once_with_its_role(self):
        bounds = Rect(0, 0, 160, 140)
        found = texts(BoxProvider().paint(PaintRequest("a", SPAN, bounds, TITLE, content=CONTENT)))
        self.assertEqual([t.text for t in found], ["Compile", "Build the", "distributable", "CI job"])
        self.assertEqual([t.role for t in found], [TextRole.TITLE, TextRole.DESCRIPTION,
                                                   TextRole.DESCRIPTION, TextRole.TYPE])
        self.assertEqual([(t.size_px, t.bold) for t in found], [(17, True), (16, False), (16, False), (13, False)])
        self.assertTrue(all(a.y < b.y for a, b in zip(found, found[1:])))
        top = (140 - (TITLE.height + DESCRIPTION.height + TYPE.height + 2 * CONTENT_GAP)) // 2
        self.assertEqual(found[0].y, top + TITLE.baseline)
        self.assertEqual(found[2].y, top + TITLE.height + CONTENT_GAP + DESCRIPTION.line_height + 16)

    def test_thick_outline_and_large_radius_grow_minima(self):
        spacing = effective_spacing(StrokeScope(outline=8, radius=32))
        small = block(["A"], TextRole.TITLE, 16, 700, 20, 16)
        style = SimpleNamespace(radius=32, dash=())  # the fields a shape provider reads
        m = BoxProvider().measure(MeasureRequest("a", SPAN, small, spacing, (), style=style))
        self.assertGreaterEqual(min(m.min_width, m.min_height), 2 * 32 + 8)


class Frame(unittest.TestCase):
    def test_heading_inset_clears_the_corner(self):
        spacing = effective_spacing(StrokeScope(radius=24))
        heading = block(["Build"], TextRole.HEADING, 24, 700, 30, 24)
        request = MeasureRequest("Build", SPAN, heading, spacing, ())
        m = FrameProvider().measure(request)
        self.assertEqual(m.padding.top, max(40, 30 + 20))
        painted = texts(FrameProvider().paint(PaintRequest("Build", SPAN, Rect(0, 0, 300, 200), heading,
                                                           spacing=spacing)))
        self.assertEqual(painted[0].x, spacing.corner)
        self.assertGreater(painted[0].x, 16)
        self.assertEqual(painted[0].role, TextRole.HEADING)


class Elbow(unittest.TestCase):
    PORT = block(["Gateway"], TextRole.TITLE, 16, 700, 20, 16)
    SUB = block(["public edge"], TextRole.SUBTITLE, 13)
    CONTENT = Content(((TextRole.SUBTITLE, SUB),))
    E1 = Incident(1, Side.WEST, Side.SOUTH, block(["1. go"], TextRole.LABEL))

    def test_subtitle_grows_band_and_pockets_stay_below(self):
        plain = elbow.ElbowTransit().measure(MeasureRequest("p", SPAN, self.PORT, Spacing(), (self.E1,)))
        rich = elbow.ElbowTransit().measure(MeasureRequest("p", SPAN, self.PORT, Spacing(), (self.E1,),
                                                           content=self.CONTENT))
        band = elbow.band_height(self.PORT, Spacing(), self.CONTENT)
        self.assertEqual(band, max(40, 20 + CONTENT_GAP + 20 + 20))
        self.assertEqual(rich.protected[0].height, band)
        self.assertGreater(rich.corridors[0].rect.y, plain.corridors[0].rect.y)
        self.assertGreaterEqual(rich.corridors[0].pocket.top, band)

    def test_paint_subtitle_in_band_with_role(self):
        band = elbow.band_height(self.PORT, Spacing(), self.CONTENT)
        commands = elbow.ElbowTransit().paint(PaintRequest("p", SPAN, Rect(0, 0, 160, 160), self.PORT,
                                                           content=self.CONTENT))
        found = texts(commands)
        self.assertEqual([(t.text, t.role) for t in found], [("Gateway", TextRole.TITLE),
                                                             ("public edge", TextRole.SUBTITLE)])
        self.assertTrue(all(t.y < band for t in found))
        self.assertEqual(commands[-1].points, ((0, band), (160, band)))

    def test_wide_pitches_spread_turns(self):
        spacing = effective_spacing(StrokeScope(route_width=6, head_length=16, head_width=16))
        e2 = Incident(2, Side.WEST, Side.SOUTH, block(["2. back"], TextRole.LABEL))
        transit = elbow.ElbowTransit()
        m = transit.measure(MeasureRequest("p", SPAN, self.PORT, spacing, (self.E1, e2)))
        plan = transit.slots(SlotRequest("p", SPAN, m, (self.E1, e2), spacing=spacing))
        south = sorted(s.high for s in plan.slots if s.side is Side.SOUTH)
        self.assertEqual(south[1] - south[0], spacing.vertical_lane)
        self.assertEqual(plan.min_separation, spacing.horizontal_lane)



class HeaderAndDivider(unittest.TestCase):
    """Paint tokens for the header band and divider (D11); paint only."""

    PORT = block(["Gateway"], TextRole.TITLE, 16, 700, 20, 16)

    def style(self, header):
        from dsl_diagram.providers import ModeColour

        return SimpleNamespace(header_fill=ModeColour(*header), radius=8, dash=(), stroke_width=2)

    def paint(self, header):
        from dsl_diagram.providers import DrawLine, DrawRect, Paint

        commands = elbow.ElbowTransit().paint(PaintRequest("p", SPAN, Rect(0, 0, 160, 120), self.PORT,
                                                           style=self.style(header)))
        rects = [c for c in commands if isinstance(c, DrawRect)]
        lines = [c for c in commands if isinstance(c, DrawLine)]
        return rects, lines, Paint

    def test_divider_uses_its_token(self):
        _rects, lines, Paint = self.paint(("none", "none"))
        self.assertEqual([line.stroke for line in lines], [Paint.DIVIDER])

    def test_no_header_rect_by_default(self):
        rects, _lines, _ = self.paint(("none", "none"))
        self.assertEqual(len(rects), 1)

    def test_header_band_inside_the_outline(self):
        rects, lines, Paint = self.paint(("#ddeeff", "#223344"))
        outer, header, cover = rects
        band = lines[0].points[0][1]
        self.assertIs(header.fill, Paint.HEADER)
        self.assertIs(header.stroke, Paint.NONE)
        self.assertEqual((header.rect.x, header.rect.y, header.rect.right), (2, 2, 158))
        self.assertEqual((cover.fill, cover.rect.top, cover.rect.bottom), (Paint.FILL, band, header.rect.bottom))
        self.assertEqual(header.radius, 6)


if __name__ == "__main__":
    unittest.main()
