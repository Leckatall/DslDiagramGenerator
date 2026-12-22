"""A frame's ``fill``: painted in every mode that sets it, the canvas in one
that does not, with the heading band, nested frames, forced colours and the
heading's contrast check following what is painted."""

from __future__ import annotations

import re
import unittest
import xml.etree.ElementTree as ET
from dataclasses import replace
from unittest import mock

from dsl_diagram import DiagramError
from dsl_diagram._provider_builtins import FrameProvider, builtin_providers
from dsl_diagram._provider_checks import check_commands
from dsl_diagram._scene import DrawRect, Paint, Rect
from tests.test_style_geometry import BASE
from tests.test_title import SVG
from tests.test_title import Base as TitleBase

ONE = 'stage "S" @x {\na = job "A"\n}\n'
NESTED = 'group "G" @outer {\nstage "S" @x {\na = job "A"\n}\n}\n'
SURFACE = '[canvas]\nsurface = "#ffeedd"\n[canvas.dark]\nsurface = "#332211"\n'
PLAIN = '[styles.x]\nstroke = "line"\n'


def style(fill: str, name: str = "x", dark: str | None = None) -> str:
    return (f'[styles.{name}]\nfill = "{fill}"\n'
            + (f'[styles.{name}.dark]\nfill = "{dark}"\n' if dark else ""))


def blocks(svg: str) -> list[dict[str, str]]:
    """The palette of the light, dark and forced blocks."""
    css = svg[:svg.index("</style>")]
    light = re.search(r"^#[\w-]+\{(--.*?)\}$", css, re.M).group(1)
    dark = re.search(r"prefers-color-scheme:dark\)\{#[\w-]+\{(.*?)\}", css).group(1)
    forced = re.search(r"forced-colors:active\)\{#[\w-]+\{(.*?)\}", css).group(1)
    return [dict(pair.split(":", 1) for pair in block.split(";")) for block in (light, dark, forced)]


def colours(svg: str, element: ET.Element) -> list[str]:
    """An element's fill in light, dark and forced colours, through the CSS."""
    classes = element.get("class").split()
    token = next(c for c in classes if c.startswith("fill-"))[5:]
    if token == "none":
        return ["none"] * 3
    if token == "paper":
        return [block["--canvas"] for block in blocks(svg)]
    look = next(c for c in classes if re.fullmatch(r"k\d+", c))
    css = svg[:svg.index("</style>")]
    value = None
    for selector in (r"", rf" \.{look}"):
        for body in re.findall(rf"^#[\w-]+{selector}\{{(--.*?)\}}$", css, re.M):
            value = dict(pair.split(":", 1) for pair in body.split(";")).get(f"--{token}", value)
    found = re.fullmatch(r"var\((--[\w-]+)\)", value)
    return [block[found.group(1)] if found else value for block in blocks(svg)]


class Base(TitleBase):
    def shapes(self, svg: str) -> list[ET.Element]:
        """The shapes frames paint, in order."""
        return [e for e in ET.fromstring(svg).iter()
                if e.tag in (f"{SVG}rect", f"{SVG}path") and "frame" in e.get("class", "").split()]

    def fills(self, text: str, extra: str) -> list[list[str]]:
        svg = self.draw(text, extra).svg
        return [colours(svg, e) for e in self.shapes(svg)]


