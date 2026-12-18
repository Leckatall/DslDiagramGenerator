"""Tests for dsl_diagram.svg (spec M)."""

from __future__ import annotations

import re
import unittest
import xml.etree.ElementTree as ET
from dataclasses import replace
from pathlib import Path

from dsl_diagram.model import (
    Anchor,
    Code,
    DiagramError,
    DrawLine,
    DrawPolygon,
    DrawRect,
    DrawText,
    Paint,
    Palette,
    ProjectConfig,
    Rect,
    Role,
    Scene,
    SceneEdge,
    SceneFrame,
    SceneNode,
)
from dsl_diagram.svg import instance_prefix, render_svg

EXAMPLES = Path(__file__).resolve().parents[1] / "docs" / "examples"
NS = "{http://www.w3.org/2000/svg}"
ALT = "Compile emits a CLI & SDK artifact."


def config(**changes) -> ProjectConfig:
    """build.toml as a ProjectConfig."""
    base = ProjectConfig(
        path=EXAMPLES / "build.toml",
        width=360,
        numbered=False,
        font="Consolas",
        regular=EXAMPLES / "fonts" / "consola.ttf",
        bold=EXAMPLES / "fonts" / "consolab.ttf",
        title_px=18,
        label_px=16,
        wrap_px=140,
        kinds={"job": "box", "artifact": "box", "call": "solid"},
        light=Palette("#fffaf0", "#ffebc2", "#422306", "#83400a"),
        dark=Palette("#20172a", "#432d52", "#ffeecb", "#ffc275"),
    )
    return replace(base, **changes)


def title(x: int, y: int, text: str, width: int) -> DrawText:
    return DrawText(x, y, text, width, 18, bold=True, anchor=Anchor.MIDDLE)


def box(id: str, rect: Rect, text: str, baseline: int, width: int) -> SceneNode:
    centre = rect.x + rect.width // 2
    return SceneNode(
        id,
        Role.NODE,
        "box",
        rect,
        (DrawRect(rect, radius=8), title(centre, baseline, text, width)),
    )


def edge(key: int, source: str, target: str, x: int, top: int, bottom: int,
         text: str, dash: tuple[int, ...] = ()) -> SceneEdge:
    return SceneEdge(
        key=key,
        source=source,
        target=target,
        points=((x, top), (x, bottom)),
        shaft=((x, top), (x, bottom - 8)),
        head=((x, bottom), (x - 5, bottom - 10), (x + 5, bottom - 10)),
        label=(DrawText(8, 91, text, 88, 16),),
        label_rect=Rect(8, 76, 88, 20),
        dash=dash,
    )


def build_scene() -> Scene:
    """The geometry of docs/examples/build.svg, as layout would report it."""
    return Scene(
        width=208,
        height=172,
        frames=(),
        nodes=(
            box("source", Rect(56, 0, 96, 60), "Compile", 36, 63),
            box("output", Rect(47, 112, 114, 60), "CLI & SDK", 148, 81),
        ),
        edges=(edge(1, "source", "output", 104, 60, 112, 'emit "a<b"'),),
    )


def parse(svg: str) -> ET.Element:
    root = ET.fromstring(svg)
    for element in root.iter():
        element.tag = element.tag.removeprefix(NS)
    return root


def render(scene: Scene | None = None, *, instance: str = "build", **kwargs) -> str:
    return render_svg(scene or build_scene(), kwargs.pop("config", config()),
                      alt=kwargs.pop("alt", ALT), instance=instance)


def ints(element: ET.Element, *names: str) -> tuple[int, ...]:
    return tuple(int(element.get(name)) for name in names)


def points(element: ET.Element) -> list[tuple[int, int]]:
    return [tuple(map(int, p.split(","))) for p in element.get("points").split()]