class FillTest(Base):
    def test_configured_fill_is_painted(self):
        for fill, dark, light_seen, dark_seen in (
                ("#ff0000", None, "#ff0000", "#ff0000"), ("#ff0000", "#00ff00", "#ff0000", "#00ff00"),
                ("none", None, "none", "none"), ("#ff000080", None, "#ff000080", "#ff000080"),
                ("paper", None, "#ffffff", "#11151b"), ("canvas", None, "#ffeedd", "#332211"),
                ("fill", "none", "#eef2f7", "none")):
            with self.subTest(fill=fill, dark=dark):
                (light, night, forced), = self.fills(ONE, SURFACE + style(fill, dark=dark))
                self.assertEqual((light, night), (light_seen, dark_seen))
                self.assertEqual(forced, "none" if fill == "none" else "Canvas")

    def test_every_layer_sets_it(self):
        named = PLAIN + '[styles.outer]\nstroke = "line"\n'
        for extra, seen in (('[role_styles.container]\nfill = "#ff0000"\n', ["#ff0000", "#ff0000"]),
                            ('[kind_styles.stage]\nfill = "#ff0000"\n', ["#ffeedd", "#ff0000"]),
                            ('[styles.outer.descendants]\nfill = "#ff0000"\n', ["#ffeedd", "#ff0000"])):
            with self.subTest(extra):
                self.assertEqual([f[0] for f in self.fills(NESTED, SURFACE + named + extra)], seen)

    def test_mode_without_a_fill_shows_the_canvas(self):
        for mode, seen in (("light", ["#ff0000", "#332211"]), ("dark", ["#ffeedd", "#ff0000"])):
            with self.subTest(mode):
                (*found, _), = self.fills(ONE, f'{SURFACE}[styles.x.{mode}]\nfill = "#ff0000"\n')
                self.assertEqual(found, seen)

    def test_unset_fill_draws_as_before(self):
        """The output the frame gave when it always painted the canvas."""
        def former(self, request):
            first, *rest = paint(self, request)
            return (DrawRect(first.rect, Paint.PAPER, first.stroke, first.radius, first.dash), *rest)

        paint = FrameProvider.paint
        band = '[role_styles.container]\nheader_fill = "#c0c0c080"\n'
        for extra in ("", SURFACE, band, SURFACE + band, '[canvas]\nbackground = "#ddeeff"\n'):
            with self.subTest(extra):
                svg = self.draw(NESTED, extra + PLAIN + '[styles.outer]\ndash = "solid"\n').svg
                with mock.patch.object(FrameProvider, "paint", former):
                    self.assertEqual(self.draw(NESTED, extra + PLAIN +
                                               '[styles.outer]\ndash = "solid"\n').svg, svg)
                for shape in self.shapes(svg):
                    self.assertRegex(shape.get("class"), "fill-(paper|header)")
                    self.assertNotIn("fill-fill", shape.get("class"))
        # The palette still lists ``paper``, which only the frames' looks name.
        self.assertIn("#ffffff", self.draw(ONE, SURFACE + PLAIN).svg)

    def test_nested_frames_keep_their_own_fill(self):
        extra = SURFACE + style("#ff0000", "outer") + PLAIN
        self.assertEqual([f[0] for f in self.fills(NESTED, extra)], ["#ff0000", "#ffeedd"])
        extra = SURFACE + style("#ff0000", "outer") + style("none")
        self.assertEqual([f[0] for f in self.fills(NESTED, extra)], ["#ff0000", "none"])

    def test_fill_never_moves_anything(self):
        outer = '[styles.outer]\nstroke = "line"\n'
        plain = self.draw(NESTED, outer + PLAIN).geometry.geometry_key()
        for fill in ("#ff0000", "none", "#ff000080"):
            self.assertEqual(self.draw(NESTED, outer + style(fill)).geometry.geometry_key(), plain)

    def test_custom_frame_is_untouched(self):
        """``FILL`` of an unset fill is ``paper`` and ``PAPER`` the canvas,
        also when one mode sets the fill."""
        class Custom(FrameProvider):
            def paint(self, request):
                return (DrawRect(request.bounds, Paint.FILL), *FrameProvider.paint(self, request)[-1:])

        base = BASE.replace('stage = "frame"', 'stage = "my.frame"')
        registry = {**builtin_providers(), "my.frame": Custom()}
        with mock.patch("dsl_diagram.providers.load_registry", return_value=registry):
            for extra, seen in ((PLAIN, ["#ffffff", "#11151b"]),
                                ('[styles.x.dark]\nfill = "#ff0000"\n', ["#ffffff", "#ff0000"])):
                svg = self.draw(ONE, SURFACE + extra, base=base).svg
                self.assertEqual(colours(svg, self.shapes(svg)[0])[:2], seen)