class DocumentTest(unittest.TestCase):
    def test_root_has_natural_size_role_and_accessible_name(self):
        root = parse(render())
        self.assertEqual(root.tag, "svg")
        self.assertEqual((root.get("width"), root.get("height")), ("208", "172"))
        self.assertEqual(root.get("viewBox"), "0 0 208 172")
        self.assertEqual(root.get("role"), "img")
        titles = root.findall("title")
        self.assertEqual(len(titles), 1)
        self.assertEqual(root.get("aria-labelledby"), titles[0].get("id"))
        self.assertEqual(titles[0].text, ALT)

    def test_output_is_deterministic(self):
        self.assertEqual(render(), render())

    def test_blank_alt_is_rejected(self):
        for alt in ("", "   ", "\n\t"):
            with self.assertRaises(DiagramError) as caught:
                render(alt=alt)
            self.assertEqual(caught.exception.diagnostics[0].code, Code.ALT)

    def test_alt_with_characters_xml_cannot_hold_is_an_alt_error(self):
        for alt in ("bad\x00alt", "bell\x07", "esc\x1b[0m", "nonchar￾"):
            with self.subTest(alt=alt), self.assertRaises(DiagramError) as caught:
                render(alt=alt)
            diagnostic, = caught.exception.diagnostics
            self.assertEqual(diagnostic.code, Code.ALT)
            self.assertEqual(diagnostic.option, "alt")


class SketchGeometryTest(unittest.TestCase):
    """The output keeps the sketch XML shape so the same geometry checks
    apply: compare against docs/examples/build.svg element by element."""

    def setUp(self):
        self.ours = parse(render())
        self.sketch = parse((EXAMPLES / "build.svg").read_text(encoding="utf-8"))

    def test_rects_match_sketch_including_one_px_inset(self):
        keys = ("x", "y", "width", "height")
        ours = [ints(r, *keys) for r in self.ours.findall("rect[@class]")]
        sketch = [ints(r, *keys) for r in self.sketch.findall("rect[@class]")]
        self.assertEqual(ours, sketch)
        self.assertEqual([r.get("rx") for r in self.ours.findall("rect[@class]")],
                         ["8", "8"])

    def test_titles_match_sketch(self):
        def summary(root):
            return [(t.text, t.get("x"), t.get("y"), t.get("text-anchor"))
                    for t in root.findall("text")]

        self.assertEqual(summary(self.ours), summary(self.sketch))

    def test_edge_group_matches_sketch(self):
        ours, = self.ours.findall("g")
        sketch, = self.sketch.findall("g")
        self.assertEqual(ours.get("data-edge"), sketch.get("data-edge"))
        self.assertEqual(points(ours.find("polyline")), points(sketch.find("polyline")))
        self.assertEqual(points(ours.find("polygon")), points(sketch.find("polygon")))
        span_keys = lambda g: [(s.text, s.get("x"), s.get("y"))
                               for s in g.findall("text/tspan")]
        self.assertEqual(span_keys(ours), span_keys(sketch))

    def test_background_paper_covers_canvas(self):
        background = self.ours.find("rect")
        self.assertIsNone(background.get("class"))
        self.assertEqual(ints(background, "width", "height"), (208, 172))
        self.assertIn("var(--background)", background.get("style"))


class RectTest(unittest.TestCase):
    def node(self, command) -> ET.Element:
        scene = Scene(100, 100, (), (SceneNode("n", Role.NODE, "box",
                                               Rect(0, 0, 100, 100), (command,)),), ())
        return parse(render(scene)).findall("rect[@class]")[0]

    def test_stroked_rect_is_inset_by_half_the_stroke(self):
        rect = self.node(DrawRect(Rect(10, 20, 30, 40)))
        self.assertEqual(ints(rect, "x", "y", "width", "height"), (11, 21, 28, 38))

    def test_unstroked_rect_fills_outer_bounds(self):
        rect = self.node(DrawRect(Rect(10, 20, 30, 40), stroke=Paint.NONE))
        self.assertEqual(ints(rect, "x", "y", "width", "height"), (10, 20, 30, 40))
        self.assertIn("stroke-none", rect.get("class").split())

    def test_paint_tokens_and_dash(self):
        rect = self.node(DrawRect(Rect(0, 0, 50, 50), fill=Paint.PAPER, dash=(4, 4)))
        self.assertEqual(rect.get("class").split(), ["box", "k0", "fill-paper", "stroke-line", "w2"])
        self.assertEqual(rect.get("stroke-dasharray"), "4 4")
        self.assertIsNone(rect.get("rx"))

    def test_role_classes(self):
        port = Rect(0, 0, 60, 60)
        scene = Scene(
            200, 100,
            (SceneFrame((0,), Rect(0, 0, 200, 100), (DrawRect(Rect(0, 0, 200, 100)),)),),
            (SceneNode("p", Role.TRANSIT, "elbow.transit", port,
                       (DrawRect(port), DrawLine(((0, 40), (60, 40))))),),
            (),
        )
        root = parse(render(scene))
        self.assertEqual([r.get("class").split()[0] for r in root.findall("rect[@class]")],
                         ["frame", "port"])
        divider = root.find("path")
        self.assertEqual(divider.get("d"), "M0 40L60 40")

    def test_rejects_non_integer_geometry(self):
        for command in (DrawRect(Rect(0.5, 0, 10, 10)),
                        DrawLine(((0, 0), (True, 1))),
                        DrawPolygon(((0, 0), (1, 1)))):
            with self.subTest(command=command), self.assertRaises((TypeError, ValueError)):
                self.node(command)


class MessageTest(unittest.TestCase):
    def two_edges(self) -> Scene:
        scene = build_scene()
        first = edge(1, "source", "output", 90, 60, 112, "first")
        second = edge(2, "output", "source", 120, 60, 112, "second", dash=(7, 4))
        return replace(scene, edges=(second, first))

    def test_groups_in_ordinal_dom_order(self):
        root = parse(render(self.two_edges()))
        self.assertEqual([g.get("data-edge") for g in root.findall("g")], ["1", "2"])
        groups = root.findall("g")
        self.assertEqual([g.get("data-source") for g in groups], ["source", "output"])

    def test_dash_is_on_the_shaft_only(self):
        root = parse(render(self.two_edges()))
        solid, dashed = (g.find("polyline") for g in root.findall("g"))
        self.assertIsNone(solid.get("stroke-dasharray"))
        self.assertEqual(dashed.get("stroke-dasharray"), "7 4")

    def test_one_head_per_message(self):
        root = parse(render(self.two_edges()))
        for group in root.findall("g"):
            self.assertEqual(len(group.findall("polygon")), 1)
            self.assertEqual(len(group.findall("polyline")), 1)

    def test_label_lines_are_selectable_text(self):
        scene = replace(build_scene(), edges=(replace(
            build_scene().edges[0],
            label=(DrawText(8, 91, "3. explore", 60, 16),
                   DrawText(8, 111, "(position)", 66, 16))),))
        group = parse(render(scene)).find("g")
        spans = group.findall("text/tspan")
        self.assertEqual([s.text for s in spans], ["3. explore", "(position)"])
        self.assertEqual([s.get("font-size") for s in spans], ["16", "16"])
        self.assertEqual([s.get("font-weight") for s in spans], ["400", "400"])

    def test_via_recorded(self):
        scene = replace(build_scene(), edges=(replace(build_scene().edges[0], via="port"),))
        self.assertEqual(parse(render(scene)).find("g").get("data-via"), "port")