class BandTest(Base):
    HEADER = 'header_fill = "#00ff00"\n'

    def test_band_over_an_opaque_fill(self):
        body, band, strip = self.fills(ONE, style("#ff0000") + self.HEADER)
        self.assertEqual((body[0], band[0], strip[0]), ("#ff0000", "#00ff00", "#ff0000"))

    def test_band_over_a_transparent_fill_stops_at_the_heading(self):
        """Nothing can cover the band's lower corners there, so it is drawn
        with square ones. It must not reach below the heading."""
        opaque = self.shapes(self.draw(ONE, style("#ff0000") + self.HEADER).svg)
        divider = float(opaque[2].get("y"))
        for extra in (style("none"), style("#ff000080"), style("#ff0000", dark="none")):
            for radius in (0, 8, 32):
                with self.subTest(extra=extra, radius=radius):
                    sheet = extra.replace("[styles.x]\n", f"[styles.x]\n{self.HEADER}radius = {radius}\n")
                    svg = self.draw(ONE, sheet).svg
                    body, band = self.shapes(svg)
                    self.assertEqual(colours(svg, band)[0], "#00ff00")
                    if radius == 0:
                        self.assertEqual(float(band.get("y")) + float(band.get("height")), divider)
                        continue
                    # Inside the 2 px outline, whose middle ``body`` follows.
                    x, y, r = float(body.get("x")) + 1, float(body.get("y")) + 1, radius - 2
                    right = x + float(body.get("width")) - 2
                    self.assertEqual(band.get("d"), (
                        f"M{x:g} {divider:g}V{y + r:g}A{r:g} {r:g} 0 0 1 {x + r:g} {y:g}H{right - r:g}"
                        f"A{r:g} {r:g} 0 0 1 {right:g} {y + r:g}V{divider:g}Z"))

    def test_flat_bottom_needs_room_for_the_upper_corners_only(self):
        bounds = Rect(0, 0, 100, 40)
        band = DrawRect(bounds, Paint.HEADER, Paint.NONE, 30, flat_bottom=True)
        self.assertEqual(check_commands("p", (band,), bounds, None), (band,))
        for wrong in (replace(band, flat_bottom=False), replace(band, radius=41),
                      replace(band, flat_bottom=1)):
            with self.subTest(wrong), self.assertRaises(DiagramError):
                check_commands("p", (wrong,), bounds, None)


class ContrastTest(Base):
    def found(self, text: str, extra: str) -> list[str]:
        return [d.message for d in self.draw(text, extra).diagnostics
                if d.message.startswith("Heading")]

    def test_heading_is_checked_against_the_painted_fill(self):
        dark_ink = style("#101010", dark="#eeeeee")
        self.assertEqual([m.split(" in ")[1] for m in self.found(ONE, dark_ink)],
                         ["light mode; it needs 4.5:1.", "dark mode; it needs 4.5:1."])

    def test_unset_fill_is_the_canvas(self):
        ink = 'heading_colour = "#ffffff"\n'
        dark = '[canvas]\nsurface = "#101010"\n' + PLAIN + ink
        self.assertEqual(self.found(ONE, dark), [])
        found = self.found(ONE, '[canvas]\nsurface = "#eeeeee"\n' + PLAIN + ink)
        self.assertEqual(len(found), 2)
        self.assertIn("against the canvas surface", found[0])

    def test_transparent_fill_shows_the_frame_around_it(self):
        ink = 'heading_colour = "#ffffff"\n'
        outer = style("#101010", "outer") + ink
        self.assertEqual(self.found(NESTED, outer + style("none") + ink), [])
        self.assertEqual(len(self.found(NESTED, outer + PLAIN + ink)), 1)  # the light canvas
        # One look in two places is checked in both.
        twice = NESTED + 'stage "T" @x {\nb = job "B"\n}\n'
        self.assertEqual(len(self.found(twice, outer + style("none") + ink)), 1)


if __name__ == "__main__":
    unittest.main()