class RoundedShaftTest(unittest.TestCase):
    """A shaft with a rounded turn is a path of lines and circular arcs; any
    other shaft is the polyline it has always been."""

    L = ((0, 0), (20, 0), (20, 30))  # east, then south at (20, 0)

    def shaft(self, shaft, radii=(), dash=()) -> ET.Element:
        x, y = shaft[-1]
        bent = replace(build_scene().edges[0], points=shaft, shaft=shaft,
                       head=((x, y + 10), (x - 5, y), (x + 5, y)), radii=radii, dash=dash)
        group, = parse(render(replace(build_scene(), edges=(bent,)))).findall("g")
        return group[0]

    def svg(self, shaft, radii=(), dash=()) -> str:
        x, y = shaft[-1]
        bent = replace(build_scene().edges[0], points=shaft, shaft=shaft,
                       head=((x, y + 10), (x - 5, y), (x + 5, y)), radii=radii, dash=dash)
        return render(replace(build_scene(), edges=(bent,)))

    def test_one_rounded_turn(self):
        self.assertIn('<path class="shaft stroke-line fill-none w2" d="M0 0L14 0A6 6 0 0 1 20 6L20 30"/>',
                      self.svg(self.L, (6,)))

    def test_mirrored_turn_sweeps_the_other_way(self):
        shaft = self.shaft(((0, 40), (20, 40), (20, 10)), (6,))
        self.assertEqual(shaft.get("d"), "M0 40L14 40A6 6 0 0 0 20 34L20 10")

    def test_arcs_that_meet_write_no_empty_line(self):
        u = ((0, 0), (20, 0), (20, 12), (0, 12))
        self.assertEqual(self.shaft(u, (6, 6)).get("d"), "M0 0L14 0A6 6 0 0 1 20 6A6 6 0 0 1 14 12L0 12")
        self.assertEqual(self.shaft(((0, 0), (6, 0), (6, 30)), (6,)).get("d"), "M0 0A6 6 0 0 1 6 6L6 30")

    def test_a_square_corner_among_rounded_ones(self):
        u = ((0, 0), (20, 0), (20, 12), (0, 12))
        self.assertEqual(self.shaft(u, (6, 0)).get("d"), "M0 0L14 0A6 6 0 0 1 20 6L20 12L0 12")

    def test_square_corners_keep_the_polyline(self):
        expected = '<polyline class="shaft stroke-line fill-none w2" points="0,0 20,0 20,30"/>'
        for radii in ((), (0,)):
            with self.subTest(radii=radii):
                svg = self.svg(self.L, radii)
                self.assertIn(expected, svg)
                self.assertNotIn('class="shaft', svg.replace(expected, ""))

    def test_dash_stays_on_a_rounded_shaft(self):
        shaft = self.shaft(self.L, (6,), dash=(7, 4))
        self.assertEqual((shaft.tag, shaft.get("stroke-dasharray")), ("path", "7 4"))
        self.assertEqual(shaft.get("class").split(), ["shaft", "stroke-line", "fill-none", "w2"])

    def test_rejects_radii_that_do_not_fit_the_shaft(self):
        rows = [
            (self.L, (6, 6)),                     # one per turn
            (self.L, (-1,)),                      # nonnegative
            (self.L, (21,)),                      # room is min(20, 30) = 20
            (((0, 0), (10, 0), (20, 0)), (2,)),   # not a turn
            (((0, 0), (10, 10), (10, 30)), (2,)),  # not axis-aligned
            (self.L, (1.5,)),
            (self.L, (True,)),
        ]
        for shaft, radii in rows:
            with self.subTest(shaft=shaft, radii=radii), self.assertRaises((TypeError, ValueError)):
                self.svg(shaft, radii)


class EscapingTest(unittest.TestCase):
    def test_text_and_alt_are_escaped_exactly_once(self):
        svg = render(alt='a < b & "c"')
        self.assertIn("CLI &amp; SDK", svg)
        self.assertIn("emit &quot;a&lt;b&quot;", svg)
        self.assertNotIn("&amp;amp;", svg)
        root = parse(svg)
        self.assertEqual(root.find("title").text, 'a < b & "c"')
        self.assertEqual(root.findall("text")[1].text, "CLI & SDK")
        self.assertEqual(root.find("g/text/tspan").text, 'emit "a<b"')

    def test_markup_in_text_stays_text(self):
        scene = replace(build_scene(), edges=(replace(
            build_scene().edges[0],
            label=(DrawText(8, 91, "<script>alert(1)</script>", 88, 16),)),))
        root = parse(render(scene, alt="<svg onload=x>"))
        self.assertEqual([e.tag for e in root.iter() if e.tag == "script"], [])
        self.assertEqual(root.find("g/text/tspan").text, "<script>alert(1)</script>")

    def test_font_family_is_a_quoted_css_string(self):
        hostile = 'Evil"}</style><script>x</script>'
        svg = render(config=config(font=hostile))
        root = parse(svg)
        self.assertEqual([e.tag for e in root.iter() if e.tag == "script"], [])
        style = root.find("style").text
        self.assertNotIn("<", style)
        family = re.search(r"font-family:(\"[^\"]*\")", style).group(1)
        self.assertTrue(family.startswith('"Evil\\22 '))

    def test_plain_family_reads_naturally(self):
        style = parse(render()).find("style").text
        self.assertIn('font-family:"Consolas",sans-serif', style)
        self.assertIn("font-kerning:none", style)
        self.assertIn("font-variant-ligatures:none", style)

    def test_rejects_characters_xml_cannot_hold(self):
        scene = replace(build_scene(), edges=(replace(
            build_scene().edges[0], label=(DrawText(8, 91, "a\x00b", 88, 16),)),))
        with self.assertRaises(DiagramError) as caught:
            render(scene)
        self.assertEqual(caught.exception.diagnostics[0].code, Code.ESCAPE)

    def test_only_safe_elements_and_no_event_attributes(self):
        allowed = {"svg", "title", "desc", "style", "rect", "path", "polyline", "polygon",
                   "text", "tspan", "g"}
        for element in parse(render()).iter():
            self.assertIn(element.tag, allowed)
            for name in element.attrib:
                self.assertFalse(name.lower().startswith("on"), name)
                self.assertNotIn("href", name)


class PaletteTest(unittest.TestCase):
    def style(self, **changes) -> str:
        return parse(render(config=config(**changes))).find("style").text

    def test_light_variables_and_dark_override(self):
        style = self.style()
        prefix = instance_prefix("build")
        self.assertIn(f"#{prefix}{{--canvas:#fffaf0;--c1:#ffebc2;--c2:#83400a;--c3:#422306}}", style)
        self.assertIn(f"@media (prefers-color-scheme:dark){{#{prefix}{{--canvas:#20172a;"
                      "--c1:#432d52;--c2:#ffc275;--c3:#ffeecb}", style)
        self.assertIn("--background:var(--canvas);--fill:var(--c1);--line:var(--c2)", style)

    def test_invalid_colours_are_rejected(self):
        for bad in ("red", "#fff", "#12345g", "#1234567", "#123456;}", ""):
            with self.subTest(bad=bad), self.assertRaises(DiagramError) as caught:
                self.style(dark=replace(config().dark, line=bad))
            self.assertEqual(caught.exception.diagnostics[0].code, Code.CONFIG)

    def test_palette_and_alt_never_change_geometry(self):
        swapped = config(light=config().dark, dark=config().light)

        def body(svg: str) -> list[str]:
            root = parse(svg)
            return [ET.tostring(e) for e in root if e.tag not in ("style", "title")]

        self.assertEqual(body(render()), body(render(config=swapped, alt="Other.")))


class InstanceTest(unittest.TestCase):
    KEYS = ("", "a", "A", "b", "a-title", "a_2d_", "_", "-", "x#1", "x#2",
            "index#1", "Index#1", "dsl-a", "é", "a b", "lookup")

    def test_prefix_is_injective_and_safe(self):
        prefixes = [instance_prefix(k) for k in self.KEYS]
        self.assertEqual(len(set(prefixes)), len(prefixes))
        self.assertEqual(len({p.lower() for p in prefixes}), len(prefixes))
        for prefix in prefixes:
            self.assertRegex(prefix, r"^dsl-[a-z0-9_]*$")

    def test_derived_ids_never_collide_with_other_prefixes(self):
        ids = []
        for key in self.KEYS:
            ids += [e.get("id") for e in parse(render(instance=key)).iter() if e.get("id")]
        self.assertEqual(len(ids), len(set(ids)))

    def test_identical_input_distinct_keys(self):
        first, second = parse(render(instance="page#1")), parse(render(instance="page#2"))
        ids = lambda root: {e.get("id") for e in root.iter() if e.get("id")}
        self.assertFalse(ids(first) & ids(second))
        for root in (first, second):
            self.assertIn(root.get("aria-labelledby"), ids(root))

    def test_every_selector_is_scoped(self):
        prefix = instance_prefix("page#1")
        style = parse(render(instance="page#1")).find("style").text
        selectors = []
        for rule in re.findall(r"([^{}]+)\{[^{}]*\}", style):
            for at in ("@media (prefers-color-scheme:dark)", "@media (forced-colors:active)"):
                rule = rule.replace(at, "")
            # The documented host hook form (G02 C5.3) ends scoped to the prefix.
            rule = re.sub(r"^\s*:where\([^)]*\)\s*", "", rule).strip()
            selectors += [s.strip() for s in rule.split(",") if s.strip()]
        self.assertTrue(selectors)
        for selector in selectors:
            self.assertRegex(selector, rf"^#{prefix}(\s|$)")

    def test_no_unscoped_references(self):
        svg = render(instance="page#1")
        self.assertNotIn("url(", svg)
        self.assertNotIn("href", svg)


if __name__ == "__main__":
    unittest.main()
